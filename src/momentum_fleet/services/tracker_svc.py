"""Assemble tracker, receipt and history data for one enrollment (DB reads only)."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date, datetime

from ..db.repos import Repos
from ..db.repos.checkins import DailyReport
from ..db.repos.enrollments import Enrollment
from ..db.repos.evidence import Evidence
from ..domain import badges
from ..domain import enrollment as enr
from ..domain.calendar import WeekId, get_zone, local_date
from ..domain.checkin import Entry, EntryStatus, goal_actual
from ..domain.enrollment import EnrollmentStatus
from ..domain.goals import GoalDef, GoalType
from ..domain.scoring import WeeklyScore, score_week
from ..domain.themes import Theme, progress_bar
from ..render import tracker as tracker_render
from ..render.layout import mention
from ..render.receipt import ProofLink, render_receipt
from ..texts.messages import CREW_COMING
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
    numbers_only: bool = False
    team_lines: tuple[str, ...] = ()
    owner_name: str = ""
    personal_channel_id: int | None = None
    card_color: str | None = None      # member's own done square (owner 2026-12-09); None = the week's
    month_notes: tuple[tuple[str, str], ...] = ()   # monthly goals' month progress (owner 2026-12-09)
    reach_notes: tuple[tuple[str, str], ...] = ()   # number goals: now → target (owner 2026-12-09)
    quote: str = ""                                  # their quote for the week, on the card's badge (owner 2026-12-09)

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
                        await self.r.evidence.for_enrollment(e.id), theme, line,
                        await self.r.members.numbers_only(e.guild_id, e.user_id),
                        await self.team_lines(e, theme, now) if with_badges else (),
                        await self.owner_name(e), await self.channel_of(e),
                        await self.r.members.card_color(e.guild_id, e.user_id),
                        await self.setup.monthly.month_notes(e.guild_id, e.user_id, e.week,
                                                             local_date(now, get_zone(e.timezone))),
                        await self.setup.reach.notes(e.guild_id, e.user_id, local_date(now, get_zone(e.timezone))),
                        await self.r.members.quote(e.guild_id, e.user_id, str(e.week)))

    async def owner_name(self, e: Enrollment) -> str:
        """Name for the card title: the intro card's name, else the goals channel's name (filled in by the
        publisher, which can see channels)."""
        intro = await self.r.intros.get(e.guild_id, e.user_id)
        return intro.name if intro and intro.name else ""

    async def channel_of(self, e: Enrollment) -> int | None:
        m = await self.r.members.get(e.guild_id, e.user_id)
        return m.personal_channel_id if m else None

    async def today_status(self, guild_id: int, week: WeekId, now: datetime) -> dict[int, str]:
        """Everyone still in that week's challenge, by their own local today: "done" (published a check-in for
        today), "due" (today is a check-in day, nothing published yet) or "rest" (not a check-in day for them)."""
        out: dict[int, str] = {}
        for x in await self.r.enrollments.for_week(guild_id, week, (EnrollmentStatus.ENROLLED,)):
            today = now.astimezone(get_zone(x.timezone)).date()
            if today in {r.local_date for r in await self.r.checkins.reports(x.id)}:
                out[x.user_id] = "done"
            elif today in enr.required_days(x.week, x.active_days, x.first_allowed_date):
                out[x.user_id] = "due"
            else:
                out[x.user_id] = "rest"
        return out

    async def crew_goals(self, guild_id: int, week: WeekId, now: datetime,
                         status: dict[int, str]) -> tuple[int, int]:
        """Crew Goals (owner 2026-12-10): today's goals done / today's goals, for everyone still in the challenge
        whose today is a check-in day. Today's goals are the ones a check-in would ask for (on a goal day, one-time
        goals not done earlier); only published check-ins count."""
        done = total = 0
        for x in await self.r.enrollments.for_week(guild_id, week, (EnrollmentStatus.ENROLLED,)):
            if status.get(x.user_id) not in ("done", "due"):
                continue
            today = now.astimezone(get_zone(x.timezone)).date()
            entries = await self.r.checkins.entries(x.id)
            earlier = [n for n in entries if n.day != today]
            on_day = {n.goal_key: n.status for n in entries if n.day == today}
            for g in await self.r.enrollments.goals(x.id):
                if not g.eligible_on(today):
                    continue
                if g.type == GoalType.ONE_TIME and goal_actual(g, earlier, week) >= g.target:
                    continue
                total += 1
                done += on_day.get(g.lineage_key) == EntryStatus.DONE
        return done, total

    async def team_lines(self, e: Enrollment, theme: Theme, now: datetime) -> tuple[str, ...]:
        """Fleet and Crew on the goals card (owner decisions 2026-12-07): how many checked in today, each person
        counting once, then the crew's goals channels with ⛵ checked in / 👀 not yet / ➖ rest day / 💀 out of the
        challenge (owner 2026-12-08). "Challenge fleet" counts only members who joined on time (no just-for-me weeks)
        and are still in. Not for "just for me" weeks.
        Shown on everyone's card, so the wording is neutral (no "your")."""
        if e.personal:
            return ()
        status = await self.today_status(e.guild_id, e.week, now)
        if not status:
            return ()

        def line(label: str, people: list[int]) -> str | None:
            counted = [u for u in people if status[u] != "rest"]
            if not counted:
                return None
            done = sum(1 for u in counted if status[u] == "done")
            pct = 100 * done / len(counted)
            return f"{progress_bar(pct, theme)}  {done}/{len(counted)} · **{label}**"

        done, total = await self.crew_goals(e.guild_id, e.week, now, status)
        lines = [f"{progress_bar(100 * done / total, theme)}  {done}/{total} · **Crew Goals**"] if total else []
        crew = await self.r.buddies.buddies_of(e.guild_id, e.week, e.user_id)
        in_crew = [u for u in [e.user_id, *crew] if u in status]
        if crew and in_crew:
            crew_line = line("Your Buddy" if len(crew) == 1 else "Your Buddies", in_crew)   # 2-person group: singular
            if crew_line:
                lines.append(crew_line)
            icons = {"done": "⛵", "due": "👀", "rest": "➖", "out": "💀", "back": "🌟"}  # owner 2026-12-09
            shown = dict(status)
            for u in crew:
                if u not in shown:
                    x = await self.r.enrollments.for_member_week(e.guild_id, u, e.week)
                    if x is not None and x.status in (EnrollmentStatus.LOST, EnrollmentStatus.WITHDRAWN):
                        today = now.astimezone(get_zone(x.timezone)).date()
                        back = x.status == EnrollmentStatus.LOST and today in {
                            r.local_date for r in await self.r.checkins.reports(x.id)}
                        shown[u] = "back" if back else "out"     # 🌟 out but checked in anyway (owner 2026-12-09)
            names = []
            for u in sorted(u for u in [e.user_id, *crew] if u in shown):
                m = await self.r.members.get(e.guild_id, u)
                names.append(f"{icons[shown[u]]} " + (f"<#{m.personal_channel_id}>" if m and m.personal_channel_id
                                                       else mention(u)))
            lines.append(" · ".join(names))
        elif await self.crew_coming(e, now):
            lines.append(CREW_COMING)
        return tuple(lines)

    async def crew_coming(self, e: Enrollment, now: datetime) -> bool:
        """Before Monday's pairing: buddies are on and the week isn't paired yet."""
        s = await self.r.guilds.get(e.guild_id)
        if not (s and s.buddies_enabled) or await self.r.buddies.is_paired(e.guild_id, e.week):
            return False
        if now.astimezone(get_zone(e.timezone)).date() > e.week.monday:
            return False
        return True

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
        # Their own color for the squares; the week's color stays on the side bar (accent) (owner 2026-12-09)
        theme = dataclasses.replace(wd.theme, square=wd.card_color) if wd.card_color else wd.theme
        return tracker_render.TrackerContext(
            e.week, theme, wd.goals, wd.entries, get_zone(e.timezone), now, required,
            frozenset(r.local_date for r in wd.reports), personal=e.personal, badges=wd.badges,
            numbers_only=wd.numbers_only, team_lines=wd.team_lines, owner_name=wd.owner_name,
            proof=e.mode == enr.Mode.PROOF, month_notes=wd.month_notes + wd.reach_notes,
        )

    def receipt_text(self, wd: WeekData, day: date, member_mention: str, corrected: bool) -> str:
        report = next(r for r in wd.reports if r.local_date == day)
        by_id = {g.goal_id: g.lineage_key for g in wd.goals}
        proofs = [ProofLink(by_id[ev.goal_id], ev.jump_url(wd.enrollment.guild_id), ev.unavailable)
                  for ev in wd.evidence if ev.local_date == day]
        return render_receipt(member_mention=member_mention, week=wd.enrollment.week, day=day, required=report.required,
                              on_time=report.on_time, theme=wd.theme, goals=wd.goals, all_entries=wd.entries,
                              proofs=proofs, corrected=corrected, strict=wd.enrollment.strict)

    async def history(self, guild_id: int, user_id: int, now: datetime, limit: int = 12) -> list[WeekData]:
        weeks = await self.r.enrollments.for_member(guild_id, user_id, limit)
        return [await self.week_data(e.id, now, with_badges=False) for e in weeks]

    async def week_of(self, guild_id: int, user_id: int, week: WeekId, now: datetime) -> WeekData | None:
        e = await self.r.enrollments.for_member_week(guild_id, user_id, week)
        return await self.week_data(e.id, now) if e else None
