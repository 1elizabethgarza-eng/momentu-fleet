"""The little picture at the bottom of the goals card: the logo's boat, as big as it fits (owner 2026-12-20).

A card's footer picture needs a web address that never expires, so the bot keeps the boat as one of its own app
emojis (nobody sees it in the emoji list). Made once, then found again at every start."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)
NAME = "momentum_boat_1"          # a new picture needs a new number
FILE = Path(__file__).resolve().parent.parent / "assets" / "boat_icon.png"


async def load(bot: MomentumBot) -> None:
    """Without it (an error, no file) the card keeps showing the server's icon."""
    try:
        found = discord.utils.get(await bot.fetch_application_emojis(), name=NAME)
        if found is None:
            found = await bot.create_application_emoji(name=NAME, image=FILE.read_bytes())
        bot.boat_icon = str(found.url)
    except (discord.DiscordException, OSError) as exc:
        log.warning("The boat icon isn't available, using the server's icon: %s", exc)
