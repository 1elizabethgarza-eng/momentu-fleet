"""Quiet goals channels move to an "Inactive goals" category (owner request 2026-12-06).

Once a day: a member whose goals channel is in My Goals and who hasn't joined a week or checked in for 30 days
(counting from when they arrived) gets their channel moved to the Inactive category, so active members stay
together in My Goals, in the same order. Nothing is deleted. When they join a week again, the channel moves back.
Members with a pause are left alone. Off until an inactive_category is configured with /admin configure.
The channel keeps its own permissions when it moves, so the member still sees it.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import discord

from ..db.repos.common import parse_ts

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

INACTIVE_DAYS = 30


async def last_active(bot: MomentumBot, guild_id: int, user_id: int) -> datetime | None:
    """Latest of: arriving, joining a week, checking in."""
    row = await bot.repos.db.fetchone(
        "SELECT MAX(t) AS last FROM ("
        " SELECT created_at AS t FROM members WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT confirmed_at FROM enrollment WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT r.first_valid_submitted_at FROM daily_report r JOIN enrollment e ON e.id = r.enrollment_id"
        "  WHERE e.guild_id = ? AND e.user_id = ?)",
        (guild_id, user_id, guild_id, user_id, guild_id, user_id))
    return parse_ts(row["last"]) if row and row["last"] else None


async def _paused(bot: MomentumBot, guild_id: int, user_id: int) -> bool:
    row = await bot.repos.db.fetchone("SELECT 1 FROM pause WHERE guild_id = ? AND user_id = ? AND status = 'scheduled'",
                                      (guild_id, user_id))
    return row is not None


async def _categories(bot: MomentumBot):
    gid = bot.cfg.guild.guild_id
    s = await bot.repos.guilds.get(gid)
    guild = bot.get_guild(gid)
    if not s or guild is None or not s.channel("inactive_category") or not s.channel("my_goals_category"):
        return None
    goals, inactive = guild.get_channel(s.channel("my_goals_category")), guild.get_channel(s.channel("inactive_category"))
    if goals is None or inactive is None:
        return None
    return guild, goals, inactive


async def _move(bot: MomentumBot, channel, category, user_id: int, action: str) -> bool:
    try:
        await channel.edit(category=category, reason=f"Momentum Fleet: {action}")
    except discord.HTTPException as exc:
        log.warning("Could not move #%s (%s): %s", getattr(channel, "name", channel.id), action, exc)
        return False
    await bot.repos.audit.record(guild_id=bot.cfg.guild.guild_id, actor_id=0, action=action,
                                 target=str(user_id), now=bot.clock.now())
    return True


async def sweep(bot: MomentumBot) -> int:
    """Move quiet goals channels to the Inactive category. Returns how many moved. Never raises."""
    try:
        cats = await _categories(bot)
        if cats is None:
            return 0
        guild, goals, inactive = cats
        gid, now, moved = bot.cfg.guild.guild_id, bot.clock.now(), 0
        for m in await bot.repos.members.list_bound(gid):
            channel = guild.get_channel(m.personal_channel_id)
            if channel is None or getattr(channel, "category_id", None) != goals.id:
                continue
            last = await last_active(bot, gid, m.user_id)
            if last is None or now - last < timedelta(days=INACTIVE_DAYS) or await _paused(bot, gid, m.user_id):
                continue
            moved += await _move(bot, channel, inactive, m.user_id, "inactive.moved")
        if moved:
            log.info("Moved %d quiet goals channel(s) to the Inactive category", moved)
        return moved
    except Exception:  # noqa: BLE001  (housekeeping must never stop the daily loop)
        log.exception("Inactive-channel sweep failed")
        return 0


async def restore(bot: MomentumBot, user_id: int) -> bool:
    """The member joined a week: bring their channel back to My Goals if it was moved. Never raises."""
    try:
        cats = await _categories(bot)
        member = await bot.repos.members.get(bot.cfg.guild.guild_id, user_id)
        if cats is None or member is None or not member.personal_channel_id:
            return False
        guild, goals, inactive = cats
        channel = guild.get_channel(member.personal_channel_id)
        if channel is None or getattr(channel, "category_id", None) != inactive.id:
            return False
        return await _move(bot, channel, goals, user_id, "inactive.restored")
    except Exception:  # noqa: BLE001
        log.exception("Restoring a goals channel failed")
        return False
