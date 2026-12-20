"""Weekly review (owner request 2026-12-08; reworked 2026-12-12).

Like the old server's "weekly totals and review" channel:
* When a member publishes the check-in for the LAST required day of their week, a silent message with their totals
  and a **📝 Write my review** button (no Skip since 2026-12-13), appears in their goals channel. Backup: Sunday 6 PM their
  time, for anyone who hasn't had it yet. The message deletes itself once they post.
* Required (owner 2026-12-20): confirming a new week's goals asks for last week's review first (``missing``); one
  answer is enough. Turn off with ``review_required = false`` in [features].
* The review is posted in weekly-totals-and-review (the former podcast channel, key ``podcast``; weekly-leaderboard
  if it isn't set up) as a card in two parts: their profile picture and name, Week N, each goal with its total, the
  overall %; below, full width, their answers and an optional small photo. Writing again edits that same
  card. Members reply below it, in writing or with a voice message (Discord's own mic button).
"""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import discord

from ..domain import enrollment as enr
from ..domain.calendar import WeekId, get_zone, local_date
from ..domain.checkin import goal_actual
from ..domain.enrollment import EnrollmentStatus
from ..domain.goals import format_amount
from ..domain.scoring import format_percent, score_week
from ..render.layout import AVATARS, NAMES, mention
from . import components as c
from . import notify
from .publisher import NO_MENTIONS
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot
    from ..domain.enrollment import Enrollment

log = logging.getLogger(__name__)

OFFER = "review_offer"   # message_ref kinds, scope = enrollment id
POST = "review"
BACKUP_HOUR = 18         # Sunday 6 PM, the member's local time
ANSWER_MAX = 400
MAX_GOAL_LINES = 8

OFFER_TEXT = "🏁 **Week {week} done!** · {totals}"
BUTTON = "Write my review"
SKIP = "Skip"
MODAL_TITLE = "Your week in review"
HINT = "Answer at least one question. One sentence is enough."
# (key, question in the form, heading on the card); at least one answer (owner 2026-12-13, best moment 12-20)
QUESTIONS = (("went_well", "What went well?", "🌟 What went well?"),
             ("best", "Best moment of your week?", "✨ Best moment of my week"),
             ("didnt", "What was hardest this week?", "🧗 What was hardest?"),
             ("change", "What's your focus for next week?", "🎯 Focus for next week"))
PHOTO_LABEL = "Add a photo (optional)"
PHOTO_HELP = "Small, in the corner of your review. Your crew will see it."
PHOTO_NAME = "moment.jpg"
PHOTO_MAX_BYTES = 25 * 1024 * 1024
PHOTO_SIDE = 1600
SAVED = "✅ Your review is posted: {link}"
PHOTO_FAILED = "\nI couldn't add that photo, so it's posted without it. JPG and PNG work best."
EMPTY = "Answer at least one question first. 🙂"
FIRST = ("📝 **One step first: how did Week {week} go?**\nOne sentence is enough. Your new goals are saved, and you "
         "confirm them right after.\n-# Your crew will see it, so share only what you want.")
# The member's own card color for the side stripe (🎨 Color on the goals card); the week's color otherwise.
SQUARE_COLORS = {"🟩": 0x22C55E, "🟦": 0x3B82F6, "🟪": 0x8B5CF6, "🟧": 0xF97316, "🟨": 0xEAB308, "🟥": 0xEF4444,
                 "🟫": 0x92400E}
NOT_YOURS = "That review button belongs to another member. 🙂"


async def totals(bot: MomentumBot, e: Enrollment) -> str:
    wd = await bot.tracker_svc.week_data(e.id, bot.clock.now(), with_badges=False)
    s = score_week(list(wd.goals), list(wd.entries), e.week)
    return f"{s.completed}/{s.total} goals · {format_percent(s.progress, 0)}"


def is_last_day(e: Enrollment, day) -> bool:
    days = enr.required_days(e.week, e.active_days, e.first_allowed_date)
    return bool(days) and day == max(days)


async def written(bot: MomentumBot, e: Enrollment) -> bool:
    return bool(await bot.repos.messages.get(e.guild_id, POST, str(e.id)))


async def missing(bot: MomentumBot, guild_id: int, user_id: int, week: WeekId) -> Enrollment | None:
    """The week before ``week`` if this member was in its challenge and still owes its review."""
    if not bot.cfg.review_required:
        return None
    e = await bot.repos.enrollments.for_member_week(guild_id, user_id, week.prev())
    if e is None or e.personal or e.status not in (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST):
        return None
    return None if await written(bot, e) else e


async def offer(bot: MomentumBot, e: Enrollment) -> bool:
    """Post the silent "Week N done" message with Write my review in the member's goals channel (once a week)."""
    if await bot.repos.messages.get(e.guild_id, OFFER, str(e.id)) or await written(bot, e):
        return False
    v = c.view(timeout=None)
    c.button(v, BUTTON, c.cid("rv", "open", e.id), style=discord.ButtonStyle.success, emoji="📝")
    # no Skip button (owner 2026-12-13: people skipped it); rv:skip stays for offers already posted
    try:
        from .private_thread import destination
        channel, _ = await destination(bot, e.guild_id, e.user_id)
        msg = await channel.send(OFFER_TEXT.format(week=e.week.iso_week, totals=await totals(bot, e)), view=v,
                                 silent=True, allowed_mentions=NO_MENTIONS)
    except Exception as exc:   # no channel or no access: try again on the next sweep
        log.info("Review offer for enrollment %s not posted: %s", e.id, exc)
        return False
    await bot.repos.messages.put(e.guild_id, OFFER, str(e.id), msg.channel.id, msg.id, bot.clock.now())
    return True


async def _drop_offer(bot: MomentumBot, e: Enrollment, interaction: discord.Interaction | None = None) -> None:
    """Delete the offer message (the reference stays, so the Sunday sweep doesn't post it again)."""
    ref = await bot.repos.messages.get(e.guild_id, OFFER, str(e.id))
    if not ref:
        return
    try:
        if interaction is not None and getattr(interaction.message, "id", None) == ref[1]:
            await interaction.message.delete()
        else:
            channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
            await channel.get_partial_message(ref[1]).delete()
    except (discord.HTTPException, AttributeError):
        pass


async def sweep(bot: MomentumBot) -> int:
    """Backup: Sunday from 6 PM (member's local time) anyone in this week who hasn't had the offer gets it."""
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    if s is None:
        return 0
    now = bot.clock.now()
    sent = 0
    week = WeekId.of(local_date(now, get_zone(s.board_timezone)))
    for w in {week, WeekId.of(week.monday - timedelta(days=1))}:   # around midnight the board week may lag
        for e in await bot.repos.enrollments.for_week(s.guild_id, w, (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST),
                                                      include_personal=True):
            local = now.astimezone(get_zone(e.timezone))
            sunday = e.week.monday + timedelta(days=6)
            if local.date() == sunday and local.hour >= BACKUP_HOUR and await offer(bot, e):
                sent += 1
    return sent


async def _own(bot: MomentumBot, interaction: discord.Interaction, args) -> Enrollment:
    e = await bot.repos.enrollments.get(int(args[0]))
    if e is None or e.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOURS)
    return e


@route("rv", "open")
async def open_box(bot, interaction, args) -> None:
    """args: enrollment id, plus "su" when it was opened while confirming the new week's goals."""
    e = await _own(bot, interaction, args)
    m = c.modal(MODAL_TITLE, c.cid("rv", "save", e.id, *args[1:2]), [
        c.text_input(label, key, required=False, max_length=ANSWER_MAX, long=True, placeholder=HINT)
        for key, label, _ in QUESTIONS])
    m.add_item(discord.ui.Label(text=PHOTO_LABEL, description=PHOTO_HELP, component=discord.ui.FileUpload(
        custom_id="photo", required=False, min_values=0, max_values=1)))
    await interaction.response.send_modal(m)


@route("rv", "skip")
async def skip(bot, interaction, args) -> None:
    e = await _own(bot, interaction, args)
    await interaction.response.defer()
    await _drop_offer(bot, e, interaction)


async def totals_card(bot: MomentumBot, e: Enrollment) -> discord.Embed:
    """First part: picture and name, Week N, each goal with its total, the overall % (owner 2026-12-12)."""
    wd = await bot.tracker_svc.week_data(e.id, bot.clock.now(), with_badges=False)
    s = score_week(list(wd.goals), list(wd.entries), e.week)
    lines = []
    for g in wd.goals[:MAX_GOAL_LINES]:
        actual = goal_actual(g, wd.entries, e.week)
        label = f"{g.emoji} {g.display_title()}" if g.emoji else g.display_title()
        lines.append(f"{'✅' if actual >= g.target else '◻️'} {label} · {format_amount(actual)}/{format_amount(g.target)}")
    if len(wd.goals) > MAX_GOAL_LINES:
        lines.append(f"-# +{len(wd.goals) - MAX_GOAL_LINES} more")
    lines.append(f"**{s.completed}/{s.total} goals · {format_percent(s.progress, 0)}**")
    color = SQUARE_COLORS.get(wd.card_color or "", wd.theme.accent_int)
    name = NAMES.get(e.user_id) or wd.owner_name or "Member"
    embed = discord.Embed(title=f"{wd.emoji or '⚓'} {name} · Week {e.week.iso_week}", description="\n".join(lines),
                          color=color)
    avatar = AVATARS.get(e.user_id)
    if avatar:
        embed.set_thumbnail(url=avatar)           # same picture and size as on the goals card
    return embed


def answers_card(answers: dict[str, str], color: discord.Color | None) -> discord.Embed:
    """Second part, full width: big questions, each answer set apart with a line beside it (owner 2026-12-20)."""
    parts = []
    for key, _, heading in QUESTIONS:
        text = answers.get(key, "").strip()
        if text:
            parts.append(f"### {heading}\n" + "\n".join(f"> {x}" for x in text.splitlines()))
    return discord.Embed(description="\n".join(parts), color=color)


def small_photo(data: bytes) -> bytes:
    """Any photo as a modest JPEG, turned the right way up, without its hidden data (location, phone model)."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as raw:
        im = ImageOps.exif_transpose(raw)
        im.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
        im = im.convert("RGBA")
        flat = Image.new("RGB", im.size, "white")
        flat.paste(im, mask=im.getchannel("A"))
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=85)
    return out.getvalue()


async def _photo(interaction: discord.Interaction) -> tuple[bytes | None, bool]:
    """(the photo ready to post or None, whether one was sent but can't be used)."""
    from . import podcast_ui
    att = podcast_ui.uploaded(interaction, "photo")
    if att is None:
        return None, False
    if int(att.get("size", 0)) > PHOTO_MAX_BYTES:
        return None, True
    try:
        data = await podcast_ui.fetch_attachment(interaction, att)
        return await asyncio.to_thread(small_photo, data), False
    except Exception as exc:      # not a picture, broken or too big: the review still counts
        log.info("Review photo not usable: %s", exc)
        return None, True


async def refresh_totals(bot: MomentumBot, e: Enrollment) -> None:
    """A check-in after the review was written (say, Sunday's) updates the totals on the posted card, silently."""
    ref = await bot.repos.messages.get(e.guild_id, POST, str(e.id))
    if not ref:
        return
    try:
        channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
        msg = await channel.fetch_message(ref[1])
        if len(msg.embeds) != 2:       # a card from before 2026-12-20: one part, leave it
            return
        second = msg.embeds[1]
        _keep_photo(second, msg)
        await msg.edit(embeds=[await totals_card(bot, e), second], allowed_mentions=NO_MENTIONS)
    except discord.HTTPException as exc:
        log.info("Review card %s not refreshed: %s", e.id, exc)


def _keep_photo(embed: discord.Embed, msg) -> None:
    """Point the card at the photo already on the message (else Discord shows it again outside the card)."""
    if msg.attachments:
        embed.set_thumbnail(url=f"attachment://{msg.attachments[0].filename}")


@route("rv", "save")
async def save(bot, interaction, args) -> None:
    e = await _own(bot, interaction, args)
    values = c.modal_values(interaction)
    answers = {key: values.get(key, "").strip() for key, _, _ in QUESTIONS}
    if not any(answers.values()):
        raise UserFacingError(EMPTY)
    setup = args[1:2] == ["su"]
    if setup:                                              # back to the goals screen they came from
        await interaction.response.defer()
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)
    photo, photo_failed = await _photo(interaction)
    first = await totals_card(bot, e)
    second = answers_card(answers, first.color)
    files = []
    if photo:
        files = [discord.File(io.BytesIO(photo), PHOTO_NAME)]
        second.set_thumbnail(url=f"attachment://{PHOTO_NAME}")
    s = await bot.repos.guilds.get(e.guild_id)
    key = "podcast" if s and s.channel("podcast") else "weekly_leaderboard"
    channel = await notify.channel_for(bot, key)
    content = f"🏁 {mention(e.user_id)}"     # the member, tappable, never pinged
    ref = await bot.repos.messages.get(e.guild_id, POST, str(e.id))
    msg = None
    if ref and ref[0] == channel.id:
        try:
            msg = await channel.fetch_message(ref[1])
            if not photo:
                _keep_photo(second, msg)
            await msg.edit(content=content, embeds=[first, second], allowed_mentions=NO_MENTIONS,
                           **({"attachments": files} if files else {}))
        except (discord.NotFound, KeyError):
            msg = None
    if msg is None:
        if not photo:
            second.set_thumbnail(url=None)
        for f in files:
            f.reset()
        msg = await channel.send(content, embeds=[first, second], silent=True, allowed_mentions=NO_MENTIONS,
                                 **({"files": files} if files else {}))
        await bot.repos.messages.put(e.guild_id, POST, str(e.id), msg.channel.id, msg.id, bot.clock.now())
    text = SAVED.format(link=msg.jump_url) + (PHOTO_FAILED if photo_failed else "")
    if setup:
        from .setup_ui import after_review
        await after_review(bot, interaction, text)
    else:
        await reply(interaction, text)
    await _drop_offer(bot, e)
