"""Strict mode plan card (owner request 2026-12-09).

* A Strict mode member publishes a check-in under 100%: an orange card appears in their goals channel, silently,
  with one question (a different one each weekday) and a **✍️ Write my plan** button. A short plan is fine.
* The plan is written into the card itself (a silent edit): visible to anyone who visits, no pings.
* No plan, no next check-in: the next day's check-in asks for the plan first.
* The card is deleted when they publish the next day's check-in. No card on the last day of their week (the
  review button comes instead), and none for a rest-day report.
* Late joiners ("just for me" weeks) can turn on Strict mode too and get the same; there's no challenge to lose.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

import discord

from ..domain.enrollment import EnrollmentStatus
from ..render.receipt import day_counts
from . import components as c
from .publisher import NO_MENTIONS
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot
    from ..db.repos.enrollments import Enrollment

log = logging.getLogger(__name__)

COLOR = 0xFF8A3D           # the logo's orange
TITLE = "You missed 100% today. No excuses."
QUESTIONS = (              # Monday .. Sunday (by the day checked in)
    "What got in the way today, and what's your fix?",
    "Which goal will you do first tomorrow, and when exactly?",
    "What can you cut or simplify so 100% is realistic?",
    "If tomorrow goes wrong, what's your backup plan?",
    "What would the person who hits 100% do differently tonight?",
    "What's the one thing that would make tomorrow easy to win?",
    "Who or what can hold you accountable tomorrow?",
)
WRITE = "Write my plan"
EDIT = "Edit my plan"
MODAL_TITLE = "Your plan for tomorrow"
FIELD = "Your plan (short is fine)"
PLAN_MAX = 500
SAVED = "✅ Plan saved. Now go hit 100%."
NEED_PLAN = "✍️ **Write your plan first.** Strict mode: your plan for tomorrow comes before your next check-in."
NOT_YOURS = "That plan belongs to another member. 🙂"


def question(day: date) -> str:
    return QUESTIONS[day.weekday()]


def card(day: date, plan: str | None) -> discord.Embed:
    text = question(day)
    if plan:
        text += "\n\n" + "\n".join(f"> {line}" if line.strip() else ">" for line in plan.splitlines())
    return discord.Embed(title=TITLE, description=text, color=COLOR)


def card_view(eid: int, day: date, written: bool) -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, EDIT if written else WRITE, c.cid("pl", "open", eid, day.isoformat()),
             style=discord.ButtonStyle.secondary if written else discord.ButtonStyle.primary, emoji="✍️")
    return v


async def _delete(bot: MomentumBot, channel_id: int, message_id: int) -> None:
    try:
        ch = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
        await ch.get_partial_message(message_id).delete()
    except (discord.HTTPException, KeyError):
        pass


async def require_plan(bot: MomentumBot, interaction: discord.Interaction, e: Enrollment, day: date) -> bool:
    """Strict mode: a check-in for a later day waits until the open plan is written. When blocked, answers privately
    with a Write my plan button (works even if the card was deleted) and returns True."""
    p = await bot.repos.plans.unwritten_before(e.id, day)
    if p is None:
        return False
    v = c.view()
    c.button(v, WRITE, c.cid("pl", "open", e.id, p.local_date.isoformat()), style=discord.ButtonStyle.primary,
             emoji="✍️")
    await reply(interaction, NEED_PLAN, view=v)
    return True


async def after_publish(bot: MomentumBot, e: Enrollment, day: date, created: bool) -> None:
    """Called after a check-in is saved. Clears older cards on a new check-in, then posts today's when under 100%."""
    now = bot.clock.now()
    if created:
        for old in await bot.repos.plans.open_before(e.id, day):
            await _delete(bot, old.channel_id, old.message_id)
            await bot.repos.plans.clear(e.id, old.local_date, now)
    if not e.strict or e.status != EnrollmentStatus.ENROLLED:
        return
    wd = await bot.tracker_svc.week_data(e.id, now, with_badges=False)
    report = next((r for r in wd.reports if r.local_date == day), None)
    done, reported = day_counts(wd.goals, wd.entries, day)
    existing = await bot.repos.plans.get(e.id, day)
    from .review_ui import is_last_day
    if report is None or not report.required or done >= reported or is_last_day(e, day):
        if existing is not None:              # a correction brought the day to 100%: the card goes
            await _delete(bot, existing.channel_id, existing.message_id)
            await bot.repos.plans.clear(e.id, day, now)
        return
    if existing is not None:
        return
    from .private_thread import destination
    channel, _ = await destination(bot, e.guild_id, e.user_id)
    msg = await channel.send(embed=card(day, None), view=card_view(e.id, day, False), silent=True,
                             allowed_mentions=NO_MENTIONS)
    await bot.repos.plans.create(e.id, day, msg.channel.id, msg.id, now)


async def _own(bot, interaction, args):
    e = await bot.repos.enrollments.get(int(args[0]))
    if e is None or e.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOURS)
    day = date.fromisoformat(args[1])
    p = await bot.repos.plans.get(e.id, day)
    if p is None:
        raise UserFacingError("That plan card is gone. 🙂")
    return e, day, p


@route("pl", "open")
async def open_box(bot, interaction, args) -> None:
    e, day, p = await _own(bot, interaction, args)
    await interaction.response.send_modal(c.modal(MODAL_TITLE, c.cid("pl", "save", e.id, day.isoformat()), [
        c.text_input(FIELD, "plan", default=p.plan_text or "", max_length=PLAN_MAX, placeholder=question(day),
                     long=True)]))


@route("pl", "save")
async def save(bot, interaction, args) -> None:
    e, day, p = await _own(bot, interaction, args)
    text = c.modal_values(interaction).get("plan", "").strip()
    if not text:
        raise UserFacingError("Write at least a line. 🙂")
    await bot.repos.plans.write(e.id, day, text, bot.clock.now())
    try:
        ch = bot.get_channel(p.channel_id) or await bot.fetch_channel(p.channel_id)
        await ch.get_partial_message(p.message_id).edit(embed=card(day, text), view=card_view(e.id, day, True))
    except (discord.HTTPException, KeyError) as exc:
        log.info("Plan card %s/%s not updated: %s", e.id, day, exc)
    await interaction.response.send_message(SAVED, ephemeral=True)
