"""Delivery helpers for the outbox worker: DMs, targeted channel posts, edit-in-place multi-part messages."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import TYPE_CHECKING

import discord

from . import components as c
from .publisher import NO_MENTIONS, NoChannelError

if TYPE_CHECKING:
    from ..bot import MomentumBot


class SkipDelivery(Exception):
    """The message is no longer needed (cancelled, already reported, already enrolled...)."""


def buttons_view(buttons: Sequence[Sequence[str]]) -> discord.ui.View | None:
    if not buttons:
        return None
    v = c.view(timeout=None)
    for label, target in buttons:
        if target.startswith("http"):
            c.link(v, label, target)
        else:
            c.button(v, label, target, style=discord.ButtonStyle.primary)
    return v


async def send_dm(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = ()) -> int:
    user = bot.get_user(user_id) or await bot.fetch_user(user_id)
    view = buttons_view(buttons)
    kwargs = {"allowed_mentions": NO_MENTIONS}
    if view is not None:
        kwargs["view"] = view
    msg = await user.send(content, **kwargs)
    return msg.id


async def send_buddy(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = ()) -> int:
    """Buddy messages go where the member chose: their personal channel (default) or DMs.

    If DMs are closed, the message is posted in their personal channel instead (and /admin pairs shows it).
    In the channel only the member is pinged; buttons check who presses them.
    """
    gid = bot.cfg.guild.guild_id
    profile = await bot.repos.buddies.profile(gid, user_id)
    if profile.delivery == "dm":
        try:
            mid = await send_dm(bot, user_id, content, buttons)
            if profile.dm_blocked:
                await bot.repos.buddies.update_profile(gid, user_id, bot.clock.now(), dm_blocked=False)
            return mid
        except discord.Forbidden:
            await bot.repos.buddies.update_profile(gid, user_id, bot.clock.now(), dm_blocked=True)
    return await to_goals_channel(bot, user_id, content, buttons)


async def send_private(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = (), *,
                       private_only: bool = False) -> int:
    """Reminders and notices: by DM, or the goals channel if the member chose it in /reminders.

    If DMs are closed the notice goes to the goals channel instead, so it's never lost. ``private_only`` notices
    (data deletion) are only ever sent by DM.
    """
    where = "dm" if private_only else await bot.repos.members.reminder_where(bot.cfg.guild.guild_id, user_id)
    if where == "dm":
        try:
            return await send_dm(bot, user_id, content, buttons)
        except discord.Forbidden:
            if private_only:
                raise
    return await to_goals_channel(bot, user_id, content, buttons)


async def to_goals_channel(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = ()) -> int:
    """Post in the member's own goals channel, pinging only them. Buttons check who presses them."""
    channel = await bot.publisher.personal_channel(bot.cfg.guild.guild_id, user_id)
    view = buttons_view(buttons)
    kwargs = {"allowed_mentions": discord.AllowedMentions(everyone=False, roles=False,
                                                          users=[discord.Object(id=user_id)])}
    if view is not None:
        kwargs["view"] = view
    text = content if f"<@{user_id}>" in content else f"<@{user_id}>\n{content}"
    msg = await channel.send(text, **kwargs)
    return msg.id


async def post_to_id(bot: MomentumBot, channel_id: int, content: str, buttons: Sequence[Sequence[str]] = ()) -> int:
    channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    view = buttons_view(buttons)
    kwargs = {"allowed_mentions": NO_MENTIONS}
    if view is not None:
        kwargs["view"] = view
    msg = await channel.send(content, **kwargs)
    return msg.id


async def channel_for(bot: MomentumBot, key: str):
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    cid = s.channel(key) if s else 0
    if not cid:
        raise NoChannelError(f"{key} channel is not configured (/admin configure).")
    return bot.get_channel(cid) or await bot.fetch_channel(cid)


async def post(bot: MomentumBot, key: str, content: str, mention_user_id: int | None = None,
               buttons: Sequence[Sequence[str]] = ()) -> int:
    """Targeted mention only: the named member may be pinged, nobody else. Buttons check who presses them."""
    channel = await channel_for(bot, key)
    mentions = (discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(id=mention_user_id)])
                if mention_user_id else NO_MENTIONS)
    view = buttons_view(buttons)
    msg = await channel.send(content, allowed_mentions=mentions, **({"view": view} if view is not None else {}))
    return msg.id


def content_hash(parts: Sequence[str]) -> str:
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()


async def post_parts(bot: MomentumBot, key: str, kind: str, scope: str, parts: Sequence[str], *,
                     silent: bool = False) -> int:
    channel = await channel_for(bot, key)
    first = 0
    for i, text in enumerate(parts):
        msg = await channel.send(text, allowed_mentions=NO_MENTIONS, silent=silent)
        await bot.repos.messages.put(bot.cfg.guild.guild_id, kind, f"{scope}:{i}", channel.id, msg.id, bot.clock.now())
        first = first or msg.id
    return first


async def edit_parts(bot: MomentumBot, key: str, kind: str, scope: str, parts: Sequence[str]) -> None:
    """Edit stored parts in place; add parts if the text grew; blank leftovers if it shrank. Never pings."""
    gid = bot.cfg.guild.guild_id
    i = 0
    while True:
        ref = await bot.repos.messages.get(gid, kind, f"{scope}:{i}")
        if ref is None and i >= len(parts):
            break
        text = parts[i] if i < len(parts) else "​"
        if ref is None:
            channel = await channel_for(bot, key)
            msg = await channel.send(text, allowed_mentions=NO_MENTIONS)
            await bot.repos.messages.put(gid, kind, f"{scope}:{i}", channel.id, msg.id, bot.clock.now())
        else:
            channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
            await channel.get_partial_message(ref[1]).edit(content=text, allowed_mentions=NO_MENTIONS)
        i += 1
