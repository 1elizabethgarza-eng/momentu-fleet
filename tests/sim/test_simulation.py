"""Small multi-week simulation in the regular test run (the 30-member version is run by hand: see simulate.py)."""

import pytest
from simulate import simulate


@pytest.mark.parametrize("dry_run", [False, True])
async def test_two_week_simulation_keeps_invariants(dry_run):
    r = await simulate(members=6, weeks=2, dry_run=dry_run, tick_minutes=120, seed=11, measure_memory=False)
    assert r.problems == []
    assert r.checkins > 30 and r.facts["enrollments"] >= 10
    assert r.facts["outbox"].get("failed", 0) == 0 and r.facts["outbox"].get("needs_review", 0) == 0
    if dry_run:
        assert r.facts["boards"] == r.facts["public_warnings"] == r.facts["leaderboards"] == 0
        assert r.facts["lost"] == 0 and r.facts["strike_events"][3] >= 1
    else:
        assert r.facts["lost"] >= 1 and r.facts["leaderboards"] >= 1 and r.facts["boards"] >= 8
