"""👀 Watching from the Dock (owner request 2026-12-12).

One message in its own channel (key ``watchers``), edited when it changes: people in the server who haven't joined
the crew yet (no goals channel) or went quiet for over a month (channel hidden, ui/inactive.py), by name, never pinged.
Bots are left out.

Off until both are done: the Server Members intent is switched on in the Discord Developer Portal and
``server_members = true`` is in [features], and a ``watchers`` channel is set with /admin configure.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from ..render.layout import CONTENT_MAX, split_text
from . import notify
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

KIND = "watchers"
TITLE = "👀 **Watching from the Dock** · {n}"
SUBTITLE = "-# In the server, not in the crew right now. Tap **Get Started** in {start} to come aboard. ⚓"
NOBODY = "Everyone in the server is in the crew. 🎉"


def render(names: list[str], limit: int = CONTENT_MAX, start: int = 0) -> str:
    lines = [TITLE.format(n=len(names)), SUBTITLE.format(start=f"<#{start}>" if start else "start-here")]
    lines += [" · ".join(names)] if names else [NOBODY]
    return split_text(lines, limit)[0]       # one message; a very long list is cut at the end


async def watcher_names(bot: MomentumBot, guild: discord.Guild) -> list[str]:
    crew = {m.user_id for m in await bot.repos.members.list_bound(guild.id)
            if not await bot.repos.messages.hidden_channel(guild.id, m.user_id, m.personal_channel_id)}
    people = [m for m in guild.members if not m.bot and m.id not in crew]
    return sorted((discord.utils.escape_markdown(m.display_name) for m in people), key=str.lower)


async def refresh(bot: MomentumBot) -> bool:
    """Post or edit the list if it changed. Never raises."""
    try:
        if not bot.cfg.server_members:
            return False
        s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
        guild = bot.get_guild(bot.cfg.guild.guild_id)
        if s is None or guild is None or not s.channel(KIND):
            return False
        text = render(await watcher_names(bot, guild), start=s.channel("read_rules"))
        h = notify.content_hash([text])
        seen = await bot.repos.renders.get(s.guild_id, KIND, "main")
        ref = await bot.repos.messages.get(s.guild_id, KIND, "main")
        if seen is not None and seen[0] == h and ref:
            return False
        channel = await notify.channel_for(bot, KIND)
        msg = None
        if ref and ref[0] == channel.id:
            try:
                msg = channel.get_partial_message(ref[1])
                await msg.edit(content=text, allowed_mentions=NO_MENTIONS)
            except (discord.NotFound, KeyError):
                msg = None
        if msg is None:
            msg = await channel.send(text, silent=True, allowed_mentions=NO_MENTIONS)
            await bot.repos.messages.put(s.guild_id, KIND, "main", msg.channel.id, msg.id, bot.clock.now())
        await bot.repos.renders.put(s.guild_id, KIND, "main", h, bot.clock.now())
        return True
    except Exception:  # noqa: BLE001  (housekeeping must never stop the loop)
        log.exception("Watching from the Dock refresh failed")
        return False
