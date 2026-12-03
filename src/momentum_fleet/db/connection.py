"""SQLite connection, pragmas, migrations and short explicit transactions.

The connection runs in autocommit mode (``isolation_level=None``); every write goes through
``Database.transaction()`` which issues ``BEGIN IMMEDIATE`` so concurrent writers wait on
``busy_timeout`` instead of failing halfway through.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

import aiosqlite

log = logging.getLogger(__name__)

BUSY_TIMEOUT_MS = 5000
_MIGRATION_RE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def load_migrations() -> list[Migration]:
    pkg = resources.files("momentum_fleet.db") / "migrations"
    found: list[Migration] = []
    for entry in pkg.iterdir():
        m = _MIGRATION_RE.match(entry.name)
        if m:
            found.append(Migration(int(m.group(1)), entry.name, entry.read_text(encoding="utf-8")))
    found.sort(key=lambda mg: mg.version)
    versions = [mg.version for mg in found]
    if versions != list(range(1, len(versions) + 1)):
        raise RuntimeError(f"Migrations must be numbered 0001, 0002, ... without gaps: {versions}")
    return found


class Database:
    def __init__(self, conn: aiosqlite.Connection, path: str) -> None:
        self.conn = conn
        self.path = path
        self._tx_lock = asyncio.Lock()
        self._tx_owner: asyncio.Task | None = None

    @classmethod
    async def open(cls, path: str | Path) -> Database:
        path_str = str(path)
        if path_str != ":memory:":
            Path(path_str).parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(path_str, isolation_level=None)
        conn.row_factory = aiosqlite.Row
        await conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        await conn.execute("PRAGMA foreign_keys = ON")
        if path_str != ":memory:":
            await conn.execute("PRAGMA journal_mode = WAL")
            await conn.execute("PRAGMA synchronous = NORMAL")
        db = cls(conn, path_str)
        await db.migrate()
        return db

    async def close(self) -> None:
        await self.conn.close()

    # ------------------------------------------------------------------ migrations

    async def schema_version(self) -> int:
        await self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
            "applied_at TEXT NOT NULL)"
        )
        async with self.conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version") as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def migrate(self) -> int:
        current = await self.schema_version()
        applied = current
        for mg in load_migrations():
            if mg.version <= current:
                continue
            log.info("Applying migration %s", mg.name)
            now = datetime.now(UTC).isoformat()
            # executescript commits any open transaction first, so wrap the script in its own BEGIN/COMMIT.
            script = (
                "BEGIN IMMEDIATE;\n"
                f"{mg.sql}\n;\n"
                f"INSERT INTO schema_version(version, name, applied_at) VALUES ({mg.version}, '{mg.name}', '{now}');\n"
                "COMMIT;"
            )
            try:
                await self.conn.executescript(script)
            except Exception:
                if self.conn.in_transaction:
                    await self.conn.execute("ROLLBACK")
                raise
            applied = mg.version
        return applied

    # ------------------------------------------------------------------ transactions

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Short write transaction on the shared connection.

        Transactions from different tasks are serialized by a lock (they would otherwise interleave on one
        connection). A nested call from the task that already holds the transaction joins it.
        """
        task = asyncio.current_task()
        if self._tx_owner is not None and self._tx_owner is task:
            yield self.conn
            return
        async with self._tx_lock:
            self._tx_owner = task
            try:
                await self.conn.execute("BEGIN IMMEDIATE")
                try:
                    yield self.conn
                except BaseException:
                    await self.conn.execute("ROLLBACK")
                    raise
                else:
                    await self.conn.execute("COMMIT")
            finally:
                self._tx_owner = None

    # ------------------------------------------------------------------ read helpers

    async def fetchone(self, sql: str, params: tuple | dict = ()) -> aiosqlite.Row | None:
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchone()

    async def fetchall(self, sql: str, params: tuple | dict = ()) -> list[aiosqlite.Row]:
        async with self.conn.execute(sql, params) as cur:
            return list(await cur.fetchall())

    async def execute(self, sql: str, params: tuple | dict = ()) -> int:
        """Run a write statement and return lastrowid (callers should be inside ``transaction()``)."""
        async with self.conn.execute(sql, params) as cur:
            return cur.lastrowid or 0

    async def execute_rowcount(self, sql: str, params: tuple | dict = ()) -> int:
        async with self.conn.execute(sql, params) as cur:
            return cur.rowcount
