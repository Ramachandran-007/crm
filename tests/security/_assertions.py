"""Shared HTTP assertions of S01_SECURITY_TEST_LIST §3.3 (ERR, NOLEAK, SAME_BODY).

QA-owned; black-box only (httpx responses). Tokens are never printed.
"""

from __future__ import annotations

import json
import re

import httpx

ERROR_KEYS = {"code", "message", "request_id", "details"}
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$")
LEAK_STRINGS = (
    "traceback",
    "psycopg",
    "sqlalchemy",
    "asyncpg",
    "pydantic",
    "uvicorn",
    "starlette",
    "fastapi",
    "insert into",
    "select ",
    "duplicate key",
    "violates",
    "goal_requests",
    "outbox_events",
    "app.tenant_id",
    'file "/',
    "127.0.0.1:55432",
)
SAME_BODY_VARIABLE_HEADERS = {"date", "x-request-id", "content-length"}


def ERR(resp: httpx.Response, status: int, code: str) -> dict:  # noqa: N802 - name from the spec
    assert resp.status_code == status, f"expected {status}, got {resp.status_code}: {resp.text[:300]}"
    assert resp.headers.get("content-type", "").startswith("application/json"), resp.headers.get("content-type")
    data = resp.json()
    assert isinstance(data, dict), data
    assert set(data) <= ERROR_KEYS and {"code", "message", "request_id"} <= set(data), sorted(data)
    assert data["code"] == code, f"expected code {code!r}, got {data['code']!r}"
    assert isinstance(data["request_id"], str) and REQUEST_ID_RE.fullmatch(data["request_id"]), data["request_id"]
    if status == 401:
        assert resp.headers.get("www-authenticate", "").startswith("Bearer"), "401 without WWW-Authenticate: Bearer"
    if status in (429, 503):
        ra = resp.headers.get("retry-after", "")
        # Q-87: for a used-up spend window it is the time until the window ends, at most a month
        most = 31 * 86_400 if code == "spend_cap_reached" else 300
        assert ra.isdigit() and 1 <= int(ra) <= most, f"Retry-After {ra!r}"
    return data


def NOLEAK(resp: httpx.Response, *, secrets: tuple[str, ...] = ()) -> None:  # noqa: N802
    blob = (resp.text + "\n" + "\n".join(f"{k}: {v}" for k, v in resp.headers.items())).lower()
    for marker in LEAK_STRINGS:
        assert marker not in blob, f"response leaks internal detail {marker!r}"
    for s in secrets:
        if s:
            assert s.lower() not in blob, "response echoes a secret value (redacted)"
            for seg in s.split("."):
                if len(seg) >= 8:
                    assert seg.lower() not in blob, "response echoes a token segment (redacted)"
    assert "x-powered-by" not in {k.lower() for k in resp.headers}
    server = resp.headers.get("server")
    assert server is None or not re.search(r"\d", server), f"Server header carries a version: {server!r}"


def SAME_BODY(r1: httpx.Response, r2: httpx.Response) -> None:  # noqa: N802
    assert r1.status_code == r2.status_code, (r1.status_code, r2.status_code)
    b1, b2 = r1.json(), r2.json()
    rid1, rid2 = b1.pop("request_id", ""), b2.pop("request_id", "")
    assert json.dumps(b1, sort_keys=True) == json.dumps(b2, sort_keys=True), f"bodies differ: {b1} vs {b2}"
    h1 = {k.lower(): v for k, v in r1.headers.items()}
    h2 = {k.lower(): v for k, v in r2.headers.items()}
    assert set(h1) == set(h2), f"header names differ: {sorted(set(h1) ^ set(h2))}"
    for name in h1:
        if name in ("date", "x-request-id"):
            continue
        if name == "content-length":
            assert int(h1[name]) - int(h2[name]) == len(rid1) - len(rid2), "Content-Length differs beyond request_id"
            continue
        assert h1[name] == h2[name], f"header {name!r} differs"
