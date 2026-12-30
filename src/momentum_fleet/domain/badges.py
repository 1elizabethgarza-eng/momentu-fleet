"""Personal badges on a member's own tracker: check-in streak, personal best and perfect week.

Recognition only: badges never change scores, ranking or eligibility.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from fractions import Fraction

from .calendar import WeekId
from .scoring import format_percent

MIN_STREAK = 2   # a 1-week "streak" isn't worth a badge


@dataclass(frozen=True)
class PastWeek:
    week: WeekId
    checked_in_every_day: bool     # an on-time report for every required day
    progress: Fraction | None      # 0..100


def streak(current: WeekId, past: Sequence[PastWeek]) -> int:
    """Back-to-back weeks right before ``current`` with every required day checked in on time."""
    by_week = {p.week: p for p in past}
    n, week = 0, WeekId.of(current.monday - timedelta(days=7))
    while (p := by_week.get(week)) is not None and p.checked_in_every_day:
        n += 1
        week = WeekId.of(week.monday - timedelta(days=7))
    return n


def badge_line(current: WeekId, progress: Fraction | None, past: Sequence[PastWeek]) -> str:
    parts: list[str] = []
    n = streak(current, past)
    if n >= MIN_STREAK:
        parts.append(f"🔥 {n}-week check-in streak")
    best = max((p.progress for p in past if p.progress is not None), default=None)
    if progress is not None and progress > 0 and (best is None or progress > best) and past:
        parts.append("🏆 New personal best!")
    elif best is not None and best > 0:
        parts.append(f"🏆 My best so far: {format_percent(best, 0)}")
    if progress is not None and progress >= 100:
        parts.append("✨ Perfect week!")
    return " · ".join(parts)
