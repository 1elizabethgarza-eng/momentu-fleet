"""Quick-goals cards (owner request 2026-12-08): one card per member per day, silent except the 🏆 when all are done."""

from datetime import timedelta

import pytest
from test_flows import USER, FakeInteraction, ids
from test_phase3_flows import SUN_9AM, make_bot, posts, tick_at
from test_reminders import QuickChannel

from momentum_fleet.ui import quick_ui
from momentum_fleet.ui.router import dispatch

QUICK = 960
OTHER = 43


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    b.channels[QUICK] = QuickChannel(QUICK, "quick-goals")
    b.dms = []

    async def fetch_user(uid):
        async def send(content=None, **kw):
            b.dms.append((uid, content))
            return type("M", (), {"id": 1})()
        return type("U", (), {"send": staticmethod(send)})()
    b.get_user = lambda uid: None
    b.fetch_user = fetch_user
    yield b
    await b.db.close()


async def press(bot, custom_id, user=USER, **kw):
    i = FakeInteraction(custom_id, user=user, **kw)
    i.channel_id, i.channel = QUICK, bot.channels[QUICK]
    assert await dispatch(bot, i)
    return i


async def add(bot, what, when="", user=USER):
    return await press(bot, "mf:qg:newm", user=user, modal=True, fields={"what": what, "when": when})


def cards(bot):
    return [m for m in posts(bot, QUICK) if m.embed is not None]


async def test_one_card_grows_moves_down_and_only_the_win_notifies(bot):
    await add(bot, "Workout", "30m")
    await add(bot, "Read 20 pages")
    (card,) = cards(bot)                                       # one card, reposted at the bottom each time
    assert card.silent and "Quick goals" in card.embed.title
    desc = card.embed.description
    assert "⬜ Workout · <t:" in desc and ":R>)" in desc and "⬜ Read 20 pages" in desc and "0/2 done" in desc
    done_id, add_id, fin_id = ids(card.view)
    assert fin_id.startswith("mf:qg:fin:")
    assert done_id.startswith("mf:qg:done:") and add_id.startswith("mf:qg:add:")

    i = await press(bot, done_id, user=OTHER)
    assert "belongs to someone else" in i.last()               # only the owner can mark goals

    cid = done_id.rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{cid}", values=["1"])
    (card,) = cards(bot)
    assert "✅ ~~Workout~~" in card.embed.description and "1/2 done" in card.embed.description
    assert all(m.silent for m in posts(bot, QUICK))            # nothing has buzzed yet

    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2"])
    win = [m for m in posts(bot, QUICK) if m.embed is None]
    assert len(win) == 1 and "🏆" in win[0].content and "· 2/2 quick goals · 100%" in win[0].content and not win[0].silent
    assert posts(bot, QUICK)[-1].embed is not None              # the finished card stays, at the bottom

    await press(bot, f"mf:qg:tick:{cid}", values=["2"])         # untick, then tick again: no second 🏆
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2"])
    assert len([m for m in posts(bot, QUICK) if m.embed is None]) == 1


async def test_time_up_marks_the_card_and_pings_only_the_owner_briefly(bot):
    await add(bot, "Call mom", "10m")
    await tick_at(bot, SUN_9AM + timedelta(minutes=11))
    (card,) = cards(bot)
    assert "⏰ Call mom" in card.embed.description and card.silent
    assert not bot.dms                                          # no DMs (owner 2026-12-12)
    (ping,) = [m for m in posts(bot, QUICK) if m.embed is None]
    assert ping.content == f"⏰ <@{USER}> · Call mom" and not ping.silent   # rings the owner's phone
    assert [u.id for u in ping.allowed_mentions.users] == [USER] and not ping.allowed_mentions.everyone
    await tick_at(bot, SUN_9AM + timedelta(minutes=27))           # 15 minutes later it's gone
    assert not [m for m in posts(bot, QUICK) if m.embed is None]


async def test_rounds_a_finished_card_makes_way_for_a_fresh_one(bot):
    await add(bot, "Workout")
    await add(bot, "Read")
    cid = ids(cards(bot)[0].view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2"])     # morning round done: 🏆
    await add(bot, "Groceries")                                  # afternoon round
    (card,) = cards(bot)                                         # the finished card is gone, one fresh card
    desc = card.embed.description
    assert "Earlier today: 2 done" in desc and "⬜ Groceries" in desc and "Workout" not in desc and "0/1 done" in desc
    i = await press(bot, f"mf:qg:done:{cid}")
    (sel, _) = i.response.calls[-1][1]["view"].children
    assert [o.label for o in sel.options] == ["Groceries"]       # only this round in the tick list
    await press(bot, f"mf:qg:tick:{cid}", values=["3"])
    wins = [m.content for m in posts(bot, QUICK) if m.embed is None]
    assert len(wins) == 2 and "· 3/3 quick goals · 100%" in wins[-1]   # the day's total


async def test_remove_and_bad_time(bot):
    i = await add(bot, "Stretch", "whenever")
    assert "didn't understand" in i.last() and not cards(bot)
    await add(bot, "Stretch")
    await add(bot, "Walk")
    cid = ids(cards(bot)[0].view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:rm:{cid}", values=["1"])
    desc = cards(bot)[0].embed.description
    assert "Stretch" not in desc and "Walk" in desc


async def test_carry_over_and_cleanup_after_three_days(bot):
    await add(bot, "Taxes")
    old = await bot.repos.quick_cards.for_day(1000, USER, (SUN_9AM - timedelta(hours=6)).date())
    old_msg = old.message_id
    bot.clock.set(SUN_9AM + timedelta(days=1))
    i = await add(bot, "Gym")
    btn = ids(i.followups[-1]["view"])[0]
    assert "Bring them over" not in btn and btn.startswith("mf:qg:carry:")
    await press(bot, btn)
    new = cards(bot)[-1]
    assert "Taxes" in new.embed.description and "Gym" in new.embed.description
    await quick_ui.sweep(bot)
    assert old_msg in bot.channels[QUICK].messages              # not yet 3 days
    bot.clock.set(SUN_9AM + timedelta(days=4))
    assert await quick_ui.sweep(bot) >= 1
    assert old_msg not in bot.channels[QUICK].messages          # unfinished: deleted after 3 days


async def test_day_end_result_posted_once_with_percent(bot):
    for what in ("A", "B", "C", "D", "E"):
        await add(bot, what)
    cid = ids(cards(bot)[0].view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2", "3"])
    assert await quick_ui.day_end(bot) == 0                    # still their day
    bot.clock.set(SUN_9AM + timedelta(hours=16))               # past midnight Chicago: quiet until 8 AM
    assert await quick_ui.day_end(bot) == 0
    bot.clock.set(SUN_9AM + timedelta(hours=23))               # 8 AM next morning
    assert await quick_ui.day_end(bot) == 1
    assert await quick_ui.day_end(bot) == 0                    # once only
    (res,) = [m for m in posts(bot, QUICK) if m.embed is None]
    assert res.content.endswith("· 3/5 quick goals · 60%") and res.content.startswith("🎯") and not res.silent


async def test_finish_my_day_posts_result_now_and_closes_the_card(bot):
    for what in ("A", "B", "C"):
        await add(bot, what)
    cid = ids(cards(bot)[0].view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2"])
    i = await press(bot, f"mf:qg:fin:{cid}")
    assert "2/3 · 67%" in i.last() and not [m for m in posts(bot, QUICK) if m.embed is None]   # asks first
    i = await press(bot, f"mf:qg:fiy:{cid}")
    (res,) = [m for m in posts(bot, QUICK) if m.embed is None]
    assert res.content.endswith("· 2/3 quick goals · 67%") and not res.silent
    (card,) = cards(bot)
    assert card.view is None and card.embed.title.endswith("🏁")                         # closed
    i = await add(bot, "D")
    assert "finished your day" in i.last()
    bot.clock.set(SUN_9AM + timedelta(hours=16))
    assert await quick_ui.day_end(bot) == 0                                             # no second result
