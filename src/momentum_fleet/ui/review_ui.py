"""Weekly review (owner request 2026-12-08; reworked 2026-12-12).

Like the old server's "weekly totals and review" channel:
* When a member publishes the check-in for the LAST required day of their week, a silent message with their totals
  and a **📝 Write my review** button (no Skip since 2026-12-13), appears in their goals channel. Backup: Sunday 6 PM their
  time, for anyone who hasn't had it yet. The message deletes itself once they post.
* The review is posted in weekly-totals-and-review (the former podcast channel, key ``podcast``; weekly-leaderboard
  if it isn't set up) as a card: their profile picture and name, Week N, each goal with its total, the overall %,
  then their answers. Writing again edits that same card. Members reply below it, in writing or with a voice
  message (Discord's own mic button).
"""

from __future__ import annotations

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
from .router import UserFacingError, route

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
# Three short, optional questions (owner 2026-12-12).
HINT = "Optional. Answer one, two or all three (at least one)."    # owner 2026-12-13
QUESTIONS = (("went_well", "What went well?"), ("didnt", "What was hardest this week?"),     # neutral, works at 100%
             ("change", "What's your focus for next week?"))                                # (owner 2026-12-13)
SAVED = "✅ Your review is posted: {link}"
EMPTY = "Answer at least one question first. 🙂"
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


async def offer(bot: MomentumBot, e: Enrollment) -> bool:
    """Post the silent "Week N done" message with Write my review in the member's goals channel (once a week)."""
    if await bot.repos.messages.get(e.guild_id, OFFER, str(e.id)):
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
    e = await _own(bot, interaction, args)
    await interaction.response.send_modal(c.modal(MODAL_TITLE, c.cid("rv", "save", e.id), [
        c.text_input(label, key, required=False, max_length=ANSWER_MAX, long=True, placeholder=HINT)
        for key, label in QUESTIONS]))


@route("rv", "skip")
async def skip(bot, interaction, args) -> None:
    e = await _own(bot, interaction, args)
    await interaction.response.defer()
    await _drop_offer(bot, e, interaction)


async def card(bot: MomentumBot, e: Enrollment, answers: dict[str, str]) -> discord.Embed:
    """Photo and name, Week N, each goal with its total, the overall %, then the answers (owner 2026-12-12)."""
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
    for key, label in QUESTIONS:
        text = answers.get(key, "").strip()
        if text:
            embed.add_field(name=label, value=text[:1024], inline=False)
    return embed


@route("rv", "save")
async def save(bot, interaction, args) -> None:
    e = await _own(bot, interaction, args)
    values = c.modal_values(interaction)
    answers = {key: values.get(key, "").strip() for key, _ in QUESTIONS}
    if not any(answers.values()):
        raise UserFacingError(EMPTY)
    embed = await card(bot, e, answers)
    s = await bot.repos.guilds.get(e.guild_id)
    key = "podcast" if s and s.channel("podcast") else "weekly_leaderboard"
    channel = await notify.channel_for(bot, key)
    content = f"🏁 {mention(e.user_id)}"     # the member, tappable, never pinged
    ref = await bot.repos.messages.get(e.guild_id, POST, str(e.id))
    msg = None
    if ref and ref[0] == channel.id:
        try:
            msg = channel.get_partial_message(ref[1])
            await msg.edit(content=content, embed=embed, allowed_mentions=NO_MENTIONS)
        except (discord.NotFound, KeyError):
            msg = None
    if msg is None:
        msg = await channel.send(content, embed=embed, silent=True, allowed_mentions=NO_MENTIONS)
        await bot.repos.messages.put(e.guild_id, POST, str(e.id), msg.channel.id, msg.id, bot.clock.now())
    await interaction.response.send_message(SAVED.format(link=msg.jump_url), ephemeral=True)
    await _drop_offer(bot, e)
