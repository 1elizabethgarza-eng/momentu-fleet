"""Monthly goals: the offer, the form, the edit list, month end and the 📊 Monthly view (owner request 2026-12-09,
docs/MONTHLY_GOALS_PLAN.md). Every button carries the owner's id and refuses anyone else."""

from __future__ import annotations

import io
import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import discord

from ..domain import monthly as mo
from ..domain.calendar import WeekId, get_zone, local_instant, not_before_morning, registration_closes
from ..domain.goals import format_amount, format_days
from ..render.monthly_chart import MonthBar, Panel, render_big_picture, render_chart
from ..services.monthly_svc import MonthlyError, MonthlyForm
from . import components as c
from .publisher import NO_MENTIONS
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

NOT_YOURS = "These are another member's monthly goals. Only they can change them. 🙂"
OFFER = ("🎯 **Ready to take it up a notch?** Set a **monthly goal**, like 200 calls or 20 workouts, on the days you "
         "choose. I'll split it into each week's card and show your progress on your intro card.")
OFFER_LATER = "No problem. You can add one any time with 🎯 **Monthly goals** on your intro card."
SAVED = "✅ Saved. It joins your goals card next week, with that week's share worked out for you."
UPDATED = "✅ Updated. Your next weeks follow the new numbers."
REMOVED = "🗑️ Removed. Next week's card won't ask for it."
EMPTY_LIST = "You have no monthly goals yet. Tap **➕ Add** to set one."
CHECK_TIME = time(8, 0)      # the monthly check, Sunday 8 AM their time (owner 2026-12-12)
REVIEW_HEAD = "📅 **{next} starts this week. Here's your {month} so far:**"
REVIEW_HIT = "{label}: **{done}/{target}** so far, on pace for **{pace}** 🎉 Want to raise it for {next}?"
REVIEW_OK = "{label}: **{done}/{target}** so far, on pace for **{pace}**. Keep it, or adjust it?"
REVIEW_LOW = ("{label}: **{done}/{target}** so far, on pace for **{pace}**. That's a big number. Steady wins feel "
              "better: want to try **{lower}** in {next}?")
REVIEW_FOOT = "-# No answer keeps the same goal."


def _mine(interaction: discord.Interaction, uid: str) -> int:
    if int(uid) != interaction.user.id:
        raise UserFacingError(NOT_YOURS)
    return int(uid)


def _gid(bot: MomentumBot, interaction: discord.Interaction) -> int:
    return interaction.guild_id or bot.cfg.guild.guild_id


def goal_modal(custom_id: str, *, title: str, goal=None, target: str = "") -> discord.ui.Modal:
    return c.modal(title, custom_id, [
        c.text_input("Goal (an emoji first if you like)", "goal", placeholder="📞 Phone calls", max_length=100,
                     default=f"{goal.emoji} {goal.title}".strip() if goal else ""),
        c.text_input("Monthly target and unit", "target", placeholder="200 calls", max_length=40, default=target),
        c.text_input("Days you'll work on it (blank = every day)", "days", placeholder="Mon, Wed, Thu",
                     required=False, max_length=60, default=format_days(goal.days) if goal else ""),
        c.text_input("Category on your card (optional)", "category", placeholder="Real estate", required=False,
                     max_length=40, default=goal.category if goal else ""),
    ])


def _form(interaction: discord.Interaction) -> MonthlyForm:
    v = c.modal_values(interaction)
    days = v.get("days", "")
    return MonthlyForm(v.get("goal", ""), v.get("target", ""), "" if days.lower() == "every day" else days,
                       v.get("category", ""))


async def after_change(bot: MomentumBot, guild_id: int, user_id: int, interaction: discord.Interaction) -> None:
    """Refresh the intro card and, if next week is set up and still editable, its goals."""
    now = bot.clock.now()
    try:
        ctx = await bot.setup_svc.context(guild_id, user_id, now)
        if ctx.enrollment is not None and ctx.can_edit:
            goals = await bot.repos.enrollments.goals(ctx.enrollment.id)
            new, _ = await bot.setup_svc.monthly.apply_to_goals(guild_id, user_id, ctx.week, goals, [])
            if new != goals:
                await bot.repos.enrollments.replace_goals(ctx.enrollment.id, new, ctx.enrollment.version, now,
                                                          active_days=ctx.enrollment.active_days,
                                                          strict=ctx.enrollment.strict)
                await bot.publisher.refresh_tracker(ctx.enrollment.id)
    except Exception:
        log.exception("monthly goals: next week's card not updated for %s", user_id)
    await refresh_intro(bot, guild_id, user_id, interaction)


async def refresh_intro(bot: MomentumBot, guild_id: int, user_id: int, interaction=None) -> None:
    from .intro_ui import refresh_cards
    intro = await bot.repos.intros.get(guild_id, user_id)
    if intro is None:
        return
    display = getattr(getattr(interaction, "user", None), "display_name", "") or ""
    try:
        await refresh_cards(bot, intro, display)
    except Exception:
        log.exception("monthly goals: intro card not refreshed for %s", user_id)


# ------------------------------------------------------------------ the offer (after the first week)


@route("mo", "offer")
async def offer_yes(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    await interaction.response.send_modal(goal_modal(c.cid("mo", "addm", uid), title="Set a monthly goal"))


@route("mo", "nothx")
async def offer_no(bot, interaction, args) -> None:
    _mine(interaction, args[0])
    try:
        await interaction.message.delete()
    except (discord.HTTPException, AttributeError):
        pass
    await reply(interaction, OFFER_LATER)


# ------------------------------------------------------------------ add / edit / order


def _list_view(uid: int, goals) -> discord.ui.View:
    v = c.view()
    if goals:
        c.select(v, c.cid("mo", "pick", uid), [(f"{g.emoji} {g.title}".strip(), str(g.id), format_days(g.days))
                                               for g in goals], placeholder="Pick a goal to change", row=0)
    c.button(v, "Add", c.cid("mo", "add", uid), emoji="➕", style=discord.ButtonStyle.success, row=1)
    return v


async def _list_text(bot: MomentumBot, guild_id: int, uid: int) -> tuple[str, list]:
    goals = await bot.setup_svc.monthly.goals(guild_id, uid)
    if not goals:
        return EMPTY_LIST, goals
    lines = ["🎯 **Your monthly goals**"]
    month = mo.month_key(await bot.setup_svc.monthly.today(guild_id, uid, bot.clock.now()))
    for g in goals:
        t = await bot.setup_svc.monthly.target(g, month)
        cat = f" · {g.category}" if g.category else ""
        lines.append(f"{g.emoji} **{g.title}** · {format_amount(t)} {g.unit} a month · {format_days(g.days)}{cat}")
    return "\n".join(lines), goals


@route("mo", "list")
async def show_list(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.send_message(text, view=_list_view(uid, goals), ephemeral=True)


@route("mo", "add")
async def add(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    await interaction.response.send_modal(goal_modal(c.cid("mo", "addm", uid), title="Add a monthly goal"))


@route("mo", "addm")
async def add_submit(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    gid = _gid(bot, interaction)
    try:
        await bot.setup_svc.monthly.add(gid, uid, _form(interaction), bot.clock.now())
    except MonthlyError as exc:
        raise UserFacingError(str(exc)) from exc
    await reply(interaction, SAVED)
    offer = getattr(interaction, "message", None)
    if offer is not None and (getattr(offer, "content", "") or "").find(OFFER[:20]) >= 0:
        try:
            await offer.delete()                    # the offer did its job
        except discord.HTTPException:
            pass
    await after_change(bot, gid, uid, interaction)


@route("mo", "pick")
async def pick(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    goal = await bot.setup_svc.monthly.own(int(c.select_values(interaction)[0]), uid)
    v = c.view()
    c.button(v, "Edit", c.cid("mo", "ed", uid, goal.id), emoji="✏️", row=0)
    c.button(v, "Up", c.cid("mo", "up", uid, goal.id), emoji="⬆️", row=0)
    c.button(v, "Down", c.cid("mo", "dn", uid, goal.id), emoji="⬇️", row=0)
    c.button(v, "Remove", c.cid("mo", "rm", uid, goal.id), emoji="🗑️", style=discord.ButtonStyle.danger, row=0)
    c.button(v, "Back", c.cid("mo", "back", uid), row=1)
    await interaction.response.edit_message(content=f"{goal.emoji} **{goal.title}**".strip(), view=v)


@route("mo", "back")
async def back(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.edit_message(content=text, view=_list_view(uid, goals))


@route("mo", "ed")
async def edit(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        goal = await bot.setup_svc.monthly.own(int(args[1]), uid)
    except MonthlyError as exc:
        raise UserFacingError(str(exc)) from exc
    month = mo.month_key(await bot.setup_svc.monthly.today(goal.guild_id, uid, bot.clock.now()))
    target = f"{format_amount(await bot.setup_svc.monthly.target(goal, month))} {goal.unit}"
    await interaction.response.send_modal(goal_modal(c.cid("mo", "edm", uid, goal.id), title="Edit monthly goal",
                                                     goal=goal, target=target))


@route("mo", "edm")
async def edit_submit(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        goal = await bot.setup_svc.monthly.update(int(args[1]), uid, _form(interaction), bot.clock.now())
    except MonthlyError as exc:
        raise UserFacingError(str(exc)) from exc
    await reply(interaction, UPDATED)
    await after_change(bot, goal.guild_id, uid, interaction)


async def _reorder(bot, interaction, args, delta: int) -> None:
    uid = _mine(interaction, args[0])
    try:
        await bot.setup_svc.monthly.move(int(args[1]), uid, delta, bot.clock.now())
    except MonthlyError as exc:
        raise UserFacingError(str(exc)) from exc
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.edit_message(content=text, view=_list_view(uid, goals))
    await refresh_intro(bot, _gid(bot, interaction), uid, interaction)


@route("mo", "up")
async def up(bot, interaction, args) -> None:
    await _reorder(bot, interaction, args, -1)


@route("mo", "dn")
async def down(bot, interaction, args) -> None:
    await _reorder(bot, interaction, args, 1)


@route("mo", "rm")
async def remove(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        await bot.setup_svc.monthly.remove(int(args[1]), uid, bot.clock.now())
    except MonthlyError as exc:
        raise UserFacingError(str(exc)) from exc
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.edit_message(content=f"{REMOVED}\n\n{text}", view=_list_view(uid, goals))
    await after_change(bot, _gid(bot, interaction), uid, interaction)     # next week's card drops it too


@route("mo", "bars")
async def bars(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    gid = _gid(bot, interaction)
    on = not await bot.repos.monthly.month_bars(gid, uid)
    await bot.repos.members.ensure(gid, uid, bot.clock.now())
    await bot.repos.monthly.set_month_bars(gid, uid, on, bot.clock.now())
    await reply(interaction, "📊 Progress bars on." if on else "🔢 Plain numbers on.")
    await refresh_intro(bot, gid, uid, interaction)


# ------------------------------------------------------------------ month end


@route("mo", "set")
async def set_target(bot, interaction, args) -> None:
    """mo:set:{uid}:{goal}:{month}:{value}: the month's target from the month-end buttons."""
    uid = _mine(interaction, args[0])
    try:
        goal = await bot.setup_svc.monthly.own(int(args[1]), uid)
    except MonthlyError as exc:
        raise UserFacingError(str(exc)) from exc
    value = Decimal(args[3])
    await bot.repos.monthly.set_target(goal.id, args[2], value)
    await reply(interaction, f"✅ {goal.emoji} {goal.title}: **{format_amount(value)} {goal.unit}** for "
                             f"{mo.month_name(args[2])}.".replace("✅  ", "✅ "))
    await after_change(bot, goal.guild_id, uid, interaction)


async def review_message(bot: MomentumBot, guild_id: int, uid: int, month: str,
                         today: date) -> tuple[str, discord.ui.View | None]:
    """The monthly check for ``month``, sent a few days before it ends (owner 2026-12-12): progress so far and the
    pace. Buttons set the next month's target; the suggestions follow the pace."""
    svc = bot.setup_svc.monthly
    nxt = mo.next_month(month)
    lines = [REVIEW_HEAD.format(next=mo.month_name(nxt), month=mo.month_name(month))]
    v, row = c.view(timeout=None), 0
    for g in await svc.goals(guild_id, uid):
        if WeekId.parse(g.start_week).monday >= mo.month_end(month):
            continue                                   # it hadn't started yet
        p = await svc.progress(g, month)
        if p.target <= 0:
            continue
        pace = mo.on_pace(p.done, p.target, g.days, min(today, mo.month_end(month) - timedelta(days=1)))
        s = mo.suggest(p.target, pace)
        label = f"{g.emoji} {g.title}".strip()
        args = {"label": label, "done": format_amount(p.done), "target": format_amount(p.target),
                "pace": format_amount(pace), "lower": format_amount(s.lower_to), "next": mo.month_name(nxt)}
        lines.append((REVIEW_LOW if s.nudge_lower else REVIEW_HIT if s.nudge_raise else REVIEW_OK).format(**args))
        if row < 5:
            short = g.title[:18]
            c.button(v, f"Keep {format_amount(p.target)} · {short}", c.cid("mo", "set", uid, g.id, nxt, p.target),
                     row=row, style=discord.ButtonStyle.secondary)
            c.button(v, f"Raise → {format_amount(s.raise_to)}", c.cid("mo", "set", uid, g.id, nxt, s.raise_to),
                     row=row, style=discord.ButtonStyle.success if s.nudge_raise else discord.ButtonStyle.secondary)
            c.button(v, f"Lower → {format_amount(s.lower_to)}", c.cid("mo", "set", uid, g.id, nxt, s.lower_to),
                     row=row, style=discord.ButtonStyle.primary if s.nudge_lower else discord.ButtonStyle.secondary)
            row += 1
    if len(lines) == 1:
        return "", None
    lines.append(REVIEW_FOOT)
    return "\n".join(lines), v


async def queue(bot: MomentumBot, now: datetime) -> None:
    """Every tick: the one-time offer after a member's first week, and the monthly check at 8 AM on the Sunday before
    the week the new month starts in (owner 2026-12-12; it was on the 1st)."""
    gid = bot.cfg.guild.guild_id
    svc = bot.setup_svc.monthly
    # Once after a deploy that adds intro card buttons (v1: 🎯 Monthly goals, v2: 🏁 Number goals, v3: 😀 My Emoji;
    # edits only,
    # no notifications) (owner 2026-12-09).
    await bot.repos.outbox.enqueue(dedupe_key=f"monthly:intros:{gid}:v3", kind="monthly", guild_id=gid,
                                   payload={"what": "intros"}, due=now, now=now)
    # Once: redraw the goals cards (v1 picture, v2 My intro, v3 badge + goals, button rows, v4 ⛵ My Boat and the noon
    # deadline; edits only) (owner 2026-12-09, 2026-12-12).
    await bot.repos.outbox.enqueue(dedupe_key=f"monthly:mindset:{gid}:v2", kind="monthly", guild_id=gid,
                                   payload={"what": "mindset"}, due=now, now=now)
    await bot.repos.outbox.enqueue(dedupe_key=f"monthly:trackers:{gid}:v4", kind="monthly", guild_id=gid,
                                   payload={"what": "trackers"}, due=now, now=now)
    for m in await bot.repos.members.list_bound(gid):
        uid = m.user_id
        tz_name = await svc.timezone(gid, uid, now)
        tz = get_zone(tz_name)
        today = now.astimezone(tz).date()
        goals = await svc.goals(gid, uid)
        first = await bot.repos.monthly.first_week(gid, uid)
        if not goals and first and WeekId.parse(first) < WeekId.of(today):
            await bot.repos.outbox.enqueue(dedupe_key=f"monthly:offer:{gid}:{uid}", kind="monthly", guild_id=gid,
                                           payload={"what": "offer", "user_id": uid},
                                           due=not_before_morning(now, tz), now=now,
                                           not_after=now + timedelta(days=3))
        month = check_month(today)
        if goals and month:
            nxt_week = WeekId.of(today + timedelta(days=1))
            at = local_instant(today, CHECK_TIME, tz)
            if at <= now < registration_closes(nxt_week, tz):
                await bot.repos.outbox.enqueue(dedupe_key=f"monthly:review:{gid}:{uid}:{month}", kind="monthly",
                                               guild_id=gid, payload={"what": "review", "user_id": uid, "month": month},
                                               due=at, now=now, not_after=registration_closes(nxt_week, tz))


def check_month(today: date) -> str | None:
    """The monthly check goes out on the Sunday when sign-up opens for the week that contains the 1st of the new
    month (owner 2026-12-12), so members can adjust next month's number before they set up that week. Returns the
    month ending (the one shown so far), or None on any other day."""
    if today.weekday() != 6:
        return None
    week = WeekId.of(today + timedelta(days=1))
    if not any(d.day == 1 for d in week.days()):
        return None
    return mo.month_key(today)


async def deliver(bot: MomentumBot, payload: dict) -> int:
    from .notify import SkipDelivery
    gid = bot.cfg.guild.guild_id
    if payload["what"] == "intros":
        for m in await bot.repos.members.list_bound(gid):
            await refresh_intro(bot, gid, m.user_id)
        return 0
    if payload["what"] == "mindset":     # the pinned Mindset Reset panel gets its new button (an edit: no ping)
        from .community_ui import refresh_mindset_panel
        await refresh_mindset_panel(bot)
        return 0
    if payload["what"] == "trackers":
        from ..services.accountability_svc import STATUS_LIVE
        week = WeekId.of(bot.clock.now().date())
        es = [e for w in (week, week.next())          # next week's cards are posted on Sunday
              for e in await bot.repos.enrollments.for_week(gid, w, STATUS_LIVE, include_personal=True)]
        for e in es:
            try:
                await bot.publisher.refresh_tracker(e.id)
            except Exception:
                log.exception("goals card not redrawn for %s", e.user_id)
        return 0
    uid = int(payload["user_id"])
    if payload["what"] == "offer":
        if await bot.setup_svc.monthly.goals(gid, uid):
            raise SkipDelivery("already has monthly goals")
        text, v = OFFER, c.view(timeout=None)
        c.button(v, "Set a monthly goal", c.cid("mo", "offer", uid), emoji="🎯", style=discord.ButtonStyle.success)
        c.button(v, "No thanks", c.cid("mo", "nothx", uid))
    else:
        tz = get_zone(await bot.setup_svc.monthly.timezone(gid, uid, bot.clock.now()))
        text, v = await review_message(bot, gid, uid, payload["month"], bot.clock.now().astimezone(tz).date())
        if not text:
            raise SkipDelivery("no monthly goals ran that month")
    channel = await bot.publisher.personal_channel(gid, uid)
    msg = await channel.send(f"<@{uid}>\n{text}", view=v, allowed_mentions=discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(id=uid)]))
    return msg.id


# ------------------------------------------------------------------ 📊 Monthly (goals card)


@route("mo", "view")
async def view_month(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    gid = _gid(bot, interaction)
    svc = bot.setup_svc.monthly
    today = await svc.today(gid, uid, bot.clock.now())
    month = mo.month_key(today)
    goals = await svc.goals(gid, uid)
    reach = await bot.setup_svc.reach.goals(gid, uid)
    if not goals and not reach:
        raise UserFacingError(EMPTY_LIST)
    lines = [f"📊 **{mo.month_name(month)} so far**"] if goals else []
    for g in goals:
        p = await svc.progress(g, month)
        pace = mo.on_pace(p.done, p.target, g.days, today)
        lines.append(f"{g.emoji} {g.title}: **{format_amount(p.done)} of {format_amount(p.target)}** {g.unit} · "
                     f"on pace for {format_amount(pace)}".strip())
    if reach:            # number goals (owner 2026-12-09)
        from .reach_ui import status_lines
        lines += ([""] if lines else []) + await status_lines(bot, gid, uid, today)
    v = c.view()
    if goals:
        for n in (1, 3, 6):
            c.button(v, f"{n} month" + ("s" if n > 1 else ""), c.cid("mo", "chart", uid, n), emoji="📈")
        c.button(v, "Big Picture", c.cid("mo", "big", uid), emoji="📅")      # the whole year (owner 2026-12-12)
    if reach:
        c.button(v, "Number trend", c.cid("rg", "trend", uid), emoji="📉", row=1)
    await interaction.response.send_message("\n".join(lines), view=v, ephemeral=True)


@route("mo", "big")
async def big_picture(bot, interaction, args) -> None:
    """📅 Big Picture (owner 2026-12-12): every monthly goal's year in one image."""
    uid = _mine(interaction, args[0])
    gid = _gid(bot, interaction)
    svc = bot.setup_svc.monthly
    today = await svc.today(gid, uid, bot.clock.now())
    rows = await svc.year_rows(gid, uid, today)
    if not rows:
        raise UserFacingError(EMPTY_LIST)
    png = render_big_picture(today.year, today.month - 1, rows)
    await interaction.response.send_message(file=discord.File(io.BytesIO(png), filename="big-picture.png"),
                                            ephemeral=True, allowed_mentions=NO_MENTIONS)


@route("mo", "chart")
async def chart(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    n = max(1, min(6, int(args[1])))
    gid = _gid(bot, interaction)
    svc = bot.setup_svc.monthly
    month = mo.month_key(await svc.today(gid, uid, bot.clock.now()))
    months = [month]
    for _ in range(n - 1):
        months.insert(0, mo.prev_month(months[0]))
    panels = []
    for g in (await svc.goals(gid, uid))[:4]:
        bars_ = []
        for k in months:
            p = await svc.progress(g, k)
            bars_.append(MonthBar(mo.month_start(k).strftime("%b"), p.done, p.target))
        panels.append(Panel(f"{g.title} ({g.unit})", bars_))
    if not panels:
        raise UserFacingError(EMPTY_LIST)
    png = render_chart(panels)
    await interaction.response.send_message(file=discord.File(io.BytesIO(png), filename="monthly.png"),
                                            ephemeral=True, allowed_mentions=NO_MENTIONS)
