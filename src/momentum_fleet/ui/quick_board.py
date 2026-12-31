"""The shared quick-goals card (owner request 2026-12-20): body doubling with as little text as possible.

* One card for up to MAX_PEOPLE members: a bar and a count each, gold with 🎉 when they're done, 🟢 when they're online
  (looked up every 5 minutes, only with the ``online_dots`` feature), small and gray after an hour without activity.
* It's edited in place, silently. It's posted again at the bottom only when someone joins; that post pings ⚡ Crew
  pings once per member per day. It's posted with the name and picture of who started it, or "Liz + Soleil" and the
  boat logo. All text lives inside the card (owner 2026-12-20): above it there's only who started or joined + the ping
  itself, because Discord doesn't ring for a mention inside a card, and it goes away after a few minutes.
* ⏱️ Sprint: one at a time, 10/20/30 minutes. Only the members who joined it are pinged at the end, with Again / Done.
* When a goal's time is up its owner is pinged; goals due within a few minutes of each other ring once, and during a
  sprint they wait for its end. These pings delete themselves after 15 minutes.
* When everyone is done the card becomes one line ("🎉 4 of you finished 15 goals · 2 hours ago") with 👀 See goals, and a
  start card without anyone's name goes below it: "Anyone can join" (owner 2026-12-21: a new person thought the buttons
  under other people's names weren't for them). A member's day ends at 4 AM their time: unfinished goals drop off quietly
  and nothing is posted (so the channel doesn't light up at night); then the one line carries the start button itself.

Everything that changes a card runs under ``bot.quick_lock``; the functions here expect the caller to hold it.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import discord

from ..db.repos.quick_boards import REPOST, QuickBoard, Sprint
from ..db.repos.quick_cards import QuickCard
from ..domain.quick_list import day_of
from ..domain.themes import EMPTY_SQUARE
from ..render.layout import AVATARS, NAMES
from ..texts.reminders import INVITE, PANEL
from . import as_member, crew_pings, notify
from . import components as c
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

MAX_PEOPLE = 6
CELLS, SPRINT_CELLS = 5, 10
SPRINTS = (10, 20, 30)
QUIET_AFTER = timedelta(hours=1)
LINE_FOR = timedelta(minutes=5)          # how long "Soleil joined" and the ping stay
CREW_LOGO = Path(__file__).resolve().parent.parent / "assets" / "crew_round.png"   # on top when 2 or more work
DOTS_EVERY = timedelta(minutes=5)
BUNDLE = timedelta(minutes=3)            # goals due this close together ring once
TOO_LATE = timedelta(hours=1)            # after an outage: don't ring for something long past
PING_MINUTES = 15
BANNER = "quick_join.png"                # the bright "What are you doing today?" above the way in (owner 2026-12-29)
BANNER_FILE = Path(__file__).resolve().parent.parent / "assets" / BANNER
COLOR_OPEN, COLOR_SPRINT = 0xF0B232, 0x5865F2

# No weekday anywhere: the crew lives in many time zones (owner 2026-12-21). "8 hours ago" is right for everyone.
TITLE = "🎯 Working together"
TITLE_ALONE = "🎯 Quick goals"
STARTED = "⚡ **{name}** started quick goals 👀"
STARTED_NAMED = "⚡ Started quick goals, join in! 👀"      # their name is already on top
JOINED = "🤝 **{name}** joined 👀"
CLOSED_MANY = "🎉 **{people} of you finished {goals} goals** · {when}"
CLOSED_ONE = "🎉 **{name}** finished {goals} goal{s} · {when}"
DUE_PING = "⏰ <@{uid}> · {what}"
SOON = timedelta(minutes=30)             # the private reminder before 🔴 Finish by (owner 2026-12-30)
SOON_PING = "⏰ **{n} quick goal{s} left.** You have until <t:{at}:t>.{where}"
TIME_UP = "⏱️ Time's up! {who}"


async def channel_of(bot: MomentumBot, channel_id: int) -> Any:
    return bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)


async def zone_of(bot: MomentumBot, guild_id: int, user_id: int):
    from .reminder_ui import _member_zone
    return await _member_zone(bot, guild_id, user_id)


# ------------------------------------------------------------------ what it looks like


def finished(card: QuickCard) -> bool:
    return card.all_done or bool(card.summary_at)


def online(bot: MomentumBot, guild_id: int, user_id: int) -> bool:
    """From the last look (every 5 minutes), so someone who steps away still feels there for a bit."""
    now = bot.clock.now()
    if bot.quick_dots_at is None or not bot.quick_dots_at <= now < bot.quick_dots_at + DOTS_EVERY:
        bot.quick_dots, bot.quick_dots_at = {}, now
    if user_id not in bot.quick_dots:
        guild = bot.get_guild(guild_id)
        m = guild.get_member(user_id) if guild else None
        bot.quick_dots[user_id] = m is not None and m.status != discord.Status.offline
    return bot.quick_dots[user_id]


def bar(done: int, total: int) -> str:
    full = total > 0 and done >= total
    k = CELLS if full else max(done * CELLS // total, 1 if done else 0) if total else 0
    return ("🟨" if full else "🟩") * k + EMPTY_SQUARE * (CELLS - k)


def _photos(people: list[QuickCard]) -> str:
    """How many photos, or "0/1" with photo proof: at a glance, who still owes a picture (owner 2026-12-21)."""
    goals = [g for p in people for g in p.goals if g.photo or g.coming]
    n = sum(g.photo for g in goals)
    return f" · 📷 {n}/{len(goals)}" if any(g.coming for g in goals) else f" · 📷 {n}" if n else ""


def _row(bot: MomentumBot, board: QuickBoard, card: QuickCard, now: datetime) -> str:
    done, total = card.done_count, len(card.goals)
    sprint = board.in_sprint(card.user_id)
    mark = " 🎉" if card.all_done else " 🏁" if card.summary_at else ""
    dot = ""
    if bot.cfg.online_dots:
        dot = "🟢 " if online(bot, card.guild_id, card.user_id) else "⚫ "
    text = f"{dot}{bar(done, total)} **{discord.utils.escape_markdown(card.name)}** · {done}/{total}{mark}{_photos([card])}"
    seen = datetime.fromisoformat(card.active_at) if card.active_at else now
    if not finished(card) and not sprint and now - seen >= QUIET_AFTER:
        return f"-# {text}"                                   # quiet for a while: small and gray, nobody is pinged
    return text + (" ⏱️" if sprint else "")


def embed(bot: MomentumBot, board: QuickBoard, people: list[QuickCard], now: datetime) -> discord.Embed:
    lines = []
    if board.sprinting:
        s = board.sprint
        left = max(s.end - int(now.timestamp()), 0)
        k = min(SPRINT_CELLS, -(-left * SPRINT_CELLS // (s.minutes * 60)))
        lines += [f"⏱️ {'🟦' * k}{EMPTY_SQUARE * (SPRINT_CELLS - k)} <t:{s.end}:R>", ""]
    lines += [*(_row(bot, board, p, now) for p in people), f"-# {INVITE}"]
    title = TITLE if len(people) > 1 else TITLE_ALONE
    return discord.Embed(title=title, description="\n".join(lines),
                         color=COLOR_SPRINT if board.sprinting else COLOR_OPEN)


def view(board: QuickBoard) -> discord.ui.View:
    from .reminder_ui import start_button
    v = c.view(timeout=None)
    start_button(v)
    c.button(v, "My goals", c.cid("qg", "my"), style=discord.ButtonStyle.success, emoji="✅", row=1)
    c.button(v, "Join sprint" if board.sprinting else "Sprint", c.cid("qg", "sp", board.id), emoji="⏱️", row=1,
             style=discord.ButtonStyle.primary if board.sprinting else discord.ButtonStyle.secondary)
    c.button(v, "See goals", c.cid("qg", "see", board.id), emoji="👀", row=1)
    return v


async def people_on(bot: MomentumBot, board: QuickBoard) -> list[QuickCard]:
    return [p for p in await bot.repos.quick_cards.on_board(board.id) if not p.dropped and p.goals]


def _line(board: QuickBoard, now: datetime) -> str | None:
    """Who started or joined, and the crew ping, for the first few minutes. It's above the card because a phone's
    notification doesn't show what's inside one (owner 2026-12-20)."""
    if not board.line or not board.posted_at or now - datetime.fromisoformat(board.posted_at) >= LINE_FOR:
        return None
    return board.line


def heading(people: list[QuickCard]) -> tuple[str, str | None]:
    """(name, picture) the card is posted with (owner 2026-12-20, "more human"): one person's own, or "Liz + Soleil" /
    "Liz + 2 more" with the crew's boat logo (no picture here = the webhook's own)."""
    names = [NAMES.get(p.user_id) or p.name for p in people]
    if len(people) == 1:
        return names[0], AVATARS.get(people[0].user_id)
    if len(people) == 2 and len(both := " + ".join(names)) <= 80:
        return both, None
    return (f"{names[0][:60]} + {len(people) - 1} more", None) if people else ("", None)


def result_embed(board: QuickBoard) -> discord.Embed:
    text = f"{board.summary}\n{INVITE}" if board.summary and board.buttons else board.summary or PANEL
    return with_banner(discord.Embed(description=text, color=COLOR_OPEN)) if board.buttons \
        else discord.Embed(description=text, color=COLOR_OPEN)


def with_banner(e: discord.Embed) -> discord.Embed:
    """Discord can't make a button bigger, so a bright picture points at it. Only while nobody has joined."""
    return e.set_image(url=f"attachment://{BANNER}")


def banner_file() -> discord.File:
    return discord.File(BANNER_FILE, BANNER, description="What are you doing today? Tap the button below and join us")


def _result(board: QuickBoard) -> dict[str, Any]:
    """The finished card's one line; the banner comes and goes with the start button (only one at a time)."""
    return {"embed": result_embed(board), "view": result_view(board),
            "attachments": [banner_file()] if board.buttons else []}


def _state(line: str | None, e: discord.Embed, board: QuickBoard) -> str:
    return f"{line or ''}|{e.title}|{e.description}|{board.sprinting}"


# ------------------------------------------------------------------ posting and updating


async def _delete(bot: MomentumBot, channel_id: int | None, message_id: int | None) -> None:
    if channel_id and message_id:
        try:
            channel = await channel_of(bot, channel_id)
            try:
                gone = await as_member.delete(bot, channel, bot.cfg.guild.guild_id, message_id)
            except discord.NotFound:
                gone = False                                  # the post or its webhook: try as the bot
            if not gone:
                await channel.get_partial_message(message_id).delete()
        except (discord.HTTPException, KeyError):
            pass                                              # already gone


async def _edit(bot: MomentumBot, board: QuickBoard, **kw: Any) -> None:
    """Edit the card, whoever it's posted as. KeyError or NotFound when it can't be edited any more."""
    if not await as_member.edit(bot, await channel_of(bot, board.channel_id), board.guild_id, board.message_id, **kw):
        raise KeyError(board.message_id)                      # its webhook was deleted


async def post(bot: MomentumBot, board: QuickBoard, line: str = "", *, named_line: str = "",
               ping: bool = False) -> None:
    """Put the card at the bottom of the channel, under the names of the people on it (as the bot when Discord says
    no; ``named_line`` replaces ``line`` when a name is on top). With ``ping`` the crew role rings, else it's silent."""
    now = bot.clock.now()
    tag, mentions = crew_pings.tag(bot, board.guild_id) if ping else ("", NO_MENTIONS)
    board.line, board.posted_at = (named_line or line) + tag if line else "", now.isoformat()
    old, channel = board.message_id, await channel_of(bot, board.channel_id)
    people = await people_on(bot, board)
    name, picture = heading(people)
    if picture is None and name:
        await as_member.default_picture(bot, channel, CREW_LOGO.read_bytes())
    e, shown = embed(bot, board, people, now), _line(board, now)
    kw = {"embed": e, "view": view(board), "silent": not ping, "allowed_mentions": mentions}
    msg = await as_member.send_named(bot, channel, board.guild_id, name, picture, content=shown, **kw)
    if msg is None:
        board.line = line + tag if line else ""
        shown = _line(board, now)
        msg = await channel.send(shown, **kw)
    board.message_id, board.render_state = msg.id, _state(shown, e, board)
    await bot.repos.quick_boards.save(board)
    await _delete(bot, board.channel_id, old)
    if any(p.all_done for p in people):
        await _clap(bot, board)


async def _clap(bot: MomentumBot, board: QuickBoard) -> None:
    """Someone finished: a 👏 under the card, so a cheer is one tap (reactions never ping)."""
    try:
        await (await channel_of(bot, board.channel_id)).get_partial_message(board.message_id).add_reaction("👏")
    except (discord.HTTPException, KeyError) as exc:
        log.info("Quick board %s: no 👏: %s", board.id, exc)


async def refresh(bot: MomentumBot, board: QuickBoard, *, quiet: bool = False) -> None:
    """Show the current state: close the card when everyone is done, else edit it (only when something changed)."""
    now = bot.clock.now()
    people = await people_on(bot, board)
    if not board.sprinting and all(finished(p) for p in people):
        if board.render_state == REPOST:
            await _delete(bot, board.channel_id, board.message_id)
            board.message_id = None
        await _close(bot, board, quiet=quiet)
        return
    if board.render_state == REPOST:                          # someone deleted their data: their name leaves the top
        await post(bot, board)
        return
    e, shown = embed(bot, board, people, now), _line(board, now)
    state = _state(shown, e, board)
    if state == board.render_state:
        return
    try:
        await _edit(bot, board, content=shown, embed=e, view=view(board), allowed_mentions=NO_MENTIONS)
    except (discord.NotFound, KeyError):                      # someone deleted it: put it back, silently
        board.message_id = None
        await post(bot, board)
        return
    except discord.HTTPException as exc:
        log.info("Quick board %s not refreshed: %s", board.id, exc)
        return
    if "🎉" in state and "🎉" not in board.render_state:
        await _clap(bot, board)
    board.render_state = state
    await bot.repos.quick_boards.save(board)


async def _summarize(bot: MomentumBot, board: QuickBoard) -> bool:
    """Write the finished card's one line. False when nobody finished anything."""
    everyone = await bot.repos.quick_cards.on_board(board.id)
    did = [p for p in everyone if p.done_count]
    n, users = sum(p.done_count for p in did), {p.user_id for p in did}
    last = max((datetime.fromisoformat(p.active_at) for p in did if p.active_at), default=bot.clock.now())
    when = f"<t:{int(last.timestamp())}:R>"
    if len(users) == 1:
        board.summary = CLOSED_ONE.format(name=discord.utils.escape_markdown(did[0].name), goals=n,
                                          s="" if n == 1 else "s", when=when)
    else:
        board.summary = CLOSED_MANY.format(people=len(users), goals=n, when=when) if did else ""
    board.summary += _photos(everyone) if did else ""
    return bool(did)


def result_view(board: QuickBoard) -> discord.ui.View:
    """Under the one line: just 👀 See goals, or the way in too when there's no separate card for it."""
    from .reminder_ui import panel_view
    see = board.id if board.summary else None
    if board.buttons:
        return panel_view(see)
    v = c.view(timeout=None)
    if see:
        c.button(v, "See goals", c.cid("qg", "see", see), emoji="👀")
    return v


async def recount(bot: MomentumBot, board: QuickBoard) -> None:
    """A photo came or went after the card was finished: only its line changes."""
    if not await _summarize(bot, board):
        return
    try:
        await _edit(bot, board, **_result(board), allowed_mentions=NO_MENTIONS)
    except (discord.HTTPException, KeyError) as exc:
        log.info("Quick board %s not recounted: %s", board.id, exc)
    await bot.repos.quick_boards.save(board)


async def _close(bot: MomentumBot, board: QuickBoard, *, quiet: bool = False) -> None:
    """Everyone is done (or their day is over): one short line is left. The way in moves to its own card below, with
    nobody's name on it, so a new person sees it's for them (owner 2026-12-21). ``quiet`` (a day ended at 4 AM): nothing
    may be posted, so the line carries the buttons itself."""
    from .reminder_ui import post_panel
    did = await _summarize(bot, board)
    others = any(b.id != board.id for b in await bot.repos.quick_boards.open(board.guild_id))
    board.buttons = quiet and not others
    channel = await channel_of(bot, board.channel_id)
    try:
        if not did and not board.buttons:
            await _delete(bot, board.channel_id, board.message_id)
            board.message_id = None
        elif board.message_id is None:
            raise KeyError("no message")
        else:
            await _edit(bot, board, content=None, **_result(board), allowed_mentions=NO_MENTIONS)
    except (discord.NotFound, KeyError):                      # deleted by hand: post it again, silently
        msg = await channel.send(embed=result_embed(board), view=result_view(board), silent=True,
                                 files=_result(board)["attachments"], allowed_mentions=NO_MENTIONS)
        board.message_id = msg.id
    except discord.HTTPException as exc:
        log.info("Quick board %s not closed yet: %s", board.id, exc)
        return                                                # the next minute tries again
    board.closed_at, board.render_state = bot.clock.now().isoformat(), BANNER if board.buttons else ""
    await bot.repos.quick_boards.save(board)
    if not quiet and not others:
        await _clear_entry_buttons(bot, board.guild_id)
        await post_panel(bot, channel)


async def _clear_entry_buttons(bot: MomentumBot, guild_id: int) -> None:
    """Only one way in at a time: the old start card goes, and earlier one-line results keep just 👀 See goals."""
    ref = await bot.repos.messages.get(guild_id, "reminder_panel", "main")
    if ref is not None:
        await _delete(bot, ref[0], ref[1])
        await bot.repos.messages.forget(guild_id, "reminder_panel", "main")
    for old in await bot.repos.quick_boards.with_buttons(guild_id):
        old.buttons, old.render_state = False, ""
        if old.summary:
            try:
                await _edit(bot, old, **_result(old))
            except (discord.HTTPException, KeyError):
                pass
        else:                                                 # nobody finished anything: only the buttons were left
            await _delete(bot, old.channel_id, old.message_id)
        await bot.repos.quick_boards.save(old)


async def place(bot: MomentumBot, card: QuickCard, channel_id: int) -> QuickBoard:
    """After a member's goals changed: on their card, else on the open one with room, else a new one."""
    now, repo = bot.clock.now(), bot.repos.quick_boards
    had_old = bool(card.message_id)
    if had_old:                                               # their own card from before the shared one
        await _delete(bot, card.channel_id, card.message_id)
        card.message_id = None
    board = await repo.get(card.board_id)
    if board is not None and board.closed_at is None:
        await bot.repos.quick_cards.save(card, now)
        await refresh(bot, board)
        return board
    # nothing left to work on: no card needed (but finishing an old card still gets its 🎉 line)
    if not card.goals or (finished(card) and not had_old):
        await bot.repos.quick_cards.save(card, now)
        return board
    line, target = JOINED, None
    for b in await repo.open(card.guild_id):
        if len(await people_on(bot, b)) < MAX_PEOPLE:         # whatever day it is where they live
            target = b
            break
    if target is None:
        line = STARTED
        await _clear_entry_buttons(bot, card.guild_id)
        if board is not None:                                 # they were done and added more: same card, reopened
            await _delete(bot, board.channel_id, board.message_id)
            board.closed_at, board.message_id, board.sprint, board.summary, board.buttons = None, None, None, "", False
            target = board
        else:
            target = await repo.create(card.guild_id, card.local_date, channel_id, now)
    ping = not card.pinged and not finished(card)
    card.board_id, card.pinged = target.id, True
    await bot.repos.quick_cards.save(card, now)
    await post(bot, target, line.format(name=discord.utils.escape_markdown(card.name)) if ping else "",
               named_line=STARTED_NAMED if ping and line == STARTED else "", ping=ping)
    if finished(card):
        await refresh(bot, target)
    return target


# ------------------------------------------------------------------ sprints


async def start_sprint(bot: MomentumBot, board: QuickBoard, user_id: int, minutes: int) -> None:
    end = int(bot.clock.now().timestamp()) + minutes * 60
    board.sprint = Sprint(minutes, end, user_id, [user_id])
    await bot.repos.quick_boards.save(board)
    await refresh(bot, board)


async def end_sprint(bot: MomentumBot, board: QuickBoard, *, ring: bool) -> None:
    """Time's up (``ring``: ping the members who joined, with any goals that came due meanwhile), or stopped early."""
    s = board.sprint
    s.running = False
    who = list(s.members)
    s.wait = who if ring else []
    await bot.repos.quick_boards.save(board)
    late = int(bot.clock.now().timestamp()) - s.end > TOO_LATE.total_seconds()
    if ring and who and not late:
        lines = [TIME_UP.format(who=" ".join(f"<@{u}>" for u in who))]
        for p in await people_on(bot, board):
            if p.user_id in who and (due := await _take_due(bot, p)):
                lines.append(DUE_PING.format(uid=p.user_id, what=due))
        v = c.view(timeout=None)
        c.button(v, "Again", c.cid("qg", "spag", board.id), style=discord.ButtonStyle.primary, emoji="🔁")
        c.button(v, "Done", c.cid("qg", "spdn", board.id), style=discord.ButtonStyle.success, emoji="✅")
        await _ring(bot, board.guild_id, board.channel_id, "\n".join(lines), who, v)
    await refresh(bot, board)


# ------------------------------------------------------------------ time's up on goals


async def _ring(bot: MomentumBot, guild_id: int, channel_id: int, text: str, users: list[int],
                v: discord.ui.View | None = None) -> None:
    """Ping just these members; the message deletes itself after PING_MINUTES."""
    now = bot.clock.now()
    extra = {"view": v} if v is not None else {}
    msg = await (await channel_of(bot, channel_id)).send(text, allowed_mentions=discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(id=u) for u in users]), **extra)
    await bot.repos.outbox.enqueue(dedupe_key=f"qgping:{msg.id}", kind="delete_msg", guild_id=guild_id, now=now,
                                   due=now + timedelta(minutes=PING_MINUTES),
                                   payload={"channel_id": msg.channel.id, "message_id": msg.id})


async def _take_due(bot: MomentumBot, card: QuickCard) -> str:
    """The goals to ring now (due, or within the next few minutes), marked so they ring only once."""
    now = int(bot.clock.now().timestamp())
    due = [g for g in card.open_goals if g.due and not g.pinged and g.due <= now + BUNDLE.total_seconds()]
    if not due:
        return ""
    for g in due:
        g.pinged = True
    await bot.repos.quick_cards.save(card, bot.clock.now())
    return " · ".join(g.what for g in due if now - g.due <= TOO_LATE.total_seconds())


async def _ring_due(bot: MomentumBot, card: QuickCard, board: QuickBoard | None) -> None:
    now = int(bot.clock.now().timestamp())
    if board is not None and board.in_sprint(card.user_id):
        return                                                # waits for the sprint's end: one ping for both
    if not any(g.due and not g.pinged and g.due <= now for g in card.open_goals):
        return
    if what := await _take_due(bot, card):
        channel_id = board.channel_id if board else card.channel_id
        if channel_id:
            await _ring(bot, card.guild_id, channel_id, DUE_PING.format(uid=card.user_id, what=what), [card.user_id])


# ------------------------------------------------------------------ the reminder before 🔴 Finish by


async def queue_soon(bot: MomentumBot, card: QuickCard) -> None:
    """One private reminder, SOON before their finish time. Not when that's already here: they just picked it."""
    now = bot.clock.now()
    if not card.finish_by or card.finish_by - SOON.total_seconds() <= now.timestamp():
        return
    at = datetime.fromtimestamp(card.finish_by, UTC)
    await bot.repos.outbox.enqueue(dedupe_key=f"qgsoon:{card.id}:{card.finish_by}", kind="qg_soon", now=now,
                                   guild_id=card.guild_id, due=at - SOON, not_after=at,
                                   payload={"card_id": card.id, "finish_by": card.finish_by})


async def send_soon(bot: MomentumBot, key: str, payload: dict) -> int:
    """With a sound, in their own private reminders; it goes away an hour after the finish time."""
    card = await bot.repos.quick_cards.get(int(payload["card_id"]))
    if (card is None or card.finish_by != payload["finish_by"] or card.summary_at or card.dropped or card.deleted_at
            or not card.open_goals):
        raise notify.SkipDelivery("finished, or the finish time changed")
    s = await bot.repos.guilds.get(card.guild_id)
    quick, n = s.channels.get("quick_goals") if s else None, len(card.open_goals)
    msg_id = await notify.to_goals_channel(bot, card.user_id, SOON_PING.format(
        n=n, s="" if n == 1 else "s", at=card.finish_by, where=f" <#{quick}>" if quick else ""), silent=False)
    await bot.repos.outbox.enqueue(dedupe_key=f"{key}:gone", kind="delete_msg", guild_id=card.guild_id,
                                   now=bot.clock.now(), due=datetime.fromtimestamp(card.finish_by, UTC) + timedelta(hours=1),
                                   payload={"user_id": card.user_id, "keys": [key]})
    return msg_id


# ------------------------------------------------------------------ every minute


async def tick(bot: MomentumBot) -> None:
    """Time's-up pings, sprint ends, day ends, and the bars, dots and fading of the open cards."""
    async with bot.quick_lock:
        now, gid, ended = bot.clock.now(), bot.cfg.guild.guild_id, set()
        boards = {b.id: b for b in await bot.repos.quick_boards.open(gid)}
        for b in boards.values():                             # sprints first: they carry the due goals along
            if b.sprinting and b.sprint.end <= now.timestamp():
                await _safely(end_sprint(bot, b, ring=True), f"sprint on {b.id}")
        for card in await bot.repos.quick_cards.awaiting_summary((now - timedelta(days=3)).date()):
            if card.guild_id != gid:
                continue
            if day_of(now, await zone_of(bot, gid, card.user_id)) > card.local_date:
                card.summary_at, card.dropped = now.isoformat(), not card.all_done
                ended.add(card.board_id)                      # 4 AM: nothing new is posted
                await bot.repos.quick_cards.save(card, now)
            else:
                await _safely(_ring_due(bot, card, boards.get(card.board_id)), f"goals of {card.id}")
        for b in await bot.repos.quick_boards.open(gid):
            for p in await people_on(bot, b):                 # finished yesterday: off a card that others still use
                if finished(p) and day_of(now, await zone_of(bot, gid, p.user_id)) > p.local_date:
                    p.dropped = True
                    await bot.repos.quick_cards.save(p, now)
                    ended.add(b.id)
            await _safely(refresh(bot, b, quiet=b.id in ended), f"card {b.id}")
        for b in await bot.repos.quick_boards.with_buttons(gid):
            if not b.render_state:                            # the way in from before the banner: an edit, no sound
                b.render_state = BANNER
                await bot.repos.quick_boards.save(b)
                await _safely(_edit(bot, b, **_result(b), allowed_mentions=NO_MENTIONS), f"banner on {b.id}")


async def _safely(work, what: str) -> None:
    try:
        await work
    except (discord.HTTPException, KeyError, OSError) as exc:
        log.warning("Quick goals, %s: %s", what, exc)
