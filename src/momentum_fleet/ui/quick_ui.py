"""Quick-goals cards (owner request 2026-12-08). Replaces the one-post-per-goal flow.

* The quick-goals panel has one button, **🎯 Add a goal** (what + an optional time: "3pm", "45m", "1h 30m").
  The first goal of the member's day creates THEIR card ("🎯 Liz · Quick goals · Tuesday"); later goals join it.
  Up to 25 open goals; once all are done, the next goal starts a fresh card ("✅ Earlier today: 5 done").
  Each shows its time on the right, with a live countdown that Discord updates by itself.
* Under the card: **✅ Mark done** (only the owner; a private list where they tick what they finished, untick a
  mistake, or remove a goal) and **➕** (add another goal). After every change the card moves to the bottom of the
  channel, silently.
* When a goal's time is up: the card shows ⏰ (silent edit) and a short line pings only the owner (it deletes
  itself after 15 minutes). No DM (owner 2026-12-12).
* ⚡ Crew pings (owner 2026-12-20, ui/crew_pings): "⚡ Liz started 3 quick goals today 👀" pings the role once, with
  the first goal of their day (the count updates silently as they add more), and the finish pings it once: all done
  ("🏆 … 100%! Cheer your crew mate 🎉") or 🏁 Finish my day. The automatic day-end result doesn't ping: no person did it.
* The other posts that notify the channel: "🏆 Liz · 3/3 quick goals · 100%" once per card round and the day result.
  Finished cards stay up. Unfinished cards are deleted 3 days later. A new day's card offers to bring over the
  goals left open on the member's last card.
* "Today" is the member's own time zone. Writing plain text in quick-goals still works: the card is optional.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import discord

from ..db.repos.quick_cards import QuickCard, QuickGoal
from ..domain.calendar import local_date
from ..domain.reminders import WHAT_MAX, WhenError, parse_when
from ..render.layout import AVATARS
from . import components as c
from . import crew_pings, notify
from .publisher import NO_MENTIONS
from .reminder_ui import _member_zone
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

MAX_GOALS = 25          # per round; Discord's tick list shows 25 at most (owner 2026-12-12)
KEEP_UNFINISHED_DAYS = 3
DUE_KIND = "qg_due"
COLOR_OPEN, COLOR_DONE = 0xF0B232, 0x23A55A

ADD_TITLE = "Add a quick goal"
WHAT_LABEL = "What's the goal?"
WHAT_PLACEHOLDER = "e.g. finish my workout, read 20 pages"
WHEN_LABEL = "Due by? (optional)"
WHEN_PLACEHOLDER = "3pm · 15:30 · 45m · 1h 30m (or leave empty)"
NOT_YOURS = "That card belongs to someone else. 🙂 Tap **🎯 Add a goal** for your own."
FULL = f"Your card already has {MAX_GOALS} open goals. Finish them and the next ones start a fresh card. 🙂"
NO_WHAT = "Tell me what the goal is. 🙂"
DONE_PLACEHOLDER = "✅ Tick what you finished…"
REMOVE_PLACEHOLDER = "🗑️ Remove a goal…"
LIST_HEAD = "**Your quick goals today.** Tick what you finished (untick to undo)."
NOTHING = "Your card has no goals yet. Tap **➕** to add one."
CARRY = "You had **{n}** unfinished goal(s) from {day}. Bring them over?"
CARRY_BUTTON = "Bring them over"
CARRIED = "✅ Brought over {n} goal(s)."
WIN = "🏆 **{name}** · {done}/{n} quick goals · 100% 🎉"
START = "⚡ **{name}** started **{n} quick goal{s}** today 👀"          # pings ⚡ Crew pings (owner 2026-12-20)
FINISH = "{icon} **{name}** · {done}/{n} quick goals · {pct}%! Cheer your crew mate 🎉"
START_KIND, FINISH_KIND = "qg_start", "qg_finish"                    # message_ref, scope = card id
DAY_END = "🎯 **{name}** · {done}/{n} quick goals · {pct}%"   # owner 2026-12-09: notifies too, shows who used it
CLOSED = "You finished your day. 🏁 See you tomorrow!"
FINISH_ASK = "Finish your day with **{done}/{n} · {pct}%**? Your card closes and your result is posted."
FINISH_YES = "Yes, finish"
FINISHED = "🏁 Day finished: **{done}/{n} · {pct}%**"
DUE_PING = "⏰ <@{uid}> · {what}"   # rings only the owner, then deletes itself (owner 2026-12-12)
PING_MINUTES = 15


# ------------------------------------------------------------------ rendering


def _line(g: QuickGoal, now_ts: int) -> str:
    if g.done:
        return f"✅ ~~{g.what}~~"
    if g.due is None:
        return f"⬜ {g.what}"
    icon = "⏰" if g.due <= now_ts else "⬜"
    return f"{icon} {g.what} · <t:{g.due}:t> (<t:{g.due}:R>)"


def card_embed(card: QuickCard, now_ts: int) -> discord.Embed:
    mark = " ✅" if card.all_done else " 🏁" if card.summary_at else ""
    title = f"🎯 {card.name} · Quick goals · {card.local_date:%A}{mark}"
    shown = card.shown
    lines = [f"-# ✅ Earlier today: {card.earlier_done} done"] if card.earlier_done else []   # rounds (owner 12-12)
    lines += [_line(g, now_ts) for g in shown] or ["_No goals yet._"]
    lines.append(f"-# {sum(g.done for g in shown)}/{len(shown)} done")
    e = discord.Embed(title=title, description="\n".join(lines), color=COLOR_DONE if card.all_done else COLOR_OPEN)
    if AVATARS.get(card.user_id):   # small profile picture next to the name (owner 2026-12-09)
        e.set_author(name=card.name, icon_url=AVATARS[card.user_id])
        e.title = title.replace(f"{card.name} · ", "", 1)
    return e


def card_view(card: QuickCard) -> discord.ui.View | None:
    if card.summary_at:                                  # day finished: the card is closed, no buttons
        return None
    v = c.view(timeout=None)
    c.button(v, "Mark done", c.cid("qg", "done", card.id), style=discord.ButtonStyle.success, emoji="✅")
    c.button(v, "Add a goal", c.cid("qg", "add", card.id), emoji="➕")
    if not card.all_done:
        c.button(v, "Finish my day", c.cid("qg", "fin", card.id), emoji="🏁")
    return v


async def _channel(bot: MomentumBot, channel_id: int):
    return bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)


async def repost(bot: MomentumBot, card: QuickCard, channel_id: int | None = None) -> None:
    """Delete the old card message and post it again at the bottom, silently."""
    now = bot.clock.now()
    channel_id = channel_id or card.channel_id
    if card.channel_id and card.message_id:
        try:
            await (await _channel(bot, card.channel_id)).get_partial_message(card.message_id).delete()
        except (discord.HTTPException, KeyError):
            pass
    if not channel_id:
        return
    msg = await (await _channel(bot, channel_id)).send(embed=card_embed(card, int(now.timestamp())),
                                                       view=card_view(card), silent=True,
                                                       allowed_mentions=NO_MENTIONS)
    card.channel_id, card.message_id = msg.channel.id, msg.id
    await bot.repos.quick_cards.save(card, now)
    # the 🎯 panel follows, so its button stays at the bottom; this only happens when someone uses quick goals, so the
    # channel never lights up just for the bot (owner 2026-12-20: no more 6 AM repost)
    from .reminder_ui import repost_panel
    try:
        await repost_panel(bot)
    except (discord.HTTPException, KeyError) as exc:
        log.info("Quick-goals panel not moved down: %s", exc)


async def refresh(bot: MomentumBot, card: QuickCard) -> None:
    """Edit the card in place (edits never notify)."""
    if not (card.channel_id and card.message_id):
        return
    try:
        await (await _channel(bot, card.channel_id)).get_partial_message(card.message_id).edit(
            embed=card_embed(card, int(bot.clock.now().timestamp())), view=card_view(card))
    except (discord.HTTPException, KeyError) as exc:
        log.info("Quick card %s not refreshed: %s", card.id, exc)


async def _after_change(bot: MomentumBot, card: QuickCard, channel_id: int | None = None) -> None:
    """Celebrate once when everything is done (it notifies), then move the card to the bottom."""
    if card.all_done and card.finished_at is None:
        card.finished_at = bot.clock.now().isoformat()
        channel = await _channel(bot, channel_id or card.channel_id)
        if not await _pinged_finish(bot, card, channel, "🏆"):
            await channel.send(WIN.format(name=card.name, done=card.done_count, n=len(card.goals)),
                               allowed_mentions=NO_MENTIONS)
    await repost(bot, card, channel_id)


def _start_text(card: QuickCard) -> str:
    n = len(card.goals)
    return START.format(name=card.name, n=n, s="" if n == 1 else "s")


async def _ping_start(bot: MomentumBot, card: QuickCard, channel: Any) -> None:
    """The first goal of their day: tell the crew (pings ⚡ Crew pings); later goals only update the count."""
    line, mentions = crew_pings.tag(bot, card.guild_id)
    ref = await bot.repos.messages.get(card.guild_id, START_KIND, str(card.id))
    try:
        if ref is None:
            msg = await channel.send(_start_text(card) + line, allowed_mentions=mentions)
            await bot.repos.messages.put(card.guild_id, START_KIND, str(card.id), msg.channel.id, msg.id,
                                         bot.clock.now())
        else:                                          # an edit never pings again
            await (await _channel(bot, ref[0])).get_partial_message(ref[1]).edit(content=_start_text(card) + line,
                                                                               allowed_mentions=mentions)
    except (discord.HTTPException, KeyError) as exc:
        log.info("Quick goals start line for card %s: %s", card.id, exc)


async def _pinged_finish(bot: MomentumBot, card: QuickCard, channel: Any, icon: str) -> bool:
    """Their finish, once a day (pings ⚡ Crew pings). False when it was already sent today."""
    if await bot.repos.messages.get(card.guild_id, FINISH_KIND, str(card.id)) is not None:
        return False
    line, mentions = crew_pings.tag(bot, card.guild_id)
    msg = await channel.send(FINISH.format(icon=icon, name=card.name, done=card.done_count, n=len(card.goals),
                                           pct=card.percent) + line, allowed_mentions=mentions)
    await bot.repos.messages.put(card.guild_id, FINISH_KIND, str(card.id), msg.channel.id, msg.id, bot.clock.now())
    return True


# ------------------------------------------------------------------ due-time DMs (outbox)


def _due_key(card_id: int, goal_id: int) -> str:
    return f"qgdue:{card_id}:{goal_id}"


async def _schedule_due(bot: MomentumBot, card: QuickCard, g: QuickGoal) -> None:
    if g.due is None:
        return
    await bot.repos.outbox.enqueue(dedupe_key=_due_key(card.id, g.id), kind=DUE_KIND, guild_id=card.guild_id,
                                   due=datetime.fromtimestamp(g.due, UTC), now=bot.clock.now(),
                                   payload={"card_id": card.id, "goal_id": g.id})


async def _cancel_due(bot: MomentumBot, card: QuickCard, goal_id: int) -> None:
    await bot.repos.outbox.cancel(_due_key(card.id, goal_id), bot.clock.now())


async def deliver_due(bot: MomentumBot, payload: dict) -> int:
    """Time's up: the card shows ⏰ (silent edit) and a short line pings only the owner, so their phone rings; it
    deletes itself after PING_MINUTES. No DM (owner 2026-12-12: no DMs except data deletion)."""
    card = await bot.repos.quick_cards.get(int(payload["card_id"]))
    g = card.goal(int(payload["goal_id"])) if card and not card.deleted_at else None
    if card is None or g is None or g.done:
        raise notify.SkipDelivery("goal done, removed or card gone")
    await refresh(bot, card)
    if not card.channel_id:
        return card.message_id or 0
    now = bot.clock.now()
    msg = await (await _channel(bot, card.channel_id)).send(
        DUE_PING.format(uid=card.user_id, what=g.what),
        allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(id=card.user_id)]))
    await bot.repos.outbox.enqueue(dedupe_key=f"qgping:{card.id}:{g.id}:{msg.id}", kind="delete_msg",
                                   guild_id=card.guild_id, now=now, due=now + timedelta(minutes=PING_MINUTES),
                                   payload={"channel_id": msg.channel.id, "message_id": msg.id})
    return msg.id


# ------------------------------------------------------------------ cleanup


async def day_end(bot: MomentumBot) -> int:
    """When a member's day is over (posted 8 AM the next morning, their time) and their card still has goals left,
    post their result once:
    "🎯 Liz · 3/5 quick goals · 60%". It notifies, like the 🏆 (owner choice 2026-12-09)."""
    now = bot.clock.now()
    sent = 0
    for card in await bot.repos.quick_cards.awaiting_summary((now - timedelta(days=2)).date()):
        if not card.goals or not card.channel_id:
            continue
        local = now.astimezone(await _member_zone(bot, card.guild_id, card.user_id))
        if local.date() <= card.local_date:
            continue                                   # their day isn't over yet
        if local.date() == card.local_date + timedelta(days=1) and local.hour < 8:
            continue                                   # posted at 8 AM next morning: no pings at night (2026-12-09)
        try:
            await post_result(bot, card)
        except (discord.HTTPException, KeyError) as exc:
            log.info("Quick card %s result not posted: %s", card.id, exc)
            continue
        await refresh(bot, card)                       # closed: 🏁 in the title, no buttons (silent edit)
        sent += 1
    return sent


async def post_result(bot: MomentumBot, card: QuickCard, *, by_member: bool = False) -> None:
    """Post "🎯 Name · 7/10 quick goals · 70%" (notifies) and mark the card closed. ``by_member``: they tapped
    🏁 Finish my day, so it's their finish and pings the crew."""
    now = bot.clock.now()
    channel = await _channel(bot, card.channel_id)
    if not (by_member and await _pinged_finish(bot, card, channel, "🏁")):
        await channel.send(DAY_END.format(name=card.name, done=card.done_count, n=len(card.goals), pct=card.percent),
                           allowed_mentions=NO_MENTIONS)
    card.summary_at = now.isoformat()
    await bot.repos.quick_cards.save(card, now)
    for g in card.open_goals:
        await _cancel_due(bot, card, g.id)


async def sweep(bot: MomentumBot) -> int:
    """Day-end results, then: unfinished cards are deleted 3 days later (finished ones stay)."""
    await day_end(bot)
    now = bot.clock.now()
    removed = 0
    before = (now - timedelta(days=KEEP_UNFINISHED_DAYS)).date()
    for card in await bot.repos.quick_cards.stale_unfinished(before):
        if card.channel_id and card.message_id:
            try:
                await (await _channel(bot, card.channel_id)).get_partial_message(card.message_id).delete()
            except discord.NotFound:
                pass
            except (discord.HTTPException, KeyError) as exc:
                log.info("Old quick card %s not deleted: %s", card.id, exc)
                continue
        card.deleted_at = now.isoformat()
        await bot.repos.quick_cards.save(card, now)
        removed += 1
    return removed


# ------------------------------------------------------------------ buttons and forms


def _add_modal(custom_id: str) -> discord.ui.Modal:
    return c.modal(ADD_TITLE, custom_id, [
        c.text_input(WHAT_LABEL, "what", placeholder=WHAT_PLACEHOLDER, max_length=WHAT_MAX),
        c.text_input(WHEN_LABEL, "when", placeholder=WHEN_PLACEHOLDER, max_length=30, required=False),
    ])


async def _own_card(bot, interaction, args) -> QuickCard:
    card = await bot.repos.quick_cards.get(int(args[0]))
    if card is None or card.deleted_at:
        raise UserFacingError("That card isn't there anymore. Tap **🎯 Add a goal** for today's card.")
    if card.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOURS)
    if card.summary_at:
        raise UserFacingError(CLOSED)
    return card


@route("qg", "new")
async def open_new(bot, interaction, args) -> None:
    await interaction.response.send_modal(_add_modal(c.cid("qg", "newm")))


@route("qg", "add")
async def open_add(bot, interaction, args) -> None:
    await _own_card(bot, interaction, args)
    await interaction.response.send_modal(_add_modal(c.cid("qg", "newm")))


@route("qg", "newm")
async def submit(bot, interaction, args) -> None:
    gid, uid, now = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id, bot.clock.now()
    v = c.modal_values(interaction)
    what = " ".join(v.get("what", "").split())[:WHAT_MAX].replace("*", "").replace("~", "")
    if not what:
        raise UserFacingError(NO_WHAT)
    zone = await _member_zone(bot, gid, uid)
    due = None
    if v.get("when", "").strip():
        try:
            due = int(parse_when(v["when"], now, zone).timestamp())
        except WhenError as exc:
            raise UserFacingError(str(exc)) from exc
    today = local_date(now, zone)
    card = await bot.repos.quick_cards.for_day(gid, uid, today)
    new_card = card is None
    if card is None:
        name = getattr(interaction.user, "display_name", None) or "Member"
        card = await bot.repos.quick_cards.create(gid, uid, today, name, now)
    if card.summary_at:
        raise UserFacingError(CLOSED)
    rnd = card.round
    if card.all_done:            # everything done: the new goal starts a fresh card (owner 2026-12-12)
        rnd, card.finished_at = rnd + 1, None
    elif len(card.shown) >= MAX_GOALS:
        raise UserFacingError(FULL)
    g = QuickGoal(card.next_id(), what, due, round=rnd)
    card.goals.append(g)
    await interaction.response.defer(ephemeral=True, thinking=True)
    await _schedule_due(bot, card, g)
    if new_card or await bot.repos.messages.get(gid, START_KIND, str(card.id)) is not None:
        await _ping_start(bot, card, await _channel(bot, card.channel_id or interaction.channel_id))
    await repost(bot, card, card.channel_id or interaction.channel_id)
    note = f"✅ Added to your card: **{what}**"
    view = None
    if new_card:
        prev = await bot.repos.quick_cards.latest_before(gid, uid, today)
        if prev and prev.open_goals and not prev.finished_at:
            note += "\n" + CARRY.format(n=len(prev.open_goals), day=f"{prev.local_date:%A}")
            view = c.view()
            c.button(view, CARRY_BUTTON, c.cid("qg", "carry", card.id, prev.id), style=discord.ButtonStyle.primary,
                     emoji="↪️")
    if view is not None:
        await interaction.followup.send(note, view=view, ephemeral=True)
    else:
        await interaction.followup.send(note, ephemeral=True)


@route("qg", "carry")
async def carry(bot, interaction, args) -> None:
    card = await _own_card(bot, interaction, args)
    prev = await bot.repos.quick_cards.get(int(args[1]))
    if prev is None or prev.user_id != card.user_id:
        raise UserFacingError(NOT_YOURS)
    rnd = card.round + 1 if card.all_done else card.round
    if rnd != card.round:
        card.finished_at = None
    room = MAX_GOALS - len([g for g in card.goals if g.round == rnd])
    have = {g.what for g in card.goals if g.round == rnd}
    moved = [g for g in prev.open_goals if g.what not in have][:room]
    for g in moved:
        card.goals.append(QuickGoal(card.next_id(), g.what, round=rnd))   # old times have passed: no time today
    await interaction.response.edit_message(content=CARRIED.format(n=len(moved)), view=None)
    await repost(bot, card)


def _list_view(card: QuickCard) -> discord.ui.View:
    v = c.view()
    opts = [(g.what, str(g.id), "") for g in card.shown]
    c.select(v, c.cid("qg", "tick", card.id), opts, placeholder=DONE_PLACEHOLDER, multi=True, row=0,
             defaults=[str(g.id) for g in card.shown if g.done])
    c.select(v, c.cid("qg", "rm", card.id), opts, placeholder=REMOVE_PLACEHOLDER, row=1)
    return v


@route("qg", "done")
async def open_list(bot, interaction, args) -> None:
    card = await _own_card(bot, interaction, args)
    if not card.goals:
        await reply(interaction, NOTHING)
        return
    await reply(interaction, LIST_HEAD, view=_list_view(card))


@route("qg", "tick")
async def tick(bot, interaction, args) -> None:
    card = await _own_card(bot, interaction, args)
    chosen = {int(x) for x in c.select_values(interaction)}
    for g in card.shown:         # earlier rounds stay done
        was = g.done
        g.done = g.id in chosen
        if g.done and not was:
            await _cancel_due(bot, card, g.id)
        elif was and not g.done:
            await _schedule_due(bot, card, g)
    await interaction.response.edit_message(content=LIST_HEAD, view=_list_view(card))
    await _after_change(bot, card)


@route("qg", "rm")
async def remove(bot, interaction, args) -> None:
    card = await _own_card(bot, interaction, args)
    (gid,) = [int(x) for x in c.select_values(interaction)] or [0]
    g = card.goal(gid)
    if g is None:
        raise UserFacingError("That goal isn't on your card anymore.")
    card.goals.remove(g)
    await _cancel_due(bot, card, g.id)
    content = f"🗑️ Removed: **{g.what}**"
    await interaction.response.edit_message(content=content, view=_list_view(card) if card.goals else None)
    await _after_change(bot, card)


@route("qg", "fin")
async def finish_ask(bot, interaction, args) -> None:
    """Done for the day with goals left: confirm first (a mis-tap can't be undone)."""
    card = await _own_card(bot, interaction, args)
    v = c.view()
    c.button(v, FINISH_YES, c.cid("qg", "fiy", card.id), style=discord.ButtonStyle.primary, emoji="🏁")
    await reply(interaction, FINISH_ASK.format(done=card.done_count, n=len(card.goals), pct=card.percent), view=v)


@route("qg", "fiy")
async def finish(bot, interaction, args) -> None:
    card = await _own_card(bot, interaction, args)
    await interaction.response.edit_message(
        content=FINISHED.format(done=card.done_count, n=len(card.goals), pct=card.percent), view=None)
    await post_result(bot, card, by_member=True)
    await repost(bot, card)
