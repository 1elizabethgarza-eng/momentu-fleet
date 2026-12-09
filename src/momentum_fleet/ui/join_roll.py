"""Who's in, on the weekly setup card itself (owner request 2026-12-06).

Wherever members see the "Set Up My Week" card, they also see who already joined that week, by name. The card is
edited each time someone joins (no extra posts, no thread). Mentions inside an embed never ping anyone.
Each name is followed by a link to that member's goals channel, so one tap opens their goals card.
"Just for me" weeks are not listed.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId
from ..domain.enrollment import EnrollmentStatus
from ..render.layout import mention
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

MAX_NAMES = 60                      # an embed holds 4096 characters; card text ~400, each name + link ~55
_lock = asyncio.Lock()              # two people joining at once: edit the card one after the other


Joined = list[tuple[int, int | None]]   # (user ID, goals channel ID or None), in the order they joined


def _entry(user_id: int, channel_id: int | None) -> str:
    return f"{mention(user_id)} 👉 <#{channel_id}>" if channel_id else mention(user_id)


def lines(week: WeekId, people: Joined) -> list[str]:
    n = len(people)
    if n == 0:
        return [f"🔥 **WHO'S IN · {week.short}:** nobody yet. Be the first! ⚓"]
    names = " · ".join(_entry(u, ch) for u, ch in people[:MAX_NAMES])
    more = f" · ➕ {n - MAX_NAMES} more" if n > MAX_NAMES else ""
    return [f"🔥 **WHO'S IN · {week.short}: {n}** 💪", f"⚓ {names}{more}"]


async def joined(bot: MomentumBot, week: WeekId) -> Joined:
    gid = bot.cfg.guild.guild_id
    es = await bot.repos.enrollments.for_week(gid, week, (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST))
    out: Joined = []
    for e in sorted(es, key=lambda e: e.confirmed_at):
        member = await bot.repos.members.get(gid, e.user_id)
        out.append((e.user_id, member.personal_channel_id if member else None))
    return out


BOARD_REF = "whos_in_board"


def board_text(week: WeekId, people: Joined) -> str:
    """The Who's In list in weekly-leaderboard (owner request 2026-12-07): who joined this week's challenge, so
    members can see who their buddy may be. Plain text, edited in place as people join."""
    return "\n".join([f"🤝 **WHO'S IN THIS WEEK · {week.short}**",
                      "Everyone who joined this week's challenge. Your accountability buddy comes from this list.",
                      "", *lines(week, people)])


async def refresh_board(bot: MomentumBot, week: WeekId) -> None:
    """Post the week's Who's In list in weekly-leaderboard (silently) or edit it. Never raises."""
    gid = bot.cfg.guild.guild_id
    try:
        async with _lock:
            text = board_text(week, await joined(bot, week))
            ref = await bot.repos.messages.get(gid, BOARD_REF, str(week))
            if ref is not None:
                try:
                    channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
                    await channel.get_partial_message(ref[1]).edit(content=text, allowed_mentions=NO_MENTIONS)
                    return                   # an edit never notifies anyone
                except (discord.NotFound, KeyError):
                    pass                     # someone deleted it: post a new one
            s = await bot.repos.guilds.get(gid)
            cid = s.channel("weekly_leaderboard") if s else 0
            if not cid:
                return
            channel = bot.get_channel(cid) or await bot.fetch_channel(cid)
            msg = await channel.send(text, allowed_mentions=NO_MENTIONS, silent=True)
            await bot.repos.messages.put(gid, BOARD_REF, str(week), channel.id, msg.id, bot.clock.now())
    except (discord.HTTPException, KeyError, AttributeError):
        log.warning("Who's-in list for %s in weekly-leaderboard not updated", week, exc_info=True)


async def refresh(bot: MomentumBot, week: WeekId) -> None:
    """Re-draw the week's setup card and the weekly-leaderboard list. Never raises: a failure here must not spoil
    a sign-up."""
    await _refresh_card(bot, week)
    await refresh_board(bot, week)


async def _refresh_card(bot: MomentumBot, week: WeekId) -> None:
    from .panels import setup_panel_embed, setup_panel_view
    gid = bot.cfg.guild.guild_id
    try:
        async with _lock:
            ref = await bot.repos.messages.get(gid, "setup_panel", str(week))
            if ref is None:
                return                       # the card isn't posted yet: it shows the list when it is
            theme = await bot.setup_svc.theme_for(gid, week, bot.clock.now(), freeze=True)
            embed = setup_panel_embed(week, theme, await joined(bot, week))
            channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
            await channel.get_partial_message(ref[1]).edit(embed=embed, view=setup_panel_view(),
                                                           allowed_mentions=NO_MENTIONS)
    except (discord.HTTPException, KeyError, AttributeError):
        log.warning("Who's-in list on the %s setup card not updated", week, exc_info=True)
