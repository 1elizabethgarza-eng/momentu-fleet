"""Smaller repositories: wizard drafts, pauses, message refs, audit log and heartbeat."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from ...domain.pause import PausePlan, PauseStatus
from ..connection import Database
from .common import day, parse_day, parse_ts, ts

DRAFT_RETENTION = timedelta(days=30)


class DraftRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def save(self, guild_id: int, user_id: int, kind: str, scope_key: str, payload: dict[str, Any],
                   now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO drafts (guild_id, user_id, kind, scope_key, payload_json, updated_at) VALUES (?, "
                "?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id, kind, scope_key) DO UPDATE SET payload_json = excluded.payload_json, "
                "updated_at = excluded.updated_at",
                (guild_id, user_id, kind, scope_key, json.dumps(payload, sort_keys=True), ts(now)),
            )

    async def load(self, guild_id: int, user_id: int, kind: str, scope_key: str) -> dict[str, Any] | None:
        row = await self.db.fetchone(
            "SELECT payload_json FROM drafts WHERE guild_id = ? AND user_id = ? AND kind = ? AND scope_key = ?",
            (guild_id, user_id, kind, scope_key),
        )
        return json.loads(row["payload_json"]) if row else None

    async def delete(self, guild_id: int, user_id: int, kind: str, scope_key: str) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "DELETE FROM drafts WHERE guild_id = ? AND user_id = ? AND kind = ? AND scope_key = ?",
                (guild_id, user_id, kind, scope_key),
            )

    async def purge_older_than(self, now: datetime, retention: timedelta = DRAFT_RETENTION) -> int:
        async with self.db.transaction():
            return await self.db.execute_rowcount("DELETE FROM drafts WHERE updated_at < ?", (ts(now - retention),))


@dataclass(frozen=True)
class Pause:
    id: int
    guild_id: int
    user_id: int
    plan: PausePlan
    status: PauseStatus


def _pause(row) -> Pause:
    return Pause(row["id"], row["guild_id"], row["user_id"],
                 PausePlan(parse_day(row["start_date"]), parse_day(row["return_date"])), PauseStatus(row["status"]))


class PauseRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(self, guild_id: int, user_id: int, plan: PausePlan, now: datetime) -> Pause:
        async with self.db.transaction():
            pid = await self.db.execute(
                "INSERT INTO pause (guild_id, user_id, start_date, return_date, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'scheduled', ?, ?)",
                (guild_id, user_id, day(plan.start), day(plan.return_date), ts(now), ts(now)),
            )
        return Pause(pid, guild_id, user_id, plan, PauseStatus.SCHEDULED)

    async def get(self, pause_id: int) -> Pause | None:
        row = await self.db.fetchone("SELECT * FROM pause WHERE id = ?", (pause_id,))
        return _pause(row) if row else None

    async def update_plan(self, pause_id: int, plan: PausePlan, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE pause SET start_date = ?, return_date = ?, updated_at = ? WHERE id = ? AND status = 'scheduled'",
                (day(plan.start), day(plan.return_date), ts(now), pause_id),
            )

    async def set_status(self, pause_id: int, status: PauseStatus, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE pause SET status = ?, updated_at = ? WHERE id = ?", (str(status), ts(now), pause_id)
            )

    async def scheduled_for(self, guild_id: int, user_id: int) -> list[Pause]:
        rows = await self.db.fetchall(
            "SELECT * FROM pause WHERE guild_id = ? AND user_id = ? AND status = 'scheduled' ORDER BY start_date",
            (guild_id, user_id),
        )
        return [_pause(r) for r in rows]

    async def covering(self, guild_id: int, user_id: int, d: date) -> Pause | None:
        row = await self.db.fetchone(
            "SELECT * FROM pause WHERE guild_id = ? AND user_id = ? AND status = 'scheduled' "
            "AND start_date <= ? AND return_date > ? ORDER BY start_date LIMIT 1",
            (guild_id, user_id, day(d), day(d)),
        )
        return _pause(row) if row else None


HIDDEN = "goals_hidden"    # message_ref row per member whose goals channel is off the crew's list (ui/inactive.py)


class MessageRefRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def put(self, guild_id: int, kind: str, scope_key: str, channel_id: int, message_id: int,
                  now: datetime, pinned: bool = False) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO message_ref (guild_id, kind, scope_key, channel_id, message_id, pinned, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(guild_id, kind, scope_key) DO UPDATE SET "
                "channel_id = excluded.channel_id, message_id = excluded.message_id, pinned = excluded.pinned, "
                "updated_at = excluded.updated_at",
                (guild_id, kind, scope_key, channel_id, message_id, int(pinned), ts(now)),
            )

    async def get(self, guild_id: int, kind: str, scope_key: str) -> tuple[int, int] | None:
        row = await self.db.fetchone(
            "SELECT channel_id, message_id FROM message_ref WHERE guild_id = ? AND kind = ? AND scope_key = ?",
            (guild_id, kind, scope_key),
        )
        return (row["channel_id"], row["message_id"]) if row else None

    async def forget(self, guild_id: int, kind: str, scope_key: str) -> None:
        async with self.db.transaction():
            await self.db.execute("DELETE FROM message_ref WHERE guild_id = ? AND kind = ? AND scope_key = ?",
                                  (guild_id, kind, scope_key))

    async def hidden_channel(self, guild_id: int, user_id: int, channel_id: int | None) -> bool:
        """This very channel was hidden after a quiet month (a new channel starts clean)."""
        ref = await self.get(guild_id, HIDDEN, str(user_id))
        return ref is not None and ref[0] == channel_id

    async def scope_for_channel(self, guild_id: int, kind: str, channel_id: int) -> str | None:
        """Reverse lookup: which scope (e.g. week) a stored channel (e.g. a thread) belongs to."""
        row = await self.db.fetchone(
            "SELECT scope_key FROM message_ref WHERE guild_id = ? AND kind = ? AND channel_id = ?",
            (guild_id, kind, channel_id))
        return row["scope_key"] if row else None


class AuditRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def record(self, *, guild_id: int, actor_id: int, action: str, now: datetime, target: str = "",
                     reason: str = "", before: Any = None, after: Any = None) -> int:
        async with self.db.transaction():
            return await self.db.execute(
                "INSERT INTO audit_log (guild_id, actor_id, action, target, reason, before_json, after_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (guild_id, actor_id, action, target, reason,
                 None if before is None else json.dumps(before, sort_keys=True, default=str),
                 None if after is None else json.dumps(after, sort_keys=True, default=str), ts(now)),
            )

    async def recent(self, guild_id: int, limit: int = 20) -> list[dict[str, Any]]:
        rows = await self.db.fetchall(
            "SELECT * FROM audit_log WHERE guild_id = ? ORDER BY id DESC LIMIT ?", (guild_id, limit)
        )
        return [dict(r) for r in rows]


class HeartbeatRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def last_tick(self) -> datetime | None:
        row = await self.db.fetchone("SELECT last_tick_at FROM heartbeat WHERE id = 1")
        return parse_ts(row["last_tick_at"]) if row else None

    async def start(self, now: datetime) -> datetime | None:
        """Record a process start. Returns the previous last tick (for outage detection)."""
        previous = await self.last_tick()
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO heartbeat (id, started_at, last_tick_at) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET started_at = excluded.started_at, last_tick_at = excluded.last_tick_at",
                (ts(now), ts(now)),
            )
        return previous

    async def tick(self, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE heartbeat SET last_tick_at = ? WHERE id = 1", (ts(now),))
