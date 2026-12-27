"""S02-SEC-11: the purge role deletes expired keys only and reads nothing (D-37, Q-74, N-13, N-14). GATE.

As ``revenueos_purge`` itself (``REVENUEOS_PURGE_DATABASE_URL``), every transaction rolled back. The expired keys
are expired by construction: the app role stores them with ``created_at`` 8 days ago (the schema fixes
``expires_at`` at 7 days later); no clock is changed. S02-SEC-12 (orders of the operator steps) and the
mutation are in ``tests/failure_injection``; S02-SEC-13 and the startup check of S02-SEC-12 (e) need the
``revenueos-purge`` command (S02-T5).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from ._db import connect_app, insert_sql, run
from ._rows import build_row
from ._s02 import PURGE_DSN_ENV, create_goal, purge_connect, rolled_back
from ._s02_checks import DENIED, expect, purge_reaches_expired_rows_only

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.S02_SEC_11, pytest.mark.requires_env(PURGE_DSN_ENV)]


def store_key(dsn: str, tenant: uuid.UUID, goal: str, *, age: timedelta) -> str:
    """One committed key of that age, written by the app role in the tenant's context."""
    created = datetime.now(UTC) - age
    row = build_row("goal_requests", tenant, {"goals": uuid.UUID(goal)})
    row |= {"created_at": created, "expires_at": created + timedelta(days=7)}
    conn = connect_app(dsn, autocommit=False)
    try:
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))
        conn.execute(*insert_sql("goal_requests", row))
        conn.commit()
    finally:
        conn.close()
    return row["idempotency_key"]


def expired_and_live(db) -> tuple[int, int]:
    return db.query("SELECT count(*) FILTER (WHERE expires_at <= now()), count(*) FILTER (WHERE expires_at > now()) FROM goal_requests")[0]


@pytest.fixture
def keys(env, inspector, tenants):
    """An expired and a live key in both tenants."""
    for tenant, token in ((tenants.a, env.token_a), (tenants.b, env.token_b)):
        goal = create_goal(env.api_url, token)  # its own key is live
        store_key(env.app_database_url, tenant, goal, age=timedelta(days=8))
        store_key(env.app_database_url, tenant, goal, age=timedelta(days=7, seconds=1))
        store_key(env.app_database_url, tenant, goal, age=timedelta(days=7) - timedelta(minutes=5))


@pytest.fixture
def purge():
    conn = purge_connect()
    yield conn
    conn.close()


def test_purge_deletes_only_expired_keys(keys, purge, inspector, tenants) -> None:
    """In both contexts exactly the expired rows of all tenants; then nothing was really lost (rollback)."""
    before = expired_and_live(inspector)
    purge_reaches_expired_rows_only(purge, lambda: expired_and_live(inspector), tenants.a)
    assert expired_and_live(inspector) == before


@pytest.mark.parametrize("context", ["none", "tenant_a"])
def test_purge_reads_nothing_and_touches_nothing_else(keys, purge, inspector, tenants, context) -> None:
    """A WHERE, a RETURNING, any SELECT, and every write on any other table: 42501."""
    tenant = tenants.a if context == "tenant_a" else None
    before = inspector.table_counts()
    tables = ("goals", "tenants", "outbox_events", "domain_events", "consumer_inbox", "audit_log", "goal_operations", "alembic_version")
    probes = ["DELETE FROM goal_requests WHERE expires_at <= now()", "DELETE FROM goal_requests WHERE tenant_id IS NOT NULL",
              "DELETE FROM goal_requests RETURNING id", "SELECT 1 FROM goal_requests", "SELECT count(*) FROM goal_requests",
              "SELECT * FROM goal_requests", "UPDATE goal_requests SET response_status = 200", "TRUNCATE goal_requests",
              "INSERT INTO goal_requests DEFAULT VALUES", "UPDATE goal_requests SET expires_at = now()"]
    for t in tables:
        probes += [f"DELETE FROM {t}", f"SELECT 1 FROM {t}", f"TRUNCATE {t} CASCADE", f"INSERT INTO {t} DEFAULT VALUES"]
    probes += ["UPDATE goals SET status = 'cancelled'", "UPDATE outbox_events SET published_at = now()"]
    failures = []
    for stmt in probes:
        with rolled_back(purge, tenant):
            out = run(purge, stmt)
            if out.sqlstate != DENIED:
                failures.append(f"{stmt}: {out.sqlstate} {out.message!r} rowcount={out.rowcount}")
    assert failures == [], "\n".join(failures)
    with rolled_back(purge, tenant):
        purge.execute("SET LOCAL row_security = off")
        expect(run(purge, "DELETE FROM goal_requests"), sqlstate=DENIED, what="row_security=off")
    assert inspector.table_counts() == before


def test_second_purge_connection_is_refused(purge) -> None:
    """At most one connection (D-27, S02-ratified section 5)."""
    with pytest.raises(psycopg.OperationalError) as exc:
        purge_connect().close()
    assert "too many connections" in str(exc.value)
    assert purge.execute("SELECT 1").fetchone() == (1,)
