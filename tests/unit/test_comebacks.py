from datetime import date, timedelta

from momentum_fleet.domain.comebacks import comeback_days

MON = date(2027, 1, 4)
WEEK = [MON + timedelta(days=i) for i in range(7)]


def test_missed_monday_then_on_time_rest_of_week():
    reports = {d: True for d in WEEK[1:]}
    assert comeback_days(WEEK, reports) == 6


def test_late_report_counts_as_a_miss_and_too_few_days_after():
    reports = {d: True for d in WEEK}
    reports[WEEK[4]] = False                       # Friday checked in late
    assert comeback_days(WEEK, reports) == 0       # only Sat, Sun after it
    assert comeback_days(WEEK, reports, min_days=2) == 2


def test_no_miss_is_not_a_comeback_and_a_later_miss_resets():
    assert comeback_days(WEEK, {d: True for d in WEEK}) == 0
    reports = {d: True for d in WEEK if d != WEEK[0] and d != WEEK[6]}
    assert comeback_days(WEEK, reports) == 0       # missed Sunday again
