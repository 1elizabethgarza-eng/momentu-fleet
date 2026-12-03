"""Proof photo references (IDs only; images stay in Discord) and frozen weekly theme snapshots."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime

from ...domain.calendar import WeekId
from ...domain.themes import Theme
from ..connection import Database
from .common import day, parse_day, ts


@dataclass(frozen=True)
class Evidence:
    attachment_id: int
    message_id: int
    channel_id: int
    goal_id: int
    local_date: date
    unavailable: bool = False

    def jump_url(self, guild_id: int) -> str:
        return f"https://discord.com/channels/{guild_id}/{self.channel_id}/{self.message_id}"


class DuplicateEvidenceError(ValueError):
    pass


class EvidenceRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def used_attachment_ids(self, attachment_ids: list[int]) -> dict[int, tuple[int, date]]:
        """attachment_id -> (goal_id, date) for attachments already mapped somewhere."""
        if not attachment_ids:
            return {}
        rows = await self.db.fetchall(
            f"SELECT attachment_id, goal_id, local_date FROM evidence WHERE attachment_id IN "
            f"({', '.join('?' for _ in attachment_ids)})",
            tuple(attachment_ids),
        )
        return {r["attachment_id"]: (r["goal_id"], parse_day(r["local_date"])) for r in rows}

    async def replace_for_date(self, *, guild_id: int, user_id: int, goal_ids: list[int], local_date: date,
                               items: list[Evidence], now: datetime) -> None:
        """Set the proof for these goals on this date (a correction replaces the previous mapping)."""
        async with self.db.transaction():
            for gid in goal_ids:
                await self.db.execute("DELETE FROM evidence WHERE goal_id = ? AND local_date = ?", (gid, day(local_date)))
            existing = await self.used_attachment_ids([e.attachment_id for e in items])
            if existing:
                raise DuplicateEvidenceError("A photo is already used as proof for another goal or date.")
            for e in items:
                await self.db.execute(
                    "INSERT INTO evidence (guild_id, user_id, attachment_id, message_id, channel_id, goal_id, local_date, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (guild_id, user_id, e.attachment_id, e.message_id, e.channel_id, e.goal_id, day(e.local_date), ts(now)),
                )

    async def for_enrollment(self, enrollment_id: int) -> list[Evidence]:
        rows = await self.db.fetchall(
            "SELECT ev.* FROM evidence ev JOIN goal_snapshot gs ON gs.id = ev.goal_id WHERE gs.enrollment_id = ? "
            "ORDER BY ev.local_date, gs.sort",
            (enrollment_id,),
        )
        return [Evidence(r["attachment_id"], r["message_id"], r["channel_id"], r["goal_id"], parse_day(r["local_date"]),
                         bool(r["unavailable"])) for r in rows]

    async def mark_message_unavailable(self, message_id: int) -> int:
        async with self.db.transaction():
            return await self.db.execute_rowcount("UPDATE evidence SET unavailable = 1 WHERE message_id = ?", (message_id,))


class WeekThemeRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, guild_id: int, week: WeekId) -> Theme | None:
        row = await self.db.fetchone("SELECT theme_json FROM week_theme WHERE guild_id = ? AND iso_week = ?",
                                     (guild_id, str(week)))
        return Theme.from_dict(json.loads(row["theme_json"])) if row else None

    async def snapshot(self, guild_id: int, week: WeekId, theme: Theme, now: datetime) -> Theme:
        """Freeze the theme for a week the first time it is used; later calls return the frozen copy."""
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO week_theme (guild_id, iso_week, theme_json, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(guild_id, iso_week) DO NOTHING",
                (guild_id, str(week), json.dumps(theme.to_dict(), ensure_ascii=False), ts(now)),
            )
        frozen = await self.get(guild_id, week)
        assert frozen is not None
        return frozen

    async def override(self, guild_id: int, week: WeekId, theme: Theme, now: datetime) -> None:
        """Admin choice for a week (only meaningful before trackers are published)."""
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO week_theme (guild_id, iso_week, theme_json, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(guild_id, iso_week) DO UPDATE SET theme_json = excluded.theme_json",
                (guild_id, str(week), json.dumps(theme.to_dict(), ensure_ascii=False), ts(now)),
            )
