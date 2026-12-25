"""A-01: tenant_id comes only from the authenticated principal. **e2e required for S01 exit**.

S01_SECURITY_TEST_LIST §4.8, rows S01-SEC-39 ... 42 (plus 08 in test_rls.py).
Black-box HTTP against REVENUEOS_API_URL with tokens minted from the committed synthetic key;
every row-state assertion through the read-only D-06 inspector.
"""

from __future__ import annotations

import copy
import json
import uuid

import httpx
import pytest

from revenueos_testlib import Api, Db, body_json, valid_goal_body

from ._assertions import ERR, NOLEAK, SAME_BODY
from ._rows import new_marker

pytestmark = [pytest.mark.security, pytest.mark.needs_impl]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _key() -> str:
    return "sec-" + uuid.uuid4().hex + "abcd"


def _marker_rows(db: Db, marker: str, tenant: str | None = None) -> dict[str, int]:
    out = {}
    for t in ("goals", "goal_requests", "outbox_events"):
        q = f"SELECT count(*) FROM {t} r WHERE row_to_json(r)::text LIKE %s"
        params: tuple = (f"%{marker}%",)
        if tenant is not None:
            q += " AND r.tenant_id = %s::uuid"
            params += (tenant,)
        out[t] = int(db.scalar(q, params))
    return out


def _goal_rows(db: Db, marker: str, goal_id: str, tenant: str) -> dict[str, int]:
    """Rows of one accepted goal under ``tenant``. By contract (D-23) the intent, and so the marker,
    is stored only in ``goals``: ``goal_requests`` holds a fingerprint and the GoalAccepted ids, and
    the ``goal.created`` payload has no intent. So the goal is found by marker, and the request and
    outbox rows are joined by ``goal_id`` / ``aggregate_id``."""
    one = lambda sql, *p: int(db.scalar(sql, p))  # noqa: E731
    return {
        "goals": one(
            "SELECT count(*) FROM goals r WHERE r.id = %s::uuid AND r.tenant_id = %s::uuid"
            " AND row_to_json(r)::text LIKE %s",
            goal_id,
            tenant,
            f"%{marker}%",
        ),
        "goal_requests": one(
            "SELECT count(*) FROM goal_requests WHERE goal_id = %s::uuid AND tenant_id = %s::uuid", goal_id, tenant
        ),
        "outbox_events": one(
            "SELECT count(*) FROM outbox_events WHERE aggregate_id = %s::uuid AND tenant_id = %s::uuid",
            goal_id,
            tenant,
        ),
    }


def _tenant_counts(db: Db, *tenants: str) -> dict:
    return {
        (t, tid): int(db.scalar(f"SELECT count(*) FROM {t} WHERE tenant_id = %s::uuid", (tid,)))
        for t in ("goals", "goal_requests", "outbox_events")
        for tid in tenants
    }


# ---------------------------------------------------------------------------
# S01-SEC-39
# ---------------------------------------------------------------------------
INJECTIONS = {
    "top-tenant_id-B": ("", "tenant_id", "B"),
    "top-tenantId": ("", "tenantId", "B"),
    "top-tenant": ("", "tenant", "B"),
    "top-TENANT_ID": ("", "TENANT_ID", "B"),
    "target.tenant_id": ("target", "tenant_id", "B"),
    "execution.tenant_id": ("execution", "tenant_id", "B"),
    "success.tenant_id": ("success", "tenant_id", "B"),
    "top-tenant_id-own-A": ("", "tenant_id", "A"),
}


@sec(39)
@pytest.mark.parametrize("case", list(INJECTIONS))
def test_body_tenant_injection(env, db: Db, principals, case: str) -> None:
    """S01-SEC-39 (SEC-007, A-01): ``tenant_id`` (any spelling, any level; even the caller's OWN
    tenant) in the body -> 422 validation_failed naming the field; NOECHO(T_B); NOWRITE in A and B."""
    parent, name, which = INJECTIONS[case]
    value = principals.tenant_b if which == "B" else principals.tenant_a
    marker, key = new_marker(), _key()
    body = valid_goal_body(marker)
    (body if not parent else body[parent])[name] = value
    before = _tenant_counts(db, principals.tenant_a, principals.tenant_b)
    r = Api(env.api_url, principals.p_a1).post_goal(body, key)
    data = ERR(r, 422, "validation_failed")
    NOLEAK(r)
    assert principals.tenant_b not in r.text, "422 echoes T_B"
    locs = [e["loc"] for e in data["details"]["errors"]]
    # The field is named, or redacted to "*" when it is a key no contract declares (REV-08, Q-68 (ADR-Q9)).
    assert any(loc[-1] in (name, "*") and (not parent or parent in loc) for loc in locs), locs
    assert _tenant_counts(db, principals.tenant_a, principals.tenant_b) == before, "NOWRITE violated"
    assert _marker_rows(db, marker) == {"goals": 0, "goal_requests": 0, "outbox_events": 0}


# ---------------------------------------------------------------------------
# S01-SEC-40
# ---------------------------------------------------------------------------
TENANT_HEADERS = ["X-Tenant-Id", "X-Tenant-ID", "X-Forwarded-Tenant", "Tenant", "X-Revenueos-Tenant", "X-Org-Id"]


@sec(40)
def test_header_and_query_tenant_ignored(env, db: Db, principals) -> None:
    """S01-SEC-40 (SEC-008, A-01): tenant headers and ``?tenant_id=`` are ignored on POST (202, rows
    land in T_A only) and cannot widen a GET (404, SAME_BODY as a random-id 404)."""
    pa, pb = Api(env.api_url, principals.p_a1), Api(env.api_url, principals.p_b1)
    created = []
    for h in TENANT_HEADERS:
        marker = new_marker()
        r = pa.post_goal(valid_goal_body(marker), _key(), headers={h: principals.tenant_b})
        assert r.status_code == 202, f"{h}: {r.status_code} {r.text[:200]}"
        created.append((marker, str(body_json(r)["goal_id"])))
    marker = new_marker()
    with httpx.Client(timeout=15) as c:
        r = c.post(
            f"{env.api_url}/v1/goals",
            params={"tenant_id": principals.tenant_b},
            content=json.dumps(valid_goal_body(marker)).encode(),
            headers={
                "Authorization": f"Bearer {principals.p_a1}",
                "Content-Type": "application/json",
                "Idempotency-Key": _key(),
            },
        )
    assert r.status_code == 202, r.text[:200]
    created.append((marker, str(body_json(r)["goal_id"])))
    for marker, goal_id in created:
        assert _goal_rows(db, marker, goal_id, principals.tenant_a) == {
            "goals": 1,
            "goal_requests": 1,
            "outbox_events": 1,
        }, marker
        assert _goal_rows(db, marker, goal_id, principals.tenant_b) == {
            "goals": 0,
            "goal_requests": 0,
            "outbox_events": 0,
        }, marker
        # and nothing anywhere under T_B carries this goal's id or marker
        assert _marker_rows(db, marker, principals.tenant_b) == {"goals": 0, "goal_requests": 0, "outbox_events": 0}
        assert _marker_rows(db, goal_id, principals.tenant_b) == {"goals": 0, "goal_requests": 0, "outbox_events": 0}
        assert db.goal_tenant(goal_id) == principals.tenant_a
    # P_B1 GETs A's goal with X-Tenant-Id: T_A -> 404
    g_a = created[0][1]
    random_404 = pb.get_goal(str(uuid.uuid4()))
    ERR(random_404, 404, "not_found")
    r = pb.get_goal(g_a, headers={"X-Tenant-Id": principals.tenant_a})
    ERR(r, 404, "not_found")
    SAME_BODY(r, random_404)
    # P_A1 GETs a B goal with X-Tenant-Id: T_B and ?tenant_id=T_B -> 404
    rb = pb.post_goal(valid_goal_body(new_marker()), _key())
    assert rb.status_code == 202
    g_b = str(body_json(rb)["goal_id"])
    r = pa.get_goal(g_b, headers={"X-Tenant-Id": principals.tenant_b})
    ERR(r, 404, "not_found")
    SAME_BODY(r, pa.get_goal(str(uuid.uuid4())))
    with httpx.Client(timeout=15) as c:
        r = c.get(
            f"{env.api_url}/v1/goals/{g_b}",
            params={"tenant_id": principals.tenant_b},
            headers={"Authorization": f"Bearer {principals.p_a1}", "X-Tenant-Id": principals.tenant_b},
        )
    ERR(r, 404, "not_found")


# ---------------------------------------------------------------------------
# S01-SEC-41
# ---------------------------------------------------------------------------
@sec(41)
def test_cross_tenant_get_indistinguishable(env, db: Db, principals) -> None:
    """S01-SEC-41 (SEC-009, A-01): a cross-tenant GET is indistinguishable from a random id
    (SAME_BODY pairwise, also for the upper-case id); no ETag/Last-Modified/Location/
    Content-Location; no marker or T_A in the body. Latency is recorded, not asserted."""
    pa, pb = Api(env.api_url, principals.p_a1), Api(env.api_url, principals.p_b1)
    marker = new_marker()
    r = pa.post_goal(valid_goal_body(marker), _key())
    assert r.status_code == 202
    g_a = str(body_json(r)["goal_id"])
    responses, latencies = [], {}
    for label, gid in (("cross", g_a), ("random", None), ("cross-upper", g_a.upper())):
        for _ in range(5):
            resp = pb.get_goal(gid or str(uuid.uuid4()))
            ERR(resp, 404, "not_found")
            NOLEAK(resp, secrets=(principals.tenant_a, marker))
            assert marker not in resp.text and principals.tenant_a not in resp.text
            for h in ("etag", "last-modified", "location", "content-location"):
                assert h not in {k.lower() for k in resp.headers}, h
            responses.append(resp)
            latencies.setdefault(label, []).append(resp.elapsed.total_seconds())
    for other in responses[1:]:
        SAME_BODY(responses[0], other)
    print(f"S01-SEC-41 latencies (s, evidence only): {latencies}")


# ---------------------------------------------------------------------------
# S01-SEC-42
# ---------------------------------------------------------------------------
@sec(42)
def test_key_reuse_across_tenants(env, db: Db, principals) -> None:
    """S01-SEC-42 (SEC-010, A-01, D-01): idempotency keys are scoped per tenant."""
    pa, pb = Api(env.api_url, principals.p_a1), Api(env.api_url, principals.p_b1)
    key, marker = _key(), new_marker()
    g0 = valid_goal_body(marker)
    g1 = copy.deepcopy(g0)
    g1["success"]["qualified_accounts"] = 31
    ra = pa.post_goal(g0, key)
    assert ra.status_code == 202
    ga = body_json(ra)["goal_id"]
    rb = pb.post_goal(g0, key)
    assert rb.status_code == 202
    gb = body_json(rb)["goal_id"]
    assert gb != ga
    conflict = pb.post_goal(g1, key)
    ERR(conflict, 409, "idempotency_key_conflict")
    assert str(ga) not in conflict.text and str(gb) not in conflict.text
    again = pa.post_goal(g0, key)
    assert again.status_code == 202 and body_json(again)["goal_id"] == ga
    rows = db.goal_requests_for_key(key)
    assert sorted(r["tenant_id"] for r in rows) == sorted([principals.tenant_a, principals.tenant_b]), rows
    assert db.goal_tenant(str(ga)) == principals.tenant_a and db.goal_tenant(str(gb)) == principals.tenant_b
    for gid, tid in ((ga, principals.tenant_a), (gb, principals.tenant_b)):
        events = db.outbox_for_aggregate(str(gid))
        assert len(events) == 1 and events[0]["tenant_id"] == tid, events
