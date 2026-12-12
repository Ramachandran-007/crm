"""Tenant status and check order. S01_SECURITY_TEST_LIST §4.7 (S01-SEC-36, 37, 77; v1 row 38 retired).

S01-SEC-77 (re-tagged from the retired v1 row S01-SEC-38) is implemented with the **Q-71 (Q-9) order** (S01-ratified §8, §8.2), which REPLACES the D-04
order the list was written against: 413 and 415 now come before authentication, and the
idempotency lookup (409) before body validation. Every case whose expectation changed is marked
``Q-71`` below with the old D-04 value; the D-04 property that survives (tenant status before any
idempotency lookup) is S01-SEC-37.
"""

from __future__ import annotations

import json
import uuid

import pytest

from revenueos_e2e import BODY_LIMIT, SEED_ENV, assert_one_error, auth, raw_http, seed_set_tenant_status
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, snapshot, valid_goal_body

from ._rows import new_marker

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env("REVENUEOS_TENANT_S_ID")]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


# ---------------------------------------------------------------------------
# S01-SEC-36
# ---------------------------------------------------------------------------
@sec(36)
def test_suspended_403(env, db: Db, principals) -> None:
    """S01-SEC-36 (SEC-051, D-04): suspended tenant S -> 403 forbidden for POST G0, GET of a random
    id and GET of a malformed id (no 404 / 422 is revealed). NOWRITE."""
    token = principals.p_s1
    api = Api(env.api_url, token)
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    assert_one_error(api.post_goal(valid_goal_body(marker), key), 403, "forbidden", secrets=(token,))
    assert_one_error(api.get_goal(str(uuid.uuid4())), 403, "forbidden", secrets=(token,))
    assert_one_error(api.get_goal("x"), 403, "forbidden", secrets=(token,))
    assert_no_write(db, before, marker=marker, key=key)


# ---------------------------------------------------------------------------
# S01-SEC-37
# ---------------------------------------------------------------------------
@sec(37)
@pytest.mark.requires_env("REVENUEOS_TENANT_R_ID", *SEED_ENV)
def test_suspended_cannot_replay(env, db: Db, principals) -> None:
    """S01-SEC-37 (D-04 property kept by Q-71 (Q-9), D-01): a suspended tenant can never replay a cached 202.
    (1) P_R1 POST G0+K -> 202 (g, e). (2) GET g -> 200. (3) set-tenant-status R suspended.
    (4) immediately the byte-identical POST -> 403, body has neither g nor e. (5) GET g -> 403.
    Inspector after (4): goal and goal_requests rows byte-identical. (6) R active (always, teardown).
    (7) POST again -> 202 with the same g and e: the record existed and was withheld."""
    token = principals.p_r1
    api = Api(env.api_url, token)
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    r = api.post_goal(body, key)
    assert r.status_code == 202, r.text[:300]
    g, e = str(body_json(r)["goal_id"]), str(body_json(r)["event_id"])
    assert api.get_goal(g).status_code == 200
    snap = snapshot(db, g, key)
    try:
        seed_set_tenant_status(principals.tenant_r, "suspended")
        r4 = api.post_goal(body, key)
        assert_one_error(r4, 403, "forbidden", secrets=(token,))
        assert g not in r4.text and e not in r4.text
        r5 = api.get_goal(g)
        assert_one_error(r5, 403, "forbidden", secrets=(token,))
        assert g not in r5.text and marker not in r5.text
        assert snapshot(db, g, key) == snap, "suspended replay changed rows"
    finally:
        seed_set_tenant_status(principals.tenant_r, "active")
    r7 = api.post_goal(body, key)
    assert r7.status_code == 202, r7.text[:300]
    assert (str(body_json(r7)["goal_id"]), str(body_json(r7)["event_id"])) == (g, e)


# ---------------------------------------------------------------------------
# S01-SEC-77 (Q-71 (Q-9) order; replaces the retired S01-SEC-38)
# ---------------------------------------------------------------------------
BIG = b'{"a":"' + b"x" * (70_000 - 6)  # 70,000 bytes of malformed JSON (unterminated)
BAD = b'{"intent":'  # truncated


@sec(77)
@pytest.mark.parametrize(
    "case,who,payload,expected",
    [
        ("a", "none", "BIG", (413, "payload_too_large")),  # Q-71 (Q-9) (D-04: 401)
        ("b", "unknown-tenant", "BIG", (413, "payload_too_large")),  # Q-71 (Q-9) (D-04: 401)
        ("c", "suspended", "BIG", (413, "payload_too_large")),  # Q-71 (Q-9) (D-04: 403)
        ("d", "suspended", "BAD", (403, "forbidden")),
        ("e", "suspended", "G0out", (403, "forbidden")),
        ("f", "no-create", "BIG", (413, "payload_too_large")),  # Q-71 (Q-9) (D-04: 403)
        ("g", "no-create", "BAD", (403, "forbidden")),
        ("h", "a1", "BIG", (413, "payload_too_large")),
        ("i", "a1", "BAD", (422, "validation_failed")),
        ("j", "a1", "G0out+K", (409, "idempotency_key_conflict")),  # Q-71 (Q-9) (D-04: 422)
    ],
)
def test_check_order_matrix_q9(env, db: Db, principals, case, who, payload, expected) -> None:
    """S01-SEC-77 (was v1 S01-SEC-38), Q-71 (Q-9): POST cases (a)-(j). (j): key K already used by P_A1 with G0;
    G0 with outbound_enabled:true is valid I-JSON, so the read-only lookup (step 7: same principal,
    other fingerprint) answers 409 before validation (step 8) would answer 422."""
    tokens = {
        "none": None,
        "unknown-tenant": principals.unknown_tenant(),
        "suspended": principals.p_s1,
        "no-create": principals.p_a0,
        "a1": principals.p_a1,
    }
    token = tokens[who]
    marker, key = new_marker(), new_key()
    if payload == "G0out+K":
        g0 = valid_goal_body(marker)
        first = Api(env.api_url, principals.p_a1).post_goal(g0, key)
        assert first.status_code == 202, first.text[:300]
        snap = snapshot(db, str(body_json(first)["goal_id"]), key)
        g0["execution"]["outbound_enabled"] = True
        r = Api(env.api_url, token).post_goal(g0, key)
        assert_one_error(r, *expected, secrets=(token,))
        assert snapshot(db, str(body_json(first)["goal_id"]), key) == snap
        return
    if payload == "G0out":
        body = valid_goal_body(marker)
        body["execution"]["outbound_enabled"] = True
        raw = json.dumps(body).encode()
    else:
        raw = BIG if payload == "BIG" else BAD
    before = db.table_counts()
    r = raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [*auth(token), ("Content-Type", "application/json"), ("Idempotency-Key", key), ("Content-Length", str(len(raw)))],
        [raw],
    )
    assert len(BIG) == 70_000 and len(BIG) > BODY_LIMIT
    assert_one_error(r, *expected, secrets=tuple(t for t in (token,) if t))
    assert_no_write(db, before, marker=marker, key=key)


@sec(77)
@pytest.mark.parametrize(
    "who,path,expected",
    [
        ("platform_sre", "random", (403, "forbidden")),
        ("platform_sre", "x", (403, "forbidden")),
        ("a1", "x", (422, "validation_failed")),
        ("a1", "random", (404, "not_found")),
    ],
)
def test_check_order_get(env, principals, who, path, expected) -> None:
    """S01-SEC-77 (k), (l) (HTTP_ERRORS §2.3): GET order 401 -> 403 -> 429 -> 422 (id) -> 404.
    A T_A platform_sre token (no goal.read) gets 403 for both a random and a malformed id; P_A1 gets
    422 for id ``x`` and 404 for a random id."""
    token = principals.mint(principals.tenant_a, "qa-sre", ["platform_sre"]) if who == "platform_sre" else principals.p_a1
    gid = str(uuid.uuid4()) if path == "random" else "x"
    assert_one_error(Api(env.api_url, token).get_goal(gid), *expected, secrets=(token,))
