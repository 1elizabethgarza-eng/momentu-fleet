"""Outbox worker. Each tick: heartbeat, queue scheduled posts, deliver due items exactly once.

Delivery outcome rules: success -> sent; missing channel/permission -> failed (admin sees it in /admin status);
Discord 5xx -> retry with backoff; timeout/unknown result -> needs_review (never blindly resent).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord.ext import tasks

from ..db.repos.outbox import OutboxItem
from ..ui.publisher import NoChannelError
from .jobs import ANNOUNCEMENT_GRACE, announcement_due

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)
TICK_SECONDS = 60


class Worker:
    def __init__(self, bot: MomentumBot) -> None:
        self.bot = bot
        self._inflight: set[str] = set()
        self.loop = tasks.loop(seconds=TICK_SECONDS)(self.tick)
        self.loop.error(self._on_error)
        self.loop.before_loop(self._before)

    async def _before(self) -> None:
        await self.bot.wait_until_ready()

    def start(self) -> None:
        if not self.loop.is_running():
            self.loop.start()

    async def _on_error(self, exc: BaseException) -> None:
        log.exception("Scheduler tick failed", exc_info=exc)

    async def tick(self) -> None:
        now = self.bot.clock.now()
        await self.bot.repos.heartbeat.tick(now)
        await self.queue_scheduled()
        for item in await self.bot.repos.outbox.claim_due(now):
            await self._deliver(item)

    async def queue_scheduled(self) -> None:
        now = self.bot.clock.now()
        s = await self.bot.repos.guilds.get(self.bot.cfg.guild.guild_id)
        if s is None:
            return
        due = announcement_due(s.announcement_weekday, s.announcement_time, s.announcement_timezone, now)
        if due:
            week, at = due
            await self.bot.repos.outbox.enqueue(
                dedupe_key=f"announce:{s.guild_id}:{week}", kind="setup_panel", guild_id=s.guild_id,
                payload={"week": str(week)}, due=at, now=now, not_after=at + ANNOUNCEMENT_GRACE)

    async def deliver(self, dedupe_key: str) -> None:
        """Deliver one item right away (e.g. a tracker confirmed after Monday 00:00)."""
        item = await self.bot.repos.outbox.get(dedupe_key)
        if item and item.status == "pending":
            await self._deliver(item)

    async def _deliver(self, item: OutboxItem) -> None:
        if item.dedupe_key in self._inflight:
            return
        self._inflight.add(item.dedupe_key)
        now = self.bot.clock.now()
        outbox = self.bot.repos.outbox
        try:
            handler = {"tracker_publish": self._tracker, "setup_panel": self._setup_panel}.get(item.kind)
            if handler is None:
                await outbox.mark_failed(item.id, now, f"unknown kind {item.kind}")
                return
            message_id = await handler(item)
            await outbox.mark_sent(item.id, self.bot.clock.now(), message_id)
        except (NoChannelError, discord.Forbidden, discord.NotFound) as exc:
            log.warning("Delivery %s failed permanently: %s", item.dedupe_key, exc)
            await outbox.mark_failed(item.id, now, str(exc))
        except discord.HTTPException as exc:
            if exc.status >= 500 or exc.status == 429:
                await outbox.mark_retry(item.id, now, f"HTTP {exc.status}")
            else:
                await outbox.mark_failed(item.id, now, f"HTTP {exc.status}: {exc.text[:200]}")
        except (TimeoutError, aiohttp.ClientError) as exc:
            log.warning("Delivery %s result unknown (%s); flagged for review", item.dedupe_key, type(exc).__name__)
            await outbox.mark_needs_review(item.id, now, type(exc).__name__)
        finally:
            self._inflight.discard(item.dedupe_key)

    # ------------------------------------------------------------------ handlers

    async def _tracker(self, item: OutboxItem) -> int:
        eid = int(item.payload["enrollment_id"])
        e = await self.bot.repos.enrollments.get(eid)
        if e is None:
            raise NoChannelError(f"enrollment {eid} no longer exists")
        return await self.bot.publisher.publish_tracker(eid)

    async def _setup_panel(self, item: OutboxItem) -> int:
        from ..domain.calendar import WeekId
        from ..ui.panels import post_setup_panel
        return await post_setup_panel(self.bot, WeekId.parse(item.payload["week"]))

