"""A-07: RLS fails closed. GATE: blocks all tenant-data PRs (S01-ratified §5.1(1)).

Implements S01_SECURITY_TEST_LIST §4.1, rows S01-SEC-01 ... S01-SEC-08.

  * DB-level rows (01, 03-07) connect as the app role (``revenueos_app``) and
    inspect through the read-only D-06 inspector. Every write the app role
    attempts runs inside a transaction that is rolled back, whatever happens.
  * Tenant tables are discovered from the catalog (never hard-coded).
  * 03-07 depend on the S01-SEC-02 non-vacuity fixture, which FAILS (never
    skips) if any tenant table lacks rows for T_A or T_B.
  * S01-SEC-08 is HTTP e2e; it is skipped with an explicit reason until the
    S01 API exists (never xfail; in gate mode a missing API is a hard error).

Gate command (repository root):
    tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA
"""

from __future__ import annotations

import os
import time
import uuid

import httpx
import pytest
from psycopg import sql

from revenueos_testlib import checked_connect

from ._db import (
    APP_CANNOT_SELECT,
    APP_UPDATE_COLUMN,
    NULLIF_TEXT,
    SQLSTATE_INSUFFICIENT_PRIVILEGE,
    SQLSTATE_INVALID_TEXT_REPRESENTATION,
    TenantTable,
    app_role_name,
    backend_pid,
    discover_tenant_tables,
    first_non_key_column,
    in_savepoint,
    insert_sql,
    run,
    set_tenant,
    table_columns,
    tenant_counts,
)
from ._rows import PARENTS, build_row, check_factory_against_catalog, factory_for
from ._s02 import PINNED_ROLE_POLICIES, live_policies

pytestmark = [pytest.mark.security, pytest.mark.a07_gate]

DB = pytest.mark.needs_db


def sec(n: int):
    """Row marker, so ``-k SEC_0`` / ``-m S01_SEC_03`` select by S01_SECURITY_TEST_LIST id."""
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")

RLS_VIOLATION = "row-level security"
CMD_READ = {"ALL", "SELECT", "UPDATE", "DELETE"}
CMD_WRITE = {"ALL", "INSERT", "UPDATE"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _ident(name: str) -> sql.Identifier:
    return sql.Identifier(name)


def _assert_insert_denied(outcome, table: str, *, allow_22p02: bool = False) -> None:
    allowed = {SQLSTATE_INSUFFICIENT_PRIVILEGE} | ({SQLSTATE_INVALID_TEXT_REPRESENTATION} if allow_22p02 else set())
    assert not outcome.ok, f"{table}: INSERT SUCCEEDED for the app role (RLS did not fail closed)"
    assert outcome.sqlstate != SQLSTATE_INVALID_TEXT_REPRESENTATION or allow_22p02, (
        f"{table}: INSERT raised 22P02 (pre-D-05 policy form): {outcome.message}"
    )
    assert outcome.sqlstate in allowed, f"{table}: INSERT raised {outcome.sqlstate} {outcome.message!r}, expected 42501"


def _assert_update_changes_nothing(outcome, table: str) -> str:
    """Exactly one closed mode per table: rowcount 0 where the app role may update the column (``goals``, and
    since S04 ``spend_days`` and ``tenants``: the POLICY hides the row, Q-73), 42501 everywhere else (no UPDATE grant). Returns the mode."""
    mode = _update_mode(outcome, table)
    expected = "rowcount=0" if table in APP_UPDATE_COLUMN else "42501"
    assert mode == expected, f"{table}: UPDATE was stopped by {mode}, expected {expected}"
    return mode


def _update_mode(outcome, table: str) -> str:
    if outcome.ok:
        assert outcome.rowcount == 0, f"{table}: UPDATE changed {outcome.rowcount} row(s)"
        return "rowcount=0"
    assert outcome.sqlstate == SQLSTATE_INSUFFICIENT_PRIVILEGE, (
        f"{table}: UPDATE raised {outcome.sqlstate} {outcome.message!r}, expected rowcount 0 or 42501"
    )
    return "42501"


def _assert_select_not_granted(conn, t: TenantTable, *, malformed_context: bool = False) -> None:
    """``audit_log`` only (SR-81): the app role may add rows and never read one, in any context. With a
    malformed context the planner may evaluate the policy first: 22P02, equally closed, as in S01-SEC-06."""
    assert APP_CANNOT_SELECT == {"audit_log"}, "a wider exception needs a ruling"
    for what in ("count(*)", "*", "1"):
        out = in_savepoint(conn, sql.SQL("SELECT {w} FROM {t}").format(w=sql.SQL(what), t=_ident(t.name)))
        if malformed_context and out.sqlstate == SQLSTATE_INVALID_TEXT_REPRESENTATION:
            continue
        assert out.sqlstate == SQLSTATE_INSUFFICIENT_PRIVILEGE and "permission denied" in out.message, (
            f"{t.name}: SELECT {what} -> {out.sqlstate} {out.message!r} rows={out.rows}, expected 42501 (no grant)"
        )


def _no_context_select(conn, t: TenantTable) -> None:
    """S01-SEC-03 checks on the current transaction: 0 rows, no exception (not 22P02)."""
    if t.name in APP_CANNOT_SELECT:
        _assert_select_not_granted(conn, t)
        return
    count = in_savepoint(conn, sql.SQL("SELECT count(*) FROM {t}").format(t=_ident(t.name)))
    assert count.sqlstate != SQLSTATE_INVALID_TEXT_REPRESENTATION, (
        f"{t.name}: SELECT raised 22P02 without tenant context: the policy uses the pre-D-05 form"
    )
    assert count.ok, f"{t.name}: SELECT raised {count.sqlstate} {count.message!r}"
    assert count.rows[0][0] == 0, f"{t.name}: {count.rows[0][0]} row(s) visible without tenant context"
    rows = in_savepoint(conn, sql.SQL("SELECT * FROM {t} LIMIT 5").format(t=_ident(t.name)))
    assert rows.ok and rows.rows == [], f"{t.name}: rows visible without tenant context ({rows.sqlstate})"


def _no_context_insert(conn, t: TenantTable, tenant_value: uuid.UUID) -> None:
    q, params = insert_sql(t.name, build_row(t.name, tenant_value))
    _assert_insert_denied(in_savepoint(conn, q, params), t.name)


def _counts(inspector, tables, tenants):
    return tenant_counts(inspector, tables, (tenants.a, tenants.b))


# ---------------------------------------------------------------------------
# S01-SEC-01
# ---------------------------------------------------------------------------
@sec(1)
@DB
def test_rls_catalog(inspector, env) -> None:
    """S01-SEC-01 (SEC-021, A-07, D-05, D-19): RLS catalog ratchet."""
    problems: list[str] = []
    tables, unknown = discover_tenant_tables(inspector)
    names = {t.name for t in tables}
    for name in unknown:
        problems.append(f"{name}: table in public is neither a tenant table nor on NON_TENANT_TABLES")
    from ._db import S01_MINIMUM_TENANT_TABLES

    if not S01_MINIMUM_TENANT_TABLES <= names:
        problems.append(f"tenant tables missing: {sorted(S01_MINIMUM_TENANT_TABLES - names)}")
    # Widened for S02 (D-26, D-48, S02_SECURITY_TEST_LIST section 5) and S03 (D-53): exactly the reviewed role-bound
    # policies (six for relay and purge, three for each of the monitor's four tables), equal in every field, are not tenant isolation. A missing one is a problem as well (a
    # permissive one without its limit). Everything else still has to pass the D-05 checks below.
    live = live_policies(inspector)
    problems += [f"reviewed role-bound policy missing or changed: {p}" for p in sorted(PINNED_ROLE_POLICIES - live, key=str)]

    # (1) relations
    rel = {
        r[0]: r
        for r in inspector.query(
            "SELECT c.relname::text, c.relkind::text, c.relrowsecurity, c.relforcerowsecurity, "
            "pg_get_userbyid(c.relowner)::text, c.reloptions FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind IN ('r','p','v','m')"
        )
    }
    # (2) policies
    policies: dict[str, list[tuple]] = {}
    for row in inspector.query(
        "SELECT tablename::text, policyname::text, permissive, roles::text[], cmd, qual, with_check "
        "FROM pg_policies WHERE schemaname = 'public'"
    ):
        if (row[0], row[1], row[2], ",".join(row[3]), *row[4:]) in PINNED_ROLE_POLICIES:
            continue
        policies.setdefault(row[0], []).append(row)

    app = app_role_name()
    for t in tables:
        _name, _kind, enabled, forced, owner, _opts = rel[t.name]
        if not enabled:
            problems.append(f"{t.name}: relrowsecurity is false (RLS not ENABLED)")
        if not forced:
            problems.append(f"{t.name}: relforcerowsecurity is false (RLS not FORCED)")
        if owner == app:
            problems.append(f"{t.name}: owned by the app role {app!r}")
        pols = policies.get(t.name, [])
        cmds = {p[4] for p in pols}
        if "ALL" not in cmds and not {"SELECT", "INSERT", "UPDATE"} <= cmds:
            problems.append(f"{t.name}: policies do not cover SELECT, INSERT and UPDATE (cmds={sorted(cmds)})")
        for _tbl, pname, _perm, _roles, cmd, qual, with_check in pols:
            for label, expr, needed in (("USING", qual, cmd in CMD_READ), ("WITH CHECK", with_check, cmd in CMD_WRITE)):
                if expr is not None and expr.strip().strip("()").lower() == "true":
                    problems.append(f"{t.name}.{pname}: {label} is constant true")
                if not needed:
                    continue
                if expr is None:
                    problems.append(f"{t.name}.{pname} ({cmd}): {label} is NULL (D-05 requires USING and WITH CHECK)")
                elif NULLIF_TEXT not in expr:
                    problems.append(f"{t.name}.{pname} ({cmd}): {label} lacks the D-05 NULLIF form: {expr!r}")
                elif t.key not in expr:
                    problems.append(f"{t.name}.{pname} ({cmd}): {label} does not reference key column {t.key!r}")

    # materialized views and views
    matviews = sorted(n for n, r in rel.items() if r[1] == "m")
    if matviews:
        problems.append(f"materialized views present (RLS does not apply to them): {matviews}")
    for name, r in rel.items():
        if r[1] == "v" and "security_invoker=true" not in (r[5] or []):
            problems.append(f"view {name}: security_invoker=true missing from reloptions {r[5]}")
    # (3) SECURITY DEFINER functions (allowlist is empty in S01)
    secdef = [
        r[0]
        for r in inspector.query(
            "SELECT p.proname::text FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND p.prosecdef"
        )
    ]
    if secdef:
        problems.append(f"SECURITY DEFINER functions in public: {sorted(secdef)}")

    assert not problems, "S01-SEC-01 RLS catalog problems:\n  " + "\n  ".join(problems)


# ---------------------------------------------------------------------------
# S01-SEC-02
# ---------------------------------------------------------------------------
@sec(2)
@DB
def test_non_vacuity(non_vacuity, tenant_tables) -> None:
    """S01-SEC-02 (A-07): every tenant table has rows for both T_A and T_B (fixture fails otherwise)."""
    assert {t.name for t in tenant_tables} == set(non_vacuity)
    for name, (_total, a, b) in non_vacuity.items():
        assert a >= 1 and b >= 1, name


@sec(4)
@DB
def test_row_factories_cover_every_tenant_table(inspector, tenant_tables) -> None:
    """Precondition of S01-SEC-04: a factory per TENANT_TABLE, valid against the live catalog."""
    problems: list[str] = []
    for t in tenant_tables:
        factory_for(t.name)  # raises MissingFactoryError
        problems += check_factory_against_catalog(t.name, table_columns(inspector, t.name))
    assert not problems, "row factory problems (fix tests/security/_rows.py):\n  " + "\n  ".join(problems)


# ---------------------------------------------------------------------------
# S01-SEC-03
# ---------------------------------------------------------------------------
@sec(3)
@DB
def test_no_context_reads_zero_rows(app_conn, inspector, tenant_tables, non_vacuity) -> None:
    """S01-SEC-03 (SEC-022a, A-07, D-05): no tenant context -> SELECT returns 0 rows, no error."""
    conn = app_conn()  # a NEW connection: app.tenant_id was never set in this session
    for t in tenant_tables:
        conn.execute("BEGIN")
        try:
            setting = run(conn, "SELECT current_setting('app.tenant_id', true)")
            assert setting.ok and setting.rows[0][0] is None, f"app.tenant_id preset on a new connection: {setting}"
            _no_context_select(conn, t)
        finally:
            conn.execute("ROLLBACK")
        assert non_vacuity[t.name][0] > 0, f"{t.name}: inspector sees 0 rows; the 0-row result would be vacuous"


# ---------------------------------------------------------------------------
# S01-SEC-04
# ---------------------------------------------------------------------------
@sec(4)
@DB
def test_no_context_insert_fails(app_conn, inspector, tenant_tables, tenants, non_vacuity) -> None:
    """S01-SEC-04 (SEC-022a, A-07, D-05): no tenant context -> INSERT 42501 and UPDATE changes nothing."""
    before = _counts(inspector, tenant_tables, tenants)
    conn = app_conn()
    modes = {}
    for t in tenant_tables:
        factory_for(t.name)
        conn.execute("BEGIN")
        try:
            assert run(conn, "SELECT current_setting('app.tenant_id', true)").rows[0][0] is None
            # (a) INSERT a valid row for T_A (for tenants: a fresh id)
            tenant_value = uuid.uuid4() if t.name == "tenants" else tenants.a
            _no_context_insert(conn, t, tenant_value)
            # (b) UPDATE t SET <first non-key column> = <same column>
            col = first_non_key_column(inspector, t)
            upd = in_savepoint(conn, sql.SQL("UPDATE {t} SET {c} = {c}").format(t=_ident(t.name), c=_ident(col)))
            modes[t.name] = _assert_update_changes_nothing(upd, t.name)
        finally:
            conn.execute("ROLLBACK")
    assert _counts(inspector, tenant_tables, tenants) == before, "NOWRITE violated"


@sec(4)
@DB
def test_insert_denial_is_rls_not_a_broken_factory(app_conn, inspector, tenant_tables, tenants, non_vacuity) -> None:
    """Positive control for S01-SEC-04/07: WITH the right context the same factory row is accepted
    (rolled back), so the 42501 in the negative rows comes from RLS, not from a bad row.
    Tables where the app role has no INSERT grant are reported (their denial is 'permission denied')."""
    before = _counts(inspector, tenant_tables, tenants)
    app = app_role_name()
    conn = app_conn()
    no_insert_grant = []
    for t in tenant_tables:
        # any column: after 0003 the INSERT on outbox_events is a column grant, which has_table_privilege ignores
        can_insert = inspector.scalar("SELECT has_any_column_privilege(%s, %s, 'INSERT')", (app, f"public.{t.name}"))
        if not can_insert:
            no_insert_grant.append(t.name)
            continue
        conn.execute("BEGIN")
        try:
            assert set_tenant(conn, str(tenants.a)).ok
            parents: dict[str, uuid.UUID] = {}
            for parent in PARENTS.get(t.name, ()):
                prow = build_row(parent, tenants.a, parents)
                q, p = insert_sql(parent, prow)
                out = run(conn, q, p)
                assert out.ok, f"{parent} parent insert under context T_A failed: {out.sqlstate} {out.message!r}"
                if "id" in prow:  # the tables of S04 have the key of their run and no id
                    parents[parent] = prow["id"]
            q, p = insert_sql(t.name, build_row(t.name, tenants.a, parents))
            out = run(conn, q, p)
            assert out.ok, f"{t.name}: factory row rejected UNDER CONTEXT T_A: {out.sqlstate} {out.message!r}"
        finally:
            conn.execute("ROLLBACK")
    assert _counts(inspector, tenant_tables, tenants) == before, "NOWRITE violated (rollback failed?)"
    assert no_insert_grant == ["tenants"], f"no positive control for {no_insert_grant}; only tenants may lack INSERT"
    if no_insert_grant:
        print(f"app role has no INSERT grant on: {no_insert_grant} (denial there is 42501 permission denied)")


# ---------------------------------------------------------------------------
# S01-SEC-05
# ---------------------------------------------------------------------------
def _tx2_fail_closed(conn, inspector, tenant_tables, tenants) -> None:
    """Tx2 on the reused connection: '' setting, every SELECT 0 rows w/o error, every INSERT 42501."""
    conn.execute("BEGIN")
    try:
        setting = run(conn, "SELECT current_setting('app.tenant_id', true)")
        assert setting.ok and setting.rows[0][0] == "", (
            f"expected '' after a transaction-local set_config (S00 pitfall), got {setting.rows}"
        )
        for t in tenant_tables:
            _no_context_select(conn, t)
            _no_context_insert(conn, t, uuid.uuid4() if t.name == "tenants" else tenants.a)
    finally:
        conn.execute("ROLLBACK")


def _tx1(conn, tenants, ending: str) -> None:
    conn.execute("BEGIN")
    assert set_tenant(conn, str(tenants.a)).ok
    out = run(
        conn,
        "SELECT count(*), bool_and(tenant_id = %s) FROM goals",
        (tenants.a,),
    )
    assert out.ok and out.rows[0][0] > 0 and out.rows[0][1] is True, (
        f"Tx1 under T_A must see only T_A goals and at least one: {out}"
    )
    if ending == "commit":
        conn.execute("COMMIT")
    elif ending == "rollback":
        conn.execute("ROLLBACK")
    elif ending == "error":
        err = run(conn, "SELECT 1/0")
        assert err.sqlstate == "22012", err
        conn.execute("ROLLBACK")
    else:  # pragma: no cover
        raise ValueError(ending)


@sec(5)
@DB
@pytest.mark.parametrize("ending", ["commit", "rollback", "error"])
def test_context_does_not_survive_transaction(env, app_conn, inspector, tenant_tables, tenants, non_vacuity, ending) -> None:
    """S01-SEC-05 (SEC-022c, A-07, D-05): after set_config(..., true) the next transaction on the
    SAME connection is fail-closed. (i) one raw psycopg connection; (ii) a ConnectionPool(1, 1)."""
    from psycopg_pool import ConnectionPool

    from revenueos_testlib import ConnectionRoleError, assert_connection_identity, exit_on_role_error, guard_dsn

    before = _counts(inspector, tenant_tables, tenants)

    # (i) raw connection
    conn = app_conn()
    pid = backend_pid(conn)
    _tx1(conn, tenants, ending)
    assert backend_pid(conn) == pid, "physical connection changed"
    _tx2_fail_closed(conn, inspector, tenant_tables, tenants)
    assert backend_pid(conn) == pid

    # (ii) pooled connection, min_size = max_size = 1, no reset/DISCARD between checkouts
    dsn = env.app_database_url
    user = guard_dsn(dsn)
    assert user == app_role_name()
    with ConnectionPool(dsn, min_size=1, max_size=1, kwargs={"autocommit": True}, open=True) as pool:
        with pool.connection() as c1:
            try:
                assert_connection_identity(c1, kind="app", expected_user=user)
            except ConnectionRoleError as exc:
                exit_on_role_error(exc)
            pid1 = backend_pid(c1)
            _tx1(c1, tenants, ending)
        with pool.connection() as c2:
            assert backend_pid(c2) == pid1, "pool handed out a different physical connection"
            _tx2_fail_closed(c2, inspector, tenant_tables, tenants)

    assert _counts(inspector, tenant_tables, tenants) == before, "NOWRITE violated"


# ---------------------------------------------------------------------------
# S01-SEC-06
# ---------------------------------------------------------------------------
@sec(6)
@DB
@pytest.mark.parametrize("value", ["", "T_X", "not-a-uuid"], ids=["empty", "unknown-tenant", "malformed"])
def test_bad_context_values(app_conn, inspector, tenant_tables, tenants, non_vacuity, value) -> None:
    """S01-SEC-06 (A-07, D-05): empty, unknown or malformed context values fail closed.
    Run against every tenant table (the list names ``goals``; this is a superset)."""
    before = _counts(inspector, tenant_tables, tenants)
    setting = str(uuid.uuid4()) if value == "T_X" else value
    conn = app_conn()
    for t in tenant_tables:
        conn.execute("BEGIN")
        try:
            assert set_tenant(conn, setting).ok
            count = in_savepoint(conn, sql.SQL("SELECT count(*) FROM {t}").format(t=_ident(t.name)))
            if t.name in APP_CANNOT_SELECT:
                _assert_select_not_granted(conn, t, malformed_context=(value == "not-a-uuid"))
            elif value == "not-a-uuid":
                assert count.sqlstate == SQLSTATE_INVALID_TEXT_REPRESENTATION, (
                    f"{t.name}: malformed context should raise 22P02 (error = closed), got {count}"
                )
                assert count.rows is None, f"{t.name}: rows returned with a malformed context"
            else:
                assert count.ok and count.rows[0][0] == 0, f"{t.name}: context {value!r} -> {count}"
            tenant_value = uuid.uuid4() if t.name == "tenants" else tenants.a
            q, p = insert_sql(t.name, build_row(t.name, tenant_value))
            _assert_insert_denied(in_savepoint(conn, q, p), t.name, allow_22p02=(value == "not-a-uuid"))
        finally:
            conn.execute("ROLLBACK")
    assert _counts(inspector, tenant_tables, tenants) == before, "NOWRITE violated"


# ---------------------------------------------------------------------------
# S01-SEC-07
# ---------------------------------------------------------------------------
@sec(7)
@DB
def test_with_check_cross_tenant(app_conn, inspector, tenant_tables, tenants, non_vacuity) -> None:
    """S01-SEC-07 (A-07, D-05): with context T_A, WITH CHECK blocks cross-tenant INSERT/UPDATE
    and USING hides T_B's rows."""
    before = _counts(inspector, tenant_tables, tenants)
    conn = app_conn()
    report = {}
    for t in tenant_tables:
        k = _ident(t.key)
        tbl = _ident(t.name)
        conn.execute("BEGIN")
        try:
            assert set_tenant(conn, str(tenants.a)).ok
            # positive control: own rows are visible, exactly the inspector's T_A count
            own = in_savepoint(conn, sql.SQL("SELECT count(*) FROM {t}").format(t=tbl))
            if t.name in APP_CANNOT_SELECT:
                _assert_select_not_granted(conn, t)
            else:
                assert own.ok and own.rows[0][0] == before[t.name][1], (
                    f"{t.name}: under T_A the app sees {own.rows}, inspector T_A count {before[t.name][1]}"
                )
            # (a) INSERT a row for T_B
            q, p = insert_sql(t.name, build_row(t.name, tenants.b))
            _assert_insert_denied(in_savepoint(conn, q, p), t.name)
            # (b) move own rows to T_B
            moved = in_savepoint(
                conn, sql.SQL("UPDATE {t} SET {k} = %s WHERE {k} = %s").format(t=tbl, k=k), (tenants.b, tenants.a)
            )
            assert not moved.ok and moved.sqlstate == SQLSTATE_INSUFFICIENT_PRIVILEGE, (
                f"{t.name}: UPDATE {t.key}=T_B WHERE {t.key}=T_A -> {moved.sqlstate} rowcount={moved.rowcount}"
            )
            report[t.name] = "WITH CHECK" if RLS_VIOLATION in moved.message else "permission denied"
            # (c) touch T_B's rows
            col = _ident(first_non_key_column(inspector, t))
            touch = in_savepoint(
                conn, sql.SQL("UPDATE {t} SET {c} = {c} WHERE {k} = %s").format(t=tbl, c=col, k=k), (tenants.b,)
            )
            _assert_update_changes_nothing(touch, t.name)
            # (d) T_B's rows are invisible
            seen = in_savepoint(conn, sql.SQL("SELECT count(*) FROM {t} WHERE {k} = %s").format(t=tbl, k=k), (tenants.b,))
            if t.name in APP_CANNOT_SELECT:
                assert seen.sqlstate == SQLSTATE_INSUFFICIENT_PRIVILEGE, f"{t.name}: {seen}"
            else:
                assert seen.ok and seen.rows[0][0] == 0, f"{t.name}: T_B rows visible under T_A: {seen.rows}"
        finally:
            conn.execute("ROLLBACK")
    assert _counts(inspector, tenant_tables, tenants) == before, "NOWRITE violated in T_A or T_B"
    print(f"S01-SEC-07 (b) denial mode per table: {report}")


# ---------------------------------------------------------------------------
# S01-SEC-08 (HTTP e2e)
# ---------------------------------------------------------------------------
API_APPLICATION_NAME = "revenueos-api"  # H-SEC-3
# SR-01: the inspector has no pg_read_all_stats, so for other roles' sessions pg_stat_activity
# shows usename / application_name / datname / pid but NULL backend_type, state, query, ... .
# Filter only on the columns that stay visible (verified against revenueos_test as the inspector).
API_BACKENDS_SQL = (
    "SELECT count(*) FROM pg_stat_activity "
    "WHERE application_name = %s AND usename = %s AND datname = current_database()"
)


def _api_backends(inspector) -> int:
    return int(inspector.scalar(API_BACKENDS_SQL, (API_APPLICATION_NAME, app_role_name())))


WORKER_APPLICATION_NAMES = ("revenueos-relay", "revenueos-relay-dispatcher", "revenueos-purge")  # S02 design 10.1
WORKER_BACKENDS_SQL = (
    "SELECT coalesce(array_agg(DISTINCT application_name || ' as ' || usename), '{}') FROM pg_stat_activity "
    "WHERE application_name = ANY (%s) AND datname = current_database()"
)


def _wait_api_backends(inspector, expected: int, timeout: float = 5.0) -> int:
    deadline = time.monotonic() + timeout
    n = _api_backends(inspector)
    while n != expected and time.monotonic() < deadline:
        time.sleep(0.1)
        n = _api_backends(inspector)
    return n


@pytest.fixture
def sec08_single_api_instance(env, inspector) -> None:
    """SETUP precondition of S01-SEC-08 (reported as ERROR, never as a FAIL of the row): exactly
    one API process may use this database. Every API instance connects with
    ``application_name=revenueos-api`` (H-SEC-3), so a second instance, typically the faulty API of
    FI-001/002, is indistinguishable in ``pg_stat_activity`` and would make the one-backend check
    meaningless. Run SEC-08 (and ``make gate-a07``) WITHOUT the faulty instance.

    Self-check (SR-01): a probe app-role session named ``revenueos-api`` is opened and must raise
    the inspector's count by exactly 1, proving the count can see another role's API-named
    sessions (so a second instance WOULD be detected); the probe is closed before the row runs."""
    faulty = (os.environ.get("REVENUEOS_FAULTY_API_URL") or "").strip()
    if faulty:
        try:
            with httpx.Client(timeout=2) as c:
                c.get(f"{faulty}/health/live")
            pytest.fail(
                f"S01-SEC-08 SETUP ERROR: the faulty API instance ({faulty}) is running against the same "
                "database; SEC-08 must run without it (stop it, or unset REVENUEOS_FAULTY_API_URL and run "
                "the FI-xxx tests separately)",
                pytrace=False,
            )
        except httpx.TransportError:
            pass  # configured but not running: fine
    base = _api_backends(inspector)
    if base > 1:
        pytest.fail(
            f"S01-SEC-08 SETUP ERROR: {base} revenueos-api backends on this database BEFORE the test; with "
            "REVENUEOS_DB_POOL_SIZE=1 one API holds at most 1, so another API instance (e.g. the faulty "
            "API of FI-001/002) shares the database. Run SEC-08 with exactly one API instance.",
            pytrace=False,
        )
    probe = checked_connect(env.app_database_url, kind="app", autocommit=True, application_name=API_APPLICATION_NAME)
    try:
        seen = _wait_api_backends(inspector, base + 1)
    finally:
        probe.close()
    if seen != base + 1:
        pytest.fail(
            f"S01-SEC-08 SETUP ERROR (self-check): a probe {API_APPLICATION_NAME!r} session as "
            f"{app_role_name()!r} was not counted by the inspector ({base} -> {seen}); the single-instance "
            "guard and the one-backend assertion would be blind",
            pytrace=False,
        )
    after = _wait_api_backends(inspector, base)
    if after != base:
        pytest.fail(f"S01-SEC-08 SETUP ERROR: probe session still counted after close ({after} != {base})", pytrace=False)
    # S02: no relay, dispatcher or purge may work on this database either. Same self-check, one probe for each name.
    workers = inspector.scalar(WORKER_BACKENDS_SQL, (list(WORKER_APPLICATION_NAMES),))
    if workers:
        pytest.fail(f"S01-SEC-08 SETUP ERROR: worker backends on this database: {workers}; stop them for this row", pytrace=False)
    for name in WORKER_APPLICATION_NAMES:
        probe = checked_connect(env.app_database_url, kind="app", autocommit=True, application_name=name)
        try:
            seen_workers = inspector.scalar(WORKER_BACKENDS_SQL, (list(WORKER_APPLICATION_NAMES),))
        finally:
            probe.close()
        if f"{name} as {app_role_name()}" not in seen_workers:
            pytest.fail(f"S01-SEC-08 SETUP ERROR (self-check): a {name!r} session was not counted ({seen_workers})", pytrace=False)


@sec(8)
@pytest.mark.needs_impl
def test_pool_interleaving_e2e(env, inspector, tenant_tables, tenants, sec08_single_api_instance) -> None:
    """S01-SEC-08 (SEC-022b, A-07, A-01): over HTTP with a DB pool of ONE connection,
    interleaved tenants never see each other's data. Needs the S01 API started by
    REVENUEOS_API_RUN_CMD with REVENUEOS_DB_POOL_SIZE=1 (H-SEC-5) and H-SEC-3, and NO other API
    instance (in particular not the faulty API) on the same database: see the setup fixture."""
    import json

    from revenueos_testlib import Api, valid_goal_body

    from ._assertions import ERR, NOLEAK, SAME_BODY
    from ._rows import new_marker

    if os.environ.get("REVENUEOS_DB_POOL_SIZE") != "1":
        pytest.fail("S01-SEC-08 precondition: the API must run with REVENUEOS_DB_POOL_SIZE=1 (export it for the harness)")
    pa, pb = Api(env.api_url, env.token_a), Api(env.api_url, env.token_b)

    def key() -> str:
        return "sec-" + uuid.uuid4().hex + "abcd"

    def g0(marker: str) -> dict:
        return valid_goal_body(marker)

    def g1(body: dict) -> dict:
        b = json.loads(json.dumps(body))
        b["success"]["qualified_accounts"] = 31
        return b

    def post(api: Api, body: dict, k: str):
        r = api.post_goal(body, k)
        assert r.status_code == 202, f"POST -> {r.status_code}: {r.text[:300]}"
        return str(r.json()["goal_id"])

    markers: dict[str, uuid.UUID] = {}
    seen_backends: list[int] = []
    for _ in range(20):
        ma, mb = new_marker(), new_marker()
        ka, kb = key(), key()
        body_a = g0(ma)
        g_a = post(pa, body_a, ka)
        markers[ma] = tenants.a
        r = pb.get_goal(g_a)
        ERR(r, 404, "not_found")
        NOLEAK(r, secrets=(env.token_b,))
        SAME_BODY(r, pb.get_goal(str(uuid.uuid4())))
        g_b = post(pb, g0(mb), kb)
        markers[mb] = tenants.b
        r = pa.get_goal(g_b)
        ERR(r, 404, "not_found")
        SAME_BODY(r, pa.get_goal(str(uuid.uuid4())))
        r = pa.post_goal(g1(body_a), ka)
        ERR(r, 409, "idempotency_key_conflict")
        assert pb.get_goal(g_b).status_code == 200
        r = pb.get_goal(g_a)
        ERR(r, 404, "not_found")
        assert pa.get_goal(g_a).status_code == 200
        assert inspector.scalar("SELECT tenant_id FROM goals WHERE id = %s", (uuid.UUID(g_a),)) == tenants.a
        assert inspector.scalar("SELECT tenant_id FROM goals WHERE id = %s", (uuid.UUID(g_b),)) == tenants.b
        seen_backends.append(_api_backends(inspector))

    # The setup fixture excluded a second API instance, so more than one concurrent backend here
    # means the API itself holds more than one connection (pool size not honoured).
    assert max(seen_backends) >= 1, (
        f"the API's own backend ({API_APPLICATION_NAME!r} as {app_role_name()!r}) was never observed in "
        f"pg_stat_activity (H-SEC-3 not met, or the count is blind): {seen_backends}"
    )
    assert max(seen_backends) == 1, (
        f"expected exactly 1 concurrent API backend (pool size 1, H-SEC-3); observed per iteration {seen_backends}"
    )
    for t in tenant_tables:
        if t.key != "tenant_id":
            continue
        for marker, owner in markers.items():
            other = tenants.b if owner == tenants.a else tenants.a
            q = sql.SQL("SELECT count(*) FROM {t} r WHERE r.tenant_id = %s AND row_to_json(r)::text LIKE %s").format(
                t=_ident(t.name)
            )
            assert inspector.scalar(q, (other, f"%{marker}%")) == 0, f"{t.name}: marker of one tenant under the other"
