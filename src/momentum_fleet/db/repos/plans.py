"""Strict mode plan cards: one per enrollment per day under 100% (owner request 2026-12-09)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ..connection import Database
from .common import ts


@dataclass(frozen=True)
class DailyPlan:
    enrollment_id: int
    local_date: date
    channel_id: int
    message_id: int
    plan_text: str | None
    written_at: str | None


def _plan(r) -> DailyPlan:
    return DailyPlan(r["enrollment_id"], date.fromisoformat(r["local_date"]), r["channel_id"], r["message_id"],
                     r["plan_text"], r["written_at"])


class PlanRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, enrollment_id: int, day: date) -> DailyPlan | None:
        r = await self.db.fetchone("SELECT * FROM daily_plan WHERE enrollment_id = ? AND local_date = ? "
                                   "AND cleared_at IS NULL", (enrollment_id, day.isoformat()))
        return _plan(r) if r else None

    async def unwritten_before(self, enrollment_id: int, day: date) -> DailyPlan | None:
        r = await self.db.fetchone(
            "SELECT * FROM daily_plan WHERE enrollment_id = ? AND local_date < ? AND written_at IS NULL "
            "AND cleared_at IS NULL ORDER BY local_date LIMIT 1", (enrollment_id, day.isoformat()))
        return _plan(r) if r else None

    async def open_before(self, enrollment_id: int, day: date) -> list[DailyPlan]:
        rows = await self.db.fetchall(
            "SELECT * FROM daily_plan WHERE enrollment_id = ? AND local_date < ? AND cleared_at IS NULL",
            (enrollment_id, day.isoformat()))
        return [_plan(r) for r in rows]

    async def create(self, enrollment_id: int, day: date, channel_id: int, message_id: int, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT OR REPLACE INTO daily_plan (enrollment_id, local_date, channel_id, message_id, created_at) "
                "VALUES (?, ?, ?, ?, ?)", (enrollment_id, day.isoformat(), channel_id, message_id, ts(now)))

    async def write(self, enrollment_id: int, day: date, text: str, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE daily_plan SET plan_text = ?, written_at = ? WHERE enrollment_id = ? "
                                  "AND local_date = ?", (text, ts(now), enrollment_id, day.isoformat()))

    async def clear(self, enrollment_id: int, day: date, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE daily_plan SET cleared_at = ? WHERE enrollment_id = ? AND local_date = ?",
                                  (ts(now), enrollment_id, day.isoformat()))
