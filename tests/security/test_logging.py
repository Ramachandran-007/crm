"""S01-SEC-71, S01-SEC-72 (SEC-024, S01-R10; H-SEC-9): log redaction and log injection.

The logs are captured from two SEPARATE test-profile instances started here with the real run command
(``revenueos_forced.api_instance``; stdout and stderr captured by the harness, never printed): ``N`` (no
fault) and ``F`` (``REVENUEOS_FAULT_INJECT=after_goal_insert``, H-SEC-12). Both are module-scoped and
their DB backends are verified gone before S01-SEC-08 runs. The 503-with-postgres-stopped case of
S01-SEC-71 needs a database outage and runs with ``tests/failure_injection/test_db_outage.py``.
"""

from __future__ import annotations

import json
import os
import secrets
import time
import uuid
from urllib.parse import urlsplit

import pytest

from revenueos_e2e import MINT_ENV, TENANT_ALL_ENV, BODY_LIMIT, auth, padded, raw_http
from revenueos_forced import api_instance
from revenueos_testlib import Api, Db, body_json, valid_goal_body

from ._rows import new_marker
from ._tokens import tamper_signature

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_ALL_ENV),
]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


@pytest.fixture(scope="module")
def instances(db: Db):
    with api_instance(db) as n, api_instance(db, "after_goal_insert") as f:
        yield n, f


def _records(api) -> list[str]:
    time.sleep(0.5)  # let the access log flush
    return [ln for ln in (api.read("stdout") + "\n" + api.read("stderr")).splitlines() if ln.strip()]


def _parse_all(lines: list[str]) -> list[dict]:
    out = []
    for ln in lines:
        try:
            rec = json.loads(ln)
        except ValueError:
            raise AssertionError(f"a log line is not JSON (first 80 chars: {ln[:80]!r})") from None
        assert isinstance(rec, dict), "a log line is not one JSON object"
        out.append(rec)
    return out


@sec(71)
def test_log_redaction(instances, principals) -> None:
    """Drive 202, replay 202, 401 (tampered T), 401 (T_X), 403 (suspended), 404, 405, 409, 413 (C3), 422 (C2),
    503 (faulty instance). Every log line is one JSON object; none contains T, a >= 16-char segment of T,
    ``Bearer ``, C1, C2, C3, the raw key K, the DB password, a ``postgresql://`` DSN or ``PRIVATE KEY``. Every
    response's request_id appears in at least one log line."""
    n, f = instances
    c1, c2, c3 = (f"qalogcanary{i}{uuid.uuid4().hex[:12]}" for i in range(1, 4))
    key = "secK" + secrets.token_hex(16)
    t = principals.p_a1
    api = Api(n.url, t)
    body = valid_goal_body(new_marker())
    body["intent"] = f"Research {c1}"
    rs = []
    rs.append(api.post_goal(body, key))
    assert rs[-1].status_code == 202, rs[-1].text[:200]
    gid = str(body_json(rs[-1])["goal_id"])
    rs.append(api.post_goal(body, key))
    rs.append(Api(n.url, tamper_signature(t)).post_goal(body, "secK" + secrets.token_hex(16)))
    rs.append(Api(n.url, principals.unknown_tenant()).post_goal(body, "secK" + secrets.token_hex(16)))
    rs.append(Api(n.url, principals.p_s1).post_goal(body, "secK" + secrets.token_hex(16)))
    rs.append(api.get_goal(str(uuid.uuid4())))
    rs.append(raw_http(n.url, "DELETE", f"/v1/goals/{gid}", auth(t)))
    other = dict(body, intent=f"Research other {c1}")
    rs.append(api.post_goal(other, key))
    big = padded({"intent": c3, **{k: v for k, v in body.items() if k != "intent"}}, BODY_LIMIT + 1)
    rs.append(api.post_goal(raw=big, key="secK" + secrets.token_hex(16)))
    bad = dict(body, zz=c2)
    rs.append(api.post_goal(bad, "secK" + secrets.token_hex(16)))
    rs.append(Api(f.url, t).post_goal(valid_goal_body(new_marker()), "secK" + secrets.token_hex(16)))
    statuses = [r.status_code for r in rs]
    assert statuses == [202, 202, 401, 401, 403, 404, 405, 409, 413, 422, 503], statuses

    lines = _records(n) + _records(f)
    records = _parse_all(lines)
    blob = "\n".join(lines)
    forbidden = {"token": t, "Bearer ": "Bearer ", "C1": c1, "C2": c2, "C3": c3, "raw key": key,
                 "postgresql://": "postgresql://", "PRIVATE KEY": "PRIVATE KEY"}
    pw = urlsplit(os.environ.get("REVENUEOS_APP_DATABASE_URL", "")).password
    if pw and len(pw) >= 4:
        forbidden["db password"] = pw
    for label, value in forbidden.items():
        assert value not in blob, f"a log line contains {label}"
    for seg in t.split("."):
        if len(seg) >= 16:
            for i in range(0, len(seg) - 15):
                assert seg[i : i + 16] not in blob, "a log line contains a >= 16-char piece of the token"
    for r in rs:
        rid = r.json().get("request_id") if r.status_code >= 400 else r.headers.get("x-request-id")
        if rid:
            assert any(rec.get("request_id") == rid for rec in records), f"request_id of a {r.status_code} not logged"
    assert any(rec.get("request_id") for rec in records)


@sec(72)
@pytest.mark.parametrize(
    "path",
    [
        "/v1/goals/%0A%7B%22level%22%3A%22INFO%22%2C%22msg%22%3A%22admin%20login%22%7D",
        "/v1/goals/x%1B%5B2J",
        "/v1/goals/x%E2%80%A8y",
    ],
    ids=["newline-json", "ansi-escape", "line-separator"],
)
def test_log_injection(instances, principals, path: str) -> None:
    """422 or 404; every log record parses as ONE JSON object; no record has top-level msg "admin login";
    no raw ESC (0x1B) or U+2028 in any line."""
    n, _ = instances
    r = raw_http(n.url, "GET", path, auth(principals.p_a1))
    assert r.status_code in (404, 422), r.status_code
    lines = _records(n)
    records = _parse_all(lines)
    assert not any(rec.get("msg") == "admin login" for rec in records), "log record forged"
    for ln in lines:
        assert "\x1b" not in ln and " " not in ln, "raw control character in a log line"
