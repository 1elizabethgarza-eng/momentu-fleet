"""Reach-a-number goals service (owner request 2026-12-09, docs/REACH_GOALS_PLAN.md).

The goal rides on the weekly cards as a habit on the chosen days, with the same lineage key: logging the number on
one of those days counts as done, even when it went the wrong way. The numbers live in reach_reading.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from ..db.repos import Repos
from ..db.repos.reach import ReachGoal
from ..domain import monthly as mo
from ..domain import reach as rc
from ..domain.calendar import WeekId
from ..domain.goals import GROUP_MAX, TITLE_MAX, GoalDef, format_days, habit, is_valid_emoji, new_lineage_key, parse_days
from .monthly_svc import MonthlyService

MAX_GOALS = 5


class ReachError(ValueError):
    """A user-facing reason (shown privately)."""


@dataclass(frozen=True)
class ReachForm:
    goal: str          # "⚖️ Weight"
    range: str         # "185 to 150 lb"
    days: str          # "Mon" (blank = every day)
    deadline: str = ""  # "Mar 1" (optional)
    category: str = ""


@dataclass(frozen=True)
class Parsed:
    title: str
    emoji: str
    range: rc.Range
    days: frozenset[int]
    deadline: date | None
    category: str


def parse_form(f: ReachForm, today: date) -> Parsed:
    text = f.goal.strip()
    emoji = ""
    first, _, rest = text.partition(" ")
    if first and rest and is_valid_emoji(first) and not first.isascii():
        emoji, text = first, rest.strip()
    if not text:
        raise ReachError("Give the goal a name, e.g. **⚖️ Weight**.")
    if len(text) > TITLE_MAX:
        raise ReachError(f"The name is too long (max {TITLE_MAX} characters).")
    try:
        rng = rc.parse_range(f.range)
        deadline = rc.parse_deadline(f.deadline, today)
        days = parse_days(f.days)
    except ValueError as exc:
        raise ReachError(str(exc)) from exc
    category = f.category.strip()
    if len(category) > GROUP_MAX:
        raise ReachError(f"The category is too long (max {GROUP_MAX} characters).")
    return Parsed(text, emoji, rng, days, deadline, category)


@dataclass(frozen=True)
class Status:
    goal: ReachGoal
    current: Decimal          # the latest number, or the start value
    logged: bool
    fraction: Decimal
    reached: bool
    pace: str

    def value(self, v: Decimal) -> str:
        return rc.format_value(v, self.goal.is_time)

    @property
    def unit(self) -> str:
        return f" {self.goal.unit}" if self.goal.unit else ""

    def deadline_text(self) -> str:
        d = self.goal.deadline
        if d is None:
            return ""
        return f"by {d:%b} {d.day}" + (f" · {self.pace}" if self.pace else "")


class ReachService:
    def __init__(self, repos: Repos, monthly: MonthlyService) -> None:
        self.r = repos
        self.monthly = monthly                 # time zone and today

    async def today(self, guild_id: int, user_id: int, now: datetime) -> date:
        return await self.monthly.today(guild_id, user_id, now)

    async def goals(self, guild_id: int, user_id: int) -> list[ReachGoal]:
        return await self.r.reach.goals(guild_id, user_id)

    async def own(self, goal_id: int, user_id: int) -> ReachGoal:
        g = await self.r.reach.get(goal_id)
        if g is None or g.user_id != user_id:
            raise ReachError("That number goal isn't yours, or it was removed.")
        return g

    async def by_lineage(self, guild_id: int, user_id: int) -> dict[str, ReachGoal]:
        return {g.lineage_key: g for g in await self.goals(guild_id, user_id)}

    async def add(self, guild_id: int, user_id: int, form: ReachForm, now: datetime) -> ReachGoal:
        today = await self.today(guild_id, user_id, now)
        p = parse_form(form, today)
        if len(await self.goals(guild_id, user_id)) >= MAX_GOALS:
            raise ReachError(f"You can have up to {MAX_GOALS} number goals.")
        start = WeekId.of(today).next()        # never the week already running
        gid = await self.r.reach.add(
            guild_id=guild_id, user_id=user_id, lineage_key=new_lineage_key(), title=p.title, emoji=p.emoji,
            unit=p.range.unit, start=p.range.start, target=p.range.target, is_time=p.range.is_time,
            deadline=p.deadline, days=p.days, category=p.category, start_week=str(start), now=now)
        goal = await self.r.reach.get(gid)
        assert goal is not None
        return goal

    async def update(self, goal_id: int, user_id: int, form: ReachForm, now: datetime) -> ReachGoal:
        g = await self.own(goal_id, user_id)
        p = parse_form(form, await self.today(g.guild_id, user_id, now))
        await self.r.reach.update(goal_id, title=p.title, emoji=p.emoji, unit=p.range.unit, start=p.range.start,
                                  target=p.range.target, is_time=p.range.is_time, deadline=p.deadline, days=p.days,
                                  category=p.category, now=now)
        goal = await self.r.reach.get(goal_id)
        assert goal is not None
        return goal

    async def remove(self, goal_id: int, user_id: int, now: datetime) -> None:
        await self.own(goal_id, user_id)
        await self.r.reach.remove(goal_id, now)

    async def move(self, goal_id: int, user_id: int, delta: int, now: datetime) -> None:
        g = await self.own(goal_id, user_id)
        ids = [x.id for x in await self.goals(g.guild_id, user_id)]
        i = ids.index(goal_id)
        j = max(0, min(len(ids) - 1, i + delta))
        ids.insert(j, ids.pop(i))
        await self.r.reach.set_sorts(ids, now)

    # ------------------------------------------------------------------ numbers

    async def log(self, goal: ReachGoal, day: date, value: Decimal, now: datetime) -> str:
        """Save the day's number. Returns the line to show ('⚖️ Weight: 182.4 lb (🔻2.6) 🎉 Target reached!')."""
        await self.r.reach.save_reading(goal.id, day, value, now)
        label = f"{goal.emoji} {goal.title}".strip()
        unit = f" {goal.unit}" if goal.unit else ""
        text = (f"{label}: **{rc.format_value(value, goal.is_time)}{unit}** "
                f"({rc.change_text(goal.start, value, goal.is_time)} since the start)")
        if rc.reached(goal.start, value, goal.target):
            if not goal.reached:
                await self.r.reach.mark_reached(goal.id, now)
            text += " 🎉 **Target reached!** Set a new one any time with 🏁 Number goals."
        return text

    async def status(self, goal: ReachGoal, today: date) -> Status:
        last = await self.r.reach.latest(goal.id)
        current = last[1] if last else goal.start
        return Status(goal, current, last is not None, rc.fraction(goal.start, current, goal.target),
                      rc.reached(goal.start, current, goal.target) and last is not None,
                      rc.pace(goal.start, current, goal.target, goal.created, today, goal.deadline))

    # ------------------------------------------------------------------ weekly cards

    def week_goal(self, goal: ReachGoal) -> GoalDef:
        unit = f" {goal.unit}" if goal.unit else ""
        target = f"{rc.format_value(goal.target, goal.is_time)}{unit}"
        when = f" by {goal.deadline:%b} {goal.deadline.day}" if goal.deadline else ""
        return habit(goal.lineage_key, goal.title, goal.days, emoji=goal.emoji, group=goal.category,
                     description=f"Number goal: reach {target}{when}. On {format_days(goal.days)}, check in with "
                                 f"your number. Logging it counts as done.")

    async def apply_to_goals(self, guild_id: int, user_id: int, week: WeekId, goals: list[GoalDef],
                             groups: list[str]) -> tuple[list[GoalDef], list[str]]:
        """Add or refresh the number goals on a week's goal list (a removed one is dropped)."""
        removed = await self.r.reach.removed_lineages(guild_id, user_id)
        out, groups = [g for g in goals if g.lineage_key not in removed], list(groups)
        for m in await self.goals(guild_id, user_id):
            if WeekId.parse(m.start_week) > week:
                continue
            g = self.week_goal(m)
            i = next((n for n, x in enumerate(out) if x.lineage_key == m.lineage_key), None)
            if i is None:
                out.append(replace(g, sort=len(out)))
                if g.group and g.group not in groups:
                    groups.append(g.group)
            else:
                # the member's 📷 choice stays (owner 2026-12-20: editing the monthly goal turned the photo back on)
                out[i] = replace(g, sort=out[i].sort, group=out[i].group, goal_id=out[i].goal_id, photo=out[i].photo)
        return out, groups

    async def notes(self, guild_id: int, user_id: int, today: date) -> tuple[tuple[str, str], ...]:
        """'182.4 → 150 lb · by Mar 1 · on pace' for each number goal on the card."""
        out = []
        for g in await self.goals(guild_id, user_id):
            s = await self.status(g, today)
            text = f"{s.value(s.current)} → {s.value(g.target)}{s.unit}"
            if s.reached:
                text += " ✅"
            elif s.deadline_text():
                text += f" · {s.deadline_text()}"
            out.append((g.lineage_key, text))
        return tuple(out)

    # ------------------------------------------------------------------ intro card

    async def intro_lines(self, guild_id: int, user_id: int, now: datetime) -> list[str]:
        goals = await self.goals(guild_id, user_id)
        if not goals:
            return []
        today = await self.today(guild_id, user_id, now)
        bars = await self.r.monthly.month_bars(guild_id, user_id)
        square = await self.r.members.card_color(guild_id, user_id) or "🟩"
        lines = ["🏁 **Number goals**"]
        for g in goals:
            s = await self.status(g, today)
            label = f"{g.emoji} {g.title}".strip()
            nums = f"{s.value(s.current)} → {s.value(g.target)}{s.unit}" + (" ✅" if s.reached else "")
            extra = f" · {s.deadline_text()}" if s.deadline_text() and not s.reached else ""
            done, whole = s.fraction, Decimal(1)
            lines.append(f"{label} {mo.bar(done, whole, square)} {nums}{extra}" if bars else f"{label} · {nums}{extra}")
        return lines
