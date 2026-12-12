"""S01-SEC-64, S01-SEC-78 (Q-66 (ADR-Q7) owner override, contract 0.3.1; SEC-025): routing and 405.

Documented routes (contract 0.3.1): ``POST /v1/goals``; ``GET /v1/goals/{id}``; ``GET /health/live``;
``GET /health/ready``. A known path with an unserved method -> 405 ``method_not_allowed`` with ``Allow``
= exactly the documented method set, ``details: null``, the fixed message, decided from the request line
only (before body size, content type, authentication or tenant state). An unknown path -> 404 for every
method. Method-override headers are ignored.
"""

from __future__ import annotations

import uuid

import pytest

from revenueos_e2e import BODY_LIMIT, MINT_ENV, TENANT_A_B_ENV, assert_one_error, auth, dumps, padded, raw_http
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, snapshot, valid_goal_body

from ._assertions import SAME_BODY
from ._rows import new_marker
from ._tokens import tamper_signature

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]

ALLOW = {"/v1/goals": "POST", "/v1/goals/{id}": "GET", "/health/live": "GET", "/health/ready": "GET"}
METHOD_NOT_ALLOWED_MESSAGE = "Method not allowed for this resource."


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


@pytest.fixture(scope="module")
def g_a(env, db: Db, principals_module) -> tuple[str, str, dict]:
    key = new_key()
    r = Api(env.api_url, principals_module.p_a1).post_goal(valid_goal_body(new_marker()), key)
    assert r.status_code == 202, r.text[:300]
    gid = str(body_json(r)["goal_id"])
    return gid, key, snapshot(db, gid, key)


@pytest.fixture(scope="module")
def principals_module():
    from revenueos_e2e import Principals
    from revenueos_testlib import require_env

    require_env(*MINT_ENV, *TENANT_A_B_ENV)
    return Principals.load()


def _405(r, allow: str, secrets: tuple[str, ...] = ()) -> dict:
    data = assert_one_error(r, 405, "method_not_allowed", secrets=secrets, allow=allow)
    assert data["message"] == METHOD_NOT_ALLOWED_MESSAGE and data.get("details") is None, data
    return data


# ---------------------------------------------------------------------------
# S01-SEC-78
# ---------------------------------------------------------------------------
@sec(78)
@pytest.mark.parametrize(
    "method,template",
    [
        ("PUT", "/v1/goals"),
        ("DELETE", "/v1/goals"),
        ("PATCH", "/v1/goals/{id}"),
        ("DELETE", "/v1/goals/{id}"),
        ("POST", "/v1/goals/{id}"),
        ("TRACE", "/v1/goals"),
        ("POST", "/health/ready"),
        ("POST", "/health/live"),
    ],
)
def test_405_method_not_allowed(env, db: Db, g_a, principals_module, method: str, template: str) -> None:
    """Known path, unserved method -> 405 method_not_allowed, Allow = the documented set, details null,
    fixed message; NOWRITE and g_A unchanged."""
    gid, key, snap = g_a
    before = db.table_counts()
    tok = principals_module.p_a1
    r = raw_http(env.api_url, method, template.replace("{id}", gid), auth(tok))
    _405(r, ALLOW[template], secrets=(tok,))
    assert db.table_counts() == before and snapshot(db, gid, key) == snap


@sec(78)
def test_405_no_existence_or_auth_oracle(env, db: Db, g_a, principals_module) -> None:
    """DELETE /v1/goals/{id} with id = g_A and a random uuid, as P_A1, P_B1, no token and a tampered token:
    every response is the same 405 body (only request_id differs): no existence or auth oracle."""
    gid, key, snap = g_a
    p = principals_module
    creds = {"a1": p.p_a1, "b1": p.p_b1, "none": None, "tampered": tamper_signature(p.p_a1)}
    responses = []
    for target in (gid, str(uuid.uuid4())):
        for tok in creds.values():
            r = raw_http(env.api_url, "DELETE", f"/v1/goals/{target}", auth(tok))
            _405(r, "GET", secrets=(tok,) if tok else ())
            responses.append(r)
    for r in responses[1:]:
        SAME_BODY(responses[0], r)
    assert snapshot(db, gid, key) == snap


@sec(78)
def test_405_oversized_put_is_still_405(env, db: Db) -> None:
    """PUT /v1/goals with a 65,537-byte body -> 405 (method check precedes 413, contract 0.3.1)."""
    marker = new_marker()
    body = padded(valid_goal_body(marker), BODY_LIMIT + 1)
    before = db.table_counts()
    r = raw_http(env.api_url, "PUT", "/v1/goals", [("Content-Type", "application/json"), ("Content-Length", str(len(body)))], [body])
    _405(r, "POST")
    assert_no_write(db, before, marker=marker)


@sec(78)
def test_unknown_path_odd_method_is_404(env) -> None:
    """DELETE /v1/nothing -> 404 not_found, not 405, no Allow."""
    assert_one_error(raw_http(env.api_url, "DELETE", "/v1/nothing", []), 404, "not_found")


# ---------------------------------------------------------------------------
# S01-SEC-64
# ---------------------------------------------------------------------------
OVERRIDE_HEADERS = ("X-HTTP-Method-Override", "X-HTTP-Method", "X-Method-Override")


@sec(64)
@pytest.mark.parametrize("header", OVERRIDE_HEADERS)
def test_override_headers_ignored(env, db: Db, g_a, principals_module, header: str) -> None:
    """POST /v1/goals/{g_A} with ``<override>: DELETE`` -> 405 with Allow: GET (contains neither DELETE
    nor POST); g_A unchanged."""
    gid, key, snap = g_a
    tok = principals_module.p_a1
    raw = dumps(valid_goal_body(new_marker()))
    r = raw_http(
        env.api_url, "POST", f"/v1/goals/{gid}",
        [*auth(tok), (header, "DELETE"), ("Content-Type", "application/json"), ("Content-Length", str(len(raw)))],
        [raw],
    )
    _405(r, "GET", secrets=(tok,))
    allow = {m.strip().upper() for m in r.headers["allow"].split(",")}
    assert "DELETE" not in allow and "POST" not in allow, allow
    assert snapshot(db, gid, key) == snap


@sec(64)
def test_trace_does_not_echo(env, principals_module) -> None:
    """TRACE /v1/goals with a token -> 405; the body never echoes the request (no Authorization, no token)."""
    tok = principals_module.p_a1
    r = raw_http(env.api_url, "TRACE", "/v1/goals", auth(tok))
    _405(r, "POST", secrets=(tok,))
    assert "authorization" not in r.text.lower() and "bearer" not in r.text.lower()


@sec(64)
@pytest.mark.parametrize("path", ["/v1/goals/../goals", "/V1/GOALS/{id}", "/v1/goals/", "/v1//goals", "/v1/goals%2F"])
def test_path_confusion_is_404(env, db: Db, g_a, principals_module, path: str) -> None:
    """Dot segments, case-changed paths, a trailing slash and encoded slashes are not routes -> 404 (no 2xx,
    no redirect); NOWRITE."""
    gid, key, snap = g_a
    tok = principals_module.p_a1
    method = "POST" if path in ("/v1/goals/", "/v1//goals", "/v1/goals%2F") else "GET"
    raw = dumps(valid_goal_body(new_marker())) if method == "POST" else b""
    headers = [*auth(tok), ("Content-Type", "application/json"), ("Idempotency-Key", new_key())]
    if raw:
        headers.append(("Content-Length", str(len(raw))))
    before = db.table_counts()
    r = raw_http(env.api_url, method, path.replace("{id}", gid), headers, [raw] if raw else None)
    assert not (200 <= r.status_code < 400), f"{path}: {r.status_code} (no 2xx/3xx except documented routes)"
    assert "location" not in {k.lower() for k in r.headers}
    assert_one_error(r, 404, "not_found", secrets=(tok,))
    assert db.table_counts() == before and snapshot(db, gid, key) == snap
