"""Admin slash commands (role-gated and audited). Phase 3 adds accountability review and previews."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..db.repos.guilds import ALL_CHANNEL_KEYS
from ..domain import permissions as perms
from ..render.layout import mention
from ..services.admin_svc import EDITABLE_SETTINGS, NotConfiguredError

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)


def actor_of(interaction: discord.Interaction) -> perms.Actor:
    user = interaction.user
    roles = frozenset(r.id for r in getattr(user, "roles", []))
    owner = interaction.guild is not None and interaction.guild.owner_id == user.id
    return perms.Actor(user.id, roles, owner)


async def is_admin_interaction(bot: MomentumBot, interaction: discord.Interaction) -> bool:
    if interaction.guild_id != bot.cfg.guild.guild_id:
        return False
    settings = await bot.repos.guilds.get(interaction.guild_id)
    if settings is None:
        return actor_of(interaction).is_guild_owner
    return perms.is_admin(actor_of(interaction), settings.admin_role_ids, settings.admin_user_ids)


def register(bot: MomentumBot) -> None:
    async def admin_check(interaction: discord.Interaction) -> bool:
        return await is_admin_interaction(bot, interaction)

    group = app_commands.Group(
        name="admin", description="Momentum Crew administration", guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @group.error
    async def on_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        msg = "Only Momentum Crew admins can use this." if isinstance(error, app_commands.CheckFailure) else (
            "Something went wrong; the details were logged for the admin.")
        if not isinstance(error, app_commands.CheckFailure):
            log.error("Admin command failed", exc_info=error)
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    @group.command(name="configure", description="Map a Momentum Crew channel role to a Discord channel")
    @app_commands.describe(role="Which bot channel this is", channel="The channel (or category for My Goals)")
    @app_commands.choices(role=[app_commands.Choice(name=k, value=k) for k in ALL_CHANNEL_KEYS])
    @app_commands.check(admin_check)
    async def configure(interaction: discord.Interaction, role: app_commands.Choice[str],
                        channel: discord.TextChannel | discord.CategoryChannel, reason: str = "") -> None:
        now = bot.clock.now()
        expect_category = role.value in ("my_goals_category", "inactive_category", "pause_category")
        if expect_category != isinstance(channel, discord.CategoryChannel):
            kind = "a category" if expect_category else "a text channel"
            await interaction.response.send_message(f"{role.value} must be {kind}.", ephemeral=True)
            return
        try:
            await bot.admin_svc.set_channel(interaction.guild_id, interaction.user.id, role.value, channel.id, now, reason)
        except (ValueError, NotConfiguredError) as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        extra = ""
        if role.value == "quick_goals":          # the Add a goal buttons go up right away
            from .reminder_ui import post_panel
            await post_panel(bot, channel)
            extra = " The 🎯 Add your goals and join button is posted there."
        await interaction.response.send_message(f"Saved: **{role.value}** → {channel.mention}.{extra}", ephemeral=True)

    @group.command(name="intro-forum", description="Move everyone's introductions into a forum, silently")
    @app_commands.describe(forum="The new introductions forum", only_me="Yes = try it with just your own intro first")
    @app_commands.check(admin_check)
    async def intro_forum_cmd(interaction: discord.Interaction, forum: discord.ForumChannel, only_me: bool) -> None:
        from . import intro_forum
        from .publisher import NO_MENTIONS
        miss = intro_forum.missing_permissions(forum, interaction.guild.me)
        if miss:
            await interaction.response.send_message(
                f"Nothing changed yet. In {forum.mention} → Edit Channel → Permissions, give Captain Momentum: "
                f"**{', '.join(miss)}**. Then run this again.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        if not only_me:                   # first, so an intro written meanwhile goes to the forum too
            await bot.admin_svc.set_channel(interaction.guild_id, interaction.user.id, "introductions", forum.id,
                                            bot.clock.now(), "introductions forum")
        done, failed = await intro_forum.move(bot, forum, interaction.user.id if only_me else None)
        text = f"✅ {done} intro{'' if done == 1 else 's'} posted in {forum.mention}. Nobody was pinged."
        if failed:
            text += f"\n⚠️ Not posted: {', '.join(failed)}. Run this again to retry just those."
        if not only_me:
            text += "\nNew intros go there from now on. The old channel is untouched."
        await interaction.followup.send(text, ephemeral=True, allowed_mentions=NO_MENTIONS)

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
        note = f" It was previously linked to {mention(previous)}, who now has no channel." if previous else ""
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

    @group.command(name="post-setup-panel", description="Post the weekly-setup announcement now")
    @app_commands.describe(week="ISO week, e.g. 2027-W02 (default: the upcoming week)")
    @app_commands.check(admin_check)
    async def post_setup_panel_cmd(interaction: discord.Interaction, week: str | None = None) -> None:
        from datetime import timedelta

        from ..domain.calendar import WeekId, get_zone, local_date
        from .panels import post_setup_panel
        from .publisher import NoChannelError
        s = await bot.repos.guilds.get(interaction.guild_id)
        try:
            if week:
                target = WeekId.parse(week)
            else:
                today = local_date(bot.clock.now(), get_zone(s.announcement_timezone))
                target = WeekId.of(today + timedelta(days=7 - today.weekday()))
            await post_setup_panel(bot, target)
        except (ValueError, NoChannelError) as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await bot.repos.audit.record(guild_id=interaction.guild_id, actor_id=interaction.user.id,
                                     action="post-setup-panel", target=str(target), now=bot.clock.now())
        await interaction.response.send_message(f"Posted the setup panel for {target}.", ephemeral=True)

    @group.command(name="rebuild-tracker", description="Re-render (or re-post if deleted) a member's tracker")
    @app_commands.describe(week="ISO week, e.g. 2027-W02")
    @app_commands.check(admin_check)
    async def rebuild_tracker(interaction: discord.Interaction, member: discord.Member, week: str,
                              reason: str = "") -> None:
        from ..domain.calendar import WeekId
        from .publisher import NoChannelError
        try:
            e = await bot.repos.enrollments.for_member_week(interaction.guild_id, member.id, WeekId.parse(week))
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        if e is None:
            await interaction.response.send_message("That member isn't enrolled for that week.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        ok = await bot.publisher.refresh_tracker(e.id)
        if not ok:
            ref = await bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
            if ref:  # stored message was deleted: forget it and post a fresh one
                await bot.db.execute_rowcount("DELETE FROM message_ref WHERE guild_id = ? AND kind = 'tracker' "
                                              "AND scope_key = ?", (e.guild_id, str(e.id)))
            try:
                await bot.publisher.publish_tracker(e.id)
            except NoChannelError as exc:
                await interaction.followup.send(str(exc), ephemeral=True)
                return
        await bot.repos.audit.record(guild_id=interaction.guild_id, actor_id=interaction.user.id,
                                     action="rebuild-tracker", target=f"{member.id}:{week}", reason=reason,
                                     now=bot.clock.now())
        await interaction.followup.send(f"Tracker for {member.mention} {week} is up to date.", ephemeral=True,
                                        allowed_mentions=discord.AllowedMentions.none())

    register_accountability(bot, group, admin_check)
    register_community(bot, group, admin_check)
    register_correction(bot, group, admin_check)
    from .buddy_ui import register_admin as register_buddies
    register_buddies(bot, group, admin_check)
    bot.tree.add_command(group, guild=bot.guild_obj)


def _parse_week(text: str | None, default):
    from ..domain.calendar import WeekId
    return WeekId.parse(text.strip()) if text else default


def register_accountability(bot: MomentumBot, group: app_commands.Group, admin_check) -> None:
    from datetime import date, timedelta

    from ..db.backup import list_backups
    from ..domain.calendar import WeekId, format_date, get_zone, local_date
    from ..render.status_board import render_board
    from . import components as c
    from .pause_ui import first_post, pause_banner, welcome_view
    from .publisher import NO_MENTIONS

    async def send_parts(interaction: discord.Interaction, header: str, parts: list[str]) -> None:
        await interaction.followup.send(header, ephemeral=True, allowed_mentions=NO_MENTIONS)
        for part in parts[:8]:
            await interaction.followup.send(part, ephemeral=True, allowed_mentions=NO_MENTIONS)

    @group.command(name="post-pause-panel", description="Post the welcome + pause buttons in this channel")
    @app_commands.check(admin_check)
    async def post_pause_panel(interaction: discord.Interaction) -> None:
        top = await first_post(interaction.channel)
        msg = await interaction.channel.send(view=welcome_view(top), file=pause_banner(), allowed_mentions=NO_MENTIONS)
        await bot.repos.messages.put(interaction.guild_id, "pause_panel", "main", msg.channel.id, msg.id,
                                     bot.clock.now())
        await bot.repos.audit.record(guild_id=interaction.guild_id, actor_id=interaction.user.id,
                                     action="post-pause-panel", target=str(msg.channel.id), now=bot.clock.now())
        await interaction.response.send_message("Pause panel posted.", ephemeral=True)

    @group.command(name="pause-review", description="Review pause requests for weeks members already joined")
    @app_commands.check(admin_check)
    async def pause_review(interaction: discord.Interaction) -> None:
        pending = await bot.repos.exceptions.pending(interaction.guild_id)
        if not pending:
            await interaction.response.send_message("No pause requests are waiting.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        for x in pending[:10]:
            p = await bot.repos.pauses.get(x.pause_id)
            e = await bot.repos.enrollments.get(x.enrollment_id)
            if p is None or e is None:
                continue
            v = c.view()
            c.button(v, "Approve days", c.cid("pr", "dec", x.id, "approve"), style=discord.ButtonStyle.success)
            c.button(v, "Withdraw week", c.cid("pr", "dec", x.id, "withdraw"))
            c.button(v, "Deny", c.cid("pr", "dec", x.id, "deny"), style=discord.ButtonStyle.danger)
            await interaction.followup.send(
                f"{mention(e.user_id)} · **{e.week}** · pause {format_date(p.plan.start)} → back "
                f"{format_date(p.plan.return_date)}. Approval only covers days from today on.",
                view=v, ephemeral=True, allowed_mentions=NO_MENTIONS)

    @group.command(name="reconcile", description="Decide how deadlines during a bot outage count")
    @app_commands.describe(outage="Outage number (leave empty to list)", decision="normal rules or grace")
    @app_commands.choices(decision=[app_commands.Choice(name="Apply normal rules", value="normal"),
                                    app_commands.Choice(name="Grant grace (days don't count)", value="grace")])
    @app_commands.check(admin_check)
    async def reconcile(interaction: discord.Interaction, outage: int | None = None,
                        decision: app_commands.Choice[str] | None = None) -> None:
        if outage is None or decision is None:
            rows = await bot.repos.outages.unreviewed()
            if not rows:
                await interaction.response.send_message("No outages need review.", ephemeral=True)
                return
            lines = []
            for o in rows[:15]:
                n = sum(len(v) for v in (await bot.accountability.outage_dates(o.id)).values())
                lines.append(f"#{o.id}: {o.started_at:%Y-%m-%d %H:%M} → {o.ended_at:%Y-%m-%d %H:%M} UTC · "
                             f"{n} missed deadline(s) held")
            await interaction.response.send_message(
                "**Outages waiting for review** (held deadlines don't escalate until decided):\n" + "\n".join(lines)
                + "\nRun `/admin reconcile outage:<#> decision:<…>`.", ephemeral=True)
            return
        try:
            n = await bot.accountability.reconcile(outage, decision.value, interaction.user.id, bot.clock.now())
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        tail = f" {n} date(s) exempted." if decision.value == "grace" else " Held deadlines resume normal rules."
        await interaction.response.send_message(f"Outage #{outage} reviewed.{tail}", ephemeral=True)

    @group.command(name="preview-board", description="Preview a daily status board privately")
    @app_commands.describe(day="Check-in date YYYY-MM-DD (default: yesterday in the board time zone)")
    @app_commands.check(admin_check)
    async def preview_board(interaction: discord.Interaction, day: str | None = None) -> None:
        s = await bot.repos.guilds.get(interaction.guild_id)
        try:
            d = date.fromisoformat(day.strip()) if day else (
                local_date(bot.clock.now(), get_zone(s.board_timezone)) - timedelta(days=1))
        except ValueError:
            await interaction.response.send_message("Use a date like 2027-01-18.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        rows = await bot.accountability.board_rows(d, bot.clock.now(), preview=True)
        await send_parts(interaction, f"**Preview** (not posted{'; DRY_RUN is on' if bot.dry_run else ''}):",
                         render_board(d, rows, board_tz_label=s.board_timezone,
                                      quick_channel=s.channels.get("quick_goals")))

    @group.command(name="preview-weekly", description="Preview Monday's weekly images privately")
    @app_commands.describe(week="ISO week, e.g. 2027-W02 (default: last week)",
                           crew_news="True = also listen to that week's Crew News")
    @app_commands.check(admin_check)
    async def preview_weekly(interaction: discord.Interaction, week: str | None = None, crew_news: bool = False) -> None:
        try:
            w = _parse_week(week, WeekId.of(bot.clock.now().date()).prev())
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        from ..scheduler.loop import weekly_files
        files, _ = await bot.worker.weekly_post(w, preview=True)
        for part in files:
            await interaction.followup.send("🔎 **PREVIEW — not posted**", files=weekly_files([part]), ephemeral=True,
                                            allowed_mentions=NO_MENTIONS)
        if crew_news:                       # works before the show is turned on: the owner hears it first
            from . import crew_news as news
            await interaction.followup.send(ephemeral=True, **await news.preview(bot, w))

    @group.command(name="post-voice-call", description="Post the podcast's call for voice notes in the podcast channel now")
    @app_commands.check(admin_check)
    async def post_voice_call(interaction: discord.Interaction) -> None:
        from ..domain.podcast import episode_week
        from .podcast_ui import post_call
        s = await bot.repos.guilds.get(interaction.guild_id)
        if not s or not s.channel("podcast"):
            await interaction.response.send_message(
                "Set up the podcast channel first: `/admin configure role:podcast channel:#your-channel`.", ephemeral=True)
            return
        week = episode_week(bot.clock.now())
        await interaction.response.defer(ephemeral=True, thinking=True)
        await post_call(bot, week)
        from .podcast_ui import send_invites
        invited = await send_invites(bot, week)
        await bot.repos.audit.record(guild_id=interaction.guild_id, actor_id=interaction.user.id,
                                     action="post-voice-call", target=str(week), now=bot.clock.now())
        how = " with the “Drop your voice note here” thread" if bot.cfg.voice_thread else ""
        who = ", ".join(mention(u) for u in invited) or "nobody new"
        await interaction.followup.send(f"Call for voice notes posted{how}. Invited: {who}.", ephemeral=True,
                                        allowed_mentions=discord.AllowedMentions.none())

    @group.command(name="voice-notes", description="Listen to the podcast voice notes members shared")
    @app_commands.describe(week="ISO week, e.g. 2027-W02 (default: the episode being collected now)")
    @app_commands.check(admin_check)
    async def voice_notes(interaction: discord.Interaction, week: str | None = None) -> None:
        from pathlib import Path

        from ..domain.podcast import MAX_NOTES_PER_EPISODE, episode_week
        try:
            w = _parse_week(week, episode_week(bot.clock.now()))
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        notes = await bot.repos.voice_notes.for_week(interaction.guild_id, w, ("draft", "shared", "used"))
        if not notes:
            await interaction.response.send_message(f"No voice notes for {w} yet.", ephemeral=True)
            return
        label = {"draft": "uploaded, not agreed to share yet", "shared": "shared ✅", "used": "in the episode 🎙️"}
        lines = [f"**Voice notes for {w}** ({len(notes)}; the episode uses up to {MAX_NOTES_PER_EPISODE}):"]
        files = []
        for n in notes:
            secs = f" · {round(n.duration_secs)} s" if n.duration_secs else ""
            topic = f" · “{n.topic}”" if n.topic else ""
            lines.append(f"• {mention(n.user_id)} · {label[n.status]}{secs}{topic}")
            if n.kind == "text":
                lines.append(f"  ✍️ {n.text_body}")
            elif n.status != "draft" and n.file_path and Path(n.file_path).exists() and len(files) < 10:
                files.append(discord.File(n.file_path, filename=f"{n.user_id}_{Path(n.file_path).name}"))
        chunks = [""]
        for line in lines:   # text answers can be long: keep each message under Discord's 2000 characters
            if len(chunks[-1]) + len(line) + 1 > 1900:
                chunks.append("")
            chunks[-1] += line + "\n"
        await interaction.response.send_message(chunks[0], files=files, ephemeral=True,
                                                allowed_mentions=discord.AllowedMentions.none())
        for chunk in chunks[1:]:
            await interaction.followup.send(chunk, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @group.command(name="dry-run", description="Recent strike decisions (what would have been sent)")
    @app_commands.check(admin_check)
    async def dry_run_log(interaction: discord.Interaction) -> None:
        rows = await bot.repos.strikes.recent(interaction.guild_id, limit=25)
        head = f"**DRY_RUN is {'ON' if bot.dry_run else 'OFF'}.** Recent strike events:"
        if not rows:
            await interaction.response.send_message(head + "\nNone yet.", ephemeral=True)
            return
        lines = [f"{'🧪' if r['dry_run'] else '📣'} stage {r['stage']} · {mention(r['user_id'])} · {r['iso_week']} · "
                 f"{r['local_date']}" for r in rows]
        await interaction.response.send_message(head + "\n" + "\n".join(lines) +
                                                "\n🧪 = recorded only (not sent) · 📣 = sent", ephemeral=True,
                                                allowed_mentions=NO_MENTIONS)

    @group.command(name="backup-status", description="List database backups")
    @app_commands.check(admin_check)
    async def backup_status(interaction: discord.Interaction) -> None:
        items = list_backups(bot.cfg.db_path)
        if not items:
            await interaction.response.send_message("No backups yet (the first runs within a minute of startup).",
                                                    ephemeral=True)
            return
        lines = [f"{b.path.parent.name}/{b.path.name} · {b.size // 1024} KB · {b.modified:%Y-%m-%d %H:%M}"
                 for b in items]
        await interaction.response.send_message("**Backups** (7 daily + 4 weekly kept):\n" + "\n".join(lines),
                                                ephemeral=True)



def register_community(bot: MomentumBot, group: app_commands.Group, admin_check) -> None:
    from ..domain.calendar import WeekId, get_zone, local_date
    from . import components as c
    from .community_ui import post_rules_panel
    from .publisher import NO_MENTIONS, NoChannelError

    async def theme_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        names = [t.name for t in bot.setup_svc.themes.themes]
        return [app_commands.Choice(name=n, value=n) for n in names if current.casefold() in n.casefold()][:25]

    @group.command(name="emoji-block", description="Block or allow a personal emoji, or list the blocked ones")
    @app_commands.describe(emoji="One emoji (leave empty to see the list)", allow="Allow it instead of blocking it")
    @app_commands.check(admin_check)
    async def emoji_block(interaction: discord.Interaction, emoji: str | None = None, allow: bool = False) -> None:
        from ..domain import emojis
        gid = interaction.guild_id or bot.cfg.guild.guild_id
        if emoji:
            e = emojis.clean(emoji)
            await bot.repos.members.set_emoji_rule(gid, e, not allow, bot.clock.now())
            await bot.repos.audit.record(guild_id=gid, actor_id=interaction.user.id,
                                         action="emoji-allow" if allow else "emoji-block", target=e,
                                         now=bot.clock.now())
        rules = await bot.repos.members.emoji_rules(gid)
        blocked = sorted({x for x in emojis.BLOCKED if emojis.is_blocked(x, rules)}
                         | {x for x, b in rules.items() if b})
        head = (f"✅ {emojis.clean(emoji)} is now {'allowed' if allow else 'blocked'}.\n" if emoji else "")
        await interaction.response.send_message(head + "Blocked personal emojis: " + (" ".join(blocked) or "none"),
                                                ephemeral=True)

    @group.command(name="post-rules", description="Post (and pin) the rules with a Get Started button in the rules channel")
    @app_commands.check(admin_check)
    async def post_rules(interaction: discord.Interaction) -> None:
        try:
            await post_rules_panel(bot)
        except NoChannelError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await bot.repos.audit.record(guild_id=interaction.guild_id, actor_id=interaction.user.id,
                                     action="post-rules", now=bot.clock.now())
        s = await bot.repos.guilds.get(interaction.guild_id)
        await interaction.response.send_message(f"Rules posted and pinned in <#{s.channel('read_rules')}>.",
                                                ephemeral=True)

    @group.command(name="theme", description="Choose the mindset theme for a week that hasn't started yet")
    @app_commands.describe(week="ISO week, e.g. 2027-W05", name="Theme from themes.toml")
    @app_commands.autocomplete(name=theme_autocomplete)
    @app_commands.check(admin_check)
    async def theme(interaction: discord.Interaction, week: str, name: str, reason: str = "") -> None:
        now = bot.clock.now()
        try:
            w = WeekId.parse(week.strip())
            chosen = bot.setup_svc.themes.by_name(name)
        except (ValueError, KeyError) as exc:
            await interaction.response.send_message(str(exc).strip("'\""), ephemeral=True)
            return
        s = await bot.repos.guilds.get(interaction.guild_id)
        today = local_date(now, get_zone(s.announcement_timezone))
        before = await bot.repos.themes.get(interaction.guild_id, w)
        if w.monday <= today:
            await interaction.response.send_message(
                f"{w} has already started, so its theme is kept for trackers and history.", ephemeral=True)
            return
        await bot.repos.themes.override(interaction.guild_id, w, chosen, now)
        await bot.repos.audit.record(guild_id=interaction.guild_id, actor_id=interaction.user.id, action="theme",
                                     target=str(w), reason=reason, before=before.name if before else None,
                                     after=chosen.name, now=now)
        posted = await bot.repos.messages.get(interaction.guild_id, "setup_panel", str(w))
        note = " The setup announcement for that week was already posted and still shows the old theme." if posted else ""
        await interaction.response.send_message(f"{w} theme: {chosen.square} **{chosen.name}**.{note}",
                                                ephemeral=True)

    @group.command(name="data-requests", description="Review member data deletion requests")
    @app_commands.check(admin_check)
    async def data_requests(interaction: discord.Interaction) -> None:
        pending = await bot.privacy_svc.pending()
        if not pending:
            await interaction.response.send_message("No data requests are waiting.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        for r in pending[:10]:
            v = c.view()
            c.button(v, "Anonymize", c.cid("dr", "dec", r.id, "anonymize"), style=discord.ButtonStyle.primary)
            c.button(v, "Delete", c.cid("dr", "dec", r.id, "delete"), style=discord.ButtonStyle.danger)
            c.button(v, "Deny", c.cid("dr", "dec", r.id, "deny"))
            await interaction.followup.send(f"Request #{r.id} from {mention(r.user_id)} · {r.created_at[:10]}", view=v,
                                            ephemeral=True, allowed_mentions=NO_MENTIONS)


def register_correction(bot: MomentumBot, group: app_commands.Group, admin_check) -> None:
    from datetime import date

    from ..services.correction_svc import ACTIONS
    from .correction_ui import preview_text, preview_view
    from .publisher import NO_MENTIONS

    async def goal_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        ns = interaction.namespace
        try:
            member, day = ns.member, date.fromisoformat(str(ns.date).strip())
        except (AttributeError, ValueError, TypeError):
            return []
        if member is None:
            return []
        goals = await bot.correction_svc.goals_for(member.id, day)
        return [app_commands.Choice(name=g.title[:100], value=g.lineage_key) for g in goals
                if current.casefold() in g.title.casefold()][:25]

    @group.command(name="correct-report", description="Audited correction of a member's check-in (with preview)")
    @app_commands.describe(date="Check-in date YYYY-MM-DD", action="What to correct",
                           reason="Shown to the member and kept in the audit log",
                           goal="Goal (for set/remove)", result="Done / Missed / Skip (for set)",
                           amount="Amount for counted goals (for set Done)")
    @app_commands.choices(action=[app_commands.Choice(name=v, value=k) for k, v in ACTIONS.items()],
                          result=[app_commands.Choice(name=n, value=v) for n, v in
                                  (("Done", "done"), ("Missed", "missed"), ("Skip / do later", "skip"))])
    @app_commands.autocomplete(goal=goal_autocomplete)
    @app_commands.check(admin_check)
    async def correct_report(interaction: discord.Interaction, member: discord.Member, date: str,
                             action: app_commands.Choice[str], reason: str, goal: str = "",
                             result: app_commands.Choice[str] | None = None, amount: str = "") -> None:
        from datetime import date as _date
        try:
            day = _date.fromisoformat(date.strip())
        except ValueError:
            await interaction.response.send_message("Use a date like 2027-01-18.", ephemeral=True)
            return
        try:
            plan = await bot.correction_svc.plan(interaction.user.id, member.id, day, action.value, reason,
                                                 bot.clock.now(), goal_key=goal, status=result.value if result else "",
                                                 amount=amount)
        except ValueError as exc:  # CorrectionError and amount parsing errors are written for admins
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(preview_text(plan), view=preview_view(plan), ephemeral=True,
                                                allowed_mentions=NO_MENTIONS)
