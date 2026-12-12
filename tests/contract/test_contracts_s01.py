"""CT-001..CT-020: independent contract tests for ``revenueos_contracts``.

Written by QA against the S00 shared conventions, not against the package's own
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
def test_ct017_error_codes_match_conventions() -> None:
    values = {getattr(c, "value", c) for c in rc.ErrorCode}
    assert {"unauthenticated", "forbidden", "not_found", "idempotency_conflict", "validation_failed"} <= values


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
def test_ct019_goal_accepted_matches_blueprint_example() -> None:
    m = rc.GoalAcceptedV1.model_validate(
        {
            "goal_id": str(uuid.uuid4()),
            "status": "accepted",
            "outbound_enabled": False,
            "next": "Planning with approved research tools",
            "event_id": str(uuid.uuid4()),
        }
    )
    assert m.model_dump(mode="json")["outbound_enabled"] is False


def test_ct020_goal_read_exposes_no_tenant_id() -> None:
    """CT-020: read model has goal_id + status and no tenant_id field (cross-tenant metadata hygiene)."""
    fields = set(rc.GoalReadV1.model_fields)
    assert "status" in fields
    assert "goal_id" in fields or "id" in fields
    assert "tenant_id" not in fields


# --- event envelope -------------------------------------------------------
# ENVELOPE: shape follows the S00 domain contract (packages/contracts v0.1.0):
# nested aggregate/actor objects, occurred_at in UTC. Blueprint §9.3 uses flat
# aggregate_id/actor_type/occurred_at_utc; that difference is an open item in
# docs/evidence/S01_TEST_PLAN.md §10 and only affects this helper.
def _envelope(**overrides) -> dict:
    goal_id = str(uuid.uuid4())
    env = {
        "event_id": str(uuid.uuid4()),
        "event_type": "goal.created",
        "event_version": 1,
        "tenant_id": str(uuid.uuid4()),
        "aggregate": {"type": "goal", "id": goal_id},
        "actor": {"type": "human", "id": "synthetic-principal-a"},
        "correlation_id": str(uuid.uuid4()),
        "causation_id": None,
        "occurred_at": "2026-12-12T00:00:00Z",
        "trace_id": "trace-1",
        "payload": {"goal_id": goal_id, "goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0"},
    }
    env.update(overrides)
    return env


def test_ct021_goal_created_envelope_validates_and_requires_tenant() -> None:
    rc.EventEnvelopeV1.model_validate(_envelope())
    bad = _envelope()
    del bad["tenant_id"]
    with pytest.raises(ValidationError):
        rc.EventEnvelopeV1.model_validate(bad)


@pytest.mark.parametrize(
    "override",
    [
        {"event_type": "goal.teleported"},
        {"unexpected": True},
        {"tenant_id": "not-a-uuid"},
    ],
    ids=["unregistered-type", "extra-field", "bad-tenant"],
)
def test_ct022_envelope_rejects_unknown_or_malformed(override: dict) -> None:
    with pytest.raises(ValidationError):
        rc.EventEnvelopeV1.model_validate(_envelope(**override))


def test_ct023_goal_created_payload_carries_no_free_text_intent() -> None:
    """CT-023: goal.created must not duplicate the free-text intent (blueprint §9.3 data minimisation)."""
    env = _envelope()
    env["payload"] = dict(env["payload"], intent="Contact jane@example.com about pricing")
    with pytest.raises(ValidationError):
        rc.EventEnvelopeV1.model_validate(env)
