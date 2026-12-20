"""🖼️ My picture: a picture just for this server (owner 2026-12-20), under 🎨 My look on the goals card.

Some members don't show their face on Discord but are happy to here. The bot uses this picture on their goals card,
check-ins, intro and review; their own messages and the member list keep their Discord picture. The image becomes the
avatar of the check-in webhook in their own channel, so it has an address that doesn't expire.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import discord

from ..render.layout import AVATARS
from . import as_member, photos
from . import components as c
from .publisher import NoChannelError
from .router import UserFacingError, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

SIDE = 512
BUTTON = "My picture"
ABOUT = ("🖼️ **A picture just for our crew**\nIt shows on your goals card, check-ins, intro and reviews here. Your Discord "
         "picture doesn't change, and your own messages still show it.\n-# Everyone who can see those channels can see it.")
SAVED = "✅ Your new picture is saved. Your card is updating."
REMOVED = "✅ Back to your Discord picture. Your card is updating."
BAD = "I couldn't use that photo. JPG and PNG work best."
FAILED = "I couldn't save your picture right now. Nothing changed; please try again later."
NO_CHANNEL = "You need your own goals channel first. Tap **Get Started** in start-here."


def _gid(bot: MomentumBot, interaction: discord.Interaction) -> int:
    return interaction.guild_id or bot.cfg.guild.guild_id


async def _channel(bot: MomentumBot, guild_id: int, user_id: int) -> Any:
    try:
        return await bot.publisher.personal_channel(guild_id, user_id)
    except (NoChannelError, discord.HTTPException):
        raise UserFacingError(NO_CHANNEL) from None


@route("pic", "open")
async def open_panel(bot, interaction, args) -> None:
    v = c.view()
    c.button(v, "Upload a picture", c.cid("pic", "add"), style=discord.ButtonStyle.success, emoji="🖼️")
    if await bot.repos.members.picture(_gid(bot, interaction), interaction.user.id):
        c.button(v, "Use my Discord picture", c.cid("pic", "del"))
    await interaction.response.edit_message(content=ABOUT, view=v)


@route("pic", "add")
async def add(bot, interaction, args) -> None:
    m = c.modal("A picture just for our crew", c.cid("pic", "up"), [])
    m.add_item(discord.ui.Label(text="Your picture", description="The middle is used, as a square.",
                                component=discord.ui.FileUpload(custom_id="photo", min_values=1, max_values=1)))
    await interaction.response.send_modal(m)


@route("pic", "up")
async def upload(bot, interaction, args) -> None:
    gid, uid = _gid(bot, interaction), interaction.user.id
    channel = await _channel(bot, gid, uid)
    await interaction.response.defer()
    photo, _ = await photos.from_form(interaction, "photo", SIDE, square=True)
    if photo is None:
        raise UserFacingError(BAD)
    url = await as_member.set_picture(bot, channel, photo)
    if not url:
        raise UserFacingError(FAILED)
    await bot.repos.members.set_picture(gid, uid, url, bot.clock.now())
    AVATARS[uid] = url
    await interaction.edit_original_response(content=SAVED, view=None)
    await _refresh(bot, gid, uid, interaction)


@route("pic", "del")
async def remove(bot, interaction, args) -> None:
    gid, uid = _gid(bot, interaction), interaction.user.id
    await interaction.response.defer()
    await bot.repos.members.set_picture(gid, uid, None, bot.clock.now())
    AVATARS.pop(uid, None)
    discord_picture = getattr(interaction.user, "display_avatar", None)
    if discord_picture is not None:
        AVATARS[uid] = discord_picture.replace(size=128).url
    await forget(bot, gid, uid)
    await interaction.edit_original_response(content=REMOVED, view=None)
    await _refresh(bot, gid, uid, interaction)


async def forget(bot: MomentumBot, guild_id: int, user_id: int) -> None:
    """Take the picture off the webhook (removed by the member, or their data is being deleted)."""
    try:
        await as_member.clear_picture(bot, await bot.publisher.personal_channel(guild_id, user_id))
    except (NoChannelError, discord.HTTPException) as exc:
        log.info("Picture of %s not taken off the webhook: %s", user_id, exc)


async def _refresh(bot: MomentumBot, guild_id: int, user_id: int, interaction: discord.Interaction) -> None:
    for e in await bot.repos.enrollments.for_member(guild_id, user_id, 2):      # this week's card and next week's
        try:
            await bot.publisher.refresh_tracker(e.id)
        except discord.HTTPException as exc:
            log.info("Card %s not refreshed: %s", e.id, exc)
    from .monthly_ui import refresh_intro
    await refresh_intro(bot, guild_id, user_id, interaction)
