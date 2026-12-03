from datetime import UTC, datetime
from decimal import Decimal

import pytest

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.goals import ALL_DAYS, WEEKDAYS, GoalType, validate_goal
from momentum_fleet.scheduler.jobs import announcement_due
from momentum_fleet.services.goal_form import GoalForm, form_of, parse_form


def form(spec, title="Goal", group=""):
    return GoalForm(title, "", group, spec, "")


@pytest.mark.parametrize("goal_type, spec, check", [
    (GoalType.HABIT, "", lambda g: g.eligible_days == WEEKDAYS and g.target == 5),
    (GoalType.HABIT, "Mon, Wed, Fri", lambda g: g.target == 3),
    (GoalType.FLEXIBLE, "4", lambda g: g.target == 4 and g.eligible_days == ALL_DAYS and not g.allow_multi),
    (GoalType.FLEXIBLE, "6 multi Mon-Fri", lambda g: g.allow_multi and g.eligible_days == WEEKDAYS),
    (GoalType.FLEXIBLE, "3x", lambda g: g.target == 3),
    (GoalType.NUMERIC, "55,000 steps", lambda g: g.target == Decimal(55000) and g.unit == "steps"),
    (GoalType.NUMERIC, "1.5 hours", lambda g: g.target == Decimal("1.5")),
    (GoalType.ONE_TIME, "", lambda g: g.due_day is None),
    (GoalType.ONE_TIME, "Wed strict", lambda g: g.due_day == 2 and g.strict_due),
])
def test_parse_form(goal_type, spec, check):
    g = parse_form(goal_type, form(spec))
    assert check(g) and validate_goal(g).ok
    again = parse_form(goal_type, form_of(g))  # edit form round-trips
    assert (again.target, again.eligible_days, again.unit, again.due_day, again.allow_multi) == (
        g.target, g.eligible_days, g.unit, g.due_day, g.allow_multi)


@pytest.mark.parametrize("goal_type, spec", [
    (GoalType.FLEXIBLE, "often"), (GoalType.NUMERIC, "300"), (GoalType.ONE_TIME, "Mon-Wed"),
    (GoalType.HABIT, "Someday"),
])
def test_parse_form_errors(goal_type, spec):
    with pytest.raises(ValueError):
        parse_form(goal_type, form(spec))


def test_title_whitespace_normalized():
    assert parse_form(GoalType.HABIT, form("", title="  Drink   water ")).title == "Drink water"


def test_announcement_due_window():
    sunday_8am_chi = datetime(2027, 1, 3, 14, 0, tzinfo=UTC)
    week, at = announcement_due("sunday", "08:00", "America/Chicago", sunday_8am_chi)
    assert week == WeekId(2027, 1) and at == sunday_8am_chi
    assert announcement_due("sunday", "08:00", "America/Chicago", datetime(2027, 1, 3, 13, 59, tzinfo=UTC)) is None
    assert announcement_due("sunday", "08:00", "America/Chicago", datetime(2027, 1, 3, 20, 0, tzinfo=UTC)) is None
    assert announcement_due("saturday", "08:00", "America/Chicago", sunday_8am_chi) is None
