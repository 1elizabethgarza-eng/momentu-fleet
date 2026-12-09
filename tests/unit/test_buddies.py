"""Accountability buddy pairing rules (pure domain logic)."""

from collections import Counter
from zoneinfo import ZoneInfo

from momentum_fleet.domain.buddies import Candidate, History, make_groups, pairing_instant, place_alone
from momentum_fleet.domain.calendar import WeekId

W1 = WeekId(2027, 1)


def members(groups):
    return Counter(u for g in groups for u in g.members)


def test_everyone_in_exactly_one_crew_of_three_twos_only_for_leftovers():
    """Owner 2026-12-09: crews of three; 4 -> 2+2, 5 -> 3+2, 7 -> 3+2+2."""
    for n in range(2, 16):
        groups = make_groups([Candidate(u) for u in range(1, n + 1)], seed=7)
        assert members(groups) == Counter(range(1, n + 1))
        sizes = sorted(len(g.members) for g in groups)
        twos = {0: 0, 1: 2, 2: 1}[n % 3]
        assert sizes == [2] * twos + [3] * ((n - 2 * twos) // 3)


def test_one_or_zero_members():
    assert make_groups([]) == []
    (only,) = make_groups([Candidate(5)])
    assert only.members == (5,)


def test_deterministic_for_a_seed():
    cands = [Candidate(u) for u in range(10)]
    assert make_groups(cands, seed=3) == make_groups(cands, seed=3)


def test_strict_members_paired_together_first():
    cands = [Candidate(1, True), Candidate(2, True), Candidate(3), Candidate(4), Candidate(5)]
    groups = make_groups(cands, seed=1)
    strict = [g for g in groups if g.strict]
    assert [g.members for g in strict] == [(1, 2)]
    assert members(groups) == Counter([1, 2, 3, 4, 5])


def test_lone_strict_member_joins_the_normal_pool():
    groups = make_groups([Candidate(1, True), Candidate(2), Candidate(3)], seed=1)
    assert [g.members for g in groups] == [(1, 2, 3)] and not groups[0].strict


def test_strict_pair_never_three_weeks_in_a_row():
    pair = frozenset((1, 2))
    history = History(last_week=frozenset({pair}), week_before=frozenset({pair}))
    cands = [Candidate(1, True), Candidate(2, True), Candidate(3), Candidate(4)]
    for seed in range(20):
        groups = make_groups(cands, history, seed=seed)
        assert all(set(g.members) != {1, 2} for g in groups)


def test_strict_pair_two_weeks_in_a_row_is_allowed_when_it_is_the_only_strict_option():
    pair = frozenset((1, 2))
    groups = make_groups([Candidate(1, True), Candidate(2, True), Candidate(3), Candidate(4)],
                         History(last_week=frozenset({pair})), seed=2)
    assert (1, 2) in [g.members for g in groups]


def test_avoids_last_weeks_partner_when_possible():
    last = frozenset({frozenset((1, 2)), frozenset((3, 4))})
    for seed in range(20):
        groups = make_groups([Candidate(u) for u in (1, 2, 3, 4)], History(last_week=last), seed=seed)
        assert {g.members for g in groups}.isdisjoint({(1, 2), (3, 4)})


def test_blocked_pairs_are_never_matched_when_avoidable():
    for seed in range(20):
        groups = make_groups([Candidate(u) for u in (1, 2, 3, 4)], blocked={frozenset((1, 2))}, seed=seed)
        assert all(not {1, 2} <= set(g.members) for g in groups)


def test_pairing_waits_for_the_westernmost_member():
    chicago, la = ZoneInfo("America/Chicago"), ZoneInfo("America/Los_Angeles")
    only_chi = pairing_instant(W1, [chicago])
    both = pairing_instant(W1, [chicago, la, ZoneInfo("Asia/Kolkata")])
    assert only_chi.astimezone(chicago).hour == 13
    assert both.astimezone(chicago).hour == 15 and both.astimezone(la).hour == 13
    assert pairing_instant(W1, []) is None


def test_place_alone_prefers_matching_mode_and_smallest_group():
    groups = {10: ((1, 2), False), 11: ((3, 4), True), 12: ((5, 6, 7), False)}
    assert place_alone(True, groups, member=9).group_id == 11
    assert place_alone(False, groups, member=9).group_id == 10
    assert place_alone(False, {12: ((5, 6, 7), False)}, member=9).group_id is None   # full: finish solo
    assert place_alone(False, groups, blocked={frozenset((9, 1))}, member=9).group_id == 11


def test_strict_members_stay_in_a_strict_crew_even_if_two_were_together_last_week():
    """Strict crews first: repeating a Strict partner once beats breaking Strict members up."""
    last = frozenset({frozenset((1, 3)), frozenset((2, 4))})
    before = frozenset({frozenset((1, 2))})
    cands = [Candidate(1, True), Candidate(2, True), Candidate(3, True), Candidate(4), Candidate(5), Candidate(6)]
    for seed in range(10):
        groups = make_groups(cands, History(last_week=last, week_before=before), seed=seed)
        strict = [set(g.members) for g in groups if g.strict]
        assert strict == [{1, 2, 3}]
