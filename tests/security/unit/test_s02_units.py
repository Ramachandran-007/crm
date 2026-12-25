"""S02-SEC-24, the unit half of S02-SEC-26 and the order of S02-SEC-40: documented constants and functions, called directly."""

from __future__ import annotations

import pytest

from revenueos_testlib import report_blocked

pytestmark = [pytest.mark.security]

# Contract section 1.3 (E1 body), copied from the document and not from the package.
E1 = {"command": "pause", "expected_row_version": 1, "reason_code": "operator_request"}
ROUTE = "/v1/goals/{goal_id}/commands"
VECTORS = {
    "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01": "e28fe21632aff3778436321e27308335c01af1db998ee2a5ece6b452d0d93527",
    "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a99": "60529740d89dd793073c27623ccea6d209a713d9e0cbf4475f46acd0973d3372",
}


def _contracts():
    try:
        import revenueos_contracts as rc
    except ImportError:
        report_blocked("revenueos_contracts is not installed in the test environment")
    return rc


@pytest.mark.S02_SEC_24
def test_every_role_is_human_or_agent() -> None:
    """S02-SEC-24 (D-47, NEG-67): the real map is classified; a test copy with one new role is not, by name."""
    try:
        from revenueos_api import capabilities as c
    except ImportError:
        report_blocked("revenueos_api is not installed in the test environment")
    assert c.role_classification_problems(c.ROLE_CAPABILITIES) == []
    assert c.HUMAN_ROLES == {"business_owner", "enterprise_supervisor", "security_compliance", "platform_sre"}
    assert c.AGENT_ROLES == {"agent"} and not c.HUMAN_ROLES & c.AGENT_ROLES
    copy = {**c.ROLE_CAPABILITIES, "regional_manager": frozenset({c.GOAL_READ})}
    assert c.role_classification_problems(copy) == ["regional_manager"]


@pytest.mark.S02_SEC_26
@pytest.mark.parametrize("spell", [str, str.upper], ids=["lower", "upper"])
@pytest.mark.parametrize("goal_id", VECTORS)
def test_fingerprint_binds_the_goal(goal_id, spell) -> None:
    """S02-SEC-26 (D-44, SR-72 rules 1 and 3, NEG-56): both spellings give the contract's vector."""
    rc = _contracts()
    assert rc.request_fingerprint("POST", ROUTE, E1, path={"goal_id": spell(goal_id)}) == VECTORS[goal_id]


@pytest.mark.S02_SEC_26
@pytest.mark.parametrize(
    ("route", "path"),
    [(ROUTE, None), (ROUTE, {}), (ROUTE, {"id": next(iter(VECTORS))}), (ROUTE, {"goal_id": next(iter(VECTORS)), "x": "y"}),
     ("/v1/goals", {"goal_id": next(iter(VECTORS))})],
    ids=["missing", "empty", "misnamed", "extra", "no-parameter-route"],
)
def test_fingerprint_refuses_a_wrong_path_member(route, path) -> None:
    """S02-SEC-26 (SR-72 rule 1): a call site that forgets the goal can never produce the goal-independent value."""
    rc = _contracts()
    with pytest.raises(ValueError):
        rc.request_fingerprint("POST", route, E1, path=path) if path is not None else rc.request_fingerprint("POST", route, E1)


# Computed with the ratified S01 package (contracts 0.3.2, commit 4b242b7), not with the package under test. If one of these
# changes, every key stored before S02 answers 409 instead of its replay.
S01_VECTORS = {
    "de9450d7263b79ed6caa8b55d90b17c6cb7597ffde4e58a3b5acbeab51a16696": {
        "goal_type": "generate_qualified_opportunities",
        "intent": "Synthetic: r\u00e9union with 3 \"example\" leads \u2013 \u6771\u4eac \U0001f600\nline two",
        "budget": {"currency": "EUR", "limit_minor": 9007199254740991}, "deadline": "2030-01-31T12:00:00Z",
        "flags": [True, False, None, 0, -5], "\u20ac": 1, "a": {"b": [], "A": {}},
    },
    "775a762f819f028798007108d1641d7c8c6e5ef91fc56e5870c1733d2f98e381": {},
}


@pytest.mark.S02_SEC_26
@pytest.mark.parametrize("digest", S01_VECTORS, ids=lambda d: d[:8])
def test_s01_fingerprints_are_still_the_ratified_ones(digest) -> None:
    """S02-SEC-26 (SR-72 rule 2, D-44): the route without a parameter keeps its S01 value, byte for byte."""
    assert _contracts().request_fingerprint("POST", "/v1/goals", S01_VECTORS[digest]) == digest


# The ten ratified steps (Q-71, Q-96), then contract section 4.2: both written out by hand.
S01_ORDER = [
    ("route", 404, {"not_found"}), ("method", 405, {"method_not_allowed"}), ("body_size", 413, {"payload_too_large"}),
    ("content_type", 415, {"unsupported_media_type"}), ("authn", 401, {"unauthenticated"}),
    ("tenant_status_and_capability", 403, {"forbidden"}), ("rate_and_spend", 429, {"rate_limited", "spend_cap_reached"}),
    ("parse_canonical", 422, {"validation_failed"}), ("idempotency", 409, {"idempotency_key_conflict"}),
    ("validation", 422, {"validation_failed", "unsupported_goal_type"}),
]
INSERTED = {  # new step -> the step it follows
    ("command_authorization", 403, "forbidden"): "parse_canonical", ("resource", 404, "not_found"): "validation",
    ("row_version", 409, "version_conflict"): "resource", ("transition", 409, "invalid_transition"): "row_version",
}


@pytest.mark.S02_SEC_40
def test_command_order_is_the_ratified_order_with_four_steps_inserted() -> None:
    """S02-SEC-40, contract part (D-43): S01 keeps its order; the command route adds four steps, and leaves out only what is
    for new goals. Every code has a step, except the two that can come from any step."""
    rc = _contracts()

    def plain(order) -> list:
        return [(c.step, c.http_status, {getattr(x, "value", x) for x in c.codes}) for c in order]

    want = [(step, http, codes - {"spend_cap_reached", "unsupported_goal_type"}) for step, http, codes in S01_ORDER]
    for (step, http, code), after in INSERTED.items():
        want.insert(next(i for i, w in enumerate(want) if w[0] == after) + 1, (step, http, {code}))
    assert plain(rc.ERROR_CHECK_ORDER) == S01_ORDER
    assert plain(rc.COMMAND_CHECK_ORDER) == want and len(want) == 14
    listed = {code for _, _, codes in (*S01_ORDER, *want) for code in codes}
    assert {c.value for c in rc.ErrorCode} - listed == {"internal_error", "dependency_unavailable"}
    assert len(rc.ErrorCode) == 15
