"""HTTP edge with a fake store (no DB): Q-71 (Q-9) ERROR_CHECK_ORDER, error shapes, 404/405, headers.

In-process (TestClient) on purpose: this is the implementer's unit layer, NOT e2e evidence
(S01_SECURITY_TEST_LIST §2.1). Rebuilt from the WIP, whose order test asserted the retired D-04
order (auth before 413/415, validation before the idempotency lookup).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from api_testkit import TENANT_A, TENANT_S, claims
from fastapi.testclient import TestClient

from revenueos_api.app import Runtime, create_app
from revenueos_api.store import Conflict, Created, StoredRequest, decide_existing
from revenueos_contracts import ERROR_CHECK_ORDER, GoalAcceptedV1, GoalReadV1

IST = timezone(timedelta(hours=5, minutes=30))
TENANT_UNKNOWN = uuid.UUID("019b1a00-5eed-7000-8000-0000000000ff")


class FakeStore:
    """Same contract as GoalStore; records the order of store calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.records: dict[tuple[uuid.UUID, str], StoredRequest] = {}
        self.goals: dict[tuple[uuid.UUID, uuid.UUID], GoalReadV1] = {}
        self.status = {TENANT_A: "active", TENANT_S: "suspended"}
        self.closed: Any = None  # the spend window that is closed (S04)

    def ping(self) -> None:
        self.calls.append("ping")

    def tenant_status(self, tenant_id: uuid.UUID) -> str | None:
        self.calls.append("tenant")
        return self.status.get(tenant_id)

    def closed_spend_window(self, tenant_id: uuid.UUID) -> Any:
        self.calls.append("spend")
        if isinstance(self.closed, Exception):
            raise self.closed
        return self.closed

    def lookup_request(self, *, tenant_id: uuid.UUID, idempotency_key: str) -> StoredRequest | None:
        self.calls.append("lookup")
        return self.records.get((tenant_id, idempotency_key))

    def read_goal(self, *, tenant_id: uuid.UUID, goal_id: uuid.UUID) -> GoalReadV1 | None:
        self.calls.append("read")
        return self.goals.get((tenant_id, goal_id))

    def create_goal(self, *, principal: Any, idempotency_key: str, fingerprint: str, goal: Any,
                    request_id: str, correlation_id: uuid.UUID) -> Any:
        self.calls.append("create")
        k = (principal.tenant_id, idempotency_key)
        if k in self.records:
            return decide_existing(self.records[k], principal_sub=principal.sub, fingerprint=fingerprint)
        acc = GoalAcceptedV1.build(goal_id=uuid.uuid4(), event_id=uuid.uuid4())
        self.records[k] = StoredRequest(principal.sub, fingerprint, 202, acc.model_dump(mode="json"))
        now = datetime.now(UTC)
        self.goals[(principal.tenant_id, acc.goal_id)] = GoalReadV1(
            goal_id=acc.goal_id, status="accepted", goal_type="research_accounts",
            industry_pack="b2b_technology_services@0.1.0", outbound_enabled=False, created_at=now, updated_at=now,
        )
        return Created(acc)


class ForcedLimit:
    def __init__(self, point: str | None) -> None:
        self.point = point

    def forced_limit(self) -> str | None:
        return self.point


def goal_body(marker: str = "unit") -> dict[str, Any]:
    return {
        "intent": f"Synthetic research goal {marker} café",
        "goal_type": "research_accounts",
        "industry_pack": "b2b_technology_services@0.1.0",
        "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu, India"},
        "success": {"qualified_accounts": 30, "verified_meetings": 5},
        "execution": {
            "outbound_enabled": False,
            "max_research_sources": 100,
            "max_model_spend_minor": 20000,
            "currency": "INR",
            "deadline": (datetime.now(IST) + timedelta(days=30)).replace(microsecond=0).isoformat(),
        },
    }


@pytest.fixture
def env(sign, verifier):
    store = FakeStore()
    limit = ForcedLimit(None)
    client = TestClient(create_app(Runtime(store=store, verifier=verifier, limit_hook=limit)),
                        raise_server_exceptions=False)

    def token(**changes: Any) -> str:
        return sign(claims(**changes))

    return store, client, token, limit


def post(client, tok, body=None, key="unit-key-0001", raw=None, ctype="application/json", extra=None):
    headers = {"Content-Type": ctype} if ctype else {}
    if tok is not None:
        headers["Authorization"] = f"Bearer {tok}"
    if key is not None:
        headers["Idempotency-Key"] = key
    headers.update(extra or {})
    content = raw if raw is not None else json.dumps(body if body is not None else goal_body()).encode()
    return client.post("/v1/goals", content=content, headers=headers)


def err(resp, status: int, code: str) -> dict[str, Any]:
    assert resp.status_code == status, resp.text
    data = resp.json()
    assert set(data) == {"code", "message", "request_id", "details"} and data["code"] == code, data
    assert resp.headers["x-request-id"] == data["request_id"]
    assert "server" not in resp.headers and resp.headers["cache-control"] == "no-store"
    return data


def strip(resp) -> dict[str, Any]:
    return {**resp.json(), "request_id": ""}


BIG = b'{"a":"' + b"x" * 69_994  # > 64 KiB, not JSON
BAD_JSON = b'{"intent":'


def test_contract_order_is_the_one_implemented() -> None:
    # contracts 0.3.1: routing (404, 405) precedes the Q-71 (Q-9) order.
    assert [c.http_status for c in ERROR_CHECK_ORDER] == [404, 405, 413, 415, 401, 403, 429, 422, 409, 422]
    assert [c.step for c in ERROR_CHECK_ORDER][:3] == ["route", "method", "body_size"]


def test_happy_path_replay_conflict(env) -> None:
    store, client, token, _ = env
    tok, sent = token(), goal_body()  # one body: its deadline depends on the second in which it is made
    r1 = post(client, tok, sent)
    assert r1.status_code == 202, r1.text
    body = r1.json()
    assert set(body) == {"goal_id", "status", "event_id", "outbound_enabled", "next"}
    assert body["next"] == {"action": "poll", "href": f"/v1/goals/{body['goal_id']}"}
    store.calls.clear()
    r2 = post(client, tok, sent)
    assert r2.status_code == 202 and r2.content == r1.content
    assert store.calls == ["tenant", "spend", "lookup"]  # replay answered by the read-only lookup
    other = goal_body()
    other["success"]["qualified_accounts"] = 31
    c1 = err(post(client, tok, other), 409, "idempotency_key_conflict")
    c2 = err(post(client, token(sub="unit-principal-a2")), 409, "idempotency_key_conflict")
    assert {**c1, "request_id": ""} == {**c2, "request_id": ""}
    g = client.get(f"/v1/goals/{body['goal_id']}", headers={"Authorization": f"Bearer {tok}"})
    assert g.status_code == 200 and g.json()["goal_id"] == body["goal_id"]


def test_race_loser_inside_create_gets_conflict(env, monkeypatch) -> None:
    store, client, token, _ = env
    monkeypatch.setattr(store, "create_goal", lambda **_kw: Conflict())
    err(post(client, token(), key="unit-key-race"), 409, "idempotency_key_conflict")


# -- HTTP_ERRORS.md §2.5 adjacent pairs (each request fails two adjacent checks) ---------------
def test_pair_413_beats_415_and_401(env) -> None:
    store, client, token, _ = env
    err(post(client, None, raw=BIG, ctype="text/plain"), 413, "payload_too_large")
    err(post(client, "garbage", raw=BIG), 413, "payload_too_large")
    err(post(client, token(tenant_id=str(TENANT_S)), raw=BIG), 413, "payload_too_large")
    assert store.calls == []  # no DB touched before 413


def test_pair_415_beats_401(env) -> None:
    store, client, _, _ = env
    err(post(client, None, ctype="text/plain"), 415, "unsupported_media_type")
    err(post(client, "garbage", ctype=None), 415, "unsupported_media_type")
    err(post(client, None, extra={"Content-Encoding": "gzip"}), 415, "unsupported_media_type")
    assert store.calls == []


def test_pair_401_beats_403(env) -> None:
    _, client, token, _ = env
    err(post(client, None, raw=BAD_JSON), 401, "unauthenticated")
    err(post(client, token(tenant_id=str(TENANT_UNKNOWN)), raw=BAD_JSON), 401, "unauthenticated")


def test_pair_403_beats_429_422_409(env) -> None:
    store, client, token, limit = env
    tok = token()
    assert post(client, tok, key="unit-key-403").status_code == 202
    limit.point = "rate_limited"
    s = token(tenant_id=str(TENANT_S))
    store.calls.clear()
    err(post(client, s, raw=BAD_JSON), 403, "forbidden")
    err(post(client, s, key="unit-key-403"), 403, "forbidden")  # D-04 property: 403 before lookup
    err(post(client, token(roles=["security_compliance"]), key="unit-key-403"), 403, "forbidden")
    assert "lookup" not in store.calls and "create" not in store.calls


@pytest.mark.parametrize("point,code", [("rate_limited", "rate_limited"), ("spend_cap_reached", "spend_cap_reached")])
def test_pair_429_beats_422_and_409(env, point: str, code: str) -> None:
    store, client, token, limit = env
    limit.point = point
    r = post(client, token(), raw=BAD_JSON)
    err(r, 429, code)
    assert r.headers["retry-after"].isdigit()
    err(post(client, token(), key="bad key"), 429, code)
    assert "lookup" not in store.calls


def test_pair_parse_422_beats_409(env) -> None:
    store, client, token, _ = env
    tok = token()
    assert post(client, tok, key="unit-key-0409").status_code == 202
    store.calls.clear()
    err(post(client, tok, raw=BAD_JSON, key="unit-key-0409"), 422, "validation_failed")
    err(post(client, tok, raw=b'{"a":1.0}', key="unit-key-0409"), 422, "validation_failed")
    err(post(client, tok, raw=b'{"a":1,"a":2}', key="unit-key-0409"), 422, "validation_failed")
    err(post(client, tok, key="short"), 422, "validation_failed")
    err(post(client, tok, key=None), 422, "validation_failed")
    assert "lookup" not in store.calls


def test_pair_409_beats_validation_422(env) -> None:
    store, client, token, _ = env
    tok = token()
    assert post(client, tok, key="unit-key-v409").status_code == 202
    bad = goal_body()
    bad["execution"]["outbound_enabled"] = True
    store.calls.clear()
    err(post(client, tok, bad, key="unit-key-v409"), 409, "idempotency_key_conflict")
    bad["goal_type"] = "book_meetings"
    err(post(client, tok, bad, key="unit-key-v409"), 409, "idempotency_key_conflict")
    assert store.calls == ["tenant", "spend", "lookup"] * 2


def test_validation_422s_on_fresh_keys(env) -> None:
    store, client, token, _ = env
    tok = token()
    bad = goal_body()
    bad["execution"]["outbound_enabled"] = True
    err(post(client, tok, bad, key="unit-key-0002"), 422, "validation_failed")
    bad = goal_body()
    bad["goal_type"] = "book_meetings"
    err(post(client, tok, bad, key="unit-key-0003"), 422, "unsupported_goal_type")
    bad = goal_body()
    bad["tenant_id"] = str(TENANT_A)
    d = err(post(client, tok, bad, key="unit-key-0004"), 422, "validation_failed")
    assert d["details"]["errors"][0]["loc"] == ["body", "tenant_id"]
    past = goal_body()
    past["execution"]["deadline"] = "2025-06-01T00:00:00+05:30"
    err(post(client, tok, past, key="unit-key-0005"), 422, "validation_failed")
    canary = goal_body()
    canary["intent"] = "CANARY-7731 ‮"
    d = err(post(client, tok, canary, key="unit-key-0006"), 422, "validation_failed")
    assert "CANARY-7731" not in json.dumps(d)
    assert "create" not in store.calls
    assert post(client, tok, ctype="application/json; charset=utf-8", key="unit-key-0007").status_code == 202


def test_exact_body_limit(env) -> None:
    _, client, token, _ = env
    raw = json.dumps(goal_body(), separators=(",", ":")).encode()
    assert post(client, token(), raw=raw + b" " * (65_536 - len(raw)), key="unit-key-0010").status_code == 202
    err(post(client, token(), raw=raw + b" " * (65_537 - len(raw)), key="unit-key-0011"), 413, "payload_too_large")


def test_401_bodies_and_headers_identical(env) -> None:
    _, client, token, _ = env
    a = post(client, token(tenant_id=str(TENANT_UNKNOWN)))
    b = post(client, "not-a-real-token")
    c = post(client, None)
    for r in (a, b, c):
        err(r, 401, "unauthenticated")
        assert r.headers["www-authenticate"].startswith("Bearer")
    assert strip(a) == strip(b) == strip(c)
    assert {k.lower() for k in a.headers} == {k.lower() for k in b.headers}


def test_get_order_and_404s(env) -> None:
    _, client, token, _ = env

    def auth(t: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {t}"}

    err(client.get("/v1/goals/x", headers=auth(token(tenant_id=str(TENANT_S)))), 403, "forbidden")
    err(client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth(token(roles=["platform_sre"]))), 403, "forbidden")
    err(client.get("/v1/goals/x", headers=auth(token(roles=["platform_sre"]))), 403, "forbidden")
    d = err(client.get("/v1/goals/CANARY-abc'--", headers=auth(token())), 422, "validation_failed")
    assert "CANARY" not in json.dumps(d)
    a = client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth(token()))
    b = client.get(f"/v1/goals/{str(uuid.uuid4()).upper()}", headers=auth(token()))
    err(a, 404, "not_found")
    err(b, 404, "not_found")
    assert strip(a) == strip(b)
    ro = client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth(token(roles=["security_compliance"])))
    err(ro, 404, "not_found")  # goal.read allowed for security_compliance


def test_routes_methods_health(env) -> None:
    _, client, _, _ = env
    assert client.get("/health/live").json() == {"status": "live"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    err(client.get("/v1/admin"), 404, "not_found")
    err(client.post("/v1/goals/"), 404, "not_found")
    for path in ("/docs", "/openapi.json", "/redoc"):
        err(client.get(path), 404, "not_found")


# -- 405 method_not_allowed (Q-66 (ADR-Q7) owner override, contracts 0.3.1) ------------------------------
ALLOW = {
    "/health/live": "GET",
    "/health/ready": "GET",
    "/v1/goals": "POST",
    "/v1/goals/019b1a00-5eed-7000-8000-000000000001": "GET",
    "/v1/goals/019b1a00-5eed-7000-8000-000000000001/commands": "POST",  # S02
    "/v1/goals/019b1a00-5eed-7000-8000-000000000001/events": "GET",  # S02
}


METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "BREW")
UNSERVED = [(path, m) for path in sorted(ALLOW) for m in METHODS if m != ALLOW[path]]


@pytest.mark.parametrize("path,method", UNSERVED)
def test_405_method_not_allowed_with_allow(env, path: str, method: str) -> None:
    store, client, _, _ = env
    r = client.request(method, path)
    assert r.status_code == 405, r.text
    assert r.headers["allow"] == ALLOW[path]
    if method != "HEAD":  # a HEAD response has no body on the wire
        d = err(r, 405, "method_not_allowed")
        assert d["details"] is None and d["message"] == "Method not allowed for this resource."
    assert "retry-after" not in r.headers and "www-authenticate" not in r.headers
    assert store.calls == []  # decided by the router: no tenant state, no DB


def test_unknown_path_is_404_for_every_method_never_405(env) -> None:
    _, client, _, _ = env
    for method in ("GET", "POST", "PUT", "DELETE", "BREW"):
        r = client.request(method, "/v1/unknown")
        err(r, 404, "not_found")
        assert "allow" not in r.headers


def test_405_bodies_identical_and_leak_nothing(env) -> None:
    _, client, token, _ = env
    others = [client.get(f"/v1/goals/{uuid.uuid4()}/commands"), client.post(f"/v1/goals/{uuid.uuid4()}/events")]  # S02
    a = client.put("/v1/goals", headers={"Authorization": f"Bearer {token()}"}, content=b'{"intent":"CANARY-405"}')
    b = client.delete(f"/v1/goals/{uuid.uuid4()}")
    err(a, 405, "method_not_allowed")
    err(b, 405, "method_not_allowed")
    assert strip(a) == strip(b) and "CANARY" not in a.text
    for other in others:
        err(other, 405, "method_not_allowed")
        assert strip(other) == strip(a)


def test_405_is_decided_before_any_body_check(env) -> None:
    """Routing precedes body_size/content_type/authn: an oversized, wrongly typed, unauthenticated
    PUT to /v1/goals is 405, not 413/415/401."""
    store, client, _, _ = env
    r = client.put("/v1/goals", content=BIG, headers={"Content-Type": "text/plain"})
    err(r, 405, "method_not_allowed")
    assert r.headers["allow"] == "POST" and store.calls == []


def test_rows_r_b_and_r_d(env) -> None:
    """HTTP_ERRORS §2.5 R-b (405 beats 413/415/401) and R-d (405 beats 401/403), app level."""
    store, client, token, _ = env
    r = client.post(f"/v1/goals/{uuid.uuid4()}", content=b"x" * 65_537, headers={"Content-Type": "text/plain"})
    err(r, 405, "method_not_allowed")
    assert r.headers["allow"] == "GET"
    for headers in ({}, {"Authorization": f"Bearer {token(tenant_id=str(TENANT_S))}"}):
        r = client.put("/v1/goals", json=goal_body(), headers=headers)
        err(r, 405, "method_not_allowed")
        assert r.headers["allow"] == "POST"
    assert store.calls == []


def test_405_reads_no_body_byte() -> None:
    """ASGI level: the app answers 405 without calling ``receive`` for the request body."""
    import asyncio

    from revenueos_api.dev.synthetic_key import SYNTHETIC_PUBLIC_KEY_PATH
    from revenueos_api.keys import load_verification_key
    from revenueos_api.tokens import TokenVerifierConfig

    verifier = TokenVerifierConfig(key=load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH), issuer="example-iss",
                                   audience="example-aud", kid="example-kid", skew_seconds=0,
                                   max_lifetime_seconds=900)
    app = create_app(Runtime(store=FakeStore(), verifier=verifier))
    received: list[Any] = []
    sent: list[Any] = []

    async def receive() -> Any:
        received.append(1)
        return {"type": "http.request", "body": b"x" * 70_000, "more_body": False}

    async def send(message: Any) -> None:
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "PUT",
             "scheme": "http", "path": "/v1/goals", "raw_path": b"/v1/goals", "query_string": b"",
             "root_path": "", "headers": [(b"content-length", b"70000")], "client": ("127.0.0.1", 1),
             "server": ("127.0.0.1", 80)}
    asyncio.run(app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 405 and received == []


def test_unhandled_exception_is_500_without_leak(env, monkeypatch) -> None:
    store, client, token, _ = env

    def boom(**_kw: Any) -> Any:
        raise RuntimeError("SELECT secret FROM goal_requests")

    monkeypatch.setattr(store, "create_goal", boom)
    r = post(client, token(), key="unit-key-0020")
    d = err(r, 500, "internal_error")
    assert "goal_requests" not in r.text and d["details"] is None


def test_logs_never_carry_intent_token_or_body(env, capsys) -> None:
    _, client, token, _ = env
    tok = token()
    body = goal_body("LOGCANARY-5150")
    post(client, tok, body, key="unit-key-log1")
    post(client, tok, raw=b'{"intent":"LOGCANARY-5150"', key="unit-key-log2")
    out = capsys.readouterr()
    text = out.out + out.err
    assert "LOGCANARY" not in text and tok not in text and "unit-key-log" not in text


# -- SR-05: the injected DB fault (FI-001) is exactly 503 dependency_unavailable + Retry-After ----
def test_injected_db_fault_is_exactly_503_with_retry_after(env, monkeypatch) -> None:
    from revenueos_api.fault_inject import InjectedFault

    store, client, token, _ = env

    def fault(**_kw: Any) -> Any:
        raise InjectedFault()

    monkeypatch.setattr(store, "create_goal", fault)
    r = post(client, token(), key="unit-key-fi001")
    d = err(r, 503, "dependency_unavailable")
    assert d["details"] is None
    assert r.headers["retry-after"].isdigit() and 1 <= int(r.headers["retry-after"]) <= 60
    assert "injected" not in r.text.lower() and "fault" not in r.text.lower()


def test_injected_db_fault_access_log_marks_it_forced(env, monkeypatch, capsys) -> None:
    from revenueos_api.fault_inject import InjectedFault
    from revenueos_api.jsonlog import configure_logging

    configure_logging("INFO")
    store, client, token, _ = env
    monkeypatch.setattr(store, "create_goal", lambda **_kw: (_ for _ in ()).throw(InjectedFault()))
    capsys.readouterr()
    post(client, token(), key="unit-key-fi001-log")
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    access = [r for r in records if r.get("event") == "request" and r.get("status") == 503]
    assert access and access[-1]["reason"] == "injected_db_fault"
    assert access[-1]["error_code"] == "dependency_unavailable"


# -- Q-71 (Q-9) condition for the Q-89 (BE-Q2) deferral: the 64 KiB limit counts bytes ACTUALLY READ -------------
def _asgi_post(chunks: list[bytes], headers: list[tuple[bytes, bytes]], verifier) -> tuple[int, int]:
    """Drive the ASGI app directly so the declared Content-Length can lie. Returns
    (status, number of body chunks the app pulled)."""
    import asyncio

    app = create_app(Runtime(store=FakeStore(), verifier=verifier))
    pending = list(chunks)
    pulled = [0]
    sent: list[Any] = []

    async def receive() -> Any:
        if not pending:
            return {"type": "http.disconnect"}
        pulled[0] += 1
        chunk = pending.pop(0)
        return {"type": "http.request", "body": chunk, "more_body": bool(pending)}

    async def send(message: Any) -> None:
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": "/v1/goals", "raw_path": b"/v1/goals", "query_string": b"",
             "root_path": "", "headers": headers, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80)}
    asyncio.run(app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    return start["status"], pulled[0]


@pytest.mark.parametrize("declared", [b"10", b"0", b"65536", None])
def test_false_content_length_cannot_bypass_the_64kib_limit(verifier, declared: bytes | None) -> None:
    """The declared Content-Length is only a fast path: the cap counts the bytes received."""
    headers = [(b"content-type", b"text/plain")]  # would be 415 if the size step were skipped
    if declared is not None:
        headers.append((b"content-length", declared))
    status, pulled = _asgi_post([b"x" * 16_384] * 5, headers, verifier)  # 81,920 bytes actually sent
    assert status == 413
    assert pulled == 5  # it stopped at the chunk that crossed 65,536, not before


def test_exactly_64kib_streamed_with_lying_length_passes_the_size_step(verifier) -> None:
    status, _ = _asgi_post([b"x" * 32_768, b"x" * 32_768], [(b"content-type", b"text/plain"),
                                                              (b"content-length", b"1")], verifier)
    assert status == 415  # 65,536 bytes: not over the limit, so the next step (415) answers


def test_read_body_capped_counts_received_bytes() -> None:
    import asyncio

    from revenueos_api.errors import ApiError
    from revenueos_api.http_checks import MAX_BODY_BYTES, read_body_capped

    async def gen(sizes: list[int]):
        for n in sizes:
            yield b"y" * n

    assert len(asyncio.run(read_body_capped(gen([MAX_BODY_BYTES])))) == MAX_BODY_BYTES
    assert len(asyncio.run(read_body_capped(gen([1] * MAX_BODY_BYTES + [0])))) == MAX_BODY_BYTES
    for sizes in ([MAX_BODY_BYTES + 1], [MAX_BODY_BYTES, 1], [1] * (MAX_BODY_BYTES + 1)):
        with pytest.raises(ApiError) as info:
            asyncio.run(read_body_capped(gen(sizes)))
        assert info.value.status == 413 and info.value.reason == "body_over_limit"


# -- Q-90 (BE-Q1) forced-429 hook: GET honours rate_limited only (spend caps apply to new goals) -----------
def test_forced_limits_on_get(env) -> None:
    _, client, token, limit = env
    auth = {"Authorization": f"Bearer {token()}"}
    limit.point = "rate_limited"
    r = client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth)
    err(r, 429, "rate_limited")
    assert r.headers["retry-after"].isdigit()
    limit.point = "spend_cap_reached"
    err(client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth), 404, "not_found")
    # 401 and 403 still win over a forced 429 (Q-71 (Q-9) order).
    err(client.get(f"/v1/goals/{uuid.uuid4()}"), 401, "unauthenticated")
    limit.point = "rate_limited"
    err(client.get(f"/v1/goals/{uuid.uuid4()}", headers={"Authorization": f"Bearer {token(tenant_id=str(TENANT_S))}"}),
        403, "forbidden")
