"""S01-SEC-14, S01-SEC-15 (D-06; Q-61 (ADR-Q2)): the read-only inspector role.

Layer: integration. Connections are the inspector's only (``REVENUEOS_INSPECTOR_DATABASE_URL``,
identity-checked by ``checked_connect``); the superuser and the owner role are never used. Every
write attempt runs in its own transaction and is rolled back; NOWRITE is checked afterwards.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from revenueos_testlib import INSPECTOR_DSN_ENV, Db, checked_connect

from ._rows import build_row
from ._db import insert_sql

pytestmark = [pytest.mark.security, pytest.mark.needs_db, pytest.mark.requires_env(INSPECTOR_DSN_ENV)]

INSPECTOR_ROLE = "revenueos_qa_inspector"
SQLSTATE_READ_ONLY = "25006"
SQLSTATE_INSUFFICIENT_PRIVILEGE = "42501"


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _dsn_for_db(dsn: str, dbname: str) -> str:
    u = urlsplit(dsn)
    return urlunsplit((u.scheme, u.netloc, f"/{dbname}", u.query, u.fragment))


@sec(14)
def test_attributes_and_scope(inspector: Db) -> None:
    """S01-SEC-14: rolsuper=f, rolbypassrls=t, rolcreaterole=f, rolcreatedb=f, rolreplication=f; member
    of no role; owns nothing in the test DB or the cluster; default_transaction_read_only on. A
    connection to ``revenueos`` or ``postgres`` with the same credentials fails (42501)."""
    row = inspector.query(
        "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication, rolcanlogin, oid "
        "FROM pg_roles WHERE rolname = current_user"
    )
    assert inspector.scalar("SELECT current_user") == INSPECTOR_ROLE
    sup, bypass, createrole, createdb, repl, login, oid = row[0]
    assert (sup, bypass, createrole, createdb, repl, login) == (False, True, False, False, False, True), row
    assert inspector.scalar("SELECT count(*) FROM pg_auth_members WHERE member = %s", (oid,)) == 0, "inspector is a member of a role"
    owned = {
        "pg_class": "SELECT count(*) FROM pg_class WHERE relowner = %s",
        "pg_namespace": "SELECT count(*) FROM pg_namespace WHERE nspowner = %s",
        "pg_proc": "SELECT count(*) FROM pg_proc WHERE proowner = %s",
        "pg_type": "SELECT count(*) FROM pg_type WHERE typowner = %s",
        "pg_database": "SELECT count(*) FROM pg_database WHERE datdba = %s",
    }
    got = {k: inspector.scalar(q, (oid,)) for k, q in owned.items()}
    assert all(v == 0 for v in got.values()), got
    assert inspector.scalar("SHOW default_transaction_read_only") == "on"
    dsn = os.environ[INSPECTOR_DSN_ENV]
    for other in ((os.environ.get("REVENUEOS_DB") or "revenueos").strip(), "postgres"):
        with pytest.raises(psycopg.OperationalError) as exc:
            conn = checked_connect(_dsn_for_db(dsn, other), kind="inspector", connect_timeout=5)
            conn.close()  # only reached if the connection unexpectedly succeeded
        assert "permission denied" in str(exc.value).lower() or "42501" in str(exc.value), (
            f"connection to {other!r} failed for another reason: {str(exc.value)[:200]}"
        )


def _attempt(dsn: str, statements: list[tuple[str, tuple | dict]]) -> str | None:
    """Run the statements in ONE transaction, always rolled back. Returns the SQLSTATE of the first
    failure, or None if every statement succeeded."""
    conn = checked_connect(dsn, kind="inspector")
    try:
        for q, params in statements:
            try:
                conn.execute(q, params)
            except psycopg.Error as exc:
                return exc.sqlstate
        return None
    finally:
        conn.rollback()
        conn.close()


@sec(15)
def test_cannot_write(inspector: Db) -> None:
    """S01-SEC-15 (D-06): (a) factory INSERT -> 25006 or 42501; (b) BEGIN READ WRITE + INSERT, (c)
    read-only switched off + UPDATE, (d) DELETE, (e) TRUNCATE, (f) CREATE TABLE -> 42501; (g)
    has_table_privilege INSERT/UPDATE/DELETE/TRUNCATE false on every public table. NOWRITE."""
    dsn = os.environ[INSPECTOR_DSN_ENV]
    before = inspector.table_counts()
    tenant = inspector.scalar("SELECT id FROM tenants ORDER BY id LIMIT 1")
    assert tenant is not None, "no seeded tenant"
    q, params = insert_sql("goals", build_row("goals", tenant))
    a = _attempt(dsn, [(q, params)])
    assert a in (SQLSTATE_READ_ONLY, SQLSTATE_INSUFFICIENT_PRIVILEGE), f"(a) {a}"
    rw = [("SET TRANSACTION READ WRITE", ())]
    off = [("SET default_transaction_read_only = off", ()), ("SET TRANSACTION READ WRITE", ())]
    cases = {
        "b": rw + [(q, params)],
        "c": off + [("UPDATE goals SET id = id", ())],
        "d": off + [("DELETE FROM goals", ())],
        "e": off + [("TRUNCATE goals", ())],
        "f": off + [("CREATE TABLE qa_inspector_probe (x int)", ())],
    }
    for label, stmts in cases.items():
        assert _attempt(dsn, stmts) == SQLSTATE_INSUFFICIENT_PRIVILEGE, label
    tables = [r[0] for r in inspector.query(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
    )]
    assert tables, "no public tables"
    granted = [
        (t, p)
        for t in tables
        for p in ("INSERT", "UPDATE", "DELETE", "TRUNCATE")
        if inspector.scalar("SELECT has_table_privilege(current_user, %s, %s)", (f"public.{t}", p))
    ]
    assert not granted, f"(g) inspector holds write privileges: {granted}"
    assert inspector.table_counts() == before, "NOWRITE"
    assert inspector.scalar("SELECT to_regclass('public.qa_inspector_probe')") is None
