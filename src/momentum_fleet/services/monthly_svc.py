"""Monthly goals service (owner request 2026-12-09, docs/MONTHLY_GOALS_PLAN.md).

A monthly goal rides on the weekly cards as a number goal with the same lineage key: each week's card gets that
week's share (domain.monthly.week_share), and the month's progress is the sum of the lineage's daily amounts.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from ..db.repos import Repos
from ..db.repos.monthly import MonthlyGoal
from ..domain import monthly as mo
from ..domain.calendar import WeekId, get_zone, local_date
from ..domain.goals import (
    GROUP_MAX,
    TITLE_MAX,
    UNIT_MAX,
    GoalDef,
    format_amount,
    is_valid_emoji,
    new_lineage_key,
    numeric,
    parse_amount,
    parse_days,
)
from ..render.monthly_chart import YearMonth, YearRow

DEFAULT_TZ = "America/Chicago"
DEFAULT_UNIT = "times"


class MonthlyError(ValueError):
    """A user-facing reason (shown privately)."""


@dataclass(frozen=True)
class MonthlyForm:
    goal: str          # "📞 Phone calls"
    target: str        # "200 calls"
    days: str          # "Mon, Wed, Thu" (blank = every day)
    category: str = ""


@dataclass(frozen=True)
class Parsed:
    title: str
    emoji: str
    target: Decimal
    unit: str
    days: frozenset[int]
    category: str


def parse_form(f: MonthlyForm) -> Parsed:
    text = f.goal.strip()
    emoji = ""
    first, _, rest = text.partition(" ")
    if first and rest and is_valid_emoji(first) and not first.isascii():
        emoji, text = first, rest.strip()
    if not text:
        raise MonthlyError("Give the goal a name, e.g. **📞 Phone calls**.")
    if len(text) > TITLE_MAX:
        raise MonthlyError(f"The name is too long (max {TITLE_MAX} characters).")
    number, _, unit = f.target.strip().partition(" ")
    try:
        target = parse_amount(number)
    except ValueError as exc:
        raise MonthlyError(f"The monthly target should start with a number, e.g. **200 calls**. ({exc})") from exc
    if target <= 0:
        raise MonthlyError("The monthly target must be more than zero.")
    unit = unit.strip() or DEFAULT_UNIT
    if len(unit) > UNIT_MAX:
        raise MonthlyError(f"The unit is too long (max {UNIT_MAX} characters).")
    try:
        days = parse_days(f.days)
    except ValueError as exc:
        raise MonthlyError(str(exc)) from exc
    category = f.category.strip()
    if len(category) > GROUP_MAX:
        raise MonthlyError(f"The category is too long (max {GROUP_MAX} characters).")
    return Parsed(text, emoji, target, unit, days, category)


@dataclass(frozen=True)
class Progress:
    goal: MonthlyGoal
    month: str
    target: Decimal
    done: Decimal


class MonthlyService:
    def __init__(self, repos: Repos) -> None:
        self.r = repos

    # ------------------------------------------------------------------ time

    async def timezone(self, guild_id: int, user_id: int, now: datetime) -> str:
        week = WeekId.of(now.date())
        for w in (week, week.next(), week.prev()):
            prefs = await self.r.members.prefs_for(guild_id, user_id, w)
            if prefs is not None:
                return prefs.timezone
        return DEFAULT_TZ

    async def today(self, guild_id: int, user_id: int, now: datetime) -> date:
        return local_date(now, get_zone(await self.timezone(guild_id, user_id, now)))

    # ------------------------------------------------------------------ goals

    async def goals(self, guild_id: int, user_id: int) -> list[MonthlyGoal]:
        return await self.r.monthly.goals(guild_id, user_id)

    async def own(self, goal_id: int, user_id: int) -> MonthlyGoal:
        g = await self.r.monthly.get(goal_id)
        if g is None or g.user_id != user_id:
            raise MonthlyError("That monthly goal isn't yours, or it was removed.")
        return g

    async def add(self, guild_id: int, user_id: int, form: MonthlyForm, now: datetime) -> MonthlyGoal:
        p = parse_form(form)
        if len(await self.goals(guild_id, user_id)) >= 10:
            raise MonthlyError("You can have up to 10 monthly goals.")
        today = await self.today(guild_id, user_id, now)
        start = WeekId.of(today).next()       # never the week already running
        gid = await self.r.monthly.add(
            guild_id=guild_id, user_id=user_id, lineage_key=new_lineage_key(), title=p.title, emoji=p.emoji,
            unit=p.unit, days=p.days, category=p.category, start_week=str(start), month=mo.month_key(today),
            target=p.target, now=now)
        if mo.month_key(start.monday) != mo.month_key(today):
            await self.r.monthly.set_target(gid, mo.month_key(start.monday), p.target)
        goal = await self.r.monthly.get(gid)
        assert goal is not None
        return goal

    async def update(self, goal_id: int, user_id: int, form: MonthlyForm, now: datetime) -> MonthlyGoal:
        g = await self.own(goal_id, user_id)
        p = parse_form(form)
        await self.r.monthly.update(goal_id, title=p.title, emoji=p.emoji, unit=p.unit, days=p.days,
                                    category=p.category, now=now)
        today = await self.today(g.guild_id, user_id, now)
        await self.r.monthly.set_target(goal_id, mo.month_key(today), p.target)   # applies to the whole month
        goal = await self.r.monthly.get(goal_id)
        assert goal is not None
        return goal

    async def remove(self, goal_id: int, user_id: int, now: datetime) -> None:
        await self.own(goal_id, user_id)
        await self.r.monthly.remove(goal_id, now)

    async def move(self, goal_id: int, user_id: int, delta: int, now: datetime) -> None:
        g = await self.own(goal_id, user_id)
        ids = [x.id for x in await self.goals(g.guild_id, user_id)]
        i = ids.index(goal_id)
        j = max(0, min(len(ids) - 1, i + delta))
        ids.insert(j, ids.pop(i))
        await self.r.monthly.set_sorts(ids, now)

    async def target(self, goal: MonthlyGoal, month: str) -> Decimal:
        return await self.r.monthly.target(goal.id, month) or Decimal(0)

    async def done(self, goal: MonthlyGoal, start: date, end: date) -> Decimal:
        return await self.r.monthly.done(goal.guild_id, goal.user_id, goal.lineage_key, start, end)

    async def progress(self, goal: MonthlyGoal, month: str) -> Progress:
        return Progress(goal, month, await self.target(goal, month),
                        await self.done(goal, mo.month_start(month), mo.month_end(month)))

    async def year_rows(self, guild_id: int, user_id: int, today: date) -> list[YearRow]:
        """📅 Big Picture (owner 2026-12-12): each monthly goal's Jan..Dec up to this month, with the year's first
        target next to today's so a lowered goal stays visible."""
        rows = []
        for g in await self.goals(guild_id, user_id):
            months: list[YearMonth | None] = []
            for i in range(12):
                key = f"{today.year}-{i + 1:02d}"
                t = await self.r.monthly.target(g.id, key) if i <= today.month - 1 else None
                months.append(YearMonth(await self.done(g, mo.month_start(key), mo.month_end(key)), t)
                              if t else None)
            first = next((m.target for m in months if m), None)
            rows.append(YearRow(g.title, g.unit, months, started=first,
                                now=months[today.month - 1].target if months[today.month - 1] else None))
        return rows

    # ------------------------------------------------------------------ weekly cards

    async def week_goal(self, goal: MonthlyGoal, week: WeekId) -> GoalDef:
        targets = {k: await self.target(goal, k) for k in {mo.month_key(d) for d in week.days()}}
        before = {}
        for k in targets:
            start = max(week.monday, mo.month_start(k))
            before[k] = await self.done(goal, mo.month_start(k), start)
        share = mo.week_share(week, goal.days, lambda k: targets[k], lambda k, _d: before[k])
        month = mo.month_key(week.sunday)
        return numeric(goal.lineage_key, goal.title, max(share, Decimal(1)), goal.unit, goal.days, emoji=goal.emoji,
                       group=goal.category,
                       description=f"Monthly goal: {format_amount(targets[month])} {goal.unit} in "
                                   f"{mo.month_name(month)}. This week's share is worked out for you.")

    async def apply_to_goals(self, guild_id: int, user_id: int, week: WeekId, goals: list[GoalDef],
                             groups: list[str]) -> tuple[list[GoalDef], list[str]]:
        """Add or refresh the monthly goals on a week's goal list; a goal already there keeps its place. A removed
        monthly goal is dropped, so Repeat Last Week doesn't bring it back as an ordinary goal."""
        removed = await self.r.monthly.removed_lineages(guild_id, user_id)
        out, groups = [g for g in goals if g.lineage_key not in removed], list(groups)
        for m in await self.goals(guild_id, user_id):
            if WeekId.parse(m.start_week) > week:
                continue
            g = await self.week_goal(m, week)
            i = next((n for n, x in enumerate(out) if x.lineage_key == m.lineage_key), None)
            if i is None:
                out.append(replace(g, sort=len(out)))
                if g.group and g.group not in groups:
                    groups.append(g.group)
            else:
                # the member's 📷 choice stays (owner 2026-12-20: editing the monthly goal turned the photo back on)
                out[i] = replace(g, sort=out[i].sort, group=out[i].group, goal_id=out[i].goal_id, photo=out[i].photo)
        return out, groups

    async def month_notes(self, guild_id: int, user_id: int, week: WeekId, today: date) -> tuple[tuple[str, str], ...]:
        """'130/200 Jan · ~10/day' for each monthly goal on the card (the month of today, or of the week's Sunday).
        The daily target is what's left of the month over the chosen days left, today included."""
        day = today if week.contains(today) else max(week.monday, min(today, week.sunday))
        month = mo.month_key(day)
        notes = []
        for m in await self.goals(guild_id, user_id):
            p = await self.progress(m, month)
            if p.target <= 0:
                continue
            text = f"{format_amount(p.done)}/{format_amount(p.target)} {mo.month_start(month):%b}"
            left = p.target - p.done
            days_left = mo.chosen_days(m.days, max(day, mo.month_start(month)), mo.month_end(month))
            if left <= 0:
                text += " ✅"
            elif days_left:
                text += f" · ~{format_amount(mo.per_day(left, days_left))}/day"
            notes.append((m.lineage_key, text))
        return tuple(notes)

    # ------------------------------------------------------------------ intro card

    async def intro_lines(self, guild_id: int, user_id: int, now: datetime) -> list[str]:
        goals = await self.goals(guild_id, user_id)
        if not goals:
            return []
        month = mo.month_key(await self.today(guild_id, user_id, now))
        bars = await self.r.monthly.month_bars(guild_id, user_id)
        square = await self.r.members.card_color(guild_id, user_id) or "🟩"
        lines = [f"🎯 **This month · {mo.month_name(month)}**"]
        for m in goals:
            p = await self.progress(m, month)
            label = f"{m.emoji} {m.title}".strip()
            count = f"{format_amount(p.done)}/{format_amount(p.target)}"
            lines.append(f"{label} {mo.bar(p.done, p.target, square)} {count}" if bars else f"{label} · {count}")
        return lines
