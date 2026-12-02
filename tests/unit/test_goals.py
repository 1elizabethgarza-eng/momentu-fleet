from decimal import Decimal

import pytest

from momentum_fleet.domain.goals import (
    ALL_DAYS,
    WEEKDAYS,
    GoalDef,
    GoalType,
    flexible,
    format_amount,
    habit,
    is_valid_emoji,
    numeric,
    one_time,
    parse_amount,
    truncate_display,
    validate_goal,
    validate_goal_set,
)


def test_valid_goals():
    for g in [habit("a", "Water", WEEKDAYS, emoji="💧"), flexible("b", "Gym", 4, emoji="🏋️"),
              one_time("c", "Taxes", due_day=3, strict=True), numeric("d", "Pages", 300, "pages", emoji="📖")]:
        assert validate_goal(g).ok, validate_goal(g).errors


def test_flexible_unattainable_target():
    assert not validate_goal(flexible("g", "Gym", 4, days=frozenset({0, 2, 4}))).ok
    assert validate_goal(flexible("g", "Gym", 4, days=frozenset({0, 2, 4}), allow_multi=True)).ok


def test_zero_target_and_missing_unit_rejected():
    assert not validate_goal(GoalDef("x", "X", GoalType.NUMERIC, Decimal(0), unit="pages")).ok
    assert not validate_goal(numeric("x", "X", 10, "")).ok


def test_lengths():
    assert not validate_goal(flexible("g", "x" * 101, 1)).ok
    assert not validate_goal(flexible("g", "Gym", 1, description="d" * 501)).ok
    assert validate_goal(flexible("g", "Gym", 1, description="d" * 500)).ok


@pytest.mark.parametrize("e", ["💧", "🏋️", "🏋🏽‍♀️", "👨‍👩‍👧", "🇲🇽", "1️⃣", "❤️", ""])
def test_emoji_valid(e):
    assert is_valid_emoji(e)


@pytest.mark.parametrize("e", ["abc", "<:custom:123>", "💧 💧", "x💧", "💧" * 11])
def test_emoji_invalid(e):
    assert not is_valid_emoji(e)


def test_goal_set_requires_goals_and_days_and_caps():
    assert not validate_goal_set([], WEEKDAYS).ok
    assert not validate_goal_set([flexible("g", "Gym", 1)], frozenset()).ok
    many = [flexible(str(i), f"Goal {i}", 1) for i in range(51)]
    assert not validate_goal_set(many, ALL_DAYS).ok
    assert validate_goal_set(many[:50], ALL_DAYS).ok
    assert validate_goal_set(many[:25], ALL_DAYS).ok


def test_duplicate_titles_in_same_group():
    goals = [flexible("a", "Gym", 1, group="Health"), flexible("b", "gym", 1, group="health")]
    assert not validate_goal_set(goals, ALL_DAYS).ok
    goals[1] = flexible("b", "Gym", 1, group="Work")
    assert validate_goal_set(goals, ALL_DAYS).ok


def test_habit_on_rest_day_warns():
    r = validate_goal_set([habit("w", "Water", ALL_DAYS)], WEEKDAYS)
    assert r.ok and r.warnings and "Sat, Sun" in r.warnings[0]


def test_parse_amount():
    assert parse_amount("1,250") == Decimal(1250)
    assert parse_amount("1.5") == Decimal("1.5")
    assert str(parse_amount("100")) == "100"
    for bad in ["", "abc", "-1", "1.234", "2000000", "NaN", "inf"]:
        with pytest.raises(ValueError):
            parse_amount(bad)


def test_format_amount():
    assert format_amount(Decimal("55000")) == "55,000"
    assert format_amount(Decimal("1.50")) == "1.5"


def test_truncate_preserves_short_and_marks_long():
    assert truncate_display("Gym", 20) == "Gym"
    t = truncate_display("Read twenty pages of a novel", 20)
    assert t.endswith("…") and len(t) <= 20
