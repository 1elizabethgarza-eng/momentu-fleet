"""🔥 Strong Comebacks (owner request 2026-12-06): recognition in the weekly report, separate from ranking.

A member made a strong comeback when, after their last missed required check-in (no check-in by the deadline,
or a late one), they checked in on time for every remaining required day of the week, and there were at least
MIN_DAYS of them. Members removed from the challenge can qualify too. No points; scores and history are untouched.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date

MIN_DAYS = 3


def comeback_days(required: Iterable[date], on_time_by_day: Mapping[date, bool], min_days: int = MIN_DAYS) -> int:
    """How many on-time required days followed the member's last miss, or 0 when it isn't a strong comeback."""
    days = sorted(set(required))
    misses = [d for d in days if not on_time_by_day.get(d, False)]
    if not misses:
        return 0       # never fell behind: that's a perfect week, not a comeback
    after = [d for d in days if d > misses[-1]]
    return len(after) if len(after) >= min_days else 0
