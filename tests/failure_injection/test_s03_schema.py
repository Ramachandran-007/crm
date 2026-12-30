"""S03-SEC-01 (mutations), S03-SEC-03 ... S03-SEC-07: migration 0004 and the monitor role, on a throwaway cluster. GATE.

From S04 on the product runs at 0005, so ``HEAD`` is that. The monitor's columns are those of S04-ratified section 2.2, and a
downgrade to 0003 goes through both migrations in one transaction. Row 07 stops at 0004: that step is what it compares.

The monitor string goes to no process that holds another string (D-53, S03-ratified section 2), so the gate's own test
process never gets it. Here it belongs to a scratch database, and only the test that uses it reads it. Set-up, mutations and
evidence are operator SQL inside the container (``tests/security/_scratch.py``).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from security._db import run
from security._rows import build_row
from security._s02 import (
    AGENT, APP, MONITOR, MONITOR_READ, PURGE, RELAY, S02_GRANTS, S02_ROLE_POLICIES, S04_TABLES, live_grants, live_policies, pinned_problems,
    rolled_back,
)
from security._s02_checks import DENIED, expect
from security._scratch import HEAD, S02, S03, TA, TB, TS, Database, scratch_cluster

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection,
    pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT"),
]
READ_ONLY = "25006"
TABLES = ("alembic_version", "audit_log", "consumer_inbox", "domain_events", "goal_operations", "goal_requests", "goals", "outbox_events",
          "tenants", *S04_TABLES)


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


@pytest.fixture(scope="module")
def scratch() -> Iterator:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def s02(scratch) -> Database:
    """Schema 0003 with rows of an active, a second active and a suspended tenant in every table. A template only."""
    db = scratch.new().make_s01()
    db.suspended_tenant()
    db.goal(TS, ledger=False)
    db.make_s02()
    for tenant in (TA, TB, TS):
        event = db.one(f"SELECT id FROM outbox_events WHERE tenant_id = '{tenant}'")
        db.insert("consumer_inbox", build_row("consumer_inbox", tenant, {"domain_events": uuid.UUID(event)}))
        db.insert("audit_log", build_row("audit_log", tenant))
    return db


@pytest.fixture(scope="module")
def head(scratch, s02) -> Database:
    """The same rows at the newest schema, with no row of S04: that would refuse the downgrade. A template only."""
    return scratch.new(s02.name).make_head()


@pytest.fixture(scope="module")
def full(scratch, head) -> Database:
    """``head`` with a row of each tenant in every table of S04 as well. A template only."""
    db = scratch.new(head.name)
    for tenant in (TA, TB, TS):
        db.s04_rows(tenant, uuid.UUID(db.one(f"SELECT id FROM goals WHERE tenant_id = '{tenant}'")))
    return db


# ---------------------------------------------------------------------------
# S03-SEC-01, mutations
# ---------------------------------------------------------------------------
@sec(1)
@pytest.mark.parametrize(
    ("mutation", "names"),
    [("GRANT UPDATE ON goal_operations TO revenueos_app", ("revenueos_app", "goal_operations", "UPDATE")),
     ("GRANT SELECT (original_intent) ON goals TO revenueos_monitor", ("revenueos_monitor", "goals", "original_intent")),
     ("CREATE POLICY extra ON audit_log FOR SELECT TO revenueos_monitor USING (true)", ("audit_log", "extra", "revenueos_monitor")),
     ("DROP POLICY goals_monitor_limit ON goals", ("goals_monitor_limit",)),
     ("DROP POLICY tenants_monitor_no_delete ON tenants", ("tenants_monitor_no_delete",)),
     ("ALTER POLICY consumer_inbox_monitor ON consumer_inbox TO PUBLIC", ("consumer_inbox_monitor",)),
     ("ALTER ROLE revenueos_monitor CONNECTION LIMIT 3", ("revenueos_monitor",))],
    ids=["app-updates-operations", "monitor-reads-intent", "monitor-policy-on-audit", "limit-dropped", "no-delete-dropped", "to-public",
         "connection-limit"],
)
def test_catalog_checks_name_each_change(scratch, head, mutation, names) -> None:
    """MUT of S03-SEC-01: our list and the operator's comparison both notice one change, and name it."""
    db = scratch.new(head.name)
    assert pinned_problems(db) == []
    db.sql(f"{mutation};")
    try:
        problems, operator = pinned_problems(db), db.step("monitor-after")
    finally:
        db.sql("ALTER ROLE revenueos_monitor CONNECTION LIMIT 2;")
    assert problems and all(any(n in p for p in problems) for n in names), problems
    assert operator.returncode == 1 and all(n in operator.stderr for n in names), operator.stderr[-600:]


# ---------------------------------------------------------------------------
# S03-SEC-03: end of 0004 (its start without the role is the last test of this file)
# ---------------------------------------------------------------------------
_EVENT = (
    "INSERT INTO domain_events (id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version, occurred_at, "
    "correlation_id, causation_id, actor_type, actor_id, payload) SELECT gen_random_uuid(), tenant_id, '{type}', 1, 'goal', aggregate_id, 2, "
    "now(), correlation_id, id, 'system', 'goal-workflow', '{payload}' FROM domain_events WHERE tenant_id = '{tenant}';"
)
_FACTS = {
    "operation": ("INSERT INTO goal_operations (tenant_id, goal_id, operation_key) SELECT tenant_id, id, 'step:1' FROM goals "
                  f"WHERE tenant_id = '{TB}';", "m0004_down_no_operation"),
    "goal-failed": (_EVENT.format(type="goal.failed", payload="{}", tenant=TB), "m0004_down_no_new_event"),
    "planning-started": (_EVENT.format(type="goal.planning_started", payload="{}", tenant=TB), "m0004_down_no_new_event"),
    "resumed-to-accepted": (_EVENT.format(type="goal.resumed", payload='{"to_status": "accepted"}', tenant=TB),
                            "m0004_down_no_resume_to_accepted"),
}


@sec(3)
@pytest.mark.parametrize("fact", list(_FACTS))
def test_downgrade_refuses_to_lose_an_s03_fact(scratch, head, fact) -> None:
    """S03-SEC-03: one row that the S02 programs do not understand, of any tenant, keeps the database at 0004."""
    statement, guard = _FACTS[fact]
    db = scratch.new(head.name)
    db.sql(statement)
    p = db.migrate("downgrade", S02)
    assert p.returncode != 0 and guard in p.stderr, p.stderr[-600:]
    assert db.version() == HEAD and pinned_problems(db) == []


@sec(3)
def test_clean_downgrade_leaves_exactly_0003(scratch, s02, head) -> None:
    """S03-SEC-03: without such a row the downgrade works, takes every right of the monitor away and keeps the S02 rows; then
    0004 can be applied again."""
    db = scratch.new(head.name)
    p = db.migrate("downgrade", S02)
    assert p.returncode == 0, p.stderr[-600:]
    assert db.version() == S02
    assert live_grants(db) == S02_GRANTS
    assert {p for p in live_policies(db) if p[3] != "public"} == S02_ROLE_POLICIES
    for table in ("goal_operations", *S04_TABLES):
        assert db.one(f"SELECT to_regclass('public.{table}') IS NULL") == "t", table
    rows = "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) FROM {} t"
    for table in set(TABLES) - {"goal_operations", *S04_TABLES}:
        assert db.one(rows.format(table)) == s02.one(rows.format(table)), f"{table} changed"
    with pytest.raises(AssertionError, match=DENIED):
        _reads_exactly_its_columns(db)
    db.make_head()
    assert pinned_problems(db) == []


# ---------------------------------------------------------------------------
# S03-SEC-04
# ---------------------------------------------------------------------------
_ALTER = {a: (f"ALTER ROLE revenueos_monitor {a};", f"ALTER ROLE revenueos_monitor NO{a};")
          for a in ("SUPERUSER", "CREATEDB", "CREATEROLE", "REPLICATION", "BYPASSRLS")}
_UNSAFE = {
    **_ALTER,
    "member-of-a-role": ("CREATE ROLE qa_group NOLOGIN; GRANT qa_group TO revenueos_monitor;", "DROP ROLE qa_group;"),
    "member-of-the-owner": ("GRANT revenueos_owner TO revenueos_monitor;", "REVOKE revenueos_owner FROM revenueos_monitor;"),
    "has-a-member": ("CREATE ROLE qa_member NOLOGIN; GRANT revenueos_monitor TO qa_member;", "DROP ROLE qa_member;"),
    "admin-held-by-a-third-role": (
        "CREATE ROLE qa_admin NOLOGIN; GRANT revenueos_monitor TO qa_admin WITH ADMIN TRUE, INHERIT FALSE, SET FALSE;", "DROP ROLE qa_admin;"),
    **{f"limit-{n}": (f"ALTER ROLE revenueos_monitor CONNECTION LIMIT {n};", "ALTER ROLE revenueos_monitor CONNECTION LIMIT 2;")
       for n in (1, 3, -1)},
}


def _roles(db: Database) -> list[list[list[str]]]:
    return [db.sql("SELECT rolname, rolsuper, rolbypassrls, rolinherit, rolcreaterole, rolcreatedb, rolreplication, rolconnlimit "
                   "FROM pg_roles WHERE rolname !~ '^pg_' ORDER BY 1"),
            db.sql("SELECT roleid::regrole, member::regrole, grantor::regrole, admin_option FROM pg_auth_members ORDER BY 1, 2, 3")]


@sec(4)
@pytest.mark.parametrize("fault", list(_UNSAFE))
def test_an_unsafe_monitor_role_is_refused(scratch, s02, fault) -> None:
    """S03-SEC-04 (D-53, SR-123, N3-32): the migration and the operator step each refuse, name the role and change nothing.
    Without the fault both work."""
    give, take = _UNSAFE[fault]
    db = scratch.new(s02.name)
    db.sql(give)
    try:
        roles = _roles(db)
        runs = {"migration": db.migrate("upgrade", HEAD), "operator": db.step("monitor-before")}
        after = _roles(db), db.version(), live_grants(db)
    finally:
        db.sql(take)
    for what, p in runs.items():
        assert p.returncode != 0 and MONITOR in p.stderr, (what, p.returncode, p.stderr[-400:])
    assert after == (roles, S02, S02_GRANTS)
    assert db.step("monitor-before").returncode == 0
    db.make_head()


@sec(4)
@pytest.mark.parametrize("fault", ("member-of-a-role", "has-a-member", "admin-held-by-a-third-role"))
def test_without_the_membership_check_an_unsafe_monitor_role_is_accepted(scratch, s02, fault) -> None:
    """MUT of S03-SEC-04: the same faults as above. Copies of the migration and of the operator step that do not look at
    memberships both succeed, so the refusal above comes from that check and from nothing else. ``member-of-the-owner`` is
    not here: a second rule, ``member_of_migration_role``, refuses it too."""
    give, take = _UNSAFE[fault]
    db = scratch.new(s02.name)
    db.sql(give)
    try:
        assert db.migrate("upgrade", HEAD).returncode != 0 and db.version() == S02  # the real one still refuses
        for what in ("operator", "migrate"):
            p = scratch.call("unchecked-membership", db.name, what)
            assert p.returncode == 0, (what, p.returncode, p.stderr[-400:])
        assert db.version() == HEAD, "row 04 would not see the mutation"
    finally:
        db.sql(take)


# ---------------------------------------------------------------------------
# S03-SEC-05, S03-SEC-06
# ---------------------------------------------------------------------------
def _columns(db: Database, table: str) -> list[str]:
    return [c for (c,) in db.sql(f"SELECT attname FROM pg_attribute WHERE attrelid = 'public.{table}'::regclass AND attnum > 0 "
                                 "AND NOT attisdropped ORDER BY attnum")]


def _reads_exactly_its_columns(db: Database) -> None:
    """Every column of every table, one by one: a listed one shows the rows of all three tenants, any other is 42501."""
    monitor = db.connect("monitor")
    try:
        for table in TABLES:
            listed = MONITOR_READ.get(table, ())
            for column in _columns(db, table):
                out = run(monitor, f"SELECT {column} FROM {table}")
                if column in listed:
                    expect(out, what=f"{table}.{column}")
                else:
                    expect(out, sqlstate=DENIED, what=f"{table}.{column}")
                    expect(run(monitor, f"SELECT 1 FROM {table} WHERE {column} IS NOT NULL"), sqlstate=DENIED, what=f"filter {table}.{column}")
            for whole in ("*", table, f"row_to_json({table})"):
                expect(run(monitor, f"SELECT {whole} FROM {table}"), sqlstate=DENIED, what=f"{table}: {whole}")
        for table in MONITOR_READ:
            key = "id" if table == "tenants" else "tenant_id"
            for context in (None, TA):
                with rolled_back(monitor, context):
                    seen = {r[0] for r in run(monitor, f"SELECT {key} FROM {table}").rows}
                    assert seen == {TA, TB, TS}, f"{table}: rows of {seen} (context {context})"
    finally:
        monitor.close()


@sec(5)
def test_monitor_reads_only_its_columns_of_every_tenant(scratch, full) -> None:
    """S03-SEC-05 (D-53, SR-123, S04-ratified section 2.2). Mutation: one column more, and the same check fails."""
    db = scratch.new(full.name)
    _reads_exactly_its_columns(db)
    for table, column in (("goals", "row_version"), ("goals", "requested_roles"), ("agent_runs", "estimate_minor"),
                          ("usage_settlements", "charged_minor"), ("goal_plans", "plan"), ("outbox_events", "payload"), ("tenants", "legal_name"), ("audit_log", "actor_id")):
        db.sql(f"GRANT SELECT ({column}) ON {table} TO revenueos_monitor;")
        with pytest.raises(AssertionError, match=f"{table}.{column}"):
            _reads_exactly_its_columns(db)
        db.sql(f"REVOKE SELECT ({column}) ON {table} FROM revenueos_monitor;")
    _reads_exactly_its_columns(db)


@sec(5)
@pytest.mark.parametrize("table", list(MONITOR_READ))
def test_monitor_sees_rows_only_through_its_policy(scratch, full, table) -> None:
    """S03-SEC-05: the rows of all tenants come from one policy per table. Without it that table shows no row, and the others stay."""
    db = scratch.new(full.name)
    db.sql(f"DROP POLICY {table}_monitor ON {table};")
    monitor = db.connect("monitor")
    try:
        for name, listed in MONITOR_READ.items():
            out = run(monitor, f"SELECT {listed[0]} FROM {name}")
            assert out.ok and bool(out.rows) is (name != table), (name, out)
    finally:
        monitor.close()


@sec(6)
def test_monitor_writes_nothing(scratch, full) -> None:
    """S03-SEC-06 (D-53, SR-123): with the role's read-only default switched off, every write is 42501, so the missing right
    decides. With the default on, PostgreSQL may name the read-only transaction (25006) before it looks at the right."""
    db = scratch.new(full.name)
    image = "SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {} t"
    before = {t: db.one(image.format(t)) for t in TABLES}
    statements = []
    for t in TABLES:
        statements += [f"INSERT INTO {t} DEFAULT VALUES", f"DELETE FROM {t}", f"TRUNCATE {t} CASCADE",
                       *(f"UPDATE {t} SET {c} = NULL" for c in _columns(db, t)), f"LOCK TABLE {t} IN ACCESS EXCLUSIVE MODE"]
    statements += ["CREATE TABLE sec_probe (x int)", "CREATE TEMP TABLE sec_probe (x int)", "CREATE SCHEMA sec_probe",
                   "CREATE FUNCTION sec_probe() RETURNS int LANGUAGE sql AS 'select 1'"]
    switch = [f"{verb} {role}" for role in (APP, RELAY, PURGE, "revenueos_owner", "revenueos_local_" + "superuser")
              for verb in ("SET ROLE", "SET SESSION AUTHORIZATION")]
    monitor = db.connect("monitor")
    try:
        assert monitor.execute("SHOW default_transaction_read_only").fetchone() == ("on",)
        for statement in statements:
            with rolled_back(monitor, TA):
                out = run(monitor, statement)
                assert out.sqlstate in (DENIED, READ_ONLY), f"read-only default, {statement}: {out}"
        monitor.execute("SET default_transaction_read_only = off")
        for statement in statements + switch:
            for context in (None, TA):
                with rolled_back(monitor, context):
                    expect(run(monitor, statement), sqlstate=DENIED, what=statement)
        # at most two connections
        second = db.connect("monitor")
        try:
            with pytest.raises(psycopg.OperationalError, match="too many connections"):
                db.connect("monitor").close()
        finally:
            second.close()
    finally:
        monitor.close()
    assert {t: db.one(image.format(t)) for t in TABLES} == before


@sec(6)
@pytest.mark.parametrize("role", ["monitor", "app", "relay", "purge", "agent"])
def test_no_login_role_creates_a_large_object(scratch, head, role) -> None:
    """S03-SEC-06 (SR-126): large objects lie outside row security and outside every grant of ours."""
    db = scratch.new(head.name)
    conn = db.connect(role)
    try:
        conn.execute("SET default_transaction_read_only = off")
        for call in ("lo_create(0)", "lo_creat(-1)", "lo_from_bytea(0, 'x')"):
            expect(run(conn, f"SELECT {call}"), sqlstate=DENIED, what=f"{role}: {call}")
    finally:
        conn.close()
    assert db.one("SELECT count(*) FROM pg_largeobject_metadata") == "0"


# ---------------------------------------------------------------------------
# S03-SEC-07
# ---------------------------------------------------------------------------
def _all_columns(db: Database) -> dict[str, str]:
    """Every table and its columns of now, for a ``SELECT`` that a later migration's new columns don't change."""
    return dict(db.sql("SELECT table_name, string_agg(quote_ident(column_name), ', ' ORDER BY ordinal_position) FROM information_schema.columns "
                       "WHERE table_schema = 'public' GROUP BY table_name;"))


def _view(db: Database, columns: dict[str, str], roles: tuple[str, ...]) -> dict:
    """What each role sees in every table of ``columns``, by role, context and table."""
    seen = {}
    for role in roles:
        conn = db.connect(role)
        try:
            for context in (None, TA, TS):
                for table, every in sorted(columns.items()):
                    for what in ("tenant_id" if table not in ("tenants", "alembic_version") else "1", "id", every):
                        with rolled_back(conn, context):
                            out = run(conn, f"SELECT {what} FROM {table}")
                            seen[role, context, table, "*" if what == every else what] = out.sqlstate or sorted(map(str, out.rows))
        finally:
            conn.close()
    return seen


@sec(7)
def test_the_monitor_policies_change_nothing_for_the_other_roles(scratch, s02) -> None:
    """S03-SEC-07 (A-07): the same database before and after 0004. Every new policy is for the monitor alone."""
    db = scratch.new(s02.name)
    columns, roles = _all_columns(db), ("app", "relay", "purge")
    assert set(columns) == set(TABLES) - {"goal_operations", *S04_TABLES}
    before, old = _view(db, columns, roles), live_policies(db)
    assert len(before["app", TA, "goals", "id"]) == 1 and len(before["relay", None, "outbox_events", "id"]) == 3, "vacuous"
    assert before["app", None, "goals", "id"] == [] and before["purge", TA, "goal_requests", "id"] == DENIED
    p = db.migrate("upgrade", S03)
    assert p.returncode == 0, p.stderr[-600:]
    after = _view(db, columns, roles)
    version = {k for k in before if k[2] == "alembic_version" and k[3] == "*"}  # the one row that 0004 changes
    assert {k: v for k, v in after.items() if k not in version} == {k: v for k, v in before.items() if k not in version}
    new = live_policies(db) - old
    assert {p[3] for p in new if p[0] != "goal_operations"} == {MONITOR} and len(new) == 13, new
    assert old <= live_policies(db)


@sec(7)
def test_the_policies_of_s04_change_nothing_for_the_older_roles(scratch, s02) -> None:
    """The same comparison for 0004 and 0005 (S04 security review 18.2), and with the monitor, which now has rights of its own to lose or gain.
    On the older tables every new policy is for the agent role alone."""
    db = scratch.new(s02.name)
    p = db.migrate("upgrade", S03)
    assert p.returncode == 0, p.stderr[-600:]
    columns, roles = _all_columns(db), ("app", "relay", "purge", "monitor")
    assert set(columns) == set(TABLES) - set(S04_TABLES)
    before, old = _view(db, columns, roles), live_policies(db)
    assert len(before["app", TA, "goals", "*"]) == 1 and len(before["monitor", None, "goals", "id"]) == 3, "vacuous"
    db.make_head()
    after = _view(db, columns, roles)
    version = {k for k in before if k[2] == "alembic_version" and k[3] == "*"}
    assert {k: v for k, v in after.items() if k not in version} == {k: v for k, v in before.items() if k not in version}
    new = live_policies(db) - old
    assert old <= live_policies(db)
    assert sorted((p[0], p[3]) for p in new if p[0] in columns) == [("goals", AGENT), ("tenants", AGENT)], new


# ---------------------------------------------------------------------------
# Last: it removes the monitor role from the whole cluster
# ---------------------------------------------------------------------------
@sec(3)
def test_without_the_role_the_database_stays_at_0003(scratch, s02) -> None:
    """S03-SEC-03: 0004 on a cluster where ``s03-operator.sh before-migration`` was never run."""
    db = scratch.new(s02.name)
    scratch.ok("drop-monitor-role")
    p = db.migrate("upgrade", HEAD)
    assert p.returncode != 0 and MONITOR in p.stderr and "missing" in p.stderr, p.stderr[-400:]
    assert db.version() == S02 and live_grants(db) == S02_GRANTS
    assert db.step("monitor-before").returncode == 0
    db.make_head()
    assert pinned_problems(db) == []
