"""Compact weekly tracker (master spec §5). Squares first so columns align regardless of title length."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..domain.calendar import WEEKDAY_LETTERS, WeekId, checkin_deadline, local_date
from ..domain.checkin import CellState, Entry, cell_state, goal_actual
from ..domain.goals import GoalDef, GoalType, format_amount
from ..domain.scoring import format_percent, score_week
from ..domain.themes import EMPTY_SQUARE, Theme, progress_bar
from ..texts.messages import CARD_FOOTER, PERSONAL_TRACKER_TAG
from .layout import pages

TRACKER_PAGE_SIZE = 20

GLYPHS = {
    CellState.MISSED: "❌",
    CellState.SKIP: "⏩",
    CellState.PENDING: EMPTY_SQUARE,
    CellState.REST: "➖",
    CellState.UNREPORTED: "❔",
}

INVISIBLE_SEPARATOR = "⁣"   # keeps regional indicators from fusing into flags (T+W = 🇹🇼)
_REGIONAL = {c: chr(0x1F1E6 + ord(c) - ord("A")) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}

HEADER_EMOJI = "emoji"   # blue regional-indicator tiles (Discord always draws them blue)
HEADER_PLAIN = "plain"
HEADER_WIDE = "wide"     # white full-width letters, about as wide as the squares (owner 2026-12-09)
_WIDE = {c: chr(0xFF21 + ord(c) - ord("A")) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
WIDE_GAP = " "   # three-per-em space: a normal space left Sunday half over Saturday's square (owner 2026-12-09)


ALL_WEEKDAYS = frozenset(range(7))


def weekday_header(style: str = HEADER_WIDE, days: frozenset[int] = ALL_WEEKDAYS) -> str:
    """The day letters over the squares: only the member's check-in days (owner 2026-12-12, Mon–Fri shows 5)."""
    letters = [c for i, c in enumerate(WEEKDAY_LETTERS) if i in (days or ALL_WEEKDAYS)]
    if style == HEADER_WIDE:
        return WIDE_GAP.join(_WIDE[c] for c in letters)
    if style == HEADER_PLAIN:
        return " ".join(letters)
    return INVISIBLE_SEPARATOR.join(_REGIONAL[c] for c in letters)


def legend(theme: Theme) -> str:
    return f"{theme.square} Done/progress · ❌ Missed · ⏩ Skip · ⬛ Pending · ➖ Rest/N/A · ❔ Unreported"


@dataclass(frozen=True)
class TrackerContext:
    week: WeekId
    theme: Theme
    goals: Sequence[GoalDef]
    entries: Sequence[Entry]
    tz: ZoneInfo
    now: datetime
    required_days: frozenset[date]     # required active check-in dates (exempt dates removed)
    reported_days: frozenset[date]     # dates with a published report
    header_style: str = HEADER_WIDE
    personal: bool = False             # a "just for me" week (outside the challenge)
    badges: str = ""                   # streak / personal best / perfect week line (may be empty)
    numbers_only: bool = False         # member's card style: no daily squares, weekday row or legend
    team_lines: tuple[str, ...] = ()   # Fleet / Crew check-ins today, crew channels (challenge weeks only)
    owner_name: str = ""               # shown in the title so visitors know whose card it is
    proof: bool = False                # Proof member: 📷 at the end of the title (owner 2026-12-08, no extra text)
    month_notes: tuple[tuple[str, str], ...] = ()   # monthly goals: (lineage key, "130/200 Dec") (owner 2026-12-09)
    strict: bool = False                # Strict mode: same-day deadline (normal mode: noon next day)
    emoji: str = "⚓"                   # the member's personal emoji, top left (owner 2026-12-12)
    active_days: frozenset[int] = ALL_WEEKDAYS   # check-in days: squares and letters only for these (owner 12-12)
    status_mark: str = ""               # ✅ / ⏳ / 👀 / 🛟 / ⭐ at the end of the title (owner 2026-12-12)


@dataclass(frozen=True)
class TrackerRender:
    title: str
    description: str
    color: int
    footer: str
    page: int
    page_count: int


def card_days(ctx: TrackerContext) -> frozenset[int]:
    """The days with a square: the check-in days, plus a rest day a habit is kept on ("✅ Keep them" at setup), so
    "0/5" has 5 boxes (owner 2026-12-20: Mon–Thu check-ins with Friday habits showed only 4)."""
    base = ctx.active_days or ALL_WEEKDAYS
    extra = frozenset().union(*(g.eligible_days for g in ctx.goals if g.type == GoalType.HABIT))
    return base | extra


def cells(goal: GoalDef, ctx: TrackerContext) -> list[CellState]:
    today = local_date(ctx.now, ctx.tz)
    by_day = {e.day: e for e in ctx.entries if e.goal_key == goal.lineage_key}
    out = []
    shown = card_days(ctx)
    for d in ctx.week.days():
        if d.weekday() not in shown:     # rest days have no square (owner 2026-12-12)
            continue
        out.append(cell_state(
            goal, d, by_day.get(d), week=ctx.week, all_entries=ctx.entries, today_local=today,
            checkin_required=d in ctx.required_days and d not in ctx.reported_days,
            deadline_passed=ctx.now >= checkin_deadline(d, ctx.tz, strict=ctx.strict),
        ))
    return out


def row(goal: GoalDef, ctx: TrackerContext) -> str:
    actual = goal_actual(goal, ctx.entries, ctx.week)
    count = f"{format_amount(actual)}/{format_amount(goal.target)}"
    label = f"{goal.emoji} {goal.display_title()}" if goal.emoji else goal.display_title()
    due = goal.due_text()
    text = f"{count} · {label}" + (" 📷" if ctx.proof and goal.photo else "") + (f" · {due}" if due else "")
    month = dict(ctx.month_notes).get(goal.lineage_key)
    if month:
        text += f" · {month}"
    if ctx.numbers_only:
        return text
    if once_a_week(goal):            # one box, not a row of seven (owner 2026-12-12)
        squares = ctx.theme.square if actual >= goal.target else EMPTY_SQUARE
    else:
        squares = "".join(ctx.theme.square if c == CellState.DONE else GLYPHS[c] for c in cells(goal, ctx))
    return f"{squares}  {text}"


def once_a_week(goal: GoalDef) -> bool:
    """One-time tasks and "once a week" goals get a single box on the card."""
    return goal.type == GoalType.ONE_TIME or (goal.type == GoalType.FLEXIBLE and goal.target == 1)


def goal_lines(goals: Sequence[GoalDef], ctx: TrackerContext) -> list[str]:
    lines: list[str] = []
    current_group: str | None = None
    for g in goals:
        group = g.group.strip()
        if group != current_group:
            if group:
                lines.append(f"**{group}**")
            elif current_group:
                lines.append("**Other**")
            current_group = group
        lines.append(row(g, ctx))
    return lines


PHOTO_LINKING_FROM = WeekId(2026, 51)     # same as checkin_svc: photo linking back on from week 51
PHOTOS_FIRST = "-# 📷 Post today's photos first, all in **one post**, then tap **✅ Check in**."   # owner 2026-12-13


def card_title(ctx: TrackerContext) -> str:
    """⚓ Week 50 · Monday: the member's own today while the card's week is on, just the week otherwise."""
    today = ctx.now.astimezone(ctx.tz).date()
    day = f" · {today:%A}" if ctx.week.monday <= today <= ctx.week.monday + timedelta(days=6) else ""
    who = f"{ctx.owner_name} · " if ctx.owner_name else ""
    tag = f" · {PERSONAL_TRACKER_TAG}" if ctx.personal else ""
    mark = f" · {ctx.status_mark}" if ctx.status_mark else ""
    return f"{ctx.emoji or '⚓'} {who}Week {ctx.week.iso_week}{day}{tag}" + (" 📷" if ctx.proof else "") + mark


def render(ctx: TrackerContext, page: int = 0, page_size: int = TRACKER_PAGE_SIZE) -> TrackerRender:
    goal_pages = pages(list(ctx.goals), page_size)
    page = max(0, min(page, len(goal_pages) - 1))
    score = score_week(list(ctx.goals), ctx.entries, ctx.week)
    progress = float(score.progress) if score.progress is not None else 0.0
    # Owner 2026-12-07: no theme-name line (the week's colour is in the bars and the side stripe; the theme is
    # presented in the group's weekly post), no legend, one line each for me / crew / fleet.
    lines = [] if ctx.numbers_only else [weekday_header(ctx.header_style, card_days(ctx))]
    lines += goal_lines(goal_pages[page], ctx)
    if len(goal_pages) > 1:
        lines.append(f"*Goals page {page + 1}/{len(goal_pages)}*")
    if ctx.proof and ctx.week >= PHOTO_LINKING_FROM and any(g.photo for g in ctx.goals):
        lines.append(PHOTOS_FIRST)
    lines += [
        "",
        # Bars first so the three start in the same place (owner 2026-12-07); Progress is % only (which goals
        # are complete shows on each goal's own line above).
        f"{progress_bar(progress, ctx.theme)}  {format_percent(score.progress, 0)} · **My Progress**",
        *ctx.team_lines,
        *([ctx.badges] if ctx.badges else []),
    ]
    return TrackerRender(
        title=card_title(ctx),
        description="\n".join(lines),
        color=ctx.theme.accent_int,
        footer=CARD_FOOTER,
        page=page,
        page_count=len(goal_pages),
    )


def reported(entries: Iterable[Entry]) -> frozenset[date]:
    return frozenset(e.day for e in entries)
