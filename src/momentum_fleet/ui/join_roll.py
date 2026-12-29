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

from ..domain.buddies import group_sizes
from ..domain.calendar import WeekId
from ..domain.enrollment import EnrollmentStatus
from ..render.layout import mention
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

MAX_NAMES = 60                      # an embed holds 4096 characters; card text ~400, each name + link ~55
_lock = asyncio.Lock()              # two people joining at once: edit the card one after the other


# (user ID, goals channel ID or None[, personal emoji]), in the order they joined
Joined = list[tuple[int, int | None] | tuple[int, int | None, str]]


def _entry(user_id: int, channel_id: int | None, emoji: str = "⚓") -> str:
    """Owner 2026-12-14: each name with the member's own emoji (⚓ by default), then a link to their goals channel."""
    who = f"{emoji} {mention(user_id)}"
    return f"{who} <#{channel_id}>" if channel_id else who


def lines(week: WeekId, people: Joined) -> list[str]:
    n = len(people)
    if n == 0:
        return [f"🔥 **WHO'S IN · {week.short}:** nobody yet. Be the first! ⚓"]
    names = "  ·  ".join(_entry(*p) for p in people[:MAX_NAMES])
    more = f"  ·  ➕ {n - MAX_NAMES} more" if n > MAX_NAMES else ""
    return [f"🔥 **WHO'S IN · {week.short}: {n}**", f"{names}{more}"]


async def joined(bot: MomentumBot, week: WeekId) -> Joined:
    gid = bot.cfg.guild.guild_id
    es = await bot.repos.enrollments.for_week(gid, week, (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST))
    own = await bot.repos.members.personal_emojis(gid)
    out: Joined = []
    for e in sorted(es, key=lambda e: e.confirmed_at):
        member = await bot.repos.members.get(gid, e.user_id)
        out.append((e.user_id, member.personal_channel_id if member else None, own.get(e.user_id) or "⚓"))
    return out


BOARD_REF = "whos_in_board"
BOATS_REF = "boats_post"             # Monday's boats (ui/boats_post.py); once it's there the list is gone


def boats_line(n: int) -> str:
    """Owner 2026-12-14: show the boats forming as people join. Same sizes as Monday's boats (threes, twos for the
    leftovers); only an estimate, since Strict members share their own boats."""
    if n == 0:
        return ""
    if n == 1:
        return "⛵ **Potential boats this week: 0**\n1 more person and the first boat sets sail!"
    sizes = group_sizes(n)
    kinds = [f"{sizes.count(k)} boat{'' if sizes.count(k) == 1 else 's'} of {k} people" for k in (3, 2)
             if sizes.count(k)]
    return (f"⛵ **Potential boats this week: {len(sizes)}** ({' + '.join(kinds)})\n"
            "Boats are set Monday ~1 PM, so this can still change as people join.")


EVERYONE = discord.AllowedMentions(everyone=True, users=False, roles=False)


async def one_channel(bot: MomentumBot) -> bool:
    """True once new_week_goals points to the same channel as weekly_leaderboard (#this-week, owner 2026-12-28): then
    the Who's In list is the only sign-up post, with the week's theme and one button, and there is no setup card."""
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    return bool(s and s.channel("weekly_leaderboard") and s.channel("new_week_goals") == s.channel("weekly_leaderboard"))


# The Sunday ping also reaches people without a channel; this is their way in (owner 2026-12-29).
NEW_HERE = "👋 **New here?** Tap **Get Started** in <#{start}>"


def board_text(week: WeekId, people: Joined, theme=None, start: int = 0) -> str:
    """The Who's In list in weekly-leaderboard (owner request 2026-12-07): who joined this week's challenge, so
    members can see who their buddy may be. Plain text, edited in place as people join. With ``theme`` it also is the
    sign-up post."""
    if theme:                    # owner 2026-12-28: short, no names; Monday's picture shows who's on which boat
        n = len(people)
        crew = "Be the first to sign up! ⚓" if n == 0 else f"⚓ **{n} signed up so far**"
        return "\n".join([f"## 🤝 Sign-up is open! · Week {week.iso_week}",
                          f"{theme.square} **{theme.name}**: *{theme.quote}*",
                          "Join by **Monday 11:59 AM**, your local time.", crew,
                          *([NEW_HERE.format(start=start)] if start else [])])
    boats = boats_line(len(people))
    head = [f"🤝 **WHO'S IN THIS WEEK · {week.short}**",
            "Everyone who joined this week's challenge. Your boat-mates come from this list."]
    return "\n".join([*head, "", *lines(week, people), *([boats] if boats else [])])


async def refresh_board(bot: MomentumBot, week: WeekId, ping: bool = False) -> None:
    """Post the week's Who's In list in weekly-leaderboard (silently) or edit it. Never raises. On Monday the boats
    post takes its place (ui/boats_post.py). ``ping`` is the Sunday 8 AM announcement (owner 2026-12-29): it tags
    everyone, on a new post, because an edit never notifies anyone (an early sign-up may have posted the list)."""
    from .panels import setup_panel_view
    gid = bot.cfg.guild.guild_id
    try:
        async with _lock:
            if await bot.repos.messages.get(gid, BOATS_REF, str(week)) is not None:
                return
            kw, theme = {}, None
            if await one_channel(bot):
                theme = await bot.setup_svc.theme_for(gid, week, bot.clock.now(), freeze=True)
                kw = {"view": setup_panel_view()}
            s = await bot.repos.guilds.get(gid)
            text = board_text(week, await joined(bot, week), theme, s.channel("read_rules") if s else 0)
            ref = await bot.repos.messages.get(gid, BOARD_REF, str(week))
            if ref is not None and not ping:
                try:
                    channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
                    await channel.get_partial_message(ref[1]).edit(content=text, allowed_mentions=NO_MENTIONS, **kw)
                    return                   # an edit never notifies anyone
                except (discord.NotFound, KeyError):
                    pass                     # someone deleted it: post a new one
            cid = s.channel("weekly_leaderboard") if s else 0
            if not cid:
                return
            channel = bot.get_channel(cid) or await bot.fetch_channel(cid)
            if ping:
                msg = await channel.send(f"@everyone\n{text}", allowed_mentions=EVERYONE, silent=False, **kw)
            else:
                msg = await channel.send(text, allowed_mentions=NO_MENTIONS, silent=True, **kw)
            await bot.repos.messages.put(gid, BOARD_REF, str(week), channel.id, msg.id, bot.clock.now())
            if ref is not None and ping:     # the quiet list from an early sign-up: the new post takes its place
                old = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
                try:
                    await old.get_partial_message(ref[1]).delete()
                except discord.NotFound:
                    pass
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
