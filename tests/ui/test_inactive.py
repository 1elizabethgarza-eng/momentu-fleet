"""Goals channels quiet for 14 days (owner 2026-12-12; was 30) move to Inactive, and come back on joining a week."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_flows import GUILD, PERSONAL, USER, enroll_via_ui
from test_phase3_flows import SUN_9AM, chi, make_bot

from momentum_fleet.ui import inactive

GOALS, QUIET, PAUSED = 3001, 3002, 3003


class Channel:
    def __init__(self, cid, category_id, position=0):
        self.id, self.name, self.category_id, self.moves, self.position = cid, f"ch{cid}", category_id, [], position

    async def edit(self, *, category, position=None, reason=None):
        self.category_id = category.id
        self.moves.append(category.id)
        self.position = 99 if position is None else position      # Discord would put it at the end


class Guild:
    def __init__(self, channels):
        self.channels = {c.id: c for c in channels}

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


async def test_quiet_for_two_weeks_moves_then_joining_brings_it_back(bot):
    bot.clock.set(SUN_9AM + timedelta(days=13))
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS     # 13 days: stays

    bot.clock.set(SUN_9AM + timedelta(days=15))
    assert await inactive.sweep(bot) == 1 and bot.personal.category_id == QUIET     # moved, not deleted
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
    bot.clock.set(chi(2027, 3, 16, 12))
    assert await inactive.sweep(bot) == 1 and bot.personal.category_id == QUIET     # two weeks quiet after


async def test_off_until_the_category_is_configured(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    try:
        b.get_guild = lambda _gid: Guild([])
        b.clock.set(SUN_9AM + timedelta(days=90))
        assert await inactive.sweep(b) == 0
    finally:
        await b.db.close()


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
