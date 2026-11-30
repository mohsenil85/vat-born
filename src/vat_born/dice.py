"""Un-fudgeable dice and solo oracle rolls.

Code always owns the roll so the LLM DM cannot soften misses or fudge stakes.
"""

import random
from dataclasses import dataclass
from enum import StrEnum


class Stat(StrEnum):
    GRIT = "grit"
    CUNNING = "cunning"
    NERVE = "nerve"
    WIT = "wit"


class Risk(StrEnum):
    CONTROLLED = "controlled"
    STANDARD = "standard"
    DESPERATE = "desperate"


class Outcome(StrEnum):
    FULL_HIT = "full_hit"
    PARTIAL_HIT = "partial_hit"
    MISS = "miss"


class Likelihood(StrEnum):
    ALMOST_CERTAIN = "almost_certain"
    LIKELY = "likely"
    EVEN = "even"
    UNLIKELY = "unlikely"
    SMALL_CHANCE = "small_chance"


_ORACLE_THRESHOLDS: dict[Likelihood, int] = {
    Likelihood.ALMOST_CERTAIN: 90,
    Likelihood.LIKELY: 75,
    Likelihood.EVEN: 50,
    Likelihood.UNLIKELY: 25,
    Likelihood.SMALL_CHANCE: 10,
}


@dataclass(frozen=True, slots=True)
class CheckRoll:
    stat: Stat
    stat_value: int
    modifier: int
    dice: tuple[int, int]
    total: int
    outcome: Outcome
    risk: Risk
    reason: str

    @property
    def label(self) -> str:
        match self.outcome:
            case Outcome.FULL_HIT:
                return "Full Hit"
            case Outcome.PARTIAL_HIT:
                return "Partial Hit"
            case Outcome.MISS:
                return "Miss"


@dataclass(frozen=True, slots=True)
class OracleResult:
    question: str
    likelihood: Likelihood
    roll: int
    threshold: int
    answer: str
    twist: bool


class Dice:
    """Real randomness by default; pass a seeded `random.Random` in tests."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng: random.Random = rng if rng is not None else random.SystemRandom()

    @classmethod
    def seeded(cls, seed: int) -> Dice:
        return cls(random.Random(seed))

    def roll_check(
        self,
        *,
        stat: Stat,
        stat_value: int,
        modifier: int,
        risk: Risk,
        reason: str,
    ) -> CheckRoll:
        d1 = self._rng.randint(1, 6)
        d2 = self._rng.randint(1, 6)
        total = d1 + d2 + stat_value + modifier
        if total >= 10:
            outcome = Outcome.FULL_HIT
        elif total >= 7:
            outcome = Outcome.PARTIAL_HIT
        else:
            outcome = Outcome.MISS
        return CheckRoll(
            stat=stat,
            stat_value=stat_value,
            modifier=modifier,
            dice=(d1, d2),
            total=total,
            outcome=outcome,
            risk=risk,
            reason=reason,
        )

    def roll_oracle(self, *, likelihood: Likelihood, question: str) -> OracleResult:
        roll = self._rng.randint(1, 100)
        threshold = _ORACLE_THRESHOLDS[likelihood]
        yes = roll <= threshold
        # Doubles (11, 22, ..., 99) or 100 signal an unexpected twist, Ironsworn-style.
        twist = roll == 100 or (roll >= 11 and roll % 11 == 0)
        prefix = "Yes" if yes else "No"
        answer = f"{prefix}, and..." if twist else prefix
        return OracleResult(
            question=question,
            likelihood=likelihood,
            roll=roll,
            threshold=threshold,
            answer=answer,
            twist=twist,
        )
