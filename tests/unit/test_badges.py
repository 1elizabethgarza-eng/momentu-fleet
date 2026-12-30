from fractions import Fraction

from momentum_fleet.domain.badges import PastWeek, badge_line, streak
from momentum_fleet.domain.calendar import WeekId

W10 = WeekId(2027, 10)


def past(n, *, every=True, progress=80):
    return PastWeek(WeekId(2027, n), every, Fraction(progress))


def test_streak_counts_back_to_back_full_weeks_only():
    assert streak(W10, [past(9), past(8), past(7, every=False), past(6)]) == 2
    assert streak(W10, [past(8), past(7)]) == 0          # a gap week breaks it
    assert streak(W10, []) == 0


def test_badge_line_streak_best_and_perfect():
    assert badge_line(W10, Fraction(50), [past(9, progress=92), past(8)]) == (
        "🔥 2-week check-in streak · 🏆 My best so far: 92%")
    assert badge_line(W10, Fraction(100), [past(9, every=False, progress=70)]) == "🏆 New personal best! · ✨ Perfect week!"


def test_no_badges_for_a_first_week_or_a_single_full_week():
    assert badge_line(W10, Fraction(40), []) == ""
    assert badge_line(W10, Fraction(0), [past(9, progress=0)]) == ""
    assert badge_line(W10, None, [past(9, progress=60)]) == "🏆 My best so far: 60%"


def test_country_flags_from_free_text():
    from momentum_fleet.domain.flags import country_code, flag
    cases = {"Toronto, Canada, 29": "CA", "Austin, TX, 34": "US", "Monterrey, México": "MX", "Houston Texas": "US",
             "Bogota, Colombbia": "CO", "UK": "GB", "Madrid, España": "ES", "San Juan, PR": "PR",
             "Manila, Philipines": "PH", "29": None, "": None, "Chicago": None}
    assert {t: country_code(t) for t in cases} == cases
    assert flag("CA") == "🇨🇦"
