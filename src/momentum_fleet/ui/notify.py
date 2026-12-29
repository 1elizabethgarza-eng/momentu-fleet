"""Delivery helpers for the outbox worker: DMs, targeted channel posts, edit-in-place multi-part messages."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

import discord

from ..render.layout import mention
from ..texts import messages
from . import components as c
from . import private_thread
from .publisher import NO_MENTIONS, NoChannelError

if TYPE_CHECKING:
    from ..bot import MomentumBot


class SkipDelivery(Exception):
    """The message is no longer needed (cancelled, already reported, already enrolled...)."""


DISMISS_TARGETS = ("mf:msg:skip:", "mf:rc:skip:")   # told by target, so messages queued as "Skip" still work

DECK_TARGETS = ("mf:bd:dk:", "mf:bd:nt:", "mf:bd:bk:")     # ⚓ Your day on deck


def skip_button(user_id: int) -> list[str]:
    """Dismiss on every quiet message in a member's channel: deletes it right away; only that member can use it."""
    return [messages.DISMISS, f"mf:msg:skip:{user_id}"]


def buttons_view(buttons: Sequence[Sequence[str]], *, gray: bool = False) -> discord.ui.View | None:
    if not buttons:
        return None
    v = c.view(timeout=None)
    for label, target in buttons:
        if target.startswith("http"):
            c.link(v, label, target)
        elif gray or target.startswith((*DISMISS_TARGETS, *DECK_TARGETS)):   # gray, not purple (owner 2026-12-15)
            c.button(v, label, target)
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


async def send_buddy(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = (), *,
                     skip: bool = True, silent: bool = True) -> int:
    """Buddy messages go to the member's own goals channel, quietly (owner 2026-12-12: no DMs), except ⚓ Your day on
    deck: that one makes a sound (owner 2026-12-28)."""
    return await to_goals_channel(bot, user_id, content, buttons, skip=skip, silent=silent)


async def boat_links(bot: MomentumBot, user_ids: Sequence[int]) -> str:
    """The boat-mates' names, each a link to their own channel (owner 2026-12-28)."""
    gid, out = bot.cfg.guild.guild_id, []
    called = await bot.worker.display_names(user_ids)
    for u in user_ids:
        name = re.sub(r"[^\w\s.'-]", "", called.get(u) or "").replace("_", " ").strip() or "Your buddy"
        m = await bot.repos.members.get(gid, u)
        out.append(f"**[{name}](https://discord.com/channels/{gid}/{m.personal_channel_id})**"
                   if m and m.personal_channel_id else f"**{name}**")
    return " · ".join(out)


async def post_both(bot: MomentumBot, user_id: int, content: str) -> int:
    """A cheer that was sent back: in the first sender's channel for everyone, no sound, no buttons. Only the sender
    is tagged."""
    try:
        channel = await bot.publisher.personal_channel(bot.cfg.guild.guild_id, user_id)
    except NoChannelError as exc:
        raise SkipDelivery(str(exc)) from exc
    msg = await channel.send(content, silent=True, allowed_mentions=discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(id=user_id)]))
    return msg.id


async def post_note(bot: MomentumBot, user_id: int, sender: int, note: str) -> int:
    """A note to a boat-mate, in their channel for everyone, with the writer's own name and picture (owner
    2026-12-28). Only the boat-mate is tagged, without a sound: it may be night
    there. The bot posts it when Discord refuses."""
    from ..texts import buddies as txt
    from . import as_member
    gid = bot.cfg.guild.guild_id
    try:
        channel = await bot.publisher.personal_channel(gid, user_id)
    except NoChannelError as exc:
        raise SkipDelivery(str(exc)) from exc
    allowed = discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(id=user_id)])
    msg = await as_member.send(bot, channel, gid, sender, allowed_mentions=allowed, silent=True,
                               content=txt.NOTE_POST.format(buddy=f"<@{user_id}>", note=note))
    if msg is None:
        msg = await channel.send(txt.NOTE_POST_BY_BOT.format(sender=mention(sender), buddy=f"<@{user_id}>", note=note),
                                 allowed_mentions=allowed, silent=True)
    return msg.id


async def send_private(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = (), *,
                       private_only: bool = False) -> int:
    """Reminders and notices go to the member's own goals channel, quietly (owner 2026-12-12: no DMs).
    ``private_only`` notices (the data-deletion confirmation) are the bot's only DM."""
    if private_only:
        return await send_dm(bot, user_id, content, buttons)
    return await to_goals_channel(bot, user_id, content, buttons)


async def to_goals_channel(bot: MomentumBot, user_id: int, content: str, buttons: Sequence[Sequence[str]] = (), *,
                           silent: bool = True, skip: bool = True) -> int:
    """Post in the member's own goals channel with their @name, silent by default (owner 2026-12-12: the red dot,
    no sound), with a Dismiss button. Buttons check who presses them. A member without a goals channel gets nothing.
    With 💌 My reminders on it goes to their private thread: gray buttons, and cheers as plain text (12-19)."""
    try:
        channel, private = await private_thread.destination(bot, bot.cfg.guild.guild_id, user_id)
    except NoChannelError as exc:
        raise SkipDelivery(str(exc)) from exc
    if private:
        content = await private_thread.plain_names(bot, user_id, content)
        buttons, cheers = private_thread.without_cheers(buttons)
        skip = skip and not cheers
    if skip and not any(target.startswith(DISMISS_TARGETS) for _, target in buttons):
        buttons = [*buttons, skip_button(user_id)]
    view = buttons_view(buttons, gray=private)
    kwargs = {"allowed_mentions": discord.AllowedMentions(everyone=False, roles=False,
                                                          users=[discord.Object(id=user_id)]), "silent": silent}
    if view is not None:
        kwargs["view"] = view
    text = content if f"<@{user_id}>" in content else f"<@{user_id}> {content}"
    msg = await channel.send(text, **kwargs)
    return msg.id


async def delete_sent(bot: MomentumBot, user_id: int, dedupe_keys: Sequence[str]) -> int:
    """Delete delivered messages from the member's goals channel (reminders once done, owner 2026-12-12).
    Pending ones are cancelled instead. Never raises."""
    n, places = 0, None
    gid, now = bot.cfg.guild.guild_id, bot.clock.now()
    for key in dedupe_keys:
        item = await bot.repos.outbox.get(key)
        if item is None:
            continue
        if item.status == "pending":
            await bot.repos.outbox.cancel(key, now)
            continue
        if item.status != "sent" or not item.result_message_id:
            continue
        try:
            if places is None:                      # their thread, then the channel (sent before it was on)
                thread = await private_thread.existing(bot, gid, user_id)
                places = [p for p in (thread, await bot.publisher.personal_channel(gid, user_id)) if p is not None]
        except (discord.HTTPException, NoChannelError):
            continue                                # nowhere to look; later pending ones still get cancelled
        for place in places:
            try:
                await place.get_partial_message(item.result_message_id).delete()
                n += 1
                break
            except (discord.HTTPException, KeyError):
                continue                            # not here, or already gone
    return n


async def delete_sent_prefix(bot: MomentumBot, user_id: int, prefix: str) -> int:
    """delete_sent for every message whose outbox key starts with ``prefix``."""
    keys = [i.dedupe_key for i in await bot.repos.outbox.sent_prefix(prefix)]
    keys += [i.dedupe_key for i in await bot.repos.outbox.pending_prefix(prefix)]
    return await delete_sent(bot, user_id, keys)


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
               buttons: Sequence[Sequence[str]] = (), *, silent: bool = False) -> int:
    """Targeted mention only: the named member may be pinged, nobody else. Buttons check who presses them."""
    channel = await channel_for(bot, key)
    mentions = (discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(id=mention_user_id)])
                if mention_user_id else NO_MENTIONS)
    view = buttons_view(buttons)
    msg = await channel.send(content, allowed_mentions=mentions, silent=silent,
                             **({"view": view} if view is not None else {}))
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
