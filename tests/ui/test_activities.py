"""#activities and the Monday image (owner decisions 2026-12-12): ⏳ / 👀 / 🛟 / ⭐ marks, one for one late
recovery, the member's own card mark, medals by level."""

from fractions import Fraction

import pytest
from test_flows import GUILD, PERSONAL, USER, W1, enroll_via_ui
from test_phase3_flows import chi, make_bot, report, tick_at

from momentum_fleet.db.repos.quick_cards import QuickGoal
from momentum_fleet.render import weekly_images as wi
from momentum_fleet.render.status_board import render_board


@pytest.fixture
async def live(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    yield b
    await b.db.close()


def day(n):
    return W1.monday.replace(day=n)


async def board(bot, d, now):
    rows = await bot.accountability.board_rows(d, now)
    return render_board(d, rows, board_tz_label="America/Chicago")[0].splitlines()[2:]


async def test_eyes_per_miss_and_each_late_check_in_takes_one_off(live):
    eid = await enroll_via_ui(live)
    now = chi(2027, 1, 6, 12, 1)                       # Mon and Tue missed (deadline: noon the next day)
    await tick_at(live, now)
    assert await board(live, day(6), now) == [f"⏳👀👀 <#{PERSONAL}>"]
    e = await live.repos.enrollments.get(eid)
    assert await live.tracker_svc.status_mark(e, now) == "⏳👀👀"
    await report(live, eid, day(4), now, on_time=False)          # late, stays late in the record
    assert await board(live, day(6), now) == [f"⏳👀 <#{PERSONAL}>"]
    assert (await live.repos.checkins.reports(eid))[0].on_time is False
    await report(live, eid, day(6), now)
    assert await board(live, day(6), now) == [f"✅👀 <#{PERSONAL}>"]
    assert await live.tracker_svc.status_mark(e, now) == "✅👀"


async def test_one_life_ring_once_out_then_a_star_but_still_out(live):
    eid = await enroll_via_ui(live)
    for d in (5, 6, 7):
        await tick_at(live, chi(2027, 1, d, 12))
    now = chi(2027, 1, 7, 12, 5)
    assert (await live.repos.enrollments.get(eid)).status.value == "lost"
    assert await board(live, day(7), now) == [f"🛟 <#{PERSONAL}>"]
    for d in (4, 5, 6):
        await report(live, eid, day(d), now, on_time=False)
        if d < 6:
            assert (await board(live, day(7), now))[0] == f"🛟 <#{PERSONAL}>"
    assert await board(live, day(7), now) == [f"⭐ <#{PERSONAL}>"]
    e = await live.repos.enrollments.get(eid)
    assert e.status.value == "lost"                    # coming back never undoes the removal
    assert await live.tracker_svc.status_mark(e, now) == "⭐"
    # Monday's image still lists them, below the challenge crew, without a medal
    assert [r.user_id for r in await live.accountability.out_rows(W1)] == [e.user_id]


async def test_quick_goals_next_to_the_name(live):
    """Red from midnight their time (owner 2026-12-28), or once they finish their day; no quick goals, no number."""
    await enroll_via_ui(live)
    d, noon, cards = day(4), chi(2027, 1, 4, 12), live.repos.quick_cards
    who = f"⏳ <#{PERSONAL}>"
    assert await board(live, d, noon) == [who]
    card = await cards.create(GUILD, USER, d, "Liz", noon)
    assert await board(live, d, noon) == [who]                       # a card with no goals yet
    card.goals = [QuickGoal(i, f"Goal {i}", done=i < 3) for i in range(1, 5)]
    await cards.save(card, noon)
    assert await board(live, d, noon) == [f"{who} · ⚡ 2/4"]
    assert await board(live, d, chi(2027, 1, 4, 23, 59)) == [f"{who} · ⚡ 2/4"]
    assert await board(live, d, chi(2027, 1, 5, 0)) == [f"{who} · 🔴 **2/4 unfinished**"]
    assert await board(live, day(5), noon) == [who]                  # another day, another list
    card.summary_at = noon.isoformat()                               # 🏁 Finish my day
    await cards.save(card, noon)
    assert await board(live, d, noon) == [f"{who} · 🔴 **2/4 unfinished**"]
    for g in card.goals:
        g.done = True
    await cards.save(card, noon)
    assert await board(live, d, chi(2027, 1, 5, 1)) == [f"{who} · ⚡ 💯"]


def test_medals_by_level_and_out_members_drawn():
    assert [wi.medal_level(Fraction(p)) for p in (100, 90, 89, 80, 79, 70, 69)] == [1, 1, 2, 2, 3, 3, 0]
    people = [wi.PersonRow(1, "Ana", Fraction(95)), wi.PersonRow(0, "Ben", Fraction(60)),
              wi.PersonRow(0, "Cy", Fraction(98), made=False)]
    assert wi.standings_png(W1, people, 1).startswith(b"\x89PNG")
