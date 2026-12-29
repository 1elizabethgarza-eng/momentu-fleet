"""Quiet goals channels move to an "Inactive goals" category (owner request 2026-12-06).

Every hour: a member whose goals channel is in My Goals and who hasn't joined a week, checked in, saved a check-in,
used quick goals or written in their channel for 13 days (counting from when they arrived) gets a private note, and at
least 24 hours later (14 days quiet) the channel moves to the Inactive category, so active members stay together.
On day 30 a last note; a week later the channel is hidden from the crew (the member and the owner still see it) and
their name goes on the Watching from the Dock list. Nothing is ever deleted and nobody is kicked (owner 2026-12-29).
When they set goals again (a week or "just for me"), it all comes back. Someone who left the server gets no notes: on
day 14 the channel is hidden. Members with a pause are left alone.
Off until an inactive_category is configured with /admin configure.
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
from zoneinfo import ZoneInfo

import discord

from ..db.repos.common import parse_ts
from ..db.repos.ops import HIDDEN
from ..domain.calendar import WeekId, get_zone, local_date
from ..texts import quiet as txt

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

INACTIVE_DAYS = 14     # owner 2026-12-12: two weeks (was 30), so people learn to use the pause button
NOTE_DAY, NOTE_LEAD = 13, timedelta(hours=24)          # told first, with a full day to answer (owner 2026-12-29)
LAST_NOTE_DAY, HIDE_LEAD = 30, timedelta(days=7)
NOTE_FROM, NOTE_UNTIL = 10, 20                         # notes ring, so only in the member's daytime


async def last_active(bot: MomentumBot, guild_id: int, user_id: int) -> datetime | None:
    """Latest of: arriving, joining a week, checking in (also saved but not published), quick goals, a pause ending
    (owner 2026-12-12: back from a pause, they get the full two weeks again instead of moving to Inactive
    the same day)."""
    row = await bot.repos.db.fetchone(
        "SELECT MAX(t) AS last FROM ("
        " SELECT created_at AS t FROM members WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT confirmed_at FROM enrollment WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT r.first_valid_submitted_at FROM daily_report r JOIN enrollment e ON e.id = r.enrollment_id"
        "  WHERE e.guild_id = ? AND e.user_id = ?"
        " UNION ALL SELECT updated_at FROM drafts WHERE guild_id = ? AND user_id = ? AND kind = 'checkin'"
        " UNION ALL SELECT created_at FROM quick_card WHERE guild_id = ? AND user_id = ?"
        " UNION ALL SELECT updated_at FROM pause WHERE guild_id = ? AND user_id = ? AND status IN ('ended', 'cancelled'))",
        (guild_id, user_id) * 6)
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


async def _wrote_since(channel, user_id: int, since: datetime) -> datetime | None:
    """When the member last wrote in their own channel, looking back to ``since``."""
    if not hasattr(channel, "history"):
        return None
    async for m in channel.history(limit=200, after=since, oldest_first=False):
        if m.author.id == user_id:
            return m.created_at
    return None


def _left(bot: MomentumBot, guild, user_id: int) -> bool:
    """They left the server. Only when the bot really has the whole member list."""
    return bool(bot.cfg.server_members and getattr(guild, "chunked", False) and guild.get_member(user_id) is None)


def note_prefix(guild_id: int, user_id: int) -> str:
    return f"quiet:{guild_id}:{user_id}:"


async def _note(bot: MomentumBot, user_id: int, last: datetime, day: int, content: str, buttons: list,
                tz: ZoneInfo) -> datetime | None:
    """Send this quiet spell's note once, in the daytime and never on a Sunday (they get the sign-up reminder then).
    Returns when it was delivered, so nothing happens to the channel before they had time to read it."""
    now, gid = bot.clock.now(), bot.cfg.guild.guild_id
    key = f"{note_prefix(gid, user_id)}{int(last.timestamp())}:{day}"      # active again = a new spell, new notes
    row = await bot.repos.db.fetchone("SELECT status, updated_at FROM outbox WHERE dedupe_key = ?", (key,))
    if row is not None:
        return None if row["status"] == "pending" else parse_ts(row["updated_at"])
    here = now.astimezone(tz)
    if here.weekday() != 6 and NOTE_FROM <= here.hour < NOTE_UNTIL:
        await bot.repos.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=gid, due=now, now=now,
                                       payload={"user_id": user_id, "content": content, "buttons": buttons,
                                                "loud": True})
    return None


async def _set_view(channel, target, value: bool | None) -> None:
    """Change only who sees the channel; an override that's left empty is removed."""
    o = channel.overwrites_for(target)
    o.view_channel = value
    await channel.set_permissions(target, overwrite=None if o.is_empty() else o, reason="Momentum Crew: quiet channel")


async def _hide(bot: MomentumBot, guild, channel, user_id: int) -> bool:
    """Off the crew's list. The member, the bot and the server owner still see it; nothing is deleted."""
    gid, now = bot.cfg.guild.guild_id, bot.clock.now()
    member = guild.get_member(user_id)
    try:
        for who in (guild.me, member):                    # first, so nobody is locked out halfway
            if who is not None:
                await _set_view(channel, who, True)
        await _set_view(channel, guild.default_role, False)
    except discord.HTTPException as exc:
        log.warning("Could not hide #%s: %s", channel.name, exc)
        return False
    await bot.repos.messages.put(gid, HIDDEN, str(user_id), channel.id, 0, now)
    await bot.repos.audit.record(guild_id=gid, actor_id=0, action="inactive.hidden", target=str(user_id), now=now)
    return True


async def _unhide(bot: MomentumBot, guild, channel, user_id: int) -> None:
    gid = bot.cfg.guild.guild_id
    if not await bot.repos.messages.hidden_channel(gid, user_id, channel.id):
        return
    await _set_view(channel, guild.default_role, None)
    for who in (guild.get_member(user_id), guild.me):
        if who is not None:
            await _set_view(channel, who, None)
    await bot.repos.messages.forget(gid, HIDDEN, str(user_id))


async def sweep(bot: MomentumBot) -> int:
    """Quiet members, step by step (owner 2026-12-29): a note on day 13, Inactive a day later, a last note on day 30,
    and a week after that the channel leaves the crew's list. Returns how many channels moved. Never raises."""
    try:
        cats = await _categories(bot)
        if cats is None:
            return 0
        guild, goals, inactive = cats
        gid, moved = bot.cfg.guild.guild_id, 0
        s = await bot.repos.guilds.get(gid)
        for m in await bot.repos.members.list_bound(gid):
            channel = guild.get_channel(m.personal_channel_id)
            if channel is None or getattr(channel, "category_id", None) not in (goals.id, inactive.id):
                continue
            try:
                moved += await _quiet_member(bot, guild, goals, inactive, channel, m.user_id, s.announcement_timezone)
            except discord.HTTPException as exc:           # one member's channel must not stop the others
                log.warning("Quiet check of #%s: %s", getattr(channel, "name", channel.id), exc)
        if moved:
            log.info("Moved %d quiet goals channel(s) to the Inactive category", moved)
        return moved
    except Exception:  # noqa: BLE001  (housekeeping must never stop the loop)
        log.exception("Inactive-channel sweep failed")
        return 0


async def _quiet_member(bot: MomentumBot, guild, goals, inactive, channel, user_id: int, fallback_tz: str) -> bool:
    gid, now = bot.cfg.guild.guild_id, bot.clock.now()
    prefs = await bot.repos.members.prefs_for(gid, user_id, WeekId(9999, 1))
    tz = get_zone(prefs.timezone if prefs else fallback_tz)

    def days(since: datetime) -> int:
        return (local_date(now, tz) - local_date(since, tz)).days

    last = await last_active(bot, gid, user_id)
    if last is None or days(last) < NOTE_DAY or await _paused(bot, gid, user_id):
        return False
    if await bot.repos.messages.hidden_channel(gid, user_id, channel.id):
        return False
    if (wrote := await _wrote_since(channel, user_id, last)) is not None:
        last = wrote
    gone, moved = _left(bot, guild, user_id), False
    if channel.category_id == goals.id:
        if not gone:
            if days(last) < NOTE_DAY:
                return False
            new = await bot.repos.db.fetchone("SELECT 1 FROM enrollment WHERE guild_id = ? AND user_id = ? "
                                              "AND confirmed_at IS NOT NULL", (gid, user_id)) is None
            told = await _note(bot, user_id, last, NOTE_DAY, txt.FIRST_GOALS if new else txt.MISS_YOU,
                               [[txt.SET_GOALS, "mf:su:open"], [txt.PAUSE, "mf:pz:open"]], tz)
            if told is None or now - told < NOTE_LEAD:
                return False
        if now - last < timedelta(days=INACTIVE_DAYS):
            return False
        moved = await _move(bot, channel, inactive, user_id, "inactive.moved")             # gives up its spot
    if gone:
        await _hide(bot, guild, channel, user_id)
    elif channel.category_id == inactive.id and not moved and days(last) >= LAST_NOTE_DAY:
        told = await _note(bot, user_id, last, LAST_NOTE_DAY, txt.LAST_NOTE, [[txt.SET_GOALS, "mf:su:open"]], tz)
        if told is not None and now - told >= HIDE_LEAD:
            await _hide(bot, guild, channel, user_id)
    return moved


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
        from .notify import delete_sent_prefix
        await delete_sent_prefix(bot, user_id, note_prefix(guild.id, user_id))       # the note did its job
        if channel is None:
            return False
        try:
            await _unhide(bot, guild, channel, user_id)
        except discord.HTTPException as exc:
            log.warning("Could not show #%s again: %s", channel.name, exc)
        if getattr(channel, "category_id", None) != inactive.id:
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
