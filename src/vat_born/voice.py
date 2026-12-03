"""Zero-dependency Wyoming TCP client for local P4 Whisper STT (:10300) and Kokoro TTS (:10210),
plus optional OpenAI TTS fallback.
"""

import io
import json
import os
import re
import socket
import wave
from dataclasses import dataclass
from typing import BinaryIO, cast

from openai import OpenAI

DEFAULT_ML_HOST = "192.168.1.46"
DEFAULT_STT_PORT = 10300
DEFAULT_TTS_PORT = 10210
DEFAULT_KOKORO_VOICE = "bm_george"
_CHUNK_BYTES = 4096


class VoiceError(RuntimeError):
    """Raised when STT or TTS synthesis fails."""


@dataclass(frozen=True, slots=True)
class VoiceConfig:
    stt_host: str = DEFAULT_ML_HOST
    stt_port: int = DEFAULT_STT_PORT
    tts_host: str = DEFAULT_ML_HOST
    tts_port: int = DEFAULT_TTS_PORT
    tts_voice: str = DEFAULT_KOKORO_VOICE
    tts_backend: str = "wyoming"  # "wyoming" or "openai"
    timeout: float = 20.0

    @classmethod
    def from_env(cls) -> VoiceConfig:
        base_host = os.environ.get("VOICE_HOST", "").strip() or DEFAULT_ML_HOST
        stt_host = os.environ.get("STT_HOST", "").strip() or base_host
        tts_host = os.environ.get("TTS_HOST", "").strip() or base_host
        stt_port = int(os.environ.get("STT_PORT", str(DEFAULT_STT_PORT)))
        tts_port = int(os.environ.get("TTS_PORT", str(DEFAULT_TTS_PORT)))
        tts_voice = os.environ.get("TTS_VOICE", "").strip() or DEFAULT_KOKORO_VOICE
        tts_backend = os.environ.get("TTS_BACKEND", "wyoming").strip().lower() or "wyoming"
        return cls(
            stt_host=stt_host,
            stt_port=stt_port,
            tts_host=tts_host,
            tts_port=tts_port,
            tts_voice=tts_voice,
            tts_backend=tts_backend,
        )


def clean_markdown_for_speech(text: str) -> str:
    """Strip Markdown syntax so TTS reads natural prose without speaking asterisks or headings."""
    out = re.sub(r"```[\s\S]*?```", " ", text)
    out = re.sub(r"`([^`]+)`", r"\1", out)
    out = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", out)
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", out)
    out = re.sub(r"^#{1,6}\s+", "", out, flags=re.MULTILINE)
    out = re.sub(r"^>\s?", "", out, flags=re.MULTILINE)
    out = re.sub(r"[*_~]+", "", out)
    out = re.sub(r"\n{2,}", "\n\n", out)
    return out.strip()


def list_voices(config: VoiceConfig) -> list[str]:
    """Query Wyoming Kokoro for installed English voices; returns a sensible fallback if unreachable."""
    if config.tts_backend == "openai":
        return ["ash", "ballad", "coral", "echo", "onyx", "sage", "verse"]
    try:
        with socket.create_connection((config.tts_host, config.tts_port), timeout=2.5) as sock:
            _write_event(sock, "describe")
            reader = sock.makefile("rb")
            ev_type, data, _ = _read_event(reader)
            if ev_type != "info":
                return [config.tts_voice]
            tts_list = cast("list[dict[str, object]]", data.get("tts", []))
            voices: list[str] = []
            for engine in tts_list:
                raw_voices = cast("list[dict[str, object]]", engine.get("voices", []))
                for v in raw_voices:
                    langs = cast("list[str]", v.get("languages", []))
                    name = v.get("name")
                    if isinstance(name, str) and (not langs or any(lang.startswith("en") for lang in langs)):
                        voices.append(name)
            return sorted(set(voices)) or [config.tts_voice]
    except OSError:
        return [config.tts_voice]


def check_voice_status(config: VoiceConfig) -> dict[str, bool]:
    """Quick TCP reachability probe for STT and TTS endpoints."""
    return {
        "stt": _tcp_reachable(config.stt_host, config.stt_port),
        "tts": True if config.tts_backend == "openai" else _tcp_reachable(config.tts_host, config.tts_port),
    }


def transcribe_wav(wav_bytes: bytes, config: VoiceConfig) -> str:
    """Send a WAV recording to Wyoming faster-whisper and return the transcribed text."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate = wf.getframerate()
            width = wf.getsampwidth()
            channels = wf.getnchannels()
            pcm = wf.readframes(wf.getnframes())
    except wave.Error as exc:
        raise VoiceError(f"Invalid WAV audio: {exc}") from exc

    if not pcm:
        return ""

    audio_meta: dict[str, object] = {"rate": rate, "width": width, "channels": channels}
    try:
        with socket.create_connection((config.stt_host, config.stt_port), timeout=config.timeout) as sock:
            sock.settimeout(config.timeout)
            _write_event(sock, "transcribe", {"language": "en"})
            _write_event(sock, "audio-start", audio_meta)
            for offset in range(0, len(pcm), _CHUNK_BYTES):
                _write_event(sock, "audio-chunk", audio_meta, pcm[offset : offset + _CHUNK_BYTES])
            _write_event(sock, "audio-stop")

            reader = sock.makefile("rb")
            while True:
                ev_type, data, _ = _read_event(reader)
                if ev_type == "transcript":
                    text = data.get("text", "")
                    return str(text).strip()
                if ev_type == "error":
                    raise VoiceError(str(data.get("text", "STT error")))
    except (OSError, EOFError) as exc:
        raise VoiceError(f"Whisper STT unreachable at {config.stt_host}:{config.stt_port}: {exc}") from exc


def synthesize_wav(text: str, config: VoiceConfig, *, voice: str | None = None) -> tuple[bytes, str]:
    """Synthesize speech and return `(audio_bytes, media_type)`."""
    spoken = clean_markdown_for_speech(text)
    if not spoken:
        raise VoiceError("Nothing to speak.")

    chosen_voice = (voice or config.tts_voice).strip() or config.tts_voice
    if config.tts_backend == "openai":
        return _synthesize_openai(spoken, chosen_voice), "audio/mpeg"
    return _synthesize_wyoming(spoken, config, chosen_voice), "audio/wav"


def _synthesize_wyoming(text: str, config: VoiceConfig, voice: str) -> bytes:
    rate, width, channels = 24000, 2, 1
    pcm_chunks: list[bytes] = []
    try:
        with socket.create_connection((config.tts_host, config.tts_port), timeout=config.timeout) as sock:
            sock.settimeout(config.timeout)
            payload_data: dict[str, object] = {"text": text, "voice": {"name": voice}}
            _write_event(sock, "synthesize", payload_data)
            reader = sock.makefile("rb")
            while True:
                ev_type, data, payload = _read_event(reader)
                if ev_type == "audio-start":
                    rate = _as_int(data.get("rate"), rate)
                    width = _as_int(data.get("width"), width)
                    channels = _as_int(data.get("channels"), channels)
                elif ev_type == "audio-chunk":
                    if payload:
                        pcm_chunks.append(payload)
                elif ev_type == "audio-stop":
                    break
                elif ev_type == "error":
                    raise VoiceError(str(data.get("text", "TTS error")))
    except (OSError, EOFError) as exc:
        raise VoiceError(f"Kokoro TTS unreachable at {config.tts_host}:{config.tts_port}: {exc}") from exc

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(b"".join(pcm_chunks))
    return buf.getvalue()


def _synthesize_openai(text: str, voice: str) -> bytes:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise VoiceError("OPENAI_API_KEY is required when TTS_BACKEND=openai.")
    client = OpenAI(api_key=api_key)
    response = client.audio.speech.create(
        model="gpt-4o-mini-tts",
        voice=voice,
        input=text,
        instructions="Gritty, atmospheric tabletop RPG Dungeon Master. Steady cadence, natural pauses.",
    )
    return response.read()


def _write_event(
    sock: socket.socket,
    ev_type: str,
    data: dict[str, object] | None = None,
    payload: bytes = b"",
) -> None:
    data_bytes = json.dumps(data, ensure_ascii=False).encode("utf-8") if data else b""
    header: dict[str, object] = {"type": ev_type}
    if data_bytes:
        header["data_length"] = len(data_bytes)
    if payload:
        header["payload_length"] = len(payload)
    line = (json.dumps(header, separators=(",", ":")) + "\n").encode("utf-8")
    sock.sendall(line + data_bytes + payload)


def _read_event(reader: BinaryIO) -> tuple[str, dict[str, object], bytes]:
    line = reader.readline()
    if not line:
        raise EOFError("Connection closed before Wyoming event")
    header = cast("dict[str, object]", json.loads(line.decode("utf-8")))
    ev_type = str(header.get("type", ""))
    inline_data = header.get("data")
    data: dict[str, object] = cast("dict[str, object]", inline_data) if isinstance(inline_data, dict) else {}
    data_len = _as_int(header.get("data_length"), 0)
    if data_len > 0:
        raw_data = _read_exact(reader, data_len)
        data = cast("dict[str, object]", json.loads(raw_data.decode("utf-8")))
    payload_len = _as_int(header.get("payload_length"), 0)
    payload = _read_exact(reader, payload_len) if payload_len > 0 else b""
    return ev_type, data, payload


def _read_exact(reader: BinaryIO, length: int) -> bytes:
    data = reader.read(length)
    if len(data) < length:
        raise EOFError(f"Expected {length} bytes, got {len(data)}")
    return data


def _tcp_reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


def _as_int(value: object, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default
