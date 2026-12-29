"""Goals channels quiet for 14 days (owner 2026-12-12; was 30) move to Inactive, and come back on joining a week."""

import dataclasses
import json
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest
from test_flows import GUILD, PERSONAL, USER, enroll_via_ui, ids
from test_phase3_flows import SUN_9AM, chi, make_bot

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import Mode
from momentum_fleet.ui import inactive, pause_ui, watchers

GOALS, QUIET, PAUSED = 3001, 3002, 3003


class Channel:
    def __init__(self, cid, category_id, position=0):
        self.id, self.name, self.category_id, self.moves, self.position = cid, f"ch{cid}", category_id, [], position
        self.views, self.wrote = {}, []

    async def edit(self, *, category, position=None, reason=None):
        self.category_id = category.id
        self.moves.append(category.id)
        self.position = 99 if position is None else position      # Discord would put it at the end


    def overwrites_for(self, target):
        return discord.PermissionOverwrite.from_pair(*self.views[target.id].pair()) if target.id in self.views \
            else discord.PermissionOverwrite()

    async def set_permissions(self, target, *, overwrite, reason=None):
        self.views.pop(target.id, None)
        if overwrite is not None:
            self.views[target.id] = overwrite

    async def history(self, *, limit, after, oldest_first):
        for uid, at in sorted(self.wrote, key=lambda w: w[1], reverse=True):
            if at > after:
                yield SimpleNamespace(author=SimpleNamespace(id=uid), created_at=at)


class Guild:
    id, chunked = GUILD, True
    default_role, me = SimpleNamespace(id=GUILD), SimpleNamespace(id=42)

    def __init__(self, channels):
        self.channels = {c.id: c for c in channels}
        self.people = {USER: SimpleNamespace(id=USER)}

    def get_member(self, uid):
        return self.people.get(uid)

    def get_channel(self, cid):
        return self.channels.get(cid)


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    s = await b.repos.guilds.get(GUILD)
    s.channels.update(my_goals_category=GOALS, inactive_category=QUIET)
    await b.repos.guilds.save(s, SUN_9AM)
    b.personal = Channel(PERSONAL, GOALS, position=4)
    b.guild = Guild([SimpleNamespace(id=GOALS), SimpleNamespace(id=QUIET), SimpleNamespace(id=PAUSED), b.personal])
    b.get_guild = lambda _gid: b.guild
    yield b
    await b.db.close()


async def note(bot, day):
    """Deliver the note that's waiting, like the loop does."""
    rows = await bot.db.fetchall("SELECT * FROM outbox WHERE dedupe_key LIKE 'quiet:%' AND status = 'pending'")
    assert len(rows) == 1 and rows[0]["dedupe_key"].endswith(f":{day}")
    await bot.repos.outbox.mark_sent(rows[0]["id"], bot.clock.now(), 555)
    return json.loads(rows[0]["payload_json"])


async def quiet_until_moved(bot, last):
    """Note on day 13, moved a day later."""
    bot.clock.set(last + timedelta(days=13, hours=3))
    assert await inactive.sweep(bot) == 0
    await note(bot, 13)
    bot.clock.set(last + timedelta(days=14, hours=4))
    assert await inactive.sweep(bot) == 1


async def test_quiet_for_two_weeks_moves_then_joining_brings_it_back(bot):
    bot.clock.set(SUN_9AM + timedelta(days=13))
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS     # 9 AM: too early for a note
    await quiet_until_moved(bot, SUN_9AM)
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == QUIET     # moved, not deleted
    assert await inactive.sweep(bot) == 0                                            # only once

    bot.clock.set(SUN_9AM)                         # sign-up is open again: joining a week brings it back
    await enroll_via_ui(bot)
    assert bot.personal.category_id == GOALS and bot.personal.moves == [QUIET, GOALS]
    assert bot.personal.position == 99                                               # lost its spot: at the bottom
    actions = [r["action"] for r in await bot.repos.audit.recent(GUILD)]
    assert "inactive.moved" in actions and "inactive.restored" in actions


async def test_recent_activity_and_pauses_keep_the_channel(bot):
    bot.clock.set(SUN_9AM)
    await enroll_via_ui(bot)                       # joined a week: active from then on
    bot.clock.set(SUN_9AM + timedelta(days=10))
    assert await inactive.sweep(bot) == 0
    await bot.db.execute("INSERT INTO pause (guild_id, user_id, start_date, return_date, status, created_at, updated_at)"
                         " VALUES (?, ?, '2027-01-04', '2027-03-01', 'scheduled', ?, ?)",
                         (GUILD, USER, "2027-01-03T15:00:00+00:00", "2027-01-03T15:00:00+00:00"))
    bot.clock.set(SUN_9AM + timedelta(days=60))
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS     # paused: left alone


async def test_back_from_a_long_pause_gets_two_full_weeks(bot):
    """Owner 2026-12-12: a pause ending counts as activity, so nobody moves to Inactive the day they come back."""
    await bot.db.execute("INSERT INTO pause (guild_id, user_id, start_date, return_date, status, created_at, updated_at)"
                         " VALUES (?, ?, '2027-01-04', '2027-03-01', 'ended', ?, ?)",
                         (GUILD, USER, "2027-01-03T15:00:00+00:00", "2027-03-01T12:00:00+00:00"))
    bot.clock.set(chi(2027, 3, 2, 12))
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS     # just back: stays
    await quiet_until_moved(bot, chi(2027, 3, 2, 12))
    assert bot.personal.category_id == QUIET     # two weeks quiet after


async def test_off_until_the_category_is_configured(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    try:
        b.get_guild = lambda _gid: Guild([])
        b.clock.set(SUN_9AM + timedelta(days=90))
        assert await inactive.sweep(b) == 0
    finally:
        await b.db.close()


async def test_told_a_full_day_before_and_never_on_a_sunday(bot):
    """Owner 2026-12-29: people know before they lose their spot."""
    await bot.db.execute("UPDATE members SET created_at = ?", ((SUN_9AM + timedelta(days=1)).isoformat(),))
    bot.clock.set(SUN_9AM + timedelta(days=14, hours=3))                 # day 13 is a Sunday: they get the sign-up post
    assert await inactive.sweep(bot) == 0 and await bot.repos.outbox.pending_prefix("quiet:") == []
    bot.clock.set(SUN_9AM + timedelta(days=15, hours=8))                 # Monday 5 PM
    assert await inactive.sweep(bot) == 0
    p = await note(bot, 13)
    assert p["loud"] and "first goals" in p["content"] and [b[1] for b in p["buttons"]] == ["mf:su:open", "mf:pz:open"]
    bot.clock.set(SUN_9AM + timedelta(days=16, hours=7))                 # 15 days quiet, but told only 23 hours ago
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS
    bot.clock.set(SUN_9AM + timedelta(days=16, hours=8))
    assert await inactive.sweep(bot) == 1


async def test_a_month_quiet_hides_the_channel_and_goals_bring_it_back(bot):
    await quiet_until_moved(bot, SUN_9AM)
    bot.clock.set(SUN_9AM + timedelta(days=30, hours=3))
    await inactive.sweep(bot)
    p = await note(bot, 30)
    assert "Nothing gets deleted" in p["content"] and [b[1] for b in p["buttons"]] == ["mf:su:open"]
    bot.clock.set(SUN_9AM + timedelta(days=36, hours=3))
    await inactive.sweep(bot)
    assert bot.personal.views == {}                                       # still has a day
    bot.clock.set(SUN_9AM + timedelta(days=37, hours=4))
    await inactive.sweep(bot)
    seen = {k: o.view_channel for k, o in bot.personal.views.items()}
    assert seen == {GUILD: False, USER: True, 42: True} and bot.personal.category_id == QUIET
    await inactive.sweep(bot)
    assert await bot.repos.outbox.pending_prefix("quiet:") == []          # no more notes

    sunday = SUN_9AM + timedelta(days=42)                                 # no private reminder any more, and on the dock
    bot.clock.set(sunday)
    assert await bot.accountability.queue_registration_reminders(sunday) == 0
    bot.guild.members = [SimpleNamespace(id=USER, display_name="Ana", bot=False)]
    assert await watchers.watcher_names(bot, bot.guild) == ["Ana"]
    await bot.repos.members.set_prefs(GUILD, USER, "America/Chicago", Mode.HONOR, WeekId(2027, 7), sunday)
    assert await inactive.restore(bot, USER)
    assert bot.personal.views == {} and bot.personal.category_id == GOALS
    assert await watchers.watcher_names(bot, bot.guild) == []
    assert await bot.accountability.queue_registration_reminders(sunday) == 1


async def test_saved_check_ins_quick_goals_and_messages_count(bot):
    day = SUN_9AM + timedelta(days=13, hours=3)
    bot.clock.set(day)
    bot.personal.wrote = [(999, day - timedelta(hours=1)), (USER, SUN_9AM + timedelta(days=5))]
    await inactive.sweep(bot)
    assert await bot.repos.outbox.pending_prefix("quiet:") == []          # wrote 8 days ago; others don't count
    bot.personal.wrote = []
    await bot.repos.drafts.save(GUILD, USER, "checkin", "2027-01-10", {}, SUN_9AM + timedelta(days=6))
    assert await inactive.last_active(bot, GUILD, USER) == SUN_9AM + timedelta(days=6)
    await bot.repos.quick_cards.create(GUILD, USER, (SUN_9AM + timedelta(days=8)).date(), "Ana", SUN_9AM + timedelta(days=8))
    assert await inactive.last_active(bot, GUILD, USER) == SUN_9AM + timedelta(days=8)


async def test_the_note_rings_with_both_buttons(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    try:
        s = await b.repos.guilds.get(GUILD)
        s.channels.update(my_goals_category=GOALS, inactive_category=QUIET)
        await b.repos.guilds.save(s, SUN_9AM)
        ch = Channel(PERSONAL, GOALS)
        guild = Guild([SimpleNamespace(id=GOALS), SimpleNamespace(id=QUIET), ch])
        b.get_guild = lambda _gid: guild
        b.clock.set(SUN_9AM + timedelta(days=13, hours=3))
        await inactive.sweep(b)
        (item,) = await b.repos.outbox.pending_prefix("quiet:")
        await b.worker.deliver(item.dedupe_key)
        m = [m for m in b.channels[PERSONAL].messages.values() if "first goals" in (m.content or "")][0]
        assert not m.silent and m.content.startswith(f"<@{USER}>")
        assert ids(m.view)[:2] == ["mf:su:open", "mf:pz:open"]
        guild.people = {}
        assert await inactive.restore(b, USER) is False                   # still in place, but the note is cleaned up
        assert m.id not in b.channels[PERSONAL].messages
    finally:
        await b.db.close()


async def test_someone_who_left_gets_no_note_and_is_hidden(bot):
    bot.guild.people = {}
    bot.cfg = dataclasses.replace(bot.cfg, server_members=True)
    bot.clock.set(SUN_9AM + timedelta(days=13, hours=3))
    assert await inactive.sweep(bot) == 0
    bot.guild.chunked = False                                             # the member list isn't complete: don't trust it
    assert not inactive._left(bot, bot.guild, USER)
    bot.guild.chunked = True
    bot.clock.set(SUN_9AM + timedelta(days=14, hours=3))
    assert await inactive.sweep(bot) == 1
    assert {k: o.view_channel for k, o in bot.personal.views.items()} == {GUILD: False, 42: True}
    assert await bot.repos.outbox.pending_prefix("quiet:") == []


async def pause(bot, start, back):
    await bot.db.execute("INSERT INTO pause (guild_id, user_id, start_date, return_date, status, created_at, updated_at)"
                         " VALUES (?, ?, ?, ?, 'scheduled', ?, ?)",
                         (GUILD, USER, start, back, "2027-01-03T15:00:00+00:00", "2027-01-03T15:00:00+00:00"))


async def on_pause_category(bot):
    s = await bot.repos.guilds.get(GUILD)
    s.channels.update(pause_category=PAUSED)
    await bot.repos.guilds.save(s, SUN_9AM)


async def test_on_pause_moves_while_paused_and_comes_back_to_its_spot(bot):
    """Owner request 2026-12-07: paused members' channels wait in On Pause / Vacation, then return to their spot."""
    await on_pause_category(bot)
    await pause(bot, "2027-01-05", "2027-01-08")                 # Tue to Thu; back Friday (Chicago dates)
    bot.clock.set(chi(2027, 1, 4, 23))                             # Monday night: not yet
    assert await inactive.pause_sweep(bot) == 0 and bot.personal.category_id == GOALS
    bot.clock.set(chi(2027, 1, 5, 0, 5))                           # Tuesday: on pause
    assert await inactive.pause_sweep(bot) == 1 and bot.personal.category_id == PAUSED
    assert await inactive.pause_sweep(bot) == 0                    # only once
    bot.clock.set(chi(2027, 1, 8, 0, 5))                           # Friday: back
    assert await inactive.pause_sweep(bot) == 1
    assert bot.personal.category_id == GOALS and bot.personal.position == 4
    actions = [r["action"] for r in await bot.repos.audit.recent(GUILD)]
    assert "pause.moved" in actions and "pause.restored" in actions


async def test_resuming_early_brings_the_channel_back(bot):
    await on_pause_category(bot)
    await pause(bot, "2027-01-05", "2027-01-20")
    bot.clock.set(chi(2027, 1, 6, 9))
    assert await inactive.pause_sweep(bot) == 1 and bot.personal.category_id == PAUSED
    await bot.db.execute("UPDATE pause SET status = 'cancelled'")   # the member resumed early
    assert await inactive.pause_sweep(bot) == 1 and bot.personal.category_id == GOALS


async def test_on_pause_off_until_configured(bot):
    await pause(bot, "2027-01-05", "2027-01-08")
    bot.clock.set(chi(2027, 1, 6, 9))
    assert await inactive.pause_sweep(bot) == 0 and bot.personal.category_id == GOALS


def test_the_pause_button_matches_the_channel_name():
    plan, back = pause_ui.pause_panel_view().children
    assert (plan.emoji.name, plan.label, plan.style) == ("⏸️", "Plan a Pause", discord.ButtonStyle.secondary)
    assert back.style is discord.ButtonStyle.success and pause_ui.PAUSE_PANEL_TEXT.startswith("⏸️")
