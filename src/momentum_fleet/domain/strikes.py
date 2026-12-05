"""Three-consecutive-missed-check-in escalation (master spec §8.2), with the owner-approved
"late report rescues" interpretation:

* A strike is a required active date (within one challenge week) whose deadline has passed and
  that is still unreported when evaluated.
* Only the newest contiguous run of such dates counts. Rest days and exempt dates are skipped
  (they neither count nor reset the run). A valid submitted required date — even late — breaks it.
* Runs never carry across weeks (callers pass one week's dates).
* Reaching 3 marks the challenge lost irrevocably for that week (persisted by the caller).
* Strict mode (opted into per week): the threshold is 1, so the first missed required check-in
  goes straight to stage 3 with no private or public warning first.
* A run that includes an outage-held date does not escalate until an admin reviews it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime

LOSS_THRESHOLD = 3
STRICT_LOSS_THRESHOLD = 1


def loss_threshold(strict: bool) -> int:
    return STRICT_LOSS_THRESHOLD if strict else LOSS_THRESHOLD


@dataclass(frozen=True)
class StrikeState:
    run: tuple[date, ...]     # newest contiguous overdue-unreported required dates, oldest first
    held: bool                # run contains an outage-held date -> no escalation until reviewed

    @property
    def stage(self) -> int:
        return min(len(self.run), LOSS_THRESHOLD)

    @property
    def newest(self) -> date | None:
        return self.run[-1] if self.run else None


def evaluate(
    required_days: Iterable[date],
    reported_days: Iterable[date],
    deadline_of: Callable[[date], datetime],
    now: datetime,
    *,
    exempt_days: Iterable[date] = (),
    held_days: Iterable[date] = (),
) -> StrikeState:
    """Compute the current run for one enrollment week.

    ``reported_days`` are required or voluntary dates with a valid published check-in *as of now*
    (late reports included). Only required dates matter here.
    """
    exempt = set(exempt_days)
    reported = set(reported_days)
    held = set(held_days)
    overdue = sorted(d for d in set(required_days) - exempt if deadline_of(d) <= now)
    run: list[date] = []
    for d in reversed(overdue):
        if d in reported:
            break
        run.append(d)
    run.reverse()
    return StrikeState(tuple(run), any(d in held for d in run))


@dataclass(frozen=True)
class StrikeAction:
    """A notice that should exist for this run (dedupe key = enrollment + date + stage)."""

    stage: int        # 1 private, 2 public warning, 3 challenge lost
    day: date         # the date whose deadline produced this stage


def due_actions(state: StrikeState, already_lost: bool, strict: bool = False) -> list[StrikeAction]:
    """Notices implied by the current run. Callers skip any whose dedupe key was already recorded.

    Only the stage reached by the newest date is returned: when catching up after a restart we do
    not send a burst of stale lower-stage warnings. In strict mode any run is a loss (stage 3).
    """
    if already_lost or state.held or not state.run:
        return []
    stage = LOSS_THRESHOLD if len(state.run) >= loss_threshold(strict) else state.stage
    return [StrikeAction(stage, state.run[-1])]


def next_required_after(day: date, required_days: Iterable[date], exempt_days: Iterable[date] = ()) -> date | None:
    """Next required check-in date in the same week (for the stage-2 warning text)."""
    exempt = set(exempt_days)
    later = sorted(d for d in required_days if d > day and d not in exempt)
    return later[0] if later else None
