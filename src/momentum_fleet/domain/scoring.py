"""Equal-weight weekly scoring, constancy and punctuality (master spec §7.1). Implemented exactly.

score_g = min(1, max(0, actual_g / target_g))
Weekly Progress = 100 * sum(score_g) / number_of_registered_goals
Goals Completed = count(actual_g >= target_g)

Values are computed exactly with Fractions and rounded only for display (ROUND_HALF_UP).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from .calendar import WeekId
from .checkin import Entry, goal_actual
from .goals import GoalDef


@dataclass(frozen=True)
class GoalScore:
    goal_key: str
    actual: Decimal
    target: Decimal
    score: Fraction          # capped to [0, 1]
    completed: bool
    overachievement: Fraction  # actual/target uncapped, for goal details only


@dataclass(frozen=True)
class WeeklyScore:
    goals: tuple[GoalScore, ...]
    progress: Fraction | None     # 0..100, None when no goals (not registered)
    completed: int
    total: int

    @property
    def registered(self) -> bool:
        return self.total > 0


def score_goal(goal: GoalDef, entries: Iterable[Entry], week: WeekId) -> GoalScore:
    if goal.target <= 0:
        raise ValueError("Target must be positive")
    actual = goal_actual(goal, entries, week)
    ratio = Fraction(actual) / Fraction(goal.target)
    capped = min(Fraction(1), max(Fraction(0), ratio))
    return GoalScore(goal.lineage_key, actual, goal.target, capped, actual >= goal.target, ratio)


def score_week(goals: Sequence[GoalDef], entries: Iterable[Entry], week: WeekId) -> WeeklyScore:
    entries = list(entries)
    scores = tuple(score_goal(g, entries, week) for g in goals)
    if not scores:
        return WeeklyScore((), None, 0, 0)
    progress = Fraction(100) * sum((s.score for s in scores), Fraction(0)) / len(scores)
    return WeeklyScore(scores, progress, sum(1 for s in scores if s.completed), len(scores))


def round_display(value: Fraction, places: int) -> Decimal:
    """Round half up for display only."""
    quant = Decimal(1).scaleb(-places)
    return (Decimal(value.numerator) / Decimal(value.denominator)).quantize(quant, rounding=ROUND_HALF_UP)


def format_percent(value: Fraction | None, places: int) -> str:
    if value is None:
        return "N/A"
    return f"{round_display(value, places)}%"


# --------------------------------------------------------------------------- constancy / punctuality


@dataclass(frozen=True)
class AttendanceStats:
    required: int        # required active days whose deadline has passed (or all, at week close)
    submitted: int       # required days with a valid report (on time + late)
    on_time: int
    late: int
    unreported: int
    optional_reports: int  # rest-day / voluntary reports (never change the denominators)

    @property
    def constancy(self) -> Fraction | None:
        return Fraction(100 * self.submitted, self.required) if self.required else None

    @property
    def punctuality(self) -> Fraction | None:
        return Fraction(100 * self.on_time, self.required) if self.required else None


def attendance(
    required_days: Iterable[date],
    reports: dict[date, bool],
    *,
    exempt_days: Iterable[date] = (),
) -> AttendanceStats:
    """``reports`` maps a local date to whether its first valid submission was on time.

    Reports for non-required (rest) days count only as optional reports.
    Exempt days (approved pause exceptions) leave both numerator and denominator.
    """
    exempt = set(exempt_days)
    required = sorted(set(required_days) - exempt)
    req_set = set(required)
    on_time = sum(1 for d in required if d in reports and reports[d])
    late = sum(1 for d in required if d in reports and not reports[d])
    submitted = on_time + late
    optional = sum(1 for d in reports if d not in req_set and d not in exempt)
    return AttendanceStats(len(required), submitted, on_time, late, len(required) - submitted, optional)
