"""Discord client: wiring only. Rules live in domain/, persistence in db/, behaviour in services/."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import discord
from discord.ext import commands

from .clock import Clock, SystemClock
from .config import AppConfig
from .db.connection import Database
from .db.repos import Repos
from .domain.themes import load_library
from .services.accountability_svc import AccountabilityService
from .services.admin_svc import AdminService
from .services.buddy_svc import BuddyService
from .services.checkin_svc import CheckinService
from .services.correction_svc import CorrectionService
from .services.enrollment_svc import EnrollmentService
from .services.member_svc import MemberService
from .services.pause_svc import PauseService
from .services.privacy_svc import PrivacyService
from .services.tracker_svc import TrackerService
from .startup import permission_report

log = logging.getLogger(__name__)

OUTAGE_THRESHOLD = timedelta(minutes=10)


def make_intents(proof_latest_post: bool = False, voice_thread: bool = False,
                 server_members: bool = False, online_dots: bool = False) -> discord.Intents:
    """Minimal intents. No privileged intents unless the owner turned on proof option A or the podcast thread
    (both need Message Content), the Watching from the Dock list (Server Members), or the 🟢 dots on the quick-goals
    card (Presence and Server Members). Each must be switched on in
    the Discord Developer Portal first, or Discord refuses the connection."""
    intents = discord.Intents.none()
    intents.guilds = True
    intents.members = server_members or online_dots
    intents.presences = online_dots
    if proof_latest_post or voice_thread:
        intents.guild_messages = True
        intents.message_content = True
    return intents


class MomentumBot(commands.Bot):
    def __init__(self, cfg: AppConfig, clock: Clock | None = None) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=make_intents(cfg.proof_latest_post, cfg.voice_thread, cfg.server_members, cfg.online_dots),
            allowed_mentions=discord.AllowedMentions.none(),
            help_command=None,
        )
        self.cfg = cfg
        self.clock: Clock = clock or SystemClock()
        self.db: Database | None = None
        self.reminder_thread_lock = asyncio.Lock()
        self.quick_lock = asyncio.Lock()         # one change at a time on the shared quick-goals card
        self.quick_dots: dict[int, bool] = {}    # who's online, looked up every 5 minutes (ui/quick_board.py)
        self.quick_dots_at = None
        self.repos: Repos
        self.members_svc: MemberService
        self.admin_svc: AdminService
        self.guild_obj = discord.Object(id=cfg.guild.guild_id)
        self._ready_once = False
        self.startup_problems: list[str] = []
        self.boat_icon: str | None = None        # the goals card's footer picture (ui/boat_icon.py)
        self.previous_tick = None

    @property
    def dry_run(self) -> bool:
        """DRY_RUN comes from the environment only; nothing in Discord can switch it off."""
        return self.cfg.dry_run

    async def setup_hook(self) -> None:
        now = self.clock.now()
        self.db = await Database.open(self.cfg.db_path)
        self.repos = Repos.of(self.db)
        self.members_svc = MemberService(self.repos)
        self.admin_svc = AdminService(self.repos)
        self.wire_services()
        if await self.repos.guilds.ensure_seeded(self.cfg.guild, now):
            log.info("Seeded guild configuration from config.toml")
        self.previous_tick = await self.repos.heartbeat.start(now)
        if self.previous_tick and now - self.previous_tick > OUTAGE_THRESHOLD:
            oid = await self.repos.outages.record(self.previous_tick, now)
            log.warning("Bot was offline for %s (since %s); recorded outage #%d — deadlines in that gap are held "
                        "until /admin reconcile.", now - self.previous_tick, self.previous_tick.isoformat(), oid)

        self.register_ui()
        self.worker.start()
        synced = await self.tree.sync(guild=self.guild_obj)
        log.info("Synced %d slash commands to guild %s", len(synced), self.cfg.guild.guild_id)

    def wire_services(self) -> None:
        """Services that need the theme library and the Discord-side publisher/worker."""
        from .scheduler.loop import Worker
        from .ui.publisher import Publisher

        settings_max = self.cfg.guild.max_goals
        self.setup_svc = EnrollmentService(self.repos, load_library(self.cfg.themes_path), settings_max)
        self.checkin_svc = CheckinService(self.repos)
        self.tracker_svc = TrackerService(self.repos, self.setup_svc)
        self.accountability = AccountabilityService(self.repos, self.setup_svc, self.cfg.guild.guild_id, self.dry_run)
        self.buddy_svc = BuddyService(self.repos, self.accountability, self.cfg.guild.guild_id, self.dry_run)
        self.pause_svc = PauseService(self.repos, self.cfg.guild.guild_id)
        self.privacy_svc = PrivacyService(self.repos, self.cfg.guild.guild_id)
        self.correction_svc = CorrectionService(self.repos, self.cfg.guild.guild_id)
        self.publisher = Publisher(self)
        self.worker = Worker(self)

    def register_ui(self) -> None:
        from .ui import (  # noqa: F401  (routes)
            admin_cmds,
            buddy_ui,
            checkin_ui,
            community_ui,
            correction_ui,
            crew_news,
            emoji_ui,
            intro_ui,
            member_cmds,
            monthly_ui,
            panels,
            pause_ui,
            picture_ui,
            plan_ui,
            podcast_ui,
            quick_ui,
            reach_ui,
            reminder_ui,
            review_ui,
            setup_ui,
            tracker_ui,
        )
        member_cmds.register(self)
        pause_ui.register(self)
        community_ui.register(self)
        admin_cmds.register(self)
        buddy_ui.register(self)
        intro_ui.register(self)

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        from .ui.router import dispatch
        await dispatch(self, interaction)

    async def on_message(self, message: discord.Message) -> None:
        if self.cfg.voice_thread:   # podcast answers in the "Drop your voice note here" thread
            from .ui.podcast_ui import on_thread_message
            await on_thread_message(self, message)

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if self.cfg.voice_thread:
            from .ui.podcast_ui import on_thread_message_deleted
            await on_thread_message_deleted(self, payload.message_id)

    async def on_ready(self) -> None:
        if self._ready_once:  # on_ready fires again after reconnects
            return
        self._ready_once = True
        log.info("Connected as %s (DRY_RUN=%s, ENV=%s)", self.user, self.dry_run, self.cfg.env)
        from .ui import boat_icon
        await boat_icon.load(self)
        await self.refresh_startup_report()

    async def refresh_startup_report(self) -> list[str]:
        settings = await self.repos.guilds.get(self.cfg.guild.guild_id)
        guild = self.get_guild(self.cfg.guild.guild_id)
        bound = [m.personal_channel_id for m in await self.repos.members.list_bound(self.cfg.guild.guild_id)]
        self.startup_problems = permission_report(guild, settings, [c for c in bound if c]) if settings else [
            "Guild settings missing from the database."]
        for p in self.startup_problems:
            log.warning("Startup check: %s", p)
        if not self.startup_problems:
            log.info("Startup check passed: all channels and permissions OK")
        return self.startup_problems

    async def close(self) -> None:
        await super().close()
        if self.db is not None:
            await self.db.close()
