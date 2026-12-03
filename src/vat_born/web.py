"""Mobile-first PWA web server for Vat-Born: shares the exact SQLite campaigns with the CLI
and wires local P4 Wyoming Whisper STT + Kokoro TTS into the browser.
"""

import argparse
import os
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from vat_born.dice import Dice, Stat
from vat_born.dm import ChatBackend, DMConfig, OpenAIBackend, Session
from vat_born.settings import SettingError, discover_settings, resolve_setting
from vat_born.store import MAX_SUPPLY, MAX_WOUNDS, Store, StoreError
from vat_born.tools import Trace
from vat_born.voice import (
    VoiceConfig,
    VoiceError,
    check_voice_status,
    clean_markdown_for_speech,
    list_voices,
    synthesize_wav,
    transcribe_wav,
)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_OPENING_PROMPT = (
    "[System: Start the campaign. Set the opening scene right where the PC begins — concrete sensory details, "
    "immediate surroundings, and one clear hook or pressure. Do not roll any dice yet unless needed. Keep it to "
    "2-3 crisp paragraphs.]"
)

type BackendFactory = Callable[[str | None], ChatBackend]


class CreateCampaignRequest(BaseModel):
    campaign: str = Field(min_length=1, max_length=64)
    setting: str = Field(min_length=1)
    char_name: str = ""
    char_background: str = ""
    stats: dict[str, int] | None = None
    model: str | None = None


class TurnRequest(BaseModel):
    text: str = Field(min_length=1)
    model: str | None = None


class NewCharRequest(BaseModel):
    char_name: str = ""
    char_background: str = ""
    stats: dict[str, int] | None = None
    model: str | None = None


class TtsRequest(BaseModel):
    text: str = Field(min_length=1)
    voice: str | None = None


def default_campaigns_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", "")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"
    return base / "vat-born" / "campaigns"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return slug or "campaign"


def _parse_stats(raw: dict[str, int] | None) -> dict[Stat, int]:
    defaults = {Stat.GRIT: 1, Stat.CUNNING: 2, Stat.NERVE: 0, Stat.WIT: -1}
    if not raw:
        return defaults
    parsed: dict[Stat, int] = {}
    for stat in Stat:
        val = raw.get(stat.value, defaults[stat])
        parsed[stat] = max(-2, min(3, int(val)))
    return parsed


def _format_spoken_turn(reply: str, traces: list[Trace]) -> str:
    """Build natural speech text for driving mode: brief roll/clock callouts followed by clean narration."""
    callouts: list[str] = []
    for trace in traces:
        if trace.kind == "roll":
            # Turn "Grit (+1) + 2d6 [4, 2] = 7 -> Partial Hit (standard) — pry open hatch" into crisp speech.
            stat_match = re.match(r"^(\w+).+?=\s*(-?\d+)\s*->\s*([^(—]+)", trace.text)
            if stat_match:
                stat_name, total, outcome = stat_match.group(1), stat_match.group(2), stat_match.group(3).strip()
                callouts.append(f"{stat_name} roll, {total}: {outcome}.")
            else:
                callouts.append(trace.text)
        elif trace.kind in {"clock_full", "death"}:
            callouts.append(trace.text)
        elif trace.kind == "clock":
            cleaned = re.sub(r"[●○]+", "", trace.text).replace("  ", " ").strip()
            callouts.append(f"{cleaned}.")
        elif trace.kind == "oracle":
            oracle_match = re.match(r"^Oracle[^:]*:\s*([^—]+)", trace.text)
            if oracle_match:
                callouts.append(f"Oracle says {oracle_match.group(1).strip()}.")
    spoken_reply = clean_markdown_for_speech(reply)
    parts = [*callouts, spoken_reply] if spoken_reply else callouts
    return " ".join(part.strip() for part in parts if part.strip())


def _serialize_state(store: Store, *, include_gm: bool = False) -> dict[str, object]:
    info = store.campaign()
    char = store.character()
    clocks = store.clocks(visible_only=not include_gm)
    places = store.places(visited_only=True)
    npcs = store.npcs()
    graves = store.graves()
    events = store.recent_events(limit=30)
    messages = store.recent_messages(limit=80)

    payload: dict[str, object] = {
        "campaign": {
            "name": store.path.stem,
            "setting_slug": info.setting_slug,
            "setting_title": info.setting_title,
            "day": info.day,
            "phase": info.phase,
        },
        "character": {
            "id": char.id,
            "name": char.name,
            "background": char.background,
            "location": char.location,
            "stats": {
                "grit": char.grit,
                "cunning": char.cunning,
                "nerve": char.nerve,
                "wit": char.wit,
            },
            "wounds": char.wounds,
            "max_wounds": MAX_WOUNDS,
            "wound_label": char.wound_label,
            "supply": char.supply,
            "max_supply": MAX_SUPPLY,
            "inventory": list(char.inventory),
            "conditions": list(char.conditions),
            "alive": char.alive,
            "cause_of_death": char.cause_of_death,
        },
        "clocks": [
            {
                "name": c.name,
                "kind": c.kind,
                "filled": c.filled,
                "segments": c.segments,
                "visible": c.visible,
                "description": c.description,
                "is_full": c.is_full,
            }
            for c in clocks
        ],
        "places": [
            {
                "name": p.name,
                "description": p.description,
                "connections": list(p.connections),
                "notes": p.notes,
                **({"gm_secrets": p.gm_secrets} if include_gm and p.gm_secrets else {}),
            }
            for p in places
        ],
        "npcs": [
            {
                "name": n.name,
                "location": n.location,
                "disposition": n.disposition,
                "description": n.description,
                "goals": n.goals,
                **({"gm_secrets": n.gm_secrets} if include_gm and n.gm_secrets else {}),
            }
            for n in npcs
        ],
        "graves": [
            {
                "character_name": g.character_name,
                "location": g.location,
                "cause_of_death": g.cause_of_death,
                "day": g.day,
                "gear": list(g.gear),
            }
            for g in graves
        ],
        "events": [
            {
                "id": e.id,
                "day": e.day,
                "phase": e.phase,
                "kind": e.kind,
                "summary": e.summary,
            }
            for e in events
        ],
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
            }
            for m in messages
        ],
    }
    if include_gm:
        payload["gm_notes"] = store.gm_notes()
    return payload


def create_app(
    *,
    campaigns_dir: Path | None = None,
    voice_config: VoiceConfig | None = None,
    default_model: str | None = None,
    base_url: str | None = None,
    backend_factory: BackendFactory | None = None,
    dice: Dice | None = None,
) -> FastAPI:
    root = campaigns_dir if campaigns_dir is not None else default_campaigns_dir()
    root.mkdir(parents=True, exist_ok=True)
    vcfg = voice_config if voice_config is not None else VoiceConfig.from_env()
    session_dice = dice if dice is not None else Dice()

    def _make_backend(model_override: str | None) -> ChatBackend:
        if backend_factory is not None:
            return backend_factory(model_override)
        cfg = DMConfig.from_env(model=model_override or default_model, base_url=base_url)
        return OpenAIBackend(cfg)

    def _campaign_path(name: str) -> Path:
        return root / f"{_slugify(name)}.db"

    def _open_store(name: str) -> Store:
        path = _campaign_path(name)
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"Campaign not found: {name}")
        store = Store(path)
        try:
            store.verify_schema()
        except StoreError as exc:
            store.close()
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return store

    def _list_campaigns_payload() -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for db_path in sorted(root.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
            store = Store(db_path)
            try:
                store.verify_schema()
                info = store.campaign()
                char = store.character()
                items.append(
                    {
                        "name": db_path.stem,
                        "setting_slug": info.setting_slug,
                        "setting_title": info.setting_title,
                        "char_name": char.name,
                        "location": char.location,
                        "alive": char.alive,
                        "day": info.day,
                        "phase": info.phase,
                    }
                )
            except StoreError:
                continue
            finally:
                store.close()
        return items

    app = FastAPI(title="Vat-Born Solo DM")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(_STATIC_DIR / "index.html")

    @app.get("/manifest.webmanifest")
    def manifest() -> FileResponse:
        return FileResponse(_STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js")
    def service_worker() -> FileResponse:
        return FileResponse(_STATIC_DIR / "sw.js", media_type="application/javascript")

    @app.get("/icon.svg")
    def icon() -> FileResponse:
        return FileResponse(_STATIC_DIR / "icon.svg", media_type="image/svg+xml")

    @app.get("/api/config")
    def api_config() -> dict[str, object]:
        try:
            active_model = DMConfig.from_env(model=default_model, base_url=base_url).model
        except RuntimeError:
            active_model = default_model or os.environ.get("DM_MODEL", "").strip() or "deepseek/deepseek-v4.1-flash"
        settings = [
            {
                "slug": s.slug,
                "title": s.title,
                "tagline": s.tagline,
                "default_name": s.default_name,
                "default_background": s.default_background,
            }
            for s in discover_settings()
        ]
        voice_status = check_voice_status(vcfg)
        voices = list_voices(vcfg) if voice_status["tts"] else [vcfg.tts_voice]
        return {
            "model": active_model,
            "settings": settings,
            "campaigns": _list_campaigns_payload(),
            "voice": {
                "stt_available": voice_status["stt"],
                "tts_available": voice_status["tts"],
                "default_voice": vcfg.tts_voice,
                "voices": voices,
                "tts_backend": vcfg.tts_backend,
            },
        }

    @app.get("/api/campaigns")
    def api_campaigns() -> dict[str, object]:
        return {"campaigns": _list_campaigns_payload()}

    @app.post("/api/campaigns")
    def api_create_campaign(req: CreateCampaignRequest) -> dict[str, object]:
        slug = _slugify(req.campaign)
        path = _campaign_path(slug)
        if path.exists():
            raise HTTPException(status_code=409, detail=f"Campaign '{slug}' already exists.")
        try:
            setting = resolve_setting(req.setting)
        except SettingError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        char_name = req.char_name.strip() or setting.default_name
        char_bg = req.char_background.strip() or setting.default_background
        stats = _parse_stats(req.stats)

        store = Store(path)
        try:
            store.initialize(setting=setting, char_name=char_name, char_background=char_bg, stats=stats)
            backend = _make_backend(req.model)
            session = Session(store=store, backend=backend, dice=session_dice)
            reply, traces = session.run_turn(_OPENING_PROMPT, persist_user_message=False)
            return {
                "campaign": slug,
                "reply": reply,
                "spoken_text": _format_spoken_turn(reply, traces),
                "traces": [{"kind": t.kind, "text": t.text} for t in traces],
                "state": _serialize_state(store),
            }
        except RuntimeError as exc:
            store.close()
            path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            store.close()

    @app.get("/api/campaigns/{name}")
    def api_get_campaign(name: str, *, include_gm: bool = False) -> dict[str, object]:
        store = _open_store(name)
        try:
            return _serialize_state(store, include_gm=include_gm)
        finally:
            store.close()

    @app.post("/api/campaigns/{name}/turn")
    def api_turn(name: str, req: TurnRequest) -> dict[str, object]:
        store = _open_store(name)
        try:
            char = store.character()
            if not char.alive:
                raise HTTPException(status_code=409, detail="Character is dead. Create a new character to continue.")
            try:
                backend = _make_backend(req.model)
                session = Session(store=store, backend=backend, dice=session_dice)
                reply, traces = session.run_turn(req.text.strip())
            except Exception as exc:
                raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc
            return {
                "reply": reply,
                "spoken_text": _format_spoken_turn(reply, traces),
                "traces": [{"kind": t.kind, "text": t.text} for t in traces],
                "state": _serialize_state(store),
            }
        finally:
            store.close()

    @app.post("/api/campaigns/{name}/newchar")
    def api_newchar(name: str, req: NewCharRequest) -> dict[str, object]:
        store = _open_store(name)
        try:
            info = store.campaign()
            try:
                setting = resolve_setting(info.setting_slug)
                gear = list(setting.starting_gear)
                supply = setting.starting_supply
                default_name = setting.default_name
                default_bg = setting.default_background
            except SettingError:
                gear = ["knife", "lantern"]
                supply = 2
                default_name = "Newcomer"
                default_bg = "Survivor"

            store.advance_time(days=2, phase="morning")
            char = store.create_character(
                name=req.char_name.strip() or default_name,
                background=req.char_background.strip() or default_bg,
                stats=_parse_stats(req.stats),
                supply=supply,
                inventory=gear,
            )
            prompt = (
                f"[System: A new character — {char.name} ({char.background}) — enters the persistent world at "
                f"{char.location} on Day {store.campaign().day}. {info.respawn_note} "
                "Frame their arrival briefly (2 paragraphs), reflecting what has changed in the world.]"
            )
            backend = _make_backend(req.model)
            session = Session(store=store, backend=backend, dice=session_dice)
            reply, traces = session.run_turn(prompt, persist_user_message=False)
            return {
                "reply": reply,
                "spoken_text": _format_spoken_turn(reply, traces),
                "traces": [{"kind": t.kind, "text": t.text} for t in traces],
                "state": _serialize_state(store),
            }
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc
        finally:
            store.close()

    @app.post("/api/stt")
    async def api_stt(request: Request) -> dict[str, str]:
        wav_bytes = await request.body()
        if not wav_bytes:
            raise HTTPException(status_code=400, detail="Empty audio payload.")
        try:
            text = transcribe_wav(wav_bytes, vcfg)
        except VoiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"text": text}

    @app.post("/api/tts")
    def api_tts(req: TtsRequest) -> Response:
        try:
            audio_bytes, media_type = synthesize_wav(req.text, vcfg, voice=req.voice)
        except VoiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return Response(content=audio_bytes, media_type=media_type)

    app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")
    return app


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vat-born-web",
        description="Run the Vat-Born mobile-first PWA and voice API.",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default 0.0.0.0 for LAN/phone access)")  # noqa: S104
    parser.add_argument("--port", "-p", type=int, default=8765, help="Port to listen on (default 8765)")
    parser.add_argument("--model", "-m", metavar="MODEL", help="Default LLM model override")
    parser.add_argument("--base-url", metavar="URL", help="OpenAI-compatible base URL override")
    parser.add_argument("--ssl-cert", metavar="PATH", help="Optional TLS certfile (enables HTTPS for iOS mic capture)")
    parser.add_argument("--ssl-key", metavar="PATH", help="Optional TLS keyfile")
    args = parser.parse_args(argv)

    app = create_app(
        default_model=cast("str | None", args.model),
        base_url=cast("str | None", args.base_url),
    )
    uvicorn.run(
        app,
        host=cast("str", args.host),
        port=cast("int", args.port),
        ssl_certfile=cast("str | None", args.ssl_cert),
        ssl_keyfile=cast("str | None", args.ssl_key),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
