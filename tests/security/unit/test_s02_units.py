"""S02-SEC-24 and the unit half of S02-SEC-26: documented constants and functions, called directly."""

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
