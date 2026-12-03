"""Daily Check-in Status board (master spec §8.3): one editable message per shared reporting date."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from ..domain.calendar import format_date
from .layout import CONTENT_MAX, mention, split_text


class BoardStatus(StrEnum):
    CHECKED_IN = "checked_in"
    PENDING = "pending"        # before the member's own local deadline
    OVERDUE = "overdue"        # after the member's local deadline, still unreported
    REST = "rest"              # not a required day for them, or exempt / paused
    UPCOMING = "upcoming"      # the member's local calendar hasn't reached this date
    LOST = "lost"              # challenge lost this week (shown only here, never double-listed)


@dataclass(frozen=True)
class BoardRow:
    user_id: int
    status: BoardStatus
    on_time: bool = True


SECTIONS = (
    (BoardStatus.CHECKED_IN, "✅ Checked in"),
    (BoardStatus.PENDING, "⏳ Pending"),
    (BoardStatus.UPCOMING, "🕐 Not open yet (their local date)"),
    (BoardStatus.OVERDUE, "❌ Overdue"),
    (BoardStatus.REST, "💤 Rest / paused"),
    (BoardStatus.LOST, "🚩 Challenge lost"),
)


def render_board(d: date, rows: Sequence[BoardRow], *, board_tz_label: str, limit: int = CONTENT_MAX) -> list[str]:
    """Return one or more message bodies. Mentions are rendered but callers must send with no pings."""
    by: dict[BoardStatus, list[BoardRow]] = {s: [] for s, _ in SECTIONS}
    for r in rows:
        by[r.status].append(r)
    lines = [f"📋 **DAILY CHECK-IN STATUS — {format_date(d)}** (check-in date)",
             f"_Each member's deadline is 11:59 AM the next day in their own time zone. Board date: {board_tz_label}._"]
    for status, label in SECTIONS:
        members = sorted(by[status], key=lambda r: r.user_id)
        if not members:
            continue
        lines.append(f"{label} ({len(members)}): " + " ".join(mention(r.user_id) for r in members))
        if status == BoardStatus.CHECKED_IN:
            late = sum(1 for r in members if not r.on_time)
            lines.append(f"   ↳ On time {len(members) - late} · Late {late}")
    total = len(rows)
    lines.append(f"_{total} enrolled member(s) for this date._" if total else "_No enrolled members for this date._")
    return split_text(lines, limit)
