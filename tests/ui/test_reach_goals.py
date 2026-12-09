"""Reach-a-number goals (owner request 2026-12-09, docs/REACH_GOALS_PLAN.md)."""

from datetime import date
from decimal import Decimal

import pytest
from test_flows import GUILD, MON_9PM, OTHER, USER, bot, ids, press  # noqa: F401  (bot is a fixture)

from momentum_fleet.domain import reach as rc
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.render.reach_chart import Trend, render_trend

D = Decimal
FORM = {"goal": "⚖️ Weight", "range": "185 to 150 lb", "days": "Mon", "deadline": "", "category": "Health"}


# ------------------------------------------------------------------ parsing and math


def test_numbers_and_times():
    assert rc.parse_value("182.4") == (D("182.4"), False)
    assert rc.parse_value("25:30") == (D(1530), True)
    assert rc.format_value(D(1530), True) == "25:30" and rc.format_value(D(3723), True) == "1:02:03"
    r = rc.parse_range("185 to 150 lb")
    assert (r.start, r.target, r.unit, r.is_time) == (D(185), D(150), "lb", False)
    r = rc.parse_range("30:00 → 25:00 min")
    assert (r.start, r.target, r.unit, r.is_time) == (D(1800), D(1500), "min", True)
    r = rc.parse_range("20 push-ups -> 50 push-ups")
    assert (r.start, r.target, r.unit) == (D(20), D(50), "push-ups")
    for bad in ("150 lb", "185 to 185 lb", "30:00 to 25 min", "lots to fewer"):
        with pytest.raises(rc.ReachInputError):
            rc.parse_range(bad)


def test_deadlines():
    today = date(2026, 12, 9)
    assert rc.parse_deadline("", today) is None
    assert rc.parse_deadline("Mar 1", today) == date(2027, 3, 1)
    assert rc.parse_deadline("Dec 20", today) == date(2026, 12, 20)
    assert rc.parse_deadline("Dec 1", today) == date(2027, 12, 1)          # already past this year
    assert rc.parse_deadline("3/1", today) == date(2027, 3, 1)
    assert rc.parse_deadline("2027-03-01", today) == date(2027, 3, 1)
    for bad in ("someday", "2026-01-01"):
        with pytest.raises(rc.ReachInputError):
            rc.parse_deadline(bad, today)


def test_progress_and_pace():
    assert rc.fraction(D(185), D(178), D(150)) == D(7) / D(35)
    assert rc.fraction(D(185), D(190), D(150)) == 0                     # the wrong way counts as 0
    assert rc.reached(D(185), D(149.5), D(150)) and rc.reached(D(20), D(50), D(50))
    assert rc.change_text(D(185), D("182.4"), False) == "🔻2.6"
    began, deadline = date(2027, 1, 1), date(2027, 3, 1)                # 59 days
    assert rc.pace(D(185), D(185), D(150), began, date(2027, 1, 30), deadline) == "behind"
    assert rc.pace(D(185), D("168"), D(150), began, date(2027, 1, 30), deadline) == "on pace"
    assert rc.pace(D(185), D(160), D(150), began, date(2027, 1, 30), deadline) == "ahead"
    assert rc.pace(D(185), D(160), D(150), began, date(2027, 1, 30), None) == ""


def test_trend_chart_is_a_png():
    png = render_trend([Trend("Weight (lb)", D(185), D(150), [(date(2027, 1, 4), D(184)), (date(2027, 1, 11), D(182))]),
                        Trend("5K (min)", D(1800), D(1500), [], fmt=lambda v: rc.format_value(v, True))])
    assert png.startswith(b"\x89PNG")


# ------------------------------------------------------------------ buttons, the card and check-in


async def enroll_with_weight(bot) -> tuple[int, str]:  # noqa: F811
    i = await press(bot, f"mf:rg:addm:{USER}", modal=True, fields=FORM)
    assert "joins your goals card next week" in i.last()
    [g] = await bot.setup_svc.reach.goals(GUILD, USER)
    await press(bot, "mf:su:open", ephemeral=False)
    i = await press(bot, "mf:su:fresh")
    assert "Weight" in i.last()
    await press(bot, "mf:su:review")
    i = await press(bot, "mf:su:confirm")
    assert "You're in for 2027-W01" in i.last()
    return (await bot.repos.enrollments.for_member_week(GUILD, USER, WeekId(2027, 1))).id, g.lineage_key


async def test_number_goal_joins_next_week_as_a_logging_day(bot):  # noqa: F811
    eid, key = await enroll_with_weight(bot)
    goal = next(x for x in await bot.repos.enrollments.goals(eid) if x.lineage_key == key)
    assert goal.type.value == "habit" and goal.eligible_days == frozenset({0}) and goal.group == "Health"
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    assert wd.reach_notes == ((key, "185 → 150 lb"),)
    _, view, _ = bot.publisher.render(wd)
    assert f"mf:mo:view:{USER}" in ids(view)
    assert "Progress" in [getattr(b, "label", None) for b in view.children]      # no monthly goals: "Progress"


async def test_check_in_asks_for_the_number_and_counts_it_done(bot):  # noqa: F811
    eid, key = await enroll_with_weight(bot)
    bot.clock.set(MON_9PM)
    d = "2027-01-04"
    await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    await press(bot, f"mf:ci:sel:{eid}:{d}:0", values=[key])
    i = await press(bot, f"mf:ci:st:{eid}:{d}:done")
    kind, kw = i.response.calls[0]
    assert kind == "modal" and kw["modal"].custom_id == f"mf:ci:amtm:{eid}:{d}"
    i = await press(bot, f"mf:ci:amtm:{eid}:{d}", modal=True, fields={key: "182.4"})
    assert "Weight: **182.4 lb** (🔻2.6 since the start)" in i.last()
    ed = await bot.checkin_svc.open(eid, USER, MON_9PM)
    assert ed.draft.entries[key].status.value == "done"
    [g] = await bot.setup_svc.reach.goals(GUILD, USER)
    assert await bot.repos.reach.readings(g.id) == [(date(2027, 1, 4), D("182.4"))]
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    assert wd.reach_notes == ((key, "182.4 → 150 lb"),)
    i = await press(bot, f"mf:ci:amtm:{eid}:{d}", modal=True, fields={key: "149"})
    assert "Target reached!" in i.last()
    i = await press(bot, f"mf:ci:amtm:{eid}:{d}", modal=True, fields={key: "2:30"})
    assert "this goal is a number, not a time" in i.last()


async def test_time_goal_takes_minutes_or_mm_ss(bot):  # noqa: F811
    from momentum_fleet.ui.checkin_ui import number_value
    assert number_value("25:30", True) == 1530 and number_value("26", True) == 1560
    await press(bot, f"mf:rg:addm:{USER}", modal=True,
                fields={**FORM, "goal": "🏃 5K run", "range": "30:00 to 25:00 min", "deadline": "Mar 1"})
    [g] = await bot.setup_svc.reach.goals(GUILD, USER)
    assert g.is_time and g.deadline == date(2027, 3, 1)
    lines = await bot.setup_svc.reach.intro_lines(GUILD, USER, bot.clock.now())
    assert lines[0] == "🏁 **Number goals**"
    assert lines[1].startswith("🏃 5K run ⬛") and lines[1].endswith("30:00 → 25:00 min · by Mar 1 · on pace")   # day one


async def test_list_edit_order_remove_and_owner_only(bot):  # noqa: F811
    for cid in (f"mf:rg:list:{USER}", f"mf:rg:add:{USER}", f"mf:rg:trend:{USER}"):
        i = await press(bot, cid, user=OTHER)
        assert "another member's number goals" in i.last()
    i = await press(bot, f"mf:rg:addm:{USER}", modal=True, fields={**FORM, "range": "150 lb"})
    assert "185 to 150 lb" in i.last()                                   # explains the format
    await press(bot, f"mf:rg:addm:{USER}", modal=True, fields=FORM)
    await press(bot, f"mf:rg:addm:{USER}", modal=True,
                fields={"goal": "Push-ups", "range": "20 to 50 push-ups", "days": "", "deadline": "", "category": ""})
    a, b = await bot.setup_svc.reach.goals(GUILD, USER)
    i = await press(bot, f"mf:rg:list:{USER}")
    assert "185 to 150 lb · log on Mon" in i.last() and "20 to 50 push-ups" in i.last()
    await press(bot, f"mf:rg:up:{USER}:{b.id}")
    assert [g.title for g in await bot.setup_svc.reach.goals(GUILD, USER)] == ["Push-ups", "Weight"]
    await press(bot, f"mf:rg:edm:{USER}:{a.id}", modal=True, fields={**FORM, "range": "185 to 160 lb"})
    assert (await bot.setup_svc.reach.own(a.id, USER)).target == 160
    await press(bot, f"mf:rg:rm:{USER}:{b.id}")
    assert [g.title for g in await bot.setup_svc.reach.goals(GUILD, USER)] == ["Weight"]
    i = await press(bot, f"mf:rg:trend:{USER}")
    assert i.response.calls[0][1]["file"].filename == "trend.png"


async def test_intro_card_has_the_number_goals_button(bot):  # noqa: F811
    from momentum_fleet.ui.intro_ui import card_view
    assert f"mf:rg:list:{USER}" in ids(card_view(USER))
