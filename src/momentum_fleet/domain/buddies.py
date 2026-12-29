"""Accountability buddy rules (docs/ACCOUNTABILITY_BUDDY_PLAN.md). Pure functions, no I/O.

* Pairing runs once per week at Monday 1:00 PM local of the LATEST enrolled member's time zone, one hour
  after the last registration window closes, so last-minute sign-ups are included.
* Random pairs; a group of three when the count is odd.
* Strict members are paired with each other first. Two Strict members are never together more than two
  weeks in a row; a Strict member without a valid Strict partner joins the normal pool.
* Avoid last week's partner when possible; never pair two members an admin marked "don't pair again"
  (unless there is no other way to give everyone a buddy).
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .calendar import WeekId, local_instant

PAIRING_TIME = time(13, 0)          # one hour after registration closes (Monday 11:59 AM)
TURN_TIME = time(18, 0)             # ⚓ Your day on deck, 6 PM local (owner 2026-12-28)
TURN_LATEST_TIME = time(21, 0)      # it makes a sound: never sent later than 9 PM, or that turn is skipped
TURN_GONE_TIME = time(21, 0)        # an unused turn clears itself the next day at 9 PM
# Two days each; Sunday stays free. Boats of two only use the first two pairs, so never the weekend.
TURN_DAYS = ((0, 3), (1, 4), (2, 5))
NUDGE_TIME = time(9, 0)             # messages about overnight events go out at 9 AM
MAX_GROUP = 3
PAIRING_TRIES = 400

Pair = frozenset[int]


@dataclass(frozen=True)
class Candidate:
    user_id: int
    strict: bool = False


@dataclass(frozen=True)
class History:
    """Who was together in the previous two weeks (each a set of member-id pairs)."""

    last_week: frozenset[Pair] = frozenset()
    week_before: frozenset[Pair] = frozenset()

    def streak(self, a: int, b: int) -> int:
        """Consecutive most recent weeks a and b were together (0, 1 or 2)."""
        p = frozenset((a, b))
        if p not in self.last_week:
            return 0
        return 2 if p in self.week_before else 1


@dataclass(frozen=True)
class Grouping:
    members: tuple[int, ...]
    strict: bool = False


def pairs_of(members: Sequence[int]) -> list[Pair]:
    return [frozenset((a, b)) for i, a in enumerate(members) for b in members[i + 1:]]


def pairing_instant(week: WeekId, zones: Iterable[ZoneInfo]) -> datetime | None:
    """Monday 1:00 PM in the latest of the given zones (None when nobody is enrolled)."""
    instants = [local_instant(week.monday, PAIRING_TIME, tz) for tz in zones]
    return max(instants) if instants else None


def turn_starts(week: WeekId, weekday: int, tz: ZoneInfo) -> datetime:
    return local_instant(week.monday + timedelta(days=weekday), TURN_TIME, tz)


def turn_latest(week: WeekId, weekday: int, tz: ZoneInfo) -> datetime:
    return local_instant(week.monday + timedelta(days=weekday), TURN_LATEST_TIME, tz)


def turn_ends(week: WeekId, weekday: int, tz: ZoneInfo) -> datetime:
    return local_instant(week.monday + timedelta(days=weekday + 1), TURN_GONE_TIME, tz)


def turn_days(members: Sequence[int], last: dict[int, int], week_number: int) -> dict[int, tuple[int, int]]:
    """Each boat-mate's two weekdays; nobody on a boat shares one. ``last``: member -> index in TURN_DAYS last week.
    Everyone moves on to the next pair of days, so Saturday goes around; ties are broken by the week."""
    ms = sorted(members)
    spot = {u: (i + week_number) % len(ms) for i, u in enumerate(ms)}
    n = len(TURN_DAYS)
    order = sorted(ms, key=lambda u: ((last[u] + 1) % n if u in last else 1, spot[u]))
    return {u: TURN_DAYS[i] for i, u in enumerate(order[:n])}


# ------------------------------------------------------------------ pairing


STRICT_LEFT_OUT = 25   # per Strict member not in a Strict pair: worth more than repeating last week's partner


def _cost(groups: Sequence[Sequence[int]], strict_groups: set[int], history: History, blocked: set[Pair],
          strict_ids: Sequence[int] = ()) -> int:
    in_strict = {u for gi in strict_groups for u in groups[gi]}
    cost = STRICT_LEFT_OUT * sum(1 for u in strict_ids if u not in in_strict)
    for gi, g in enumerate(groups):
        for p in pairs_of(g):
            a, b = tuple(p)
            if p in blocked:
                cost += 10_000
            streak = history.streak(a, b)
            if gi in strict_groups and streak >= 2:
                cost += 1_000           # Strict: never a third week in a row
            elif streak >= 1:
                cost += 10 * streak     # avoid last week's partner when possible
    return cost


def group_sizes(n: int) -> list[int]:
    """Crews of three; twos only for what's left over (owner 2026-12-09): 4 -> 2+2, 5 -> 3+2, 7 -> 3+2+2."""
    if n < 2:
        return [n] if n else []
    twos = {0: 0, 1: 2, 2: 1}[n % 3]
    return [3] * ((n - 2 * twos) // 3) + [2] * twos


def _chunk(order: list[int]) -> list[list[int]]:
    groups, i = [], 0
    for size in group_sizes(len(order)):
        groups.append(order[i:i + size])
        i += size
    return groups


def make_groups(candidates: Sequence[Candidate], history: History = History(),
                blocked: Iterable[Pair] = (), seed: int = 0) -> list[Grouping]:
    """Best of many random tries. Deterministic for a given seed (the scheduler uses the week)."""
    blocked = set(blocked)
    ids = sorted({c.user_id for c in candidates})
    strict_ids = sorted({c.user_id for c in candidates if c.strict})
    if len(ids) < 2:
        return [Grouping(tuple(ids))] if ids else []
    rng = random.Random(seed)
    best: tuple[int, list[list[int]], set[int]] | None = None
    for attempt in range(PAIRING_TRIES):
        s = strict_ids[:]
        rng.shuffle(s)
        # Every other try uses Strict pairs only, so a Strict trio that can't repeat a third week still leaves a
        # Strict pair (the cost picks crews of three whenever they're allowed).
        if len(s) < 2:
            strict_groups = []
        elif attempt % 2:
            strict_groups = [s[i:i + 2] for i in range(0, len(s) - len(s) % 2, 2)]
        else:
            strict_groups = _chunk(s)
        # A Strict crew with a pair that would be a third week in a row (or blocked) goes back to the normal pool.
        kept = [g for g in strict_groups
                if all(history.streak(*tuple(p)) < 2 and p not in blocked for p in pairs_of(g))]
        in_strict = {u for g in kept for u in g}
        rest = [u for u in ids if u not in in_strict]
        rng.shuffle(rest)
        normal = _chunk(rest) if len(rest) >= 2 else []
        groups = kept + normal
        if len(rest) == 1:
            # One leftover: join a crew of two (a Strict one only if the leftover is Strict); if every crew is
            # already three, one member of a crew of three pairs up with them instead (3 + 1 -> 2 + 2).
            open_ = [g for g in groups if len(g) < MAX_GROUP]
            target = next((g for g in open_ if (rest[0] in strict_ids) == (g in kept)), open_[0] if open_ else None)
            if target is not None:
                target.append(rest[0])
            elif groups:
                groups.append([groups[-1].pop(), rest[0]])
            else:
                groups = [rest]
        strict_idx = {i for i, g in enumerate(groups) if all(u in strict_ids for u in g)}
        cost = _cost(groups, strict_idx, history, blocked, strict_ids)
        key = sorted(tuple(sorted(g)) for g in groups)
        if best is None or cost < best[0] or (cost == best[0] and key < sorted(tuple(sorted(g)) for g in best[1])):
            best = (cost, [list(g) for g in groups], strict_idx)
        if cost == 0 and attempt >= 50:
            break
    assert best is not None
    _, groups, strict_idx = best
    out = [Grouping(tuple(sorted(g)), i in strict_idx) for i, g in enumerate(groups)]
    return sorted(out, key=lambda g: g.members)


# ------------------------------------------------------------------ mid-week changes


@dataclass(frozen=True)
class Placement:
    """Where to put a member who lost their buddy mid-week: an existing group id, or None (finish solo)."""

    group_id: int | None


def place_alone(member_strict: bool, groups: dict[int, tuple[tuple[int, ...], bool]],
                blocked: Iterable[Pair] = (), member: int = 0) -> Placement:
    """Pick a group for a member left alone: a Strict group for a Strict member when possible, smallest first.

    ``groups`` maps group id -> (active member ids, strict flag). Groups already at three are skipped.
    """
    blocked = set(blocked)
    options = []
    for gid, (members, strict) in groups.items():
        if not members or len(members) >= MAX_GROUP or member in members:
            continue
        if any(frozenset((member, m)) in blocked for m in members):
            continue
        options.append((0 if strict == member_strict else 1, len(members), gid))
    if not options:
        return Placement(None)
    return Placement(min(options)[2])
