"""Rich terminal REPL for the thin-harness solo LLM DM."""

import argparse
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from vat_born.dice import Stat
from vat_born.dm import DMConfig, OpenAIBackend, Session
from vat_born.settings import Setting, SettingError, discover_settings, resolve_setting
from vat_born.store import MAX_SUPPLY, MAX_WOUNDS, Store, StoreError
from vat_born.tools import Trace

_STAT_ARRAY = (2, 1, 0, -1)
_OPENING_PROMPT = (
    "[System: Start the campaign. Set the opening scene right where the PC begins — concrete sensory details, "
    "immediate surroundings, and one clear hook or pressure. Do not roll any dice yet unless needed. Keep it to "
    "2-3 crisp paragraphs.]"
)


def main(argv: Sequence[str] | None = None) -> int:
    console = Console()
    args = _parse_args(argv)

    if cast("bool", args.list_settings):
        _print_settings(console)
        return 0
    if cast("bool", args.list_campaigns):
        _print_campaigns(console)
        return 0

    try:
        config = DMConfig.from_env(
            model=cast("str | None", args.model),
            base_url=cast("str | None", args.base_url),
        )
    except RuntimeError as exc:
        console.print(f"[bold red]Config error:[/bold red] {exc}")
        return 2

    try:
        store, is_new = _open_campaign(
            console=console,
            world_path=cast("Path | None", args.world),
            campaign_name=cast("str | None", args.campaign),
            setting_arg=cast("str | None", args.setting),
            force_new=cast("bool", args.new),
        )
    except (SettingError, StoreError, KeyboardInterrupt, EOFError) as exc:
        if isinstance(exc, (KeyboardInterrupt, EOFError)):
            console.print("\nBye.")
            return 0
        console.print(f"[bold red]Error:[/bold red] {exc}")
        return 2

    backend = OpenAIBackend(config)
    session = Session(store=store, backend=backend)

    try:
        _print_banner(console, store, config.model)
        if is_new:
            _run_dm_turn(console, session, _OPENING_PROMPT, persist_user=False)
        else:
            _print_resume_recap(console, store)
        _repl(console, session)
    except KeyboardInterrupt:
        console.print("\n[dim]Session saved. See you next time.[/dim]")
        return 0
    finally:
        store.close()
    return 0


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="vat-born",
        description=(
            "Thin-harness solo RPG with an LLM DM, honest dice, Blades-style clocks, and persistent SQLite state."
        ),
    )
    parser.add_argument(
        "--campaign",
        "-c",
        metavar="NAME",
        help="Campaign name (stored in ~/.local/share/vat-born/campaigns/)",
    )
    parser.add_argument("--world", type=Path, metavar="PATH", help="Explicit path to a SQLite campaign file")
    parser.add_argument(
        "--setting",
        "-s",
        metavar="SLUG_OR_PATH",
        help="Setting slug (e.g. frontier-osr, castaway, vat-born) or path to .md",
    )
    parser.add_argument(
        "--new",
        action="store_true",
        help="Start a brand-new campaign instead of resuming the last one",
    )
    parser.add_argument("--model", "-m", metavar="MODEL", help="Override LLM model (or set DM_MODEL)")
    parser.add_argument("--base-url", metavar="URL", help="Override OpenAI-compatible base URL (or set DM_BASE_URL)")
    parser.add_argument("--list-settings", action="store_true", help="List available settings in settings/ and exit")
    parser.add_argument("--list-campaigns", action="store_true", help="List saved campaigns and exit")
    return parser.parse_args(argv)


def _data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", "")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"
    return base / "vat-born" / "campaigns"


def _last_campaign_file() -> Path:
    return _data_dir() / ".last-campaign"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return slug or "campaign"


def _print_settings(console: Console) -> None:
    settings = discover_settings()
    if not settings:
        console.print("[yellow]No settings found in settings/.[/yellow]")
        return
    table = Table(title="Available Settings", show_lines=False)
    table.add_column("Slug", style="bold cyan")
    table.add_column("Title", style="bold")
    table.add_column("Tagline")
    for s in settings:
        table.add_row(s.slug, s.title, s.tagline)
    console.print(table)


def _print_campaigns(console: Console) -> None:
    root = _data_dir()
    files = sorted(root.glob("*.db")) if root.is_dir() else []
    if not files:
        console.print("[dim]No saved campaigns yet. Run `vat-born` to start one.[/dim]")
        return
    table = Table(title=f"Saved Campaigns ({root})")
    table.add_column("Campaign", style="bold cyan")
    table.add_column("Setting")
    table.add_column("Character")
    table.add_column("Time")
    for db_path in files:
        store = Store(db_path)
        try:
            store.verify_schema()
            info = store.campaign()
            char = store.character()
            status = "alive" if char.alive else "DEAD"
            table.add_row(
                db_path.stem,
                info.setting_title,
                f"{char.name} ({status}) @ {char.location}",
                f"Day {info.day}, {info.phase}",
            )
        except StoreError:
            table.add_row(db_path.stem, "[red]incompatible[/red]", "", "")
        finally:
            store.close()
    console.print(table)


def _open_campaign(
    *,
    console: Console,
    world_path: Path | None,
    campaign_name: str | None,
    setting_arg: str | None,
    force_new: bool,
) -> tuple[Store, bool]:
    if world_path is not None:
        path = world_path
    else:
        root = _data_dir()
        root.mkdir(parents=True, exist_ok=True)
        if campaign_name:
            path = root / f"{_slugify(campaign_name)}.db"
        elif not force_new and setting_arg is None and _last_campaign_file().is_file():
            remembered = _last_campaign_file().read_text(encoding="utf-8").strip()
            candidate = root / remembered
            path = candidate if candidate.is_file() else _pick_new_campaign_path(console, root, setting_arg)
        else:
            path = _pick_new_campaign_path(console, root, setting_arg)

    if path.exists() and not force_new:
        store = Store(path)
        store.verify_schema()
        _remember_campaign(path)
        return store, False

    if path.exists() and force_new:
        raise StoreError(f"Campaign already exists at {path}. Pick a different --campaign name.")

    setting = _pick_setting(console, setting_arg)
    char_name, char_bg, stats = _create_character_wizard(console, setting)
    store = Store(path)
    store.initialize(setting=setting, char_name=char_name, char_background=char_bg, stats=stats)
    _remember_campaign(path)
    return store, True


def _pick_new_campaign_path(console: Console, root: Path, setting_arg: str | None) -> Path:
    default_slug = _slugify(setting_arg) if setting_arg else "campaign-1"
    # Avoid colliding with an existing campaign by default.
    candidate = default_slug
    idx = 2
    while (root / f"{candidate}.db").exists():
        candidate = f"{default_slug}-{idx}"
        idx += 1
    if not sys.stdin.isatty():
        return root / f"{candidate}.db"
    chosen = console.input(f"[bold]Campaign name[/bold] [dim][{candidate}][/dim]: ").strip()
    return root / f"{_slugify(chosen or candidate)}.db"


def _remember_campaign(path: Path) -> None:
    if path.parent == _data_dir():
        _last_campaign_file().write_text(f"{path.name}\n", encoding="utf-8")


def _pick_setting(console: Console, setting_arg: str | None) -> Setting:
    if setting_arg is not None:
        return resolve_setting(setting_arg)
    settings = discover_settings()
    if not settings:
        raise SettingError("No settings found in settings/. Pass --setting PATH to a setting .md file.")
    if len(settings) == 1 or not sys.stdin.isatty():
        return settings[0]
    console.print("\n[bold]Choose a setting:[/bold]")
    for idx, s in enumerate(settings, start=1):
        console.print(f"  [cyan]{idx}[/cyan]. [bold]{s.title}[/bold] ([dim]{s.slug}[/dim]) — {s.tagline}")
    while True:
        raw = console.input("[bold]Setting [1]:[/bold] ").strip()
        if not raw:
            return settings[0]
        if raw.isdigit() and 1 <= int(raw) <= len(settings):
            return settings[int(raw) - 1]
        for s in settings:
            if s.slug == raw.lower():
                return s
        console.print("[yellow]Enter a number or setting slug.[/yellow]")


def _create_character_wizard(
    console: Console,
    setting: Setting,
) -> tuple[str, str, dict[Stat, int]]:
    default_stats = {Stat.GRIT: 1, Stat.CUNNING: 2, Stat.NERVE: 0, Stat.WIT: -1}
    if not sys.stdin.isatty():
        return setting.default_name, setting.default_background, default_stats

    console.print(f"\n[bold]New character for {setting.title}[/bold] [dim](press Enter for defaults)[/dim]")
    name = console.input(f"  Name [dim][{setting.default_name}][/dim]: ").strip() or setting.default_name
    bg = (
        console.input(f"  Background [dim][{setting.default_background}][/dim]: ").strip() or setting.default_background
    )
    console.print("  Assign stats [cyan]+2, +1, 0, -1[/cyan] across: [bold]grit, cunning, nerve, wit[/bold]")
    console.print(
        "  [dim]Type best-to-worst order (e.g. `grit nerve wit cunning`), "
        "or Enter for Cunning +2, Grit +1, Nerve 0, Wit -1.[/dim]"
    )
    while True:
        raw = console.input("  Stat order: ").strip().lower()
        if not raw:
            return name, bg, default_stats
        words = raw.replace(",", " ").split()
        if len(words) == 4 and set(words) == {s.value for s in Stat}:
            return name, bg, {Stat(word): val for word, val in zip(words, _STAT_ARRAY, strict=True)}
        console.print("  [yellow]List all four once: grit, cunning, nerve, wit.[/yellow]")


def _print_banner(console: Console, store: Store, model: str) -> None:
    info = store.campaign()
    char = store.character()
    header = (
        f"[bold]{info.setting_title}[/bold]  [dim]·  Day {info.day}, {info.phase}  ·  "
        f"{char.name} @ {char.location}  ·  {model}[/dim]"
    )
    console.print()
    console.print(Rule(header, style="cyan"))
    console.print(
        "[dim]Type what you do in plain English. Slash commands: /status /clocks /map /npcs /log /help /quit[/dim]\n"
    )


def _print_resume_recap(console: Console, store: Store) -> None:
    recent = store.recent_messages(limit=4)
    if not recent:
        return
    console.print("[dim]— Resuming campaign —[/dim]")
    for msg in recent[-2:]:
        if msg.role == "user":
            console.print(f"[dim]> {msg.content}[/dim]")
        else:
            console.print(Markdown(msg.content))
    console.print()


def _render_trace(console: Console, trace: Trace) -> None:
    styles = {
        "roll": ("🎲", "bold yellow"),
        "oracle": ("✦", "magenta"),
        "clock": ("◔", "cyan"),
        "clock_full": ("●", "bold red"),
        "sheet": ("•", "dim green"),
        "move": ("→", "blue"),
        "time": ("◷", "dim"),
        "death": ("☠", "bold red"),
    }
    icon, style = styles.get(trace.kind, ("•", "dim"))
    console.print(Text(f"  {icon} {trace.text}", style=style))


def _run_dm_turn(
    console: Console,
    session: Session,
    text: str,
    *,
    persist_user: bool = True,
) -> None:
    traces_printed = False

    def _on_trace(trace: Trace) -> None:
        nonlocal traces_printed
        traces_printed = True
        _render_trace(console, trace)

    with console.status("[dim]DM is thinking...[/dim]", spinner="dots"):
        reply, _ = session.run_turn(text, on_trace=_on_trace, persist_user_message=persist_user)
    if traces_printed:
        console.print()
    if reply:
        console.print(Markdown(reply))
        console.print()


def _repl(console: Console, session: Session) -> None:
    while True:
        char = session.store.character()
        prompt_tag = "[bold red]dead>[/bold red] " if not char.alive else "[bold cyan]>[/bold cyan] "
        try:
            line = console.input(prompt_tag).strip()
        except EOFError:
            console.print()
            return
        if not line:
            continue
        if line.startswith("/"):
            should_quit = _handle_slash(console, session, line)
            if should_quit:
                return
            continue
        if not char.alive:
            console.print(
                "[red]Your character is dead.[/red] Type [bold]/newchar[/bold] to enter a new character into this "
                "world, or [bold]/quit[/bold]."
            )
            continue
        try:
            _run_dm_turn(console, session, line)
        except Exception as exc:  # noqa: BLE001 - keep the campaign alive on transient API errors
            console.print(f"[bold red]LLM error:[/bold red] {exc}")


def _handle_slash(console: Console, session: Session, raw: str) -> bool:
    cmd = raw.split(maxsplit=1)[0].lower()
    store = session.store
    match cmd:
        case "/quit" | "/exit" | "/q":
            console.print("[dim]Campaign saved.[/dim]")
            return True
        case "/help" | "/?":
            _cmd_help(console)
        case "/status" | "/sheet" | "/s":
            _cmd_status(console, store)
        case "/clocks" | "/c":
            _cmd_clocks(console, store)
        case "/map" | "/m":
            _cmd_map(console, store)
        case "/npcs" | "/n":
            _cmd_npcs(console, store)
        case "/log":
            _cmd_log(console, store)
        case "/gm":
            _cmd_gm(console, store)
        case "/newchar":
            _cmd_newchar(console, session)
        case _:
            console.print(f"[yellow]Unknown command {cmd!r}. Try /help.[/yellow]")
    return False


def _cmd_help(console: Console) -> None:
    lines = [
        "[bold]/status[/bold] (/s)   Character sheet, stats, wounds, supply, inventory",
        "[bold]/clocks[/bold] (/c)   Active visible threat & progress clocks",
        "[bold]/map[/bold] (/m)      Visited places, exits, and notes",
        "[bold]/npcs[/bold] (/n)     Known NPCs and factions",
        "[bold]/log[/bold]           Recent dice rolls and events",
        "[bold]/newchar[/bold]       Start a new character in this same world (keeps clocks & bones)",
        "[bold]/gm[/bold]            Peek behind the GM screen (hidden clocks & GM notes)",
        "[bold]/quit[/bold] (/q)     Save and exit",
    ]
    console.print(Panel("\n".join(lines), title="Commands", border_style="dim"))


def _cmd_status(console: Console, store: Store) -> None:
    info = store.campaign()
    char = store.character()
    inv = ", ".join(char.inventory) if char.inventory else "(empty)"
    conds = ", ".join(char.conditions) if char.conditions else "(none)"
    body = "\n".join(
        [
            f"[bold]{char.name}[/bold] — {char.background}",
            f"[dim]Day {info.day}, {info.phase}  ·  Location:[/dim] [bold]{char.location}[/bold]",
            (
                f"Grit [cyan]{char.grit:+d}[/cyan]   Cunning [cyan]{char.cunning:+d}[/cyan]   "
                f"Nerve [cyan]{char.nerve:+d}[/cyan]   Wit [cyan]{char.wit:+d}[/cyan]"
            ),
            (
                f"Wounds: [bold]{char.wounds}/{MAX_WOUNDS}[/bold] ({char.wound_label})   "
                f"Supply: [bold]{char.supply}/{MAX_SUPPLY}[/bold]"
            ),
            f"Inventory: {inv}",
            f"Conditions: {conds}",
        ]
    )
    console.print(Panel(body, title=info.setting_title, border_style="cyan" if char.alive else "red"))


def _cmd_clocks(console: Console, store: Store) -> None:
    clocks = store.clocks(visible_only=True)
    if not clocks:
        console.print("[dim]No active visible clocks.[/dim]")
        return
    table = Table(title="Clocks")
    table.add_column("Clock", style="bold")
    table.add_column("Type")
    table.add_column("Progress")
    table.add_column("Details")
    for clock in clocks:
        style = "red" if clock.kind == "threat" else "green"
        table.add_row(
            clock.name,
            f"[{style}]{clock.kind}[/{style}]",
            f"[{style}]{clock.pips()}[/{style}] {clock.filled}/{clock.segments}",
            clock.description,
        )
    console.print(table)


def _cmd_map(console: Console, store: Store) -> None:
    char = store.character()
    places = store.places(visited_only=True)
    if not places:
        console.print("[dim]No places recorded yet.[/dim]")
        return
    for place in places:
        here = " [bold cyan]◄ YOU ARE HERE[/bold cyan]" if place.name.lower() == char.location.lower() else ""
        console.print(f"[bold]{place.name}[/bold]{here}")
        if place.description:
            console.print(f"  [dim]{place.description}[/dim]")
        if place.connections:
            console.print(f"  Exits: {', '.join(place.connections)}")
        if place.notes:
            console.print(f"  Notes: [yellow]{place.notes}[/yellow]")
    graves = store.graves()
    if graves:
        console.print("\n[bold red]Fallen characters:[/bold red]")
        for g in graves:
            console.print(f"  ☠ {g.character_name} — Day {g.day} at {g.location} ({g.cause_of_death})")


def _cmd_npcs(console: Console, store: Store) -> None:
    npcs = store.npcs()
    if not npcs:
        console.print("[dim]No NPCs recorded yet.[/dim]")
        return
    table = Table(title="NPCs & Factions")
    table.add_column("Name", style="bold")
    table.add_column("Disposition")
    table.add_column("Location")
    table.add_column("Description")
    for npc in npcs:
        table.add_row(npc.name, npc.disposition, npc.location, npc.description)
    console.print(table)


def _cmd_log(console: Console, store: Store) -> None:
    events = store.recent_events(limit=20)
    if not events:
        console.print("[dim]No events logged yet.[/dim]")
        return
    for ev in events:
        console.print(f"[dim]Day {ev.day} ({ev.phase}) [{ev.kind}][/dim] {ev.summary}")


def _cmd_gm(console: Console, store: Store) -> None:
    hidden_clocks = [c for c in store.clocks(visible_only=False) if not c.visible]
    notes = store.gm_notes()
    lines: list[str] = []
    if hidden_clocks:
        lines.append("[bold]Hidden Clocks:[/bold]")
        lines.extend(
            f"  • {c.name} ({c.kind}): {c.pips()} {c.filled}/{c.segments} — {c.description}" for c in hidden_clocks
        )
    if notes:
        lines.append("[bold]GM Notes:[/bold]")
        lines.extend(f"  • [cyan]{key}[/cyan]: {text}" for key, text in notes.items())
    if not lines:
        lines.append("[dim]Nothing behind the screen.[/dim]")
    console.print(Panel("\n".join(lines), title="Behind the GM Screen", border_style="magenta"))


def _cmd_newchar(console: Console, session: Session) -> None:
    store = session.store
    info = store.campaign()
    try:
        setting = resolve_setting(info.setting_slug)
        default_gear = list(setting.starting_gear)
        default_supply = setting.starting_supply
    except SettingError:
        setting = None
        default_gear = ["knife", "torch"]
        default_supply = 2

    if setting is not None:
        name, bg, stats = _create_character_wizard(console, setting)
    else:
        name = console.input("  Name [Newcomer]: ").strip() or "Newcomer"
        bg = console.input("  Background [Survivor]: ").strip() or "Survivor"
        stats = {Stat.GRIT: 1, Stat.CUNNING: 2, Stat.NERVE: 0, Stat.WIT: -1}

    store.advance_time(days=2, phase="morning")
    char = store.create_character(
        name=name,
        background=bg,
        stats=stats,
        supply=default_supply,
        inventory=default_gear,
    )
    prompt = (
        f"[System: A new character — {char.name} ({char.background}) — enters the persistent world at "
        f"{char.location} on Day {store.campaign().day}. {info.respawn_note} "
        "Frame their arrival briefly (2 paragraphs), reflecting what has changed in the world.]"
    )
    _run_dm_turn(console, session, prompt, persist_user=False)
