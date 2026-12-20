"""💌 My reminders: a private thread inside the member's goals channel (owner 2026-12-19).

The bot's reminders, cheers and notices go there, so the channel itself lights up for the crew only when the member
checks in or someone writes. Only the thread's own member is ever added or tagged: tagging anybody else could add them
and give them an extra line in their channel list. On for the members in the ``reminder_threads`` setting (pilot first).
If the thread can't be opened, the message goes to the goals channel as before, so nobody misses a reminder.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

KIND = "reminder_thread"          # message_ref kind; scope = user id, channel = the goals channel, message = the thread
NAME = "💌 My reminders"
ARCHIVE_MINUTES = 10080           # a week, Discord's longest; a new message brings the thread back
WELCOME = ("💌 **This is your private corner, <@{user_id}>.** Your reminders and cheers land here, so your channel "
           "stays free for check-ins and conversation.")
CHEER_TARGETS = ("mf:bd:ch:", "mf:bd:rep:")
_MENTION = re.compile(r"<@!?(\d+)>")


def is_on(bot: MomentumBot, user_id: int) -> bool:
    return bot.cfg.reminder_threads_all or user_id in bot.cfg.reminder_threads


async def existing(bot: MomentumBot, guild_id: int, user_id: int):
    """The member's thread, or None when there isn't one (or it was deleted, or their channel changed)."""
    ref = await bot.repos.messages.get(guild_id, KIND, str(user_id))
    member = await bot.repos.members.get(guild_id, user_id)
    if ref is None or member is None or member.personal_channel_id != ref[0]:
        return None
    thread = bot.get_channel(ref[1])
    if thread is None:            # archived threads aren't in the cache
        try:
            thread = await bot.fetch_channel(ref[1])
        except discord.NotFound:
            return None
    return thread


async def destination(bot: MomentumBot, guild_id: int, user_id: int):
    """(where the bot's private messages for this member go, whether that's their thread)."""
    channel = await bot.publisher.personal_channel(guild_id, user_id)
    if not is_on(bot, user_id):
        return channel, False
    async with bot.reminder_thread_lock:            # two messages at once must not open two threads
        try:
            thread = await existing(bot, guild_id, user_id)
            if thread is None:
                thread = await channel.create_thread(
                    name=NAME, type=discord.ChannelType.private_thread, invitable=False,
                    auto_archive_duration=ARCHIVE_MINUTES, reason="Momentum Crew private reminders")
                # stored first, so a hiccup below never leads to a second thread
                await bot.repos.messages.put(guild_id, KIND, str(user_id), channel.id, thread.id, bot.clock.now())
                await thread.add_user(discord.Object(id=user_id))
                await thread.send(WELCOME.format(user_id=user_id), silent=True,
                                  allowed_mentions=discord.AllowedMentions.none())
            return thread, True
        except discord.HTTPException as exc:
            log.warning("Private thread for %s not available, using their channel: %s", user_id, exc)
            return channel, False


async def plain_names(bot: MomentumBot, user_id: int, text: str) -> str:
    """Everyone but the thread's member is written as a plain name, never tagged."""
    others = {int(u) for u in _MENTION.findall(text)} - {user_id}
    if not others:
        return text
    names = await bot.worker.display_names(list(others))
    return _MENTION.sub(lambda m: m[0] if int(m[1]) == user_id else f"**{names.get(int(m[1])) or 'A crew member'}**",
                        text)


def without_cheers(buttons: Sequence[Sequence[str]]) -> tuple[list[Sequence[str]], bool]:
    """(the buttons without cheer/swap ones, whether any were removed): cheers arrive as plain text."""
    kept = [b for b in buttons if not b[1].startswith(CHEER_TARGETS)]
    return kept, len(kept) != len(buttons)


async def remove_pin_notice(bot: MomentumBot, user_id: int, msg: discord.Message) -> None:
    """Delete Discord's own "pinned a message" notice for the goals card just pinned. Never raises."""
    if not is_on(bot, user_id):
        return
    try:
        async for m in msg.channel.history(limit=5, after=msg):
            if (m.type is discord.MessageType.pins_add and m.reference is not None
                    and m.reference.message_id == msg.id):
                await m.delete()
    except discord.HTTPException as exc:
        log.info("Pin notice for %s not removed: %s", msg.id, exc)
