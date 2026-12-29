"""Phase 3 through the scheduler worker and router with a fake Discord transport (no network)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from test_flows import GUILD, PERSONAL, ROOT, SETUP_CH, USER, W1, FakeChannel, FakeInteraction, enroll_via_ui, ids, press

from momentum_fleet.bot import OUTAGE_THRESHOLD, MomentumBot
from momentum_fleet.clock import FakeClock
from momentum_fleet.config import AppConfig
from momentum_fleet.db.connection import Database
from momentum_fleet.db.repos import Repos
from momentum_fleet.db.repos.guilds import GuildSettings
from momentum_fleet.db.repos.quick_cards import QuickGoal
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import Mode
from momentum_fleet.services.admin_svc import AdminService
from momentum_fleet.services.member_svc import MemberService
from momentum_fleet.ui.router import dispatch

STATUS_CH, BOARD_CH = 700, 800
SUN_9AM = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)


def chi(y, m, d, hh, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)


class MentionChannel(FakeChannel):
    async def send(self, content=None, *, embed=None, embeds=None, view=None, allowed_mentions=None, silent=False,
                   files=None):
        m = await super().send(content, embed=embed, embeds=embeds, view=view, allowed_mentions=allowed_mentions,
                               silent=silent, files=files)
        m.allowed_mentions = allowed_mentions
        return m


class FakeUser:
    def __init__(self, uid):
        self.id, self.dms = uid, []

    async def send(self, content=None, *, view=None, allowed_mentions=None):
        msg = SimpleNamespace(id=90_000 + len(self.dms), content=content, view=view)
        self.dms.append(msg)
        return msg


async def make_bot(tmp_path, dry_run: bool, extra_channels: dict[str, int] | None = None) -> MomentumBot:
    channels = {"new_week_goals": SETUP_CH, "daily_status": STATUS_CH, "weekly_leaderboard": BOARD_CH,
                **(extra_channels or {})}
    cfg = AppConfig("unused", "test", tmp_path / "p3.sqlite3", dry_run, GuildSettings(GUILD, channels=channels),
                    themes_path=ROOT / "themes.toml")
    b = MomentumBot(cfg, FakeClock(SUN_9AM))
    b.db = await Database.open(cfg.db_path)
    b.repos = Repos.of(b.db)
    b.members_svc = MemberService(b.repos)
    b.admin_svc = AdminService(b.repos)
    await b.repos.guilds.ensure_seeded(cfg.guild, SUN_9AM)
    b.wire_services()
    b.register_ui()
    b.channels = {PERSONAL: FakeChannel(PERSONAL, "ana-goals"), SETUP_CH: FakeChannel(SETUP_CH, "new-week-goals"),
                  STATUS_CH: MentionChannel(STATUS_CH, "daily-status"), BOARD_CH: FakeChannel(BOARD_CH, "leaderboard"),
                  **{cid: FakeChannel(cid, key) for key, cid in (extra_channels or {}).items()}}
    b.get_channel = b.channels.get
    b.fake_users = {USER: FakeUser(USER)}
    b.get_user = b.fake_users.get
    await b.repos.members.set_prefs(GUILD, USER, "America/Chicago", Mode.HONOR, WeekId(2026, 53), SUN_9AM)
    await b.repos.members.bind_channel(GUILD, USER, PERSONAL, SUN_9AM)
    return b


@pytest.fixture
async def live(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    yield b
    await b.db.close()


@pytest.fixture
async def dry(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    yield b
    await b.db.close()


async def tick_at(bot, when):
    bot.clock.set(when)
    await bot.worker.tick()


def leaderboards(bot):
    """weekly-leaderboard posts other than the Sunday Who's In list."""
    return [m for m in posts(bot, BOARD_CH) if not (m.content or "").startswith("🤝 **WHO'S IN")]


def dms(bot):
    return [m.content for m in bot.fake_users[USER].dms]


def posts(bot, cid):
    return list(bot.channels[cid].messages.values())


def mine(bot, text):
    """Messages in the member's own goals channel containing ``text``."""
    return [m for m in posts(bot, PERSONAL) if m.content and text in m.content]


async def report(bot, eid, d, at, on_time=True):
    await bot.repos.checkins.publish(enrollment_id=eid, local_date=d, required=True, submitted_at=at, on_time=on_time,
                                     entries=[], goal_ids={})


# ------------------------------------------------------------------ reminders and strikes


async def test_reminder_in_their_channel_quietly_and_cancelled_when_reported(live):
    from momentum_fleet.texts import messages
    eid = await enroll_via_ui(live)
    await tick_at(live, chi(2027, 1, 4, 20))
    assert mine(live, "Until noon") == []                                 # no 8 PM reminder any more
    await tick_at(live, chi(2027, 1, 5, 10))
    [r] = mine(live, "Until noon")
    assert r.content == f"<@{USER}> " + messages.NOON_REMINDER.format(date="Mon, Jan 4")
    assert r.silent and dms(live) == []                                   # the red dot, no sound, no DM
    assert ids(r.view) == [f"mf:ci:open:{eid}:2027-01-04", f"mf:msg:skip:{USER}"]
    # Tuesday's reminder is queued, then the member reports before it goes out
    await live.accountability.queue_daily_reminders(chi(2027, 1, 6, 10))
    await report(live, eid, W1.monday.replace(day=5), chi(2027, 1, 6, 9))
    key = f"noonremind:{GUILD}:{USER}:{W1}:2027-01-05"
    await live.worker.deliver(key)
    assert (await live.repos.outbox.get(key)).status == "cancelled" and len(mine(live, "Until noon")) == 1


async def test_three_misses_take_them_out_quietly_with_a_way_back(live):
    from momentum_fleet.texts import messages
    eid = await enroll_via_ui(live)
    for day in (5, 6, 7):
        await tick_at(live, chi(2027, 1, day, 12))                         # each day's deadline: noon the next day
    assert (await live.repos.enrollments.get(eid)).status.value == "lost"
    assert not any("at risk" in (m.content or "") or "CHALLENGE LOST" in (m.content or "")
                   for m in posts(live, STATUS_CH))                          # normal mode: nothing public
    [back] = mine(live, messages.OUT_COMEBACK[:20])
    assert ids(back.view) == [f"mf:rc:back:{eid}", f"mf:rc:skip:{eid}"]
    await tick_at(live, chi(2027, 1, 7, 12, 1))
    assert len(mine(live, messages.OUT_COMEBACK[:20])) == 1 and dms(live) == []


async def test_dry_run_posts_nothing_public_and_takes_no_one_out(dry):
    from momentum_fleet.texts import messages
    eid = await enroll_via_ui(dry)
    for day in (5, 6, 7):
        await tick_at(dry, chi(2027, 1, day, 10))
        await tick_at(dry, chi(2027, 1, day, 12))
    await tick_at(dry, chi(2027, 1, 11, 13))
    assert posts(dry, STATUS_CH) == [] and leaderboards(dry) == []
    reminders = [m.content for m in posts(dry, PERSONAL) if m.content and m.content.startswith(f"<@{USER}> ")
                 and ("Until noon" in m.content or "counting on you" in m.content)]
    assert len(reminders) == 3 and reminders[-1].endswith(messages.LAST_CHANCE_LINE.format(date="Wed, Jan 6"))
    assert mine(dry, messages.OUT_COMEBACK[:20]) == []                    # no way-back message: nobody is out
    assert (await dry.repos.enrollments.get(eid)).status.value == "enrolled"
    assert len(await dry.repos.strikes.for_enrollment(eid)) == 3


# ------------------------------------------------------------------ board and leaderboard


async def test_board_posted_then_debounced_edit(live):
    eid = await enroll_via_ui(live)
    await tick_at(live, chi(2027, 1, 4, 0, 5))
    boards = [m for m in posts(live, STATUS_CH) if m.content and "· Everyone with a goals card" in m.content]
    assert len(boards) == 1 and "⏳ <#500>" in boards[0].content
    assert boards[0].content.startswith("## Monday Check-ins · 0/1\n-# Jan 4 ·")     # the day first (owner 12-19)
    assert boards[0].silent                              # posted at midnight: no sound for anyone
    await report(live, eid, W1.monday, chi(2027, 1, 4, 0, 5, 10))
    await tick_at(live, chi(2027, 1, 4, 0, 5, 20))
    assert boards[0].edits == []                         # changed, but inside the 30-second debounce
    await tick_at(live, chi(2027, 1, 4, 0, 6))
    assert len(boards[0].edits) == 1 and "✅ <#500>" in boards[0].content and "· 1/1" in boards[0].content
    await tick_at(live, chi(2027, 1, 4, 0, 8))
    assert len(boards[0].edits) == 1                     # unchanged: no edit
    assert len([m for m in posts(live, STATUS_CH) if m.content and "· Everyone with a goals card" in m.content]) == 1


async def test_board_links_to_quick_goals_once_someone_sets_some(tmp_path):
    """Owner 2026-12-28: one tap from the list to quick-goals, and only on days with quick goals."""
    bot = await make_bot(tmp_path, dry_run=False, extra_channels={"quick_goals": 960})
    try:
        await enroll_via_ui(bot)
        await tick_at(bot, chi(2027, 1, 4, 0, 5))
        (board,) = [m for m in posts(bot, STATUS_CH) if m.content and m.content.startswith("## Monday")]
        assert "-# Jan 4 · Everyone with a goals card\n" in board.content and "<#960>" not in board.content
        now = chi(2027, 1, 4, 9)
        card = await bot.repos.quick_cards.create(GUILD, USER, W1.monday, "Liz", now)
        card.goals = [QuickGoal(1, "Laundry", done=True), QuickGoal(2, "Emails")]
        await bot.repos.quick_cards.save(card, now)
        await tick_at(bot, now)
        assert "-# Jan 4 · <#960>\n" in board.content and "· ⚡ 1/2" in board.content
        await tick_at(bot, chi(2027, 1, 5, 4, 6))                 # their day is over: yesterday's list still changes
        assert "· 🔴 **1/2 unfinished**" in board.content and "<#960>" in board.content
    finally:
        await bot.db.close()


async def test_leaderboard_posted_once_after_cutoff_and_edited_for_late_reports(live):
    eid = await enroll_via_ui(live)
    for d in range(4, 9):
        await report(live, eid, W1.monday.replace(day=d), chi(2027, 1, d, 20))
    await tick_at(live, chi(2027, 1, 11, 12, 4))
    assert leaderboards(live) == []                       # results after Monday noon (+ 5 min)
    await tick_at(live, chi(2027, 1, 11, 12, 5))
    lb = leaderboards(live)                               # two posts, one picture each (owner 2026-12-14)
    assert len(lb) == 2
    assert not lb[0].content and not lb[1].content            # the pictures carry their own title (owner 2026-12-28)
    assert [f.filename for f in lb[0].files] == ["crew-standings-2027-W01.png"]
    assert [f.filename for f in lb[1].files] == ["momentum-weekly-2027-W01.png"]
    await tick_at(live, chi(2027, 1, 11, 12, 10))
    assert lb[0].edits == [] and lb[1].edits == []  # nothing changed: no edit
    goal = (await live.repos.enrollments.goals(eid))[0]
    from momentum_fleet.domain.checkin import Entry, EntryStatus
    await live.repos.checkins.publish(enrollment_id=eid, local_date=W1.monday, required=True,
                                      submitted_at=chi(2027, 1, 11, 13), on_time=False,
                                      entries=[Entry(goal.lineage_key, W1.monday, EntryStatus.DONE)],
                                      goal_ids={goal.lineage_key: goal.goal_id})
    await tick_at(live, chi(2027, 1, 11, 13, 1))
    assert all(len(m.edits) == 1 and len(m.edits[0]["attachments"]) == 1 for m in lb)   # redrawn in place
    assert len(leaderboards(live)) == 2


# ------------------------------------------------------------------ pause


async def test_pause_via_buttons_and_single_welcome_back(live):
    i = await press(live, "mf:pz:open", ephemeral=False)
    assert "Pick your first day off" in i.last()                    # dropdowns, no typing (owner 2026-12-12)
    i = await press(live, "mf:pz:form:0", modal=True, fields={"start": "2027-01-12", "ret": "2027-01-20"})
    assert "Review your pause" in i.last()
    ok = [x for x in ids(i.view()) if x.startswith("mf:pz:ok")]
    assert ok == ["mf:pz:ok:2027-01-12:2027-01-20:0"]
    i = await press(live, ok[0])
    assert "Pause saved" in i.last()
    i = await press(live, "mf:pz:form:0", modal=True, fields={"start": "2027-01-12", "ret": "soon"})
    assert "YYYY" not in i.last() and "2027-01-18" in i.last()
    await tick_at(live, chi(2027, 1, 20, 8, 59))
    assert mine(live, "Welcome back") == []
    await tick_at(live, chi(2027, 1, 20, 9))
    await tick_at(live, chi(2027, 1, 20, 10))
    [back] = mine(live, "Welcome back")                                   # in their channel, not a DM
    assert "opens" in back.content and dms(live) == []
    assert ids(back.view) == ["mf:su:open", f"mf:msg:skip:{USER}"]
    assert await live.repos.enrollments.for_member(GUILD, USER) == []


async def test_pause_dropdowns_and_not_sure_yet(live):
    i = await press(live, "mf:pz:open", ephemeral=False)
    (d1,) = [x for x in ids(i.view()) if x.startswith("mf:pz:d1")]
    i = await press(live, d1, values=["2027-01-12"])
    assert "First day off: **Tue, Jan 12**" in i.last()
    (d2,) = [x for x in ids(i.view()) if x.startswith("mf:pz:d2")]
    assert d2 == "mf:pz:d2:0:2027-01-12"
    i = await press(live, d2, values=["2027-01-19"])                  # a week off
    assert "Review your pause" in i.last() and "back on **Tue, Jan 19**" in i.last()
    i = await press(live, d2, values=["open"])                         # not sure yet
    assert "until you tap **I'm back**" in i.last() and "welcome-back" not in i.last()
    i = await press(live, [x for x in ids(i.view()) if x.startswith("mf:pz:ok")][0])
    assert "Pause saved" in i.last() and "I'm back" in i.last()
    i = await press(live, "mf:pz:open", ephemeral=False)
    assert "until you tap **I'm back**" in i.last()


async def test_welcome_back_not_sent_on_a_later_day(live):
    i = await press(live, "mf:pz:form:0", modal=True, fields={"start": "2027-01-12", "ret": "2027-01-20"})
    await press(live, [x for x in ids(i.view()) if x.startswith("mf:pz:ok")][0])
    await tick_at(live, chi(2027, 1, 21, 9))  # bot was down all of the return date
    assert mine(live, "Welcome back") == []


async def test_resume_cancels_welcome_back(live):
    i = await press(live, "mf:pz:form:0", modal=True, fields={"start": "2027-01-12", "ret": "2027-01-20"})
    await press(live, [x for x in ids(i.view()) if x.startswith("mf:pz:ok")][0])
    i = await press(live, "mf:pz:back")
    assert "Welcome back! Your pause is cancelled." in i.last()
    await tick_at(live, chi(2027, 1, 20, 9))
    assert mine(live, "Welcome back") == []


async def test_admin_review_buttons_are_admin_only(live):
    await enroll_via_ui(live)
    live.clock.set(chi(2027, 1, 5, 8))
    i = await press(live, "mf:pz:form:0", modal=True, fields={"start": "2027-01-06", "ret": "2027-01-09"})
    assert "admin approval" in i.last()
    await press(live, [x for x in ids(i.view()) if x.startswith("mf:pz:ok")][0])
    x = (await live.repos.exceptions.pending(GUILD))[0]
    i = await press(live, f"mf:pr:dec:{x.id}:approve")
    assert "Only Momentum Crew admins" in i.last()
    i = await press(live, f"mf:pr:dec:{x.id}:approve", user=1)  # guild owner
    assert "Done (approve)" in i.last()
    assert mine(live, "won't count against you")


async def test_dm_buttons_work_without_guild_id(live):
    i = FakeInteraction("mf:su:open", ephemeral=False)
    i.guild_id = None  # buttons in DMs carry no guild
    assert await dispatch(live, i)
    assert "SET YOUR WEEKLY GOALS" in i.last()


# ------------------------------------------------------------------ outage


async def test_startup_records_outage(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    try:
        await b.repos.heartbeat.start(chi(2027, 1, 5, 11))
        b.clock.set(chi(2027, 1, 5, 13))
        prev = await b.repos.heartbeat.start(b.clock.now())
        assert prev == chi(2027, 1, 5, 11)
        # setup_hook's logic, minus the network: gap > 10 min -> outage row
        if b.clock.now() - prev > OUTAGE_THRESHOLD:
            await b.repos.outages.record(prev, b.clock.now())
        assert len(await b.repos.outages.unreviewed()) == 1
    finally:
        await b.db.close()


async def test_strict_reminder_at_10pm_in_their_channel(live):
    from momentum_fleet.texts import messages
    eid = await enroll_via_ui(live)
    e = await live.repos.enrollments.get(eid)
    await live.repos.enrollments.replace_goals(eid, await live.repos.enrollments.goals(eid), e.version, SUN_9AM,
                                               strict=True)
    await tick_at(live, chi(2027, 1, 4, 9))
    assert posts(live, PERSONAL) == [] or not mine(live, "STRICT")      # no Monday "Strict mode is on" message
    await tick_at(live, chi(2027, 1, 4, 22))
    assert len(mine(live, messages.STRICT_LAST_CHANCE.format(date="Mon, Jan 4"))) == 1
