"""📷 Optional photos on quick goals (owner 2026-12-20): "sometimes I just act like I did it".

A member adds a photo to a goal from ✅ My goals. The shared card only shows how many there are (📷 2), never the
pictures; anyone curious opens them from 👀 See goals, just for themselves, and nobody is pinged. The bot keeps a small
copy without hidden data next to the database for KEEP_DAYS (Discord's own links to form uploads stop working), and
deletes it when the goal, the photo or the member's data goes.
"""

from __future__ import annotations

import io
import logging
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import discord

from ..db.repos.quick_cards import QuickCard, QuickGoal
from ..render.layout import truncate
from . import components as c
from . import photos
from . import quick_board as qb
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

SIDE = 1280
KEEP_DAYS = 7
PER_MESSAGE = 10            # Discord's limit of pictures (and embeds) in one message
SPOTS = 5                   # Discord's limit of fields on one screen
ADD, SEE = "Add photos", "Photos"
CHOOSE = f"📷 **Which goals do you have photos for?** Pick up to {SPOTS}."
WHICH = "Pick your goals…"
HELP = f"A photo checks off its goal. Skip any you want. The crew can see them for {KEEP_DAYS} days."
PICK = "Add a photo to at least one goal. 🙂"
BAD = "I couldn't use that photo. JPG and PNG work best."
BAD_ONE = "-# I couldn't use the photo for {what}. JPG and PNG work best."
SAVED = "📷 Photo{s} added. **{what}** {are} checked off! ✅"
NONE = f"No photos here. They're kept for {KEEP_DAYS} days. 🙂"
REMOVE = "🗑️ Remove one of my photos…"
REMOVED = "🗑️ Photo removed."


def folder(bot: MomentumBot) -> Path:
    return Path(bot.cfg.db_path).parent / "quick_photos"


def path_of(bot: MomentumBot, card: QuickCard, goal: QuickGoal) -> Path:
    return folder(bot) / f"{card.id}-{goal.id}.jpg"


def drop(bot: MomentumBot, card: QuickCard, goal: QuickGoal) -> None:
    """Delete the goal's photo (the caller saves the card)."""
    goal.photo = False
    try:
        path_of(bot, card, goal).unlink(missing_ok=True)
    except OSError as exc:
        log.warning("Quick photo %s-%s not deleted: %s", card.id, goal.id, exc)


# ------------------------------------------------------------------ adding


def _form(card: QuickCard, goals: list[QuickGoal]) -> discord.ui.Modal:
    """One spot per goal, all on one screen, none required (owner 2026-12-30: one by one was too many taps)."""
    m = c.modal(ADD, c.cid("qg", "phup", card.id), [])
    for n, g in enumerate(goals[:SPOTS]):
        m.add_item(discord.ui.Label(text=truncate(g.what, 45), description=HELP if n == 0 else None,
                                    component=discord.ui.FileUpload(custom_id=f"p{g.id}", required=False, min_values=0,
                                                                    max_values=1)))
    return m


def _waiting(card: QuickCard) -> list[QuickGoal]:
    """The goals without a photo, in their own order; all of them when each has one (a new photo replaces it)."""
    return [g for g in card.shown if not g.photo] or card.shown


@route("qg", "ph")
async def add(bot, interaction, args) -> None:
    from .quick_ui import _own_card
    card = await _own_card(bot, interaction, args)
    goals = _waiting(card)
    if not goals:
        raise UserFacingError(PICK)
    if len(goals) <= SPOTS:
        await interaction.response.send_modal(_form(card, goals))
        return
    v = c.view()                                              # Discord fits 5 spots on a screen: which ones?
    v.add_item(discord.ui.Select(
        custom_id=c.cid("qg", "phpk", card.id), placeholder=WHICH, min_values=1, max_values=SPOTS, row=0,
        options=[discord.SelectOption(label=truncate(g.what, 100), value=str(g.id), emoji="✅" if g.done else "⬜")
                 for g in goals[:25]]))
    c.button(v, "Back", c.cid("qg", "phbk", card.id), emoji="↩️", row=1)
    await interaction.response.edit_message(
        content=None, embed=discord.Embed(description=CHOOSE, color=qb.COLOR_OPEN), view=v)


@route("qg", "phpk")
async def picked(bot, interaction, args) -> None:
    from .quick_ui import _own_card
    card = await _own_card(bot, interaction, args)
    chosen = set(c.select_values(interaction))
    goals = [g for g in card.shown if str(g.id) in chosen]
    if not goals:
        raise UserFacingError(PICK)
    await interaction.response.send_modal(_form(card, goals))


@route("qg", "phbk")
async def back(bot, interaction, args) -> None:
    from .quick_ui import _own_card, _show
    await interaction.response.defer()
    await _show(bot, interaction, await _own_card(bot, interaction, args))


@route("qg", "phup")
async def upload(bot, interaction, args) -> None:
    from .quick_ui import _own_card, _show
    await interaction.response.defer()
    card, values = await _own_card(bot, interaction, args), c.modal_values(interaction)
    # a form opened before 2026-12-30 has a goal list and one photo
    spots = {int(values["goal"]): "photo"} if values.get("goal", "").isdigit() else {g.id: f"p{g.id}" for g in card.goals}
    got, bad = {}, []
    for goal_id, field in spots.items():
        photo, failed = await photos.from_form(interaction, field, SIDE)
        if photo is not None:
            got[goal_id] = photo
        elif failed:
            bad.append(goal_id)
    if not got:
        raise UserFacingError(BAD if bad else PICK)
    async with bot.quick_lock:
        card = await _own_card(bot, interaction, args)        # it may have changed while the photos came in
        saved = [g for g in card.goals if g.id in got]
        if not saved:
            raise UserFacingError(PICK)
        folder(bot).mkdir(parents=True, exist_ok=True)
        for g in saved:
            path_of(bot, card, g).write_bytes(got[g.id])
            g.photo = g.done = True                           # the photo shows they did it (owner 2026-12-30)
        await _save(bot, card, interaction.channel_id)
    lines = [SAVED.format(what=", ".join(g.what for g in saved)[:1500], s="" if len(saved) == 1 else "s",
                          are="is" if len(saved) == 1 else "are")]
    if missed := [g.what for g in card.goals if g.id in bad]:
        lines.append(BAD_ONE.format(what=", ".join(missed)[:300]))
    await _show(bot, interaction, card, "\n".join(lines))


async def _save(bot: MomentumBot, card: QuickCard, channel_id: int) -> None:
    from .quick_ui import _changed
    board = await _changed(bot, card, channel_id)
    if board is not None and board.closed_at is not None:
        await qb.recount(bot, board)                          # everyone was done already: the line gets its 📷 count


# ------------------------------------------------------------------ seeing


def see_buttons(board_id: int, people: list[QuickCard]) -> discord.ui.View | None:
    """Under 👀 See goals: one button, or one per person when several have photos."""
    have = [p for p in people if p.photo_count]
    if not have:
        return None
    v = c.view()
    for p in have:
        c.button(v, SEE if len(have) == 1 else p.name[:20], c.cid("qg", "phs", board_id, p.id), emoji="📷")
    return v


@route("qg", "phs")
async def show(bot, interaction, args) -> None:
    """One person's photos, only for who tapped."""
    await interaction.response.defer(ephemeral=True, thinking=True)
    card = await bot.repos.quick_cards.get(int(args[1]))
    if card is None or card.deleted_at or card.board_id != int(args[0]):
        raise UserFacingError(NONE)
    found = [(g, p.read_bytes()) for g in card.goals if g.photo and (p := path_of(bot, card, g)).is_file()]
    if not found:
        raise UserFacingError(NONE)
    for n in range(0, len(found), PER_MESSAGE):
        embeds, files = [], []
        for k, (g, data) in enumerate(found[n:n + PER_MESSAGE]):
            name = f"photo{k}.jpg"
            e = discord.Embed(title=f"📷 {card.name} · {card.local_date:%A}"[:256] if n == k == 0 else None,
                              description=f"{'✅' if g.done else '⬜'} {g.what}", color=qb.COLOR_OPEN)
            e.set_image(url=f"attachment://{name}")
            embeds.append(e)
            files.append(discord.File(io.BytesIO(data), name))
        kw = {}
        if card.user_id == interaction.user.id and n + PER_MESSAGE >= len(found):
            v = c.view()
            c.select(v, c.cid("qg", "phrm", card.id), [(g.what, str(g.id), "") for g, _ in found], placeholder=REMOVE)
            kw["view"] = v
        await interaction.followup.send(embeds=embeds, files=files, ephemeral=True, **kw)


@route("qg", "phrm")
async def remove(bot, interaction, args) -> None:
    await interaction.response.defer()
    async with bot.quick_lock:
        card = await bot.repos.quick_cards.get(int(args[0]))
        if card is None or card.user_id != interaction.user.id:
            raise UserFacingError(NONE)
        for x in c.select_values(interaction):
            if (g := card.goal(int(x))) is not None:
                drop(bot, card, g)
        await bot.repos.quick_cards.save(card, bot.clock.now())
        board = await bot.repos.quick_boards.get(card.board_id)
        if board is not None and board.closed_at is None:
            await qb.refresh(bot, board)
        elif board is not None:
            await qb.recount(bot, board)
    await reply(interaction, REMOVED)


# ------------------------------------------------------------------ cleanup


async def sweep(bot: MomentumBot) -> int:
    """Delete photos older than KEEP_DAYS, and those whose card or goal is gone (also after a data deletion)."""
    if not folder(bot).is_dir():
        return 0
    removed, oldest = 0, (bot.clock.now() - timedelta(days=KEEP_DAYS)).date()
    async with bot.quick_lock:
        for f in folder(bot).glob("*.jpg"):
            card_id, _, goal_id = f.stem.partition("-")
            if not (card_id.isdigit() and goal_id.isdigit()):
                continue
            card = await bot.repos.quick_cards.get(int(card_id))
            goal = card.goal(int(goal_id)) if card else None
            if goal is not None and goal.photo and card.local_date >= oldest:
                continue
            if goal is not None and goal.photo:
                drop(bot, card, goal)
                goal.coming = False                           # it was there: don't call it missing now
                await bot.repos.quick_cards.save(card, bot.clock.now())
            else:
                try:
                    f.unlink(missing_ok=True)
                except OSError as exc:
                    log.warning("Quick photo %s not deleted: %s", f.name, exc)
                    continue
            removed += 1
    return removed
