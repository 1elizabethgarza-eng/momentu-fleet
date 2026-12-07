"""Member slash commands available in Phase 1: /setup, /timezone, /help."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.calendar import (
    REMINDER_CHOICES,
    WeekId,
    format_local,
    get_zone,
    local_date,
    registration_opens,
    search_timezones,
)
from ..domain.enrollment import Mode

if TYPE_CHECKING:
    from ..bot import MomentumBot

MODE_LABELS = {
    Mode.PROOF: "Proof (photo for each completed goal)",
    Mode.HONOR: "Honor (no photos; your word counts)",
}


def _hour_label(value: str) -> str:
    h = int(value[:2])
    return f"{h % 12 or 12}:00 {'AM' if h < 12 else 'PM'}"


# Any hour 6 AM–10 PM (owner request 2026-12-07). Discord allows up to 25 choices.
REMINDER_LABELS = {v: _hour_label(v) + (" (default)" if v == "20:00" else "") for v in REMINDER_CHOICES} | {"off": "Off"}
WARNING_LABELS = {v: _hour_label(v) + (" (default)" if v == "18:00" else "") for v in REMINDER_CHOICES}
WHERE_LABELS = {"dm": "Direct message (default)", "channel": "My goals channel"}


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

    @app_commands.command(name="reminders", description="Your daily check-in reminder: time, off, and DM or your channel")
    @app_commands.describe(time="When to remind you, your local time (only if you haven't checked in yet)",
                           where="Where your daily reminder goes",
                           final_warning="When to warn you on a day one more miss would remove you from the challenge")
    @app_commands.choices(time=[app_commands.Choice(name=label, value=value) for value, label in REMINDER_LABELS.items()],
                          where=[app_commands.Choice(name=label, value=value) for value, label in WHERE_LABELS.items()],
                          final_warning=[app_commands.Choice(name=label, value=value)
                                         for value, label in WARNING_LABELS.items()])
    @app_commands.guild_only()
    async def reminders_cmd(interaction: discord.Interaction, time: app_commands.Choice[str] | None = None,
                            where: app_commands.Choice[str] | None = None,
                            final_warning: app_commands.Choice[str] | None = None) -> None:
        from ..texts import messages
        gid = interaction.guild_id or bot.cfg.guild.guild_id
        now = bot.clock.now()
        if time is not None:
            await bot.repos.members.set_reminder_time(gid, interaction.user.id,
                                                      None if time.value == "20:00" else time.value, now)
        if where is not None:
            await bot.repos.members.set_reminder_where(gid, interaction.user.id, where.value, now)
        if final_warning is not None:
            await bot.repos.members.set_warning_time(gid, interaction.user.id,
                                                     None if final_warning.value == "18:00" else final_warning.value, now)
        current = await bot.repos.members.reminder_time(gid, interaction.user.id) or "20:00"
        text = messages.REMINDER_OFF if current == "off" else messages.REMINDER_AT.format(time=REMINDER_LABELS[current])
        place = await bot.repos.members.reminder_where(gid, interaction.user.id)
        text += "\n" + (messages.REMINDER_WHERE_CHANNEL if place == "channel" else messages.REMINDER_WHERE_DM)
        warn = await bot.repos.members.warning_time(gid, interaction.user.id) or "18:00"
        text += "\n" + messages.WARNING_AT.format(time=_hour_label(warn))
        saved = time is not None or where is not None or final_warning is not None
        await interaction.response.send_message(("✅ Saved. " if saved else "") + text, ephemeral=True)

    @app_commands.command(name="help", description="How Momentum Fleet works")
    @app_commands.guild_only()
    async def help_cmd(interaction: discord.Interaction) -> None:
        s = await bot.repos.guilds.get(interaction.guild_id or bot.cfg.guild.guild_id)
        rules_id = s.channel("read_rules") if s else 0
        where = f"<#{rules_id}>" if rules_id else "the rules channel"   # a link: always the current name
        await interaction.response.send_message(
            "**Momentum Fleet**\n"
            "• `/setup`: set your time zone and Proof/Honor mode.\n"
            "• `/timezone`: change your time zone for future weeks. `/reminders`: move, turn off or redirect your "
            "daily reminder (DM or your goals channel), and pick your final-warning time.\n"
            "• `/weekly-setup`: set your goals for the week. `/checkin`: report a day. `/tracker`, `/history`.\n"
            "• Proof photos: post them in your channel, then long-press the post → Apps → **Use as Proof**.\n"
            "• Join each week from Sunday 12:00 AM until Monday 11:59 AM, your local time.\n"
            "• Check in for each active day by 11:59 PM the same day.\n"
            "• Optional ⚔️ Strict mode (in weekly setup): one missed check-in ends that week's challenge.\n"
            "• 🤝 Every Monday around 1 PM you get an accountability buddy. `/buddy`: where buddy messages go, "
            "your big why, or opt out. `/intro`: edit your introduction card.\n"
            "• `/pause` and `/resume`: plan a break. `/mydata`: export your data or ask for deletion.\n"
            f"Full rules are in {where}.",
            ephemeral=True,
        )

    @app_commands.command(name="weekly-setup", description="Set up or review your goals for the challenge week")
    @app_commands.guild_only()
    async def weekly_setup_cmd(interaction: discord.Interaction) -> None:
        from .router import UserFacingError
        from .setup_ui import open_setup
        try:
            await open_setup(bot, interaction, new=True)
        except UserFacingError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)

    async def current_enrollment(interaction: discord.Interaction, day: date | None = None):
        now = bot.clock.now()
        prefs = await bot.members_svc.current(interaction.guild_id, interaction.user.id, now)
        if prefs is None:
            return None, "First run **/setup** to choose your time zone."
        today = local_date(now, get_zone(prefs.timezone))
        target = day or today
        e = await bot.repos.enrollments.for_member_week(interaction.guild_id, interaction.user.id, WeekId.of(target))
        if e is None and day is None:  # Monday morning: last week's Sunday may still be outstanding
            e = await bot.repos.enrollments.for_member_week(interaction.guild_id, interaction.user.id,
                                                            WeekId.of(today - timedelta(days=1)))
        if e is None:
            return None, "You haven't joined the challenge for that week. Use **/weekly-setup**."
        return e, ""

    @app_commands.command(name="checkin", description="Open your private check-in editor")
    @app_commands.describe(day="Date to report: today, yesterday, or YYYY-MM-DD (default: the right one for now)")
    @app_commands.guild_only()
    async def checkin_cmd(interaction: discord.Interaction, day: str | None = None) -> None:
        from .checkin_ui import show_editor
        from .router import UserFacingError
        target: date | None = None
        if day:
            prefs = await bot.members_svc.current(interaction.guild_id, interaction.user.id, bot.clock.now())
            today = local_date(bot.clock.now(), get_zone(prefs.timezone)) if prefs else None
            word = day.strip().lower()
            try:
                target = today if word == "today" else (today - timedelta(days=1) if word == "yesterday" and today
                                                         else date.fromisoformat(word))
            except ValueError:
                await interaction.response.send_message("Use today, yesterday or a date like 2027-01-04.",
                                                        ephemeral=True)
                return
        e, why = await current_enrollment(interaction, target)
        if e is None:
            await interaction.response.send_message(why, ephemeral=True)
            return
        try:
            await show_editor(bot, interaction, e.id, target, new_message=True)
        except UserFacingError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)

    @app_commands.command(name="tracker", description="Link to your current weekly tracker")
    @app_commands.guild_only()
    async def tracker_cmd(interaction: discord.Interaction) -> None:
        e, why = await current_enrollment(interaction)
        if e is None:
            await interaction.response.send_message(why, ephemeral=True)
            return
        ref = await bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
        msg = (f"Your {e.week.short} tracker: https://discord.com/channels/{e.guild_id}/{ref[0]}/{ref[1]}" if ref
               else f"Your {e.week.short} tracker hasn't been posted yet (it appears Monday 12:00 AM your time).")
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(name="history", description="Your past challenge weeks")
    @app_commands.guild_only()
    async def history_cmd(interaction: discord.Interaction) -> None:
        from .tracker_ui import show_history
        await show_history(bot, interaction, interaction.guild_id, interaction.user.id)

    @app_commands.context_menu(name="Use as Proof")
    @app_commands.guild_only()
    async def use_as_proof(interaction: discord.Interaction, message: discord.Message) -> None:
        from .checkin_ui import offer
        from .router import UserFacingError
        try:
            await offer(bot, interaction, message)
        except (UserFacingError, ValueError) as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)

    for cmd in (setup_cmd, timezone_cmd, reminders_cmd, help_cmd, weekly_setup_cmd, checkin_cmd, tracker_cmd, history_cmd,
                use_as_proof):
        bot.tree.add_command(cmd, guild=guild)
