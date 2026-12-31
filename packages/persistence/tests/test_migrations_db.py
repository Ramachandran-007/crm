"""Migration mechanics against the compose PostgreSQL (database ``revenueos_test``).

Covers: blank -> upgrade -> downgrade -> upgrade through the real migration command,
the catalog shape (RLS enabled + forced, USING and WITH CHECK on every table that has a
tenant_id column, discovered from the catalog), privileges, outbox columns, the role
guards, and the migration command's refusals. Not a substitute for S01-SEC-xx (QA, D-07).
"""

from __future__ import annotations

import re

import psycopg
import pytest
from conftest import INSERT_GOAL, goal_row, run_migrate, seed_tenant
from revenueos_contracts.columns import AUDIT_LOG_COLUMNS, CONSUMER_INBOX_COLUMNS, DOMAIN_EVENTS_COLUMNS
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
from revenueos_persistence.role_catalog import ROLE_BOUND_POLICIES, catalog_differences

S01_TENANT_TABLES = {"tenants", "goals", "goal_requests", "outbox_events"}
TENANT_TABLES = S01_TENANT_TABLES | {"domain_events", "consumer_inbox", "audit_log", "goal_operations"}
S04_TENANT_TABLES = {"agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions", "spend_days"}
TENANT_TABLES |= S04_TENANT_TABLES
NO_TENANT = {"alembic_version", "spend_months"}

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
    assert _public_tables(owner_engine) == TENANT_TABLES | NO_TENANT
    cur = run_migrate("current", dsn=owner_dsn)
    assert cur.returncode == 0, cur.stderr
    assert "0005 (head)" in cur.stdout

    down = run_migrate("downgrade", "base", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
    assert _public_tables(owner_engine) == {"alembic_version"}  # tables, policies, indexes gone
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM alembic_version")).scalar() == 0

    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr
    assert _public_tables(owner_engine) == TENANT_TABLES | NO_TENANT
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0005"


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
    # consumer_inbox: one row per tenant, consumer name and event. goal_operations: one row per tenant,
    # goal and operation key. The tables of S04: one row per run, plan or decision of a goal, and per day of a tenant.
    # Every other key is one uuid.
    inbox = [("consumer_inbox", "text"), ("consumer_inbox", "uuid"), ("consumer_inbox", "uuid")]
    operations = [("goal_operations", "text"), ("goal_operations", "uuid"), ("goal_operations", "uuid")]
    run_key = ["uuid", "uuid", "text", "integer"]
    s04 = {t: run_key for t in ("agent_runs", "model_calls", "usage_settlements", "tool_calls")}
    s04 |= {"policy_decisions": [*run_key, "text"], "goal_plans": ["uuid", "uuid", "integer"]}
    s04 |= {"spend_days": ["uuid", "timestamp with time zone"]}
    assert set(s04) == S04_TENANT_TABLES
    others = [(t, "uuid") for t in TENANT_TABLES - {"consumer_inbox", "goal_operations"} - S04_TENANT_TABLES]
    assert sorted(pk_types) == sorted(others + inbox + operations + [(t, k) for t, kinds in s04.items() for k in kinds])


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
        role_bound = {p.name for p in ROLE_BOUND_POLICIES if p.table == name}
        assert {p["policyname"] for p in t.policies} == role_bound | {f"{name}_tenant_isolation"}, name
        assert len(t.policies) == 1 + len(role_bound), name
        (p,) = [p for p in t.policies if p["policyname"] not in role_bound]
        assert p["cmd"] == "ALL" and p["permissive"] == "PERMISSIVE"
        assert p["roles"] == ["public"]
        key = "id" if name == "tenants" else "tenant_id"
        assert p["qual"] == expected_policy_expr(key)
        assert p["with_check"] == expected_policy_expr(key)
        assert "NULLIF(current_setting('app.tenant_id'::text, true), ''::text)" in p["qual"]


def _columns(engine: Engine, table: str) -> set[str]:
    with engine.connect() as c:
        return set(
            c.execute(
                text(
                    "SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(:t) "
                    "AND attnum > 0 AND NOT attisdropped"
                ),
                {"t": table},
            ).scalars()
        )


def test_outbox_columns_equal_contract(owner_engine: Engine) -> None:
    assert _columns(owner_engine, "outbox_events") == set(OUTBOX_COLUMNS)


def test_s02_table_columns_equal_contract(owner_engine: Engine) -> None:
    assert _columns(owner_engine, "domain_events") == set(DOMAIN_EVENTS_COLUMNS)
    assert _columns(owner_engine, "consumer_inbox") == set(CONSUMER_INBOX_COLUMNS)
    assert _columns(owner_engine, "audit_log") == set(AUDIT_LOG_COLUMNS)


def test_goal_status_check_matches_contract(owner_engine: Engine) -> None:
    from revenueos_contracts.lifecycle import GoalStatus

    with owner_engine.connect() as c:
        defs = c.execute(
            text("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                 "WHERE conrelid = 'goals'::regclass AND contype = 'c'")
        ).all()
    # 0003 adds interrupted-status rules that also list statuses; the value set has one CHECK.
    others = {"goals_interrupted_status_values", "goals_interrupted_status_presence", "goals_interrupted_status_origin"}
    ((name, status_def),) = [(n, d) for n, d in defs if "status = ANY" in d and n not in others]
    assert name == "goals_status_check"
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


def _rls_and_grants(engine: Engine, tables: dict[str, set[str]]) -> tuple[list[str], dict[str, set[str]], list[tuple[str, str]]]:
    with engine.connect() as c:
        problems = rls_catalog_problems(c)
        privs = {
            t: {p for p in PRIVS if c.execute(text("SELECT has_table_privilege('revenueos_app', :t, :p)"),
                                                  {"t": t, "p": p}).scalar()}
            for t in tables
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
    at_head = _rls_and_grants(owner_engine, EXPECTED_APP_PRIVS)
    assert at_head[0] == [] and at_head[1] == EXPECTED_APP_PRIVS
    assert _status_values(owner_engine) == contract

    # head -> 0002: the S01 schema with the S01 grants, exactly.
    down = run_migrate("downgrade", "0002_paused_budget", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
    at_0002 = _rls_and_grants(owner_engine, S01_APP_PRIVS)
    assert at_0002[0] == [] and at_0002[1] == S01_APP_PRIVS
    assert _public_tables(owner_engine) == S01_TENANT_TABLES | {"alembic_version"}
    assert _status_values(owner_engine) == contract

    down = run_migrate("downgrade", "0001_a07", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
    assert _status_values(owner_engine) == contract - {"paused_budget"}
    assert _rls_and_grants(owner_engine, S01_APP_PRIVS) == at_0002

    up = run_migrate("upgrade", "0002_paused_budget", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr
    assert _status_values(owner_engine) == contract
    assert _rls_and_grants(owner_engine, S01_APP_PRIVS) == at_0002

    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr
    assert _status_values(owner_engine) == contract
    assert _rls_and_grants(owner_engine, EXPECTED_APP_PRIVS) == at_head
    with owner_engine.connect() as c:
        assert catalog_differences(c, purge_granted=False) == []


def test_0002_paused_budget_accepted_and_downgrade_refused_while_used(
    owner_dsn: str, owner_engine: Engine
) -> None:
    """A paused_budget goal can be stored at 0002; downgrading under it fails closed (no change).
    At 0002 on purpose: 0003 also wants an interrupted status, and has its own guard."""
    down = run_migrate("downgrade", "0002_paused_budget", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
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
    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr


def test_composite_tenant_foreign_key(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        fk = c.execute(
            text("SELECT pg_get_constraintdef(oid), condeferrable, condeferred FROM pg_constraint "
                 "WHERE conname = 'goal_requests_goal_same_tenant_fk'")
        ).one()
    assert fk[0].startswith("FOREIGN KEY (tenant_id, goal_id) REFERENCES goals(tenant_id, id)")
    assert fk[1] is True and fk[2] is True


VALUES_, PRESENCE, ORIGIN, ENTERED = (
    "goals_interrupted_status_values",
    "goals_interrupted_status_presence",
    "goals_interrupted_status_origin",
    "goals_status_entered_known",
)


@pytest.mark.parametrize(
    ("status", "interrupted", "entered", "constraint"),
    [
        ("paused", None, "now()", PRESENCE),
        ("paused_budget", None, "now()", PRESENCE),
        ("blocked", None, "now()", PRESENCE),
        ("paused", "paused", "now()", VALUES_),
        ("paused", "cancelled", "now()", VALUES_),
        ("paused", "failed", "now()", VALUES_),
        ("paused", "Planning", "now()", VALUES_),
        ("paused_budget", "cancelled", "now()", ORIGIN),
        ("paused_budget", "accepted", "now()", ORIGIN),
        ("blocked", "blocked", "now()", ORIGIN),
        ("planning", "running", "now()", PRESENCE),
        ("paused", "planning", "NULL", ENTERED),
        ("paused_budget", "running", "NULL", ENTERED),
    ],
)
def test_corrupt_goal_row_is_refused(
    owner_engine: Engine, app_engine: Engine, status: str, interrupted: str | None, entered: str, constraint: str
) -> None:
    """NEG-19, NEG-22 (S02_SECURITY_REVIEW 13.3): the app role cannot store a goal whose interrupted
    status is missing or invalid, or whose status has no start time, by INSERT or by UPDATE."""
    tid = seed_tenant(owner_engine)
    good, bad = goal_row(tid), goal_row(tid)
    with tenant_transaction(app_engine, tid) as conn:
        conn.execute(INSERT_GOAL, good)
    changed = f"status = :s, interrupted_status = :i, status_entered_at = {entered}"
    insert = str(INSERT_GOAL).replace("policy_version)", "policy_version, status, interrupted_status, status_entered_at)", 1)
    insert = insert.rstrip().removesuffix(")") + f", :s, :i, {entered})"
    values = {"s": status, "i": interrupted}
    for sql, row in ((f"UPDATE goals SET {changed} WHERE id = :id", good), (insert, bad)):
        with pytest.raises(IntegrityError) as ei, tenant_transaction(app_engine, tid) as conn:
            conn.execute(text(sql), row | values)
        assert isinstance(ei.value.orig, psycopg.errors.CheckViolation)  # 23514
        assert ei.value.orig.diag.constraint_name == constraint
    with tenant_transaction(app_engine, tid) as conn:  # control: valid rows by the same statements
        for sql, row in ((f"UPDATE goals SET {changed} WHERE id = :id".replace(entered, "now()"), good),
                         (insert.replace(entered, "now()"), bad)):  # fmt: skip
            conn.execute(text(sql), row | {"s": "paused_budget", "i": "running"})
        assert conn.execute(text("SELECT id, status FROM goals ORDER BY id")).all() == sorted(
            [(good["id"], "paused_budget"), (bad["id"], "paused_budget")]
        )
    with tenant_transaction(owner_engine, tid) as conn:  # a moved goal would stop a later downgrade
        conn.execute(text("DELETE FROM goals"))


PRIVS = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
S01_APP_PRIVS = {
    "tenants": {"SELECT"},
    "goals": {"SELECT", "INSERT"},
    "goal_requests": {"SELECT", "INSERT"},
    "outbox_events": {"SELECT", "INSERT"},
    "alembic_version": {"SELECT"},
}
# Table-wide rights at head. has_table_privilege does not see column grants (INSERT on the outbox
# envelope, UPDATE on five goals columns), so catalog_differences compares the full set as well.
EXPECTED_APP_PRIVS = S01_APP_PRIVS | {
    "outbox_events": {"SELECT"},
    "domain_events": {"SELECT", "INSERT"},
    "consumer_inbox": {"SELECT", "INSERT"},
    "audit_log": {"INSERT"},
    "goal_operations": {"SELECT", "INSERT"},
    # INSERT and UPDATE only on some columns
    "agent_runs": {"SELECT"},
    "model_calls": {"SELECT"},
    "usage_settlements": {"SELECT"},
    "goal_plans": {"SELECT"},
    "tool_calls": {"SELECT"},
    "policy_decisions": {"SELECT"},
    "spend_days": {"SELECT"},
    "spend_months": {"SELECT"},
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
        for role in ("revenueos_app", "revenueos_relay", "revenueos_purge", "revenueos_monitor", "revenueos_agent"):
            may_create = text("SELECT has_schema_privilege(:r, 'public', 'CREATE')")
            assert c.execute(may_create, {"r": role}).scalar() is False, role
        # Every table and column grant of all five roles, every policy, the receipt constraints and
        # the role attributes. Step B needs an operator and is undone by each downgrade: not here.
        assert catalog_differences(c, purge_granted=False) == []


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


PINNED = {
    "REVENUEOS_APP_DB_ROLE": "revenueos_app",
    "REVENUEOS_RELAY_DB_ROLE": "revenueos_relay",
    "REVENUEOS_PURGE_DB_ROLE": "revenueos_purge",
    "REVENUEOS_MONITOR_DB_ROLE": "revenueos_monitor",
    "REVENUEOS_AGENT_DB_ROLE": "revenueos_agent",
}


@pytest.mark.parametrize("var", PINNED)
@pytest.mark.parametrize(
    "value",
    ["revenueos_app", "revenueos_relay", "revenueos_purge", "revenueos_monitor", "revenueos_agent", "revenueos_owner",
     "revenueos_app2", "Revenueos_app", "no_such_role_x", "x; drop table goals"],
)  # fmt: skip
def test_migrate_refuses_another_role_name_before_connecting(var: str, value: str) -> None:
    """SR-100: no setting can send a role's rights to another role, whether that role exists or not."""
    # Port 1 on loopback: the pinned name gets as far as the connection, any other name does not.
    dsn = "postgresql://revenueos_owner:example-not-a-password@127.0.0.1:1/revenueos_test"
    r = run_migrate("upgrade", "head", dsn=dsn, extra_env={var: value})
    assert r.returncode != 0
    refused = r.returncode == 2 and f"{var.lower()}_differs_from_pinned_name" in r.stderr
    assert refused is (value != PINNED[var]), r.stderr[-300:]
    assert "example-not-a-password" not in r.stderr + r.stdout


@pytest.mark.parametrize("var", PINNED)
def test_refused_role_name_changes_nothing(owner_dsn: str, owner_engine: Engine, var: str) -> None:
    before = _snapshot(owner_engine)
    r = run_migrate("downgrade", "base", dsn=owner_dsn, extra_env={var: "revenueos_other"})
    assert r.returncode == 2
    assert r.stderr.startswith("migrate_refused:db_role")
    assert _snapshot(owner_engine) == before


def test_migrate_accepts_the_pinned_role_names(owner_dsn: str, owner_engine: Engine) -> None:
    before = _snapshot(owner_engine)
    r = run_migrate("upgrade", "head", dsn=owner_dsn, extra_env=PINNED)
    assert r.returncode == 0, r.stderr
    assert _snapshot(owner_engine) == before


@pytest.mark.parametrize("env", [None, "production", "pilot", "staging", "prod"])
def test_downgrade_refused_outside_local_test(owner_dsn: str, owner_engine: Engine, env: str | None) -> None:
    before = _snapshot(owner_engine)
    extra = {"REVENUEOS_ENV": env} if env is not None else {"REVENUEOS_ENV": ""}
    r = run_migrate("downgrade", "base", dsn=owner_dsn, extra_env=extra)
    assert r.returncode == 2
    assert r.stderr.startswith("migrate_refused:profile")
    assert _snapshot(owner_engine) == before
