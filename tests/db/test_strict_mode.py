"""Strict mode: opt-in per week in Weekly Setup; one missed required check-in ends that week's challenge."""

from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from conftest import GUILD

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import EnrollmentStatus, Mode
from momentum_fleet.domain.goals import WEEKDAYS, habit
from momentum_fleet.domain.themes import load_library
from momentum_fleet.render.leaderboard import LeaderRow, render_leaderboard
from momentum_fleet.render.status_board import BoardRow, BoardStatus, render_board
from momentum_fleet.services.accountability_svc import AccountabilityService
from momentum_fleet.services.enrollment_svc import EnrollmentService
from momentum_fleet.texts import approved, messages

ROOT = Path(__file__).resolve().parents[2]
USER, OTHER = 42, 43
W1 = WeekId(2027, 1)
SUN = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)  # Sunday 09:00 Chicago
MON, TUE = W1.monday, W1.monday + timedelta(days=1)


def chi(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)


@pytest.fixture
async def svc(repos):
    for u in (USER, OTHER):
        await repos.members.set_prefs(GUILD, u, "America/Chicago", Mode.HONOR, WeekId(2026, 53), SUN)
        await repos.members.bind_channel(GUILD, u, 500 + u, SUN)
    return EnrollmentService(repos, load_library(ROOT / "themes.toml"))


async def join(svc, user=USER, strict=False, now=SUN):
    ctx = await svc.context(GUILD, user, now)
    draft = await svc.start_fresh(ctx, now)
    draft = await svc.add_goal(ctx, draft, habit("", "Gym", WEEKDAYS), now)
    draft = await svc.set_strict(ctx, draft, strict, now)
    return await svc.confirm(ctx, draft, now)


async def test_strict_choice_survives_draft_reload_and_is_stored(repos, svc):
    ctx = await svc.context(GUILD, USER, SUN)
    draft = await svc.start_fresh(ctx, SUN)
    await svc.set_strict(ctx, draft, True, SUN)
    assert (await svc.load(ctx)).strict is True  # survives restarts / expired messages
    e = await join(svc, strict=True)
    assert e.strict and (await repos.enrollments.get(e.id)).strict
    assert not (await join(svc, OTHER)).strict


async def test_edit_keeps_or_changes_strict_while_editable(repos, svc):
    e = await join(svc, strict=True)
    ctx = await svc.context(GUILD, USER, SUN)
    draft = await svc.edit_existing(ctx, SUN)
    assert draft.strict is True
    await svc.set_strict(ctx, draft, False, SUN)
    assert not (await svc.confirm(ctx, draft, SUN)).strict
    assert (await repos.enrollments.get(e.id)).version > e.version


async def test_repeat_last_week_does_not_copy_strict(repos, svc):
    await join(svc, strict=True)
    sun2 = SUN + timedelta(weeks=1)
    ctx = await svc.context(GUILD, USER, sun2)
    assert ctx.week == W1.next()
    assert (await svc.repeat_last_week(ctx, sun2)).strict is False


async def test_strict_member_loses_at_first_missed_deadline(repos, svc):
    strict_e = await join(svc, strict=True)
    normal_e = await join(svc, OTHER)
    a = AccountabilityService(repos, svc, GUILD, False)
    assert await a.evaluate_strikes(chi(2027, 1, 4, 23, 59)) == []
    out = await a.evaluate_strikes(chi(2027, 1, 5, 0))
    assert sorted(x.split(" · ")[0] for x in out) == ["stage 1", "stage 3"]
    assert (await repos.enrollments.get(strict_e.id)).status == EnrollmentStatus.LOST
    assert (await repos.enrollments.get(normal_e.id)).status == EnrollmentStatus.ENROLLED
    lost = await repos.outbox.get(f"strike:{GUILD}:{USER}:{W1}:{MON}:3")
    assert lost.kind == "post" and lost.payload["content"] == (
        messages.STRICT_CHALLENGE_LOST.format(member=f"<@{USER}>") + "\n\n" + messages.COMEBACK_LINE)
    assert await repos.outbox.get(f"strike:{GUILD}:{USER}:{W1}:{MON}:1") is None  # no warning first
    assert await a.evaluate_strikes(chi(2027, 1, 6, 0)) == ["stage 2 · <@43> · 2027-W01 · Tue, Jan 5"]


async def test_strict_dry_run_records_loss_without_changing_status(repos, svc):
    e = await join(svc, strict=True)
    dry = AccountabilityService(repos, svc, GUILD, True)
    assert await dry.evaluate_strikes(chi(2027, 1, 5, 0)) == ["DRY_RUN stage 3 · <@42> · 2027-W01 · Mon, Jan 4"]
    assert (await repos.enrollments.get(e.id)).status == EnrollmentStatus.ENROLLED
    assert await dry.evaluate_strikes(chi(2027, 1, 6, 0)) == []  # dry-run loss still ends escalation


async def test_strict_member_who_reports_on_time_is_safe(repos, svc):
    e = await join(svc, strict=True)
    await repos.checkins.publish(enrollment_id=e.id, local_date=MON, required=True, submitted_at=chi(2027, 1, 4, 23),
                                 on_time=True, entries=[], goal_ids={})
    a = AccountabilityService(repos, svc, GUILD, False)
    assert await a.evaluate_strikes(chi(2027, 1, 5, 0)) == []
    rows = await a.board_rows(MON, chi(2027, 1, 5, 0))
    assert rows[0].strict and rows[0].status == BoardStatus.CHECKED_IN


def test_badges_on_board_and_leaderboard():
    text = "\n".join(render_board(MON, [BoardRow(USER, BoardStatus.PENDING, strict=True),
                                        BoardRow(OTHER, BoardStatus.PENDING)], board_tz_label="America/Chicago"))
    assert f"<@{USER}> ⚔️" in text and f"<@{OTHER}> ⚔️" not in text and "Strict mode" not in text  # no legend
    plain = "\n".join(render_board(MON, [BoardRow(OTHER, BoardStatus.PENDING)], board_tz_label="America/Chicago"))
    assert "⚔️" not in plain
    theme = load_library(ROOT / "themes.toml").themes[0]
    rows = [LeaderRow(USER, Fraction(1), 5, 5, Fraction(1), Fraction(1), strict=True),
            LeaderRow(OTHER, Fraction(1, 2), 2, 4, Fraction(1), None)]
    lb = "\n".join(render_leaderboard(week=W1, theme=theme, eligible=rows, lost_ids=[], withdrawn=0,
                                      updated_at=None, tz=ZoneInfo("UTC")))
    assert f"<@{USER}> ⚔️ ·" in lb and f"⚔️ Completed Strict mode: <@{USER}>" in lb and f"<@{OTHER}> ⚔️" not in lb


def test_strict_loss_text_keeps_the_approved_closing():
    closing = approved.CHALLENGE_LOST.split("\n\n", 2)[2]
    assert messages.STRICT_CHALLENGE_LOST.endswith(closing)


async def test_monday_strict_reminder_once_for_strict_members_only(repos, svc):
    await join(svc, strict=True)
    await join(svc, OTHER)
    a = AccountabilityService(repos, svc, GUILD, True)  # private reminders are sent even in DRY_RUN
    assert await a.queue_strict_reminders(chi(2027, 1, 4, 8, 59)) == 0
    assert await a.queue_strict_reminders(chi(2027, 1, 4, 9)) == 1
    assert await a.queue_strict_reminders(chi(2027, 1, 4, 15)) == 0  # deduped
    item = await repos.outbox.get(f"strictremind:{GUILD}:{USER}:{W1}")
    assert item.kind == "dm" and item.payload["user_id"] == USER
    assert "STRICT MODE IS ON" in item.payload["content"] and "Mon, Jan 4 · 11:59 PM" in item.payload["content"]
    assert item.not_after_utc == chi(2027, 1, 5, 0)
    assert await repos.outbox.get(f"strictremind:{GUILD}:{OTHER}:{W1}") is None


async def test_strict_turned_on_monday_morning_still_reminded(repos, svc):
    mon_8am = chi(2027, 1, 4, 8)
    e = await join(svc, now=mon_8am)
    a = AccountabilityService(repos, svc, GUILD, False)
    assert await a.queue_strict_reminders(chi(2027, 1, 4, 9)) == 0
    ctx = await svc.context(GUILD, USER, chi(2027, 1, 4, 10))
    draft = await svc.edit_existing(ctx, chi(2027, 1, 4, 10))
    await svc.set_strict(ctx, draft, True, chi(2027, 1, 4, 10))
    assert (await svc.confirm(ctx, draft, chi(2027, 1, 4, 10))).strict
    assert await a.queue_strict_reminders(chi(2027, 1, 4, 10, 1)) == 1
    assert e.id == (await repos.enrollments.for_member_week(GUILD, USER, W1)).id
    assert await a.queue_strict_reminders(chi(2027, 1, 5, 0)) == 0  # window over
