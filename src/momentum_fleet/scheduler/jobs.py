"""When scheduled shared posts are due (pure)."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from ..domain.calendar import WeekId, get_zone, local_instant

WEEKDAY_INDEX = {d: i for i, d in enumerate(
    ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"))}
ANNOUNCEMENT_GRACE = timedelta(hours=6)  # after downtime, post late only within this window; never days later


def announcement_due(weekday: str, hhmm: str, tz_name: str, now: datetime) -> tuple[WeekId, datetime] | None:
    """(upcoming week, scheduled instant) when the shared weekly-setup announcement should be posted now."""
    tz = get_zone(tz_name)
    today = now.astimezone(tz).date()
    if today.weekday() != WEEKDAY_INDEX[weekday]:
        return None
    hh, mm = (int(x) for x in hhmm.split(":"))
    at = local_instant(today, time(hh, mm), tz)
    if not at <= now < at + ANNOUNCEMENT_GRACE:
        return None
    upcoming_monday = today + timedelta(days=7 - today.weekday())
    return WeekId.of(upcoming_monday), at
