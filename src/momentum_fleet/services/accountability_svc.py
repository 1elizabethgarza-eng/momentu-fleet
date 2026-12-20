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
    WeekId,
    checkin_deadline,
    format_date,
    format_local,
    get_zone,
    local_date,
    local_instant,
    not_before_morning,
    registration_closes,
    reminder_due,
    week_finalize_instant,
)
from ..domain.enrollment import EnrollmentStatus
from ..domain.scoring import attendance, score_week
from ..render.layout import mention
from ..render.leaderboard import LeaderRow
from ..render.status_board import BoardRow, BoardStatus, ChallengeView
from ..texts import buddies as buddy_texts
from ..texts import messages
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

    @property
    def strict(self) -> bool:
        return self.enrollment.strict

    def deadline(self, d: date) -> datetime:
        return checkin_deadline(d, self.tz, strict=self.enrollment.strict)

    def misses(self, now: datetime) -> int:
        """Required days past their deadline and still unreported (owner 2026-12-12: one 👀 each; every late
        check-in takes one off). Days held by an outage don't count."""
        return sum(1 for d in self.required if d not in self.reports and d not in self.held and now >= self.deadline(d))


def reminder_key(guild_id: int, user_id: int, week, day) -> str:
    """The one check-in reminder for a day (owner 2026-12-12; "remind:" was the old 8 PM one)."""
    return f"noonremind:{guild_id}:{user_id}:{week}:{day}"


def registration_key(guild_id: int, user_id: int, week: WeekId) -> str:
    """The Sunday "Week is open" reminder's outbox key (so joining or pausing can delete it)."""
    return f"reg:{guild_id}:{user_id}:{week}"


def comeback_buttons(enrollment_id: int) -> list[list[str]]:
    """🔥 Check Back In / Dismiss on the out-of-the-challenge message (owner 2026-12-10; Mindset Reset removed 12-12).
    Both delete the message; only the member can use them."""
    return [[messages.CHECK_BACK_IN, f"mf:rc:back:{enrollment_id}"],
            [messages.DISMISS, f"mf:rc:skip:{enrollment_id}"]]


def recovery_buttons(enrollment_id: int) -> list[list[str]]:
    """🔥 Full Comeback / 🎯 One Thing. They work only for the member themself."""
    return [[messages.RECOVERY_FULL, f"mf:rc:full:{enrollment_id}"],
            [messages.RECOVERY_ONE, f"mf:rc:one:{enrollment_id}"]]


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
                held |= {d for d in required if d not in reports and o.covers(checkin_deadline(d, tz, strict=e.strict))}
            out[e.id] = MemberWeek(e, required, reports, exempt, held)
        return out

    # ------------------------------------------------------------------ reminders

    async def queue_daily_reminders(self, now: datetime) -> int:
        """One quiet reminder per unreported required date D, 2 hours before its deadline (owner 2026-12-12):
        normal mode at 10 AM on D+1 (deadline noon), Strict at 10 PM on D (deadline midnight). Silent, in the
        member's own goals channel, with Check In and Skip; it deletes itself once D is reported."""
        n = 0
        live = [e for e in await self.live_enrollments(now) if e.status == EnrollmentStatus.ENROLLED]
        weeks = await self.member_weeks(live)  # no automated reminders after a challenge is lost
        for e in live:
            mw = weeks[e.id]
            state = strikes.evaluate(mw.required, mw.reports.keys(), mw.deadline, now, held_days=mw.held)
            for d in mw.required:
                if d in mw.reports or d in mw.held:
                    continue
                deadline = mw.deadline(d)
                at = reminder_due(d, mw.tz, strict=e.strict)
                if not at <= now < deadline:
                    continue
                n += await self.r.outbox.enqueue(
                    dedupe_key=reminder_key(self.guild_id, e.user_id, e.week, d), kind="dm", guild_id=self.guild_id,
                    payload={"user_id": e.user_id, "content": self._reminder_text(e, state, d),
                             "buttons": [[messages.CHECK_IN, f"mf:ci:open:{e.id}:{d.isoformat()}"]],
                             "unless_reported": [e.id, d.isoformat()]},
                    due=at, now=now, not_after=deadline)
        return n

    @staticmethod
    def _reminder_text(e: Enrollment, state: strikes.StrikeState, d: date) -> str:
        day = format_date(d)
        if e.strict:
            return messages.STRICT_LAST_CHANCE.format(date=day)
        streak = len(state.run) + 1 if state.run and state.run[-1] < d and not state.held else 1
        if streak == 1:
            return messages.NOON_REMINDER.format(date=day)
        text = messages.BUDDIES_COUNTING
        if streak >= strikes.LOSS_THRESHOLD:
            text += messages.LAST_CHANCE_LINE.format(date=day)
        return text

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
                week=f"Week {week.iso_week}",
                closes=format_local(registration_closes(week, tz) - timedelta(minutes=1), tz))
            # Quiet, in their own channel; deletes itself once they join or plan a pause (owner 2026-12-12).
            n += await self.r.outbox.enqueue(
                dedupe_key=registration_key(self.guild_id, m.user_id, week), kind="dm", guild_id=self.guild_id,
                payload={"user_id": m.user_id, "content": content,
                         "buttons": [[messages.SET_UP_MY_WEEK, "mf:su:open"], [messages.PLAN_A_PAUSE, "mf:pz:open"]],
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
            state = strikes.evaluate(mw.required, mw.reports.keys(), mw.deadline, now,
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
        quiet = not_before_morning(now, mw.tz)   # a midnight miss is told at 8 AM their time, not at midnight
        if action.stage < strikes.LOSS_THRESHOLD:
            return   # owner 2026-12-10: no "No check-in yesterday" and no public "at risk" post (10 AM messages instead)
        current = await self.r.enrollments.get(e.id)
        if current and current.status == EnrollmentStatus.ENROLLED:
            await self.r.enrollments.set_status(e.id, EnrollmentStatus.LOST, current.version, now)
        if e.strict:   # Strict keeps its public post (owner 2026-12-12)
            await self.r.outbox.enqueue(dedupe_key=key, kind="post", guild_id=self.guild_id, now=now, due=quiet,
                                        payload={"channel_key": "daily_status",
                                                 "content": messages.STRICT_CHALLENGE_LOST.format(member=mention),
                                                 "mention_user_id": e.user_id})
        # A quiet way back in, in their own goals channel (normal mode: nothing public, the 🛟 says it). Strict misses
        # happen at midnight: told at 8 AM their time.
        text = (messages.OUT_COMEBACK_STRICT.format(date=format_date(action.day)) if e.strict
                else messages.OUT_COMEBACK)
        await self.r.outbox.enqueue(dedupe_key=f"{key}:comeback", kind="dm", guild_id=self.guild_id, now=now,
                                    due=quiet, payload={"user_id": e.user_id, "content": text,
                                                        "buttons": comeback_buttons(e.id)})
        await self._ask_boat_for_hello(e, now)

    async def _ask_boat_for_hello(self, e: Enrollment, now: datetime) -> None:
        """🛟 Their boat-mates (only them) are asked to say hi, quietly, once per week (owner 2026-12-19)."""
        s = await self.r.guilds.get(self.guild_id)
        if not (s and s.buddies_enabled):
            return
        m = await self.r.members.get(self.guild_id, e.user_id)
        if not (m and m.personal_channel_id):
            return
        text = buddy_texts.HELLO.format(name=mention(e.user_id), channel=f"<#{m.personal_channel_id}>")
        for b in await self.r.buddies.buddies_of(self.guild_id, e.week, e.user_id):
            mate = await self.r.enrollments.for_member_week(self.guild_id, b, e.week)
            if mate is None or mate.status not in STATUS_LIVE:
                continue        # paused or withdrawn: leave them in peace
            tz = get_zone(mate.timezone)
            await self.r.outbox.enqueue(dedupe_key=f"buddy:hello:{self.guild_id}:{e.week}:{e.user_id}:{b}", kind="buddy",
                                        guild_id=self.guild_id, now=now, due=not_before_morning(now, tz),
                                        not_after=week_finalize_instant(e.week, tz),
                                        payload={"user_id": b, "content": text, "buttons": [],
                                                 "require_buddy": [str(e.week), b]})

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
        # Monday after noon (latest member's time), once Sunday's normal-mode check-ins are in (owner 2026-12-10).
        return max(week_finalize_instant(week, get_zone(e.timezone)) for e in es) + timedelta(minutes=delay_min)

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

    async def out_rows(self, week: WeekId, preview: bool = False) -> list[LeaderRow]:
        """Members who were out of the challenge that week, with their progress: Monday's image lists them too,
        below the ⛵ crew and without a medal (owner 2026-12-12). Not "just for me" weeks."""
        _, lost, _, _ = await self.leaderboard_data(week, preview)
        rows = []
        for e in await self.r.enrollments.for_week(self.guild_id, week):
            if e.user_id in lost and not e.personal:
                rows.append(await self.leader_row(e))
        return rows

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
            elif e.status == EnrollmentStatus.LOST or e.id in dry_lost:   # ⭐ once every missed day is made up
                misses = mw.misses(now)
                rows.append(BoardRow(e.user_id, BoardStatus.LOST if misses else BoardStatus.COMEBACK, misses=misses))
            else:
                misses = mw.misses(now)
                status = (BoardStatus.CHECKED_IN if d in mw.reports else BoardStatus.REST if d not in mw.required
                          else BoardStatus.UPCOMING if local_date(now, tz) < d
                          else BoardStatus.PENDING if now < mw.deadline(d) else BoardStatus.OVERDUE)
                rows.append(BoardRow(e.user_id, status, mw.reports.get(d, True), strict=e.strict, misses=misses))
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

    # ------------------------------------------------------------------ weekly challenge posts (owner 2026-12-12)

    async def challenge_due(self, week: WeekId, final: bool) -> datetime | None:
        """Saturday: every member's Friday deadline has passed; Monday (final): every member's Sunday deadline."""
        es = [e for e in await self.r.enrollments.for_week(self.guild_id, week, STATUS_LIVE) if not e.personal]
        if not es:
            return None
        day = week.sunday if final else week.monday + timedelta(days=4)
        return max(checkin_deadline(day, get_zone(e.timezone), strict=False) for e in es)

    async def queue_challenge_posts(self, now: datetime) -> int:
        if self.dry_run:
            return 0
        n = 0
        this = WeekId.of(now.date())
        for week, final in ((this, False), (this.prev(), True), (this.prev(), False)):
            due = await self.challenge_due(week, final)
            if due is None or not due <= now < due + timedelta(days=1):
                continue
            n += await self.r.outbox.enqueue(
                dedupe_key=f"challenge:{self.guild_id}:{week}:{'final' if final else 'sat'}", kind="challenge_post",
                guild_id=self.guild_id, payload={"week": str(week), "final": final}, due=due, now=now,
                not_after=due + timedelta(days=1))
        return n

    async def challenge_view(self, week: WeekId, final: bool, now: datetime) -> ChallengeView:
        from ..render.status_board import marks
        channels = {m.user_id: m.personal_channel_id for m in await self.r.members.list_bound(self.guild_id)}

        def name(u: int) -> str:
            return f"<#{channels[u]}>" if channels.get(u) else mention(u)
        es = [e for e in await self.r.enrollments.for_week(self.guild_id, week, STATUS_LIVE) if not e.personal]
        weeks = await self.member_weeks(es)
        friday = week.monday + timedelta(days=4)
        made, going, out = [], [], []
        for e in sorted(es, key=lambda x: x.user_id):
            mw = weeks[e.id]
            if e.status == EnrollmentStatus.LOST:
                misses = mw.misses(now)
                out.append((marks(BoardStatus.LOST if misses else BoardStatus.COMEBACK, misses), name(e.user_id)))
            elif final or not mw.required or max(mw.required) <= friday:
                made.append(name(e.user_id))
            else:
                going.append(name(e.user_id))
        out.sort(key=lambda r: r[0] == "⭐")
        inside = {e.user_id for e in es}
        paused = []
        for u in sorted(channels):
            if u in inside:
                continue
            for p in await self.r.pauses.scheduled_for(self.guild_id, u):
                if any(p.plan.covers(week.monday + timedelta(days=i)) for i in range(7)):
                    paused.append(u)
                    break
        not_in = len([u for u in channels if u not in inside and u not in paused])
        return ChallengeView(week.iso_week, final, made, going, out, [name(u) for u in paused], not_in)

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
                ds = [d for d in mw.required if d not in mw.reports and o.covers(mw.deadline(d))]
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
