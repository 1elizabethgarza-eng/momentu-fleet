"""Strike events, exemptions, outages, score snapshots, pause exception requests and render state."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from ..connection import Database
from .common import day, parse_day, parse_ts, ts


@dataclass(frozen=True)
class StrikeEvent:
    enrollment_id: int
    local_date: date
    stage: int
    dry_run: bool
    created_at: datetime


class StrikeRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def record(self, enrollment_id: int, d: date, stage: int, dry_run: bool, now: datetime) -> bool:
        """Idempotent per (enrollment, date, stage). Returns True if this notice should be acted on now:
        a new event, or a dry-run event being acted on for real after DRY_RUN was turned off."""
        async with self.db.transaction():
            row = await self.db.fetchone(
                "SELECT dry_run FROM strike_event WHERE enrollment_id = ? AND local_date = ? AND stage = ?",
                (enrollment_id, day(d), stage))
            if row is None:
                await self.db.execute(
                    "INSERT INTO strike_event (enrollment_id, local_date, stage, dry_run, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (enrollment_id, day(d), stage, int(dry_run), ts(now)))
                return True
            if row["dry_run"] and not dry_run:
                await self.db.execute(
                    "UPDATE strike_event SET dry_run = 0, created_at = ? WHERE enrollment_id = ? AND local_date = ? "
                    "AND stage = ?", (ts(now), enrollment_id, day(d), stage))
                return True
            return False

    async def for_enrollment(self, enrollment_id: int) -> list[StrikeEvent]:
        rows = await self.db.fetchall(
            "SELECT * FROM strike_event WHERE enrollment_id = ? ORDER BY local_date, stage", (enrollment_id,))
        return [StrikeEvent(r["enrollment_id"], parse_day(r["local_date"]), r["stage"], bool(r["dry_run"]),
                            parse_ts(r["created_at"])) for r in rows]  # type: ignore[arg-type]

    async def recent(self, guild_id: int, limit: int = 30) -> list[dict[str, Any]]:
        rows = await self.db.fetchall(
            "SELECT se.*, e.user_id, e.iso_week FROM strike_event se JOIN enrollment e ON e.id = se.enrollment_id "
            "WHERE e.guild_id = ? ORDER BY se.created_at DESC, se.stage DESC LIMIT ?", (guild_id, limit))
        return [dict(r) for r in rows]

    async def clear_stage(self, enrollment_id: int, stage: int) -> int:
        """Admin reinstatement: forget recorded stage events so a later genuine run can be recorded again."""
        async with self.db.transaction():
            return await self.db.execute_rowcount("DELETE FROM strike_event WHERE enrollment_id = ? AND stage = ?",
                                                  (enrollment_id, stage))

    async def dry_run_lost(self, enrollment_ids: list[int]) -> set[int]:
        if not enrollment_ids:
            return set()
        rows = await self.db.fetchall(
            f"SELECT DISTINCT enrollment_id FROM strike_event WHERE stage = 3 AND dry_run = 1 AND enrollment_id IN "
            f"({', '.join('?' for _ in enrollment_ids)})", tuple(enrollment_ids))
        return {r["enrollment_id"] for r in rows}


class ExemptRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def add(self, enrollment_id: int, dates: list[date], reason: str, now: datetime) -> int:
        n = 0
        async with self.db.transaction():
            for d in dates:
                n += await self.db.execute_rowcount(
                    "INSERT INTO exempt_date (enrollment_id, local_date, reason, created_at) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT DO NOTHING", (enrollment_id, day(d), reason, ts(now)))
        return n

    async def remove_from(self, enrollment_id: int, first: date, reason: str) -> int:
        """Remove future exemptions (e.g. early resume). Past exemptions are kept."""
        async with self.db.transaction():
            return await self.db.execute_rowcount(
                "DELETE FROM exempt_date WHERE enrollment_id = ? AND local_date >= ? AND reason = ?",
                (enrollment_id, day(first), reason))

    async def dates(self, enrollment_id: int) -> set[date]:
        rows = await self.db.fetchall("SELECT local_date FROM exempt_date WHERE enrollment_id = ?", (enrollment_id,))
        return {parse_day(r["local_date"]) for r in rows}

    async def dates_many(self, enrollment_ids: list[int]) -> dict[int, set[date]]:
        out: dict[int, set[date]] = {i: set() for i in enrollment_ids}
        if enrollment_ids:
            rows = await self.db.fetchall(
                f"SELECT enrollment_id, local_date FROM exempt_date WHERE enrollment_id IN "
                f"({', '.join('?' for _ in enrollment_ids)})", tuple(enrollment_ids))
            for r in rows:
                out[r["enrollment_id"]].add(parse_day(r["local_date"]))
        return out


@dataclass(frozen=True)
class Outage:
    id: int
    started_at: datetime
    ended_at: datetime
    reviewed: bool
    decision: str | None

    def covers(self, instant: datetime) -> bool:
        return self.started_at <= instant <= self.ended_at


class OutageRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def record(self, started_at: datetime, ended_at: datetime) -> int:
        async with self.db.transaction():
            return await self.db.execute("INSERT INTO outage (started_at, ended_at) VALUES (?, ?)",
                                         (ts(started_at), ts(ended_at)))

    async def unreviewed(self) -> list[Outage]:
        rows = await self.db.fetchall("SELECT * FROM outage WHERE reviewed = 0 ORDER BY started_at")
        return [self._o(r) for r in rows]

    async def get(self, outage_id: int) -> Outage | None:
        row = await self.db.fetchone("SELECT * FROM outage WHERE id = ?", (outage_id,))
        return self._o(row) if row else None

    async def review(self, outage_id: int, decision: str, actor_id: int, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE outage SET reviewed = 1, decision = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (decision, actor_id, ts(now), outage_id))

    @staticmethod
    def _o(r) -> Outage:
        return Outage(r["id"], parse_ts(r["started_at"]), parse_ts(r["ended_at"]),  # type: ignore[arg-type]
                      bool(r["reviewed"]), r["decision"])


class SnapshotRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def put(self, enrollment_id: int, kind: str, payload: dict[str, Any], now: datetime,
                  overwrite: bool) -> bool:
        async with self.db.transaction():
            sql = ("INSERT INTO weekly_score_snapshot (enrollment_id, kind, payload_json, computed_at) VALUES (?, ?, ?, ?) "
                   + ("ON CONFLICT DO UPDATE SET payload_json = excluded.payload_json, computed_at = excluded.computed_at"
                      if overwrite else "ON CONFLICT DO NOTHING"))
            return await self.db.execute_rowcount(sql, (enrollment_id, kind, json.dumps(payload, sort_keys=True),
                                                        ts(now))) == 1

    async def having(self, enrollment_ids: list[int], kind: str) -> set[int]:
        if not enrollment_ids:
            return set()
        rows = await self.db.fetchall(
            f"SELECT enrollment_id FROM weekly_score_snapshot WHERE kind = ? AND enrollment_id IN "
            f"({', '.join('?' for _ in enrollment_ids)})", (kind, *enrollment_ids))
        return {r["enrollment_id"] for r in rows}

    async def get(self, enrollment_id: int, kind: str) -> dict[str, Any] | None:
        row = await self.db.fetchone(
            "SELECT payload_json FROM weekly_score_snapshot WHERE enrollment_id = ? AND kind = ?", (enrollment_id, kind))
        return json.loads(row["payload_json"]) if row else None


@dataclass(frozen=True)
class ExceptionRequest:
    id: int
    pause_id: int
    enrollment_id: int
    status: str
    approved_from: date | None


class ExceptionRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(self, pause_id: int, enrollment_id: int, now: datetime) -> int:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO exception_request (pause_id, enrollment_id, status, created_at) VALUES (?, ?, 'pending', ?) "
                "ON CONFLICT(pause_id, enrollment_id) DO NOTHING", (pause_id, enrollment_id, ts(now)))
            row = await self.db.fetchone(
                "SELECT id FROM exception_request WHERE pause_id = ? AND enrollment_id = ?", (pause_id, enrollment_id))
        return row["id"]

    async def get(self, request_id: int) -> ExceptionRequest | None:
        row = await self.db.fetchone("SELECT * FROM exception_request WHERE id = ?", (request_id,))
        return self._r(row) if row else None

    async def pending(self, guild_id: int) -> list[ExceptionRequest]:
        rows = await self.db.fetchall(
            "SELECT x.* FROM exception_request x JOIN enrollment e ON e.id = x.enrollment_id "
            "WHERE e.guild_id = ? AND x.status = 'pending' ORDER BY x.created_at", (guild_id,))
        return [self._r(r) for r in rows]

    async def for_pause(self, pause_id: int) -> list[ExceptionRequest]:
        rows = await self.db.fetchall("SELECT * FROM exception_request WHERE pause_id = ?", (pause_id,))
        return [self._r(r) for r in rows]

    async def decide(self, request_id: int, status: str, approved_from: date | None, actor_id: int,
                     now: datetime) -> bool:
        async with self.db.transaction():
            return await self.db.execute_rowcount(
                "UPDATE exception_request SET status = ?, approved_from = ?, decided_by = ?, decided_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (status, day(approved_from) if approved_from else None, actor_id, ts(now), request_id)) == 1

    @staticmethod
    def _r(r) -> ExceptionRequest:
        return ExceptionRequest(r["id"], r["pause_id"], r["enrollment_id"], r["status"],
                                parse_day(r["approved_from"]) if r["approved_from"] else None)


class RenderStateRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, guild_id: int, kind: str, scope: str) -> tuple[str, datetime] | None:
        row = await self.db.fetchone(
            "SELECT content_hash, rendered_at FROM render_state WHERE guild_id = ? AND kind = ? AND scope_key = ?",
            (guild_id, kind, scope))
        return (row["content_hash"], parse_ts(row["rendered_at"])) if row else None  # type: ignore[return-value]

    async def put(self, guild_id: int, kind: str, scope: str, content_hash: str, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO render_state (guild_id, kind, scope_key, content_hash, rendered_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT DO UPDATE SET content_hash = excluded.content_hash, rendered_at = excluded.rendered_at",
                (guild_id, kind, scope, content_hash, ts(now)))
