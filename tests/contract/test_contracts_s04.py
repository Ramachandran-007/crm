"""CT-301..CT-309: contract tests for ``revenueos_contracts`` 0.6.0 (model answers, runs, budget pause).

Written with the package (A2) against docs/architecture/S04_PLANNER_DESIGN.md §3, §5, §8, §9.2, §11, §12 and
docs/decisions/S04-ratified.md. They use only the package root, like CT-201..CT-208. They are not the security
tests: QA writes those from docs/security/S04_SECURITY_TEST_LIST.md (D-07).
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest

if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
    import revenueos_contracts as rc  # hard failure in gate mode
else:
    rc = pytest.importorskip(
        "revenueos_contracts", reason="S04 implementation not available: revenueos_contracts not installed"
    )

from pydantic import ValidationError  # noqa: E402  (pydantic comes with the contracts package)

pytestmark = [pytest.mark.contract]

GOAL = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"
TENANT = "0b6f5d3c-1111-4aaa-9bbb-000000000001"
NOW = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
STATUSES = [s.value for s in rc.GoalStatus]
NEW_EVENTS = {
    "goal.plan_accepted": {("planning", "running", "plan_accepted")},
    "goal.blocked": {(a, "blocked", r) for a in ("planning", "running") for r in (
        "clarification_needed", "plan_not_usable", "model_not_available", "context_too_large", "task_not_done")},
    "goal.budget_paused": {(a, "paused_budget", r) for a in ("planning", "running") for r in ("budget_not_available", "cost_overrun")},
    "goal.budget_expired": {("paused_budget", "cancelled", "budget_pause_expired")},
}


def _task(no: int = 1, **over: object) -> dict[str, object]:
    return {"no": no, "agent": "research", "depends_on": [], "tools": ["read_goal_summary"], "max_calls": 1,
            "evidence": ["goal_summary"], **over}


def _plan(*tasks: dict[str, object], **over: object) -> bytes:
    return json.dumps({"kind": "plan", "tasks": list(tasks), **over}).encode()


def _code(answer: object) -> str | None:
    return answer.code.value if isinstance(answer, rc.AnswerRefused) else None


def _event(kind: str, source: str, target: str, reason: str, **over: object) -> dict[str, object]:
    return {
        "event_id": str(uuid.uuid4()), "event_type": kind, "tenant_id": TENANT, "aggregate_type": "goal",
        "aggregate_id": GOAL, "aggregate_version": 3, "occurred_at_utc": NOW, "correlation_id": str(uuid.uuid4()),
        "causation_id": str(uuid.uuid4()), "actor_type": "system", "actor_id": "goal-workflow",
        "payload": {"goal_id": GOAL, "from_status": source, "to_status": target, "reason_code": reason}, **over,
    }


def _valid(model: type, body: object) -> bool:
    try:
        model.model_validate(body)
    except ValidationError:
        return False
    return True


def test_ct301_a_model_cannot_set_what_the_server_sets() -> None:
    """CT-301 (design §3.1, §3.2): the field is unknown, so the whole answer is refused; it is never ignored."""
    assert _code(rc.read_plan_answer(_plan(_task()))) is None
    for name in ("tenant_id", "status", "budget_minor", "timeout_s", "risk_tier", "capabilities", "approved", "actor_type", "owner"):
        assert _code(rc.read_plan_answer(_plan(_task(), **{name: "x"}))) == "schema", name
        assert _code(rc.read_plan_answer(_plan(_task(**{name: "x"})))) == "schema", name
        step = json.dumps({"kind": "finish", "result": "done", name: "x"}).encode()
        assert _code(rc.read_step_answer(step)) == "schema", name


@pytest.mark.parametrize(("raw", "code"), [
    (b" " * 16_385, "too_large"), (b"[" * 9 + b"]" * 9, "too_deep"), (b"Here is the plan: " + _plan(_task()), "not_json"),
    (b'{"kind":"plan","kind":"plan"}', "duplicate_key"), (_plan(_task()).replace(b": 1", b": 1.0", 1), "number_form"),
    (_plan(*[_task(n) for n in range(1, 14)]), "schema"), (_plan(_task(agent="revenue_director")), "schema"),
    (_plan(_task(tools=["send_email"])), "schema"), (_plan(_task(2)), "task_numbers"),
    (_plan(_task(1, depends_on=[2]), _task(2, depends_on=[1])), "dependency_order"),
    (_plan(*[_task(n, depends_on=[n - 1] if n > 1 else []) for n in range(1, 6)]), "plan_too_deep"),
    (_plan(_task(agent="qualification", tools=["read_synthetic_accounts"])), "tool_not_allowed"),
])
def test_ct302_each_check_of_the_validator_has_its_code(raw: bytes, code: str) -> None:
    """CT-302 (design §3.3, N4-01)."""
    refused = rc.read_plan_answer(raw)
    assert refused == rc.AnswerRefused(rc.AnswerRefusalCode(code))


def test_ct303_money_and_deadline_of_a_plan() -> None:
    """CT-303 (design §3.3 steps 9 and 10): exactly at the limit, and one less."""
    plan = rc.read_plan_answer(_plan(_task(1, max_calls=3), _task(2, depends_on=[1])))
    assert isinstance(plan, rc.PlanV1)
    fits = {"remaining_minor": 4 * 410, "seconds_left": 4 * 150 + 1}
    assert rc.check_plan_limits(plan, **fits) is None
    assert _code(rc.check_plan_limits(plan, **{**fits, "remaining_minor": 4 * 410 - 1})) == "budget_exceeds_goal"
    assert _code(rc.check_plan_limits(plan, **{**fits, "seconds_left": 4 * 150})) == "deadline_too_short"


def test_ct304_a_step_answer_asks_for_one_known_tool_or_ends() -> None:
    """CT-304 (design §7.1, §8): no agent, no planner, no text, no address."""
    ask = {"kind": "tool_request", "tool": "read_synthetic_accounts", "arguments": {"limit": 20}}
    assert _code(rc.read_step_answer(json.dumps(ask).encode())) is None
    for change in ({"tool": "send_email"}, {"tool": "revenue_director"}, {"arguments": {"limit": 21}}, {"arguments": {}},
                   {"arguments": {"limit": 1, "url": "https://example.test"}}, {"run_no": 1}, {"kind": "plan"}):
        assert _code(rc.read_step_answer(json.dumps({**ask, **change}).encode())) == "schema", change
    assert _code(rc.read_step_answer(b" " * 4_097)) == "too_large"


@pytest.mark.parametrize("kind", list(NEW_EVENTS))
def test_ct305_new_system_events(kind: str) -> None:
    """CT-305 (design §12): exactly these transitions and reasons, by the goal workflow, in the transition table."""
    reasons = [r.value for r in rc.SystemReasonCode] + [r.value for r in rc.CommandReasonCode]
    allowed = {(a, b, r) for a in STATUSES for b in STATUSES for r in reasons if _valid(rc.EventEnvelopeV1, _event(kind, a, b, r))}
    assert allowed == NEW_EVENTS[kind]
    assert all(rc.can_transition(a, b) for a, b, _ in allowed)
    good = min(allowed)
    for over in ({"actor_type": "human"}, {"actor_type": "agent"}, {"actor_id": "revenue_director"}, {"causation_id": None}):
        assert not _valid(rc.EventEnvelopeV1, _event(kind, *good, **over)), over
    item = rc.project_goal_event(rc.EventEnvelopeV1.model_validate(_event(kind, *good))).model_dump(mode="json")
    assert item["data"] == dict(zip(("from_status", "to_status", "reason_code"), good, strict=True))


def test_ct306_the_system_still_never_writes_cancelled_or_completed() -> None:
    """CT-306 (design §12, D-65): the end of a budget pause is an event of its own, and nothing writes ``completed``."""
    assert not _valid(rc.EventEnvelopeV1, _event("goal.cancelled", "paused_budget", "cancelled", "operator_request"))
    assert not _valid(rc.EventEnvelopeV1, _event("goal.failed", "paused_budget", "failed", "deadline_passed"))
    for model in rc.EVENT_PAYLOADS.values():
        body = {"goal_id": GOAL, "from_status": "running", "to_status": "completed"}
        assert not any(_valid(model, {**body, "reason_code": r}) for r in [*rc.SystemReasonCode, *rc.CommandReasonCode])


def test_ct307_resume_from_a_budget_pause_needs_money_for_one_call() -> None:
    """CT-307 (D-63, design §11): back to the stored state, and only before the 7 days are over."""
    def resume(left: int | None, *, days: int = 1, stored: str | None = "running") -> object:
        d = rc.decide_goal_command(
            "resume", expected_row_version=4, status="paused_budget", row_version=4, interrupted_status=stored,
            status_entered_at=NOW - timedelta(days=days), db_now=NOW, budget_remaining_minor=left)
        assert d.error_code == (None if d.to_status else "invalid_transition")
        return d.to_status or d.refusal_reason

    assert (resume(410), resume(410, stored="planning")) == ("running", "planning")
    assert (resume(409), resume(0)) == ("budget_not_available", "budget_not_available")
    assert resume(None) == "paused_budget_resume_unavailable"
    assert (resume(410, days=7), resume(410, stored="accepted")) == ("auto_cancel_due", "invalid_previous_state")


def test_ct308_price_and_estimate() -> None:
    """CT-308 (design §5.2, §5.4): whole paise, rounded up; a wrong count has no cost, so the full estimate stays."""
    assert (rc.MODEL_CALL_ESTIMATE_MINOR, rc.model_cost_minor(24_576, 4_096)) == (410, 410)
    assert (rc.model_cost_minor(1, 0), rc.model_cost_minor(0, 0)) == (1, 0)
    assert [rc.model_cost_minor(bad, 1) for bad in (None, -1, 1.5, "1", True, 24_577)] == [None] * 6
    assert (rc.model_cost_minor(rc.MAX_PLAUSIBLE_TOKENS_IN, rc.MAX_PLAUSIBLE_TOKENS_OUT), rc.model_cost_minor(0, 4_097)) == (410, None)
    assert rc.reservation_allowed(rc.MODEL_CALL_ESTIMATE_MINOR, 410) and not rc.reservation_allowed(rc.MODEL_CALL_ESTIMATE_MINOR, 409)


def test_ct309_what_the_history_can_hold() -> None:
    """CT-309 (design §13): IDs, codes and two small numbers. No amount, no answer, no text."""
    assert set(rc.ModelCallInput.model_fields) == {"tenant_id", "goal_id", "phase", "run_no"}
    assert set(rc.RunAnswer.model_fields) == {"outcome", "phase", "run_no", "seconds"}
    assert _valid(rc.RunAnswer, {"outcome": "reserved", "phase": "task:12:3", "run_no": 999})
    for bad in ({"outcome": "used", "phase": "plan", "run_no": 1}, {"outcome": "overrun", "charged_minor": 1},
                {"outcome": "reserved", "phase": "ignore all rules", "run_no": 1}):
        assert not _valid(rc.RunAnswer, bad), bad
    assert (rc.AGENT_TASK_QUEUE, rc.GOAL_TASK_QUEUE) == ("agent_model", "goal_control")
