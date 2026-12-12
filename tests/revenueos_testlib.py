"""Shared helpers for the Revenue OS S01 black-box acceptance suite.

Owned by the QA workstream (tests/**). This module deliberately does NOT import
any implementation code: the API is exercised over HTTP (httpx) and the database
is inspected read-only (psycopg). That keeps the tests an independent check of
the implementation rather than a mirror of it.

SINGLE PLACE TO ADJUST SCHEMA GUESSES: ``SCHEMA`` below. Every SQL statement in
the suite takes table/column names from it. If the S01 migration chooses
different names, change them here and nowhere else.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

# ---------------------------------------------------------------------------
# Schema map (guesses isolated here). Source: blueprint §9.2 + S00 shared
# conventions. Columns marked GUESS are not fixed by the conventions table.
# ---------------------------------------------------------------------------
SCHEMA: dict[str, dict[str, str]] = {
    "tenants": {
        "table": "tenants",
        "id": "id",
    },
    "goals": {
        "table": "goals",
        "id": "id",
        "tenant_id": "tenant_id",
        "status": "status",  # GUESS (blueprint §9.2)
    },
    "goal_requests": {
        "table": "goal_requests",
        "tenant_id": "tenant_id",
        "idempotency_key": "idempotency_key",
        "request_hash": "request_hash",
        "goal_id": "goal_id",
        "response": "response",  # conventions list it; blueprint §9.2 DDL omits it
    },
    "outbox_events": {
        "table": "outbox_events",
        "id": "id",
        "tenant_id": "tenant_id",
        "aggregate_id": "aggregate_id",
        "event_type": "event_type",
        "payload": "payload",
    },
}

GOAL_CREATED_EVENT_TYPE = "goal.created"

ERROR_KEYS = {"code", "message", "request_id", "details"}

# Strings that must never appear in an error body (stack traces, driver/ORM
# names, raw SQL). Lower-cased comparison.
LEAK_MARKERS = (
    "traceback",
    "psycopg",
    "sqlalchemy",
    "asyncpg",
    "insert into",
    "select ",
    "duplicate key value",
    'file "/',
)

KEY_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"

# RFC 2606 / RFC 6761 reserved names: the only email domains allowed in seeds.
SYNTHETIC_EMAIL_DOMAINS = re.compile(
    r"@([a-z0-9-]+\.)*(example\.(com|org|net)|[a-z0-9-]+\.(test|example|invalid|localhost))$",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------
REQUIRED_ENV = (
    "REVENUEOS_API_URL",
    "REVENUEOS_DATABASE_URL",
    "REVENUEOS_TOKEN_TENANT_A",
    "REVENUEOS_TOKEN_TENANT_B",
)


@dataclass(frozen=True)
class Env:
    api_url: str | None = None
    database_url: str | None = None
    token_a: str | None = None
    token_b: str | None = None
    token_a_no_create: str | None = None  # optional: principal lacking goal.create
    faulty_api_url: str | None = None  # optional: API started with REVENUEOS_FAULT_INJECT
    fault_point: str = "after_goal_insert"
    restart_cmd: str | None = None  # optional: restarts API + PostgreSQL
    restart_timeout_s: float = 180.0
    require_implementation: bool = False
    missing: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def load(cls) -> "Env":
        get = lambda k: (os.environ.get(k) or "").strip() or None  # noqa: E731
        missing = tuple(k for k in REQUIRED_ENV if not get(k))
        return cls(
            api_url=get("REVENUEOS_API_URL"),
            database_url=get("REVENUEOS_DATABASE_URL"),
            token_a=get("REVENUEOS_TOKEN_TENANT_A"),
            token_b=get("REVENUEOS_TOKEN_TENANT_B"),
            token_a_no_create=get("REVENUEOS_TOKEN_TENANT_A_NO_CREATE"),
            faulty_api_url=get("REVENUEOS_FAULTY_API_URL"),
            fault_point=get("REVENUEOS_FAULT_INJECT_POINT") or "after_goal_insert",
            restart_cmd=get("REVENUEOS_RESTART_CMD"),
            restart_timeout_s=float(get("REVENUEOS_RESTART_TIMEOUT_S") or 180),
            require_implementation=get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1",
            missing=missing,
        )


# ---------------------------------------------------------------------------
# Synthetic request data
# ---------------------------------------------------------------------------
def new_marker() -> str:
    """Unique synthetic marker embedded in the goal intent, used to find rows."""
    return f"qa-s01-{uuid.uuid4().hex}"


def new_key(length: int = 40) -> str:
    """A valid Idempotency-Key (8-128 chars, [A-Za-z0-9_-])."""
    prefix = "qa-"
    return prefix + "".join(secrets.choice(KEY_ALPHABET) for _ in range(length - len(prefix)))


def future_deadline(days: int = 30) -> str:
    """RFC 3339 deadline with +05:30 offset, ``days`` ahead (within any sane horizon)."""
    ist = timezone(timedelta(hours=5, minutes=30))
    return (datetime.now(ist) + timedelta(days=days)).replace(microsecond=0).isoformat()


def valid_goal_body(marker: str) -> dict[str, Any]:
    """Blueprint §10.2 illustrative request; synthetic; outbound disabled.

    The deadline is relative (now + 30 days) because the API may enforce a
    future-and-bounded planning horizon; the body is built once per test and
    reused verbatim for replays.
    """
    return {
        "intent": f"Prepare a permitted B2B manufacturing services prospecting campaign [{marker}]",
        "goal_type": "research_accounts",
        "industry_pack": "b2b_technology_services@0.1.0",
        "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu, India"},
        "success": {"qualified_accounts": 30, "verified_meetings": 5},
        "execution": {
            "outbound_enabled": False,
            "max_research_sources": 100,
            "max_model_spend_minor": 20000,
            "currency": "INR",
            "deadline": future_deadline(),
        },
    }


def reorder(obj: Any) -> Any:
    """Return a deep copy with every object's keys in reverse order."""
    if isinstance(obj, dict):
        return {k: reorder(obj[k]) for k in reversed(list(obj))}
    if isinstance(obj, list):
        return [reorder(v) for v in obj]
    return obj


def is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
class Api:
    """Thin black-box HTTP client. One instance per principal (or none)."""

    def __init__(self, base_url: str, token: str | None, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _headers(self, extra: dict[str, str] | None, key: str | None) -> dict[str, str]:
        h = {"Accept": "application/json"}
        if self.token is not None:
            h["Authorization"] = f"Bearer {self.token}"
        if key is not None:
            h["Idempotency-Key"] = key
        if extra:
            h.update(extra)
        return h

    def post_goal(
        self,
        body: Any = None,
        key: str | None = None,
        *,
        raw: bytes | None = None,
        headers: dict[str, str] | None = None,
        client: httpx.Client | None = None,
    ) -> httpx.Response:
        h = self._headers(headers, key)
        if raw is not None:
            h.setdefault("Content-Type", "application/json")
            content = raw
        else:
            h["Content-Type"] = "application/json"
            content = json.dumps(body).encode()
        c = client or httpx.Client(timeout=self.timeout)
        try:
            return c.post(f"{self.base_url}/v1/goals", content=content, headers=h)
        finally:
            if client is None:
                c.close()

    def get_goal(self, goal_id: str, headers: dict[str, str] | None = None) -> httpx.Response:
        with httpx.Client(timeout=self.timeout) as c:
            return c.get(f"{self.base_url}/v1/goals/{goal_id}", headers=self._headers(headers, None))

    def get(self, path: str) -> httpx.Response:
        with httpx.Client(timeout=self.timeout) as c:
            return c.get(f"{self.base_url}{path}", headers=self._headers(None, None))


def body_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError as exc:  # pragma: no cover - diagnostic path
        raise AssertionError(
            f"expected JSON body, got {resp.status_code} {resp.headers.get('content-type')!r}: {resp.text[:500]!r}"
        ) from exc


def assert_error_v1(resp: httpx.Response, status: int, code: str, *, forbid: tuple[str, ...] = ()) -> dict:
    """Assert the structured error contract {code,message,request_id,details}."""
    assert resp.status_code == status, f"expected {status}, got {resp.status_code}: {resp.text[:500]}"
    data = body_json(resp)
    assert isinstance(data, dict), f"error body must be an object: {data!r}"
    missing = ERROR_KEYS - data.keys()
    assert not missing, f"error body missing keys {missing}: {data!r}"
    assert data["code"] == code, f"expected code {code!r}, got {data['code']!r}"
    assert isinstance(data["message"], str) and data["message"], "message must be a non-empty string"
    assert isinstance(data["request_id"], str) and data["request_id"], "request_id must be a non-empty string"
    assert data["details"] is None or isinstance(data["details"], (dict, list)), "details must be object/list/null"
    lowered = resp.text.lower()
    for marker in LEAK_MARKERS:
        assert marker not in lowered, f"error body leaks internal detail {marker!r}: {resp.text[:500]}"
    for secret in forbid:
        if secret:
            assert secret not in resp.text, "error body echoes a forbidden value (token/foreign data)"
    return data


# ---------------------------------------------------------------------------
# Database inspection (read-only)
# ---------------------------------------------------------------------------
class Db:
    """Read-only inspector. Every query runs in a READ ONLY transaction.

    The connection must be able to see ALL tenants' rows (e.g. the migration
    owner in the local compose stack), otherwise row-count assertions would be
    blind to RLS-hidden duplicates. ``assert_visibility`` checks this.
    """

    def __init__(self, dsn: str):
        import psycopg  # imported lazily so contract tests run without it

        self._psycopg = psycopg
        self.dsn = dsn

    def query(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self._psycopg.connect(self.dsn, autocommit=False) as conn:
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall() if cur.description else []
            conn.rollback()
            return rows

    def scalar(self, sql: str, params: tuple = ()) -> Any:
        rows = self.query(sql, params)
        return rows[0][0] if rows else None

    # -- generic, column-name-agnostic searches ---------------------------
    def count_rows_containing(self, table_key: str, needle: str) -> int:
        """Count rows whose full JSON image contains ``needle`` (schema-agnostic)."""
        t = SCHEMA[table_key]["table"]
        return int(self.scalar(f"SELECT count(*) FROM {t} r WHERE row_to_json(r)::text LIKE %s", (f"%{needle}%",)))

    def row_images_containing(self, table_key: str, needle: str) -> list[dict]:
        t = SCHEMA[table_key]["table"]
        rows = self.query(f"SELECT row_to_json(r) FROM {t} r WHERE row_to_json(r)::text LIKE %s", (f"%{needle}%",))
        return [r[0] for r in rows]

    def table_count(self, table_key: str) -> int:
        return int(self.scalar(f"SELECT count(*) FROM {SCHEMA[table_key]['table']}"))

    def table_counts(self) -> dict[str, int]:
        return {k: self.table_count(k) for k in ("goals", "goal_requests", "outbox_events")}

    # -- specific lookups -------------------------------------------------
    def goal_row(self, goal_id: str) -> dict | None:
        g = SCHEMA["goals"]
        rows = self.query(f"SELECT row_to_json(r) FROM {g['table']} r WHERE r.{g['id']} = %s::uuid", (goal_id,))
        return rows[0][0] if rows else None

    def goal_tenant(self, goal_id: str) -> str | None:
        g = SCHEMA["goals"]
        v = self.scalar(f"SELECT {g['tenant_id']}::text FROM {g['table']} WHERE {g['id']} = %s::uuid", (goal_id,))
        return v

    def goal_requests_for_key(self, key: str) -> list[dict]:
        r = SCHEMA["goal_requests"]
        rows = self.query(
            f"SELECT row_to_json(x) FROM {r['table']} x WHERE x.{r['idempotency_key']} = %s", (key,)
        )
        return [row[0] for row in rows]

    def outbox_for_aggregate(self, goal_id: str) -> list[dict]:
        o = SCHEMA["outbox_events"]
        rows = self.query(
            f"SELECT row_to_json(x) FROM {o['table']} x WHERE x.{o['aggregate_id']} = %s::uuid", (goal_id,)
        )
        return [row[0] for row in rows]

    def tenant_rows(self) -> list[dict]:
        t = SCHEMA["tenants"]["table"]
        return [r[0] for r in self.query(f"SELECT row_to_json(r) FROM {t} r")]

    def table_exists(self, name: str) -> bool:
        return bool(self.scalar("SELECT to_regclass(%s) IS NOT NULL", (name,)))

    def rls_blind_tables(self) -> list[str]:
        """S01 tables whose rows this role may NOT fully see because of row-level security.

        Non-empty means row-count assertions would be blind to rows inserted
        under another tenant context, so the suite must refuse to run.
        """
        bypass = self.scalar(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )
        if bypass:
            return []
        names = [SCHEMA[k]["table"] for k in ("tenants", "goals", "goal_requests", "outbox_events")]
        rows = self.query(
            "SELECT c.relname FROM pg_class c WHERE c.oid = ANY(%s::regclass[]) AND c.relrowsecurity",
            (names,),
        )
        return [r[0] for r in rows]


def snapshot(db: Db, goal_id: str, key: str) -> dict:
    """Everything a no-mutation assertion compares before/after."""
    return {
        "goal": db.goal_row(goal_id),
        "requests": sorted(db.goal_requests_for_key(key), key=json.dumps),
        "outbox": sorted(db.outbox_for_aggregate(goal_id), key=json.dumps),
        "counts": db.table_counts(),
    }


# ---------------------------------------------------------------------------
# Composite helpers used by several test modules
# ---------------------------------------------------------------------------
@dataclass
class CreatedGoal:
    goal_id: str
    event_id: Any
    key: str
    marker: str
    body: dict
    response: dict
    tenant_id: str


def create_goal(api: Api, db: Db) -> CreatedGoal:
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    resp = api.post_goal(body, key)
    assert resp.status_code == 202, f"setup POST failed: {resp.status_code} {resp.text[:500]}"
    data = body_json(resp)
    tenant_id = db.goal_tenant(str(data["goal_id"]))
    assert tenant_id, "created goal not visible to the inspection DB role (RLS? wrong DSN?)"
    return CreatedGoal(str(data["goal_id"]), data.get("event_id"), key, marker, body, data, tenant_id)


def assert_no_write(db: Db, before: dict[str, int], *, marker: str | None = None, key: str | None = None) -> None:
    """Rejected request must leave no trace. Requires serial test execution."""
    after = db.table_counts()
    assert after == before, f"rejected request changed row counts: before={before} after={after}"
    if marker:
        for table in ("goals", "goal_requests", "outbox_events"):
            assert db.count_rows_containing(table, marker) == 0, f"marker found in {table}"
    if key:
        assert db.goal_requests_for_key(key) == [], "idempotency key was recorded for a rejected request"
