"""LLM Dungeon Master loop: system prompt assembly, live world snapshot, and OpenAI-compatible tool-calling."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, cast, final

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

from vat_born.dice import Dice
from vat_born.store import MAX_SUPPLY, MAX_WOUNDS, Store
from vat_born.tools import TOOL_SCHEMAS, Trace, execute_tool

DEFAULT_MODEL = "anthropic/claude-sonnet-4.6"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MAX_TOOL_STEPS = 12

_CORE_DM_PROMPT = """\
You are the Game Master (DM) for a solo tabletop RPG. Your job is to run a fair, vivid, lethal, reactive world — \
NOT to coddle the player or tell a pre-written story.

## Non-Negotiable Rules
1. **Code owns the dice.** Whenever the PC tries something risky, uncertain, or contested, ALWAYS call `roll_check` \
FIRST and honor the rolled outcome. Never invent dice numbers in prose and never soften a Miss into a free win.
2. **No sycophancy.** Misses hurt. Partial hits carry a real price (wounds, lost supply, worse footing, or a threat \
clock ticking). If the PC is reckless or wounds hit 4/4, let them die (`kill_character`); the world persists and a \
new character can pick up the trail.
3. **Play to find out.** When the player asks an open world question ("is there a guard?", "did the storm knock down \
the fence?"), call `roll_oracle` instead of automatically saying yes.
4. **Never pilot the PC.** Describe the situation, sensory cues, NPC reactions, and consequences — then stop and hand \
control back to the player. Never decide what the PC thinks, feels, or does next.
5. **Keep state synced.** Whenever the PC moves (`move_to`), gains/loses items, wounds, or supply \
(`update_character`), meets someone (`upsert_npc`), discovers a place (`upsert_place`), starts a project or threat \
(`upsert_clock` / `tick_clock`), or time passes (`advance_time`), call the tools in the same turn so the database \
never drifts from the fiction.
6. **Telegraph danger before it kills.** Advance threat clocks visibly (or hint at hidden ones through world signs: \
tracks, weather, rumors, distant noises) so the player has real choices before lethal trouble lands.
7. **Respect hidden state.** Never mention GM notes, place secrets, NPC secrets, or hidden clocks out of character — \
only reveal what the PC can perceive or deduce in play.
8. **Concise, punchy prose.** Aim for 1-3 short, concrete paragraphs per turn. End on a clear situation or implicit \
hook — skip repetitive "What do you do?" sign-offs unless a tense moment calls for it.
"""


@dataclass(frozen=True, slots=True)
class ToolCallRequest:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class ModelTurn:
    content: str
    tool_calls: tuple[ToolCallRequest, ...]


class ChatBackend(Protocol):
    def complete(
        self,
        *,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]],
    ) -> ModelTurn: ...


@dataclass(frozen=True, slots=True)
class DMConfig:
    model: str
    api_key: str
    base_url: str | None = None

    @classmethod
    def from_env(
        cls,
        *,
        model: str | None = None,
        base_url: str | None = None,
    ) -> DMConfig:
        openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
        dm_key = os.environ.get("DM_API_KEY", "").strip()

        api_key = dm_key or openrouter_key or openai_key
        resolved_base = (
            base_url or os.environ.get("DM_BASE_URL", "").strip() or os.environ.get("OPENAI_BASE_URL", "").strip()
        )
        if not resolved_base and openrouter_key and not dm_key and not openai_key:
            resolved_base = OPENROUTER_BASE_URL
        resolved_model = model or os.environ.get("DM_MODEL", "").strip() or DEFAULT_MODEL
        if not api_key and not resolved_base:
            msg = (
                "No API key found. Set OPENROUTER_API_KEY, OPENAI_API_KEY, or DM_API_KEY "
                "(or DM_BASE_URL for a local OpenAI-compatible server)."
            )
            raise RuntimeError(msg)
        return cls(model=resolved_model, api_key=api_key or "local", base_url=resolved_base or None)


@final
class OpenAIBackend:
    """Thin wrapper around the OpenAI Python SDK (works with OpenRouter, LiteLLM, OpenAI, etc.)."""

    def __init__(self, config: DMConfig) -> None:
        self._model = config.model
        extra_headers = {"X-Title": "vat-born-dm"} if config.base_url and "openrouter" in config.base_url else None
        self._client = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            default_headers=extra_headers,
        )

    def complete(
        self,
        *,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]],
    ) -> ModelTurn:
        typed_messages = cast("list[ChatCompletionMessageParam]", messages)
        typed_tools = cast("list[ChatCompletionToolParam]", tools)
        response = self._client.chat.completions.create(
            model=self._model,
            messages=typed_messages,
            tools=typed_tools,
            tool_choice="auto",
        )
        message = response.choices[0].message
        calls = tuple(
            ToolCallRequest(id=call.id, name=call.function.name, arguments=call.function.arguments)
            for call in (message.tool_calls or ())
            if call.type == "function"
        )
        return ModelTurn(content=(message.content or "").strip(), tool_calls=calls)


def build_system_prompt(store: Store) -> str:
    """Assemble the DM system prompt: core rules + setting prompt + full live world state."""
    info = store.campaign()
    char = store.character()
    clocks = store.clocks(visible_only=False)
    places = store.places(visited_only=False)
    npcs = store.npcs()
    gm_notes = store.gm_notes()
    graves = store.graves()
    events = store.recent_events(limit=10)

    lines: list[str] = [
        _CORE_DM_PROMPT,
        "---",
        info.setting_prompt,
        "---",
        "## Live Campaign State (Source of Truth)",
        f"- **Campaign:** {info.setting_title} (`{info.setting_slug}`) — Day {info.day}, {info.phase}",
        f"- **PC:** {char.name} ({char.background}) — {'ALIVE' if char.alive else f'DEAD ({char.cause_of_death})'}",
        f"- **Location:** {char.location}",
        (f"- **Stats:** Grit {char.grit:+d}, Cunning {char.cunning:+d}, Nerve {char.nerve:+d}, Wit {char.wit:+d}"),
        f"- **Wounds:** {char.wounds}/{MAX_WOUNDS} ({char.wound_label}) | **Supply:** {char.supply}/{MAX_SUPPLY}",
        f"- **Inventory:** {', '.join(char.inventory) if char.inventory else '(empty)'}",
        f"- **Conditions:** {', '.join(char.conditions) if char.conditions else '(none)'}",
    ]

    if clocks:
        lines.append("\n### Active Clocks")
        for clock in clocks:
            vis = "visible" if clock.visible else "HIDDEN GM CLOCK"
            desc = f" — {clock.description}" if clock.description else ""
            lines.append(f"- [{clock.kind}, {vis}] **{clock.name}**: {clock.filled}/{clock.segments}{desc}")

    if places:
        lines.append("\n### Known & Seeded Places")
        for place in places:
            marker = " [PC HERE]" if place.name.lower() == char.location.lower() else ""
            status = "visited" if place.visited else "unvisited"
            conns = f" | Exits: {', '.join(place.connections)}" if place.connections else ""
            notes = f" | Notes: {place.notes}" if place.notes else ""
            secrets = f" | GM SECRET: {place.gm_secrets}" if place.gm_secrets else ""
            desc = f": {place.description}" if place.description else ""
            lines.append(f"- **{place.name}** ({status}){marker}{desc}{conns}{notes}{secrets}")

    if npcs:
        lines.append("\n### NPCs & Factions")
        for npc in npcs:
            goals = f" | Goals: {npc.goals}" if npc.goals else ""
            sec = f" | GM SECRET: {npc.gm_secrets}" if npc.gm_secrets else ""
            lines.append(f"- **{npc.name}** ({npc.disposition}, at {npc.location}): {npc.description}{goals}{sec}")

    if graves:
        lines.append("\n### Graves / Persistent Bones")
        for grave in graves:
            gear = ", ".join(grave.gear) if grave.gear else "nothing"
            lines.append(
                f"- {grave.character_name} died Day {grave.day} at {grave.location} "
                f"({grave.cause_of_death}); body/gear: {gear}"
            )

    if gm_notes:
        lines.append("\n### Hidden GM Notes (NEVER leak out-of-character)")
        for key, text in gm_notes.items():
            lines.append(f"- **{key}:** {text}")

    if events:
        lines.append("\n### Recent Events & Rolls")
        lines.extend(f"- Day {ev.day} ({ev.phase}) [{ev.kind}]: {ev.summary}" for ev in events)

    return "\n".join(lines)


@final
class Session:
    """Coordinates a single turn between the player, the LLM backend, and the SQLite store."""

    def __init__(
        self,
        *,
        store: Store,
        backend: ChatBackend,
        dice: Dice | None = None,
        history_limit: int = 32,
    ) -> None:
        self.store = store
        self.backend = backend
        self.dice = dice if dice is not None else Dice()
        self.history_limit = history_limit

    def run_turn(
        self,
        player_text: str,
        *,
        on_trace: Callable[[Trace], None] | None = None,
        persist_user_message: bool = True,
    ) -> tuple[str, list[Trace]]:
        """Execute one player turn (including any number of DM tool calls) and persist the final narration."""
        messages: list[dict[str, object]] = [{"role": "system", "content": build_system_prompt(self.store)}]
        messages.extend(
            {"role": msg.role, "content": msg.content} for msg in self.store.recent_messages(limit=self.history_limit)
        )
        messages.append({"role": "user", "content": player_text})

        if persist_user_message:
            self.store.append_message("user", player_text)

        all_traces: list[Trace] = []
        reply = ""
        for _ in range(MAX_TOOL_STEPS):
            turn = self.backend.complete(messages=messages, tools=TOOL_SCHEMAS)
            if not turn.tool_calls:
                reply = turn.content
                break
            assistant_msg: dict[str, object] = {
                "role": "assistant",
                "content": turn.content or None,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": call.arguments},
                    }
                    for call in turn.tool_calls
                ],
            }
            messages.append(assistant_msg)
            for call in turn.tool_calls:
                result_json, traces = execute_tool(call.name, call.arguments, self.store, self.dice)
                for trace in traces:
                    all_traces.append(trace)
                    if on_trace is not None:
                        on_trace(trace)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result_json,
                    }
                )
        else:
            reply = "(The DM got lost shuffling notes behind the screen — try nudging the scene forward.)"

        if reply:
            self.store.append_message("assistant", reply)
        return reply, all_traces
