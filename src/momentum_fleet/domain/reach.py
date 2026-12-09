"""Reach-a-number goals: pure helpers (owner request 2026-12-09, docs/REACH_GOALS_PLAN.md).

A goal goes from a start value to a target, up (push-ups 20 → 50) or down (weight 185 → 150, a 5 km run 30:00 → 25:00).
Times are kept in seconds and shown as m:ss (or h:mm:ss).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .goals import format_amount, parse_amount

ARROWS = re.compile(r"\s*(?:→|->|=>|\bto\b)\s*", re.IGNORECASE)
TIME = re.compile(r"^(\d{1,3}):([0-5]\d)(?::([0-5]\d))?$")
NUMBER_THEN_UNIT = re.compile(r"^([\d.,:]+)\s*(.*)$")
PACE_SLACK = Decimal("0.05")       # within 5 points of the straight line counts as on pace
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


class ReachInputError(ValueError):
    """A user-facing reason."""


def parse_value(text: str) -> tuple[Decimal, bool]:
    """'182.4' -> (182.4, False); '25:30' -> (1530, True); '1:02:03' -> (3723, True)."""
    t = text.strip()
    m = TIME.match(t)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
        seconds = a * 3600 + b * 60 + int(c) if c is not None else a * 60 + b
        return Decimal(seconds), True
    try:
        return parse_amount(t), False
    except ValueError as exc:
        raise ReachInputError(str(exc)) from exc


def format_value(v: Decimal, is_time: bool) -> str:
    if not is_time:
        return format_amount(v)
    s = int(v)
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


@dataclass(frozen=True)
class Range:
    start: Decimal
    target: Decimal
    unit: str
    is_time: bool


def _split(part: str) -> tuple[str, str]:
    m = NUMBER_THEN_UNIT.match(part.strip())
    if not m:
        raise ReachInputError("Write it like **185 to 150 lb** or **30:00 to 25:00 min**.")
    return m.group(1), m.group(2).strip()


def parse_range(text: str) -> Range:
    """'185 to 150 lb', '185 lb → 150 lb', '30:00 -> 25:00 min', '20 to 50 push-ups'."""
    parts = ARROWS.split(text.strip(), maxsplit=1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ReachInputError("Write where you are now and your target, like **185 to 150 lb** or "
                              "**30:00 to 25:00 min**.")
    (a, unit_a), (b, unit_b) = _split(parts[0]), _split(parts[1])
    start, t1 = parse_value(a)
    target, t2 = parse_value(b)
    if t1 != t2:
        raise ReachInputError("Use the same kind of number on both sides, like **30:00 to 25:00**.")
    if start == target:
        raise ReachInputError("Your target should be different from where you are now.")
    return Range(start, target, (unit_b or unit_a)[:20], t1)


def parse_deadline(text: str, today: date) -> date | None:
    """Optional: 'Mar 1', 'March 1', '3/1', '2027-03-01'. A month/day already past means next year."""
    t = text.strip().lower().replace(",", " ")
    if not t:
        return None
    d: date | None = None
    explicit = False                     # a year was written
    try:
        if re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", t):
            y, m, dd = (int(x) for x in t.split("-"))
            d, explicit = date(y, m, dd), True
        elif re.match(r"^\d{1,2}/\d{1,2}(/\d{2,4})?$", t):
            bits = [int(x) for x in t.split("/")]
            explicit = len(bits) == 3
            y = bits[2] if explicit else today.year
            d = date(y + 2000 if y < 100 else y, bits[0], bits[1])
        else:
            words = t.split()
            if len(words) in (2, 3) and words[0][:3] in MONTHS and all(w.isdigit() for w in words[1:]):
                explicit = len(words) == 3
                d = date(int(words[2]) if explicit else today.year, MONTHS[words[0][:3]], int(words[1]))
    except ValueError:
        d = None
    if d is None:
        raise ReachInputError("Write the date like **Mar 1** or **2027-03-01**, or leave it blank.")
    if d <= today and not explicit:
        d = d.replace(year=d.year + 1)
    if d <= today:
        raise ReachInputError("The date should be in the future.")
    return d


def going_down(start: Decimal, target: Decimal) -> bool:
    return target < start


def fraction(start: Decimal, current: Decimal, target: Decimal) -> Decimal:
    """How far from start to target, 0..1 (going the wrong way counts as 0)."""
    span = target - start
    if span == 0:
        return Decimal(1)
    return max(Decimal(0), min(Decimal(1), (current - start) / span))


def reached(start: Decimal, current: Decimal, target: Decimal) -> bool:
    return current <= target if going_down(start, target) else current >= target


def change_text(start: Decimal, current: Decimal, is_time: bool) -> str:
    """'🔻2.6' / '🔺4' / '±0' since the start."""
    diff = current - start
    if diff == 0:
        return "±0"
    return ("🔻" if diff < 0 else "🔺") + format_value(abs(diff), is_time)


def pace(start: Decimal, current: Decimal, target: Decimal, began: date, today: date, deadline: date | None) -> str:
    """'' without a deadline, else 'ahead', 'on pace' or 'behind' against a straight line from start to deadline."""
    if deadline is None or deadline <= began:
        return ""
    if today >= deadline:
        return "reached" if reached(start, current, target) else "past"
    expected = Decimal((today - began).days) / Decimal((deadline - began).days)
    got = fraction(start, current, target)
    if got >= expected + PACE_SLACK:
        return "ahead"
    if got >= expected - PACE_SLACK:
        return "on pace"
    return "behind"
