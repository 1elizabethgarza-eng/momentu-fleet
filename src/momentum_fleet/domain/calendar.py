"""Calendar, ISO week and deadline rules (master spec §2.2).

All instants are timezone-aware UTC datetimes. All member-facing rules are evaluated in the member's
own IANA time zone using ``zoneinfo``. Deadlines are computed from local calendar dates, never by
adding 24 hours, so DST changes are handled correctly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

NOON = time(12, 0)
REMINDER_TIME = time(20, 0)               # same-day check-in reminder (deadline 11:59 PM)
REGISTRATION_REMINDER_TIME = time(9, 0)   # Sunday 'join this week' reminder
STRICT_REMINDER_TIME = time(9, 0)         # Monday 'you chose Strict mode' reminder
NOON_WARNING_TIME = time(10, 0)           # normal mode: 10 AM 'until noon' reminder (owner 2026-12-10)
STRICT_WARNING_TIME = time(22, 0)         # Strict: 10 PM 'last chance' reminder (owner 2026-12-12)
MIDNIGHT = time(0, 0)

WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WEEKDAY_LETTERS = ("M", "T", "W", "T", "F", "S", "S")

_WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")


# --------------------------------------------------------------------------- ISO weeks


@dataclass(frozen=True, order=True)
class WeekId:
    """An ISO year + ISO week, e.g. 2027-W01. Never use the week number alone."""

    iso_year: int
    iso_week: int

    def __post_init__(self) -> None:
        # date.fromisocalendar validates the combination (e.g. W53 only exists in some years).
        date.fromisocalendar(self.iso_year, self.iso_week, 1)

    @classmethod
    def of(cls, d: date) -> WeekId:
        iso = d.isocalendar()
        return cls(iso.year, iso.week)

    @classmethod
    def parse(cls, text: str) -> WeekId:
        m = _WEEK_RE.match(text.strip())
        if not m:
            raise ValueError(f"Invalid ISO week: {text!r} (expected e.g. 2027-W01)")
        return cls(int(m.group(1)), int(m.group(2)))

    def __str__(self) -> str:
        return f"{self.iso_year}-W{self.iso_week:02d}"

    @property
    def short(self) -> str:
        return f"W{self.iso_week:02d}"

    @property
    def monday(self) -> date:
        return date.fromisocalendar(self.iso_year, self.iso_week, 1)

    @property
    def sunday(self) -> date:
        return self.monday + timedelta(days=6)

    def days(self) -> list[date]:
        return [self.monday + timedelta(days=i) for i in range(7)]

    def contains(self, d: date) -> bool:
        return self.monday <= d <= self.sunday

    def next(self) -> WeekId:
        return WeekId.of(self.monday + timedelta(days=7))

    def prev(self) -> WeekId:
        return WeekId.of(self.monday - timedelta(days=7))

    def ordinal(self) -> int:
        """Monotonic index (weeks since 0001-01-01's ISO week) for deterministic rotations."""
        return self.monday.toordinal() // 7


# --------------------------------------------------------------------------- time zones

_ALLOWED_PREFIXES = (
    "Africa/", "America/", "Antarctica/", "Arctic/", "Asia/", "Atlantic/", "Australia/",
    "Europe/", "Indian/", "Pacific/",
)


@lru_cache(maxsize=1)
def _canonical_zones() -> frozenset[str]:
    return frozenset(z for z in available_timezones() if z.startswith(_ALLOWED_PREFIXES) or z == "UTC")


def is_valid_timezone(name: str) -> bool:
    """True only for region-style IANA names (e.g. America/Chicago) or UTC.

    Ambiguous abbreviations such as CST or IST and legacy aliases such as US/Central are rejected.
    """
    return name in _canonical_zones()


def get_zone(name: str) -> ZoneInfo:
    if not is_valid_timezone(name):
        raise ValueError(
            f"Unknown or ambiguous time zone {name!r}. Use an IANA name such as America/Chicago."
        )
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:  # pragma: no cover - guarded above
        raise ValueError(f"Unknown time zone {name!r}") from exc


def search_timezones(query: str, limit: int = 25) -> list[str]:
    """Autocomplete helper. Discord allows at most 25 choices."""
    q = query.strip().lower().replace(" ", "_")
    zones = sorted(_canonical_zones())
    if not q:
        popular = [
            "America/Chicago", "America/New_York", "America/Denver", "America/Los_Angeles",
            "America/Mexico_City", "America/Bogota", "America/Sao_Paulo", "Europe/London",
            "Europe/Madrid", "Europe/Berlin", "Africa/Lagos", "Asia/Dubai", "Asia/Kolkata",
            "Asia/Manila", "Asia/Singapore", "Asia/Tokyo", "Australia/Sydney", "Pacific/Auckland", "UTC",
        ]
        return popular[:limit]
    starts = [z for z in zones if z.lower().split("/")[-1].startswith(q) or z.lower().startswith(q)]
    contains = [z for z in zones if q in z.lower() and z not in starts]
    return (starts + contains)[:limit]


# --------------------------------------------------------------------------- local <-> UTC


def local_instant(d: date, t: time, tz: ZoneInfo) -> datetime:
    """UTC instant of local wall-clock time ``t`` on local date ``d``.

    For a wall time that does not exist (DST gap), zoneinfo applies the pre-transition offset,
    which yields an instant just after the gap — acceptable for midnight/noon boundaries.
    """
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC)


def local_date(instant: datetime, tz: ZoneInfo) -> date:
    return instant.astimezone(tz).date()


def local_now(instant: datetime, tz: ZoneInfo) -> datetime:
    return instant.astimezone(tz)


# --------------------------------------------------------------------------- deadlines


def checkin_deadline(d: date, tz: ZoneInfo, *, strict: bool) -> datetime:
    """When the check-in for active date D stops being on time (exclusive), local time.

    Normal mode (owner 2026-12-10, like the old server): noon the next day, displayed as 11:59 AM on D+1.
    Strict mode: the same day, before 00:00 on D+1, displayed as 11:59 PM on D.
    """
    return local_instant(d + timedelta(days=1), MIDNIGHT if strict else NOON, tz)


def is_on_time(submitted: datetime, d: date, tz: ZoneInfo, *, strict: bool) -> bool:
    return submitted < checkin_deadline(d, tz, strict=strict)


def open_day(now: datetime, tz: ZoneInfo, *, strict: bool) -> date:
    """The day a member is still checking in for: yesterday until noon in normal mode, otherwise today."""
    local = now.astimezone(tz)
    if not strict and local.time() < NOON:
        return local.date() - timedelta(days=1)
    return local.date()


def reminder_due(d: date, tz: ZoneInfo, *, strict: bool) -> datetime:
    """The one reminder for date D, 2 hours before its deadline (owner 2026-12-12): 10 AM on D+1, or 10 PM on D
    in Strict mode."""
    if strict:
        return local_instant(d, STRICT_WARNING_TIME, tz)
    return local_instant(d + timedelta(days=1), NOON_WARNING_TIME, tz)


def reminder_instant(d: date, tz: ZoneInfo, at: time | None = None) -> datetime:
    """Private pre-deadline reminder for date D: 8:00 PM local on D, or the member's chosen time."""
    return local_instant(d, at or REMINDER_TIME, tz)


# Any whole hour from 6 AM to 10 PM (owner request 2026-12-07: "during the day" too). Daily reminder: one of these
# or "off". Final warning (the day one more miss removes them from the challenge): one of these, never off.
REMINDER_CHOICES = tuple(f"{h:02d}:00" for h in range(6, 23))
QUIET_UNTIL = time(8, 0)   # owner 2026-12-09: nothing that notifies goes out between midnight and 8 AM


def not_before_morning(now: datetime, tz: ZoneInfo) -> datetime:
    """``now``, or 8 AM local today when ``now`` falls between midnight and 8 AM there (quiet night hours)."""
    local = now.astimezone(tz)
    if local.time() >= QUIET_UNTIL:
        return now
    return datetime.combine(local.date(), QUIET_UNTIL, tz).astimezone(now.tzinfo)


WARNING_TIME = time(18, 0)                 # default final-warning time


def parse_warning(value: str | None) -> time:
    """A stored final-warning setting as a time (default 6 PM)."""
    if value in REMINDER_CHOICES:
        return time(int(value[:2]), 0)
    return WARNING_TIME


def parse_reminder(value: str | None) -> time | None:
    """A stored reminder setting as a time; None means 'off'. Unknown values fall back to the default."""
    if value == "off":
        return None
    if value in REMINDER_CHOICES:
        hh, mm = value.split(":")
        return time(int(hh), int(mm))
    return REMINDER_TIME


def registration_opens(week: WeekId, tz: ZoneInfo) -> datetime:
    """Enrollment for ``week`` opens Sunday 00:00 local (the day before its Monday)."""
    return local_instant(week.monday - timedelta(days=1), MIDNIGHT, tz)


def registration_closes(week: WeekId, tz: ZoneInfo) -> datetime:
    """Enrollment closes Monday 12:00 local (exclusive). Displayed as Monday 11:59 AM."""
    return local_instant(week.monday, NOON, tz)


def registration_open(week: WeekId, tz: ZoneInfo, now: datetime) -> bool:
    return registration_opens(week, tz) <= now < registration_closes(week, tz)


def enrollable_week(tz: ZoneInfo, now: datetime) -> WeekId | None:
    """The week a member can register for right now, if any.

    Sunday (any time) -> the upcoming week. Monday before noon -> the current week.
    """
    today = local_date(now, tz)
    if today.weekday() == 6:
        week = WeekId.of(today + timedelta(days=1))
    else:
        week = WeekId.of(today)
    return week if registration_open(week, tz, now) else None


def next_registration_opening(tz: ZoneInfo, now: datetime) -> datetime:
    """Start of the next registration window that has not opened yet (or the current one if open)."""
    week = enrollable_week(tz, now)
    if week is not None:
        return registration_opens(week, tz)
    today = local_date(now, tz)
    upcoming = WeekId.of(today).next()
    return registration_opens(upcoming, tz)


def tracker_publish_instant(week: WeekId, tz: ZoneInfo) -> datetime:
    """New tracker appears Monday 00:00 local (or immediately if confirmed after that)."""
    return local_instant(week.monday, MIDNIGHT, tz)


def week_finalize_instant(week: WeekId, tz: ZoneInfo) -> datetime:
    """A member's week is finalized at Monday noon local after the week (= Sunday's normal-mode deadline,
    the later of the two modes; owner 2026-12-10)."""
    return checkin_deadline(week.sunday, tz, strict=False)


def format_local(instant: datetime, tz: ZoneInfo, with_date: bool = True) -> str:
    """Human-friendly local time, e.g. 'Mon, Jan 4 · 11:59 AM'."""
    lt = instant.astimezone(tz)
    hour = lt.strftime("%I:%M %p").lstrip("0")
    if not with_date:
        return hour
    return f"{lt.strftime('%a')}, {lt.strftime('%b')} {lt.day} · {hour}"


def format_deadline(d: date, tz: ZoneInfo, *, strict: bool) -> str:
    """Display the last allowed minute of the check-in for date D (11:59 AM on D+1, or 11:59 PM on D if Strict)."""
    last_minute = checkin_deadline(d, tz, strict=strict) - timedelta(minutes=1)
    return format_local(last_minute, tz)


def format_date(d: date) -> str:
    return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}"
