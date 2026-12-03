"""Discord client: wiring only. Rules live in domain/, persistence in db/, behaviour in services/."""

from __future__ import annotations

import logging
from datetime import timedelta

import discord
from discord.ext import commands

from .clock import Clock, SystemClock
from .config import AppConfig
from .db.connection import Database
from .db.repos import Repos
from .services.admin_svc import AdminService
from .services.member_svc import MemberService
from .startup import permission_report

log = logging.getLogger(__name__)

OUTAGE_THRESHOLD = timedelta(minutes=10)


def make_intents() -> discord.Intents:
    """Minimal intents. No privileged intents (Message Content, Members, Presence) are requested."""
    intents = discord.Intents.none()
    intents.guilds = True
    return intents


class MomentumBot(commands.Bot):
    def __init__(self, cfg: AppConfig, clock: Clock | None = None) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=make_intents(),
            allowed_mentions=discord.AllowedMentions.none(),
            help_command=None,
        )
        self.cfg = cfg
        self.clock: Clock = clock or SystemClock()
        self.db: Database | None = None
        self.repos: Repos
        self.members_svc: MemberService
        self.admin_svc: AdminService
        self.guild_obj = discord.Object(id=cfg.guild.guild_id)
        self._ready_once = False
        self.startup_problems: list[str] = []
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
        if await self.repos.guilds.ensure_seeded(self.cfg.guild, now):
            log.info("Seeded guild configuration from config.toml")
        self.previous_tick = await self.repos.heartbeat.start(now)
        if self.previous_tick and now - self.previous_tick > OUTAGE_THRESHOLD:
            log.warning("Bot was offline for %s (since %s); deadlines in that gap need /admin reconcile.",
                        now - self.previous_tick, self.previous_tick.isoformat())

        from .ui import admin_cmds, member_cmds
        member_cmds.register(self)
        admin_cmds.register(self)
        synced = await self.tree.sync(guild=self.guild_obj)
        log.info("Synced %d slash commands to guild %s", len(synced), self.cfg.guild.guild_id)

    async def on_ready(self) -> None:
        if self._ready_once:  # on_ready fires again after reconnects
            return
        self._ready_once = True
        log.info("Connected as %s (DRY_RUN=%s, ENV=%s)", self.user, self.dry_run, self.cfg.env)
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
