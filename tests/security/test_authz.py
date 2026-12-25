"""S01-SEC-65 (SEC-026, A-05 server side): capability matrix (CAPABILITY_POLICY §4.1; Q-71 (Q-9) step 4).

T_A tokens with roles = each of business_owner, enterprise_supervisor, security_compliance,
platform_sre, agent, [], ["superadmin"]. POST G0: 202 for business_owner / enterprise_supervisor;
403 forbidden + NOWRITE otherwise. GET g_A: 200 for business_owner / enterprise_supervisor /
security_compliance; 403 otherwise.
"""

from __future__ import annotations

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, valid_goal_body

from ._rows import new_marker

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.S01_SEC_65,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]

ROLES = {
    "business_owner": (["business_owner"], True, True),
    "enterprise_supervisor": (["enterprise_supervisor"], True, True),
    "security_compliance": (["security_compliance"], False, True),
    "platform_sre": (["platform_sre"], False, False),
    "agent": (["agent"], False, False),
    "no-roles": ([], False, False),
    "superadmin": (["superadmin"], False, False),
}


@pytest.mark.parametrize("label", list(ROLES))
def test_capability_matrix(env, db: Db, principals, label: str) -> None:
    roles, can_create, can_read = ROLES[label]
    g_a = Api(env.api_url, principals.p_a1).post_goal(valid_goal_body(new_marker()), new_key())
    assert g_a.status_code == 202, g_a.text[:200]
    gid = str(body_json(g_a)["goal_id"])
    tok = principals.mint(principals.tenant_a, f"qa-authz-{label}", roles)
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    r = Api(env.api_url, tok).post_goal(valid_goal_body(marker), key)
    if can_create:
        assert r.status_code == 202, f"{label} POST: {r.status_code} {r.text[:200]}"
    else:
        assert_one_error(r, 403, "forbidden", secrets=(tok,))
        assert_no_write(db, before, marker=marker, key=key)
    g = Api(env.api_url, tok).get_goal(gid)
    if can_read:
        assert g.status_code == 200 and str(body_json(g)["goal_id"]) == gid, f"{label} GET: {g.status_code}"
    else:
        assert_one_error(g, 403, "forbidden", secrets=(tok,))
