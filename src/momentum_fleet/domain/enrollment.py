"""Weekly enrollment rules (master spec §2.2, §3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from .calendar import WeekId, local_date, registration_closes, registration_open
from .goals import ALL_DAYS, WEEKDAYS


class EnrollmentStatus(StrEnum):
    ENROLLED = "enrolled"
    LOST = "lost"            # three consecutive missed required check-ins (ranking only)
    WITHDRAWN = "withdrawn"  # admin-approved full-week withdrawal (not "lost")


class Mode(StrEnum):
    PROOF = "proof"
    HONOR = "honor"


SCHEDULE_PRESETS: dict[str, frozenset[int]] = {
    "mon_fri": WEEKDAYS,
    "every_day": ALL_DAYS,
}


@dataclass(frozen=True)
class EnrollmentWindow:
    week: WeekId
    open: bool
    closes_at: datetime


def window(week: WeekId, tz: ZoneInfo, now: datetime) -> EnrollmentWindow:
    return EnrollmentWindow(week, registration_open(week, tz, now), registration_closes(week, tz))


def can_confirm(week: WeekId, tz: ZoneInfo, now: datetime, goal_count: int, active_days: frozenset[int]) -> list[str]:
    errors: list[str] = []
    if not registration_open(week, tz, now):
        errors.append("Registration for this week is closed (it runs Sunday 12:00 AM – Monday 11:59 AM, your local time).")
    if goal_count == 0:
        errors.append("Add at least one goal.")
    if not active_days:
        errors.append("Choose at least one active check-in day (or use Pause instead).")
    return errors


def can_edit_definitions(week: WeekId, tz: ZoneInfo, now: datetime, has_entries: bool) -> bool:
    """Goal definitions/schedule may change until registration closes, and only before anything is logged."""
    return registration_open(week, tz, now) and not has_entries


def tracker_due_at(week: WeekId, tz: ZoneInfo, confirmed_at: datetime) -> datetime:
    """Right away, even on Sunday, so others can see and talk about the goals before the week starts (owner
    request 2026-12-06). Check-ins still only open Monday: an early tap says the week hasn't started yet."""
    return confirmed_at


def first_reportable_date(week: WeekId, tz: ZoneInfo, confirmed_at: datetime) -> date:
    """Dates before enrollment may not be added (except audited admin corrections)."""
    return max(week.monday, local_date(confirmed_at, tz))


def required_days(week: WeekId, active_days: frozenset[int], first_allowed: date) -> list[date]:
    return [d for d in week.days() if d.weekday() in active_days and d >= first_allowed]
