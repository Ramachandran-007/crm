"""The activities of S03 on a real PostgreSQL: first what they must refuse (S03 design 4.2, 12.2). S04: test_model_activities_db.py."""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from typing import Any

import pytest
from orchestrator_testkit import S04_TABLES, NoFaults, Stack, run_activity
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from temporalio.exceptions import ApplicationError

from revenueos_contracts import (
    GOAL_TRANSITIONS,
    GoalRef,
    GoalStatus,
    Snapshot,
    goal_workflow_id,
)
from revenueos_persistence import new_id, tenant_transaction

STEP, PLAN, FAIL = "synthetic_step", "start_planning", "fail_goal"
EFFECTS = (STEP, PLAN, FAIL)


def run(
    stack: Stack, name: str, goal: GoalRef, number: int = 1, *, workflow_id: str | None = None, faults: Any = None
) -> Snapshot:
    """One activity inside the workflow of ``goal``. ``number`` is the step or the row version."""
    more = {} if name == "read_goal" else {"step" if name == STEP else "row_version": number}
    answer: Snapshot = run_activity(stack, name, goal, workflow_id=workflow_id, faults=faults, **more)
    return answer


def in_state(stack: Stack, status: str, **kw: Any) -> GoalRef:
    goal = stack.goal(**kw)
    if status != "accepted":
        stack.force(goal, status)
    return goal


# ---- refused, and nothing written ----------------------------------------------------------------


@pytest.mark.parametrize("name", ("read_goal", *EFFECTS))
def test_another_workflow_id_is_refused_and_not_retried(stack: Stack, name: str) -> None:
    goal, other = stack.goal(deadline="-1 second"), stack.goal()
    before = stack.image(goal)
    for workflow_id in (goal_workflow_id(other.tenant_id, other.goal_id), f"x{goal_workflow_id(goal.tenant_id, goal.goal_id)}"):
        with pytest.raises(ApplicationError) as e:
            run(stack, name, goal, workflow_id=workflow_id)
        assert (e.value.message, e.value.type, e.value.non_retryable) == ("not_this_goal", "not_this_goal", True)
    assert stack.image(goal) == before


@pytest.mark.parametrize("name", ("read_goal", *EFFECTS))
def test_another_tenants_goal_looks_like_no_goal(stack: Stack, name: str) -> None:
    goal = stack.goal(deadline="-1 second")
    before = stack.image(goal)
    crossed = GoalRef(tenant_id=stack.tenant(), goal_id=goal.goal_id)
    unknown = GoalRef(tenant_id=goal.tenant_id, goal_id=new_id())
    assert run(stack, name, crossed) == run(stack, name, unknown) == Snapshot(outcome="goal_not_found")
    assert stack.image(goal) == before and stack.image(crossed) == stack.image(unknown) == [[]] * (5 + len(S04_TABLES))


@pytest.mark.parametrize("name", EFFECTS)
def test_no_effect_for_a_suspended_tenant(stack: Stack, name: str) -> None:
    goal = in_state(stack, "planning" if name == STEP else "accepted", deadline="-1 second")
    stack.set_tenant(goal.tenant_id, "suspended")
    before = stack.image(goal)
    assert run(stack, name, goal).outcome == run(stack, "read_goal", goal).outcome == "tenant_not_active"
    assert stack.image(goal) == before


@pytest.mark.parametrize("status", [s for s in GoalStatus if s != "planning"])
def test_a_step_runs_only_in_planning(stack: Stack, status: str) -> None:
    goal = in_state(stack, status)
    before = stack.image(goal)
    assert run(stack, STEP, goal) == run(stack, "read_goal", goal).model_copy(update={"outcome": "stale"})
    assert stack.image(goal) == before


@pytest.mark.parametrize("status", [s for s in GoalStatus if s != "accepted"])
def test_planning_starts_only_from_accepted(stack: Stack, status: str) -> None:
    goal = in_state(stack, status)
    before = stack.image(goal)
    assert run(stack, PLAN, goal).outcome == "stale"
    assert stack.image(goal) == before


@pytest.mark.parametrize("status", list(GoalStatus))
def test_the_deadline_fails_only_the_five_states_of_the_rulings(stack: Stack, status: str) -> None:
    """D-56 and D-65. Never ``paused_budget``, and ``awaiting_approval`` belongs to a later stage."""
    goal = in_state(stack, status, deadline="-1 second")
    before = stack.image(goal)
    answer = run(stack, FAIL, goal)
    if status in ("accepted", "planning", "paused", "running", "blocked"):
        assert GoalStatus.FAILED in GOAL_TRANSITIONS[GoalStatus(status)]
        assert (answer.outcome, answer.status, answer.row_version) == ("applied", "failed", 2)
        assert stack.events(goal) == ["1:goal.created", "2:goal.failed"]
        assert stack.rows(goal, "SELECT interrupted_status FROM goals WHERE id = :g") == [(None,)]
    else:
        assert answer.outcome == "stale" and stack.image(goal) == before


def test_not_before_the_deadline_and_the_seconds_are_rounded_up(stack: Stack) -> None:
    for deadline, left in (("900 milliseconds", 1), ("-100 milliseconds", 0), ("-90 seconds", -90)):
        assert run(stack, "read_goal", stack.goal(deadline=deadline)).seconds_left == left
    ahead = stack.goal(deadline="20 seconds")
    before = stack.image(ahead)
    assert run(stack, FAIL, ahead).outcome == "stale" and stack.image(ahead) == before


@pytest.mark.parametrize("name", (PLAN, FAIL))
def test_a_decision_on_an_old_version_is_refused(stack: Stack, name: str) -> None:
    goal = stack.goal(deadline="-1 second")
    stack.command(goal, "pause")
    stack.command(goal, "resume")  # accepted again, now version 3
    before = stack.image(goal)
    for version in (1, 2, 4):
        assert run(stack, name, goal, version).outcome == "stale"
    assert stack.image(goal) == before
    assert run(stack, name, goal, 3).outcome == "applied"


def test_a_missing_event_is_an_error_and_rolls_back(stack: Stack) -> None:
    goal = stack.goal()
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        c.execute(text("UPDATE goals SET row_version = 7 WHERE id = :g"), {"g": goal.goal_id})
    before = stack.image(goal)
    with pytest.raises(Exception, match="No row was found"):
        run(stack, PLAN, goal, 7)
    assert stack.image(goal) == before


def test_the_transaction_ends_by_itself(stack: Stack) -> None:
    """Somebody holds the goal row: the attempt gives up before the workflow's 10 s are over."""
    goal = stack.goal()
    before = stack.image(goal)
    with stack.owner.connect() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(goal.tenant_id)})
        c.execute(text("SET LOCAL idle_in_transaction_session_timeout = '9s'"))  # so that a failing test ends
        c.execute(text("SELECT 1 FROM goals WHERE id = :g FOR UPDATE"), {"g": goal.goal_id})
        start = time.monotonic()
        with pytest.raises(DBAPIError):
            run(stack, PLAN, goal)
        assert 4 < time.monotonic() - start < 8
    assert stack.image(goal) == before
    assert run(stack, PLAN, goal).outcome == "applied"  # the pool has replaced the connection


# ---- one effect per key ----------------------------------------------------------------------------


def test_start_planning_once(stack: Stack) -> None:
    goal = stack.goal()
    first, second = run(stack, PLAN, goal), run(stack, PLAN, goal)
    assert (first.outcome, second.outcome) == ("applied", "repeated")
    assert (first.status, first.row_version) == (second.status, second.row_version) == ("planning", 2)
    assert stack.operations(goal) == ["planning:1"]
    assert stack.events(goal) == ["1:goal.created", "2:goal.planning_started"]
    created, planned = stack.rows(goal, "SELECT * FROM domain_events WHERE aggregate_id = :g ORDER BY aggregate_version")
    assert (planned.actor_type, planned.actor_id) == ("system", "goal-workflow")
    assert (planned.causation_id, planned.correlation_id) == (created.id, created.correlation_id)
    ((entered, written),) = stack.rows(goal, """SELECT g.status_entered_at, o.created_at FROM goals g JOIN goal_operations o
        ON o.goal_id = g.id WHERE g.id = :g""")  # fmt: skip
    assert planned.occurred_at == entered == written  # one database time
    assert stack.rows(goal, "SELECT 1 FROM audit_log WHERE goal_id = :g") == []


def test_a_step_leaves_only_its_key_and_digest(stack: Stack) -> None:
    goal = in_state(stack, "planning")
    goals, _, *others = stack.image(goal)
    assert [run(stack, STEP, goal, n).outcome for n in (1, 1, 2, 3, 3)] == ["applied", "repeated", "applied", "applied", "repeated"]
    rows = stack.rows(goal, "SELECT operation_key, result_digest FROM goal_operations WHERE goal_id = :g ORDER BY 1")
    assert rows == [(f"step:{n}", hashlib.sha256(f"{goal.goal_id}:{n}".encode()).hexdigest()) for n in (1, 2, 3)]
    after_goals, _, *after_others = stack.image(goal)
    assert (after_goals, after_others) == (goals, others)


@pytest.mark.parametrize("name", EFFECTS)
def test_ten_attempts_at_once_give_one_effect(stack: Stack, name: str) -> None:
    goal = in_state(stack, "planning" if name == STEP else "accepted", deadline="-1 second")
    answers: list[str] = []
    threads = [threading.Thread(target=lambda: answers.append(run(stack, name, goal).outcome)) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(answers) == ["applied"] + ["repeated"] * 9
    assert len(stack.operations(goal)) == 1 and len(stack.events(goal)) == (1 if name == STEP else 2)


def test_a_pause_waits_for_the_step_and_stops_the_next_one(stack: Stack) -> None:
    goal = in_state(stack, "planning")
    inside, go = threading.Event(), threading.Event()

    class Hold(NoFaults):
        def at(self, point: str, subject: uuid.UUID | None = None) -> None:
            if point == "synthetic_step_slow":
                assert subject == goal.goal_id
                inside.set()
                go.wait(3)

    step = threading.Thread(target=lambda: run(stack, STEP, goal, 1, faults=Hold()))
    step.start()
    assert inside.wait(5)
    pause = threading.Thread(target=lambda: stack.command(goal, "pause"))
    pause.start()
    pause.join(0.5)
    assert pause.is_alive()  # it waits for the row
    go.set()
    step.join()
    pause.join()
    assert run(stack, STEP, goal, 2).outcome == "stale"
    assert stack.operations(goal) == ["step:1"] and stack.status(goal) == ("paused", 2)


@pytest.mark.parametrize("name", EFFECTS)
def test_the_fault_points_are_called_in_order(stack: Stack, name: str) -> None:
    goal = in_state(stack, "planning" if name == STEP else "accepted", deadline="-1 second")
    seen: list[tuple[str, int]] = []

    class Look(NoFaults):
        def at(self, point: str, subject: uuid.UUID | None = None) -> None:
            assert subject == goal.goal_id
            seen.append((point.removeprefix(f"{name}_"), len(stack.operations(goal))))  # what is committed

    run(stack, name, goal, faults=Look())
    assert seen == [
        ("kill_before_transaction", 0), ("hold_before_transaction", 0), ("slow", 0), ("kill_before_commit", 0),
        ("kill_after_commit", 1),
    ]  # fmt: skip


# ---- the locks of S04 (S04 design sections 9.3 and 9.4) -------------------------------------------------


@pytest.mark.parametrize("name", EFFECTS)
def test_a_held_goal_is_not_started_but_ends_at_its_deadline(stack: Stack, name: str) -> None:
    goal = in_state(stack, "planning" if name == STEP else "accepted", deadline="-1 second")
    stack.quarantine(goal)
    before = stack.image(goal)
    if name == FAIL:
        assert run(stack, name, goal).outcome == "applied"
    else:
        assert run(stack, name, goal).outcome == "held" and stack.image(goal) == before


@pytest.mark.parametrize("name", EFFECTS)
def test_an_effect_waits_for_a_suspension_and_then_does_nothing(stack: Stack, name: str) -> None:
    """SR-122: before S04 the tenant was read without a lock."""
    goal = in_state(stack, "planning" if name == STEP else "accepted", deadline="-1 second")
    before = stack.image(goal)
    answers: list[Snapshot] = []
    effect = threading.Thread(target=lambda: answers.append(run(stack, name, goal)))
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        c.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": goal.tenant_id})
        effect.start()
        effect.join(1)
        assert effect.is_alive()
    effect.join()
    assert answers[0].outcome == "tenant_not_active" and stack.image(goal) == before
