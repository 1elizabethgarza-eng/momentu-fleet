"""Monthly goals and their targets (owner request 2026-12-09, docs/MONTHLY_GOALS_PLAN.md)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ..connection import Database
from .common import ts


@dataclass(frozen=True)
class MonthlyGoal:
    id: int
    guild_id: int
    user_id: int
    lineage_key: str
    title: str
    emoji: str
    unit: str
    days: frozenset[int]
    category: str
    sort: int
    start_week: str


def _goal(r) -> MonthlyGoal:
    days = frozenset(int(x) for x in r["days"].split(",") if x != "")
    return MonthlyGoal(r["id"], r["guild_id"], r["user_id"], r["lineage_key"], r["title"], r["emoji"], r["unit"],
                       days, r["category"], r["sort"], r["start_week"])


def _days(days: frozenset[int]) -> str:
    return ",".join(str(d) for d in sorted(days))


class MonthlyRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def goals(self, guild_id: int, user_id: int) -> list[MonthlyGoal]:
        rows = await self.db.fetchall("SELECT * FROM monthly_goal WHERE guild_id = ? AND user_id = ? "
                                      "AND removed_at IS NULL ORDER BY sort, id", (guild_id, user_id))
        return [_goal(r) for r in rows]

    async def removed_lineages(self, guild_id: int, user_id: int) -> set[str]:
        rows = await self.db.fetchall("SELECT lineage_key FROM monthly_goal WHERE guild_id = ? AND user_id = ? "
                                      "AND removed_at IS NOT NULL", (guild_id, user_id))
        return {r["lineage_key"] for r in rows}

    async def get(self, goal_id: int) -> MonthlyGoal | None:
        r = await self.db.fetchone("SELECT * FROM monthly_goal WHERE id = ? AND removed_at IS NULL", (goal_id,))
        return _goal(r) if r else None

    async def members(self, guild_id: int) -> list[int]:
        rows = await self.db.fetchall("SELECT DISTINCT user_id FROM monthly_goal WHERE guild_id = ? "
                                      "AND removed_at IS NULL", (guild_id,))
        return [r["user_id"] for r in rows]

    async def add(self, *, guild_id: int, user_id: int, lineage_key: str, title: str, emoji: str, unit: str,
                  days: frozenset[int], category: str, start_week: str, month: str, target: Decimal,
                  now: datetime) -> int:
        async with self.db.transaction():
            r = await self.db.fetchone("SELECT COALESCE(MAX(sort), -1) + 1 AS n FROM monthly_goal "
                                       "WHERE guild_id = ? AND user_id = ? AND removed_at IS NULL", (guild_id, user_id))
            gid = await self.db.execute(
                "INSERT INTO monthly_goal (guild_id, user_id, lineage_key, title, emoji, unit, days, category, sort, "
                "start_week, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (guild_id, user_id, lineage_key, title, emoji, unit, _days(days), category, r["n"], start_week,
                 ts(now), ts(now)))
            await self.db.execute("INSERT INTO monthly_target (goal_id, month, target) VALUES (?, ?, ?)",
                                  (gid, month, format(target, "f")))
        return gid

    async def update(self, goal_id: int, *, title: str, emoji: str, unit: str, days: frozenset[int], category: str,
                     now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE monthly_goal SET title = ?, emoji = ?, unit = ?, days = ?, category = ?, "
                                  "updated_at = ? WHERE id = ?",
                                  (title, emoji, unit, _days(days), category, ts(now), goal_id))

    async def remove(self, goal_id: int, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE monthly_goal SET removed_at = ?, updated_at = ? WHERE id = ?",
                                  (ts(now), ts(now), goal_id))

    async def set_sorts(self, order: list[int], now: datetime) -> None:
        async with self.db.transaction():
            for i, goal_id in enumerate(order):
                await self.db.execute("UPDATE monthly_goal SET sort = ?, updated_at = ? WHERE id = ?",
                                      (i, ts(now), goal_id))

    async def set_target(self, goal_id: int, month: str, target: Decimal) -> None:
        async with self.db.transaction():
            await self.db.execute("INSERT INTO monthly_target (goal_id, month, target) VALUES (?, ?, ?) "
                                  "ON CONFLICT(goal_id, month) DO UPDATE SET target = excluded.target",
                                  (goal_id, month, format(target, "f")))

    async def target(self, goal_id: int, month: str) -> Decimal | None:
        """The month's target: its own row, else the latest earlier month's (targets carry on)."""
        r = await self.db.fetchone("SELECT target FROM monthly_target WHERE goal_id = ? AND month <= ? "
                                   "ORDER BY month DESC LIMIT 1", (goal_id, month))
        return Decimal(r["target"]) if r else None

    async def has_own_target(self, goal_id: int, month: str) -> bool:
        return await self.db.fetchone("SELECT 1 FROM monthly_target WHERE goal_id = ? AND month = ?",
                                      (goal_id, month)) is not None

    async def done(self, guild_id: int, user_id: int, lineage_key: str, start: date, end: date) -> Decimal:
        """Sum of the goal's done amounts on start <= day < end (any week that carried the lineage)."""
        rows = await self.db.fetchall(
            "SELECT ge.amount FROM goal_entry ge JOIN goal_snapshot g ON g.id = ge.goal_id "
            "JOIN enrollment e ON e.id = g.enrollment_id WHERE e.guild_id = ? AND e.user_id = ? "
            "AND g.lineage_key = ? AND ge.status = 'done' AND ge.local_date >= ? AND ge.local_date < ?",
            (guild_id, user_id, lineage_key, start.isoformat(), end.isoformat()))
        return sum((Decimal(r["amount"]) for r in rows), Decimal(0))

    async def month_bars(self, guild_id: int, user_id: int) -> bool:
        r = await self.db.fetchone("SELECT month_bars FROM members WHERE guild_id = ? AND user_id = ?",
                                   (guild_id, user_id))
        return bool(r["month_bars"]) if r else True

    async def set_month_bars(self, guild_id: int, user_id: int, on: bool, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET month_bars = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (1 if on else 0, ts(now), guild_id, user_id))

    async def first_week(self, guild_id: int, user_id: int) -> str | None:
        r = await self.db.fetchone("SELECT MIN(iso_week) AS w FROM enrollment WHERE guild_id = ? AND user_id = ?",
                                   (guild_id, user_id))
        return r["w"] if r and r["w"] else None
