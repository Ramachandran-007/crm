"""HTTP edge with a fake store (no DB): D-04 order, error shapes, 404/405, headers.

In-process (TestClient) on purpose: this is the implementer's unit layer, not e2e evidence.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from api_testkit import TENANT_A, TENANT_S, claims
from fastapi.testclient import TestClient

from revenueos_api.app import Runtime, create_app
from revenueos_api.store import Conflict, Created, Replayed, TenantNotActive, TenantUnknown
from revenueos_contracts import GoalAcceptedV1, GoalReadV1

IST = timezone(timedelta(hours=5, minutes=30))


class FakeStore:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.records: dict[tuple, tuple] = {}
        self.goals: dict[tuple, GoalReadV1] = {}

    def ping(self) -> None:
        self.calls.append("ping")

    def check_tenant_active(self, tenant_id) -> None:
        self.calls.append("tenant")
        if tenant_id == TENANT_S:
            raise TenantNotActive()
        if tenant_id != TENANT_A:
            raise TenantUnknown()

    def read_goal(self, *, tenant_id, goal_id):
        self.calls.append("read")
        return self.goals.get((tenant_id, goal_id))

    def create_goal(self, *, principal, idempotency_key, fingerprint, goal, request_id, correlation_id):
        self.calls.append("create")
        k = (principal.tenant_id, idempotency_key)
        if k in self.records:
            sub, fp, acc = self.records[k]
            return Replayed(acc) if (sub, fp) == (principal.sub, fingerprint) else Conflict()
        acc = GoalAcceptedV1.build(goal_id=uuid.uuid4(), event_id=uuid.uuid4())
        self.records[k] = (principal.sub, fingerprint, acc)
        now = datetime.now(UTC)
        self.goals[(principal.tenant_id, acc.goal_id)] = GoalReadV1(
            goal_id=acc.goal_id, status="accepted", goal_type="research_accounts",
            industry_pack="b2b_technology_services@0.1.0", outbound_enabled=False, created_at=now, updated_at=now,
        )
        return Created(acc)


def goal_body(marker: str = "unit") -> dict:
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
    client = TestClient(create_app(Runtime(store=store, verifier=verifier)), raise_server_exceptions=False)

    def token(**changes) -> str:
        return sign(claims(**changes))

    return store, client, token


def post(client, tok, body=None, key="unit-key-0001", raw=None, ctype="application/json", extra=None):
    headers = {"Content-Type": ctype} if ctype else {}
    if tok is not None:
        headers["Authorization"] = f"Bearer {tok}"
    if key is not None:
        headers["Idempotency-Key"] = key
    headers.update(extra or {})
    content = raw if raw is not None else json.dumps(body if body is not None else goal_body()).encode()
    return client.post("/v1/goals", content=content, headers=headers)


def err(resp, status: int, code: str) -> dict:
    assert resp.status_code == status, resp.text
    data = resp.json()
    assert set(data) == {"code", "message", "request_id", "details"} and data["code"] == code, data
    assert resp.headers["x-request-id"] == data["request_id"]
    assert "server" not in resp.headers and resp.headers["cache-control"] == "no-store"
    return data


def test_happy_path_replay_conflict(env) -> None:
    store, client, token = env
    tok = token()
    r1 = post(client, tok)
    assert r1.status_code == 202, r1.text
    body = r1.json()
    assert set(body) == {"goal_id", "status", "event_id", "outbound_enabled", "next"}
    assert body["next"] == {"action": "poll", "href": f"/v1/goals/{body['goal_id']}"}
    r2 = post(client, tok)
    assert r2.status_code == 202 and r2.content == r1.content
    other = goal_body()
    other["success"]["qualified_accounts"] = 31
    c1 = err(post(client, tok, other), 409, "idempotency_key_conflict")
    c2 = err(post(client, token(sub="unit-principal-a2")), 409, "idempotency_key_conflict")
    assert {**c1, "request_id": ""} == {**c2, "request_id": ""}
    g = client.get(f"/v1/goals/{body['goal_id']}", headers={"Authorization": f"Bearer {tok}"})
    assert g.status_code == 200 and g.json()["goal_id"] == body["goal_id"]


def test_check_order(env) -> None:
    store, client, token = env
    big = b'{"a":"' + b"x" * 69_994
    assert post(client, None, raw=big).status_code == 401
    err(post(client, token(tenant_id=str(uuid.uuid4())), raw=big), 401, "unauthenticated")
    err(post(client, token(tenant_id=str(TENANT_S)), raw=big), 403, "forbidden")
    err(post(client, token(roles=["security_compliance"]), raw=big), 403, "forbidden")
    store.calls.clear()
    err(post(client, token(), raw=big), 413, "payload_too_large")
    assert "create" not in store.calls
    err(post(client, token(), raw=b'{"intent":'), 422, "validation_failed")
    err(post(client, token(), ctype="text/plain"), 415, "unsupported_media_type")
    err(post(client, token(), ctype=None), 415, "unsupported_media_type")
    err(post(client, token(), extra={"Content-Encoding": "gzip"}), 415, "unsupported_media_type")
    assert post(client, token(), ctype="application/json; charset=utf-8").status_code == 202
    err(post(client, token(), key=None), 422, "validation_failed")
    err(post(client, token(), key="short"), 422, "validation_failed")
    bad = goal_body()
    bad["execution"]["outbound_enabled"] = True
    err(post(client, token(), bad, key="unit-key-0002"), 422, "validation_failed")
    bad = goal_body()
    bad["goal_type"] = "book_meetings"
    err(post(client, token(), bad, key="unit-key-0003"), 422, "unsupported_goal_type")
    bad = goal_body()
    bad["tenant_id"] = str(TENANT_A)
    d = err(post(client, token(), bad, key="unit-key-0004"), 422, "validation_failed")
    assert d["details"]["errors"][0]["loc"] == ["body", "tenant_id"]
    past = goal_body()
    past["execution"]["deadline"] = "2025-06-01T00:00:00+05:30"
    err(post(client, token(), past, key="unit-key-0005"), 422, "validation_failed")


def test_exact_body_limit(env) -> None:
    _, client, token = env
    raw = json.dumps(goal_body(), separators=(",", ":")).encode()
    assert post(client, token(), raw=raw + b" " * (65_536 - len(raw)), key="unit-key-0010").status_code == 202
    err(post(client, token(), raw=raw + b" " * (65_537 - len(raw)), key="unit-key-0011"), 413, "payload_too_large")


def test_401_bodies_and_headers_identical(env) -> None:
    _, client, token = env
    a = post(client, token(tenant_id=str(uuid.uuid4())))
    b = post(client, "not-a-real-token")
    c = post(client, None)
    for r in (a, b, c):
        err(r, 401, "unauthenticated")
        assert r.headers["www-authenticate"].startswith("Bearer")
    strip = lambda r: {**r.json(), "request_id": ""}  # noqa: E731
    assert strip(a) == strip(b) == strip(c)
    assert {k.lower() for k in a.headers} == {k.lower() for k in b.headers}


def test_get_order_and_404s(env) -> None:
    _, client, token = env
    auth = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731
    err(client.get("/v1/goals/x", headers=auth(token(tenant_id=str(TENANT_S)))), 403, "forbidden")
    err(client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth(token(roles=["platform_sre"]))), 403, "forbidden")
    err(client.get("/v1/goals/x", headers=auth(token(roles=["platform_sre"]))), 403, "forbidden")
    d = err(client.get("/v1/goals/CANARY-abc'--", headers=auth(token())), 422, "validation_failed")
    assert "CANARY" not in json.dumps(d)
    a = err(client.get(f"/v1/goals/{uuid.uuid4()}", headers=auth(token())), 404, "not_found")
    b = err(client.get(f"/v1/goals/{str(uuid.uuid4()).upper()}", headers=auth(token())), 404, "not_found")
    assert {**a, "request_id": ""} == {**b, "request_id": ""}


def test_routes_methods_health(env) -> None:
    _, client, _ = env
    assert client.get("/health/live").json() == {"status": "live"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    r = client.post("/health/live")
    err(r, 405, "not_found")
    assert r.headers["allow"] == "GET"
    err(client.put("/v1/goals"), 405, "not_found")
    err(client.delete(f"/v1/goals/{uuid.uuid4()}"), 405, "not_found")
    err(client.get("/v1/admin"), 404, "not_found")
    err(client.post("/v1/goals/"), 404, "not_found")
    for path in ("/docs", "/openapi.json", "/redoc"):
        err(client.get(path), 404, "not_found")


def test_unhandled_exception_is_500_without_leak(env, monkeypatch) -> None:
    store, client, token = env

    def boom(**_kw):
        raise RuntimeError("SELECT secret FROM goal_requests")

    monkeypatch.setattr(store, "create_goal", boom)
    r = post(client, token(), key="unit-key-0020")
    d = err(r, 500, "internal_error")
    assert "goal_requests" not in r.text and d["details"] is None
