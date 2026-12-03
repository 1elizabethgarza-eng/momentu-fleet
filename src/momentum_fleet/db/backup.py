"""Online SQLite backups (never a raw copy of a live WAL database) with 7 daily + 4 weekly rotation."""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

DAILY_KEEP = 7
WEEKLY_KEEP = 4


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    size: int
    modified: datetime


def backup_dir(db_path: Path) -> Path:
    return db_path.parent / "backups"


def _backup(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".partial")
    if tmp.exists():
        tmp.unlink()
    # sqlite3's context manager only commits; close explicitly so Windows can rename the file.
    with closing(sqlite3.connect(src)) as source, closing(sqlite3.connect(tmp)) as target:
        source.backup(target)
    ok = verify(tmp)
    if not ok:
        tmp.unlink()
        raise RuntimeError(f"Backup failed integrity check: {dest.name}")
    tmp.replace(dest)


def verify(path: Path) -> bool:
    """Restore test: open the copy, run integrity_check and read the schema version."""
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            return False
        return conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] is not None


def _rotate(folder: Path, keep: int) -> list[Path]:
    files = sorted(folder.glob("momentum-*.sqlite3"))
    removed = files[:-keep] if len(files) > keep else []
    for f in removed:
        f.unlink()
    return removed


def run_backup(db_path: Path, today: date) -> list[Path]:
    """Create today's daily backup (and this ISO week's weekly one) if missing. Returns files created."""
    root = backup_dir(db_path)
    created: list[Path] = []
    daily = root / "daily" / f"momentum-{today.isoformat()}.sqlite3"
    if not daily.exists():
        _backup(db_path, daily)
        created.append(daily)
        _rotate(daily.parent, DAILY_KEEP)
    iso = today.isocalendar()
    weekly = root / "weekly" / f"momentum-{iso.year}-W{iso.week:02d}.sqlite3"
    if not weekly.exists():
        _backup(db_path, weekly)
        created.append(weekly)
        _rotate(weekly.parent, WEEKLY_KEEP)
    return created


async def run_backup_async(db_path: Path, today: date) -> list[Path]:
    return await asyncio.to_thread(run_backup, db_path, today)


def list_backups(db_path: Path) -> list[BackupInfo]:
    out = []
    for f in sorted(backup_dir(db_path).glob("*/momentum-*.sqlite3")):
        st = f.stat()
        out.append(BackupInfo(f, st.st_size, datetime.fromtimestamp(st.st_mtime).astimezone()))
    return out
