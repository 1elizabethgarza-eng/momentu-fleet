"""Daily reports and per-goal entries. Re-entering a goal/date replaces it (upsert), never adds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ...domain.checkin import Entry, EntryStatus
from ..connection import Database
from .common import day, dec, parse_day, parse_ts, ts


@dataclass(frozen=True)
class DailyReport:
    id: int
    enrollment_id: int
    local_date: date
    required: bool
    first_valid_submitted_at: datetime
    on_time: bool
    receipt_message_id: int | None
    version: int


def _report(row) -> DailyReport:
    return DailyReport(
        row["id"], row["enrollment_id"], parse_day(row["local_date"]), bool(row["required"]),
        parse_ts(row["first_valid_submitted_at"]),  # type: ignore[arg-type]
        bool(row["on_time"]), row["receipt_message_id"], row["version"],
    )


class CheckinRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def publish(
        self, *, enrollment_id: int, local_date: date, required: bool, submitted_at: datetime, on_time: bool,
        entries: list[Entry], goal_ids: dict[str, int],
    ) -> tuple[DailyReport, bool]:
        """Store a published check-in. Returns (report, created).

        The first valid submission fixes ``first_valid_submitted_at`` and ``on_time``; later corrections
        update entries and bump the version but never change punctuality.
        """
        async with self.db.transaction():
            existing = await self.db.fetchone(
                "SELECT * FROM daily_report WHERE enrollment_id = ? AND local_date = ?", (enrollment_id, day(local_date))
            )
            created = existing is None
            if created:
                await self.db.execute(
                    "INSERT INTO daily_report (enrollment_id, local_date, required, first_valid_submitted_at, on_time, "
                    "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (enrollment_id, day(local_date), int(required), ts(submitted_at), int(on_time), ts(submitted_at)),
                )
            else:
                await self.db.execute(
                    "UPDATE daily_report SET version = version + 1, updated_at = ? WHERE id = ?",
                    (ts(submitted_at), existing["id"]),
                )
            for e in entries:
                if e.day != local_date:
                    raise ValueError("Every entry must belong to the report's date")
                gid = goal_ids[e.goal_key]
                await self.db.execute(
                    "INSERT INTO goal_entry (goal_id, local_date, status, amount, updated_at) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(goal_id, local_date) DO UPDATE SET status = excluded.status, amount = excluded.amount, "
                    "revision = revision + 1, updated_at = excluded.updated_at",
                    (gid, day(e.day), str(e.status), dec(e.amount), ts(submitted_at)),
                )
            row = await self.db.fetchone(
                "SELECT * FROM daily_report WHERE enrollment_id = ? AND local_date = ?", (enrollment_id, day(local_date))
            )
        assert row is not None
        return _report(row), created

    async def set_receipt(self, report_id: int, message_id: int) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE daily_report SET receipt_message_id = ? WHERE id = ?", (message_id, report_id))

    async def reports(self, enrollment_id: int) -> list[DailyReport]:
        rows = await self.db.fetchall(
            "SELECT * FROM daily_report WHERE enrollment_id = ? ORDER BY local_date", (enrollment_id,)
        )
        return [_report(r) for r in rows]

    async def entries(self, enrollment_id: int) -> list[Entry]:
        rows = await self.db.fetchall(
            "SELECT gs.lineage_key, ge.local_date, ge.status, ge.amount FROM goal_entry ge "
            "JOIN goal_snapshot gs ON gs.id = ge.goal_id WHERE gs.enrollment_id = ? ORDER BY ge.local_date, gs.sort",
            (enrollment_id,),
        )
        return [Entry(r["lineage_key"], parse_day(r["local_date"]), EntryStatus(r["status"]), Decimal(r["amount"]))
                for r in rows]

    async def report_for(self, enrollment_id: int, local_date: date) -> DailyReport | None:
        row = await self.db.fetchone("SELECT * FROM daily_report WHERE enrollment_id = ? AND local_date = ?",
                                     (enrollment_id, day(local_date)))
        return _report(row) if row else None

    async def delete_entry(self, goal_id: int, local_date: date, now: datetime) -> int:
        """Admin correction only: remove one goal result. The day's report (presence) stays."""
        async with self.db.transaction():
            n = await self.db.execute_rowcount("DELETE FROM goal_entry WHERE goal_id = ? AND local_date = ?",
                                               (goal_id, day(local_date)))
            await self.db.execute("UPDATE daily_report SET version = version + 1, updated_at = ? WHERE local_date = ? "
                                  "AND enrollment_id = (SELECT enrollment_id FROM goal_snapshot WHERE id = ?)",
                                  (ts(now), day(local_date), goal_id))
        return n

    async def mark_on_time(self, report_id: int, now: datetime) -> None:
        """Admin correction only (documented technical error): the original classification is otherwise fixed."""
        async with self.db.transaction():
            await self.db.execute("UPDATE daily_report SET on_time = 1, version = version + 1, updated_at = ? "
                                  "WHERE id = ?", (ts(now), report_id))

    async def has_entries(self, enrollment_id: int) -> bool:
        row = await self.db.fetchone(
            "SELECT 1 FROM goal_entry ge JOIN goal_snapshot gs ON gs.id = ge.goal_id WHERE gs.enrollment_id = ? LIMIT 1",
            (enrollment_id,),
        )
        return row is not None
