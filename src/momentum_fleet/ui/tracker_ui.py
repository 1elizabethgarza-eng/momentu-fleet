"""Tracker buttons: Update (owner only), View Goal Details, View History, page navigation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WeekId, format_date
from ..domain.scoring import format_percent
from ..render.details import render_details
from ..render.layout import CONTENT_MAX, clamp_page, truncate
from ..texts.messages import NOT_YOUR_TRACKER
from . import components as c
from . import picture_ui
from .router import UserFacingError, route

if TYPE_CHECKING:
    from ..bot import MomentumBot


async def _enrollment(bot: MomentumBot, eid: str):
    e = await bot.repos.enrollments.get(int(eid))
    if e is None:
        raise UserFacingError("That tracker no longer exists.")
    return e


@route("trk", "upd")
async def update(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    e = await _enrollment(bot, args[0])
    if e.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOUR_TRACKER)
    from .checkin_ui import show_editor
    await show_editor(bot, interaction, e.id, None, new_message=True)


@route("trk", "pg")
async def page(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    e = await _enrollment(bot, args[0])
    wd = await bot.tracker_svc.week_data(e.id, bot.clock.now())
    embeds, v, _ = bot.publisher.render(wd, int(args[1]))
    if e.user_id == interaction.user.id:
        await interaction.response.edit_message(embeds=embeds, view=v)
    else:  # viewers page privately so the shared message doesn't jump around
        await interaction.response.send_message(embeds=embeds, ephemeral=True)


@route("trk", "style")
async def style(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    """Switch the member's goals card between daily squares and numbers only (saved for every week)."""
    e = await _enrollment(bot, args[0])
    if e.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOUR_TRACKER)
    now = bot.clock.now()
    on = not await bot.repos.members.numbers_only(e.guild_id, e.user_id)
    await bot.repos.members.set_numbers_only(e.guild_id, e.user_id, on, now)
    wd = await bot.tracker_svc.week_data(e.id, now)
    embeds, v, _ = bot.publisher.render(wd)
    await interaction.response.edit_message(embeds=embeds, view=v)


# Owner 2026-12-09: each member picks the color of the done squares on their card; the week's color stays on
# the side bar. ⬛ is left out: the card uses it for pending days.
CARD_COLORS = (("🟩", "Green"), ("🟦", "Blue"), ("🟪", "Purple"), ("🟧", "Orange"), ("🟨", "Yellow"),
               ("🟥", "Red"), ("🟫", "Brown"))
WEEK_COLOR = "week"


@route("trk", "color")
async def color(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    e = await _enrollment(bot, args[0])
    if e.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOUR_TRACKER)
    v = c.view()
    for i, (square, name) in enumerate(CARD_COLORS):
        c.button(v, name, c.cid("trk", "colset", e.id, i), emoji=square, row=i // 4)
    c.button(v, "Week's color", c.cid("trk", "colset", e.id, WEEK_COLOR), emoji="🔄", row=2)
    c.button(v, picture_ui.BUTTON, c.cid("pic", "open"), style=discord.ButtonStyle.primary, emoji="🖼️", row=3)
    await interaction.response.send_message("🎨 **My look**\nPick a color for your squares, or change your picture:",
                                            view=v, ephemeral=True)


@route("trk", "colset")
async def color_set(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    e = await _enrollment(bot, args[0])
    if e.user_id != interaction.user.id:
        raise UserFacingError(NOT_YOUR_TRACKER)
    square = None if args[1] == WEEK_COLOR else CARD_COLORS[int(args[1])][0]
    await bot.repos.members.set_card_color(e.guild_id, e.user_id, square, bot.clock.now())
    await interaction.response.edit_message(content=f"{square or '🔄'} Saved. Your card is updating.", view=None)
    await bot.publisher.refresh_tracker(e.id)


@route("trk", "noop")
async def noop(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    await interaction.response.defer()


@route("trk", "det")
async def details(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    e = await _enrollment(bot, args[0])
    wd = await bot.tracker_svc.week_data(e.id, bot.clock.now())
    pages = render_details(wd.goals, wd.entries, e.week)
    p = clamp_page(int(args[1]) if len(args) > 1 else 0, len(pages))
    embed = discord.Embed(title=f"Goal details · {e.week.short}", description=pages[p], color=wd.theme.accent_int)
    v = c.view()
    if len(pages) > 1:
        c.button(v, "◀ Prev", c.cid("trk", "det", e.id, max(0, p - 1)), disabled=p == 0)
        c.button(v, f"{p + 1}/{len(pages)}", c.cid("trk", "noop", e.id), disabled=True)
        c.button(v, "Next ▶", c.cid("trk", "det", e.id, min(len(pages) - 1, p + 1)), disabled=p >= len(pages) - 1)
    ephemeral_origin = interaction.message is not None and interaction.message.flags.ephemeral
    if ephemeral_origin:
        await interaction.response.edit_message(embed=embed, view=v)
    else:
        await interaction.response.send_message(embed=embed, view=v, ephemeral=True)


def history_text(bot: MomentumBot, weeks) -> str:
    if not weeks:
        return "No challenge weeks yet."
    lines = ["**History** (newest first)"]
    for wd in weeks:
        e = wd.enrollment
        s = wd.score
        status = {"lost": " · 🚩 challenge lost", "withdrawn": " · withdrawn"}.get(str(e.status), "")
        lines.append(f"{wd.theme.square} **{e.week}** · {format_percent(s.progress, 1)} · "
                     f"{s.completed}/{s.total} goals · {len(wd.reports)} check-ins{status}")
    return "\n".join(lines)


@route("trk", "his")
async def history(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    e = await _enrollment(bot, args[0])
    await show_history(bot, interaction, e.guild_id, e.user_id)


async def show_history(bot: MomentumBot, interaction: discord.Interaction, guild_id: int, user_id: int) -> None:
    weeks = await bot.tracker_svc.history(guild_id, user_id, bot.clock.now())
    v = c.view()
    c.select(v, c.cid("his", "wk", user_id), [(str(wd.enrollment.week), str(wd.enrollment.week),
                                              format_percent(wd.score.progress, 1)) for wd in weeks],
             placeholder="Open a week…")
    await interaction.response.send_message(truncate(history_text(bot, weeks), CONTENT_MAX), view=v, ephemeral=True)


@route("his", "wk")
async def history_week(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    user_id = int(args[0])
    week = WeekId.parse(c.select_values(interaction)[0])
    wd = await bot.tracker_svc.week_of(interaction.guild_id or bot.cfg.guild.guild_id, user_id, week, bot.clock.now())
    if wd is None:
        raise UserFacingError("That week has no data.")
    e = wd.enrollment
    lines = [f"{wd.theme.square} **{e.week}** · {wd.theme.name} week · {format_percent(wd.score.progress, 1)}"]
    ref = await bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
    lines.append(f"[Weekly tracker]({c.jump(e.guild_id, ref[0], ref[1])})" if ref else "Weekly tracker: unavailable")
    member = await bot.repos.members.get(e.guild_id, e.user_id)
    for r in wd.reports:
        timing = "voluntary" if not r.required else ("on time" if r.on_time else "late")
        link = (f" · [summary]({c.jump(e.guild_id, member.personal_channel_id, r.receipt_message_id)})"
                if r.receipt_message_id and member and member.personal_channel_id else "")
        photos = sorted({(ev.channel_id, ev.message_id) for ev in wd.evidence
                         if ev.local_date == r.local_date and not ev.unavailable})
        plinks = "".join(f" · [photo post]({c.jump(e.guild_id, ch, m)})" for ch, m in photos)
        lines.append(f"• {format_date(r.local_date)}: {timing}{link}{plinks}")
    if not wd.reports:
        lines.append("No check-ins recorded.")
    await interaction.response.edit_message(content=truncate("\n".join(lines), CONTENT_MAX))
