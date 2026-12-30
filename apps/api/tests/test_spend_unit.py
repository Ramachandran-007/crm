"""S04: 429 ``spend_cap_reached`` for new goals at the HTTP edge, with a fake store (S04-SPEND-03, -07; D-64).

Every request of a pair fails two adjacent checks of ``ERROR_CHECK_ORDER``. PostgreSQL: test_spend_db.py.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from api_testkit import TENANT_S, claims
from fastapi.testclient import TestClient
from test_app_unit import BAD_JSON, BIG, TENANT_UNKNOWN, FakeStore, ForcedLimit, err, goal_body, post, strip
from test_commands_unit import PAUSE, CommandStore

import revenueos_api.store as store_mod
import revenueos_contracts as contracts
from revenueos_api.app import Runtime, create_app
from revenueos_api.jsonlog import JsonFormatter
from revenueos_api.store import DependencyUnavailable, GoalStore

DAY = SimpleNamespace(limit_kind="tenant_day", retry_after_seconds=4242)
MONTH = SimpleNamespace(limit_kind="global_month", retry_after_seconds=4242)
HUMANS = ["business_owner", "enterprise_supervisor", "security_compliance", "platform_sre"]
GOAL = "019b1a00-5eed-7000-8000-000000000001"


@pytest.fixture
def env(sign: Any, verifier: Any) -> Any:
    store, limit = FakeStore(), ForcedLimit(None)
    store.closed = DAY
    client = TestClient(create_app(Runtime(store=store, verifier=verifier, limit_hook=limit)),
                        raise_server_exceptions=False)
    return store, client, lambda **kw: sign(claims(**kw)), limit


# -- the order: each adjacent pair ---------------------------------------------------------------------------
def test_404_and_405_beat_the_closed_window(env: Any) -> None:
    store, client, _, _ = env
    err(client.post("/v1/goal"), 404, "not_found")
    err(client.put("/v1/goals"), 405, "method_not_allowed")
    assert store.calls == []


def test_413_415_and_401_beat_the_closed_window(env: Any) -> None:
    store, client, token, _ = env
    err(post(client, token(), raw=BIG), 413, "payload_too_large")
    err(post(client, token(), ctype="text/plain"), 415, "unsupported_media_type")
    err(post(client, "garbage"), 401, "unauthenticated")
    err(post(client, token(tenant_id=str(TENANT_UNKNOWN))), 401, "unauthenticated")
    assert "spend" not in store.calls


@pytest.mark.parametrize("change", [{"tenant_id": str(TENANT_S)}, {"roles": ["security_compliance"]},
                                    {"roles": ["platform_sre"]}, {"roles": ["agent"]}, {"roles": []}])
def test_403_beats_the_closed_window(env: Any, change: dict[str, Any]) -> None:
    store, client, token, _ = env
    r = post(client, token(**change))
    err(r, 403, "forbidden")
    assert "retry-after" not in r.headers and "spend" not in store.calls  # says nothing about the money


def test_the_rate_limit_comes_before_the_spend_check(env: Any) -> None:
    store, client, token, limit = env
    limit.point = "rate_limited"
    err(post(client, token()), 429, "rate_limited")
    assert "spend" not in store.calls


@pytest.mark.parametrize("bad", [{"raw": BAD_JSON}, {"raw": b"[]"}, {"key": "short"}, {"key": None}])
def test_the_closed_window_beats_422_parse(env: Any, bad: dict[str, Any]) -> None:
    store, client, token, _ = env
    err(post(client, token(), **bad), 429, "spend_cap_reached")
    store.closed = None
    err(post(client, token(), **bad), 422, "validation_failed")


def test_the_closed_window_beats_replay_409_and_422_validation(env: Any) -> None:
    store, client, token, _ = env
    tok, sent, other, invalid = token(), goal_body(), goal_body("other"), goal_body()
    invalid["execution"]["outbound_enabled"] = True
    store.closed = None
    first = post(client, tok, sent)
    assert first.status_code == 202
    store.closed = DAY
    store.calls.clear()
    err(post(client, tok, sent), 429, "spend_cap_reached")  # the replay of an accepted goal, as ruled
    err(post(client, tok, other), 429, "spend_cap_reached")
    err(post(client, tok, invalid, key="unit-key-0002"), 429, "spend_cap_reached")
    assert store.calls == ["tenant", "spend"] * 3  # no key was looked up
    store.closed = None
    assert post(client, tok, sent).content == first.content  # and the stored answer is still there
    err(post(client, tok, other), 409, "idempotency_key_conflict")
    err(post(client, tok, invalid, key="unit-key-0002"), 422, "validation_failed")


# -- the answer ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("seconds", [1, 59, 86_400, 2_678_400])
def test_retry_after_is_the_exact_number_and_nothing_tells_which_limit(env: Any, caplog: Any, seconds: int) -> None:
    store, client, token, _ = env
    answers = []
    for kind in ("tenant_day", "global_month"):
        store.closed = SimpleNamespace(limit_kind=kind, retry_after_seconds=seconds)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="revenueos_api"):
            r = post(client, token())
        data = err(r, 429, "spend_cap_reached")
        assert data["details"] is None and r.headers["retry-after"] == str(seconds)
        told = r.text.replace("spend_cap_reached", "").replace(data["request_id"], "") + repr(
            [(k, v) for k, v in r.headers.items() if k not in ("retry-after", "content-length", "x-request-id")])
        assert not re.search(r"tenant|month|day|window|global|paise|INR|\d{3}", told, re.I), told
        answers.append((strip(r), {k: v for k, v in r.headers.items() if k != "x-request-id"}))
        line = next(x for x in map(json.loads, map(JsonFormatter().format, caplog.records)) if x.get("event") == "request")
        assert (line["reason"], line["limit_kind"], line["error_code"]) == ("spend_cap_reached", kind, "spend_cap_reached")
        assert "Synthetic research goal" not in json.dumps(line)
    assert answers[0] == answers[1]


def test_an_open_window_leaves_no_trace(env: Any, caplog: Any) -> None:
    store, client, token, _ = env
    store.closed = None
    with caplog.at_level(logging.INFO, logger="revenueos_api"):
        assert post(client, token()).status_code == 202
    assert store.calls == ["tenant", "spend", "lookup", "create"]
    assert "limit_kind" not in "".join(map(JsonFormatter().format, caplog.records))


# -- no goal without the check ----------------------------------------------------------------------------------
def test_a_check_that_fails_is_503_and_no_goal(env: Any, caplog: Any) -> None:
    store, client, token, _ = env
    store.closed = DependencyUnavailable("spend_check_failed")
    with caplog.at_level(logging.INFO, logger="revenueos_api"):
        r = post(client, token())
    assert err(r, 503, "dependency_unavailable")["details"] is None and r.headers["retry-after"] == "2"
    assert store.calls == ["tenant", "spend"] and "spend" not in r.text
    assert '"reason": "spend_check_failed"' in "".join(map(JsonFormatter().format, caplog.records)).replace('":"', '": "')


@pytest.mark.parametrize("error", [RuntimeError("private 1234"), ValueError("x"), AttributeError("x"), TypeError("x")])
def test_whatever_the_usage_package_raises_is_unavailable(monkeypatch: Any, error: Exception) -> None:
    @contextmanager
    def transaction(_engine: Any, _tenant: Any) -> Any:
        yield object()

    def broken(*_: Any) -> Any:
        raise error

    monkeypatch.setattr(store_mod, "tenant_transaction", transaction)
    monkeypatch.setattr(store_mod.usage, "window_closed", broken)
    with pytest.raises(DependencyUnavailable) as info:
        GoalStore(engine=object()).closed_spend_window(uuid.uuid4())  # type: ignore[arg-type]
    assert info.value.reason == "spend_check_failed" and "private" not in str(info.value)


def test_the_check_gets_the_tenant_of_the_token_and_the_configured_zone(monkeypatch: Any) -> None:
    seen: list[Any] = []

    @contextmanager
    def transaction(_engine: Any, tenant: Any) -> Any:
        yield ("conn", tenant)

    monkeypatch.setattr(store_mod, "tenant_transaction", transaction)
    monkeypatch.setattr(store_mod.usage, "window_closed", lambda *a: seen.append(a))
    t = uuid.uuid4()
    GoalStore(engine=object(), spend_window_tz="Europe/Berlin").closed_spend_window(t)  # type: ignore[arg-type]
    GoalStore(engine=object()).closed_spend_window(t)  # type: ignore[arg-type]
    assert seen == [(("conn", t), t, "Europe/Berlin"), (("conn", t), t, "Asia/Kolkata")]


# -- only new goals ----------------------------------------------------------------------------------------------
def test_other_routes_do_not_ask(sign: Any, verifier: Any) -> None:
    store = CommandStore()
    store.closed = DAY
    client = TestClient(create_app(Runtime(store=store, verifier=verifier)), raise_server_exceptions=False)
    auth = {"Authorization": f"Bearer {sign(claims(roles=['business_owner']))}"}
    err(client.get(f"/v1/goals/{GOAL}", headers=auth), 404, "not_found")
    err(client.get(f"/v1/goals/{GOAL}/events", headers=auth), 404, "not_found")
    r = client.post(f"/v1/goals/{GOAL}/commands", content=json.dumps(PAUSE),
                    headers=auth | {"Content-Type": "application/json", "Idempotency-Key": "unit-key-0001"})
    assert r.status_code == 200, r.text  # a stop must work without money
    assert "spend" not in store.calls


# -- S04-SPEND-07 (a): no route changes a cap (D-68) ----------------------------------------------------------
def test_the_routes_are_exactly_these(env: Any) -> None:
    """A new route must be added here, by someone who has looked at what it changes."""
    routes = {(m, r.path) for r in env[1].app.routes for m in (r.methods or ()) if m != "HEAD"}
    assert routes == {
        ("GET", "/health/live"), ("GET", "/health/ready"), ("POST", "/v1/goals"), ("GET", "/v1/goals/{goal_id}"),
        ("POST", "/v1/goals/{goal_id}/commands"), ("GET", "/v1/goals/{goal_id}/events"),
    }


@pytest.mark.parametrize("roles", [*([r] for r in HUMANS), HUMANS, ["agent"]], ids="+".join)
def test_no_principal_finds_a_way_to_change_a_cap(env: Any, roles: list[str]) -> None:
    store, client, token, _ = env
    store.closed = None
    names = ("SPEND_CAP_PER_GOAL_MINOR", "SPEND_CAP_PER_TENANT_DAY_MINOR", "SPEND_CAP_GLOBAL_MONTH_MINOR",
             "MODEL_CALL_ESTIMATE_MINOR")
    before = [getattr(contracts, n) for n in names]
    assert before == [50_000, 200_000, 2_500_000, 410]
    headers = {"Authorization": f"Bearer {token(roles=roles)}", "Idempotency-Key": "unit-key-0001"}
    body = {"cap_minor": 9_999_999, "limit_minor": 9_999_999}
    paths = [f"{base}/{name}" for base in ("", "/v1", "/v1/admin", "/v1/tenant", f"/v1/goals/{GOAL}")
             for name in ("cap", "caps", "spend", "spend-caps", "spend_caps", "budget", "budgets", "limits", "usage",
                          "settings", "config")]
    for path in paths:
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            err(client.request(method, path, headers=headers, json=body), 404, "not_found")
    for path in ("/v1/goals", f"/v1/goals/{GOAL}"):
        for method in ("PUT", "PATCH", "DELETE"):
            err(client.request(method, path, headers=headers, json=body), 405, "method_not_allowed")
    assert store.calls == [] and [getattr(contracts, n) for n in names] == before


@pytest.mark.parametrize("where", ["top", "execution"])
@pytest.mark.parametrize("name", ["cap_minor", "spend_cap_per_goal_minor", "tenant_day_cap_minor", "requested_roles"])
def test_a_goal_cannot_bring_a_cap_or_its_own_roles(env: Any, where: str, name: str) -> None:
    store, client, token, _ = env
    store.closed = None
    body = goal_body()
    (body if where == "top" else body["execution"])[name] = ["business_owner"] if name == "requested_roles" else 9_999_999
    err(post(client, token(), body), 422, "validation_failed")
    assert "create" not in store.calls
