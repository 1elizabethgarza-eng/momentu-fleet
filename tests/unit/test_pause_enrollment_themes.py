from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from momentum_fleet.domain import calendar as cal
from momentum_fleet.domain import enrollment as en
from momentum_fleet.domain import pause as pz
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.themes import load_library, progress_bar

CHI = cal.get_zone("America/Chicago")
ROOT = Path(__file__).resolve().parents[2]


def utc(*a):
    return datetime(*a, tzinfo=UTC)


# ---------------------------------------------------------------- enrollment

def test_tracker_publish_monday_or_immediately():
    w = WeekId(2027, 2)
    sunday_confirm = utc(2027, 1, 10, 20, 0)
    monday_confirm = utc(2027, 1, 11, 15, 0)
    assert en.tracker_due_at(w, CHI, sunday_confirm) == sunday_confirm     # right away, even on Sunday
    assert en.tracker_due_at(w, CHI, monday_confirm) == monday_confirm


def test_first_reportable_date_and_required_days():
    w = WeekId(2027, 2)
    assert en.first_reportable_date(w, CHI, utc(2027, 1, 10, 20, 0)) == w.monday
    assert en.first_reportable_date(w, CHI, utc(2027, 1, 11, 15, 0)) == w.monday
    assert en.required_days(w, frozenset({0, 2, 4}), w.monday) == [w.days()[0], w.days()[2], w.days()[4]]


def test_can_confirm_and_edit_freeze():
    w = WeekId(2027, 2)
    inside = utc(2027, 1, 10, 20, 0)
    assert en.can_confirm(w, CHI, inside, 3, frozenset({0})) == []
    assert en.can_confirm(w, CHI, utc(2027, 1, 11, 18, 0), 3, frozenset({0}))  # closed at noon
    assert en.can_confirm(w, CHI, inside, 0, frozenset({0}))
    assert en.can_edit_definitions(w, CHI, inside, has_entries=False)
    assert not en.can_edit_definitions(w, CHI, inside, has_entries=True)


# ---------------------------------------------------------------- pause + return reminder

def test_pause_plan_validation():
    today = date(2027, 1, 6)
    assert pz.validate_plan(today, None, today)
    assert pz.validate_plan(today, today, today)
    assert pz.validate_plan(today - timedelta(days=1), today + timedelta(days=3), today)
    assert pz.validate_plan(today, today + timedelta(days=200), today)
    assert pz.validate_plan(today, today + timedelta(days=7), today) == []


def test_return_reminder_time_and_expiry():
    plan = pz.PausePlan(date(2027, 1, 6), date(2027, 1, 17))  # returns Sunday Jan 17
    assert pz.return_reminder_at(plan, CHI) == utc(2027, 1, 17, 15, 0)        # 09:00 CST
    assert pz.return_reminder_expires(plan, CHI) == utc(2027, 1, 18, 6, 0)    # local midnight
    assert pz.return_reminder_dedupe_key(7, plan) == "pause_return:7:2027-01-17"


def test_return_context_respects_window():
    sunday_9am = utc(2027, 1, 17, 15, 0)
    ctx = pz.return_context(CHI, sunday_9am)
    assert ctx.window_open and ctx.week == WeekId(2027, 3)
    wednesday_9am = utc(2027, 1, 20, 15, 0)
    ctx = pz.return_context(CHI, wednesday_9am)
    assert not ctx.window_open and ctx.week is None
    assert ctx.next_opening == cal.registration_opens(WeekId(2027, 4), CHI)


def test_sunday_return_replaces_generic_registration_reminder():
    plan = pz.PausePlan(date(2027, 1, 6), date(2027, 1, 17))
    assert pz.suppresses_sunday_reminder(plan, CHI, utc(2027, 1, 17, 15, 0))
    weekday_plan = pz.PausePlan(date(2027, 1, 6), date(2027, 1, 13))
    assert not pz.suppresses_sunday_reminder(weekday_plan, CHI, utc(2027, 1, 13, 15, 0))


def test_pause_covers_and_exemptions_are_prospective():
    w = WeekId(2027, 2)
    plan = pz.PausePlan(w.days()[1], w.days()[5])   # Tue..Fri paused, back Saturday
    assert plan.covers(w.days()[1]) and not plan.covers(w.days()[5])
    approved_wed = w.days()[2]
    assert pz.exempt_dates(plan, w, approved_wed) == w.days()[2:5]
    assert pz.PausePlan(w.monday, w.sunday + timedelta(days=1)).covers_week(w)


# ---------------------------------------------------------------- themes

def test_theme_library_rotation_and_override():
    lib = load_library(ROOT / "themes.toml")
    first = lib.for_week(WeekId(2027, 1))
    assert first.name == "Courage"
    assert lib.for_week(WeekId(2027, 2)).name == "Consistency"
    assert lib.for_week(WeekId(2027, 7)).name == "Courage"           # 6-theme cycle
    assert lib.for_week(WeekId(2026, 53)).name == "Purpose"          # before the anchor wraps
    assert lib.for_week(WeekId(2027, 1), override="Growth").name == "Growth"


def test_courage_line_is_approved_copy():
    lib = load_library(ROOT / "themes.toml")
    assert lib.by_name("Courage").line == (
        "This week, orange represents courage. Let every square you fill remind you to act despite your fears."
    )


def test_progress_bar():
    lib = load_library(ROOT / "themes.toml")
    t = lib.by_name("Courage")
    assert progress_bar(55.3, t) == "🟧🟧🟧⬛⬛"
    assert progress_bar(0, t) == "⬛⬛⬛⬛⬛"
    assert progress_bar(0.5, t) == "🟧⬛⬛⬛⬛"
    assert progress_bar(99.9, t) == "🟧🟧🟧🟧⬛"
    assert progress_bar(100, t) == "🟧🟧🟧🟧🟧"
