"""Badges are built from the member's real past weeks (on-time reports and progress)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from conftest import GUILD, NOW

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.domain.enrollment import Mode
from momentum_fleet.domain.goals import WEEKDAYS, habit
from momentum_fleet.domain.themes import load_library
from momentum_fleet.services.enrollment_svc import EnrollmentService
from momentum_fleet.services.tracker_svc import TrackerService

ROOT = Path(__file__).resolve().parents[2]
USER = 42


async def week(repos, n, *, done_days=5, on_time=True):
    w = WeekId(2027, n)
    e = await repos.enrollments.create(
        guild_id=GUILD, user_id=USER, week=w, timezone="America/Chicago", mode=Mode.HONOR, active_days=WEEKDAYS,
        goals=[habit("gym", "Gym", WEEKDAYS)], confirmed_at=NOW, first_allowed=w.monday)
    ids = {g.lineage_key: g.goal_id for g in await repos.enrollments.goals(e.id)}
    for i in range(done_days):
        d = w.monday + timedelta(days=i)
        await repos.checkins.publish(enrollment_id=e.id, local_date=d, required=True, on_time=on_time,
                                     submitted_at=datetime(d.year, d.month, d.day, 20, tzinfo=UTC),
                                     entries=[Entry("gym", d, EntryStatus.DONE, Decimal(1))], goal_ids=ids)
    return e


async def test_tracker_badges_from_past_weeks(repos):
    await repos.members.ensure(GUILD, USER, NOW)
    await week(repos, 2, done_days=3)          # 60%, missed days: not a streak week
    await week(repos, 3)                       # full, 100%
    await week(repos, 4)                       # full, 100%
    current = await week(repos, 5, done_days=2)
    svc = TrackerService(repos, EnrollmentService(repos, load_library(ROOT / "themes.toml")))
    wd = await svc.week_data(current.id, NOW)
    assert wd.badges == "🔥 2-week check-in streak · 🏆 My best so far: 100%"
    assert svc.tracker_context(wd, NOW).badges == wd.badges
    first = await svc.week_data((await repos.enrollments.for_member_week(GUILD, USER, WeekId(2027, 2))).id, NOW)
    assert first.badges == ""                  # nothing earlier to compare with
