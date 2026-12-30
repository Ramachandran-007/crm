"""S04-SEC-17 and the crash part of S04-SPEND-01: a process dies in the middle of planning. EXIT, KILL.

SIGKILL by the process itself at each named point of S04_PLANNER_DESIGN.md section 5.6, then a new process; the workflow worker during a
call; Temporal without its data after a plan. ``AgentStage.close`` compares the counters with the ledger and looks for a second plan, a
second step and a lost charge. The 150 s of a lost call are not waited for: the operator moves the stored times (design section 17.3).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

import pytest

from security._relay import KILLED
from security._s02 import applied, command_body
from security._s03 import ACTIVITY, CLEAN, FAULT, MONITOR, MONITOR_LIMIT, PARK, READ_INTERVAL, RELAY, WORKFLOW, settle, work
from security._s04_stage import AGENT, S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import until

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection, pytest.mark.S04_SEC_17, pytest.mark.S04_SPEND_01, pytest.mark.requires_env(*S04_ENV),
]
FIVE = (TA, TA, TA, TB, TB)

# point: what the kill does to the call that it hits
POINTS = {
    "reserve_run_kill_before_commit": "",
    "reserve_run_kill_after_commit": "",
    "call_model_kill_before_claim": "not_started",
    "call_model_kill_after_claim": "unknown",  # died before the model was asked, but nobody can know
    "call_model_kill_after_answer": "unknown",  # the model was asked, so it is asked a second time
    "call_model_kill_after_store": "",
    "settle_run_kill_before_commit": "",
    "settle_run_kill_after_commit": "",
    "use_run_kill_before_commit": "",
    "use_run_kill_after_commit": "",
    "run_tool_kill_before_commit": "",  # not in section 5.6: the first process that asks for the tool dies with its result
    "run_tool_kill_after_commit": "",
}


@pytest.fixture
def stage(relay_cluster, relay_template, temporal) -> Iterator[AgentStage]:
    s = AgentStage(relay_cluster, relay_template, temporal)
    try:
        yield s
    finally:
        s.close()


def _nothing_is_lost(stage: AgentStage, goals: list[str]) -> None:
    for goal in goals:
        assert stage.state(goal) == ("running", 3) and stage.settled(goal), goal
        assert Counter(stage.events(goal))["goal.plan_accepted"] == 1, goal
        done = [r[0] for r in stage.calls(goal) if r[5] == "measured"]
        assert sorted(done) == ["plan", "task:1:1", "task:1:2", "task:2:1", "task:2:2"], (goal, done)
        # The number at the end of a key is that of the run, or the version: a lost call or a pause changes it, but not the steps.
        keys = [k.rsplit(":", 1)[0] for k in stage.ops(goal)]
        assert Counter(keys) == Counter(k.rsplit(":", 1)[0] for k in work()), (goal, keys)
    until(stage.delivered, 20, "every event is delivered")
    assert stage.once(MONITOR).rc == CLEAN


@pytest.mark.parametrize("point", POINTS)
def test_a_kill_at_each_point_costs_one_call_at_most(stage, point) -> None:
    """Up to four calls run at once, so the death of the agent worker also hits those of other goals at that moment."""
    goals = stage.goals_of(*FIVE)
    stage.fleet(RELAY)
    stage.start(WORKFLOW, **{PARK: 2_000})  # after ``not_started`` the workflow waits its park time, by default 300 s
    if point.startswith("call_model"):
        stage.start(ACTIVITY)
        doomed = stage.agent(**{FAULT: point})
    else:
        stage.agent()
        doomed = stage.start(ACTIVITY, **{FAULT: point})
    assert stage.end(doomed).rc == KILLED
    lost, unclaimed, asked_in_vain = [], 0, 0
    if point.startswith("call_model"):
        lost = [g for g in goals if stage.claimed(g)]
        unclaimed = sum(r[2] is None and r[5] is None for g in goals for r in stage.calls(g))
        answered = sum(r[2] == "agent" and r[3] is not None for g in goals for r in stage.calls(g))
        asked_in_vain = len(stage.asked()) - answered
        stage.calls_are_lost(*lost)
    if POINTS[point] == "unknown":
        assert lost, "vacuous: no call was open when the process died"
    if point == "call_model_kill_after_answer":
        assert asked_in_vain, "vacuous: the model was not asked"
    stage.agent() if point.startswith("call_model") else stage.start(ACTIVITY)
    stage.wait_done(*goals, timeout=150)
    _nothing_is_lost(stage, goals)
    outcomes = Counter(r[5] for g in goals for r in stage.calls(g))
    assert outcomes.pop("measured") == 25 and outcomes.pop("unknown", 0) == len(lost), (outcomes, lost)
    assert (POINTS[point] == "not_started") <= outcomes.pop("not_started", 0) <= unclaimed, "handed to the dead process and never claimed: costs nothing"
    assert not outcomes, outcomes
    assert stage.ledger.used(TA)[0] + stage.ledger.used(TB)[0] == stage.ledger.used(TA)[1], "the days and the month differ"
    assert len(stage.asked()) == 25 + asked_in_vain, "a model was asked again for an answer that was there"


@pytest.mark.S04_SPEND_02
@pytest.mark.S04_SPEND_04
@pytest.mark.parametrize("point", ["use_run_kill_before_commit", "use_run_kill_after_commit"])
def test_a_kill_at_the_pause_for_a_plan_that_costs_too_much(stage, point) -> None:
    """N4-53, section 5.6: one pause, one event, and the answer is still unused, so after a resume the goal finishes with the plan it has paid."""
    goal, = stage.goals_of(TA)
    stage.ledger.leave(day=900)
    stage.fleet(RELAY, WORKFLOW)
    stage.agent()
    assert stage.end(stage.start(ACTIVITY, **{FAULT: point})).rc == KILLED
    assert stage.state(goal) == (("planning", 2) if "before" in point else ("paused_budget", 3)), "vacuous: killed at another moment"
    stage.start(ACTIVITY)
    assert stage.wait(goal, "paused_budget", "blocked", "failed", "running") == ("paused_budget", 3)
    settle(2)
    assert Counter(stage.events(goal))["goal.budget_paused"] == 1 and stage.ledger.plans(goal) == 0
    assert [(r[0], r[1], r[5]) for r in stage.calls(goal)] == [("plan", 1, "measured")] and len(stage.asked()) == 1
    stage.ledger.leave(day=200_000)
    with stage.api() as cast:
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)
    assert len(stage.asked()) == len(stage.calls(goal)) == 5 and Counter(stage.events(goal))["goal.plan_accepted"] == 1


def test_the_workflow_worker_dies_during_a_call(stage) -> None:
    """The call goes on and its own result is used: one planning call, nothing paid twice (N4-27)."""
    goals = stage.goals_of(*FIVE)
    stage.fleet(RELAY, WORKFLOW, ACTIVITY)
    stage.agent("slow/plan")
    until(lambda: any(stage.claimed(g) for g in goals), 30, "a call is running")
    stage.end_all(WORKFLOW)
    stage.start(WORKFLOW)
    stage.wait_done(*goals, timeout=150)
    _nothing_is_lost(stage, goals)
    assert all(len(stage.calls(g)) == 5 for g in goals) and len(stage.asked()) == 25


@pytest.mark.parametrize("how", ["frozen", "killed"])
def test_temporal_is_gone_during_the_first_calls(stage, how) -> None:
    """N4-27, section 5.4: the call needs no Temporal. It ends while the server is away, its own result is used afterwards, and nothing is
    asked or paid twice."""
    goals = stage.goals_of(*FIVE)
    stage.all("slow/plan")
    until(lambda: any(stage.claimed(g) for g in goals), 30, "a call is running")
    with stage.temporal.stopped(how):
        open_calls = [g for g in goals if stage.claimed(g)]
        until(lambda: not any(stage.claimed(g) for g in goals), 60, "every open call has stored its result without Temporal")
        settle(10)
    assert open_calls, "vacuous: no call was open when the server went away"
    stage.wait_done(*goals, timeout=240)
    _nothing_is_lost(stage, goals)
    assert all(len(stage.calls(g)) == 5 for g in goals) and len(stage.asked()) == 25


def test_a_workflow_that_is_terminated_during_a_call(stage) -> None:
    """N4-27, SR-134: the monitor starts a new workflow, which hears "not yet", waits, and uses the result of the running call."""
    goal, = stage.goals_of(TA)
    stage.fleet(RELAY, ACTIVITY)
    stage.start(WORKFLOW, **{READ_INTERVAL: 5_000})  # by default it asks again when the 150 s of the call are over
    stage.agent("slow/plan")
    until(lambda: stage.claimed(goal), 30, "the call is running")
    until(stage.delivered, 20, "every event is delivered")  # the monitor leaves out a goal with an event that waits
    stage.temporal.terminate(stage.workflow(goal))
    stage.db.sql(f"UPDATE goals SET created_at = created_at - interval '10 minutes' WHERE id = '{goal}';")
    stage.once(MONITOR, **{MONITOR_LIMIT: 1_000})
    until(lambda: len(stage.temporal.runs(stage.workflow(goal))) == 2, 20, "the monitor has started it again")
    assert stage.claimed(goal), "vacuous: the call was over before the new workflow began"
    stage.wait_done(goal, timeout=90)
    assert [r[0] for r in stage.calls(goal)].count("plan") == 1 and len(stage.asked()) == 5


def test_temporal_loses_everything_after_a_plan(stage) -> None:
    """The plan and the paid answers are in PostgreSQL: the goals go on, and no planning call is made again."""
    goals = stage.goals_of(*FIVE)
    stage.fleet(RELAY, WORKFLOW, ACTIVITY)
    doomed = stage.agent("hang/task")
    until(lambda: all(stage.state(g)[0] == "running" for g in goals), 90, "five plans")
    until(stage.delivered, 20, "every event is delivered")
    stage.end_all()
    assert doomed not in [p for _, p in stage.running]
    stage.lose_everything()
    for goal in goals:
        stage.ledger.move(goal, 151)
    stage.db.sql("UPDATE goals SET created_at = created_at - interval '10 minutes';")
    stage.all()
    stage.once(MONITOR, **{MONITOR_LIMIT: 1_000})
    stage.wait_done(*goals, timeout=150)
    _nothing_is_lost(stage, goals)
    assert Counter(r["agent"] for r in stage.asked())["revenue_director"] == 5
    assert AGENT in [n for n, _ in stage.running]
