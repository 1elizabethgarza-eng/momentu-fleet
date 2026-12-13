"""Assemble tracker, receipt and history data for one enrollment (DB reads only)."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction

from ..db.repos import Repos
from ..db.repos.checkins import DailyReport
from ..db.repos.enrollments import Enrollment
from ..db.repos.evidence import Evidence
from ..domain import badges
from ..domain import enrollment as enr
from ..domain.calendar import WeekId, get_zone, local_date, open_day, registration_closes, registration_opens
from ..domain.checkin import Entry
from ..domain.enrollment import EnrollmentStatus
from ..domain.goals import GoalDef
from ..domain.scoring import WeeklyScore, format_percent, score_week
from ..domain.themes import Theme, progress_bar
from ..render import tracker as tracker_render
from ..render.layout import mention
from ..render.receipt import ProofLink, render_receipt
from ..texts.messages import AVERAGES_NOTE, CREW_COMING, CREW_COMING_SOON
from .enrollment_svc import EnrollmentService

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def rank_label(rank: int) -> str:
    """"🥈 2nd" for the top three, a plain "4th" below (owner 2026-12-12)."""
    return f"{MEDALS[rank]} {ordinal(rank)}" if rank in MEDALS else ordinal(rank)


def _avg(values) -> Fraction:
    vs = list(values)
    return sum(vs, Fraction(0)) / len(vs) if vs else Fraction(0)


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
    emoji: str = "⚓"                                # their personal emoji, top left (owner 2026-12-12)
    boat: bool = False                               # ⛵ My Boat button: they're on a boat this week
    next_week_open: bool = False                     # ⚓ Set Up Next Week button (Sunday until Monday noon)
    status_mark: str = ""                            # ✅ / ⏳ / 👀 / 💀 / ⭐ in the title, like #activities (12-12)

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
                        await self.r.members.quote(e.guild_id, e.user_id, str(e.week)),
                        await self.r.members.personal_emoji(e.guild_id, e.user_id) or "⚓",
                        not e.personal and bool(await self.r.buddies.buddies_of(e.guild_id, e.week, e.user_id)),
                        await self.next_week_open(e, now),
                        await self.status_mark(e, now) if with_badges else "")

    async def status_mark(self, e: Enrollment, now: datetime) -> str:
        """The member's own status, the same marks as the daily post in #activities (owner 2026-12-12), for the
        day they're checking in for. Only while their challenge week is on; never for "just for me" weeks."""
        from ..render.status_board import BoardStatus, marks
        from .accountability_svc import AccountabilityService
        if e.personal or e.status not in (EnrollmentStatus.ENROLLED, EnrollmentStatus.LOST):
            return ""
        tz = get_zone(e.timezone)
        day = open_day(now, tz, strict=e.strict)
        if not e.week.monday <= day <= e.week.sunday:
            return ""
        mw = await AccountabilityService(self.r, self.setup, e.guild_id, False).member_week(e)
        misses = mw.misses(now)
        if e.status == EnrollmentStatus.LOST:
            status = BoardStatus.LOST if misses else BoardStatus.COMEBACK
        elif day in mw.reports:
            status = BoardStatus.CHECKED_IN
        elif day not in mw.required:
            status = BoardStatus.REST
        else:
            status = BoardStatus.PENDING if now < mw.deadline(day) else BoardStatus.OVERDUE
        return marks(status, misses)

    async def next_week_open(self, e: Enrollment, now: datetime) -> bool:
        """Sign-up for the next week is open (Sunday 12 AM until Monday noon, their time) and they haven't joined it:
        the card offers ⚓ Set Up Next Week (owner 2026-12-12)."""
        nxt = e.week.next()
        tz = get_zone(e.timezone)
        if not registration_opens(nxt, tz) <= now < registration_closes(nxt, tz):
            return False
        return await self.r.enrollments.for_member_week(e.guild_id, e.user_id, nxt) is None

    async def owner_name(self, e: Enrollment) -> str:
        """Name for the card title: the intro card's name, else the goals channel's name (filled in by the
        publisher, which can see channels)."""
        intro = await self.r.intros.get(e.guild_id, e.user_id)
        return intro.name if intro and intro.name else ""

    async def channel_of(self, e: Enrollment) -> int | None:
        m = await self.r.members.get(e.guild_id, e.user_id)
        return m.personal_channel_id if m else None

    async def open_status(self, guild_id: int, week: WeekId, now: datetime) -> dict[int, str]:
        """Everyone still in that week's challenge, by the day they're checking in for (owner 2026-12-10, C):
        normal mode shows yesterday until noon, Strict shows today. "done" (checked in for it), "due" (a check-in
        day, nothing yet) or "rest" (not a check-in day for them)."""
        out: dict[int, str] = {}
        for x in await self.r.enrollments.for_week(guild_id, week, (EnrollmentStatus.ENROLLED,)):
            if x.personal:
                continue
            day = min(max(open_day(now, get_zone(x.timezone), strict=x.strict), week.monday), week.sunday)
            if day in {r.local_date for r in await self.r.checkins.reports(x.id)}:
                out[x.user_id] = "done"
            elif day in enr.required_days(x.week, x.active_days, x.first_allowed_date):
                out[x.user_id] = "due"
            else:
                out[x.user_id] = "rest"
        return out

    async def weekly_percents(self, guild_id: int, week: WeekId) -> dict[int, Fraction]:
        """Each member still in the challenge (not 💀, not "just for me"): their weekly % (owner 2026-12-10, D)."""
        out: dict[int, Fraction] = {}
        for x in await self.r.enrollments.for_week(guild_id, week, (EnrollmentStatus.ENROLLED,)):
            if x.personal:
                continue
            sc = score_week(await self.r.enrollments.goals(x.id), await self.r.checkins.entries(x.id), week)
            if sc.progress is not None:
                out[x.user_id] = sc.progress
        return out

    async def team_lines(self, e: Enrollment, theme: Theme, now: datetime) -> tuple[str, ...]:
        """Under My Progress on the goals card (owner 2026-12-10/12), all weekly %:
        Crew Goals = average of everyone still in; ⛵ Your Boat = the boat's average, ranked against the other boats
        (🥇🥈🥉 for the top three, ties share the rank); then the boat-mates' channels with ⛵ checked in / ⏳ not
        yet / ➖ rest day / 💀 out / ⭐ out, every missed day made up. People who are out don't count in averages or ranks.
        Not for "just for me" weeks."""
        if e.personal:
            return ()
        pcts = await self.weekly_percents(e.guild_id, e.week)
        if not pcts:
            return ()
        lines = [f"{progress_bar(float(_avg(pcts.values())), theme)}  "
                 f"{format_percent(_avg(pcts.values()), 0)} · **Crew Goals**"]
        crew = await self.r.buddies.buddies_of(e.guild_id, e.week, e.user_id)
        if crew:
            boats = [[u for u in g.members if u in pcts] for g in await self.r.buddies.groups(e.guild_id, e.week)]
            averages = [_avg(pcts[u] for u in b) for b in boats if b]
            mine = [u for u in [e.user_id, *crew] if u in pcts]
            if mine:
                avg = _avg(pcts[u] for u in mine)
                rank = 1 + sum(1 for a in averages if a > avg)
                lines.append(f"{progress_bar(float(avg), theme)}  {format_percent(avg, 0)} · "
                             f"**⛵ Your Boat {rank_label(rank)}**")
            status = await self.open_status(e.guild_id, e.week, now)
            icons = {"done": "⛵", "due": "⏳", "rest": "➖", "out": "💀", "back": "⭐"}  # owner 2026-12-09/12
            shown = dict(status)
            for u in [e.user_id, *crew]:
                if u not in shown:
                    x = await self.r.enrollments.for_member_week(e.guild_id, u, e.week)
                    if x is not None and x.status in (EnrollmentStatus.LOST, EnrollmentStatus.WITHDRAWN):
                        back = x.status == EnrollmentStatus.LOST and await self.status_mark(x, now) == "⭐"
                        shown[u] = "back" if back else "out"     # ⭐ out, every missed day made up (owner 12-12)
            names = []
            for u in sorted(u for u in [e.user_id, *crew] if u in shown):
                m = await self.r.members.get(e.guild_id, u)
                pct = f" {format_percent(pcts[u], 0)}" if u != e.user_id and u in pcts else ""   # owner 2026-12-12
                names.append(f"{icons[shown[u]]} " + (f"<#{m.personal_channel_id}>" if m and m.personal_channel_id
                                                       else mention(u)) + pct)
            if names:
                lines.append(" · ".join(names))
                lines.append(AVERAGES_NOTE)
        elif await self.crew_coming(e, now):      # owner 2026-12-13: boat wording, each member's own time
            from ..domain.buddies import pairing_instant
            es = await self.r.enrollments.for_week(e.guild_id, e.week, (EnrollmentStatus.ENROLLED,))
            due = pairing_instant(e.week, {get_zone(x.timezone) for x in es} | {get_zone(e.timezone)})
            lines.append(CREW_COMING.format(time=f"<t:{int(due.timestamp())}:t>") if due else CREW_COMING_SOON)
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
            proof=e.mode == enr.Mode.PROOF, month_notes=wd.month_notes + wd.reach_notes, strict=e.strict,
            emoji=wd.emoji, active_days=e.active_days, status_mark=wd.status_mark,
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
