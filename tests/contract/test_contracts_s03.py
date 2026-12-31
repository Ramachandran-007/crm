"""CT-201..CT-208: contract tests for ``revenueos_contracts`` 0.5.0 (durable workflows);
CT-201 changed for 0.6.0 (S04-ratified D-65).

Written with the package (ticket S03-T1) against docs/architecture/S03_WORKFLOW_DESIGN.md §2, §4, §5 and
docs/decisions/S03-ratified.md. They use only the package root, like CT-101..CT-108. They are not the security
tests: QA writes those from docs/security/S03_SECURITY_TEST_LIST.md (D-07).
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest

if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
    import revenueos_contracts as rc  # hard failure in gate mode
else:
    rc = pytest.importorskip(
        "revenueos_contracts", reason="S03 implementation not available: revenueos_contracts not installed"
    )

from pydantic import ValidationError  # noqa: E402  (pydantic comes with the contracts package)

pytestmark = [pytest.mark.contract]

GOAL = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"
TENANT = "0b6f5d3c-1111-4aaa-9bbb-000000000001"
NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
STATUSES = [s.value for s in rc.GoalStatus]
REASON = {"goal.planning_started": "workflow_started", "goal.failed": "deadline_passed"}


def _event(event_type: str, source: str, target: str, **over: object) -> dict[str, object]:
    return {
        "event_id": str(uuid.uuid4()), "event_type": event_type, "tenant_id": TENANT, "aggregate_type": "goal",
        "aggregate_id": GOAL, "aggregate_version": 2, "occurred_at_utc": NOW, "correlation_id": str(uuid.uuid4()),
        "causation_id": str(uuid.uuid4()), "actor_type": "system", "actor_id": "goal-workflow",
        "payload": {"goal_id": GOAL, "from_status": source, "to_status": target, "reason_code": REASON[event_type]},
        **over,
    }


def _valid(model: type, body: object) -> bool:
    try:
        model.model_validate(body)
    except ValidationError:
        return False
    return True


def test_ct201_the_two_s03_events_have_exactly_six_transitions() -> None:
    """CT-201 (design §5, D-56, D-57, D-65): over all status pairs, and each one is in the transition table."""
    allowed = {
        (kind, a, b) for kind in REASON for a in STATUSES for b in STATUSES
        if _valid(rc.EventEnvelopeV1, _event(kind, a, b))
    }
    assert allowed == {
        ("goal.planning_started", "accepted", "planning"),
        ("goal.failed", "accepted", "failed"), ("goal.failed", "planning", "failed"), ("goal.failed", "paused", "failed"),
        ("goal.failed", "running", "failed"), ("goal.failed", "blocked", "failed"),  # D-65
    }
    assert all(rc.can_transition(a, b) for _, a, b in allowed)


@pytest.mark.parametrize("kind", list(REASON))
def test_ct202_a_system_event_names_the_system_and_its_cause(kind: str) -> None:
    """CT-202 (design §4.4, S03-SEC-20): its actor is the goal workflow, never a person, an agent or another part of
    the system, and the event it was based on is recorded."""
    source, target = ("accepted", "planning" if kind == "goal.planning_started" else "failed")
    assert _valid(rc.EventEnvelopeV1, _event(kind, source, target))
    for over in ({"actor_type": "human"}, {"actor_type": "agent"}, {"causation_id": None}, {"aggregate_version": 1},
                 {"actor_id": "goal-monitor"}, {"actor_id": "Goal-Workflow"}, {"actor_id": "synthetic-principal-1"}):
        assert not _valid(rc.EventEnvelopeV1, _event(kind, source, target, **over)), over


PEOPLE = {
    "goal.created": {"goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0"},
    "goal.paused": {"from_status": "accepted", "to_status": "paused", "reason_code": "operator_request"},
    "goal.resumed": {"from_status": "paused", "to_status": "accepted", "reason_code": "operator_request"},
    "goal.cancelled": {"from_status": "accepted", "to_status": "cancelled", "reason_code": "operator_request"},
}


@pytest.mark.parametrize("kind", list(PEOPLE))
def test_ct207_the_system_never_creates_pauses_resumes_or_cancels(kind: str) -> None:
    """CT-207 (OD-5): the system is the actor of its own events only. Not even as ``goal-workflow``."""
    body = {**_event("goal.failed", "accepted", "failed"), "event_type": kind,
            "payload": {"goal_id": GOAL, **PEOPLE[kind]}, "aggregate_version": 1 if kind == "goal.created" else 2,
            "actor_id": "synthetic-principal-1"}
    assert _valid(rc.EventEnvelopeV1, {**body, "actor_type": "human"})
    for actor in ("synthetic-principal-1", rc.GOAL_WORKFLOW_ACTOR_ID):
        assert not _valid(rc.EventEnvelopeV1, {**body, "actor_type": "system", "actor_id": actor})


def test_ct208_every_event_type_is_a_persons_or_the_systems() -> None:
    """CT-208: a new event type must be added to one of the two lists above, so its actor is decided."""
    assert set(PEOPLE).isdisjoint(rc.SYSTEM_EVENT_TYPES) and set(PEOPLE) | rc.SYSTEM_EVENT_TYPES == set(rc.EVENT_PAYLOADS)


def test_ct203_d55_changes_exactly_one_transition() -> None:
    """CT-203 (D-55, D-28): only paused -> accepted is new, and only for a goal that was paused in accepted."""
    into_accepted = {a for a in STATUSES if rc.can_transition(a, "accepted")}
    assert into_accepted == {"paused"}
    answers = {}
    for stored in (None, "nonsense", *STATUSES):
        d = rc.decide_goal_command(
            "resume", expected_row_version=2, status="paused", row_version=2, interrupted_status=stored,
            status_entered_at=NOW, db_now=NOW)
        answers[stored] = d.to_status or d.refusal_reason
    assert {k: v for k, v in answers.items() if v != "invalid_previous_state"} == {
        "accepted": "accepted", "planning": "planning", "running": "running",
        "awaiting_approval": "interrupted_status_not_resumable", "blocked": "interrupted_status_not_resumable"}
    # The status is not a field of the request, so a request cannot choose it.
    body = {"command": "resume", "expected_row_version": 2, "reason_code": "operator_request"}
    assert _valid(rc.GoalCommandV1, body)
    for name in ("status", "to_status", "interrupted_status"):
        assert not _valid(rc.GoalCommandV1, {**body, name: "planning"})


def test_ct204_paused_budget_does_not_get_the_new_exit() -> None:
    """CT-204 (S01-ratified §8.5): D-55 is about ``paused`` only."""
    assert not rc.can_transition("paused_budget", "accepted")
    with pytest.raises(ValueError):
        rc.resume_target("accepted")


def test_ct205_workflow_id_has_one_spelling() -> None:
    """CT-205 (design §2.1): built and parsed by one function each, and they agree."""
    for _ in range(50):
        tenant, goal = uuid.uuid4(), uuid.uuid4()
        text = rc.goal_workflow_id(tenant, goal)
        assert text == f"goal/{tenant}/{goal}"
        assert rc.parse_goal_workflow_id(text) == rc.GoalRef(tenant_id=tenant, goal_id=goal)
        for bad in (text.upper(), text + "\n", text + "/x", text.replace("-", ""), text[5:]):
            with pytest.raises(rc.InvalidGoalWorkflowIdError):
                rc.parse_goal_workflow_id(bad)


def test_ct206_consumers() -> None:
    """CT-206 (SR-121): the S02 consumer is retired and kept, and it is not the live one."""
    assert (rc.WORKFLOW_STARTER_CONSUMER, rc.RETIRED_CONSUMERS) == ("workflow_starter", ("delivery_probe",))
    assert rc.DELIVERY_PROBE_CONSUMER == "delivery_probe"
