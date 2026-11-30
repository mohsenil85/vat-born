"""Setting loader: reads Markdown files with `+++` TOML frontmatter from `settings/`."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast


class SettingError(ValueError):
    """Raised when a setting file is missing or malformed."""


@dataclass(frozen=True, slots=True)
class ClockSeed:
    name: str
    kind: str
    segments: int
    filled: int
    visible: bool
    description: str


@dataclass(frozen=True, slots=True)
class NoteSeed:
    key: str
    text: str


@dataclass(frozen=True, slots=True)
class Setting:
    slug: str
    path: Path
    title: str
    tagline: str
    default_name: str
    default_background: str
    starting_place: str
    starting_place_description: str
    starting_connections: tuple[str, ...]
    starting_gear: tuple[str, ...]
    starting_supply: int
    starting_day: int
    starting_phase: str
    respawn_note: str
    starting_clocks: tuple[ClockSeed, ...]
    starting_gm_notes: tuple[NoteSeed, ...]
    prompt: str


def default_settings_dir() -> Path:
    """Locate the `settings/` directory next to the repo root or current working directory."""
    candidates = [
        Path.cwd() / "settings",
        Path(__file__).resolve().parents[2] / "settings",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


def discover_settings(directory: Path | None = None) -> list[Setting]:
    root = directory if directory is not None else default_settings_dir()
    if not root.is_dir():
        return []
    return [load_setting_file(path) for path in sorted(root.glob("*.md"))]


def resolve_setting(slug_or_path: str, directory: Path | None = None) -> Setting:
    """Load a setting by slug (e.g. `frontier-osr`) or explicit path to a `.md` file."""
    explicit = Path(slug_or_path)
    if explicit.is_file():
        return load_setting_file(explicit)
    root = directory if directory is not None else default_settings_dir()
    by_slug = root / f"{slug_or_path}.md"
    if by_slug.is_file():
        return load_setting_file(by_slug)
    available = [s.slug for s in discover_settings(root)]
    hint = f" Available: {', '.join(available)}" if available else ""
    raise SettingError(f"Setting not found: {slug_or_path!r}.{hint}")


def load_setting_file(path: Path) -> Setting:
    raw = path.read_text(encoding="utf-8")
    meta, body = _split_frontmatter(raw, path)
    clocks = tuple(_parse_clock(item, path) for item in _list_of_tables(meta, "starting_clocks", path))
    notes = tuple(_parse_note(item, path) for item in _list_of_tables(meta, "starting_gm_notes", path))
    return Setting(
        slug=path.stem,
        path=path,
        title=_req_str(meta, "title", path),
        tagline=_req_str(meta, "tagline", path),
        default_name=_opt_str(meta, "default_name", "Traveler"),
        default_background=_opt_str(meta, "default_background", "Wanderer"),
        starting_place=_req_str(meta, "starting_place", path),
        starting_place_description=_req_str(meta, "starting_place_description", path),
        starting_connections=_str_list(meta, "starting_connections", path),
        starting_gear=_str_list(meta, "starting_gear", path),
        starting_supply=_opt_int(meta, "starting_supply", 3),
        starting_day=_opt_int(meta, "starting_day", 1),
        starting_phase=_opt_str(meta, "starting_phase", "morning"),
        respawn_note=_opt_str(
            meta,
            "respawn_note",
            "A new character enters the world days later. Everything that happened still stands, and the previous "
            "character's body and gear lie where they fell.",
        ),
        starting_clocks=clocks,
        starting_gm_notes=notes,
        prompt=body.strip(),
    )


def _split_frontmatter(raw: str, path: Path) -> tuple[dict[str, object], str]:
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "+++":
        raise SettingError(f"{path}: expected `+++` TOML frontmatter at line 1")
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "+++":
            end_idx = idx
            break
    if end_idx is None:
        raise SettingError(f"{path}: unterminated `+++` frontmatter")
    toml_text = "\n".join(lines[1:end_idx])
    body = "\n".join(lines[end_idx + 1 :])
    try:
        parsed = cast("dict[str, object]", tomllib.loads(toml_text))
    except tomllib.TOMLDecodeError as exc:
        raise SettingError(f"{path}: invalid TOML frontmatter: {exc}") from exc
    return parsed, body


def _req_str(meta: dict[str, object], key: str, path: Path) -> str:
    val = meta.get(key)
    if not isinstance(val, str) or not val.strip():
        raise SettingError(f"{path}: missing required string `{key}`")
    return val.strip()


def _opt_str(meta: dict[str, object], key: str, default: str) -> str:
    val = meta.get(key)
    return val.strip() if isinstance(val, str) and val.strip() else default


def _opt_int(meta: dict[str, object], key: str, default: int) -> int:
    val = meta.get(key)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return default


def _str_list(meta: dict[str, object], key: str, path: Path) -> tuple[str, ...]:
    val = meta.get(key)
    if val is None:
        return ()
    if not isinstance(val, list):
        raise SettingError(f"{path}: `{key}` must be a list of strings")
    items: list[str] = []
    for entry in cast("list[object]", val):
        if not isinstance(entry, str):
            raise SettingError(f"{path}: `{key}` entries must be strings")
        items.append(entry.strip())
    return tuple(items)


def _list_of_tables(meta: dict[str, object], key: str, path: Path) -> list[dict[str, object]]:
    val = meta.get(key)
    if val is None:
        return []
    if not isinstance(val, list):
        raise SettingError(f"{path}: `{key}` must be a list of tables")
    result: list[dict[str, object]] = []
    for entry in cast("list[object]", val):
        if not isinstance(entry, dict):
            raise SettingError(f"{path}: `{key}` entries must be tables")
        result.append(cast("dict[str, object]", entry))
    return result


def _parse_clock(table: dict[str, object], path: Path) -> ClockSeed:
    name = _req_str(table, "name", path)
    kind = _opt_str(table, "kind", "threat")
    if kind not in {"threat", "progress"}:
        raise SettingError(f"{path}: clock `{name}` kind must be 'threat' or 'progress'")
    segments = _opt_int(table, "segments", 6)
    filled = _opt_int(table, "filled", 0)
    visible_raw = table.get("visible", True)
    visible = visible_raw if isinstance(visible_raw, bool) else True
    description = _opt_str(table, "description", "")
    return ClockSeed(
        name=name,
        kind=kind,
        segments=max(2, segments),
        filled=max(0, min(filled, max(2, segments))),
        visible=visible,
        description=description,
    )


def _parse_note(table: dict[str, object], path: Path) -> NoteSeed:
    return NoteSeed(key=_req_str(table, "key", path), text=_req_str(table, "text", path))
