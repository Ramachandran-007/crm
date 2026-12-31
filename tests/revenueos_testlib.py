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
from collections.abc import Callable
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
        "request_fingerprint": "request_fingerprint",  # persistence migration 0001
        "goal_id": "goal_id",
        "response_status": "response_status",  # persistence migration 0001 (CHECK = 202)
        "response_summary": "response_summary",  # persistence migration 0001 (jsonb object, <= 4096 bytes)
    },
    "outbox_events": {
        "table": "outbox_events",
        "id": "id",
        "tenant_id": "tenant_id",
        "aggregate_id": "aggregate_id",
        "event_type": "event_type",
        "payload": "payload",
    },
    # S02 (schema 0003): counted by every "no DB write" assertion, S01 routes included.
    "domain_events": {"table": "domain_events"},
    "consumer_inbox": {"table": "consumer_inbox"},
    "audit_log": {"table": "audit_log"},
    "goal_operations": {"table": "goal_operations"},  # S03 (schema 0004)
    **{t: {"table": t} for t in ("agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions",
                                 "spend_days", "spend_months")},  # S04 (schema 0005)
}

# Every table a rejected request could leave a row in.
WRITE_TABLES = ("goals", "goal_requests", "outbox_events", "domain_events", "consumer_inbox", "audit_log", "goal_operations", "agent_runs",
                "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions", "spend_days", "spend_months")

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
# D-06: the all-tenant, read-only inspector DSN. (S00 used REVENUEOS_DATABASE_URL,
# which .env.example assigns to the APP role: REV-04 name collision, now removed.)
INSPECTOR_DSN_ENV = "REVENUEOS_INSPECTOR_DATABASE_URL"

REQUIRED_ENV = (
    "REVENUEOS_API_URL",
    INSPECTOR_DSN_ENV,
    "REVENUEOS_TOKEN_TENANT_A",
    "REVENUEOS_TOKEN_TENANT_B",
)

# Role-named DSNs (S01-ratified §8 "DB URL naming" and §8.2 "DSN naming"): exactly three,
# named by ROLE, never by environment. The environment selects the VALUE, not the name.
#   REVENUEOS_APP_DATABASE_URL        runtime app role (revenueos_app): the API, and the A-06/A-07 DB-level rows
#   REVENUEOS_MIGRATION_DATABASE_URL  table-owning role: ONLY the migrate/seed subprocesses. Test code never
#                                     opens it (guard_dsn refuses the owner), except SR-101 on the throwaway stack
#                                     (tests/throwaway); it is only passed through to the
#                                     REVENUEOS_SEED_CMD subprocess and, as a value, to the Q-65 (ADR-Q6) boot case
#                                     that proves the API refuses to run as the migration role.
#   REVENUEOS_INSPECTOR_DATABASE_URL  D-06 test-only read role (BYPASSRLS, read-only)
APP_DSN_ENV = "REVENUEOS_APP_DATABASE_URL"
MIGRATION_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"
DB_REQUIRED_ENV = (INSPECTOR_DSN_ENV, APP_DSN_ENV)
# Retired by §8 / §8.2. No aliases: setting one is a usage error, so nobody believes it is honoured.
RETIRED_DSN_ENVS = ("REVENUEOS_TEST_DATABASE_URL", "REVENUEOS_TEST_MIGRATION_DATABASE_URL")

# A-13 / §5.1(4): DB users the app and the tests must never connect as.
DEFAULT_FORBIDDEN_DB_USERS = ("revenueos_local_superuser", "postgres")
SUPERUSER_GUARD_EXIT_CODE = 3


def forbidden_db_users() -> frozenset[str]:
    raw = os.environ.get("REVENUEOS_FORBIDDEN_DB_USERS", "")
    names = [n.strip() for n in raw.split(",") if n.strip()] or list(DEFAULT_FORBIDDEN_DB_USERS)
    return frozenset(names)


def dsn_user(dsn: str) -> str | None:
    """User named by a libpq URL or key=value DSN, parsed without connecting."""
    from urllib.parse import unquote, urlsplit

    dsn = dsn.strip()
    if "://" in dsn:
        parts = urlsplit(dsn)
        user = unquote(parts.username) if parts.username else None
        if user is None:  # postgresql:///db?user=x
            from urllib.parse import parse_qs

            user = (parse_qs(parts.query).get("user") or [None])[0]
        return user
    m = re.search(r"(?:^|\s)user\s*=\s*('(?:[^'\\]|\\.)*'|\S+)", dsn)
    if not m:
        return None
    value = m.group(1)
    return value[1:-1].replace("\\'", "'") if value.startswith("'") else value


def database_url_env_users() -> dict[str, str | None]:
    """Every env var whose name ends in DATABASE_URL -> the user it names."""
    return {k: dsn_user(v) for k, v in os.environ.items() if k.endswith("DATABASE_URL") and v.strip()}


def retired_dsn_envs_set() -> list[str]:
    """Retired DSN variable names present in the environment (S01-ratified §8.2)."""
    return [k for k in RETIRED_DSN_ENVS if k in os.environ]


def missing_env(names) -> list[str]:
    return [n for n in names if not (os.environ.get(n) or "").strip()]


def require_env(*names: str) -> None:
    """Skip unless every named variable is set; in gate mode (REVENUEOS_REQUIRE_IMPLEMENTATION=1)
    FAIL instead, so a gate run can never be green by skipping."""
    import pytest

    missing = missing_env(names)
    if not missing:
        return
    msg = f"S01 implementation not available: unset {', '.join(sorted(set(missing)))}"
    if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
        pytest.fail(f"gate mode (REVENUEOS_REQUIRE_IMPLEMENTATION=1): {msg}", pytrace=False)
    pytest.skip(msg)


BLOCKED_PREFIX = "BLOCKED: "

# SR-15: BLOCKED is a STRUCTURED signal, not a word in the output. ``report_blocked`` records the
# current test's node id here before raising, and ``conftest.pytest_runtest_makereport`` reads it, so
# a test that catches the exception, or a test whose output is not captured (``-s``), can still never
# be reported as passed. Keyed by node id; value = the reason.
BLOCKED_SIGNALS: dict[str, str] = {}


def blocked_message(reason: str) -> str:
    """The one spelling of a BLOCKED outcome: ``BLOCKED: <reason>``."""
    return f"{BLOCKED_PREFIX}{reason}"


def _current_nodeid() -> str | None:
    cur = os.environ.get("PYTEST_CURRENT_TEST") or ""
    # "<nodeid> (setup|call|teardown)"
    return cur.rsplit(" (", 1)[0] if cur else None


def report_blocked(reason: str):
    """THE single BLOCKED helper (SR-06, SR-15): a check that cannot run in S01.

    * Records a structured BLOCKED signal for the running test (``BLOCKED_SIGNALS``), which the root
      conftest turns into a failure (gate mode) or a skip (dev mode) even if the exception raised here
      is caught, and even when output is not captured.
    * Dev mode: skips with ``BLOCKED: <reason>``.
    * Gate mode (REVENUEOS_REQUIRE_IMPLEMENTATION=1): FAILS with the same text, unless the test is a
      named gate exclusion (``tests/gate_exclusions.toml``, Q-98 (SRQ-1)), which the conftest reports as
      EXCLUDED (never as passed).
    Never prints and passes. Every BLOCKED path in this suite goes through this function."""
    import pytest

    msg = blocked_message(reason)
    nodeid = _current_nodeid()
    if nodeid:
        BLOCKED_SIGNALS[nodeid] = reason
    if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
        pytest.fail(msg, pytrace=False)
    pytest.skip(msg, allow_module_level=True)  # module level too (gate mode: a collection failure, SR-15)


@dataclass(frozen=True)
class Env:
    api_url: str | None = None
    database_url: str | None = None
    faulty_api_url: str | None = None  # optional: API started with REVENUEOS_FAULT_INJECT
    fault_point: str = "after_goal_insert"
    restart_cmd: str | None = None  # optional: restarts API + PostgreSQL
    restart_timeout_s: float = 180.0
    require_implementation: bool = False
    missing: tuple[str, ...] = field(default_factory=tuple)
    app_database_url: str | None = None  # REVENUEOS_APP_DATABASE_URL: app role, DB-level security rows only
    missing_db: tuple[str, ...] = field(default_factory=tuple)

    # Read at each use, because a long run renews them between two tests (``revenueos_tokens``).
    @property
    def token_a(self) -> str | None:
        return (os.environ.get("REVENUEOS_TOKEN_TENANT_A") or "").strip() or None

    @property
    def token_b(self) -> str | None:
        return (os.environ.get("REVENUEOS_TOKEN_TENANT_B") or "").strip() or None

    @property
    def token_a_no_create(self) -> str | None:
        """Optional: a principal lacking goal.create."""
        return (os.environ.get("REVENUEOS_TOKEN_TENANT_A_NO_CREATE") or "").strip() or None

    @classmethod
    def load(cls) -> "Env":
        get = lambda k: (os.environ.get(k) or "").strip() or None  # noqa: E731
        missing = tuple(k for k in REQUIRED_ENV if not get(k))
        missing_db = tuple(k for k in DB_REQUIRED_ENV if not get(k))
        return cls(
            api_url=get("REVENUEOS_API_URL"),
            database_url=get(INSPECTOR_DSN_ENV),
            app_database_url=get(APP_DSN_ENV),
            missing_db=missing_db,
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
    """Thin black-box HTTP client. One instance per principal (or none). A client that lives for the whole run gets a function that
    returns the token of now."""

    def __init__(self, base_url: str, token: str | Callable[[], str | None] | None, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self._token = token
        self.timeout = timeout

    @property
    def token(self) -> str | None:
        return self._token() if callable(self._token) else self._token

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
class ConnectionRoleError(Exception):
    """A test connection is not the role it must be (A-13 / D-05 / D-06)."""


IDENTITY_SQL = (
    "SELECT current_user::text, session_user::text, r.rolsuper, r.rolbypassrls, current_database()::text "
    "FROM pg_roles r WHERE r.rolname = current_user"
)


def guard_dsn(dsn: str) -> str:
    """Pre-connect check on the parsed DSN: never a forbidden (superuser) user. Returns the user."""
    user = dsn_user(dsn)
    if not user:
        raise ConnectionRoleError("DSN names no user; refusing to connect with an implicit role")
    if user in forbidden_db_users():
        raise ConnectionRoleError(f"DSN user {user!r} is a forbidden DB user (A-13)")
    owner = os.environ.get("REVENUEOS_OWNER_USER", "revenueos_owner")
    if user == owner:
        raise ConnectionRoleError(f"test code must never open the owner DSN ({owner!r}); only the migrate/seed commands may")
    return user


def assert_connection_identity(conn, *, kind: str, expected_user: str) -> tuple:
    """Run on EVERY connection the suite opens (S01-SEC-18 step 2, A-13).

    kind="app": (user, user, rolsuper=f, rolbypassrls=f, db).
    kind="inspector": (user, user, rolsuper=f, rolbypassrls=t, db) and
    default_transaction_read_only=on.
    Any mismatch raises ConnectionRoleError (callers turn it into exit code 3).
    """
    with conn.cursor() as cur:
        cur.execute(IDENTITY_SQL)
        row = cur.fetchone()
        cur.execute("SHOW default_transaction_read_only")
        ro = cur.fetchone()[0]
    conn.rollback()
    if row is None:
        raise ConnectionRoleError("current_user has no pg_roles row")
    current, session, rolsuper, bypass, database = row
    expected_db = os.environ.get("REVENUEOS_TEST_DB", "revenueos_test")
    problems = []
    if rolsuper:
        problems.append("rolsuper=true")
    if current != expected_user or session != expected_user:
        problems.append(f"current/session user {current!r}/{session!r} != DSN user {expected_user!r}")
    if current in forbidden_db_users():
        problems.append(f"forbidden user {current!r}")
    if database != expected_db:
        problems.append(f"database {database!r} != {expected_db!r}")
    if kind == "app" and bypass:
        problems.append("app role has rolbypassrls=true")
    if kind == "inspector":
        if not bypass:
            problems.append("inspector role lacks BYPASSRLS (row evidence would be RLS-blind)")
        if ro != "on":
            problems.append(f"inspector default_transaction_read_only={ro!r}, expected 'on'")
    if problems:
        raise ConnectionRoleError(f"{kind} connection identity check failed: " + "; ".join(problems))
    return row


def exit_on_role_error(exc: ConnectionRoleError) -> None:
    """S01-SEC-18: a wrong connection role is never a skip and never a plain failure."""
    import pytest

    pytest.exit(f"A-13 connection-role guard: {exc}", returncode=SUPERUSER_GUARD_EXIT_CODE)


def checked_connect(dsn: str, *, kind: str, **kwargs):
    """psycopg.connect + A-13 guard. Never connects as a forbidden user."""
    import psycopg

    user = guard_dsn(dsn)
    kwargs.setdefault("autocommit", False)
    conn = psycopg.connect(dsn, **kwargs)
    try:
        assert_connection_identity(conn, kind=kind, expected_user=user)
    except BaseException:
        conn.close()
        raise
    return conn


class Db:
    """Read-only inspector. Every query runs in a READ ONLY transaction.

    The connection must be the D-06 inspector (``REVENUEOS_INSPECTOR_DATABASE_URL``):
    BYPASSRLS, never superuser, read-only by default. Every connection it opens
    is identity-checked (A-13); otherwise row-count assertions could be blind
    to RLS-hidden rows, or the suite could run as the superuser.
    """

    def __init__(self, dsn: str):
        import psycopg  # imported lazily so contract tests run without it

        self._psycopg = psycopg
        self.dsn = dsn

    def connect(self):
        return checked_connect(self.dsn, kind="inspector")

    def query(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.connect() as conn:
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
        return {k: self.table_count(k) for k in WRITE_TABLES}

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
        for table in WRITE_TABLES:
            assert db.count_rows_containing(table, marker) == 0, f"marker found in {table}"
    if key:
        assert db.goal_requests_for_key(key) == [], "idempotency key was recorded for a rejected request"
