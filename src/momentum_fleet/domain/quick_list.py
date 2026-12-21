"""Reading a pasted list of quick goals (owner request 2026-12-20). Pure: no Discord imports.

One goal per line, with an optional time at the end of the line: "Laundry 3 pm", "Call Mom in 30 min", "Email Neil by
5", "Dishes tonight", "Gym". A length without "in" stays part of the goal ("Read 20 min"). The member's day runs until
4 AM, so night owls aren't cut off.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .reminders import _PART, _UNIT, WHAT_MAX

DAY_STARTS = 4     # 4 AM, the member's own time
_BULLET = re.compile(r"^\s*(?:[-*•·▪◦–]\s+|\d{1,2}[.)]\s+)?(?:\[[ xX]?\]\s*|[☐⬜□]\s*)?")
_CLOCK = re.compile(r"(?:^|\s)(?P<pre>by|at|before|due|@)?\s*(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*"
                    r"(?P<ap>am|pm|a\.m\.?|p\.m\.?)?$", re.I)
_IN = re.compile(r"(?:^|\s)in\s+((?:\d+(?:\.\d+)?\s*[a-z]+[\s,]*(?:and\s+)?)+)$", re.I)
_WORDS = (("by noon", 12), ("before noon", 12), ("at noon", 12), ("this morning", 12), ("in the morning", 12),
          ("this afternoon", 17), ("in the afternoon", 17), ("this evening", 20), ("in the evening", 20),
          ("tonight", 21), ("by midnight", 24), ("before midnight", 24), ("at midnight", 24))


@dataclass(frozen=True)
class Item:
    what: str
    due: datetime | None = None
    late: bool = False       # a time was given, but it isn't left in their day: no timer


def day_of(now: datetime, tz: ZoneInfo) -> date:
    """The member's quick-goals day: it changes at 4 AM their time, not at midnight."""
    return (now.astimezone(tz).replace(tzinfo=None) - timedelta(hours=DAY_STARTS)).date()


def day_end(now: datetime, tz: ZoneInfo) -> datetime:
    return datetime.combine(day_of(now, tz) + timedelta(days=1), time(DAY_STARTS), tz)


def _at(now: datetime, tz: ZoneInfo, hour: int, minute: int = 0) -> datetime:
    """That time on the member's current day; hours before 4 AM belong to the night after."""
    day = day_of(now, tz) + timedelta(days=1 if hour < DAY_STARTS or hour == 24 else 0)
    return datetime.combine(day, time(hour % 24, minute), tz)


def _clock(m: re.Match, now: datetime, tz: ZoneInfo) -> datetime | None:
    hour, minute, ap = int(m["h"]), int(m["m"] or 0), (m["ap"] or "").replace(".", "").lower()
    if minute > 59 or (not ap and m["m"] is None and not m["pre"]):
        return None                                 # "Read chapter 5": just a number
    if ap or 1 <= hour <= 12:
        if not 1 <= hour <= 12:
            return None
        options = [hour % 12 + (12 if ap == "pm" else 0)] if ap else [hour % 12, hour % 12 + 12]
        times = [_at(now, tz, h, minute) for h in options]      # "by 5": the next 5 o'clock
        return min((t for t in times if t > now), default=max(times))
    return _at(now, tz, hour, minute) if hour <= 23 else None


def read_line(line: str, now: datetime, tz: ZoneInfo) -> Item | None:
    text = " ".join(_BULLET.sub("", line, count=1).split()).replace("*", "").replace("~", "")
    if not text:
        return None
    due, rest = None, text
    if m := _IN.search(text):
        parts = _PART.findall(m[1].lower())
        if parts and all(u in _UNIT for _, u in parts):
            due, rest = now + timedelta(minutes=round(sum(float(n) * _UNIT[u] for n, u in parts))), text[:m.start()]
    elif m := _CLOCK.search(text):
        due = _clock(m, now, tz)
        rest = text[:m.start()] if due else text
    else:
        low = text.lower()
        for word, hour in _WORDS:
            if low.endswith(word) and (len(low) == len(word) or low[-len(word) - 1] == " "):
                due, rest = _at(now, tz, hour), text[:-len(word)]
                break
    rest = rest.strip(" ,·-–|@")
    if not rest:                                    # only a time: keep it as the goal's text
        return Item(text[:WHAT_MAX])
    if due is not None and not now < due <= day_end(now, tz):
        return Item(rest[:WHAT_MAX], late=True)
    return Item(rest[:WHAT_MAX], due)


def read_list(text: str, now: datetime, tz: ZoneInfo) -> list[Item]:
    return [i for i in (read_line(x, now, tz) for x in text.splitlines()) if i is not None]
