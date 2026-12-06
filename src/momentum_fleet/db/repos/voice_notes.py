"""Member voice notes for the weekly podcast (the audio file lives on disk; this table points to it)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ...domain.calendar import WeekId
from ..connection import Database
from .common import ts


@dataclass(frozen=True)
class VoiceNote:
    id: int
    guild_id: int
    user_id: int
    week: WeekId
    file_path: str
    filename: str
    content_type: str
    size_bytes: int
    duration_secs: float | None
    topic: str
    status: str
    consent_at: str | None
    created_at: str
    kind: str = "audio"            # 'audio' (a recording) or 'text' (read aloud by the host)
    text_body: str = ""
    message_id: int | None = None  # the member's message in the podcast thread, if it came from there


def _note(r) -> VoiceNote:
    return VoiceNote(r["id"], r["guild_id"], r["user_id"], WeekId.parse(r["iso_week"]), r["file_path"], r["filename"],
                     r["content_type"], r["size_bytes"], r["duration_secs"], r["topic"], r["status"], r["consent_at"],
                     r["created_at"], r["kind"], r["text_body"], r["message_id"])


class VoiceNoteRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, note_id: int) -> VoiceNote | None:
        r = await self.db.fetchone("SELECT * FROM voice_note WHERE id = ?", (note_id,))
        return _note(r) if r else None

    async def for_member_week(self, guild_id: int, user_id: int, week: WeekId) -> VoiceNote | None:
        r = await self.db.fetchone("SELECT * FROM voice_note WHERE guild_id = ? AND user_id = ? AND iso_week = ?",
                                   (guild_id, user_id, str(week)))
        return _note(r) if r else None

    async def for_week(self, guild_id: int, week: WeekId, statuses: tuple[str, ...] = ("shared", "used")
                       ) -> list[VoiceNote]:
        marks = ", ".join("?" for _ in statuses)
        rows = await self.db.fetchall(
            f"SELECT * FROM voice_note WHERE guild_id = ? AND iso_week = ? AND status IN ({marks}) ORDER BY created_at",
            (guild_id, str(week), *statuses))
        return [_note(r) for r in rows]

    async def save_draft(self, guild_id: int, user_id: int, week: WeekId, now: datetime, *, file_path: str,
                         filename: str, content_type: str, size_bytes: int, duration_secs: float | None,
                         topic: str) -> tuple[VoiceNote, str | None]:
        """New or replacement note (back to 'draft': the member agrees again). Returns (note, replaced file path)."""
        old = await self.for_member_week(guild_id, user_id, week)
        if old and old.status == "used":
            raise ValueError("Your voice note is already in the published episode.")
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO voice_note (guild_id, user_id, iso_week, file_path, filename, content_type, size_bytes, "
                "duration_secs, topic, status, consent_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', NULL, ?, ?) "
                "ON CONFLICT(guild_id, user_id, iso_week) DO UPDATE SET file_path = excluded.file_path, "
                "filename = excluded.filename, content_type = excluded.content_type, size_bytes = excluded.size_bytes, "
                "duration_secs = excluded.duration_secs, topic = excluded.topic, status = 'draft', consent_at = NULL, "
                "updated_at = excluded.updated_at, kind = 'audio', text_body = '', message_id = NULL",
                (guild_id, user_id, str(week), file_path, filename, content_type, size_bytes, duration_secs, topic,
                 ts(now), ts(now)))
        note = await self.for_member_week(guild_id, user_id, week)
        assert note is not None
        return note, (old.file_path if old and old.file_path and old.file_path != file_path else None)

    async def save_from_thread(self, guild_id: int, user_id: int, week: WeekId, now: datetime, *, message_id: int,
                               kind: str, text_body: str = "", file_path: str = "", filename: str = "",
                               content_type: str = "", size_bytes: int = 0, duration_secs: float | None = None
                               ) -> str | None:
        """An answer posted in the thread (posting there = agreeing to share; the thread says so). The member's
        latest answer replaces an earlier one. Returns the replaced audio file path, if any."""
        old = await self.for_member_week(guild_id, user_id, week)
        if old and old.status == "used":
            raise ValueError("That episode is already out.")
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO voice_note (guild_id, user_id, iso_week, file_path, filename, content_type, size_bytes, "
                "duration_secs, topic, status, consent_at, created_at, updated_at, kind, text_body, message_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', 'shared', ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id, iso_week) DO UPDATE SET file_path = excluded.file_path, "
                "filename = excluded.filename, content_type = excluded.content_type, size_bytes = excluded.size_bytes, "
                "duration_secs = excluded.duration_secs, topic = '', status = 'shared', "
                "consent_at = excluded.consent_at, updated_at = excluded.updated_at, kind = excluded.kind, "
                "text_body = excluded.text_body, message_id = excluded.message_id",
                (guild_id, user_id, str(week), file_path, filename, content_type, size_bytes, duration_secs,
                 ts(now), ts(now), ts(now), kind, text_body, message_id))
        return old.file_path if old and old.file_path and old.file_path != file_path else None

    async def by_message(self, message_id: int) -> VoiceNote | None:
        r = await self.db.fetchone("SELECT * FROM voice_note WHERE message_id = ?", (message_id,))
        return _note(r) if r else None

    async def share(self, note_id: int, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE voice_note SET status = 'shared', consent_at = ?, updated_at = ? "
                                  "WHERE id = ? AND status = 'draft'", (ts(now), ts(now), note_id))

    async def mark_used(self, note_ids: list[int], now: datetime) -> None:
        async with self.db.transaction():
            for nid in note_ids:
                await self.db.execute("UPDATE voice_note SET status = 'used', updated_at = ? WHERE id = ? "
                                      "AND status = 'shared'", (ts(now), nid))

    async def delete(self, note_id: int) -> str | None:
        """Withdraw: remove the row. Returns the file path for the caller to delete."""
        note = await self.get(note_id)
        if note is None:
            return None
        async with self.db.transaction():
            await self.db.execute("DELETE FROM voice_note WHERE id = ?", (note_id,))
        return note.file_path

    async def paths_for(self, guild_id: int, user_id: int) -> list[str]:
        rows = await self.db.fetchall("SELECT file_path FROM voice_note WHERE guild_id = ? AND user_id = ? "
                                      "AND file_path != ''",
                                      (guild_id, user_id))
        return [r["file_path"] for r in rows]

    async def forget(self, guild_id: int, user_id: int) -> None:
        """Data deletion (inside the caller's transaction). Files are removed by the caller."""
        await self.db.execute_rowcount("DELETE FROM voice_note WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
