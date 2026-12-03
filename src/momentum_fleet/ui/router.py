"""One dispatcher for every Momentum Fleet button, select and modal (custom_id 'mf:<area>:<action>:<args>').

State lives in the database, so handlers work for messages posted before a restart.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

Handler = Callable[["MomentumBot", discord.Interaction, list[str]], Awaitable[None]]
ROUTES: dict[str, Handler] = {}


def route(area: str, action: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        key = f"{area}:{action}"
        if key in ROUTES:
            raise RuntimeError(f"Duplicate route {key}")
        ROUTES[key] = fn
        return fn
    return deco


class UserFacingError(Exception):
    """Message to show privately to the user."""


async def reply(interaction: discord.Interaction, content: str, **kwargs) -> None:
    kwargs.setdefault("ephemeral", True)
    kwargs.setdefault("allowed_mentions", discord.AllowedMentions.none())
    if interaction.response.is_done():
        await interaction.followup.send(content, **kwargs)
    else:
        await interaction.response.send_message(content, **kwargs)


async def dispatch(bot: MomentumBot, interaction: discord.Interaction) -> bool:
    if interaction.type not in (discord.InteractionType.component, discord.InteractionType.modal_submit):
        return False
    custom_id = (interaction.data or {}).get("custom_id", "")
    if not custom_id.startswith("mf:"):
        return False
    parts = custom_id.split(":")
    if len(parts) < 3:
        return False
    handler = ROUTES.get(f"{parts[1]}:{parts[2]}")
    if handler is None:
        log.warning("No handler for %s", custom_id)
        await reply(interaction, "This button is no longer available. Please reopen it from your tracker.")
        return True
    if interaction.guild_id is not None and interaction.guild_id != bot.cfg.guild.guild_id:
        await reply(interaction, "This bot isn't set up for this server.")
        return True
    try:
        await handler(bot, interaction, parts[3:])
    except UserFacingError as exc:
        await reply(interaction, str(exc))
    except ValueError as exc:  # domain/service validation errors are written for members
        await reply(interaction, str(exc))
    except Exception:
        log.exception("Interaction %s failed", custom_id)
        await reply(interaction, "Sorry, something went wrong. Your draft is saved; please try again.")
    return True
