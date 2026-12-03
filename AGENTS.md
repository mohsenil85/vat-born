# Vat-Born — agent guide

A thin-harness solo tabletop RPG where an LLM acts as the Dungeon Master over an OpenAI-compatible tool-calling API,
backed by SQLite state, un-fudgeable PbtA/Blades-lite dice, and editable Markdown setting prompts.

*(The earlier deterministic roguelike engine build, M0–M5, is archived on branch `archive/vat-born-engine` and tag
`archive-vat-born-engine`.)*

## Commands

Everything goes through `uv` (Python 3.14):

```sh
uv sync
uv run ruff check --fix && uv run ruff format && uv run basedpyright
uv run pytest
```

## Layout

- `settings/*.md`: Setting prompts with `+++` TOML frontmatter (starting place, gear, clocks, hidden GM notes) and a
  Markdown setting brief.
- `src/vat_born/settings.py`: Discovers and validates `settings/*.md`.
- `src/vat_born/dice.py`: `2d6 + stat + mod` checks (`10+` full hit, `7–9` partial hit, `≤6` miss) and yes/no solo
  oracle.
- `src/vat_born/store.py`: SQLite campaign persistence (character, clocks, places, NPCs, hidden GM notes, graves/bones,
  event log, chat history).
- `src/vat_born/tools.py`: OpenAI tool schemas and execution; enforces that hidden GM notes, place/NPC secrets, and
  hidden clocks never leak to player-visible traces.
- `src/vat_born/dm.py`: System prompt builder, live world snapshot, and OpenAI-compatible tool-calling loop.
- `src/vat_born/cli.py`: Rich terminal REPL, campaign/setting picker, and instant `/status`, `/clocks`, `/map`, `/npcs`,
  `/log`, `/newchar`, `/gm` commands.
- `src/vat_born/voice.py`: Zero-dependency Wyoming TCP client for local P4 Whisper STT (`:10300`) and Kokoro TTS
  (`:10210`), plus optional OpenAI TTS fallback.
- `src/vat_born/web.py` & `src/vat_born/static/`: FastAPI server and mobile-first installable PWA sharing the same
  SQLite campaign directory as the CLI.
- `tests/test_harness.py` & `tests/test_web.py`: Fast model-free pytest coverage using scripted fake chat backends.

## Conventions

- Keep it light and playable. Don't rebuild heavy tick-by-tick simulation loops; clocks and honest rolls do the work.
- Python 3.14 idioms (`X | None`, builtin generics, frozen `@dataclass(slots=True)`, `StrEnum`).
- Keep `ruff check`, `ruff format --check`, `basedpyright`, and `pytest` passing cleanly before committing (the
  `.githooks/pre-commit` hook enforces all four).
