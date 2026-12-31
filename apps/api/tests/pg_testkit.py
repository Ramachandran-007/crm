"""PostgreSQL side of the integration tests: a live API and row readers.

The API runs in this process behind a real uvicorn socket, built by ``bootstrap.build_runtime``, so
the startup guard and the real app role are part of every test. Rows are written and read as the
owner INSIDE the tenant's context (FORCE RLS binds the owner too): the app role cannot read
``audit_log``.

Needs ``REVENUEOS_APP_DATABASE_URL`` and ``REVENUEOS_MIGRATION_DATABASE_URL`` for a database named
``revenueos_test`` at schema 0005. **Use a throwaway database:** these tests leave audit rows and
moved goals, and a downgrade refuses while they exist (S02_DB_RELAY_DESIGN.md §2.7).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
import uvicorn
from api_testkit import claims
from sqlalchemy import Engine, create_engine, pool, text

from revenueos_api.app import create_app
from revenueos_api.bootstrap import build_runtime
from revenueos_api.jsonlog import JsonFormatter
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url

APP_ENV, OWNER_ENV = "REVENUEOS_APP_DATABASE_URL", "REVENUEOS_MIGRATION_DATABASE_URL"
TEST_DB = "revenueos_test"


def missing_database() -> str | None:
    """Why the integration tests cannot run, or ``None``."""
    missing = [v for v in (APP_ENV, OWNER_ENV) if not os.environ.get(v)]
    if missing:
        return f"BLOCKED: {', '.join(missing)} not set; needs a throwaway {TEST_DB} at schema 0005"
    return None


class Logs(logging.Handler):
    """Every record of the API's loggers, as the JSON line it would be on stdout."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))

    def of_request(self, request_id: str, event: str = "request") -> dict[str, Any]:
        """The record of one request. It is written just after the answer, so wait briefly."""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            for line in list(self.lines):
                record = json.loads(line)
                if record.get("request_id") == request_id and record.get("event") == event:
                    return record
            time.sleep(0.01)
        raise AssertionError(f"no {event} record for {request_id}")


@contextmanager
def live_api(logs: Logs, **env: str) -> Iterator[str]:
    """Yield the base URL of a running API."""
    full = {
        "REVENUEOS_ENV": "test",
        APP_ENV: os.environ[APP_ENV],
        OWNER_ENV: os.environ[OWNER_ENV],
        "REVENUEOS_DB_POOL_SIZE": "20",
        **env,
    }
    _settings, runtime = build_runtime(full)
    logger = logging.getLogger("revenueos_api")
    logger.setLevel("INFO")
    if logs not in logger.handlers:
        logger.addHandler(logs)
    config = uvicorn.Config(create_app(runtime), host="127.0.0.1", port=0, http="h11", loop="asyncio",
                            access_log=False, server_header=False, log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("the API did not start")
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(20)


def goal_body(marker: str = "integration") -> dict[str, Any]:
    return {
        "intent": f"Synthetic research goal {marker}",
        "goal_type": "research_accounts",
        "industry_pack": "b2b_technology_services@0.1.0",
        "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu, India"},
        "success": {"qualified_accounts": 30, "verified_meetings": 5},
        "execution": {
            "outbound_enabled": False,
            "max_research_sources": 100,
            "max_model_spend_minor": 20000,
            "currency": "INR",
            "deadline": (datetime.now(UTC) + timedelta(days=30)).replace(microsecond=0).isoformat(),
        },
    }


REASON = {"pause": "operator_request", "resume": "operator_request", "cancel": "operator_request"}


def command(name: str, version: int, reason: str | None = None) -> dict[str, Any]:
    return {"command": name, "expected_row_version": version, "reason_code": reason or REASON[name]}


def key() -> str:
    return "it-" + uuid.uuid4().hex


class Database:
    """Owner access inside a tenant's context."""

    def __init__(self) -> None:
        dsn = os.environ[OWNER_ENV]
        if urlsplit(dsn).path.lstrip("/") != TEST_DB or urlsplit(dsn).hostname != "127.0.0.1":
            raise RuntimeError(f"refusing: the integration tests write only to {TEST_DB} on 127.0.0.1")
        self.engine: Engine = create_engine(
            to_sqlalchemy_url(dsn), poolclass=pool.NullPool, connect_args={"application_name": "api-tests-owner"}
        )

    def run(self, tenant: uuid.UUID, sql: str, **params: Any) -> list[dict[str, Any]]:
        with tenant_transaction(self.engine, tenant) as conn:
            result = conn.execute(text(sql), params)
            return [dict(row) for row in result.mappings()] if result.returns_rows else []

    def tenant(self, status: str = "active") -> uuid.UUID:
        tid = new_id()
        self.run(tid, "INSERT INTO tenants (id, legal_name, region, status) VALUES (:id, :n, 'in-synthetic', :s)",
                 id=tid, n=f"Synthetic Tenant {tid.hex[-8:]}", s=status)
        return tid

    def set_status(self, tenant: uuid.UUID, status: str) -> None:
        self.run(tenant, "UPDATE tenants SET status = :s, updated_at = now() WHERE id = :t", s=status, t=tenant)

    def fixture_goal(self, tenant: uuid.UUID, status: str, *, interrupted: str | None = None, version: int = 5,
                     entered: str = "1 day", limit: int = 1) -> uuid.UUID:
        """A goal in a state the API alone cannot reach. It has no events. ``limit``: its own spend limit;
        the default is too little for one model call."""
        gid = new_id()
        self.run(
            tenant,
            "INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent,"
            " goal_spec, max_model_spend_minor, currency, deadline, policy_version, row_version,"
            " interrupted_status, status_entered_at) VALUES (:id, :t, :s, 'research_accounts',"
            " 'b2b_technology_services@0.1.0', 'synthetic-fixture', 'synthetic fixture goal', '{}', :l, 'INR',"
            " now() + interval '30 days', 'policy@0.0.0-s01', :v, :i, now() - CAST(:e AS interval))",
            id=gid, t=tenant, s=status, v=version, i=interrupted, e=entered, l=limit,
        )
        return gid

    def goal(self, tenant: uuid.UUID, goal_id: Any) -> dict[str, Any]:
        rows = self.run(tenant, "SELECT status, row_version, interrupted_status, status_entered_at, updated_at"
                                " FROM goals WHERE id = :g", g=uuid.UUID(str(goal_id)))
        return rows[0]

    def events(self, tenant: uuid.UUID, table: str = "domain_events") -> list[dict[str, Any]]:
        assert table in ("domain_events", "outbox_events")
        return self.run(
            tenant,
            "SELECT id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version,"
            " occurred_at, correlation_id, causation_id, actor_type, actor_id, trace_id, payload"
            f" FROM {table} ORDER BY aggregate_id, aggregate_version",  # noqa: S608 - fixed names above
        )

    def keys(self, tenant: uuid.UUID) -> list[dict[str, Any]]:
        return self.run(tenant, "SELECT idempotency_key, principal_id, request_fingerprint, goal_id,"
                                " response_status, response_summary FROM goal_requests ORDER BY id")

    def audits(self, tenant: uuid.UUID) -> list[dict[str, Any]]:
        return self.run(tenant, "SELECT * FROM audit_log ORDER BY occurred_at, id")

    def everything(self, tenant: uuid.UUID) -> dict[str, Any]:
        """All rows a command may touch, for "unchanged" checks."""
        return {
            "goals": self.run(tenant, "SELECT * FROM goals ORDER BY id"),
            "ledger": self.events(tenant),
            "outbox": self.events(tenant, "outbox_events"),
            "keys": self.keys(tenant),
        }


class Api:
    """HTTP client for one running API, plus the rows behind it."""

    def __init__(self, base: str, sign: Any, db: Database, logs: Logs) -> None:
        self.base, self._sign, self.db, self.logs = base, sign, db, logs
        self.http = httpx.Client(base_url=base, timeout=60, limits=httpx.Limits(max_connections=64))

    @contextmanager
    def another(self, **env: str) -> Iterator[Api]:
        """A second API on the same database with other settings, for example a fault point."""
        with live_api(self.logs, **env) as base:
            yield Api(base, self._sign, self.db, self.logs)

    def token(self, tenant: uuid.UUID, *roles: str, sub: str = "it-principal-1") -> str:
        return self.token_with(tenant, list(roles) or ["business_owner"], sub)

    def token_with(self, tenant: uuid.UUID, roles: list[str], sub: str = "it-principal-1") -> str:
        """Exactly these roles; the list may be empty."""
        return self._sign(claims(tenant_id=str(tenant), roles=roles, sub=sub))

    def post(self, path: str, tok: str | None, body: Any, k: str | None = None, *, raw: bytes | None = None,
             headers: list[tuple[str, str]] | None = None) -> httpx.Response:
        h = [("Content-Type", "application/json")]
        if tok is not None:
            h.append(("Authorization", f"Bearer {tok}"))
        if k is not None:
            h.append(("Idempotency-Key", k))
        content = raw if raw is not None else json.dumps(body).encode()
        return self.http.post(path, content=content, headers=h if headers is None else headers)

    def send(self, tok: str | None, goal_id: Any, body: Any, k: str | None = None, **kw: Any) -> httpx.Response:
        return self.post(f"/v1/goals/{goal_id}/commands", tok, body, k or key(), **kw)

    def create(self, tok: str, marker: str = "integration", k: str | None = None) -> uuid.UUID:
        r = self.post("/v1/goals", tok, goal_body(marker), k or key())
        assert r.status_code == 202, r.text
        return uuid.UUID(r.json()["goal_id"])

    def events(self, tok: str | None, goal_id: Any, query: str = "") -> httpx.Response:
        h = {} if tok is None else {"Authorization": f"Bearer {tok}"}
        return self.http.get(f"/v1/goals/{goal_id}/events{query}", headers=h)

    def goal(self, tok: str | None, goal_id: Any) -> httpx.Response:
        return self.http.get(f"/v1/goals/{goal_id}", headers={} if tok is None else {"Authorization": f"Bearer {tok}"})


def together(calls: list[Any]) -> list[Any]:
    """Run the callables at the same moment, one thread each, and return their results in order."""
    barrier = threading.Barrier(len(calls))

    def go(call: Any) -> Any:
        barrier.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool_:
        return list(pool_.map(go, calls))


def err(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, (r.status_code, r.text)
    data: dict[str, Any] = r.json()
    assert set(data) == {"code", "message", "request_id", "details"} and data["code"] == code, data
    assert r.headers["x-request-id"] == data["request_id"]
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert "server" not in r.headers
    if status != 422:
        assert data["details"] is None
    return data


def same(*responses: httpx.Response) -> None:
    """Equal status, body and headers, except the request id and the date."""
    seen = []
    for r in responses:
        headers = {k: v for k, v in r.headers.items() if k not in ("x-request-id", "date")}
        seen.append((r.status_code, {**r.json(), "request_id": ""}, headers))
    assert all(s == seen[0] for s in seen), seen
