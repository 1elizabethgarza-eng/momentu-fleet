import asyncio
from datetime import date, timedelta
from decimal import Decimal

import pytest
from conftest import GUILD, NOW

from momentum_fleet.db.connection import Database, load_migrations
from momentum_fleet.db.repos.common import ConflictError
from momentum_fleet.db.repos.enrollments import AlreadyEnrolledError
from momentum_fleet.db.repos.guilds import GuildSettings
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.domain.enrollment import EnrollmentStatus, Mode
from momentum_fleet.domain.goals import WEEKDAYS, flexible, habit, numeric
from momentum_fleet.domain.pause import PausePlan, PauseStatus

W1 = WeekId(2027, 1)
USER = 42


def sample_goals():
    return [
        habit("gym", "Gym", WEEKDAYS, emoji="🏋", group="Morning Routine", sort=0),
        flexible("read", "Reading", 3, sort=1),
        numeric("pages", "Book pages", 300, "pages", group="Night Routine", sort=2),
    ]


async def enroll(repos, user=USER, week=W1, goals=None):
    await repos.members.ensure(GUILD, user, NOW)
    return await repos.enrollments.create(
        guild_id=GUILD, user_id=user, week=week, timezone="America/Chicago", mode=Mode.PROOF,
        active_days=WEEKDAYS, goals=goals or sample_goals(), confirmed_at=NOW, first_allowed=week.monday,
    )


# ------------------------------------------------------------------ connection & migrations


async def test_migrations_apply_once(tmp_path):
    path = tmp_path / "m.sqlite3"
    db = await Database.open(path)
    latest = len(load_migrations())
    assert await db.schema_version() == latest
    await db.close()
    db = await Database.open(path)  # reopening does not re-apply
    assert await db.schema_version() == latest
    row = await db.fetchone("PRAGMA journal_mode")
    assert row[0].lower() == "wal"
    row = await db.fetchone("PRAGMA foreign_keys")
    assert row[0] == 1
    await db.close()


async def test_transaction_rolls_back_on_error(db):
    with pytest.raises(RuntimeError):
        async with db.transaction():
            await db.execute("INSERT INTO heartbeat (id, started_at, last_tick_at) VALUES (1, 'a', 'b')")
            raise RuntimeError("boom")
    assert await db.fetchone("SELECT * FROM heartbeat") is None


# ------------------------------------------------------------------ guild config


async def test_guild_seed_only_once(repos):
    s = GuildSettings(GUILD, channels={"main_board": 11, "daily_status": 12}, admin_role_ids={7}, admin_user_ids={8})
    assert await repos.guilds.ensure_seeded(s, NOW)
    loaded = await repos.guilds.get(GUILD)
    assert loaded.channels == {"main_board": 11, "daily_status": 12}
    assert loaded.admin_role_ids == {7} and loaded.admin_user_ids == {8}
    assert loaded.dry_run is True
    assert "read_rules" in loaded.missing_channels()

    changed = GuildSettings(GUILD, board_timezone="Europe/London")
    assert not await repos.guilds.ensure_seeded(changed, NOW)  # DB wins after first start
    assert (await repos.guilds.get(GUILD)).board_timezone == "America/Chicago"


async def test_retired_mindset_channel_is_skipped_and_dropped_on_save(repos, db):
    """Owner 2026-12-12: the server's channel map still has mindset_reset; loading skips it, saving drops it."""
    await repos.guilds.ensure_seeded(GuildSettings(GUILD, channels={"main_board": 11}), NOW)
    await db.execute("INSERT INTO channel_map (guild_id, channel_key, channel_id) VALUES (?, 'mindset_reset', 99)",
                     (GUILD,))
    s = await repos.guilds.get(GUILD)
    assert s.channels == {"main_board": 11}
    await repos.guilds.save(s, NOW)
    assert await db.fetchone("SELECT 1 FROM channel_map WHERE channel_key = 'mindset_reset'") is None


async def test_guild_rejects_unknown_channel_key(repos):
    with pytest.raises(ValueError):
        await repos.guilds.save(GuildSettings(GUILD, channels={"general": 1}), NOW)


# ------------------------------------------------------------------ members


async def test_bind_channel_moves_between_members(repos):
    assert await repos.members.bind_channel(GUILD, 1, 500, NOW) is None
    previous = await repos.members.bind_channel(GUILD, 2, 500, NOW)
    assert previous is not None and previous.user_id == 1
    assert (await repos.members.get(GUILD, 1)).personal_channel_id is None
    assert (await repos.members.by_channel(GUILD, 500)).user_id == 2


async def test_prefs_take_effect_from_week(repos):
    await repos.members.set_prefs(GUILD, USER, "America/Chicago", Mode.PROOF, W1, NOW)
    await repos.members.set_prefs(GUILD, USER, "Asia/Kolkata", Mode.HONOR, W1.next().next(), NOW)
    assert (await repos.members.prefs_for(GUILD, USER, W1.prev())) is None
    assert (await repos.members.prefs_for(GUILD, USER, W1)).timezone == "America/Chicago"
    assert (await repos.members.prefs_for(GUILD, USER, W1.next())).timezone == "America/Chicago"
    later = await repos.members.prefs_for(GUILD, USER, W1.next().next())
    assert later.timezone == "Asia/Kolkata" and later.mode == Mode.HONOR
    assert len(await repos.members.pending_prefs(GUILD, USER, W1)) == 1


async def test_prefs_reject_bad_timezone(repos):
    with pytest.raises(ValueError):
        await repos.members.set_prefs(GUILD, USER, "CST", Mode.PROOF, W1, NOW)


async def test_prefs_order_across_year_boundary(repos):
    await repos.members.set_prefs(GUILD, USER, "Europe/London", Mode.PROOF, WeekId(2026, 53), NOW)
    await repos.members.set_prefs(GUILD, USER, "Pacific/Auckland", Mode.PROOF, WeekId(2027, 1), NOW)
    assert (await repos.members.prefs_for(GUILD, USER, WeekId(2027, 2))).timezone == "Pacific/Auckland"
    assert (await repos.members.prefs_for(GUILD, USER, WeekId(2026, 53))).timezone == "Europe/London"


# ------------------------------------------------------------------ enrollment & goals


async def test_enrollment_round_trips_goals(repos):
    e = await enroll(repos)
    assert e.status == EnrollmentStatus.ENROLLED and e.active_days == WEEKDAYS
    goals = await repos.enrollments.goals(e.id)
    assert [g.lineage_key for g in goals] == ["gym", "read", "pages"]
    assert goals[0].group == "Morning Routine" and goals[0].emoji == "🏋"
    assert goals[2].target == Decimal(300) and goals[2].unit == "pages"
    assert all(g.goal_id for g in goals)


async def test_one_enrollment_per_member_week(repos):
    await enroll(repos)
    with pytest.raises(AlreadyEnrolledError):
        await enroll(repos)
    assert (await enroll(repos, week=W1.next())).week == W1.next()


async def test_latest_before_supports_repeat_last_week(repos):
    await enroll(repos, week=WeekId(2026, 52))
    await enroll(repos, week=WeekId(2026, 53))
    prev = await repos.enrollments.latest_before(GUILD, USER, W1)
    assert prev.week == WeekId(2026, 53)


async def test_goal_edit_freezes_after_logging(repos):
    e = await enroll(repos)
    await repos.enrollments.replace_goals(e.id, sample_goals()[:2], e.version, NOW)
    assert len(await repos.enrollments.goals(e.id)) == 2
    with pytest.raises(ConflictError):  # stale version
        await repos.enrollments.replace_goals(e.id, sample_goals(), e.version, NOW)
    goals = await repos.enrollments.goals(e.id)
    ids = {g.lineage_key: g.goal_id for g in goals}
    await repos.checkins.publish(enrollment_id=e.id, local_date=W1.monday, required=True, submitted_at=NOW,
                                 on_time=True, entries=[Entry("gym", W1.monday, EntryStatus.DONE, Decimal(1))], goal_ids=ids)
    fresh = await repos.enrollments.get(e.id)
    with pytest.raises(ConflictError):
        await repos.enrollments.replace_goals(e.id, sample_goals(), fresh.version, NOW)


async def test_lost_is_irrevocable(repos):
    e = await enroll(repos)
    await repos.enrollments.set_status(e.id, EnrollmentStatus.LOST, e.version, NOW)
    lost = await repos.enrollments.get(e.id)
    assert lost.status == EnrollmentStatus.LOST and lost.lost_at == NOW
    with pytest.raises(ConflictError):
        await repos.enrollments.set_status(e.id, EnrollmentStatus.ENROLLED, lost.version, NOW)


async def test_concurrent_status_change_one_wins(repos):
    e = await enroll(repos)
    results = await asyncio.gather(
        repos.enrollments.set_status(e.id, EnrollmentStatus.LOST, e.version, NOW),
        repos.enrollments.set_status(e.id, EnrollmentStatus.WITHDRAWN, e.version, NOW),
        return_exceptions=True,
    )
    assert sum(isinstance(r, ConflictError) for r in results) == 1


# ------------------------------------------------------------------ check-ins


async def test_publish_upserts_and_keeps_first_punctuality(repos):
    e = await enroll(repos)
    ids = {g.lineage_key: g.goal_id for g in await repos.enrollments.goals(e.id)}
    mon = W1.monday
    r1, created = await repos.checkins.publish(
        enrollment_id=e.id, local_date=mon, required=True, submitted_at=NOW, on_time=True,
        entries=[Entry("pages", mon, EntryStatus.DONE, Decimal(50))], goal_ids=ids)
    assert created and r1.on_time and r1.version == 1
    later = NOW + timedelta(days=2)
    r2, created = await repos.checkins.publish(
        enrollment_id=e.id, local_date=mon, required=True, submitted_at=later, on_time=False,
        entries=[Entry("pages", mon, EntryStatus.DONE, Decimal(70))], goal_ids=ids)
    assert not created and r2.on_time and r2.first_valid_submitted_at == NOW and r2.version == 2
    entries = await repos.checkins.entries(e.id)
    assert entries == [Entry("pages", mon, EntryStatus.DONE, Decimal(70))]  # 50 -> 70 replaces, never adds


async def test_publish_rejects_entry_for_other_date(repos):
    e = await enroll(repos)
    ids = {g.lineage_key: g.goal_id for g in await repos.enrollments.goals(e.id)}
    with pytest.raises(ValueError):
        await repos.checkins.publish(enrollment_id=e.id, local_date=W1.monday, required=True, submitted_at=NOW,
                                     on_time=True, entries=[Entry("gym", W1.monday + timedelta(1), EntryStatus.DONE)],
                                     goal_ids=ids)
    assert await repos.checkins.reports(e.id) == []  # rolled back


# ------------------------------------------------------------------ outbox


async def test_outbox_dedupes_and_delivers_once(repos):
    key = "warn:1000:42:2027-W01:2027-01-05:1"
    assert await repos.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=GUILD, payload={"a": 1}, due=NOW, now=NOW)
    assert not await repos.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=GUILD, payload={"a": 2}, due=NOW, now=NOW)
    due = await repos.outbox.claim_due(NOW)
    assert [i.dedupe_key for i in due] == [key] and due[0].payload == {"a": 1}
    await repos.outbox.mark_sent(due[0].id, NOW, message_id=99)
    assert await repos.outbox.claim_due(NOW + timedelta(hours=1)) == []
    assert not await repos.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=GUILD, payload={}, due=NOW, now=NOW)


async def test_outbox_retry_backoff_then_fail(repos):
    await repos.outbox.enqueue(dedupe_key="k", kind="dm", guild_id=GUILD, payload={}, due=NOW, now=NOW)
    item = (await repos.outbox.claim_due(NOW))[0]
    assert await repos.outbox.mark_retry(item.id, NOW, "timeout") == "pending"
    assert await repos.outbox.claim_due(NOW) == []
    assert len(await repos.outbox.claim_due(NOW + timedelta(seconds=30))) == 1
    for _ in range(4):
        status = await repos.outbox.mark_retry(item.id, NOW, "timeout")
    assert status == "failed"
    assert [i.dedupe_key for i in await repos.outbox.by_status(GUILD, "failed")] == ["k"]


async def test_outbox_expires_after_not_after(repos):
    await repos.outbox.enqueue(dedupe_key="pause_return:1:2027-01-10", kind="dm", guild_id=GUILD, payload={},
                               due=NOW, now=NOW, not_after=NOW + timedelta(hours=15))
    assert await repos.outbox.claim_due(NOW + timedelta(days=1)) == []
    assert (await repos.outbox.get("pause_return:1:2027-01-10")).status == "expired"


async def test_outbox_cancel_prefix(repos):
    for k in ("pause_return:7:2027-01-10", "pause_return:7:2027-01-12", "pause_return:8:2027-01-10"):
        await repos.outbox.enqueue(dedupe_key=k, kind="dm", guild_id=GUILD, payload={}, due=NOW, now=NOW)
    assert await repos.outbox.cancel_prefix("pause_return:7:", NOW) == 2
    assert [i.dedupe_key for i in await repos.outbox.claim_due(NOW)] == ["pause_return:8:2027-01-10"]


# ------------------------------------------------------------------ drafts, pauses, audit, heartbeat


async def test_drafts_save_load_purge(repos):
    await repos.drafts.save(GUILD, USER, "weekly_setup", str(W1), {"goals": [1]}, NOW)
    await repos.drafts.save(GUILD, USER, "weekly_setup", str(W1), {"goals": [1, 2]}, NOW)
    assert await repos.drafts.load(GUILD, USER, "weekly_setup", str(W1)) == {"goals": [1, 2]}
    assert await repos.drafts.purge_older_than(NOW + timedelta(days=29)) == 0
    assert await repos.drafts.purge_older_than(NOW + timedelta(days=31)) == 1
    assert await repos.drafts.load(GUILD, USER, "weekly_setup", str(W1)) is None


async def test_pause_lifecycle(repos):
    await repos.members.ensure(GUILD, USER, NOW)
    p = await repos.pauses.create(GUILD, USER, PausePlan(date(2027, 1, 11), date(2027, 1, 18)), NOW)
    assert (await repos.pauses.covering(GUILD, USER, date(2027, 1, 17))).id == p.id
    assert await repos.pauses.covering(GUILD, USER, date(2027, 1, 18)) is None  # return date is not paused
    await repos.pauses.update_plan(p.id, PausePlan(date(2027, 1, 11), date(2027, 1, 14)), NOW)
    assert await repos.pauses.covering(GUILD, USER, date(2027, 1, 15)) is None
    await repos.pauses.set_status(p.id, PauseStatus.CANCELLED, NOW)
    assert await repos.pauses.scheduled_for(GUILD, USER) == []


async def test_audit_and_heartbeat(repos):
    await repos.audit.record(guild_id=GUILD, actor_id=8, action="bind-member", target="42", reason="setup",
                             before=None, after={"channel": 500}, now=NOW)
    rows = await repos.audit.recent(GUILD)
    assert rows[0]["action"] == "bind-member" and '"channel": 500' in rows[0]["after_json"]
    assert await repos.heartbeat.start(NOW) is None
    await repos.heartbeat.tick(NOW + timedelta(minutes=1))
    assert await repos.heartbeat.start(NOW + timedelta(hours=1)) == NOW + timedelta(minutes=1)
