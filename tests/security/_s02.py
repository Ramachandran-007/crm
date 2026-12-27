"""Shared helpers of the S02 security rows (docs/security/S02_SECURITY_TEST_LIST.md). QA-owned.

Imports no implementation code. ``PINNED`` is written by hand from S02_DB_RELAY_DESIGN.md sections 1.1, 1.2,
1.4 and 2.2, and for schema 0004 from S03-ratified section 2 (D-53) and S03_WORKFLOW_DESIGN.md sections 4.3, 8 and 11.
``S02_GRANTS`` and ``S02_ROLE_POLICIES`` are the part of schema 0003. It is deliberately NOT read from ``revenueos_persistence.role_catalog``: a mistake there, or a
change made to both the migration and that file, must still turn S02-SEC-01 red. Change it only after the
security reviewer has approved a change of the design text.

* catalog: ``pinned_problems(db)`` names every difference (role, table, column, policy, constraint);
* connections: ``relay_connect`` / ``purge_connect`` (the D-27 strings, identity-checked like every other);
* HTTP: ``Commands``, a thin client of the command route and the event read;
* evidence through the inspector: ``watch`` (UNCHANGED, AUDIT1, NOAUDIT, ONE_EVENT of list section 3.3).
"""

from __future__ import annotations

import contextlib
import json
import os
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import httpx

from revenueos_testlib import Api, ConnectionRoleError, Db, checked_connect, dsn_user, new_key, valid_goal_body

APP, RELAY, PURGE, MONITOR = "revenueos_app", "revenueos_relay", "revenueos_purge", "revenueos_monitor"
RELAY_DSN_ENV = "REVENUEOS_RELAY_DATABASE_URL"
PURGE_DSN_ENV = "REVENUEOS_PURGE_DATABASE_URL"

ENVELOPE = (
    "id", "tenant_id", "event_type", "event_version", "aggregate_type", "aggregate_id", "aggregate_version",
    "occurred_at", "correlation_id", "causation_id", "actor_type", "actor_id", "trace_id", "payload",
)
RELAY_WRITE = (
    "published_at", "delivered_by", "attempts", "claim_token", "claimed_until", "next_attempt_at",
    "last_error_code", "quarantined_at", "quarantine_reason",
)
RELAY_READ = ("id", "tenant_id", "aggregate_type", "aggregate_id", "aggregate_version", "occurred_at", *RELAY_WRITE)
GOAL_TRANSITION = ("status", "row_version", "updated_at", "status_entered_at", "interrupted_status")
MONITOR_READ = {  # D-53, S03-ratified section 2: these columns and no other
    "outbox_events": ("id", "tenant_id", "aggregate_id", "occurred_at", "published_at", "delivered_by", "quarantined_at"),
    "consumer_inbox": ("tenant_id", "consumer", "event_id"),
    "goals": ("id", "tenant_id", "status", "deadline", "created_at", "status_entered_at"),
    "tenants": ("id", "status"),
}

# ---------------------------------------------------------------------------
# PINNED (list section 3.3)
# ---------------------------------------------------------------------------
# (role, table, column or "*", privilege)
S02_GRANTS: frozenset[tuple[str, str, str, str]] = frozenset(
    [(APP, t, "*", "SELECT") for t in (
        "alembic_version", "tenants", "goals", "goal_requests", "outbox_events", "domain_events", "consumer_inbox")]
    + [(APP, t, "*", "INSERT") for t in ("goals", "goal_requests", "domain_events", "consumer_inbox", "audit_log")]
    + [(APP, "goals", c, "UPDATE") for c in GOAL_TRANSITION]
    + [(APP, "outbox_events", c, "INSERT") for c in ENVELOPE]
    + [(RELAY, "outbox_events", c, "SELECT") for c in RELAY_READ]
    + [(RELAY, "outbox_events", c, "UPDATE") for c in RELAY_WRITE]
    + [(PURGE, "goal_requests", "*", "DELETE")]
)
PINNED_GRANTS = S02_GRANTS | {(APP, "goal_operations", "*", "SELECT"), (APP, "goal_operations", "*", "INSERT")} | {
    (MONITOR, table, column, "SELECT") for table, columns in MONITOR_READ.items() for column in columns}

_UNPUBLISHED = "((published_at IS NULL) OR (published_at = now()))"
_BOUNDED = (
    "((next_attempt_at <= (now() + '00:05:00'::interval)) AND "
    "((claimed_until IS NULL) OR (claimed_until <= (now() + '00:05:00'::interval))))"
)
_EXPIRED = "(expires_at <= now())"
# (table, policy, kind, roles, command, USING, WITH CHECK), as PostgreSQL deparses them
S02_ROLE_POLICIES: frozenset[tuple] = frozenset({
    ("outbox_events", "outbox_events_relay", "PERMISSIVE", RELAY, "ALL", _UNPUBLISHED, _UNPUBLISHED),
    ("outbox_events", "outbox_events_relay_limit", "RESTRICTIVE", RELAY, "ALL", _UNPUBLISHED, _UNPUBLISHED),
    ("outbox_events", "outbox_events_relay_no_release", "RESTRICTIVE", RELAY, "UPDATE", "(quarantined_at IS NULL)", "true"),
    ("outbox_events", "outbox_events_relay_bounded_wait", "RESTRICTIVE", RELAY, "UPDATE", "true", _BOUNDED),
    ("goal_requests", "goal_requests_purge", "PERMISSIVE", PURGE, "DELETE", _EXPIRED, None),
    ("goal_requests", "goal_requests_purge_limit", "RESTRICTIVE", PURGE, "DELETE", _EXPIRED, None),
})
PINNED_ROLE_POLICIES = S02_ROLE_POLICIES | {policy for t in MONITOR_READ for policy in (
    (t, f"{t}_monitor", "PERMISSIVE", MONITOR, "SELECT", "true", None),
    (t, f"{t}_monitor_limit", "RESTRICTIVE", MONITOR, "ALL", "true", "false"),
    (t, f"{t}_monitor_no_delete", "RESTRICTIVE", MONITOR, "DELETE", "false", None),
)}
_TENANT = "(NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid"
PINNED_TENANT_POLICIES: frozenset[tuple] = frozenset(
    (t, f"{t}_tenant_isolation", "PERMISSIVE", "public", "ALL", f"({k} = {_TENANT})", f"({k} = {_TENANT})")
    for t, k in (
        ("tenants", "id"), ("goals", "tenant_id"), ("goal_requests", "tenant_id"), ("outbox_events", "tenant_id"),
        ("domain_events", "tenant_id"), ("consumer_inbox", "tenant_id"), ("audit_log", "tenant_id"),
        ("goal_operations", "tenant_id"),
    )
)
PINNED_CONSTRAINTS = {
    "outbox_events_published_needs_receipt": "CHECK (((published_at IS NULL) = (delivered_by IS NULL)))",
    "outbox_events_receipt_fk": (
        "FOREIGN KEY (tenant_id, delivered_by, id) REFERENCES consumer_inbox(tenant_id, consumer, event_id)"
    ),
}
# rolcanlogin, rolsuper, rolbypassrls, rolinherit, rolcreaterole, rolcreatedb, rolreplication, rolconnlimit
PINNED_ATTRIBUTES = {
    APP: (True, False, False, False, False, False, False, -1),
    RELAY: (True, False, False, False, False, False, False, 5),
    PURGE: (True, False, False, False, False, False, False, 1),
    MONITOR: (True, False, False, False, False, False, False, 2),
}

_POLICY_SQL = (
    "SELECT tablename::text, policyname::text, permissive, array_to_string(roles, ','), cmd, qual, with_check "
    "FROM pg_policies WHERE schemaname = 'public'"
)
# Table AND column grants, read from the ACLs (what information_schema shows, but complete: information_schema
# hides grants between other roles from the inspector). Every grantee but the owner and test-only roles.
_TABLE_GRANTS_SQL = (
    "SELECT coalesce(g.rolname, 'PUBLIC')::text, c.relname::text, '*', x.privilege_type::text "
    "FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x LEFT JOIN pg_roles g ON g.oid = x.grantee "
    "WHERE c.relnamespace = 'public'::regnamespace AND x.grantee <> c.relowner"
)
_COLUMN_GRANTS_SQL = (
    "SELECT coalesce(g.rolname, 'PUBLIC')::text, c.relname::text, a.attname::text, x.privilege_type::text "
    "FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid CROSS JOIN LATERAL aclexplode(a.attacl) x "
    "LEFT JOIN pg_roles g ON g.oid = x.grantee "
    "WHERE c.relnamespace = 'public'::regnamespace AND x.grantee <> c.relowner AND NOT a.attisdropped"
)
TEST_ONLY_GRANTEES = {"revenueos_qa_inspector", "probe_member"}


def live_grants(db: Db) -> set[tuple]:
    rows = set(db.query(_TABLE_GRANTS_SQL)) | set(db.query(_COLUMN_GRANTS_SQL))
    return {r for r in rows if r[0] not in TEST_ONLY_GRANTEES}


def live_policies(db: Db) -> set[tuple]:
    return set(db.query(_POLICY_SQL))


def _diff(kind: str, want, got) -> list[str]:
    return [f"missing {kind}: {item}" for item in sorted(want - got, key=str)] + [
        f"unexpected {kind}: {item}" for item in sorted(got - want, key=str)
    ]


def role_problems(db: Db, role: str) -> list[str]:
    """Attributes, memberships (either direction) and owned objects of one runtime role."""
    row = db.query(
        "SELECT rolcanlogin, rolsuper, rolbypassrls, rolinherit, rolcreaterole, rolcreatedb, rolreplication, "
        "rolconnlimit, oid FROM pg_roles WHERE rolname = %s",
        (role,),
    )
    if not row:
        return [f"role {role} does not exist"]
    problems = [] if row[0][:8] == PINNED_ATTRIBUTES[role] else [f"role {role}: attributes {row[0][:8]}"]
    member = db.query(
        "SELECT g.rolname::text, m.rolname::text FROM pg_auth_members a JOIN pg_roles g ON g.oid = a.roleid "
        "JOIN pg_roles m ON m.oid = a.member WHERE g.rolname = %s OR m.rolname = %s",
        (role, role),
    )
    problems += [f"role {role}: membership {m} in {g}" for g, m in member]
    owned = db.scalar(
        "SELECT count(*) FROM pg_shdepend WHERE refclassid = 'pg_authid'::regclass AND refobjid = %s AND deptype = 'o'",
        (row[0][8],),
    )
    return problems + ([f"role {role}: owns {owned} object(s)"] if owned else [])


def constraint_problems(db: Db) -> list[str]:
    got = {n: (d, v) for n, d, v in db.query(
        "SELECT conname::text, pg_get_constraintdef(oid), convalidated FROM pg_constraint "
        "WHERE conrelid = 'public.outbox_events'::regclass"
    )}
    out = []
    for name, definition in PINNED_CONSTRAINTS.items():
        if name not in got:
            out.append(f"missing constraint: {name}")
        elif got[name] != (definition, True):
            out.append(f"changed constraint: {name}: {got[name]}")
    return out


def pinned_problems(db: Db) -> list[str]:
    """PINNED: every difference between the live catalog and the reviewed list, each one named."""
    return (
        _diff("grant", PINNED_GRANTS, live_grants(db))
        + _diff("policy", PINNED_ROLE_POLICIES | PINNED_TENANT_POLICIES, live_policies(db))
        + constraint_problems(db)
        + [p for role in PINNED_ATTRIBUTES for p in role_problems(db, role)]
    )


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------
def _role_connect(env_name: str, role: str, *, autocommit: bool = True):
    dsn = os.environ[env_name]
    if dsn_user(dsn) != role:
        raise ConnectionRoleError(f"{env_name} names {dsn_user(dsn)!r}, expected {role!r}")
    return checked_connect(dsn, kind="app", autocommit=autocommit)


def relay_connect(**kw):
    return _role_connect(RELAY_DSN_ENV, RELAY, **kw)


def purge_connect(**kw):
    return _role_connect(PURGE_DSN_ENV, PURGE, **kw)


@contextlib.contextmanager
def rolled_back(conn, tenant: Any = None):
    """BEGIN, optional tenant context, always ROLLBACK."""
    conn.execute("BEGIN")
    try:
        if tenant is not None:
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))
        yield conn
    finally:
        conn.execute("ROLLBACK")


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
REASONS = {
    "pause": ("operator_request", "safety_stop", "review_needed"),
    "resume": ("operator_request", "review_completed"),
    "cancel": ("operator_request", "safety_stop", "no_longer_needed", "created_in_error"),
}
ALL_REASONS = tuple(sorted({r for rs in REASONS.values() for r in rs}))


def command_body(command: str = "pause", version: Any = 1, reason: str = "operator_request", **extra: Any) -> dict:
    return {"command": command, "expected_row_version": version, "reason_code": reason, **extra}


@dataclass
class Commands:
    base_url: str
    token: str | None
    timeout: float = 30.0

    def raw(self, method: str, path: str, *, content: bytes | None = None, headers: list | dict | None = None,
            params: Any = None) -> httpx.Response:
        h = httpx.Headers(headers or {})
        if self.token is not None:
            h["Authorization"] = f"Bearer {self.token}"
        with httpx.Client(timeout=self.timeout) as c:
            return c.request(method, f"{self.base_url.rstrip('/')}{path}", content=content, headers=h, params=params)

    def send(self, goal_id: Any, body: dict | bytes, key: str | None = None, **headers: str) -> httpx.Response:
        content = body if isinstance(body, bytes) else json.dumps(body).encode()
        h = {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}
        h["Idempotency-Key"] = key if key is not None else new_key()
        return self.raw("POST", f"/v1/goals/{goal_id}/commands", content=content, headers=h)

    def events(self, goal_id: Any, params: Any = None) -> httpx.Response:
        return self.raw("GET", f"/v1/goals/{goal_id}/events", params=params)


def create_goal(base_url: str, token: str, marker: str | None = None) -> str:
    """An ``accepted`` goal at version 1 (``g1`` of list section 3.2), through the API."""
    marker = marker or f"sec-s02-{uuid.uuid4().hex}"
    r = Api(base_url, token).post_goal(valid_goal_body(marker), new_key())
    assert r.status_code == 202, f"setup POST failed: {r.status_code} {r.text[:300]}"
    return str(r.json()["goal_id"])


def applied(resp: httpx.Response, *, status: str, version: int) -> dict:
    """An applied command: 200, the documented members only, and an event id."""
    assert resp.status_code == 200, f"expected 200, got {resp.status_code}: {resp.text[:300]}"
    data = resp.json()
    assert set(data) == {"goal_id", "command", "status", "row_version", "event_id"}, sorted(data)
    assert (data["status"], data["row_version"]) == (status, version), data
    assert uuid.UUID(data["event_id"]), data
    return data


# ---------------------------------------------------------------------------
# Evidence through the inspector
# ---------------------------------------------------------------------------
def goal_image(db: Db, goal_id: Any) -> str | None:
    """Byte image of the goal row."""
    return db.scalar("SELECT row_to_json(g)::text FROM goals g WHERE id = %s", (uuid.UUID(str(goal_id)),))


def goal_events(db: Db, goal_id: Any, table: str = "domain_events") -> list[tuple]:
    assert table in ("domain_events", "outbox_events")
    cols = ", ".join(ENVELOPE)
    return db.query(
        f"SELECT {cols} FROM {table} WHERE aggregate_id = %s ORDER BY aggregate_version", (uuid.UUID(str(goal_id)),)
    )


def audit_rows(db: Db) -> dict[uuid.UUID, dict]:
    return {uuid.UUID(r["id"]): r for (r,) in db.query("SELECT row_to_json(a) FROM audit_log a")}


@dataclass
class Watch:
    """State before and after a block. Tests run serially, so every new row belongs to the block."""

    db: Db
    goals: tuple[str, ...]
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)

    def _take(self) -> dict:
        counts = {t: self.db.scalar(f"SELECT count(*) FROM {t}") for t in (
            "goals", "goal_requests", "domain_events", "outbox_events", "goal_operations")}
        return {
            "counts": counts,
            "audit": audit_rows(self.db),
            "goals": {g: goal_image(self.db, g) for g in self.goals},
        }

    def new_audit(self) -> list[dict]:
        return [r for i, r in self.after["audit"].items() if i not in self.before["audit"]]

    def new_rows(self, table: str) -> int:
        return self.after["counts"][table] - self.before["counts"][table]

    # -- UNCHANGED / AUDIT1 / NOAUDIT / ONE_EVENT ----------------------------------------------------
    def unchanged(self) -> None:
        assert self.after["goals"] == self.before["goals"], "UNCHANGED violated: the goal row differs"
        assert self.after["counts"] == self.before["counts"], (
            f"UNCHANGED violated: {self.before['counts']} -> {self.after['counts']}"
        )

    def audit(self, *expected: tuple[Any, str]) -> list[dict]:
        """Exactly these (tenant, refusal reason) records are new, in any order; none in another tenant."""
        new = self.new_audit()
        got = Counter((r["tenant_id"], r["refusal_reason"]) for r in new)
        want = Counter((str(t), reason) for t, reason in expected)
        assert got == want, f"audit records: got {dict(got)}, expected {dict(want)}"
        return new

    def no_audit(self) -> None:
        new = self.new_audit()
        assert new == [], f"NOAUDIT violated: {[(r['tenant_id'], r['outcome'], r['refusal_reason']) for r in new]}"

    def one_event(self, goal_id: str, version: int) -> tuple:
        assert (self.new_rows("domain_events"), self.new_rows("outbox_events")) == (1, 1), self.after["counts"]
        ledger, queue = goal_events(self.db, goal_id), goal_events(self.db, goal_id, "outbox_events")
        assert ledger and ledger == queue, "ONE_EVENT: outbox and ledger envelopes differ"
        assert [e[6] for e in ledger] == list(range(1, version + 1)), [e[6] for e in ledger]
        return ledger[-1]


@contextlib.contextmanager
def watch(db: Db, *goals: str):
    w = Watch(db, tuple(str(g) for g in goals))
    w.before = w._take()
    yield w
    w.after = w._take()


# ---------------------------------------------------------------------------
# Principals and logs
# ---------------------------------------------------------------------------
HUMAN_ROLES = ("business_owner", "enterprise_supervisor", "security_compliance", "platform_sre")


class Cast:
    """The principals of list section 3.2, one role each. ``mix`` has the same ``sub`` as ``own``."""

    def __init__(self, env, principals) -> None:
        self.url, self.p = env.api_url, principals

    def token(self, *roles: str, sub: str = "sec-s02-own", tenant: str | None = None) -> str:
        return self.p.mint(tenant or self.p.tenant_a, sub, list(roles))

    def as_roles(self, *roles: str, sub: str = "sec-s02-own", tenant: str | None = None) -> Commands:
        return Commands(self.url, self.token(*roles, sub=sub, tenant=tenant))

    @property
    def own(self) -> Commands:
        return self.as_roles("business_owner")

    @property
    def sup(self) -> Commands:
        return self.as_roles("enterprise_supervisor", sub="sec-s02-sup")

    @property
    def sec(self) -> Commands:
        return self.as_roles("security_compliance", sub="sec-s02-sec")

    @property
    def own_b(self) -> Commands:
        return self.as_roles("business_owner", sub="sec-s02-own-b", tenant=self.p.tenant_b)

    @property
    def mix(self) -> Commands:
        return self.as_roles("business_owner", "agent")

    def goal(self, tenant: str = "a", marker: str | None = None) -> str:
        who = self.own if tenant == "a" else self.own_b
        return create_goal(self.url, who.token, marker)


class ApiLog:
    """The part of the API's JSON log written since this object was made (``REVENUEOS_API_LOG_FILE``)."""

    def __init__(self) -> None:
        self.path = os.environ["REVENUEOS_API_LOG_FILE"]
        self.start = os.path.getsize(self.path)

    def text(self, *, settle: float = 0.3) -> str:
        time.sleep(settle)  # the access record is written after the response
        with open(self.path, encoding="utf-8", errors="replace") as fh:
            fh.seek(self.start)
            return fh.read()

    def records(self, *, settle: float = 0.3) -> list[dict]:
        out = []
        for line in self.text(settle=settle).splitlines():
            with contextlib.suppress(ValueError):
                rec = json.loads(line)
                if isinstance(rec, dict):
                    out.append(rec)
        return out

    def request(self, resp: httpx.Response) -> dict:
        """The one access record of that response (waits up to 3 s for it)."""
        rid = resp.headers["x-request-id"]
        found: list[dict] = []
        for _ in range(150):
            found = [r for r in self.records(settle=0) if r.get("event") == "request" and r.get("request_id") == rid]
            if found:
                break
            time.sleep(0.02)
        assert len(found) == 1, f"{len(found)} access records for {rid}"
        return found[0]
