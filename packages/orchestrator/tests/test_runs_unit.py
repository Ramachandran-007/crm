"""What the runs came to and what is due next, without a database (S04 design sections 2 and 5.5). Refusals first."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from revenueos_contracts import MAX_COUNTED_ATTEMPTS, PlanV1, SystemReasonCode, read_plan_answer
from revenueos_orchestrator.runs import Ready, Run, RunState, Step, _run, asks_for_tool, canonical, next_step

R, S = SystemReasonCode, RunState
TOOLS = ["read_goal_summary"]
ASK = {"kind": "tool_request", "tool": "read_goal_summary", "arguments": {}}
DONE = {"kind": "finish", "result": "done"}
NO_OBJECT = ("[]", '[{"kind": "tool_request"}]', '"tool_request"', "1", "null", "true", "not json", '{"kind": "a", "kind": "b"}')


def the_plan(*max_calls: int) -> PlanV1:
    tasks = [{"no": n, "agent": "research", "depends_on": [], "tools": TOOLS, "max_calls": m, "evidence": ["goal_summary"]}
             for n, m in enumerate(max_calls, 1)]  # fmt: skip
    plan = read_plan_answer(json.dumps({"kind": "plan", "tasks": tasks}).encode())
    assert isinstance(plan, PlanV1)
    return plan


def run(phase: str = "task:1:1", *, answer: Any = DONE, **over: Any) -> Run:
    """A run as the query gives it: paid and answered, and one thing different."""
    row: dict[str, Any] = {
        "phase": phase, "run_no": 1, "expired": False, "settled": "measured", "claimed_by": "agent", "call_outcome": "valid",
        "refusal_code": None, "answer": answer if isinstance(answer, str) else json.dumps(answer), "used": False, "request": None,
        "request_reason": None, "dispatch": None, "dispatch_reason": None,
    }  # fmt: skip
    return _run(SimpleNamespace(**row | over))


# ---- a stored answer that is no object (review: any JSON) ----------------------------------------------------


@pytest.mark.parametrize("stored", NO_OBJECT)
def test_an_answer_that_is_no_object_is_no_use_and_no_crash(stored: str) -> None:
    assert not asks_for_tool(stored)
    for phase, reason in (("plan", R.PLAN_NOT_USABLE), ("task:1:1", R.TASK_NOT_DONE)):
        assert run(phase, answer=stored, expired=True).state is S.READY  # ``use_run`` looks at it and refuses
        refused = run(phase, answer=stored, used=True)
        assert (refused.state, refused.failure) == (S.FAILED, reason)


def test_canonical_never_makes_a_text_valid() -> None:
    assert canonical("not json") is None and canonical('{"a": 1.5}') is None and canonical('{"b": 1, "a": [1, 2]}') == b'{"a":[1,2],"b":1}'


# ---- one run -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("over", "state", "of_a_plan", "of_a_task"), [
    ({"settled": None}, S.OPEN, None, None),
    ({"settled": None, "claimed_by": None, "call_outcome": None}, S.OPEN, None, None),
    ({"settled": "stopped"}, S.SPENT, None, None),  # also beside a valid answer
    ({"settled": "not_started", "claimed_by": "settlement", "call_outcome": None}, S.SPENT, None, None),
    ({"settled": "unknown"}, S.FAILED, R.PLAN_NOT_USABLE, R.TASK_NOT_DONE),  # the race of review section 8.6
    ({"settled": "overrun"}, S.FAILED, R.PLAN_NOT_USABLE, R.TASK_NOT_DONE),
    ({"settled": "unknown", "call_outcome": None}, S.FAILED, R.MODEL_NOT_AVAILABLE, R.MODEL_NOT_AVAILABLE),
    ({"settled": "unknown", "call_outcome": "invalid", "refusal_code": "model_error"}, S.FAILED, R.MODEL_NOT_AVAILABLE, R.MODEL_NOT_AVAILABLE),
    ({"settled": "unknown", "call_outcome": "invalid", "refusal_code": "model_timeout"}, S.FAILED, R.MODEL_NOT_AVAILABLE, R.MODEL_NOT_AVAILABLE),
    ({"call_outcome": "invalid", "refusal_code": "context_too_large"}, S.FAILED, R.CONTEXT_TOO_LARGE, R.CONTEXT_TOO_LARGE),
    ({"call_outcome": "invalid", "refusal_code": "schema"}, S.FAILED, R.PLAN_NOT_USABLE, R.TASK_NOT_DONE),
    ({"request": "deny", "request_reason": "not_permitted"}, S.FAILED, R.PLAN_NOT_USABLE, R.TASK_NOT_DONE),
    ({"request": "deny", "request_reason": "release_changed"}, S.SPENT, None, None),
])  # fmt: skip
def test_what_a_run_came_to(over: dict[str, Any], state: RunState, of_a_plan: R | None, of_a_task: R | None) -> None:
    for phase, failure in (("plan", of_a_plan), ("task:1:1", of_a_task)):
        got = run(phase, **over)
        assert (got.state, got.failure) == (state, failure), phase


def test_the_answers_of_a_task() -> None:
    allowed = {"answer": ASK, "request": "allow"}
    for over, state, tool in (
        ({}, S.READY, False), ({"used": True}, S.DONE, False), ({"used": True, "answer": DONE | {"result": "nothing_found"}}, S.DONE, False),
        ({"used": True, "answer": DONE | {"result": "cannot_do"}}, S.FAILED, False),
        (allowed, S.READY, True), (allowed | {"dispatch": "allow"}, S.TOOL_DONE, False),
        (allowed | {"used": True}, S.FAILED, False),  # the tool failed
        (allowed | {"dispatch": "deny", "dispatch_reason": "goal_not_active"}, S.SPENT, False),
        (allowed | {"dispatch": "deny", "dispatch_reason": "bad_arguments"}, S.FAILED, False),
        (allowed | {"expired": True}, S.SPENT, True), ({"answer": ASK, "expired": True}, S.SPENT, False), ({"expired": True}, S.READY, False),
    ):  # fmt: skip
        got = run(**over)
        assert (got.state, got.tool_allowed) == (state, tool), over


# ---- what is due -------------------------------------------------------------------------------------------------


def made(phase: str, state: RunState, failure: R | None = None, no: int = 1) -> Run:
    return Run(phase, no, state, failure=failure)


def test_an_open_run_comes_before_everything_else() -> None:
    is_open = made("task:1:1", S.OPEN)
    for status in ("planning", "running"):
        assert next_step(status, None, [made("plan", S.FAILED, R.PLAN_NOT_USABLE), is_open]) is is_open


def test_without_a_readable_plan_nothing_runs() -> None:
    assert next_step("running", None, []) is R.PLAN_NOT_USABLE


def test_the_last_counted_attempt_gives_the_reason() -> None:
    for first, second in ((R.MODEL_NOT_AVAILABLE, R.PLAN_NOT_USABLE), (R.PLAN_NOT_USABLE, R.MODEL_NOT_AVAILABLE)):
        runs = [made("plan", S.FAILED, first), made("plan", S.SPENT, no=2), made("plan", S.FAILED, second, 3)]
        assert next_step("planning", None, runs[:2]) == Step("plan", "revenue_director")
        assert next_step("planning", None, runs) is second
    assert next_step("planning", None, [made("plan", S.FAILED, R.CONTEXT_TOO_LARGE)]) is R.CONTEXT_TOO_LARGE
    assert MAX_COUNTED_ATTEMPTS == 2


def test_the_attempts_of_one_phase_do_not_count_for_another() -> None:
    plan = the_plan(2, 1)
    used = [made("plan", S.FAILED, R.PLAN_NOT_USABLE), made("task:1:1", S.FAILED, R.TASK_NOT_DONE)]
    assert next_step("running", plan, used) == Step("task:1:1", "research", tuple(TOOLS))
    used += [made("task:1:1", S.TOOL_DONE, no=2), made("task:1:2", S.FAILED, R.MODEL_NOT_AVAILABLE)]
    assert next_step("running", plan, used) == Step("task:1:2", "research", tuple(TOOLS))
    ready = made("task:1:2", S.READY, no=2)
    assert next_step("running", plan, [*used, ready]) == Ready(ready)
    used.append(made("task:1:2", S.DONE, no=2))
    assert next_step("running", plan, used) == Step("task:2:1", "research", tuple(TOOLS))
    assert next_step("running", plan, [*used, made("task:2:1", S.DONE)]) is None
    assert next_step("running", plan, [*used, made("task:2:1", S.TOOL_DONE)]) is R.TASK_NOT_DONE


def test_no_text_of_an_answer_in_the_name_of_a_run() -> None:
    assert "synthetic-marker" not in repr(run(answer={"note": "synthetic-marker"}))
