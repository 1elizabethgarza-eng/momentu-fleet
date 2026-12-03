"""Member slash commands available in Phase 1: /setup, /timezone, /help."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.calendar import format_local, get_zone, registration_opens, search_timezones
from ..domain.enrollment import Mode

if TYPE_CHECKING:
    from ..bot import MomentumBot

MODE_LABELS = {
    Mode.PROOF: "Proof (photo for each completed goal)",
    Mode.HONOR: "Honor (no photos; your word counts)",
}


async def timezone_autocomplete(_: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    return [app_commands.Choice(name=z, value=z) for z in search_timezones(current)]


def describe(res, tz_name: str) -> str:
    tz = get_zone(tz_name)
    when = "starting this week" if res.immediate else (
        f"starting {res.effective_week.short} (opens {format_local(registration_opens(res.effective_week, tz), tz)}). "
        "Weeks you already joined keep their original settings")
    return f"Saved: **{res.timezone}**, {MODE_LABELS[res.mode]}, {when}."


def register(bot: MomentumBot) -> None:
    guild = bot.guild_obj

    @app_commands.command(name="setup", description="Set your time zone and check-in mode")
    @app_commands.describe(timezone="Your city's time zone, e.g. America/Chicago", mode="Proof or Honor mode")
    @app_commands.autocomplete(timezone=timezone_autocomplete)
    @app_commands.choices(mode=[app_commands.Choice(name=label, value=str(m)) for m, label in MODE_LABELS.items()])
    @app_commands.guild_only()
    async def setup_cmd(interaction: discord.Interaction, timezone: str, mode: app_commands.Choice[str]) -> None:
        now = bot.clock.now()  # captured on arrival
        try:
            res = await bot.members_svc.set_prefs(interaction.guild_id, interaction.user.id, now,
                                                  timezone=timezone, mode=Mode(mode.value))
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(describe(res, res.timezone), ephemeral=True)

    @app_commands.command(name="timezone", description="Change your time zone (applies from your next unregistered week)")
    @app_commands.describe(timezone="Your city's time zone, e.g. Europe/London")
    @app_commands.autocomplete(timezone=timezone_autocomplete)
    @app_commands.guild_only()
    async def timezone_cmd(interaction: discord.Interaction, timezone: str) -> None:
        now = bot.clock.now()
        try:
            res = await bot.members_svc.set_prefs(interaction.guild_id, interaction.user.id, now, timezone=timezone)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(describe(res, res.timezone), ephemeral=True)

    @app_commands.command(name="help", description="How Momentum Fleet works")
    @app_commands.guild_only()
    async def help_cmd(interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            "**Momentum Fleet**\n"
            "• `/setup`: set your time zone and Proof/Honor mode.\n"
            "• `/timezone`: change your time zone for future weeks.\n"
            "• Join each week from Sunday 12:00 AM until Monday 11:59 AM, your local time.\n"
            "• Check in for each active day before 12:00 PM the next day.\n"
            "More commands arrive as the challenge features are switched on.",
            ephemeral=True,
        )

    for cmd in (setup_cmd, timezone_cmd, help_cmd):
        bot.tree.add_command(cmd, guild=guild)
