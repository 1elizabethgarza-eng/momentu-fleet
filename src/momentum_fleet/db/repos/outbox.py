"""Transactional outbox: record a side effect once (unique dedupe key), deliver it with bounded retries.

Delivery outcomes:
* sent          — delivered; ``result_message_id`` stored for later reconciliation/edits.
* failed        — permanent failure (e.g. closed DMs) or retries exhausted; surfaced to admins, never resent.
* needs_review  — ambiguous result (timeout after send); an admin or the reconciler decides. Never blindly resent.
* expired       — ``not_after_utc`` passed before delivery (e.g. return reminder not sent on a later day).
* cancelled     — superseded (e.g. /resume cancels a pending return reminder).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..connection import Database
from .common import parse_ts, ts

MAX_ATTEMPTS = 5
BACKOFF_BASE_S = 30
BACKOFF_MAX_S = 30 * 60


def backoff(attempts: int) -> timedelta:
    """30 s, 60 s, 120 s, ... capped at 30 min."""
    return timedelta(seconds=min(BACKOFF_BASE_S * 2 ** max(0, attempts - 1), BACKOFF_MAX_S))


@dataclass(frozen=True)
class OutboxItem:
    id: int
    dedupe_key: str
    kind: str
    guild_id: int
    payload: dict[str, Any]
    status: str
    attempts: int
    next_attempt_utc: datetime
    not_after_utc: datetime | None
    last_error: str | None
    result_message_id: int | None


def _item(row) -> OutboxItem:
    return OutboxItem(
        row["id"], row["dedupe_key"], row["kind"], row["guild_id"], json.loads(row["payload_json"]), row["status"],
        row["attempts"], parse_ts(row["next_attempt_utc"]), parse_ts(row["not_after_utc"]),  # type: ignore[arg-type]
        row["last_error"], row["result_message_id"],
    )


class OutboxRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def enqueue(self, *, dedupe_key: str, kind: str, guild_id: int, payload: dict[str, Any],
                      due: datetime, now: datetime, not_after: datetime | None = None) -> bool:
        """Insert once. Returns False if the dedupe key already exists (in any status)."""
        async with self.db.transaction():
            n = await self.db.execute_rowcount(
                "INSERT INTO outbox (dedupe_key, kind, guild_id, payload_json, next_attempt_utc, not_after_utc, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(dedupe_key) DO NOTHING",
                (dedupe_key, kind, guild_id, json.dumps(payload, sort_keys=True), ts(due),
                 ts(not_after) if not_after else None, ts(now), ts(now)),
            )
        return n == 1

    async def get(self, dedupe_key: str) -> OutboxItem | None:
        row = await self.db.fetchone("SELECT * FROM outbox WHERE dedupe_key = ?", (dedupe_key,))
        return _item(row) if row else None

    async def claim_due(self, now: datetime, limit: int = 50) -> list[OutboxItem]:
        """Pending items whose time has come. Items past ``not_after_utc`` are expired instead of returned."""
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE outbox SET status = 'expired', updated_at = ? "
                "WHERE status = 'pending' AND not_after_utc IS NOT NULL AND not_after_utc <= ?",
                (ts(now), ts(now)),
            )
            rows = await self.db.fetchall(
                "SELECT * FROM outbox WHERE status = 'pending' AND next_attempt_utc <= ? ORDER BY "
                "next_attempt_utc, id LIMIT ?",
                (ts(now), limit),
            )
        return [_item(r) for r in rows]

    async def mark_sent(self, item_id: int, now: datetime, message_id: int | None = None) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE outbox SET status = 'sent', attempts = attempts + 1, result_message_id = ?, last_error = NULL, "
                "updated_at = ? WHERE id = ?",
                (message_id, ts(now), item_id),
            )

    async def mark_retry(self, item_id: int, now: datetime, error: str) -> str:
        """Transient failure: schedule a retry with backoff, or fail permanently after MAX_ATTEMPTS."""
        async with self.db.transaction():
            row = await self.db.fetchone("SELECT attempts FROM outbox WHERE id = ?", (item_id,))
            attempts = (row["attempts"] if row else 0) + 1
            status = "failed" if attempts >= MAX_ATTEMPTS else "pending"
            await self.db.execute(
                "UPDATE outbox SET status = ?, attempts = ?, next_attempt_utc = ?, last_error = ?, updated_at = "
                "? WHERE id = ?",
                (status, attempts, ts(now + backoff(attempts)), error[:500], ts(now), item_id),
            )
        return status

    async def mark_cancelled(self, item_id: int, now: datetime, why: str) -> None:
        """Delivery became unnecessary (e.g. the member checked in before the reminder went out)."""
        async with self.db.transaction():
            await self.db.execute("UPDATE outbox SET status = 'cancelled', last_error = ?, updated_at = ? WHERE id = ?",
                                  (why[:500], ts(now), item_id))

    async def mark_failed(self, item_id: int, now: datetime, error: str) -> None:
        await self._set(item_id, "failed", now, error)

    async def mark_needs_review(self, item_id: int, now: datetime, error: str) -> None:
        await self._set(item_id, "needs_review", now, error)

    async def cancel(self, dedupe_key: str, now: datetime) -> bool:
        async with self.db.transaction():
            n = await self.db.execute_rowcount(
                "UPDATE outbox SET status = 'cancelled', updated_at = ? WHERE dedupe_key = ? AND status = 'pending'",
                (ts(now), dedupe_key),
            )
        return n == 1

    async def cancel_prefix(self, prefix: str, now: datetime) -> int:
        """Cancel pending items whose key starts with ``prefix`` (e.g. all reminders of one pause)."""
        async with self.db.transaction():
            return await self.db.execute_rowcount(
                "UPDATE outbox SET status = 'cancelled', updated_at = ? WHERE status = 'pending' AND "
                "substr(dedupe_key, 1, ?) = ?",
                (ts(now), len(prefix), prefix),
            )

    async def pending_prefix(self, prefix: str) -> list[OutboxItem]:
        """Pending items whose key starts with ``prefix``, soonest first (e.g. one member's reminders)."""
        rows = await self.db.fetchall(
            "SELECT * FROM outbox WHERE status = 'pending' AND substr(dedupe_key, 1, ?) = ? "
            "ORDER BY next_attempt_utc, id", (len(prefix), prefix))
        return [_item(r) for r in rows]

    async def sent_prefix(self, prefix: str) -> list[OutboxItem]:
        """Delivered items whose key starts with ``prefix`` (e.g. one member's missed check-in notices)."""
        rows = await self.db.fetchall(
            "SELECT * FROM outbox WHERE status = 'sent' AND substr(dedupe_key, 1, ?) = ? AND result_message_id "
            "IS NOT NULL ORDER BY id", (len(prefix), prefix))
        return [_item(r) for r in rows]

    async def by_status(self, guild_id: int, status: str, limit: int = 50) -> list[OutboxItem]:
        rows = await self.db.fetchall(
            "SELECT * FROM outbox WHERE guild_id = ? AND status = ? ORDER BY updated_at DESC LIMIT ?",
            (guild_id, status, limit),
        )
        return [_item(r) for r in rows]

    async def _set(self, item_id: int, status: str, now: datetime, error: str) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE outbox SET status = ?, attempts = attempts + 1, last_error = ?, updated_at = ? WHERE id = ?",
                (status, error[:500], ts(now), item_id),
            )
