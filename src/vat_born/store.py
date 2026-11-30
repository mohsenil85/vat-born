"""SQLite campaign persistence: character sheet, clocks, places, NPCs, graves, hidden GM notes, and chat history."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast, final

from vat_born.dice import Stat
from vat_born.settings import Setting

SCHEMA_VERSION = 1

PHASES = ("dawn", "morning", "afternoon", "evening", "night")
MAX_WOUNDS = 4
MAX_SUPPLY = 5

_SCHEMA = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE campaign (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    setting_slug TEXT NOT NULL,
    setting_title TEXT NOT NULL,
    setting_prompt TEXT NOT NULL,
    respawn_note TEXT NOT NULL,
    starting_place TEXT NOT NULL,
    day INTEGER NOT NULL,
    phase TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    background TEXT NOT NULL,
    location TEXT NOT NULL,
    grit INTEGER NOT NULL,
    cunning INTEGER NOT NULL,
    nerve INTEGER NOT NULL,
    wit INTEGER NOT NULL,
    wounds INTEGER NOT NULL,
    supply INTEGER NOT NULL,
    inventory_json TEXT NOT NULL,
    conditions_json TEXT NOT NULL,
    alive INTEGER NOT NULL,
    cause_of_death TEXT NOT NULL DEFAULT ''
) STRICT;

CREATE TABLE clocks (
    name TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('threat', 'progress')),
    filled INTEGER NOT NULL,
    segments INTEGER NOT NULL,
    visible INTEGER NOT NULL,
    description TEXT NOT NULL
) STRICT;

CREATE TABLE places (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    connections_json TEXT NOT NULL,
    visited INTEGER NOT NULL,
    notes TEXT NOT NULL,
    gm_secrets TEXT NOT NULL
) STRICT;

CREATE TABLE npcs (
    name TEXT PRIMARY KEY,
    location TEXT NOT NULL,
    disposition TEXT NOT NULL,
    description TEXT NOT NULL,
    goals TEXT NOT NULL,
    gm_secrets TEXT NOT NULL
) STRICT;

CREATE TABLE gm_notes (
    key TEXT PRIMARY KEY,
    text TEXT NOT NULL
) STRICT;

CREATE TABLE graves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_name TEXT NOT NULL,
    location TEXT NOT NULL,
    cause_of_death TEXT NOT NULL,
    day INTEGER NOT NULL,
    gear_json TEXT NOT NULL
) STRICT;

CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day INTEGER NOT NULL,
    phase TEXT NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    detail_json TEXT NOT NULL
) STRICT;

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;
"""


class StoreError(RuntimeError):
    """Raised when a campaign database cannot be opened or violates invariants."""


@dataclass(frozen=True, slots=True)
class CampaignInfo:
    setting_slug: str
    setting_title: str
    setting_prompt: str
    respawn_note: str
    starting_place: str
    day: int
    phase: str


@dataclass(frozen=True, slots=True)
class Character:
    id: int
    name: str
    background: str
    location: str
    grit: int
    cunning: int
    nerve: int
    wit: int
    wounds: int
    supply: int
    inventory: tuple[str, ...]
    conditions: tuple[str, ...]
    alive: bool
    cause_of_death: str

    def stat_value(self, stat: Stat) -> int:
        match stat:
            case Stat.GRIT:
                return self.grit
            case Stat.CUNNING:
                return self.cunning
            case Stat.NERVE:
                return self.nerve
            case Stat.WIT:
                return self.wit

    @property
    def wound_label(self) -> str:
        labels = ("Unhurt", "Bruised", "Wounded", "Badly Wounded", "Dead")
        return labels[max(0, min(self.wounds, MAX_WOUNDS))]


@dataclass(frozen=True, slots=True)
class Clock:
    name: str
    kind: str
    filled: int
    segments: int
    visible: bool
    description: str

    @property
    def is_full(self) -> bool:
        return self.filled >= self.segments

    def pips(self) -> str:
        done = min(self.filled, self.segments)
        return "●" * done + "○" * (self.segments - done)


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    description: str
    connections: tuple[str, ...]
    visited: bool
    notes: str
    gm_secrets: str


@dataclass(frozen=True, slots=True)
class Npc:
    name: str
    location: str
    disposition: str
    description: str
    goals: str
    gm_secrets: str


@dataclass(frozen=True, slots=True)
class Grave:
    id: int
    character_name: str
    location: str
    cause_of_death: str
    day: int
    gear: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EventRecord:
    id: int
    day: int
    phase: str
    kind: str
    summary: str


@dataclass(frozen=True, slots=True)
class ChatMessage:
    id: int
    role: str
    content: str


@final
class Store:
    """Thin SQLite wrapper for one campaign file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")

    def close(self) -> None:
        self._conn.close()

    def is_initialized(self) -> bool:
        row = cast(
            "tuple[str] | None",
            self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone(),
        )
        return row is not None

    def verify_schema(self) -> None:
        if not self.is_initialized():
            raise StoreError(f"{self.path}: not an initialized campaign database")
        row = cast(
            "tuple[str] | None",
            self._conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone(),
        )
        if row is None or row[0] != str(SCHEMA_VERSION):
            found = row[0] if row else "unknown"
            raise StoreError(f"{self.path}: unsupported schema version {found} (expected {SCHEMA_VERSION})")

    def initialize(
        self,
        *,
        setting: Setting,
        char_name: str,
        char_background: str,
        stats: dict[Stat, int],
    ) -> None:
        if self.is_initialized():
            raise StoreError(f"{self.path}: campaign already exists")
        now = _now_iso()
        with self._conn:
            self._conn.executescript(_SCHEMA)
            self._conn.execute("INSERT INTO meta (key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
            self._conn.execute(
                """
                INSERT INTO campaign (
                    id, setting_slug, setting_title, setting_prompt, respawn_note,
                    starting_place, day, phase, created_at
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    setting.slug,
                    setting.title,
                    setting.prompt,
                    setting.respawn_note,
                    setting.starting_place,
                    setting.starting_day,
                    setting.starting_phase,
                    now,
                ),
            )
            self._conn.execute(
                """
                INSERT INTO places (name, description, connections_json, visited, notes, gm_secrets)
                VALUES (?, ?, ?, 1, '', '')
                """,
                (
                    setting.starting_place,
                    setting.starting_place_description,
                    json.dumps(list(setting.starting_connections)),
                ),
            )
            for conn_name in setting.starting_connections:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO places (name, description, connections_json, visited, notes, gm_secrets)
                    VALUES (?, '', ?, 0, '', '')
                    """,
                    (conn_name, json.dumps([setting.starting_place])),
                )
            for clock in setting.starting_clocks:
                self._conn.execute(
                    """
                    INSERT INTO clocks (name, kind, filled, segments, visible, description)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (clock.name, clock.kind, clock.filled, clock.segments, int(clock.visible), clock.description),
                )
            for note in setting.starting_gm_notes:
                self._conn.execute(
                    "INSERT INTO gm_notes (key, text) VALUES (?, ?)",
                    (note.key, note.text),
                )
            self._insert_character(
                name=char_name,
                background=char_background,
                location=setting.starting_place,
                stats=stats,
                supply=setting.starting_supply,
                inventory=list(setting.starting_gear),
            )

    def create_character(
        self,
        *,
        name: str,
        background: str,
        stats: dict[Stat, int],
        supply: int,
        inventory: list[str],
        location: str | None = None,
    ) -> Character:
        info = self.campaign()
        loc = location if location is not None else info.starting_place
        with self._conn:
            char_id = self._insert_character(
                name=name,
                background=background,
                location=loc,
                stats=stats,
                supply=supply,
                inventory=inventory,
            )
            self.record_event("new_character", f"{name} enters play at {loc}.", {"character_id": char_id})
        return self.character()

    def _insert_character(
        self,
        *,
        name: str,
        background: str,
        location: str,
        stats: dict[Stat, int],
        supply: int,
        inventory: list[str],
    ) -> int:
        cursor = self._conn.execute(
            """
            INSERT INTO characters (
                name, background, location, grit, cunning, nerve, wit,
                wounds, supply, inventory_json, conditions_json, alive, cause_of_death
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '[]', 1, '')
            """,
            (
                name,
                background,
                location,
                stats[Stat.GRIT],
                stats[Stat.CUNNING],
                stats[Stat.NERVE],
                stats[Stat.WIT],
                max(0, min(supply, MAX_SUPPLY)),
                json.dumps(inventory),
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def campaign(self) -> CampaignInfo:
        row = cast(
            "tuple[str, str, str, str, str, int, str] | None",
            self._conn.execute(
                """
                SELECT setting_slug, setting_title, setting_prompt, respawn_note, starting_place, day, phase
                FROM campaign WHERE id = 1
                """
            ).fetchone(),
        )
        if row is None:
            raise StoreError("Campaign row missing")
        return CampaignInfo(*row)

    def character(self) -> Character:
        row = cast(
            "tuple[int, str, str, str, int, int, int, int, int, int, str, str, int, str] | None",
            self._conn.execute(
                """
                SELECT id, name, background, location, grit, cunning, nerve, wit,
                       wounds, supply, inventory_json, conditions_json, alive, cause_of_death
                FROM characters ORDER BY id DESC LIMIT 1
                """
            ).fetchone(),
        )
        if row is None:
            raise StoreError("No character found in campaign")
        return Character(
            id=row[0],
            name=row[1],
            background=row[2],
            location=row[3],
            grit=row[4],
            cunning=row[5],
            nerve=row[6],
            wit=row[7],
            wounds=row[8],
            supply=row[9],
            inventory=_load_str_tuple(row[10]),
            conditions=_load_str_tuple(row[11]),
            alive=bool(row[12]),
            cause_of_death=row[13],
        )

    def update_character(
        self,
        *,
        wounds_delta: int = 0,
        supply_delta: int = 0,
        add_items: list[str] | None = None,
        remove_items: list[str] | None = None,
        add_conditions: list[str] | None = None,
        remove_conditions: list[str] | None = None,
    ) -> Character:
        char = self.character()
        new_wounds = max(0, min(MAX_WOUNDS, char.wounds + wounds_delta))
        new_supply = max(0, min(MAX_SUPPLY, char.supply + supply_delta))
        inv = list(char.inventory)
        for item in add_items or ():
            clean = item.strip()
            if clean:
                inv.append(clean)
        for item in remove_items or ():
            _remove_case_insensitive(inv, item)
        conds = list(char.conditions)
        for cond in add_conditions or ():
            clean = cond.strip()
            if clean and not any(existing.lower() == clean.lower() for existing in conds):
                conds.append(clean)
        for cond in remove_conditions or ():
            _remove_case_insensitive(conds, cond)
        alive = char.alive and new_wounds < MAX_WOUNDS
        cause = char.cause_of_death
        with self._conn:
            self._conn.execute(
                """
                UPDATE characters
                SET wounds = ?, supply = ?, inventory_json = ?, conditions_json = ?, alive = ?, cause_of_death = ?
                WHERE id = ?
                """,
                (new_wounds, new_supply, json.dumps(inv), json.dumps(conds), int(alive), cause, char.id),
            )
            if char.alive and not alive:
                self._record_grave(char.name, char.location, "succumbed to wounds", inv)
        return self.character()

    def kill_character(self, cause: str) -> Character:
        char = self.character()
        if not char.alive:
            return char
        with self._conn:
            self._conn.execute(
                "UPDATE characters SET alive = 0, wounds = ?, cause_of_death = ? WHERE id = ?",
                (MAX_WOUNDS, cause.strip(), char.id),
            )
            self._record_grave(char.name, char.location, cause.strip(), list(char.inventory))
            self.record_event("death", f"{char.name} died at {char.location}: {cause.strip()}.", {"cause": cause})
        return self.character()

    def _record_grave(self, name: str, location: str, cause: str, gear: list[str]) -> None:
        info = self.campaign()
        self._conn.execute(
            "INSERT INTO graves (character_name, location, cause_of_death, day, gear_json) VALUES (?, ?, ?, ?, ?)",
            (name, location, cause, info.day, json.dumps(gear)),
        )

    def advance_time(self, *, days: int = 0, phase: str | None = None) -> tuple[int, str]:
        info = self.campaign()
        new_day = max(1, info.day + days)
        if phase is not None and phase.lower() in PHASES:
            new_phase = phase.lower()
        elif days == 0:
            idx = PHASES.index(info.phase) if info.phase in PHASES else 0
            next_idx = (idx + 1) % len(PHASES)
            if next_idx == 0:
                new_day += 1
            new_phase = PHASES[next_idx]
        else:
            new_phase = info.phase
        with self._conn:
            self._conn.execute("UPDATE campaign SET day = ?, phase = ? WHERE id = 1", (new_day, new_phase))
        return new_day, new_phase

    def move_to(
        self,
        *,
        place_name: str,
        description: str | None = None,
        connections: list[str] | None = None,
    ) -> Place:
        char = self.character()
        prev_loc = char.location
        target = place_name.strip()
        existing = self.get_place(target)
        merged_conns = list(existing.connections) if existing else []
        if prev_loc and prev_loc.lower() != target.lower():
            _add_unique_ci(merged_conns, prev_loc)
        for conn in connections or ():
            if conn.strip():
                _add_unique_ci(merged_conns, conn.strip())
        fallback_desc = existing.description if existing else ""
        final_desc = description.strip() if description and description.strip() else fallback_desc
        notes = existing.notes if existing else ""
        secrets = existing.gm_secrets if existing else ""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO places (name, description, connections_json, visited, notes, gm_secrets)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    description = excluded.description,
                    connections_json = excluded.connections_json,
                    visited = 1
                """,
                (target, final_desc, json.dumps(merged_conns), notes, secrets),
            )
            # Ensure reverse link on the departure place too.
            if prev_loc and prev_loc.lower() != target.lower():
                prev_place = self.get_place(prev_loc)
                if prev_place is not None:
                    prev_conns = list(prev_place.connections)
                    _add_unique_ci(prev_conns, target)
                    self._conn.execute(
                        "UPDATE places SET connections_json = ? WHERE name = ?",
                        (json.dumps(prev_conns), prev_place.name),
                    )
            self._conn.execute("UPDATE characters SET location = ? WHERE id = ?", (target, char.id))
        place = self.get_place(target)
        assert place is not None
        return place

    def upsert_place(
        self,
        *,
        name: str,
        description: str | None = None,
        connections: list[str] | None = None,
        notes: str | None = None,
        gm_secrets: str | None = None,
        visited: bool | None = None,
    ) -> Place:
        clean = name.strip()
        existing = self.get_place(clean)
        final_desc = description.strip() if description is not None else (existing.description if existing else "")
        conns = list(existing.connections) if existing else []
        for conn in connections or ():
            if conn.strip():
                _add_unique_ci(conns, conn.strip())
        final_notes = notes.strip() if notes is not None else (existing.notes if existing else "")
        final_secrets = gm_secrets.strip() if gm_secrets is not None else (existing.gm_secrets if existing else "")
        final_visited = visited if visited is not None else (existing.visited if existing else False)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO places (name, description, connections_json, visited, notes, gm_secrets)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    description = excluded.description,
                    connections_json = excluded.connections_json,
                    visited = excluded.visited,
                    notes = excluded.notes,
                    gm_secrets = excluded.gm_secrets
                """,
                (clean, final_desc, json.dumps(conns), int(final_visited), final_notes, final_secrets),
            )
        place = self.get_place(clean)
        assert place is not None
        return place

    def get_place(self, name: str) -> Place | None:
        row = cast(
            "tuple[str, str, str, int, str, str] | None",
            self._conn.execute(
                "SELECT name, description, connections_json, visited, notes, gm_secrets "
                "FROM places WHERE lower(name) = lower(?)",
                (name.strip(),),
            ).fetchone(),
        )
        if row is None:
            return None
        return Place(row[0], row[1], _load_str_tuple(row[2]), bool(row[3]), row[4], row[5])

    def places(self, *, visited_only: bool = False) -> list[Place]:
        if visited_only:
            rows = cast(
                "list[tuple[str, str, str, int, str, str]]",
                self._conn.execute(
                    "SELECT name, description, connections_json, visited, notes, gm_secrets "
                    "FROM places WHERE visited = 1 ORDER BY name ASC"
                ).fetchall(),
            )
        else:
            rows = cast(
                "list[tuple[str, str, str, int, str, str]]",
                self._conn.execute(
                    "SELECT name, description, connections_json, visited, notes, gm_secrets "
                    "FROM places ORDER BY visited DESC, name ASC"
                ).fetchall(),
            )
        return [Place(r[0], r[1], _load_str_tuple(r[2]), bool(r[3]), r[4], r[5]) for r in rows]

    def upsert_clock(
        self,
        *,
        name: str,
        kind: str = "threat",
        segments: int = 6,
        filled: int = 0,
        visible: bool = True,
        description: str = "",
    ) -> Clock:
        clean = name.strip()
        valid_kind = kind if kind in {"threat", "progress"} else "threat"
        segs = max(2, min(12, segments))
        fill = max(0, min(segs, filled))
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO clocks (name, kind, filled, segments, visible, description)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    kind = excluded.kind,
                    filled = excluded.filled,
                    segments = excluded.segments,
                    visible = excluded.visible,
                    description = excluded.description
                """,
                (clean, valid_kind, fill, segs, int(visible), description.strip()),
            )
        clock = self.get_clock(clean)
        assert clock is not None
        return clock

    def tick_clock(self, *, name: str, delta: int = 1) -> Clock | None:
        clock = self.get_clock(name)
        if clock is None:
            return None
        new_filled = max(0, min(clock.segments, clock.filled + delta))
        with self._conn:
            self._conn.execute("UPDATE clocks SET filled = ? WHERE name = ?", (new_filled, clock.name))
        return self.get_clock(clock.name)

    def remove_clock(self, name: str) -> bool:
        clock = self.get_clock(name)
        if clock is None:
            return False
        with self._conn:
            self._conn.execute("DELETE FROM clocks WHERE name = ?", (clock.name,))
        return True

    def get_clock(self, name: str) -> Clock | None:
        row = cast(
            "tuple[str, str, int, int, int, str] | None",
            self._conn.execute(
                "SELECT name, kind, filled, segments, visible, description FROM clocks WHERE lower(name) = lower(?)",
                (name.strip(),),
            ).fetchone(),
        )
        if row is None:
            return None
        return Clock(row[0], row[1], row[2], row[3], bool(row[4]), row[5])

    def clocks(self, *, visible_only: bool = False) -> list[Clock]:
        if visible_only:
            rows = cast(
                "list[tuple[str, str, int, int, int, str]]",
                self._conn.execute(
                    "SELECT name, kind, filled, segments, visible, description "
                    "FROM clocks WHERE visible = 1 ORDER BY kind DESC, name ASC"
                ).fetchall(),
            )
        else:
            rows = cast(
                "list[tuple[str, str, int, int, int, str]]",
                self._conn.execute(
                    "SELECT name, kind, filled, segments, visible, description FROM clocks ORDER BY kind DESC, name ASC"
                ).fetchall(),
            )
        return [Clock(r[0], r[1], r[2], r[3], bool(r[4]), r[5]) for r in rows]

    def upsert_npc(
        self,
        *,
        name: str,
        location: str | None = None,
        disposition: str | None = None,
        description: str | None = None,
        goals: str | None = None,
        gm_secrets: str | None = None,
    ) -> Npc:
        clean = name.strip()
        existing = self.get_npc(clean)
        final_loc = location.strip() if location is not None else (existing.location if existing else "")
        fallback_disp = existing.disposition if existing else "neutral"
        final_disp = disposition.strip() if disposition is not None else fallback_disp
        final_desc = description.strip() if description is not None else (existing.description if existing else "")
        final_goals = goals.strip() if goals is not None else (existing.goals if existing else "")
        final_sec = gm_secrets.strip() if gm_secrets is not None else (existing.gm_secrets if existing else "")
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO npcs (name, location, disposition, description, goals, gm_secrets)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    location = excluded.location,
                    disposition = excluded.disposition,
                    description = excluded.description,
                    goals = excluded.goals,
                    gm_secrets = excluded.gm_secrets
                """,
                (clean, final_loc, final_disp, final_desc, final_goals, final_sec),
            )
        npc = self.get_npc(clean)
        assert npc is not None
        return npc

    def get_npc(self, name: str) -> Npc | None:
        row = cast(
            "tuple[str, str, str, str, str, str] | None",
            self._conn.execute(
                "SELECT name, location, disposition, description, goals, gm_secrets "
                "FROM npcs WHERE lower(name) = lower(?)",
                (name.strip(),),
            ).fetchone(),
        )
        if row is None:
            return None
        return Npc(*row)

    def npcs(self) -> list[Npc]:
        rows = cast(
            "list[tuple[str, str, str, str, str, str]]",
            self._conn.execute(
                "SELECT name, location, disposition, description, goals, gm_secrets FROM npcs ORDER BY name ASC"
            ).fetchall(),
        )
        return [Npc(*row) for row in rows]

    def set_gm_note(self, key: str, text: str) -> None:
        clean_key = key.strip()
        with self._conn:
            if not text.strip():
                self._conn.execute("DELETE FROM gm_notes WHERE key = ?", (clean_key,))
            else:
                self._conn.execute(
                    "INSERT INTO gm_notes (key, text) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET text = excluded.text",
                    (clean_key, text.strip()),
                )

    def gm_notes(self) -> dict[str, str]:
        rows = cast(
            "list[tuple[str, str]]",
            self._conn.execute("SELECT key, text FROM gm_notes ORDER BY key ASC").fetchall(),
        )
        return dict(rows)

    def graves(self) -> list[Grave]:
        rows = cast(
            "list[tuple[int, str, str, str, int, str]]",
            self._conn.execute(
                "SELECT id, character_name, location, cause_of_death, day, gear_json FROM graves ORDER BY id ASC"
            ).fetchall(),
        )
        return [Grave(r[0], r[1], r[2], r[3], r[4], _load_str_tuple(r[5])) for r in rows]

    def record_event(self, kind: str, summary: str, detail: dict[str, object] | None = None) -> None:
        info = self.campaign()
        self._conn.execute(
            "INSERT INTO events (day, phase, kind, summary, detail_json) VALUES (?, ?, ?, ?, ?)",
            (info.day, info.phase, kind, summary, json.dumps(detail or {})),
        )
        self._conn.commit()

    def recent_events(self, limit: int = 15) -> list[EventRecord]:
        rows = cast(
            "list[tuple[int, int, str, str, str]]",
            self._conn.execute(
                "SELECT id, day, phase, kind, summary FROM events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall(),
        )
        return [EventRecord(*row) for row in reversed(rows)]

    def append_message(self, role: str, content: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                (role, content, _now_iso()),
            )

    def recent_messages(self, limit: int = 32) -> list[ChatMessage]:
        rows = cast(
            "list[tuple[int, str, str]]",
            self._conn.execute(
                "SELECT id, role, content FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall(),
        )
        return [ChatMessage(*row) for row in reversed(rows)]


def _now_iso() -> str:
    return datetime.now(tz=UTC).isoformat(timespec="seconds")


def _load_str_tuple(raw: str) -> tuple[str, ...]:
    parsed = cast("list[object]", json.loads(raw))
    return tuple(str(x) for x in parsed)


def _add_unique_ci(items: list[str], value: str) -> None:
    if not any(existing.lower() == value.lower() for existing in items):
        items.append(value)


def _remove_case_insensitive(items: list[str], target: str) -> None:
    needle = target.strip().lower()
    for idx, existing in enumerate(items):
        if existing.lower() == needle:
            del items[idx]
            return
