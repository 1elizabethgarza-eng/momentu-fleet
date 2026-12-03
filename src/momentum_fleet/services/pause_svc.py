"""Pause / Vacation (master spec §8.4 + owner's return reminder).

* Future weeks not yet joined: the pause simply skips registration reminders (and there are no strikes).
* Weeks already joined: the pause becomes an exception REQUEST an admin approves (prospective only).
* Return date: one private welcome-back DM at 09:00 local with a Weekly Setup button. Never auto-enrolls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ..db.repos import Repos
from ..db.repos.enrollments import Enrollment
from ..db.repos.ops import Pause
from ..domain import pause as rules
from ..domain.calendar import WeekId, format_date, get_zone, local_date
from ..domain.enrollment import EnrollmentStatus


class PauseError(ValueError):
    pass


@dataclass
class PausePreview:
    plan: rules.PausePlan
    affected: list[Enrollment] = field(default_factory=list)   # joined weeks with future dates inside the pause
    lines: list[str] = field(default_factory=list)


class PauseService:
    def __init__(self, repos: Repos, guild_id: int) -> None:
        self.r = repos
        self.guild_id = guild_id

    async def _tz(self, user_id: int):
        prefs = await self.r.members.prefs_for(self.guild_id, user_id, WeekId(9999, 1))
        if prefs is None:
            raise PauseError("First run **/setup** to choose your time zone.")
        return get_zone(prefs.timezone)

    async def preview(self, user_id: int, start: date, return_date: date | None, now: datetime,
                      editing: int | None = None) -> PausePreview:
        tz = await self._tz(user_id)
        today = local_date(now, tz)
        errors = rules.validate_plan(start, return_date, today)
        if editing is None and await self.r.pauses.scheduled_for(self.guild_id, user_id):
            errors.append("You already have a pause planned. Use **Change dates** or **I'm back** instead.")
        if errors:
            raise PauseError("\n".join(errors))
        assert return_date is not None
        plan = rules.PausePlan(start, return_date)
        pv = PausePreview(plan)
        pv.lines.append(f"Pause: **{format_date(start)}** → back on **{format_date(return_date)}** (your local time).")
        for e in await self.r.enrollments.for_member(self.guild_id, user_id, limit=4):
            if e.status != EnrollmentStatus.ENROLLED:
                continue
            if any(plan.covers(d) and d >= today for d in e.week.days()):
                pv.affected.append(e)
        if pv.affected:
            weeks = ", ".join(str(e.week) for e in pv.affected)
            pv.lines.append(f"You already joined {weeks}. Those days need **admin approval**. If approved, the "
                            "remaining paused days won't count against you. Past days and lateness don't change.")
        pv.lines.append("Weeks you haven't joined are skipped: no registration reminders and no warnings.")
        pv.lines.append(f"On **{format_date(return_date)}** at 9:00 AM you'll get one private welcome-back message. "
                        "Joining the next week is still your choice.")
        return pv

    async def confirm(self, user_id: int, pv: PausePreview, now: datetime) -> tuple[Pause, list[int]]:
        pause = await self.r.pauses.create(self.guild_id, user_id, pv.plan, now)
        requests = [await self.r.exceptions.create(pause.id, e.id, now) for e in pv.affected]
        await self._queue_return(pause, user_id, now)
        await self.r.audit.record(guild_id=self.guild_id, actor_id=user_id, action="pause.create", target=str(pause.id),
                                  after={"start": str(pv.plan.start), "return": str(pv.plan.return_date)}, now=now)
        return pause, requests

    async def change(self, user_id: int, pause_id: int, pv: PausePreview, now: datetime) -> list[int]:
        p = await self._own(user_id, pause_id)
        await self.r.outbox.cancel_prefix(f"pause_return:{p.id}:", now)
        await self.r.pauses.update_plan(p.id, pv.plan, now)
        updated = await self.r.pauses.get(p.id)
        assert updated is not None
        await self._queue_return(updated, user_id, now)
        requests = [await self.r.exceptions.create(p.id, e.id, now) for e in pv.affected]
        await self.r.audit.record(guild_id=self.guild_id, actor_id=user_id, action="pause.change", target=str(p.id),
                                  after={"start": str(pv.plan.start), "return": str(pv.plan.return_date)}, now=now)
        return requests

    async def resume(self, user_id: int, now: datetime) -> int:
        """Early return: cancel planned/active pauses, their reminders and future exemptions."""
        tz = await self._tz(user_id)
        today = local_date(now, tz)
        n = 0
        for p in await self.r.pauses.scheduled_for(self.guild_id, user_id):
            await self.r.pauses.set_status(p.id, rules.PauseStatus.CANCELLED, now)
            await self.r.outbox.cancel_prefix(f"pause_return:{p.id}:", now)
            for x in await self.r.exceptions.for_pause(p.id):
                if x.status == "pending":
                    await self.r.exceptions.decide(x.id, "denied", None, user_id, now)
                elif x.status == "approved":
                    await self.r.exempt.remove_from(x.enrollment_id, today, "pause")
            n += 1
        if n:
            await self.r.audit.record(guild_id=self.guild_id, actor_id=user_id, action="pause.resume", now=now)
        return n

    async def _own(self, user_id: int, pause_id: int) -> Pause:
        p = await self.r.pauses.get(pause_id)
        if p is None or p.user_id != user_id or p.status != rules.PauseStatus.SCHEDULED:
            raise PauseError("That pause can't be changed any more.")
        return p

    async def _queue_return(self, p: Pause, user_id: int, now: datetime) -> None:
        tz = await self._tz(user_id)
        await self.r.outbox.enqueue(
            dedupe_key=rules.return_reminder_dedupe_key(p.id, p.plan), kind="pause_return", guild_id=self.guild_id,
            payload={"pause_id": p.id, "user_id": user_id}, due=rules.return_reminder_at(p.plan, tz), now=now,
            not_after=rules.return_reminder_expires(p.plan, tz))

    # ------------------------------------------------------------------ admin review

    async def decide(self, request_id: int, actor_id: int, decision: str, now: datetime, reason: str = "") -> str:
        """decision: 'approve' (exempt remaining paused days), 'withdraw' (whole week, not ranked), 'deny'."""
        x = await self.r.exceptions.get(request_id)
        if x is None or x.status != "pending":
            raise PauseError("That request was already handled.")
        p = await self.r.pauses.get(x.pause_id)
        e = await self.r.enrollments.get(x.enrollment_id)
        assert p is not None and e is not None
        tz = get_zone(e.timezone)
        approved_from = max(local_date(now, tz), p.plan.start)
        if decision == "deny":
            await self.r.exceptions.decide(x.id, "denied", None, actor_id, now)
            summary = f"Pause request for {e.week} was not approved. Your normal check-in days still apply."
        else:
            await self.r.exceptions.decide(x.id, "approved", approved_from, actor_id, now)
            dates = rules.exempt_dates(p.plan, e.week, approved_from)
            await self.r.exempt.add(e.id, dates, "pause", now)
            if decision == "withdraw" and e.status == EnrollmentStatus.ENROLLED:
                await self.r.enrollments.set_status(e.id, EnrollmentStatus.WITHDRAWN, e.version, now)
                summary = f"Approved: you're withdrawn from {e.week} (not ranked, not counted as challenge lost)."
            else:
                days = ", ".join(format_date(d) for d in dates) or "no remaining days"
                summary = f"Approved: these {e.week} days won't count against you: {days}."
        await self.r.audit.record(guild_id=self.guild_id, actor_id=actor_id, action=f"pause-review.{decision}",
                                  target=f"{e.user_id}:{e.week}", reason=reason, now=now)
        await self.r.outbox.enqueue(dedupe_key=f"pause_decision:{x.id}", kind="dm", guild_id=self.guild_id, now=now,
                                    due=now, payload={"user_id": e.user_id, "content": summary, "buttons": []})
        return summary
