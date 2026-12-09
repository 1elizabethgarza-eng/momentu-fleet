"""Monthly goals: pure math (owner request 2026-12-09, docs/MONTHLY_GOALS_PLAN.md).

A monthly total is done on chosen weekdays. Each week gets the share of what's left of the month, spread over the
chosen days that are left, so a slow week raises the next share a little and a strong week eases it. A week that
crosses two months adds both months' parts; every day counts for the month it's in.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .calendar import WeekId
from .themes import EMPTY_SQUARE

LOWER_AT = Decimal("0.6")      # at or under 60% the month-end message suggests a smaller goal (owner 2026-12-09)
BAR_CELLS = 10


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_start(key: str) -> date:
    y, m = (int(x) for x in key.split("-"))
    return date(y, m, 1)


def next_month(key: str) -> str:
    d = month_start(key)
    return month_key(date(d.year + (d.month == 12), d.month % 12 + 1, 1))


def prev_month(key: str) -> str:
    return month_key(month_start(key) - timedelta(days=1))


def month_end(key: str) -> date:
    """First day of the next month (exclusive end)."""
    return month_start(next_month(key))


def month_name(key: str) -> str:
    return month_start(key).strftime("%B")


def chosen_days(days: frozenset[int], start: date, end: date) -> int:
    """Chosen weekdays on start <= day < end."""
    n, d = 0, start
    while d < end:
        n += d.weekday() in days
        d += timedelta(days=1)
    return n


def week_share(week: WeekId, days: frozenset[int], target_of: Callable[[str], Decimal],
               done_before: Callable[[str, date], Decimal]) -> Decimal:
    """This week's share. ``done_before(month, day)`` is the month's progress before ``day``."""
    total = Decimal(0)
    for key in sorted({month_key(d) for d in week.days()}):
        in_month = [d for d in week.days() if month_key(d) == key and d.weekday() in days]
        if not in_month:
            continue
        start = max(week.monday, month_start(key))
        left_days = chosen_days(days, start, month_end(key))
        left = max(Decimal(0), target_of(key) - done_before(key, start))
        total += Decimal(math.ceil(left * len(in_month) / left_days))
    return total


def per_day(share: Decimal, days_in_week: int) -> Decimal:
    if days_in_week <= 0:
        return Decimal(0)
    return Decimal(math.ceil(share / days_in_week))


def nice(x: Decimal) -> Decimal:
    """Round a suggestion to a friendly number: steps of 5 from 20 up, whole numbers below, never under 1."""
    if x >= 20:
        return max(Decimal(5), (x / 5).quantize(Decimal(1), ROUND_HALF_UP) * 5)
    return max(Decimal(1), x.quantize(Decimal(1), ROUND_HALF_UP))


@dataclass(frozen=True)
class Suggestion:
    percent: int
    raise_to: Decimal
    lower_to: Decimal
    nudge_lower: bool          # at or under 60%: gently suggest the smaller goal
    nudge_raise: bool          # hit it: suggest a little more


def suggest(target: Decimal, done: Decimal) -> Suggestion:
    pct = done / target if target > 0 else Decimal(0)
    raise_to = max(nice(target * Decimal("1.1")), target + 1)
    if pct <= LOWER_AT:
        lower_to = nice(max(done, Decimal(1)) * Decimal("1.25"))
    else:
        lower_to = nice(target * Decimal("0.9"))
    lower_to = min(lower_to, target - 1) if target > 1 else Decimal(1)
    return Suggestion(int((pct * 100).quantize(Decimal(1), ROUND_HALF_UP)), raise_to, max(lower_to, Decimal(1)),
                      pct <= LOWER_AT, pct >= 1)


def on_pace(done: Decimal, target: Decimal, days: frozenset[int], today: date) -> Decimal:
    """Where the month ends at this pace (chosen days so far vs. all chosen days of the month)."""
    key = month_key(today)
    so_far = chosen_days(days, month_start(key), today + timedelta(days=1))
    total = chosen_days(days, month_start(key), month_end(key))
    if so_far == 0 or total == 0:
        return done
    return Decimal(math.floor(done * total / so_far))


def bar(done: Decimal, target: Decimal, square: str, cells: int = BAR_CELLS) -> str:
    """🟩🟩🟩⬛⬛… full only at 100%, empty only at 0 (like the goals card's progress bar)."""
    p = float(done / target) if target > 0 else 0.0
    p = max(0.0, min(1.0, p))
    filled = int(p * cells + 0.5)
    if p < 1:
        filled = min(filled, cells - 1)
    if p > 0:
        filled = max(filled, 1)
    return square * filled + EMPTY_SQUARE * (cells - filled)
