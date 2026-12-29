"""Pause / Vacation UI: /pause, /resume, the pause panel buttons, and the admin exception review buttons.

Everything is stateless: the planned dates travel in the confirm button's custom_id (mf:pz:ok:<start>:<return>:<id>).
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.calendar import WeekId, format_date, local_date
from ..domain.pause import MAX_PAUSE_DAYS
from ..services.pause_svc import PauseError
from . import components as c
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

P = discord.ButtonStyle.primary
S = discord.ButtonStyle.success


def _gid(bot: MomentumBot, interaction: discord.Interaction) -> int:
    return interaction.guild_id or bot.cfg.guild.guild_id


def parse_day(text: str, label: str) -> date:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise UserFacingError(f"{label} must look like 2027-01-18 (year-month-day).") from None


def pause_modal(editing: int = 0, start: str = "", ret: str = "") -> discord.ui.Modal:
    return c.modal("Plan a pause", c.cid("pz", "form", editing), [
        c.text_input("First paused day (YYYY-MM-DD)", "start", default=start, max_length=10, placeholder="2027-01-18"),
        c.text_input("Return date: first day back (YYYY-MM-DD)", "ret", default=ret, max_length=10,
                     placeholder="2027-01-25"),
    ])


# ------------------------------------------------------------------ dropdowns (owner 2026-12-12: no typing dates)

DAYS_SHOWN = 25          # Discord shows 25 options at most
NOT_SURE = "open"        # "Not sure yet": the pause runs until they tap I'm back (stored as the longest pause)
PICK_START = ("⏸️ **Plan a pause.** Pick your first day off.\n-# No reminders while you're away, and one private "
              "welcome-back message when you return. Joining again is always your choice.")
NOT_ABOARD = "You're not in the crew yet, so there's nothing to pause. 🙂 Tap ⚓ **Get Started** first."
PICK_BACK = "⏸️ First day off: **{start}**. When are you back?"


def open_ended(start: date, ret: date) -> bool:
    return (ret - start).days == MAX_PAUSE_DAYS


def describe(start: date, ret: date) -> str:
    until = "until you tap **I'm back**" if open_ended(start, ret) else f"back on **{format_date(ret)}**"
    return f"**{format_date(start)}** → {until}"


async def _today(bot: MomentumBot, interaction: discord.Interaction) -> date:
    from .reminder_ui import _member_zone
    return local_date(bot.clock.now(), await _member_zone(bot, _gid(bot, interaction), interaction.user.id))


def start_view(today: date, editing: int = 0) -> discord.ui.View:
    v = c.view()
    days = [today + timedelta(days=n) for n in range(DAYS_SHOWN)]
    c.select(v, c.cid("pz", "d1", editing),
             [(("Today · " if d == today else "Tomorrow · " if n == 1 else "") + format_date(d), d.isoformat(), "")
              for n, d in enumerate(days)], placeholder="First day off…")
    return v


def back_view(start: date, editing: int = 0) -> discord.ui.View:
    v = c.view()
    opts = [("Not sure yet", NOT_SURE, "Tap I'm back when you return")]
    opts += [(format_date(start + timedelta(days=n)), (start + timedelta(days=n)).isoformat(),
              f"{n} day{'s' if n > 1 else ''} off") for n in range(1, DAYS_SHOWN)]
    c.select(v, c.cid("pz", "d2", editing, start.isoformat()), opts, placeholder="Back on…")
    return v


@route("pz", "d1")
async def pick_start(bot, interaction, args) -> None:
    (value,) = c.select_values(interaction) or [""]
    start = parse_day(value, "First paused day")
    await interaction.response.edit_message(content=PICK_BACK.format(start=format_date(start)),
                                            view=back_view(start, int(args[0]) if args else 0))


@route("pz", "d2")
async def pick_back(bot, interaction, args) -> None:
    editing, start = int(args[0]), date.fromisoformat(args[1])
    (value,) = c.select_values(interaction) or [""]
    ret = start + timedelta(days=MAX_PAUSE_DAYS) if value == NOT_SURE else parse_day(value, "Return date")
    await _review(bot, interaction, start, ret, editing or None, edit=True)


async def _review(bot, interaction, start: date, ret: date, editing: int | None, *, edit: bool = False) -> None:
    try:
        pv = await bot.pause_svc.preview(interaction.user.id, start, ret, bot.clock.now(), editing=editing)
    except PauseError as exc:
        raise UserFacingError(str(exc)) from None
    lines = list(pv.lines)
    if open_ended(start, ret):       # no return date: say so, and skip the dated welcome-back line
        lines = [f"Pause: {describe(start, ret)}."] + [x for x in lines[1:] if "welcome-back" not in x]
    v = c.view()
    c.button(v, "Confirm pause", c.cid("pz", "ok", start.isoformat(), ret.isoformat(), editing or 0), style=S)
    c.button(v, "Cancel", c.cid("pz", "x"))
    text = "**Review your pause**\n" + "\n".join(f"• {line}" for line in lines)
    if edit:
        await interaction.response.edit_message(content=text, view=v)
    else:
        await reply(interaction, text, view=v)


async def status_screen(bot: MomentumBot, interaction: discord.Interaction) -> None:
    """Show the member's planned pause (with Change / I'm back) or the day picker."""
    gid, uid = _gid(bot, interaction), interaction.user.id
    pauses = await bot.repos.pauses.scheduled_for(gid, uid)
    member = await bot.repos.members.get(gid, uid)
    if not pauses and (member is None or not member.personal_channel_id) \
            and await bot.repos.members.prefs_for(gid, uid, WeekId(9999, 1)) is None:
        v = c.view()
        c.button(v, "Get Started", c.cid("gs", "open"), style=S, emoji="⚓")
        await reply(interaction, NOT_ABOARD, view=v)
        return
    if not pauses:
        await reply(interaction, PICK_START, view=start_view(await _today(bot, interaction)))
        return
    p = pauses[0]
    v = c.view()
    c.button(v, "Change dates", c.cid("pz", "chg", p.id), style=P)
    c.button(v, "I'm back", c.cid("pz", "back"), style=S)
    await reply(interaction, f"Your pause: {describe(p.plan.start, p.plan.return_date)}.", view=v)


@route("pz", "open")
async def open_route(bot, interaction, args) -> None:
    await status_screen(bot, interaction)


@route("pz", "chg")
async def change_route(bot, interaction, args) -> None:
    p = await bot.repos.pauses.get(int(args[0]))
    if p is None or p.user_id != interaction.user.id:
        raise UserFacingError("That pause can't be changed any more.")
    await reply(interaction, PICK_START, view=start_view(await _today(bot, interaction), p.id))


@route("pz", "form")
async def form_route(bot, interaction, args) -> None:
    editing = int(args[0]) if args and args[0] != "0" else None
    vals = c.modal_values(interaction)
    start = parse_day(vals.get("start", ""), "First paused day")
    ret = parse_day(vals.get("ret", ""), "Return date")
    await _review(bot, interaction, start, ret, editing)


@route("pz", "ok")
async def confirm_route(bot, interaction, args) -> None:
    start, ret, editing = date.fromisoformat(args[0]), date.fromisoformat(args[1]), int(args[2])
    now = bot.clock.now()
    try:
        pv = await bot.pause_svc.preview(interaction.user.id, start, ret, now, editing=editing or None)
        if editing:
            requests = await bot.pause_svc.change(interaction.user.id, editing, pv, now)
        else:
            _, requests = await bot.pause_svc.confirm(interaction.user.id, pv, now)
    except PauseError as exc:
        raise UserFacingError(str(exc)) from None
    note = " An admin will review the days in weeks you already joined." if requests else ""
    from .notify import delete_sent_prefix
    gid = interaction.guild_id or bot.cfg.guild.guild_id
    await delete_sent_prefix(bot, interaction.user.id, f"reg:{gid}:{interaction.user.id}:")   # Sunday reminder: done
    await delete_sent_prefix(bot, interaction.user.id, f"quiet:{gid}:{interaction.user.id}:")
    await interaction.response.edit_message(
        content=f"✅ Pause saved: {describe(start, ret)}.{note}", view=None)


@route("pz", "x")
async def cancel_route(bot, interaction, args) -> None:
    await interaction.response.edit_message(content="No changes made.", view=None)


@route("pz", "back")
async def back_route(bot, interaction, args) -> None:
    try:
        n = await bot.pause_svc.resume(interaction.user.id, bot.clock.now())
    except PauseError as exc:
        raise UserFacingError(str(exc)) from None
    text = "Welcome back! Your pause is cancelled." if n else "You don't have a pause planned."
    if interaction.message is not None and interaction.message.flags.ephemeral:
        await interaction.response.edit_message(content=text, view=None)
    else:
        await reply(interaction, text)


# ------------------------------------------------------------------ admin exception review


@route("pr", "dec")
async def decide_route(bot, interaction, args) -> None:
    from .admin_cmds import is_admin_interaction
    if not await is_admin_interaction(bot, interaction):
        raise UserFacingError("Only Momentum Crew admins can review pause requests.")
    try:
        summary = await bot.pause_svc.decide(int(args[0]), interaction.user.id, args[1], bot.clock.now())
    except PauseError as exc:
        raise UserFacingError(str(exc)) from None
    await bot.worker.deliver(f"pause_decision:{args[0]}")
    await interaction.response.edit_message(content=f"Done ({args[1]}). Member was told: {summary}", view=None)


# ------------------------------------------------------------------ panel and commands


# Discord opens a channel at the bottom, so its last post welcomes new people and sends them to the top. It's also where
# members pause: they never have to read the rules first. Two boxes, green for new people and yellow for the pause; the
# banner does the shouting because Discord's buttons have one size (owner 2026-12-29).
READ_FIRST = "📖 Read this first"
PAUSE_BANNER = "going_away.png"
PAUSE_BANNER_FILE = Path(__file__).resolve().parent.parent / "assets" / PAUSE_BANNER
COLOR_WELCOME, COLOR_PAUSE = 0x2EA056, 0xFABE32


def welcome_text(top_url: str | None) -> str:
    steps = ["## New here?", f"1. Tap **{READ_FIRST}** (it takes you to the top)",
             "2. Tap ⚓ **Get Started**"] if top_url else ["## New here?", "Tap ⚓ **Get Started**"]
    return "\n".join(["# Welcome aboard! 👋", *steps])


def pause_banner() -> discord.File:
    return discord.File(PAUSE_BANNER_FILE, PAUSE_BANNER)


def welcome_view(top_url: str | None) -> discord.ui.LayoutView:
    """The whole post: send it with pause_banner() and no other text (Discord allows none next to boxes)."""
    ui = discord.ui
    start, pause = ui.ActionRow(), ui.ActionRow()
    if top_url:
        c.link(start, READ_FIRST, top_url)
    c.button(start, "Get Started", c.cid("gs", "open"), style=S, emoji="⚓")
    c.button(pause, "Plan a Pause", c.cid("pz", "open"), style=P, emoji="⏸️")      # gray was hard to see
    c.button(pause, "I'm back", c.cid("pz", "back"), style=S)
    banner = ui.MediaGallery(discord.MediaGalleryItem(
        f"attachment://{PAUSE_BANNER}", description="Going away? Take a break. Your spot is safe."))
    v = ui.LayoutView(timeout=None)
    v.add_item(ui.Container(ui.TextDisplay(welcome_text(top_url)), start, accent_colour=COLOR_WELCOME))
    v.add_item(ui.Container(banner, ui.TextDisplay("Back early? Tap **I'm back**"), pause, accent_colour=COLOR_PAUSE))
    return v


async def first_post(channel) -> str | None:
    """Link to the channel's oldest post."""
    async for m in channel.history(limit=1, oldest_first=True):
        return m.jump_url
    return None


def register(bot: MomentumBot) -> None:
    @app_commands.command(name="pause", description="Plan, view or change a pause (vacation)")
    @app_commands.guild_only()
    async def pause_cmd(interaction: discord.Interaction) -> None:
        tz_ok = await bot.repos.members.prefs_for(_gid(bot, interaction), interaction.user.id, WeekId(9999, 1))
        if tz_ok is None:
            await reply(interaction, "First run **/setup** to choose your time zone.")
            return
        await status_screen(bot, interaction)

    @app_commands.command(name="resume", description="End your pause early")
    @app_commands.guild_only()
    async def resume_cmd(interaction: discord.Interaction) -> None:
        await back_route(bot, interaction, [])

    bot.tree.add_command(pause_cmd, guild=bot.guild_obj)
    bot.tree.add_command(resume_cmd, guild=bot.guild_obj)

