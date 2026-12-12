"""CT-001..CT-026: independent contract tests for ``revenueos_contracts`` (v0.2.0).

Written by QA against the S00 shared conventions and the ratified S01 decisions
(docs/decisions/S01-ratified.md: D-02 envelope names, D-03 error codes, D-10
structured ``next``), not against the package's own tests. Skipped if the package is not importable, unless
REVENUEOS_REQUIRE_IMPLEMENTATION=1 (then a missing package is an error).

Only the agreed S01 surface is relied on: GoalCreateV1, GoalAcceptedV1,
GoalReadV1, ErrorV1, ErrorCode, EventEnvelopeV1, canonical_request_hash,
validate_idempotency_key. Where an EventEnvelopeV1 instance is needed, the
envelope shape is taken from the S00 domain contract (see ENVELOPE note).
"""

from __future__ import annotations

import copy
import json
import os
import uuid

import pytest

from revenueos_testlib import reorder, valid_goal_body

if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
    import revenueos_contracts as rc  # hard failure in gate mode
else:
    rc = pytest.importorskip(
        "revenueos_contracts", reason="S01 implementation not available: revenueos_contracts not installed"
    )

from pydantic import BaseModel, ValidationError  # noqa: E402  (pydantic comes with the contracts package)

pytestmark = [pytest.mark.contract]

SURFACE = [
    "GoalCreateV1",
    "GoalAcceptedV1",
    "GoalReadV1",
    "ErrorV1",
    "ErrorCode",
    "EventEnvelopeV1",
    "canonical_request_hash",
    "validate_idempotency_key",
]


def _accepts_key(key) -> bool:
    """Exception or False -> rejected; anything else -> accepted (raise- or bool-style validators)."""
    try:
        result = rc.validate_idempotency_key(key)
    except (ValueError, TypeError, ValidationError):
        return False
    return result is not False


# --- surface ---------------------------------------------------------------
@pytest.mark.parametrize("name", SURFACE)
def test_ct001_agreed_surface_is_exported(name: str) -> None:
    """CT-001: every agreed S01 name is importable from the package root."""
    assert hasattr(rc, name), f"revenueos_contracts.{name} missing"


@pytest.mark.parametrize("name", ["GoalCreateV1", "GoalAcceptedV1", "GoalReadV1", "ErrorV1", "EventEnvelopeV1"])
def test_ct002_models_are_pydantic(name: str) -> None:
    assert issubclass(getattr(rc, name), BaseModel)


# --- GoalCreateV1 -----------------------------------------------------------
def test_ct003_blueprint_example_validates() -> None:
    """CT-003: blueprint §10.2 example (with outbound disabled) is a valid GoalCreateV1."""
    rc.GoalCreateV1.model_validate(valid_goal_body("contract"))


@pytest.mark.parametrize(
    "where", ["top-level", "target", "success", "execution"], ids=lambda w: f"tenant_id-in-{w}"
)
def test_ct004_tenant_id_is_rejected_anywhere(where: str) -> None:
    """CT-004: client-supplied tenant_id is a validation error (never silently dropped)."""
    body = valid_goal_body("contract")
    (body if where == "top-level" else body[where])["tenant_id"] = str(uuid.uuid4())
    with pytest.raises(ValidationError):
        rc.GoalCreateV1.model_validate(body)


@pytest.mark.parametrize("field", ["foo", "capabilities", "risk_tier", "principal_id", "status", "goal_id"])
def test_ct005_unknown_or_authority_fields_are_rejected(field: str) -> None:
    """CT-005: extra fields forbidden, including client-asserted authority/identity fields."""
    body = valid_goal_body("contract")
    body[field] = "x"
    with pytest.raises(ValidationError):
        rc.GoalCreateV1.model_validate(body)


def test_ct006_outbound_enabled_true_is_rejected() -> None:
    """CT-006: execution.outbound_enabled=true is invalid in S01."""
    body = valid_goal_body("contract")
    body["execution"]["outbound_enabled"] = True
    with pytest.raises(ValidationError):
        rc.GoalCreateV1.model_validate(body)


@pytest.mark.parametrize(
    "path,value",
    [
        ("intent", ""),
        ("intent", "x" * 100_000),
        ("goal_type", "send_bulk_email"),
        ("execution.max_model_spend_minor", -1),
        ("execution.max_research_sources", -5),
        ("execution.currency", "rupees"),
        ("execution.deadline", "tomorrow"),
        ("success.qualified_accounts", -1),
    ],
)
def test_ct007_invalid_values_are_rejected(path: str, value) -> None:
    body = valid_goal_body("contract")
    *parents, leaf = path.split(".")
    node = body
    for p in parents:
        node = node[p]
    node[leaf] = value
    with pytest.raises(ValidationError):
        rc.GoalCreateV1.model_validate(body)


def test_ct008_validation_errors_do_not_echo_input() -> None:
    """CT-008: a rejected secret-looking value must not appear in the error text (no input echo)."""
    body = valid_goal_body("contract")
    body["tenant_id"] = "SECRET-CANARY-9f2c"
    with pytest.raises(ValidationError) as exc:
        rc.GoalCreateV1.model_validate(body)
    assert "SECRET-CANARY-9f2c" not in str(exc.value)


def test_ct008b_safe_validation_details_do_not_echo_input() -> None:
    """CT-008b (REV-08): the 422 details helper carries only loc/msg/type, never the input value."""
    body = valid_goal_body("contract")
    body["tenant_id"] = "SECRET-CANARY-9f2c"
    body["execution"]["currency"] = "CANARY-CUR-77"
    with pytest.raises(ValidationError) as exc:
        rc.GoalCreateV1.model_validate(body)
    details = rc.safe_validation_details(exc.value)
    assert details, "expected at least one error entry"
    for entry in details:
        assert set(entry) <= {"loc", "msg", "type"}, entry
    text = json.dumps(details)
    assert "SECRET-CANARY-9f2c" not in text and "CANARY-CUR-77" not in text


# --- canonical_request_hash -----------------------------------------------
def test_ct010_hash_is_key_order_independent() -> None:
    body = valid_goal_body("contract")
    assert rc.canonical_request_hash(body) == rc.canonical_request_hash(reorder(body))


def test_ct011_hash_is_whitespace_independent_after_parse() -> None:
    body = valid_goal_body("contract")
    a = json.loads(json.dumps(body))
    b = json.loads(json.dumps(reorder(body), indent=7))
    assert rc.canonical_request_hash(a) == rc.canonical_request_hash(b)


@pytest.mark.parametrize(
    "path,value",
    [("intent", "different"), ("success.qualified_accounts", 31), ("execution.currency", "USD")],
)
def test_ct012_hash_changes_when_body_changes(path: str, value) -> None:
    body = valid_goal_body("contract")
    changed = copy.deepcopy(body)
    *parents, leaf = path.split(".")
    node = changed
    for p in parents:
        node = node[p]
    node[leaf] = value
    assert rc.canonical_request_hash(body) != rc.canonical_request_hash(changed)


def test_ct013_hash_is_stable_string() -> None:
    body = valid_goal_body("contract")
    h = rc.canonical_request_hash(body)
    assert isinstance(h, str) and len(h) >= 32
    assert h == rc.canonical_request_hash(copy.deepcopy(body))


def test_ct014_hash_distinguishes_types() -> None:
    """CT-014: 1 vs "1" vs 1.5 and false vs 0 must not collide."""
    hashes = {rc.canonical_request_hash({"v": v}) for v in (1, "1", 1.5, False, 0, None)}
    assert len(hashes) == 6


# --- validate_idempotency_key ---------------------------------------------
@pytest.mark.parametrize("key", ["abcdefgh", "A" * 128, "Ab3_-xyz", "qa-0123456789_ABC-def"])
def test_ct015_valid_keys_accepted(key: str) -> None:
    assert _accepts_key(key)


@pytest.mark.parametrize(
    "key",
    ["", "abcdefg", "A" * 129, "abc def gh", "key!with$", "abc/defgh", "clé-idempotence", " abcdefgh", "abcdefgh\n", None],
    ids=["empty", "7", "129", "space", "punct", "slash", "unicode", "lead-space", "newline", "none"],
)
def test_ct016_invalid_keys_rejected(key) -> None:
    assert not _accepts_key(key)


# --- errors -----------------------------------------------------------------
# D-03: the exact ratified set and HTTP status of each code.
D03_CODES = {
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


def test_ct017_error_codes_match_d03() -> None:
    """CT-017: ErrorCode is exactly the D-03 set; the pre-D-03 name is gone."""
    values = {getattr(c, "value", c) for c in rc.ErrorCode}
    assert values == set(D03_CODES), f"ErrorCode differs from D-03: {sorted(values ^ set(D03_CODES))}"
    assert "idempotency_conflict" not in values, "pre-D-03 code name still present"


@pytest.mark.parametrize("code,status", sorted(D03_CODES.items()))
def test_ct017b_error_code_http_status(code: str, status: int) -> None:
    """CT-017b: each D-03 code maps to its ratified HTTP status."""
    assert rc.http_status_for(code) == status


def test_ct017c_old_conflict_code_is_not_a_valid_error_v1() -> None:
    """CT-017c: an ErrorV1 carrying the renamed code is rejected (renamed, not aliased)."""
    with pytest.raises(ValidationError):
        rc.ErrorV1.model_validate(
            {"code": "idempotency_conflict", "message": "x", "request_id": "r", "details": None}
        )


def test_ct018_error_v1_shape_and_extra_forbidden() -> None:
    ok = rc.ErrorV1.model_validate(
        {"code": "not_found", "message": "Goal not found.", "request_id": "req-123", "details": None}
    )
    dumped = ok.model_dump(mode="json")
    assert {"code", "message", "request_id", "details"} <= set(dumped)
    with pytest.raises(ValidationError):
        rc.ErrorV1.model_validate(
            {"code": "not_found", "message": "x", "request_id": "r", "details": None, "tenant_id": "t"}
        )
    with pytest.raises(ValidationError):
        rc.ErrorV1.model_validate({"code": "teapot", "message": "x", "request_id": "r", "details": None})


# --- responses --------------------------------------------------------------
def _accepted(**overrides) -> dict:
    goal_id = str(uuid.uuid4())
    body = {
        "goal_id": goal_id,
        "status": "accepted",
        "event_id": str(uuid.uuid4()),
        "outbound_enabled": False,
        "next": {"action": "poll", "href": f"/v1/goals/{goal_id}"},
    }
    body.update(overrides)
    return body


def test_ct019_goal_accepted_matches_d10_shape() -> None:
    """CT-019: D-10 202 body; ``next`` is the structured poll object."""
    body = _accepted()
    m = rc.GoalAcceptedV1.model_validate(body)
    dumped = m.model_dump(mode="json")
    assert dumped["outbound_enabled"] is False
    assert dumped["next"] == {"action": "poll", "href": f"/v1/goals/{body['goal_id']}"}
    assert set(dumped) == {"goal_id", "status", "event_id", "outbound_enabled", "next"}


@pytest.mark.parametrize(
    "next_value",
    [
        "Planning with approved research tools",
        {"action": "plan", "href": None},
        {"action": "poll", "href": "/v1/goals/00000000-0000-4000-8000-000000000000"},
        {"action": "poll", "href": "https://evil.example/v1/goals/x"},
        {"action": "poll"},
        {"action": "poll", "href": "/v1/goals/x", "text": "free"},
    ],
    ids=["free-text", "other-action", "href-other-goal", "absolute-url", "no-href", "extra-key"],
)
def test_ct019b_goal_accepted_rejects_non_d10_next(next_value) -> None:
    """CT-019b: free-text ``next`` (pre-D-10) and a ``next`` not pointing at this goal are rejected."""
    with pytest.raises(ValidationError):
        rc.GoalAcceptedV1.model_validate(_accepted(next=next_value))


def test_ct020_goal_read_exposes_no_tenant_id() -> None:
    """CT-020: read model has goal_id + status and no tenant_id field (cross-tenant metadata hygiene)."""
    fields = set(rc.GoalReadV1.model_fields)
    assert "status" in fields
    assert "goal_id" in fields or "id" in fields
    assert "tenant_id" not in fields


# --- event envelope -------------------------------------------------------
# ENVELOPE (D-02): flat blueprint §9.3 field names. ``_envelope()`` builds a
# VALID envelope; every negative test first proves the base validates and then
# checks that the rejection is for the intended reason (never vacuous).
def _envelope(**overrides) -> dict:
    goal_id = str(uuid.uuid4())
    env = {
        "event_id": str(uuid.uuid4()),
        "event_type": "goal.created",
        "event_version": 1,
        "tenant_id": str(uuid.uuid4()),
        "aggregate_type": "goal",
        "aggregate_id": goal_id,
        "aggregate_version": 1,
        "occurred_at_utc": "2026-12-12T00:00:00Z",
        "correlation_id": str(uuid.uuid4()),
        "causation_id": None,
        "actor_type": "human",
        "actor_id": "synthetic-principal-a",
        "trace_id": "trace-1",
        "payload": {"goal_id": goal_id, "goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0"},
    }
    env.update(overrides)
    return env


def _envelope_errors(env: dict) -> list[dict]:
    with pytest.raises(ValidationError) as exc:
        rc.EventEnvelopeV1.model_validate(env)
    return exc.value.errors()


def test_ct021_goal_created_envelope_validates_and_requires_tenant() -> None:
    rc.EventEnvelopeV1.model_validate(_envelope())
    bad = _envelope()
    del bad["tenant_id"]
    errors = _envelope_errors(bad)
    assert [(e["type"], e["loc"]) for e in errors] == [("missing", ("tenant_id",))], errors


def test_ct021b_envelope_has_no_pre_d02_names() -> None:
    """CT-021b: §9.3 names only; the nested/S00 names are not fields (D-02)."""
    fields = set(rc.EventEnvelopeV1.model_fields)
    for name in ("aggregate_type", "aggregate_id", "aggregate_version", "actor_type", "actor_id", "occurred_at_utc"):
        assert name in fields, f"§9.3 field {name!r} missing"
    for old in ("aggregate", "actor", "occurred_at", "schema_version"):
        assert old not in fields, f"pre-D-02 field {old!r} still present"


@pytest.mark.parametrize(
    "old_shape",
    [
        {"aggregate": {"type": "goal", "id": "x"}},
        {"actor": {"type": "human", "id": "x"}},
        {"occurred_at": "2026-12-12T00:00:00Z"},
        {"schema_version": "revenueos.event.v1"},
    ],
    ids=["nested-aggregate", "nested-actor", "occurred_at", "schema_version"],
)
def test_ct021c_envelope_rejects_pre_d02_fields(old_shape: dict) -> None:
    (name,) = old_shape
    errors = _envelope_errors(_envelope(**old_shape))
    assert [(e["type"], e["loc"]) for e in errors] == [("extra_forbidden", (name,))], errors


def _reason_unregistered(errors: list[dict]) -> bool:
    return any(e["type"] == "value_error" and "not registered" in e["msg"] for e in errors)


@pytest.mark.parametrize(
    "override,reason",
    [
        ({"event_type": "goal.teleported"}, _reason_unregistered),
        ({"unexpected": True}, lambda errs: [(e["type"], e["loc"]) for e in errs] == [("extra_forbidden", ("unexpected",))]),
        ({"tenant_id": "not-a-uuid"}, lambda errs: [(e["type"], e["loc"]) for e in errs] == [("uuid_parsing", ("tenant_id",))]),
        ({"occurred_at_utc": "2026-12-12T05:30:00+05:30"}, lambda errs: [e["loc"] for e in errs] == [("occurred_at_utc",)]),
        ({"aggregate_type": "tenant"}, lambda errs: any("aggregate_type" in e["msg"] for e in errs)),
    ],
    ids=["unregistered-type", "extra-field", "bad-tenant", "non-utc-time", "wrong-aggregate-type"],
)
def test_ct022_envelope_rejects_unknown_or_malformed(override: dict, reason) -> None:
    """CT-022: each case is rejected for its own reason (the base envelope is valid)."""
    rc.EventEnvelopeV1.model_validate(_envelope())  # non-vacuity: the base is valid
    errors = _envelope_errors(_envelope(**override))
    assert reason(errors), f"rejected for an unintended reason: {errors}"


def test_ct023_goal_created_payload_carries_no_free_text_intent() -> None:
    """CT-023: goal.created must not duplicate the free-text intent (blueprint §9.3 data minimisation)."""
    env = _envelope()
    rc.EventEnvelopeV1.model_validate(env)  # non-vacuity: the base is valid
    env["payload"] = dict(env["payload"], intent="Contact jane@example.com about pricing")
    errors = _envelope_errors(env)
    assert [(e["type"], e["loc"]) for e in errors] == [("extra_forbidden", ("intent",))], errors


def test_ct024_outbox_columns_map_one_to_one_to_envelope() -> None:
    """CT-024 (D-02): every envelope field maps to exactly one outbox column, and back."""
    fields = set(rc.EventEnvelopeV1.model_fields)
    mapping = dict(rc.OUTBOX_COLUMN_MAP)
    assert set(mapping) == fields, f"map keys differ from envelope fields: {sorted(set(mapping) ^ fields)}"
    assert len(set(mapping.values())) == len(mapping), "two envelope fields map to one column"
    relay = set(rc.OUTBOX_RELAY_COLUMNS)
    assert relay.isdisjoint(mapping.values())
    assert set(rc.OUTBOX_COLUMNS) == set(mapping.values()) | relay


def test_ct025_goal_create_s01_allowlist() -> None:
    """CT-025 (D-14): other goal-type strings get the dedicated error type; pack pinned exactly."""
    body = valid_goal_body("contract")
    body["goal_type"] = "qualify_prospects"
    with pytest.raises(ValidationError) as exc:
        rc.GoalCreateV1.model_validate(body)
    assert rc.error_code_for_validation(exc.value) == "unsupported_goal_type"
    body = valid_goal_body("contract")
    body["industry_pack"] = "b2b_technology_services@0.1.1"
    with pytest.raises(ValidationError) as exc:
        rc.GoalCreateV1.model_validate(body)
    assert rc.error_code_for_validation(exc.value) == "validation_failed"


@pytest.mark.parametrize(
    "value", [1.0, 100.5, -1, 2**53, True, "100"], ids=["float-int", "fraction", "negative", "2^53", "bool", "string"]
)
def test_ct026_money_is_integer_paise(value) -> None:
    """CT-026 (D-22): amounts are integers 0..2^53-1; anything else is rejected."""
    body = valid_goal_body("contract")
    body["execution"]["max_model_spend_minor"] = value
    with pytest.raises(ValidationError):
        rc.GoalCreateV1.model_validate(body)
    body["execution"]["max_model_spend_minor"] = 2**53 - 1
    rc.GoalCreateV1.model_validate(body)
