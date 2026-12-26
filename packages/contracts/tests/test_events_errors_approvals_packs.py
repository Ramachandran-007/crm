from __future__ import annotations

import copy
import json
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from revenueos_contracts import (
    ALLOW_HEADER_ERROR_CODES,
    COMMAND_CHECK_ORDER,
    DEFAULT_MAX_BODY_BYTES,
    ERROR_CHECK_ORDER,
    HTTP_STATUS_BY_ERROR_CODE,
    OUTBOX_BLUEPRINT_DDL_COLUMNS,
    OUTBOX_COLUMN_MAP,
    OUTBOX_COLUMNS,
    OUTBOX_RELAY_COLUMNS,
    RETRY_AFTER_ERROR_CODES,
    ApprovalDecisionV1,
    ApprovalRequestV1,
    ApprovalScopeV1,
    ErrorCheck,
    ErrorCode,
    ErrorV1,
    EventEnvelopeV1,
    GoalCreatedPayloadV1,
    IndustryPackManifestV1,
    approval_scope_hash,
    envelope_row,
    http_status_for,
    requires_allow_header,
    requires_retry_after,
)

GOAL_ID = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"


def _event(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "event_id": "7a9e4b12-0c3d-4f5e-8b6a-2d1c0e9f8a02",
        "event_type": "goal.created",
        "event_version": 1,
        "tenant_id": "0b6f5d3c-1111-4aaa-9bbb-000000000001",
        "aggregate_type": "goal",
        "aggregate_id": GOAL_ID,
        "aggregate_version": 1,
        "occurred_at_utc": "2026-12-12T07:00:00Z",
        "correlation_id": "c0ffee00-0000-4000-8000-000000000003",
        "causation_id": None,
        "actor_type": "human",
        "actor_id": "synthetic-principal-0001",
        "trace_id": "synthetic-trace-0001",
        "payload": {
            "goal_id": GOAL_ID,
            "goal_type": "research_accounts",
            "industry_pack": "b2b_technology_services@0.1.0",
            "status": "accepted",
            "outbound_enabled": False,
        },
    }
    base.update(overrides)
    return base


# ---- events -----------------------------------------------------------------

BLUEPRINT_9_3_FIELDS = {
    "event_id", "event_type", "event_version", "tenant_id", "aggregate_id", "aggregate_version",
    "occurred_at_utc", "correlation_id", "causation_id", "actor_type", "actor_id", "trace_id",
    "payload",
}


def test_envelope_uses_blueprint_9_3_names() -> None:
    # D-02: every §9.3 name, plus aggregate_type (an outbox column in §9.2).
    assert set(EventEnvelopeV1.model_fields) == BLUEPRINT_9_3_FIELDS | {"aggregate_type"}
    for legacy in ("aggregate", "actor", "occurred_at", "schema_version"):
        assert legacy not in EventEnvelopeV1.model_fields


def test_goal_created_event_valid() -> None:
    env = EventEnvelopeV1.model_validate(_event())
    payload = env.typed_payload()
    assert isinstance(payload, GoalCreatedPayloadV1)
    assert str(payload.goal_id) == GOAL_ID
    assert env.model_dump(mode="json")["occurred_at_utc"] == "2026-12-12T07:00:00Z"


def test_event_defaults() -> None:
    body = _event()
    del body["event_version"], body["causation_id"], body["trace_id"]
    env = EventEnvelopeV1.model_validate(body)
    assert env.event_version == 1 and env.causation_id is None and env.trace_id is None


@pytest.mark.parametrize("required", ["event_id", "event_type", "tenant_id", "aggregate_type", "aggregate_id",
                                      "aggregate_version", "occurred_at_utc", "correlation_id",
                                      "actor_type", "actor_id", "payload"])
def test_event_required_fields(required: str) -> None:
    body = _event()
    del body[required]
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(body)


def test_event_json_roundtrip() -> None:
    env = EventEnvelopeV1.model_validate(_event())
    assert EventEnvelopeV1.model_validate_json(env.model_dump_json()) == env


@pytest.mark.parametrize(
    "overrides",
    [
        {"event_version": 2},
        {"event_version": True},
        {"event_type": "goal.deleted"},  # unregistered
        {"event_type": "Goal.Created"},
        {"tenant_id": "not-a-uuid"},
        {"occurred_at_utc": "2026-12-12T07:00:00"},  # naive
        {"occurred_at_utc": "2026-12-12T12:30:00+05:30"},  # not UTC
        {"occurred_at_utc": 1765522800},  # numeric epoch
        {"aggregate_type": "contact"},
        {"aggregate_id": str(uuid4())},  # payload.goal_id mismatch
        {"aggregate_version": 2},  # goal.created is always version 1
        {"aggregate_version": 0},
        {"aggregate_version": "1"},
        {"actor_type": "model"},
        {"actor_id": "alice@example.com extra"},
        {"trace_id": "has space"},
        {"causation_id": "7a9e4b12-0c3d-4f5e-8b6a-2d1c0e9f8a02"},  # == event_id
        {"unexpected": 1},
        {"schema_version": "revenueos.event.v1"},  # S00 field, removed by D-02
        {"aggregate": {"type": "goal", "id": GOAL_ID}},  # S00 nested shape
        {"occurred_at": "2026-12-12T07:00:00Z"},  # S00 name
    ],
)
def test_event_invalid(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(_event(**overrides))


@pytest.mark.parametrize(
    "payload_change",
    [
        {"outbound_enabled": True},
        {"status": "running"},
        {"intent": "free text must not be copied into events"},
        {"tenant_id": "0b6f5d3c-1111-4aaa-9bbb-000000000001"},
        {"email": "synthetic@example.invalid"},
    ],
)
def test_goal_created_payload_invalid(payload_change: dict[str, Any]) -> None:
    body = _event()
    body["payload"] = {**body["payload"], **payload_change}
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(body)


# ---- envelope <-> outbox_events column map (D-02) --------------------------------

def test_outbox_column_map_covers_every_envelope_field_one_to_one() -> None:
    fields = set(EventEnvelopeV1.model_fields)
    assert set(OUTBOX_COLUMN_MAP) == fields, "every envelope field needs exactly one column"
    columns = list(OUTBOX_COLUMN_MAP.values())
    assert len(columns) == len(set(columns)), "two envelope fields map to one column"
    assert not set(columns) & OUTBOX_RELAY_COLUMNS, "relay columns are not envelope fields"
    assert OUTBOX_COLUMNS == set(columns) | OUTBOX_RELAY_COLUMNS


def test_outbox_column_map_matches_blueprint_ddl_names() -> None:
    # Every blueprint §9.2 outbox column is kept with its blueprint name; the
    # only renames relative to the envelope are the PK and occurred_at.
    assert OUTBOX_BLUEPRINT_DDL_COLUMNS <= OUTBOX_COLUMNS
    renamed = {f: c for f, c in OUTBOX_COLUMN_MAP.items() if f != c}
    assert renamed == {"event_id": "id", "occurred_at_utc": "occurred_at"}
    added_by_s01 = {
        "aggregate_version", "correlation_id", "causation_id", "actor_type", "actor_id", "trace_id",
    }
    # 0.4.0: migration 0003 adds seven delivery columns (S02_DB_RELAY_DESIGN.md §2.2).
    added_by_s02 = {
        "delivered_by", "claim_token", "claimed_until", "next_attempt_at", "last_error_code",
        "quarantined_at", "quarantine_reason",
    }
    assert OUTBOX_COLUMNS - OUTBOX_BLUEPRINT_DDL_COLUMNS == added_by_s01 | added_by_s02
    assert added_by_s02 | {"published_at", "attempts"} == OUTBOX_RELAY_COLUMNS


def test_outbox_row_roundtrip_through_column_map() -> None:
    env = EventEnvelopeV1.model_validate(_event())
    row = {OUTBOX_COLUMN_MAP[f]: v for f, v in env.model_dump(mode="json").items()}
    assert row["payload"] == _event()["payload"]  # inner payload only, not the envelope
    back = {f: row[c] for f, c in OUTBOX_COLUMN_MAP.items()}
    assert EventEnvelopeV1.model_validate(back) == env


def test_envelope_row_has_every_column_and_database_values() -> None:
    env = EventEnvelopeV1.model_validate(_event())
    row = envelope_row(env)
    assert list(row) == list(OUTBOX_COLUMN_MAP.values())
    assert type(row["actor_type"]) is str and row["actor_type"] == "human"
    assert row["id"] == env.event_id and row["occurred_at"] == env.occurred_at_utc and row["causation_id"] is None
    assert json.loads(row["payload"]) == _event()["payload"] and " " not in row["payload"]


def test_outbox_map_is_immutable() -> None:
    with pytest.raises(TypeError):
        OUTBOX_COLUMN_MAP["event_id"] = "event_id"  # type: ignore[index]


# ---- errors -----------------------------------------------------------------

D03 = {
    "unauthenticated": 401,
    "forbidden": 403,
    "not_found": 404,
    "idempotency_key_conflict": 409,
    "payload_too_large": 413,
    "unsupported_media_type": 415,
    "validation_failed": 422,
    "unsupported_goal_type": 422,
    "rate_limited": 429,
    "internal_error": 500,
    "dependency_unavailable": 503,
}
# Contract 0.3.0: D-03 set + Q-70 (Q-8) ``spend_cap_reached`` (429, Retry-After).
# Contract 0.3.1: + Q-66 (ADR-Q7) ``method_not_allowed`` (405, Allow).
S01_CODES = {**D03, "spend_cap_reached": 429, "method_not_allowed": 405}
# Contract 0.4.0: + D-34 ``version_conflict`` and ``invalid_transition`` (409).
CODES = {**S01_CODES, "version_conflict": 409, "invalid_transition": 409}
RETRY_AFTER = {"rate_limited", "spend_cap_reached", "dependency_unavailable"}


def test_error_codes_exact_d03_set_plus_q8_and_adr_q7() -> None:
    assert {c.value for c in ErrorCode} == set(CODES)
    assert len(S01_CODES) == 13
    assert len(ErrorCode) == 15
    assert set(D03) < set(S01_CODES) < {c.value for c in ErrorCode}  # nothing from S01 dropped
    assert "idempotency_conflict" not in {c.value for c in ErrorCode}  # renamed (D-01/D-03)


@pytest.mark.parametrize(("code", "status"), sorted(CODES.items()))
def test_error_http_mapping(code: str, status: int) -> None:
    assert http_status_for(code) == status
    assert HTTP_STATUS_BY_ERROR_CODE[ErrorCode(code)] == status


def test_error_mapping_is_total_and_immutable() -> None:
    assert set(HTTP_STATUS_BY_ERROR_CODE) == set(ErrorCode)
    with pytest.raises(TypeError):
        HTTP_STATUS_BY_ERROR_CODE[ErrorCode.NOT_FOUND] = 200  # type: ignore[index]


@pytest.mark.parametrize("code", ["idempotency_conflict", "teapot", "", "NOT_FOUND"])
def test_http_status_for_unknown_code_raises(code: str) -> None:
    with pytest.raises(ValueError):
        http_status_for(code)


def test_retry_after_codes() -> None:
    assert {c.value for c in RETRY_AFTER_ERROR_CODES} == RETRY_AFTER
    assert all(requires_retry_after(c) for c in RETRY_AFTER)
    assert not any(requires_retry_after(c) for c in set(CODES) - RETRY_AFTER)
    # every 429 and 503 code carries Retry-After
    assert {c.value for c in ErrorCode if http_status_for(c) in (429, 503)} == RETRY_AFTER


def test_method_not_allowed_is_405_with_allow_header() -> None:
    assert ErrorCode.METHOD_NOT_ALLOWED.value == "method_not_allowed"
    assert http_status_for("method_not_allowed") == 405
    assert requires_allow_header(ErrorCode.METHOD_NOT_ALLOWED)
    assert not requires_retry_after(ErrorCode.METHOD_NOT_ALLOWED)
    # Allow is sent with 405 and with nothing else; 405 has exactly one code.
    assert ALLOW_HEADER_ERROR_CODES == frozenset({ErrorCode.METHOD_NOT_ALLOWED})
    assert not any(requires_allow_header(c) for c in set(CODES) - {"method_not_allowed"})
    assert [c for c in ErrorCode if http_status_for(c) == 405] == [ErrorCode.METHOD_NOT_ALLOWED]
    # Q-66 (ADR-Q7) replaces the interim not_found-on-405: not_found stays 404 only.
    assert http_status_for(ErrorCode.NOT_FOUND) == 404


@pytest.mark.parametrize("code", ["METHOD_NOT_ALLOWED", "method-not-allowed", "method_not_allowed ", "405"])
def test_method_not_allowed_spelling_is_exact(code: str) -> None:
    with pytest.raises(ValueError):
        requires_allow_header(code)
    with pytest.raises(ValidationError):
        ErrorV1.model_validate({"code": code, "message": "x", "request_id": "req-1"})


def test_spend_cap_reached_is_429_with_retry_after() -> None:
    assert ErrorCode.SPEND_CAP_REACHED.value == "spend_cap_reached"
    assert http_status_for(ErrorCode.SPEND_CAP_REACHED) == 429
    assert requires_retry_after(ErrorCode.SPEND_CAP_REACHED)


# ---- Q-71 (Q-9) error precedence (amends D-04) ---------------------------------------

Q9_ORDER = [
    ("route", 404, {"not_found"}),  # 0.3.1 routing steps (Q-66 (ADR-Q7); placement ADR Q-96 (Q-14))
    ("method", 405, {"method_not_allowed"}),
    ("body_size", 413, {"payload_too_large"}),
    ("content_type", 415, {"unsupported_media_type"}),
    ("authn", 401, {"unauthenticated"}),
    ("tenant_status_and_capability", 403, {"forbidden"}),
    ("rate_and_spend", 429, {"rate_limited", "spend_cap_reached"}),
    ("parse_canonical", 422, {"validation_failed"}),
    ("idempotency", 409, {"idempotency_key_conflict"}),
    ("validation", 422, {"validation_failed", "unsupported_goal_type"}),
]


def test_error_check_order_is_the_q9_order() -> None:
    got = [(c.step, c.http_status, {code.value for code in c.codes}) for c in ERROR_CHECK_ORDER]
    assert got == Q9_ORDER
    assert [c.http_status for c in ERROR_CHECK_ORDER] == [404, 405, 413, 415, 401, 403, 429, 422, 409, 422]
    # The owner's Q-71 (Q-9) order is unchanged after the routing prefix.
    assert [c.http_status for c in ERROR_CHECK_ORDER[2:]] == [413, 415, 401, 403, 429, 422, 409, 422]


def test_error_check_order_is_consistent_with_status_map() -> None:
    for check in ERROR_CHECK_ORDER:
        assert isinstance(check, ErrorCheck)
        assert check.codes, check.step
        for code in check.codes:
            assert http_status_for(code) == check.http_status, (check.step, code)
    assert len({c.step for c in ERROR_CHECK_ORDER}) == len(ERROR_CHECK_ORDER)


def test_error_check_order_keeps_the_d04_property() -> None:
    # A suspended tenant (403) is always refused before any idempotency lookup,
    # so it can never replay a cached 202.
    steps = [c.step for c in ERROR_CHECK_ORDER]
    assert steps.index("tenant_status_and_capability") < steps.index("idempotency")
    assert steps.index("authn") < steps.index("idempotency")
    # The number rule (parse_canonical) runs before the lookup, so 5.0 vs 5 can
    # never be compared by fingerprint.
    assert steps.index("parse_canonical") < steps.index("idempotency") < steps.index("validation")
    # Q-71 (Q-9): body size and content type are checked before authentication.
    assert steps[2:5] == ["body_size", "content_type", "authn"]
    # 0.3.1: routing (path, then method) before any body or auth check, so an
    # unserved route or method never reads the body. Unknown path -> 404, never 405.
    assert steps[:2] == ["route", "method"]


def test_every_client_error_code_has_a_check_step() -> None:
    # 0.4.0: the two D-34 codes belong to the command route only, so the S01 order
    # still covers exactly the S01 codes, and both orders together cover all.
    s01_covered = {code for c in ERROR_CHECK_ORDER for code in c.codes}
    command_only = {ErrorCode.VERSION_CONFLICT, ErrorCode.INVALID_TRANSITION}
    assert not s01_covered & command_only
    covered = s01_covered | {code for c in COMMAND_CHECK_ORDER for code in c.codes}
    assert covered - s01_covered == command_only
    # 5xx codes are server-side failures at any point, not precedence steps.
    # not_found is the ``route`` step AND the resource outcome after validation.
    outside = {ErrorCode.INTERNAL_ERROR, ErrorCode.DEPENDENCY_UNAVAILABLE}
    assert covered | outside == set(ErrorCode)
    assert not covered & outside
    assert ErrorCode.NOT_FOUND in covered


def test_error_check_order_is_immutable() -> None:
    assert isinstance(ERROR_CHECK_ORDER, tuple)
    with pytest.raises(AttributeError):
        ERROR_CHECK_ORDER[0].http_status = 200  # type: ignore[misc]
    assert DEFAULT_MAX_BODY_BYTES == 64 * 1024  # Q-72 (Q-10): app keeps its own 64 KiB check


def test_error_valid_and_invalid() -> None:
    ok = ErrorV1.model_validate({"code": "not_found", "message": "Goal not found.", "request_id": "req-1"})
    assert ok.details is None
    for code in CODES:
        ErrorV1.model_validate({"code": code, "message": "Fixed text.", "request_id": "req-1"})
    for bad in (
        {"code": "teapot", "message": "x", "request_id": "req-1"},
        {"code": "idempotency_conflict", "message": "x", "request_id": "req-1"},
        {"code": "not_found", "message": "", "request_id": "req-1"},
        {"code": "not_found", "message": "x\ntrace", "request_id": "req-1"},
        {"code": "not_found", "message": "x", "request_id": ""},
        {"code": "not_found", "message": "x", "request_id": "req-1", "stack": "..."},
    ):
        with pytest.raises(ValidationError):
            ErrorV1.model_validate(bad)


@pytest.mark.parametrize(
    "details",
    [{"x": 1.0}, {"x": 0.5}, {"x": -0.0}, {"errors": [{"loc": ["body", 1.0]}]}, {"a": {"b": [2**53]}},
     {"a": -(2**53)}],
)
def test_error_details_obey_number_rule(details: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ErrorV1.model_validate({"code": "validation_failed", "message": "x", "request_id": "r", "details": details})


def test_error_details_accept_integers_strings_and_structures() -> None:
    details = {"errors": [{"loc": ["body", "execution", 0], "type": "json_non_integer_number", "msg": "m"}],
               "n": 2**53 - 1, "flag": True, "none": None}
    ErrorV1.model_validate({"code": "validation_failed", "message": "x", "request_id": "r", "details": details})


def test_error_details_depth_is_bounded() -> None:
    deep: dict[str, Any] = {}
    for _ in range(40):
        deep = {"a": deep}
    with pytest.raises(ValidationError):
        ErrorV1.model_validate({"code": "internal_error", "message": "x", "request_id": "r", "details": deep})


@pytest.mark.parametrize("value", [1.0, 0.5, -0.0, [1, 2.5], 2**53])
def test_event_payload_obeys_number_rule(value: Any) -> None:
    event = _event()
    event["payload"]["extra"] = value  # would also be extra_forbidden; number rule fires first
    with pytest.raises(ValidationError) as exc:
        EventEnvelopeV1.model_validate(event)
    assert exc.value.errors()[0]["loc"] == ("payload",)


# ---- approvals ---------------------------------------------------------------

def _scope() -> dict[str, Any]:
    return {"recipient_ids": ["r1", "r2"], "channel": "email",
            "message_hashes": ["sha256:" + "a" * 64, "sha256:" + "b" * 64]}


def _hash_or_dummy(scope: dict[str, Any]) -> str:
    try:
        return approval_scope_hash(ApprovalScopeV1.model_validate(scope))
    except ValidationError:
        return "sha256:" + "f" * 64


def _approval(**overrides: Any) -> dict[str, Any]:
    scope = overrides.pop("scope", _scope())
    base = {
        "approval_id": str(uuid4()), "tenant_id": str(uuid4()), "action_id": str(uuid4()),
        "approval_kind": "one_time_outreach_batch", "scope": scope,
        "scope_hash": _hash_or_dummy(scope),
        "requested_policy_version": "policy@0.1.0", "risk_tier": "R2",
        "created_at": "2026-11-24T00:00:00Z", "expires_at": "2026-11-25T00:00:00Z",
        "requires_step_up": True, "approval_text": "Authorize only these exact drafts",
    }
    base.update(overrides)
    return base


def test_approval_request_valid() -> None:
    ApprovalRequestV1.model_validate(_approval())


def test_scope_change_changes_hash() -> None:
    a = approval_scope_hash(ApprovalScopeV1.model_validate(_scope()))
    s = _scope()
    s["recipient_ids"].append("r3")
    assert approval_scope_hash(ApprovalScopeV1.model_validate(s)) != a


@pytest.mark.parametrize(
    "overrides",
    [
        {"risk_tier": "R4"},
        {"risk_tier": "R0"},
        {"risk_tier": "R3", "requires_step_up": False},
        {"expires_at": "2026-11-23T00:00:00Z"},
        {"scope_hash": "sha256:" + "0" * 64},
        {"scope": {**_scope(), "recipient_ids": ["r1", "r1"]}},
        {"scope": {**_scope(), "channel": "sms"}},
        {"scope": {**_scope(), "recipient_ids": []}},
        {"approval_kind": "anything_goes"},
    ],
)
def test_approval_request_invalid(overrides: dict[str, Any]) -> None:
    body = _approval(**overrides)
    with pytest.raises(ValidationError):
        ApprovalRequestV1.model_validate(body)


def test_approval_decision() -> None:
    body = {"approval_id": str(uuid4()), "decision": "approve",
            "scope_hash": "sha256:" + "c" * 64, "requested_policy_version": "policy@0.1.0"}
    ApprovalDecisionV1.model_validate(body)
    for bad in ({**body, "decision": "yes"}, {**body, "tenant_id": str(uuid4())},
                {**body, "approver_id": "u1"}, {k: v for k, v in body.items() if k != "scope_hash"}):
        with pytest.raises(ValidationError):
            ApprovalDecisionV1.model_validate(bad)


# ---- industry pack manifest --------------------------------------------------

PACK = {
    "api_version": "revenueos/v1", "pack_id": "b2b_technology_services", "version": "0.1.0",
    "jurisdictions": ["IN"], "entities": ["organization", "person", "opportunity", "meeting", "proposal"],
    "goal_types": ["research_accounts", "qualify_prospects", "arrange_meetings"],
    "qualification_schema": "schemas/b2b_qualification.v1.json", "policy_bundle": "policy/b2b_services.v1",
    "allowed_tools": ["company_research.read", "contact_eligibility.check", "draft.create"],
    "prohibited_actions": ["cold_call_without_authorization", "sign_contract", "charge_card"],
    "connectors": ["approved_research_source", "email_sandbox", "calendar_sandbox"],
    "evaluation_suite": "evals/b2b_services_v1", "release_status": "experimental",
}


def test_pack_manifest_valid() -> None:
    m = IndustryPackManifestV1.model_validate(PACK)
    assert m.ref == "b2b_technology_services@0.1.0"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("api_version", "revenueos/v2"),
        ("version", "0.1"),
        ("jurisdictions", ["india"]),
        ("jurisdictions", ["IN", "IN"]),
        ("entities", ["spaceship"]),
        ("goal_types", ["exfiltrate"]),
        ("qualification_schema", "../secrets.json"),
        ("qualification_schema", "/etc/passwd"),
        ("policy_bundle", "policy//x"),
        ("allowed_tools", ["shell"]),
        ("allowed_tools", []),
        ("prohibited_actions", ["draft_create"]),  # clashes with allowed draft.create
        ("release_status", "production"),
        ("code", "import os"),
    ],
)
def test_pack_manifest_invalid(field: str, value: Any) -> None:
    body = copy.deepcopy(PACK)
    body[field] = value
    with pytest.raises(ValidationError):
        IndustryPackManifestV1.model_validate(body)
