"""Model-free tests for the mobile PWA FastAPI server and Wyoming voice wire protocol."""

import io
import json
import socket
import threading
import wave
from pathlib import Path
from typing import cast, final

from fastapi.testclient import TestClient

from vat_born.dice import Dice
from vat_born.dm import ModelTurn, ToolCallRequest
from vat_born.voice import VoiceConfig, clean_markdown_for_speech, synthesize_wav, transcribe_wav
from vat_born.web import create_app


@final
class _ScriptedBackend:
    def __init__(self, turns: list[ModelTurn]) -> None:
        self._turns = list(turns)

    def complete(
        self,
        *,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]],
    ) -> ModelTurn:
        assert messages
        assert tools
        return self._turns.pop(0)


def _sample_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 320)
    return buf.getvalue()


def test_clean_markdown_for_speech() -> None:
    raw = "## The Bulkhead\n\nYou **pry** the *rusted* hatch open with `crowbar`."
    assert clean_markdown_for_speech(raw) == "The Bulkhead\n\nYou pry the rusted hatch open with crowbar."


def test_wyoming_stt_and_tts_roundtrip() -> None:
    # Spin up a tiny mock Wyoming server on localhost handling both transcribe and synthesize.
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(2)
    port = cast("int", server.getsockname()[1])

    def _serve_two() -> None:
        try:
            for _ in range(2):
                conn = server.accept()[0]
                with conn:
                    reader = conn.makefile("rb")
                    first = cast("dict[str, object]", json.loads(reader.readline().decode()))
                    ev_type = first["type"]
                    dlen = cast("int", first.get("data_length", 0))
                    if dlen:
                        reader.read(dlen)
                    if ev_type == "transcribe":
                        while True:
                            hdr = cast("dict[str, object]", json.loads(reader.readline().decode()))
                            dl = cast("int", hdr.get("data_length", 0))
                            pl = cast("int", hdr.get("payload_length", 0))
                            if dl:
                                reader.read(dl)
                            if pl:
                                reader.read(pl)
                            if hdr["type"] == "audio-stop":
                                break
                        body = json.dumps({"text": "check the lantern oil"}).encode()
                        resp = json.dumps({"type": "transcript", "data_length": len(body)}).encode() + b"\n" + body
                        conn.sendall(resp)
                    elif ev_type == "synthesize":
                        start_data = json.dumps({"rate": 24000, "width": 2, "channels": 1}).encode()
                        pcm = b"\x01\x00" * 100
                        conn.sendall(
                            json.dumps({"type": "audio-start", "data_length": len(start_data)}).encode()
                            + b"\n"
                            + start_data
                        )
                        conn.sendall(
                            json.dumps({"type": "audio-chunk", "payload_length": len(pcm)}).encode() + b"\n" + pcm
                        )
                        conn.sendall(b'{"type":"audio-stop"}\n')
        finally:
            server.close()

    thread = threading.Thread(target=_serve_two, daemon=True)
    thread.start()

    cfg = VoiceConfig(stt_host="127.0.0.1", stt_port=port, tts_host="127.0.0.1", tts_port=port, timeout=3.0)
    transcript = transcribe_wav(_sample_wav(), cfg)
    assert transcript == "check the lantern oil"

    audio_bytes, media_type = synthesize_wav("Roll **grit** now.", cfg, voice="bm_george")
    assert media_type == "audio/wav"
    assert audio_bytes.startswith(b"RIFF")
    thread.join(timeout=2.0)


def test_web_pwa_campaign_lifecycle(tmp_path: Path) -> None:
    scripted = _ScriptedBackend(
        [
            # Opening scene on create
            ModelTurn(content="Rain hammers the timber roof of the Salt & Bell.", tool_calls=()),
            # Player turn: roll + narration
            ModelTurn(
                content="",
                tool_calls=(
                    ToolCallRequest(
                        id="c1",
                        name="roll_check",
                        arguments=json.dumps({"stat": "wit", "reason": "read the innkeeper"}),
                    ),
                ),
            ),
            ModelTurn(content="The innkeeper lowers his voice and slides a brass key across the oak.", tool_calls=()),
            # New character arrival
            ModelTurn(content="Two days later, a mud-splattered scout rides into Oakhaven.", tool_calls=()),
        ]
    )
    app = create_app(
        campaigns_dir=tmp_path,
        voice_config=VoiceConfig(stt_host="127.0.0.1", stt_port=1, tts_host="127.0.0.1", tts_port=1),
        default_model="test/model",
        backend_factory=lambda _m: scripted,
        dice=Dice.seeded(11),
    )
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/icon.svg").status_code == 200

    cfg = cast("dict[str, object]", client.get("/api/config").json())
    assert cfg["model"] == "test/model"
    assert len(cast("list[object]", cfg["settings"])) >= 3

    created = client.post(
        "/api/campaigns",
        json={"campaign": "marches-1", "setting": "frontier-osr", "char_name": "Bram"},
    )
    assert created.status_code == 200
    data = cast("dict[str, object]", created.json())
    assert data["campaign"] == "marches-1"
    assert "Salt & Bell" in cast("str", data["reply"])
    assert "gm_notes" not in cast("dict[str, object]", data["state"])

    turn = client.post("/api/campaigns/marches-1/turn", json={"text": "I ask the innkeeper about the mill."})
    assert turn.status_code == 200
    turn_data = cast("dict[str, object]", turn.json())
    assert len(cast("list[object]", turn_data["traces"])) == 1
    assert "brass key" in cast("str", turn_data["reply"])
    spoken = cast("str", turn_data["spoken_text"])
    assert "Wit roll" in spoken
    assert "brass key" in spoken

    # Hidden GM notes stay hidden by default, appear only when requested.
    public_state = cast("dict[str, object]", client.get("/api/campaigns/marches-1").json())
    assert "gm_notes" not in public_state
    gm_state = cast("dict[str, object]", client.get("/api/campaigns/marches-1?include_gm=true").json())
    assert "local_hooks" in cast("dict[str, object]", gm_state["gm_notes"])

    # New character flow advances time and keeps the campaign alive.
    respawn = client.post("/api/campaigns/marches-1/newchar", json={"char_name": "Tamsin"})
    assert respawn.status_code == 200
    respawn_state = cast("dict[str, object]", cast("dict[str, object]", respawn.json())["state"])
    assert cast("dict[str, object]", respawn_state["character"])["name"] == "Tamsin"
    assert cast("dict[str, object]", respawn_state["campaign"])["day"] == 3
