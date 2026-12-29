"""⛵ This week's boats, for the whole crew (owner 2026-12-28): one picture in this-week as soon as Monday's boats are made,
with no text and no tags (everyone gets their own message in 💌 My reminders). It takes the place of the Who's In list.
From Saturday the same picture shows how everyone is doing, then the final result; the scheduler keeps it up to date.
"""

from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId
from ..render import weekly_images as wi
from ..render.layout import truncate
from ..texts import buddies as txt
from . import components as c
from .join_roll import BOARD_REF, BOATS_REF, _lock
from .notify import channel_for, content_hash
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Look:
    """What the picture shows. ``key`` changes when the picture has to be drawn again."""
    groups: tuple[tuple[tuple[int, ...], bool], ...]
    emojis: dict[int, str]
    stage: str
    marks: dict[int, str]

    @property
    def key(self) -> str:
        return content_hash([repr(self.groups), repr([(u, self.emojis.get(u), self.marks.get(u))
                                                      for g, _ in self.groups for u in g]), self.stage])


async def look(bot: MomentumBot, week: WeekId) -> Look:
    gid = bot.cfg.guild.guild_id
    groups = tuple((tuple(g.members), g.strict) for g in await bot.repos.buddies.groups(gid, week) if g.members)
    stage, marks = await bot.accountability.boat_marks(week, bot.clock.now())
    return Look(groups, await bot.repos.members.personal_emojis(gid), stage, marks)


async def _file(bot: MomentumBot, week: WeekId, v: Look) -> discord.File:
    names = await bot.worker.display_names([u for g, _ in v.groups for u in g])
    boats = [wi.NewBoat([wi.clean_name(names[u]) for u in g], [v.emojis.get(u) or "⚓" for u in g],
                        [v.marks.get(u, "") for u in g] if v.marks else (), strict) for g, strict in v.groups]
    alt = truncate(txt.BOATS_ALT.format(week_no=week.iso_week, boats="; ".join(", ".join(b.names) for b in boats)), 1000)
    png = await asyncio.to_thread(wi.boats_png, week, boats, v.stage)
    return discord.File(io.BytesIO(png), filename=f"boats-{week}.png", description=alt)


def _view() -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, txt.MISSED_SIGN_UP, c.cid("su", "open"), emoji="⚓")
    return v


async def post(bot: MomentumBot, week: WeekId) -> int:
    gid = bot.cfg.guild.guild_id
    channel = await channel_for(bot, "weekly_leaderboard")
    async with _lock:                        # not while someone's sign-up is editing the list
        view = await look(bot, week)
        msg = await channel.send(files=[await _file(bot, week, view)], allowed_mentions=NO_MENTIONS, view=_view(),
                                 silent=True)
        await bot.repos.messages.put(gid, BOATS_REF, str(week), channel.id, msg.id, bot.clock.now())
        await bot.repos.renders.put(gid, BOATS_REF, str(week), view.key, bot.clock.now())
        old = await bot.repos.messages.get(gid, BOARD_REF, str(week))
        if old is not None:
            try:
                place = bot.get_channel(old[0]) or await bot.fetch_channel(old[0])
                await place.get_partial_message(old[1]).delete()
            except (discord.HTTPException, KeyError):
                log.warning("Who's-in list for %s not removed", week, exc_info=True)
            await bot.repos.messages.forget(gid, BOARD_REF, str(week))
    return msg.id


async def redraw(bot: MomentumBot, week: WeekId, view: Look) -> None:
    """Put the new picture in the same post. An edit never notifies anyone."""
    ref = await bot.repos.messages.get(bot.cfg.guild.guild_id, BOATS_REF, str(week))
    if ref is None:
        return
    channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
    await channel.get_partial_message(ref[1]).edit(attachments=[await _file(bot, week, view)],
                                                   allowed_mentions=NO_MENTIONS)


async def refresh(bot: MomentumBot, week: WeekId) -> None:
    """After an admin changed a boat. Never raises."""
    try:
        view = await look(bot, week)
        if await bot.repos.messages.get(bot.cfg.guild.guild_id, BOATS_REF, str(week)) is not None:
            await redraw(bot, week, view)
            await bot.repos.renders.put(bot.cfg.guild.guild_id, BOATS_REF, str(week), view.key, bot.clock.now())
    except (discord.HTTPException, KeyError):
        log.warning("Boats post for %s not updated", week, exc_info=True)
