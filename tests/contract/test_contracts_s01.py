"""CT-001..CT-038: independent contract tests for ``revenueos_contracts`` (written for
v0.3.2; CT-017 and CT-028b widened for v0.4.0, S02-ratified D-34).

Written by QA against the S00 shared conventions and the ratified S01 decisions
(docs/decisions/S01-ratified.md: D-02 envelope names, D-03 error codes, D-10
structured ``next``; §8 Q-70 (Q-8) ``spend_cap_reached`` / ``paused_budget``, Q-71 (Q-9)
``ERROR_CHECK_ORDER``; §8.2 contract-wide number rule; §8.4 Q-66 (ADR-Q7) 405
``method_not_allowed`` + routing steps, Q-85 (Q-11) remaining budget, Q-86 (Q-12)
``paused_budget`` exits, Q-87 (Q-13) calendar windows), not against the package's own
tests. Skipped if the package is not importable, unless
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
from pathlib import Path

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
    """CT-014: 1 vs "1" vs the decimal string "1.5" and false vs 0 must not collide.

    Number rule (S01-ratified §8.2): fractional values travel as decimal STRINGS,
    so the fractional case is ``"1.5"``; a float is rejected (CT-014b)."""
    hashes = {rc.canonical_request_hash({"v": v}) for v in (1, "1", "1.5", False, 0, None)}
    assert len(hashes) == 6


@pytest.mark.parametrize("value", [1.5, 5.0, 0.0, -0.0, 1e2, 2.0**53], ids=["1.5", "5.0", "0.0", "-0.0", "1e2", "2^53-float"])
def test_ct014b_hash_and_fingerprint_reject_floats(value: float) -> None:
    """CT-014b (number rule): a float never reaches the hash, even if a caller skipped
    parse_json_strict; RFC 8785 would otherwise serialise 5.0 and 5 identically."""
    for fn in (
        lambda: rc.canonical_request_hash({"v": value}),
        lambda: rc.request_fingerprint("POST", "/v1/goals", {"v": value}),
        lambda: rc.canonical_request_hash({"nested": {"list": [1, value]}}),
    ):
        with pytest.raises(rc.CanonicalJsonError) as exc:
            fn()
        assert exc.value.reason == rc.CanonicalJsonReason.NON_INTEGER_NUMBER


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
# D-03 set + Q-70 (Q-8) ``spend_cap_reached`` (S01-ratified §8) + Q-66 (ADR-Q7) ``method_not_allowed`` (§8.4,
# contract 0.3.1): exactly 13 codes and their HTTP statuses.
V1_CODES = {
    "unauthenticated": 401,
    "forbidden": 403,
    "not_found": 404,
    "method_not_allowed": 405,
    "idempotency_key_conflict": 409,
    "version_conflict": 409,  # 0.4.0, D-34: command route only
    "invalid_transition": 409,  # 0.4.0, D-34: command route only
    "payload_too_large": 413,
    "unsupported_media_type": 415,
    "validation_failed": 422,
    "unsupported_goal_type": 422,
    "rate_limited": 429,
    "spend_cap_reached": 429,
    "internal_error": 500,
    "dependency_unavailable": 503,
}


def test_ct017_error_codes_match_d03_plus_q8_plus_q7() -> None:
    """CT-017 (0.3.1): ErrorCode is exactly the D-03 set plus Q-70 (Q-8) ``spend_cap_reached`` plus
    Q-66 (ADR-Q7) ``method_not_allowed`` (13 codes), plus the two D-34 codes since 0.4.0 (15);
    the pre-D-03 name is gone."""
    values = {getattr(c, "value", c) for c in rc.ErrorCode}
    assert len(V1_CODES) == 15
    assert len(set(V1_CODES) - {"version_conflict", "invalid_transition"}) == 13
    assert values == set(V1_CODES), f"ErrorCode differs from D-03 + Q-70 (Q-8) + Q-66 (Q-7): {sorted(values ^ set(V1_CODES))}"
    assert "idempotency_conflict" not in values, "pre-D-03 code name still present"


@pytest.mark.parametrize("code,status", sorted(V1_CODES.items()))
def test_ct017b_error_code_http_status(code: str, status: int) -> None:
    """CT-017b: each code maps to its ratified HTTP status (spend_cap_reached -> 429, Q-70 (Q-8))."""
    assert rc.http_status_for(code) == status
    assert rc.HTTP_STATUS_BY_ERROR_CODE[rc.ErrorCode(code)] == status


def test_ct017d_retry_after_codes() -> None:
    """CT-017d (D-03, Q-70 (Q-8)): exactly 429 rate_limited, 429 spend_cap_reached and 503
    dependency_unavailable require Retry-After; no other code does."""
    expected = {"rate_limited", "spend_cap_reached", "dependency_unavailable"}
    assert {getattr(c, "value", c) for c in rc.RETRY_AFTER_ERROR_CODES} == expected
    for code in V1_CODES:
        assert rc.requires_retry_after(code) is (code in expected), code


def test_ct017e_spend_cap_error_body_is_valid_error_v1() -> None:
    """CT-017e (Q-70 (Q-8)): a spend_cap_reached ErrorV1 validates with details null; an unknown
    code still raises (the server must never emit a code outside ErrorCode)."""
    m = rc.ErrorV1.model_validate(
        {"code": "spend_cap_reached", "message": "Spend cap reached.", "request_id": "req-1", "details": None}
    )
    assert m.code == rc.ErrorCode.SPEND_CAP_REACHED
    with pytest.raises(ValueError):
        rc.http_status_for("spend_cap")


def test_ct017f_allow_header_codes() -> None:
    """CT-017f (Q-66 (ADR-Q7), 0.3.1): exactly 405 method_not_allowed requires an ``Allow`` header;
    no other code does, and 405 does not require Retry-After."""
    assert {getattr(c, "value", c) for c in rc.ALLOW_HEADER_ERROR_CODES} == {"method_not_allowed"}
    for code in V1_CODES:
        assert rc.requires_allow_header(code) is (code == "method_not_allowed"), code
    assert rc.requires_retry_after("method_not_allowed") is False
    with pytest.raises(ValueError):
        rc.requires_allow_header("method_not_alowed")


def test_ct017g_method_not_allowed_example_validates() -> None:
    """CT-017g (HTTP_ERRORS §3, 0.3.1): the published 405 example is a valid ErrorV1 with
    details null and the fixed message; ErrorV1 for 405 refuses non-null details."""
    raw = json.loads((EXAMPLES / "error.method_not_allowed.json").read_text())
    m = rc.ErrorV1.model_validate(raw)
    assert m.code == rc.ErrorCode.METHOD_NOT_ALLOWED
    assert m.details is None
    assert rc.http_status_for(m.code) == 405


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


# --- number rule (S01-ratified §8.2) -----------------------------------------
def _reason(name: str):
    return getattr(rc.CanonicalJsonReason, name)


NUMBER_RULE_CASES = [
    # (raw token, expected CanonicalJsonReason member)
    ("1.0", "NON_INTEGER_NUMBER"),
    ("0.0", "NON_INTEGER_NUMBER"),
    ("5.0", "NON_INTEGER_NUMBER"),
    ("100.5", "NON_INTEGER_NUMBER"),
    ("-1.5", "NON_INTEGER_NUMBER"),
    ("-0.0", "NON_INTEGER_NUMBER"),
    ("1e2", "NON_INTEGER_NUMBER"),
    ("1E2", "NON_INTEGER_NUMBER"),
    ("1e-2", "NON_INTEGER_NUMBER"),
    ("1E+2", "NON_INTEGER_NUMBER"),
    ("2e4", "NON_INTEGER_NUMBER"),
    ("1e400", "NON_INTEGER_NUMBER"),
    ("-0", "NEGATIVE_ZERO"),
    ("9007199254740992", "INTEGER_OUT_OF_RANGE"),
    ("-9007199254740992", "INTEGER_OUT_OF_RANGE"),
    ("9007199254740993", "INTEGER_OUT_OF_RANGE"),
    ("123456789012345678901234567890", "INTEGER_OUT_OF_RANGE"),
]
NUMBER_POSITIONS = {
    "top": '{{"v": {tok}}}',
    "nested": '{{"a": {{"b": {{"c": {tok}}}}}}}',
    "array": '{{"a": [1, "x", {tok}]}}',
}


@pytest.mark.parametrize("position", sorted(NUMBER_POSITIONS))
@pytest.mark.parametrize("token,reason", NUMBER_RULE_CASES, ids=[c[0] for c in NUMBER_RULE_CASES])
def test_ct027_number_rule_reasons(token: str, reason: str, position: str) -> None:
    """CT-027 (§8.2 number rule): every number token with '.', 'e' or 'E' ->
    json_non_integer_number; -0 -> json_negative_zero; |n| > 2^53-1 ->
    json_integer_out_of_range. Raised by parse_json_strict at any depth, with
    error_code validation_failed (422 parse/canonical step), and the safe
    422 details carry exactly that reason without echoing the token."""
    raw = NUMBER_POSITIONS[position].format(tok=token).encode()
    with pytest.raises(rc.CanonicalJsonError) as exc:
        rc.parse_json_strict(raw)
    assert exc.value.reason == _reason(reason), (token, exc.value.reason)
    assert getattr(exc.value.error_code, "value", exc.value.error_code) == "validation_failed"
    assert rc.error_code_for_validation(exc.value) == "validation_failed"
    details = rc.safe_validation_details(exc.value)
    assert details == [{"loc": ["body"], "type": _reason(reason).value, "msg": str(exc.value)}]
    if len(token) >= 3:
        assert token not in json.dumps(details), "422 details echo the rejected number"


def test_ct027_reason_values_are_the_documented_strings() -> None:
    """CT-027b: the reason strings named in HTTP_ERRORS.md §2.5 / §4 are stable."""
    assert _reason("NON_INTEGER_NUMBER").value == "json_non_integer_number"
    assert _reason("NEGATIVE_ZERO").value == "json_negative_zero"
    assert _reason("INTEGER_OUT_OF_RANGE").value == "json_integer_out_of_range"
    assert _reason("DUPLICATE_KEY").value == "json_duplicate_key"
    assert rc.MAX_SAFE_INTEGER == 2**53 - 1


@pytest.mark.parametrize(
    "token", ["0", "1", "-1", "9007199254740991", "-9007199254740991", '"1.5"', '"-0"', '"1e2"', '"9007199254740992"']
)
def test_ct027c_number_rule_controls_accepted(token: str) -> None:
    """CT-027c positive controls: integers within ±(2^53-1) and decimal STRINGS parse unchanged."""
    out = rc.parse_json_strict(f'{{"v": {token}}}'.encode())
    assert out == {"v": json.loads(token)}
    assert not isinstance(out["v"], float)
    rc.canonical_request_hash(out)


def test_ct027d_five_vs_five_point_zero_never_share_a_fingerprint() -> None:
    """CT-027d (HTTP_ERRORS §2.1, row 6b): ``5`` is accepted and fingerprinted; ``5.0`` is a
    parse-time 422 and is never fingerprinted, so a client cannot replay a 202 with ``5.0``
    (and cannot get a 409 that reveals the key either: the 422 comes first)."""
    ok = rc.parse_json_strict(b'{"v": 5}')
    fp = rc.request_fingerprint("POST", "/v1/goals", ok)
    assert len(fp) == 64 and fp == fp.lower()
    with pytest.raises(rc.CanonicalJsonError) as exc:
        rc.parse_json_strict(b'{"v": 5.0}')
    assert exc.value.reason == _reason("NON_INTEGER_NUMBER")
    with pytest.raises(rc.CanonicalJsonError):
        rc.request_fingerprint("POST", "/v1/goals", {"v": 5.0})
    with pytest.raises(rc.CanonicalJsonError):
        rc.jcs_canonicalize({"v": 5.0})
    # RFC 8785 itself WOULD collapse them; the conformance-only escape hatch proves why the rule exists.
    assert rc.jcs_canonicalize({"v": 5.0}, allow_fractional=True) == rc.jcs_canonicalize({"v": 5})


EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "contracts" / "examples"
NUMBER_EXAMPLES = {
    "goal_create.invalid.number_exponent.json": "NON_INTEGER_NUMBER",
    "goal_create.invalid.number_exponent_upper.json": "NON_INTEGER_NUMBER",
    "goal_create.invalid.number_fraction.json": "NON_INTEGER_NUMBER",
    "goal_create.invalid.number_fraction_zero.json": "NON_INTEGER_NUMBER",
    "goal_create.invalid.number_negative_zero.json": "NEGATIVE_ZERO",
}


@pytest.mark.parametrize("name,reason", sorted(NUMBER_EXAMPLES.items()))
def test_ct027e_documented_number_examples(name: str, reason: str) -> None:
    """CT-027e: the published invalid-number examples fail at parse time with the stated reason."""
    raw = (EXAMPLES / name).read_bytes()
    with pytest.raises(rc.CanonicalJsonError) as exc:
        rc.parse_json_strict(raw)
    assert exc.value.reason == _reason(reason)


# --- Q-71 (Q-9) error precedence ------------------------------------------------------
Q9_ORDER = [
    ("route", 404, {"not_found"}),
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


def test_ct028_error_check_order_is_q9() -> None:
    """CT-028 (Q-71 (Q-9) + 0.3.1 routing steps): ERROR_CHECK_ORDER is importable from the package
    root and is exactly 404 route -> 405 method -> 413 -> 415 -> 401 -> 403 -> 429 ->
    422 parse -> 409 -> 422."""
    from revenueos_contracts import ERROR_CHECK_ORDER, ErrorCheck  # root import is part of the contract

    assert isinstance(ERROR_CHECK_ORDER, tuple)
    assert all(isinstance(c, ErrorCheck) for c in ERROR_CHECK_ORDER)
    got = [(c.step, c.http_status, {getattr(x, "value", x) for x in c.codes}) for c in ERROR_CHECK_ORDER]
    assert got == Q9_ORDER
    assert [c.http_status for c in ERROR_CHECK_ORDER] == [404, 405, 413, 415, 401, 403, 429, 422, 409, 422]
    for c in ERROR_CHECK_ORDER:
        assert isinstance(c.codes, tuple) and c.codes, c
        for code in c.codes:
            assert rc.http_status_for(code) == c.http_status, (c.step, code)
    # Order inside a step is part of the rule: rate limit before spend cap; unsupported_goal_type is chosen
    # by error_code_for_validation, not by tuple order, but both must be listed.
    rate = next(c for c in ERROR_CHECK_ORDER if c.step == "rate_and_spend")
    assert [getattr(x, "value", x) for x in rate.codes] == ["rate_limited", "spend_cap_reached"]


def test_ct028b_error_check_order_properties() -> None:
    """CT-028b: routing comes first (route < method < body_size, so an unknown path is 404 and an
    unserved method is 405 before any body byte is read); the D-04 property survives (403 before any
    idempotency lookup); the number rule runs before the lookup; every client-facing 4xx code
    appears in the order; only 500/503 are not precedence steps."""
    steps = [c.step for c in rc.ERROR_CHECK_ORDER]
    assert steps[:2] == ["route", "method"]
    assert steps.index("route") < steps.index("method") < steps.index("body_size")
    assert steps.index("tenant_status_and_capability") < steps.index("idempotency")
    assert steps.index("parse_canonical") < steps.index("idempotency") < steps.index("validation")
    assert steps.index("body_size") < steps.index("content_type") < steps.index("authn")
    listed = {getattr(x, "value", x) for c in rc.ERROR_CHECK_ORDER for x in c.codes}
    all_codes = {getattr(c, "value", c) for c in rc.ErrorCode}
    # 0.4.0 (D-34): the S01 order lists exactly the S01 codes; the two new codes are steps of the
    # command route. Nothing but 500/503 is outside both orders.
    server_side = {"internal_error", "dependency_unavailable"}
    assert all_codes - listed == server_side | {"version_conflict", "invalid_transition"}
    on_command_route = {getattr(x, "value", x) for c in rc.COMMAND_CHECK_ORDER for x in c.codes}
    assert all_codes - (listed | on_command_route) == server_side
    assert len(steps) == len(set(steps))


# --- paused_budget (Q-70 (Q-8)) -------------------------------------------------------
def test_ct029_paused_budget_status_and_transitions() -> None:
    """CT-029 (Q-70 (Q-8)): paused_budget exists; entered only from planning/running; leaves only to
    planning/running/cancelled; never to completed; not terminal; not initial."""
    S = rc.GoalStatus
    assert S("paused_budget") is S.PAUSED_BUDGET
    assert S.PAUSED_BUDGET not in rc.TERMINAL_GOAL_STATUSES
    assert rc.INITIAL_GOAL_STATUS == S.ACCEPTED
    assert set(rc.GOAL_TRANSITIONS) == set(S), "every status has a transition row"
    assert rc.GOAL_TRANSITIONS[S.PAUSED_BUDGET] == {S.PLANNING, S.RUNNING, S.CANCELLED}
    into = {src for src, dsts in rc.GOAL_TRANSITIONS.items() if S.PAUSED_BUDGET in dsts}
    assert into == {S.PLANNING, S.RUNNING}
    assert rc.can_transition("planning", "paused_budget") and rc.can_transition("running", "paused_budget")
    for dst in ("planning", "running", "cancelled"):
        assert rc.can_transition("paused_budget", dst), dst
    for dst in ("completed", "failed", "paused", "blocked", "awaiting_approval", "accepted", "paused_budget"):
        assert not rc.can_transition("paused_budget", dst), dst
    for src in ("accepted", "awaiting_approval", "paused", "blocked", "completed", "failed", "cancelled"):
        assert not rc.can_transition(src, "paused_budget"), src
    assert not rc.can_transition("paused_budget", "PAUSED_BUDGET") and not rc.can_transition(None, "running")


def test_ct030_spend_cap_constants() -> None:
    """CT-030 (Q-70 (Q-8)): hard caps in integer paise under the D-22 money rule."""
    assert rc.SPEND_CAP_PER_GOAL_MINOR == 50_000
    assert rc.SPEND_CAP_PER_TENANT_DAY_MINOR == 200_000
    assert rc.SPEND_CAP_GLOBAL_MONTH_MINOR == 2_500_000
    assert rc.SPEND_CAP_CURRENCY == "INR"
    for v in (rc.SPEND_CAP_PER_GOAL_MINOR, rc.SPEND_CAP_PER_TENANT_DAY_MINOR, rc.SPEND_CAP_GLOBAL_MONTH_MINOR):
        assert type(v) is int and 0 <= v <= rc.MAX_SAFE_INTEGER


# --- step 8 lists every field error (Q-71 (Q-9), N3/N4 at contract level) ------------
def test_ct031_validation_lists_all_field_errors() -> None:
    """CT-031 (Q-71 (Q-9) step 8, HTTP_ERRORS N3): every field error is listed in details."""
    body = valid_goal_body("contract")
    body["tenant_id"] = str(uuid.uuid4())
    body["success"]["qualified_accounts"] = -1
    body["execution"]["currency"] = "USD"
    with pytest.raises(ValidationError) as exc:
        rc.GoalCreateV1.model_validate(body)
    details = rc.safe_validation_details(exc.value)
    locs = [tuple(d["loc"]) for d in details]
    assert len(details) >= 3, details
    assert ("body", "tenant_id") in locs
    assert ("body", "success", "qualified_accounts") in locs
    assert ("body", "execution", "currency") in locs
    assert rc.error_code_for_validation(exc.value) == "validation_failed"


def test_ct031b_unsupported_goal_type_wins_and_all_errors_listed() -> None:
    """CT-031b (D-14, HTTP_ERRORS N4): unsupported_goal_type wins within step 8; both errors listed."""
    body = valid_goal_body("contract")
    body["goal_type"] = "arrange_meetings"
    body["intent"] = ""
    with pytest.raises(ValidationError) as exc:
        rc.GoalCreateV1.model_validate(body)
    assert rc.error_code_for_validation(exc.value) == "unsupported_goal_type"
    locs = [tuple(d["loc"]) for d in rc.safe_validation_details(exc.value)]
    assert ("body", "goal_type") in locs and ("body", "intent") in locs, locs


# --- paused_budget exits (Q-86 (Q-12), 0.3.1) ---------------------------------------------------
def _aware(days: float = 0.0, seconds: float = 0.0):
    from datetime import UTC, datetime, timedelta

    return datetime(2026, 12, 1, 6, 0, tzinfo=UTC) + timedelta(days=days, seconds=seconds)


def test_ct032_resume_target_is_persisted_previous_state_only() -> None:
    """CT-032 (Q-86 (Q-12)): resume_target returns planning/running unchanged; anything else raises."""
    S = rc.GoalStatus
    assert rc.PAUSED_BUDGET_RESUMABLE_STATES == {S.PLANNING, S.RUNNING}
    assert rc.resume_target("planning") is S.PLANNING
    assert rc.resume_target(S.RUNNING) is S.RUNNING
    for bad in ("accepted", "paused", "paused_budget", "blocked", "awaiting_approval", "completed",
                "cancelled", "failed", "PLANNING", "Running", "", None, 1, b"running"):
        with pytest.raises(ValueError):
            rc.resume_target(bad)


def test_ct033_can_exit_paused_budget_matrix() -> None:
    """CT-033 (Q-86 (Q-12) as amended by §8.5; 0.3.2): human resumes only to the persisted phase and only while the
    auto-cancel is NOT due (SR-17: once due, cancel only); human cancel always; system only cancels and only
    once due; agent never exits; unknown actors/targets deny; invalid previous state -> resume refused but
    cancel still allowed; naive datetimes raise. ``db_now`` is keyword-only."""
    from datetime import timedelta

    assert rc.PAUSED_BUDGET_AUTO_CANCEL_AFTER == timedelta(days=7)
    t0 = _aware()
    early, due = _aware(days=6, seconds=86_399), _aware(days=7)

    def ok(prev, dst, actor, db_now):
        return rc.can_exit_paused_budget(prev, dst, actor_type=actor, entered_at=t0, db_now=db_now)

    for prev in ("planning", "running"):
        other = "running" if prev == "planning" else "planning"
        assert ok(prev, prev, "human", early) is True
        assert ok(prev, prev, "human", due) is False, "SR-17: resume refused once the auto-cancel is due"
        for db_now in (early, due):
            assert ok(prev, "cancelled", "human", db_now) is True
            assert ok(prev, other, "human", db_now) is False, "resume to the other phase"
            assert ok(prev, prev, "system", db_now) is False, "no auto-resume"
            assert ok(prev, prev, "agent", db_now) is False
            assert ok(prev, "cancelled", "agent", db_now) is False
            for dst in ("completed", "failed", "paused", "blocked", "awaiting_approval", "accepted",
                        "paused_budget", "CANCELLED", "nope"):
                assert ok(prev, dst, "human", db_now) is False, dst
        assert ok(prev, "cancelled", "system", early) is False
        assert ok(prev, "cancelled", "system", due) is True
        for actor in ("Human", "HUMAN", "System", "", "owner", None):
            assert ok(prev, "cancelled", actor, due) is False, actor
    for prev in ("accepted", "paused", "blocked", "paused_budget", "Planning", None):
        # §8.5: an invalid stored previous state refuses resume but still allows cancel
        assert ok(prev, "planning", "human", early) is False, prev
        assert ok(prev, "running", "human", early) is False, prev
        assert ok(prev, "cancelled", "human", early) is True, prev
        assert ok(prev, "cancelled", "human", due) is True, prev
        assert ok(prev, "cancelled", "system", early) is False, prev
        assert ok(prev, "cancelled", "system", due) is True, prev
        assert ok(prev, "cancelled", "agent", due) is False, prev
    from datetime import datetime

    naive = datetime(2026, 12, 1, 6, 0)
    with pytest.raises(ValueError):
        rc.can_exit_paused_budget("planning", "cancelled", actor_type="human", entered_at=naive, db_now=due)
    with pytest.raises(ValueError):
        rc.can_exit_paused_budget("planning", "cancelled", actor_type="human", entered_at=t0, db_now=naive)
    with pytest.raises(TypeError):  # the 0.3.1 keyword is gone: callers must name the DB clock
        rc.can_exit_paused_budget("planning", "cancelled", actor_type="human", entered_at=t0, now=due)


def test_ct033b_paused_budget_auto_cancel_due() -> None:
    """CT-033b (Q-86 (Q-12), §8.5): due iff elapsed >= 7 x 24 h on UTC instants; a clock behind entered_at is never
    due; ``db_now`` is keyword-only (positional or ``now=`` -> TypeError)."""
    from datetime import datetime, timedelta, timezone

    t0 = _aware()
    assert rc.paused_budget_auto_cancel_due(t0, db_now=_aware(days=7)) is True
    assert rc.paused_budget_auto_cancel_due(t0, db_now=_aware(days=7, seconds=-0.001)) is False
    assert rc.paused_budget_auto_cancel_due(t0, db_now=_aware(days=-1)) is False
    ist = timezone(timedelta(hours=5, minutes=30))
    assert rc.paused_budget_auto_cancel_due(t0, db_now=_aware(days=7).astimezone(ist)) is True
    with pytest.raises(ValueError):
        rc.paused_budget_auto_cancel_due(datetime(2026, 12, 1), db_now=_aware(days=8))
    with pytest.raises(TypeError):
        rc.paused_budget_auto_cancel_due(t0, _aware(days=8))  # type: ignore[misc]
    with pytest.raises(TypeError):
        rc.paused_budget_auto_cancel_due(t0, now=_aware(days=8))  # type: ignore[call-arg]


# --- paused_budget exits, contracts v0.3.2 (S01-ratified §8.5: Q-86 (Q-12) details, SR-17, tzdata) ----------
_PREV_VALID = ("planning", "running")
_PREV_INVALID = ("accepted", "paused", "blocked", "paused_budget", "completed", "Planning", "RUNNING", "", "nope", None)
_ACTORS = ("human", "system", "agent", "Human", "", None, "owner")
_TARGETS = ("planning", "running", "cancelled", "completed", "failed", "paused", "blocked", "awaiting_approval",
            "accepted", "paused_budget", "CANCELLED", "nope")


def _decide(prev, dst, actor, db_now, entered_at=None):
    return rc.decide_paused_budget_exit(prev, dst, actor_type=actor, entered_at=entered_at or _aware(), db_now=db_now)


def test_ct037_decision_object_has_no_truth_value_and_is_consistent() -> None:
    """CT-037 (0.3.2): ``decide_paused_budget_exit`` returns ``PausedBudgetExitDecision(allowed, reason,
    alert)``; ``bool(decision)`` raises TypeError (``if decision:`` can never be read as "allowed");
    ``allowed`` is a real bool and agrees with ``can_exit_paused_budget`` for every input."""
    d = _decide("planning", "planning", "human", _aware(days=1))
    assert isinstance(d, rc.PausedBudgetExitDecision)
    assert d.allowed is True and d.reason == rc.PausedBudgetExitReason.HUMAN_RESUME and d.alert is None
    with pytest.raises(TypeError):
        bool(d)
    with pytest.raises(TypeError):
        if d:  # noqa: SIM108
            pass
    for days in (1, 7, 30):
        for prev in (*_PREV_VALID, *_PREV_INVALID):
            for actor in _ACTORS:
                for dst in _TARGETS:
                    dec = _decide(prev, dst, actor, _aware(days=days))
                    assert type(dec.allowed) is bool
                    assert dec.allowed is rc.can_exit_paused_budget(
                        prev, dst, actor_type=actor, entered_at=_aware(), db_now=_aware(days=days)
                    ), (prev, dst, actor, days)
    with pytest.raises((TypeError, ValueError)):
        rc.PausedBudgetExitDecision(allowed=True, reason=rc.PausedBudgetExitReason.AUTO_CANCEL_DUE)
    with pytest.raises(TypeError):
        rc.PausedBudgetExitDecision(allowed=1, reason=rc.PausedBudgetExitReason.HUMAN_CANCEL)  # type: ignore[arg-type]


def test_ct037b_never_permanently_stuck_invariant() -> None:
    """CT-037b (§8.5 Q-86 (Q-12) details: "a goal can never be permanently stuck in paused_budget"): for EVERY
    stored previous state (valid, invalid, None, garbage) and every elapsed time, a human cancel is allowed;
    once the auto-cancel is due, the system cancel is allowed too. So an exit always exists."""
    R = rc.PausedBudgetExitReason
    for prev in (*_PREV_VALID, *_PREV_INVALID, 0, b"running"):
        for days, seconds in ((0, 0), (3, 0), (6, 86_399), (7, 0), (7, 1), (365, 0)):
            db_now = _aware(days=days, seconds=seconds)
            human = _decide(prev, "cancelled", "human", db_now)
            assert human.allowed is True and human.reason == R.HUMAN_CANCEL, (prev, days)
            system = _decide(prev, "cancelled", "system", db_now)
            if (days, seconds) >= (7, 0):
                assert system.allowed is True and system.reason == R.SYSTEM_AUTO_CANCEL, (prev, days)
            else:
                assert system.allowed is False and system.reason == R.AUTO_CANCEL_NOT_DUE, (prev, days)
            assert any(_decide(prev, dst, actor, db_now).allowed for dst in _TARGETS for actor in _ACTORS)


@pytest.mark.parametrize("prev", _PREV_INVALID)
def test_ct037c_invalid_previous_state_cancel_allowed_with_alert(prev) -> None:
    """CT-037c (§8.5 "Changed"): an invalid stored previous state -> resume refused
    (``INVALID_PREVIOUS_STATE``), cancel allowed (human any time; system once due), and EVERY decision,
    allowed or not and for every actor, carries ``alert=INVALID_PREVIOUS_STATE``. A valid one never alerts."""
    R, A = rc.PausedBudgetExitReason, rc.PausedBudgetAlert
    early, due = _aware(days=1), _aware(days=8)
    for dst in ("planning", "running"):
        d = _decide(prev, dst, "human", early)
        assert d.allowed is False and d.reason == R.INVALID_PREVIOUS_STATE and d.alert == A.INVALID_PREVIOUS_STATE
    d = _decide(prev, "cancelled", "human", early)
    assert d.allowed is True and d.reason == R.HUMAN_CANCEL and d.alert == A.INVALID_PREVIOUS_STATE
    d = _decide(prev, "cancelled", "system", due)
    assert d.allowed is True and d.reason == R.SYSTEM_AUTO_CANCEL and d.alert == A.INVALID_PREVIOUS_STATE
    for actor in _ACTORS:
        for dst in _TARGETS:
            assert _decide(prev, dst, actor, early).alert == A.INVALID_PREVIOUS_STATE, (actor, dst)
    for ok_prev in _PREV_VALID:
        for actor in _ACTORS:
            for dst in _TARGETS:
                assert _decide(ok_prev, dst, actor, early).alert is None


def test_ct037d_cancel_only_once_due() -> None:
    """CT-037d (§8.5 SR-17): once the 7-day auto-cancel is due, a human resume is refused
    (``AUTO_CANCEL_DUE``) and cancel is the only exit; one microsecond before, the resume is allowed."""
    R = rc.PausedBudgetExitReason
    t0 = _aware()
    just_before = _aware(days=7, seconds=-0.000001)
    for prev in _PREV_VALID:
        assert _decide(prev, prev, "human", just_before, t0).allowed is True
        for db_now in (_aware(days=7), _aware(days=7, seconds=1), _aware(days=30)):
            d = _decide(prev, prev, "human", db_now, t0)
            assert d.allowed is False and d.reason == R.AUTO_CANCEL_DUE, db_now
            allowed = {(dst, actor) for dst in _TARGETS for actor in _ACTORS if _decide(prev, dst, actor, db_now, t0).allowed}
            assert allowed == {("cancelled", "human"), ("cancelled", "system")}, allowed


def test_ct037e_due_is_judged_on_db_now_only() -> None:
    """CT-037e (§8.5 SR-17: "due" is judged on database time, never the caller's clock): ``db_now`` is a
    required keyword-only parameter of every paused_budget time function, no other clock parameter exists,
    and the result follows ``db_now`` alone: a db_now far in the past or future gives the answer for THAT
    instant, whatever the host clock says."""
    import inspect
    from datetime import UTC, datetime, timedelta

    for fn in (rc.paused_budget_auto_cancel_due, rc.decide_paused_budget_exit, rc.can_exit_paused_budget):
        params = inspect.signature(fn).parameters
        assert "db_now" in params and params["db_now"].kind is inspect.Parameter.KEYWORD_ONLY, fn.__name__
        assert params["db_now"].default is inspect.Parameter.empty, f"{fn.__name__}: db_now must be required"
        assert not ({"now", "now_utc", "clock", "current_time"} & set(params)), fn.__name__
    past0 = datetime(2001, 1, 1, tzinfo=UTC)
    future0 = datetime(2999, 1, 1, tzinfo=UTC)
    assert rc.paused_budget_auto_cancel_due(past0, db_now=past0 + timedelta(days=7)) is True  # host clock: 2026+
    assert rc.paused_budget_auto_cancel_due(future0, db_now=future0 + timedelta(days=6)) is False  # host: far earlier
    assert _decide("planning", "planning", "human", future0 + timedelta(days=6), future0).allowed is True
    assert _decide("planning", "planning", "human", past0 + timedelta(days=7), past0).allowed is False


def test_ct037f_new_york_dst_regression() -> None:
    """CT-037f (SR-16 regression, §8.5 "7 x 24 h measured in UTC"): both datetimes in America/New_York (one
    shared tzinfo, so naive Python arithmetic would subtract WALL-CLOCK time). Autumn: entered 2026-10-25
    02:00 EDT, db_now 2026-11-01 01:30 EST (after fall-back): true elapsed 7 d 0 h 30 m -> due (wall clock
    says 6 d 23 h 30 m). Spring: entered 2026-03-02 02:30 EST, db_now 2026-03-09 02:45 EDT: true elapsed
    6 d 23 h 15 m -> NOT due (wall clock says 7 d 0 h 15 m)."""
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    ny = ZoneInfo("America/New_York")
    a0 = datetime(2026, 10, 25, 2, 0, tzinfo=ny)
    a1 = datetime(2026, 11, 1, 1, 30, fold=1, tzinfo=ny)  # second 01:30, EST
    assert (a1.astimezone(UTC) - a0.astimezone(UTC)).total_seconds() == 7 * 86_400 + 1_800  # fixture sanity
    assert (a1 - a0).total_seconds() < 7 * 86_400  # the wall-clock trap is real
    assert rc.paused_budget_auto_cancel_due(a0, db_now=a1) is True
    assert _decide("running", "running", "human", a1, a0).allowed is False
    assert _decide("running", "cancelled", "system", a1, a0).allowed is True
    s0 = datetime(2026, 3, 2, 2, 30, tzinfo=ny)
    s1 = datetime(2026, 3, 9, 2, 45, tzinfo=ny)
    assert s1.utcoffset() != s0.utcoffset()  # DST started in between
    assert (s1.astimezone(UTC) - s0.astimezone(UTC)).total_seconds() == 7 * 86_400 - 2_700
    assert (s1 - s0).total_seconds() > 7 * 86_400
    assert rc.paused_budget_auto_cancel_due(s0, db_now=s1) is False
    assert _decide("planning", "planning", "human", s1, s0).allowed is True
    assert _decide("planning", "cancelled", "system", s1, s0).allowed is False


def test_ct038_spend_window_zone_loads_from_pinned_tzdata() -> None:
    """CT-038 (§8.5 "tzdata"): ``load_spend_window_zone()`` defaults to ``Asia/Kolkata`` and loads from the
    pinned ``tzdata`` package (2026.6), not from the host tz database: it still loads with the host search
    path pointed at an empty directory."""
    import importlib.metadata
    import tempfile
    import zoneinfo

    assert importlib.metadata.version("tzdata") == "2026.6"
    assert rc.SPEND_WINDOW_TZ == "Asia/Kolkata"
    z = rc.load_spend_window_zone()
    assert z.key == "Asia/Kolkata"
    from datetime import UTC, datetime

    assert datetime(2026, 12, 12, 0, 0, tzinfo=UTC).astimezone(z).utcoffset().total_seconds() == 5.5 * 3600
    saved = zoneinfo.TZPATH
    with tempfile.TemporaryDirectory() as empty:
        try:
            zoneinfo.reset_tzpath(to=[empty])
            assert rc.load_spend_window_zone("Pacific/Chatham").key == "Pacific/Chatham"
        finally:
            zoneinfo.reset_tzpath(to=saved)


@pytest.mark.parametrize(
    "name,reason",
    [
        ("localtime", "host_dependent"), ("LOCALTIME", "host_dependent"), ("posixrules", "host_dependent"),
        ("Factory", "host_dependent"), ("posix/Asia/Kolkata", "host_dependent"), ("right/UTC", "host_dependent"),
        ("", "not_a_zone_name"), ("/etc/localtime", "not_a_zone_name"), ("../etc/passwd", "not_a_zone_name"),
        (" Asia/Kolkata", "not_a_zone_name"), ("Asia/Kolkata ", "not_a_zone_name"), (None, "not_a_zone_name"),
        (b"Asia/Kolkata", "not_a_zone_name"), ("Not/AZone", "unknown_zone"), ("asia/kolkata", "unknown_zone"),
    ],
)
def test_ct038b_spend_window_zone_refusals(name, reason) -> None:
    """CT-038b (§8.5 "tzdata", Q-87 (Q-13)): unknown, host-dependent (``localtime`` ...), malformed or empty zone
    names raise ``SpendWindowZoneError`` (a ValueError) with a ``reason``; the message never echoes the value."""
    with pytest.raises(rc.SpendWindowZoneError) as ei:
        rc.load_spend_window_zone(name)
    assert isinstance(ei.value, ValueError)
    assert ei.value.reason == reason and ei.value.reason == rc.SpendWindowZoneErrorReason(reason)
    if isinstance(name, str) and len(name.strip()) >= 4:
        assert name.strip() not in str(ei.value)


# --- spend caps: Q-85 (Q-11) remaining budget / reservation, Q-87 (Q-13) calendar windows -------------------
_BAD_AMOUNTS = [(True, TypeError), (1.0, TypeError), ("1", TypeError), (None, TypeError),
                (-1, ValueError), (2**53, ValueError)]


def test_ct034_remaining_budget_is_lowest_of_three() -> None:
    """CT-034 (Q-85 (Q-11)): remaining_budget_minor = min(goal, tenant-day, global-month); D-22 money rule."""
    assert rc.remaining_budget_minor(50_000, 200_000, 2_500_000) == 50_000
    assert rc.remaining_budget_minor(50_000, 10, 2_500_000) == 10
    assert rc.remaining_budget_minor(50_000, 200_000, 0) == 0
    assert rc.remaining_budget_minor(2**53 - 1, 2**53 - 1, 2**53 - 1) == 2**53 - 1
    for bad, exc in _BAD_AMOUNTS:
        for pos in range(3):
            args = [1, 1, 1]
            args[pos] = bad
            with pytest.raises(exc):
                rc.remaining_budget_minor(*args)
    assert rc.window_remaining_minor(200_000, 150_000) == 50_000
    assert rc.window_remaining_minor(200_000, 250_000) == 0, "never negative after reconciliation"
    with pytest.raises(TypeError):
        rc.window_remaining_minor(200_000, 1.5)


def test_ct034b_reservation_allowed_never_clamps() -> None:
    """CT-034b (Q-85 (Q-11), Q-95 (Q-11a)): estimate <= remaining is allowed, above is refused (no clamping);
    an estimate < 1 paisa raises (an exhausted cap never passes)."""
    assert rc.reservation_allowed(1, 1) is True
    assert rc.reservation_allowed(10, 10) is True
    assert rc.reservation_allowed(11, 10) is False
    assert rc.reservation_allowed(1, 0) is False
    with pytest.raises(ValueError):
        rc.reservation_allowed(0, 0)
    with pytest.raises(ValueError):
        rc.reservation_allowed(0, 100)
    for bad, exc in _BAD_AMOUNTS:
        with pytest.raises(exc):
            rc.reservation_allowed(bad, 100)
        with pytest.raises(exc):
            rc.reservation_allowed(1, bad)


def test_ct035_calendar_windows_ist() -> None:
    """CT-035 (Q-87 (Q-13)): calendar windows in Asia/Kolkata (UTC+05:30): the day resets at IST midnight
    (18:30 UTC), the month on the 1st at IST midnight; at exactly midnight the new window has started."""
    from datetime import UTC, datetime

    assert rc.SPEND_WINDOW_TZ == "Asia/Kolkata"
    tz = rc.SPEND_WINDOW_TZ
    now = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)  # 15:30 IST on 12 Dec
    assert rc.window_start_utc(now, tz, "day") == datetime(2026, 12, 11, 18, 30, tzinfo=UTC)
    assert rc.window_reset_utc(now, tz, "day") == datetime(2026, 12, 12, 18, 30, tzinfo=UTC)
    assert rc.window_start_utc(now, tz, "month") == datetime(2026, 11, 30, 18, 30, tzinfo=UTC)
    assert rc.window_reset_utc(now, tz, "month") == datetime(2026, 12, 31, 18, 30, tzinfo=UTC)
    late = datetime(2026, 12, 12, 19, 0, tzinfo=UTC)  # 00:30 IST on 13 Dec: next local day already
    assert rc.window_start_utc(late, tz, rc.SpendWindow.DAY) == datetime(2026, 12, 12, 18, 30, tzinfo=UTC)
    midnight = datetime(2026, 12, 12, 18, 30, tzinfo=UTC)
    assert rc.window_start_utc(midnight, tz, "day") == midnight
    assert rc.window_reset_utc(midnight, tz, "day") == datetime(2026, 12, 13, 18, 30, tzinfo=UTC)
    dec31 = datetime(2026, 12, 31, 20, 0, tzinfo=UTC)  # 01:30 IST on 1 Jan 2027
    assert rc.window_reset_utc(dec31, tz, "month") == datetime(2027, 1, 31, 18, 30, tzinfo=UTC)


def test_ct036_retry_after_seconds_rounds_up_and_is_positive() -> None:
    """CT-036 (Q-87 (Q-13)): Retry-After = whole seconds to the reset, rounded up, >= 1."""
    from datetime import UTC, datetime

    tz = "Asia/Kolkata"
    assert rc.retry_after_seconds(datetime(2026, 12, 12, 18, 29, 59, tzinfo=UTC), tz, "day") == 1
    assert rc.retry_after_seconds(datetime(2026, 12, 12, 18, 29, 59, 1, tzinfo=UTC), tz, "day") == 1
    assert rc.retry_after_seconds(datetime(2026, 12, 12, 18, 29, 58, 500_000, tzinfo=UTC), tz, "day") == 2
    assert rc.retry_after_seconds(datetime(2026, 12, 12, 18, 30, tzinfo=UTC), tz, "day") == 86_400
    assert rc.retry_after_seconds(datetime(2026, 12, 12, 10, 0, tzinfo=UTC), tz, "day") == 8 * 3600 + 30 * 60
    v = rc.retry_after_seconds(datetime(2026, 12, 12, 10, 0, tzinfo=UTC), tz, "month")
    assert type(v) is int and v == (datetime(2026, 12, 31, 18, 30, tzinfo=UTC)
                                    - datetime(2026, 12, 12, 10, 0, tzinfo=UTC)).total_seconds()


@pytest.mark.parametrize(
    "now,tz,period",
    [
        ("naive", "Asia/Kolkata", "day"),
        ("ist", "Asia/Kolkata", "day"),
        ("utc", "localtime", "day"),
        ("utc", "Not/AZone", "day"),
        ("utc", "", "day"),
        ("utc", None, "day"),
        ("utc", "Asia/Kolkata", "week"),
        ("utc", "Asia/Kolkata", "DAY"),
        ("utc", "Asia/Kolkata", None),
    ],
)
def test_ct036b_window_inputs_fail_closed(now: str, tz, period) -> None:
    """CT-036b (Q-87 (Q-13)): naive or non-UTC now_utc, a non-IANA tz (incl. ``localtime``) or an unknown
    period raises ValueError in every window function (callers treat it as a refused reservation)."""
    from datetime import UTC, datetime, timedelta, timezone

    instants = {
        "naive": datetime(2026, 12, 12, 10, 0),
        "ist": datetime(2026, 12, 12, 15, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))),
        "utc": datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
    }
    for fn in (rc.window_start_utc, rc.window_reset_utc, rc.retry_after_seconds):
        with pytest.raises(ValueError):
            fn(instants[now], tz, period)
