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


REFLECTION_SLOTS = {0: "mon", 2: "wed", 6: "sun"}
REFLECTION_TIME = time(9, 0)


def reflection_due(tz_name: str, now: datetime) -> tuple[str, WeekId, datetime] | None:
    """(slot, current week, instant) for an optional reflection prompt due now (09:00, same 6-hour grace)."""
    tz = get_zone(tz_name)
    today = now.astimezone(tz).date()
    slot = REFLECTION_SLOTS.get(today.weekday())
    if slot is None:
        return None
    at = local_instant(today, REFLECTION_TIME, tz)
    if not at <= now < at + ANNOUNCEMENT_GRACE:
        return None
    return slot, WeekId.of(today), at


WINS_WEEKDAY = 4           # Friday: a quiet day on main-board (owner 2026-12-28)
WINS_TIME = time(12, 0)


def wins_due(tz_name: str, now: datetime) -> tuple[WeekId, datetime] | None:
    """(this week, instant) when "Share your wins" is due on main-board: Friday noon, same 6-hour grace."""
    tz = get_zone(tz_name)
    today = now.astimezone(tz).date()
    if today.weekday() != WINS_WEEKDAY:
        return None
    at = local_instant(today, WINS_TIME, tz)
    if not at <= now < at + ANNOUNCEMENT_GRACE:
        return None
    return WeekId.of(today), at


VOICE_CALL_WEEKDAY = 3     # Thursday
VOICE_CALL_TIME = time(9, 0)


def voice_call_due(tz_name: str, now: datetime) -> tuple[WeekId, datetime] | None:
    """(this week, instant) when the podcast's call for voice notes is due: Thursday 09:00, same 6-hour grace."""
    tz = get_zone(tz_name)
    today = now.astimezone(tz).date()
    if today.weekday() != VOICE_CALL_WEEKDAY:
        return None
    at = local_instant(today, VOICE_CALL_TIME, tz)
    if not at <= now < at + ANNOUNCEMENT_GRACE:
        return None
    return WeekId.of(today), at


PANEL_REPOST_TIME = time(6, 0)     # owner choice 2026-12-06: Neil's daily 6 AM Central call
PANEL_REPOST_GRACE = timedelta(hours=3)


def panel_repost_due(tz_name: str, now: datetime) -> tuple[str, datetime] | None:
    """(local date, instant) when the quick-goals Reminders panel is re-posted at the bottom: daily 06:00."""
    tz = get_zone(tz_name)
    today = now.astimezone(tz).date()
    at = local_instant(today, PANEL_REPOST_TIME, tz)
    if not at <= now < at + PANEL_REPOST_GRACE:
        return None
    return today.isoformat(), at
