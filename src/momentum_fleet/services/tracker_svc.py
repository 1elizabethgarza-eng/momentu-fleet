"""Assemble tracker, receipt and history data for one enrollment (DB reads only)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ..db.repos import Repos
from ..db.repos.checkins import DailyReport
from ..db.repos.enrollments import Enrollment
from ..db.repos.evidence import Evidence
from ..domain import badges
from ..domain import enrollment as enr
from ..domain.calendar import WeekId, get_zone
from ..domain.checkin import Entry
from ..domain.goals import GoalDef
from ..domain.scoring import WeeklyScore, score_week
from ..domain.themes import Theme
from ..render import tracker as tracker_render
from ..render.receipt import ProofLink, render_receipt
from .enrollment_svc import EnrollmentService


@dataclass(frozen=True)
class WeekData:
    enrollment: Enrollment
    goals: list[GoalDef]
    entries: list[Entry]
    reports: list[DailyReport]
    evidence: list[Evidence]
    theme: Theme
    badges: str = ""

    @property
    def score(self) -> WeeklyScore:
        return score_week(self.goals, self.entries, self.enrollment.week)


class TrackerService:
    def __init__(self, repos: Repos, setup: EnrollmentService) -> None:
        self.r = repos
        self.setup = setup

    async def week_data(self, enrollment_id: int, now: datetime, *, with_badges: bool = True) -> WeekData:
        e = await self.r.enrollments.get(enrollment_id)
        if e is None:
            raise KeyError(enrollment_id)
        theme = await self.setup.theme_for(e.guild_id, e.week, now, freeze=True)
        goals, entries = await self.r.enrollments.goals(e.id), await self.r.checkins.entries(e.id)
        line = (badges.badge_line(e.week, score_week(goals, entries, e.week).progress, await self.past_weeks(e))
                if with_badges else "")
        return WeekData(e, goals, entries, await self.r.checkins.reports(e.id),
                        await self.r.evidence.for_enrollment(e.id), theme, line)

    async def past_weeks(self, e: Enrollment, limit: int = 8) -> list[badges.PastWeek]:
        """The member's earlier weeks (newest first), for badges."""
        out = []
        for p in await self.r.enrollments.for_member(e.guild_id, e.user_id, limit + 1):
            if p.week >= e.week:
                continue
            required = set(enr.required_days(p.week, p.active_days, p.first_allowed_date))
            on_time = {r.local_date for r in await self.r.checkins.reports(p.id) if r.on_time}
            goals, entries = await self.r.enrollments.goals(p.id), await self.r.checkins.entries(p.id)
            out.append(badges.PastWeek(p.week, bool(required) and required <= on_time,
                                       score_week(goals, entries, p.week).progress))
        return out

    def tracker_context(self, wd: WeekData, now: datetime) -> tracker_render.TrackerContext:
        e = wd.enrollment
        required = frozenset(enr.required_days(e.week, e.active_days, e.first_allowed_date))
        return tracker_render.TrackerContext(
            e.week, wd.theme, wd.goals, wd.entries, get_zone(e.timezone), now, required,
            frozenset(r.local_date for r in wd.reports), personal=e.personal, badges=wd.badges,
        )

    def receipt_text(self, wd: WeekData, day: date, member_mention: str, corrected: bool) -> str:
        report = next(r for r in wd.reports if r.local_date == day)
        by_id = {g.goal_id: g.lineage_key for g in wd.goals}
        proofs = [ProofLink(by_id[ev.goal_id], ev.jump_url(wd.enrollment.guild_id), ev.unavailable)
                  for ev in wd.evidence if ev.local_date == day]
        return render_receipt(member_mention=member_mention, week=wd.enrollment.week, day=day, required=report.required,
                              on_time=report.on_time, theme=wd.theme, goals=wd.goals, all_entries=wd.entries,
                              proofs=proofs, corrected=corrected)

    async def history(self, guild_id: int, user_id: int, now: datetime, limit: int = 12) -> list[WeekData]:
        weeks = await self.r.enrollments.for_member(guild_id, user_id, limit)
        return [await self.week_data(e.id, now, with_badges=False) for e in weeks]

    async def week_of(self, guild_id: int, user_id: int, week: WeekId, now: datetime) -> WeekData | None:
        e = await self.r.enrollments.for_member_week(guild_id, user_id, week)
        return await self.week_data(e.id, now) if e else None
