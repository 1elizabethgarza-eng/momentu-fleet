"""Number goals (reach a number): the form, the edit list and the 📉 trend (owner request 2026-12-09,
docs/REACH_GOALS_PLAN.md). Every button carries the owner's id and refuses anyone else."""

from __future__ import annotations

import io
from datetime import date
from typing import TYPE_CHECKING

import discord

from ..domain import reach as rc
from ..domain.goals import format_days
from ..render.reach_chart import Trend, render_trend
from ..services.reach_svc import ReachError, ReachForm
from . import components as c
from .monthly_ui import after_change, refresh_intro
from .publisher import NO_MENTIONS
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

NOT_YOURS = "These are another member's number goals. Only they can change them. 🙂"
SAVED = ("✅ Saved. It joins your goals card next week. On your chosen days, check it in and type your number: "
         "logging it counts as done.")
UPDATED = "✅ Updated."
REMOVED = "🗑️ Removed. Next week's card won't ask for it."
EMPTY_LIST = ("You have no number goals yet. Tap **➕ Add** to set one, like **⚖️ Weight 185 to 150 lb** or "
              "**🏃 5K 30:00 to 25:00 min**.")


def _mine(interaction: discord.Interaction, uid: str) -> int:
    if int(uid) != interaction.user.id:
        raise UserFacingError(NOT_YOURS)
    return int(uid)


def _gid(bot: MomentumBot, interaction: discord.Interaction) -> int:
    return interaction.guild_id or bot.cfg.guild.guild_id


def _range_text(goal) -> str:
    unit = f" {goal.unit}" if goal.unit else ""
    return f"{rc.format_value(goal.start, goal.is_time)} to {rc.format_value(goal.target, goal.is_time)}{unit}"


def goal_modal(custom_id: str, *, title: str, goal=None) -> discord.ui.Modal:
    deadline = f"{goal.deadline:%b} {goal.deadline.day} {goal.deadline.year}" if goal and goal.deadline else ""
    return c.modal(title, custom_id, [
        c.text_input("Goal (an emoji first if you like)", "goal", placeholder="⚖️ Weight", max_length=100,
                     default=f"{goal.emoji} {goal.title}".strip() if goal else ""),
        c.text_input("Where you are now → your target, with unit", "range", placeholder="185 to 150 lb",
                     max_length=60, default=_range_text(goal) if goal else ""),
        c.text_input("Days you'll log the number (blank = every day)", "days", placeholder="Mon",
                     required=False, max_length=60, default=format_days(goal.days) if goal else ""),
        c.text_input("By when? (optional)", "deadline", placeholder="Mar 1", required=False, max_length=30,
                     default=deadline),
        c.text_input("Category on your card (optional)", "category", placeholder="Health", required=False,
                     max_length=40, default=goal.category if goal else ""),
    ])


def _form(interaction: discord.Interaction) -> ReachForm:
    v = c.modal_values(interaction)
    days = v.get("days", "")
    return ReachForm(v.get("goal", ""), v.get("range", ""), "" if days.lower() == "every day" else days,
                     v.get("deadline", ""), v.get("category", ""))


async def status_lines(bot: MomentumBot, guild_id: int, uid: int, today: date) -> list[str]:
    svc = bot.setup_svc.reach
    lines = ["🏁 **Number goals**"]
    for g in await svc.goals(guild_id, uid):
        s = await svc.status(g, today)
        label = f"{g.emoji} {g.title}".strip()
        now_ = f"**{s.value(s.current)}{s.unit}**" if s.logged else f"{s.value(s.current)}{s.unit} (start)"
        line = f"{label}: {now_} → {s.value(g.target)}{s.unit} · {rc.change_text(g.start, s.current, g.is_time)}"
        if s.reached:
            line += " · ✅ reached"
        elif s.deadline_text():
            line += f" · {s.deadline_text()}"
        lines.append(line)
    return lines


# ------------------------------------------------------------------ list / add / edit / order


def _list_view(uid: int, goals) -> discord.ui.View:
    v = c.view()
    if goals:
        c.select(v, c.cid("rg", "pick", uid), [(f"{g.emoji} {g.title}".strip(), str(g.id), _range_text(g))
                                               for g in goals], placeholder="Pick a goal to change", row=0)
    c.button(v, "Add", c.cid("rg", "add", uid), emoji="➕", style=discord.ButtonStyle.success, row=1)
    return v


async def _list_text(bot: MomentumBot, guild_id: int, uid: int) -> tuple[str, list]:
    goals = await bot.setup_svc.reach.goals(guild_id, uid)
    if not goals:
        return EMPTY_LIST, goals
    lines = ["🏁 **Your number goals**"]
    for g in goals:
        when = f" · by {g.deadline:%b} {g.deadline.day}" if g.deadline else ""
        cat = f" · {g.category}" if g.category else ""
        lines.append(f"{g.emoji} **{g.title}** · {_range_text(g)} · log on {format_days(g.days)}{when}{cat}".strip())
    return "\n".join(lines), goals


@route("rg", "list")
async def show_list(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.send_message(text, view=_list_view(uid, goals), ephemeral=True)


@route("rg", "add")
async def add(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    await interaction.response.send_modal(goal_modal(c.cid("rg", "addm", uid), title="Add a number goal"))


@route("rg", "addm")
async def add_submit(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    gid = _gid(bot, interaction)
    try:
        await bot.setup_svc.reach.add(gid, uid, _form(interaction), bot.clock.now())
    except ReachError as exc:
        raise UserFacingError(str(exc)) from exc
    await reply(interaction, SAVED)
    await after_change(bot, gid, uid, interaction)


@route("rg", "pick")
async def pick(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        goal = await bot.setup_svc.reach.own(int(c.select_values(interaction)[0]), uid)
    except ReachError as exc:
        raise UserFacingError(str(exc)) from exc
    v = c.view()
    c.button(v, "Edit", c.cid("rg", "ed", uid, goal.id), emoji="✏️", row=0)
    c.button(v, "Up", c.cid("rg", "up", uid, goal.id), emoji="⬆️", row=0)
    c.button(v, "Down", c.cid("rg", "dn", uid, goal.id), emoji="⬇️", row=0)
    c.button(v, "Remove", c.cid("rg", "rm", uid, goal.id), emoji="🗑️", style=discord.ButtonStyle.danger, row=0)
    c.button(v, "Back", c.cid("rg", "back", uid), row=1)
    await interaction.response.edit_message(content=f"{goal.emoji} **{goal.title}**".strip(), view=v)


@route("rg", "back")
async def back(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.edit_message(content=text, view=_list_view(uid, goals))


@route("rg", "ed")
async def edit(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        goal = await bot.setup_svc.reach.own(int(args[1]), uid)
    except ReachError as exc:
        raise UserFacingError(str(exc)) from exc
    await interaction.response.send_modal(goal_modal(c.cid("rg", "edm", uid, goal.id), title="Edit number goal",
                                                     goal=goal))


@route("rg", "edm")
async def edit_submit(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        goal = await bot.setup_svc.reach.update(int(args[1]), uid, _form(interaction), bot.clock.now())
    except ReachError as exc:
        raise UserFacingError(str(exc)) from exc
    await reply(interaction, UPDATED)
    await after_change(bot, goal.guild_id, uid, interaction)


async def _reorder(bot, interaction, args, delta: int) -> None:
    uid = _mine(interaction, args[0])
    try:
        await bot.setup_svc.reach.move(int(args[1]), uid, delta, bot.clock.now())
    except ReachError as exc:
        raise UserFacingError(str(exc)) from exc
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.edit_message(content=text, view=_list_view(uid, goals))
    await refresh_intro(bot, _gid(bot, interaction), uid, interaction)


@route("rg", "up")
async def up(bot, interaction, args) -> None:
    await _reorder(bot, interaction, args, -1)


@route("rg", "dn")
async def down(bot, interaction, args) -> None:
    await _reorder(bot, interaction, args, 1)


@route("rg", "rm")
async def remove(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    try:
        await bot.setup_svc.reach.remove(int(args[1]), uid, bot.clock.now())
    except ReachError as exc:
        raise UserFacingError(str(exc)) from exc
    text, goals = await _list_text(bot, _gid(bot, interaction), uid)
    await interaction.response.edit_message(content=f"{REMOVED}\n\n{text}", view=_list_view(uid, goals))
    await after_change(bot, _gid(bot, interaction), uid, interaction)


# ------------------------------------------------------------------ 📉 trend


@route("rg", "trend")
async def trend(bot, interaction, args) -> None:
    uid = _mine(interaction, args[0])
    gid = _gid(bot, interaction)
    trends = []
    for g in (await bot.setup_svc.reach.goals(gid, uid))[:4]:
        unit = f" ({g.unit})" if g.unit else ""
        trends.append(Trend(f"{g.title}{unit}", g.start, g.target, await bot.repos.reach.readings(g.id),
                            fmt=lambda v, t=g.is_time: rc.format_value(v, t)))
    if not trends:
        raise UserFacingError(EMPTY_LIST)
    png = render_trend(trends)
    await interaction.response.send_message(file=discord.File(io.BytesIO(png), filename="trend.png"),
                                            ephemeral=True, allowed_mentions=NO_MENTIONS)
