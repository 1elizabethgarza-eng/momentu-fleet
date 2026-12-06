"""Audited admin operations (configuration and member channel binding)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from ..db.repos import Repos
from ..db.repos.guilds import ALL_CHANNEL_KEYS, GuildSettings
from ..domain.calendar import is_valid_timezone


def on_off(raw: str) -> bool:
    """Parse on/off style switches (true/false, on/off, yes/no, 1/0)."""
    v = raw.strip().casefold()
    if v in ("true", "on", "yes", "1"):
        return True
    if v in ("false", "off", "no", "0"):
        return False
    raise ValueError(raw)


on_off.__name__ = "on/off"

EDITABLE_SETTINGS = {
    "announcement_time": str,
    "announcement_timezone": str,
    "board_timezone": str,
    "leaderboard_delay_min": int,
    "max_goals": int,
    "late_correction_weeks": int,
    "alert_channel_id": int,
    "reflection_prompts": on_off,
    "buddies_enabled": on_off,  # accountability buddy pairing (Monday 1 PM) and buddy messages
}


class NotConfiguredError(RuntimeError):
    pass


def _snapshot(s: GuildSettings) -> dict:
    d = asdict(s)
    d["admin_role_ids"] = sorted(d["admin_role_ids"])
    d["admin_user_ids"] = sorted(d["admin_user_ids"])
    return d


class AdminService:
    def __init__(self, repos: Repos) -> None:
        self.r = repos

    async def settings(self, guild_id: int) -> GuildSettings:
        s = await self.r.guilds.get(guild_id)
        if s is None:
            raise NotConfiguredError("This server is not configured. Check guild.id in config.toml and restart the bot.")
        return s

    async def set_channel(self, guild_id: int, actor_id: int, key: str, channel_id: int, now: datetime,
                          reason: str = "") -> GuildSettings:
        if key not in ALL_CHANNEL_KEYS:
            raise ValueError(f"Unknown channel role {key!r}.")
        s = await self.settings(guild_id)
        before = _snapshot(s)
        s.channels[key] = channel_id
        await self.r.guilds.save(s, now)
        await self.r.audit.record(guild_id=guild_id, actor_id=actor_id, action="configure.channel", target=key,
                                  reason=reason, before=before["channels"], after=s.channels, now=now)
        return s

    async def set_setting(self, guild_id: int, actor_id: int, name: str, raw: str, now: datetime,
                          reason: str = "") -> GuildSettings:
        if name not in EDITABLE_SETTINGS:
            raise ValueError(f"{name!r} can't be changed here.")
        try:
            value = EDITABLE_SETTINGS[name](raw.strip())
        except ValueError as exc:
            raise ValueError(f"{name} needs a {EDITABLE_SETTINGS[name].__name__} value.") from exc
        if name.endswith("timezone") and not is_valid_timezone(value):
            raise ValueError(f"{value!r} is not a valid IANA time zone such as America/Chicago.")
        if name == "max_goals" and not 25 <= value <= 50:
            raise ValueError("max_goals must be between 25 and 50.")
        if name == "announcement_time":
            from ..config import _hhmm  # same validation as config.toml
            value = _hhmm(value, name)
        if name in ("leaderboard_delay_min", "late_correction_weeks", "alert_channel_id") and value < 0:
            raise ValueError(f"{name} can't be negative.")
        s = await self.settings(guild_id)
        before = getattr(s, name)
        setattr(s, name, value)
        await self.r.guilds.save(s, now)
        await self.r.audit.record(guild_id=guild_id, actor_id=actor_id, action="configure.setting", target=name,
                                  reason=reason, before=before, after=value, now=now)
        return s

    async def bind_member(self, guild_id: int, actor_id: int, user_id: int, channel_id: int, now: datetime,
                          reason: str = "") -> int | None:
        """Map a personal channel. Returns the user ID that previously owned the channel, if any."""
        before = await self.r.members.get(guild_id, user_id)
        previous = await self.r.members.bind_channel(guild_id, user_id, channel_id, now)
        await self.r.audit.record(
            guild_id=guild_id, actor_id=actor_id, action="bind-member", target=str(user_id), reason=reason,
            before={"channel": before.personal_channel_id if before else None},
            after={"channel": channel_id, "unbound_from": previous.user_id if previous else None}, now=now,
        )
        return previous.user_id if previous else None
