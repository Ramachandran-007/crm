"""Fixtures for tests/security (S01_SECURITY_TEST_LIST §3).

Env (DB-level rows):
  REVENUEOS_INSPECTOR_DATABASE_URL   D-06 inspector (revenueos_qa_inspector), read-only, BYPASSRLS
  REVENUEOS_APP_DATABASE_URL         app role (revenueos_app); the only app DSN name (S01-ratified §8.2)
  REVENUEOS_TENANT_A_ID / _B_ID      seeded synthetic tenants T_A / T_B (from REVENUEOS_SEED_CMD)
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass

import pytest

from revenueos_testlib import ConnectionRoleError, Db, Env, exit_on_role_error

from ._db import (
    S01_MINIMUM_TENANT_TABLES,
    TenantTable,
    connect_app,
    discover_tenant_tables,
    tenant_counts,
)


def _role_exit(exc: ConnectionRoleError):
    exit_on_role_error(exc)


@dataclass(frozen=True)
class Tenants:
    a: uuid.UUID
    b: uuid.UUID


@pytest.fixture(scope="session")
def inspector(env: Env) -> Db:
    db = Db(env.database_url)
    try:
        db.query("SELECT 1")  # identity-checked connection (A-13, D-06)
    except ConnectionRoleError as exc:
        _role_exit(exc)
    return db


@pytest.fixture
def app_conn(env: Env):
    """A NEW app-role connection (autocommit; tests issue BEGIN/ROLLBACK explicitly)."""
    opened = []

    def _open(autocommit: bool = True):
        try:
            conn = connect_app(env.app_database_url, autocommit=autocommit)
        except ConnectionRoleError as exc:
            _role_exit(exc)
        opened.append(conn)
        return conn

    yield _open
    for conn in opened:
        if not conn.closed:
            if conn.info.transaction_status != 0:  # never leave anything uncommitted behind
                conn.rollback()
            conn.close()


@pytest.fixture(scope="session")
def tenant_tables(inspector: Db) -> list[TenantTable]:
    """TENANT_TABLES discovered from the catalog (never hard-coded)."""
    tables, _unknown = discover_tenant_tables(inspector)
    missing = S01_MINIMUM_TENANT_TABLES - {t.name for t in tables}
    if missing:
        pytest.fail(
            f"S01 tenant tables not found via the inspector: {sorted(missing)}. Was revenueos_test migrated "
            "from blank with the project's migrate command, and the inspector provisioned afterwards?",
            pytrace=False,
        )
    return tables


@pytest.fixture(scope="session")
def tenants() -> Tenants:
    vals = {}
    for k in ("REVENUEOS_TENANT_A_ID", "REVENUEOS_TENANT_B_ID"):
        raw = (os.environ.get(k) or "").strip()
        if not raw:
            pytest.fail(f"non-vacuity precondition unmet: {k} is unset (it is written by REVENUEOS_SEED_CMD)", pytrace=False)
        try:
            vals[k] = uuid.UUID(raw)
        except ValueError:
            pytest.fail(f"non-vacuity precondition unmet: {k} is not a UUID", pytrace=False)
    t = Tenants(vals["REVENUEOS_TENANT_A_ID"], vals["REVENUEOS_TENANT_B_ID"])
    if t.a == t.b:
        pytest.fail("REVENUEOS_TENANT_A_ID equals REVENUEOS_TENANT_B_ID", pytrace=False)
    return t


@pytest.fixture(scope="session")
def s02_precondition_rows(env: Env, inspector: Db, tenants: Tenants) -> None:
    """One committed row for T_A and for T_B, if there is none yet, in every table that neither seed nor API fills: the
    inbox, the audit log, the operations and the seven tables of S04.

    Goals, keys and events come from the seed and accepted POSTs, as in S01. Inbox rows come from the
    dispatcher (S02-T5) and audit rows from commands, operation rows from a workflow, and none has to run before the A-07 rows. So they
    are written here through the real path: as the app role, in that tenant's own context, committed. The
    inbox row names a real event of the tenant and the consumer ``sec_probe``, which is no product consumer.
    The operation row names a real goal and a version that no workflow reaches; the run of S04 names the same goal, is
    settled as never started and costs nothing. No event is invented: without one the non-vacuity check below fails."""
    from ._db import insert_sql, set_tenant
    from ._rows import build_row

    for tenant in (tenants.a, tenants.b):
        event = inspector.scalar("SELECT id FROM domain_events WHERE tenant_id = %s ORDER BY id LIMIT 1", (tenant,))
        goal = inspector.scalar("SELECT id FROM goals WHERE tenant_id = %s ORDER BY id LIMIT 1", (tenant,))
        for table, parents in (("consumer_inbox", {"domain_events": event}), ("audit_log", {}), ("goal_operations", {"goals": goal}),
                               *((t, {"goals": goal}) for t in ("agent_runs", "model_calls", "usage_settlements", "goal_plans",
                                                                "tool_calls", "policy_decisions")), ("spend_days", {})):
            count = f"SELECT count(*) FROM {table} WHERE tenant_id = %s"
            if inspector.scalar(count, (tenant,)) or not all(parents.values()):
                continue
            conn = connect_app(env.app_database_url, autocommit=False)
            try:
                assert set_tenant(conn, str(tenant)).ok
                conn.execute(*insert_sql(table, build_row(table, tenant, parents)))
                conn.commit()
            finally:
                conn.close()


@pytest.fixture(scope="session")
def non_vacuity(
    inspector: Db, tenant_tables: list[TenantTable], tenants: Tenants, s02_precondition_rows: None
) -> dict[str, tuple[int, ...]]:
    """S01-SEC-02: every TENANT_TABLE has >= 1 row for T_A and >= 1 for T_B.

    Fails (never skips): a 0-row result on an empty table proves nothing, so the
    rows 03-07 that depend on this fixture then report ERROR, not PASS.
    """
    counts = tenant_counts(inspector, tenant_tables, (tenants.a, tenants.b))
    empty = {name: {"T_A": c[1], "T_B": c[2]} for name, c in counts.items() if c[1] < 1 or c[2] < 1}
    if empty:
        pytest.fail(
            "S01-SEC-02 non-vacuity precondition unmet (need >= 1 row per tenant in every tenant table, "
            f"created by the seed and accepted API POSTs): {empty}",
            pytrace=False,
        )
    return counts


@pytest.fixture
def cast(env: Env, principals):
    """The S02 principals (S02_SECURITY_TEST_LIST section 3.2), minted at test time."""
    from ._s02 import Cast

    return Cast(env, principals)
