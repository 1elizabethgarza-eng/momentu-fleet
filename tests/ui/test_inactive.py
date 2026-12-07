"""Goals channels quiet for 30 days move to the Inactive category, and come back when the member joins a week."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_flows import GUILD, PERSONAL, USER, enroll_via_ui
from test_phase3_flows import SUN_9AM, make_bot

from momentum_fleet.ui import inactive

GOALS, QUIET = 3001, 3002


class Channel:
    def __init__(self, cid, category_id):
        self.id, self.name, self.category_id, self.moves = cid, f"ch{cid}", category_id, []

    async def edit(self, *, category, reason=None):
        self.category_id = category.id
        self.moves.append(category.id)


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
    b.personal = Channel(PERSONAL, GOALS)
    b.guild = Guild([SimpleNamespace(id=GOALS), SimpleNamespace(id=QUIET), b.personal])
    b.get_guild = lambda _gid: b.guild
    yield b
    await b.db.close()


async def test_quiet_for_30_days_moves_then_joining_brings_it_back(bot):
    bot.clock.set(SUN_9AM + timedelta(days=29))
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS     # 29 days: stays

    bot.clock.set(SUN_9AM + timedelta(days=31))
    assert await inactive.sweep(bot) == 1 and bot.personal.category_id == QUIET     # moved, not deleted
    assert await inactive.sweep(bot) == 0                                            # only once

    bot.clock.set(SUN_9AM)                         # sign-up is open again: joining a week brings it back
    await enroll_via_ui(bot)
    assert bot.personal.category_id == GOALS and bot.personal.moves == [QUIET, GOALS]
    actions = [r["action"] for r in await bot.repos.audit.recent(GUILD)]
    assert "inactive.moved" in actions and "inactive.restored" in actions


async def test_recent_activity_and_pauses_keep_the_channel(bot):
    bot.clock.set(SUN_9AM)
    await enroll_via_ui(bot)                       # joined a week: active from then on
    bot.clock.set(SUN_9AM + timedelta(days=20))
    assert await inactive.sweep(bot) == 0
    await bot.db.execute("INSERT INTO pause (guild_id, user_id, start_date, return_date, status, created_at, updated_at)"
                         " VALUES (?, ?, '2027-01-04', '2027-03-01', 'scheduled', ?, ?)",
                         (GUILD, USER, "2027-01-03T15:00:00+00:00", "2027-01-03T15:00:00+00:00"))
    bot.clock.set(SUN_9AM + timedelta(days=60))
    assert await inactive.sweep(bot) == 0 and bot.personal.category_id == GOALS     # paused: left alone


async def test_off_until_the_category_is_configured(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    try:
        b.get_guild = lambda _gid: Guild([])
        b.clock.set(SUN_9AM + timedelta(days=90))
        assert await inactive.sweep(b) == 0
    finally:
        await b.db.close()
