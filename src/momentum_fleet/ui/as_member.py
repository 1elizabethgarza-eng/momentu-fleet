"""Check-ins posted with the member's own name and picture (owner 2026-12-20), so the person is the highlight.

Uses a webhook the bot creates in the member's goals channel (Discord still shows its small APP tag). Off unless
``checkins_as_member = true`` in [features], and it needs Manage Webhooks. Whenever Discord says no, the bot posts as
itself, so a check-in is never lost. Only the webhook can edit or delete its own posts, so each one is remembered.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import discord

from ..render.layout import AVATARS, NAMES

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

KIND = "as_member"                # message_ref kind; scope = the post's id, channel = its channel, message = webhook id
HOOK_NAME = "Momentum Crew check-ins"
_hooks: dict[int, discord.Webhook] = {}          # channel id -> webhook; its token is never stored or logged


async def _hook(bot: MomentumBot, channel: Any, create: bool) -> discord.Webhook | None:
    if channel.id in _hooks:
        return _hooks[channel.id]
    try:
        mine = [h for h in await channel.webhooks() if h.name == HOOK_NAME and h.user == bot.user and h.token]
        if not mine and not create:
            return None
        hook = mine[0] if mine else await channel.create_webhook(name=HOOK_NAME, reason="Check-ins with the member's name")
    except discord.HTTPException as exc:
        log.warning("No check-in webhook in channel %s, posting as the bot: %s", channel.id, exc)
        return None
    _hooks[channel.id] = hook
    return hook


async def send(bot: MomentumBot, channel: Any, guild_id: int, user_id: int, *, content: str, **kw: Any) -> Any | None:
    """Post as the member and return the message, or None when it must go out as the bot."""
    return await send_named(bot, channel, guild_id, NAMES.get(user_id), AVATARS.get(user_id), content=content, **kw)


async def send_named(bot: MomentumBot, channel: Any, guild_id: int, name: str | None, avatar_url: str | None, *,
                     content: str | None, **kw: Any) -> Any | None:
    """Post under any name. Without ``avatar_url`` it shows the webhook's own picture."""
    if not bot.cfg.checkins_as_member or not name:
        return None
    for _ in range(2):            # twice: the remembered webhook may have been deleted in Discord
        hook = await _hook(bot, channel, create=True)
        if hook is None:
            return None
        try:
            msg = await hook.send(content or "", username=name[:80], avatar_url=avatar_url, wait=True, **kw)
        except discord.NotFound:
            _hooks.pop(channel.id, None)
            continue
        except discord.HTTPException as exc:
            log.warning("Not posted with a member's name in channel %s, posting as the bot: %s", channel.id, exc)
            return None
        await bot.repos.messages.put(guild_id, KIND, str(msg.id), channel.id, hook.id, bot.clock.now())
        return msg
    return None


async def set_picture(bot: MomentumBot, channel: Any, image: bytes) -> str | None:
    """Make ``image`` the webhook's own avatar and return its address (it doesn't expire), or None if Discord says no."""
    for _ in range(2):
        hook = await _hook(bot, channel, create=True)
        if hook is None:
            return None
        try:
            avatar = (await hook.edit(avatar=image, reason="Member's picture for this server")).avatar
        except discord.NotFound:
            _hooks.pop(channel.id, None)
            continue
        except discord.HTTPException as exc:
            log.warning("Picture not saved in channel %s: %s", channel.id, exc)
            return None
        return avatar.replace(size=256).url if avatar else None
    return None


async def default_picture(bot: MomentumBot, channel: Any, image: bytes) -> None:
    """Give the channel's webhook ``image`` as its own picture, once."""
    hook = await _hook(bot, channel, create=True) if bot.cfg.checkins_as_member else None
    if hook is not None and hook.avatar is None:
        await set_picture(bot, channel, image)
        _hooks.pop(channel.id, None)              # read it again next time, now with its picture


async def clear_picture(bot: MomentumBot, channel: Any) -> None:
    hook = await _hook(bot, channel, create=False)
    if hook is not None:
        await hook.edit(avatar=None, reason="Member's picture removed")


async def is_member_post(bot: MomentumBot, guild_id: int, message_id: int) -> bool:
    return await bot.repos.messages.get(guild_id, KIND, str(message_id)) is not None


async def edit(bot: MomentumBot, channel: Any, guild_id: int, message_id: int, **kw: Any) -> bool:
    """Edit a card or summary, whoever posted it. False when its webhook is gone; NotFound when the post is."""
    if not await is_member_post(bot, guild_id, message_id):
        await channel.get_partial_message(message_id).edit(**kw)
        return True
    hook = await _hook(bot, channel, create=False)
    if hook is None:
        return False
    await hook.edit_message(message_id, **kw)
    return True


async def delete(bot: MomentumBot, channel: Any, guild_id: int, message_id: int) -> bool:
    """Delete a card or check-in, whoever posted it. False when its webhook is gone, so it has to stay."""
    if not await is_member_post(bot, guild_id, message_id):
        await channel.get_partial_message(message_id).delete()
        return True
    hook = await _hook(bot, channel, create=False)
    if hook is None:
        return False
    await hook.delete_message(message_id)
    await bot.repos.messages.forget(guild_id, KIND, str(message_id))
    return True
