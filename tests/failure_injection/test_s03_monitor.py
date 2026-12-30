"""The monitor (S03_SECURITY_TEST_LIST.md rows S03-SEC-08, -36, -39, -41, -42, -43 and -67).

The real ``revenueos-monitor --once`` with its real limits. Ages are set by operator SQL, so no limit is shortened, except where a
test needs a workflow task to be old. Row 40 (a missing workflow) is W4b and W12 of the kill tests.
"""

from __future__ import annotations

import uuid
from collections import Counter
from pathlib import Path

import pytest

from security._proc import RUN_ENV
from security._relay import APP_DSN_ENV, RELAY_DSN_ENV
from security._s02 import applied, command_body
from security._s03 import (
    CLEAN, FINDINGS, MONITOR, MONITOR_DSN_ENV, MONITOR_LIMIT, RELAY, TC, UNCHECKED, WORKFLOW, findings,
)
from security._s04_stage import S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import goal_ref, until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV, *RUN_ENV)]
READS_AND_START = {"get_system_info", "list_workflow_executions", "describe_workflow_execution", "start_workflow_execution"}


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


def _age(stage: AgentStage, *goals: str, minutes: int = 10) -> None:
    for goal in goals:
        stage.db.sql(f"UPDATE goals SET created_at = created_at - interval '{minutes} minutes' WHERE id = '{goal}';")


def _delivered_goals(stage: AgentStage, *tenants) -> list[str]:
    """Goals whose first event is delivered. No worker runs, so each has an open workflow that does nothing."""
    goals = stage.goals_of(*tenants)
    stage.once(RELAY, rc=CLEAN)
    return goals


@sec(8)
def test_the_monitor_holds_its_own_string_only(stage: AgentStage) -> None:
    stage.goals_of(TA)
    for extra in ({MONITOR_DSN_ENV: stage.dsn["app"]}, {MONITOR_DSN_ENV: stage.dsn["relay"]}, {APP_DSN_ENV: stage.dsn["app"]},
                  {RELAY_DSN_ENV: stage.dsn["relay"]}, {APP_DSN_ENV: stage.dsn["app"], RELAY_DSN_ENV: stage.dsn["relay"]}):
        run = stage.once(MONITOR, **extra)  # ``Run`` has checked that no output holds a string or a password
        assert run.rc in (2, 3) and run.stderr.startswith(("startup_refused:config:", "profile_safety_refused:")), (sorted(extra), run.rc, run.stderr)
        assert run.stderr.count("\n") == 1 and not run.of("startup") and not run.of("check"), sorted(extra)
    stage.once(RELAY, rc=CLEAN)
    assert stage.once(MONITOR).of("startup"), "control: its own string alone starts it"


@sec(36)
def test_a_goal_with_a_quarantined_event_is_not_started(stage: AgentStage) -> None:
    """D-59: the monitor reports the event and starts no workflow, however old the goal is."""
    goal, = stage.goals_of(TA)
    event = stage.event_of(goal)
    _age(stage, goal)
    stage.db.sql(f"UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected', attempts = 1 WHERE id = '{event}';")
    for _ in range(2):
        assert findings(stage.once(MONITOR, rc=FINDINGS)) == Counter({("quarantined", event): 1})
    assert stage.temporal.runs(stage.workflow(goal)) == []


@sec(39)
@sec(42)
@sec(43)
def test_every_finding_once_and_only_reads_and_starts(stage: AgentStage, tmp_path: Path) -> None:
    """Rows 39 and 42: one cause for each finding, and nothing else is reported. Row 43: every call to Temporal is recorded; the
    database is the same afterwards."""
    db, temporal = stage.db, stage.temporal
    stage.tenant(TC)
    fine, waiting, lost, missing, closed, ended, foreign_type, foreign_queue, late, stuck, suspended = _delivered_goals(
        stage, TA, TB, TA, TB, TA, TB, TA, TB, TA, TB, TC)
    quarantined, = stage.goals_of(TA)
    q_event, w_event, l_event = stage.event_of(quarantined), stage.event_of(waiting), stage.event_of(lost)
    db.sql(f"UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected', attempts = 1 WHERE id = '{q_event}';"
           # the relay's own rights are enough to publish without a receipt, once the two constraints are gone
           "ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk, DROP CONSTRAINT outbox_events_published_needs_receipt;"
           f"DELETE FROM consumer_inbox WHERE event_id IN ('{w_event}', '{l_event}');"
           f"UPDATE outbox_events SET published_at = NULL, delivered_by = NULL, occurred_at = now() - interval '61 minutes' WHERE id = '{w_event}';"
           f"UPDATE outbox_events SET published_at = NULL, delivered_by = NULL WHERE id = '{l_event}';"
           f"SET ROLE revenueos_relay; UPDATE outbox_events SET published_at = now(), delivered_by = 'workflow_starter' WHERE id = '{l_event}';")
    assert stage.queue()[l_event].published
    temporal.terminate(stage.workflow(missing))
    temporal.terminate(stage.workflow(closed))
    temporal.complete(stage.workflow(closed), goal_ref(TA, closed))
    _age(stage, missing, closed)
    stage.set_goal(ended, status="cancelled")
    db.sql(f"UPDATE goals SET status_entered_at = now() - interval '121 minutes' WHERE id = '{ended}';")
    for goal, tenant, kind, queue in ((foreign_type, TA, "QaOther", "goal_control"), (foreign_queue, TB, "GoalWorkflow", "qa_other")):
        temporal.terminate(stage.workflow(goal))
        temporal.start_workflow(stage.workflow(goal), goal_ref(tenant, goal), kind=kind, queue=queue)
    stage.set_goal(late, deadline="-16 minutes")
    stage.set_goal(fine, deadline="-14 minutes")
    db.sql(f"UPDATE goals SET status_entered_at = now() - interval '61 minutes' WHERE id = '{stuck}';"
           f"UPDATE goals SET status_entered_at = now() - interval '61 minutes', deadline = now() - interval '1 day' WHERE id = '{suspended}';"
           f"UPDATE tenants SET status = 'suspended' WHERE id = '{TC}';")
    absent = uuid.uuid4()
    temporal.start_workflow(f"goal/{TA}/{absent}", goal_ref(TA, absent))
    temporal.start_workflow('qa "other" id\n{}', goal_ref(TA, absent))
    want = Counter({
        ("quarantined", q_event): 1, ("waiting_too_long", w_event): 1, ("published_without_inbox_row", l_event): 1,
        ("missing_workflow", missing): 1, ("workflow_closed_early", closed): 1, ("orphan_workflow", ended): 1,
        ("orphan_workflow", str(absent)): 1, ("foreign_workflow", foreign_type): 1, ("foreign_workflow", foreign_queue): 1,
        ("deadline_overdue", late): 1, ("accepted_too_long", stuck): 1, ("unknown_workflow", "qa??other??id???"): 1})
    calls = tmp_path / "calls"
    record = (f"import temporalio.service as s\nold = s._BridgeServiceClient._rpc_call\n"
              f"def note(self, rpc, *a, **k):\n    open({str(calls)!r}, 'a').write(rpc + '\\n'); return old(self, rpc, *a, **k)\n"
              "s._BridgeServiceClient._rpc_call = note")
    open_before = temporal.open_workflows()
    with stage.no_effect():
        queue = {k: vars(v) for k, v in stage.queue().items()}
        run = stage.once(MONITOR, change=record)
        assert {k: vars(v) for k, v in stage.queue().items()} == queue
    assert (run.rc, findings(run)) == (FINDINGS, want), (run.rc, findings(run) - want, want - findings(run))
    alerts = [r for r in run.records if r.get("finding")]
    assert all(set(r) <= {"ts", "level", "logger", "msg", "event", "finding", "event_id", "tenant_id", "goal_id", "workflow_id", "outcome",
                          "error_code", "component"} for r in alerts), alerts
    named = (quarantined, waiting, lost, missing, closed, ended, foreign_type, foreign_queue, late, stuck)
    tenant = {g: stage.tenant_of(g) for g in named} | {str(absent): str(TA)}
    assert all(r["tenant_id"] == tenant[r["goal_id"]] for r in alerts if "goal_id" in r)
    used = Counter(calls.read_text().split())
    assert set(used) <= READS_AND_START and used["start_workflow_execution"] == 1, used
    open_after = temporal.open_workflows()
    assert set(open_after) - set(open_before) == {stage.workflow(missing)} and open_before.items() <= open_after.items(), "it ended or replaced one"
    # the next round starts nothing more
    assert findings(stage.once(MONITOR, rc=FINDINGS)) == want - Counter({("missing_workflow", missing): 1})


@sec(39)
def test_exit_codes(stage: AgentStage) -> None:
    """No finding: 0. A finding: 4. The database or Temporal away: 1, also after a finding was reported."""
    goal, = _delivered_goals(stage, TA)
    assert findings(stage.once(MONITOR, rc=CLEAN)) == Counter()
    stage.set_goal(goal, deadline="-16 minutes")
    overdue = Counter({("deadline_overdue", goal): 1})
    assert findings(stage.once(MONITOR, rc=FINDINGS)) == overdue
    for how in ("killed", "frozen"):
        with stage.temporal.stopped(how):
            run = stage.once(MONITOR, rc=UNCHECKED)
            assert findings(run) == overdue and [r["alert"] for r in run.of("check_failed")] == ["monitor_check_failed"]
    stage.db.scratch.ok("pg-kill")
    try:
        run = stage.once(MONITOR, rc=UNCHECKED)
        assert findings(run) == Counter() and [r["error_code"] for r in run.of("check_failed")] == ["database_unavailable"]
    finally:
        stage.db.scratch.ok("pg-start")
    assert findings(stage.once(MONITOR, rc=FINDINGS)) == overdue


@sec(41)
@pytest.mark.parametrize(("kind", "queue"), [("QaOther", "goal_control"), ("GoalWorkflow", "qa_other")], ids=["type", "queue"])
def test_a_foreign_workflow_under_a_goals_id(stage: AgentStage, kind: str, queue: str) -> None:
    """N3-27: the relay's signal succeeds although no code of ours runs, so only the monitor can see it. It ends and starts nothing."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        workflow = stage.workflow(goal)
        stage.temporal.start_workflow(workflow, goal_ref(TA, goal), kind=kind, queue=queue)
        assert stage.once(RELAY, rc=CLEAN).outcomes() == Counter(acknowledged=1)
        applied(cast.own.send(goal, command_body("pause", 1)), status="paused", version=2)
        assert stage.once(RELAY, rc=CLEAN).outcomes() == Counter(acknowledged=1)
    _age(stage, goal)
    before = stage.temporal.open_workflows()
    assert findings(stage.once(MONITOR, rc=FINDINGS)) == Counter({("foreign_workflow", goal): 1})
    assert stage.temporal.open_workflows() == before and len(stage.temporal.runs(workflow)) == 1
    # mutation: type and queue are not compared
    mutant = stage.once(MONITOR, change="m._is_foreign = lambda execution: False")
    assert (mutant.rc, findings(mutant)) == (CLEAN, Counter()), "the check above does not see the mutation"
    # the operator's way out (design section 8): end it; the monitor starts the real one, once
    stage.temporal.terminate(workflow)
    assert findings(stage.once(MONITOR, rc=FINDINGS)) == Counter({("missing_workflow", goal): 1})
    assert stage.temporal.open_workflows()[workflow][1:] == ("GoalWorkflow", "goal_control")
    stage.once(MONITOR, rc=CLEAN)


@sec(67)
def test_a_workflow_that_stands_still_is_reported(stage: AgentStage) -> None:
    """SR-129: (c) healthy, then (a) a worker with another definition, then (b) no worker."""
    goal, = stage.goals_of(TA)
    stage.fleet()
    stage.wait_planned(goal)
    stage.once(MONITOR, rc=CLEAN)  # (c)
    stage.end_all(WORKFLOW, how="stop")
    stage.own_forgery.add(stage.workflow(goal))  # its history holds the failure text of the worker of this test
    stage.temporal.fail_tasks(stage.workflow(goal), 3)
    assert ("workflow_task_failing", goal) in findings(stage.once(MONITOR, rc=FINDINGS))  # (a)

    other, = stage.goals_of(TB)
    until(stage.delivered, 30)
    assert ("workflow_not_running", other) not in findings(stage.once(MONITOR))  # not yet 300 s
    until(lambda: ("workflow_not_running", other) in findings(stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 3000})), 30)  # (b)
    stage.start(WORKFLOW)
    stage.wait_planned(goal, other)
    until(lambda: stage.once(MONITOR).rc == CLEAN, 60, "both workflows run again")


@sec(67)
def test_an_input_that_cannot_be_decoded_is_reported(stage: AgentStage) -> None:
    """SR-130, case (d): somebody else was faster and started ``GoalWorkflow`` under the ID of a real goal, with an input that is no
    goal. It has no effect and is reported; once it is terminated (runbook), the monitor starts the right one."""
    goal, = stage.goals_of(TA)
    identifier = stage.workflow(goal)
    stage.temporal.start_workflow(identifier, "no goal")
    stage.own_forgery.add(identifier)  # its history holds the input of this test
    stage.fleet()
    until(lambda: ("workflow_task_failing", goal) in findings(stage.once(MONITOR)), 60, "the finding")
    assert findings(stage.once(MONITOR, rc=FINDINGS)) == Counter({("workflow_task_failing", goal): 1})
    assert (stage.ops(goal), stage.state(goal), stage.temporal.activities(identifier)) == ([], ("accepted", 1), [])
    stage.temporal.terminate(identifier)
    stage.once(MONITOR, **{MONITOR_LIMIT: 1000})
    stage.wait_planned(goal)
    stage.once(MONITOR, rc=CLEAN)
