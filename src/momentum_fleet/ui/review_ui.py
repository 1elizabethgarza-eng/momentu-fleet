"""Weekly review (owner request 2026-12-08).

In the old group everyone posted their week's totals in a shared channel with a short review underneath. Now:
* When a member publishes the check-in for the LAST required day of their week, a silent message with their totals
  and one button, **📝 Write my review**, appears in their goals channel. Backup: Sunday 6 PM their time, for anyone
  who hasn't had it yet (a missed last day, for instance).
* The button opens a box; the review is posted in weekly-leaderboard, silently, with their totals on top. Writing
  again edits that same post. The member's own channel stays clean: only the small offer message lands there.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import discord

from ..domain import enrollment as enr
from ..domain.calendar import WeekId, get_zone, local_date
from ..domain.enrollment import EnrollmentStatus
from ..domain.scoring import format_percent, score_week
from ..render.layout import mention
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
REVIEW_MAX = 1000

OFFER_TEXT = "🏁 **Week {week} done!** · {totals}"
BUTTON = "Write my review"
MODAL_TITLE = "Your week in review"
FIELD = "How did your week go?"
PLACEHOLDER = "What went well, what was hard, what you'll fix next week…"
POST_TEXT = "🏁 {member} · **Week {week}** · {totals}\n{review}"
SAVED = "✅ Your review is posted: {link}"
NOT_YOURS = "That review button belongs to another member. 🙂"


async def totals(bot: MomentumBot, e: Enrollment) -> str:
    wd = await bot.tracker_svc.week_data(e.id, bot.clock.now(), with_badges=False)
    s = score_week(list(wd.goals), list(wd.entries), e.week)
    return f"{s.completed}/{s.total} goals · {format_percent(s.progress, 0)}"


def is_last_day(e: Enrollment, day) -> bool:
    days = enr.required_days(e.week, e.active_days, e.first_allowed_date)
    return bool(days) and day == max(days)


async def offer(bot: MomentumBot, e: Enrollment) -> bool:
    """Post the silent "Week N done" message with the review button in the member's goals channel (once a week)."""
    if await bot.repos.messages.get(e.guild_id, OFFER, str(e.id)):
        return False
    v = c.view(timeout=None)
    c.button(v, BUTTON, c.cid("rv", "open", e.id), style=discord.ButtonStyle.success, emoji="📝")
    try:
        channel = await bot.publisher.personal_channel(e.guild_id, e.user_id)
        msg = await channel.send(OFFER_TEXT.format(week=e.week.iso_week, totals=await totals(bot, e)), view=v,
                                 silent=True, allowed_mentions=NO_MENTIONS)
    except Exception as exc:   # no channel or no access: try again on the next sweep
        log.info("Review offer for enrollment %s not posted: %s", e.id, exc)
        return False
    await bot.repos.messages.put(e.guild_id, OFFER, str(e.id), msg.channel.id, msg.id, bot.clock.now())
    return True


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
        c.text_input(FIELD, "review", max_length=REVIEW_MAX, placeholder=PLACEHOLDER, long=True)]))


@route("rv", "save")
async def save(bot, interaction, args) -> None:
    e = await _own(bot, interaction, args)
    text = c.modal_values(interaction).get("review", "").strip()
    if not text:
        raise UserFacingError("Write a few words first. 🙂")
    review = "\n".join(f"> {line}" if line.strip() else ">" for line in text.splitlines())
    content = POST_TEXT.format(member=mention(e.user_id), week=e.week.iso_week, totals=await totals(bot, e),
                               review=review)
    channel = await notify.channel_for(bot, "weekly_leaderboard")
    ref = await bot.repos.messages.get(e.guild_id, POST, str(e.id))
    msg = None
    if ref:
        try:
            msg = channel.get_partial_message(ref[1])
            await msg.edit(content=content, allowed_mentions=NO_MENTIONS)
        except (discord.NotFound, KeyError):
            msg = None
    if msg is None:
        msg = await channel.send(content, silent=True, allowed_mentions=NO_MENTIONS)
        await bot.repos.messages.put(e.guild_id, POST, str(e.id), msg.channel.id, msg.id, bot.clock.now())
    await interaction.response.send_message(SAVED.format(link=msg.jump_url), ephemeral=True)

