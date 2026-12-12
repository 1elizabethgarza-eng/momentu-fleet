"""😀 My Emoji on the intro card (owner request 2026-12-12): a list of about 20, Type my own, or ⚓ Default.

Shown before their name on the intro card, at the top left of their check-in card and on the Monday images.
Only the card's owner can use the buttons; everything here is private (ephemeral)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from ..domain import emojis
from ..render import twemoji
from . import components as c
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

TITLE = "😀 **Pick your emoji.** It shows on your intro card, your check-in card and the Monday leaderboards."
NOT_YOURS = "This is someone else's card. 🙂"
NOT_ONE = "Type just one emoji, like 🦋."
NOT_AVAILABLE = "That one isn't available, pick another."
SAVED = "✅ Your emoji is now {emoji}. Your cards show it at their next update."
RESET = "✅ Back to the ⚓."


def _owner(interaction: discord.Interaction, uid: str) -> int:
    if interaction.user.id != int(uid):
        raise UserFacingError(NOT_YOURS)
    return int(uid)


def picker_view(uid: int) -> discord.ui.View:
    v = c.view()
    c.select(v, c.cid("em", "pick", uid), [(e, e, "") for e in emojis.PICKS], placeholder="Choose an emoji…", row=0)
    c.button(v, "Type my own", c.cid("em", "type", uid), emoji="✏️", row=1)
    c.button(v, "Default", c.cid("em", "def", uid), emoji=emojis.DEFAULT, row=1)
    return v


async def check(bot: MomentumBot, guild_id: int, text: str) -> str:
    """The emoji to save, or a UserFacingError saying why not."""
    emoji = emojis.clean(text)
    if not emoji or not twemoji.has(emoji):
        raise UserFacingError(NOT_ONE)
    if emojis.is_blocked(emoji, await bot.repos.members.emoji_rules(guild_id)):
        raise UserFacingError(NOT_AVAILABLE)
    return emoji


async def save(bot: MomentumBot, interaction: discord.Interaction, uid: int, emoji: str | None) -> None:
    gid = interaction.guild_id or bot.cfg.guild.guild_id
    await bot.repos.members.set_personal_emoji(gid, uid, emoji, bot.clock.now())
    await reply(interaction, SAVED.format(emoji=emoji) if emoji else RESET)
    await refresh(bot, gid, uid, interaction)


async def refresh(bot: MomentumBot, guild_id: int, uid: int, interaction=None) -> None:
    """Redraw the intro cards and this week's check-in card with the new emoji. Never raises."""
    try:
        from .monthly_ui import refresh_intro
        await refresh_intro(bot, guild_id, uid, interaction)
        for e in await bot.repos.enrollments.for_member(guild_id, uid, 2):
            await bot.publisher.refresh_tracker(e.id)
    except Exception:
        log.exception("Cards not redrawn after an emoji change for %s", uid)


@route("em", "open")
async def open_picker(bot, interaction, args) -> None:
    uid = _owner(interaction, args[0])
    await reply(interaction, TITLE, view=picker_view(uid))


@route("em", "pick")
async def picked(bot, interaction, args) -> None:
    uid = _owner(interaction, args[0])
    gid = interaction.guild_id or bot.cfg.guild.guild_id
    await save(bot, interaction, uid, await check(bot, gid, c.select_values(interaction)[0]))


@route("em", "type")
async def type_open(bot, interaction, args) -> None:
    uid = _owner(interaction, args[0])
    await interaction.response.send_modal(c.modal("My emoji", c.cid("em", "typem", uid), [
        c.text_input("One emoji", "emoji", max_length=16, placeholder="🦋")]))


@route("em", "typem")
async def type_submit(bot, interaction, args) -> None:
    uid = _owner(interaction, args[0])
    gid = interaction.guild_id or bot.cfg.guild.guild_id
    await save(bot, interaction, uid, await check(bot, gid, c.modal_values(interaction).get("emoji", "")))


@route("em", "def")
async def default(bot, interaction, args) -> None:
    uid = _owner(interaction, args[0])
    await save(bot, interaction, uid, None)
