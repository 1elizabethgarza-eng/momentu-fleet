from datetime import timedelta

from momentum_fleet.domain import calendar as cal
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.strikes import due_actions, evaluate, next_required_after

CHI = cal.get_zone("America/Chicago")
W = WeekId(2027, 1)
D = W.days()
MON_FRI = D[:5]


def deadline(d):
    return cal.checkin_deadline(d, CHI, strict=True)  # the strike rules on their own (same-day deadline)


def at_deadline(i, seconds=0):
    return deadline(D[i]) + timedelta(seconds=seconds)


def test_no_strike_before_deadline():
    s = evaluate(MON_FRI, [], deadline, at_deadline(0, -1))
    assert s.stage == 0 and due_actions(s, False) == []


def test_three_consecutive_stages():
    s1 = evaluate(MON_FRI, [], deadline, at_deadline(0))
    s2 = evaluate(MON_FRI, [], deadline, at_deadline(1))
    s3 = evaluate(MON_FRI, [], deadline, at_deadline(2))
    assert (s1.stage, s2.stage, s3.stage) == (1, 2, 3)
    assert due_actions(s3, False)[0].stage == 3 and due_actions(s3, False)[0].day == D[2]


def test_rest_days_do_not_reset_or_count():
    mon_wed_fri = [D[0], D[2], D[4]]
    s = evaluate(mon_wed_fri, [], deadline, at_deadline(4))
    assert s.run == (D[0], D[2], D[4]) and s.stage == 3


def test_late_report_rescues_by_breaking_run():
    # Mon, Tue missed (stage 2). Tue reported late before Wed deadline -> run broken.
    s = evaluate(MON_FRI, [D[1]], deadline, at_deadline(1, 3600))
    assert s.stage == 0
    # Wed then missed -> only 1 in the new run.
    s = evaluate(MON_FRI, [D[1]], deadline, at_deadline(2))
    assert s.run == (D[2],)


def test_report_of_older_date_does_not_clear_newest_run():
    # Tue, Wed missed; Mon reported (older, before the run) -> still 2
    s = evaluate(MON_FRI, [D[0]], deadline, at_deadline(2))
    assert s.run == (D[1], D[2])


def test_intervening_report_inside_run_breaks_it():
    s = evaluate(MON_FRI, [D[1]], deadline, at_deadline(2))
    assert s.run == (D[2],)


def test_fewer_than_three_required_days_can_never_lose():
    two_days = [D[0], D[3]]
    s = evaluate(two_days, [], deadline, at_deadline(6))
    assert s.stage == 2


def test_exempt_dates_skipped():
    s = evaluate(MON_FRI, [], deadline, at_deadline(4), exempt_days=D[2:4])
    assert s.run == (D[0], D[1], D[4])


def test_held_outage_date_suppresses_escalation():
    s = evaluate(MON_FRI, [], deadline, at_deadline(2), held_days=[D[2]])
    assert s.held and due_actions(s, False) == []


def test_lost_is_terminal():
    s = evaluate(MON_FRI, [], deadline, at_deadline(4))
    assert due_actions(s, already_lost=True) == []


def test_restart_catchup_emits_only_current_stage():
    # Bot down Mon-Wed; on restart only stage 3 is implied, not a burst of 1, 2, 3.
    s = evaluate(MON_FRI, [], deadline, at_deadline(2, 600))
    assert [a.stage for a in due_actions(s, False)] == [3]


def test_next_required_after():
    assert next_required_after(D[1], MON_FRI) == D[2]
    assert next_required_after(D[4], MON_FRI) is None
    assert next_required_after(D[0], [D[0], D[3]]) == D[3]


# ---------------------------------------------------------------- strict mode


def test_strict_mode_first_miss_is_a_loss():
    assert due_actions(evaluate(MON_FRI, [], deadline, at_deadline(0, -1)), False, strict=True) == []
    s = evaluate(MON_FRI, [], deadline, at_deadline(0))
    assert [(a.stage, a.day) for a in due_actions(s, False, strict=True)] == [(3, D[0])]
    assert due_actions(s, False)[0].stage == 1  # normal mode: only a private warning


def test_strict_mode_respects_late_rescue_holds_and_prior_loss():
    s = evaluate(MON_FRI, [D[0]], deadline, at_deadline(0))      # reported in time
    assert due_actions(s, False, strict=True) == []
    held = evaluate(MON_FRI, [], deadline, at_deadline(0), held_days=[D[0]])
    assert due_actions(held, False, strict=True) == []           # outage: wait for admin review
    assert due_actions(evaluate(MON_FRI, [], deadline, at_deadline(1)), True, strict=True) == []
