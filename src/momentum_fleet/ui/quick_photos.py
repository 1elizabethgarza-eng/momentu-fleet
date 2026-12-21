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
ADD, SEE = "Add photo", "Photos"
WHICH, YOURS = "Which goal?", "Your photo"
HELP = f"The crew can open it from 👀 See goals. Gone after {KEEP_DAYS} days."
PICK = "Pick the goal the photo is for. 🙂"
BAD = "I couldn't use that photo. JPG and PNG work best."
SAVED = "📷 Photo added to **{what}**."
PROOF = "📷 Photo added. **{what}** is checked off! ✅"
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


@route("qg", "ph")
async def add(bot, interaction, args) -> None:
    from .quick_ui import _own_card
    card = await _own_card(bot, interaction, args)
    goals = card.shown
    first = min(goals, key=lambda g: (g.photo, not g.owed, not g.done))     # promised with a 📷 first, then done ones
    m = c.modal(ADD, c.cid("qg", "phup", card.id), [])
    m.add_item(c.modal_select(WHICH, "goal", [(g.what, str(g.id)) for g in goals], default=str(first.id)))
    m.add_item(discord.ui.Label(text=YOURS, description=HELP,
                                component=discord.ui.FileUpload(custom_id="photo", min_values=1, max_values=1)))
    await interaction.response.send_modal(m)


@route("qg", "phup")
async def upload(bot, interaction, args) -> None:
    from .quick_ui import _own_card, _show
    await interaction.response.defer()
    chosen = c.modal_values(interaction).get("goal", "")
    if not chosen.isdigit():
        raise UserFacingError(PICK)
    photo, _ = await photos.from_form(interaction, "photo", SIDE)
    if photo is None:
        raise UserFacingError(BAD)
    async with bot.quick_lock:
        card = await _own_card(bot, interaction, args)
        goal = card.goal(int(chosen))
        if goal is None:
            raise UserFacingError(PICK)
        folder(bot).mkdir(parents=True, exist_ok=True)
        path_of(bot, card, goal).write_bytes(photo)
        proof, goal.photo = goal.owed, True
        goal.done = goal.done or proof                         # the photo was all that was missing
        await _save(bot, card, interaction.channel_id)
    await _show(bot, interaction, card, (PROOF if proof else SAVED).format(what=goal.what))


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
