"""SR-156: what every effect makes of a refusal of ``lock_goal_for_effect``, also of a reason that nobody here knows.

The locks and the database are real. Only the word of the refusal is put in.
"""

from __future__ import annotations

import ast
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest
from agent_testkit import ACCOUNTS, call, claim, finish, plan, task
from orchestrator_testkit import Stack, run_activity

from revenueos_contracts import GoalRef
from revenueos_orchestrator import activities
from revenueos_persistence.effect_guard import NotAllowed, NotAllowedReason, lock_goal_for_effect
from revenueos_policy import gateway

REPO = Path(__file__).resolve().parents[3]
KNOWN = get_args(NotAllowedReason)
UNKNOWN = ("nobody_knows_this", "stopped")  # ``stopped`` is an outcome too, and means something else there
REASONS = (*KNOWN, *UNKNOWN)
PLAN = plan(task(1))


def planning(stack: Stack, **kw: Any) -> GoalRef:
    goal = stack.goal(**kw)
    assert run_activity(stack, "start_planning", goal, row_version=1).outcome == "applied"
    return goal


def with_a_plan(stack: Stack) -> GoalRef:
    goal = planning(stack)
    call(stack, goal, PLAN)
    return goal


def with_a_request(stack: Stack) -> GoalRef:
    goal = with_a_plan(stack)
    assert run_activity(stack, "use_run", goal).outcome == "used"
    call(stack, goal, ACCOUNTS, "task:1:1")
    return goal


def with_a_tool_due(stack: Stack) -> GoalRef:
    goal = with_a_request(stack)
    assert run_activity(stack, "use_run", goal).outcome == "tool_due"
    return goal


def with_an_old_budget_pause(stack: Stack) -> GoalRef:
    goal = planning(stack, limit=409)
    assert run_activity(stack, "reserve_run", goal).outcome == "paused_budget"
    stack.set_goal(goal, "status_entered_at = now() - interval '8 days'")
    return goal


# The activity, a goal for which it would do something, its number, and what it says without a refusal.
Case = tuple[str, Callable[[Stack], GoalRef], dict[str, int], str]
EFFECTS: dict[str, Case] = {
    "a plan starts": ("start_planning", lambda s: s.goal(), {"row_version": 1}, "applied"),
    "a step": ("synthetic_step", planning, {"step": 1}, "applied"),
    "money is reserved": ("reserve_run", planning, {}, "reserved"),
    "a plan is used": ("use_run", with_a_plan, {}, "used"),
    "a tool is asked for": ("use_run", with_a_request, {}, "tool_due"),
    "a tool runs": ("run_tool", with_a_tool_due, {}, "tool_done"),
}
ENDS: dict[str, Case] = {
    "the deadline": ("fail_goal", lambda s: s.goal(deadline="-1 second"), {"row_version": 1}, "applied"),
    "the end of a budget pause": ("expire_budget_pause", with_an_old_budget_pause, {"row_version": 3}, "applied"),
}


def refuse_with(monkeypatch: pytest.MonkeyPatch, reason: Any) -> str:
    """From now on the effect guard says no, after its real locks. Returns the word that the caller must give."""

    def refused(*args: Any) -> NotAllowed:
        locked = lock_goal_for_effect(*args)
        goal = locked.goal if isinstance(locked, NotAllowed) else locked
        return NotAllowed(reason, None if reason == "goal_not_found" else goal)

    for module in (activities, gateway):
        monkeypatch.setattr(module, "lock_goal_for_effect", refused)
    return "held" if reason in UNKNOWN else str(reason)


def in_the_log(caplog: pytest.LogCaptureFixture) -> set[Any]:
    return {r.__dict__.get("reason_code") for r in caplog.records if r.getMessage().startswith("no effect, for a reason")}


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("name", EFFECTS)
def test_no_effect_after_any_refusal(
    stack: Stack, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str, reason: str
) -> None:
    activity, make, number, done = EFFECTS[name]
    goal = make(stack)
    before = stack.image(goal)
    word = refuse_with(monkeypatch, reason)
    with caplog.at_level(logging.WARNING):
        assert run_activity(stack, activity, goal, **number).outcome == word
    assert in_the_log(caplog) == ({reason} if reason in UNKNOWN else set())
    assert stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g") == []
    if activity == "run_tool" and reason != "goal_not_found":  # the no is on record, and it uses the request up
        decided = "SELECT decision_phase, decision FROM policy_decisions WHERE goal_id = :g ORDER BY created_at"
        assert stack.rows(goal, decided) == [("request", "allow"), ("pre_dispatch", "deny")]
        return
    assert stack.image(goal) == before
    monkeypatch.undo()
    assert run_activity(stack, activity, goal, **number).outcome == done  # it was only a wait


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("name", ENDS)
def test_what_ends_a_goal_passes_over_only_the_reasons_it_names(
    stack: Stack, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str, reason: str
) -> None:
    activity, make, number, done = ENDS[name]
    goal = make(stack)
    before = stack.image(goal)
    word = refuse_with(monkeypatch, reason)
    with caplog.at_level(logging.WARNING):
        outcome = run_activity(stack, activity, goal, **number).outcome
    assert in_the_log(caplog) == ({reason} if reason in UNKNOWN else set())
    if reason == "held":
        assert outcome == done and stack.image(goal) != before
    else:
        assert outcome == word and stack.image(goal) == before


@pytest.mark.parametrize("reason", REASONS)
def test_a_paid_call_is_settled_whatever_the_reason_is(stack: Stack, monkeypatch: pytest.MonkeyPatch, reason: str) -> None:
    goal = planning(stack)
    run_activity(stack, "reserve_run", goal)
    claim(stack, goal, "plan", 1)
    finish(stack, goal, "plan", 1, PLAN)
    refuse_with(monkeypatch, reason)
    assert run_activity(stack, "settle_run", goal).outcome == "measured"


def test_these_are_all_the_callers() -> None:
    """A new caller of the effect guard belongs into the tests above, or into those of the gateway."""
    found: set[tuple[str, str]] = set()
    for source in [*REPO.glob("apps/*/src/**/*.py"), *REPO.glob("packages/*/src/**/*.py")]:
        for function in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                names = {n.id for n in ast.walk(function) if isinstance(n, ast.Name)}
                names |= {n.attr for n in ast.walk(function) if isinstance(n, ast.Attribute)}
                if "lock_goal_for_effect" in names:
                    found.add((source.name, function.name))
    assert found == {
        ("activities.py", "_effect"), ("activities.py", "_goal_at_work"), ("activities.py", "_run_tool"),
        ("gateway.py", "request_tool"), ("gateway.py", "review_plan"), ("gateway.py", "run_tool"),
    }  # fmt: skip
