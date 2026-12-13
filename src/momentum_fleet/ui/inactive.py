"""Quiet goals channels move to an "Inactive goals" category (owner request 2026-12-06).

Once a day: a member whose goals channel is in My Goals and who hasn't joined a week or checked in for 14 days
(counting from when they arrived) gets their channel moved to the Inactive category, so active members stay
together in My Goals, in the same order. Nothing is deleted. When they join a week again, the channel moves back.
Members with a pause are left alone. Off until an inactive_category is configured with /admin configure.
The channel keeps its own permissions when it moves, so the member still sees it.

On Pause (owner request 2026-12-07): while a member's pause or vacation covers today (their local date), their
goals channel sits in the "On Pause / Vacation" category; when it ends (or they resume early) it goes back to My
Goals. Checked every few minutes. Off until a pause_category is configured with /admin configure.

Before any move out of My Goals the bot notes where the channel sat, and puts it back in that same spot, so members
find each other where they were.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import discord

from ..db.repos.common import parse_ts
from ..domain.calendar import WeekId, get_zone, local_date

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

INACTIVE_DAYS = 14     # owner 2026-12-12: two weeks (was 30), so people learn to use the pause button


async def last_active(bot: MomentumBot, guild_id: int, user_id: int) -> datetime | None:
    """Latest of: arriving, joining a week, checking in, a pause ending (owner 2026-12-12: back from a pause, they get
    the full two weeks again instead of moving to Inactive the same day)."""
    row = await bot.repos.db.fetchone(
        "SELECT MAX(t) AS last FROM ("
        " SELECT created_at AS t FROM members WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT confirmed_at FROM enrollment WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT r.first_valid_submitted_at FROM daily_report r JOIN enrollment e ON e.id = r.enrollment_id"
        "  WHERE e.guild_id = ? AND e.user_id = ?"
        " UNION ALL SELECT updated_at FROM pause WHERE guild_id = ? AND user_id = ? AND status IN ('ended', 'cancelled'))",
        (guild_id, user_id, guild_id, user_id, guild_id, user_id, guild_id, user_id))
    return parse_ts(row["last"]) if row and row["last"] else None


async def _paused(bot: MomentumBot, guild_id: int, user_id: int) -> bool:
    row = await bot.repos.db.fetchone("SELECT 1 FROM pause WHERE guild_id = ? AND user_id = ? AND status = 'scheduled'",
                                      (guild_id, user_id))
    return row is not None


HOME = "goals_home"    # message_ref row per member: (category ID, position) the channel had before it moved


async def _categories(bot: MomentumBot, key: str = "inactive_category"):
    """(guild, My Goals, the other category) or None when either isn't configured or visible."""
    gid = bot.cfg.guild.guild_id
    s = await bot.repos.guilds.get(gid)
    guild = bot.get_guild(gid)
    if not s or guild is None or not s.channel(key) or not s.channel("my_goals_category"):
        return None
    goals, other = guild.get_channel(s.channel("my_goals_category")), guild.get_channel(s.channel(key))
    if goals is None or other is None:
        return None
    return guild, goals, other


async def _move(bot: MomentumBot, channel, category, user_id: int, action: str, position: int | None = None) -> bool:
    kw = {"category": category} if position is None else {"category": category, "position": position}
    try:
        await channel.edit(**kw, reason=f"Momentum Crew: {action}")
    except discord.HTTPException as exc:
        log.warning("Could not move #%s (%s): %s", getattr(channel, "name", channel.id), action, exc)
        return False
    await bot.repos.audit.record(guild_id=bot.cfg.guild.guild_id, actor_id=0, action=action,
                                 target=str(user_id), now=bot.clock.now())
    return True


async def _leave_home(bot: MomentumBot, channel, category, user_id: int, action: str) -> bool:
    """Note the channel's spot in My Goals, then move it out."""
    position = getattr(channel, "position", None)
    if position is not None:
        await bot.repos.messages.put(bot.cfg.guild.guild_id, HOME, str(user_id), channel.category_id, int(position),
                                     bot.clock.now())
    return await _move(bot, channel, category, user_id, action)


async def _go_home(bot: MomentumBot, channel, goals, user_id: int, action: str) -> bool:
    """Back to My Goals, in the spot it had before (if known)."""
    ref = await bot.repos.messages.get(bot.cfg.guild.guild_id, HOME, str(user_id))
    return await _move(bot, channel, goals, user_id, action, ref[1] if ref and ref[0] == goals.id else None)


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
            moved += await _move(bot, channel, inactive, m.user_id, "inactive.moved")   # gives up its spot
        if moved:
            log.info("Moved %d quiet goals channel(s) to the Inactive category", moved)
        return moved
    except Exception:  # noqa: BLE001  (housekeeping must never stop the daily loop)
        log.exception("Inactive-channel sweep failed")
        return 0


async def restore(bot: MomentumBot, user_id: int) -> bool:
    """The member joined a week: bring their channel back to My Goals if it was moved. Never raises.

    Owner 2026-12-13: quiet members lose their spot and come back at the bottom; only a pause keeps the spot."""
    try:
        cats = await _categories(bot)
        member = await bot.repos.members.get(bot.cfg.guild.guild_id, user_id)
        if cats is None or member is None or not member.personal_channel_id:
            return False
        guild, goals, inactive = cats
        channel = guild.get_channel(member.personal_channel_id)
        if channel is None or getattr(channel, "category_id", None) != inactive.id:
            return False
        return await _move(bot, channel, goals, user_id, "inactive.restored")      # at the bottom
    except Exception:  # noqa: BLE001
        log.exception("Restoring a goals channel failed")
        return False


async def _on_pause_today(bot: MomentumBot, guild_id: int, user_id: int, fallback_tz: str) -> bool:
    prefs = await bot.repos.members.prefs_for(guild_id, user_id, WeekId(9999, 1))
    today = local_date(bot.clock.now(), get_zone(prefs.timezone if prefs else fallback_tz))
    return await bot.repos.pauses.covering(guild_id, user_id, today) is not None


async def pause_sweep(bot: MomentumBot) -> int:
    """Members on a pause today: goals channel to On Pause. Pause over: back to its spot in My Goals. Never raises."""
    try:
        cats = await _categories(bot, "pause_category")
        if cats is None:
            return 0
        guild, goals, on_pause = cats
        gid, moved = bot.cfg.guild.guild_id, 0
        s = await bot.repos.guilds.get(gid)
        for m in await bot.repos.members.list_bound(gid):
            channel = guild.get_channel(m.personal_channel_id)
            where = getattr(channel, "category_id", None)
            if channel is None or where not in (goals.id, on_pause.id):
                continue
            paused = await _on_pause_today(bot, gid, m.user_id, s.announcement_timezone)
            if paused and where == goals.id:
                moved += await _leave_home(bot, channel, on_pause, m.user_id, "pause.moved")
            elif not paused and where == on_pause.id:
                moved += await _go_home(bot, channel, goals, m.user_id, "pause.restored")
        return moved
    except Exception:  # noqa: BLE001  (housekeeping must never stop the loop)
        log.exception("On-pause channel sweep failed")
        return 0
