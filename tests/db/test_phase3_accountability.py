"""Phase 3: reminders, strikes (incl. DRY_RUN), board/leaderboard data, pauses, outages and backups."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from conftest import GUILD

from momentum_fleet.db import backup
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import EnrollmentStatus, Mode
from momentum_fleet.domain.goals import WEEKDAYS, habit
from momentum_fleet.domain.themes import load_library
from momentum_fleet.render.leaderboard import LeaderRow, rank, render_leaderboard
from momentum_fleet.render.status_board import BoardStatus, render_board
from momentum_fleet.services.accountability_svc import AccountabilityService
from momentum_fleet.services.enrollment_svc import EnrollmentService
from momentum_fleet.services.pause_svc import PauseError, PauseService
from momentum_fleet.texts import approved

ROOT = Path(__file__).resolve().parents[2]
USER, OTHER = 42, 43
W1 = WeekId(2027, 1)  # Mon 2027-01-04 .. Sun 2027-01-10
SUN = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)  # Sunday 09:00 Chicago
MON, TUE, WED, THU = (W1.monday + timedelta(days=i) for i in range(4))


def chi(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)


@pytest.fixture
async def setup_svc(repos):
    for u in (USER, OTHER):
        await repos.members.set_prefs(GUILD, u, "America/Chicago", Mode.HONOR, WeekId(2026, 53), SUN)
        await repos.members.bind_channel(GUILD, u, 500 + u, SUN)
    return EnrollmentService(repos, load_library(ROOT / "themes.toml"))


def acc(repos, setup_svc, dry_run=False):
    return AccountabilityService(repos, setup_svc, GUILD, dry_run)


async def join(svc, user=USER, now=SUN):
    ctx = await svc.context(GUILD, user, now)
    draft = await svc.start_fresh(ctx, now)
    draft = await svc.add_goal(ctx, draft, habit("", "Gym", WEEKDAYS), now)
    draft = await svc.set_active_days(ctx, draft, WEEKDAYS, now)
    return await svc.confirm(ctx, draft, now)


async def report(repos, eid, d, at, on_time=True):
    await repos.checkins.publish(enrollment_id=eid, local_date=d, required=True, submitted_at=at, on_time=on_time,
                                 entries=[], goal_ids={})


async def pending_keys(repos, prefix=""):
    return sorted(i.dedupe_key for i in await repos.outbox.by_status(GUILD, "pending", limit=200)
                  if i.dedupe_key.startswith(prefix))


# ------------------------------------------------------------------ reminders


async def test_daily_reminder_only_between_8pm_and_deadline(repos, setup_svc):
    e = await join(setup_svc)
    a = acc(repos, setup_svc)
    assert await a.queue_daily_reminders(chi(2027, 1, 4, 19, 59)) == 0
    assert await a.queue_daily_reminders(chi(2027, 1, 4, 20)) == 1
    assert await a.queue_daily_reminders(chi(2027, 1, 4, 20, 30)) == 0  # deduped
    item = await repos.outbox.get(f"remind:{GUILD}:{USER}:{W1}:{MON}")
    assert item.kind == "dm" and item.payload["unless_reported"] == [e.id, MON.isoformat()]
    assert item.not_after_utc == chi(2027, 1, 5, 0)
    assert "THE CLOCK IS TICKING" in item.payload["content"]
    # Reported already: no reminder for Tuesday
    await report(repos, e.id, TUE, chi(2027, 1, 5, 19))
    assert await a.queue_daily_reminders(chi(2027, 1, 5, 20)) == 0
    assert await a.queue_daily_reminders(chi(2027, 1, 5, 0, 0)) == 0  # Monday's deadline passed: no stale reminder


async def test_registration_reminder_rules(repos, setup_svc):
    a = acc(repos, setup_svc)
    sun = chi(2027, 1, 10, 9)  # Sunday before W02
    assert await a.queue_registration_reminders(chi(2027, 1, 10, 8)) == 0
    assert await a.queue_registration_reminders(chi(2027, 1, 9, 9)) == 0  # Saturday: never
    # OTHER is paused through W02; USER is already enrolled for W02
    await PauseService(repos, GUILD).confirm(
        OTHER, await PauseService(repos, GUILD).preview(OTHER, date(2027, 1, 10), date(2027, 1, 20), sun), sun)
    await join(setup_svc, USER, sun)
    assert await a.queue_registration_reminders(sun) == 0
    await repos.db.execute_rowcount("DELETE FROM enrollment")
    assert await a.queue_registration_reminders(sun) == 1
    assert await pending_keys(repos, "reg:") == [f"reg:{GUILD}:{USER}:2027-W02"]


async def test_sunday_return_date_replaces_registration_reminder(repos, setup_svc):
    a = acc(repos, setup_svc)
    pz = PauseService(repos, GUILD)
    await pz.confirm(USER, await pz.preview(USER, date(2027, 1, 4), date(2027, 1, 10), SUN), SUN)
    assert await a.queue_registration_reminders(chi(2027, 1, 10, 9)) == 1  # OTHER only
    assert await pending_keys(repos, "reg:") == [f"reg:{GUILD}:{OTHER}:2027-W02"]


# ------------------------------------------------------------------ strikes


async def test_three_consecutive_misses_escalate_to_lost(repos, setup_svc):
    e = await join(setup_svc)
    a = acc(repos, setup_svc)
    assert await a.evaluate_strikes(chi(2027, 1, 4, 23, 59)) == []
    out = await a.evaluate_strikes(chi(2027, 1, 5, 0))
    assert len(out) == 1 and "stage 1" in out[0]
    s1 = await repos.outbox.get(f"strike:{GUILD}:{USER}:{W1}:{MON}:1")
    assert s1.kind == "dm" and s1.payload["channel"] and "No check-in yesterday" in s1.payload["content"]
    assert s1.next_attempt_utc == chi(2027, 1, 5, 8)        # told at 8 AM their time, never at midnight
    assert await a.evaluate_strikes(chi(2027, 1, 5, 1)) == []  # never twice
    await a.evaluate_strikes(chi(2027, 1, 6, 0))
    s2 = await repos.outbox.get(f"strike:{GUILD}:{USER}:{W1}:{TUE}:2")
    assert s2.kind == "post" and s2.payload["channel_key"] == "daily_status"
    assert s2.payload["mention_user_id"] == USER and "Next required check-in" in s2.payload["content"]
    await a.evaluate_strikes(chi(2027, 1, 7, 0))
    s3 = await repos.outbox.get(f"strike:{GUILD}:{USER}:{W1}:{WED}:3")
    assert "CHALLENGE LOST" in s3.payload["content"]
    assert (await repos.enrollments.get(e.id)).status == EnrollmentStatus.LOST
    # Recovery Mode: buttons ride on the same three messages (no extra notification)
    recovery = [f"mf:rc:full:{e.id}", f"mf:rc:one:{e.id}", f"mf:rc:mind:{e.id}"]
    assert [b[1] for b in s1.payload["buttons"]] == [f"mf:ci:open:{e.id}:{MON.isoformat()}", *recovery]
    assert [b[1] for b in s2.payload["buttons"]] == recovery == [b[1] for b in s3.payload["buttons"]]
    assert "Your comeback starts now." in s3.payload["content"]
    # Lost members get no further reminders or strikes
    assert await a.queue_daily_reminders(chi(2027, 1, 8, 9)) == 0
    assert await a.evaluate_strikes(chi(2027, 1, 8, 12)) == []


async def test_late_report_rescues_the_run(repos, setup_svc):
    e = await join(setup_svc)
    a = acc(repos, setup_svc)
    await a.evaluate_strikes(chi(2027, 1, 5, 12))                 # Mon missed -> stage 1
    await report(repos, e.id, MON, chi(2027, 1, 5, 15), on_time=False)
    out = await a.evaluate_strikes(chi(2027, 1, 6, 12))           # Tue missed, but Mon was reported late
    assert len(out) == 1 and "stage 1" in out[0]
    assert await repos.outbox.get(f"strike:{GUILD}:{USER}:{W1}:{TUE}:2") is None


async def test_dry_run_records_but_sends_nothing_then_acts_once_live(repos, setup_svc):
    e = await join(setup_svc)
    dry = acc(repos, setup_svc, dry_run=True)
    for day in (5, 6, 7):
        out = await dry.evaluate_strikes(chi(2027, 1, day, 12))
        assert out and out[0].startswith("DRY_RUN")
    assert await pending_keys(repos, "strike:") == []
    assert (await repos.enrollments.get(e.id)).status == EnrollmentStatus.ENROLLED
    events = await repos.strikes.for_enrollment(e.id)
    assert [ev.stage for ev in events] == [1, 2, 3] and all(ev.dry_run for ev in events)
    assert await repos.strikes.dry_run_lost([e.id]) == {e.id}
    # Preview data shows the would-be loss without changing status
    eligible, lost, _, _ = await dry.leaderboard_data(W1, preview=True)
    assert lost == [USER] and eligible == []
    # DRY_RUN switched off: only the current stage is acted on, exactly once (no stale stage 1/2 messages)
    live = acc(repos, setup_svc)
    await live.evaluate_strikes(chi(2027, 1, 7, 12, 1))
    await live.evaluate_strikes(chi(2027, 1, 7, 12, 2))
    assert await pending_keys(repos, "strike:") == [f"strike:{GUILD}:{USER}:{W1}:{WED}:3"]
    assert [ev.dry_run for ev in await repos.strikes.for_enrollment(e.id)] == [True, True, False]
    assert (await repos.enrollments.get(e.id)).status == EnrollmentStatus.LOST


async def test_dry_run_skips_board_and_leaderboard_posts(repos, setup_svc):
    await join(setup_svc)
    dry = acc(repos, setup_svc, dry_run=True)
    assert not await dry.queue_board(chi(2027, 1, 5, 0, 1), "America/Chicago")
    assert not await dry.queue_leaderboard(chi(2027, 1, 11, 13), 5)
    live = acc(repos, setup_svc)
    assert await live.queue_board(chi(2027, 1, 4, 0, 1), "America/Chicago")  # Monday midnight: Monday's board
    assert await pending_keys(repos, "board:") == [f"board:{GUILD}:{MON}"]
    assert not await live.queue_leaderboard(chi(2027, 1, 11, 8, 4), 5)  # Monday 8 AM + 5 min not reached (quiet nights)
    assert await live.queue_leaderboard(chi(2027, 1, 11, 8, 5), 5)
    assert await pending_keys(repos, "leaderboard:") == [f"leaderboard:{GUILD}:{W1}"]


# ------------------------------------------------------------------ board and leaderboard


async def test_board_categories(repos, setup_svc):
    e1 = await join(setup_svc, USER)
    await join(setup_svc, OTHER)
    a = acc(repos, setup_svc)
    await report(repos, e1.id, MON, chi(2027, 1, 4, 20))
    rows = {r.user_id: r.status for r in await a.board_rows(MON, chi(2027, 1, 4, 22))}
    assert rows == {USER: BoardStatus.CHECKED_IN, OTHER: BoardStatus.PENDING}
    rows = {r.user_id: r.status for r in await a.board_rows(MON, chi(2027, 1, 5, 12))}
    assert rows[OTHER] == BoardStatus.OVERDUE
    sat = W1.monday + timedelta(days=5)
    assert {r.status for r in await a.board_rows(sat, chi(2027, 1, 5, 12))} == {BoardStatus.REST}
    assert {r.status for r in await a.board_rows(THU, chi(2027, 1, 5, 12))} == {BoardStatus.UPCOMING}
    text = "\n".join(render_board(MON, await a.board_rows(MON, chi(2027, 1, 5, 12)), board_tz_label="America/Chicago"))
    assert text.splitlines()[0] == "📋 **Fleet status · Mon, Jan 4** · 1/2"
    assert any(x.startswith("✅ <@") for x in text.splitlines()) and any(x.startswith("👀 <@") for x in text.splitlines())
    assert "deadline" not in text and "enrolled" not in text                    # no explanations (owner 2026-12-09)


def test_rank_ties_share_rank_and_lost_section():
    rows = [LeaderRow(3, Fraction(1, 2), 1, 2, None, Fraction(1)), LeaderRow(1, Fraction(1), 2, 2, None, None),
            LeaderRow(2, Fraction(1), 2, 2, None, Fraction(1, 2)), LeaderRow(4, Fraction(1, 4), 1, 4, None, None)]
    assert [(r.rank, r.row.user_id) for r in rank(rows)] == [(1, 2), (1, 1), (3, 3), (4, 4)]
    theme = load_library(ROOT / "themes.toml").themes[0]
    text = "\n".join(render_leaderboard(week=W1, theme=theme, eligible=rows, lost_ids=[9, 8], withdrawn=1,
                                        updated_at=None, tz=ZoneInfo("UTC")))
    assert approved.CHALLENGE_NOT_COMPLETED.format(members="<@8>\n<@9>") in text
    assert "Updated" not in text and "withdrew" in text


async def test_finalize_snapshot_and_late_changes(repos, setup_svc):
    e = await join(setup_svc)
    a = acc(repos, setup_svc)
    assert await a.finalize_due(chi(2027, 1, 10, 23, 59)) == 0
    assert await a.finalize_due(chi(2027, 1, 11, 0)) == 1
    assert await a.finalize_due(chi(2027, 1, 11, 1)) == 0  # frozen once
    goal = (await repos.enrollments.goals(e.id))[0]
    from momentum_fleet.domain.checkin import Entry, EntryStatus
    await repos.checkins.publish(enrollment_id=e.id, local_date=MON, required=True, submitted_at=chi(2027, 1, 11, 14),
                                 on_time=False, entries=[Entry(goal.lineage_key, MON, EntryStatus.DONE)],
                                 goal_ids={goal.lineage_key: goal.goal_id})
    _, _, _, late = await a.leaderboard_data(W1, preview=False)
    assert late == 1


# ------------------------------------------------------------------ pauses


async def test_pause_return_reminder_lifecycle(repos, setup_svc):
    pz = PauseService(repos, GUILD)
    pv = await pz.preview(USER, date(2027, 1, 12), date(2027, 1, 20), SUN)
    assert not pv.affected
    p, requests = await pz.confirm(USER, pv, SUN)
    assert requests == []
    key = f"pause_return:{p.id}:2027-01-20"
    item = await repos.outbox.get(key)
    assert item.kind == "pause_return" and item.next_attempt_utc == chi(2027, 1, 20, 9)
    assert item.not_after_utc == chi(2027, 1, 21, 0)  # never sent on a later day
    with pytest.raises(PauseError, match="already have a pause"):
        await pz.preview(USER, date(2027, 1, 12), date(2027, 1, 22), SUN)
    # Editing replaces the reminder
    await pz.change(USER, p.id, await pz.preview(USER, date(2027, 1, 12), date(2027, 1, 22), SUN, editing=p.id), SUN)
    assert (await repos.outbox.get(key)).status == "cancelled"
    assert await pending_keys(repos, "pause_return:") == [f"pause_return:{p.id}:2027-01-22"]
    # Early return cancels it
    assert await pz.resume(USER, SUN) == 1
    assert await pending_keys(repos, "pause_return:") == []
    # Never enrolls anyone
    assert await repos.enrollments.for_member(GUILD, USER) == []


async def test_pause_validation(repos, setup_svc):
    pz = PauseService(repos, GUILD)
    with pytest.raises(PauseError, match="past"):
        await pz.preview(USER, date(2027, 1, 1), date(2027, 1, 5), SUN)
    with pytest.raises(PauseError, match="/setup"):
        await pz.preview(999, date(2027, 1, 5), date(2027, 1, 8), SUN)


async def test_pause_in_joined_week_needs_admin_approval(repos, setup_svc):
    e = await join(setup_svc)
    pz = PauseService(repos, GUILD)
    now = chi(2027, 1, 5, 8)  # Tuesday morning
    pv = await pz.preview(USER, WED, date(2027, 1, 9), now)
    assert [x.id for x in pv.affected] == [e.id] and any("admin approval" in s for s in pv.lines)
    _, requests = await pz.confirm(USER, pv, now)
    assert len(requests) == 1 and await repos.exempt.dates(e.id) == set()
    summary = await pz.decide(requests[0], 7, "approve", now)
    assert "won't count against you" in summary
    assert await repos.exempt.dates(e.id) == {WED, THU, W1.monday + timedelta(days=4)}
    assert (await repos.outbox.get(f"pause_decision:{requests[0]}")).payload["user_id"] == USER
    with pytest.raises(PauseError, match="already handled"):
        await pz.decide(requests[0], 7, "deny", now)
    # Exempt days don't produce strikes
    a = acc(repos, setup_svc)
    await report(repos, e.id, MON, now)
    await report(repos, e.id, TUE, chi(2027, 1, 5, 20))
    assert await a.evaluate_strikes(chi(2027, 1, 9, 12)) == []


async def test_pause_withdraw_week(repos, setup_svc):
    e = await join(setup_svc)
    pz = PauseService(repos, GUILD)
    now = chi(2027, 1, 5, 8)
    _, requests = await pz.confirm(USER, await pz.preview(USER, WED, date(2027, 1, 12), now), now)
    await pz.decide(requests[0], 7, "withdraw", now)
    assert (await repos.enrollments.get(e.id)).status == EnrollmentStatus.WITHDRAWN
    eligible, lost, withdrawn, _ = await acc(repos, setup_svc).leaderboard_data(W1, preview=False)
    assert eligible == [] and lost == [] and withdrawn == 1


async def test_end_pauses_on_return_date(repos, setup_svc):
    pz = PauseService(repos, GUILD)
    p, _ = await pz.confirm(USER, await pz.preview(USER, date(2027, 1, 5), date(2027, 1, 7), SUN), SUN)
    a = acc(repos, setup_svc)
    assert await a.end_pauses(chi(2027, 1, 6, 23)) == 0
    assert await a.end_pauses(chi(2027, 1, 7, 0, 1)) == 1
    assert (await repos.pauses.get(p.id)).status.value == "ended"


# ------------------------------------------------------------------ outages


async def test_outage_holds_deadlines_until_reconciled(repos, setup_svc):
    e = await join(setup_svc)
    a = acc(repos, setup_svc)
    oid = await repos.outages.record(chi(2027, 1, 4, 23), chi(2027, 1, 5, 1))  # Mon's deadline inside
    assert await a.evaluate_strikes(chi(2027, 1, 5, 2)) == []
    assert await a.outage_dates(oid) == {e.id: [MON]}
    assert await a.reconcile(oid, "grace", 7, chi(2027, 1, 5, 15)) == 1
    assert MON in await repos.exempt.dates(e.id)
    assert await a.evaluate_strikes(chi(2027, 1, 5, 16)) == []
    with pytest.raises(ValueError, match="already reviewed"):
        await a.reconcile(oid, "normal", 7, chi(2027, 1, 5, 16))


async def test_outage_normal_rules_escalate_after_review(repos, setup_svc):
    await join(setup_svc)
    a = acc(repos, setup_svc)
    oid = await repos.outages.record(chi(2027, 1, 4, 23), chi(2027, 1, 5, 1))
    assert await a.evaluate_strikes(chi(2027, 1, 5, 2)) == []
    await a.reconcile(oid, "normal", 7, chi(2027, 1, 5, 15))
    out = await a.evaluate_strikes(chi(2027, 1, 5, 16))
    assert len(out) == 1 and "stage 1" in out[0]


# ------------------------------------------------------------------ backups


def test_backup_creates_verifies_and_rotates(tmp_path):
    src = tmp_path / "bot.sqlite3"
    con = sqlite3.connect(src)
    con.execute("CREATE TABLE schema_version (version INTEGER)")
    con.execute("INSERT INTO schema_version VALUES (2)")
    con.commit()
    con.close()
    first = date(2027, 1, 1)
    created = backup.run_backup(src, first)
    assert len(created) == 2 and all(backup.verify(p) for p in created)
    assert backup.run_backup(src, first) == []  # once per day
    for i in range(1, 40):
        backup.run_backup(src, first + timedelta(days=i))
    names = [b.path for b in backup.list_backups(src)]
    assert len([p for p in names if p.parent.name == "daily"]) == backup.DAILY_KEEP
    assert len([p for p in names if p.parent.name == "weekly"]) == backup.WEEKLY_KEEP
    assert not list((tmp_path / "backups").rglob("*.partial"))
    # Restore test: a backup opens and holds the data
    restored = sqlite3.connect(names[-1])
    assert restored.execute("SELECT version FROM schema_version").fetchone() == (2,)
    restored.close()


async def test_reminder_warns_publicly_next_only_after_one_miss(repos, setup_svc):
    from momentum_fleet.texts import messages
    e = await join(setup_svc)
    other = await join(setup_svc, OTHER)
    a = acc(repos, setup_svc)
    await a.queue_daily_reminders(chi(2027, 1, 4, 20))           # Monday: nothing missed yet
    mon = (await repos.outbox.get(f"remind:{GUILD}:{USER}:{W1}:{MON}")).payload["content"]
    assert messages.REMINDER_PUBLIC_NEXT not in mon
    await report(repos, other.id, MON, chi(2027, 1, 5, 9), on_time=False)  # OTHER reports Monday late
    await a.queue_daily_reminders(chi(2027, 1, 5, 20))           # Tuesday 8 PM
    tue = (await repos.outbox.get(f"remind:{GUILD}:{USER}:{W1}:{TUE}")).payload["content"]
    assert tue.endswith(messages.REMINDER_PUBLIC_NEXT) and "daily-check-in-status" in tue
    other_tue = (await repos.outbox.get(f"remind:{GUILD}:{OTHER}:{W1}:{TUE}")).payload["content"]
    assert messages.REMINDER_PUBLIC_NEXT not in other_tue
    assert e.id != other.id


async def test_strong_comebacks_section(repos, setup_svc):
    e = await join(setup_svc)                                       # Mon–Fri
    other = await join(setup_svc, OTHER)
    for d, at in ((TUE, chi(2027, 1, 5, 20)), (WED, chi(2027, 1, 6, 20)), (date(2027, 1, 7), chi(2027, 1, 7, 20)),
                  (date(2027, 1, 8), chi(2027, 1, 8, 20))):
        await report(repos, e.id, d, at)                            # missed Monday, then on time Tue–Fri
        await report(repos, other.id, d, at)
    await report(repos, other.id, MON, chi(2027, 1, 4, 20))         # never missed: not a comeback
    a = acc(repos, setup_svc)
    assert await a.strong_comebacks(W1) == [(USER, 4)]
    theme = load_library(ROOT / "themes.toml").themes[0]
    text = "\n".join(render_leaderboard(week=W1, theme=theme, eligible=[], lost_ids=[USER], withdrawn=0,
                                        updated_at=None, tz=ZoneInfo("UTC"), comebacks=[(USER, 4)]))
    assert text.index("Challenge Not Completed") < text.index("🔥 **Strong Comebacks**")
    assert f"<@{USER}> · on time for the last 4 check-ins" in text


async def test_personal_reminder_time_and_off(repos, setup_svc):
    await join(setup_svc)
    await join(setup_svc, OTHER)
    a = acc(repos, setup_svc)
    await repos.members.set_reminder_time(GUILD, USER, "18:00", SUN)
    await repos.members.set_reminder_time(GUILD, OTHER, "off", SUN)
    assert await a.queue_daily_reminders(chi(2027, 1, 4, 17, 59)) == 0
    assert await a.queue_daily_reminders(chi(2027, 1, 4, 18)) == 1          # USER at 6 PM
    assert await a.queue_daily_reminders(chi(2027, 1, 4, 20)) == 0          # OTHER turned it off
    assert await repos.outbox.get(f"remind:{GUILD}:{OTHER}:{W1}:{MON}") is None
    await repos.members.set_reminder_time(GUILD, OTHER, None, SUN)          # back to the default
    assert await a.queue_daily_reminders(chi(2027, 1, 5, 20)) == 2
