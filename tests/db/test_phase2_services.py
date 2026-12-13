from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from conftest import GUILD

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.checkin import EntryStatus
from momentum_fleet.domain.enrollment import Mode
from momentum_fleet.domain.goals import ALL_DAYS, WEEKDAYS, flexible, habit, numeric, one_time
from momentum_fleet.domain.themes import load_library
from momentum_fleet.services.checkin_svc import Attachment, CheckinError, CheckinService
from momentum_fleet.services.enrollment_svc import EnrollmentService, SetupError, tracker_key

ROOT = Path(__file__).resolve().parents[2]
USER = 42
W1 = WeekId(2027, 1)                                   # Mon 2027-01-04 .. Sun 2027-01-10
SUN = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)          # Sunday 09:00 Chicago
MON_NOON_CHI = datetime(2027, 1, 4, 18, 0, tzinfo=UTC)  # Monday 12:00 Chicago (registration closed)


def chi(y, m, d, hh, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)


@pytest.fixture
def lib():
    return load_library(ROOT / "themes.toml")


@pytest.fixture
async def setup_svc(repos, lib):
    await repos.members.set_prefs(GUILD, USER, "America/Chicago", Mode.PROOF, WeekId(2026, 53), SUN)
    return EnrollmentService(repos, lib)


async def join(svc, goals, days=WEEKDAYS, now=SUN, keep=False):
    ctx = await svc.context(GUILD, USER, now)
    draft = await svc.start_fresh(ctx, now)
    for g in goals:
        draft = await svc.add_goal(ctx, draft, g, now)
    draft = await svc.set_active_days(ctx, draft, days, now)
    if keep:
        draft = await svc.keep_rest_conflicts(ctx, draft, now)
    return await svc.confirm(ctx, draft, now)


# ------------------------------------------------------------------ weekly setup


async def test_setup_requires_profile(repos, lib):
    with pytest.raises(SetupError, match="/setup"):
        await EnrollmentService(repos, lib).context(GUILD, 7, SUN)


async def test_confirm_on_sunday_posts_tracker_right_away(setup_svc, repos):
    ctx = await setup_svc.context(GUILD, USER, SUN)
    assert ctx.week == W1 and ctx.window_open and ctx.enrollment is None and not ctx.has_previous
    e = await join(setup_svc, [habit("", "Gym", WEEKDAYS), numeric("", "Pages", 300, "pages")])
    assert e.week == W1 and e.timezone == "America/Chicago" and e.first_allowed_date == W1.monday
    item = await repos.outbox.get(tracker_key(GUILD, USER, W1))
    assert item.kind == "tracker_publish" and item.next_attempt_utc == SUN       # right away, even on Sunday
    assert await repos.themes.get(GUILD, W1) is not None  # theme frozen for the week
    assert await setup_svc.load(ctx) is None              # draft removed


async def test_confirm_monday_morning_publishes_immediately_and_limits_dates(setup_svc, repos):
    now = chi(2027, 1, 4, 10)
    e = await join(setup_svc, [habit("", "Gym", WEEKDAYS)], now=now)
    assert (await repos.outbox.get(tracker_key(GUILD, USER, W1))).next_attempt_utc == now
    assert e.first_allowed_date == W1.monday


async def test_registration_closed_prepares_next_week_only(setup_svc):
    ctx = await setup_svc.context(GUILD, USER, MON_NOON_CHI)
    assert ctx.week == W1.next() and not ctx.window_open
    draft = await setup_svc.start_fresh(ctx, MON_NOON_CHI)
    draft = await setup_svc.add_goal(ctx, draft, habit("", "Gym", WEEKDAYS), MON_NOON_CHI)
    with pytest.raises(SetupError, match="closed"):
        await setup_svc.confirm(ctx, draft, MON_NOON_CHI)
    assert (await setup_svc.load(ctx)).goals  # draft kept for later


async def test_no_goals_cannot_enroll(setup_svc):
    ctx = await setup_svc.context(GUILD, USER, SUN)
    draft = await setup_svc.start_fresh(ctx, SUN)
    with pytest.raises(SetupError, match="at least one goal"):
        await setup_svc.confirm(ctx, draft, SUN)


async def test_rest_day_conflict_needs_explicit_choice(setup_svc):
    ctx = await setup_svc.context(GUILD, USER, SUN)
    draft = await setup_svc.start_fresh(ctx, SUN)
    draft = await setup_svc.add_goal(ctx, draft, habit("", "Water", ALL_DAYS), SUN)
    res, conflicts = setup_svc.review(draft)
    assert res.ok and [g.title for g in conflicts] == ["Water"] and res.warnings
    with pytest.raises(SetupError, match="rest days"):
        await setup_svc.confirm(ctx, draft, SUN)
    draft = await setup_svc.keep_rest_conflicts(ctx, draft, SUN)
    assert (await setup_svc.confirm(ctx, draft, SUN)).week == W1


async def test_groups_order_and_moves(setup_svc):
    ctx = await setup_svc.context(GUILD, USER, SUN)
    d = await setup_svc.start_fresh(ctx, SUN)
    d = await setup_svc.add_group(ctx, d, "Morning Routine", SUN)
    with pytest.raises(SetupError):
        await setup_svc.add_group(ctx, d, "morning routine", SUN)
    d = await setup_svc.add_goal(ctx, d, habit("", "Loose", WEEKDAYS), SUN)
    d = await setup_svc.add_goal(ctx, d, habit("", "Gym", WEEKDAYS, group="Morning Routine"), SUN)
    d = await setup_svc.add_goal(ctx, d, flexible("", "Stretch", 3, group="Morning Routine"), SUN)
    assert [g.title for g in d.goals] == ["Gym", "Stretch", "Loose"]  # grouped first, ungrouped last
    d = await setup_svc.move_goal(ctx, d, d.goals[1].lineage_key, -1, SUN)
    assert [g.title for g in d.goals] == ["Stretch", "Gym", "Loose"]
    d = await setup_svc.move_goal(ctx, d, d.goals[2].lineage_key, -1, SUN)  # can't leave its group
    assert [g.title for g in d.goals] == ["Stretch", "Gym", "Loose"]
    with pytest.raises(SetupError, match="already have"):
        await setup_svc.add_goal(ctx, d, habit("", "gym", WEEKDAYS, group="Morning Routine"), SUN)
    with pytest.raises(SetupError):
        await setup_svc.add_goal(ctx, d, flexible("", "Run", 9, days=WEEKDAYS), SUN)  # unreachable


async def test_goal_cap_follows_guild_setting(setup_svc, repos):
    from momentum_fleet.db.repos.guilds import GuildSettings
    await repos.guilds.save(GuildSettings(GUILD, max_goals=25), SUN)
    ctx = await setup_svc.context(GUILD, USER, SUN)
    assert ctx.max_goals == 25
    d = await setup_svc.start_fresh(ctx, SUN)
    for i in range(25):
        d = await setup_svc.add_goal(ctx, d, habit("", f"Goal {i}", WEEKDAYS), SUN)
    with pytest.raises(SetupError, match="up to 25"):
        await setup_svc.add_goal(ctx, d, habit("", "One more", WEEKDAYS), SUN)


async def test_repeat_last_week_copies_definitions_not_progress(setup_svc, repos):
    e1 = await join(setup_svc, [habit("", "Gym", WEEKDAYS, emoji="🏋", group="Morning")], days=frozenset({0, 2, 4}),
                    keep=True)
    goals1 = await repos.enrollments.goals(e1.id)
    next_sunday = SUN + timedelta(days=7)
    ctx = await setup_svc.context(GUILD, USER, next_sunday)
    assert ctx.week == W1.next() and ctx.has_previous
    d = await setup_svc.repeat_last_week(ctx, next_sunday)
    assert d.goals[0].lineage_key == goals1[0].lineage_key and d.goals[0].emoji == "🏋"
    assert d.active_days == frozenset({0, 2, 4}) and d.groups == ["Morning"]
    assert await repos.enrollments.for_member_week(GUILD, USER, W1.next()) is None  # copying never enrolls


async def test_goal_tips_from_last_week_and_use_suggestions(setup_svc, repos):
    """Owner 2026-12-12: nothing logged last week -> try less; Use Suggestions sets frequency/number goals only."""
    await join(setup_svc, [habit("", "Gym", WEEKDAYS), flexible("", "Run", 4), numeric("", "Read", 30, "pages")])
    next_sunday = SUN + timedelta(days=7)
    ctx = await setup_svc.context(GUILD, USER, next_sunday)
    d = await setup_svc.repeat_last_week(ctx, next_sunday)
    tips = await setup_svc.tips(ctx)
    by_title = {g.title: tips[g.lineage_key] for g in d.goals}
    assert by_title["Gym"].advice == "try one less day" and by_title["Gym"].target is None
    assert by_title["Run"].note == "-# last week 0% → try 3x"
    assert by_title["Read"].advice == "try 15 pages"
    assert [g.title for g in setup_svc.pending_tips(d, tips)] == ["Run", "Read"]
    d, changed = await setup_svc.use_tips(ctx, d, next_sunday)
    assert changed == 2 and [g.target for g in d.goals] == [Decimal(5), Decimal(3), Decimal(15)]
    assert setup_svc.pending_tips(d, await setup_svc.tips(ctx)) == []     # applying twice changes nothing more


async def test_no_tips_without_history(setup_svc):
    ctx = await setup_svc.context(GUILD, USER, SUN)
    assert await setup_svc.tips(ctx) == {}


async def test_edit_after_confirm_until_logged(setup_svc, repos):
    await join(setup_svc, [habit("", "Gym", WEEKDAYS)])
    ctx = await setup_svc.context(GUILD, USER, SUN)
    assert ctx.enrollment and ctx.can_edit
    d = await setup_svc.edit_existing(ctx, SUN)
    d = await setup_svc.add_goal(ctx, d, flexible("", "Read", 3), SUN)
    e = await setup_svc.confirm(ctx, d, SUN)
    assert [g.title for g in await repos.enrollments.goals(e.id)] == ["Gym", "Read"]
    after_close = await setup_svc.context(GUILD, USER, MON_NOON_CHI)
    assert after_close.week == W1.next()  # current week is locked; setup moves on to next week


# ------------------------------------------------------------------ check-ins


@pytest.fixture
async def week(setup_svc, repos):
    e = await join(setup_svc, [
        habit("", "Gym", WEEKDAYS, emoji="🏋"),
        flexible("", "Read", 3),
        numeric("", "Pages", 300, "pages"),
        one_time("", "Call mom", due_day=2),
    ])
    return e, CheckinService(repos)


def photo(i, msg=900):
    return Attachment(1000 + i, msg, 500, f"p{i}.jpg")


async def test_only_owner_can_open(week):
    e, svc = week
    with pytest.raises(CheckinError, match="another member"):
        await svc.open(e.id, 99, chi(2027, 1, 4, 20))


async def test_default_date_is_today(week):
    e, svc = week
    assert (await svc.open(e.id, USER, chi(2027, 1, 4, 23, 59))).day == date(2027, 1, 4)  # Mon 11:59 PM: Monday
    # Before noon (normal mode), yesterday while it's open and not checked in (owner 2026-12-10)
    assert (await svc.open(e.id, USER, chi(2027, 1, 5, 0, 1))).day == date(2027, 1, 4)    # Tue 12:01 AM: Monday
    assert (await svc.open(e.id, USER, chi(2027, 1, 5, 11, 59))).day == date(2027, 1, 4)  # Tue 11:59 AM: Monday
    assert (await svc.open(e.id, USER, chi(2027, 1, 5, 12, 0))).day == date(2027, 1, 5)   # Tue noon: today
    late_monday = await svc.open(e.id, USER, chi(2027, 1, 5, 9), date(2027, 1, 4))  # a late Monday is still allowed
    assert late_monday.day == date(2027, 1, 4)
    with pytest.raises(CheckinError, match="future"):
        await svc.open(e.id, USER, chi(2027, 1, 5, 9), date(2027, 1, 6))
    with pytest.raises(CheckinError, match="hasn't started"):
        await svc.open(e.id, USER, SUN)


async def test_full_publish_flow_with_proof(week, repos):
    e, svc = week
    now = chi(2027, 1, 4, 21)
    ed = await svc.open(e.id, USER, now)
    keys = {g.title: g.lineage_key for g in ed.goals}
    assert await svc.mark(ed, [keys["Gym"]], EntryStatus.SKIP)  # scheduled habit can't be skipped
    assert await svc.mark(ed, [keys["Gym"], keys["Read"]], EntryStatus.DONE) == []
    assert await svc.set_amounts(ed, {keys["Pages"]: Decimal("50")}) == []
    with pytest.raises(CheckinError, match="Not marked yet: Call mom"):
        await svc.publish(ed)
    await svc.mark_remaining(ed, EntryStatus.SKIP)
    with pytest.raises(CheckinError, match="Photo needed for: Gym, Read, Pages"):
        await svc.publish(ed)
    # restart: the draft survives
    ed = await svc.open(e.id, USER, now)
    assert await svc.offer_photos(ed, [photo(1), photo(2)]) == []
    assert [g.title for g in ed.missing_proof()] == ["Pages"]
    await svc.offer_photos(ed, [photo(3, msg=901)])
    result = await svc.publish(ed)
    assert result.created and result.report.on_time and result.report.required
    assert len(result.evidence) == 3 and {x.attachment_id for x in result.evidence} == {1001, 1002, 1003}
    assert await repos.drafts.load(GUILD, USER, "checkin", f"{e.id}:2027-01-04") is None


async def test_correction_keeps_punctuality_and_replaces_amount(week, repos):
    e, svc = week
    ed = await svc.open(e.id, USER, chi(2027, 1, 4, 21))
    keys = {g.title: g.lineage_key for g in ed.goals}
    await svc.zero_progress(ed)
    await svc.set_amounts(ed, {keys["Pages"]: Decimal(50)})
    await svc.offer_photos(ed, [photo(1)])
    first = await svc.publish(ed)
    assert first.report.on_time
    late = chi(2027, 1, 6, 15)
    ed = await svc.open(e.id, USER, late, date(2027, 1, 4))
    assert ed.draft.proof and ed.draft.entries[keys["Pages"]].amount == 50  # prefilled from the published check-in
    await svc.set_amounts(ed, {keys["Pages"]: Decimal(70)})
    second = await svc.publish(ed)
    assert not second.created and second.report.on_time and second.report.version == 2
    pages = [x for x in second.entries if x.goal_key == keys["Pages"]]
    assert [x.amount for x in pages] == [Decimal(70)]  # 50 -> 70 means 70
    assert (await repos.audit.recent(GUILD))[0]["action"] == "checkin.correction"


async def test_late_first_report_is_late(week):
    e, svc = week
    ed = await svc.open(e.id, USER, chi(2027, 1, 5, 12, 0), date(2027, 1, 4))  # Tue 12:00:00 = late for Monday
    await svc.zero_progress(ed)
    assert not (await svc.publish(ed)).report.on_time
    ed = await svc.open(e.id, USER, chi(2027, 1, 6, 11, 59, 59), date(2027, 1, 5))  # Wed 11:59:59 = on time
    await svc.zero_progress(ed)
    assert (await svc.publish(ed)).report.on_time


async def test_photo_reuse_blocked_across_dates(week):
    e, svc = week
    ed = await svc.open(e.id, USER, chi(2027, 1, 4, 21))
    keys = {g.title: g.lineage_key for g in ed.goals}
    await svc.zero_progress(ed)
    await svc.mark(ed, [keys["Gym"]], EntryStatus.DONE)
    await svc.offer_photos(ed, [photo(1)])
    await svc.publish(ed)
    ed = await svc.open(e.id, USER, chi(2027, 1, 5, 21))
    await svc.zero_progress(ed)
    await svc.mark(ed, [keys["Gym"]], EntryStatus.DONE)
    notes = await svc.offer_photos(ed, [photo(1)])
    assert "already proof" in notes[0] and ed.missing_proof()


async def test_adjust_mapping_swaps(week):
    e, svc = week
    ed = await svc.open(e.id, USER, chi(2027, 1, 4, 21))
    keys = {g.title: g.lineage_key for g in ed.goals}
    await svc.zero_progress(ed)
    await svc.mark(ed, [keys["Gym"], keys["Read"]], EntryStatus.DONE)
    await svc.offer_photos(ed, [photo(1), photo(2)])
    await svc.assign_photo(ed, keys["Gym"], 1002)
    mapping = {p.goal_key: p.attachment_id for p in ed.draft.proof}
    assert mapping == {keys["Gym"]: 1002}
    assert [a.attachment_id for a in ed.draft.pool] == [1001]
    await svc.assign_photo(ed, keys["Read"], 1001)
    assert not ed.missing_proof()


async def test_honor_mode_needs_no_photo(repos, lib):
    await repos.members.set_prefs(GUILD, 77, "Asia/Kolkata", Mode.HONOR, WeekId(2026, 53), SUN)
    svc = EnrollmentService(repos, lib)
    ctx = await svc.context(GUILD, 77, SUN)
    d = await svc.start_fresh(ctx, SUN)
    d = await svc.add_goal(ctx, d, habit("", "Gym", WEEKDAYS), SUN)
    # Kolkata is UTC+5:30: Sunday 20:30 local is still in the window
    e = await svc.confirm(ctx, d, SUN)
    cs = CheckinService(repos)
    ed = await cs.open(e.id, 77, datetime(2027, 1, 4, 15, 0, tzinfo=UTC))
    await cs.mark(ed, [ed.goals[0].lineage_key], EntryStatus.DONE)
    assert (await cs.publish(ed)).report.on_time


async def test_one_time_goal_done_is_not_asked_again(week):
    """Owner 2026-12-09: the dentist was done Monday and Tuesday's check-in still asked for it."""
    e, svc = week
    mon = await svc.open(e.id, USER, chi(2027, 1, 4, 21))
    keys = {g.title: g.lineage_key for g in mon.goals}
    await svc.mark(mon, [keys["Gym"], keys["Read"], keys["Call mom"]], EntryStatus.DONE)
    await svc.set_amounts(mon, {keys["Pages"]: Decimal("10")})
    await svc.offer_photos(mon, [photo(1), photo(2), photo(3), photo(4)])         # Proof: one photo per 📷 goal
    await svc.publish(mon)
    tue = await svc.open(e.id, USER, chi(2027, 1, 5, 21))
    assert "Call mom" not in [g.title for g in tue.eligible]
    assert "Call mom" not in [g.title for g in tue.unspecified()]
    again = await svc.open(e.id, USER, chi(2027, 1, 5, 21), date(2027, 1, 4))   # editing Monday still shows it
    assert "Call mom" in [g.title for g in again.eligible]
