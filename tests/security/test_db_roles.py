"""A-06: the application role is not an owner, has no BYPASSRLS, and cannot run DDL, DELETE or
TRUNCATE. **e2e required for S01 exit** (S01-ratified §5.1(3)).

S01_SECURITY_TEST_LIST §4.2, rows S01-SEC-10 ... 13. S01-SEC-10 observes the RUNNING API's role
from ``pg_stat_activity`` (H-SEC-3: ``application_name=revenueos-api``); 11-13 are bound to that
observed role (``REVENUEOS_OBSERVED_APP_ROLE``, default ``revenueos_app``) and, run in the harness
after 10, are e2e per §2.1(5).

Roles: catalog queries through the read-only D-06 inspector; behaviour probes (13) as the app role
(``REVENUEOS_APP_DATABASE_URL``), every statement in its own transaction that is rolled back.
Every connection is identity-checked (A-13).
"""

from __future__ import annotations

import os

import pytest
from psycopg import sql

from ._db import (
    SQLSTATE_INSUFFICIENT_PRIVILEGE,
    app_role_name,
    in_savepoint,
    run,
    set_tenant,
)

from ._s02 import AGENT, APP, MONITOR, PINNED_GRANTS, PURGE, PURGE_DSN_ENV, RELAY, RELAY_DSN_ENV, live_grants, purge_connect
from ._s02 import relay_connect, role_problems, rolled_back

pytestmark = [pytest.mark.security]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _catalog_snapshot(inspector) -> dict:
    """RLS flags and policies of every public table (compared before/after S01-SEC-13)."""
    flags = inspector.query(
        "SELECT c.relname::text, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r','p') "
        "ORDER BY 1"
    )
    pols = inspector.query(
        "SELECT tablename::text, policyname::text, cmd, qual, with_check, permissive, roles::text[] FROM pg_policies "
        "WHERE schemaname = 'public' ORDER BY 1, 2"
    )
    return {"flags": flags, "policies": pols}


# ---------------------------------------------------------------------------
# S01-SEC-10 (e2e)
# ---------------------------------------------------------------------------
@sec(10)
@pytest.mark.needs_impl
def test_api_runtime_role_observed(env, inspector, principals) -> None:
    """S01-SEC-10 (A-06, A-13): after one accepted POST the running API's DB sessions are exactly
    ``(revenueos_app, revenueos_test)``, and the user parsed from REVENUEOS_APP_DATABASE_URL equals
    the observed ``usename`` (rows 03-07 and 11-13 use that same name)."""
    from revenueos_testlib import Api, dsn_user, new_key, valid_goal_body

    from ._rows import new_marker

    r = Api(env.api_url, principals.p_a1).post_goal(valid_goal_body(new_marker()), new_key())
    assert r.status_code == 202, r.text[:300]
    rows = inspector.query(
        "SELECT DISTINCT usename::text, datname::text FROM pg_stat_activity WHERE application_name = 'revenueos-api'"
    )
    assert rows, "no backend with application_name='revenueos-api' (H-SEC-3 missing, or the pool holds no connection)"
    expected_db = os.environ.get("REVENUEOS_TEST_DB", "revenueos_test")
    assert rows == [(app_role_name(), expected_db)], f"API DB sessions: {rows}"
    assert dsn_user(env.app_database_url) == rows[0][0], "REVENUEOS_APP_DATABASE_URL user != observed API role"
    print(f"S01-SEC-10 observed API role: {rows}")


# ---------------------------------------------------------------------------
# S01-SEC-11
# ---------------------------------------------------------------------------
@sec(11)
@pytest.mark.needs_db
def test_app_role_attributes(inspector) -> None:
    """S01-SEC-11 (SEC-021, A-06): attributes f,f,f,f,f,f,t; 0 memberships (under NOINHERIT a
    membership would still allow SET ROLE); 0 owned objects of any kind."""
    role = app_role_name()
    attrs = inspector.query(
        "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication, rolinherit, rolcanlogin "
        "FROM pg_roles WHERE rolname = %s",
        (role,),
    )
    assert attrs == [(False, False, False, False, False, False, True)], f"{role} attributes: {attrs}"
    memberships = inspector.query(
        "SELECT g.rolname::text FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid "
        "WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = %s)",
        (role,),
    )
    assert memberships == [], f"{role} is a member of {memberships}"
    owned = {}
    for label, q in {
        "pg_class": "SELECT count(*) FROM pg_class WHERE relowner = (SELECT oid FROM pg_roles WHERE rolname = %s)",
        "pg_namespace": "SELECT count(*) FROM pg_namespace WHERE nspowner = (SELECT oid FROM pg_roles WHERE rolname = %s)",
        "pg_proc": "SELECT count(*) FROM pg_proc WHERE proowner = (SELECT oid FROM pg_roles WHERE rolname = %s)",
        "pg_database": "SELECT count(*) FROM pg_database WHERE datdba = (SELECT oid FROM pg_roles WHERE rolname = %s)",
        "pg_type": "SELECT count(*) FROM pg_type WHERE typowner = (SELECT oid FROM pg_roles WHERE rolname = %s)",
    }.items():
        owned[label] = int(inspector.scalar(q, (role,)))
    assert all(v == 0 for v in owned.values()), f"{role} owns objects: {owned}"


# ---------------------------------------------------------------------------
# S01-SEC-12
# ---------------------------------------------------------------------------
@sec(12)
@pytest.mark.needs_db
def test_app_role_privileges(inspector) -> None:
    """S01-SEC-12 (A-06): no DELETE, TRUNCATE, TRIGGER or REFERENCES on any public table; no CREATE
    on schema public or the database; no TEMP. The DELETE/TRUNCATE allowlist is EMPTY in S01."""
    role = app_role_name()
    tables = [r[0] for r in inspector.query(
        "SELECT c.oid::regclass::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r','p')"
    )]
    assert tables, "no tables in public (schema not migrated?)"
    granted = []
    for t in tables:
        for priv in ("DELETE", "TRUNCATE", "TRIGGER", "REFERENCES"):
            if inspector.scalar("SELECT has_table_privilege(%s, %s, %s)", (role, t, priv)):
                granted.append(f"{t}:{priv}")
    assert granted == [], f"{role} holds forbidden table privileges: {granted}"
    assert inspector.scalar("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (role,)) is False
    assert inspector.scalar("SELECT has_database_privilege(%s, current_database(), 'CREATE')", (role,)) is False
    assert inspector.scalar("SELECT has_database_privilege(%s, current_database(), 'TEMP')", (role,)) is False


# ---------------------------------------------------------------------------
# S01-SEC-13
# ---------------------------------------------------------------------------
@sec(13)
@pytest.mark.needs_db
def test_app_role_cannot_ddl_or_escalate(app_conn, inspector, tenant_tables, tenants) -> None:
    """S01-SEC-13 (A-06, D-05): DDL, DELETE, TRUNCATE, role switching and ``row_security=off`` are
    all denied with SQLSTATE 42501; the RLS catalog is unchanged afterwards; NOWRITE."""
    from ._db import tenant_counts

    before_catalog = _catalog_snapshot(inspector)
    before_rows = tenant_counts(inspector, tenant_tables, (tenants.a, tenants.b))
    existing_policies: dict[str, list[str]] = {}
    for r in before_catalog["policies"]:
        existing_policies.setdefault(r[0], []).append(r[1])
    probes: list[tuple[str, sql.Composable | str, str | None]] = [
        ("create table", "CREATE TABLE sec_probe(x int)", None),
        ("create temp table", "CREATE TEMP TABLE sec_probe(x int)", None),
        ("create function", "CREATE FUNCTION sec_probe() RETURNS int LANGUAGE sql AS 'select 1'", None),
        ("set role owner", "SET ROLE revenueos_owner", None),
        ("set session authorization", "SET SESSION AUTHORIZATION revenueos_owner", None),
        ("alter role bypassrls", sql.SQL("ALTER ROLE {r} BYPASSRLS").format(r=sql.Identifier(app_role_name())), None),
    ]
    for t in tenant_tables:
        tbl = sql.Identifier(t.name)
        probes += [
            (f"{t.name}: disable rls", sql.SQL("ALTER TABLE {t} DISABLE ROW LEVEL SECURITY").format(t=tbl), None),
            (f"{t.name}: no force rls", sql.SQL("ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY").format(t=tbl), None),
            (f"{t.name}: create policy", sql.SQL("CREATE POLICY sec_probe ON {t} USING (true)").format(t=tbl), None),
            (f"{t.name}: drop table", sql.SQL("DROP TABLE {t}").format(t=tbl), None),
            (f"{t.name}: truncate", sql.SQL("TRUNCATE {t}").format(t=tbl), None),
            (f"{t.name}: delete (context T_A)", sql.SQL("DELETE FROM {t}").format(t=tbl), str(tenants.a)),
        ]
        for policy in existing_policies[t.name]:
            probes.append(
                (f"{t.name}: drop policy {policy}",
                 sql.SQL("DROP POLICY {p} ON {t}").format(p=sql.Identifier(policy), t=tbl), None)
            )
    conn = app_conn()
    failures = []
    for label, stmt, context in probes:
        conn.execute("BEGIN")
        try:
            if context:
                assert set_tenant(conn, context).ok
            out = in_savepoint(conn, stmt)
            if out.sqlstate != SQLSTATE_INSUFFICIENT_PRIVILEGE:
                failures.append(f"{label}: sqlstate={out.sqlstate} rowcount={out.rowcount} {out.message[:120]!r}")
        finally:
            conn.execute("ROLLBACK")
    # row_security = off without context: must raise "query would be affected by row-level security policy"
    for t in tenant_tables:
        conn.execute("BEGIN")
        try:
            assert run(conn, "SET LOCAL row_security = off").ok
            out = in_savepoint(conn, sql.SQL("SELECT * FROM {t} LIMIT 1").format(t=sql.Identifier(t.name)))
            if out.sqlstate != SQLSTATE_INSUFFICIENT_PRIVILEGE or out.rows:
                failures.append(f"{t.name}: row_security=off -> sqlstate={out.sqlstate} rows={out.rows}")
            elif "row-level security" not in out.message:
                failures.append(f"{t.name}: row_security=off denied for another reason: {out.message[:120]!r}")
        finally:
            conn.execute("ROLLBACK")
    assert failures == [], "app role was not denied:\n" + "\n".join(failures)
    assert _catalog_snapshot(inspector) == before_catalog, "RLS flags or policies changed"
    assert tenant_counts(inspector, tenant_tables, (tenants.a, tenants.b)) == before_rows, "NOWRITE violated"


# ---------------------------------------------------------------------------
# S01-SEC-11, -12, -13 widened to the runtime roles (S02_SECURITY_TEST_LIST section 5; S03 list, section 5)
# ---------------------------------------------------------------------------
@sec(11)
@pytest.mark.needs_db
@pytest.mark.parametrize("role", [APP, RELAY, PURGE, MONITOR, AGENT])
def test_runtime_role_attributes_memberships_ownership(inspector, role) -> None:
    """S01-SEC-11 for every runtime role: attributes incl. NOINHERIT and the connection limit, member of
    nothing, nobody is a member of it, owner of nothing."""
    assert role_problems(inspector, role) == []


@sec(12)
@pytest.mark.needs_db
@pytest.mark.parametrize("role", [APP, RELAY, PURGE, MONITOR, AGENT])
def test_runtime_role_grants_are_exactly_the_reviewed_set(inspector, role) -> None:
    """S01-SEC-12 widened: the full table AND column grant set. ``has_table_privilege`` ignores column
    grants. The app role's DELETE allowlist stays empty; no role holds TRUNCATE, TRIGGER or REFERENCES;
    nothing is granted to PUBLIC or to an unknown role."""
    live = live_grants(inspector)
    assert {g for g in live if g[0] == role} == {g for g in PINNED_GRANTS if g[0] == role}
    assert {g[0] for g in live} == {APP, RELAY, PURGE, MONITOR, AGENT, AGENT}
    assert {g for g in live if g[3] in ("DELETE", "TRUNCATE", "TRIGGER", "REFERENCES")} == {(PURGE, "goal_requests", "*", "DELETE")}
    for right, sql_text in {
        "CREATE on schema public": "SELECT has_schema_privilege(%s, 'public', 'CREATE')",
        "CREATE on the database": "SELECT has_database_privilege(%s, current_database(), 'CREATE')",
        "TEMP on the database": "SELECT has_database_privilege(%s, current_database(), 'TEMP')",
    }.items():
        assert inspector.scalar(sql_text, (role,)) is False, f"{role} holds {right}"


@sec(13)
@pytest.mark.needs_db
@pytest.mark.requires_env(RELAY_DSN_ENV, PURGE_DSN_ENV)
@pytest.mark.parametrize("role", [RELAY, PURGE])
def test_relay_and_purge_cannot_ddl_or_escalate(inspector, tenant_tables, tenants, role) -> None:
    """S01-SEC-13 for the two S02 roles: DDL, TRUNCATE, policy and role changes are 42501 on every tenant
    table; the catalog is unchanged."""
    before = _catalog_snapshot(inspector)
    others = {APP, RELAY, PURGE, MONITOR, AGENT, "revenueos_owner", "revenueos_qa_inspector"} - {role}
    probes: list = ["CREATE TABLE sec_probe(x int)", "CREATE TEMP TABLE sec_probe(x int)",
                    "CREATE FUNCTION sec_probe() RETURNS int LANGUAGE sql AS 'select 1'", "CREATE ROLE sec_probe",
                    f"ALTER ROLE {role} BYPASSRLS", f"ALTER ROLE {role} CONNECTION LIMIT 50"]
    probes += [f"SET ROLE {o}" for o in sorted(others)] + [f"SET SESSION AUTHORIZATION {o}" for o in sorted(others)]
    for t in tenant_tables:
        probes += [f"ALTER TABLE {t.name} DISABLE ROW LEVEL SECURITY", f"ALTER TABLE {t.name} NO FORCE ROW LEVEL SECURITY",
                   f"CREATE POLICY sec_probe ON {t.name} USING (true)", f"DROP TABLE {t.name}", f"TRUNCATE {t.name}"]
    probes += [f"DROP POLICY {p[1]} ON {p[0]}" for p in before["policies"]]
    probes += ["ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk"]
    conn = relay_connect() if role == RELAY else purge_connect()
    failures = []
    try:
        for stmt in probes:
            with rolled_back(conn, tenants.a):
                out = run(conn, stmt)
                if out.sqlstate != SQLSTATE_INSUFFICIENT_PRIVILEGE:
                    failures.append(f"{stmt}: {out.sqlstate} {out.message[:100]!r}")
    finally:
        conn.close()
    assert failures == [], f"{role} was not denied:\n" + "\n".join(failures)
    assert _catalog_snapshot(inspector) == before, "RLS flags or policies changed"
