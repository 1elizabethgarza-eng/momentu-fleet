"""Public reminders in quick-goals (owner request 2026-12-06). Pure: no Discord imports.

A member says when ("45m", "1h 30m", "2 hours", "90", "3pm", "15:30") and what for. Clock times are in the member's
own time zone; a time already past today means tomorrow.
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

MAX_PENDING = 10                    # per member, so the channel stays readable
WHAT_MAX = 100
MIN_DELAY = timedelta(minutes=1)
MAX_DELAY = timedelta(hours=24)

_UNIT = {"h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60, "hora": 60, "horas": 60,
         "m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1, "minuto": 1, "minutos": 1}
_PART = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]+)")
_CLOCK = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?$")


class WhenError(ValueError):
    pass


HELP = "Try **45m**, **1h 30m**, **2 hours**, **3pm** or **15:30**."


def _duration(text: str) -> timedelta | None:
    if text.isdigit():
        return timedelta(minutes=int(text))                     # a bare number = minutes
    parts = _PART.findall(text)
    if not parts or _PART.sub("", text).strip(" ,and"):
        return None
    minutes = 0.0
    for amount, unit in parts:
        if unit not in _UNIT:
            return None
        minutes += float(amount) * _UNIT[unit]
    return timedelta(minutes=round(minutes))


def _clock(text: str, now: datetime, tz: ZoneInfo) -> datetime | None:
    m = _CLOCK.match(text)
    if not m or (m.group(3) is None and m.group(2) is None):  # "3" alone is minutes, handled above
        return None
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    local_now = now.astimezone(tz)
    at = datetime.combine(local_now.date(), time(hour, minute), tz)
    if at <= local_now:
        at += timedelta(days=1)
    return at.astimezone(now.tzinfo)


def parse_when(text: str, now: datetime, tz: ZoneInfo) -> datetime:
    """When the reminder goes off (an aware instant). Raises WhenError with a friendly message."""
    t = re.sub(r"^(in|at|en|a las)\s+", "", " ".join(text.lower().split()))
    if not t:
        raise WhenError(f"Tell me when. {HELP}")
    delay = _duration(t)
    due = now + delay if delay is not None else _clock(t, now, tz)
    if due is None:
        raise WhenError(f"I didn't understand **{text.strip()[:30]}**. {HELP}")
    if due - now < MIN_DELAY:
        raise WhenError("Pick at least 1 minute from now.")
    if due - now > MAX_DELAY:
        raise WhenError("Reminders can be up to 24 hours away.")
    return due
