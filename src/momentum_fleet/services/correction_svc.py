"""Audited admin corrections to a member's check-in (addendum §12 `/admin correct-report`).

The master spec allows admins to correct a disputed claim, add a date the member couldn't report, and, only
for a genuine technical error, fix timing or a challenge lost because of it. It is never a way to waive a
normal deadline, so every action needs a reason, shows a before/after preview, is audited and is
explained privately to the member.

Actions:
* ``set``     — set one goal's result for the date (Done/Missed/Skip, amount). Creates the day's report if
                missing; an admin-created report counts as late unless also corrected with ``on_time``.
* ``remove``  — remove one goal's result for the date (the day's presence stays).
* ``on_time`` — mark a late report on time (technical error only).
* ``excuse``  — the date no longer counts as a required check-in (technical error only). If the member lost
                the challenge and the excused date breaks the run, the week is reinstated.
"""

from __future__ import annotations

import secrets
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal

from ..db.repos import Repos
from ..domain import enrollment as enr
from ..domain import strikes
from ..domain.calendar import WeekId, checkin_deadline, format_date, get_zone, local_date
from ..domain.checkin import Entry, EntryStatus, normalize_amount, validate_entry
from ..domain.enrollment import EnrollmentStatus
from ..domain.goals import GoalDef, format_amount, parse_amount

ACTIONS = {
    "set": "Set a goal result",
    "remove": "Remove a goal result",
    "on_time": "Mark report on time (technical error)",
    "excuse": "Excuse this date (technical error)",
}
DRAFT_KIND = "admin_correction"
REASON_MIN = 5


class CorrectionError(ValueError):
    pass


@dataclass
class CorrectionPlan:
    token: str
    action: str
    enrollment_id: int
    user_id: int
    day: str
    reason: str
    goal_key: str = ""
    status: str = ""
    amount: str = "0"
    before: str = ""
    after: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def date(self) -> date:
        return date.fromisoformat(self.day)

    def summary(self) -> str:
        return f"{self.before} → {self.after}" if self.before else self.after


def describe(goal: GoalDef, entry: Entry | None) -> str:
    if entry is None:
        return f"{goal.title}: not reported"
    if entry.status == EntryStatus.DONE and goal.is_quantity:
        return f"{goal.title}: Done +{format_amount(entry.amount)}{(' ' + goal.unit) if goal.unit else ''}"
    return f"{goal.title}: {entry.status.value.capitalize()}"


class CorrectionService:
    def __init__(self, repos: Repos, guild_id: int) -> None:
        self.r = repos
        self.guild_id = guild_id

    async def goals_for(self, user_id: int, day: date) -> list[GoalDef]:
        e = await self.r.enrollments.for_member_week(self.guild_id, user_id, WeekId.of(day))
        return await self.r.enrollments.goals(e.id) if e else []

    # ------------------------------------------------------------------ preview

    async def plan(self, actor_id: int, user_id: int, day: date, action: str, reason: str, now: datetime, *,
                   goal_key: str = "", status: str = "", amount: str = "") -> CorrectionPlan:
        reason = reason.strip()
        if action not in ACTIONS:
            raise CorrectionError("Unknown action.")
        if len(reason) < REASON_MIN:
            raise CorrectionError("Please give a short reason (it is shown to the member and kept in the audit log).")
        e = await self.r.enrollments.for_member_week(self.guild_id, user_id, WeekId.of(day))
        if e is None:
            raise CorrectionError(f"That member isn't enrolled for {WeekId.of(day)}.")
        tz = get_zone(e.timezone)
        if day > local_date(now, tz):
            raise CorrectionError("That date hasn't happened yet in the member's time zone.")
        p = CorrectionPlan(secrets.token_hex(6), action, e.id, user_id, day.isoformat(), reason)
        report = await self.r.checkins.report_for(e.id, day)
        when = format_date(day)

        if action in ("set", "remove"):
            goals = {g.lineage_key: g for g in await self.r.enrollments.goals(e.id)}
            goal = goals.get(goal_key)
            if goal is None:
                raise CorrectionError("Choose one of the member's goals for that week.")
            entries = await self.r.checkins.entries(e.id)
            current = next((x for x in entries if x.goal_key == goal_key and x.day == day), None)
            p.goal_key = goal_key
            p.before = describe(goal, current)
            if action == "remove":
                if current is None:
                    raise CorrectionError(f"{goal.title} has no result on {when}.")
                p.after = f"{goal.title}: not reported"
            else:
                try:
                    st = EntryStatus(status)
                except ValueError:
                    raise CorrectionError("Choose Done, Missed or Skip.") from None
                amt = parse_amount(amount) if amount.strip() else None
                if st == EntryStatus.DONE and not goal.is_quantity:
                    amt = None
                others = [x for x in entries if not (x.goal_key == goal_key and x.day == day)]
                errors = validate_entry(goal, day, st, amt, week=e.week, today_local=local_date(now, tz),
                                        first_allowed=e.week.monday, existing=others)
                if errors:
                    raise CorrectionError("\n".join(errors))
                new = Entry(goal_key, day, st, normalize_amount(goal, st, amt))
                p.status, p.amount = st.value, str(new.amount)
                p.after = describe(goal, new)
                if report is None:
                    p.notes.append(f"No check-in exists for {when}: this creates one (counted as **late**).")
                if day < e.first_allowed_date:
                    p.notes.append("This date is before the member joined; it is added as an admin correction.")
        elif action == "on_time":
            if report is None:
                raise CorrectionError(f"There is no check-in for {when} to correct.")
            if report.on_time:
                raise CorrectionError(f"The {when} check-in is already on time.")
            p.before, p.after = f"{when}: late", f"{when}: on time"
            p.notes.append("Only for a genuine technical error, never to waive a normal deadline.")
        else:  # excuse
            required = enr.required_days(e.week, e.active_days, e.first_allowed_date)
            if day not in required:
                raise CorrectionError(f"{when} isn't a required check-in day for this member.")
            if day in await self.r.exempt.dates(e.id):
                raise CorrectionError(f"{when} is already excused.")
            p.before, p.after = f"{when}: required", f"{when}: excused"
            p.notes.append("Only for a genuine technical error, never to waive a normal deadline.")
            if e.status == EnrollmentStatus.LOST:
                p.notes.append("If this breaks the missed-day run, the member's challenge week is **reinstated**. "
                               "The earlier CHALLENGE LOST post is not deleted automatically.")
        await self.r.drafts.save(self.guild_id, actor_id, DRAFT_KIND, p.token, asdict(p), now)
        return p

    async def load(self, actor_id: int, token: str) -> CorrectionPlan:
        data = await self.r.drafts.load(self.guild_id, actor_id, DRAFT_KIND, token)
        if data is None:
            raise CorrectionError("This correction was already applied or cancelled. Run the command again.")
        return CorrectionPlan(**data)

    async def cancel(self, actor_id: int, token: str) -> None:
        await self.r.drafts.delete(self.guild_id, actor_id, DRAFT_KIND, token)

    # ------------------------------------------------------------------ apply

    async def apply(self, actor_id: int, token: str, now: datetime) -> tuple[CorrectionPlan, bool, int]:
        """Returns (plan, report_exists_now, audit_id). Re-validates against current data before writing."""
        p = await self.load(actor_id, token)
        fresh = await self.plan(actor_id, p.user_id, p.date, p.action, p.reason, now, goal_key=p.goal_key,
                                status=p.status, amount=p.amount if p.status == "done" else "")
        await self.r.drafts.delete(self.guild_id, actor_id, DRAFT_KIND, fresh.token)
        await self.r.drafts.delete(self.guild_id, actor_id, DRAFT_KIND, token)
        if (fresh.before, fresh.after) != (p.before, p.after):
            raise CorrectionError("The member's data changed since the preview. Run the command again.")
        e = await self.r.enrollments.get(p.enrollment_id)
        assert e is not None
        day = p.date
        if p.action == "set":
            goal = next(g for g in await self.r.enrollments.goals(e.id) if g.lineage_key == p.goal_key)
            required = day in enr.required_days(e.week, e.active_days, e.first_allowed_date)
            await self.r.checkins.publish(enrollment_id=e.id, local_date=day, required=required, submitted_at=now,
                                          on_time=False, goal_ids={goal.lineage_key: goal.goal_id},
                                          entries=[Entry(p.goal_key, day, EntryStatus(p.status), Decimal(p.amount))])
        elif p.action == "remove":
            goal = next(g for g in await self.r.enrollments.goals(e.id) if g.lineage_key == p.goal_key)
            await self.r.checkins.delete_entry(goal.goal_id, day, now)
        elif p.action == "on_time":
            report = await self.r.checkins.report_for(e.id, day)
            assert report is not None
            await self.r.checkins.mark_on_time(report.id, now)
        else:
            await self.r.exempt.add(e.id, [day], "admin", now)
            if e.status == EnrollmentStatus.LOST and not await self._still_lost(e.id, now):
                await self.r.enrollments.reinstate(e.id, now)
                await self.r.strikes.clear_stage(e.id, 3)
                p.notes.append("Challenge week reinstated.")
        audit_id = await self.r.audit.record(
            guild_id=self.guild_id, actor_id=actor_id, action=f"correct-report.{p.action}",
            target=f"{p.user_id}:{e.week}:{p.day}", reason=p.reason, before=p.before, after=p.after, now=now)
        return p, await self.r.checkins.report_for(e.id, day) is not None, audit_id

    async def _still_lost(self, enrollment_id: int, now: datetime) -> bool:
        """Re-run the evaluation as it stood when the challenge was lost, with the new exemption applied.

        Only check-ins published before that moment count, so a later report never reinstates anyone.
        """
        e = await self.r.enrollments.get(enrollment_id)
        assert e is not None
        losses = [ev.local_date for ev in await self.r.strikes.for_enrollment(e.id) if ev.stage == 3]
        if not losses:
            return True  # no recorded evaluation to revisit: leave the status alone
        tz = get_zone(e.timezone)
        at = checkin_deadline(max(losses), tz, strict=e.strict)
        exempt = await self.r.exempt.dates(e.id)
        required = [d for d in enr.required_days(e.week, e.active_days, e.first_allowed_date) if d not in exempt]
        reported = {r.local_date for r in await self.r.checkins.reports(e.id) if r.first_valid_submitted_at < at}
        state = strikes.evaluate(required, reported, lambda d: checkin_deadline(d, tz, strict=e.strict), at)
        return len(state.run) >= strikes.loss_threshold(e.strict)
