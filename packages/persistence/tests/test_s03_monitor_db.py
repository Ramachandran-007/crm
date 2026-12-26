"""Migration 0004, the S03 operator step, ``goal_operations`` and the monitor role, on a THROWAWAY stack.

Mechanics only; the S03-SEC rows are QA's (D-07). The negative cases come first. Design:
``docs/architecture/S03_WORKFLOW_DESIGN.md`` sections 8 and 11; ruling: S03-ratified section 2.
"""

from __future__ import annotations

import secrets
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from conftest import INSERT_LEDGER, event_row, seed_tenant
from sqlalchemy import Engine, exc, text
from stack_testkit import (
    HEAD,
    IMAGE,
    LOCAL,
    PASSWORD_VARS,
    REPO,
    ROLES,
    S03_OPERATOR,
    S02_HEAD,
    Stack,
    add_goal,
    add_inbox,
    add_roles,
    clean_env,
    new_stack,
    sqlstate,
)

from revenueos_persistence import assert_db_role_safe, rls_catalog_problems, tenant_transaction
from revenueos_persistence.role_catalog import MONITOR_COLUMNS, MONITOR_ROLE, catalog_differences, role_differences

GROUP = "s03test_group"
DENIED, READ_ONLY = "42501", "25006"


@pytest.fixture(scope="module")
def bare_stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    yield from new_stack(tmp_path_factory.mktemp("s03stack", numbered=True))


@pytest.fixture(scope="module")
def stack(bare_stack: Stack) -> Stack:
    add_roles(bare_stack)
    bare_stack.as_operator(f"CREATE ROLE {GROUP} NOLOGIN")
    return bare_stack


@pytest.fixture(scope="module")
def at_0003(stack: Stack) -> Stack:
    """Blank database at 0003. Only for the tests that change nothing, and before any that uses ``ready``."""
    stack.reset(S02_HEAD)
    return stack


@pytest.fixture
def at_0003_again(stack: Stack) -> Stack:
    stack.reset(S02_HEAD)
    return stack


@pytest.fixture
def ready(stack: Stack) -> Stack:
    stack.ready()
    return stack


# ---- the operator step refuses ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "overrides", "reason"),
    [
        ("before-migration", {"REVENUEOS_MONITOR_PASSWORD": None}, "REVENUEOS_MONITOR_PASSWORD is not set"),
        ("before-migration", {"REVENUEOS_MONITOR_PASSWORD": "short"}, "REVENUEOS_MONITOR_PASSWORD must match"),
        ("before-migration", {"REVENUEOS_ENV": "staging"}, "local and test only"),
        ("before-migration", {"REVENUEOS_ENV": None}, "local and test only"),
        ("before-migration", {"COMPOSE_PROJECT_NAME": None}, "COMPOSE_PROJECT_NAME is not set"),
        ("after-migration", {"REVENUEOS_OPERATOR_DB": "x; drop"}, "not a safe name"),
        ("grant-all", {}, "unknown step"),
    ],
)
def test_operator_step_refuses_before_connecting(
    bare_stack: Stack, args: str, overrides: dict[str, str | None], reason: str
) -> None:
    r = bare_stack.s03(args, **overrides)
    assert r.returncode == 2 and reason in r.stderr


def test_help_says_when_the_step_may_run(bare_stack: Stack) -> None:
    r = bare_stack.s03("--help")
    assert r.returncode == 0 and "before the owner has approved the pull" in r.stdout


# ---- the owner's own database needs the owner's word ----------------------------------------------
# These cases never reach a real stack: ``docker`` is a stub that answers ``ps`` and ``inspect``, writes down every
# call, and fails on ``exec``, which is the only way the script has to a database.

LOCAL_VOLUME = "revenueos_local_pgdata"
STUB = """#!/usr/bin/env bash
echo "$*" >>"$STUB_CALLS"
case " $* " in
  *" ps -q postgres "*) echo 0123abcd ;;
  *" inspect "*) echo "$STUB_FACTS" ;;
  *) echo "stub: no database here" >&2; exit 1 ;;
esac
"""


@pytest.fixture
def stub(tmp_path: Path) -> dict[str, str]:
    (tmp_path / "docker").write_text(STUB)
    (tmp_path / "docker").chmod(0o755)
    env_file = tmp_path / "stub.env"
    env_file.write_text((LOCAL / ".env.example").read_text())
    env = {k: v for k, v in clean_env().items() if k != "DOCKER_HOST"}
    return env | {
        "PATH": f"{tmp_path}:{env['PATH']}", "STUB_CALLS": str(tmp_path / "calls"), "STUB_FACTS": "",
        "REVENUEOS_ENV": "local", "REVENUEOS_COMPOSE_ENV_FILE": str(env_file),
        "REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": "revenueos_test",
        PASSWORD_VARS["monitor"]: secrets.token_hex(16),
    }  # fmt: skip


def run_stubbed(env: dict[str, str], *command: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    r = subprocess.run([*command], env=env, capture_output=True, text=True, timeout=60, check=False)
    calls = Path(env["STUB_CALLS"])
    return r, calls.read_text().splitlines() if calls.exists() else []


DIRECT = (str(S03_OPERATOR), "before-migration")
WRAPPED = (str(LOCAL / "run-with-env.sh"), "--stack", "local", "--dsns", "s03-operator", "--", *DIRECT)


@pytest.mark.parametrize("said", [None, "", "no", "YES", "yes ", "1"])
@pytest.mark.parametrize("way", ["direct", "wrapper", "other project, same volume", "other name, same project"])
def test_the_owners_database_is_refused_without_the_owners_word(stub: dict[str, str], way: str, said: str | None) -> None:
    env = stub | ({} if said is None else {"REVENUEOS_S03_MONITOR_APPROVED": said})
    if way == "wrapper":
        r, calls = run_stubbed(env, *WRAPPED)
    elif way == "direct":
        r, calls = run_stubbed(env | {"COMPOSE_PROJECT_NAME": "revenueos-local"}, *DIRECT)
    else:
        facts = {"other project, same volume": f"another-project {LOCAL_VOLUME}", "other name, same project": "revenueos-local x"}
        r, calls = run_stubbed(env | {"COMPOSE_PROJECT_NAME": "another-project", "STUB_FACTS": facts[way]}, *DIRECT)
    assert r.returncode == 2 and r.stdout == "", r.stderr
    assert "approved the S03 pull request" in r.stderr and "REVENUEOS_S03_MONITOR_APPROVED=yes infra/local/" in r.stderr
    assert not [c for c in calls if " exec " in c], "the database was reached"
    assert way not in ("direct", "wrapper") or calls == []


@pytest.mark.parametrize("facts", ["revenueos-local revenueos_local_pgdata", "revenueos-gate", ""])
def test_the_step_goes_on_with_the_owners_word_and_on_other_stacks(stub: dict[str, str], facts: str) -> None:
    """The proof that the refusal is the approval and nothing else: here the script does try the (stub) database."""
    local = facts.startswith("revenueos-local")
    env = stub | {"COMPOSE_PROJECT_NAME": "revenueos-local" if local else "revenueos-gate", "STUB_FACTS": facts}
    r, calls = run_stubbed(env | ({"REVENUEOS_S03_MONITOR_APPROVED": "yes"} if local else {}), *DIRECT)
    assert r.returncode == 1 and "nothing was changed" in r.stderr
    assert [c for c in calls if " exec " in c]


def test_no_program_of_the_repository_gives_the_owners_word() -> None:
    word = "REVENUEOS_S03_MONITOR_APPROVED"
    listed = subprocess.run(
        ["git", "grep", "--untracked", "-lI", word, "--", ":!docs", ":!infra/local/.env"],
        cwd=REPO, capture_output=True, text=True, check=False,
    ).stdout.split()  # fmt: skip
    # The script itself reads it and names it in its help; .env.example names it in a comment; this file tests it.
    allowed = {"infra/local/s03-operator.sh", "infra/local/.env.example", str(Path(__file__).relative_to(REPO))}
    assert "infra/local/s03-operator.sh" in listed and set(listed) <= allowed, set(listed) - allowed
    for line in (LOCAL / ".env.example").read_text().splitlines():
        assert word not in line or line.startswith("#")


# ---- 0004 and the operator step refuse a wrong role --------------------------------------------

M = MONITOR_ROLE
# name -> (make it wrong, undo, what the operator step must say, what the migration must say)
ROLE_FAULTS = {
    "superuser": (f"ALTER ROLE {M} SUPERUSER", f"ALTER ROLE {M} NOSUPERUSER", "is a superuser", "target_superuser"),
    "bypassrls": (f"ALTER ROLE {M} BYPASSRLS", f"ALTER ROLE {M} NOBYPASSRLS", "has bypassrls", "target_bypassrls"),
    "createrole": (f"ALTER ROLE {M} CREATEROLE", f"ALTER ROLE {M} NOCREATEROLE", "has createrole", "createrole"),
    "createdb": (f"ALTER ROLE {M} CREATEDB", f"ALTER ROLE {M} NOCREATEDB", "has createdb", "createdb"),
    "replication": (f"ALTER ROLE {M} REPLICATION", f"ALTER ROLE {M} NOREPLICATION", "has replication", "replication"),
    "inherit": (f"ALTER ROLE {M} INHERIT", f"ALTER ROLE {M} NOINHERIT", "has inherit", "inherit is True"),
    "no login": (f"ALTER ROLE {M} NOLOGIN", f"ALTER ROLE {M} LOGIN", "cannot log in", "login is False"),
    "three connections": (f"ALTER ROLE {M} CONNECTION LIMIT 3", f"ALTER ROLE {M} CONNECTION LIMIT 2",
                          "connection limit 3, not 2", "connection_limit is 3"),
    "no limit": (f"ALTER ROLE {M} CONNECTION LIMIT -1", f"ALTER ROLE {M} CONNECTION LIMIT 2",
                 "connection limit -1, not 2", "connection_limit is -1"),
    "setting": (f"ALTER ROLE {M} SET default_transaction_read_only = off",
                f"ALTER ROLE {M} SET default_transaction_read_only = on", "other settings", "settings are"),
    "member of a role": (f"GRANT {GROUP} TO {M} WITH INHERIT FALSE, SET FALSE", f"REVOKE {GROUP} FROM {M}",
                         f"is a member of {GROUP}", "role_membership"),
    "member of the owner": (f"GRANT revenueos_owner TO {M}", f"REVOKE revenueos_owner FROM {M}",
                            "is a member of revenueos_owner", "member_of_migration_role"),
    "has a member": (f"GRANT {M} TO {GROUP} WITH INHERIT FALSE, SET FALSE", f"REVOKE {M} FROM {GROUP}",
                     f"has the member {GROUP}", "has_members"),
    "admin held by a third role": (f"GRANT {M} TO {GROUP} WITH ADMIN OPTION, INHERIT FALSE, SET FALSE",
                                   f"REVOKE {M} FROM {GROUP}", f"has the member {GROUP}", "has_members"),
    "owns a table": (f"ALTER TABLE goals OWNER TO {M}", "ALTER TABLE goals OWNER TO revenueos_owner",
                     "DELETE on goals", "owns_tenant_table"),
    "owns a schema": (f"CREATE SCHEMA s03test AUTHORIZATION {M}", "DROP SCHEMA s03test", "owns an object", "owns_schemas"),
}  # fmt: skip


@contextmanager
def fault(stack: Stack, name: str) -> Iterator[tuple[str, str]]:
    give, take, operator_says, migration_says = ROLE_FAULTS[name]
    stack.as_operator(give)
    try:
        yield operator_says, migration_says
    finally:
        stack.as_operator(take)


@pytest.mark.parametrize("name", ROLE_FAULTS)
def test_migration_and_operator_refuse_a_wrong_role_and_change_nothing(at_0003: Stack, name: str) -> None:
    with fault(at_0003, name) as (operator_says, migration_says):
        before = at_0003.as_operator(IMAGE)
        up = at_0003.migrate("upgrade", "head")
        step = at_0003.s03("before-migration")
        after = at_0003.as_operator(IMAGE)
    assert up.returncode == 2 and up.stderr.startswith("migrate_refused:db_role"), up.stderr[-400:]
    assert f"'{M}' refused: " in up.stderr and migration_says in up.stderr
    assert step.returncode == 1 and operator_says in step.stderr, step.stderr
    assert after == before and before.startswith(S02_HEAD)


def test_without_the_role_the_database_stays_at_0003(at_0003: Stack) -> None:
    s = at_0003
    for db in ("revenueos", "revenueos_test"):
        psql = 'exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -c "DROP OWNED BY $2"'
        assert s.compose("exec", "-T", "postgres", "bash", "-c", psql, "_", db, M).returncode == 0
    s.as_operator(f"DROP ROLE {M}")
    try:
        before = s.as_operator(IMAGE)
        up = s.migrate("upgrade", "head")
        assert up.returncode == 2 and f"'{M}' refused: target_role_missing" in up.stderr
        assert s.as_operator(IMAGE) == before and s.version() == S02_HEAD
    finally:
        made = s.s03("before-migration")
    assert made.returncode == 0, made.stderr


def test_operator_step_refuses_a_privilege_given_too_early(at_0003: Stack) -> None:
    s = at_0003
    with s.engines["owner"].begin() as c:
        c.execute(text(f"GRANT SELECT (original_intent) ON goals TO {M}"))
        c.execute(text(f"GRANT DELETE ON audit_log TO {M}"))
    try:
        r = s.s03("before-migration")
    finally:
        with s.engines["owner"].begin() as c:
            c.execute(text(f"REVOKE SELECT (original_intent) ON goals FROM {M}"))
            c.execute(text(f"REVOKE DELETE ON audit_log FROM {M}"))
    assert r.returncode == 1 and "SELECT (original_intent) on goals" in r.stderr and "DELETE on audit_log" in r.stderr


def test_operator_step_can_be_repeated_and_sets_only_the_password(ready: Stack) -> None:
    before = ready.as_operator(IMAGE)
    assert ready.s03("before-migration").returncode == 0
    assert ready.as_operator(IMAGE) == before
    with ready.engines["monitor"].connect() as c:
        assert c.execute(text("SELECT current_user")).scalar() == M


def test_operator_step_sends_no_password_to_the_server(ready: Stack) -> None:
    """SR-95: with every statement logged, the log holds a verifier and no password."""
    psql = ["exec", "-T", "postgres", "bash", "-c",
            'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "$1" -c "SELECT pg_reload_conf()"', "_"]  # fmt: skip
    assert ready.compose(*psql, "ALTER SYSTEM SET log_statement = 'all'").returncode == 0
    try:
        time.sleep(0.5)  # the reload is asynchronous
        assert ready.s03("before-migration").returncode == 0
    finally:
        assert ready.compose(*psql, "ALTER SYSTEM RESET log_statement").returncode == 0
    logs = ready.compose("logs", "--no-color", "postgres")
    assert f"ALTER ROLE {M} PASSWORD 'SCRAM-SHA-256$" in logs.stdout + logs.stderr  # the statement was logged
    assert not any(p in logs.stdout + logs.stderr for p in ready.pw.values())


def test_operator_check_after_the_migration(ready: Stack) -> None:
    """It names each difference, uses no connection string, and changes nothing."""
    clean = ready.s03("after-migration", REVENUEOS_MONITOR_PASSWORD=None)
    assert clean.returncode == 0 and "equal the reviewed catalog" in clean.stdout, clean.stderr
    with ready.engines["owner"].begin() as c:
        c.execute(text(f"GRANT SELECT (original_intent) ON goals TO {M}"))
        c.execute(text("DROP POLICY tenants_monitor_limit ON tenants"))
        c.execute(text("GRANT UPDATE ON goal_operations TO revenueos_app"))
    before = ready.as_operator(IMAGE)
    r = ready.s03("after-migration")
    assert r.returncode == 1 and ready.as_operator(IMAGE) == before
    assert f"unexpected grant: {M} goals original_intent SELECT" in r.stderr
    assert "unexpected grant: revenueos_app goal_operations * UPDATE" in r.stderr
    assert "missing policy: tenants tenants_monitor_limit" in r.stderr
    for name in ("three connections", "has a member"):
        with fault(ready, name):
            assert f"role {M}: " in ready.s03("after-migration").stderr
    assert ready.s03("after-migration", REVENUEOS_OPERATOR_DB="no_such_database").returncode == 1


# ---- goal_operations as the app role (N3-12) -------------------------------------------------------

INSERT_OPERATION = "INSERT INTO goal_operations (tenant_id, goal_id, operation_key, result_digest) VALUES (:t, :g, :k, :d)"


def operation(tenant: uuid.UUID, goal: uuid.UUID, key: str = "step:1", digest: str | None = None) -> dict[str, Any]:
    return {"t": tenant, "g": goal, "k": key, "d": digest}


def test_app_role_adds_operations_and_changes_none(ready: Stack) -> None:
    app = ready.engines["app"]
    a, b = (seed_tenant(ready.engines["owner"]) for _ in range(2))
    (goal_a, _), (goal_b, _) = add_goal(ready, a), add_goal(ready, b)
    with tenant_transaction(app, a) as c:
        c.execute(text(INSERT_OPERATION), operation(a, goal_a, "planning:1", "0a" * 32))
    for sql in (
        "UPDATE goal_operations SET result_digest = NULL",
        "UPDATE goal_operations SET created_at = now()",
        "DELETE FROM goal_operations",
        "TRUNCATE goal_operations",
    ):
        assert sqlstate(app, sql, tenant=a) == DENIED, sql
    assert sqlstate(app, INSERT_OPERATION, operation(b, goal_b), a) == DENIED  # another tenant's row
    assert sqlstate(app, INSERT_OPERATION, operation(a, goal_a)) == DENIED  # no tenant context
    assert sqlstate(app, INSERT_OPERATION, operation(a, goal_b), a) == "23503"  # another tenant's goal
    assert sqlstate(app, INSERT_OPERATION, operation(a, goal_a, "planning:1"), a) == "23505"  # the repeated effect
    assert sqlstate(app, "SELECT operation_key FROM goal_operations", tenant=a) == "rowcount=1"
    assert sqlstate(app, "SELECT operation_key FROM goal_operations", tenant=b) == "rowcount=0"
    assert sqlstate(app, "SELECT operation_key FROM goal_operations") == "rowcount=0"
    for other in ("relay", "purge", "monitor"):
        assert sqlstate(ready.engines[other], "SELECT count(*) FROM goal_operations", tenant=a) == DENIED, other


def test_only_the_reviewed_key_and_digest_forms_are_stored(ready: Stack) -> None:
    app, tenant = ready.engines["app"], seed_tenant(ready.engines["owner"])
    goal, _ = add_goal(ready, tenant)
    for key in ("planning:1", "planning:999999999", "step:1", "step:2", "step:3", "failed:12"):
        assert sqlstate(app, INSERT_OPERATION, operation(tenant, goal, key), tenant) == "rowcount=1", key
    for key in ("step:0", "step:4", "step:11", "planning:", "planning:0", "planning:01", "planning:1234567890", "failed:-1",
                "x:1", "step: 1", " step:1", "step:1 ", "step:1\n", "STEP:1", ""):  # fmt: skip
        assert sqlstate(app, INSERT_OPERATION, operation(tenant, goal, key), tenant) == "23514", repr(key)
    for digest in ("", "0a", "0A" * 32, "0a" * 33, "zz" * 32):
        assert sqlstate(app, INSERT_OPERATION, operation(tenant, goal, digest=digest), tenant) == "23514", digest


# ---- the monitor role (N3-13) ------------------------------------------------------------------------


def as_monitor(engine: Engine, sql: str, tenant: uuid.UUID | None = None, *, read_write: bool = True) -> str:
    """Like ``sqlstate``, and with the read-only setting switched off first, as any session may."""
    with engine.connect() as c:
        if read_write:
            c.execute(text("SET default_transaction_read_only = off"))
            c.commit()
        try:
            if tenant is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
            return f"rowcount={c.execute(text(sql)).rowcount}"
        except exc.DBAPIError as e:
            assert isinstance(e.orig, psycopg.Error)
            return str(e.orig.sqlstate)
        finally:
            c.rollback()


def every_column(stack: Stack) -> dict[str, list[str]]:
    with stack.engines["owner"].connect() as c:
        rows = c.execute(
            text(
                "SELECT c.relname, a.attname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid"
                " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped"
            )
        ).all()
    out: dict[str, list[str]] = {}
    for table, column in rows:
        out.setdefault(table, []).append(column)
    return out


def test_monitor_reads_the_listed_columns_of_every_tenant_and_nothing_else(ready: Stack) -> None:
    owner, monitor = ready.engines["owner"], ready.engines["monitor"]
    tenants = [seed_tenant(owner), seed_tenant(owner), seed_tenant(owner)]
    for t in tenants:
        _, event = add_goal(ready, t)
        with tenant_transaction(ready.engines["app"], t) as c:
            add_inbox(c, t, event)
    with tenant_transaction(owner, tenants[2]) as c:
        c.execute(text("UPDATE tenants SET status = 'suspended'"))
    columns = every_column(ready)
    assert set(columns) == {"alembic_version", "audit_log", "consumer_inbox", "domain_events", "goal_operations",
                            "goal_requests", "goals", "outbox_events", "tenants"}  # fmt: skip
    seen = refused = 0
    for table, names in columns.items():
        for column in names:
            allowed = column in MONITOR_COLUMNS.get(table, ())
            for context in (None, tenants[0]):
                got = as_monitor(monitor, f"SELECT {column} FROM {table}", context)
                assert got == ("rowcount=3" if allowed else DENIED), (table, column, context)
            seen, refused = seen + allowed, refused + (not allowed)
        for whole in (f"SELECT * FROM {table}", f"COPY {table} TO STDOUT"):
            assert as_monitor(monitor, whole, tenants[0]) == DENIED, whole
    assert seen == 18 and refused == sum(map(len, columns.values())) - 18
    with monitor.connect() as c:
        assert set(c.execute(text("SELECT tenant_id FROM goals")).scalars()) == set(tenants)
        assert_db_role_safe(c, migration_role="revenueos_owner")
        assert role_differences(c, M) == []


def test_monitor_writes_nothing(ready: Stack) -> None:
    monitor, tenant = ready.engines["monitor"], seed_tenant(ready.engines["owner"])
    add_goal(ready, tenant)
    for table, names in every_column(ready).items():
        for sql in (
            f"INSERT INTO {table} ({names[0]}) VALUES (NULL)",
            f"UPDATE {table} SET {names[0]} = NULL",
            f"DELETE FROM {table}",
            f"TRUNCATE {table}",
        ):
            assert as_monitor(monitor, sql, tenant) == DENIED, sql
            assert as_monitor(monitor, sql, tenant, read_write=False) in {READ_ONLY, DENIED}, sql
    for sql in (
        "SELECT id FROM goals FOR UPDATE",
        "CREATE TABLE x (a int)",
        "CREATE TEMP TABLE x (a int)",
        "CREATE FUNCTION f() RETURNS int LANGUAGE sql AS 'SELECT 1'",
        "CREATE SCHEMA x",
        *(f"SET ROLE {ROLES[name]}" for name in ("owner", "app", "relay", "purge")),
    ):
        assert as_monitor(monitor, sql, tenant) == DENIED, sql


LO_WRITERS = ("lo_create(0)", "lo_creat(-1)", "lo_from_bytea(0, 'x')")


def test_no_role_writes_a_large_object(ready: Stack) -> None:
    """SR-126: outside every grant and all row security, so nobody may; and the check names a right given back."""
    for name in ("monitor", "app", "relay", "purge", "owner"):
        for call in LO_WRITERS:
            assert as_monitor(ready.engines[name], f"SELECT {call}") == DENIED, (name, call)
    assert ready.as_operator("SELECT count(*) FROM pg_largeobject_metadata").strip() == "0"
    for grantee in ("PUBLIC", M):
        ready.as_operator(f"GRANT EXECUTE ON FUNCTION lo_creat(integer) TO {grantee}")
        try:
            with ready.engines["monitor"].connect() as c:
                assert role_differences(c, M) == [f"unexpected EXECUTE grant: {grantee} lo_creat"]
                assert catalog_differences(c, purge_granted=True) == [f"unexpected EXECUTE grant: {grantee} lo_creat"]
            after = ready.s03("after-migration")
            assert after.returncode == 1 and f"unexpected EXECUTE grant: {grantee} lo_creat" in after.stderr
            assert as_monitor(ready.engines["monitor"], "SELECT lo_creat(-1)") == "rowcount=1"  # rolled back
        finally:
            ready.as_operator(f"REVOKE EXECUTE ON FUNCTION lo_creat(integer) FROM {grantee}")
    assert ready.s03("after-migration").returncode == 0


def test_the_operator_step_closes_large_objects_in_a_database_from_s02(at_0003_again: Stack) -> None:
    """In both databases, before 0004; S02 at 0003 works on, and the downgrade does not open them again."""
    s = at_0003_again
    acl = "SELECT count(*) FROM pg_proc WHERE proname IN ('lo_create', 'lo_creat', 'lo_from_bytea') AND proacl IS NOT NULL"
    psql = 'exec psql -X -q -A -t -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -c "$2"'
    give = "GRANT EXECUTE ON FUNCTION lo_create(oid), lo_creat(integer), lo_from_bytea(oid, bytea) TO PUBLIC"
    may = "SELECT count(*) FROM unnest(ARRAY['lo_create(oid)', 'lo_creat(integer)', 'lo_from_bytea(oid,bytea)']) f"
    may += " WHERE has_function_privilege('revenueos_app', f, 'EXECUTE')"

    def ask(db: str, sql: str) -> str:
        r = s.compose("exec", "-T", "postgres", "bash", "-c", psql, "_", db, sql)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    both = ("revenueos", "revenueos_test")
    assert [ask(db, acl) for db in both] == ["3", "3"]
    for db in both:
        ask(db, give)  # as S02 left it
        assert ask(db, may) == "3"
    assert s.s03("before-migration").returncode == 0
    assert [ask(db, may) for db in both] == ["0", "0"]
    add_goal(s, seed_tenant(s.engines["owner"]))  # the S02 app role still writes at 0003
    for target in ("head", S02_HEAD):
        assert s.migrate("upgrade" if target == "head" else "downgrade", target).returncode == 0
        assert ask("revenueos_test", may) == "0"


def test_monitor_gets_two_connections(ready: Stack) -> None:
    monitor = ready.engines["monitor"]
    with monitor.connect(), monitor.connect(), pytest.raises(exc.OperationalError) as ei:
        monitor.connect()
    assert "too many connections for role" in str(ei.value)


def test_the_restrictive_policies_hold_when_a_write_right_is_given_by_mistake(ready: Stack) -> None:
    """With the tenant's context set, the tenant policy alone would let these writes through."""
    owner, monitor = ready.engines["owner"], ready.engines["monitor"]
    tenant, empty = seed_tenant(owner), seed_tenant(owner)
    _, event = add_goal(ready, tenant)
    with owner.begin() as c:
        c.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON outbox_events, consumer_inbox, goals, tenants TO {M}"))
    add_receipt = (
        f"INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES ('{tenant}', 'delivery_probe', '{event}', 'applied')"
    )
    assert as_monitor(monitor, add_receipt, tenant) == DENIED
    for table, change in (("outbox_events", "attempts = 7"), ("goals", "updated_at = now()"), ("tenants", "region = 'x'")):
        assert as_monitor(monitor, f"UPDATE {table} SET {change}", tenant) == DENIED, table
        assert as_monitor(monitor, f"DELETE FROM {table}", tenant) == "rowcount=0", table
    assert as_monitor(monitor, "DELETE FROM tenants", empty) == "rowcount=0"
    # The proof that the case can fail: without the third policy the row is gone.
    with owner.begin() as c:
        c.execute(text("DROP POLICY tenants_monitor_no_delete ON tenants"))
    assert as_monitor(monitor, "DELETE FROM tenants", empty) == "rowcount=1"


@pytest.mark.parametrize(
    ("mutation", "named"),
    [
        ("GRANT UPDATE ON goal_operations TO revenueos_app", ["revenueos_app", "goal_operations", "UPDATE"]),
        (f"GRANT SELECT (row_version) ON goals TO {M}", [M, "goals", "row_version"]),
        (f"GRANT SELECT ON tenants TO {M}", [M, "tenants", "SELECT"]),
        (f"CREATE POLICY audit_monitor ON audit_log FOR SELECT TO {M} USING (true)", ["audit_log", "audit_monitor"]),
        ("DROP POLICY goals_monitor_limit ON goals", ["goals_monitor_limit"]),
        ("DROP POLICY goals_monitor_no_delete ON goals", ["goals_monitor_no_delete"]),
        ("ALTER POLICY outbox_events_monitor ON outbox_events TO PUBLIC", ["outbox_events_monitor"]),
        ("ALTER TABLE goal_operations NO FORCE ROW LEVEL SECURITY", []),
    ],
)
def test_catalog_check_names_each_change(stack: Stack, mutation: str, named: list[str]) -> None:
    with stack.engines["owner"].connect() as c:
        clean = stack.version() == HEAD and catalog_differences(c, purge_granted=True) == []
    if not clean:
        stack.ready()
    with stack.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=True) == []
        c.execute(text(mutation))
        changed = catalog_differences(c, purge_granted=True)
        problems = rls_catalog_problems(c)
        c.rollback()
    assert all(any(word in d for d in changed) for word in named), changed
    assert changed or problems
    if "POLICY" in mutation or "FORCE" in mutation:
        assert problems, "the RLS check must see it too"


# ---- 0004 on a database with S02 rows ------------------------------------------------------------------

TABLES = ("tenants", "goals", "goal_requests", "domain_events", "outbox_events", "consumer_inbox", "audit_log")
ADD_AUDIT = text(
    "INSERT INTO audit_log (id, tenant_id, request_id, correlation_id, actor_type, actor_id, actor_roles, action, outcome,"
    " refusal_reason, error_code) VALUES (:i, :t, 'req-1', :i, 'human', 'p-1', ARRAY['business_owner'], 'goal.command',"
    " 'refused', 'goal_not_found', 'not_found')"
)


def s02_rows(stack: Stack) -> list[uuid.UUID]:
    """What S02 leaves behind: goals in several states, a delivered, a waiting and a quarantined event, audit rows."""
    owner, app, relay = (stack.engines[n] for n in ("owner", "app", "relay"))
    tenants = [seed_tenant(owner), seed_tenant(owner, status="active")]
    for t in tenants:
        goals = [add_goal(stack, t) for _ in range(4)]
        with tenant_transaction(app, t) as c:
            add_inbox(c, t, goals[0][1])
            c.execute(ADD_AUDIT, {"i": uuid.uuid4(), "t": t})
            for (goal, _), status, interrupted in zip(
                goals, ("paused", "cancelled", "planning"), ("accepted", None, None), strict=False
            ):
                c.execute(
                    text("UPDATE goals SET status = :s, interrupted_status = :i, row_version = 2, status_entered_at = now() WHERE id = :g"),
                    {"s": status, "i": interrupted, "g": goal},
                )
        with relay.begin() as c:
            c.execute(
                text("UPDATE outbox_events SET published_at = now(), delivered_by = 'delivery_probe' WHERE id = :e"),
                {"e": goals[0][1]},
            )
            c.execute(
                text("UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected' WHERE id = :e"),
                {"e": goals[1][1]},
            )
    return tenants


def content(stack: Stack) -> str:
    """Every row of the S02 tables, read by the superuser past row security."""
    parts = ", ".join(f"(SELECT count(*) || ':' || coalesce(md5(string_agg(x::text, ',' ORDER BY x::text)), '-') FROM {t} x)" for t in TABLES)
    return stack.as_operator(f"SELECT {parts}")


def test_upgrade_and_downgrade_keep_every_s02_row(stack: Stack) -> None:
    stack.reset(S02_HEAD)
    tenants = s02_rows(stack)
    rows, image = content(stack), stack.as_operator(IMAGE)
    assert rows.startswith("2:") and "|8:" in rows
    up = stack.migrate("upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert stack.version() == HEAD == "0004" and content(stack) == rows
    with stack.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=False) == [] and rls_catalog_problems(c) == []
    assert as_monitor(stack.engines["monitor"], "SELECT id FROM goals") == "rowcount=8"
    # Only S02 facts are there: the way back is clean, and it restores version, grants, policies, constraints and roles.
    down = stack.migrate("downgrade", S02_HEAD)
    assert down.returncode == 0, down.stderr
    assert content(stack) == rows and stack.as_operator(IMAGE) == image
    assert as_monitor(stack.engines["monitor"], "SELECT id FROM goals", tenants[0]) == DENIED
    again = stack.migrate("upgrade", "head")
    assert again.returncode == 0 and content(stack) == rows


def test_a_goal_paused_in_accepted_can_go_back(ready: Stack) -> None:
    """D-55 needs no schema change: the S02 constraints accept the new transition."""
    app, tenant = ready.engines["app"], seed_tenant(ready.engines["owner"])
    goal, _ = add_goal(ready, tenant)
    with tenant_transaction(app, tenant) as c:
        c.execute(text("UPDATE goals SET status = 'paused', interrupted_status = 'accepted', row_version = 2 WHERE id = :g"), {"g": goal})
    back = (
        "UPDATE goals SET status = interrupted_status, interrupted_status = NULL, row_version = 3, status_entered_at = now()"
        " WHERE id = :g AND status = 'paused' AND interrupted_status = 'accepted'"
    )
    assert sqlstate(app, back, {"g": goal}, tenant) == "rowcount=1"


@pytest.mark.parametrize(
    ("event_type", "payload", "guard"),
    [
        (None, "", "m0004_down_no_operation"),
        ("goal.planning_started", '{"from_status": "accepted", "to_status": "planning"}', "m0004_down_no_new_event"),
        ("goal.failed", '{"from_status": "planning", "to_status": "failed"}', "m0004_down_no_new_event"),
        ("goal.resumed", '{"from_status": "paused", "to_status": "accepted"}', "m0004_down_no_resume_to_accepted"),
        ("goal.resumed", '{"from_status": "paused", "to_status": "planning"}', None),
    ],
)
def test_downgrade_refuses_while_s03_facts_exist(ready: Stack, event_type: str | None, payload: str, guard: str | None) -> None:
    tenant = seed_tenant(ready.engines["owner"])
    goal, _ = add_goal(ready, tenant)
    with tenant_transaction(ready.engines["app"], tenant) as c:
        if event_type is None:
            c.execute(text(INSERT_OPERATION), operation(tenant, goal))
        else:
            row = event_row(tenant, goal, event_type=event_type, aggregate_version=2)
            c.execute(INSERT_LEDGER, row | {"payload": payload})
    before = ready.as_operator(IMAGE)
    down = ready.migrate("downgrade", S02_HEAD)
    if guard is None:
        assert down.returncode == 0 and ready.version() == S02_HEAD, down.stderr
        return
    assert down.returncode != 0 and guard in down.stderr
    assert ready.as_operator(IMAGE) == before and ready.version() == HEAD
