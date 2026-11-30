"""DM tool definitions and execution against the SQLite store and un-fudgeable dice.

Visible state changes return `Trace` objects for the player's UI; hidden GM notes, place/NPC secrets, and hidden
clocks never emit player-visible traces.
"""

import json
from dataclasses import dataclass
from typing import cast

from vat_born.dice import Dice, Likelihood, Risk, Stat
from vat_born.store import MAX_SUPPLY, MAX_WOUNDS, Store


@dataclass(frozen=True, slots=True)
class Trace:
    kind: str  # "roll", "oracle", "clock", "clock_full", "sheet", "move", "time", "death"
    text: str


TOOL_SCHEMAS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "roll_check",
            "description": (
                "Roll 2d6 + stat + modifier for any uncertain, risky, or contested PC action. ALWAYS call this BEFORE "
                "narrating the outcome of a risky action. 10+ = Full Hit, 7-9 = Partial Hit (success with a cost or "
                "complication), 6 or less = Miss (hard move, wound, lost supply, or threat clock tick)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "stat": {"type": "string", "enum": ["grit", "cunning", "nerve", "wit"]},
                    "modifier": {
                        "type": "integer",
                        "description": "Situational bonus/penalty (-2 to +2) from gear, positioning, wounds, or prep.",
                    },
                    "risk": {
                        "type": "string",
                        "enum": ["controlled", "standard", "desperate"],
                        "description": "How bad failure will be.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Short phrase describing what the PC is attempting (shown to the player).",
                    },
                },
                "required": ["stat", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "roll_oracle",
            "description": (
                "Ask the solo oracle a yes/no world question when neither you nor the player knows the answer "
                "(e.g. 'Is the door locked?', 'Are raiders camped at the mill?'). Prevents yes-man bias."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "The yes/no question about the world."},
                    "likelihood": {
                        "type": "string",
                        "enum": ["almost_certain", "likely", "even", "unlikely", "small_chance"],
                    },
                    "hidden": {
                        "type": "boolean",
                        "description": "If true, keep this oracle roll behind the GM screen.",
                    },
                },
                "required": ["question", "likelihood"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_character",
            "description": "Update the PC's wounds, supply, inventory, or conditions after a roll or scene.",
            "parameters": {
                "type": "object",
                "properties": {
                    "wounds_delta": {
                        "type": "integer",
                        "description": f"Change in wounds (+1/+2 harm, -1 healing; {MAX_WOUNDS} kills).",
                    },
                    "supply_delta": {
                        "type": "integer",
                        "description": f"Change in supply (0 to {MAX_SUPPLY}; spend -1 to rest, travel, or use stock).",
                    },
                    "add_items": {"type": "array", "items": {"type": "string"}},
                    "remove_items": {"type": "array", "items": {"type": "string"}},
                    "add_conditions": {"type": "array", "items": {"type": "string"}},
                    "remove_conditions": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string", "description": "Short reason for the change."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kill_character",
            "description": (
                "Record the PC's death. Leaves their body and gear at their current location as persistent bones. "
                "Use when wounds hit lethal or an unmistakable deadly consequence kills them."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cause": {"type": "string", "description": "Brief cause of death (e.g. 'mauled by the predator')."},
                },
                "required": ["cause"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_to",
            "description": (
                "Move the PC to a place (creating or updating the place and linking it to where they came from)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "place_name": {"type": "string"},
                    "description": {
                        "type": "string",
                        "description": "Concise 1-2 sentence durable description of the place.",
                    },
                    "connections": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Other places reachable from here.",
                    },
                },
                "required": ["place_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upsert_place",
            "description": (
                "Record or update a place on the map (description, exits, public notes, or hidden GM secrets)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "connections": {"type": "array", "items": {"type": "string"}},
                    "notes": {"type": "string", "description": "Player-visible notes (e.g. 'searched; door jammed')."},
                    "gm_secrets": {"type": "string", "description": "Hidden GM-only truth about this place."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upsert_npc",
            "description": (
                "Create or update an NPC or faction (location, disposition, description, goals, GM secrets)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "location": {"type": "string"},
                    "disposition": {
                        "type": "string",
                        "enum": ["hostile", "wary", "neutral", "friendly", "allied", "dead"],
                    },
                    "description": {"type": "string"},
                    "goals": {"type": "string"},
                    "gm_secrets": {"type": "string", "description": "Hidden GM-only secrets about this NPC."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upsert_clock",
            "description": (
                "Create or replace a Blades-style clock (4, 6, or 8 segments). Use 'threat' for gathering danger and "
                "'progress' for multi-step player projects (shelter, repairs, tracking, persuasion)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "kind": {"type": "string", "enum": ["threat", "progress"]},
                    "segments": {"type": "integer", "description": "Usually 4, 6, or 8."},
                    "filled": {"type": "integer"},
                    "visible": {
                        "type": "boolean",
                        "description": "True if the player knows about this clock; false for hidden GM clocks.",
                    },
                    "description": {"type": "string"},
                },
                "required": ["name", "kind", "segments"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tick_clock",
            "description": "Advance (or reduce) an existing clock by `delta` segments.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "delta": {
                        "type": "integer",
                        "description": "Usually +1 (or +2 on a desperate miss, -1 to set back).",
                    },
                    "reason": {"type": "string"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remove_clock",
            "description": "Remove a completed, resolved, or defunct clock.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_gm_note",
            "description": (
                "Store or update a hidden GM-only note (plot truth, monster whereabouts, secret timers). "
                "Never shown to the player. Pass empty text to delete."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "text": {"type": "string"},
                },
                "required": ["key", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "advance_time",
            "description": "Advance the campaign's day and/or time of day (dawn, morning, afternoon, evening, night).",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "description": "Whole days to add (default 0)."},
                    "phase": {"type": "string", "enum": ["dawn", "morning", "afternoon", "evening", "night"]},
                },
            },
        },
    },
]


def execute_tool(name: str, raw_args: str, store: Store, dice: Dice) -> tuple[str, list[Trace]]:
    """Run one DM tool call, returning `(json_result_for_llm, player_visible_traces)`."""
    try:
        parsed_obj = cast("object", json.loads(raw_args) if raw_args.strip() else {})
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"Invalid JSON arguments: {exc}"}), []
    if not isinstance(parsed_obj, dict):
        return json.dumps({"error": "Tool arguments must be a JSON object"}), []
    args = cast("dict[str, object]", parsed_obj)

    match name:
        case "roll_check":
            return _roll_check(args, store, dice)
        case "roll_oracle":
            return _roll_oracle(args, store, dice)
        case "update_character":
            return _update_character(args, store)
        case "kill_character":
            return _kill_character(args, store)
        case "move_to":
            return _move_to(args, store)
        case "upsert_place":
            return _upsert_place(args, store)
        case "upsert_npc":
            return _upsert_npc(args, store)
        case "upsert_clock":
            return _upsert_clock(args, store)
        case "tick_clock":
            return _tick_clock(args, store)
        case "remove_clock":
            return _remove_clock(args, store)
        case "set_gm_note":
            return _set_gm_note(args, store)
        case "advance_time":
            return _advance_time(args, store)
        case _:
            return json.dumps({"error": f"Unknown tool: {name}"}), []


def _roll_check(args: dict[str, object], store: Store, dice: Dice) -> tuple[str, list[Trace]]:
    stat_raw = _str(args, "stat", "grit").lower()
    try:
        stat = Stat(stat_raw)
    except ValueError:
        return json.dumps({"error": f"Invalid stat {stat_raw!r}; use grit, cunning, nerve, or wit."}), []
    risk_raw = _str(args, "risk", "standard").lower()
    try:
        risk = Risk(risk_raw)
    except ValueError:
        risk = Risk.STANDARD
    modifier = max(-3, min(3, _int(args, "modifier", 0)))
    reason = _str(args, "reason", "action")
    char = store.character()
    stat_val = char.stat_value(stat)
    result = dice.roll_check(stat=stat, stat_value=stat_val, modifier=modifier, risk=risk, reason=reason)

    mod_str = f" {modifier:+d}" if modifier else ""
    summary = (
        f"{stat.value.title()} ({stat_val:+d}{mod_str}) + 2d6 [{result.dice[0]}, {result.dice[1]}] = "
        f"{result.total} -> {result.label} ({risk.value}) — {reason}"
    )
    store.record_event(
        "roll",
        summary,
        {
            "stat": stat.value,
            "dice": list(result.dice),
            "total": result.total,
            "outcome": result.outcome.value,
            "risk": risk.value,
            "reason": reason,
        },
    )
    payload = {
        "stat": stat.value,
        "stat_value": stat_val,
        "modifier": modifier,
        "dice": list(result.dice),
        "total": result.total,
        "outcome": result.outcome.value,
        "label": result.label,
        "risk": risk.value,
        "guidance": _outcome_guidance(result.outcome.value, risk.value),
    }
    return json.dumps(payload), [Trace("roll", summary)]


def _roll_oracle(args: dict[str, object], store: Store, dice: Dice) -> tuple[str, list[Trace]]:
    like_raw = _str(args, "likelihood", "even").lower()
    try:
        likelihood = Likelihood(like_raw)
    except ValueError:
        likelihood = Likelihood.EVEN
    question = _str(args, "question", "")
    hidden = _bool(args, "hidden", default=False)
    res = dice.roll_oracle(likelihood=likelihood, question=question)
    summary = f"Oracle ({likelihood.value}, {res.roll}/{res.threshold}): {res.answer} — {question}"
    if not hidden:
        store.record_event("oracle", summary, {"roll": res.roll, "answer": res.answer, "question": question})
    traces = [] if hidden else [Trace("oracle", summary)]
    payload = {
        "question": question,
        "likelihood": likelihood.value,
        "roll": res.roll,
        "threshold": res.threshold,
        "answer": res.answer,
        "twist": res.twist,
    }
    return json.dumps(payload), traces


def _update_character(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    before = store.character()
    wounds_delta = _int(args, "wounds_delta", 0)
    supply_delta = _int(args, "supply_delta", 0)
    add_items = _str_list(args, "add_items")
    remove_items = _str_list(args, "remove_items")
    add_conditions = _str_list(args, "add_conditions")
    remove_conditions = _str_list(args, "remove_conditions")
    reason = _str(args, "reason", "")

    after = store.update_character(
        wounds_delta=wounds_delta,
        supply_delta=supply_delta,
        add_items=add_items,
        remove_items=remove_items,
        add_conditions=add_conditions,
        remove_conditions=remove_conditions,
    )
    parts: list[str] = []
    if after.wounds != before.wounds:
        delta = after.wounds - before.wounds
        parts.append(f"Wounds {delta:+d} ({after.wounds}/{MAX_WOUNDS} {after.wound_label})")
    if after.supply != before.supply:
        delta = after.supply - before.supply
        parts.append(f"Supply {delta:+d} ({after.supply}/{MAX_SUPPLY})")
    if add_items:
        parts.append("+" + ", ".join(add_items))
    if remove_items:
        parts.append("-" + ", ".join(remove_items))
    if add_conditions:
        parts.append("Condition +" + ", ".join(add_conditions))
    if remove_conditions:
        parts.append("Condition -" + ", ".join(remove_conditions))

    traces: list[Trace] = []
    if parts:
        line = "; ".join(parts) + (f" ({reason})" if reason else "")
        store.record_event("sheet", line)
        traces.append(Trace("sheet", line))
    if before.alive and not after.alive:
        death_line = f"{after.name} died from wounds at {after.location}."
        store.record_event("death", death_line)
        traces.append(Trace("death", death_line))
    return (
        json.dumps(
            {
                "wounds": after.wounds,
                "wound_label": after.wound_label,
                "supply": after.supply,
                "inventory": list(after.inventory),
                "conditions": list(after.conditions),
                "alive": after.alive,
            }
        ),
        traces,
    )


def _kill_character(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    cause = _str(args, "cause", "killed")
    after = store.kill_character(cause)
    text = f"{after.name} is dead ({after.cause_of_death}) at {after.location}. Use /newchar to continue in this world."
    return json.dumps({"alive": False, "cause": after.cause_of_death, "location": after.location}), [
        Trace("death", text)
    ]


def _move_to(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    place_name = _str(args, "place_name", "")
    if not place_name:
        return json.dumps({"error": "place_name is required"}), []
    place = store.move_to(
        place_name=place_name,
        description=_opt_str(args, "description"),
        connections=_str_list(args, "connections") or None,
    )
    store.record_event("move", f"Moved to {place.name}.")
    return (
        json.dumps({"location": place.name, "connections": list(place.connections)}),
        [Trace("move", f"Location -> {place.name}")],
    )


def _upsert_place(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    name = _str(args, "name", "")
    if not name:
        return json.dumps({"error": "name is required"}), []
    place = store.upsert_place(
        name=name,
        description=_opt_str(args, "description"),
        connections=_str_list(args, "connections") or None,
        notes=_opt_str(args, "notes"),
        gm_secrets=_opt_str(args, "gm_secrets"),
    )
    return json.dumps({"place": place.name, "connections": list(place.connections)}), []


def _upsert_npc(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    name = _str(args, "name", "")
    if not name:
        return json.dumps({"error": "name is required"}), []
    npc = store.upsert_npc(
        name=name,
        location=_opt_str(args, "location"),
        disposition=_opt_str(args, "disposition"),
        description=_opt_str(args, "description"),
        goals=_opt_str(args, "goals"),
        gm_secrets=_opt_str(args, "gm_secrets"),
    )
    return json.dumps({"npc": npc.name, "location": npc.location, "disposition": npc.disposition}), []


def _upsert_clock(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    name = _str(args, "name", "")
    if not name:
        return json.dumps({"error": "name is required"}), []
    clock = store.upsert_clock(
        name=name,
        kind=_str(args, "kind", "threat"),
        segments=_int(args, "segments", 6),
        filled=_int(args, "filled", 0),
        visible=_bool(args, "visible", default=True),
        description=_str(args, "description", ""),
    )
    traces: list[Trace] = []
    if clock.visible:
        line = f"Clock [{clock.kind}]: {clock.name} {clock.pips()} ({clock.filled}/{clock.segments})"
        store.record_event("clock", line)
        traces.append(Trace("clock", line))
    return (
        json.dumps(
            {
                "name": clock.name,
                "kind": clock.kind,
                "filled": clock.filled,
                "segments": clock.segments,
                "visible": clock.visible,
                "is_full": clock.is_full,
            }
        ),
        traces,
    )


def _tick_clock(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    name = _str(args, "name", "")
    delta = _int(args, "delta", 1)
    reason = _str(args, "reason", "")
    clock = store.tick_clock(name=name, delta=delta)
    if clock is None:
        return json.dumps({"error": f"Clock not found: {name!r}"}), []
    traces: list[Trace] = []
    if clock.visible:
        suffix = f" — {reason}" if reason else ""
        if clock.is_full:
            line = f"CLOCK FILLED: {clock.name} {clock.pips()} ({clock.filled}/{clock.segments}){suffix}"
            store.record_event("clock_full", line)
            traces.append(Trace("clock_full", line))
        else:
            line = f"Clock {delta:+d}: {clock.name} {clock.pips()} ({clock.filled}/{clock.segments}){suffix}"
            store.record_event("clock", line)
            traces.append(Trace("clock", line))
    payload: dict[str, object] = {
        "name": clock.name,
        "kind": clock.kind,
        "filled": clock.filled,
        "segments": clock.segments,
        "is_full": clock.is_full,
    }
    if clock.is_full:
        payload["alert"] = "CLOCK FILLED — trigger its consequence or completion in the fiction now!"
    return json.dumps(payload), traces


def _remove_clock(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    name = _str(args, "name", "")
    existing = store.get_clock(name)
    removed = store.remove_clock(name)
    if not removed:
        return json.dumps({"error": f"Clock not found: {name!r}"}), []
    traces = [Trace("clock", f"Clock cleared: {existing.name}")] if existing and existing.visible else []
    return json.dumps({"removed": name}), traces


def _set_gm_note(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    key = _str(args, "key", "")
    text = _str(args, "text", "")
    if not key:
        return json.dumps({"error": "key is required"}), []
    store.set_gm_note(key, text)
    return json.dumps({"saved": key}), []


def _advance_time(args: dict[str, object], store: Store) -> tuple[str, list[Trace]]:
    days = _int(args, "days", 0)
    phase = _opt_str(args, "phase")
    day, new_phase = store.advance_time(days=days, phase=phase)
    line = f"Day {day}, {new_phase}"
    store.record_event("time", line)
    return json.dumps({"day": day, "phase": new_phase}), [Trace("time", line)]


def _outcome_guidance(outcome: str, risk: str) -> str:
    if outcome == "full_hit":
        return "Clean success; the PC achieves their intent without suffering a cost."
    if outcome == "partial_hit":
        if risk == "desperate":
            return "Success at serious cost: inflict a wound, burn supply, or tick a threat clock +1/+2."
        return "Success with a complication: reduced effect, hard bargain, supply spent, or threat clock +1."
    if risk == "desperate":
        return "Hard miss! Inflict real harm (wound +1/+2), lose gear/position, or tick a threat clock +2."
    if risk == "controlled":
        return "Soft miss: the approach stalls, costs time/supply, or puts them in a worse spot."
    return "Miss! Make a real DM move: wound, lost supply, bad position, or tick a threat clock +1."


def _str(args: dict[str, object], key: str, default: str) -> str:
    val = args.get(key)
    return val.strip() if isinstance(val, str) else default


def _opt_str(args: dict[str, object], key: str) -> str | None:
    val = args.get(key)
    return val if isinstance(val, str) else None


def _int(args: dict[str, object], key: str, default: int) -> int:
    val = args.get(key)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return default


def _bool(args: dict[str, object], key: str, *, default: bool) -> bool:
    val = args.get(key)
    return val if isinstance(val, bool) else default


def _str_list(args: dict[str, object], key: str) -> list[str]:
    val = args.get(key)
    if not isinstance(val, list):
        return []
    return [item.strip() for item in cast("list[object]", val) if isinstance(item, str) and item.strip()]
