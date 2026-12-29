"""⚓ Your day on deck: who gets which two weekdays (owner 2026-12-28)."""

from itertools import product

from momentum_fleet.domain.buddies import TURN_DAYS, turn_days


def test_nobody_on_a_boat_shares_a_day_and_sunday_is_free():
    for members, week in product(((1, 2, 3), (7, 9), (5,)), range(6)):
        got = turn_days(members, {}, week)
        assert sorted(got) == list(members)
        days = [d for pair in got.values() for d in pair]
        assert len(days) == len(set(days)) == 2 * len(members) and 6 not in days
        assert sorted(got.values()) == list(TURN_DAYS[:len(members)])           # boats of two: no weekend


def test_saturday_moves_around():
    last, saturdays = {}, []
    for week in range(9):
        got = turn_days((1, 2, 3), last, week)
        last = {u: TURN_DAYS.index(d) for u, d in got.items()}
        saturdays.append(next(u for u, d in got.items() if 5 in d))
    assert all(a != b for a, b in zip(saturdays, saturdays[1:], strict=False)) and set(saturdays) == {1, 2, 3}


def test_the_order_of_the_members_does_not_matter():
    assert turn_days((3, 1, 2), {1: 2}, 5) == turn_days((1, 2, 3), {1: 2}, 5)
