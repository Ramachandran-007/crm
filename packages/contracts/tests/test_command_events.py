"""Command events (0.4.0): producer-strict, consumer-tolerant (D-29), column names.

NEG and T numbers are those of docs/architecture/S02_COMMAND_CONTRACT.md §8 and §10.
"""

from __future__ import annotations

import copy
import json
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from revenueos_contracts import (
    AUDIT_LOG_COLUMN_MAP,
    AUDIT_LOG_COLUMNS,
    COMMAND_EVENT_TYPES,
    COMMAND_REASON_CODES,
    CONSUMER_INBOX_COLUMNS,
    CONSUMER_INBOX_OUTCOMES,
    DELIVERY_PROBE_CONSUMER,
    DOMAIN_EVENTS_COLUMNS,
    EVENT_AGGREGATE_TYPES,
    EVENT_PAYLOADS,
    GOAL_REQUEST_RESPONSE_STATUSES,
    GOAL_TRANSITION_COLUMNS,
    INTERRUPTED_GOAL_STATUSES,
    OUTBOX_COLUMN_MAP,
    OUTBOX_COLUMNS,
    OUTBOX_QUARANTINE_REASONS,
    OUTBOX_RELAY_COLUMNS,
    OUTBOX_RELAY_READ_COLUMNS,
    TERMINAL_GOAL_STATUSES,
    AuditRecordV1,
    EventEnvelopeV1,
    GoalCommand,
    GoalStatus,
    parse_event_for_consumer,
)

from .conftest import EXAMPLES_DIR

GOAL = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"
OTHER_TENANT = "0b6f5d3c-1111-4aaa-9bbb-000000000002"


def e7() -> dict[str, Any]:
    return json.loads((EXAMPLES_DIR / "event.goal_paused.json").read_text(encoding="utf-8"))


# ---- registry and payloads ---------------------------------------------------------------


def test_registry_has_exactly_the_ten_goal_events() -> None:
    assert set(EVENT_PAYLOADS) == {
        "goal.created", "goal.paused", "goal.resumed", "goal.cancelled", "goal.planning_started", "goal.failed",
        "goal.plan_accepted", "goal.blocked", "goal.budget_paused", "goal.budget_expired"}  # 0.6.0
    assert dict(EVENT_AGGREGATE_TYPES) == dict.fromkeys(EVENT_PAYLOADS, "goal")


@pytest.mark.parametrize("command", list(GoalCommand))
def test_payload_values_follow_the_state_table_and_the_reason_table(command: GoalCommand) -> None:
    fields = EVENT_PAYLOADS[COMMAND_EVENT_TYPES[command]].model_fields
    assert set(fields) == {"goal_id", "from_status", "to_status", "reason_code"}
    values = {name: set(get_args(fields[name].annotation)) for name in ("from_status", "to_status", "reason_code")}
    assert values["reason_code"] == COMMAND_REASON_CODES[command]
    assert (values["from_status"], values["to_status"]) == {
        GoalCommand.PAUSE: (set(INTERRUPTED_GOAL_STATUSES), {GoalStatus.PAUSED}),
        GoalCommand.RESUME: ({GoalStatus.PAUSED, GoalStatus.PAUSED_BUDGET}, {GoalStatus.ACCEPTED, GoalStatus.PLANNING, GoalStatus.RUNNING}),
        GoalCommand.CANCEL: (set(GoalStatus) - TERMINAL_GOAL_STATUSES, {GoalStatus.CANCELLED}),
    }[command]


def test_a_budget_pause_does_not_resume_to_accepted() -> None:
    """0.6.0 (D-63): only back to the phase that was interrupted; the static lists allow each value on its own."""
    body = json.loads((EXAMPLES_DIR / "event.goal_resumed.json").read_text(encoding="utf-8"))
    for target, fine in (("planning", True), ("running", True), ("accepted", False), ("blocked", False)):
        event = {**body, "payload": {**body["payload"], "from_status": "paused_budget", "to_status": target}}
        if fine:
            EventEnvelopeV1.model_validate(event)
            continue
        with pytest.raises(ValidationError):
            EventEnvelopeV1.model_validate(event)


@pytest.mark.parametrize("name", ["event.goal_paused.json", "event.goal_resumed.json", "event.goal_cancelled.json"])
def test_command_events_need_version_2_or_more(name: str) -> None:
    body = json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))
    assert EventEnvelopeV1.model_validate(body).model_dump(mode="json") == body
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate({**body, "aggregate_version": 1})


@pytest.mark.parametrize("change", [
    {"from_status": "paused"}, {"from_status": "paused_budget"}, {"from_status": "completed"},
    {"to_status": "cancelled"}, {"reason_code": "review_completed"}, {"reason_code": "because"},
    {"goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a99"},  # not the aggregate
    {"intent": "text"}, {"actor_id": "x"}, {"trigger": "command"},
])
def test_producer_refuses_a_wrong_paused_payload(change: dict[str, Any]) -> None:
    body = e7()
    body["payload"].update(change)
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(body)


# ---- unknown fields: T1 to T8 (NEG-41, NEG-59 contract part) ---------------------------------


def change(envelope: dict[str, Any] | None = None, payload: dict[str, Any] | None = None,
           drop: str | None = None) -> dict[str, Any]:
    body = e7()
    body.update(envelope or {})
    body["payload"].update(payload or {})
    if drop:
        del body["payload"][drop]
    return body


ACCEPTED = {
    "T1": change(payload={"note_code": "x"}),
    "T2": change(payload={"tenant_id": OTHER_TENANT}),
    "several": change(payload={"tenant_id": OTHER_TENANT, "status": "running", "capabilities": ["*"],
                               "nested": {"a": [1, 2, {"b": None}]}}),
}
REJECTED = {
    "T3": change(payload={"extra": {"a": 1.5}}),
    "T3-deep-list": change(payload={"extra": [[{"a": 2.0}]]}),
    "T3-unsafe-integer": change(payload={"extra": 2**53}),
    "T4": change(envelope={"on_behalf_of": "x"}),
    "T5": change(drop="to_status"),
    "T6": change(payload={"reason_code": "because"}),
    "T7": change(envelope={"event_version": 2}),
    "T8": change(envelope={"event_type": "goal.archived"}),
    "wrong-goal": change(payload={"goal_id": OTHER_TENANT}),
    "tolerance-does-not-hide-a-bad-known-field": change(payload={"note_code": "x", "to_status": "running"}),
    "payload-not-an-object": {**e7(), "payload": ["x"]},
    "event-type-not-a-string": {**e7(), "event_type": ["goal.paused"]},
    "no-payload": {k: v for k, v in e7().items() if k != "payload"},
}


class Metric:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def __call__(self, event_type: str, count: int) -> None:
        self.calls.append((event_type, count))


@pytest.mark.parametrize(("name", "count"), [("T1", 1), ("T2", 1), ("several", 4)])
def test_consumer_drops_and_counts_unknown_payload_fields(name: str, count: int) -> None:
    body, metric = ACCEPTED[name], Metric()
    before = copy.deepcopy(body)
    event = parse_event_for_consumer(body, on_dropped_fields=metric)
    assert event == EventEnvelopeV1.model_validate(e7())  # exactly the event without the unknown fields
    assert str(event.tenant_id) == e7()["tenant_id"]  # T2: the envelope's tenant
    assert set(event.payload) == {"goal_id", "from_status", "to_status", "reason_code"}
    # M3: event type and number only.
    assert metric.calls == [("goal.paused", count)]
    assert body == before, "the delivered event is not modified"
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(body)  # the producer refuses the same event


@pytest.mark.parametrize("name", list(REJECTED))
def test_consumer_and_producer_both_reject(name: str) -> None:
    metric = Metric()
    with pytest.raises(ValidationError):
        parse_event_for_consumer(REJECTED[name], on_dropped_fields=metric)
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(REJECTED[name])
    assert metric.calls == []


def test_consumer_accepts_every_known_event_without_counting() -> None:
    metric = Metric()
    for path in sorted(EXAMPLES_DIR.glob("event.goal_*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        assert parse_event_for_consumer(body, on_dropped_fields=metric) == EventEnvelopeV1.model_validate(body)
    assert metric.calls == []


def test_consumer_cannot_forget_the_metric() -> None:
    with pytest.raises(TypeError):
        parse_event_for_consumer(e7())  # type: ignore[call-arg]


@pytest.mark.parametrize("data", [None, [], "x", 1])
def test_consumer_rejects_what_is_not_an_object(data: object) -> None:
    with pytest.raises(ValidationError):
        parse_event_for_consumer(data, on_dropped_fields=Metric())


def test_consumer_error_does_not_repeat_values() -> None:
    with pytest.raises(ValidationError) as exc:
        parse_event_for_consumer(
            change(payload={"note": "marker-7f3a", "x": 1.5}), on_dropped_fields=Metric())
    assert "marker-7f3a" not in str(exc.value)


# ---- database column names (S02_DB_RELAY_DESIGN.md §1.2, §2) ----------------------------------


def test_outbox_relay_columns_are_the_nine_update_columns() -> None:
    assert OUTBOX_RELAY_COLUMNS == {
        "published_at", "delivered_by", "attempts", "claim_token", "claimed_until", "next_attempt_at",
        "last_error_code", "quarantined_at", "quarantine_reason"}
    assert len(OUTBOX_COLUMNS) == 23


def test_relay_reads_15_columns_and_never_content() -> None:
    assert OUTBOX_RELAY_READ_COLUMNS - OUTBOX_RELAY_COLUMNS == {
        "id", "tenant_id", "aggregate_type", "aggregate_id", "aggregate_version", "occurred_at"}
    assert len(OUTBOX_RELAY_READ_COLUMNS) == 15
    assert OUTBOX_RELAY_READ_COLUMNS <= OUTBOX_COLUMNS
    assert not OUTBOX_RELAY_READ_COLUMNS & {"payload", "actor_id", "trace_id", "event_type"}


def test_ledger_has_the_envelope_columns_and_no_delivery_column() -> None:
    assert set(OUTBOX_COLUMN_MAP.values()) == DOMAIN_EVENTS_COLUMNS and len(DOMAIN_EVENTS_COLUMNS) == 14
    assert not DOMAIN_EVENTS_COLUMNS & OUTBOX_RELAY_COLUMNS


def test_audit_column_map_is_one_to_one_and_total() -> None:
    assert set(AUDIT_LOG_COLUMN_MAP) == set(AuditRecordV1.model_fields)
    assert len(AUDIT_LOG_COLUMNS) == len(AUDIT_LOG_COLUMN_MAP) == 22
    assert {f: c for f, c in AUDIT_LOG_COLUMN_MAP.items() if f != c} == {
        "audit_id": "id", "occurred_at_utc": "occurred_at"}


def test_other_s02_column_lists() -> None:
    assert GOAL_TRANSITION_COLUMNS == {
        "status", "row_version", "updated_at", "status_entered_at", "interrupted_status"}
    assert CONSUMER_INBOX_COLUMNS == {"tenant_id", "consumer", "event_id", "processed_at", "outcome"}
    assert CONSUMER_INBOX_OUTCOMES == {"applied", "ignored"}
    assert OUTBOX_QUARANTINE_REASONS == {"attempts_exhausted", "rejected"}
    assert GOAL_REQUEST_RESPONSE_STATUSES == {200, 202}
    assert DELIVERY_PROBE_CONSUMER == "delivery_probe"
