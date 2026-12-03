# Vat-Born (Thin-Harness Solo LLM DM)

A lightweight terminal harness for playing solo tabletop RPGs with an LLM as the Dungeon Master.

Code owns only the three things plain-chat LLM DMs struggle with:
- **Un-fudgeable dice & solo oracle** — `2d6 + stat + mod` (PbtA / Blades-lite: 10+ Full Hit, 7–9 Partial Hit with a
  cost, 6− Miss) plus an Ironsworn-style yes/no oracle.
- **Persistent SQLite state** — character sheet (stats, wounds, supply, inventory, conditions), visited places & exits,
  NPCs/factions, hidden GM notes, chat history, and permadeath graves/bones.
- **Blades-style clocks** — visible and hidden 4–8 segment threat & progress clocks that force real pacing and
  telegraphed danger.

The LLM owns everything else: framing scenes, adjudicating any creative player action, running NPCs, and narrating.

*(The earlier deterministic roguelike engine build, M0–M5, is archived on branch `archive/vat-born-engine` and tag
`archive-vat-born-engine`.)*

## Bundled settings (`settings/`)

Each setting is a plain Markdown file with `+++` TOML frontmatter — easy to edit or add your own:
- `frontier-osr` — **The Grey Marches** (classic frontier D&D / OSR: border town, drowned barrows, factions)
- `castaway` — **Wreck of the *Salt Petrel*** (Robinson Crusoe castaway survival on an uncharted island)
- `vat-born` — **Vat-Born** (gritty colony ship, clone vats, failing air recycler, stalking predator, scavengers)

## Setup & playing

Requires [uv](https://docs.astral.sh/uv/) (Python 3.14) and an OpenAI-compatible API key (OpenRouter, OpenAI, or local
LiteLLM).

```sh
uv sync

# OpenRouter (auto-uses https://openrouter.ai/api/v1):
export OPENROUTER_API_KEY="sk-or-..."
export DM_MODEL="deepseek/deepseek-v4.1-flash"   # default; or any model slug

# Or any OpenAI-compatible endpoint (e.g. local LiteLLM):
# export DM_BASE_URL="http://localhost:4000/v1"
# export DM_API_KEY="..."
# export DM_MODEL="..."

uv run vat-born                      # resume last campaign, or start a new one
uv run vat-born --new -s castaway    # start a new Castaway campaign
uv run vat-born --list-settings      # see available settings
uv run vat-born --list-campaigns     # see saved campaigns
uv run vat-born-web                  # launch mobile-first PWA on http://0.0.0.0:8765
```

### Mobile PWA & local voice (`vat-born-web`)

`uv run vat-born-web` serves an installable mobile-first PWA (Add to Home Screen on iOS/Android) sharing the exact same
SQLite campaign files as the terminal REPL, with live segmented clocks, a slide-up Sheet/Clocks/Map/People drawer, and
voice wired to your local P4 Wyoming services:

- **STT:** `wyoming-faster-whisper` on `VOICE_HOST:10300` (default `192.168.1.46:10300`)
- **TTS:** `wyoming-kokoro` on `VOICE_HOST:10210` (default `192.168.1.46:10210`, voice `bm_george`), or set
  `TTS_BACKEND=openai` with `OPENAI_API_KEY` for `gpt-4o-mini-tts`.
- **iOS mic note:** Safari requires HTTPS for browser mic capture on LAN IPs (pass `--ssl-cert` / `--ssl-key`, put it
  behind Caddy/Tailscale HTTPS, or use iPhone's built-in keyboard dictation mic over plain HTTP).

### Native iOS Driving App (`ios/VatBornDM.xcodeproj`)

A thin native SwiftUI app talking to `vat-born-web` for eyes-free driving over CarPlay Bluetooth / AirPods:

- Background-safe `AVAudioSession` (works locked and over car Bluetooth HFP/A2DP; plain LAN/Tailscale HTTP allowed).
- Hands-free auto-listen loop with silence-detection VAD and audio chimes, plus steering-wheel / AirPods Play-Pause
  barge-in (`MPRemoteCommandCenter`) and Lock Screen / dashboard Now Playing vitals.
- Reads dice rolls and clock ticks aloud before DM narration (`spoken_text`).
- Open `ios/VatBornDM.xcodeproj` in Xcode (regenerate anytime with `cd ios && xcodegen generate`), select your Apple ID
  under **Signing & Capabilities**, connect your iPhone, and hit Run.

Campaigns are saved as SQLite files in `$XDG_DATA_HOME/vat-born/campaigns/` (default
`~/.local/share/vat-born/campaigns/`).

### In-game slash commands

- `/status` (`/s`) — character sheet, stats, wounds, supply, inventory
- `/clocks` (`/c`) — active visible threat & progress clocks
- `/map` (`/m`) — visited places, exits, notes, and fallen characters
- `/npcs` (`/n`) — known NPCs & dispositions
- `/log` — recent dice rolls and events
- `/newchar` — roll a new character into the same persistent world (keeping clocks & previous character's bones)
- `/gm` — peek behind the GM screen (hidden clocks & GM notes)
- `/help`, `/quit`

## Development

```sh
uv run ruff check --fix && uv run ruff format && uv run basedpyright
uv run pytest
```
