"""Daily goal entries, their validation and per-goal actuals (master spec §6.1, §7.1)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from .calendar import WeekId
from .goals import MULTI_PER_DAY_MAX, NUMERIC_MAX, NUMERIC_PLACES, GoalDef, GoalType, canonical_decimal


class EntryStatus(StrEnum):
    DONE = "done"      # completion or positive contribution
    MISSED = "missed"  # required opportunity not fulfilled / no progress
    SKIP = "skip"      # deliberately deferred while still attainable


@dataclass(frozen=True)
class Entry:
    """One upserted row per (goal, date). Re-entering replaces; it never adds."""

    goal_key: str
    day: date
    status: EntryStatus
    amount: Decimal = Decimal(0)


class CellState(StrEnum):
    DONE = "done"
    MISSED = "missed"
    SKIP = "skip"
    PENDING = "pending"          # future, or deadline not yet passed
    REST = "rest"                # not a goal day / goal already complete / N/A
    UNREPORTED = "unreported"    # past the check-in deadline with nothing reported


def normalize_amount(goal: GoalDef, status: EntryStatus, amount: Decimal | None) -> Decimal:
    """Binary goals store 1 for DONE; quantity goals store the entered amount; others store 0."""
    if status != EntryStatus.DONE:
        return Decimal(0)
    if goal.type in (GoalType.HABIT, GoalType.ONE_TIME):
        return Decimal(1)
    if goal.type == GoalType.FLEXIBLE and not goal.allow_multi:
        return Decimal(1)
    return canonical_decimal(amount if amount is not None else Decimal(1))


def entries_for(goal: GoalDef, entries: Iterable[Entry]) -> list[Entry]:
    return [e for e in entries if e.goal_key == goal.lineage_key]


def goal_actual(goal: GoalDef, entries: Iterable[Entry], week: WeekId) -> Decimal:
    """Numerator for scoring.

    habit: distinct eligible dates done · one-time: 0 or 1 · flexible/numeric: sum of eligible daily amounts.
    """
    done = [
        e for e in entries_for(goal, entries)
        if e.status == EntryStatus.DONE and week.contains(e.day) and goal.eligible_on(e.day)
    ]
    if goal.type == GoalType.HABIT:
        return Decimal(len({e.day for e in done}))
    if goal.type == GoalType.ONE_TIME:
        for e in done:
            if not goal.strict_due or goal.due_day is None or e.day.weekday() <= goal.due_day:
                return Decimal(1)
        return Decimal(0)
    if goal.type == GoalType.FLEXIBLE and not goal.allow_multi:
        return Decimal(len({e.day for e in done if e.amount > 0}))
    return sum((e.amount for e in done), Decimal(0))


def remaining_opportunities(goal: GoalDef, after: date, week: WeekId) -> int:
    """Eligible goal-days strictly after ``after`` within the week."""
    return sum(1 for d in week.days() if d > after and goal.eligible_on(d))


def can_skip(goal: GoalDef, day: date, week: WeekId, entries: Iterable[Entry]) -> bool:
    """Skip / Do Later is valid only while the goal can still be achieved in its permitted window."""
    others = [e for e in entries_for(goal, entries) if e.day != day]
    if goal.type == GoalType.HABIT:
        return False  # a scheduled goal-day cannot be made up on another date
    actual = goal_actual(goal, others, week)
    if actual >= goal.target:
        return True  # already satisfied — skipping costs nothing
    if goal.type == GoalType.ONE_TIME:
        if goal.due_day is not None and day.weekday() >= goal.due_day:
            return not goal.strict_due and remaining_opportunities(goal, day, week) > 0
        return remaining_opportunities(goal, day, week) > 0
    remaining = remaining_opportunities(goal, day, week)
    if remaining == 0:
        return False
    if goal.type == GoalType.FLEXIBLE and not goal.allow_multi:
        return remaining >= goal.target - actual
    return True


def validate_entry(
    goal: GoalDef,
    day: date,
    status: EntryStatus,
    amount: Decimal | None,
    *,
    week: WeekId,
    today_local: date,
    first_allowed: date,
    existing: Iterable[Entry] = (),
) -> list[str]:
    """Return a list of human-readable errors (empty = valid)."""
    errors: list[str] = []
    if not week.contains(day):
        errors.append("That date is not in this challenge week.")
    if day > today_local:
        errors.append("You can't report a future date.")
    if day < first_allowed:
        errors.append("That date is before you joined this week's challenge.")
    if not goal.eligible_on(day):
        errors.append(f"{goal.title} isn't scheduled on that day.")
    if errors:
        return errors

    if status == EntryStatus.SKIP and not can_skip(goal, day, week, existing):
        if goal.type == GoalType.HABIT:
            errors.append(f"{goal.title} is scheduled for this day and can't be moved. Use Missed if it wasn't done.")
        else:
            errors.append(f"{goal.title} can no longer be completed later this week. Use Missed instead.")

    if status == EntryStatus.DONE and goal.is_quantity:
        if amount is None:
            errors.append("Enter an amount.")
        else:
            if amount <= 0:
                errors.append("Done needs an amount greater than zero (use Missed for no progress).")
            if amount > NUMERIC_MAX:
                errors.append(f"Amounts are limited to {NUMERIC_MAX:,}.")
            exp = amount.normalize().as_tuple().exponent
            if isinstance(exp, int) and exp < -NUMERIC_PLACES:
                errors.append(f"Use at most {NUMERIC_PLACES} decimal places.")
            if goal.type == GoalType.FLEXIBLE:
                if amount != amount.to_integral_value():
                    errors.append("Sessions must be a whole number.")
                elif not goal.allow_multi and amount > 1:
                    errors.append(f"{goal.title} counts at most one session per day.")
                elif amount > MULTI_PER_DAY_MAX:
                    errors.append(f"At most {MULTI_PER_DAY_MAX} sessions per day.")
    return errors


def unspecified_goals(goals: Iterable[GoalDef], day: date, draft: Iterable[Entry]) -> list[GoalDef]:
    """Goals eligible on ``day`` that the member has not marked. Never silently invent data for them."""
    marked = {e.goal_key for e in draft if e.day == day}
    return [g for g in goals if g.eligible_on(day) and g.lineage_key not in marked]


def zero_progress_entries(
    goals: Iterable[GoalDef], day: date, week: WeekId, existing: Iterable[Entry]
) -> list[Entry]:
    """Explicit "none done today": scheduled habits -> Missed; other goals -> Skip if still attainable,
    otherwise Missed. Counts as a submitted check-in (presence) with no completed goals."""
    existing = list(existing)
    out: list[Entry] = []
    for g in goals:
        if not g.eligible_on(day):
            continue
        if g.type != GoalType.HABIT and can_skip(g, day, week, existing):
            out.append(Entry(g.lineage_key, day, EntryStatus.SKIP))
        else:
            out.append(Entry(g.lineage_key, day, EntryStatus.MISSED))
    return out


def positive_goals(entries: Iterable[Entry], day: date) -> list[str]:
    """Goal keys with positive progress on ``day`` — these need a proof photo in Proof mode."""
    return [e.goal_key for e in entries if e.day == day and e.status == EntryStatus.DONE and e.amount > 0]


def cell_state(
    goal: GoalDef,
    day: date,
    entry: Entry | None,
    *,
    week: WeekId,
    all_entries: Iterable[Entry],
    today_local: date,
    checkin_required: bool,
    deadline_passed: bool,
) -> CellState:
    """Tracker square for one goal on one date. Never fills future days or labels unknown as failure."""
    if entry is not None:
        return {
            EntryStatus.DONE: CellState.DONE if entry.amount > 0 else CellState.MISSED,
            EntryStatus.MISSED: CellState.MISSED,
            EntryStatus.SKIP: CellState.SKIP,
        }[entry.status]
    if not goal.eligible_on(day):
        return CellState.REST
    if goal.type != GoalType.HABIT and goal_actual(goal, all_entries, week) >= goal.target:
        return CellState.REST  # flexible/one-time/numeric already complete: remaining days N/A
    if day > today_local or not deadline_passed:
        return CellState.PENDING
    if checkin_required:
        return CellState.UNREPORTED
    return CellState.REST
