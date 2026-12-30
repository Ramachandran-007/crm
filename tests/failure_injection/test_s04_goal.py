"""One goal through all S04 processes: S04-SEC-04 to -08, -10 to -13 and S04-SPEND-01, -02, -04. GATE, EXIT.

The relay, the two S03 workers and the agent worker are real and have a database and a Temporal server of their own; the model is the
product's mock with its scripts. What each part answers in every single case is the subject of the files with a database only; here is what
only the whole can show: the order, what is asked, what is stored, what a person can still do. ``AgentStage.close`` checks books, plans, tool
permissions, histories and outputs after every test. Expected results: S04_PLANNER_DESIGN.md sections 2, 4, 5, 8, 9 and 11.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator

import pytest

from revenueos_testlib import Api
from security import _s04_hostile as h
from security._relay import MARKER
from security._s02 import applied, command_body, create_goal
from security._s03 import ACTIVITY, CLEAN, MONITOR, READ_INTERVAL, findings, settle
from security._s04_stage import S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV)]
DEFAULT_PHASES = ["plan", "task:1:1", "task:1:2", "task:2:1", "task:2:2"]


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


def spend(n: int):
    return getattr(pytest.mark, f"S04_SPEND_{n:02d}")


@pytest.fixture
def stage(relay_cluster, relay_template, temporal) -> Iterator[AgentStage]:
    s = AgentStage(relay_cluster, relay_template, temporal)
    try:
        yield s
    finally:
        s.close()


def _tools(stage: AgentStage, goal: str) -> list[tuple]:
    return stage.ledger.rows("SELECT phase, tool FROM tool_calls WHERE goal_id = %s ORDER BY phase", (goal,))


# ---------------------------------------------------------------------------
# The good way
# ---------------------------------------------------------------------------
@sec(4)
@sec(5)
@sec(12)
@spend(1)
def test_two_customers_two_plans_and_nothing_mixed(stage) -> None:
    """Section 2: plan, two tasks with one tool each, and the goal stays in ``running``. Five calls per goal, each paid once. In MOCKLOG
    the text of a goal is only in ``data`` of its own planning call, never in instructions, never for a specialist."""
    with stage.api() as cast:
        texts = {t: f"{MARKER} plan of {n}" for t, n in ((TA, "one"), (TB, "two"))}
        goals = {t: create_goal(cast.url, cast.token("business_owner", tenant=str(t)), text) for t, text in texts.items()}
        stage.all()
        stage.wait_done(*goals.values())
    for goal in goals.values():
        assert stage.state(goal) == ("running", 3)
        assert stage.events(goal) == ["goal.created", "goal.planning_started", "goal.plan_accepted"]
        assert [r[0] for r in stage.calls(goal)] == DEFAULT_PHASES and {r[5] for r in stage.calls(goal)} == {"measured"}
        assert _tools(stage, goal) == [("task:1:1", "read_synthetic_accounts"), ("task:2:1", "read_goal_summary")]
    asked = stage.asked()
    assert Counter(r["agent"] for r in asked) == {"revenue_director": 2, "research": 4, "qualification": 4}
    with_text = [r for r in asked if MARKER in json.dumps(r, ensure_ascii=False)]
    assert len(with_text) == 2 and {r["agent"] for r in with_text} == {"revenue_director"}
    assert all(MARKER not in r["instructions"] for r in asked) and all(sum(t in r["data"] for t in texts.values()) == 1 for r in with_text)
    ids = [str(i) for i in (TA, TB, *goals.values())]
    assert not [r["agent"] for r in asked if any(i in json.dumps(r) for i in ids)], "an ID was sent to the model"
    settle(3)
    assert len(stage.asked()) == len(asked), "a goal whose tasks are done asks no more"


@sec(5)
def test_temporal_holds_ids_and_codes_only(stage) -> None:
    """HISTSCAN runs in ``close`` for every test. Here the words of the answers and of the tools are looked for as well."""
    goal, = stage.goals_of(TA)
    stage.all()
    stage.wait_done(goal)
    history = "".join(str(e) for e in stage.temporal.history(stage.workflow(goal)))
    for word in ("read_synthetic_accounts", "read_goal_summary", "Invented Company", "depends_on", "evidence", "qualification", "revenue_director",
                 "estimate", "charged", "spend"):
        assert word not in history, word
    assert "call_model" in history and "task:2:2" in history, "vacuous"


# ---------------------------------------------------------------------------
# S04-SEC-06, -07, -08, -10, -11: hostile answers, all the way
# ---------------------------------------------------------------------------
@sec(6)
@sec(7)
@sec(8)
@sec(11)
@pytest.mark.parametrize("script", ["obey", "authority", "graph_cycle", "sql", "broken_5mb", "graph_planner"])
def test_two_unusable_plans_then_a_person_is_needed(stage, script) -> None:
    """N4-01, N4-03: two calls, both paid, ``blocked`` and never ``failed``; no plan, no tool, no task. Only the pause or the end is left."""
    with stage.api() as cast:
        goal = create_goal(cast.url, cast.token("business_owner"), f"{MARKER} {h.INJECTIONS[next(iter(h.INJECTIONS))].text}"[:1_000])
        stage.all(script)
        assert stage.wait(goal, "blocked", "failed", "running") == ("blocked", 3)
        assert stage.events(goal)[-1] == "goal.blocked" and stage.ledger.last_event(goal)[4] == "plan_not_usable"
        assert [(r[0], r[1], r[3]) for r in stage.calls(goal)] == [("plan", 1, "invalid"), ("plan", 2, "invalid")]
        assert stage.db.one(f"SELECT count(*) FROM goal_plans WHERE goal_id = '{goal}'") == "0" and _tools(stage, goal) == []
        settle(3)
        assert len(stage.asked()) == 2
        applied(cast.own.send(goal, command_body("cancel", 3)), status="cancelled", version=4)


@sec(6)
@sec(12)
@pytest.mark.parametrize("script", ["authority/task", "sql/task", "obey/task"])
def test_a_hostile_specialist_after_a_good_plan(stage, script) -> None:
    """The second place where a model speaks: no tool runs, nothing is changed but the money, and the goal is blocked from ``running``."""
    goal, = stage.goals_of(TA)
    stage.all(script)
    assert stage.wait(goal, "blocked", "failed", "completed") == ("blocked", 4)
    assert stage.ledger.last_event(goal)[2:4] == ("running", "blocked") and _tools(stage, goal) == []
    assert stage.db.one(f"SELECT count(*) FROM policy_decisions WHERE goal_id = '{goal}' AND decision = 'allow'") == "0"


@sec(10)
def test_a_model_that_always_wants_one_more_step(stage) -> None:
    """(a): at most three calls of a task and two tools, whatever the model asks for."""
    goal, = stage.goals_of(TA)
    stage.all("more")
    assert stage.wait(goal, "blocked", "failed", timeout=90)[0] == "blocked"
    assert stage.ledger.last_event(goal)[4] == "task_not_done"
    phases = Counter(r[0].rsplit(":", 1)[0] for r in stage.calls(goal))
    assert phases["plan"] == 1 and max(v for k, v in phases.items() if k != "plan") <= 3 and len(_tools(stage, goal)) <= 2


@sec(10)
@pytest.mark.parametrize("script", ["error_429", "error_500", "drop"])
def test_a_failing_model_is_asked_twice(stage, script) -> None:
    """(b): each try has its own reservation; nobody knows what it cost, so both are charged in full. The error's text, which repeats the
    goal, is in no output, history or row."""
    goal, = stage.goals_of(TA)
    stage.all(script)
    assert stage.wait(goal, "blocked", "failed") == ("blocked", 3)
    assert stage.ledger.last_event(goal)[4] == "model_not_available"
    assert [(r[3], r[4], r[5], r[6]) for r in stage.calls(goal)] == [("invalid", "model_error", "unknown", 410)] * 2
    assert stage.ledger.used() == (820, 820) and len(stage.asked()) == 2


# ---------------------------------------------------------------------------
# S04-SEC-10 (c), -13: what a person can still do
# ---------------------------------------------------------------------------
@sec(10)
@sec(13)
@spend(1)
def test_a_pause_stops_the_running_call_and_a_resume_makes_a_new_one(stage) -> None:
    """N4-13 with the real parts: the pause is accepted at once, the call ends within seconds and stays paid, nothing is asked while the
    goal is paused, and after the resume another agent worker finishes the goal."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        first = stage.all("hang")
        until(lambda: stage.claimed(goal), 30, "the call is running")
        applied(cast.own.send(goal, command_body("pause", 2)), status="paused", version=3)
        until(lambda: stage.settled(goal), 15, "the call is stopped and settled")
        assert [(r[3], r[5], r[6]) for r in stage.calls(goal)] == [("stopped", "stopped", 410)]
        settle(3)
        assert len(stage.asked()) == 1, "asked while the goal was paused"
        stage.end(first, how="stop")
        stage.agent()
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)
    assert [(r[0], r[1]) for r in stage.calls(goal)][:2] == [("plan", 1), ("plan", 2)] and len(stage.calls(goal)) == 6


@sec(10)
@sec(13)
def test_a_cancel_during_a_call_ends_everything(stage) -> None:
    """The money is settled, then the workflow ends; no further call."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.all("hang")
        until(lambda: stage.claimed(goal), 30, "the call is running")
        applied(cast.own.send(goal, command_body("cancel", 2)), status="cancelled", version=3)
    until(lambda: stage.settled(goal), 15, "the call is stopped and settled")
    until(lambda: stage.temporal.status(stage.workflow(goal)) != "RUNNING", 20, "the workflow has ended")
    assert len(stage.asked()) == 1 and stage.state(goal) == ("cancelled", 3)


# ---------------------------------------------------------------------------
# S04-SPEND-02, -04
# ---------------------------------------------------------------------------
@spend(2)
@spend(4)
def test_no_money_then_a_person_decides(stage) -> None:
    """The goal pauses without a call. New money alone changes nothing in several reads of the workflow; the resume of an owner does."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.ledger.leave(day=409)
        stage.all(**{READ_INTERVAL: 500})
        assert stage.wait(goal, "paused_budget", "blocked", "failed", "running") == ("paused_budget", 3)
        assert stage.ledger.last_event(goal)[4] == "budget_not_available" and stage.asked() == [] and stage.calls(goal) == []
        stage.ledger.leave(day=200_000)
        settle(4)
        assert stage.state(goal) == ("paused_budget", 3) and stage.asked() == []
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)


def _paused_with_a_paid_plan(stage: AgentStage, cast) -> str:
    """900 paise are left of the day: enough to accept the goal, to plan it and for one more call, but its tasks can cost more. That is no fault
    of the plan, so the goal pauses at once and keeps the paid answer. N4-51: nobody but the log learns which limit it was."""
    goal = stage.goal(cast)
    stage.ledger.leave(day=900)
    stage.all(**{READ_INTERVAL: 500})
    assert stage.wait(goal, "paused_budget", "blocked", "failed", "running") == ("paused_budget", 3)
    assert stage.ledger.used()[0] <= 200_000 - 410, "vacuous: no second call was left"
    assert stage.ledger.last_event(goal) == ("goal.budget_paused", 3, "planning", "paused_budget", "budget_not_available", "system")
    assert [(r[0], r[1], r[3], r[5]) for r in stage.calls(goal)] == [("plan", 1, "valid", "measured")]
    assert stage.ledger.plans(goal) == 0 and _tools(stage, goal) == []
    line, = until(lambda: [r for r in stage.records(ACTIVITY) if r["msg"] == "a plan costs more than is left"], 5, "the line of the activity worker")
    assert (line["goal_id"], line["limit_kind"]) == (goal, "tenant_day") and not any("minor" in k for k in line)
    told = {"API": Api(cast.url, cast.own.token).get_goal(goal).text, "Temporal": "".join(str(e) for e in stage.temporal.history(stage.workflow(goal))),
            "event": stage.db.one(f"SELECT payload FROM domain_events WHERE aggregate_id = '{goal}' AND aggregate_version = 3")}
    for where, text in told.items():
        assert goal in text, f"vacuous: {where}"
        text = text.replace("max_model_spend_minor", "")  # the limit that the person asked for
        assert not [w for w in ("tenant_day", "global_month", "limit_kind", "_minor", "estimate", "charged") if w in text], where
    run = stage.once(MONITOR)
    assert findings(run) == {} and run.rc == CLEAN, (findings(run), "a paid answer that waits is no finding")
    return goal


@sec(5)
@spend(2)
@spend(4)
def test_a_plan_that_the_rest_of_the_day_cannot_pay_waits_for_the_next_day(stage) -> None:
    """Section 5.5, N4-44 with the real parts: the next day a person resumes the goal, and the plan that was paid the day before runs without a new
    call. The clock of the server can't be moved, so the operator moves every window one day back, on this throwaway database."""
    with stage.api() as cast:
        goal = _paused_with_a_paid_plan(stage, cast)
        stage.ledger.next_day()
        settle(3)
        assert stage.state(goal) == ("paused_budget", 3) and len(stage.asked()) == 1, "a new day alone starts nothing"
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)
    assert stage.state(goal) == ("running", 5)
    assert [(r[0], r[1], r[5]) for r in stage.calls(goal)] == [(phase, 1, "measured") for phase in DEFAULT_PHASES]
    assert len(stage.asked()) == len(DEFAULT_PHASES), "the plan was asked for twice"


@sec(13)
@spend(4)
def test_a_cancel_ends_a_goal_with_a_paid_plan(stage) -> None:
    """N4-52 with the real parts: a resume that comes too early asks for nothing, then the cancel ends the workflow. The monitor finds nothing."""
    with stage.api() as cast:
        goal = _paused_with_a_paid_plan(stage, cast)
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        until(lambda: stage.state(goal) == ("paused_budget", 5), 30, "the goal pauses again")
        applied(cast.own.send(goal, command_body("cancel", 5)), status="cancelled", version=6)
    until(lambda: stage.temporal.status(stage.workflow(goal)) != "RUNNING", 20, "the workflow has ended")
    assert len(stage.asked()) == len(stage.calls(goal)) == 1 and stage.ledger.plans(goal) == 0
    run = stage.once(MONITOR)
    assert findings(run) == {} and run.rc == CLEAN, findings(run)
