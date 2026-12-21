"""Quick goals with a due-by time, in quick-goals (owner request 2026-12-06).

A pinned panel with two buttons, so nobody needs slash commands:
* **Add a goal** opens a small form (what, due by). The bot announces the commitment in the channel (no ping).
  When time's up it tags only that member and asks "Did you complete it?" with Yes / Not yet / New time buttons
  (New time asks for another due-by time for the same goal); their answer
  replaces the question in place. Everyone sees it all: being public is the point. Notifications (owner choice):
  "committed to" posts are silent; the time's-up question tags only that member; "Yes" and "Not yet" add a NEW
  normal post (the win, or a kind "didn't finish"), the only bot messages here that notify the channel.
  Members set their own phone timers if they want a heads-up before the deadline.
* **Up next** lists the member's waiting goals privately, with a menu to cancel one.
Members may have several at once (up to MAX_PENDING). Reminders ride the outbox ("reminder" kind), so they survive
a restart and are delivered once. quick-goals stays free text: the bot only adds these short lines.
Every morning at 6 AM Central the panel is re-posted silently at the bottom (old one deleted), unless it is still
the newest message.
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
    # Owner 2026-12-08: one button; goals now live on each member's own quick-goals card (ui/quick_ui.py).
    # The old "rem" routes stay so goals set before the change still get their question.
    c.button(v, txt.SET_BUTTON, c.cid("qg", "new"), style=discord.ButtonStyle.primary, emoji="🎯")
    c.button(v, "Pings", c.cid("qg", "ping"), emoji="🔕")      # ⚡ Crew pings off/on (owner 2026-12-20)
    return v


async def repost_panel(bot: MomentumBot) -> int | None:
    """Each morning (6 AM Central): delete the old panel and post it again at the bottom, silently, so the buttons
    are where people look. Skipped (None) when the panel is still the newest message in the channel."""
    ref = await bot.repos.messages.get(bot.cfg.guild.guild_id, "reminder_panel", "main")
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    channel_id = (s.channel("quick_goals") if s else 0) or (ref[0] if ref else 0)
    if not channel_id:
        return None
    channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    if ref and ref[0] == channel.id and getattr(channel, "last_message_id", None) == ref[1]:
        try:                                       # still at the bottom: just bring its buttons up to date
            await channel.get_partial_message(ref[1]).edit(view=panel_view())
        except (discord.HTTPException, KeyError):
            pass
        return None
    if ref:
        try:
            old = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
            await old.get_partial_message(ref[1]).delete()
        except (discord.HTTPException, KeyError):
            pass                                   # already gone: just post the new one
    return await post_panel(bot, channel, silent=True)


async def post_panel(bot: MomentumBot, channel, *, silent: bool = False) -> int:
    extra = {"silent": True} if silent else {}     # silent: shows up, but no phone notification
    msg = await channel.send(txt.PANEL, view=panel_view(), allowed_mentions=NO_MENTIONS, **extra)
    if not silent:   # the moving copy isn't pinned: each pin left a "pinned a message" line (owner 2026-12-20)
        try:
            await msg.pin(reason="Momentum Crew reminders")
        except discord.HTTPException:
            pass
    await bot.repos.messages.put(bot.cfg.guild.guild_id, "reminder_panel", "main", channel.id, msg.id,
                                 bot.clock.now())
    return msg.id


def _prefix(guild_id: int, user_id: int) -> str:
    # Not "remind:": the daily check-in reminders already use that prefix (remind:{guild}:{user}:{week}:{date}).
    return f"qgrem:{guild_id}:{user_id}:"


async def _member_zone(bot: MomentumBot, guild_id: int, user_id: int):
    s = await bot.repos.guilds.get(guild_id)
    fallback = get_zone(s.announcement_timezone if s else "America/Chicago")
    week = WeekId.of(local_date(bot.clock.now(), fallback))
    prefs = await bot.repos.members.prefs_for(guild_id, user_id, week)
    return get_zone(prefs.timezone) if prefs else fallback


async def _schedule(bot: MomentumBot, gid: int, uid: int, what: str, when: str, channel_id: int) -> int:
    """Save a goal due at ``when``. Returns the due time (Unix seconds). Raises UserFacingError on bad input."""
    now = bot.clock.now()
    try:
        due = parse_when(when, now, await _member_zone(bot, gid, uid))
    except WhenError as exc:
        raise UserFacingError(str(exc)) from exc
    pending = await bot.repos.outbox.pending_prefix(_prefix(gid, uid))
    if len(pending) >= MAX_PENDING:
        raise UserFacingError(txt.TOO_MANY.format(n=len(pending)))
    key = f"{_prefix(gid, uid)}{int(now.timestamp())}{secrets.token_hex(3)}"     # unique, even two at once
    await bot.repos.outbox.enqueue(dedupe_key=key, kind=KIND, guild_id=gid, due=due, now=now,
                                   payload={"channel_id": channel_id, "user_id": uid, "what": what})
    return int(due.timestamp())


@route("rem", "new")
async def open_form(bot, interaction, args) -> None:
    await interaction.response.send_modal(c.modal(txt.MODAL_TITLE, c.cid("rem", "newm"), [
        c.text_input(txt.WHAT_LABEL, "what", placeholder=txt.WHAT_PLACEHOLDER, max_length=WHAT_MAX),
        c.text_input(txt.WHEN_LABEL, "when", placeholder=txt.WHEN_PLACEHOLDER, max_length=30),
    ]))


@route("rem", "newm")
async def submit(bot, interaction, args) -> None:
    gid, uid = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id
    v = c.modal_values(interaction)
    what = " ".join(v.get("what", "").split())[:WHAT_MAX].replace("*", "")
    if not what:
        raise UserFacingError(txt.NO_WHAT)
    ts = await _schedule(bot, gid, uid, what, v.get("when", ""), interaction.channel_id)
    await reply(interaction, txt.SAVED.format(ts=ts))
    await interaction.channel.send(txt.ANNOUNCE.format(member=f"<@{uid}>", what=what, ts=ts),
                                   allowed_mentions=NO_MENTIONS, silent=True)   # seen by all, buzzes nobody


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


def answer_view(user_id: int, stamp: str) -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, txt.YES_BUTTON, c.cid("rem", "yes", user_id, stamp), style=discord.ButtonStyle.success, emoji="✅")
    c.button(v, txt.NO_BUTTON, c.cid("rem", "no", user_id, stamp), emoji="⏳")
    c.button(v, txt.AGAIN_BUTTON, c.cid("rem", "again", user_id, stamp), emoji="🔁")
    return v


async def deliver(bot: MomentumBot, key: str, payload: dict) -> int:
    """Time's up: tag the member (only them) where they set it, and ask whether they completed the goal."""
    channel = bot.get_channel(payload["channel_id"]) or await bot.fetch_channel(payload["channel_id"])
    uid = int(payload["user_id"])
    msg = await channel.send(txt.DUE.format(member=f"<@{uid}>", what=payload["what"]),
                             view=answer_view(uid, key.rsplit(":", 1)[1]),
                             allowed_mentions=discord.AllowedMentions(everyone=False, roles=False,
                                                                      users=[discord.Object(id=uid)]))
    return msg.id


async def _goal(bot, interaction, args) -> tuple[int, str]:
    """(member, goal text) behind an answer button. Only that member may use it."""
    uid, stamp = int(args[0]), args[1]
    if interaction.user.id != uid:
        raise UserFacingError(txt.NOT_YOURS)
    item = await bot.repos.outbox.get(f"{_prefix(interaction.guild_id or bot.cfg.guild.guild_id, uid)}{stamp}")
    return uid, item.payload["what"] if item else "your goal"


async def _answer(bot, interaction, args, note: str, post: str) -> None:
    """The question becomes a short note (an edit: no notification), and the result is a NEW, normal post: the bot
    messages in quick-goals that notify the channel, so the fleet hears about wins and misses (owner choice
    2026-12-06). New time stays quiet."""
    uid, what = await _goal(bot, interaction, args)
    member = f"<@{uid}>"
    await interaction.response.edit_message(content=note.format(member=member, what=what), view=None,
                                            allowed_mentions=NO_MENTIONS)
    await interaction.channel.send(post.format(member=member, what=what), allowed_mentions=NO_MENTIONS,
                                   silent=True)   # owner 2026-12-08: quick goals don't ping the channel


@route("rem", "yes")
async def answer_yes(bot, interaction, args) -> None:
    await _answer(bot, interaction, args, txt.DONE_NOTE, txt.DID_IT)


@route("rem", "no")
async def answer_no(bot, interaction, args) -> None:
    await _answer(bot, interaction, args, txt.MISSED_NOTE, txt.MISSED)


@route("rem", "again")
async def again(bot, interaction, args) -> None:
    """Not done yet but still on it: pick a new due-by time for the same goal."""
    await _goal(bot, interaction, args)
    await interaction.response.send_modal(c.modal(txt.AGAIN_TITLE, c.cid("rem", "agm", *args), [
        c.text_input(txt.WHEN_LABEL, "when", placeholder=txt.WHEN_PLACEHOLDER, max_length=30),
    ]))


@route("rem", "agm")
async def again_submit(bot, interaction, args) -> None:
    uid, what = await _goal(bot, interaction, args)
    gid = interaction.guild_id or bot.cfg.guild.guild_id
    ts = await _schedule(bot, gid, uid, what, c.modal_values(interaction).get("when", ""), interaction.channel_id)
    await interaction.response.edit_message(content=txt.NEW_TIME.format(member=f"<@{uid}>", what=what, ts=ts),
                                            view=None, allowed_mentions=NO_MENTIONS)   # replaces the question
    await reply(interaction, txt.SAVED.format(ts=ts))
