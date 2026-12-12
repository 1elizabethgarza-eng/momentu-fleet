"""Goal tips in weekly setup (owner 2026-12-12): last 3 weeks, up after 2×100%, down under 60% average."""

from decimal import Decimal
from fractions import Fraction as F
from zoneinfo import ZoneInfo

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.goal_tips import _friendly, decide, tip_for
from momentum_fleet.domain.goals import WEEKDAYS, flexible, habit, numeric, one_time
from momentum_fleet.domain.themes import Theme
from momentum_fleet.render.setup_summary import render_setup


def test_decide_rules():
    assert decide([F(1), F(1)]) == "up"
    assert decide([F(1)]) == "keep"                       # one great week isn't enough to step up
    assert decide([F(1), F(2, 5), F(1)]) == "keep"        # sick week: average 80%, keep
    assert decide([F(1, 2), F(2, 5), F(9, 20)]) == "down"
    assert decide([F(2, 5)]) == "down"                    # week 2 can already say try less
    assert decide([F(19, 20), F(3, 5), F(3, 4)]) == "keep"


def test_friendly_numbers():
    assert _friendly(Decimal("13.4")) == 15 and _friendly(Decimal("7.3")) == 7
    assert _friendly(Decimal("1.3")) == Decimal("1.5") and _friendly(Decimal(4321)) == 4300


def test_numeric_steps_down_by_about_half():
    t = tip_for(numeric("", "Read", Decimal(30), "pages"), [F(1, 2), F(2, 5), F(9, 20)])
    assert (t.move, t.target, t.percent) == ("down", Decimal(15), 45)
    assert t.note == "-# last 3 weeks 45% → try 15 pages"


def test_flexible_steps_up_one_and_respects_days():
    t = tip_for(flexible("", "Gym", 4), [F(1), F(1), F(1)])
    assert (t.move, t.target, t.advice) == ("up", Decimal(5), "try 5x")
    full = tip_for(flexible("", "Gym", 7), [F(1), F(1)])
    assert full.move == "keep" and full.advice == "keep it"


def test_habit_tip_is_text_only():
    up = tip_for(habit("", "Walk", WEEKDAYS), [F(1), F(1)])
    assert up.target is None and up.advice == "try one more day"
    down = tip_for(habit("", "Walk", WEEKDAYS), [F(1, 5)])
    assert down.advice == "try one less day" and down.note == "-# last week 20% → try one less day"


def test_one_time_goals_get_no_tip():
    assert tip_for(one_time("", "Call mom"), [F(0)]) is None


def test_modal_heading_fits_discord():
    t = tip_for(numeric("", "Steps", Decimal(10000), "steps"), [F(1, 5), F(1, 5), F(1, 5)])
    assert len(t.short) <= 45 and t.short.startswith("Last 3 weeks 20%")


def test_setup_shows_note_under_goal():
    g = numeric("k1", "Read", Decimal(30), "pages")
    theme = Theme("Test", "blue", "🟦", "#3366ff", "q", "l")
    text, _ = render_setup(week=WeekId(2027, 1), theme=theme, tz=ZoneInfo("America/Chicago"), goals=[g], groups=[],
                           active_days=WEEKDAYS, tips={"k1": "-# last week 45% → try 15 pages"})
    lines = text.splitlines()
    i = next(n for n, x in enumerate(lines) if "Read" in x)
    assert lines[i + 1] == "-# last week 45% → try 15 pages"
