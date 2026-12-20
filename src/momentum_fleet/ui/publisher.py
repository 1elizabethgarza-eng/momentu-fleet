"""Discord side effects for trackers and receipts: post, pin, edit in place. Idempotent by stored message IDs."""

from __future__ import annotations

import dataclasses
import logging
from datetime import date, datetime
from typing import TYPE_CHECKING

import discord

from ..domain.enrollment import EnrollmentStatus
from ..render import tracker as tracker_render
from ..render.layout import AVATARS, mention
from ..services.tracker_svc import WeekData
from . import as_member, private_thread
from . import components as c

if TYPE_CHECKING:
    from ..bot import MomentumBot
    from ..db.repos.enrollments import Enrollment

log = logging.getLogger(__name__)

NO_MENTIONS = discord.AllowedMentions.none()


class NoChannelError(RuntimeError):
    pass


def tracker_view(eid: int, page: int, page_count: int, numbers_only: bool = False,
                 monthly_user: int | None = None, progress_label: str = "Monthly",
                 intro_user: int | None = None, boat_week: str | None = None,
                 next_week: bool = False) -> discord.ui.View:
    # Rows of two or three short buttons so phones don't leave one alone on a line (owner 2026-12-09):
    # Check in · Numbers only / Monthly · My intro · My look / Goal Details · History.
    v = c.view(timeout=None)
    c.button(v, "Check in", c.cid("trk", "upd", eid), style=discord.ButtonStyle.primary, emoji="✅", row=0)
    # Card style switch (owner request 2026-12-07): a button, not a command, so everyone finds it.
    c.button(v, "Show squares" if numbers_only else "Numbers only", c.cid("trk", "style", eid), row=0,
             emoji="🟧" if numbers_only else "🔢")
    if monthly_user:   # 📊 Monthly: the month so far and 1/3/6-month charts, private (owner 2026-12-09)
        c.button(v, progress_label, c.cid("mo", "view", monthly_user), row=1, emoji="📊")
    if intro_user:   # their intro card, privately, closed with Dismiss (owner 2026-12-09)
        c.button(v, "My intro", c.cid("in", "show", intro_user), row=1, emoji="🪪")
    c.button(v, "My look", c.cid("trk", "color", eid), row=1, emoji="🎨")   # color and picture, owner only (12-20)
    c.button(v, "Goal Details", c.cid("trk", "det", eid, 0), row=2, emoji="🔎")
    c.button(v, "History", c.cid("trk", "his", eid), row=2, emoji="🗓️")
    if boat_week and intro_user:   # the boat-mates' goals and big why, privately (owner 2026-12-12)
        c.button(v, "My Boat", c.cid("bd", "boat", boat_week, intro_user), row=2, emoji="⛵")
    if next_week:   # Sunday 12 AM until Monday noon, until they join (owner 2026-12-12)
        c.button(v, "Set Up Next Week", c.cid("su", "open"), row=4, emoji="⚓", style=discord.ButtonStyle.success)
    if page_count > 1:
        c.button(v, "◀ Prev", c.cid("trk", "pg", eid, max(0, page - 1)), row=3, disabled=page == 0)
        c.button(v, f"Page {page + 1}/{page_count}", c.cid("trk", "noop", eid), row=3, disabled=True)
        c.button(v, "Next ▶", c.cid("trk", "pg", eid, min(page_count - 1, page + 1)), row=3,
                 disabled=page >= page_count - 1)
    return v


def tracker_embed(r: tracker_render.TrackerRender) -> discord.Embed:
    e = discord.Embed(title=r.title, description=r.description, color=r.color)
    if r.footer:
        e.set_footer(text=r.footer)
    return e


class Publisher:
    def __init__(self, bot: MomentumBot) -> None:
        self.bot = bot

    async def personal_channel(self, guild_id: int, user_id: int) -> discord.abc.Messageable:
        member = await self.bot.repos.members.get(guild_id, user_id)
        if member is None or not member.personal_channel_id:
            raise NoChannelError(f"Member {user_id} has no personal channel; an admin must run /admin bind-member.")
        ch = self.bot.get_channel(member.personal_channel_id)
        if ch is None:
            ch = await self.bot.fetch_channel(member.personal_channel_id)
        return ch  # type: ignore[return-value]

    def context(self, wd: WeekData) -> tracker_render.TrackerContext:
        ctx = self.bot.tracker_svc.tracker_context(wd, self.bot.clock.now())
        if not ctx.owner_name:   # no intro name: the goals channel's name (most are named after the member)
            ref_ch = self.bot.get_channel(wd.personal_channel_id) if wd.personal_channel_id else None
            name = getattr(ref_ch, "name", "")
            if name:
                ctx = dataclasses.replace(ctx, owner_name=name)
        return ctx

    def render(self, wd: WeekData, page: int = 0) -> tuple[list[discord.Embed], discord.ui.View, int]:
        """The goals card: one message with two parts when there's a profile picture (owner 2026-12-09): a badge on
        top (the title, the picture large on the right) and the goals below it at full width, so the picture doesn't
        squeeze the goal lines onto two rows. Both parts carry the week's color stripe."""
        ctx = self.context(wd)
        r = tracker_render.render(ctx, page)
        embed = tracker_embed(r)
        server = getattr(self.bot.get_guild(wd.enrollment.guild_id), "icon", None)
        icon = self.bot.boat_icon or (server.url if server is not None else None)
        if r.footer and icon:                    # the logo's boat up close, else the server's icon (owner 12-12, 12-20)
            embed.set_footer(text=r.footer.removeprefix("⚓").strip(), icon_url=icon)
        embeds = [embed]
        quote = f"*{discord.utils.escape_markdown(wd.quote)}*" if wd.quote else ""   # quote for the week
        avatar = AVATARS.get(wd.enrollment.user_id)
        if avatar:
            badge = discord.Embed(title=embed.title, description=quote or None, color=embed.color)
            badge.set_thumbnail(url=avatar)
            embed.title = None
            embeds = [badge, embed]
        elif quote:
            embed.description = f"{quote}\n\n{embed.description or ''}"
        monthly = wd.enrollment.user_id if wd.month_notes or wd.reach_notes else None
        label = "Monthly" if wd.month_notes else "Progress"     # 📊 also shows number goals (owner 2026-12-09)
        return embeds, tracker_view(wd.enrollment.id, r.page, r.page_count, wd.numbers_only, monthly, label,
                                    wd.enrollment.user_id, str(wd.enrollment.week) if wd.boat else None,
                                    wd.next_week_open), r.page

    async def publish_tracker(self, enrollment_id: int) -> int:
        """Post (or re-render) the one tracker for this member/week, pin it and unpin last week's."""
        now = self.bot.clock.now()
        wd = await self.bot.tracker_svc.week_data(enrollment_id, now)
        e = wd.enrollment
        existing = await self.bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
        if existing:
            await self.refresh_tracker(enrollment_id)
            return existing[1]
        channel = await self.personal_channel(e.guild_id, e.user_id)
        embeds, v, _ = self.render(wd)
        # with the member's own name and picture, like their check-ins (owner 2026-12-20)
        msg = await as_member.send(self.bot, channel, e.guild_id, e.user_id, content="", embeds=embeds, view=v,
                                   allowed_mentions=NO_MENTIONS)
        if msg is None:
            msg = await channel.send(embeds=embeds, view=v, allowed_mentions=NO_MENTIONS)
        else:
            msg = channel.get_partial_message(msg.id)        # pins go through the bot, not the webhook
        await self._store_and_pin(e, channel, msg, now)
        await self._unpin_previous(e.guild_id, e.user_id, e.week)
        from .intro_ui import delete_goals_nudge
        await delete_goals_nudge(self.bot, e.guild_id, e.user_id)     # goals are set: the new-member button goes
        return msg.id

    async def _unpin_previous(self, guild_id: int, user_id: int, week) -> None:
        prev = await self.bot.repos.enrollments.latest_before(guild_id, user_id, week)
        if prev is None:
            return
        ref = await self.bot.repos.messages.get(guild_id, "tracker", str(prev.id))
        if ref is None:
            return
        try:
            channel = self.bot.get_channel(ref[0]) or await self.bot.fetch_channel(ref[0])
            await channel.get_partial_message(ref[1]).unpin(reason="New week's tracker")  # type: ignore[union-attr]
        except discord.HTTPException as exc:
            log.info("Previous tracker %s not unpinned: %s", prev.id, exc)

    async def _store_and_pin(self, e: Enrollment, channel, msg, now: datetime) -> None:
        put = self.bot.repos.messages.put
        await put(e.guild_id, "tracker", str(e.id), channel.id, msg.id, now)
        try:
            await msg.pin(reason=f"Momentum Crew tracker {e.week}")
            await put(e.guild_id, "tracker", str(e.id), channel.id, msg.id, now, pinned=True)
        except discord.HTTPException as exc:
            log.warning("Could not pin tracker %s: %s", e.id, exc)
        await private_thread.remove_pin_notice(self.bot, e.user_id, msg)

    async def post_checkin(self, enrollment_id: int, day: date) -> str | None:
        """A new check-in is one post at the bottom of the member's channel (owner 2026-12-20; two posts before):
        the summary line, which is what notifications show, with the goals card under it. The earlier post is deleted,
        so a channel only ever shows the newest; every day stays in History and on the who-checked-in board.
        A late check-in for an older week is only a line; that week's card is refreshed in place."""
        now = self.bot.clock.now()
        wd = await self.bot.tracker_svc.week_data(enrollment_id, now)
        e = wd.enrollment
        latest = await self.bot.repos.enrollments.for_member(e.guild_id, e.user_id, limit=1)
        ref = await self.bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
        if ref is None or not latest or latest[0].id != e.id:
            url = await self.post_receipt(enrollment_id, day, corrected=False)
            await self.refresh_tracker(enrollment_id)
            return url
        report = next(r for r in wd.reports if r.local_date == day)
        channel = await self.personal_channel(e.guild_id, e.user_id)
        embeds, v, _ = self.render(wd)
        msg = await self._send_summary(channel, wd, day, embeds=embeds, view=v)
        await self.bot.repos.checkins.set_receipt(report.id, msg.id)
        await self._store_and_pin(e, channel, msg, now)
        await self._retire_card(wd, *ref)
        return c.jump(e.guild_id, channel.id, msg.id)

    async def _send_summary(self, channel, wd: WeekData, day: date, **card):
        """The check-in, with the member's own name and picture when that's on, else from the bot."""
        e, text = wd.enrollment, self.bot.tracker_svc.receipt_text
        msg = await as_member.send(self.bot, channel, e.guild_id, e.user_id, content=text(wd, day, "", False),
                                   allowed_mentions=NO_MENTIONS, **card)
        if msg is None:
            return await channel.send(text(wd, day, mention(e.user_id), False), allowed_mentions=NO_MENTIONS, **card)
        return channel.get_partial_message(msg.id)       # pins go through the bot, not the webhook

    async def _retire_card(self, wd: WeekData, channel_id: int, message_id: int) -> None:
        guild_id = wd.enrollment.guild_id
        try:
            channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
            for r in wd.reports:
                if r.receipt_message_id == message_id:       # History must not link to a deleted post
                    await self.bot.repos.checkins.set_receipt(r.id, None)
            if not await as_member.delete(self.bot, channel, guild_id, message_id):
                await channel.get_partial_message(message_id).unpin(reason="Newer check-in")  # type: ignore[union-attr]
        except discord.HTTPException as exc:
            log.info("Old tracker message %s not cleared: %s", message_id, exc)

    async def refresh_tracker(self, enrollment_id: int, page: int = 0) -> bool:
        wd = await self.bot.tracker_svc.week_data(enrollment_id, self.bot.clock.now())
        ref = await self.bot.repos.messages.get(wd.enrollment.guild_id, "tracker", str(enrollment_id))
        if ref is None:
            return False
        embeds, v, _ = self.render(wd, page)
        try:
            channel = self.bot.get_channel(ref[0]) or await self.bot.fetch_channel(ref[0])
            return await as_member.edit(self.bot, channel, wd.enrollment.guild_id, ref[1], embeds=embeds, view=v)
        except discord.NotFound:
            log.warning("Tracker message for enrollment %s is gone; /admin rebuild-tracker can recreate it", enrollment_id)
            return False

    async def refresh_team_lines(self, guild_id: int, week) -> int:
        """Hourly: edit (silently) the cards whose title day or Your crew / Fleet lines changed since they were drawn
        (just-for-me cards too, for the day in the title).
        Returns how many cards were edited."""
        from . import notify
        edited = 0
        renders = self.bot.repos.renders
        live = (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST)   # out members too: their 🛟 shows (owner 12-12)
        es = [*await self.bot.repos.enrollments.for_week(guild_id, week.prev(), live, include_personal=True),
              *await self.bot.repos.enrollments.for_week(guild_id, week, live, include_personal=True)]
        for e in es:   # last week's cards too: the Set Up Next Week button goes away at Monday noon
            wd = await self.bot.tracker_svc.week_data(e.id, self.bot.clock.now())
            title = tracker_render.card_title(self.context(wd))
            h = notify.content_hash([title, *wd.team_lines, f"boat={wd.boat}", f"next={wd.next_week_open}"])
            seen = await renders.get(guild_id, "team_lines", str(e.id))
            if seen is not None and seen[0] == h:
                continue
            try:
                ok = await self.refresh_tracker(e.id)
            except discord.HTTPException as exc:
                log.info("Card %s not refreshed: %s", e.id, exc)
                continue
            if ok:
                edited += 1
            await renders.put(guild_id, "team_lines", str(e.id), h, self.bot.clock.now())
        return edited

    async def post_receipt(self, enrollment_id: int, day: date, corrected: bool) -> str | None:
        """The summary line by itself; returns its jump URL. A correction edits the day's post if it's still there,
        else it posts nothing new and links to the goals card, which shows the corrected day."""
        wd = await self.bot.tracker_svc.week_data(enrollment_id, self.bot.clock.now())
        e = wd.enrollment
        report = next(r for r in wd.reports if r.local_date == day)
        channel = await self.personal_channel(e.guild_id, e.user_id)
        old = report.receipt_message_id
        if old:
            who = "" if await as_member.is_member_post(self.bot, e.guild_id, old) else mention(e.user_id)
            text = self.bot.tracker_svc.receipt_text(wd, day, who, corrected)
            try:
                await as_member.edit(self.bot, channel, e.guild_id, old, content=text, allowed_mentions=NO_MENTIONS)
                return c.jump(e.guild_id, channel.id, old)  # type: ignore[union-attr]
            except discord.NotFound:
                log.info("Check-in post %s was deleted", old)
        if corrected:
            ref = await self.bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
            return c.jump(e.guild_id, *ref) if ref else None
        msg = await self._send_summary(channel, wd, day)
        await self.bot.repos.checkins.set_receipt(report.id, msg.id)
        return c.jump(e.guild_id, channel.id, msg.id)  # type: ignore[union-attr]
