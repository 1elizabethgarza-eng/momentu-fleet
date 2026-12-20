"""⚡ Crew pings (owner request 2026-12-20): a role everyone has, pinged when a crew mate starts their quick goals for
the day and when they finish, so people see others getting things done. Only for what a person does, never for the
bot's own reminders. 🔕 on the quick-goals panel turns it off (and on again); the bot remembers, so it never gives the
role back to someone who turned it off.

The owner creates the role (any name with "Crew pings" in it, mentionable) and gives the bot Manage Roles, with the
bot's role above it. Without the role, quick goals work as before and nobody is pinged.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import discord

from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

ROLE_WORDS = "crew pings"
BUTTON = "Pings"
ON = "🔔 **Crew pings are on.** You'll get a ping when a crew mate starts or finishes their quick goals."
OFF = "🔕 **Crew pings are off.** Tap **🔕 Pings** again any time to turn them back on."
NOT_READY = "Crew pings aren't set up yet. 🙂"
FAILED = "I couldn't change that right now. Please try again later."


def role(bot: MomentumBot, guild_id: int) -> Any | None:
    guild = bot.get_guild(guild_id)
    return next((r for r in getattr(guild, "roles", ()) if ROLE_WORDS in r.name.lower()), None)


def tag(bot: MomentumBot, guild_id: int) -> tuple[str, discord.AllowedMentions]:
    """The line that pings the role (empty when there is none), and the mentions that allow just that."""
    r = role(bot, guild_id)
    if r is None:
        return "", discord.AllowedMentions.none()
    return f"\n-# <@&{r.id}>", discord.AllowedMentions(everyone=False, users=False, roles=[r])


async def give(bot: MomentumBot, guild_id: int, member: Any) -> None:
    """Give the role to a member who doesn't have it and didn't turn it off (names refresh, every few hours)."""
    r = role(bot, guild_id)
    if r is None or any(x.id == r.id for x in getattr(member, "roles", ())):
        return
    if await bot.repos.members.pings_off(guild_id, member.id):
        return
    try:
        await member.add_roles(r, reason="Crew pings: on for everyone unless they turn it off")
    except discord.HTTPException as exc:
        log.warning("Crew pings role not given to %s: %s", member.id, exc)


@route("qg", "ping")
async def toggle(bot, interaction, args) -> None:
    gid, member = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user
    r = role(bot, gid)
    if r is None:
        raise UserFacingError(NOT_READY)
    turn_off = any(x.id == r.id for x in getattr(member, "roles", ()))
    try:
        if turn_off:
            await member.remove_roles(r, reason="Crew pings turned off by the member")
        else:
            await member.add_roles(r, reason="Crew pings turned on by the member")
    except discord.HTTPException as exc:
        log.warning("Crew pings not changed for %s: %s", member.id, exc)
        raise UserFacingError(FAILED) from None
    await bot.repos.members.set_pings_off(gid, member.id, turn_off, bot.clock.now())
    await reply(interaction, OFF if turn_off else ON)
