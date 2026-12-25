"""Q-99 (SRQ-2) (S01-ratified §8.5): the 500 path, end to end.

"Add one e2e test: the test-only fault hook forces an unhandled exception; the response is an ``ErrorV1``
body (``internal_error``) with no traceback, SQL or file paths."

A SEPARATE test-profile instance is started here with the real run command and
``REVENUEOS_FAULT_INJECT=unhandled_exception`` (``revenueos_forced.api_instance``; module-scoped, its DB
backends are verified gone on teardown, so S01-SEC-08 never runs alongside it). The normal API never runs a
fault point. The hook (Backend, ``revenueos_api.fault_inject``, documented contract; not imported here)
raises a plain ``Exception`` subclass as the first statement of the ``/v1/goals`` handlers, with a message
that deliberately plants SQL text, a file path and a secret-looking marker. The planted strings are the
documented canaries, repeated here (QA imports no implementation code).

Asserted:
  (a) ``POST /v1/goals`` (G0) and ``GET /v1/goals/{id}`` -> exactly 500 ``internal_error``; the body is
      ``ErrorV1`` with exactly ``code``, ``message``, ``request_id``, ``details`` and ``details: null``;
      ``application/json``; no ``Retry-After``, no ``Allow``; NOWRITE for the POST.
  (b) no canary, traceback marker, SQL keyword, file path, exception class name, driver name or the
      bearer token appears in the body or in any response header.
  (c) the instance's log (stdout + stderr, captured by the harness and never printed) has the request's
      access record (status 500, ``error_code`` internal_error) and contains no canary, no ``Traceback`` and
      no part of the exception message anywhere.
  (d) controls: routing still wins (unknown path 404, wrong method 405) and ``/health/live`` and
      ``/health/ready`` answer 200 on the same instance, so the 500 comes from the hook, not a broken boot.
"""

from __future__ import annotations

import json
import re
import time
import uuid

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error, raw_http
from revenueos_forced import api_instance
from revenueos_testlib import LEAK_MARKERS, Api, Db, assert_no_write, new_key, new_marker, valid_goal_body

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]

FAULT_POINT = "unhandled_exception"
# Documented canaries of the hook (fault_inject.UNHANDLED_FAULT_CANARIES; Q-99 (SRQ-2)). Synthetic values.
CANARIES = (
    "INJECTED-UNHANDLED-500",
    "SELECT api_secret FROM goal_requests WHERE tenant_id = 'example-tenant'",
    "/srv/revenueos/example-secrets/settings.py",
    "api_key=example-srq2-canary-6c1f0e",
)
# Fragments that must not leak even partially (any one canary piece is enough to fail).
CANARY_PIECES = ("INJECTED-UNHANDLED", "api_secret", "example-secrets", "example-srq2-canary", "settings.py")
BODY_FORBIDDEN = (
    *CANARIES,
    *CANARY_PIECES,
    "Traceback",
    'File "',
    ".py",
    "/srv/",
    "InjectedUnhandledError",
    "fault_inject",
    "revenueos_api",
    "SELECT ",
    "FROM ",
    "WHERE ",
)


@pytest.fixture(scope="module")
def faulty_500(db: Db):
    with api_instance(db, FAULT_POINT) as api:
        yield api


def _assert_clean_response(r, token: str) -> None:
    data = assert_one_error(r, 500, "internal_error", secrets=(token,))
    assert set(data) == {"code", "message", "request_id", "details"}, sorted(data)
    assert data["details"] is None
    assert r.headers.get("content-type", "").split(";")[0].strip() == "application/json"
    blob = r.text + "\n" + "\n".join(f"{k}: {v}" for k, v in r.headers.items())
    low = blob.lower()
    for s in BODY_FORBIDDEN:
        assert s.lower() not in low, f"500 response (body or headers) contains {s!r}"
    for s in LEAK_MARKERS:
        assert s not in low, f"500 response contains leak marker {s!r}"
    assert not re.search(r"/[a-z0-9_.-]+/[a-z0-9_.-]+\.py", low), "500 response contains a file path"


def _log_lines(api) -> list[str]:
    time.sleep(0.5)  # let the access log flush
    return [ln for ln in (api.read("stdout") + "\n" + api.read("stderr")).splitlines() if ln.strip()]


@pytest.mark.S01_SEC_60
@pytest.mark.S01_SEC_67
def test_srq2_unhandled_exception_is_clean_500(faulty_500, db: Db, principals) -> None:
    """Q-99 (SRQ-2) (a)-(c): forced unhandled exception -> exactly 500 internal_error, ErrorV1, details null; no
    traceback, SQL, file path or planted marker in the body, headers or the API's log output."""
    token = principals.p_a1
    api = Api(faulty_500.url, token)
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    post = api.post_goal(valid_goal_body(marker), key)
    _assert_clean_response(post, token)
    assert_no_write(db, before, marker=marker, key=key)
    get = api.get_goal(str(uuid.uuid4()))
    _assert_clean_response(get, token)

    lines = _log_lines(faulty_500)
    blob = "\n".join(lines)
    for s in (*CANARIES, *CANARY_PIECES, "Traceback"):
        assert s not in blob, f"the API log contains {s!r} (the exception message must never be logged)"
    records = []
    for ln in lines:
        try:
            rec = json.loads(ln)
        except ValueError:
            raise AssertionError(f"a log line is not JSON (first 80 chars: {ln[:80]!r})") from None
        assert isinstance(rec, dict)
        records.append(rec)
    for r in (post, get):
        rid = r.json()["request_id"]
        assert rid == r.headers.get("x-request-id"), "body request_id differs from the x-request-id header"
        access = [rec for rec in records if rec.get("request_id") == rid and rec.get("event") == "request"]
        assert len(access) == 1, f"expected one access record for {rid}, got {len(access)}"
        assert access[0].get("status") == 500 and access[0].get("error_code") == "internal_error", access[0]
        for rec in records:
            if rec.get("request_id") == rid:
                text = json.dumps(rec)
                for s in CANARY_PIECES:
                    assert s not in text, f"log record for {rid} contains {s!r}"


def test_srq2_controls_routing_and_health_unaffected(faulty_500) -> None:
    """Q-99 (SRQ-2) (d): on the same instance, routing still wins (404 unknown path, 405 + Allow) and the health
    routes answer 200, so the 500 above is caused by the hook in the goal handlers."""
    assert raw_http(faulty_500.url, "GET", "/health/live", []).status_code == 200
    assert raw_http(faulty_500.url, "GET", "/health/ready", []).status_code == 200
    assert_one_error(raw_http(faulty_500.url, "DELETE", "/v1/nope", []), 404, "not_found")
    assert_one_error(raw_http(faulty_500.url, "PUT", "/v1/goals", []), 405, "method_not_allowed", allow="POST")
