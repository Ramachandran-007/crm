"""HTTP edge with a fake store (no DB): Q-9 ERROR_CHECK_ORDER, error shapes, 404/405, headers.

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

    def ping(self) -> None:
        self.calls.append("ping")

    def tenant_status(self, tenant_id: uuid.UUID) -> str | None:
        self.calls.append("tenant")
        return self.status.get(tenant_id)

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
        self.records[k] = StoredRequest(principal.sub, fingerprint, acc)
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
    assert [c.http_status for c in ERROR_CHECK_ORDER] == [413, 415, 401, 403, 429, 422, 409, 422]


def test_happy_path_replay_conflict(env) -> None:
    store, client, token, _ = env
    tok = token()
    r1 = post(client, tok)
    assert r1.status_code == 202, r1.text
    body = r1.json()
    assert set(body) == {"goal_id", "status", "event_id", "outbound_enabled", "next"}
    assert body["next"] == {"action": "poll", "href": f"/v1/goals/{body['goal_id']}"}
    store.calls.clear()
    r2 = post(client, tok)
    assert r2.status_code == 202 and r2.content == r1.content
    assert store.calls == ["tenant", "lookup"]  # replay answered by the read-only lookup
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
    assert store.calls == ["tenant", "lookup", "tenant", "lookup"]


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
