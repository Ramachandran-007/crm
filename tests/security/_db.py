"""DB helpers for the S01 security rows: catalog discovery, NOWRITE, probes.

QA-owned; imports no implementation code. Two roles only:
  * inspector (D-06, ``REVENUEOS_INSPECTOR_DATABASE_URL``): every catalog query
    and every row-state assertion, read-only;
  * app (``revenueos_app``; ``REVENUEOS_APP_DATABASE_URL``): only the rows whose purpose is to exercise
    the application role directly (A-06/A-07). Every write it attempts runs in a
    transaction that is rolled back, whatever the outcome.
Every connection is identity-checked (A-13) by ``revenueos_testlib.checked_connect``.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from typing import Any

from psycopg import sql

from revenueos_testlib import Db, checked_connect

# Reviewed allowlist of non-tenant tables in ``public`` (S01_SECURITY_TEST_LIST §3.3). ``spend_months`` is the one new entry
# of S04 (design section 16, step 3): one number per month, no tenant in it; its rows are the app role's alone (S04-SEC-15).
NON_TENANT_TABLES = frozenset({"alembic_version", "spend_months"})
# Floor, not the definition: discovery is catalog-driven, but an S01 schema that
# lacks any of these is not the schema under test (prevents a vacuous pass). Widened for schema 0003
# (S02_SECURITY_TEST_LIST section 5) 0004 (S03 list, section 5) and 0005 (S04 design, section 16): the four S01 tables, three of S02, one of S03, seven of S04.
S01_MINIMUM_TENANT_TABLES = frozenset(
    {"tenants", "goals", "goal_requests", "outbox_events", "domain_events", "consumer_inbox", "audit_log",
     "goal_operations", "agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions", "spend_days"}
)
# SR-81, OQ-3: the ONLY tenant table the app role may not read. SELECT there must be 42501, not "0 rows or
# 42501"; every other table must answer with 0 rows. Paired with the positive tests of S02-SEC-10.
APP_CANNOT_SELECT = frozenset({"audit_log"})
# Q-73: a column the app role MAY update, so an UPDATE probe reaches the policy (rowcount 0) and does not
# stop at a missing column grant. The app has no UPDATE on any other tenant table (42501). S04 adds two: the day counter, and
# ``tenants.effect_lock``, which can hold one value only (S04 design sections 9.3 and 14, SR-122).
APP_UPDATE_COLUMN = {"goals": "status", "spend_days": "used_minor", "tenants": "effect_lock"}

# How PostgreSQL deparses NULLIF(current_setting('app.tenant_id', true), '') (D-05).
NULLIF_TEXT = "NULLIF(current_setting('app.tenant_id'::text, true), ''::text)"

SQLSTATE_INSUFFICIENT_PRIVILEGE = "42501"
SQLSTATE_INVALID_TEXT_REPRESENTATION = "22P02"


def app_role_name() -> str:
    """Expected runtime role. §2.1(5): once S01-SEC-10 observes the API's role from
    pg_stat_activity, the harness exports it here so 03-07 use the observed name."""
    return os.environ.get("REVENUEOS_OBSERVED_APP_ROLE") or os.environ.get("REVENUEOS_APP_USER") or "revenueos_app"


def connect_app(dsn: str, *, autocommit: bool = True):
    from revenueos_testlib import dsn_user

    user = dsn_user(dsn)
    expected = app_role_name()
    if user != expected:
        from revenueos_testlib import ConnectionRoleError

        raise ConnectionRoleError(f"app DSN user {user!r} is not the app role {expected!r}")
    return checked_connect(dsn, kind="app", autocommit=autocommit)


# ---------------------------------------------------------------------------
# Catalog (inspector)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TenantTable:
    name: str
    key: str  # "tenant_id", or "id" for tenants


def public_tables(db: Db) -> list[tuple[str, str]]:
    return db.query(
        "SELECT c.relname::text, c.relkind::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r','p') ORDER BY c.relname"
    )


def discover_tenant_tables(db: Db) -> tuple[list[TenantTable], list[str]]:
    """TENANT_TABLES per §3.3, plus the tables that are in neither set."""
    rows = db.query(
        """
        SELECT c.relname::text,
               EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'tenant_id'
                        AND a.attnum > 0 AND NOT a.attisdropped)
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public' AND c.relkind IN ('r','p')
         ORDER BY c.relname
        """
    )
    tenant, unknown = [], []
    for name, has_tenant_id in rows:
        if name == "tenants":
            tenant.append(TenantTable(name, "id"))
        elif has_tenant_id:
            tenant.append(TenantTable(name, "tenant_id"))
        elif name not in NON_TENANT_TABLES:
            unknown.append(name)
    return tenant, unknown


def table_columns(db: Db, table: str) -> list[dict[str, Any]]:
    rows = db.query(
        """
        SELECT a.attname::text, a.attnotnull, a.atthasdef, a.attgenerated::text, a.attidentity::text
          FROM pg_attribute a
         WHERE a.attrelid = to_regclass(%s) AND a.attnum > 0 AND NOT a.attisdropped
         ORDER BY a.attnum
        """,
        (f"public.{table}",),
    )
    return [
        {"name": n, "not_null": nn, "has_default": hd, "generated": bool(g), "identity": i or ""}
        for n, nn, hd, g, i in rows
    ]


def first_non_key_column(db: Db, t: TenantTable) -> str:
    """The column an UPDATE probe touches: the granted one where there is one (Q-73), else the first."""
    if t.name in APP_UPDATE_COLUMN:
        return APP_UPDATE_COLUMN[t.name]
    for c in table_columns(db, t.name):
        if c["name"] != t.key and not c["generated"] and c["identity"] != "a":
            return c["name"]
    raise AssertionError(f"{t.name}: no updatable non-key column")


def tenant_counts(db: Db, tables: list[TenantTable], tenants: tuple[uuid.UUID, ...]) -> dict[str, tuple[int, ...]]:
    """{table: (total, count for tenants[0], count for tenants[1], ...)} via the inspector."""
    out: dict[str, tuple[int, ...]] = {}
    for t in tables:
        filters = sql.SQL(", ").join(
            sql.SQL("count(*) FILTER (WHERE {k} = %s)").format(k=sql.Identifier(t.key)) for _ in tenants
        )
        q = sql.SQL("SELECT count(*), {f} FROM {t}").format(f=filters, t=sql.Identifier(t.name))
        row = db.query(q, tuple(tenants))[0]
        out[t.name] = tuple(int(v) for v in row)
    return out


# ---------------------------------------------------------------------------
# Probes (app role, explicit BEGIN/ROLLBACK on an autocommit connection)
# ---------------------------------------------------------------------------
@dataclass
class Outcome:
    sqlstate: str | None
    rowcount: int | None = None
    rows: list[tuple] | None = None
    message: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.sqlstate is None


def run(conn, query, params: tuple | dict = ()) -> Outcome:
    """Execute one statement inside the CURRENT transaction (caller owns BEGIN/ROLLBACK)."""
    import psycopg

    try:
        cur = conn.execute(query, params)
    except psycopg.Error as exc:
        return Outcome(exc.sqlstate, message=(exc.diag.message_primary or str(exc))[:300], detail=exc.diag.message_detail or "")
    rows = cur.fetchall() if cur.description else None
    return Outcome(None, rowcount=cur.rowcount, rows=rows)


def in_savepoint(conn, query, params: tuple | dict = ()) -> Outcome:
    """Run one statement in a savepoint so a failure does not abort the enclosing transaction."""
    conn.execute("SAVEPOINT sec_probe")
    out = run(conn, query, params)
    conn.execute("ROLLBACK TO SAVEPOINT sec_probe")
    conn.execute("RELEASE SAVEPOINT sec_probe")
    return out


def insert_sql(table: str, row: dict[str, Any]) -> tuple[sql.Composed, dict[str, Any]]:
    cols = list(row)
    q = sql.SQL("INSERT INTO {t} ({c}) VALUES ({v})").format(
        t=sql.Identifier(table),
        c=sql.SQL(", ").join(sql.Identifier(c) for c in cols),
        v=sql.SQL(", ").join(sql.Placeholder(c) for c in cols),
    )
    return q, row


def set_tenant(conn, value: str) -> Outcome:
    """The only way the tenant is set (D-05): transaction-local, bound parameter."""
    return run(conn, "SELECT set_config('app.tenant_id', %s, true)", (value,))


def backend_pid(conn) -> int:
    return conn.execute("SELECT pg_backend_pid()").fetchone()[0]
