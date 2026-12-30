"""Guild configuration, channel map and admin identities (editable via /admin configure)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..connection import Database
from .common import ts

CHANNEL_KEYS = (
    "main_board", "read_rules", "pause_vacation", "daily_status", "new_week_goals",
    "weekly_leaderboard", "my_goals_category", "introductions",       # mindset-reset removed (owner 2026-12-12)
)
# Features that stay off until their channel is configured.
OPTIONAL_CHANNEL_KEYS = ("podcast", "inactive_category", "quick_goals", "pause_category", "watchers",
                         "fun_things")
ALL_CHANNEL_KEYS = CHANNEL_KEYS + OPTIONAL_CHANNEL_KEYS
# Channels the bot no longer uses: ignored if an old config file still lists them.
RETIRED_CHANNEL_KEYS = ("mindset_reset",)   # owner 2026-12-12

SETTING_COLUMNS = (
    "announcement_weekday", "announcement_time", "announcement_timezone", "board_timezone",
    "leaderboard_delay_min", "max_goals", "late_correction_weeks", "reflection_prompts",
    "alert_channel_id", "dry_run", "buddies_enabled",
)


@dataclass
class GuildSettings:
    guild_id: int
    announcement_weekday: str = "sunday"
    announcement_time: str = "08:00"
    announcement_timezone: str = "America/Chicago"
    board_timezone: str = "America/Chicago"
    leaderboard_delay_min: int = 5
    max_goals: int = 50
    late_correction_weeks: int = 0
    reflection_prompts: bool = False
    alert_channel_id: int = 0
    dry_run: bool = True
    buddies_enabled: bool = True
    channels: dict[str, int] = field(default_factory=dict)
    admin_role_ids: set[int] = field(default_factory=set)
    admin_user_ids: set[int] = field(default_factory=set)

    def channel(self, key: str) -> int:
        return self.channels.get(key, 0)

    def missing_channels(self) -> list[str]:
        return [k for k in CHANNEL_KEYS if not self.channels.get(k)]


class GuildRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, guild_id: int) -> GuildSettings | None:
        row = await self.db.fetchone("SELECT * FROM guild_config WHERE guild_id = ?", (guild_id,))
        if row is None:
            return None
        s = GuildSettings(guild_id)
        for col in SETTING_COLUMNS:
            setattr(s, col, row[col])
        s.reflection_prompts = bool(row["reflection_prompts"])
        s.dry_run = bool(row["dry_run"])
        s.buddies_enabled = bool(row["buddies_enabled"])
        for r in await self.db.fetchall("SELECT channel_key, channel_id FROM channel_map WHERE guild_id = ?", (guild_id,)):
            if r["channel_key"] not in RETIRED_CHANNEL_KEYS:     # dropped on the next save
                s.channels[r["channel_key"]] = r["channel_id"]
        for r in await self.db.fetchall("SELECT kind, discord_id FROM admins WHERE guild_id = ?", (guild_id,)):
            (s.admin_role_ids if r["kind"] == "role" else s.admin_user_ids).add(r["discord_id"])
        return s

    async def save(self, s: GuildSettings, now: datetime) -> None:
        """Insert or fully replace a guild's settings, channel map and admin list."""
        unknown = set(s.channels) - set(ALL_CHANNEL_KEYS)
        if unknown:
            raise ValueError(f"Unknown channel keys: {sorted(unknown)}")
        values = [getattr(s, c) for c in SETTING_COLUMNS]
        values = [int(v) if isinstance(v, bool) else v for v in values]
        cols = ", ".join(SETTING_COLUMNS)
        marks = ", ".join("?" for _ in SETTING_COLUMNS)
        updates = ", ".join(f"{c} = excluded.{c}" for c in SETTING_COLUMNS)
        async with self.db.transaction():
            await self.db.execute(
                f"INSERT INTO guild_config (guild_id, {cols}, updated_at) VALUES (?, {marks}, ?) "
                f"ON CONFLICT(guild_id) DO UPDATE SET {updates}, updated_at = excluded.updated_at",
                (s.guild_id, *values, ts(now)),
            )
            await self.db.execute("DELETE FROM channel_map WHERE guild_id = ?", (s.guild_id,))
            for key, cid in s.channels.items():
                if cid:
                    await self.db.execute(
                        "INSERT INTO channel_map (guild_id, channel_key, channel_id) VALUES (?, ?, ?)",
                        (s.guild_id, key, cid),
                    )
            await self.db.execute("DELETE FROM admins WHERE guild_id = ?", (s.guild_id,))
            for rid in s.admin_role_ids:
                if rid:
                    await self.db.execute("INSERT INTO admins VALUES (?, 'role', ?)", (s.guild_id, rid))
            for uid in s.admin_user_ids:
                if uid:
                    await self.db.execute("INSERT INTO admins VALUES (?, 'user', ?)", (s.guild_id, uid))

    async def ensure_seeded(self, s: GuildSettings, now: datetime) -> bool:
        """Seed from config.toml only the first time; afterwards the database (and /admin configure) wins."""
        if await self.get(s.guild_id) is not None:
            return False
        await self.save(s, now)
        return True
