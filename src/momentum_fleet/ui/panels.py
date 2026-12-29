"""Shared panels: the weekly-setup announcement in new-week-goals (one post per week, persistent button)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId
from ..texts.approved import PRINCIPLE
from . import components as c
from .publisher import NO_MENTIONS, NoChannelError

if TYPE_CHECKING:
    from ..bot import MomentumBot


def setup_panel_embed(week: WeekId, theme, joined: list[tuple[int, int | None]] | None = None) -> discord.Embed:
    from .join_roll import lines as whos_in
    text = "\n".join([
        f"{theme.square} **{theme.name.upper()} WEEK**",
        f"*{theme.quote}*",
        theme.line,
        "",
        "**SET YOUR WEEKLY GOALS**",
        "Registration is open from **Sunday 12:00 AM until Monday 11:59 AM, your local time**.",
        "Tap the button to set up privately. Joining is your choice each week.",
        f"*{PRINCIPLE}*",              # from the main-board theme post, gone since 2026-12-20 (same text twice)
        "",
        *whos_in(week, joined or []),
    ])
    return discord.Embed(title=f"⚓ MOMENTUM CREW · {week.short}", description=text, color=theme.accent_int)


def setup_panel_view() -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, "Set Up My Week", c.cid("su", "open"), style=discord.ButtonStyle.success, emoji="⚓")
    return v


async def post_setup_panel(bot: MomentumBot, week: WeekId, ping: bool = False) -> int:
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    cid = s.channel("new_week_goals") if s else 0
    if not cid:
        raise NoChannelError("new_week_goals channel is not configured (/admin configure).")
    from .join_roll import BOARD_REF, one_channel, refresh_board
    if await one_channel(bot):              # #this-week: the Who's In list is the sign-up post (owner 2026-12-28)
        await refresh_board(bot, week, ping)
        ref = await bot.repos.messages.get(s.guild_id, BOARD_REF, str(week))
        if ref is None:
            raise NoChannelError(f"The Who's In list for {week} could not be posted.")
        return ref[1]
    channel = bot.get_channel(cid) or await bot.fetch_channel(cid)
    theme = await bot.setup_svc.theme_for(s.guild_id, week, bot.clock.now(), freeze=True)
    from .join_roll import joined
    msg = await channel.send(embed=setup_panel_embed(week, theme, await joined(bot, week)),  # type: ignore[union-attr]
                             view=setup_panel_view(),
                             allowed_mentions=NO_MENTIONS)
    await bot.repos.messages.put(s.guild_id, "setup_panel", str(week), msg.channel.id, msg.id, bot.clock.now())
    await refresh_board(bot, week)          # Sunday: the Who's In list appears in weekly-leaderboard too
    return msg.id
