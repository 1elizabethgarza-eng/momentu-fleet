"""Pause / Vacation UI: /pause, /resume, the pause panel buttons, and the admin exception review buttons.

Everything is stateless: the planned dates travel in the confirm button's custom_id (mf:pz:ok:<start>:<return>:<id>).
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.calendar import WeekId, format_date
from ..services.pause_svc import PauseError
from . import components as c
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

P = discord.ButtonStyle.primary
S = discord.ButtonStyle.success
D = discord.ButtonStyle.danger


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


async def status_screen(bot: MomentumBot, interaction: discord.Interaction) -> None:
    """Show the member's planned pause (with Change / I'm back) or open the planning form."""
    pauses = await bot.repos.pauses.scheduled_for(_gid(bot, interaction), interaction.user.id)
    if not pauses:
        await interaction.response.send_modal(pause_modal())
        return
    p = pauses[0]
    v = c.view()
    c.button(v, "Change dates", c.cid("pz", "chg", p.id), style=P)
    c.button(v, "I'm back", c.cid("pz", "back"), style=S)
    await reply(interaction, f"Your pause: **{format_date(p.plan.start)}** → back on "
                             f"**{format_date(p.plan.return_date)}**.", view=v)


@route("pz", "open")
async def open_route(bot, interaction, args) -> None:
    await status_screen(bot, interaction)


@route("pz", "chg")
async def change_route(bot, interaction, args) -> None:
    p = await bot.repos.pauses.get(int(args[0]))
    if p is None or p.user_id != interaction.user.id:
        raise UserFacingError("That pause can't be changed any more.")
    await interaction.response.send_modal(pause_modal(p.id, p.plan.start.isoformat(), p.plan.return_date.isoformat()))


@route("pz", "form")
async def form_route(bot, interaction, args) -> None:
    editing = int(args[0]) if args and args[0] != "0" else None
    vals = c.modal_values(interaction)
    start = parse_day(vals.get("start", ""), "First paused day")
    ret = parse_day(vals.get("ret", ""), "Return date")
    try:
        pv = await bot.pause_svc.preview(interaction.user.id, start, ret, bot.clock.now(), editing=editing)
    except PauseError as exc:
        raise UserFacingError(str(exc)) from None
    v = c.view()
    c.button(v, "Confirm pause", c.cid("pz", "ok", start.isoformat(), ret.isoformat(), editing or 0), style=S)
    c.button(v, "Cancel", c.cid("pz", "x"))
    await reply(interaction, "**Review your pause**\n" + "\n".join(f"• {line}" for line in pv.lines), view=v)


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
    await interaction.response.edit_message(
        content=f"✅ Pause saved: back on **{format_date(ret)}**.{note}", view=None)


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


def pause_panel_view() -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, "Plan a Pause", c.cid("pz", "open"), style=P, emoji="🏝️")
    c.button(v, "I'm back", c.cid("pz", "back"), style=S)
    return v


PAUSE_PANEL_TEXT = (
    "🏝️ **Pause / Vacation**\n"
    "Going away? Plan a pause privately. Weeks you haven't joined are skipped with no reminders, and on your "
    "return date you'll get one private welcome-back message. Joining again is always your choice."
)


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

