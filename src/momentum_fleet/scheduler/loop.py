"""The single 60-second scheduler loop.

Order each tick (master spec §2.2 / addendum §11): heartbeat → pauses ending → reminders → strikes →
member finalization → leaderboard/board/announcement queueing → deliver due outbox items →
debounced edits of status boards and leaderboards → daily draft purge and backup.

Delivery outcomes: success -> sent; unnecessary -> cancelled; missing channel/permission/closed DMs -> failed
(visible in /admin status, never turned into a public message); Discord 5xx/429 -> retry with backoff;
timeout/unknown result -> needs_review (never blindly resent).
"""

from __future__ import annotations

import io
import logging
from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord.ext import tasks

from ..db.backup import run_backup_async
from ..db.repos.outbox import OutboxItem
from ..domain import pause as pause_rules
from ..domain.calendar import WeekId, format_local, get_zone, local_date, registration_closes
from ..render.status_board import render_board
from ..render.theme_post import render_reflection
from ..texts import community, messages
from ..ui import notify
from ..ui.names import refresh_names
from ..ui.publisher import NoChannelError
from .jobs import (
    ANNOUNCEMENT_GRACE,
    announcement_due,
    reflection_due,
    voice_call_due,
    wins_due,
)

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)
TICK_SECONDS = 60
TEAM_LINES_EVERY = timedelta(hours=1)      # 🤝 Your crew / ⚓ Fleet lines on the goals cards
QUIET_SWEEP_EVERY = timedelta(hours=1)
PAUSE_SWEEP_EVERY = timedelta(minutes=10)   # On Pause category: how often pauses starting or ending are checked
EDIT_DEBOUNCE = timedelta(seconds=30)
PODCAST_ON = False            # the weekly voice-note call and invites (owner switched them off 2026-12-12)
BOARD_DAYS_KEPT_LIVE = 2      # besides today's, the 2 previous boards keep updating (late reports)
LEADERBOARD_WEEKS_LIVE = 2
BOARD_REFRESH = timedelta(minutes=5)  # boards also depend on the clock (pending -> overdue at each member's midnight)



def weekly_files(files: list[tuple[str, bytes]]) -> list[discord.File]:
    """The weekly pictures, with a short description for screen readers. No text above them (owner 2026-12-28)."""
    alt = {"crew-standings": "Momentum Crew Progress", "momentum-weekly": "Your Boat Placement"}
    return [discord.File(io.BytesIO(b), filename=n, description=alt.get(n.rsplit("-", 2)[0])) for n, b in files]


class Worker:
    def __init__(self, bot: MomentumBot) -> None:
        self.bot = bot
        self._inflight: set[str] = set()
        self._last_backup: date | None = None
        self._last_pause_sweep: datetime | None = None
        self._last_team_lines: datetime | None = None
        self._last_quiet_sweep: datetime | None = None
        self._seen: dict[tuple[str, str], tuple[tuple, datetime]] = {}  # (kind, scope) -> (data signature, when)
        self.loop = tasks.loop(seconds=TICK_SECONDS)(self.tick)
        self.loop.error(self._on_error)
        self.loop.before_loop(self._before)

    async def _before(self) -> None:
        await self.bot.wait_until_ready()
        await self.cancel_retired()

    async def cancel_retired(self) -> int:
        """Messages the bot no longer sends (owner 2026-12-12: one noon reminder, no nudges, no strike warnings) but
        that may still be queued from before the update: cancelled, never sent. Safe on every start."""
        outbox, now, n = self.bot.repos.outbox, self.bot.clock.now(), 0
        for prefix in ("remind:", "finalwarn:", "strictremind:", "buddy:nudge:", "buddy:half:", "challenge:"):
            n += await outbox.cancel_prefix(prefix, now)
        for item in await outbox.pending_prefix("strike:"):
            if item.dedupe_key.endswith((":1", ":2")):
                n += await outbox.cancel(item.dedupe_key, now) or 0
        if n:
            log.info("Cancelled %d retired queued message(s)", n)
        return n

    def start(self) -> None:
        if not self.loop.is_running():
            self.loop.start()

    async def _on_error(self, exc: BaseException) -> None:
        log.exception("Scheduler tick failed", exc_info=exc)

    # ------------------------------------------------------------------ tick

    async def tick(self) -> None:
        bot = self.bot
        now = bot.clock.now()
        acc = bot.accountability
        s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
        await bot.repos.heartbeat.tick(now)
        if not bot.dry_run:
            try:
                await refresh_names(bot, now)   # plain-text names instead of "@Unknown User" (owner 2026-12-09)
            except Exception:
                log.exception("name lookup failed")
        await acc.end_pauses(now)
        await acc.queue_registration_reminders(now)
        await acc.queue_daily_reminders(now)
        await acc.evaluate_strikes(now)
        await acc.finalize_due(now)
        await bot.buddy_svc.tick(now)
        if not bot.dry_run:
            try:
                from ..ui.monthly_ui import queue as queue_monthly
                await queue_monthly(bot, now)     # monthly goals: first-week offer, month-end check (owner 2026-12-09)
            except Exception:
                log.exception("monthly goals queue failed")
        if s is not None:
            await acc.queue_leaderboard(now, s.leaderboard_delay_min)
            await acc.queue_board(now, s.board_timezone)
            await self.queue_scheduled()
        from ..ui.quick_board import tick as quick_tick
        try:
            await quick_tick(bot)      # quick goals: time's-up pings, sprints, 4 AM resets, bars and dots
        except Exception:              # it runs every minute: a problem here must not stop the check-ins
            log.exception("Quick-goals tick failed")
        for item in await bot.repos.outbox.claim_due(now):
            await self._deliver(item)
        if s is not None and not bot.dry_run:
            await self.sync_boards(s.board_timezone)
            await self.sync_leaderboards(s.board_timezone)
            await self.sync_boats()
        await self.maybe_backup()
        last = self._last_pause_sweep
        if last is None or not last <= now < last + PAUSE_SWEEP_EVERY:
            self._last_pause_sweep = now
            from ..ui.inactive import pause_sweep
            await pause_sweep(bot)     # goals channels of members on a pause/vacation move to On Pause, and back
            from ..ui.review_ui import sweep as review_sweep
            await review_sweep(bot)    # Sunday 6 PM backup "Write my review" offers
            from ..ui.quick_ui import sweep as quick_sweep
            await quick_sweep(bot)     # unfinished quick-goals cards go after 3 days
            from ..ui.quick_photos import sweep as photo_sweep
            await photo_sweep(bot)     # quick-goals photos go after 7 days
            from ..ui.watchers import refresh as refresh_watchers
            await refresh_watchers(bot)   # 👀 Watching from the Dock (only when turned on)
        last = self._last_quiet_sweep
        if last is None or not last <= now < last + QUIET_SWEEP_EVERY:
            self._last_quiet_sweep = now
            from ..ui.inactive import sweep as quiet_sweep
            await quiet_sweep(bot)     # quiet members: a note, then the Inactive category, then off the list
        last = self._last_team_lines
        if s is not None and (last is None or not last <= now < last + TEAM_LINES_EVERY):
            self._last_team_lines = now
            week = WeekId.of(local_date(now, get_zone(s.board_timezone)))
            await bot.publisher.refresh_team_lines(s.guild_id, week)

    async def queue_scheduled(self) -> None:
        now = self.bot.clock.now()
        s = await self.bot.repos.guilds.get(self.bot.cfg.guild.guild_id)
        if s is None:
            return
        due = announcement_due(s.announcement_weekday, s.announcement_time, s.announcement_timezone, now)
        outbox = self.bot.repos.outbox
        if due:
            week, at = due
            await outbox.enqueue(
                dedupe_key=f"announce:{s.guild_id}:{week}", kind="setup_panel", guild_id=s.guild_id,
                payload={"week": str(week)}, due=at, now=now, not_after=at + ANNOUNCEMENT_GRACE)
            # the theme is in that post only; main-board had the same text again (owner 2026-12-20)
        # quick-goals: no morning repost of the panel any more: even a silent post lights the channel up as unread at
        # 6 AM. The shared card moves only when someone joins it (quick_board.place, owner 2026-12-20).
        # Owner 2026-12-12: no more podcast; its channel is now weekly-totals-and-review (the review cards).
        call = voice_call_due(s.announcement_timezone, now) if PODCAST_ON and s.channel("podcast") else None
        if call:   # podcast: Thursday call for voice notes (only once a podcast channel is configured)
            week, at = call
            if await outbox.enqueue(
                    dedupe_key=f"voicecall:{s.guild_id}:{week}", kind="voice_call", guild_id=s.guild_id, due=at,
                    now=now, payload={"week": str(week)}, not_after=at + ANNOUNCEMENT_GRACE):
                from ..ui.podcast_ui import send_invites
                await send_invites(self.bot, week)    # a few members personally invited, fair rotation
        wins = wins_due(s.announcement_timezone, now)
        fun = "fun_things" if s.channel("fun_things") else "main_board"
        if wins and s.channel(fun):   # Friday noon, no sound: share a win, a photo, a meme... (owner 2026-12-29)
            week, at = wins
            text = community.WINS[week.iso_week % len(community.WINS)] + "\n" + community.GOOD_STUFF
            await outbox.enqueue(
                dedupe_key=f"wins:{s.guild_id}:{week}", kind="post", guild_id=s.guild_id, due=at, now=now,
                payload={"channel_key": fun, "content": text, "silent": True},
                not_after=at + ANNOUNCEMENT_GRACE)
        # The Tuesday recap was folded into Monday's two images (owner request 2026-12-07).
        if s.reflection_prompts:  # off by default (master spec §4)
            slot_due = reflection_due(s.announcement_timezone, now)
            if slot_due:
                slot, week, at = slot_due
                theme = await self.bot.setup_svc.theme_for(s.guild_id, week, now, freeze=True)
                text = render_reflection(slot, theme)
                if text:
                    await outbox.enqueue(
                        dedupe_key=f"reflect:{s.guild_id}:{week}:{slot}", kind="post", guild_id=s.guild_id,
                        due=at, now=now, payload={"channel_key": "main_board", "content": text},
                        not_after=at + ANNOUNCEMENT_GRACE)

    async def display_names(self, user_ids) -> dict[int, str]:
        """Server display names for the images (no members intent: cache, then REST, then the intro card name)."""
        bot = self.bot
        gid = bot.cfg.guild.guild_id
        guild = bot.get_guild(gid)
        out: dict[int, str] = {}
        for uid in user_ids:
            name = None
            if guild is not None:
                m = guild.get_member(uid)
                if m is None:
                    try:
                        m = await guild.fetch_member(uid)
                    except discord.HTTPException:
                        m = None
                name = m.display_name if m is not None else None
            if not name:
                intro = await bot.repos.intros.get(gid, uid)
                name = intro.name if intro and intro.name else "Member"
            out[uid] = name
        return out

    async def last_progress(self, week: WeekId, user_ids: list[int]) -> dict[int, Fraction]:
        """Each member's weekly % from their most recent earlier week with goals (up to 8 weeks back), for the
        +/- on the Momentum Crew Progress picture (owner 2026-12-14). Not "just for me" weeks."""
        acc, out, w = self.bot.accountability, {}, week.prev()
        want = set(user_ids)
        for _ in range(8):
            if not want - out.keys():
                break
            eligible = (await acc.recap_data(w))[0] + await acc.out_rows(w)
            for r in eligible:
                if r.user_id in want and r.user_id not in out:
                    out[r.user_id] = r.progress
            w = w.prev()
        return out

    async def boat_record(self, week: WeekId) -> tuple[Fraction, tuple[int, ...], WeekId] | None:
        """The best boat average of any week before ``week`` (the last year), who was on it and when, for 🏆 on the
        boat picture (owner 2026-12-14). An earlier record wins a tie."""
        bot, gid = self.bot, self.bot.cfg.guild.guild_id
        best: tuple[Fraction, tuple[int, ...], WeekId] | None = None
        w = week.prev()
        for _ in range(52):
            groups = await bot.repos.buddies.groups(gid, w)
            if groups:
                eligible = (await bot.accountability.recap_data(w))[0]
                progress = {r.user_id: r.progress for r in eligible}
                for g in groups:
                    done = [u for u in g.members if u in progress]
                    if done:
                        avg = sum((progress[u] for u in done), Fraction(0)) / len(done)
                        if best is None or avg >= best[0]:      # going back in time: the earliest one wins a tie
                            best = (avg, tuple(done), w)
            w = w.prev()
        return best

    async def weekly_post(self, week: WeekId, preview: bool = False) -> tuple[list[tuple[str, bytes]], str]:
        """Monday's two pictures for ``week`` (Momentum Crew Progress, Your Boat Placement). Returns (files, hash of the
        data shown)."""
        from ..render import weekly_images as wi
        bot, now = self.bot, self.bot.clock.now()
        gid, acc = bot.cfg.guild.guild_id, bot.accountability
        theme = await bot.setup_svc.theme_for(gid, week, now, freeze=True)
        eligible, not_completed, checkins, comebacks = await acc.recap_data(week, preview)
        out = await acc.out_rows(week, preview)
        ids = [r.user_id for r in eligible + out]
        names = await self.display_names(ids)
        streaks = await acc.finish_streaks(week, ids, preview)
        came_back = {u for u, _ in comebacks}
        own = await bot.repos.members.personal_emojis(gid)        # their personal emoji, ⚓ by default (2026-12-12)

        def emoji(u: int) -> str:
            return own.get(u) or "⚓"
        # Owner 2026-12-12: everyone with goals is listed; ⛵ and medals by level (90/80/70%) for the challenge crew,
        # members who were out below them, by progress.
        made = sorted(eligible, key=lambda r: (-r.progress, names[r.user_id].lower()))
        before = await self.last_progress(week, ids)

        def change(u: int, now_pct: Fraction) -> Fraction | None:
            return now_pct - before[u] if u in before else None
        people = [wi.PersonRow(wi.medal_level(r.progress), names[r.user_id], r.progress,
                               perfect=r.progress == 100 and r.punctuality == 100,
                               streak=streaks.get(r.user_id, 0), comeback=r.user_id in came_back,
                               emoji=emoji(r.user_id), change=change(r.user_id, r.progress)) for r in made]
        people += [wi.PersonRow(0, names[r.user_id], r.progress, comeback=r.user_id in came_back,
                                emoji=emoji(r.user_id), made=False, change=change(r.user_id, r.progress))
                   for r in sorted(out, key=lambda r: (-r.progress, names[r.user_id].lower()))]
        progress = {r.user_id: r.progress for r in eligible}
        crews = []
        for g in await bot.repos.buddies.groups(gid, week):
            done = [u for u in g.members if u in progress]
            if done:
                crews.append((sum((progress[u] for u in done), Fraction(0)) / len(done), tuple(names[u] for u in done),
                              tuple(emoji(u) for u in done)))
        crews.sort(key=lambda c: -c[0])
        crew_rows = [wi.CrewRow(1 + sum(1 for p, _, _ in crews if p > pct), n, pct, e) for pct, n, e in crews]
        avg = sum(progress.values(), Fraction(0)) / len(progress) if progress else None
        rec = await self.boat_record(week)
        record = None
        if rec is not None:
            who = await self.display_names(list(rec[1]))
            record = wi.BoatRecord(rec[0], tuple(who[u] for u in rec[1]), rec[2].iso_week)
        files = [(f"crew-standings-{week}.png", wi.standings_png(week, people, not_completed, preview=preview)),
                 (f"momentum-weekly-{week}.png", wi.crews_png(week, theme.name, len(eligible), avg, record,
                                                              crew_rows, preview=preview))]
        h = notify.content_hash(["no text", repr(people), repr(crew_rows), str(not_completed), str(checkins), repr(record)])
        return files, h

    async def maybe_backup(self) -> None:
        """Once a day: purge abandoned drafts (30 days) and write the rotating backups."""
        today = self.bot.clock.now().date()
        if self._last_backup == today or self.bot.cfg.db_path.name == ":memory:":
            return
        purged = await self.bot.repos.drafts.purge_older_than(self.bot.clock.now())
        if purged:
            log.info("Purged %d abandoned draft(s) older than 30 days", purged)
        try:
            created = await run_backup_async(self.bot.cfg.db_path, today)
            if created:
                log.info("Backups written: %s", ", ".join(p.name for p in created))
            self._last_backup = today
        except Exception:
            log.exception("Daily backup failed")

    # ------------------------------------------------------------------ delivery

    async def deliver(self, dedupe_key: str) -> None:
        item = await self.bot.repos.outbox.get(dedupe_key)
        if item and item.status == "pending":
            await self._deliver(item)

    async def _deliver(self, item: OutboxItem) -> None:
        if item.dedupe_key in self._inflight:
            return
        self._inflight.add(item.dedupe_key)
        now = self.bot.clock.now()
        outbox = self.bot.repos.outbox
        handlers = {
            "tracker_publish": self._tracker, "setup_panel": self._setup_panel, "dm": self._dm, "post": self._post,
            "pause_return": self._pause_return, "board_create": self._board_create,
            "leaderboard_post": self._leaderboard_post, "buddy": self._buddy, "voice_call": self._voice_call,
            "pod_invite": self._pod_invite, "reminder": self._reminder, "qg_due": self._quick_due,
            "reminder_panel": self._reminder_panel, "monthly": self._monthly,
            "delete_msg": self._delete_msg, "boats_post": self._boats_post,
            "crew_news": self._crew_news, "qg_soon": self._quick_soon,
        }
        try:
            handler = handlers.get(item.kind)
            if handler is None:
                await outbox.mark_failed(item.id, now, f"unknown kind {item.kind}")
                return
            message_id = await handler(item)
            await outbox.mark_sent(item.id, self.bot.clock.now(), message_id)
        except notify.SkipDelivery as exc:
            await outbox.mark_cancelled(item.id, now, str(exc))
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

    async def _check_conditions(self, payload: dict) -> None:
        repos = self.bot.repos
        if "unless_reported" in payload:
            eid, d = payload["unless_reported"]
            if any(r.local_date.isoformat() == d for r in await repos.checkins.reports(int(eid))):
                raise notify.SkipDelivery("already reported")
            e = await repos.enrollments.get(int(eid))
            if e is None or e.status.value != "enrolled":
                raise notify.SkipDelivery("enrollment no longer active")
        if "unless_enrolled" in payload:
            uid, week = payload["unless_enrolled"]
            if await repos.enrollments.for_member_week(self.bot.cfg.guild.guild_id, int(uid), WeekId.parse(week)):
                raise notify.SkipDelivery("already enrolled")

    async def _buddy(self, item: OutboxItem) -> int:
        """Buddy message to the member's chosen place (personal channel by default, or DMs)."""
        await self._check_conditions(item.payload)
        if "require_buddy" in item.payload:
            week, uid = item.payload["require_buddy"]
            if not await self.bot.buddy_svc.enabled():
                raise notify.SkipDelivery("buddies are turned off")
            if not await self.bot.repos.buddies.buddies_of(self.bot.cfg.guild.guild_id, WeekId.parse(week), int(uid)):
                raise notify.SkipDelivery("no longer in a buddy group")
        content = item.payload["content"]
        if item.payload.get("public"):
            return await notify.post_both(self.bot, int(item.payload["user_id"]), content)
        if "note_from" in item.payload:
            return await notify.post_note(self.bot, int(item.payload["user_id"]), int(item.payload["note_from"]), content)
        if "boat" in item.payload:
            content = content.replace("{boat}", await notify.boat_links(self.bot, item.payload["boat"]))
        return await notify.send_buddy(self.bot, int(item.payload["user_id"]), content,
                                       item.payload.get("buttons", []), skip=item.payload.get("skip", True),
                                       silent="boat" not in item.payload)

    async def _dm(self, item: OutboxItem) -> int:
        await self._check_conditions(item.payload)
        if item.payload.get("channel"):   # missed check-ins and final warnings: always the member's goals channel
            return await notify.to_goals_channel(self.bot, int(item.payload["user_id"]), item.payload["content"],
                                                 item.payload.get("buttons", []))
        if item.payload.get("loud"):      # about to lose their spot: this one rings (owner 2026-12-29)
            return await notify.to_goals_channel(self.bot, int(item.payload["user_id"]), item.payload["content"],
                                                 item.payload.get("buttons", []), silent=False)
        return await notify.send_private(self.bot, int(item.payload["user_id"]), item.payload["content"],
                                         item.payload.get("buttons", []),
                                         private_only=bool(item.payload.get("private_only")))

    async def _delete_msg(self, item: OutboxItem) -> int:
        """Delayed delete of quiet messages (an unused ⚓ day on deck, the next day at 9 PM), or of one
        message by its channel and id (the quick-goal ⏰ ping, owner 2026-12-12)."""
        if "message_id" in item.payload:
            try:
                ch = self.bot.get_channel(int(item.payload["channel_id"])) or await self.bot.fetch_channel(
                    int(item.payload["channel_id"]))
                await ch.get_partial_message(int(item.payload["message_id"])).delete()
            except (discord.HTTPException, KeyError):
                pass                                        # already gone
            return 0
        await notify.delete_sent(self.bot, int(item.payload["user_id"]), item.payload["keys"])
        return 0

    async def _post(self, item: OutboxItem) -> int:
        await self._check_conditions(item.payload)
        return await notify.post(self.bot, item.payload["channel_key"], item.payload["content"],
                                 item.payload.get("mention_user_id"), item.payload.get("buttons", []),
                                 silent=item.payload.get("silent", False))

    async def _reminder(self, item: OutboxItem) -> int:
        from ..ui.reminder_ui import deliver
        return await deliver(self.bot, item.dedupe_key, item.payload)

    async def _monthly(self, item: OutboxItem) -> int:
        from ..ui.monthly_ui import deliver
        return await deliver(self.bot, item.payload)

    async def _quick_due(self, item: OutboxItem) -> int:
        # one may still be queued from before 2026-12-20: quick_board.tick rings for due goals now
        raise notify.SkipDelivery("goal pings come from the shared card now")

    async def _quick_soon(self, item: OutboxItem) -> int:
        from ..ui.quick_board import send_soon
        return await send_soon(self.bot, item.dedupe_key, item.payload)

    async def _reminder_panel(self, item: OutboxItem) -> int:
        # one may still be queued from before 2026-12-20: the panel now moves when someone uses quick goals
        raise notify.SkipDelivery("no morning repost of the quick-goals panel")

    async def _voice_call(self, item: OutboxItem) -> int:
        from ..ui.podcast_ui import post_call
        return await post_call(self.bot, WeekId.parse(item.payload["week"]))

    async def _pod_invite(self, item: OutboxItem) -> int:
        from ..ui.podcast_ui import invite_text
        uid = int(item.payload["user_id"])
        return await notify.to_goals_channel(self.bot, uid, await invite_text(self.bot, WeekId.parse(item.payload["week"])))

    async def _tracker(self, item: OutboxItem) -> int:
        eid = int(item.payload["enrollment_id"])
        if await self.bot.repos.enrollments.get(eid) is None:
            raise NoChannelError(f"enrollment {eid} no longer exists")
        return await self.bot.publisher.publish_tracker(eid)

    async def _boats_post(self, item: OutboxItem) -> int:
        from ..ui.boats_post import post
        return await post(self.bot, WeekId.parse(item.payload["week"]))

    async def _setup_panel(self, item: OutboxItem) -> int:
        from ..ui.panels import post_setup_panel
        return await post_setup_panel(self.bot, WeekId.parse(item.payload["week"]), ping=True)

    async def _pause_return(self, item: OutboxItem) -> int:
        bot = self.bot
        p = await bot.repos.pauses.get(int(item.payload["pause_id"]))
        if p is None or p.status == pause_rules.PauseStatus.CANCELLED:
            raise notify.SkipDelivery("pause cancelled")
        prefs = await bot.repos.members.prefs_for(p.guild_id, p.user_id, WeekId(9999, 1))
        if prefs is None:
            raise notify.SkipDelivery("no profile")
        tz = get_zone(prefs.timezone)
        now = bot.clock.now()
        ctx = pause_rules.return_context(tz, now)
        lines = [messages.PAUSE_WELCOME_BACK.format(name=f"<@{p.user_id}>")]
        if ctx.window_open and ctx.week is not None:
            if await bot.repos.enrollments.for_member_week(p.guild_id, p.user_id, ctx.week) is None:
                lines.append(messages.PAUSE_WINDOW_OPEN.format(
                    week=ctx.week, closes=format_local(registration_closes(ctx.week, tz), tz)))
        else:
            lines.append(messages.PAUSE_WINDOW_CLOSED.format(opens=format_local(ctx.next_opening, tz)))
        return await notify.to_goals_channel(bot, p.user_id, "\n\n".join(lines), [["Open Weekly Setup", "mf:su:open"]])

    async def _board_create(self, item: OutboxItem) -> int:
        bot = self.bot
        d = date.fromisoformat(item.payload["date"])
        s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
        parts = render_board(d, await bot.accountability.board_rows(d, bot.clock.now()), board_tz_label=s.board_timezone,
                             quick_channel=s.channels.get("quick_goals"))
        mid = await notify.post_parts(bot, "daily_status", "board", str(d), parts, silent=True)   # posted at midnight
        await bot.repos.renders.put(s.guild_id, "board", str(d), notify.content_hash(parts), bot.clock.now())
        return mid

    async def _leaderboard_post(self, item: OutboxItem) -> int:
        """Monday: the two weekly images (they replace the text leaderboard and the Tuesday recap)."""
        bot = self.bot
        week = WeekId.parse(item.payload["week"])
        files, h = await self.weekly_post(week)
        channel = await notify.channel_for(bot, "weekly_leaderboard")
        first = 0
        for i, part in enumerate(files):   # owner 2026-12-14: two posts
            ref = await bot.repos.messages.get(bot.cfg.guild.guild_id, "leaderboard", f"{week}:{i}")
            if ref is not None:      # already sent (a retry after a crash): never post twice
                first = first or ref[1]
                continue
            msg = await channel.send(files=weekly_files([part]), allowed_mentions=notify.NO_MENTIONS)
            await bot.repos.messages.put(bot.cfg.guild.guild_id, "leaderboard", f"{week}:{i}", channel.id, msg.id,
                                         bot.clock.now())
            first = first or msg.id
        now = bot.clock.now()
        await bot.repos.renders.put(bot.cfg.guild.guild_id, "leaderboard", str(week), h, now)
        if bot.cfg.crew_news and bot.cfg.voice_key:     # 📻 the spoken show, under the pictures (owner 2026-12-30)
            await bot.repos.outbox.enqueue(dedupe_key=f"news:{bot.cfg.guild.guild_id}:{week}", kind="crew_news",
                                           guild_id=bot.cfg.guild.guild_id, payload={"week": str(week)}, due=now, now=now,
                                           not_after=now + timedelta(hours=12))
        return first

    async def _crew_news(self, item: OutboxItem) -> int:
        from ..services.voice_svc import VoiceError
        from ..ui import crew_news
        if not self.bot.cfg.crew_news:
            raise notify.SkipDelivery("Crew News is turned off")
        try:
            return await crew_news.post(self.bot, WeekId.parse(item.payload["week"]))
        except VoiceError as exc:                       # the pictures are up: just no show this week
            log.warning("No Crew News this week: %s", exc)
            raise notify.SkipDelivery(f"no audio: {exc}") from None

    # ------------------------------------------------------------------ debounced edits

    async def _changed(self, kind: str, scope: str, week: WeekId, max_age: timedelta | None) -> bool:
        """Skip the (expensive) recompute unless the message was posted and its data changed (or aged out)."""
        if await self.bot.repos.renders.get(self.bot.cfg.guild.guild_id, kind, scope) is None:
            return False  # never posted (or posted before render tracking): nothing to edit
        now = self.bot.clock.now()
        sig = await self.bot.repos.checkins.week_signature(self.bot.cfg.guild.guild_id, str(week))
        seen = self._seen.get((kind, scope))
        if seen and seen[0] == sig and (max_age is None or now - seen[1] < max_age):
            return False
        self._seen[(kind, scope)] = (sig, now)
        return True

    async def _apply_edit(self, kind: str, scope: str, channel_key: str, parts: list[str], h: str, edit=None) -> None:
        """Edit in place when the content changed, at most once per debounce window. Never pings.
        ``edit`` (async, no arguments) replaces the default text edit, e.g. for the weekly images."""
        bot, gid = self.bot, self.bot.cfg.guild.guild_id
        state = await bot.repos.renders.get(gid, kind, scope)
        if state is None or state[0] == h:
            return
        if bot.clock.now() - state[1] < EDIT_DEBOUNCE:
            self._seen.pop((kind, scope), None)  # changed but debounced: recompute next tick
            return
        try:
            if edit is not None:
                await edit()
            else:
                await notify.edit_parts(bot, channel_key, kind, scope, parts)
            await bot.repos.renders.put(gid, kind, scope, h, bot.clock.now())
        except (discord.HTTPException, NoChannelError) as exc:
            log.warning("%s %s edit failed: %s", kind, scope, exc)

    async def sync_boards(self, board_tz: str) -> None:
        bot = self.bot
        today = local_date(bot.clock.now(), get_zone(board_tz))
        for back in range(0, BOARD_DAYS_KEPT_LIVE + 1):
            d = today - timedelta(days=back)
            if await self._changed("board", str(d), WeekId.of(d), BOARD_REFRESH):
                s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
                parts = render_board(d, await bot.accountability.board_rows(d, bot.clock.now()), board_tz_label=board_tz,
                                     quick_channel=s.channels.get("quick_goals"))
                await self._apply_edit("board", str(d), "daily_status", parts, notify.content_hash(parts))

    async def sync_leaderboards(self, board_tz: str) -> None:
        week = WeekId.of(self.bot.clock.now().date()).prev()
        for _ in range(LEADERBOARD_WEEKS_LIVE):
            if await self._changed("leaderboard", str(week), week, None):
                await self._edit_weekly(week)
            week = week.prev()

    async def sync_boats(self) -> None:
        """⛵ The boats picture shows how everyone is doing from Saturday, then the final result (owner 2026-12-28)."""
        from ..ui import boats_post
        this = WeekId.of(self.bot.clock.now().date())
        for week in (this, this.prev()):
            if await self._changed(boats_post.BOATS_REF, str(week), week, BOARD_REFRESH):
                view = await boats_post.look(self.bot, week)

                async def edit(week=week, view=view) -> None:
                    await boats_post.redraw(self.bot, week, view)
                await self._apply_edit(boats_post.BOATS_REF, str(week), "weekly_leaderboard", [], view.key, edit)

    async def _edit_weekly(self, week: WeekId) -> None:
        """Late changes: redraw the images and edit the Monday post in place (silently)."""
        bot = self.bot
        files, h = await self.weekly_post(week)

        async def edit() -> None:
            gid = bot.cfg.guild.guild_id
            refs = [await bot.repos.messages.get(gid, "leaderboard", f"{week}:{i}") for i in (0, 1)]
            if refs[0] is None:
                return
            # Weeks posted before 2026-12-14 have both images in one message: keep editing it that way.
            msgs = [[f] for f in files] if refs[1] is not None else [files]
            for ref, part in zip(refs, msgs, strict=False):
                channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
                await channel.get_partial_message(ref[1]).edit(  # type: ignore[union-attr]
                    content=None, attachments=weekly_files(part), allowed_mentions=notify.NO_MENTIONS)

        await self._apply_edit("leaderboard", str(week), "weekly_leaderboard", [], h, edit)
