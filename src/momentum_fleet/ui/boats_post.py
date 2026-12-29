"""⛵ This week's boats, for the whole crew (owner 2026-12-28): one post in weekly-leaderboard as soon as Monday's boats
are made. It tags the people on a boat, without a sound since it is night for some of them (not those who turned
⚡ Crew pings off), and takes the place of the Who's In list.
When an admin changes a boat the post is edited, which never notifies anyone.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId
from ..render.layout import CONTENT_MAX, mention, truncate
from ..texts import buddies as txt
from . import components as c
from .join_roll import BOARD_REF, BOATS_REF, _lock
from .notify import channel_for

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)


async def _content(bot: MomentumBot, week: WeekId) -> tuple[str, discord.AllowedMentions]:
    gid, tagged, lines = bot.cfg.guild.guild_id, [], []
    for n, g in enumerate(await bot.repos.buddies.groups(gid, week), 1):
        who = []
        for u in g.members:
            if await bot.repos.members.pings_off(gid, u):
                who.append(mention(u))
            else:
                who.append(f"<@{u}>")
                tagged.append(discord.Object(id=u))
        lines.append(f"**Boat {n}**{' ⚔️' if g.strict else ''}  " + "  ·  ".join(who))
    text = "\n".join([txt.BOATS_READY.format(week=week.short), *lines, "", txt.BOATS_HINT])
    return truncate(text, CONTENT_MAX), discord.AllowedMentions(everyone=False, roles=False, users=tagged)


def _view() -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, txt.MISSED_SIGN_UP, c.cid("su", "open"), emoji="⚓")
    return v


async def post(bot: MomentumBot, week: WeekId) -> int:
    gid = bot.cfg.guild.guild_id
    channel = await channel_for(bot, "weekly_leaderboard")
    async with _lock:                        # not while someone's sign-up is editing the list
        text, who = await _content(bot, week)
        msg = await channel.send(text, allowed_mentions=who, view=_view(), silent=True)
        await bot.repos.messages.put(gid, BOATS_REF, str(week), channel.id, msg.id, bot.clock.now())
        old = await bot.repos.messages.get(gid, BOARD_REF, str(week))
        if old is not None:
            try:
                place = bot.get_channel(old[0]) or await bot.fetch_channel(old[0])
                await place.get_partial_message(old[1]).delete()
            except (discord.HTTPException, KeyError):
                log.warning("Who's-in list for %s not removed", week, exc_info=True)
            await bot.repos.messages.forget(gid, BOARD_REF, str(week))
    return msg.id


async def refresh(bot: MomentumBot, week: WeekId) -> None:
    """After an admin changed a boat. Never raises."""
    ref = await bot.repos.messages.get(bot.cfg.guild.guild_id, BOATS_REF, str(week))
    if ref is None:
        return
    try:
        text, who = await _content(bot, week)
        channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
        await channel.get_partial_message(ref[1]).edit(content=text, allowed_mentions=who)
    except (discord.HTTPException, KeyError):
        log.warning("Boats post for %s not updated", week, exc_info=True)
