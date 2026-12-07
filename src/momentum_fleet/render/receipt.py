"""Daily check-in summary posted in the member's channel (master spec §6.3). Corrections edit the same message."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from ..domain.calendar import WeekId, format_date
from ..domain.checkin import Entry, EntryStatus, goal_actual
from ..domain.goals import GoalDef, format_amount
from ..domain.scoring import format_percent, score_week
from ..domain.themes import Theme
from ..texts.community import REACTIONS_HINT
from ..texts.messages import REFLECTION_LINE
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


def headline(member_mention: str, done: int, reported: int, required: bool, on_time: bool) -> str:
    """First line, the part a phone or watch notification shows (owner 2026-12-07): who checked in, that day's
    goals done, and whether it was on time."""
    if not required:
        icon, when = "🌿", "Rest day"
    else:
        icon, when = ("✅", "On time") if on_time else ("⏰", "Late")
    return f"{icon} {member_mention} checked in · {done}/{reported} goals · {when}"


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
) -> str:
    day_entries = {e.goal_key: e for e in all_entries if e.day == day}
    reported = sum(1 for g in goals if g.lineage_key in day_entries)
    done_today = sum(1 for g in goals if (e := day_entries.get(g.lineage_key)) is not None
                     and e.status == EntryStatus.DONE and e.amount > 0)
    lines = [
        headline(member_mention, done_today, reported, required, on_time),
        f"{theme.square} {format_date(day)} · {week.short}" + (" · ✏️ corrected" if corrected else ""),
    ]
    done = 0
    for g in goals:
        e = day_entries.get(g.lineage_key)
        if e is None:
            continue
        actual = goal_actual(g, all_entries, week)
        if e.status == EntryStatus.DONE and e.amount > 0:
            done += 1
        label = f"{g.emoji} {g.display_title()}" if g.emoji else g.display_title()
        lines.append(f"• {label}: {status_text(g, e)} · {format_amount(actual)}/{format_amount(g.target)}")
    if day_entries and done == 0:
        lines.append("Showing up counts. 💪")
    score = score_week(list(goals), all_entries, week)
    lines.append(f"**My progress** {format_percent(score.progress, 0)} · {score.completed}/{score.total}")
    by_url: dict[str, list[str]] = {}
    for p in proofs:
        by_url.setdefault("unavailable" if p.unavailable else p.jump_url, []).append(p.goal_key)
    if by_url:
        links = [("Proof unavailable" if url == "unavailable" else f"[Photo post]({url})") for url in by_url]
        lines.append("📷 " + " · ".join(links))
    lines += ["", REFLECTION_LINE, f"-# {REACTIONS_HINT}"]
    return truncate("\n".join(lines), CONTENT_MAX)
