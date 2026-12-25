"""Audit record and event page (0.4.0).

NEG numbers are those of docs/architecture/S02_COMMAND_CONTRACT.md §10.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from revenueos_contracts import (
    AUDIT_RECORD_MAX_BYTES,
    EVENT_PAGE_DATA,
    EVENT_PAYLOADS,
    GOAL_EVENTS_ROUTE,
    REFUSAL_CHECK_STEPS,
    REFUSAL_ERROR_CODES,
    ActorRole,
    AuditRecordV1,
    CommandReasonCode,
    CommandRefusalReason,
    ErrorCode,
    EventEnvelopeV1,
    GoalCommand,
    GoalEventItemV1,
    GoalEventPageV1,
    GoalEventsQuery,
    GoalStatus,
    InvalidEventCursorError,
    build_goal_event_page,
    canonical_json,
    decode_event_cursor,
    encode_event_cursor,
    error_code_for_validation,
    parse_goal_events_query,
    project_goal_event,
    safe_validation_details,
)

from .conftest import EXAMPLES_DIR

GOAL = UUID("3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01")
OTHER = UUID("3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a99")


def example(name: str) -> dict[str, Any]:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


APPLIED, REFUSED = example("audit_record.applied.json"), example("audit_record.refused.json")
FIELDS = {
    "record_version", "audit_id", "tenant_id", "occurred_at_utc", "request_id", "correlation_id", "actor_type",
    "actor_id", "actor_roles", "action", "command", "goal_id", "expected_row_version", "reason_code", "outcome",
    "refusal_reason", "error_code", "from_status", "to_status", "row_version", "event_id", "alert",
}

# ---- audit record --------------------------------------------------------------------------


def test_audit_fields_are_exactly_the_design_list() -> None:
    assert set(AuditRecordV1.model_fields) == FIELDS
    assert set(REFUSED) == FIELDS
    for body in (APPLIED, REFUSED):
        assert AuditRecordV1.model_validate(body).model_dump(mode="json") == body


def refusal(reason: CommandRefusalReason, **over: Any) -> dict[str, Any]:
    """A legal record for ``reason``: what is known at its step and nothing more."""
    step = REFUSAL_CHECK_STEPS[reason]
    late = step in {"resource", "row_version", "transition"}
    read = step in {"row_version", "transition"}
    no_command = step in {"tenant_status_and_capability", "rate_and_spend", "parse_canonical"}
    return {
        **REFUSED, "actor_roles": ["business_owner"], "refusal_reason": reason.value,
        "error_code": REFUSAL_ERROR_CODES[reason].value, "command": None if no_command else "resume",
        "expected_row_version": 4 if late else None, "reason_code": "operator_request" if late else None,
        "from_status": "paused" if read else None, "row_version": 4 if read else None,
        "alert": "invalid_previous_state" if reason == "invalid_previous_state" else None, **over,
    }


@pytest.mark.parametrize("reason", list(CommandRefusalReason))
def test_every_refusal_reason_has_a_legal_record_and_one_code(reason: CommandRefusalReason) -> None:
    AuditRecordV1.model_validate(refusal(reason))
    for code in ErrorCode:
        if code is not REFUSAL_ERROR_CODES[reason]:
            with pytest.raises(ValidationError):
                AuditRecordV1.model_validate(refusal(reason, error_code=code.value))


R = CommandRefusalReason


@pytest.mark.parametrize("body", [
    {**APPLIED, "event_id": None},
    {**APPLIED, "outcome": "no_change"},
    {**APPLIED, "row_version": 1},
    {**APPLIED, "row_version": 3},
    {**APPLIED, "to_status": "completed"},
    {**APPLIED, "to_status": None},
    {**APPLIED, "goal_id": None},
    {**APPLIED, "refusal_reason": "goal_closed", "error_code": "invalid_transition"},
    {**APPLIED, "reason_code": "review_completed"},  # not for pause
    {**APPLIED, "actor_type": "system"},
    {**APPLIED, "actor_type": "agent"},
    {**APPLIED, "actor_roles": ["agent", "business_owner"]},  # D-47
    {**APPLIED, "actor_roles": ["agent"]},
    {**APPLIED, "actor_roles": ["superadmin"]},
    {**APPLIED, "actor_roles": ["security_compliance", "business_owner"]},
    {**APPLIED, "actor_roles": ["business_owner", "business_owner"]},
    {**APPLIED, "action": "goal.create"},
    {**APPLIED, "record_version": 2},
    {**APPLIED, "idempotency_key": "k-12345678"},
    {**APPLIED, "occurred_at_utc": "2026-12-25T15:30:00+05:30"},
    {**REFUSED, "refusal_reason": None, "error_code": None},
    {**REFUSED, "event_id": APPLIED["event_id"]},
    {**REFUSED, "to_status": "running"},
    {**REFUSED, "command": "pause"},  # step 6a refuses only resume
    {**REFUSED, "from_status": "paused", "row_version": 2},  # the goal was not read
    refusal(R.VALIDATION_FAILED, expected_row_version=4, reason_code="operator_request"),
    refusal(R.BODY_INVALID, command="resume"),
    refusal(R.VERSION_CONFLICT, from_status=None),
    refusal(R.GOAL_NOT_FOUND, alert="invalid_previous_state"),  # the goal was not read (SR-91)
    refusal(R.CAPABILITY_MISSING, alert="invalid_previous_state"),
    refusal(R.GOAL_CLOSED, row_version=5),
    refusal(R.GOAL_NOT_FOUND, goal_id=None),
    refusal(R.INVALID_PREVIOUS_STATE, alert=None),
    refusal(R.IDEMPOTENCY_KEY_CONFLICT, expected_row_version=4),
    # SR-92: request fields without the goal or the command, for both reasons found twice.
    *(
        refusal(reason, **{"command": "resume", "expected_row_version": 4, "reason_code": "operator_request",
                           missing: None})
        for reason in (R.TENANT_NOT_ACTIVE, R.IDEMPOTENCY_KEY_CONFLICT)
        for missing in ("goal_id", "command")
    ),
], ids=lambda b: "-".join(str(b[k]) for k in ("outcome", "refusal_reason")))
def test_inconsistent_audit_records_are_refused(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AuditRecordV1.model_validate(body)


@pytest.mark.parametrize("body", [
    {**APPLIED, "outcome": "no_change", "from_status": "paused", "expected_row_version": 2, "event_id": None},
    {**APPLIED, "command": "cancel", "reason_code": "operator_request", "from_status": "paused",
     "to_status": "cancelled", "alert": "invalid_previous_state"},  # allowed cancel, with alert
    refusal(R.AGENT_NOT_PERMITTED, actor_type="agent", actor_roles=["agent"]),
    refusal(R.CAPABILITY_MISSING, actor_roles=[]),  # only unknown role names in the token
    refusal(R.VALIDATION_FAILED, goal_id=None, command=None),
    refusal(R.VERSION_CONFLICT, row_version=5, alert="invalid_previous_state"),  # SR-91
    refusal(R.IDEMPOTENCY_KEY_CONFLICT, goal_id=None),  # found at step 7: the path id was not a UUID
    # Found by a race inside the transaction, after validation passed.
    refusal(R.IDEMPOTENCY_KEY_CONFLICT, expected_row_version=4, reason_code="operator_request"),
    refusal(R.TENANT_NOT_ACTIVE, command="resume", expected_row_version=4, reason_code="operator_request"),
])
def test_other_legal_audit_records(body: dict[str, Any]) -> None:
    assert AuditRecordV1.model_validate(body).model_dump(mode="json") == body


def test_neg58_audit_record_size_is_bounded_whatever_was_sent() -> None:
    def longest(values: Any) -> str:
        return max((v.value for v in values), key=len)

    # Longer than any legal record: every field at its longest value at once.
    big = {
        **REFUSED, "request_id": "r" * 128, "actor_id": "a" * 128, "actor_roles": sorted(ActorRole),
        "expected_row_version": 2**31 - 1, "row_version": 2**31 - 1, "event_id": str(GOAL),
        "command": longest(GoalCommand), "reason_code": longest(CommandReasonCode), "outcome": "no_change",
        "refusal_reason": longest(CommandRefusalReason), "error_code": longest(ErrorCode),
        "from_status": longest(GoalStatus), "to_status": longest(GoalStatus), "alert": "invalid_previous_state",
        "occurred_at_utc": "2026-12-25T10:05:00.123456Z",
    }
    assert set(big) == FIELDS
    assert len(canonical_json(big).encode()) <= AUDIT_RECORD_MAX_BYTES
    for name in ("request_id", "actor_id"):
        with pytest.raises(ValidationError):
            AuditRecordV1.model_validate({**REFUSED, name: "x" * 129})


# ---- cursor (NEG-44 to NEG-46, NEG-54) -----------------------------------------------------


@pytest.mark.parametrize("position", [0, 1, 2, 9, 10, 999, 2**31 - 1])
def test_cursor_roundtrip(position: int) -> None:
    cursor = encode_event_cursor(GOAL, position)
    assert len(cursor) <= 128 and decode_event_cursor(cursor, goal_id=GOAL) == position


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


GOOD = encode_event_cursor(GOAL, 2)
BAD_CURSORS = {
    "empty": "", "too long": "A" * 129, "padding": GOOD + "=", "random": "not-a-cursor",
    "newline": GOOD + "\n", "space": " " + GOOD, "one character": "A", "number": 5, "none": None,
    "other alphabet": GOOD.replace("J", "+", 1),
    "upper-case goal": _b64(f'{{"g":"{str(GOAL).upper()}","p":2,"v":1}}'),
    "whitespace": _b64(f'{{"g": "{GOAL}","p":2,"v":1}}'),
    "member order": _b64(f'{{"p":2,"g":"{GOAL}","v":1}}'),
    "unknown version": _b64(f'{{"g":"{GOAL}","p":2,"v":2}}'),
    "no version": _b64(f'{{"g":"{GOAL}","p":2}}'),
    "extra member": _b64(f'{{"g":"{GOAL}","p":2,"t":1,"v":1}}'),
    "negative": _b64(f'{{"g":"{GOAL}","p":-1,"v":1}}'),
    "too large": _b64(f'{{"g":"{GOAL}","p":2147483648,"v":1}}'),
    "bool": _b64(f'{{"g":"{GOAL}","p":true,"v":1}}'),
    "text position": _b64(f'{{"g":"{GOAL}","p":"2","v":1}}'),
    "not an object": _b64("[1]"), "not a goal": _b64('{"g":"x","p":2,"v":1}'),
    "other goal": encode_event_cursor(OTHER, 2),
}


@pytest.mark.parametrize("name", list(BAD_CURSORS))
def test_neg44_neg45_every_bad_cursor_gives_the_same_error(name: str) -> None:
    with pytest.raises(InvalidEventCursorError) as exc:
        decode_event_cursor(BAD_CURSORS[name], goal_id=GOAL)
    assert exc.value.args == InvalidEventCursorError().args


def test_neg44_no_changed_character_gives_the_same_position() -> None:
    """One spelling for each position: a changed character is refused or is another position."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    for i, old in enumerate(GOOD):
        for new in alphabet.replace(old, ""):
            changed = GOOD[:i] + new + GOOD[i + 1:]
            try:
                position = decode_event_cursor(changed, goal_id=GOAL)
            except InvalidEventCursorError:
                continue
            assert position != 2 and encode_event_cursor(GOAL, position) == changed


def test_neg46_forged_position_is_left_to_the_caller() -> None:
    # The contract cannot know the goal's last event; the API refuses it after the 404 check.
    assert decode_event_cursor(encode_event_cursor(GOAL, 999), goal_id=GOAL) == 999


def test_neg54_cursor_holds_only_version_goal_and_position() -> None:
    def content(goal: UUID) -> dict[str, Any]:
        cursor = encode_event_cursor(goal, 7)
        return json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))

    assert content(GOAL) == {"g": str(GOAL), "p": 7, "v": 1}
    assert content(OTHER) == {**content(GOAL), "g": str(OTHER)}


@pytest.mark.parametrize("position", [-1, 2**31, True, 1.0, "1"])
def test_cursor_position_must_be_in_range(position: Any) -> None:
    with pytest.raises(ValueError):
        encode_event_cursor(GOAL, position)


# ---- query string (NEG-43, NEG-44) ----------------------------------------------------------


def test_query_defaults_and_valid_values() -> None:
    assert parse_goal_events_query([], goal_id=GOAL) == GoalEventsQuery(limit=50, after=0)
    for limit in (1, 9, 10, 99, 100):
        assert parse_goal_events_query([("limit", str(limit))], goal_id=GOAL).limit == limit
    assert parse_goal_events_query([("cursor", GOOD), ("limit", "2")], goal_id=GOAL) == GoalEventsQuery(2, 2)


def query_errors(pairs: list[tuple[str, str]], goal_id: UUID | None = GOAL) -> list[dict[str, Any]]:
    with pytest.raises(ValidationError) as exc:
        parse_goal_events_query(pairs, goal_id=goal_id)
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED
    return safe_validation_details(exc.value, location="query")


@pytest.mark.parametrize("pairs", [
    *([("limit", v)] for v in ("0", "101", "-1", "+5", "05", "1.0", "", " 5", "5 ", "1e1", "\u0665", "1000")),
    [("limit", "5"), ("limit", "5")],
])
def test_neg43_bad_limit(pairs: list[tuple[str, str]]) -> None:
    assert [d["loc"] for d in query_errors(pairs)] == [["query", "limit"]]


def test_neg43_unknown_parameter_name_is_not_repeated() -> None:
    for name in ("foo", "status", "tenant_id"):
        assert [d["loc"] for d in query_errors([(name, "1")])] == [["query", "*"]]


def test_neg44_cursor_error_is_one_body_and_never_repeats_the_value() -> None:
    expected = safe_validation_details(InvalidEventCursorError())
    assert [d["loc"] for d in expected] == [["query", "cursor"]]
    assert error_code_for_validation(InvalidEventCursorError()) is ErrorCode.VALIDATION_FAILED
    for value in BAD_CURSORS.values():
        if isinstance(value, str):
            details = query_errors([("cursor", value)])
            assert details == expected
            assert len(value) < 3 or value not in json.dumps(details)
    assert [d["loc"] for d in query_errors([("cursor", GOOD), ("cursor", GOOD)])] == [["query", "cursor"]]


def test_all_query_errors_are_listed_and_a_bad_path_id_does_not_hide_them() -> None:
    pairs = [("limit", "0"), ("cursor", "x"), ("foo", "1")]
    for goal_id in (GOAL, None):
        assert {tuple(d["loc"]) for d in query_errors(pairs, goal_id)} == {
            ("query", "limit"), ("query", "cursor"), ("query", "*")}


# ---- page (E9, NEG-50) -------------------------------------------------------------------------


def envelopes() -> list[EventEnvelopeV1]:
    return [EventEnvelopeV1.model_validate(example(f"event.goal_{n}.json")) for n in ("created", "paused", "cancelled")]


def test_every_event_type_has_a_projection() -> None:
    assert set(EVENT_PAGE_DATA) == set(EVENT_PAYLOADS)
    assert GOAL_EVENTS_ROUTE == "/v1/goals/{goal_id}/events"
    shown = {t: set(m.model_fields) for t, m in EVENT_PAGE_DATA.items()}
    change = {"from_status", "to_status", "reason_code"}
    assert shown == {"goal.created": {"status"}, "goal.paused": change, "goal.resumed": change, "goal.cancelled": change}


def test_page_example_and_next_cursor() -> None:
    body = example("goal_event_page.json")
    page = GoalEventPageV1.model_validate(body)
    assert page.model_dump(mode="json") == body
    assert decode_event_cursor(page.next_cursor, goal_id=GOAL) == 2


def test_neg50_page_items_hold_no_internal_identifier() -> None:
    page = build_goal_event_page(GOAL, envelopes(), after=0, has_more=False)
    text = page.model_dump_json()
    for envelope in envelopes():
        for value in (envelope.tenant_id, envelope.actor_id, envelope.correlation_id, envelope.trace_id):
            assert str(value) not in text
    assert set(GoalEventItemV1.model_fields) == {
        "event_id", "event_type", "event_version", "aggregate_version", "occurred_at_utc", "actor_type", "data"}


def test_neg48_empty_page_keeps_the_position() -> None:
    page = build_goal_event_page(GOAL, [], after=3, has_more=False)
    assert page.events == () and decode_event_cursor(page.next_cursor, goal_id=GOAL) == 3


def test_page_builder_refuses_a_wrong_read() -> None:
    created, paused, cancelled = envelopes()
    for goal, events, after, more in (
        (OTHER, [created], 0, False),  # another goal's events
        (GOAL, [created], 1, False),  # not after the position
        (GOAL, [cancelled, paused], 0, False),  # wrong order
        (GOAL, [paused, paused], 0, False),
        (GOAL, [], 0, True),
    ):
        with pytest.raises(ValueError):
            build_goal_event_page(goal, events, after=after, has_more=more)


def test_page_holds_at_most_100_events() -> None:
    item = project_goal_event(envelopes()[1]).model_dump()
    items = [{**item, "aggregate_version": n} for n in range(1, 102)]
    body = {"goal_id": GOAL, "next_cursor": GOOD, "has_more": True}
    GoalEventPageV1.model_validate({**body, "events": items[:100]})
    with pytest.raises(ValidationError):
        GoalEventPageV1.model_validate({**body, "events": items})


def test_item_data_must_fit_the_event_type() -> None:
    item = project_goal_event(envelopes()[0]).model_dump(mode="json")
    assert item["data"] == {"status": "accepted"}
    for change in ({"event_type": "goal.paused"}, {"event_type": "goal.archived"}, {"tenant_id": str(GOAL)},
                   {"data": {"status": "accepted", "goal_type": "research_accounts"}}):
        with pytest.raises(ValidationError):
            GoalEventItemV1.model_validate({**item, **change})


def test_database_datetime_is_accepted_by_the_envelope_and_the_page() -> None:
    row = {**example("event.goal_paused.json"), "occurred_at_utc": datetime(2026, 12, 25, 10, tzinfo=UTC)}
    item = project_goal_event(EventEnvelopeV1.model_validate(row))
    assert item.model_dump(mode="json")["occurred_at_utc"] == "2026-12-25T10:00:00Z"
