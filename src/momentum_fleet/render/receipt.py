"""Daily check-in summary posted in the member's channel (master spec §6.3). Corrections edit the same message."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from ..domain.calendar import WeekId, format_date
from ..domain.checkin import Entry, EntryStatus
from ..domain.goals import GoalDef, format_amount
from ..domain.themes import Theme
from .layout import CONTENT_MAX, truncate


@dataclass(frozen=True)
class ProofLink:
    goal_key: str
    jump_url: str
    unavailable: bool = False


def timing_label(required: bool, on_time: bool) -> str:
    if not required:
        return "🌿 Voluntary rest-day report"
    return "✅ On time" if on_time else "🕒 Late report"


def headline(member_mention: str, done: int, reported: int, required: bool, on_time: bool,
             strict: bool = False) -> str:
    """First line, the part a phone or watch notification shows (owner 2026-12-07): who checked in, that day's
    goals done, and whether it was on time. Strict mode (owner 2026-12-09): the day's percentage instead of
    "On time", so the crew sees it in the notification."""
    if not required:
        icon, when = "🌿", "Rest day"
    else:
        icon, when = ("✅", "On time") if on_time else ("⏰", "Late")
        if strict and reported:   # every goal skipped (nothing due today): keep On time / Late, not a fake 100%
            when = f"{round(100 * done / reported)}%"
    return f"{icon} {member_mention} · {when} · {done}/{reported} goals"


def day_counts(goals: Sequence[GoalDef], all_entries: Sequence[Entry], day: date) -> tuple[int, int]:
    """(goals done that day, goals that counted that day). "Skip / do later" doesn't count (owner 2026-12-09): a
    3-times-a-week goal, a numeric total or a one-time task skipped on a day it isn't planned isn't a miss, so
    only ❌ Missed takes a day below 100%."""
    day_entries = {e.goal_key: e for e in all_entries if e.day == day and e.status != EntryStatus.SKIP}
    reported = sum(1 for g in goals if g.lineage_key in day_entries)
    done = sum(1 for g in goals if (e := day_entries.get(g.lineage_key)) is not None
               and e.status == EntryStatus.DONE and e.amount > 0)
    return done, reported


def status_text(goal: GoalDef, entry: Entry) -> str:
    if entry.status == EntryStatus.MISSED:
        return "❌ Missed"
    if entry.status == EntryStatus.SKIP:
        return "⏩ Skip / do later"
    if goal.is_quantity:
        unit = f" {goal.unit}" if goal.unit else (" session(s)" if goal.type.value == "flexible" else "")
        return f"✅ +{format_amount(entry.amount)}{unit}"
    return "✅ Done"


def render_receipt(
    *, member_mention: str, week: WeekId, day: date, required: bool, on_time: bool, theme: Theme,
    goals: Sequence[GoalDef], all_entries: Sequence[Entry], proofs: Sequence[ProofLink], corrected: bool = False,
    strict: bool = False,
) -> str:
    done_today, reported = day_counts(goals, all_entries, day)
    # One line (owner 2026-12-07): everything else is on the goals card posted just below. Extras only when they
    # matter: the date for a late report, a correction mark, the photo link.
    first = headline(member_mention, done_today, reported, required, on_time, strict)
    if required and not on_time:
        first += f" · {format_date(day)}"
    if corrected:
        first += " · ✏️ corrected"
    lines = [first]
    links = []
    for p in proofs:
        link = "Proof unavailable" if p.unavailable else f"[Photo post]({p.jump_url})"
        if link not in links:
            links.append(link)
    if links:
        lines.append("📷 " + " · ".join(links))
    return truncate("\n".join(lines), CONTENT_MAX)
