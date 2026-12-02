from decimal import Decimal
from fractions import Fraction

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.domain.goals import WEEKDAYS, flexible, habit, numeric, one_time
from momentum_fleet.domain.scoring import attendance, format_percent, round_display, score_week

W = WeekId(2027, 1)
D = W.days()  # Mon..Sun


def done(key, i, amount=1):
    return Entry(key, D[i], EntryStatus.DONE, Decimal(str(amount)))


def test_spec_example_80_6_percent_and_1_of_3():
    reading = numeric("r", "Reading", 300, "pages")
    gym = flexible("g", "Gym", 4)
    med = habit("m", "Meditation", WEEKDAYS)
    entries = [done("r", 0, 120), done("r", 2, 80)]
    entries += [done("g", 0), done("g", 2), done("g", 4)]
    entries += [done("m", i) for i in range(5)]
    s = score_week([reading, gym, med], entries, W)
    assert s.progress == Fraction(100) * (Fraction(2, 3) + Fraction(3, 4) + 1) / 3  # 80.555...
    assert str(round_display(s.progress, 1)) == "80.6"
    assert str(round_display(s.progress, 2)) == "80.56"
    assert (s.completed, s.total) == (1, 3)


def test_partial_credit_290_of_300():
    reading = numeric("r", "Reading", 300, "pages")
    s = score_week([reading], [done("r", 0, 290)], W)
    assert s.goals[0].score == Fraction(29, 30)
    assert s.completed == 0


def test_overachievement_capped_but_reported():
    gym = flexible("g", "Gym", 2, allow_multi=True)
    s = score_week([gym], [done("g", 0, 3), done("g", 1, 2)], W)
    assert s.goals[0].score == 1
    assert s.goals[0].overachievement == Fraction(5, 2)
    assert s.progress == 100


def test_no_raw_unit_sum_equal_weight():
    steps = numeric("s", "Steps", 55000, "steps")
    water = habit("w", "Water", WEEKDAYS)
    s = score_week([steps, water], [done("s", 0, 55000)], W)
    assert s.progress == 50  # 1.0 and 0.0 averaged — not 55000 + 0 / 55005


def test_habit_counts_distinct_dates_not_clicks():
    water = habit("w", "Water", WEEKDAYS)
    entries = [done("w", 0), done("w", 0), done("w", 1)]
    assert score_week([water], entries, W).goals[0].actual == 2


def test_habit_ignores_non_scheduled_day():
    water = habit("w", "Water", WEEKDAYS)
    assert score_week([water], [done("w", 5)], W).goals[0].actual == 0


def test_one_time_strict_and_flexible():
    strict = one_time("t", "Taxes", due_day=2, strict=True)
    loose = one_time("u", "Call mom", due_day=2)
    entries = [done("t", 4), done("u", 4)]  # both done Friday, after Wednesday due day
    s = score_week([strict, loose], entries, W)
    assert s.goals[0].actual == 0 and s.goals[1].actual == 1


def test_decimal_hours_no_float_error():
    hours = numeric("h", "Study", "3", "hours")
    entries = [done("h", 0, "0.1"), done("h", 1, "0.2"), done("h", 2, "2.7")]
    s = score_week([hours], entries, W)
    assert s.goals[0].actual == Decimal("3.0") and s.goals[0].completed


def test_flexible_single_per_day_caps_daily_instances():
    gym = flexible("g", "Gym", 4)
    assert score_week([gym], [done("g", 0, 1), done("g", 1, 1)], W).goals[0].actual == 2


def test_no_goals_is_not_registered():
    s = score_week([], [], W)
    assert s.progress is None and not s.registered
    assert format_percent(s.progress, 1) == "N/A"


def test_display_rounding_half_up():
    assert format_percent(Fraction(1105, 20), 0) == "55%"   # 55.25
    assert format_percent(Fraction(111, 2), 0) == "56%"     # 55.5 -> 56
    assert format_percent(Fraction(2900, 36), 1) == "80.6%"


def test_attendance_constancy_and_punctuality():
    required = D[:5]
    reports = {D[0]: True, D[1]: True, D[2]: True, D[3]: False, D[5]: True}  # Fri unreported, Sat optional
    a = attendance(required, reports)
    assert (a.required, a.submitted, a.on_time, a.late, a.unreported, a.optional_reports) == (5, 4, 3, 1, 1, 1)
    assert a.constancy == 80 and a.punctuality == 60


def test_attendance_no_required_days_is_na():
    a = attendance([], {D[5]: True})
    assert a.constancy is None and a.punctuality is None and a.optional_reports == 1


def test_attendance_exempt_days_leave_denominator():
    a = attendance(D[:5], {D[0]: True}, exempt_days=D[2:5])
    assert a.required == 2 and a.constancy == 50
