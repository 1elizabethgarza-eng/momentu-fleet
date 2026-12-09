"""Accountability engine (master spec §7–§8): reminders, strikes, finalization, board and leaderboard data.

Called every scheduler tick. Every outgoing message is queued in the outbox under a unique dedupe key,
so repeated ticks and restarts never duplicate anything. DRY_RUN computes and logs every strike and
removal but posts nothing punitive or public and does not change enrollment status.
"""

from __future__ import annotations

import dataclasses
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

from ..db.repos import Repos
from ..db.repos.enrollments import Enrollment
from ..domain import enrollment as enr
from ..domain import pause as pause_rules
from ..domain import strikes
from ..domain.calendar import (
    REGISTRATION_REMINDER_TIME,
    STRICT_REMINDER_TIME,
    WeekId,
    checkin_deadline,
    format_date,
    format_deadline,
    get_zone,
    local_date,
    local_instant,
    not_before_morning,
    parse_reminder,
    parse_warning,
    registration_closes,
    reminder_instant,
    week_finalize_instant,
)
from ..domain.enrollment import EnrollmentStatus
from ..domain.scoring import attendance, score_week
from ..render.layout import mention
from ..render.leaderboard import LeaderRow
from ..render.status_board import BoardRow, BoardStatus
from ..texts import approved, messages
from .enrollment_svc import EnrollmentService

log = logging.getLogger(__name__)

STATUS_LIVE = (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST)


@dataclass(frozen=True)
class MemberWeek:
    enrollment: Enrollment
    required: list[date]           # required active dates (exempt removed)
    reports: dict[date, bool]      # date -> on time
    exempt: set[date]
    held: set[date]

    @property
    def tz(self):
        return get_zone(self.enrollment.timezone)


def recovery_buttons(enrollment_id: int) -> list[list[str]]:
    """🔥 Full Comeback / 🎯 One Thing / 💭 Mindset Reset. The first two work only for the member themself."""
    return [[messages.RECOVERY_FULL, f"mf:rc:full:{enrollment_id}"],
            [messages.RECOVERY_ONE, f"mf:rc:one:{enrollment_id}"],
            [messages.RECOVERY_MIND, f"mf:rc:mind:{enrollment_id}"]]


def fraction_text(v: Fraction | None) -> str | None:
    return None if v is None else f"{v.numerator}/{v.denominator}"


def parse_fraction(text: str | None) -> Fraction | None:
    return None if text is None else Fraction(text)


class AccountabilityService:
    def __init__(self, repos: Repos, setup: EnrollmentService, guild_id: int, dry_run: bool) -> None:
        self.r = repos
        self.setup = setup
        self.guild_id = guild_id
        self.dry_run = dry_run

    # ------------------------------------------------------------------ data

    @staticmethod
    def weeks_around(now: datetime) -> list[WeekId]:
        """ISO weeks any time zone can currently be in, plus the previous week (late Sunday deadlines)."""
        days = {(now + timedelta(hours=h)).date() for h in (-36, -12, 0, 14)}
        return sorted({WeekId.of(d) for d in days} | {WeekId.of(now.date()).prev()})

    async def live_enrollments(self, now: datetime) -> list[Enrollment]:
        out: list[Enrollment] = []
        for w in self.weeks_around(now):
            out += await self.r.enrollments.for_week(self.guild_id, w, STATUS_LIVE)
        return out

    async def member_week(self, e: Enrollment) -> MemberWeek:
        return (await self.member_weeks([e]))[e.id]

    async def member_weeks(self, es: list[Enrollment]) -> dict[int, MemberWeek]:
        """Batch form: three queries for any number of enrollments (each query costs ~1 ms on Windows)."""
        ids = [e.id for e in es]
        exempt_by = await self.r.exempt.dates_many(ids)
        reports_by = await self.r.checkins.reports_many(ids)
        outages = await self.r.outages.unreviewed()
        out: dict[int, MemberWeek] = {}
        for e in es:
            exempt = exempt_by[e.id]
            required = [d for d in enr.required_days(e.week, e.active_days, e.first_allowed_date) if d not in exempt]
            reports = {r.local_date: r.on_time for r in reports_by[e.id]}
            tz = get_zone(e.timezone)
            held: set[date] = set()
            for o in outages:
                held |= {d for d in required if d not in reports and o.covers(checkin_deadline(d, tz))}
            out[e.id] = MemberWeek(e, required, reports, exempt, held)
        return out

    # ------------------------------------------------------------------ reminders

    async def queue_daily_reminders(self, now: datetime) -> int:
        """8:00 PM local (or the member's chosen time) on D for an unreported required date D, before D's deadline.

        On a last-chance day (one more miss removes them) a final warning goes out instead, at the member's
        warning time (default 6 PM), in their goals channel."""
        n = 0
        live = [e for e in await self.live_enrollments(now) if e.status == EnrollmentStatus.ENROLLED]
        weeks = await self.member_weeks(live)  # no automated reminders after a challenge is lost
        chosen = await self.r.members.reminder_times(self.guild_id)   # personal times (owner request 2026-12-06)
        warn_at = await self.r.members.warning_times(self.guild_id)   # final-warning times (owner request 2026-12-07)
        for e in live:
            mw = weeks[e.id]
            when = parse_reminder(chosen.get(e.user_id))
            state = strikes.evaluate(mw.required, mw.reports.keys(), lambda x, tz=mw.tz: checkin_deadline(x, tz), now,
                                     held_days=mw.held)
            for d in mw.required:
                deadline = checkin_deadline(d, mw.tz)
                if d in mw.reports:
                    continue
                if self._last_chance(e, state, d):
                    # One more miss removes them: a final warning at their chosen time, in their goals channel,
                    # in place of the daily reminder (sent even if the daily reminder is off).
                    at = reminder_instant(d, mw.tz, parse_warning(warn_at.get(e.user_id)))
                    if not at <= now < deadline:
                        continue
                    n += await self.r.outbox.enqueue(
                        dedupe_key=f"finalwarn:{self.guild_id}:{e.user_id}:{e.week}:{d}", kind="dm",
                        guild_id=self.guild_id,
                        payload={"user_id": e.user_id, "channel": True,
                                 "content": messages.FINAL_WARNING.format(member=f"<@{e.user_id}>", date=format_date(d)),
                                 "buttons": [["Check In Now", f"mf:ci:open:{e.id}:{d.isoformat()}"]],
                                 "unless_reported": [e.id, d.isoformat()]},
                        due=at, now=now, not_after=deadline)
                    continue
                if when is None:
                    continue   # the member turned the optional daily reminder off
                at = reminder_instant(d, mw.tz, when)
                if not at <= now < deadline:
                    continue
                content = approved.CLOCK_IS_TICKING.format(member=f"<@{e.user_id}>") + "\n" + \
                    messages.REMINDER_DATE_LINE.format(date=format_date(d))
                # One miss already in a row (normal mode): missing this date too brings the public stage-2 warning.
                if not e.strict and not state.held and len(state.run) == 1 and state.run[-1] < d:
                    content += messages.REMINDER_PUBLIC_NEXT
                n += await self.r.outbox.enqueue(
                    dedupe_key=f"remind:{self.guild_id}:{e.user_id}:{e.week}:{d}", kind="dm", guild_id=self.guild_id,
                    payload={"user_id": e.user_id, "content": content,
                             "buttons": [["Check In Now", f"mf:ci:open:{e.id}:{d.isoformat()}"]],
                             "unless_reported": [e.id, d.isoformat()]},
                    due=at, now=now, not_after=deadline)
        return n

    @staticmethod
    def _last_chance(e: Enrollment, state: strikes.StrikeState, d: date) -> bool:
        """Missing date ``d`` would remove the member from this week's challenge."""
        if state.held:
            return False
        if e.strict:
            return not state.run
        return len(state.run) == strikes.LOSS_THRESHOLD - 1 and state.run[-1] < d

    async def queue_strict_reminders(self, now: datetime) -> int:
        """Monday 09:00 local: one private reminder to members who chose Strict mode for this week.

        Sent once (deduped) any time from 09:00 until Monday's check-in deadline, so a member who turns
        Strict mode on later on Monday morning still gets it. Never after the challenge is lost.
        """
        n = 0
        for e in await self.live_enrollments(now):
            if not e.strict or e.status != EnrollmentStatus.ENROLLED:
                continue
            tz = get_zone(e.timezone)
            monday = e.week.monday
            at = local_instant(monday, STRICT_REMINDER_TIME, tz)
            until = checkin_deadline(monday, tz)
            if not at <= now < until:
                continue
            first = next((d for d in enr.required_days(e.week, e.active_days, e.first_allowed_date)), None)
            due_line = (messages.STRICT_WEEK_FIRST_CHECKIN.format(date=format_date(first),
                                                                  deadline=format_deadline(first, tz))
                        if first else "")
            n += await self.r.outbox.enqueue(
                dedupe_key=f"strictremind:{self.guild_id}:{e.user_id}:{e.week}", kind="dm", guild_id=self.guild_id,
                payload={"user_id": e.user_id,
                         "content": messages.STRICT_WEEK_REMINDER.format(member=f"<@{e.user_id}>", week=e.week)
                         + due_line},
                due=at, now=now, not_after=until)
        return n

    async def queue_registration_reminders(self, now: datetime) -> int:
        """Sunday 09:00 local: one private reminder if the member hasn't joined the upcoming week (and isn't paused)."""
        if now.astimezone(UTC).weekday() in (1, 2, 3, 4):
            return 0  # it is Sunday somewhere only between Saturday 10:00 and Monday 12:00 UTC
        n = 0
        for m in await self.r.members.list_bound(self.guild_id):
            prefs = await self.r.members.prefs_for(self.guild_id, m.user_id, WeekId(9999, 1))
            if prefs is None:
                continue
            tz = get_zone(prefs.timezone)
            today = local_date(now, tz)
            if today.weekday() != 6:
                continue
            week = WeekId.of(today + timedelta(days=1))
            week_prefs = await self.r.members.prefs_for(self.guild_id, m.user_id, week) or prefs
            tz = get_zone(week_prefs.timezone)
            at, closes = local_instant(today, REGISTRATION_REMINDER_TIME, tz), registration_closes(week, tz)
            if not at <= now < closes:
                continue
            if await self.r.enrollments.for_member_week(self.guild_id, m.user_id, week):
                continue
            if await self._paused_for_registration(m.user_id, today, week):
                continue
            content = messages.REGISTRATION_REMINDER.format(
                member=f"<@{m.user_id}>", week=week, closes=format_deadline(week.monday - timedelta(days=1), tz))
            n += await self.r.outbox.enqueue(
                dedupe_key=f"reg:{self.guild_id}:{m.user_id}:{week}", kind="dm", guild_id=self.guild_id,
                payload={"user_id": m.user_id, "content": content, "buttons": [["Set Up My Week", "mf:su:open"]],
                         "unless_enrolled": [m.user_id, str(week)]},
                due=at, now=now, not_after=closes)
        return n

    async def _paused_for_registration(self, user_id: int, today: date, week: WeekId) -> bool:
        rows = await self.r.db.fetchall(
            "SELECT id FROM pause WHERE guild_id = ? AND user_id = ? AND status IN ('scheduled', 'ended')",
            (self.guild_id, user_id))
        for row in rows:
            p = await self.r.pauses.get(row["id"])
            if p is None:
                continue
            if p.plan.return_date == today:
                return True  # the welcome-back message replaces the generic Sunday reminder (one DM, not two)
            if p.status.value == "scheduled" and (p.plan.covers(today) or p.plan.covers_week(week)):
                return True
        return False

    # ------------------------------------------------------------------ strikes

    async def evaluate_strikes(self, now: datetime) -> list[str]:
        """Apply due escalation stages. Returns log lines (also used for the DRY_RUN preview)."""
        out: list[str] = []
        live = await self.live_enrollments(now)
        # In DRY_RUN nobody is really marked lost; a recorded dry-run loss still ends escalation for that week.
        dry_lost = await self.r.strikes.dry_run_lost([e.id for e in live]) if self.dry_run else set()
        weeks = await self.member_weeks(live)
        for e in live:
            mw = weeks[e.id]
            state = strikes.evaluate(mw.required, mw.reports.keys(), lambda d, tz=mw.tz: checkin_deadline(d, tz), now,
                                     held_days=mw.held)
            lost = e.status == EnrollmentStatus.LOST or e.id in dry_lost
            for action in strikes.due_actions(state, lost, e.strict):
                if not await self.r.strikes.record(e.id, action.day, action.stage, self.dry_run, now):
                    continue
                line = f"stage {action.stage} · {mention(e.user_id)} · {e.week} · {format_date(action.day)}"
                if self.dry_run:
                    log.info("DRY_RUN strike (not sent): %s", line)
                    out.append("DRY_RUN " + line)
                    continue
                await self._act(e, mw, action, now)
                out.append(line)
        return out

    async def _act(self, e: Enrollment, mw: MemberWeek, action: strikes.StrikeAction, now: datetime) -> None:
        key = f"strike:{self.guild_id}:{e.user_id}:{e.week}:{action.day}:{action.stage}"
        mention = f"<@{e.user_id}>"
        recovery = recovery_buttons(e.id)   # Recovery Mode rides on the existing warnings, never a new message
        quiet = not_before_morning(now, mw.tz)   # a midnight miss is told at 8 AM their time, not at midnight
        if action.stage == 1:
            # In the member's goals channel, not a DM (owner request 2026-12-07): DM settings differ per person.
            content = messages.MISSED_NOTICE.format(member=mention, date=format_date(action.day))
            await self.r.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=self.guild_id, now=now, due=quiet,
                                        payload={
                "user_id": e.user_id, "content": content, "channel": True,
                "buttons": [["Report it now", f"mf:ci:open:{e.id}:{action.day.isoformat()}"], *recovery],
                "unless_reported": [e.id, action.day.isoformat()]})
        elif action.stage == 2:
            nxt = strikes.next_required_after(action.day, mw.required)
            if nxt is None:
                content = messages.STRIKE_2_WEEK_ENDING.format(member=mention)
            else:
                content = approved.STRIKE_2_PUBLIC.format(member=mention) + "\n" + messages.STRIKE_2_NEXT_DEADLINE.format(
                    date=format_date(nxt), deadline=format_deadline(nxt, mw.tz))
            await self.r.outbox.enqueue(dedupe_key=key, kind="post", guild_id=self.guild_id, now=now, due=quiet,
                                        payload={
                "channel_key": "daily_status", "content": content + "\n\n" + messages.RECOVERY_LINE,
                "mention_user_id": e.user_id, "buttons": recovery,
                "unless_reported": [e.id, action.day.isoformat()]})
        else:
            current = await self.r.enrollments.get(e.id)
            if current and current.status == EnrollmentStatus.ENROLLED:
                await self.r.enrollments.set_status(e.id, EnrollmentStatus.LOST, current.version, now)
            lost_text = messages.STRICT_CHALLENGE_LOST if e.strict else approved.CHALLENGE_LOST
            await self.r.outbox.enqueue(dedupe_key=key, kind="post", guild_id=self.guild_id, now=now, due=quiet,
                                        payload={
                "channel_key": "daily_status",
                "content": lost_text.format(member=mention) + "\n\n" + messages.COMEBACK_LINE,
                "mention_user_id": e.user_id, "buttons": recovery})

    # ------------------------------------------------------------------ finalization and leaderboard

    async def finalize_due(self, now: datetime) -> int:
        """Freeze each member's cutoff snapshot at Monday 00:00 local after their week."""
        n = 0
        due = [e for e in await self.live_enrollments(now) if now >= week_finalize_instant(e.week, get_zone(e.timezone))]
        done = await self.r.snapshots.having([e.id for e in due], "cutoff")
        for e in due:
            if e.id not in done:
                row = await self.leader_row(e)
                n += await self.r.snapshots.put(e.id, "cutoff", {
                    "progress": fraction_text(row.progress), "completed": row.completed, "total": row.total,
                    "constancy": fraction_text(row.constancy), "punctuality": fraction_text(row.punctuality),
                    "status": str(e.status)}, now, overwrite=False)
        return n

    async def leader_row(self, e: Enrollment) -> LeaderRow:
        goals = await self.r.enrollments.goals(e.id)
        entries = await self.r.checkins.entries(e.id)
        score = score_week(goals, entries, e.week)
        mw = await self.member_week(e)
        att = attendance(enr.required_days(e.week, e.active_days, e.first_allowed_date), mw.reports,
                         exempt_days=mw.exempt)
        return LeaderRow(e.user_id, score.progress or Fraction(0), score.completed, score.total, att.constancy,
                         att.punctuality, strict=e.strict)

    async def leaderboard_due_at(self, week: WeekId, delay_min: int) -> datetime | None:
        es = await self.r.enrollments.for_week(self.guild_id, week, STATUS_LIVE)
        if not es:
            return None
        # Monday 8 AM (latest member's time), not just after midnight: no pings at night (owner 2026-12-09).
        return max(week_finalize_instant(week, get_zone(e.timezone)) for e in es) + timedelta(hours=8,
                                                                                               minutes=delay_min)

    async def leaderboard_data(self, week: WeekId, preview: bool) -> tuple[list[LeaderRow], list[int], int, int]:
        """(eligible rows, lost user ids, withdrawn count, late changes since cutoff)."""
        all_e = await self.r.enrollments.for_week(self.guild_id, week)
        live = [e for e in all_e if e.status in STATUS_LIVE]
        dry_lost = await self.r.strikes.dry_run_lost([e.id for e in live]) if (preview or self.dry_run) else set()
        eligible, lost, late = [], [], 0
        for e in live:
            if e.status == EnrollmentStatus.LOST or e.id in dry_lost:
                lost.append(e.user_id)
                continue
            row = await self.leader_row(e)
            eligible.append(row)
            cut = await self.r.snapshots.get(e.id, "cutoff")
            if cut and parse_fraction(cut.get("progress")) != row.progress:
                late += 1
        withdrawn = sum(1 for e in all_e if e.status == EnrollmentStatus.WITHDRAWN)
        return eligible, lost, withdrawn, late

    async def strong_comebacks(self, week: WeekId) -> list[tuple[int, int]]:
        """(user id, on-time days after their last miss) for 🔥 Strong Comebacks; removed members can qualify."""
        from ..domain.comebacks import comeback_days
        live = [e for e in await self.r.enrollments.for_week(self.guild_id, week) if e.status in STATUS_LIVE]
        weeks = await self.member_weeks(live)
        out = [(e.user_id, comeback_days(weeks[e.id].required, weeks[e.id].reports)) for e in live]
        return sorted([x for x in out if x[1]], key=lambda x: (-x[1], x[0]))

    async def recap_data(self, week: WeekId, preview: bool = False):
        """For Momentum Weekly: (finished rows, not-completed count, check-ins reported, strong comebacks)."""
        eligible, lost, _, _ = await self.leaderboard_data(week, preview)
        live = [e for e in await self.r.enrollments.for_week(self.guild_id, week) if e.status in STATUS_LIVE]
        checkins = sum(len(mw.reports) for mw in (await self.member_weeks(live)).values())
        return eligible, len(lost), checkins, await self.strong_comebacks(week)

    async def finish_streaks(self, week: WeekId, user_ids: list[int], preview: bool = False) -> dict[int, int]:
        """Weeks in a row (ending with ``week``) each member finished the challenge: enrolled, not "just for me",
        not lost or withdrawn. For the ⚡ On streak box on Monday's image."""
        out: dict[int, int] = {}
        for uid in user_ids:
            n, w = 0, week
            while n < 104:
                e = await self.r.enrollments.for_member_week(self.guild_id, uid, w)
                if e is None or e.personal or e.status != EnrollmentStatus.ENROLLED:
                    break
                if (preview or self.dry_run) and await self.r.strikes.dry_run_lost([e.id]):
                    break
                n, w = n + 1, w.prev()
            out[uid] = n
        return out

    async def queue_leaderboard(self, now: datetime, delay_min: int) -> bool:
        week = WeekId.of(now.date()).prev()
        for w in (week, week.prev()):
            due = await self.leaderboard_due_at(w, delay_min)
            if due is None or now < due or self.dry_run:
                continue
            if await self.r.outbox.enqueue(dedupe_key=f"leaderboard:{self.guild_id}:{w}", kind="leaderboard_post",
                                           guild_id=self.guild_id, payload={"week": str(w)}, due=due, now=now):
                return True
        return False

    # ------------------------------------------------------------------ status board

    async def board_rows(self, d: date, now: datetime, preview: bool = False) -> list[BoardRow]:
        rows: list[BoardRow] = []
        # Late joiners ("just for me" weeks) are on the board like everyone: it's a status of who checked in
        # (owner 2026-12-09).
        es = [e for e in await self.r.enrollments.for_week(self.guild_id, WeekId.of(d), include_personal=True)
              if e.status in STATUS_LIVE]
        dry_lost = await self.r.strikes.dry_run_lost([e.id for e in es]) if (preview or self.dry_run) else set()
        weeks = await self.member_weeks(es)
        for e in es:
            mw = weeks[e.id]
            tz = mw.tz
            if e.personal:
                status = (BoardStatus.CHECKED_IN if d in mw.reports else BoardStatus.REST if d not in mw.required
                          else BoardStatus.PENDING)
                rows.append(BoardRow(e.user_id, status, personal=True))
            elif e.status == EnrollmentStatus.LOST or e.id in dry_lost:   # 🌟 if they checked in anyway
                rows.append(BoardRow(e.user_id, BoardStatus.COMEBACK if d in mw.reports else BoardStatus.LOST))
            elif d in mw.reports:
                rows.append(BoardRow(e.user_id, BoardStatus.CHECKED_IN, mw.reports[d], strict=e.strict))
            elif d not in mw.required:
                rows.append(BoardRow(e.user_id, BoardStatus.REST, strict=e.strict))
            elif local_date(now, tz) < d:
                rows.append(BoardRow(e.user_id, BoardStatus.UPCOMING, strict=e.strict))
            elif now < checkin_deadline(d, tz):
                rows.append(BoardRow(e.user_id, BoardStatus.PENDING, strict=e.strict))
            else:
                rows.append(BoardRow(e.user_id, BoardStatus.OVERDUE, strict=e.strict))
        channels = {m.user_id: m.personal_channel_id for m in await self.r.members.list_bound(self.guild_id)}
        return [dataclasses.replace(r, channel_id=channels.get(r.user_id)) for r in rows]   # #links (owner 2026-12-09)

    async def queue_board(self, now: datetime, board_tz: str) -> bool:
        """At each board-timezone midnight, open the board for 'today' (check-ins are due the same day)."""
        if self.dry_run:
            return False
        d = local_date(now, get_zone(board_tz))
        return await self.r.outbox.enqueue(dedupe_key=f"board:{self.guild_id}:{d}", kind="board_create",
                                           guild_id=self.guild_id, payload={"date": d.isoformat()}, due=now, now=now,
                                           not_after=now + timedelta(days=1))

    # ------------------------------------------------------------------ pauses

    async def end_pauses(self, now: datetime) -> int:
        rows = await self.r.db.fetchall(
            "SELECT id, user_id FROM pause WHERE guild_id = ? AND status = 'scheduled'", (self.guild_id,))
        n = 0
        for row in rows:
            p = await self.r.pauses.get(row["id"])
            prefs = await self.r.members.prefs_for(self.guild_id, row["user_id"], WeekId(9999, 1))
            if p is None or prefs is None:
                continue
            if local_date(now, get_zone(prefs.timezone)) >= p.plan.return_date:
                await self.r.pauses.set_status(p.id, pause_rules.PauseStatus.ENDED, now)
                n += 1
        return n


    # ------------------------------------------------------------------ outages

    async def outage_dates(self, outage_id: int) -> dict[int, list[date]]:
        """Unreported required dates (per enrollment id) whose deadline fell inside the outage."""
        o = await self.r.outages.get(outage_id)
        if o is None:
            return {}
        weeks: set[WeekId] = set()
        day = o.started_at.date() - timedelta(days=1)
        while day <= o.ended_at.date() + timedelta(days=1):
            weeks.add(WeekId.of(day))
            day += timedelta(days=1)
        out: dict[int, list[date]] = {}
        for w in sorted(weeks):
            for e in await self.r.enrollments.for_week(self.guild_id, w, STATUS_LIVE):
                mw = await self.member_week(e)
                ds = [d for d in mw.required if d not in mw.reports and o.covers(checkin_deadline(d, mw.tz))]
                if ds:
                    out[e.id] = ds
        return out

    async def reconcile(self, outage_id: int, decision: str, actor_id: int, now: datetime) -> int:
        """'normal': the held deadlines escalate as usual on the next tick. 'grace': those dates become exempt."""
        if decision not in ("normal", "grace"):
            raise ValueError("Decision must be 'normal' or 'grace'.")
        o = await self.r.outages.get(outage_id)
        if o is None or o.reviewed:
            raise ValueError("That outage was already reviewed.")
        affected = await self.outage_dates(outage_id)
        n = 0
        if decision == "grace":
            for eid, ds in affected.items():
                n += await self.r.exempt.add(eid, ds, "outage", now)
        await self.r.outages.review(outage_id, decision, actor_id, now)
        await self.r.audit.record(guild_id=self.guild_id, actor_id=actor_id, action=f"outage.{decision}",
                                  target=str(outage_id), after={"dates": sum(len(v) for v in affected.values())},
                                  now=now)
        return n
