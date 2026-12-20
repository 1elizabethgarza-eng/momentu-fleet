"""Members' server names, so boards, cards and notices can show plain text instead of a mention.

The bot sends mentions muted (no pings), and then Discord often shows "@Unknown User" for a member the reader's
app hasn't loaded. A name in plain text always shows (owner 2026-12-09). Names are looked up through the API
(no privileged intent needed) and refreshed every few hours; a member we can't look up keeps the mention.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import discord

from ..render.layout import AVATARS, NAMES

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)
REFRESH = timedelta(hours=6)
_checked: dict[int, datetime] = {}


async def refresh_names(bot: MomentumBot, now: datetime) -> None:
    gid = bot.cfg.guild.guild_id
    guild = bot.get_guild(gid)
    if guild is None:
        return
    for m in await bot.repos.members.list_bound(gid):
        last = _checked.get(m.user_id)
        if last is not None and now - last < REFRESH:
            continue
        try:
            member = await guild.fetch_member(m.user_id)
        except discord.NotFound:
            NAMES.pop(m.user_id, None)      # left the server: keep the plain mention
            AVATARS.pop(m.user_id, None)
        except discord.HTTPException as exc:
            log.warning("Could not look up member %s: %s", m.user_id, exc)
            continue                        # try again next tick
        else:
            NAMES[m.user_id] = member.display_name
            from .crew_pings import give
            await give(bot, gid, member)                            # ⚡ Crew pings, unless they turned it off
            AVATARS[m.user_id] = (await bot.repos.members.picture(gid, m.user_id)      # 🖼️ their picture just for here
                                  or member.display_avatar.replace(size=128).url)
        _checked[m.user_id] = now
