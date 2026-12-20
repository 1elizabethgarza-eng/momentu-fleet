"""Member introductions: the card's fields and the Discord messages that show it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..connection import Database
from .common import ts

REF_COLUMNS = ("card_channel_id", "card_message_id", "intro_channel_id", "intro_message_id", "welcome_message_id")


@dataclass(frozen=True)
class Intro:
    guild_id: int
    user_id: int
    channel_name: str              # what the member asked their channel to be called (set once)
    name: str = ""                 # shown on the card ("Meet …")
    location: str = ""             # "city, country, age", all optional
    main_goal: str = ""
    hopes: tuple[str, ...] = ()    # keys from domain.intros.HOPES
    extra: str = ""                # "anything else you'd like to share"
    interests: tuple[str, ...] = ()   # keys from domain.intros.INTERESTS (optional)
    loves: str = ""                # "things I love", free text (optional)
    card_channel_id: int | None = None
    card_message_id: int | None = None
    intro_channel_id: int | None = None
    intro_message_id: int | None = None
    welcome_message_id: int | None = None


class IntroRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, guild_id: int, user_id: int) -> Intro | None:
        r = await self.db.fetchone("SELECT * FROM member_intro WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        if r is None:
            return None
        return Intro(r["guild_id"], r["user_id"], r["channel_name"], name=r["name"], location=r["location"],
                     main_goal=r["main_goal"], hopes=tuple(h for h in r["hopes"].split(",") if h), extra=r["extra"],
                     interests=tuple(i for i in r["interests"].split(",") if i), loves=r["loves"],
                     **{c: r[c] for c in REF_COLUMNS})

    async def everyone(self, guild_id: int) -> list[Intro]:
        """Every intro, the oldest first."""
        rows = await self.db.fetchall("SELECT user_id FROM member_intro WHERE guild_id = ? ORDER BY created_at, user_id",
                                      (guild_id,))
        return [i for r in rows if (i := await self.get(guild_id, r["user_id"])) is not None]

    async def set_interests(self, guild_id: int, user_id: int, now: datetime, interests: tuple[str, ...],
                            loves: str) -> None:
        async with self.db.transaction():
            await self.db.execute("UPDATE member_intro SET interests = ?, loves = ?, updated_at = ? "
                                  "WHERE guild_id = ? AND user_id = ?",
                                  (",".join(interests), loves, ts(now), guild_id, user_id))

    async def save(self, guild_id: int, user_id: int, now: datetime, *, name: str, location: str, main_goal: str,
                   hopes: tuple[str, ...], extra: str, channel_name: str | None = None) -> Intro:
        """Create or update the intro (the member row must exist). ``channel_name`` is only set when given."""
        hopes_csv = ",".join(hopes)
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO member_intro (guild_id, user_id, channel_name, about, working_on, name, location, "
                "main_goal, hopes, extra, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET about = excluded.about, "
                "working_on = excluded.working_on, name = excluded.name, location = excluded.location, "
                "main_goal = excluded.main_goal, hopes = excluded.hopes, extra = excluded.extra, "
                "updated_at = excluded.updated_at, "
                "channel_name = CASE WHEN ? IS NULL THEN member_intro.channel_name ELSE excluded.channel_name END",
                (guild_id, user_id, channel_name or "", extra, main_goal, name, location, main_goal, hopes_csv, extra,
                 ts(now), ts(now), channel_name))
        intro = await self.get(guild_id, user_id)
        assert intro is not None
        return intro

    async def set_refs(self, guild_id: int, user_id: int, now: datetime, **refs: int | None) -> None:
        unknown = set(refs) - set(REF_COLUMNS)
        if unknown:
            raise ValueError(f"Unknown intro refs: {sorted(unknown)}")
        if not refs:
            return
        sets = ", ".join(f"{k} = ?" for k in refs)
        async with self.db.transaction():
            await self.db.execute(f"UPDATE member_intro SET {sets}, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (*refs.values(), ts(now), guild_id, user_id))

    async def forget(self, guild_id: int, user_id: int) -> None:
        """Inside the caller's transaction (privacy deletion)."""
        await self.db.execute_rowcount("DELETE FROM member_intro WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
