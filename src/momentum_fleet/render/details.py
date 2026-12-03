"""View Goal Details (ephemeral; any viewer of the channel). Full titles, descriptions, schedule, totals."""

from __future__ import annotations

from collections.abc import Sequence

from ..domain.calendar import WEEKDAY_NAMES, WeekId
from ..domain.checkin import Entry, EntryStatus, goal_actual
from ..domain.goals import TYPE_LABELS, GoalDef, GoalType, format_amount, format_days
from ..domain.scoring import format_percent, score_goal
from .layout import EMBED_DESCRIPTION_MAX, split_text

DETAILS_PAGE_SIZE = 8


def goal_block(g: GoalDef, entries: Sequence[Entry], week: WeekId) -> list[str]:
    s = score_goal(g, entries, week)
    title = f"{g.emoji} {g.title}" if g.emoji else g.title
    unit = f" {g.unit}" if g.unit else ""
    lines = [f"**{title}**" + (f"  ·  _{g.group}_" if g.group else "")]
    lines.append(f"{TYPE_LABELS[g.type]} · target {format_amount(g.target)}{unit} · {format_days(g.eligible_days)}")
    if g.type == GoalType.ONE_TIME and g.due_day is not None:
        lines.append(f"Due {WEEKDAY_NAMES[g.due_day]}" + (" (strict)" if g.strict_due else ""))
    if g.type == GoalType.FLEXIBLE and g.allow_multi:
        lines.append("Several sessions per day allowed")
    if g.description:
        lines.append(f"> {g.description}")
    daily = [e for e in entries if e.goal_key == g.lineage_key and e.status == EntryStatus.DONE and e.amount > 0]
    if g.is_quantity and daily:
        lines.append("Daily: " + ", ".join(f"{WEEKDAY_NAMES[e.day.weekday()]} {format_amount(e.amount)}" for e in daily))
    over = ""
    if s.overachievement > 1:
        over = f" (overachieved: {format_percent(s.overachievement * 100, 0)})"
    lines.append(f"Progress: {format_amount(goal_actual(g, entries, week))}/{format_amount(g.target)}{unit} · "
                 f"{format_percent(s.score * 100, 0)}{over}")
    return lines


def render_details(goals: Sequence[GoalDef], entries: Sequence[Entry], week: WeekId) -> list[str]:
    """Pages of goal details, each within the embed description limit."""
    out: list[str] = []
    for i in range(0, len(goals), DETAILS_PAGE_SIZE):
        lines: list[str] = []
        for g in goals[i:i + DETAILS_PAGE_SIZE]:
            lines += goal_block(g, entries, week) + [""]
        out += split_text(lines, EMBED_DESCRIPTION_MAX)
    return out or ["No goals registered."]
