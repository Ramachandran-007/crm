"""S03 kill tests W1 to W6 and W8 to W12: S03-SEC-09, -13, -25, -26, -27, -28, -32, -35, -37, -40, -53, -54. EXIT.

Real processes, real PostgreSQL and a real Temporal dev server (S03_WORKFLOW_DESIGN section 12.1). A kill is SIGKILL, by the
process itself at a fixed point (profile ``test`` only) or from outside. Every test ends with the checks of ``Stage.close``.
W7 (replay) is a test without a server and lies with the history files.

Since S04 a goal has real work: a plan and two tasks, five calls of the mock in all. ``use_run`` takes the place of the three synthetic steps:
its effects are the plan (``used:plan:1``) and the end of each task. The kills around a model call itself are in ``test_s04_kill.py``.
"""

from __future__ import annotations

import os
import random
import signal
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from security._proc import RUN_ENV
from security._relay import KILLED, Run
from security._s02 import Commands, applied, command_body
from security._s03 import (
    ACTIVITY, CLEAN, FAULT, FINDINGS, MONITOR, MONITOR_LIMIT, OPEN, PARK, READ_INTERVAL, REFUSAL_WAIT, RELAY, TC, USED, WORKFLOW, findings,
    kinds, settle, work,
)
from security._s04_stage import AGENT, S04_ENV, AgentStage
from security._scratch import TA, TB, scratch_cluster
from security._temporal import Temporal, until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV, *RUN_ENV)]
EFFECTS = ("start_planning", "use_run", "fail_goal")
KEY = {"start_planning": "planning:1", "use_run": USED[0], "fail_goal": "failed:1"}
# what an attempt says that did it, and one that finds it done: ``use_run`` looks for an unused answer, and there is none any more
SAYS = {"start_planning": ("applied", "repeated"), "use_run": ("used", "nothing_due"), "fail_goal": ("applied", "repeated")}
USES = ["used", "tool_due", "used", "tool_due", "used"]  # the answers of ``use_run`` for a plan and two tasks with a tool each
SLOW = {FAULT: "use_run_slow"}  # each of them holds its transaction for 2 s, so there is time to act in between
EVENTS = ["goal.created", "goal.planning_started", "goal.plan_accepted"]
LEASE = "REVENUEOS_RELAY_TEST_LEASE_MS"


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


def _first_step(stage: AgentStage, goal: str) -> None:
    until(lambda: USED[0] in stage.ops(goal), 30, "the plan")


def _uses(stage: AgentStage, goal: str) -> list[tuple[int, str]]:
    """(attempts, answer) of every finished ``use_run`` of the newest run."""
    return [(seen, answer["outcome"]) for name, _, seen, answer in stage.temporal.activities(stage.workflow(goal)) if name == "use_run" and answer]


def _paid_once(stage: AgentStage, *goals: str) -> None:
    """No call was made or paid twice."""
    for goal in goals:
        assert [(r[0], r[1], r[5]) for r in stage.calls(goal)] == [
            (phase, 1, "measured") for phase in ("plan", "task:1:1", "task:1:2", "task:2:1", "task:2:2")], goal
    assert len(stage.asked()) == 5 * len(goals)


# ---------------------------------------------------------------------------
# W1, W3: the activity worker dies around its transaction
# ---------------------------------------------------------------------------
@sec(9)
@pytest.mark.parametrize("moment", ["before_transaction", "before_commit", "after_commit"])
@pytest.mark.parametrize("activity", EFFECTS)
def test_w1_w3_a_killed_activity_has_one_effect(stage: AgentStage, activity: str, moment: str) -> None:
    """W1 (no commit) and W3 (commit, no answer): the second attempt applies it, or finds its key."""
    [goal] = stage.goals_of(TA)
    if activity == "fail_goal":
        stage.set_goal(goal, deadline="-1 second")
    stage.fleet(RELAY, WORKFLOW, AGENT)
    doomed = stage.start(ACTIVITY, **{FAULT: f"{activity}_kill_{moment}"})
    assert stage.end(doomed).rc == KILLED
    committed = moment == "after_commit"
    assert (KEY[activity] in stage.ops(goal)) is committed
    stage.start(ACTIVITY)
    if activity == "fail_goal":
        until(lambda: stage.state(goal) == ("failed", 2), 60, "failed")
        assert stage.ops(goal) == ["failed:1"] and stage.events(goal) == ["goal.created", "goal.failed"]
    else:
        stage.wait_planned(goal)
        assert stage.ops(goal) == work() and stage.events(goal) == EVENTS
        _paid_once(stage, goal)
    stage.consistent()
    until(lambda: all(answer for *_, answer in stage.temporal.activities(stage.workflow(goal))), 60, "the answer of the second attempt")
    again = [(name, seen, answer["outcome"]) for name, _, seen, answer in stage.temporal.activities(stage.workflow(goal)) if seen > 1]
    assert again == [(activity, 2, SAYS[activity][committed])]


# ---------------------------------------------------------------------------
# W2, W4, W4b: the workflow worker, the server, the server with its data
# ---------------------------------------------------------------------------
@sec(54)
def test_w2_a_new_workflow_worker_repeats_no_step(stage: AgentStage) -> None:
    """W2: killed while the goal is worked on. After the restart every use of an answer has attempt 1, none was asked for twice, and no
    call was made again."""
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    stage.end_all(WORKFLOW)
    settle(3)  # what is running ends without a workflow worker
    assert USED[2] not in stage.ops(goal), "the work was over before the kill"
    stage.start(WORKFLOW)
    stage.wait_planned(goal)
    until(lambda: len(_uses(stage, goal)) == len(USES), 20, "the answer of the last one")
    assert _uses(stage, goal) == [(1, outcome) for outcome in USES] and stage.ops(goal) == work()
    _paid_once(stage, goal)
    assert len(stage.temporal.runs(stage.workflow(goal))) == 1
    stage.consistent()


@sec(53)
def test_w4_the_server_comes_back_with_its_data(stage: AgentStage) -> None:
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    runs = stage.temporal.runs(stage.workflow(goal))
    with stage.temporal.stopped("killed"):
        settle(3)
    stage.wait_planned(goal)
    assert stage.temporal.runs(stage.workflow(goal)) == runs and len(runs) == 1
    assert stage.ops(goal) == work()
    _paid_once(stage, goal)
    stage.consistent()


@sec(40)
def test_w4b_the_server_loses_everything(stage: AgentStage) -> None:
    """W4b: every open goal gets exactly one workflow from the monitor, and nothing that was done is done again. The relay has delivered every
    event before the loss; the next test is the other case."""
    goals = stage.goals_of(TA, TB, TA)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    stage.start(ACTIVITY, **SLOW)
    for goal in goals:
        _first_step(stage, goal)
    until(stage.delivered, 20, "every event is delivered")  # the plan is the last one of a goal, so no other event can follow
    stage.end_all()
    stage.lose_everything()
    before = {g: stage.ops(g) for g in goals}
    assert any(len(done) < len(work()) for done in before.values()), "vacuous: all the work was over before the loss"
    assert stage.temporal.open_workflows() == {}
    assert stage.once(MONITOR, rc=CLEAN).records, "default limits: these goals are younger than 5 minutes"
    assert stage.temporal.open_workflows() == {}
    assert _goals_without(_round(stage)) == set(goals), _what_it_saw(stage)
    _goes_on_after_the_loss(stage, before)


# The relay dies in the moment before it tells Temporal of the plan of a goal that is not one of these; the event is claimed, not delivered.
DIES_BEFORE_THE_LAST_EVENT = """
import os, signal
from revenueos_workers.relay import Relay
real = Relay._deliver
def deliver(self, claim):
    if claim.aggregate_version == 3 and str(claim.aggregate_id) not in {others!r}:
        os.kill(os.getpid(), signal.SIGKILL)
    real(self, claim)
Relay._deliver = deliver
"""


@sec(40)
def test_w4b_a_goal_with_a_waiting_event_is_left_to_the_relay(stage: AgentStage) -> None:
    """W4b in the worst order: the relay dies before it delivers the last event of one goal, then the server loses everything. The monitor
    leaves out exactly that goal, however often it runs, because its event still comes, and it reports that event. When the relay is back, that
    goal has its workflow too: one for every goal, whoever started it, and nothing that was done is done again."""
    others = stage.goals_of(TA, TB)
    doomed = stage.start(RELAY, change=DIES_BEFORE_THE_LAST_EVENT.format(others=others))
    stage.fleet(WORKFLOW, AGENT)
    stage.start(ACTIVITY, **SLOW)
    for goal in others:
        _first_step(stage, goal)
    until(stage.delivered, 20, "every event of the first two goals is delivered")
    [late] = stage.goals_of(TA)
    assert stage.end(doomed).rc == KILLED
    stage.end_all()
    stage.lose_everything()
    before = {g: stage.ops(g) for g in (*others, late)}
    assert USED[0] in before[late] and len(before[late]) < len(work()), "vacuous: killed at another moment"
    assert _waiting(stage) == [(late, 3)], _what_it_saw(stage)
    for without in (set(others), set()):
        found = _round(stage)
        assert _goals_without(found) == without, _what_it_saw(stage)
        assert found["waiting_too_long", stage.event_of(late, 3)] == 1, _what_it_saw(stage)
    assert set(stage.temporal.open_workflows()) == {stage.workflow(g) for g in others}
    stage.end_leases()
    stage.once(RELAY, rc=0)
    assert stage.delivered(), _what_it_saw(stage)
    _goes_on_after_the_loss(stage, before)


def _waiting(stage: AgentStage) -> list[tuple[str, int]]:
    return [(e.goal, e.version) for e in stage.queue().values() if not e.published]


def _round(stage: AgentStage) -> Counter:
    """What the monitor finds in one round for which every goal is old enough."""
    run = stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 10})
    print("monitor:", dict(findings(run)))
    return findings(run)


def _goals_without(found: Counter) -> set[str]:
    """The goals that had no workflow; the monitor reports them when it starts one."""
    return {goal for finding, goal in found if finding == "missing_workflow"}


def _what_it_saw(stage: AgentStage) -> str:
    """For a failure message: a goal is left out while one of its events waits. The findings of each round are printed above."""
    return f"events that are not published (goal, version): {_waiting(stage)}, open workflows: {sorted(stage.temporal.open_workflows())}"


def _goes_on_after_the_loss(stage: AgentStage, before: dict[str, list[str]]) -> None:
    """Every goal has one workflow, no later round starts another one, and what was done ``before`` is not done again."""
    stage.match()
    assert all(len(stage.temporal.runs(stage.workflow(g))) == 1 for g in before), _what_it_saw(stage)
    first = {i: r for i, (r, _, _) in stage.temporal.open_workflows().items()}
    stage.once(MONITOR, **{MONITOR_LIMIT: 10})
    assert {i: r for i, (r, _, _) in stage.temporal.open_workflows().items()} == first, "the next round started another one"
    stage.calls_are_lost(*before)
    stage.fleet()
    stage.wait_planned(*before)
    assert all(stage.ops(g)[:len(done)] == done for g, done in before.items())
    assert all([k.rsplit(":", 1)[0] for k in stage.ops(g)] == [k.rsplit(":", 1)[0] for k in work()] for g in before), "something was done again"
    stage.consistent()
    until(stage.delivered)
    settle(1)
    stage.once(MONITOR, rc=CLEAN, **{MONITOR_LIMIT: 1000})


@sec(40)
def test_w12_the_monitor_dies_between_describe_and_start(stage: AgentStage) -> None:
    goals = stage.goals_of(TA, TB)
    stage.once(RELAY, rc=0)
    stage.lose_everything()
    assert stage.once(MONITOR, **{MONITOR_LIMIT: 10, FAULT: "monitor_kill_before_start"}).rc == KILLED
    assert stage.temporal.open_workflows() == {}
    assert "missing_workflow" in kinds(stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 10}))
    stage.match()
    assert all(len(stage.temporal.runs(stage.workflow(g))) == 1 for g in goals)


# ---------------------------------------------------------------------------
# W5: the relay dies between the parts
# ---------------------------------------------------------------------------
@sec(35)
@pytest.mark.parametrize(("point", "receipts", "signals"),
                         [("relay_kill_after_signal", 0, 2), ("consumer_kill_before_commit", 0, 2), ("relay_kill_after_deliver", 1, 1)])
def test_w5_relay_killed_between_the_parts(stage: AgentStage, point: str, receipts: int, signals: int) -> None:
    [goal] = stage.goals_of(TA)
    assert stage.once(RELAY, **{FAULT: point}).rc == KILLED
    assert sum(stage.inbox().values()) == receipts and not stage.delivered()
    runs = stage.temporal.runs(stage.workflow(goal))
    stage.end_leases()
    stage.once(RELAY, rc=0)
    assert stage.delivered()
    stage.inbox_is_exact()
    assert stage.temporal.runs(stage.workflow(goal)) == runs and len(runs) == 1
    seen = [e for e in stage.temporal.history(stage.workflow(goal)) if e.HasField("workflow_execution_signaled_event_attributes")]
    assert len(seen) == signals
    stage.fleet(WORKFLOW, ACTIVITY, AGENT)
    stage.wait_planned(goal)
    stage.consistent()


# ---------------------------------------------------------------------------
# W6: a command without its signal; two attempts of one step
# ---------------------------------------------------------------------------
@sec(26)
@sec(13)
@pytest.mark.parametrize("command", ["pause", "cancel"])
def test_w6_a_committed_command_stops_the_next_effect(stage: AgentStage, command: str) -> None:
    """W6: no relay runs, so no signal arrives. The command waits for the running effect (the decision about the tool of task 1), and the
    tool does not run after it. The lost resume is found by the periodic read (5 s here, one hour by default)."""
    [goal] = stage.goals_of(TA)
    stage.once(RELAY, rc=0)
    stage.start(AGENT)
    stage.start(WORKFLOW, **{READ_INTERVAL: 5000})
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    until(lambda: stage.temporal.running(stage.workflow(goal)) == [("use_run", 1)], 20, "the decision about the tool")
    with stage.api() as cast:
        applied(cast.own.send(goal, command_body(command, 3)), status="paused" if command == "pause" else "cancelled", version=4)
        done = stage.ops(goal)
        assert done == work()[:3], "more than the plan was done before the command"
        settle(8)
        assert stage.ops(goal) == done and stage.state(goal)[1] == 4
        assert stage.db.one(f"SELECT count(*) FROM tool_calls WHERE goal_id = '{goal}'") == "0", "the tool ran after the command"
        assert [r[0] for r in stage.calls(goal)] == ["plan", "task:1:1"], "a call was reserved after the command"
        assert _uses(stage, goal) == [(1, "used"), (1, "tool_due")]
        refused = [answer["outcome"] for name, _, _, answer in stage.temporal.activities(stage.workflow(goal)) if name == "run_tool"]
        assert refused == ["stale"], refused  # design 5.3 step 5; the gateway has recorded why
        assert stage.db.sql(f"SELECT decision_phase, decision, reason FROM policy_decisions WHERE goal_id = '{goal}' ORDER BY decision_phase") == [
            ["pre_dispatch", "deny", "goal_not_active"], ["request", "allow", ""]]
        if command == "cancel":
            assert stage.temporal.status(stage.workflow(goal)) == "COMPLETED"
        else:
            applied(cast.own.send(goal, command_body("resume", 4)), status="running", version=5)
            stage.wait_planned(goal, timeout=40)
            assert stage.ops(goal) == work()
            paid = [(r[1], r[5]) for r in stage.calls(goal) if r[0] == "task:1:1"]
            assert paid == [(1, "measured"), (2, "measured")], "the answer of the refused tool is spent, so the step is asked and paid again"
            assert _refused_by_a_change(stage) == [[goal, "task:1:1", "1", "goal_not_active"]]
            _answers_used_once(stage, {})
            # The control: had the refused run been used all the same, or were there no record of the refusal, it would be seen.
            run = f"goal_id = '{goal}' AND phase = 'task:1:1'"
            for wrong, said in (
                (f"INSERT INTO goal_operations (tenant_id, goal_id, operation_key) VALUES ('{TA}', '{goal}', 'used:task:1:1:1')", "used all the same"),
                ("INSERT INTO tool_calls (tenant_id, goal_id, phase, run_no, tool, arguments, result) "
                 f"SELECT tenant_id, goal_id, phase, 1, tool, arguments, result FROM tool_calls WHERE {run}", "used all the same"),
                (f"DELETE FROM policy_decisions WHERE {run} AND run_no = 1 AND decision_phase = 'pre_dispatch'", "paid or done twice"),
            ):
                with pytest.raises(AssertionError, match=said):
                    _answers_used_once(_Changed(stage, wrong), {})
            _answers_used_once(stage, {})
    stage.consistent()


# The product writes no line for an attempt that finds nothing to do, so this copy of the process says when the held one has left its transaction.
SAYS_WHEN_THE_HELD_ONE_ENDS = """
import contextlib, time
from revenueos_orchestrator.activities import GoalActivities
real = GoalActivities._transaction
@contextlib.contextmanager
def timed(self, name, goal):
    began = time.monotonic()
    try:
        with real(self, name, goal) as opened:
            yield opened
    finally:
        if time.monotonic() - began > 11:  # it slept 12 s; no other attempt may take longer than 10
            print('{"event":"held_attempt_ended","activity":"%s"}' % name.value, flush=True)
GoalActivities._transaction = timed
"""


@sec(13)
@pytest.mark.parametrize("activity", ["start_planning", "use_run"])
def test_a_late_attempt_finds_it_done(stage: AgentStage, activity: str) -> None:
    """Two activity workers. One attempt sleeps 12 s before its transaction, longer than start-to-close, so the server asks for a second
    one, which is applied first. The answer of the late attempt is lost, so a trigger of the test counts who tried: it fires before the key
    is compared, and it counts with sequences, which a transaction that is rolled back does not turn back. ``start_planning`` tries its key
    again and finds it. ``use_run`` looks for an answer that nobody has used, so it never tries a key twice."""
    counter = {key: "public.qa_" + key.replace(":", "_") for key in work()}
    stage.db.sql(" ".join(f"CREATE SEQUENCE {name};" for name in counter.values())
                 + "CREATE FUNCTION public.qa_note() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$ "
                 "BEGIN PERFORM nextval(('public.qa_' || translate(NEW.operation_key, ':', '_'))::regclass); RETURN NEW; END $$; "
                 "CREATE TRIGGER qa_note BEFORE INSERT ON goal_operations FOR EACH ROW EXECUTE FUNCTION public.qa_note();")
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    held = stage.start(ACTIVITY, change=SAYS_WHEN_THE_HELD_ONE_ENDS, **{FAULT: f"{activity}_hold_before_transaction"})
    until(lambda: stage.temporal.runs(stage.workflow(goal)) and stage.temporal.running(stage.workflow(goal)) == [(activity, 1)],
          30, "the held attempt")
    stage.start(ACTIVITY)
    stage.wait_planned(goal)
    until(lambda: [r["activity"] for r in stage.records(ACTIVITY) if r.get("event") == "held_attempt_ended"] == [activity], 40, "the held attempt has ended")
    assert stage.end(held, how="stop").rc == 0
    tries = {key: int(stage.db.one(f"SELECT CASE WHEN is_called THEN last_value ELSE 0 END FROM {name}")) for key, name in counter.items()}
    assert tries == dict.fromkeys(work(), 1) | ({"planning:1": 2} if activity == "start_planning" else {}), tries
    assert stage.ops(goal) == work()
    first = next((seen, answer["outcome"]) for name, _, seen, answer in stage.temporal.activities(stage.workflow(goal)) if name == activity)
    assert first == (2, SAYS[activity][False])
    _paid_once(stage, goal)
    stage.consistent()


# ---------------------------------------------------------------------------
# The upgrade: goals that the workflow of S03 has begun
# ---------------------------------------------------------------------------
STEPS = ["step:1", "step:2", "step:3"]
# The workflow worker as S03 delivered it: the same process with the frozen copy of its workflow.
OF_S03 = {"change": "import s03_workflow; m.GoalWorkflow = s03_workflow.GoalWorkflow",
          "PYTHONPATH": Path(__file__).parents[2] / "packages/orchestrator/tests", READ_INTERVAL: 5000}


@sec(13)
@pytest.mark.parametrize("left", ["idle", "in-a-step", "paused"])
def test_a_goal_that_s03_has_begun_goes_on_after_the_upgrade(stage: AgentStage, left: str) -> None:
    """The workflow worker of S03 is killed and the new one starts: with all three steps done, during the second one, or with the goal
    paused. The same run goes on. It ends what S03 had begun, repeats none of it, and then makes the plan and does the tasks."""
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, AGENT)
    stage.start(WORKFLOW, **OF_S03)
    slow = stage.start(ACTIVITY, **({} if left == "idle" else {FAULT: "synthetic_step_slow"}))
    until(lambda: (STEPS[2] if left == "idle" else STEPS[0]) in stage.ops(goal), 40, "the steps of S03")
    paused = 0
    if left == "paused":
        with stage.api() as cast:
            applied(cast.own.send(goal, command_body("pause", 2)), status="paused", version=3)
        paused = 2
    stage.end_all(WORKFLOW)
    settle(3)
    before, [run] = stage.ops(goal), stage.temporal.runs(stage.workflow(goal))
    assert before == ["planning:1", *STEPS[:len(before) - 1]] and (len(before) == 4) == (left == "idle"), before
    assert stage.calls(goal) == [] and stage.asked() == [], "this was not the workflow of S03"
    stage.end(slow, how="stop")
    stage.fleet(WORKFLOW, ACTIVITY, **{READ_INTERVAL: 5000})
    if left == "paused":
        settle(7)
        assert stage.ops(goal) == before and stage.state(goal) == ("paused", 3) and stage.calls(goal) == []
        with stage.api() as cast:
            applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
    stage.wait_planned(goal)
    # an idle turn or a paused one was over when S04 came; a turn in the middle of the steps is ended as it was begun
    steps = before[1:] if left == "paused" else STEPS
    assert stage.ops(goal) == ["planning:1", *steps, f"plan_accepted:{2 + paused}", *USED]
    assert stage.events(goal) == [*EVENTS[:2], *["goal.paused", "goal.resumed"][:paused], EVENTS[2]]
    assert stage.state(goal) == ("running", 3 + paused) and stage.temporal.runs(stage.workflow(goal)) == [run]
    asked = Counter(a["step"] for name, a, _, answer in stage.temporal.activities(stage.workflow(goal))
                    if name == "synthetic_step" and answer and answer["outcome"] == "applied")
    assert asked == Counter(int(s[-1]) for s in steps), asked
    _paid_once(stage, goal)
    stage.consistent()
    stage.match()


# ---------------------------------------------------------------------------
# S03-SEC-27, -28: somebody else resets, cancels or terminates the workflow
# ---------------------------------------------------------------------------
@sec(27)
def test_a_reset_repeats_no_effect(stage: AgentStage) -> None:
    """The new run reads the goal, finds no open call and nothing that is due. It knows this from the database, not from its history."""
    [goal] = stage.goals_of(TA)
    stage.fleet()
    stage.wait_planned(goal)
    until(stage.delivered)
    settle(2)
    identifier = stage.workflow(goal)
    with stage.no_effect():
        stage.temporal.forged = True
        stage.temporal.cli("workflow", "reset", "--workflow-id", identifier, "--type", "FirstWorkflowTask", "--reason", "sec-s03")
        until(lambda: len(stage.temporal.runs(identifier)) == 2 and
              any(answer is not None and name == "reserve_run" for name, _, _, answer in stage.temporal.activities(identifier)), 60)
        settle(3)
        outcomes = {(name, answer["outcome"]) for name, _, _, answer in stage.temporal.activities(identifier) if name != "read_goal"}
        assert outcomes == {("settle_run", "nothing_open"), ("reserve_run", "nothing_due")}, outcomes
    _paid_once(stage, goal)
    stage.match()


@sec(28)
@pytest.mark.parametrize("how", ["cancel", "terminate"])
def test_an_outside_stop_loses_no_goal(stage: AgentStage, how: str) -> None:
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    identifier = stage.workflow(goal)
    getattr(stage.temporal, how)(identifier)
    until(lambda: stage.temporal.status(identifier) == ("CANCELED" if how == "cancel" else "TERMINATED"), 30, "the run has ended")
    until(stage.delivered)
    report = stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 10})
    assert ("missing_workflow", goal) in findings(report)
    assert stage.temporal.status(identifier) == "RUNNING" and len(stage.temporal.runs(identifier)) == 2
    stage.wait_planned(goal)
    assert stage.ops(goal) == work() and stage.state(goal) == ("running", 3)
    _paid_once(stage, goal)
    stage.consistent()


# ---------------------------------------------------------------------------
# W9: an outage longer than eight attempts
# ---------------------------------------------------------------------------
@sec(32)
@pytest.mark.parametrize("what", ["frozen", "killed", "database"])
def test_w9_an_outage_quarantines_nothing(stage: AgentStage, what: str) -> None:
    """W9 (SR-103). With waits of 1 s, eight counted attempts would take 8 s (killed) or 40 s (frozen, 4 s per call)."""
    waits = {"REVENUEOS_RELAY_BACKOFF_BASE_S": 1, "REVENUEOS_RELAY_BACKOFF_CAP_S": 1}
    stage.fleet(WORKFLOW, ACTIVITY, AGENT)
    with stage.api() as cast:
        goals = [stage.goal(cast, t) for t in (TA, TB, TA)]
        if what == "database":  # away before a claim: the events become due during the second outage
            stage.db.sql("UPDATE outbox_events SET next_attempt_at = now() + interval '20 seconds';")
            due = time.time() + 20
            stage.db.scratch.ok("pg-kill")
            stage.start(RELAY, REVENUEOS_DB_STARTUP_WAIT_S=60, **waits)
            settle(3)
            stage.db.scratch.ok("pg-start")
            until(lambda: '"startup"' in stage.running[-1][1].read("out"), 30)
            stage.db.scratch.ok("pg-kill")
            assert time.time() < due - 1, "this computer was too slow: the events may have been claimed"
            settle(due + 10 - time.time())
            stage.db.scratch.ok("pg-start")
        else:
            with stage.temporal.stopped(what):
                stage.start(RELAY, **waits)
                settle(5)
                goals += [stage.goal(cast, t) for t in (TB, TA)]  # the API does not need Temporal
                assert cast.own.events(goals[-1]).status_code == 200
                settle(45 if what == "frozen" else 20)
                q = stage.queue().values()
                assert {(e.published, e.attempts, e.quarantine) for e in q if not e.leased} <= {(False, 0, "")} and len(q) == 5, [vars(e) for e in q]
        event = "db_unavailable" if what == "database" else "temporal_unavailable"
        pauses = [r["wait_ms"] for r in stage.records(RELAY) if r.get("event") == event]
        assert len(pauses) >= 3 and pauses == sorted(pauses) and all(1000 <= p <= 60_000 for p in pauses), pauses
        stage.wait_planned(*goals, timeout=120)
        _paid_once(stage, *goals)
    until(stage.delivered, 90)
    # a claimed batch that loses the database is in ``test_the_database_lost_during_a_delivery_costs_one_attempt``
    assert {e.attempts for e in stage.queue().values()} == {1}, "an outage used up an attempt"
    stage.inbox_is_exact()
    stage.consistent()
    stage.match()


# The SDK's worker first asks the server for the namespace. This holds each start for 3 s before that question.
HELD_START = """
import time, temporalio.worker as w
make = w.Worker.__init__
def held(self, *args, **options):
    make(self, *args, **options)
    print('{"event":"startup","mode":"held"}', flush=True)
    time.sleep(3)
w.Worker.__init__ = held
"""


@sec(32)
@pytest.mark.parametrize(("worker", "what", "seconds"), [(ACTIVITY, "frozen", 40), (WORKFLOW, "killed", 20), (AGENT, "frozen", 40), (AGENT, "killed", 20)])
def test_w9_an_outage_while_a_worker_starts(stage: AgentStage, worker: str, what: str, seconds: int) -> None:
    """The server goes away after the worker has connected and before its first question is answered. The SDK gives up after 30 s
    (frozen) or about 10 s (killed) and ends its worker; the process must wait and go on by itself."""
    [goal] = stage.goals_of(TA)
    stage.once(RELAY, rc=0)
    stage.fleet(*{WORKFLOW, ACTIVITY, AGENT} - {worker})
    starting = stage.start(worker, change=HELD_START)
    starting.wait_for('"held"')
    with stage.temporal.stopped(what):
        settle(seconds)
        assert starting.popen.poll() is None, f"the {worker} has ended by itself: {starting.read('out')[-300:]}"
    stage.wait_planned(goal)
    run = stage.end(starting, how="stop")
    said = [r.get("error_code") or r["outcome"] for r in run.of("temporal")]
    assert run.rc == 0 and said == ["temporal_not_connected", "connected"], (run.rc, said)
    stage.consistent()


# ---------------------------------------------------------------------------
# W8, W11: everything, with 50 goals in 3 tenants
# ---------------------------------------------------------------------------
def _refused_by_a_change(stage: AgentStage) -> list[list[str]]:
    """(goal, phase, run_no, reason) of each paid run whose tool was allowed and then refused, because a person or the time came in between.
    By design sections 5.5 and 7.4 it is spent and no counted attempt, and the step is asked again. What is demanded of each of them: its tool
    did not run, nothing has used its answer, it is paid by the rule, and it counts for the limit of calls. That limit, like the product's, holds
    for the calls since the goal's last change of status: across a pause and a resume it is the money and the person who resumes that limit them."""
    from revenueos_contracts import MAX_CALLS_PER_PHASE, model_cost_minor
    from revenueos_policy import UNCOUNTED_REASONS

    reasons = ("goal_not_active", "run_not_valid")
    assert set(reasons) <= {r.value for r in UNCOUNTED_REASONS}
    key = "tenant_id, goal_id, phase, run_no"
    rows = stage.db.sql(
        "SELECT goal_id, phase, run_no, d.reason, s.outcome, s.charged_minor, c.tokens_in, c.tokens_out, "
        "(SELECT count(*) FROM tool_calls t WHERE (t.tenant_id, t.goal_id, t.phase, t.run_no) = (d.tenant_id, d.goal_id, d.phase, d.run_no)), "
        "(SELECT count(*) FROM goal_operations o WHERE (o.tenant_id, o.goal_id, o.operation_key) = (d.tenant_id, d.goal_id, 'used:' || d.phase || ':' || d.run_no)), "
        f"(SELECT count(*) FROM agent_runs r JOIN usage_settlements a USING ({key}) JOIN goals g ON g.id = r.goal_id "
        "WHERE (r.goal_id, r.phase) = (d.goal_id, d.phase) AND a.outcome <> 'not_started' AND r.created_at >= g.status_entered_at) "
        f"FROM policy_decisions d JOIN usage_settlements s USING ({key}) JOIN model_calls c USING ({key}) "
        f"WHERE d.decision_phase = 'pre_dispatch' AND d.decision = 'deny' AND d.reason IN {reasons} ORDER BY 1, 2, 3")
    for *_, outcome, charged, tokens_in, tokens_out, tools, uses, calls in rows:
        assert (tools, uses) == ("0", "0"), f"a refused run was used all the same: {rows}"
        assert outcome == "measured" and int(charged) == model_cost_minor(int(tokens_in), int(tokens_out)), rows
        assert int(calls) <= MAX_CALLS_PER_PHASE, rows
    stage.ledger.books()  # the counters of day and month hold these runs too
    return [r[:4] for r in rows]


class _Changed:
    """The stage, but each question about the whole database is asked after ``statement``, in a transaction that is rolled back."""

    def __init__(self, stage: AgentStage, statement: str) -> None:
        self._stage, self._statement, self.db = stage, statement, self

    def __getattr__(self, name: str):
        return getattr(self._stage, name)

    def sql(self, question: str) -> list[list[str]]:
        return self._stage.db.sql(f"BEGIN; {self._statement}; {question}; ROLLBACK;")


def _tell_of(stage: AgentStage, goal: str) -> None:
    """All that the database knows of the work on one goal: fixed columns, no answer, no arguments and no text. ``calls_are_lost`` moves the times of
    runs and calls, and never those of events, settlements, decisions, tools and keys, so a run that is older than its goal was moved."""
    print("== the work on goal", goal, "of", stage.tenant_of(goal), "now", stage.state(goal))
    for what, columns, table in (
        ("event", "aggregate_version, event_type, actor_type, payload ->> 'from_status', payload ->> 'reason_code', occurred_at", "domain_events"),
        ("run", "phase, run_no, estimate_minor, created_at, expires_at, expires_at <= now() AS over", "agent_runs"),
        ("call", "phase, run_no, claimed_by, outcome, refusal_code, tokens_in, tokens_out, answer ->> 'kind', started_at, finished_at", "model_calls"),
        ("settlement", "phase, run_no, outcome, charged_minor, created_at", "usage_settlements"),
        ("decision", "phase, run_no, decision_phase, decision, reason, created_at", "policy_decisions"),
        ("tool", "phase, run_no, tool, created_at", "tool_calls"),
        ("key", "operation_key, created_at", "goal_operations"),
    ):
        order = {"domain_events": "aggregate_version", "goal_operations": "created_at"}.get(table, "phase, run_no")
        for row in stage.db.sql(f"SELECT {columns} FROM {table} WHERE {'aggregate_id' if table == 'domain_events' else 'goal_id'} = '{goal}' ORDER BY {order}"):
            print(" ", what, *(value or "-" for value in row))


def _answers_used_once(stage: AgentStage | _Changed, lost: dict[str, set[str]]) -> int:
    """Design section 12.1 for the work on all goals: each phase of a goal was used once and paid once, no tool ran twice, and
    the histories do not tell of more uses than there are keys. ``lost``: goal -> its keys when Temporal lost its histories. Returns the
    number of uses that were seen in a history. Only a run of ``_refused_by_a_change`` may be paid without being the one of its phase."""
    changed = _refused_by_a_change(stage)
    refused = {tuple(r[:3]) for r in changed}
    paid = Counter((goal, phase) for goal, phase, run_no in stage.db.sql(
        "SELECT goal_id, phase, run_no FROM usage_settlements WHERE outcome IN ('measured', 'overrun')") if (goal, phase, run_no) not in refused)
    twice = [["paid", *k] for k, n in paid.items() if n > 1] + stage.db.sql(
        "SELECT 'used', goal_id, regexp_replace(operation_key, ':[0-9]+$', '') FROM goal_operations WHERE operation_key ~ '^used:' GROUP BY 2, 3 "
        "HAVING count(*) > 1 UNION ALL SELECT 'tool', goal_id, phase FROM tool_calls GROUP BY 2, 3 HAVING count(*) > 1")
    print("goals moved by 151 s for a lost call:", stage.moved, "- paid, refused after a change, and asked again:", len(changed), changed)
    for goal in {goal for _, goal, _ in twice}:
        _tell_of(stage, goal)
    assert twice == [], f"used, paid or done twice: {twice[:5]}"
    seen = 0
    for goal in {g for (g,) in stage.db.sql("SELECT DISTINCT goal_id FROM goal_operations")}:
        identifier = stage.workflow(goal)
        used = sum(name == "use_run" and answer is not None and answer["outcome"] == "used" for run in stage.temporal.runs(identifier)
                   for name, _, _, answer in stage.temporal.activities(identifier, run))
        before = sum(k in USED for k in lost.get(goal, set()))
        assert used <= sum(k.startswith("used:") for k in stage.ops(goal)) - before, f"{goal}: an answer was used twice"
        seen += used
    return seen


def _only_lost_calls(stage: AgentStage) -> str:
    """Empty when the monitor finds nothing but ``model_calls_lost``, and that exactly as the database has it: this test kills the agent worker
    during calls again and again, and 10 lost calls of one customer or 20 of all are an alert. Else what it said."""
    run = stage.once(MONITOR, **{MONITOR_LIMIT: 2000})
    lost = {tenant: int(n) for tenant, n in stage.db.sql("SELECT tenant_id, count(*) FROM usage_settlements WHERE outcome = 'unknown' GROUP BY 1")}
    want = {(t, n) for t, n in lost.items() if n >= 10} | ({("", sum(lost.values()))} if sum(lost.values()) >= 20 else set())
    got = {(r.get("tenant_id", ""), r["count"]) for r in run.records if r.get("finding") == "model_calls_lost"}
    good = kinds(run) <= {"model_calls_lost"} and got == want and run.rc == (FINDINGS if want else CLEAN)
    return "" if good else f"rc {run.rc}, lost calls {lost}, findings {findings(run)}"


def _tell_what_waits(stage: AgentStage) -> None:
    """The monitor names a goal and not the cause. So: each goal in ``paused_budget`` or ``blocked`` with its last events and its calls, the
    counters, and what the activity worker said about money. Only the fixed words, numbers and IDs, no text of a goal."""
    print("== goals that wait for a person or for money")
    for goal, tenant, status in stage.db.sql("SELECT id, tenant_id, status FROM goals WHERE status IN ('paused_budget', 'blocked') ORDER BY created_at"):
        print(status, goal, "of", tenant)
        for row in stage.ledger.rows("SELECT aggregate_version, event_type, actor_type, payload ->> 'from_status', payload ->> 'reason_code', "
                                     "occurred_at::text FROM domain_events WHERE aggregate_id = %s ORDER BY aggregate_version DESC LIMIT 4", (goal,)):
            print("  event", *row)
        for row in stage.calls(goal):
            print("  call", *row)
    for table in ("spend_days", "spend_months"):
        print(table, stage.db.sql(f"SELECT * FROM {table} ORDER BY window_start"))
    for r in stage.records(ACTIVITY):
        if "limit_kind" in r or r.get("event") == "spend_window_conflict":
            print("  activity worker", {k: r[k] for k in ("ts", "level", "event", "goal_id", "phase", "run_no", "limit_kind") if k in r})


def _command(stage: AgentStage, cast, rng: random.Random, goals: list[str]) -> None:
    """One command of a person on a random goal, at the version that the database has now. It may lose against the workflow."""
    goal = rng.choice(goals)
    status, version = stage.state(goal)
    stops = rng.choice(["pause", "pause", "cancel"])
    command = {"paused": "resume", "accepted": "pause", "planning": stops, "running": stops}.get(status)
    if command:
        own = Commands(cast.url, cast.token("business_owner", tenant=stage.tenant_of(goal)))
        assert own.send(goal, command_body(command, version)).status_code in (200, 409)


@sec(53)
@sec(37)
def test_w8_w11_no_goal_is_lost_and_no_effect_is_repeated(stage: AgentStage) -> None:
    """The exit line of S03: all kills of this file one after the other, then five times all processes at once at a random point,
    while people pause, resume and cancel. "All processes" are the API (with a command under way), the relay, the three workers and
    the monitor. At the end the monitor finds only the calls that were lost, and no finished work was done or paid again."""
    rng = random.Random(20261226)
    fast = {REFUSAL_WAIT: 1000, PARK: 2000, READ_INTERVAL: 10_000, LEASE: 5000}
    kills = [(ACTIVITY, f"{a}_kill_{m}") for a in EFFECTS for m in ("before_transaction", "before_commit", "after_commit")]
    kills += [(RELAY, "relay_kill_after_signal"), (RELAY, "relay_kill_after_deliver")]
    stage.tenant(TC)
    goals: list[str] = []

    def restart(name: str, **extra) -> None:
        stage.end_all(name)
        stage.start(name, **{k: v for k, v in fast.items() if k != LEASE or name == RELAY}, **extra)

    with stage.api() as cast:
        def new(n: int) -> list[str]:
            made = [stage.goal(cast, (TA, TB, TC)[len(goals) + i] if len(goals) + i < 3 else rng.choice((TA, TB, TC))) for i in range(n)]
            goals.extend(made)
            return made

        for name in (RELAY, WORKFLOW, ACTIVITY, AGENT):
            restart(name)
        for name, point in kills:
            restart(name, **{FAULT: point})
            doomed = stage.running[-1][1]
            made = new(2)
            if point.startswith("fail_goal"):
                stage.set_goal(made[0], deadline="1 second")
            assert stage.end(doomed).rc == KILLED, point
            restart(name)
            _command(stage, cast, rng, goals)
        new(3)
        restart(WORKFLOW)  # W2: SIGKILL from outside
        new(3)
        with stage.temporal.stopped("killed"):  # W4
            _command(stage, cast, rng, goals)
        new(3)
        with stage.temporal.stopped("frozen"):  # W9
            settle(6)
        new(3)
        stage.end_all(ACTIVITY)  # so that the keys do not change until the histories are gone
        lost = {g: set(stage.ops(g)) for g in goals}
        stage.lose_everything()  # W4b, under a living relay and workflow worker
        restart(ACTIVITY)
        stage.once(MONITOR, **{MONITOR_LIMIT: 1000})
    for _ in range(5):  # W11
        with stage.api() as cast, ThreadPoolExecutor(1) as person:
            stage.calls_are_lost(*goals)
            for name in (RELAY, WORKFLOW, ACTIVITY, AGENT):
                restart(name)
            stage.start(MONITOR, **{MONITOR_LIMIT: 1000})
            new(3)
            _command(stage, cast, rng, goals)
            settle(rng.uniform(0.1, 3))
            last = person.submit(_command, stage, cast, rng, goals)
            settle(rng.uniform(0, 0.4))
            os.kill(cast.pid, signal.SIGKILL)
            stage.end_all()
            assert last.exception(60) is None or isinstance(last.exception(), httpx.TransportError), last.exception()
    stage.calls_are_lost(*goals)
    for name in (RELAY, WORKFLOW, ACTIVITY, AGENT):
        restart(name)
    with stage.api() as cast:
        new(50 - len(goals))
        assert len(goals) == 50 and {stage.tenant_of(g) for g in goals} == {str(t) for t in (TA, TB, TC)}
        said = ["not asked yet"]
        end = time.monotonic() + 240
        while said[-1]:
            if time.monotonic() >= end:
                _tell_what_waits(stage)
                raise AssertionError(said[-1])
            said.append(_only_lost_calls(stage) if stage.delivered() and all(stage.state(g)[0] != "accepted" for g in goals) else "not delivered")
        print("lost calls by customer:", stage.db.sql("SELECT tenant_id, count(*) FROM usage_settlements WHERE outcome = 'unknown' GROUP BY 1"))
    until(lambda: all(stage.planned(g) for g in goals if stage.state(g)[0] in ("planning", "running")), 120, "all the work")
    stage.match()
    stage.consistent()
    stage.inbox_is_exact()
    states = Counter(stage.state(g)[0] for g in goals)
    assert set(states) <= {*OPEN, "cancelled", "failed"} and states["running"] >= 20 and states["failed"] >= 3, states
    # D-60: the version is the cursor. ``consistent`` compares it with the events 1 ... n of each goal.
    assert stage.db.one("SELECT count(*) FROM goals g WHERE row_version = (SELECT max(aggregate_version) FROM domain_events d "
                        "WHERE d.aggregate_id = g.id)") == "50"
    assert sum(run.rc == KILLED for _, run in stage.runs) >= len(kills) + 20
    assert _answers_used_once(stage, lost) >= 60
    settle(1)
    # List section 7 rule 9: the output itself is evidence, so it is printed (``-rA`` puts it into the log of the gate). ``Run``
    # refuses a text with a password, a connection string, a token or the marker; ``once`` returns one, the operator's is checked here.
    for label, limits in (("default limits", {}), ("limit 1 s", {MONITOR_LIMIT: 1000})):  # 1 s: every goal is old enough to be missed
        run = stage.once(MONITOR, **limits)
        if run.rc != CLEAN:
            _tell_what_waits(stage)
        assert run.rc == CLEAN, (label, run.rc, findings(run))
        print(f"== monitor --once ({label}): exit code {run.rc}, stdout:\n{run.stdout.rstrip()}")
    held = stage.db.scratch.call("check-events", stage.db.name)
    assert held.returncode == 0  # the operator's own look at held events
    Run(held.returncode, "", held.stdout + held.stderr, stage.secrets)
    print(f"== s02-operator.sh check-events: exit code {held.returncode}, stdout:\n{held.stdout.rstrip()}")


# ---------------------------------------------------------------------------
# W10: PostgreSQL away for longer than ten attempts (about four minutes, on a cluster of its own beside the other tests)
# ---------------------------------------------------------------------------
def _w10() -> None:
    with scratch_cluster("w10") as scratch:
        stage = AgentStage(scratch, scratch.new().make_empty_head().name, Temporal(scratch))
        try:
            [goal] = stage.goals_of(TA)
            identifier = stage.workflow(goal)
            stage.once(RELAY, rc=0)
            stage.start(WORKFLOW, **{PARK: 30_000})
            stage.start(AGENT)
            stage.start(ACTIVITY, **SLOW)
            _first_step(stage, goal)
            scratch.ok("pg-kill")
            until(lambda: stage.temporal.state(identifier)["parked"], 420, "parked")
            failed = [(name, seen) for name, _, seen, answer in stage.temporal.activities(identifier) if answer is None and seen]
            # a call has one attempt and its settlement three; neither parks the workflow. One other activity used up its ten.
            assert [seen for name, seen in failed if name not in ("call_model", "settle_run")] == [10], failed
            assert set(failed) <= {("call_model", 1), ("settle_run", 3), failed[-1]}, failed
            scratch.ok("pg-start")
            assert stage.state(goal) == ("running", 3)
            stage.wait_planned(goal, timeout=300)  # a call that was under way when the server went counts as lost after 150 s
            assert [k.rsplit(":", 1)[0] for k in stage.ops(goal)] == [k.rsplit(":", 1)[0] for k in work()] and stage.events(goal) == EVENTS
            assert len(stage.temporal.runs(identifier)) == 1 and not stage.temporal.state(identifier)["parked"]
            stage.once(RELAY, rc=0)
            stage.consistent()
        finally:
            stage.close()


@pytest.fixture(scope="module", autouse=True)
def w10(request) -> Iterator[Future | None]:
    """Starts with the first test of this module, so that its four minutes of waiting cost no time of their own."""
    if not any(item.function.__name__ == "test_w10_technical_trouble_never_fails_a_goal" for item in request.session.items):
        yield None
        return
    with ThreadPoolExecutor(1, thread_name_prefix="w10") as pool:
        yield pool.submit(_w10)


@sec(25)
def test_w10_technical_trouble_never_fails_a_goal(w10: Future) -> None:
    """W10 (OD-7), with the real times of design section 6: ten attempts, then parked, and on again. The work is in ``_w10``."""
    w10.result(timeout=900)
