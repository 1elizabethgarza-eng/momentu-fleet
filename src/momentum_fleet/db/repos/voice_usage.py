"""Letters sent to the voice service per month (📻 Crew News, owner 2026-12-30)."""

from __future__ import annotations

from ..connection import Database


class VoiceUsageRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def used(self, month: str) -> int:
        row = await self.db.fetchone("SELECT chars FROM voice_usage WHERE month = ?", (month,))
        return row["chars"] if row else 0

    async def reserve(self, month: str, chars: int, limit: int) -> bool:
        """Count ``chars`` against the month; False (and nothing counted) when that would go over the limit."""
        async with self.db.transaction():
            await self.db.execute("INSERT INTO voice_usage (month) VALUES (?) ON CONFLICT(month) DO NOTHING", (month,))
            n = await self.db.execute_rowcount(
                "UPDATE voice_usage SET chars = chars + ? WHERE month = ? AND chars + ? <= ?", (chars, month, chars, limit))
        return n == 1
