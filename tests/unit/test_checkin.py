from decimal import Decimal

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.checkin import (
    CellState,
    Entry,
    EntryStatus,
    can_skip,
    cell_state,
    normalize_amount,
    positive_goals,
    unspecified_goals,
    validate_entry,
    zero_progress_entries,
)
from momentum_fleet.domain.goals import WEEKDAYS, flexible, habit, numeric, one_time

W = WeekId(2027, 1)
D = W.days()
DONE, MISSED, SKIP = EntryStatus.DONE, EntryStatus.MISSED, EntryStatus.SKIP


def v(goal, i, status, amount=None, today=6, first=0, existing=()):
    return validate_entry(goal, D[i], status, amount, week=W, today_local=D[today], first_allowed=D[first],
                          existing=existing)


def test_future_and_pre_enrollment_dates_rejected():
    g = flexible("g", "Gym", 3)
    assert "future" in v(g, 3, DONE, Decimal(1), today=2)[0]
    assert "before you joined" in v(g, 0, DONE, Decimal(1), first=1)[0]


def test_habit_skip_rejected_missed_ok():
    water = habit("w", "Water", WEEKDAYS)
    assert v(water, 1, SKIP)
    assert v(water, 1, MISSED) == []
    assert v(water, 5, DONE)  # Saturday is not scheduled


def test_flexible_skip_allowed_only_while_attainable():
    gym = flexible("g", "Gym", 4)  # 7 eligible days, one per day
    assert can_skip(gym, D[0], W, [])            # 6 days left, need 4
    assert can_skip(gym, D[2], W, [])            # 4 days left, need 4
    assert not can_skip(gym, D[3], W, [])        # 3 days left, need 4
    entries = [Entry("g", D[0], DONE, Decimal(1))]
    assert can_skip(gym, D[3], W, entries)       # 3 left, need 3
    assert not can_skip(gym, D[6], W, entries)   # Sunday: nothing left


def test_one_time_skip_before_due_only():
    task = one_time("t", "Taxes", due_day=2, strict=True)
    assert can_skip(task, D[1], W, [])
    assert not can_skip(task, D[2], W, [])       # due day itself, strict


def test_numeric_amount_validation():
    pages = numeric("p", "Pages", 300, "pages")
    assert v(pages, 0, DONE, Decimal("50")) == []
    assert v(pages, 0, DONE, Decimal("0"))           # Done needs > 0
    assert v(pages, 0, DONE, Decimal("1.234"))       # too many decimals
    assert v(pages, 0, DONE, None)


def test_flexible_session_counts():
    gym = flexible("g", "Gym", 4)
    multi = flexible("m", "Walks", 10, allow_multi=True)
    assert v(gym, 0, DONE, Decimal(2))               # one per day only
    assert v(multi, 0, DONE, Decimal(2)) == []
    assert v(multi, 0, DONE, Decimal("1.5"))


def test_normalize_amount_binary_and_quantity():
    assert normalize_amount(habit("w", "W", WEEKDAYS), DONE, Decimal(5)) == 1
    assert normalize_amount(numeric("p", "P", 300, "pages"), DONE, Decimal("70")) == 70
    assert normalize_amount(numeric("p", "P", 300, "pages"), MISSED, Decimal("70")) == 0


def test_zero_progress_marks_habits_missed_flexible_skip():
    goals = [habit("w", "Water", WEEKDAYS), flexible("g", "Gym", 3), numeric("p", "Pages", 100, "pages")]
    out = {e.goal_key: e.status for e in zero_progress_entries(goals, D[1], W, [])}
    assert out == {"w": MISSED, "g": SKIP, "p": SKIP}


def test_unspecified_goals_never_invented():
    goals = [habit("w", "Water", WEEKDAYS), flexible("g", "Gym", 3)]
    draft = [Entry("w", D[0], DONE, Decimal(1))]
    assert [g.lineage_key for g in unspecified_goals(goals, D[0], draft)] == ["g"]


def test_positive_goals_need_proof():
    entries = [Entry("a", D[0], DONE, Decimal(1)), Entry("b", D[0], MISSED), Entry("c", D[0], SKIP),
               Entry("d", D[1], DONE, Decimal(5))]
    assert positive_goals(entries, D[0]) == ["a"]


def cs(goal, i, entry=None, today=2, required=True, passed=True, entries=()):
    return cell_state(goal, D[i], entry, week=W, all_entries=entries, today_local=D[today],
                      checkin_required=required, deadline_passed=passed)


def test_cell_states():
    water = habit("w", "Water", WEEKDAYS)
    gym = flexible("g", "Gym", 2)
    assert cs(water, 0, Entry("w", D[0], DONE, Decimal(1))) == CellState.DONE
    assert cs(water, 5) == CellState.REST                      # weekend not scheduled
    assert cs(water, 4) == CellState.PENDING                   # future
    assert cs(water, 1, passed=False) == CellState.PENDING     # before deadline
    assert cs(water, 1) == CellState.UNREPORTED                # past deadline, nothing reported
    assert cs(gym, 5) == CellState.PENDING                     # flexible weekend shows pending
    done2 = [Entry("g", D[0], DONE, Decimal(1)), Entry("g", D[1], DONE, Decimal(1))]
    assert cs(gym, 3, entries=done2) == CellState.REST         # complete -> remaining N/A
    assert cs(gym, 1, passed=True, required=False) == CellState.REST
