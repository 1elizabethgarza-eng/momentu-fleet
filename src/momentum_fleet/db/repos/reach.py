"""Reach-a-number goals and their readings (owner request 2026-12-09, docs/REACH_GOALS_PLAN.md)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ..connection import Database
from .common import ts


@dataclass(frozen=True)
class ReachGoal:
    id: int
    guild_id: int
    user_id: int
    lineage_key: str
    title: str
    emoji: str
    unit: str
    start: Decimal
    target: Decimal
    is_time: bool
    deadline: date | None
    days: frozenset[int]
    category: str
    sort: int
    start_week: str
    created: date
    reached: bool


def _goal(r) -> ReachGoal:
    days = frozenset(int(x) for x in r["days"].split(",") if x != "")
    return ReachGoal(r["id"], r["guild_id"], r["user_id"], r["lineage_key"], r["title"], r["emoji"], r["unit"],
                     Decimal(r["start_value"]), Decimal(r["target_value"]), bool(r["is_time"]),
                     date.fromisoformat(r["deadline"]) if r["deadline"] else None, days, r["category"], r["sort"],
                     r["start_week"], date.fromisoformat(r["created_at"][:10]), r["reached_at"] is not None)


def _days(days: frozenset[int]) -> str:
    return ",".join(str(d) for d in sorted(days))


class ReachRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def goals(self, guild_id: int, user_id: int) -> list[ReachGoal]:
        rows = await self.db.fetchall("SELECT * FROM reach_goal WHERE guild_id = ? AND user_id = ? "
                                      "AND removed_at IS NULL ORDER BY sort, id", (guild_id, user_id))
        return [_goal(r) for r in rows]

    async def removed_lineages(self, guild_id: int, user_id: int) -> set[str]:
        rows = await self.db.fetchall("SELECT lineage_key FROM reach_goal WHERE guild_id = ? AND user_id = ? "
                                      "AND removed_at IS NOT NULL", (guild_id, user_id))
        return {r["lineage_key"] for r in rows}

    async def get(self, goal_id: int) -> ReachGoal | None:
        r = await self.db.fetchone("SELECT * FROM reach_goal WHERE id = ? AND removed_at IS NULL", (goal_id,))
        return _goal(r) if r else None

    async def add(self, *, guild_id: int, user_id: int, lineage_key: str, title: str, emoji: str, unit: str,
                  start: Decimal, target: Decimal, is_time: bool, deadline: date | None, days: frozenset[int],
                  category: str, start_week: str, now: datetime) -> int:
        async with self.db.transaction():
            r = await self.db.fetchone("SELECT COALESCE(MAX(sort), -1) + 1 AS n FROM reach_goal "
                                       "WHERE guild_id = ? AND user_id = ? AND removed_at IS NULL", (guild_id, user_id))
            return await self.db.execute(
                "INSERT INTO reach_goal (guild_id, user_id, lineage_key, title, emoji, unit, start_value, target_value, "
                "is_time, deadline, days, category, sort, start_week, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (guild_id, user_id, lineage_key, title, emoji, unit, format(start, "f"), format(target, "f"),
                 int(is_time), deadline.isoformat() if deadline else None, _days(days), category, r["n"], start_week,
                 ts(now), ts(now)))

    async def update(self, goal_id: int, *, title: str, emoji: str, unit: str, start: Decimal, target: Decimal,
                     is_time: bool, deadline: date | None, days: frozenset[int], category: str, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE reach_goal SET title = ?, emoji = ?, unit = ?, start_value = ?, target_value = ?, is_time = ?, "
                "deadline = ?, days = ?, category = ?, reached_at = NULL, updated_at = ? WHERE id = ?",
                (title, emoji, unit, format(start, "f"), format(target, "f"), int(is_time),
                 deadline.isoformat() if deadline else None, _days(days), category, ts(now), goal_id))

    async def remove(self, goal_id: int, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE reach_goal SET removed_at = ?, updated_at = ? WHERE id = ?",
                                  (ts(now), ts(now), goal_id))

    async def set_sorts(self, order: list[int], now: datetime) -> None:
        async with self.db.transaction():
            for i, goal_id in enumerate(order):
                await self.db.execute("UPDATE reach_goal SET sort = ?, updated_at = ? WHERE id = ?",
                                      (i, ts(now), goal_id))

    async def mark_reached(self, goal_id: int, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE reach_goal SET reached_at = COALESCE(reached_at, ?) WHERE id = ?",
                                  (ts(now), goal_id))

    async def save_reading(self, goal_id: int, day: date, value: Decimal, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("INSERT INTO reach_reading (goal_id, local_date, value, updated_at) VALUES (?, ?, ?, ?) "
                                  "ON CONFLICT(goal_id, local_date) DO UPDATE SET value = excluded.value, "
                                  "updated_at = excluded.updated_at",
                                  (goal_id, day.isoformat(), format(value, "f"), ts(now)))

    async def delete_reading(self, goal_id: int, day: date) -> None:
        async with self.db.transaction():
            await self.db.execute("DELETE FROM reach_reading WHERE goal_id = ? AND local_date = ?",
                                  (goal_id, day.isoformat()))

    async def readings(self, goal_id: int) -> list[tuple[date, Decimal]]:
        rows = await self.db.fetchall("SELECT local_date, value FROM reach_reading WHERE goal_id = ? "
                                      "ORDER BY local_date", (goal_id,))
        return [(date.fromisoformat(r["local_date"]), Decimal(r["value"])) for r in rows]

    async def latest(self, goal_id: int) -> tuple[date, Decimal] | None:
        r = await self.db.fetchone("SELECT local_date, value FROM reach_reading WHERE goal_id = ? "
                                   "ORDER BY local_date DESC LIMIT 1", (goal_id,))
        return (date.fromisoformat(r["local_date"]), Decimal(r["value"])) if r else None
