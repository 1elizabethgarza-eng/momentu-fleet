"""Who's in, on the weekly setup card itself (owner request 2026-12-06).

Wherever members see the "Set Up My Week" card, they also see who already joined that week, by name. The card is
edited each time someone joins (no extra posts, no thread). Mentions inside an embed never ping anyone.
"Just for me" weeks are not listed.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId
from ..domain.enrollment import EnrollmentStatus
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

MAX_NAMES = 80                      # an embed holds 4096 characters; the card text needs about 400
_lock = asyncio.Lock()              # two people joining at once: edit the card one after the other


def lines(week: WeekId, user_ids: list[int]) -> list[str]:
    n = len(user_ids)
    if n == 0:
        return [f"🔥 **WHO'S IN · {week.short}:** nobody yet. Be the first! ⚓"]
    names = " · ".join(f"<@{u}>" for u in user_ids[:MAX_NAMES])
    more = f" · ➕ {n - MAX_NAMES} more" if n > MAX_NAMES else ""
    return [f"🔥 **WHO'S IN · {week.short}: {n}** 💪", f"⚓ {names}{more}"]


async def joined(bot: MomentumBot, week: WeekId) -> list[int]:
    es = await bot.repos.enrollments.for_week(bot.cfg.guild.guild_id, week,
                                              (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST))
    return [e.user_id for e in sorted(es, key=lambda e: e.confirmed_at)]


async def refresh(bot: MomentumBot, week: WeekId) -> None:
    """Re-draw the week's setup card with the current list. Never raises: a failure here must not spoil a sign-up."""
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
