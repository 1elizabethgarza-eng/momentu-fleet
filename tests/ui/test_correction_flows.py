"""/admin correct-report: preview, confirm, audit, member DM, and technical-error reinstatement."""

from types import SimpleNamespace

import pytest
from test_flows import PERSONAL, USER, W1, FakeInteraction, enroll_via_ui, ids, press
from test_phase3_flows import chi, make_bot, report

from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.domain.enrollment import EnrollmentStatus

ADMIN = 1  # guild owner in the fake transport
MON, TUE, WED, THU, FRI = (W1.monday.replace(day=d) for d in (4, 5, 6, 7, 8))


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    yield b
    await b.db.close()


def choice(value):
    return SimpleNamespace(value=value)


async def correct(bot, day, action, reason="Technical issue confirmed", goal="", result=None, amount="", user=ADMIN):
    cmd = bot.tree.get_command("admin", guild=bot.guild_obj).get_command("correct-report")
    i = FakeInteraction(user=user)
    await cmd.callback(i, SimpleNamespace(id=USER), day, choice(action), reason, goal,
                       choice(result) if result else None, amount)
    return i


def token(i):
    oks = [x for x in ids(i.view()) if x.startswith("mf:cr:ok:")]
    assert oks, i.last()
    return oks[0].split(":")[-1]


async def goal_key(bot, eid, title):
    return next(g.lineage_key for g in await bot.repos.enrollments.goals(eid) if g.title == title)


async def test_set_result_creates_late_report_audits_and_tells_member(bot):
    eid = await enroll_via_ui(bot)
    bot.clock.set(chi(2027, 1, 5, 10))
    pages = await goal_key(bot, eid, "Book pages")
    i = await correct(bot, "2027-01-04", "set", "Photo was valid, bot rejected it", goal=pages, result="done",
                      amount="50")
    text = i.last()
    assert "Before: Book pages: not reported" in text and "After: **Book pages: Done +50 pages**" in text
    assert "counted as **late**" in text
    assert "Only Momentum Crew admins" in (await press(bot, f"mf:cr:ok:{token(i)}")).last()
    c = await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)
    assert "Correction saved and audited" in c.last()
    entries = await bot.repos.checkins.entries(eid)
    assert [(x.goal_key, x.day, x.status, x.amount) for x in entries] == [(pages, MON, EntryStatus.DONE, 50)]
    rep = await bot.repos.checkins.report_for(eid, MON)
    assert rep is not None and not rep.on_time
    told = [m.content for m in bot.channels[PERSONAL].messages.values() if "An admin corrected" in (m.content or "")]
    assert told and "Photo was valid" in told[-1] and not bot.fake_users[USER].dms   # in their channel, no DM
    audit = await bot.db.fetchone("SELECT * FROM audit_log WHERE action = 'correct-report.set'")
    assert audit["actor_id"] == ADMIN and audit["reason"] == "Photo was valid, bot rejected it"
    # no extra "Late" line (owner 2026-12-20: less bot text): the goals card shows the corrected day
    assert not any("· Late ·" in (m.content or "") for m in bot.channels[PERSONAL].messages.values())
    (card,) = [m for m in bot.channels[PERSONAL].messages.values() if m.embed is not None and m.pinned]
    assert card.edits and "50/300" in card.embed.description
    # the confirmation can't be replayed
    assert "already applied" in (await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)).last()


async def test_validation_messages(bot):
    eid = await enroll_via_ui(bot)
    bot.clock.set(chi(2027, 1, 5, 10))
    gym = await goal_key(bot, eid, "Gym")
    assert "short reason" in (await correct(bot, "2027-01-04", "on_time", reason="x")).last()
    assert "hasn't happened yet" in (await correct(bot, "2027-01-07", "excuse")).last()
    assert "isn't enrolled" in (await correct(bot, "2027-01-20", "excuse")).last()
    assert "Use a date like" in (await correct(bot, "Jan 4", "excuse")).last()
    assert "can't be moved" in (await correct(bot, "2027-01-04", "set", goal=gym, result="skip")).last()
    assert "Choose one of the member's goals" in (await correct(bot, "2027-01-04", "set", goal="nope",
                                                                result="done")).last()
    assert "no check-in" in (await correct(bot, "2027-01-04", "on_time")).last()


async def test_remove_and_on_time(bot):
    eid = await enroll_via_ui(bot)
    gym = await goal_key(bot, eid, "Gym")
    goals = {g.lineage_key: g.goal_id for g in await bot.repos.enrollments.goals(eid)}
    await bot.repos.checkins.publish(enrollment_id=eid, local_date=MON, required=True,
                                     submitted_at=chi(2027, 1, 5, 13), on_time=False,
                                     entries=[Entry(gym, MON, EntryStatus.DONE, 1)], goal_ids=goals)
    bot.clock.set(chi(2027, 1, 5, 14))
    i = await correct(bot, "2027-01-04", "remove", "Duplicate claim, member agreed", goal=gym)
    await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)
    assert await bot.repos.checkins.entries(eid) == []
    assert await bot.repos.checkins.report_for(eid, MON) is not None  # presence stays
    i = await correct(bot, "2027-01-04", "on_time", "Discord outage at 11:50")
    assert "late" in i.last() and "technical error" in i.last()
    await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)
    assert (await bot.repos.checkins.report_for(eid, MON)).on_time
    assert "already on time" in (await correct(bot, "2027-01-04", "on_time")).last()


async def test_cancel_and_stale_preview(bot):
    eid = await enroll_via_ui(bot)
    bot.clock.set(chi(2027, 1, 5, 10))
    gym = await goal_key(bot, eid, "Gym")
    i = await correct(bot, "2027-01-04", "set", goal=gym, result="done")
    assert "Nothing changed" in (await press(bot, f"mf:cr:x:{token(i)}", user=ADMIN)).last()
    i = await correct(bot, "2027-01-04", "set", goal=gym, result="done")
    await report(bot, eid, MON, chi(2027, 1, 5, 10, 1))  # member reports meanwhile (no Gym entry yet)
    goals = {g.lineage_key: g.goal_id for g in await bot.repos.enrollments.goals(eid)}
    await bot.repos.checkins.publish(enrollment_id=eid, local_date=MON, required=True,
                                     submitted_at=chi(2027, 1, 5, 10, 2), on_time=True,
                                     entries=[Entry(gym, MON, EntryStatus.MISSED)], goal_ids=goals)
    assert "changed since the preview" in (await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)).last()


async def lose_week(bot):
    eid = await enroll_via_ui(bot)
    for day in (5, 6, 7):
        bot.clock.set(chi(2027, 1, day, 12))
        await bot.worker.tick()
    assert (await bot.repos.enrollments.get(eid)).status == EnrollmentStatus.LOST
    return eid


async def test_excuse_breaking_the_run_reinstates(bot):
    eid = await lose_week(bot)
    bot.clock.set(chi(2027, 1, 7, 13))
    i = await correct(bot, "2027-01-05", "excuse", "Bot was down on Tuesday")
    assert "reinstated" in i.last()
    c = await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)
    assert "Challenge week reinstated" in c.last()
    assert (await bot.repos.enrollments.get(eid)).status == EnrollmentStatus.ENROLLED
    assert TUE in await bot.repos.exempt.dates(eid)
    bot.clock.set(chi(2027, 1, 7, 13, 5))
    await bot.worker.tick()
    assert (await bot.repos.enrollments.get(eid)).status == EnrollmentStatus.ENROLLED  # not re-lost


async def test_excuse_outside_the_run_does_not_reinstate(bot):
    eid = await lose_week(bot)
    await report(bot, eid, THU, chi(2027, 1, 8, 9))  # a later report never reinstates
    bot.clock.set(chi(2027, 1, 9, 10))
    i = await correct(bot, "2027-01-08", "excuse", "Bot was down on Friday")
    await press(bot, f"mf:cr:ok:{token(i)}", user=ADMIN)
    assert (await bot.repos.enrollments.get(eid)).status == EnrollmentStatus.LOST
