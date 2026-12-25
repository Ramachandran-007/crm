"""Migration mechanics against the compose PostgreSQL (database ``revenueos_test``).

Covers: blank -> upgrade -> downgrade -> upgrade through the real migration command,
the catalog shape (RLS enabled + forced, USING and WITH CHECK on every table that has a
tenant_id column, discovered from the catalog), privileges, outbox columns, the role
guards, and the migration command's refusals. Not a substitute for S01-SEC-xx (QA, D-07).
"""

from __future__ import annotations

import re

import pytest
from conftest import INSERT_GOAL, goal_row, run_migrate, seed_tenant
from revenueos_contracts.events import OUTBOX_COLUMNS
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from revenueos_persistence import (
    UnsafeDatabaseRoleError,
    assert_db_role_safe,
    rls_catalog_problems,
    tenant_transaction,
)
from revenueos_persistence.catalog import expected_policy_expr, rls_catalog_snapshot

TENANT_TABLES = {"tenants", "goals", "goal_requests", "outbox_events"}

pytestmark = pytest.mark.usefixtures("migrated")


def _public_tables(engine: Engine) -> set[str]:
    with engine.connect() as c:
        return set(
            c.execute(
                text(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind IN ('r','p','v','m','S','f')"
                )
            ).scalars()
        )


def _tables_with_tenant_id(engine: Engine) -> set[str]:
    with engine.connect() as c:
        return set(
            c.execute(
                text(
                    "SELECT c.relname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind IN ('r','p') "
                    "AND a.attname = 'tenant_id' AND NOT a.attisdropped"
                )
            ).scalars()
        )


def test_upgrade_downgrade_upgrade_cycle(owner_dsn: str, owner_engine: Engine) -> None:
    # Start: migrated by the session fixture from blank.
    assert _public_tables(owner_engine) == TENANT_TABLES | {"alembic_version"}
    cur = run_migrate("current", dsn=owner_dsn)
    assert cur.returncode == 0, cur.stderr
    assert "0002_paused_budget (head)" in cur.stdout

    down = run_migrate("downgrade", "base", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
    assert _public_tables(owner_engine) == {"alembic_version"}  # tables, policies, indexes gone
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM alembic_version")).scalar() == 0

    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr
    assert _public_tables(owner_engine) == TENANT_TABLES | {"alembic_version"}
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_paused_budget"


def test_no_sequences_and_uuid_primary_keys(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        seqs = c.execute(
            text("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                 "WHERE n.nspname='public' AND c.relkind='S'")
        ).scalar()
        assert seqs == 0
        pk_types = c.execute(
            text(
                """
                SELECT c.relname, format_type(a.atttypid, a.atttypmod)
                  FROM pg_index i JOIN pg_class c ON c.oid = i.indrelid
                  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY (i.indkey)
                 WHERE i.indisprimary AND c.relname = ANY (:t)
                """
            ),
            {"t": sorted(TENANT_TABLES)},
        ).all()
    assert sorted(pk_types) == sorted((t, "uuid") for t in TENANT_TABLES)


def test_rls_catalog_is_compliant(owner_engine: Engine) -> None:
    """Catalog-driven: every table with a tenant_id column (plus tenants) is checked."""
    with_tenant_id = _tables_with_tenant_id(owner_engine)
    assert with_tenant_id == TENANT_TABLES - {"tenants"}
    with owner_engine.connect() as c:
        snap = rls_catalog_snapshot(c)
        problems = rls_catalog_problems(c)
    assert problems == []
    for name in with_tenant_id | {"tenants"}:
        t = snap[name]
        assert t.rls_enabled and t.rls_forced, name
        assert t.owner == "revenueos_owner", name
        assert len(t.policies) == 1, name
        (p,) = t.policies
        assert p["cmd"] == "ALL" and p["permissive"] == "PERMISSIVE"
        assert p["roles"] == ["public"]
        key = "id" if name == "tenants" else "tenant_id"
        assert p["qual"] == expected_policy_expr(key)
        assert p["with_check"] == expected_policy_expr(key)
        assert "NULLIF(current_setting('app.tenant_id'::text, true), ''::text)" in p["qual"]


def test_outbox_columns_equal_contract(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        cols = set(
            c.execute(
                text(
                    "SELECT attname FROM pg_attribute WHERE attrelid = 'outbox_events'::regclass "
                    "AND attnum > 0 AND NOT attisdropped"
                )
            ).scalars()
        )
    assert cols == set(OUTBOX_COLUMNS)


def test_goal_status_check_matches_contract(owner_engine: Engine) -> None:
    from revenueos_contracts.lifecycle import GoalStatus

    with owner_engine.connect() as c:
        defs = c.execute(
            text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                 "WHERE conrelid = 'goals'::regclass AND contype = 'c'")
        ).scalars().all()
    (status_def,) = [d for d in defs if "status = ANY" in d]
    for s in GoalStatus:
        assert f"'{s.value}'::text" in status_def
    assert status_def.count("::text") == len(GoalStatus) == 10  # no extra values; paused_budget included
    assert "'paused_budget'::text" in status_def


def _status_values(engine: Engine) -> set[str]:
    with engine.connect() as c:
        d = c.execute(
            text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                 "WHERE conrelid = 'goals'::regclass AND conname = 'goals_status_check'")
        ).scalar_one()
    return set(re.findall(r"'([a-z_]+)'::text", d))


def _rls_and_grants(engine: Engine) -> tuple[list[str], dict[str, set[str]], list[tuple[str, str]]]:
    with engine.connect() as c:
        problems = rls_catalog_problems(c)
        privs = {
            t: {p for p in PRIVS if c.execute(text("SELECT has_table_privilege('revenueos_app', :t, :p)"),
                                                  {"t": t, "p": p}).scalar()}
            for t in EXPECTED_APP_PRIVS
        }
        owners = sorted(
            (str(r[0]), str(r[1])) for r in c.execute(
                text("SELECT c.relname, pg_get_userbyid(c.relowner) FROM pg_class c "
                     "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r'")
            )
        )
    return problems, privs, owners


def test_0002_is_reversible_and_keeps_rls_and_grants(owner_dsn: str, owner_engine: Engine) -> None:
    """0002 adds paused_budget; downgrade to 0001 restores 9 values; RLS, owners, grants unchanged."""
    from revenueos_contracts.lifecycle import GoalStatus

    contract = {s.value for s in GoalStatus}
    at_head = _rls_and_grants(owner_engine)
    assert at_head[0] == [] and at_head[1] == EXPECTED_APP_PRIVS
    assert _status_values(owner_engine) == contract

    down = run_migrate("downgrade", "0001_a07", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
    assert _status_values(owner_engine) == contract - {"paused_budget"}
    assert _rls_and_grants(owner_engine) == at_head

    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr
    assert _status_values(owner_engine) == contract
    assert _rls_and_grants(owner_engine) == at_head


def test_0002_paused_budget_accepted_and_downgrade_refused_while_used(
    owner_dsn: str, owner_engine: Engine
) -> None:
    """A paused_budget goal can be stored at head; downgrading under it fails closed (no change)."""
    tid = seed_tenant(owner_engine)
    row = goal_row(tid)
    with tenant_transaction(owner_engine, tid) as conn:
        conn.execute(INSERT_GOAL, row)
        conn.execute(text("UPDATE goals SET status = 'paused_budget' WHERE id = :id"), {"id": row["id"]})
    with tenant_transaction(owner_engine, tid) as conn, pytest.raises(IntegrityError) as ei:
        conn.execute(text("UPDATE goals SET status = 'paused_budgetx' WHERE id = :id"), {"id": row["id"]})
    assert "goals_status_check" in str(ei.value)

    down = run_migrate("downgrade", "0001_a07", dsn=owner_dsn)
    assert down.returncode != 0
    assert "goals_status_check" in down.stderr
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_paused_budget"
    assert "paused_budget" in _status_values(owner_engine)

    with tenant_transaction(owner_engine, tid) as conn:
        conn.execute(text("UPDATE goals SET status = 'accepted' WHERE id = :id"), {"id": row["id"]})


def test_composite_tenant_foreign_key(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        fk = c.execute(
            text("SELECT pg_get_constraintdef(oid), condeferrable, condeferred FROM pg_constraint "
                 "WHERE conname = 'goal_requests_goal_same_tenant_fk'")
        ).one()
    assert fk[0].startswith("FOREIGN KEY (tenant_id, goal_id) REFERENCES goals(tenant_id, id)")
    assert fk[1] is True and fk[2] is True


PRIVS = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
EXPECTED_APP_PRIVS = {
    "tenants": {"SELECT"},
    "goals": {"SELECT", "INSERT"},
    "goal_requests": {"SELECT", "INSERT"},
    "outbox_events": {"SELECT", "INSERT"},
    "alembic_version": {"SELECT"},
}


def test_app_role_privileges_are_narrow(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        for table, expected in EXPECTED_APP_PRIVS.items():
            got = {
                p
                for p in PRIVS
                if c.execute(text("SELECT has_table_privilege('revenueos_app', :t, :p)"), {"t": table, "p": p}).scalar()
            }
            assert got == expected, table
        assert c.execute(text("SELECT has_schema_privilege('revenueos_app', 'public', 'CREATE')")).scalar() is False


def test_assert_db_role_safe_accepts_app(app_engine: Engine) -> None:
    with app_engine.connect() as c:
        facts = assert_db_role_safe(c, migration_role="revenueos_owner")
    assert facts["rolname"] == "revenueos_app"
    assert facts["rolsuper"] is False and facts["rolbypassrls"] is False
    assert facts["member_of"] == [] and facts["owned_tenant_tables"] == []


def test_assert_db_role_safe_rejects_owner(owner_engine: Engine) -> None:
    """APP URL resolving to the migration role is refused (§8.2), catalog ownership too."""
    with owner_engine.connect() as c, pytest.raises(UnsafeDatabaseRoleError) as ei:
        assert_db_role_safe(c, migration_role="revenueos_owner")
    assert ei.value.check == "db_role"
    assert "is_migration_role" in ei.value.problems
    assert "owns_tenant_table" in ei.value.problems
    assert "owns_relations" in ei.value.problems
    assert "owns_schemas" in ei.value.problems
    assert "owns_databases" in ei.value.problems


def test_assert_db_role_safe_rejects_app_named_as_migration_role(app_engine: Engine) -> None:
    """Name check alone: if the APP URL's role IS the configured migration role, refuse."""
    with app_engine.connect() as c, pytest.raises(UnsafeDatabaseRoleError) as ei:
        assert_db_role_safe(c, migration_role="revenueos_app")
    assert ei.value.problems == ["is_migration_role"]


def test_assert_db_role_safe_requires_migration_role(app_engine: Engine) -> None:
    with app_engine.connect() as c:
        with pytest.raises(TypeError):
            assert_db_role_safe(c)  # type: ignore[call-arg]
        with pytest.raises(UnsafeDatabaseRoleError) as ei:
            assert_db_role_safe(c, migration_role="")
    assert ei.value.problems == ["migration_role_invalid"]


# ---- migration command refusals -------------------------------------------------------


def _snapshot(engine: Engine) -> tuple[set[str], str | None]:
    with engine.connect() as c:
        ver = c.execute(text("SELECT max(version_num) FROM alembic_version")).scalar()
    return _public_tables(engine), ver


def test_migrate_refuses_without_dsn(owner_engine: Engine) -> None:
    before = _snapshot(owner_engine)
    r = run_migrate("upgrade", "head", dsn=None)
    assert r.returncode == 2
    assert r.stderr.startswith("migrate_refused:dsn_missing")
    assert _snapshot(owner_engine) == before


@pytest.mark.parametrize("user", ["revenueos_local_superuser", "postgres"])
def test_migrate_refuses_superuser_dsn_before_connecting(user: str) -> None:
    # Port 1 on loopback: if a connection were attempted it would fail differently.
    r = run_migrate("upgrade", "head", dsn=f"postgresql://{user}:example-not-a-password@127.0.0.1:1/revenueos_test")
    assert r.returncode == 2
    assert r.stderr.startswith("migrate_refused:dsn_user")
    assert "example-not-a-password" not in r.stderr + r.stdout


def test_migrate_refuses_as_runtime_role(app_dsn: str, owner_engine: Engine) -> None:
    before = _snapshot(owner_engine)
    r = run_migrate("downgrade", "base", dsn=app_dsn)
    assert r.returncode == 2
    assert r.stderr.startswith("migrate_refused:db_role")
    assert "target_is_migration_role" in r.stderr
    assert _snapshot(owner_engine) == before


def test_migrate_refuses_bad_app_role_identifier(owner_dsn: str, owner_engine: Engine) -> None:
    before = _snapshot(owner_engine)
    r = run_migrate("upgrade", "head", dsn=owner_dsn, extra_env={"REVENUEOS_APP_DB_ROLE": "x; drop table goals"})
    assert r.returncode != 0
    assert _snapshot(owner_engine) == before


def test_migrate_refuses_missing_app_role(owner_dsn: str, owner_engine: Engine) -> None:
    before = _snapshot(owner_engine)
    r = run_migrate("downgrade", "base", dsn=owner_dsn, extra_env={"REVENUEOS_APP_DB_ROLE": "no_such_role_x"})
    assert r.returncode == 2
    assert "target_role_missing" in r.stderr
    assert _snapshot(owner_engine) == before


@pytest.mark.parametrize("env", [None, "production", "pilot", "staging", "prod"])
def test_downgrade_refused_outside_local_test(owner_dsn: str, owner_engine: Engine, env: str | None) -> None:
    before = _snapshot(owner_engine)
    extra = {"REVENUEOS_ENV": env} if env is not None else {"REVENUEOS_ENV": ""}
    r = run_migrate("downgrade", "base", dsn=owner_dsn, extra_env=extra)
    assert r.returncode == 2
    assert r.stderr.startswith("migrate_refused:profile")
    assert _snapshot(owner_engine) == before
