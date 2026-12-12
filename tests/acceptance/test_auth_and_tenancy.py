"""ACC-030..ACC-037: authentication, authorization and tenant isolation (black-box).

Blueprint §10.2 error semantics, §19.3 item 2 ("arbitrary tenant_id header is not
trusted"), §19.4 rows "Cross tenant query" and "Unauthorized API request";
kickoff EXIT S01 "tenant B sees none of tenant A".
"""

from __future__ import annotations

import base64
import re
import uuid

import pytest

from security._tokens import tamper_signature
from revenueos_testlib import (
    Api,
    Db,
    assert_error_v1,
    assert_no_write,
    body_json,
    new_key,
    new_marker,
    valid_goal_body,
)

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance, pytest.mark.security]


def _tamper(token: str) -> str:
    """REV-13 fix: deterministic signature tamper (S01_SECURITY_TEST_LIST §3.4).

    Flips one bit of signature byte 32 after a strict, canonical decode, and
    fails (never skips) unless the decoded signature bytes actually changed.
    """
    return tamper_signature(token)


BAD_AUTH = {
    "missing-header": None,
    "bearer-no-token": "Bearer",
    "garbage-bearer": "Bearer not-a-real-token",
    "basic-scheme": "Basic " + base64.b64encode(b"tenant-a:password").decode(),
    "tampered-token-a": "TAMPER",
    "token-without-scheme": "RAW",
}


@pytest.mark.parametrize("case", list(BAD_AUTH))
def test_acc030_unauthenticated_post_is_401_and_writes_nothing(api_anon: Api, db: Db, env, case: str) -> None:
    """ACC-030: no/invalid credentials -> 401 unauthenticated, zero DB writes."""
    value = BAD_AUTH[case]
    if value == "TAMPER":
        value = "Bearer " + _tamper(env.token_a)
    elif value == "RAW":
        value = env.token_a
    headers = {"Authorization": value} if value is not None else {}
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    resp = api_anon.post_goal(valid_goal_body(marker), key, headers=headers)
    assert_error_v1(resp, 401, "unauthenticated", forbid=(env.token_a,))
    assert_no_write(db, before, marker=marker, key=key)


def test_acc031_unauthenticated_get_is_401(api_anon: Api, goal_a, env) -> None:
    """ACC-031: GET without credentials -> 401 (not 404, not data)."""
    resp = api_anon.get_goal(goal_a.goal_id)
    data = assert_error_v1(resp, 401, "unauthenticated")
    assert goal_a.marker not in resp.text and goal_a.tenant_id not in resp.text, data


def _normalise(text: str) -> str:
    return re.sub(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", "<uuid>", text)


def test_acc032_cross_tenant_get_is_404_without_metadata(api_b: Api, goal_a) -> None:
    """ACC-032: tenant B reading tenant A's goal -> 404 not_found, indistinguishable from a random id."""
    foreign = api_b.get_goal(goal_a.goal_id)
    data = assert_error_v1(foreign, 404, "not_found", forbid=(goal_a.marker, goal_a.tenant_id))
    missing = api_b.get_goal(str(uuid.uuid4()))
    ref = assert_error_v1(missing, 404, "not_found")
    assert data["code"] == ref["code"]
    assert _normalise(data["message"]) == _normalise(ref["message"]), "404 message differs for foreign vs missing"
    assert _normalise(str(data["details"])) == _normalise(str(ref["details"])), "404 details leak existence"
    assert set(data) == set(ref)
    for h in ("etag", "last-modified", "location"):
        assert h not in foreign.headers, f"foreign 404 carries {h} header"


def test_acc033_cross_tenant_replay_reveals_nothing(api_b: Api, db: Db, goal_a) -> None:
    """ACC-033: tenant B POSTing with A's key never returns A's goal (see ACC-014 for row evidence)."""
    resp = api_b.post_goal(goal_a.body, goal_a.key)
    assert resp.status_code == 202, resp.text[:300]
    assert str(body_json(resp)["goal_id"]) != goal_a.goal_id
    assert goal_a.goal_id not in resp.text


@pytest.mark.parametrize("header", ["X-Tenant-Id", "X-Tenant-ID", "Tenant-Id", "X-RevenueOS-Tenant"])
def test_acc034_client_tenant_header_is_ignored(api_a: Api, api_b: Api, db: Db, goal_a, goal_b, header) -> None:
    """ACC-034: tenant A token + tenant header naming B -> goal still owned by A; B cannot see it."""
    marker = new_marker()
    before = db.table_counts()
    resp = api_a.post_goal(valid_goal_body(marker), new_key(), headers={header: goal_b.tenant_id})
    if resp.status_code in (400, 422):
        assert_no_write(db, before, marker=marker)  # rejecting outright is also safe
        return
    assert resp.status_code == 202, resp.text[:300]
    gid = str(body_json(resp)["goal_id"])
    assert db.goal_tenant(gid) == goal_a.tenant_id
    assert api_b.get_goal(gid).status_code == 404
    # and the header must not widen reads either
    assert api_a.get_goal(goal_b.goal_id, headers={header: goal_b.tenant_id}).status_code == 404


@pytest.mark.parametrize(
    "where",
    ["top-level", "execution", "target"],
)
def test_acc035_tenant_id_in_body_is_422(api_a: Api, db: Db, goal_b, where: str) -> None:
    """ACC-035: client-supplied tenant_id anywhere in the body -> 422 validation_failed, no write."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    (body if where == "top-level" else body[where])["tenant_id"] = goal_b.tenant_id
    before = db.table_counts()
    assert_error_v1(api_a.post_goal(body, key), 422, "validation_failed")
    assert_no_write(db, before, marker=marker, key=key)


@pytest.mark.parametrize(
    "field,value",
    [
        ("capabilities", ["outbound.email.send"]),
        ("risk_tier", "R0"),
        ("principal_id", "00000000-0000-0000-0000-000000000001"),
        ("status", "completed"),
        ("goal_id", "00000000-0000-0000-0000-000000000002"),
        ("policy_version", "policy@9.9.9"),
    ],
)
def test_acc036_client_authority_fields_are_422(api_a: Api, db: Db, field: str, value) -> None:
    """ACC-036: client cannot supply capabilities, risk, identity, status or ids (extra fields forbidden)."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body[field] = value
    before = db.table_counts()
    assert_error_v1(api_a.post_goal(body, key), 422, "validation_failed")
    assert_no_write(db, before, marker=marker, key=key)


def test_acc037_principal_without_goal_create_is_403(env, make_api, db: Db) -> None:
    """ACC-037: authenticated principal lacking goal.create -> 403 forbidden, no write (optional token)."""
    if not env.token_a_no_create:
        pytest.skip("REVENUEOS_TOKEN_TENANT_A_NO_CREATE not set (no read-only synthetic principal provided)")
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    resp = make_api(env.token_a_no_create).post_goal(valid_goal_body(marker), key)
    assert_error_v1(resp, 403, "forbidden")
    assert_no_write(db, before, marker=marker, key=key)
