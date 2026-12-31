"""Quick goals: the buttons and forms (the shared card itself is ui/quick_board.py; owner request 2026-12-20).

* **🎯 Add your goals and join**: one box, one goal per line, with an optional time at the end ("Laundry 3 pm").
* **✅ My goals**: the member's own list, just for them: tick what's done, remove, 📝 Add, ↪️ bring back yesterday's
  unfinished goals, 📷 Add photos (optional, ui/quick_photos.py), 🏁 Done for today, 🔕 Pings.
* **👀 See goals**: a private peek at everyone's goals. **⏱️ Sprint**: start one, or join the one that's running.
* Up to 25 goals at a time (Discord's tick list shows 25); the day is the member's own, from 4 AM to 4 AM.
Writing plain text in quick-goals still works: the card is optional.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import discord

from ..db.repos.quick_cards import QuickCard, QuickGoal
from ..domain.quick_list import day_of, read_list, read_time
from ..render.layout import EMBED_DESCRIPTION_MAX, truncate
from . import components as c
from . import quick_board as qb
from . import quick_photos
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

MAX_GOALS = 25          # per round; Discord's tick list shows 25 at most (owner 2026-12-12)
KEEP_UNFINISHED_DAYS = 3
SEE_MAX = 10            # 👀 See goals: goals listed per person

ADD_TITLE = "Quick goals"
LIST_LABEL = "Your goals, one per line"
# Above the box, so it stays while they type (owner 2026-12-21); Discord allows 100 characters.
LIST_HELP = "Just type them. Want a ping? Add a time, like: Gym 3 pm. Only you get pinged."
# In the box, not on the card (owner 2026-12-21).
CLEARS = "-# 🕓 Goals clear at 4 AM your time. Next time, you can bring back the unfinished ones."
SOME_PLACEHOLDER = "Or pick only some…"
LEFT = "**↪️ You have {goals} left from before:**"
# Their own finish time for the day (owner 2026-12-28), with the same 🔴 that shows up on who-checked-in.
BY_LABEL = "🔴 Finish by (optional)"
BY_HELP = "One deadline for all your goals. Not done by then? You get 🔴 in who-checked-in. Empty = 4 AM."
BY_PLACEHOLDER = "Example: 5 pm. You can't change it later."
BY_SET = "🔴 **Finish by {at}** is set for today."
BY_LINE = "-# 🔴 Finish by <t:{at}:t>"
BY_PASSED = "-# 🔴 Your finish time (<t:{at}:t>) passed. Finish them all for 💯!"
BY_LOCKED = "-# 🔴 Your finish time already passed, so it stays. Finish them all for 💯!"
BY_KEPT = "-# 🔴 Your finish time stays the same. It can't be changed once it's set."
BY_LATE = "-# 🔴 That finish time isn't left today, so I didn't change it."
BY_UNREAD = "-# 🔴 I couldn't read that finish time. Tap **📝 Add** and try one like: 5 pm"
RINGS_AFTER = "-# ⏰ Rings after your finish time: {what}"
LIST_PLACEHOLDER = "Examples:\nLaundry 3 pm\nDishes in 30 min\nGym 📷"
# Only for lists opened before 2026-12-20: the ❔ button is gone, its examples looked like someone's goals (owner).
TIMES = ("❔ **Examples of how to add a time (or add none):**\n"
         "`Laundry 3 pm` · `Laundry 15:30`\n"
         "`Dishes in 30 min` · `Dishes in 1h 30m`\n"
         "`Emails by 5` · `Emails before noon`\n"
         "`Plan this afternoon` · `Read tonight`")
FULL = f"You already have {MAX_GOALS} goals open. Finish a few first. 🙂"
SOME_LEFT_OUT = "-# {n} didn't fit ({max} at a time)."
NO_TIMER = "-# No timer (that time isn't left today): {what}"
NO_WHAT = "Tell me what the goal is. 🙂"
DONE_PLACEHOLDER = "✅ Tick what you finished…"
REMOVE_PLACEHOLDER = "🗑️ Remove a goal…"
OWED = "📷 Needs its photo first"
PHOTO_FIRST = "📷 **{what}** needs its photo first. Tap **📷 Add photos** below and it's checked off."
NOT_YOURS = "Those goals belong to someone else. 🙂"
NOT_ON = "You're not on the card yet. Tap **🎯 Add your goals and join**. 🙂"
CLOSED = "You finished your day. 🏁 See you tomorrow!"
GONE = "That card is finished. Tap **🎯 Add your goals and join** to start a new one."
FINISH_ASK = "Done for today with **{done}/{n}**? Your list closes until tomorrow."
SPRINT_ASK = "⏱️ How long?"
SPRINT_IN = "⏱️ You're in! Ends <t:{end}:R>."
SPRINT_LEFT = "⏱️ You left the sprint."
SPRINT_STOPPED = "⏱️ Sprint stopped."
SPRINT_OVER = "That sprint is over. Tap **⏱️ Sprint** for a new one. 🙂"


# ------------------------------------------------------------------ helpers


async def _today(bot: MomentumBot, interaction) -> tuple[QuickCard | None, object]:
    gid, uid = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id
    zone = await qb.zone_of(bot, gid, uid)
    return await bot.repos.quick_cards.for_day(gid, uid, day_of(bot.clock.now(), zone)), zone


async def _yesterdays(bot: MomentumBot, gid: int, uid: int, day, card: QuickCard | None) -> QuickCard | None:
    """Their last card with goals left open, if they weren't brought back yet."""
    if card is not None and card.carried:
        return None
    prev = await bot.repos.quick_cards.latest_before(gid, uid, day)
    recent = prev is not None and prev.local_date >= day - timedelta(days=KEEP_UNFINISHED_DAYS)
    return prev if recent and prev.open_goals else None


async def _own_card(bot, interaction, args) -> QuickCard:
    card = await bot.repos.quick_cards.get(int(args[0]))
    if card is None or card.deleted_at:
        raise UserFacingError(NOT_ON)
    if card.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOURS)
    if card.summary_at:
        raise UserFacingError(CLOSED)
    return card


async def _open_board(bot, args):
    board = await bot.repos.quick_boards.get(int(args[0]))
    if board is None or board.closed_at is not None:
        raise UserFacingError(GONE)
    return board


async def _on_board(bot, interaction, board) -> QuickCard:
    mine = next((p for p in await qb.people_on(bot, board) if p.user_id == interaction.user.id), None)
    if mine is None:
        raise UserFacingError(NOT_ON)
    return mine


def _goal_line(g: QuickGoal, now_ts: float, today: bool = True) -> str:
    cam = " 📷" if g.photo else "" if not g.owed else " · 📷 photo coming" if today and not g.done else " · 📷 no photo"
    if g.done:
        return f"✅ ~~{g.what}~~{cam}"
    if g.due is None:
        return f"⬜ {g.what}{cam}"
    return f"{'⏰' if g.due <= now_ts else '⬜'} {g.what} · <t:{g.due}:t>{cam}"


def my_goals(bot: MomentumBot, card: QuickCard, prev: QuickCard | None) -> dict:
    """The private list: {embed, view}."""
    now_ts = bot.clock.now().timestamp()
    lines = [f"-# ✅ Earlier today: {card.earlier_done}"] if card.earlier_done else []
    lines += [_goal_line(g, now_ts) for g in card.shown]
    if card.finish_by and card.summary_at is None and not card.all_done:
        lines += ["", (BY_LINE if now_ts < card.finish_by else BY_PASSED).format(at=card.finish_by)]
    v = c.view()
    if card.summary_at is None:
        opts = [(g.what, str(g.id), OWED if g.owed and not g.done else "") for g in card.shown]
        c.select(v, c.cid("qg", "tick", card.id), opts, placeholder=DONE_PLACEHOLDER, multi=True, row=0,
                 defaults=[str(g.id) for g in card.shown if g.done])
        c.select(v, c.cid("qg", "rm", card.id), opts, placeholder=REMOVE_PLACEHOLDER, row=1)
        c.button(v, "Add", c.cid("qg", "more"), emoji="📝", row=2)     # ➕ is black on black in Discord's dark theme
        if prev is not None:
            c.button(v, f"Bring back {len(prev.open_goals)}", c.cid("qg", "carry", prev.id), emoji="↪️", row=3)
        if not card.all_done and card.goals:
            c.button(v, "Done for today", c.cid("qg", "fin", card.id), emoji="🏁", row=2)
        if card.shown:
            c.button(v, quick_photos.ADD, c.cid("qg", "ph", card.id), emoji="📷", row=3)
    # at most 3 short buttons per row: a phone cuts longer rows off ("Ti…", owner 2026-12-20)
    c.button(v, "Pings", c.cid("qg", "ping"), emoji="🔕", row=3)
    e = discord.Embed(title="✅ My goals", description="\n".join(lines) or "_No goals yet._", color=qb.COLOR_OPEN)
    return {"embed": e, "view": v}


async def _show(bot, interaction, card: QuickCard, note: str | None = None) -> None:
    """Update the member's private list in place."""
    prev = await _yesterdays(bot, card.guild_id, card.user_id, card.local_date, card)
    await interaction.edit_original_response(content=note, **my_goals(bot, card, prev))


async def _changed(bot: MomentumBot, card: QuickCard, channel_id: int):
    now = bot.clock.now()
    card.active_at = now.isoformat()
    card.finished_at = (card.finished_at or now.isoformat()) if card.all_done else None
    await bot.repos.quick_cards.save(card, now)
    return await qb.place(bot, card, channel_id)


def _by_text(card: QuickCard | None, zone) -> str:
    """Their finish time as they'd type it: "5 PM"."""
    if card is None or not card.finish_by:
        return ""
    return f"{datetime.fromtimestamp(card.finish_by, zone):%I:%M %p}".lstrip("0").replace(":00", "")


def _set_finish(card: QuickCard, raw: str | None, now: datetime, zone, fresh: bool) -> str | None:
    """🔴 Finish by, from the form; returns a note when it couldn't be used. Once it has passed it stays, unless
    everything was done and these goals are ``fresh``: they'd be red the moment they're added. Before that it can only
    be fixed for a few minutes (owner 2026-12-30: "that's the point of this")."""
    same = raw is None or raw.strip() == _by_text(card, zone)   # None: the form didn't ask, it's locked
    passed = card.finish_by is not None and now.timestamp() >= card.finish_by
    if passed and fresh:
        card.finish_by = card.finish_set_at = None
        passed = False
    if same:
        return None
    raw = raw.strip()
    if passed:
        return BY_LOCKED
    if card.finish_locked(now.timestamp()):
        return BY_KEPT
    if not raw:
        card.finish_by = card.finish_set_at = None
        return None
    item = read_time(raw, now, zone)
    if item is None:
        return BY_UNREAD
    if item.due is None:
        return BY_LATE
    if card.finish_by is None:                                # fixing it doesn't start the minutes again
        card.finish_set_at = int(now.timestamp())
    card.finish_by = int(item.due.timestamp())
    return None


async def _open_form(bot, interaction, custom_id: str) -> None:
    card, zone = await _today(bot, interaction)
    now = bot.clock.now().timestamp()
    locked = card is not None and card.finish_locked(now) and not (card.all_done and now >= card.finish_by)
    await interaction.response.send_modal(_form(custom_id, by=_by_text(card, zone), locked=locked,
                                                need_goal=locked or card is None or not card.goals))


def _form(custom_id: str, by: str = "", need_goal: bool = True, locked: bool = False) -> discord.ui.Modal:
    m = c.modal(ADD_TITLE, custom_id, [])
    m.add_item(discord.ui.Label(text=LIST_LABEL, description=LIST_HELP, component=discord.ui.TextInput(
        custom_id="list", placeholder=LIST_PLACEHOLDER, max_length=2000, style=discord.TextStyle.paragraph,
        required=need_goal)))                                 # with goals already: they can change only the time
    if locked:
        m.add_item(discord.ui.TextDisplay(BY_SET.format(at=by)))
    else:
        m.add_item(discord.ui.Label(text=BY_LABEL, description=BY_HELP, component=discord.ui.TextInput(
            custom_id="by", placeholder=BY_PLACEHOLDER, default=by or None, max_length=20, required=False)))
    m.add_item(discord.ui.TextDisplay(CLEARS))
    return m


# ------------------------------------------------------------------ join and add


@route("qg", "new")
async def open_new(bot, interaction, args) -> None:
    """The form; with goals left from before, first the offer to bring them back (owner 2026-12-29: ✅ My goals isn't
    on the card until someone joins, so there was no way to find them)."""
    card, zone = await _today(bot, interaction)
    if card is None or not card.goals:
        prev = await _yesterdays(bot, interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id,
                                 day_of(bot.clock.now(), zone), card)
        if prev is not None:
            left = prev.open_goals
            lines = [LEFT.format(goals="1 goal" if len(left) == 1 else f"{len(left)} goals"),
                     *[f"⬜ {g.what}" for g in left[:MAX_GOALS]]]
            v = c.view()
            many = len(left) > 1
            c.button(v, f"Bring back {'all ' if many else ''}{len(left)}", c.cid("qg", "carry", prev.id), emoji="↪️",
                     style=discord.ButtonStyle.success, row=0)
            c.button(v, "Add new goals", c.cid("qg", "more"), emoji="📝", row=0)
            if many:
                c.select(v, c.cid("qg", "some", prev.id), [(g.what, str(g.id), "") for g in left[:MAX_GOALS]],
                         placeholder=SOME_PLACEHOLDER, multi=True, row=1)
            await interaction.response.send_message(embed=discord.Embed(
                description=truncate("\n".join(lines), EMBED_DESCRIPTION_MAX), color=qb.COLOR_OPEN), view=v, ephemeral=True)
            return
    await _open_form(bot, interaction, c.cid("qg", "newm"))


@route("qg", "add")          # ➕ on the cards from before 2026-12-20
async def open_add(bot, interaction, args) -> None:
    await open_new(bot, interaction, args)


@route("qg", "more")         # ➕ in the private list
async def open_more(bot, interaction, args) -> None:
    await _open_form(bot, interaction, c.cid("qg", "morem"))


async def _add(bot, interaction) -> tuple[QuickCard, str | None]:
    gid, uid, now = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id, bot.clock.now()
    v = c.modal_values(interaction)
    async with bot.quick_lock:
        card, zone = await _today(bot, interaction)
        items, raw = read_list(v.get("list", ""), now, zone), v.get("by")
        if not items and (raw is None or card is None or not card.goals):
            raise UserFacingError(NO_WHAT)
        if card is None:
            name = getattr(interaction.user, "display_name", None) or "Member"
            card = await bot.repos.quick_cards.create(gid, uid, day_of(now, zone), name, now)
        if card.summary_at:
            raise UserFacingError(CLOSED)
        by_note = _set_finish(card, raw, now, zone, fresh=bool(items) and card.all_done)
        rnd = card.round
        if items and len(card.shown) >= MAX_GOALS:
            if not card.all_done:
                raise UserFacingError(FULL)
            rnd += 1                                          # a full list, all done: a fresh one
        room = MAX_GOALS - sum(g.round == rnd for g in card.goals)
        for i in items[:room]:
            card.goals.append(QuickGoal(card.next_id(), i.what, int(i.due.timestamp()) if i.due else None, round=rnd,
                                        coming=i.photo))
        await _changed(bot, card, interaction.channel_id)
        await qb.queue_soon(bot, card)
    notes = [NO_TIMER.format(what=i.what) for i in items[:room] if i.late]
    if len(items) > room:
        notes.append(SOME_LEFT_OUT.format(n=len(items) - room, max=MAX_GOALS))
    if by_note:
        notes.append(by_note)
    after = [g.what for g in card.open_goals if g.due and card.finish_by and g.due > card.finish_by]
    if after:                                                 # still rings: just so they know
        notes.append(RINGS_AFTER.format(what=", ".join(after)[:300]))
    return card, "\n".join(notes)[:1900] or None


@route("qg", "newm")
async def submit(bot, interaction, args) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    card, note = await _add(bot, interaction)
    prev = await _yesterdays(bot, card.guild_id, card.user_id, card.local_date, card)
    await interaction.followup.send(note, ephemeral=True, **my_goals(bot, card, prev))


@route("qg", "morem")
async def submit_more(bot, interaction, args) -> None:
    await interaction.response.defer()
    card, note = await _add(bot, interaction)
    await _show(bot, interaction, card, note)


@route("qg", "carry")
async def carry(bot, interaction, args) -> None:
    """Yesterday's unfinished goals come along (without their old times)."""
    await _bring_back(bot, interaction, args)


@route("qg", "some")
async def carry_some(bot, interaction, args) -> None:
    """Only the ones they picked (owner 2026-12-29); the others are let go."""
    picked = set(c.select_values(interaction))
    if not picked:                                            # opened and closed without a pick
        await interaction.response.defer()
        return
    await _bring_back(bot, interaction, args, picked)


async def _bring_back(bot, interaction, args, only: set[str] | None = None) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        now = bot.clock.now()
        prev = await bot.repos.quick_cards.get(int(args[0]))
        if prev is None or prev.user_id != interaction.user.id:
            raise UserFacingError(NOT_YOURS)
        card, zone = await _today(bot, interaction)
        if card is None:
            name = getattr(interaction.user, "display_name", None) or "Member"
            card = await bot.repos.quick_cards.create(prev.guild_id, prev.user_id, day_of(now, zone), name, now)
        if card.summary_at:
            raise UserFacingError(CLOSED)
        if not card.carried and prev.id != card.id:
            have = {g.what for g in card.goals}
            room = MAX_GOALS - len(card.shown)
            for g in [g for g in prev.open_goals if g.what not in have and (only is None or str(g.id) in only)][:room]:
                card.goals.append(QuickGoal(card.next_id(), g.what, round=card.round, coming=g.coming))
            card.carried = True
            await _changed(bot, card, interaction.channel_id)
    await _show(bot, interaction, card)


# ------------------------------------------------------------------ my goals


@route("qg", "my")
async def open_mine(bot, interaction, args) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    async with bot.quick_lock:
        card, zone = await _today(bot, interaction)
        now = bot.clock.now()
        prev = await _yesterdays(bot, interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id,
                                 day_of(now, zone), card)
        if card is not None and card.goals:
            card.active_at = now.isoformat()                  # they're here: not faded any more
            await bot.repos.quick_cards.save(card, now)
            board = await bot.repos.quick_boards.get(card.board_id)
            if board is not None and board.closed_at is None:
                await qb.refresh(bot, board)
    if card is not None and card.goals:
        await interaction.followup.send(CLOSED if card.summary_at else None, ephemeral=True,
                                        **my_goals(bot, card, prev))
        return
    v = c.view()
    if prev is not None:
        c.button(v, f"Bring back {len(prev.open_goals)}", c.cid("qg", "carry", prev.id), emoji="↪️")
    c.button(v, "Pings", c.cid("qg", "ping"), emoji="🔕")
    await interaction.followup.send(NOT_ON, view=v, ephemeral=True)


@route("qg", "done")         # buttons on the cards from before 2026-12-20
async def open_old(bot, interaction, args) -> None:
    await _own_card(bot, interaction, args)
    await open_mine(bot, interaction, [])


@route("qg", "times")
async def times(bot, interaction, args) -> None:
    await reply(interaction, TIMES)


@route("qg", "tick")
async def tick(bot, interaction, args) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        card = await _own_card(bot, interaction, args)
        chosen, missing = {int(x) for x in c.select_values(interaction)}, []
        for g in card.shown:         # earlier rounds stay done
            if g.id in chosen and g.owed and not g.done:
                missing.append(g.what)                        # photo proof: no photo, no check mark
            else:
                g.done = g.id in chosen
        await _changed(bot, card, interaction.channel_id)
    await _show(bot, interaction, card, PHOTO_FIRST.format(what=", ".join(missing)[:1500]) if missing else None)


@route("qg", "rm")
async def remove(bot, interaction, args) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        card = await _own_card(bot, interaction, args)
        chosen = {int(x) for x in c.select_values(interaction)}
        for g in card.goals:
            if g.id in chosen and g.photo:
                quick_photos.drop(bot, card, g)
        card.goals = [g for g in card.goals if g.id not in chosen]
        await _changed(bot, card, interaction.channel_id)
    await _show(bot, interaction, card)


@route("qg", "fin")
async def finish_ask(bot, interaction, args) -> None:
    """Done for the day with goals left: confirm first (a mis-tap can't be undone)."""
    card = await _own_card(bot, interaction, args)
    v = c.view()
    c.button(v, "Yes, I'm done", c.cid("qg", "fiy", card.id), style=discord.ButtonStyle.primary, emoji="🏁")
    await reply(interaction, FINISH_ASK.format(done=card.done_count, n=len(card.goals)), view=v)


@route("qg", "fiy")
async def finish(bot, interaction, args) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        card = await _own_card(bot, interaction, args)
        card.summary_at = bot.clock.now().isoformat()
        await _changed(bot, card, interaction.channel_id)
    await interaction.edit_original_response(content=CLOSED, view=None)


# ------------------------------------------------------------------ see goals


@route("qg", "see")
async def see(bot, interaction, args) -> None:
    board = await bot.repos.quick_boards.get(int(args[0]))
    if board is None:
        raise UserFacingError(GONE)
    now, blocks = bot.clock.now(), []
    if board.closed_at is None:
        people = await qb.people_on(bot, board)
    else:                                                     # finished: what everyone got done
        people = [p for p in await bot.repos.quick_cards.on_board(board.id) if p.done_count]
    if not people:
        raise UserFacingError(GONE)
    for p in people:
        lines = [f"**{discord.utils.escape_markdown(p.name)}** · {p.done_count}/{len(p.goals)}"
                 f"{' 🎉' if p.all_done else ''}"]
        goals = p.goals if board.closed_at is None else [g for g in p.goals if g.done or g.owed]
        first = sorted(goals, key=lambda g: (g.done, not (g.photo or g.coming), -g.id))[:SEE_MAX]     # open, 📷, newest
        today = day_of(now, await qb.zone_of(bot, p.guild_id, p.user_id)) == p.local_date     # else it's not coming
        lines += [_goal_line(g, now.timestamp(), today) for g in goals if g in first]
        if len(goals) > len(first):
            lines.append(f"-# + {len(goals) - len(first)} more")
        blocks.append("\n".join(lines))
    text = ""
    for b in blocks:                                          # whole people only, within Discord's 4096
        if len(text) + len(b) > 4000:
            break
        text += b + "\n\n"
    v = quick_photos.see_buttons(board.id, people)
    await interaction.response.send_message(embed=discord.Embed(description=text.strip(), color=qb.COLOR_OPEN),
                                            ephemeral=True, **({"view": v} if v else {}))


# ------------------------------------------------------------------ sprints


@route("qg", "sp")
async def sprint(bot, interaction, args) -> None:
    board = await _open_board(bot, args)
    uid = interaction.user.id
    await _on_board(bot, interaction, board)
    v = c.view()
    if not board.sprinting:
        for m in qb.SPRINTS:
            c.button(v, f"{m} min", c.cid("qg", "spgo", board.id, m))
        await reply(interaction, SPRINT_ASK, view=v)
        return
    if not board.in_sprint(uid):
        await interaction.response.defer(ephemeral=True, thinking=True)
        board = await _join_sprint(bot, interaction, args)
    c.button(v, "Leave", c.cid("qg", "spout", board.id))
    if board.sprint.by == uid:
        c.button(v, "Stop for everyone", c.cid("qg", "spstop", board.id), emoji="⏹️")
    await reply(interaction, SPRINT_IN.format(end=board.sprint.end), view=v)


async def _touch(bot, interaction, board) -> None:
    card = await _on_board(bot, interaction, board)
    card.active_at = bot.clock.now().isoformat()
    await bot.repos.quick_cards.save(card, bot.clock.now())


async def _join_sprint(bot, interaction, args, minutes: int | None = None):
    """Join the running sprint; with ``minutes``, start one when none is running."""
    async with bot.quick_lock:
        board = await _open_board(bot, args)
        await _touch(bot, interaction, board)
        uid = interaction.user.id
        if not board.sprinting:
            if minutes not in qb.SPRINTS:
                raise UserFacingError(SPRINT_OVER)
            await qb.start_sprint(bot, board, uid, minutes)
        elif uid not in board.sprint.members:
            board.sprint.members.append(uid)
            await bot.repos.quick_boards.save(board)
            await qb.refresh(bot, board)
        return board


@route("qg", "spgo")
async def sprint_go(bot, interaction, args) -> None:
    await interaction.response.defer()
    board = await _join_sprint(bot, interaction, args, int(args[1]))
    await interaction.edit_original_response(content=SPRINT_IN.format(end=board.sprint.end), view=None)


@route("qg", "spout")
async def sprint_leave(bot, interaction, args) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        board = await _open_board(bot, args)
        if board.in_sprint(interaction.user.id):
            board.sprint.members.remove(interaction.user.id)
            await bot.repos.quick_boards.save(board)
            if board.sprint.members:
                await qb.refresh(bot, board)
            else:                                             # nobody left in it: it's over
                await qb.end_sprint(bot, board, ring=False)
    await interaction.edit_original_response(content=SPRINT_LEFT, view=None)


@route("qg", "spstop")
async def sprint_stop(bot, interaction, args) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        board = await _open_board(bot, args)
        if not board.sprinting or board.sprint.by != interaction.user.id:
            raise UserFacingError(SPRINT_OVER)
        await qb.end_sprint(bot, board, ring=False)
    await interaction.edit_original_response(content=SPRINT_STOPPED, view=None)


async def _answered(bot, interaction, args) -> None:
    """Again or Done tapped: once everyone who was pinged has answered, the message goes (else after 15 minutes)."""
    async with bot.quick_lock:
        board = await bot.repos.quick_boards.get(int(args[0]))
        s = board.sprint if board else None
        if s is None or interaction.user.id not in s.wait:
            return
        s.wait.remove(interaction.user.id)
        await bot.repos.quick_boards.save(board)
        if not s.wait:
            try:
                await interaction.message.delete()
            except discord.HTTPException:
                pass


@route("qg", "spag")
async def sprint_again(bot, interaction, args) -> None:
    """Another round of the same length: the first tap starts it, the others join it."""
    await interaction.response.defer()
    board = await _open_board(bot, args)
    s = board.sprint
    if s is None:
        raise UserFacingError(SPRINT_OVER)
    wait = [u for u in s.wait if u != interaction.user.id]
    board = await _join_sprint(bot, interaction, args, s.minutes)
    async with bot.quick_lock:
        board = await _open_board(bot, args)
        board.sprint.wait = wait                              # the new sprint remembers who hasn't answered yet
        await bot.repos.quick_boards.save(board)
        if not wait:
            try:
                await interaction.message.delete()
            except discord.HTTPException:
                pass
    await reply(interaction, SPRINT_IN.format(end=board.sprint.end))


@route("qg", "spdn")
async def sprint_done(bot, interaction, args) -> None:
    await interaction.response.defer()
    await _answered(bot, interaction, args)


# ------------------------------------------------------------------ cleanup


async def sweep(bot: MomentumBot) -> int:
    """Unfinished goals are forgotten 3 days later (and their card from before 2026-12-20, if there is one)."""
    now, removed = bot.clock.now(), 0
    async with bot.quick_lock:
        for card in await bot.repos.quick_cards.stale_unfinished((now - timedelta(days=KEEP_UNFINISHED_DAYS)).date()):
            if card.channel_id and card.message_id:
                try:
                    await (await qb.channel_of(bot, card.channel_id)).get_partial_message(card.message_id).delete()
                except (discord.NotFound, KeyError):
                    pass
                except discord.HTTPException as exc:
                    log.info("Old quick card %s not deleted: %s", card.id, exc)
                    continue
            card.deleted_at = now.isoformat()
            await bot.repos.quick_cards.save(card, now)
            removed += 1
    return removed
