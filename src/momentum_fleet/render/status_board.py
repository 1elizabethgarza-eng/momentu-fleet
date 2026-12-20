"""Daily check-in board in #who-checked-in (master spec §8.3; the day first and biggest: owner 2026-12-19): one editable
message per shared reporting date, for everyone checking in, in the challenge or not."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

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
    misses: int = 0            # required days past their deadline, still unreported this week (👀 each, one 🛟 once out)


# Owner 2026-12-12: ✅ checked in · ⏳ still has time · 👀 one per missed check-in (each late check-in takes one off) ·
# ⭐ out, but every missed day made up. Owner 2026-12-19: 🛟 out of the challenge, always just one (was a 💀 per miss).
CHECKED = "✅"
NOT_YET = "⏳"
MISSED = "👀"
OUT = "🛟"
MADE_UP = "⭐"
REST = "😴"   # was ➖, hard to see on a dark phone (owner 2026-12-19)
MAX_MARKS = 7
SECTIONS = (
    (BoardStatus.CHECKED_IN,),
    (BoardStatus.PENDING, BoardStatus.UPCOMING),
    (BoardStatus.OVERDUE,),
    (BoardStatus.REST,),
    (BoardStatus.LOST, BoardStatus.COMEBACK),
)


def marks(status: BoardStatus, misses: int) -> str:
    """The icons in front of a name (also used on the member's own goals card)."""
    n = min(misses, MAX_MARKS)
    if status == BoardStatus.COMEBACK:
        return MADE_UP
    if status == BoardStatus.LOST:
        return OUT
    first = {BoardStatus.CHECKED_IN: CHECKED, BoardStatus.PENDING: NOT_YET, BoardStatus.UPCOMING: NOT_YET,
             BoardStatus.REST: REST}.get(status, "")
    return first + MISSED * n if (first or n) else MISSED
DUE = (BoardStatus.CHECKED_IN, BoardStatus.PENDING, BoardStatus.UPCOMING, BoardStatus.OVERDUE)


def _name(r: BoardRow) -> str:
    who = f"<#{r.channel_id}>" if r.channel_id else mention(r.user_id)
    return f"{who} {STRICT_BADGE}" if r.strict else who


BOARD_NOTE = "Everyone with a goals card"   # fits one line on a phone


def render_board(d: date, rows: Sequence[BoardRow], *, board_tz_label: str, limit: int = CONTENT_MAX) -> list[str]:
    """Return one or more message bodies. Mentions are rendered but callers must send with no pings."""
    done = sum(1 for r in rows if r.status == BoardStatus.CHECKED_IN)
    due = sum(1 for r in rows if r.status in DUE)
    lines = [f"## {d:%A} Check-ins" + (f" · {done}/{due}" if due else ""), f"-# {d:%b} {d.day} · {BOARD_NOTE}"]
    for statuses in SECTIONS:
        members = sorted((r for r in rows if r.status in statuses), key=lambda r: (-r.misses, r.user_id))
        lines += [f"{marks(r.status, r.misses)} {_name(r)}" for r in members]   # one person per line (2026-12-09)
    if not rows:
        lines.append("Nobody this week yet.")
    return split_text(lines, limit)


# ------------------------------------------------------------------ weekly challenge posts (owner 2026-12-12)
# Two snapshots a week in #activities: Saturday, once every member's Friday check-in deadline has passed (the
# Mon–Fri crew is done), and Monday, once Sunday's has (final). ⛵ made it · ⏳ still going · 🛟/⭐ out ·
# 🏝️ on pause · a count of crew members not in the challenge (no names).

@dataclass(frozen=True)
class ChallengeView:
    week: int
    final: bool
    made: Sequence[str] = ()                     # names (#channel links)
    going: Sequence[str] = ()                    # Saturday only: check in on weekends too
    out: Sequence[tuple[str, str]] = ()          # (marks, name)
    paused: Sequence[str] = ()
    not_in: int = 0


CHALLENGE_NOTE = "How everyone in this week's challenge is doing"


def render_challenge(v: ChallengeView, limit: int = CONTENT_MAX) -> list[str]:
    title = "Final" if v.final else "So far"
    lines = [f"## ⛵ Boat Challenge · Week {v.week} · {title}", f"-# {CHALLENGE_NOTE}"]   # owner 2026-12-19
    if v.made:
        lines += ["-# Made it:" if v.final else "-# Done with their week:"] + [f"⛵ {n}" for n in v.made]
    if v.going:
        lines += ["-# Still going (weekend check-ins):"] + [f"⏳ {n}" for n in v.going]
    lines += [f"{m} {n}" for m, n in v.out]
    lines += [f"🏝️ {n}" for n in v.paused]
    if len(lines) == 2:
        lines.append("Nobody in the challenge this week.")
    if v.not_in:
        lines.append(f"-# ➕ {v.not_in} crew member{'s' if v.not_in != 1 else ''} not in this week's challenge")
    return split_text(lines, limit)
