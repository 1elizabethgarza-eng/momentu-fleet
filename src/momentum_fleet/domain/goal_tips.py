"""Goal tips for weekly setup (owner 2026-12-12): adjust each goal toward the 80–100% sweet spot.

Coach rules over the last 3 weeks a goal ran (newest first):
- step up only after 100% at least 2 weeks in a row
- step down when the average is under 60%
- otherwise keep it
Pure math; the service gathers the history.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Literal

from .goals import NUMERIC_MAX, GoalDef, GoalType, format_amount

WEEKS = 3
UP_AT = Fraction(1)
DOWN_UNDER = Fraction(3, 5)

Move = Literal["up", "down", "keep"]


@dataclass(frozen=True)
class GoalTip:
    weeks: int                 # how many weeks the note is based on (1–3)
    percent: int               # average, 0–100
    move: Move
    target: Decimal | None     # suggested target for frequency/number goals; None = keep, or a scheduled habit
    advice: str                # "try 15", "keep it", "try one more day"

    @property
    def span(self) -> str:
        return "last week" if self.weeks == 1 else f"last {self.weeks} weeks"

    @property
    def note(self) -> str:
        """The small gray line under the goal in setup."""
        return f"-# {self.span} {self.percent}% → {self.advice}"

    @property
    def short(self) -> str:
        """For a modal title (45 characters max)."""
        return f"{self.span.capitalize()} {self.percent}% · {self.advice}"[:45]


def decide(scores: list[Fraction]) -> Move:
    """scores: newest first, each capped 0–1."""
    if len(scores) >= 2 and all(s >= UP_AT for s in scores[:2]):
        return "up"
    if scores and sum(scores, Fraction(0)) / len(scores) < DOWN_UNDER:
        return "down"
    return "keep"


def _friendly(x: Decimal) -> Decimal:
    """Round to a number people would pick: 13.4 -> 15, 7.3 -> 7, 1.3 -> 1.5, 230 -> 230, 4,321 -> 4,300."""
    if x < 1:
        step = Decimal("0.25")
    elif x < 3:
        step = Decimal("0.5")
    elif x < 10:
        step = Decimal(1)
    elif x < 100:
        step = Decimal(5)
    elif x < 1000:
        step = Decimal(10)
    else:
        step = Decimal(10) ** (len(str(int(x))) - 2)
    return ((x / step).quantize(Decimal(1), ROUND_HALF_UP) * step).normalize()


def _step(g: GoalDef, move: Move) -> Decimal | None:
    t = g.target
    if g.type == GoalType.FLEXIBLE:
        new = t + 1 if move == "up" else t - 1
        if move == "up" and not g.allow_multi and new > len(g.eligible_days):
            return None
        return new if new >= 1 else None
    up = _friendly(t * Decimal("1.15"))
    if move == "up":
        new = up if up > t else _friendly(t + (Decimal(1) if t >= 1 else Decimal("0.25")))
        return new if new <= NUMERIC_MAX else None
    new = _friendly(t / 2)
    return new if 0 < new < t else None


def tip_for(last: GoalDef, scores: list[Fraction]) -> GoalTip | None:
    """``last``: the goal as it was in the most recent week; ``scores``: newest first, up to 3 weeks."""
    if not scores or last.type == GoalType.ONE_TIME:
        return None
    scores = scores[:WEEKS]
    avg = sum(scores, Fraction(0)) / len(scores)
    percent = int((avg * 100).__round__())
    move = decide(scores)
    if move == "keep":
        return GoalTip(len(scores), percent, "keep", None, "keep it")
    if last.type == GoalType.HABIT:
        days = len(last.eligible_days)
        if move == "up" and days < 7:
            return GoalTip(len(scores), percent, "up", None, "try one more day")
        if move == "down" and days > 1:
            return GoalTip(len(scores), percent, "down", None, "try one less day")
        return GoalTip(len(scores), percent, "keep", None, "keep it")
    new = _step(last, move)
    if new is None:
        return GoalTip(len(scores), percent, "keep", None, "keep it")
    unit = "x" if last.type == GoalType.FLEXIBLE else (f" {last.unit}" if last.unit else "")
    return GoalTip(len(scores), percent, move, new, f"try {format_amount(new)}{unit}")
