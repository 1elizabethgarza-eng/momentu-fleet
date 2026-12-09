"""Daily Check-in Status board (master spec §8.3): one editable message per shared reporting date."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from ..domain.calendar import format_date
from ..texts.messages import STRICT_BADGE
from .layout import CONTENT_MAX, mention, split_text


class BoardStatus(StrEnum):
    CHECKED_IN = "checked_in"
    PENDING = "pending"        # before the member's own local deadline
    OVERDUE = "overdue"        # after the member's local deadline, still unreported
    REST = "rest"              # not a required day for them, or exempt / paused
    UPCOMING = "upcoming"      # the member's local calendar hasn't reached this date
    LOST = "lost"              # challenge lost this week (shown only here, never double-listed)
    COMEBACK = "comeback"      # out of the challenge but checked in anyway today: 🌟 (owner 2026-12-09)


@dataclass(frozen=True)
class BoardRow:
    user_id: int
    status: BoardStatus
    on_time: bool = True
    strict: bool = False       # shown with the ⚔️ Strict mode badge
    personal: bool = False     # late joiner ("just for me" week): listed and counted like everyone (owner 2026-12-09)
    channel_id: int | None = None   # their goals channel: shown as a tappable #link that never says "Unknown User"


# Owner 2026-12-09: short, the same icons as the goals cards' crew line, no explanations.
NOT_YET = "👀"
CHECKED = "✅"   # the board uses ✅ (the cards' crew line keeps ⛵), owner 2026-12-09
SECTIONS = (
    ((BoardStatus.CHECKED_IN,), CHECKED),
    ((BoardStatus.PENDING, BoardStatus.UPCOMING, BoardStatus.OVERDUE), NOT_YET),
    ((BoardStatus.REST,), "➖"),
    ((BoardStatus.COMEBACK,), "🌟"),
    ((BoardStatus.LOST,), "💀"),
)
DUE = (BoardStatus.CHECKED_IN, BoardStatus.PENDING, BoardStatus.UPCOMING, BoardStatus.OVERDUE)


def _name(r: BoardRow) -> str:
    who = f"<#{r.channel_id}>" if r.channel_id else mention(r.user_id)
    return f"{who} {STRICT_BADGE}" if r.strict else who


def render_board(d: date, rows: Sequence[BoardRow], *, board_tz_label: str, limit: int = CONTENT_MAX) -> list[str]:
    """Return one or more message bodies. Mentions are rendered but callers must send with no pings."""
    done = sum(1 for r in rows if r.status == BoardStatus.CHECKED_IN)
    due = sum(1 for r in rows if r.status in DUE)
    lines = [f"📋 **Fleet status · {format_date(d)}**" + (f" · {done}/{due}" if due else "")]
    for statuses, icon in SECTIONS:
        members = sorted((r for r in rows if r.status in statuses), key=lambda r: r.user_id)
        if members:
            lines += [f"{icon} {_name(r)}" for r in members]   # one person per line (owner 2026-12-09)
    if not rows:
        lines.append("Nobody this week yet.")
    return split_text(lines, limit)
