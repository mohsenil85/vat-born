"""Fast, model-free tests for the thin-harness solo DM: settings, dice, SQLite store, tools, and DM loop."""

import json
from pathlib import Path
from typing import final

from vat_born.dice import Dice, Likelihood, Outcome, Risk, Stat
from vat_born.dm import ModelTurn, Session, ToolCallRequest, build_system_prompt
from vat_born.settings import discover_settings, resolve_setting
from vat_born.store import MAX_WOUNDS, Store
from vat_born.tools import execute_tool


@final
class _FakeBackend:
    """Scripted stand-in for OpenAIBackend so we can exercise multi-step tool calling without API calls."""

    def __init__(self, turns: list[ModelTurn]) -> None:
        self._turns = list(turns)
        self.seen_messages: list[list[dict[str, object]]] = []

    def complete(
        self,
        *,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]],
    ) -> ModelTurn:
        assert tools, "expected DM tool schemas"
        self.seen_messages.append(list(messages))
        return self._turns.pop(0)


def _new_store(tmp_path: Path, slug: str = "frontier-osr") -> Store:
    setting = resolve_setting(slug)
    store = Store(tmp_path / "campaign.db")
    store.initialize(
        setting=setting,
        char_name="Maren",
        char_background="Lantern-bearer",
        stats={Stat.GRIT: 1, Stat.CUNNING: 2, Stat.NERVE: 0, Stat.WIT: -1},
    )
    return store


def test_discover_bundled_settings() -> None:
    settings = discover_settings()
    slugs = {s.slug for s in settings}
    assert {"frontier-osr", "castaway", "vat-born"}.issubset(slugs)
    for setting in settings:
        assert setting.title
        assert setting.starting_place
        assert setting.prompt


def test_dice_bands_and_oracle() -> None:
    dice = Dice.seeded(42)
    outcomes = {
        dice.roll_check(stat=Stat.CUNNING, stat_value=1, modifier=0, risk=Risk.STANDARD, reason="pick lock").outcome
        for _ in range(40)
    }
    assert outcomes == {Outcome.FULL_HIT, Outcome.PARTIAL_HIT, Outcome.MISS}

    oracle = dice.roll_oracle(likelihood=Likelihood.EVEN, question="Is the door barred?")
    assert oracle.answer in {"Yes", "Yes, and...", "No", "No, and..."}


def test_store_clocks_places_and_permadeath(tmp_path: Path) -> None:
    store = _new_store(tmp_path, slug="vat-born")
    try:
        store.verify_schema()
        assert store.character().name == "Maren"
        assert any(c.name == "Air Recycler Failing" and c.visible for c in store.clocks(visible_only=True))
        assert any(c.name == "The Predator Stalks" and not c.visible for c in store.clocks(visible_only=False))

        # Move creates bidirectional link.
        store.move_to(place_name="The Bulkhead", description="A half-open blast door.")
        assert store.character().location == "The Bulkhead"
        bulkhead = store.get_place("The Bulkhead")
        assert bulkhead is not None
        assert "The Vat Bay" in bulkhead.connections

        # Permadeath leaves persistent bones and lets a new character enter the same world.
        dead = store.kill_character("mauled by the predator")
        assert not dead.alive
        assert dead.wounds == MAX_WOUNDS
        graves = store.graves()
        assert len(graves) == 1
        assert graves[0].character_name == "Maren"
        assert graves[0].location == "The Bulkhead"

        clone2 = store.create_character(
            name="Clone 2",
            background="Fresh decant",
            stats={Stat.GRIT: 2, Stat.CUNNING: 1, Stat.NERVE: 0, Stat.WIT: -1},
            supply=1,
            inventory=["grey shipsuit"],
        )
        assert clone2.alive
        assert clone2.name == "Clone 2"
        assert len(store.graves()) == 1
    finally:
        store.close()


def test_hidden_gm_state_never_leaks_to_player_traces(tmp_path: Path) -> None:
    store = _new_store(tmp_path, slug="castaway")
    dice = Dice.seeded(7)
    try:
        _, note_traces = execute_tool(
            "set_gm_note",
            json.dumps({"key": "smugglers", "text": "Three armed men camp behind the basalt ridge."}),
            store,
            dice,
        )
        assert note_traces == []

        _, hidden_clock_traces = execute_tool(
            "tick_clock",
            json.dumps({"name": "Watched from the Ridge", "delta": 2, "reason": "smoke spotted"}),
            store,
            dice,
        )
        assert hidden_clock_traces == []
        clock = store.get_clock("Watched from the Ridge")
        assert clock is not None
        assert clock.filled == 2

        _, visible_traces = execute_tool(
            "tick_clock",
            json.dumps({"name": "Autumn Gale", "delta": 1, "reason": "barometer drops"}),
            store,
            dice,
        )
        assert len(visible_traces) == 1
        assert "Autumn Gale" in visible_traces[0].text

        # Hidden notes & hidden clocks ARE injected into the DM's system prompt.
        prompt = build_system_prompt(store)
        assert "Three armed men camp behind the basalt ridge." in prompt
        assert "Watched from the Ridge" in prompt
    finally:
        store.close()


def test_dm_session_tool_loop_and_persistence(tmp_path: Path) -> None:
    store = _new_store(tmp_path, slug="frontier-osr")
    dice = Dice.seeded(123)
    backend = _FakeBackend(
        [
            ModelTurn(
                content="",
                tool_calls=(
                    ToolCallRequest(
                        id="call_1",
                        name="roll_check",
                        arguments=json.dumps(
                            {
                                "stat": "cunning",
                                "modifier": 1,
                                "risk": "standard",
                                "reason": "slip past the Redhand sentry",
                            }
                        ),
                    ),
                    ToolCallRequest(
                        id="call_2",
                        name="move_to",
                        arguments=json.dumps(
                            {
                                "place_name": "The Sunken Mill",
                                "description": "Rotten timbers lean over black millpond water.",
                                "connections": ["Oakhaven Market Square"],
                            }
                        ),
                    ),
                ),
            ),
            ModelTurn(
                content="You ghost past the sentry's lantern and drop into the wet alder brush beside the Sunken Mill.",
                tool_calls=(),
            ),
        ]
    )
    try:
        session = Session(store=store, backend=backend, dice=dice)
        seen_traces: list[str] = []
        reply, traces = session.run_turn(
            "I skirt the lantern light and slip down to the Sunken Mill.",
            on_trace=lambda t: seen_traces.append(t.text),
        )
        assert "Sunken Mill" in reply
        assert len(traces) == 2
        assert len(seen_traces) == 2
        assert store.character().location == "The Sunken Mill"
        msgs = store.recent_messages()
        assert [m.role for m in msgs] == ["user", "assistant"]
    finally:
        store.close()
