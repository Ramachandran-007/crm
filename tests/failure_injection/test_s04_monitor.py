"""The five findings that S04 gives the monitor: S04-SEC-10 (f), S04-SPEND-01 and -04 (alerts). GATE.

The real ``revenueos-monitor --once``; the bad states are written by the operator. A finding is calculated from the database each time, so
the same state is reported again by a new process (SR-135). Expected results: S04_PLANNER_DESIGN.md section 11.1, S04-ratified section 2.2.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest

from security._relay import KILLED
from security._rows import build_row
from security._s02 import applied, command_body
from security._s03 import ACTIVITY, CLEAN, FAULT, FINDINGS, MONITOR, RELAY, TC, WORKFLOW, findings, settle
from security._s04 import days_ago
from security._s04_stage import S04_ENV, AgentStage
from security._scratch import TA, TB, TS
from security._temporal import until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV)]
WEEK = 7 * 86_400


@pytest.fixture
def stage(relay_cluster, relay_template, temporal) -> Iterator[AgentStage]:
    s = AgentStage(relay_cluster, relay_template, temporal)
    try:
        yield s
    finally:
        s.close()


def _found(stage: AgentStage, name: str, goal: object, *, twice: bool = True) -> None:
    for _ in range(2 if twice else 1):
        run = stage.once(MONITOR)
        assert findings(run)[name, str(goal)] == 1, (name, findings(run))
        assert run.rc == FINDINGS
        text = run.stdout
        assert not any(word in text for word in ("charged", "minor", "reserved", "estimate")), "an amount is in the output of the monitor"


def _settled(stage: AgentStage, goal: uuid.UUID, outcome: str, *, days: float, tenant: uuid.UUID = TA, run_no: int = 1) -> None:
    """A run whose reservation was 100 paise and whose call cost 410, one whose call was lost, or one that nobody began."""
    run = build_row("agent_runs", tenant, {"goals": goal}) | {"phase": "plan", "run_no": run_no, "agent": "revenue_director"}
    over = outcome == "overrun"
    key = {k: run[k] for k in ("tenant_id", "goal_id", "phase", "run_no")}
    stage.db.insert("agent_runs", run | ({"estimate_minor": 100} if over else {}))
    stage.db.insert("model_calls", key | {"claimed_by": "agent" if outcome == "unknown" else "settlement"})
    stage.db.insert("usage_settlements", key | {
        "outcome": outcome, "reserved_minor": 100 if over else 410, "charged_minor": 0 if outcome == "not_started" else 410,
        "created_at": days_ago(days)})


@pytest.mark.S04_SPEND_01
def test_an_overrun_is_reported_for_seven_days_and_while_the_goal_is_open(stage) -> None:
    """SR-135: from the settlement row, not from a log line."""
    new, open_goal, closed, fine = (stage.ledger.goal(status="planning") for _ in range(4))
    for goal, outcome, days in ((new, "overrun", 6.9), (open_goal, "overrun", 30), (closed, "overrun", 7.1), (fine, "not_started", 0)):
        _settled(stage, goal, outcome, days=days)
    for goal in (new, closed):
        stage.ledger.set_goal(goal, status="cancelled")
    _set_counters(stage)
    for goal in (new, open_goal):
        _found(stage, "cost_overrun", goal)
    run = stage.once(MONITOR)
    assert {g for n, g in findings(run) if n == "cost_overrun"} == {str(new), str(open_goal)}


def _set_counters(stage: AgentStage) -> None:
    """The rows above were not booked by ``reserve_run``; give the counters what the ledger says."""
    stage.db.sql(
        "INSERT INTO spend_days SELECT tenant_id, day_start, sum(charged_minor) FROM agent_runs JOIN usage_settlements "
        "USING (tenant_id, goal_id, phase, run_no) GROUP BY 1, 2; INSERT INTO spend_months SELECT month_start, sum(charged_minor) FROM agent_runs "
        "JOIN usage_settlements USING (tenant_id, goal_id, phase, run_no) GROUP BY 1;")


@pytest.mark.S04_SPEND_01
def test_many_lost_calls_are_reported_and_a_few_are_not(stage) -> None:
    """``model_calls_lost``: 10 calls of one customer or 20 of all in 24 hours. It names no goal, and the customer only where it is one."""
    stage.tenant(TC)
    goals = {t: stage.ledger.goal(t, status="planning") for t in (TA, TB, TC)}
    number = dict.fromkeys(goals, 0)

    def lose(tenant: uuid.UUID, calls: int, *, days: float = 0.9, outcome: str = "unknown") -> None:
        for _ in range(calls):
            number[tenant] += 1
            _settled(stage, goals[tenant], outcome, days=days, tenant=tenant, run_no=number[tenant])

    def reported() -> list[tuple]:
        run = stage.once(MONITOR)
        lines = [r for r in run.records if r.get("finding") == "model_calls_lost"]
        assert (run.rc == FINDINGS) == bool(lines) and not any("goal_id" in r for r in lines), (run.rc, lines)
        return sorted((r.get("tenant_id", ""), r["count"]) for r in lines)

    lose(TA, 9)
    lose(TA, 5, days=1.1)  # older than a day
    lose(TA, 5, outcome="not_started")
    lose(TB, 9)
    lose(TC, 1)
    assert reported() == []
    lose(TA, 1)
    assert reported() == reported() == [("", 20), (str(TA), 10)]
    stage.db.sql(f"UPDATE usage_settlements SET created_at = created_at - interval '1 day' WHERE tenant_id = '{TB}';")
    assert reported() == [(str(TA), 10)]
    lose(TB, 9)
    stage.db.sql(f"UPDATE usage_settlements SET created_at = created_at - interval '1 day' WHERE tenant_id = '{TC}';")
    assert reported() == [(str(TA), 10)], "19 in all"
    _set_counters(stage)


@pytest.mark.S04_SPEND_04
def test_a_paused_goal_that_nobody_ends(stage) -> None:
    """``budget_pause_overdue`` after 7 days and 2 hours, not for a tenant that is not active; the passed deadline of a goal in
    ``paused_budget`` is no finding."""
    stage.tenant(TS, "suspended")
    goals = {}
    for name, tenant, seconds in (("overdue", TA, WEEK + 7_260), ("in time", TA, WEEK + 7_100), ("of S", TS, WEEK + 9_000)):
        goals[name] = stage.ledger.goal(tenant)
        stage.ledger.by_a_person(goals[name], "goal.budget_paused", "paused_budget", "planning", tenant)
        stage.ledger.set_goal(goals[name], status_entered_at=days_ago(0, seconds), deadline=days_ago(1))
    _found(stage, "budget_pause_overdue", goals["overdue"])
    seen = findings(stage.once(MONITOR))
    assert {g for n, g in seen if n == "budget_pause_overdue"} == {str(goals["overdue"])}
    assert not [g for n, g in seen if n == "deadline_overdue"], "the deadline does not end a goal in paused_budget"


@pytest.mark.S04_SPEND_04
def test_a_stored_state_that_is_not_valid(stage) -> None:
    """``budget_pause_state_invalid``. The CHECK of S02 forbids such a row, so it is taken away on this throwaway database."""
    empty, wrong, fine = (stage.ledger.goal() for _ in range(3))
    for goal in (empty, wrong, fine):
        stage.ledger.by_a_person(goal, "goal.budget_paused", "paused_budget", "planning")
    checks = stage.ledger.rows("SELECT conname FROM pg_constraint WHERE conrelid = 'goals'::regclass AND contype = 'c' "
                               "AND pg_get_constraintdef(oid) LIKE '%interrupted_status%'")
    assert checks, "vacuous"
    stage.db.sql("".join(f"ALTER TABLE goals DROP CONSTRAINT {c};" for (c,) in checks))
    stage.ledger.set_goal(empty, interrupted_status=None)
    stage.ledger.set_goal(wrong, interrupted_status="blocked")
    for goal in (empty, wrong):
        _found(stage, "budget_pause_state_invalid", goal)
    assert {g for n, g in findings(stage.once(MONITOR)) if n == "budget_pause_state_invalid"} == {str(empty), str(wrong)}


@pytest.mark.S04_SEC_10
@pytest.mark.parametrize("held", [False, True], ids=["cancelled", "quarantined"])
def test_a_closed_goal_with_an_unsettled_call(stage, held) -> None:
    """(f): the agent process dies, the workflow is terminated, a person cancels. 15 minutes after the end of the run the monitor reports
    it and starts a workflow that settles and ends, with no call and no change of the goal. For a quarantined event it only reports."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.fleet(RELAY, WORKFLOW, ACTIVITY)
        assert stage.end(stage.agent(**{FAULT: "call_model_kill_after_claim"})).rc == KILLED
        stage.temporal.terminate(stage.workflow(goal))
        until(stage.delivered, 20, "the events before the cancel are delivered")
        if held:
            stage.end_all(RELAY)  # an event is delivered or quarantined, never both
        applied(cast.own.send(goal, command_body("cancel", 2)), status="cancelled", version=3)
    if held:
        stage.ledger.quarantine(uuid.UUID(goal))
    else:
        until(stage.delivered, 20, "every event is delivered")
        stage.temporal.terminate(stage.workflow(goal)) if stage.temporal.status(stage.workflow(goal)) == "RUNNING" else None
        stage.end_all(RELAY)
    stage.ledger.move(uuid.UUID(goal), 450 + 890)
    assert not [n for n, _ in findings(stage.once(MONITOR)) if n == "settlement_missing"], "14 min 50 s after the end of the run"
    before, calls = len(stage.temporal.runs(stage.workflow(goal))), len(stage.asked())
    stage.ledger.move(uuid.UUID(goal), 20)
    _found(stage, "settlement_missing", goal, twice=held)
    if held:
        settle(3)
        assert len(stage.temporal.runs(stage.workflow(goal))) == before and not stage.settled(goal)
    else:
        until(lambda: stage.settled(goal), 30, "the money is recorded")
        until(lambda: stage.temporal.status(stage.workflow(goal)) != "RUNNING", 20, "the workflow has ended")
        assert stage.calls(goal)[0][5:] == ("unknown", 410) and stage.once(MONITOR).rc == CLEAN
    assert stage.state(goal) == ("cancelled", 3) and len(stage.asked()) == calls
