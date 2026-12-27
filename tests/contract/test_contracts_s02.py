"""CT-101..CT-108: contract tests for ``revenueos_contracts`` 0.4.0 (goal commands);
CT-101 and CT-107 changed for 0.5.0 (S03-ratified D-55), CT-101 (version) for 0.6.0.

Written with the package (ticket S02-T1) against docs/architecture/S02_COMMAND_CONTRACT.md and
docs/architecture/S02_DB_RELAY_DESIGN.md §1.2. They use only the package root, like CT-001..CT-038.
They are not the security tests: QA writes those from docs/security/S02_SECURITY_TEST_LIST.md (D-07).
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from revenueos_testlib import valid_goal_body

if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
    import revenueos_contracts as rc  # hard failure in gate mode
else:
    rc = pytest.importorskip(
        "revenueos_contracts", reason="S02 implementation not available: revenueos_contracts not installed"
    )

from pydantic import ValidationError  # noqa: E402  (pydantic comes with the contracts package)

pytestmark = [pytest.mark.contract]

GOAL = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"
TENANT = "0b6f5d3c-1111-4aaa-9bbb-000000000001"
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
E1 = {"command": "pause", "expected_row_version": 1, "reason_code": "operator_request"}
ROUTE = "/v1/goals/{goal_id}/commands"
STATUSES = [s.value for s in rc.GoalStatus]
COMMANDS = ["pause", "resume", "cancel"]


def test_ct101_version_and_surface() -> None:
    """CT-101: the package says its version and exports the S02 names from its root."""
    assert rc.__version__ == rc.CONTRACTS_VERSION == "0.6.0"
    for name in (
        "GoalCommandV1", "GoalCommandResultV1", "decide_goal_command", "COMMAND_CHECK_ORDER", "AuditRecordV1",
        "parse_event_for_consumer", "GoalEventPageV1", "encode_event_cursor", "decode_event_cursor",
        "OUTBOX_RELAY_COLUMNS", "OUTBOX_RELAY_READ_COLUMNS", "DOMAIN_EVENTS_COLUMNS", "AUDIT_LOG_COLUMN_MAP",
    ):
        assert name in rc.__all__ and hasattr(rc, name), name


def test_ct102_fingerprint_vectors() -> None:
    """CT-102 (D-44, SR-72): the goal is part of a command's fingerprint, and forgetting it fails."""
    vectors = {
        GOAL: "e28fe21632aff3778436321e27308335c01af1db998ee2a5ece6b452d0d93527",
        GOAL[:-2] + "99": "60529740d89dd793073c27623ccea6d209a713d9e0cbf4475f46acd0973d3372",
    }
    for goal, digest in vectors.items():
        assert rc.request_fingerprint("POST", ROUTE, E1, {"goal_id": goal}) == digest
        assert rc.request_fingerprint("POST", ROUTE, E1, {"goal_id": goal.upper()}) == digest
    for path in (None, {}, {"goal": GOAL}, {"goal_id": GOAL, "x": GOAL}, {"goal_id": "not-a-uuid"}):
        with pytest.raises(ValueError):
            rc.request_fingerprint("POST", ROUTE, E1, path)


def test_ct103_stored_s01_fingerprints_do_not_change() -> None:
    """CT-103: without path parameters the hashed object is the S01 object, member for member."""
    body = valid_goal_body("contract")
    material = {"body_hash": rc.canonical_request_hash(body), "method": "POST", "route": "/v1/goals"}
    assert rc.request_fingerprint("POST", "/v1/goals", body) == rc.canonical_request_hash(material)


def test_ct104_command_order_is_derived_from_the_ratified_order() -> None:
    """CT-104 (M2, S02-SEC-40 contract part): the ten ratified steps in their order, four inserted."""
    inserted = {"command_authorization": "parse_canonical", "resource": "validation",
                "row_version": "resource", "transition": "row_version"}
    steps = [c.step for c in rc.COMMAND_CHECK_ORDER]
    assert [s for s in steps if s not in inserted] == [c.step for c in rc.ERROR_CHECK_ORDER]
    for step, before in inserted.items():
        assert steps[steps.index(step) - 1] == before
    assert steps.index("command_authorization") < steps.index("idempotency")


def _decide(command: str, status: str, version_offset: int, stored: str | None, days: int):
    return rc.decide_goal_command(
        command, expected_row_version=4 + version_offset, status=status, row_version=4,
        interrupted_status=stored, status_entered_at=NOW - timedelta(days=days), db_now=NOW,
    )


@pytest.mark.parametrize("status", STATUSES)
@pytest.mark.parametrize("command", COMMANDS)
def test_ct105_every_decision_fits_the_audit_record_the_event_and_the_answer(command: str, status: str) -> None:
    """CT-105: for every state, stored status, age and version, exactly one legal set of records."""
    for stored in (None, "nonsense", *STATUSES):
        for days in (1, 8):
            for offset in (-1, 0, 1):
                d = _decide(command, status, offset, stored, days)
                applied, refused = d.outcome == "applied", d.outcome == "refused"
                event_id = str(uuid.uuid4()) if applied else None
                rc.AuditRecordV1.model_validate({
                    "audit_id": str(uuid.uuid4()), "tenant_id": TENANT, "occurred_at_utc": NOW,
                    "request_id": "req-synthetic-1", "correlation_id": str(uuid.uuid4()), "actor_type": "human",
                    "actor_id": "synthetic-principal-0001", "actor_roles": ["business_owner"],
                    "command": command, "goal_id": GOAL, "expected_row_version": 4 + offset,
                    "reason_code": "operator_request", "outcome": d.outcome, "refusal_reason": d.refusal_reason,
                    "error_code": d.error_code, "from_status": d.from_status, "to_status": d.to_status,
                    "row_version": d.row_version, "event_id": event_id, "alert": d.alert,
                })
                if refused:
                    assert rc.http_status_for(d.error_code) == 409
                    assert (d.error_code == "version_conflict") is (offset != 0)
                    continue
                assert offset == 0, "a stale version is never accepted"
                rc.GoalCommandResultV1.model_validate({
                    "goal_id": GOAL, "command": command, "status": d.to_status, "row_version": d.row_version,
                    "event_id": event_id})
                assert (d.event_type is not None) is applied
                if applied:
                    rc.EventEnvelopeV1.model_validate({
                        "event_id": event_id, "event_type": d.event_type, "tenant_id": TENANT,
                        "aggregate_type": "goal", "aggregate_id": GOAL, "aggregate_version": d.row_version,
                        "occurred_at_utc": NOW, "correlation_id": str(uuid.uuid4()), "actor_type": "human",
                        "actor_id": "synthetic-principal-0001",
                        "payload": {"goal_id": GOAL, "from_status": d.from_status, "to_status": d.to_status,
                                    "reason_code": "operator_request"}})


def test_ct106_no_open_goal_is_ever_stuck() -> None:
    """CT-106: cancel is applied from every open status, whatever is stored and however old it is."""
    for status in set(STATUSES) - {"completed", "failed", "cancelled"}:
        for stored in (None, "nonsense", *STATUSES):
            for days in (0, 1, 7, 400):
                assert _decide("cancel", status, 0, stored, days).to_status == "cancelled"


def test_ct107_no_resume_ever_reaches_a_state_that_needs_approval_or_ends_the_goal() -> None:
    """CT-107 (D-28, D-55): over all inputs, a resume is applied only from paused, to accepted, planning or running."""
    seen = {
        (status, d.to_status.value)
        for status in STATUSES for stored in (None, "nonsense", *STATUSES) for days in (1, 8)
        if (d := _decide("resume", status, 0, stored, days)).outcome == "applied"
    }
    assert seen == {("paused", "accepted"), ("paused", "planning"), ("paused", "running")}


def test_ct108_consumer_tolerance_stops_at_the_payload() -> None:
    """CT-108 (D-29): an unknown payload field is dropped and counted; an unknown envelope field is refused."""
    event = {
        "event_id": str(uuid.uuid4()), "event_type": "goal.paused", "tenant_id": TENANT, "aggregate_type": "goal",
        "aggregate_id": GOAL, "aggregate_version": 2, "occurred_at_utc": "2026-12-25T10:00:00Z",
        "correlation_id": str(uuid.uuid4()), "actor_type": "human", "actor_id": "synthetic-principal-0001",
        "payload": {"goal_id": GOAL, "from_status": "accepted", "to_status": "paused",
                    "reason_code": "operator_request", "tenant_id": str(uuid.uuid4())},
    }
    counted: list[tuple[str, int]] = []
    got = rc.parse_event_for_consumer(event, on_dropped_fields=lambda kind, n: counted.append((kind, n)))
    assert "tenant_id" not in got.payload and str(got.tenant_id) == TENANT
    assert counted == [("goal.paused", 1)]
    with pytest.raises(ValidationError):
        rc.EventEnvelopeV1.model_validate(event)
    with pytest.raises(ValidationError):
        rc.parse_event_for_consumer({**event, "note": "x"}, on_dropped_fields=lambda kind, n: None)
