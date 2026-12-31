"""A good plan that costs more than is left: S04-SPEND-01, -02, -04, -05 and S04-SEC-10, -13, -16. GATE, EXIT.

The activities on a throwaway PostgreSQL without Temporal; what a person does goes through the real API. Expected results:
S04_PLANNER_DESIGN.md section 5.5 ("A good plan that costs more than is left"), section 11 and the negative cases N4-41 to N4-50 and N4-52. The
goal pauses, the paid answer stays unused, and a resume needs no new call. All processes together, the day after, N4-51 and the monitor:
``test_s04_goal.py``. All amounts are paise.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from revenueos_e2e import assert_one_error
from security import _s04_hostile as h
from security._relay import Bench
from security._s02 import applied, command_body
from security._s03 import S03_ENV
from security._s04 import Ledger, days_ago
from security._scratch import TA, TB

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S03_ENV)]
PLAN = h.plan(h.task(1, max_calls=3), h.task(2, (1,), agent="qualification", max_calls=3))
COST = 6 * 410
CALL = 5  # the planning call of ``answered``: 100 tokens in, 100 out
PAUSED, USED, READY, STALE = ({"outcome": o} for o in ("paused_budget", "used", "ready", "stale"))
LINE = "a plan costs more than is left"


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


def spend(n: int):
    return getattr(pytest.mark, f"S04_SPEND_{n:02d}")


@pytest.fixture
def ledger(bench: Bench) -> Iterator[Ledger]:
    """After each test the counters must equal the ledger."""
    made = Ledger(bench.db, pool=20)
    try:
        yield made
        made.books()
    finally:
        made.close()


def _keys(ledger: Ledger, goal: uuid.UUID) -> list[str]:
    return [k for (k,) in ledger.rows("SELECT operation_key FROM goal_operations WHERE goal_id = %s AND operation_key LIKE 'used:%%' ORDER BY 1", (goal,))]


def _events(ledger: Ledger, goal: uuid.UUID) -> Counter:
    return Counter(t for (t,) in ledger.rows("SELECT event_type FROM domain_events WHERE aggregate_id = %s", (goal,)))


def _waits_unused(ledger: Ledger, goal: uuid.UUID, version: int = 3, runs: int = 1) -> None:
    """The goal has paused, and nothing of its plan has happened: the answer is paid and still unused."""
    assert ledger.state(goal) == ("paused_budget", version, "planning")
    assert ledger.last_event(goal) == ("goal.budget_paused", version, "planning", "paused_budget", "budget_not_available", "system")
    assert ledger.plans(goal) == 0 and ledger.decisions(goal) == [] and len(ledger.runs(goal)) == runs
    assert f"used:plan:{runs}" not in _keys(ledger, goal)


def _resume(cast, ledger: Ledger, goal: uuid.UUID) -> None:
    version = ledger.state(goal)[1]
    applied(cast.own.send(goal, command_body("resume", version)), status="planning", version=version + 1)


def _runs_without_a_new_call(ledger: Ledger, goal: uuid.UUID, runs: int = 1) -> None:
    paid = ledger.used()
    with ledger.no_effect():
        assert ledger.ask("reserve_run", goal) == READY
    assert ledger.ask("use_run", goal) == USED
    assert ledger.state(goal)[0] == "running" and ledger.plans(goal) == 1 and len(ledger.runs(goal)) == runs and ledger.used() == paid
    assert _keys(ledger, goal).count(f"used:plan:{runs}") == 1 and _events(ledger, goal)["goal.plan_accepted"] == 1


def _together(calls: list[Callable]) -> list:
    gate = threading.Barrier(len(calls))

    def one(call: Callable):
        gate.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(one, calls))


def _lines(caplog) -> list[dict]:
    """What the product adds to a log record of its own, for each line about the cost."""
    plain = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
    return [{k: str(v) for k, v in vars(r).items() if k not in plain} for r in caplog.records if r.getMessage() == LINE]


# ---------------------------------------------------------------------------
# The limit itself
# ---------------------------------------------------------------------------
@spend(2)
@pytest.mark.parametrize("lowest, kind", [("goal", "goal"), ("day", "tenant_day"), ("month", "global_month")])
@pytest.mark.parametrize("left", [414, 415, COST + CALL - 1, COST + CALL])
def test_the_plan_must_fit_into_the_lowest_limit(ledger, caplog, lowest, kind, left) -> None:
    """N4-41: 409, 410, 2,459 and 2,460 paise after the planning call, for each of the three limits. Only the log says which one, without an amount."""
    goal = ledger.goal(**({"limit": left} if lowest == "goal" else {}))
    ledger.leave(day=left if lowest == "day" else 100_000, month=left if lowest == "month" else 100_000)
    ledger.answered(goal, PLAN)
    paid = ledger.used()
    with caplog.at_level("INFO"):
        answer = ledger.ask("use_run", goal)
    assert ledger.used() == paid
    if left == COST + CALL:
        assert answer == USED and ledger.state(goal) == ("running", 3, None) and _keys(ledger, goal) == ["used:plan:1"] and _lines(caplog) == []
        return
    assert answer == PAUSED
    _waits_unused(ledger, goal)
    payload = ledger.one("SELECT payload::text FROM domain_events WHERE aggregate_id = %s AND aggregate_version = 3", (goal,))
    assert not any(word in payload for word in ("day", "month", "minor", "limit", "cap")), payload
    line, = _lines(caplog)
    assert (line["goal_id"], line["limit_kind"]) == (str(goal), kind)
    assert not any("minor" in k for k in line) and not {str(left), str(left - CALL), str(COST)} & set(line.values()), "an amount is in the log line"
    with ledger.no_effect():
        for name in ("use_run", "reserve_run", "run_tool"):
            assert ledger.ask(name, goal) == STALE, "a late activity moved a paused goal"


@sec(9)
@sec(17)
def test_a_plan_that_is_looked_at_again_stops_at_its_key(ledger, monkeypatch) -> None:
    """The second guard on its own, not the only one: the product stops earlier, because ``next_step`` finds the answer used and the goal in
    ``running``. The plan is stored together with the key of its answer. If the same step were ever judged due again, that key refuses it before
    anything else is written. To get that far, the operator puts the goal back to ``planning`` and the test repeats the first judgement."""
    from revenueos_orchestrator import activities

    judged, real = [], activities.next_step
    monkeypatch.setattr(activities, "next_step", lambda *args: judged.append(real(*args)) or judged[-1])
    goal = ledger.goal()
    ledger.answered(goal, PLAN)
    judged.clear()
    assert ledger.ask("use_run", goal) == USED and len(judged) == 1
    everything = "SELECT operation_key FROM goal_operations WHERE goal_id = %s ORDER BY 1"
    keys = [k for (k,) in ledger.rows(everything, (goal,))]
    assert [k for k in keys if not k.startswith("planning:")] == ["plan_accepted:2", "used:plan:1"], keys
    ledger.set_goal(goal, status="planning")
    monkeypatch.setattr(activities, "next_step", lambda *_: judged[0])
    with ledger.no_effect(), pytest.raises(RuntimeError, match="^an answer cannot be used twice$"):
        ledger.ask("use_run", goal)
    assert ledger.plans(goal) == 1 and [k for (k,) in ledger.rows(everything, (goal,))] == keys
    ledger.set_goal(goal, status="running")


# ---------------------------------------------------------------------------
# A person resumes
# ---------------------------------------------------------------------------
@spend(1)
@spend(4)
def test_five_resumes_too_early_cost_nothing_and_the_sixth_runs(bench, ledger) -> None:
    """N4-43, -44: at least 410 paise are left each time, so the resume is accepted, but not the 2,460 of the plan. One paid call in all."""
    goal = ledger.goal()
    ledger.answered(goal, PLAN)
    ledger.leave(day=COST - 1)
    assert ledger.ask("use_run", goal) == PAUSED
    with bench.api() as cast:
        for turn, left in enumerate((COST - 1, 1_500, 411, 410, 410), 1):
            ledger.leave(day=left)
            paid = ledger.used()
            _resume(cast, ledger, goal)
            with ledger.no_effect():
                assert ledger.ask("reserve_run", goal) == READY, "a new call"
            assert ledger.ask("use_run", goal) == PAUSED and ledger.used() == paid
            _waits_unused(ledger, goal, 3 + 2 * turn)
        ledger.leave(day=409)
        assert_one_error(cast.own.send(goal, command_body("resume", 13)), 409, "invalid_transition")
        ledger.leave(day=COST)
        _resume(cast, ledger, goal)
    _runs_without_a_new_call(ledger, goal)
    assert _events(ledger, goal)["goal.budget_paused"] == 6 and _events(ledger, goal)["goal.resumed"] == 6
    assert ledger.runs(goal)[0][5:] == ("measured", CALL)


# ---------------------------------------------------------------------------
# Money is the last check: a plan with another fault is an attempt
# ---------------------------------------------------------------------------
# What is wrong with the plan besides its price. The chain of its two tasks needs 900 s.
FAULTS: dict[str, Callable[[Ledger, uuid.UUID], None]] = {
    "deadline": lambda ledger, goal: ledger.set_goal(goal, deadline=days_ago(0, -600)),
    "rights": lambda ledger, goal: ledger.set_goal(goal, requested_roles=["platform_sre"]),
    "answer": lambda ledger, goal: ledger.db.sql(f"UPDATE model_calls SET answer = answer || '{{\"approved\": true}}' WHERE goal_id = '{goal}';"),
    "release": lambda ledger, goal: ledger.db.sql(f"UPDATE agent_runs SET release_hash = '{'0' * 64}' WHERE goal_id = '{goal}';"),
}


def _is_refused(ledger: Ledger, goal: uuid.UUID, fault: str) -> None:
    before = ledger.state(goal)
    FAULTS[fault](ledger, goal)
    assert ledger.ask("use_run", goal) == {"outcome": "refused"}, fault
    assert ledger.state(goal) == before and ledger.plans(goal) == 0


@sec(10)
@spend(2)
@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_plan_with_another_fault_never_passes_as_a_money_problem(ledger, fault) -> None:
    """N4-42: the plan costs too much as well. Two counted attempts, then ``blocked``; an answer of another release counts for nothing."""
    goal = ledger.goal(limit=1_500)
    for run_no in (1, 2):
        ledger.answered(goal, PLAN, run_no=run_no)
        _is_refused(ledger, goal, fault)
    assert "goal.budget_paused" not in _events(ledger, goal)
    if fault == "release":
        ledger.answered(goal, PLAN, run_no=3)
        assert ledger.ask("use_run", goal) == PAUSED and "used:plan:3" not in _keys(ledger, goal)
        return
    assert ledger.ask("reserve_run", goal) == {"outcome": "blocked"} and len(ledger.runs(goal)) == 2
    assert ledger.last_event(goal) == ("goal.blocked", 3, "planning", "blocked", "plan_not_usable", "system")


@sec(10)
@spend(4)
@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_kept_plan_is_checked_again_in_full(bench, ledger, fault) -> None:
    """N4-45: the plan was good when the goal paused and is not any more when a person resumes it with enough money. It does not run; a new call
    follows, and both together are the two attempts."""
    goal = ledger.goal()
    ledger.answered(goal, PLAN)
    ledger.leave(day=1_000)
    assert ledger.ask("use_run", goal) == PAUSED
    ledger.leave(day=100_000)
    with bench.api() as cast:
        _resume(cast, ledger, goal)
    _is_refused(ledger, goal, fault)
    ledger.answered(goal, PLAN, run_no=2)
    if fault == "release":
        assert ledger.ask("use_run", goal) == USED and ledger.plans(goal) == 1
        return
    _is_refused(ledger, goal, fault)
    assert ledger.ask("reserve_run", goal) == {"outcome": "blocked"} and len(ledger.runs(goal)) == 2
    assert ledger.last_event(goal)[3:5] == ("blocked", "plan_not_usable")


@sec(10)
@spend(4)
def test_the_last_attempt_and_the_fifth_call_may_still_pause(bench, ledger) -> None:
    """N4-46: a good plan that is too expensive is no attempt, and after it no call is needed: neither the second attempt nor the fifth call of the
    state blocks the goal."""
    second, fifth = ledger.goals(TA, TA)
    ledger.answered(second, h.plan())  # no task
    assert ledger.ask("use_run", second) == {"outcome": "refused"}
    for run_no in range(1, 5):
        key = ledger.reserve(fifth, run_no=run_no)
        ledger.claim(fifth, "plan", run_no)
        ledger.finish(key, "stopped", tokens=(None, None))
        assert ledger.ask("settle_run", fifth) == {"outcome": "stopped"}
    with bench.api() as cast:
        for goal, runs in ((second, 2), (fifth, 5)):
            ledger.leave(day=1_000)
            ledger.answered(goal, PLAN, run_no=runs)
            assert ledger.ask("use_run", goal) == PAUSED
            _waits_unused(ledger, goal, runs=runs)
            ledger.leave(day=COST)
            _resume(cast, ledger, goal)
            _runs_without_a_new_call(ledger, goal, runs)


# ---------------------------------------------------------------------------
# At the same moment
# ---------------------------------------------------------------------------
@sec(16)
def test_twenty_activities_make_one_pause_and_then_one_plan(bench, ledger) -> None:
    """N4-47: the lock of the goal lets one of them decide."""
    goal = ledger.goal()
    ledger.answered(goal, PLAN)
    ledger.leave(day=COST - 1)
    assert Counter(a["outcome"] for a in _together([lambda: ledger.ask("use_run", goal)] * 20)) == {"paused_budget": 1, "stale": 19}
    _waits_unused(ledger, goal)
    ledger.leave(day=COST)
    with bench.api() as cast:
        _resume(cast, ledger, goal)
    assert Counter(a["outcome"] for a in _together([lambda: ledger.ask("use_run", goal)] * 20)) == {"used": 1, "nothing_due": 19}
    assert ledger.plans(goal) == 1 and _keys(ledger, goal) == ["used:plan:1"]
    assert _events(ledger, goal)["goal.budget_paused"] == _events(ledger, goal)["goal.plan_accepted"] == 1


@sec(13)
@sec(16)
@pytest.mark.parametrize("command, status", [("pause", "paused"), ("cancel", "cancelled")])
def test_a_person_and_the_activity_at_the_same_moment(bench, ledger, command, status) -> None:
    """N4-48: who comes first wins, the other one changes nothing: ``stale``, or 409 for the old version. One event for one change."""
    first, last, *both = ledger.goals(*[TA] * 14, limit=1_500)
    for goal in (first, last, *both):
        ledger.answered(goal, PLAN)
    won = Counter()
    with bench.api() as cast:
        applied(cast.own.send(first, command_body(command, 2)), status=status, version=3)
        with ledger.no_effect():
            assert ledger.ask("use_run", first) == STALE
        assert ledger.ask("use_run", last) == PAUSED
        assert_one_error(cast.own.send(last, command_body(command, 2)), 409, "version_conflict")
        _waits_unused(ledger, last)
        for i, goal in enumerate(both):
            def late(goal=goal, wait=i * 0.008) -> dict:  # the API needs some ms before it asks for the lock
                time.sleep(wait)
                return ledger.ask("use_run", goal)

            answer, response = _together([late, lambda goal=goal: cast.own.send(goal, command_body(command, 2))])
            if answer == PAUSED:
                assert_one_error(response, 409, "version_conflict")
                _waits_unused(ledger, goal)
            else:
                assert answer == STALE and ledger.state(goal)[:2] == (status, 3)
                applied(response, status=status, version=3)
            won[answer["outcome"]] += 1
            assert ledger.plans(goal) == 0 and sum(_events(ledger, goal).values()) == 3
    print(f"won by: {dict(won)}")


class _Undo(Exception):
    pass


@sec(16)
@pytest.mark.parametrize("window", ["day", "month"])
@pytest.mark.parametrize("ends", ["COMMIT", "ROLLBACK"])
def test_the_check_waits_for_another_reservation(ledger, window, ends) -> None:
    """N4-49: a reservation of the same day, or of another customer in the same month, has read the counter and not yet changed it. The check waits
    until its end and sees the new number; without the lock it would accept the plan with 2,459 paise left. (After the change even an
    ``INSERT ... ON CONFLICT`` waits, so that moment would prove nothing about the lock.)"""
    from sqlalchemy import text

    from revenueos_persistence import tenant_transaction
    from revenueos_persistence.effect_guard import lock_goal_for_effect
    from revenueos_usage import Reserved, RunContract, reserve

    goal = ledger.goal()
    tenant = TA if window == "day" else TB
    other = ledger.goal(tenant)
    ledger.answered(goal, PLAN)
    ledger.leave(**{window: COST + 409})
    contract = RunContract("revenue_director", "0.1.0", "mock-model@0.1.0", "plan@1", "0" * 64, ())
    ledger.activity("use_run")
    with ThreadPoolExecutor(1) as pool:
        try:
            with tenant_transaction(ledger.app, tenant) as conn:
                locked = lock_goal_for_effect(conn, tenant, other)
                held = conn.execute(text(f"SELECT 1 FROM {'spend_days' if window == 'day' else 'spend_months'} WHERE used_minor > 0 FOR UPDATE")).all()
                assert len(held) == 1
                asked = pool.submit(ledger.ask, "use_run", goal)
                end = time.monotonic() + 3
                while not (waits := ledger.one("SELECT count(*) FROM pg_locks WHERE NOT granted")) and time.monotonic() < end:
                    time.sleep(0.02)
                assert waits and not asked.done(), "the check did not wait"
                assert isinstance(reserve(conn, locked, "plan", 410, contract=contract, tz="Asia/Kolkata"), Reserved)
                if ends == "ROLLBACK":
                    raise _Undo
        except _Undo:
            pass
        assert asked.result(10) == (PAUSED if ends == "COMMIT" else USED)
    assert len(ledger.runs(other)) == (ends == "COMMIT")


@sec(16)
def test_checks_reservations_and_settlements_mixed(ledger) -> None:
    """The locks of the check are those of the ledger, in its order: 16 goals of two customers check a plan while 16 reserve and settle. No
    deadlock and no error; the fixture compares the counters."""
    tenants = [TA, TB] * 8
    plans, calls = ledger.goals(*tenants, limit=1_500), ledger.goals(*tenants)
    for goal, tenant in zip(plans, tenants, strict=True):
        ledger.answered(goal, PLAN, tenant=tenant)

    def turn(goal: uuid.UUID, tenant: uuid.UUID) -> str:
        return "+".join(ledger.ask(n, goal, tenant=tenant)["outcome"] for n in ("reserve_run", "settle_run"))

    answers = _together([lambda g=g, t=t: ledger.ask("use_run", g, tenant=t)["outcome"] for g, t in zip(plans, tenants, strict=True)]
                        + [lambda g=g, t=t: turn(g, t) for g, t in zip(calls, tenants, strict=True)])
    assert Counter(answers) == {"paused_budget": 16, "reserved+not_started": 16}


@sec(16)
def test_one_transaction_uses_the_ledger_once(ledger) -> None:
    """Review section 31.3, condition 2: around midnight a second use could lock the days in the wrong order. Every pair is refused, nothing of
    the first one stays, and each alone works."""
    from revenueos_persistence import tenant_transaction
    from revenueos_persistence.effect_guard import lock_goal_for_effect
    from revenueos_usage import RunContract, check_budget, reserve, settle
    from revenueos_usage.ledger import LedgerError

    contract = RunContract("revenue_director", "0.1.0", "mock-model@0.1.0", "plan@1", "0" * 64, ())
    uses: dict[str, Callable] = {
        "reserve": lambda conn, goal: reserve(conn, goal, "plan", 410, contract=contract, tz="Asia/Kolkata"),
        "settle": settle,
        "check": lambda conn, goal: check_budget(conn, goal, 410, tz="Asia/Kolkata"),
    }
    one, two = ledger.goals(TA, TA)
    ledger.leave(day=100_000, month=100_000)
    with ledger.no_effect():
        for first in uses.values():
            for second in uses.values():
                with pytest.raises(LedgerError), tenant_transaction(ledger.app, TA) as conn:
                    locked = lock_goal_for_effect(conn, TA, one)
                    first(conn, locked)
                    second(conn, locked)
    for use in uses.values():
        with tenant_transaction(ledger.app, TA) as conn:
            use(conn, lock_goal_for_effect(conn, TA, two))
    assert [r[5] for r in ledger.runs(two)] == ["not_started"]


# ---------------------------------------------------------------------------
# The budget is not known, and the other ends
# ---------------------------------------------------------------------------
@spend(2)
@pytest.mark.parametrize("table", ["spend_days", "spend_months"])
def test_a_window_of_another_time_zone_pauses(bench, ledger, caplog, table) -> None:
    """N4-50, SR-146: the row of now belongs to a process that counts in UTC, so nobody knows what is left. No counter changes, a resume is
    refused, and when the row is right again the kept plan runs. The operator moves the row, here on a throwaway database."""
    goal = ledger.goal()
    ledger.answered(goal, PLAN)

    def move(sign: str) -> None:
        ledger.db.sql(f"UPDATE {table} SET window_start = window_start {sign} interval '5 hours 30 minutes';")

    move("+")
    before = ledger.image()
    with caplog.at_level("INFO"):
        assert ledger.ask("use_run", goal) == PAUSED
    _waits_unused(ledger, goal)
    assert [line["limit_kind"] for line in _lines(caplog)] == ["window_conflict"]
    with bench.api() as cast:
        # not 409: nobody may read this as "the budget is used up" (review section 12.3)
        assert_one_error(cast.own.send(goal, command_body("resume", 3)), 503, "dependency_unavailable")
        assert ledger.state(goal) == ("paused_budget", 3, "planning")
        after = ledger.image()
        assert all(after[t] == before[t] for t in ("spend_days", "spend_months", "agent_runs", "usage_settlements", "model_calls"))
        move("-")
        _resume(cast, ledger, goal)
    _runs_without_a_new_call(ledger, goal)


@spend(4)
@spend(5)
@pytest.mark.parametrize("end", ["cancel", "seven-days"])
def test_a_goal_that_ends_with_a_paid_plan(bench, ledger, end) -> None:
    """N4-52: nothing runs any more and nothing is given back; the answer stays with the goal."""
    goal = ledger.goal()
    ledger.answered(goal, PLAN)
    ledger.leave(day=1_000)
    assert ledger.ask("use_run", goal) == PAUSED
    paid, calls = ledger.used(), ledger.rows("SELECT m::text FROM model_calls m WHERE goal_id = %s", (goal,))
    if end == "cancel":
        with bench.api() as cast:
            applied(cast.own.send(goal, command_body("cancel", 3)), status="cancelled", version=4)
    else:
        with ledger.no_effect():
            ledger.ask("expire_budget_pause", goal, row_version=3)  # the seven days begin with this pause
        ledger.set_goal(goal, status_entered_at=days_ago(7, 1))
        assert ledger.ask("expire_budget_pause", goal, row_version=3)["outcome"] == "applied"
        assert ledger.last_event(goal)[0] == "goal.budget_expired"
    assert ledger.used() == paid
    ledger.leave(day=100_000)
    with ledger.no_effect():
        for name in ("reserve_run", "use_run", "run_tool"):
            assert ledger.ask(name, goal) == STALE, name
        assert ledger.ask("settle_run", goal) == {"outcome": "nothing_open"}
    assert ledger.state(goal)[:2] == ("cancelled", 4) and ledger.runs(goal)[0][5:] == ("measured", CALL)
    assert ledger.rows("SELECT m::text FROM model_calls m WHERE goal_id = %s", (goal,)) == calls and _keys(ledger, goal) == []
