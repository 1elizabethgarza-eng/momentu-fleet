import logging
from datetime import UTC, datetime

import pytest
from conftest import GUILD, NOW

from momentum_fleet.db.repos.guilds import GuildSettings
from momentum_fleet.domain import permissions as perms
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import Mode
from momentum_fleet.domain.goals import WEEKDAYS, habit
from momentum_fleet.logging_setup import RedactFilter
from momentum_fleet.services.admin_svc import AdminService, NotConfiguredError
from momentum_fleet.services.member_svc import MemberService

USER = 42
W1 = WeekId(2027, 1)
SUNDAY_BEFORE_W1 = NOW  # 2027-01-03 09:00 Chicago (ISO week 2026-W53)


async def test_first_setup_applies_to_current_week(repos):
    svc = MemberService(repos)
    res = await svc.set_prefs(GUILD, USER, NOW, timezone="America/Chicago", mode=Mode.PROOF)
    assert res.immediate and res.effective_week == WeekId(2026, 53)
    assert (await svc.current(GUILD, USER, NOW)).timezone == "America/Chicago"


async def test_setup_requires_timezone(repos):
    with pytest.raises(ValueError, match="time zone"):
        await MemberService(repos).set_prefs(GUILD, USER, NOW, mode=Mode.HONOR)


async def test_change_after_enrolling_waits_for_unenrolled_week(repos):
    svc = MemberService(repos)
    await svc.set_prefs(GUILD, USER, NOW, timezone="America/Chicago")
    # Enrolled for this week (2026-W53) and next week (2027-W01): change lands in 2027-W02.
    for week in (WeekId(2026, 53), W1):
        await repos.enrollments.create(guild_id=GUILD, user_id=USER, week=week, timezone="America/Chicago",
                                       mode=Mode.PROOF, active_days=WEEKDAYS, goals=[habit("g", "Gym", WEEKDAYS)],
                                       confirmed_at=NOW, first_allowed=week.monday)
    res = await svc.set_prefs(GUILD, USER, NOW, timezone="Asia/Kolkata")
    assert not res.immediate and res.effective_week == WeekId(2027, 2)
    assert res.mode == Mode.PROOF  # unchanged fields carry over
    assert (await svc.current(GUILD, USER, NOW)).timezone == "America/Chicago"
    later = datetime(2027, 1, 12, 12, 0, tzinfo=UTC)
    assert (await svc.current(GUILD, USER, later)).timezone == "Asia/Kolkata"


async def test_admin_service_audits_changes(repos):
    admin = AdminService(repos)
    with pytest.raises(NotConfiguredError):
        await admin.settings(GUILD)
    await repos.guilds.save(GuildSettings(GUILD), NOW)
    await admin.set_channel(GUILD, 8, "daily_status", 444, NOW, reason="initial")
    await admin.set_setting(GUILD, 8, "announcement_time", "7:30", NOW)
    with pytest.raises(ValueError):
        await admin.set_setting(GUILD, 8, "board_timezone", "IST", NOW)
    with pytest.raises(ValueError):
        await admin.set_setting(GUILD, 8, "dry_run", "false", NOW)  # not editable through configure
    with pytest.raises(ValueError):
        await admin.set_channel(GUILD, 8, "general", 1, NOW)
    s = await admin.settings(GUILD)
    assert s.channels["daily_status"] == 444 and s.announcement_time == "07:30" and s.dry_run is True
    assert await admin.bind_member(GUILD, 8, 1, 500, NOW) is None
    assert await admin.bind_member(GUILD, 8, 2, 500, NOW) == 1
    actions = [a["action"] for a in await repos.audit.recent(GUILD)]
    assert actions == ["bind-member", "bind-member", "configure.setting", "configure.channel"]


def test_admin_rules():
    owner = perms.Actor(1, frozenset(), is_guild_owner=True)
    role_admin = perms.Actor(2, frozenset({77}))
    member = perms.Actor(3, frozenset({5}))
    assert perms.is_admin(owner, [], [])
    assert perms.is_admin(role_admin, [77], [])
    assert perms.is_admin(member, [], [3])
    assert not perms.is_admin(member, [77], [9])
    assert perms.can_act_for(member, 3) and not perms.can_act_for(member, 2)


def test_required_permissions():
    assert perms.missing("personal", {"view_channel", "send_messages"}) == [
        "attach_files", "embed_links", "pin_messages", "read_message_history"]
    assert perms.missing("daily_status", perms.BASE) == []
    assert all("manage_roles" not in p for p in perms.REQUIRED.values())
    # Manage Channels only on the My Goals category, to create new members' channels (owner decision 2026-12-06)
    assert [k for k, p in perms.REQUIRED.items() if "manage_channels" in p] == ["my_goals_category", "inactive_category",
                                                                                    "pause_category"]


def test_log_redaction():
    f = RedactFilter(("my-secret-token",))
    fake_token = "M" + "A" * 25 + ".Gabcde." + "x" * 30
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "token %s / %s / %s", (
        "my-secret-token", fake_token, "https://cdn.discordapp.com/attachments/1/2/photo.jpg"), None)
    f.filter(rec)
    msg = rec.getMessage()
    assert "my-secret-token" not in msg and fake_token not in msg and "photo.jpg" not in msg
