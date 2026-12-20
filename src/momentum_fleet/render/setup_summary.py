"""Weekly Setup wizard summary (master spec §3)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..domain.calendar import WeekId, format_local, registration_closes
from ..domain.goals import GoalDef, GoalType, format_amount, format_days
from ..domain.themes import Theme
from .layout import EMBED_DESCRIPTION_MAX, pages, truncate

SETUP_PAGE_SIZE = 15


def target_text(g: GoalDef) -> str:
    if g.type == GoalType.HABIT:
        return f"{len(g.eligible_days)}x · {format_days(g.eligible_days)}"
    if g.type == GoalType.FLEXIBLE:
        extra = "" if g.eligible_days == frozenset(range(7)) else f" · {format_days(g.eligible_days)}"
        return f"{format_amount(g.target)}x/week{extra}"
    if g.type == GoalType.NUMERIC:
        return f"{format_amount(g.target)} {g.unit}"
    due = g.due_text()
    return f"once · {due}" if due else "once"


def render_setup(
    *, week: WeekId, theme: Theme, tz: ZoneInfo, goals: Sequence[GoalDef], groups: Sequence[str],
    active_days: frozenset[int], page: int = 0, notice: str = "", enrolled: bool = False, now: datetime | None = None,
    tips: Mapping[str, str] | None = None,
) -> tuple[str, int]:
    """Return (description, page_count)."""
    goals = sorted(goals, key=lambda x: x.sort)
    goal_pages = pages(goals, SETUP_PAGE_SIZE)
    page = max(0, min(page, len(goal_pages) - 1))
    lines = [
        f"{theme.square} **{theme.name.upper()} WEEK** · {week.short}",
        f"*{theme.quote}*",
        "",
        "**✅ You're in! Your goals for this week**" if enrolled else "**SET YOUR WEEKLY GOALS**",
    ]
    if not goals:
        lines.append("_No goals yet. Use **Add Goal** to start._")
    current: str | None = None
    for n, g in enumerate(goal_pages[page], start=page * SETUP_PAGE_SIZE + 1):
        grp = g.group.strip()
        if grp != current:
            lines.append(f"__{grp}__" if grp else "__Other__")
            current = grp
        label = f"{g.emoji} {g.title}" if g.emoji else g.title
        lines.append(f"{n}. {label} — {target_text(g)}")
        if tips and g.lineage_key in tips:
            lines.append(tips[g.lineage_key])   # coach tip, small gray (owner 2026-12-12)
    used = {g.group.strip() for g in goals}
    empty = [gr for gr in groups if gr not in used]
    if empty:
        lines.append("Empty categories: " + ", ".join(f"__{gr}__" for gr in empty))
    if len(goal_pages) > 1:
        lines.append(f"*Page {page + 1}/{len(goal_pages)} · {len(goals)} goals*")
    lines += ["", f"**Active check-in days:** {format_days(active_days) if active_days else '—'}"]
    closes = format_local(registration_closes(week, tz) - timedelta(minutes=1), tz)
    lines.append(f"Registration closes: {closes} · your local time")
    if notice:
        lines += ["", notice]
    return truncate("\n".join(lines), EMBED_DESCRIPTION_MAX), len(goal_pages)

