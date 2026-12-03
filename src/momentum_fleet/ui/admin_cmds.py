"""Admin slash commands (role-gated and audited): /admin configure | setting | bind-member | status."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..db.repos.guilds import CHANNEL_KEYS
from ..domain import permissions as perms
from ..services.admin_svc import EDITABLE_SETTINGS, NotConfiguredError

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)


def actor_of(interaction: discord.Interaction) -> perms.Actor:
    user = interaction.user
    roles = frozenset(r.id for r in getattr(user, "roles", []))
    owner = interaction.guild is not None and interaction.guild.owner_id == user.id
    return perms.Actor(user.id, roles, owner)


def register(bot: MomentumBot) -> None:
    async def admin_check(interaction: discord.Interaction) -> bool:
        if interaction.guild_id != bot.cfg.guild.guild_id:
            return False
        settings = await bot.repos.guilds.get(interaction.guild_id)
        if settings is None:
            return actor_of(interaction).is_guild_owner
        return perms.is_admin(actor_of(interaction), settings.admin_role_ids, settings.admin_user_ids)

    group = app_commands.Group(
        name="admin", description="Momentum Fleet administration", guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @group.error
    async def on_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        msg = "Only Momentum Fleet admins can use this." if isinstance(error, app_commands.CheckFailure) else (
            "Something went wrong; the details were logged for the admin.")
        if not isinstance(error, app_commands.CheckFailure):
            log.error("Admin command failed", exc_info=error)
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    @group.command(name="configure", description="Map a Momentum Fleet channel role to a Discord channel")
    @app_commands.describe(role="Which bot channel this is", channel="The channel (or category for My Goals)")
    @app_commands.choices(role=[app_commands.Choice(name=k, value=k) for k in CHANNEL_KEYS])
    @app_commands.check(admin_check)
    async def configure(interaction: discord.Interaction, role: app_commands.Choice[str],
                        channel: discord.TextChannel | discord.CategoryChannel, reason: str = "") -> None:
        now = bot.clock.now()
        expect_category = role.value == "my_goals_category"
        if expect_category != isinstance(channel, discord.CategoryChannel):
            kind = "a category" if expect_category else "a text channel"
            await interaction.response.send_message(f"{role.value} must be {kind}.", ephemeral=True)
            return
        try:
            await bot.admin_svc.set_channel(interaction.guild_id, interaction.user.id, role.value, channel.id, now, reason)
        except (ValueError, NotConfiguredError) as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(f"Saved: **{role.value}** → {channel.mention}.", ephemeral=True)

    @group.command(name="setting", description="Change a schedule or limit setting")
    @app_commands.choices(name=[app_commands.Choice(name=k, value=k) for k in EDITABLE_SETTINGS])
    @app_commands.check(admin_check)
    async def setting(interaction: discord.Interaction, name: app_commands.Choice[str], value: str,
                      reason: str = "") -> None:
        try:
            await bot.admin_svc.set_setting(interaction.guild_id, interaction.user.id, name.value, value,
                                            bot.clock.now(), reason)
        except (ValueError, NotConfiguredError) as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(f"Saved: **{name.value}** = `{value.strip()}`.", ephemeral=True)

    @group.command(name="bind-member", description="Link a member to their personal goals channel")
    @app_commands.check(admin_check)
    async def bind_member(interaction: discord.Interaction, member: discord.Member, channel: discord.TextChannel,
                          reason: str = "") -> None:
        if member.bot:
            await interaction.response.send_message("Bots can't be challenge members.", ephemeral=True)
            return
        previous = await bot.admin_svc.bind_member(interaction.guild_id, interaction.user.id, member.id, channel.id,
                                                   bot.clock.now(), reason)
        note = f" It was previously linked to <@{previous}>, who now has no channel." if previous else ""
        miss = perms.missing("personal", {n for n in perms.REQUIRED["personal"]
                                          if getattr(channel.permissions_for(interaction.guild.me), n, False)})
        warn = f"\n⚠️ The bot is missing in that channel: {', '.join(miss)}." if miss else ""
        await interaction.response.send_message(f"Linked {member.mention} → {channel.mention}.{note}{warn}",
                                                ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @group.command(name="status", description="Configuration, permissions and delivery health")
    @app_commands.check(admin_check)
    async def status(interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        problems = await bot.refresh_startup_report()
        settings = await bot.repos.guilds.get(interaction.guild_id)
        bound = await bot.repos.members.list_bound(interaction.guild_id)
        failed = await bot.repos.outbox.by_status(interaction.guild_id, "failed", limit=10)
        review = await bot.repos.outbox.by_status(interaction.guild_id, "needs_review", limit=10)
        last_tick = await bot.repos.heartbeat.last_tick()
        lines = [
            f"**Environment:** {bot.cfg.env} · **DRY_RUN:** {'ON (warnings are not posted)' if bot.dry_run else 'OFF'}",
            f"**Schedule:** announcement {settings.announcement_weekday} {settings.announcement_time} "
            f"{settings.announcement_timezone} · board zone {settings.board_timezone}",
            f"**Members with a personal channel:** {len(bound)}",
            f"**Deliveries failed / needing review:** {len(failed)} / {len(review)}",
            f"**Last heartbeat:** {last_tick.isoformat() if last_tick else 'never'}",
            "**Checks:** all OK" if not problems else "**Problems:**\n" + "\n".join(f"• {p}" for p in problems[:15]),
        ]
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    bot.tree.add_command(group, guild=bot.guild_obj)
