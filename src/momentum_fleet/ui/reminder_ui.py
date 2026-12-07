"""Public reminders in quick-goals (owner request 2026-12-06).

A pinned panel with two buttons, so nobody needs slash commands:
* **Set a reminder** opens a small form (when, what for). The bot announces it in the channel (no ping), and when
  the time comes it posts again, tagging only that member. Everyone sees both posts: being public is the point.
* **My reminders** lists the member's waiting reminders privately, with a menu to cancel one.
Members may have several at once (up to MAX_PENDING). Reminders ride the outbox ("reminder" kind), so they survive
a restart and are delivered once. quick-goals stays free text: the bot only adds these short lines.
"""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId, get_zone, local_date
from ..domain.reminders import MAX_PENDING, WHAT_MAX, WhenError, parse_when
from ..texts import reminders as txt
from . import components as c
from .publisher import NO_MENTIONS
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

KIND = "reminder"


def panel_view() -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, txt.SET_BUTTON, c.cid("rem", "new"), style=discord.ButtonStyle.primary, emoji="⏰")
    c.button(v, txt.MINE_BUTTON, c.cid("rem", "mine"), emoji="📋")
    return v


async def post_panel(bot: MomentumBot, channel) -> int:
    msg = await channel.send(txt.PANEL, view=panel_view(), allowed_mentions=NO_MENTIONS)
    try:
        await msg.pin(reason="Momentum Fleet reminders")
    except discord.HTTPException:
        pass
    await bot.repos.messages.put(bot.cfg.guild.guild_id, "reminder_panel", "main", channel.id, msg.id,
                                 bot.clock.now())
    return msg.id


def _prefix(guild_id: int, user_id: int) -> str:
    return f"remind:{guild_id}:{user_id}:"


async def _member_zone(bot: MomentumBot, guild_id: int, user_id: int):
    s = await bot.repos.guilds.get(guild_id)
    fallback = get_zone(s.announcement_timezone if s else "America/Chicago")
    week = WeekId.of(local_date(bot.clock.now(), fallback))
    prefs = await bot.repos.members.prefs_for(guild_id, user_id, week)
    return get_zone(prefs.timezone) if prefs else fallback


@route("rem", "new")
async def open_form(bot, interaction, args) -> None:
    await interaction.response.send_modal(c.modal(txt.MODAL_TITLE, c.cid("rem", "newm"), [
        c.text_input(txt.WHEN_LABEL, "when", placeholder=txt.WHEN_PLACEHOLDER, max_length=30),
        c.text_input(txt.WHAT_LABEL, "what", placeholder=txt.WHAT_PLACEHOLDER, max_length=WHAT_MAX),
    ]))


@route("rem", "newm")
async def submit(bot, interaction, args) -> None:
    gid, uid, now = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id, bot.clock.now()
    v = c.modal_values(interaction)
    what = " ".join(v.get("what", "").split())[:WHAT_MAX].replace("*", "")
    if not what:
        raise UserFacingError(txt.NO_WHAT)
    try:
        due = parse_when(v.get("when", ""), now, await _member_zone(bot, gid, uid))
    except WhenError as exc:
        raise UserFacingError(str(exc)) from exc
    pending = await bot.repos.outbox.pending_prefix(_prefix(gid, uid))
    if len(pending) >= MAX_PENDING:
        raise UserFacingError(txt.TOO_MANY.format(n=len(pending)))
    channel_id = interaction.channel_id
    key = f"{_prefix(gid, uid)}{int(now.timestamp())}{secrets.token_hex(3)}"     # unique, even two at once
    await bot.repos.outbox.enqueue(dedupe_key=key, kind=KIND, guild_id=gid, due=due, now=now,
                                   payload={"channel_id": channel_id, "user_id": uid, "what": what})
    ts = int(due.timestamp())
    await reply(interaction, txt.SAVED.format(ts=ts))
    await interaction.channel.send(txt.ANNOUNCE.format(member=f"<@{uid}>", what=what, ts=ts),
                                   allowed_mentions=NO_MENTIONS)          # public, but no ping yet


@route("rem", "mine")
async def mine(bot, interaction, args) -> None:
    gid, uid = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id
    pending = await bot.repos.outbox.pending_prefix(_prefix(gid, uid))
    if not pending:
        await reply(interaction, txt.NONE)
        return
    lines = [txt.LIST_HEAD] + [f"• <t:{int(i.next_attempt_utc.timestamp())}:t> · {i.payload['what']}" for i in pending]
    v = c.view()
    c.select(v, c.cid("rem", "cancel"), [(i.payload["what"], i.dedupe_key.rsplit(":", 1)[1], "")
                                         for i in pending], placeholder=txt.CANCEL_PLACEHOLDER)
    await reply(interaction, "\n".join(lines), view=v)


@route("rem", "cancel")
async def cancel(bot, interaction, args) -> None:
    gid, uid, now = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id, bot.clock.now()
    (stamp,) = c.select_values(interaction) or [""]
    key = f"{_prefix(gid, uid)}{stamp}"          # built from the presser's own ID: nobody can cancel another's
    item = await bot.repos.outbox.get(key)
    if item is None or not await bot.repos.outbox.cancel(key, now):
        raise UserFacingError(txt.GONE)
    await reply(interaction, txt.CANCELLED.format(what=item.payload["what"]))


async def deliver(bot: MomentumBot, payload: dict) -> int:
    """The time has come: tag the member (only them) in the channel where they set it."""
    channel = bot.get_channel(payload["channel_id"]) or await bot.fetch_channel(payload["channel_id"])
    uid = int(payload["user_id"])
    msg = await channel.send(txt.DUE.format(member=f"<@{uid}>", what=payload["what"]),
                             allowed_mentions=discord.AllowedMentions(everyone=False, roles=False,
                                                                      users=[discord.Object(id=uid)]))
    return msg.id
