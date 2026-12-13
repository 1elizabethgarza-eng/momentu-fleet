"""Pause / Vacation rules (master spec §8.4 + owner's return-reminder requirement).

* Members pick a start date and a REQUIRED return date (first local day back).
* While not enrolled, a pause simply suppresses registration reminders and strikes for those dates.
* Once enrolled, a midweek pause becomes an exception REQUEST that an admin approves (prospective only).
* On the return date at 09:00 local, one private welcome-back reminder with a Weekly Setup button.
  It respects the registration window and never enrolls anyone automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from .calendar import WeekId, enrollable_week, local_date, local_instant, next_registration_opening

RETURN_REMINDER_TIME = time(9, 0)
MAX_PAUSE_DAYS = 60    # owner 2026-12-12: two months (was 120); "Not sure yet" ends after 60 days too


class PauseStatus(StrEnum):
    SCHEDULED = "scheduled"   # future or active
    ENDED = "ended"           # reached return date
    CANCELLED = "cancelled"   # member resumed early or cancelled


@dataclass(frozen=True)
class PausePlan:
    start: date
    return_date: date   # first day back (not paused)

    def covers(self, d: date) -> bool:
        return self.start <= d < self.return_date

    def covers_week(self, week: WeekId) -> bool:
        return self.start <= week.monday and week.sunday < self.return_date


def validate_plan(start: date, return_date: date | None, today_local: date) -> list[str]:
    errors: list[str] = []
    if return_date is None:
        errors.append("Please choose your return date.")
        return errors
    if start < today_local:
        errors.append("A pause can't start in the past.")
    if return_date <= start:
        errors.append("Your return date must be after the pause starts.")
    if (return_date - start).days > MAX_PAUSE_DAYS:
        errors.append(f"Pauses are limited to {MAX_PAUSE_DAYS} days. You can always extend later.")
    return errors


def return_reminder_at(plan: PausePlan, tz: ZoneInfo) -> datetime:
    return local_instant(plan.return_date, RETURN_REMINDER_TIME, tz)


def return_reminder_expires(plan: PausePlan, tz: ZoneInfo) -> datetime:
    """If the bot was down at 09:00, it may still send later that same local day — never on a later date."""
    return local_instant(plan.return_date + timedelta(days=1), time(0, 0), tz)


def return_reminder_dedupe_key(pause_id: int, plan: PausePlan) -> str:
    return f"pause_return:{pause_id}:{plan.return_date.isoformat()}"


@dataclass(frozen=True)
class ReturnContext:
    """What the welcome-back message should say about registration."""

    window_open: bool
    week: WeekId | None           # week the member can join now (if open)
    next_opening: datetime        # next window opening (UTC) when closed


def return_context(tz: ZoneInfo, now: datetime) -> ReturnContext:
    week = enrollable_week(tz, now)
    return ReturnContext(week is not None, week, next_registration_opening(tz, now))


def suppresses_sunday_reminder(plan: PausePlan, tz: ZoneInfo, now: datetime) -> bool:
    """On a Sunday return date the welcome-back replaces the generic registration reminder."""
    today = local_date(now, tz)
    return today == plan.return_date and today.weekday() == 6


def exempt_dates(plan: PausePlan, week: WeekId, approved_from: date) -> list[date]:
    """Dates exempted by an admin-approved midweek exception: prospective only, never the past."""
    return [d for d in week.days() if plan.covers(d) and d >= approved_from]
