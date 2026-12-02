from datetime import UTC, date, datetime, timedelta

import pytest

from momentum_fleet.domain import calendar as cal
from momentum_fleet.domain.calendar import WeekId

CHI = cal.get_zone("America/Chicago")
KOL = cal.get_zone("Asia/Kolkata")
KTM = cal.get_zone("Asia/Kathmandu")
LON = cal.get_zone("Europe/London")
AKL = cal.get_zone("Pacific/Auckland")
HNL = cal.get_zone("Pacific/Honolulu")


def utc(*a):
    return datetime(*a, tzinfo=UTC)


# ---------------------------------------------------------------- ISO weeks

def test_week_id_roundtrip_and_bounds():
    w = WeekId.parse("2027-W01")
    assert str(w) == "2027-W01" and w.short == "W01"
    assert w.monday == date(2027, 1, 4) and w.sunday == date(2027, 1, 10)
    assert WeekId.of(date(2027, 1, 10)) == w


def test_week_53_and_year_crossing():
    w53 = WeekId.parse("2026-W53")  # 2026 has 53 ISO weeks
    assert w53.monday == date(2026, 12, 28)
    assert w53.sunday == date(2027, 1, 3)
    assert w53.next() == WeekId(2027, 1)
    assert WeekId(2027, 1).prev() == w53
    with pytest.raises(ValueError):
        WeekId(2027, 53)  # 2027 has only 52


def test_week_ordinal_monotonic():
    w = WeekId(2026, 52)
    assert w.next().ordinal() == w.ordinal() + 1
    assert w.next().next().ordinal() == w.ordinal() + 2


# ---------------------------------------------------------------- time zones

@pytest.mark.parametrize("bad", ["CST", "IST", "EST", "US/Central", "GMT+5", "Chicago", "", "America/Nowhere"])
def test_ambiguous_or_invalid_timezones_rejected(bad):
    assert not cal.is_valid_timezone(bad)
    with pytest.raises(ValueError):
        cal.get_zone(bad)


@pytest.mark.parametrize("good", ["America/Chicago", "Europe/London", "Asia/Kolkata", "Asia/Kathmandu", "UTC"])
def test_valid_timezones(good):
    assert cal.is_valid_timezone(good)


def test_timezone_search_limits_and_matches():
    assert len(cal.search_timezones("")) <= 25
    assert "Asia/Kolkata" in cal.search_timezones("kolk")
    assert "America/Chicago" in cal.search_timezones("chic")
    assert len(cal.search_timezones("a")) == 25


# ---------------------------------------------------------------- check-in deadline (D+1 local noon)

def test_deadline_chicago_boundary_seconds():
    d = date(2027, 1, 4)  # Monday
    deadline = cal.checkin_deadline(d, CHI)
    assert deadline == utc(2027, 1, 5, 18, 0)  # Tue 12:00 CST
    assert cal.is_on_time(deadline - timedelta(seconds=1), d, CHI)   # 11:59:59 on time
    assert not cal.is_on_time(deadline, d, CHI)                       # 12:00:00 late


@pytest.mark.parametrize(
    "tz,expected",
    [
        (KOL, utc(2027, 1, 5, 6, 30)),   # +05:30
        (KTM, utc(2027, 1, 5, 6, 15)),   # +05:45
        (LON, utc(2027, 1, 5, 12, 0)),
        (AKL, utc(2027, 1, 4, 23, 0)),   # +13 in January (NZDT)
        (HNL, utc(2027, 1, 5, 22, 0)),   # -10
    ],
)
def test_deadline_international(tz, expected):
    assert cal.checkin_deadline(date(2027, 1, 4), tz) == expected


def test_deadline_across_us_dst_start_is_not_24h_shortcut():
    # US DST starts Sun 2027-03-14. Saturday's check-in is due Sunday noon CDT (17:00 UTC).
    sat = date(2027, 3, 13)
    assert cal.checkin_deadline(sat, CHI) == utc(2027, 3, 14, 17, 0)
    fri_deadline = cal.checkin_deadline(date(2027, 3, 12), CHI)  # Sat noon CST = 18:00 UTC
    assert cal.checkin_deadline(sat, CHI) - fri_deadline == timedelta(hours=23)


def test_deadline_across_eu_dst_and_us_dst_end():
    # UK BST starts Sun 2027-03-28; US DST ends Sun 2027-11-07.
    assert cal.checkin_deadline(date(2027, 3, 27), LON) == utc(2027, 3, 28, 11, 0)
    assert cal.checkin_deadline(date(2027, 11, 6), CHI) == utc(2027, 11, 7, 18, 0)


def test_sunday_checkin_due_monday_noon_and_equals_week_finalization():
    w = WeekId(2027, 1)
    assert cal.checkin_deadline(w.sunday, CHI) == cal.week_finalize_instant(w, CHI)
    assert cal.week_finalize_instant(w, CHI) == utc(2027, 1, 11, 18, 0)


def test_reminder_at_9am_local_next_day():
    assert cal.reminder_instant(date(2027, 1, 4), CHI) == utc(2027, 1, 5, 15, 0)
    assert cal.reminder_instant(date(2027, 1, 4), KOL) == utc(2027, 1, 5, 3, 30)


# ---------------------------------------------------------------- registration window

def test_registration_window_chicago():
    w = WeekId(2027, 2)  # Mon Jan 11
    opens, closes = cal.registration_opens(w, CHI), cal.registration_closes(w, CHI)
    assert opens == utc(2027, 1, 10, 6, 0)   # Sun 00:00 CST
    assert closes == utc(2027, 1, 11, 18, 0)  # Mon 12:00 CST (exclusive)
    assert not cal.registration_open(w, CHI, opens - timedelta(seconds=1))
    assert cal.registration_open(w, CHI, opens)
    assert cal.registration_open(w, CHI, closes - timedelta(seconds=1))  # Mon 11:59:59
    assert not cal.registration_open(w, CHI, closes)                     # Mon 12:00 closed


def test_registration_opens_at_each_members_own_midnight():
    w = WeekId(2027, 2)
    # Auckland's Sunday midnight happens ~19 hours before Chicago's.
    assert cal.registration_opens(w, AKL) == utc(2027, 1, 9, 11, 0)
    assert cal.registration_opens(w, AKL) < cal.registration_opens(w, CHI)


def test_enrollable_week():
    assert cal.enrollable_week(CHI, utc(2027, 1, 9, 18, 0)) is None               # Saturday
    assert cal.enrollable_week(CHI, utc(2027, 1, 10, 18, 0)) == WeekId(2027, 2)   # Sunday noon
    assert cal.enrollable_week(CHI, utc(2027, 1, 11, 17, 0)) == WeekId(2027, 2)   # Monday 11 AM
    assert cal.enrollable_week(CHI, utc(2027, 1, 11, 18, 0)) is None              # Monday noon
    assert cal.enrollable_week(CHI, utc(2027, 1, 13, 18, 0)) is None              # Wednesday


def test_next_registration_opening():
    wed = utc(2027, 1, 13, 18, 0)
    assert cal.next_registration_opening(CHI, wed) == cal.registration_opens(WeekId(2027, 3), CHI)
    sun = utc(2027, 1, 10, 18, 0)
    assert cal.next_registration_opening(CHI, sun) == cal.registration_opens(WeekId(2027, 2), CHI)


def test_tracker_publish_monday_midnight():
    assert cal.tracker_publish_instant(WeekId(2027, 2), CHI) == utc(2027, 1, 11, 6, 0)


def test_display_formats():
    assert cal.format_deadline(date(2027, 1, 4), CHI) == "Tue, Jan 5 · 11:59 AM"
    assert cal.format_date(date(2027, 1, 5)) == "Tue, Jan 5"
