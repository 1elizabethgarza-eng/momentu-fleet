"""Members, personal channel binding and time zone / mode history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ...domain.calendar import WeekId, get_zone
from ...domain.enrollment import Mode
from ..connection import Database
from .common import ts


@dataclass(frozen=True)
class Member:
    guild_id: int
    user_id: int
    personal_channel_id: int | None


@dataclass(frozen=True)
class Prefs:
    timezone: str
    mode: Mode
    effective_week: WeekId


class MemberRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, guild_id: int, user_id: int) -> Member | None:
        row = await self.db.fetchone("SELECT * FROM members WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        return Member(row["guild_id"], row["user_id"], row["personal_channel_id"]) if row else None

    async def by_channel(self, guild_id: int, channel_id: int) -> Member | None:
        row = await self.db.fetchone(
            "SELECT * FROM members WHERE guild_id = ? AND personal_channel_id = ?", (guild_id, channel_id)
        )
        return Member(row["guild_id"], row["user_id"], row["personal_channel_id"]) if row else None

    async def ensure(self, guild_id: int, user_id: int, now: datetime) -> Member:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO members (guild_id, user_id, created_at, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO NOTHING",
                (guild_id, user_id, ts(now), ts(now)),
            )
        member = await self.get(guild_id, user_id)
        assert member is not None
        return member

    async def reminder_time(self, guild_id: int, user_id: int) -> str | None:
        """The member's daily reminder setting: None = default 8 PM, 'off', or 'HH:MM' (local)."""
        row = await self.db.fetchone("SELECT reminder_time FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return row["reminder_time"] if row else None

    async def reminder_times(self, guild_id: int) -> dict[int, str]:
        """Members who changed their reminder (anyone missing uses the default)."""
        rows = await self.db.fetchall(
            "SELECT user_id, reminder_time FROM members WHERE guild_id = ? AND reminder_time IS NOT NULL", (guild_id,))
        return {r["user_id"]: r["reminder_time"] for r in rows}

    async def set_reminder_time(self, guild_id: int, user_id: int, value: str | None, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET reminder_time = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (value, ts(now), guild_id, user_id))

    async def numbers_only(self, guild_id: int, user_id: int) -> bool:
        """Goals card style: numbers only (True) or the daily squares (False, default)."""
        row = await self.db.fetchone("SELECT card_style FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return bool(row and row["card_style"] == "numbers")

    async def set_numbers_only(self, guild_id: int, user_id: int, on: bool, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET card_style = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  ("numbers" if on else None, ts(now), guild_id, user_id))

    async def card_color(self, guild_id: int, user_id: int) -> str | None:
        """The member's own square for done days on their goals card (None: the week's color)."""
        row = await self.db.fetchone("SELECT card_color FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return row["card_color"] if row else None

    async def set_card_color(self, guild_id: int, user_id: int, square: str | None, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET card_color = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (square, ts(now), guild_id, user_id))

    async def picture(self, guild_id: int, user_id: int) -> str | None:
        """The address of their picture just for this server (owner 2026-12-20); None = their Discord picture."""
        row = await self.db.fetchone("SELECT picture_url FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return row["picture_url"] if row else None

    async def set_picture(self, guild_id: int, user_id: int, url: str | None, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET picture_url = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (url, ts(now), guild_id, user_id))

    async def pings_off(self, guild_id: int, user_id: int) -> bool:
        """They turned ⚡ Crew pings off (owner 2026-12-20)."""
        row = await self.db.fetchone("SELECT crew_pings_off FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return bool(row and row["crew_pings_off"])

    async def set_pings_off(self, guild_id: int, user_id: int, off: bool, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET crew_pings_off = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (int(off), ts(now), guild_id, user_id))

    async def news_off(self, guild_id: int) -> set[int]:
        """Members who left 📻 Crew News (owner 2026-12-30)."""
        rows = await self.db.fetchall("SELECT user_id FROM members WHERE guild_id = ? AND crew_news_off = 1", (guild_id,))
        return {r["user_id"] for r in rows}

    async def set_news_off(self, guild_id: int, user_id: int, off: bool, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET crew_news_off = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (int(off), ts(now), guild_id, user_id))

    async def personal_emoji(self, guild_id: int, user_id: int) -> str | None:
        """The member's own emoji (owner 2026-12-12); None = the default ⚓."""
        row = await self.db.fetchone("SELECT personal_emoji FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return row["personal_emoji"] if row else None

    async def personal_emojis(self, guild_id: int) -> dict[int, str]:
        rows = await self.db.fetchall("SELECT user_id, personal_emoji FROM members WHERE guild_id = ? "
                                      "AND personal_emoji IS NOT NULL", (guild_id,))
        return {r["user_id"]: r["personal_emoji"] for r in rows}

    async def set_personal_emoji(self, guild_id: int, user_id: int, emoji: str | None, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET personal_emoji = ?, updated_at = ? WHERE guild_id = ? "
                                  "AND user_id = ?", (emoji, ts(now), guild_id, user_id))

    async def emoji_rules(self, guild_id: int) -> dict[str, bool]:
        """Admin changes to the built-in blocked list: emoji -> blocked (True) or allowed (False)."""
        rows = await self.db.fetchall("SELECT emoji, blocked FROM blocked_emoji WHERE guild_id = ?", (guild_id,))
        return {r["emoji"]: bool(r["blocked"]) for r in rows}

    async def set_emoji_rule(self, guild_id: int, emoji: str, blocked: bool, now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute("INSERT INTO blocked_emoji (guild_id, emoji, blocked, updated_at) VALUES (?, ?, ?, ?) "
                                  "ON CONFLICT(guild_id, emoji) DO UPDATE SET blocked = excluded.blocked, "
                                  "updated_at = excluded.updated_at", (guild_id, emoji, int(blocked), ts(now)))

    async def quote(self, guild_id: int, user_id: int, week: str) -> str:
        """The member's quote for the week ('' if none) (owner 2026-12-09)."""
        row = await self.db.fetchone("SELECT quote FROM week_quote WHERE guild_id = ? AND user_id = ? AND iso_week = ?",
                                     (guild_id, user_id, week))
        return row["quote"] if row else ""

    async def last_quote(self, guild_id: int, user_id: int, before_week: str) -> str:
        """Their most recent quote from an earlier week ('' if none)."""
        row = await self.db.fetchone("SELECT quote FROM week_quote WHERE guild_id = ? AND user_id = ? AND iso_week < ? "
                                     "ORDER BY iso_week DESC LIMIT 1", (guild_id, user_id, before_week))
        return row["quote"] if row else ""

    async def set_quote(self, guild_id: int, user_id: int, week: str, quote: str, now: datetime) -> None:
        async with self.db.transaction():
            if quote:
                await self.db.execute("INSERT INTO week_quote (guild_id, user_id, iso_week, quote, updated_at) "
                                      "VALUES (?, ?, ?, ?, ?) ON CONFLICT(guild_id, user_id, iso_week) DO UPDATE "
                                      "SET quote = excluded.quote, updated_at = excluded.updated_at",
                                      (guild_id, user_id, week, quote, ts(now)))
            else:
                await self.db.execute("DELETE FROM week_quote WHERE guild_id = ? AND user_id = ? AND iso_week = ?",
                                      (guild_id, user_id, week))

    async def warning_times(self, guild_id: int) -> dict[int, str]:
        """Members who moved their final warning (anyone missing uses the default 6 PM)."""
        rows = await self.db.fetchall(
            "SELECT user_id, warning_time FROM members WHERE guild_id = ? AND warning_time IS NOT NULL", (guild_id,))
        return {r["user_id"]: r["warning_time"] for r in rows}

    async def warning_time(self, guild_id: int, user_id: int) -> str | None:
        return (await self.warning_times(guild_id)).get(user_id)

    async def set_warning_time(self, guild_id: int, user_id: int, value: str | None, now: datetime) -> None:
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET warning_time = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (value, ts(now), guild_id, user_id))

    async def reminder_where(self, guild_id: int, user_id: int) -> str:
        """Where private notices go: 'dm' (default, falls back to the goals channel) or 'channel'."""
        row = await self.db.fetchone("SELECT reminder_where FROM members WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return (row["reminder_where"] if row else None) or "dm"

    async def set_reminder_where(self, guild_id: int, user_id: int, where: str, now: datetime) -> None:
        if where not in ("dm", "channel"):
            raise ValueError(where)
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute("UPDATE members SET reminder_where = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                                  (None if where == "dm" else where, ts(now), guild_id, user_id))

    async def bind_channel(self, guild_id: int, user_id: int, channel_id: int, now: datetime) -> Member | None:
        """Map a personal channel to a member. Returns the previous owner if the channel was moved."""
        async with self.db.transaction():
            previous = await self.by_channel(guild_id, channel_id)
            if previous and previous.user_id != user_id:
                await self.db.execute(
                    "UPDATE members SET personal_channel_id = NULL, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                    (ts(now), guild_id, previous.user_id),
                )
            await self.db.execute(
                "INSERT INTO members (guild_id, user_id, personal_channel_id, created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET personal_channel_id = excluded.personal_channel_id, "
                "updated_at = excluded.updated_at",
                (guild_id, user_id, channel_id, ts(now), ts(now)),
            )
        return previous if previous and previous.user_id != user_id else None

    async def set_prefs(self, guild_id: int, user_id: int, timezone: str, mode: Mode,
                        effective_week: WeekId, now: datetime) -> None:
        """Record preferences effective from ``effective_week`` (replacing any change already queued for it)."""
        get_zone(timezone)  # validates
        await self.ensure(guild_id, user_id, now)
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO member_prefs_history (guild_id, user_id, effective_week, timezone, mode, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(guild_id, user_id, effective_week) DO UPDATE SET "
                "timezone = excluded.timezone, mode = excluded.mode, created_at = excluded.created_at",
                (guild_id, user_id, str(effective_week), timezone, str(mode), ts(now)),
            )

    async def prefs_for(self, guild_id: int, user_id: int, week: WeekId) -> Prefs | None:
        """Preferences in force for ``week``: the latest change effective on or before it.

        ISO week strings ("2027-W01") sort correctly as text because both parts are zero-padded.
        """
        row = await self.db.fetchone(
            "SELECT * FROM member_prefs_history WHERE guild_id = ? AND user_id = ? AND effective_week <= ? "
            "ORDER BY effective_week DESC LIMIT 1",
            (guild_id, user_id, str(week)),
        )
        if row is None:
            return None
        return Prefs(row["timezone"], Mode(row["mode"]), WeekId.parse(row["effective_week"]))

    async def pending_prefs(self, guild_id: int, user_id: int, after: WeekId) -> list[Prefs]:
        rows = await self.db.fetchall(
            "SELECT * FROM member_prefs_history WHERE guild_id = ? AND user_id = ? AND effective_week > ? "
            "ORDER BY effective_week",
            (guild_id, user_id, str(after)),
        )
        return [Prefs(r["timezone"], Mode(r["mode"]), WeekId.parse(r["effective_week"])) for r in rows]

    async def list_bound(self, guild_id: int) -> list[Member]:
        rows = await self.db.fetchall(
            "SELECT * FROM members WHERE guild_id = ? AND personal_channel_id IS NOT NULL ORDER BY user_id", (guild_id,)
        )
        return [Member(r["guild_id"], r["user_id"], r["personal_channel_id"]) for r in rows]
