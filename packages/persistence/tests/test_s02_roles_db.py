"""Migration 0003, the operator steps and the two new roles, on a THROWAWAY PostgreSQL stack.

Why an own stack: the purge grant and the roles need the operator (a superuser, §5.1(4)), some
tests change policies or leave rows that block a downgrade, and the developer and gate databases
must not see any of that. The stack is the repository's compose file plus the gate override (same
pinned image, data on tmpfs), its own project name, a free loopback port and random passwords.
It is removed at the end. The tests never open a superuser session: the operator scripts do, over
the container's Unix socket. Mutations run as the owner role.

Mechanics only; the S02-SEC rows are QA's (D-07). Docker is required; without it the module FAILS.
"""

from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from conftest import (
    INSERT_GOAL,
    INSERT_GOAL_REQUEST,
    INSERT_LEDGER,
    INSERT_OUTBOX,
    event_row,
    goal_request_row,
    goal_row,
    run_migrate,
    seed_tenant,
)
from sqlalchemy import Connection, Engine, create_engine, exc, pool, text

from revenueos_persistence import assert_db_role_safe, rls_catalog_problems, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_persistence.held_events import held_events
from revenueos_persistence.role_catalog import (
    PURGE_ROLE,
    RECEIPT_CONSTRAINTS,
    RELAY_ROLE,
    catalog_differences,
    role_differences,
)

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
OPERATOR = LOCAL / "s02-operator.sh"
INSPECTOR = REPO / "tests" / "fixtures" / "create_inspector_role.sh"
HEAD, S01_HEAD = "0003_s02_events", "0002_paused_budget"
ROLES = {
    "owner": "revenueos_owner",
    "app": "revenueos_app",
    "relay": RELAY_ROLE,
    "purge": PURGE_ROLE,
    "inspector": "revenueos_qa_inspector",
}


# Role -> variable that carries its password. Every value is generated in ``Stack.__init__``.
PASSWORD_VARS = {
    "bootstrap": "POSTGRES_SUPERUSER_PASSWORD",
    "owner": "REVENUEOS_OWNER_PASSWORD",
    "app": "REVENUEOS_APP_PASSWORD",
    "relay": "REVENUEOS_RELAY_PASSWORD",
    "purge": "REVENUEOS_PURGE_PASSWORD",
    "inspector": "REVENUEOS_INSPECTOR_PASSWORD",
}


def clean_env() -> dict[str, str]:
    """The caller's environment without this project's settings: under ``run-with-env.sh`` they name
    another stack, and compose prefers the environment to its env file."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}


class Stack:
    def __init__(self, work: Path) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = int(s.getsockname()[1])
        self.project = f"revenueos-s02test-{uuid.uuid4().hex[:10]}"
        self.pw = {name: secrets.token_hex(16) for name in PASSWORD_VARS}
        self.env_file = work / "stack.env"
        lines = {
            "REVENUEOS_ENV": "local",
            "POSTGRES_HOST_PORT": "1",
            "REVENUEOS_GATE_PG_PORT": str(self.port),
            "POSTGRES_SUPERUSER": "s02test_bootstrap",
            "REVENUEOS_OWNER_USER": ROLES["owner"],
            "REVENUEOS_APP_USER": ROLES["app"],
            "REVENUEOS_DB": "revenueos",
            "REVENUEOS_TEST_DB": "revenueos_test",
        }
        lines |= self.passwords("bootstrap", "owner", "app")
        self.env_file.touch(mode=0o600)
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in lines.items()))
        self.engines = {
            name: create_engine(to_sqlalchemy_url(self.dsn(name)), poolclass=pool.NullPool) for name in ROLES
        }

    def passwords(self, *names: str) -> dict[str, str]:
        return {PASSWORD_VARS[name]: self.pw[name] for name in names}

    def dsn(self, name: str) -> str:
        return f"postgresql://{ROLES[name]}:{self.pw[name]}@127.0.0.1:{self.port}/revenueos_test"

    def compose(self, *args: str) -> subprocess.CompletedProcess[str]:
        files = ["-f", str(LOCAL / "docker-compose.yml"), "-f", str(LOCAL / "docker-compose.gate.yml")]
        return subprocess.run(
            ["docker", "compose", "-p", self.project, *files, "--env-file", str(self.env_file), *args],
            env=clean_env(), capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip

    def script(self, path: Path, *args: str, **overrides: str | None) -> subprocess.CompletedProcess[str]:
        env = clean_env()
        values: dict[str, str | None] = {
            "REVENUEOS_ENV": "test",
            "COMPOSE_PROJECT_NAME": self.project,
            "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"),
            "REVENUEOS_COMPOSE_ENV_FILE": str(self.env_file),
            "REVENUEOS_DB": "revenueos",
            "REVENUEOS_TEST_DB": "revenueos_test",
            "REVENUEOS_OPERATOR_DB": "revenueos_test",
            **self.passwords("relay", "purge", "inspector"),
        }
        env |= {k: v for k, v in (values | overrides).items() if v is not None}
        return subprocess.run(
            [str(path), *args], env=env, capture_output=True, text=True, timeout=120, check=False
        )

    def operator(self, step: str, **overrides: str | None) -> subprocess.CompletedProcess[str]:
        r = self.script(OPERATOR, step, **overrides)
        assert not any(p in r.stdout + r.stderr for p in self.pw.values()), "a password was printed"
        return r

    def as_operator(self, sql: str) -> str:
        """SQL as the bootstrap superuser inside the container, over the Unix socket, in one transaction."""
        psql = 'exec psql -X -q -A -t -v ON_ERROR_STOP=1 -1 -U "$POSTGRES_USER" -d revenueos_test -c "$1"'
        r = self.compose("exec", "-T", "postgres", "bash", "-c", psql, "_", sql)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def migrate(self, *args: str) -> subprocess.CompletedProcess[str]:
        return run_migrate(*args, dsn=self.dsn("owner"))

    def version(self) -> str:
        with self.engines["owner"].connect() as c:
            return str(c.execute(text("SELECT version_num FROM alembic_version")).scalar_one())

    def reset(self, revision: str) -> None:
        """Blank database at ``revision``: the owner drops its own tables (a downgrade may refuse)."""
        with self.engines["owner"].begin() as c:
            for table in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all():
                c.execute(text(f'DROP TABLE "{table}" CASCADE'))
        up = self.migrate("upgrade", revision)
        assert up.returncode == 0, up.stderr

    def ready(self) -> None:
        """Blank database at head, step B done, inspector provisioned."""
        self.reset("head")
        for r in (self.operator("after-migration"), self.script(INSPECTOR)):
            assert r.returncode == 0, r.stderr


@pytest.fixture(scope="module")
def bare_stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    """A cluster without the two S02 roles."""
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway S02 stack")
    stack = Stack(tmp_path_factory.mktemp("s02stack", numbered=True))
    try:
        up = stack.compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres")
        assert up.returncode == 0, up.stderr[-600:]
        yield stack
    finally:
        for engine in stack.engines.values():
            engine.dispose()
        stack.compose("down", "--remove-orphans")
        stack.env_file.unlink(missing_ok=True)


@pytest.fixture(scope="module")
def stack(bare_stack: Stack) -> Stack:
    with bare_stack.engines["owner"].connect() as c:
        exists = c.execute(text("SELECT count(*) FROM pg_roles WHERE rolname = 'revenueos_relay'")).scalar()
    if not exists:
        r = bare_stack.operator("before-migration")
        assert r.returncode == 0, r.stderr
    return bare_stack


@pytest.fixture
def ready(stack: Stack) -> Stack:
    stack.ready()
    return stack


# ---- helpers -------------------------------------------------------------------------------


def sqlstate(engine: Engine, sql: str, params: dict[str, Any] | None = None, tenant: uuid.UUID | None = None) -> str:
    """Run one statement, roll back, return ``rowcount=N`` or the SQLSTATE."""
    with engine.connect() as c:
        try:
            if tenant is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
            return f"rowcount={c.execute(text(sql), params or {}).rowcount}"
        except exc.DBAPIError as e:
            assert isinstance(e.orig, psycopg.Error)
            return str(e.orig.sqlstate)
        finally:
            c.rollback()


def add_goal(stack: Stack, tenant: uuid.UUID, *, ledger: bool = True, **event: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """One goal with its key and its goal.created event, as the app role. Returns (goal, event)."""
    goal = goal_row(tenant)
    ev = event_row(tenant, goal["id"], **event)
    with tenant_transaction(stack.engines["app"], tenant) as c:
        c.execute(INSERT_GOAL_REQUEST, goal_request_row(tenant, goal["id"]))
        c.execute(INSERT_GOAL, goal)
        if ledger:
            c.execute(INSERT_LEDGER, ev)
        c.execute(INSERT_OUTBOX, ev)
    return goal["id"], ev["id"]


def add_inbox(c: Connection, tenant: uuid.UUID, event: uuid.UUID) -> None:
    c.execute(
        text("INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES (:t, 'delivery_probe', :e, 'applied')"),
        {"t": tenant, "e": event},
    )


PUBLISH = "UPDATE outbox_events SET published_at = now(), delivered_by = :by WHERE id = :e"
QUARANTINE = "UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected' WHERE id = :e"


# ---- operator step A and the order of the steps ----------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"REVENUEOS_RELAY_PASSWORD": None}, "REVENUEOS_RELAY_PASSWORD is not set"),
        ({"REVENUEOS_PURGE_PASSWORD": ""}, "REVENUEOS_PURGE_PASSWORD is not set"),
        ({"REVENUEOS_PURGE_PASSWORD": "short"}, "REVENUEOS_PURGE_PASSWORD must match"),
        ({"REVENUEOS_ENV": "staging"}, "local and test only"),
        ({"REVENUEOS_ENV": None}, "local and test only"),
        ({"COMPOSE_PROJECT_NAME": None}, "COMPOSE_PROJECT_NAME is not set"),
    ],
)
def test_step_a_refuses_before_connecting(bare_stack: Stack, overrides: dict[str, str | None], reason: str) -> None:
    r = bare_stack.operator("before-migration", **overrides)
    assert r.returncode == 2 and reason in r.stderr


def test_order_of_the_steps_on_a_blank_cluster(bare_stack: Stack) -> None:
    """No roles: nothing migrates. Step B before 0003: refused. A, 0003, B: the reviewed catalog."""
    s = bare_stack
    r = s.migrate("upgrade", "head")
    assert r.returncode == 2 and "target_role_missing" in r.stderr
    for _ in range(2):  # safe to repeat
        assert s.operator("before-migration").returncode == 0
    assert s.operator("after-migration").returncode == 1  # blank database
    s.reset(S01_HEAD)
    early = s.operator("after-migration")
    assert early.returncode == 1 and "the two purge policies are missing or differ" in early.stderr
    s.reset("head")
    with s.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=False) == []
        assert catalog_differences(c, purge_granted=True) == ["missing grant: revenueos_purge goal_requests * DELETE"]
    assert s.operator("after-migration").returncode == 0
    assert s.operator("before-migration").returncode == 0  # step A again changes nothing here
    with s.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=True) == []


def test_step_a_sends_no_password_to_the_server(stack: Stack) -> None:
    """SR-95: with every statement logged, the log holds verifiers and no password; both logins work."""
    superuser = ["exec", "-T", "postgres", "bash", "-c",
                 'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "$1" -c "SELECT pg_reload_conf()"', "_"]  # fmt: skip
    assert stack.compose(*superuser, "ALTER SYSTEM SET log_statement = 'all'").returncode == 0
    try:
        time.sleep(0.5)  # the reload is asynchronous
        assert stack.operator("before-migration").returncode == 0
    finally:
        assert stack.compose(*superuser, "ALTER SYSTEM RESET log_statement").returncode == 0
    logs = stack.compose("logs", "--no-color", "postgres")
    log = logs.stdout + logs.stderr
    for role in ("relay", "purge"):
        assert f"ALTER ROLE {ROLES[role]} WITH LOGIN PASSWORD 'SCRAM-SHA-256$" in log  # the statement was logged
        with stack.engines[role].connect() as c:
            assert c.execute(text("SELECT current_user")).scalar() == ROLES[role]
    assert not any(p in log for p in stack.pw.values())


# ---- S02-T15: a role that is a member of another role gets no rights ------------------------------

BOOTSTRAP = "s02test_bootstrap"  # the superuser of this stack; the inspector is its BYPASSRLS role
MIDDLE = ("s02test_mid1", "s02test_mid2")
NO_OPTIONS = " WITH INHERIT FALSE, SET FALSE"
OWNER, SUPER, BYPASS = "member_of_migration_role", "member_of_superuser", "member_of_bypassrls"
MEMBERSHIPS = {
    "owner": (ROLES["owner"], 1, "", {OWNER}),
    "owner, no inherit": (ROLES["owner"], 1, " WITH INHERIT FALSE", {OWNER}),
    "owner, no option at all": (ROLES["owner"], 1, NO_OPTIONS, {OWNER}),
    "owner, three steps": (ROLES["owner"], 3, "", {OWNER}),
    "owner, three steps, no option": (ROLES["owner"], 3, NO_OPTIONS, {OWNER}),
    "superuser": (BOOTSTRAP, 1, NO_OPTIONS, {SUPER, BYPASS}),
    "superuser, three steps": (BOOTSTRAP, 3, "", {SUPER, BYPASS}),
    "bypassrls": (ROLES["inspector"], 1, "", {BYPASS}),
    "bypassrls, three steps": (ROLES["inspector"], 3, NO_OPTIONS, {BYPASS}),
    "harmless": (MIDDLE[0], 1, "", set()),
}
_IMAGE = """
    SELECT (SELECT version_num FROM alembic_version),
           (SELECT md5(string_agg(concat_ws('|', c.relname, c.relkind, c.relacl), ',' ORDER BY c.oid))
              FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace),
           (SELECT md5(string_agg(concat_ws('|', a.attrelid, a.attname, a.attacl), ',' ORDER BY a.attrelid, a.attnum))
              FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid WHERE c.relnamespace = 'public'::regnamespace),
           (SELECT md5(string_agg(p::text, ',' ORDER BY policyname)) FROM pg_policies p),
           (SELECT md5(string_agg(concat_ws('|', oid, conname), ',' ORDER BY oid)) FROM pg_constraint),
           (SELECT md5(string_agg(m::text, ',' ORDER BY oid)) FROM pg_auth_members m),
           (SELECT md5(string_agg(r::text, ',' ORDER BY rolname)) FROM pg_roles r)
"""


@contextmanager
def membership(stack: Stack, role: str, target: str, steps: int, options: str) -> Iterator[None]:
    chain = [role, *MIDDLE[: steps - 1], target]
    pairs = list(zip(chain, chain[1:], strict=False))
    stack.as_operator("".join(f"GRANT {upper} TO {lower}{options};" for lower, upper in pairs))
    try:
        yield
    finally:
        stack.as_operator("".join(f"REVOKE {upper} FROM {lower};" for lower, upper in pairs))


@pytest.fixture(scope="module")
def with_middle_roles(stack: Stack) -> Iterator[Stack]:
    stack.as_operator("".join(f"CREATE ROLE {name} NOLOGIN;" for name in MIDDLE))
    yield stack
    stack.as_operator("".join(f"DROP ROLE {name};" for name in MIDDLE))


@pytest.fixture(scope="module")
def at_0002(with_middle_roles: Stack) -> Stack:
    with_middle_roles.reset(S01_HEAD)
    r = with_middle_roles.script(INSPECTOR)
    assert r.returncode == 0, r.stderr
    return with_middle_roles


@pytest.mark.parametrize("role", ["app", "relay", "purge"])
@pytest.mark.parametrize("case", MEMBERSHIPS)
def test_migration_refuses_a_target_role_with_a_membership(at_0002: Stack, role: str, case: str) -> None:
    target, steps, options, reasons = MEMBERSHIPS[case]
    with membership(at_0002, ROLES[role], target, steps, options):
        before = at_0002.as_operator(_IMAGE)
        r = at_0002.migrate("upgrade", "head")
        after = at_0002.as_operator(_IMAGE)
    assert r.returncode == 2, r.stderr[-400:]
    assert r.stderr.startswith("migrate_refused:db_role")
    assert f"'{ROLES[role]}' refused: " in r.stderr
    named = set(r.stderr.split("refused: ", 1)[1].split("\n")[0].replace(",", " ").split())
    assert named == reasons | {"role_membership"}
    assert after == before


# S02-T16: what the start check of the role refuses, and a member of the role. {r} is the role.
TARGET_FAULTS = {
    "replication": ("ALTER ROLE {r} REPLICATION", "ALTER ROLE {r} NOREPLICATION", {"replication"}),
    "createrole": ("ALTER ROLE {r} CREATEROLE", "ALTER ROLE {r} NOCREATEROLE", {"createrole"}),
    "createdb": ("ALTER ROLE {r} CREATEDB", "ALTER ROLE {r} NOCREATEDB", {"createdb"}),
    "tenant table": ("ALTER TABLE goals OWNER TO {r}", "ALTER TABLE goals OWNER TO revenueos_owner",
                     {"owns_tenant_table", "owns_relations"}),
    "schema": ("CREATE SCHEMA s02test AUTHORIZATION {r}", "DROP SCHEMA s02test", {"owns_schemas"}),
    "database": ("ALTER DATABASE revenueos OWNER TO {r}", "ALTER DATABASE revenueos OWNER TO revenueos_owner",
                 {"owns_databases"}),
    "member": (f"GRANT {{r}} TO {MIDDLE[0]}{NO_OPTIONS}", f"REVOKE {{r}} FROM {MIDDLE[0]}", {"has_members"}),
}


@pytest.mark.parametrize("role", ["app", "relay", "purge"])
@pytest.mark.parametrize("fault", TARGET_FAULTS)
def test_migration_refuses_what_the_start_check_refuses(at_0002: Stack, role: str, fault: str) -> None:
    give, take, reasons = TARGET_FAULTS[fault]
    at_0002.as_operator(give.format(r=ROLES[role]))
    try:
        before = at_0002.as_operator(_IMAGE)
        r = at_0002.migrate("upgrade", "head")
        after = at_0002.as_operator(_IMAGE)
    finally:
        at_0002.as_operator(take.format(r=ROLES[role]))
    assert r.returncode == 2, r.stderr[-400:]
    assert f"'{ROLES[role]}' refused: " in r.stderr
    assert set(r.stderr.split("refused: ", 1)[1].split("\n")[0].replace(",", " ").split()) == reasons
    assert after == before


def test_migration_goes_on_once_the_membership_is_gone(at_0002: Stack) -> None:
    up = at_0002.migrate("upgrade", "head")
    assert up.returncode == 0, up.stderr


def test_step_a_takes_away_a_membership_that_another_role_gave(with_middle_roles: Stack) -> None:
    """A plain REVOKE by the superuser leaves it and only warns."""
    s, group = with_middle_roles, MIDDLE[0]
    s.as_operator(f"GRANT {group} TO {ROLES['owner']} WITH ADMIN OPTION")
    try:
        with s.engines["owner"].begin() as c:
            c.execute(text(f"GRANT {group} TO {RELAY_ROLE}, {PURGE_ROLE}"))
        count = f"SELECT count(*) FROM pg_auth_members WHERE member IN ('{RELAY_ROLE}'::regrole, '{PURGE_ROLE}'::regrole)"
        assert s.as_operator(count).strip() == "2"
        assert s.operator("before-migration").returncode == 0
        assert s.as_operator(count).strip() == "0"
    finally:
        s.as_operator(f"REVOKE {group} FROM {ROLES['owner']} CASCADE")


def grants_of(stack: Stack, *names: str) -> set[str]:
    """Every membership that names one of these roles, as 'group > member by grantor'."""
    rows = stack.as_operator("SELECT roleid::regrole || ' > ' || member::regrole || ' by ' || grantor::regrole FROM pg_auth_members")
    return {row for row in rows.splitlines() if any(name in row for name in names)}


def test_step_a_names_the_grant_to_remove_by_hand(with_middle_roles: Stack) -> None:
    """The relay role passed a membership on, and the next role did too. The statements in the message, run in
    their order, let step A pass."""
    s, (group, second) = with_middle_roles, MIDDLE
    s.as_operator(
        f"GRANT {group} TO {RELAY_ROLE} WITH ADMIN OPTION; GRANT {group} TO {second} WITH ADMIN OPTION GRANTED BY {RELAY_ROLE};"
        f"GRANT {group} TO {ROLES['app']} GRANTED BY {second}; ALTER ROLE {RELAY_ROLE} CONNECTION LIMIT 7;"
    )
    try:
        before = s.as_operator(_IMAGE)
        r = s.operator("before-migration")
        assert r.returncode == 1 and s.as_operator(_IMAGE) == before
        assert "has passed a membership on to another role" in r.stderr and "by hand" in r.stderr
        statements = [line.strip() for line in r.stderr.splitlines() if line.startswith("  REVOKE ")]
        assert statements == [
            f"REVOKE {group} FROM {ROLES['app']} GRANTED BY {second};",
            f"REVOKE {group} FROM {second} GRANTED BY {RELAY_ROLE};",
        ]
        s.as_operator(" ".join(statements))
        again = s.operator("before-migration")
        assert again.returncode == 0, again.stderr
        assert grants_of(s, RELAY_ROLE, group) == set()
    finally:
        s.as_operator(f"REVOKE {group} FROM {RELAY_ROLE} CASCADE")


def test_step_a_removes_nested_grants_of_its_own_two_roles(with_middle_roles: Stack) -> None:
    """Grants that depend on each other, in both directions, but reach no third role's membership."""
    s, (group, member) = with_middle_roles, MIDDLE
    s.as_operator(
        f"GRANT {group} TO {RELAY_ROLE} WITH ADMIN OPTION; GRANT {group} TO {PURGE_ROLE} GRANTED BY {RELAY_ROLE};"
        f"GRANT {PURGE_ROLE} TO {member} WITH ADMIN OPTION; GRANT {PURGE_ROLE} TO {ROLES['app']} GRANTED BY {member};"
    )
    assert len(grants_of(s, RELAY_ROLE, PURGE_ROLE)) == 4
    r = s.operator("before-migration")
    assert r.returncode == 0 and "WARNING" not in r.stderr, r.stderr
    assert grants_of(s, RELAY_ROLE, PURGE_ROLE) == set()


# ---- S02-T16 (SR-112): the inspector fixture ------------------------------------------------------


def test_inspector_loses_every_membership(with_middle_roles: Stack) -> None:
    s, (first, second), inspector = with_middle_roles, MIDDLE, ROLES["inspector"]
    s.reset("head")
    assert s.script(INSPECTOR).returncode == 0
    s.as_operator(
        f"GRANT {ROLES['owner']} TO {first} WITH ADMIN OPTION; GRANT {ROLES['owner']} TO {inspector} GRANTED BY {first};"
        f"GRANT {inspector} TO {second} WITH ADMIN OPTION; GRANT {inspector} TO {ROLES['app']} GRANTED BY {second};"
    )
    try:
        assert len(grants_of(s, inspector)) == 3
        r = s.script(INSPECTOR)
        assert r.returncode == 0 and "provisioned" in r.stdout, r.stderr
        assert grants_of(s, inspector) == set()
        assert len(grants_of(s, first)) == 1  # the grant between two other roles is not touched
    finally:
        s.as_operator(f"REVOKE {ROLES['owner']} FROM {first} CASCADE")


def test_inspector_script_fails_when_the_inspector_passed_a_membership_on(with_middle_roles: Stack) -> None:
    s, (group, other), inspector = with_middle_roles, MIDDLE, ROLES["inspector"]
    s.reset("head")
    assert s.script(INSPECTOR).returncode == 0
    s.as_operator(
        f"GRANT {group} TO {inspector} WITH ADMIN OPTION; GRANT {group} TO {other} GRANTED BY {inspector};"
        f"ALTER ROLE {inspector} CONNECTION LIMIT 7 CREATEDB"
    )
    try:
        before = s.as_operator(_IMAGE)
        r = s.script(INSPECTOR)
        assert r.returncode != 0 and "provisioned" not in r.stdout
        assert "dependent privileges exist" in r.stderr
        assert s.as_operator(_IMAGE) == before
    finally:
        s.as_operator(f"REVOKE {group} FROM {inspector} CASCADE; ALTER ROLE {inspector} CONNECTION LIMIT -1 NOCREATEDB")


@pytest.mark.parametrize("script", [INSPECTOR, OPERATOR], ids=["inspector", "step A"])
def test_a_membership_that_survives_the_revoke_is_a_failure(with_middle_roles: Stack, tmp_path: Path, script: Path) -> None:
    """The final count, on a copy of the script whose REVOKE does nothing."""
    s, role = with_middle_roles, ROLES["inspector"] if script == INSPECTOR else RELAY_ROLE
    s.reset("head")
    assert s.script(INSPECTOR).returncode == 0
    source = script.read_text().replace('"$(dirname "${BASH_SOURCE[0]}")/../.."', f'"{REPO}"')
    assert source.count("format('REVOKE %I FROM %I GRANTED BY") == 1
    copy = tmp_path / script.name
    copy.write_text(source.replace("format('REVOKE %I FROM", "format('-- %I FROM"))
    copy.chmod(0o700)
    s.as_operator(f"GRANT {MIDDLE[0]} TO {role}")
    try:
        before = s.as_operator(_IMAGE)
        r = s.script(copy, *(["before-migration"] if script == OPERATOR else []))
        assert r.returncode != 0 and "is still there" in r.stderr
        assert s.as_operator(_IMAGE) == before
    finally:
        s.as_operator(f"REVOKE {MIDDLE[0]} FROM {role}")


@pytest.mark.parametrize("case", ["owner", "owner, three steps, no option", "superuser", "harmless"])
def test_step_b_refuses_a_purge_role_with_a_membership(with_middle_roles: Stack, case: str) -> None:
    s = with_middle_roles
    s.reset("head")
    target, steps, options, _ = MEMBERSHIPS[case]
    with membership(s, PURGE_ROLE, target, steps, options):
        r = s.operator("after-migration")
    assert r.returncode == 1 and "step B refused: revenueos_purge is" in r.stderr
    with s.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=False) == []
    assert s.operator("after-migration").returncode == 0


STEP_B_FAULTS = {
    "superuser": (f"ALTER ROLE {PURGE_ROLE} SUPERUSER", f"ALTER ROLE {PURGE_ROLE} NOSUPERUSER"),
    "bypassrls": (f"ALTER ROLE {PURGE_ROLE} BYPASSRLS", f"ALTER ROLE {PURGE_ROLE} NOBYPASSRLS"),
} | {name: (give.format(r=PURGE_ROLE), take.format(r=PURGE_ROLE)) for name, (give, take, _) in TARGET_FAULTS.items()}


@pytest.mark.parametrize("fault", STEP_B_FAULTS)
def test_step_b_refuses_what_the_migration_refuses(with_middle_roles: Stack, fault: str) -> None:
    s, (give, take) = with_middle_roles, STEP_B_FAULTS[fault]
    s.reset("head")
    s.as_operator(give)
    try:
        before = s.as_operator(_IMAGE)
        r = s.operator("after-migration")
        assert s.as_operator(_IMAGE) == before
    finally:
        s.as_operator(take)
    assert r.returncode == 1 and "step B refused: revenueos_purge is" in r.stderr


# ---- 0003 on a database with S01 rows -----------------------------------------------------------

ENVELOPE = (
    "id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version, occurred_at, "
    "correlation_id, causation_id, actor_type, actor_id, trace_id, payload"
)


def test_upgrade_copies_the_s01_events_of_every_tenant(stack: Stack) -> None:
    stack.reset(S01_HEAD)
    owner = stack.engines["owner"]
    tenants = [seed_tenant(owner), seed_tenant(owner), seed_tenant(owner, status="suspended")]
    events = {t: {add_goal(stack, t, ledger=False)[1] for _ in range(3)} for t in tenants[:2]}
    up = stack.migrate("upgrade", "head")
    assert up.returncode == 0, up.stderr
    for t in tenants[:2]:
        with tenant_transaction(owner, t) as c:
            ledger = c.execute(text(f"SELECT {ENVELOPE} FROM domain_events ORDER BY id")).all()
            assert ledger == c.execute(text(f"SELECT {ENVELOPE} FROM outbox_events ORDER BY id")).all()
            assert {row.id for row in ledger} == events[t]
            queue = c.execute(
                text("SELECT DISTINCT published_at, delivered_by, claim_token, quarantined_at, attempts FROM outbox_events")
            ).all()
            assert queue == [(None, None, None, None, 0)]
            assert c.execute(text("SELECT DISTINCT status, status_entered_at, interrupted_status FROM goals")).all() == [
                ("accepted", None, None)
            ]
    with owner.connect() as c:  # nothing temporary is left, and no policy but the reviewed ones
        assert catalog_differences(c, purge_granted=False) == []
        left = text("SELECT count(*) FROM pg_attribute WHERE attname LIKE 'm0003%' AND NOT attisdropped")
        assert c.execute(left).scalar() == 0
    down = stack.migrate("downgrade", S01_HEAD)  # S01 rows only: allowed, and nothing is lost
    assert down.returncode == 0, down.stderr
    with tenant_transaction(owner, tenants[0]) as c:
        assert set(c.execute(text("SELECT id FROM outbox_events")).scalars()) == events[tenants[0]]


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("UPDATE outbox_events SET published_at = now()", "outbox_events_published_needs_receipt"),
        ("UPDATE goals SET status = 'running'", "goals_status_entered_known"),
    ],
)
def test_upgrade_stops_on_rows_s01_cannot_have_written(stack: Stack, change: str, constraint: str) -> None:
    stack.reset(S01_HEAD)
    owner = stack.engines["owner"]
    tenant = seed_tenant(owner)
    add_goal(stack, tenant, ledger=False)
    with tenant_transaction(owner, tenant) as c:
        c.execute(text(change))
    up = stack.migrate("upgrade", "head")
    assert up.returncode != 0 and constraint in up.stderr
    assert stack.version() == S01_HEAD
    with owner.connect() as c:
        assert c.execute(text("SELECT to_regclass('public.domain_events')")).scalar() is None


# ---- downgrade guards, each alone ---------------------------------------------------------------


@pytest.mark.parametrize("obstacle", ["audit", "inbox", "quarantine", "goal", "command_key"])
def test_downgrade_refuses_while_s02_facts_exist(ready: Stack, obstacle: str) -> None:
    tenant = seed_tenant(ready.engines["owner"])
    goal, event = add_goal(ready, tenant)
    app, guard = ready.engines["app"], ""
    with tenant_transaction(ready.engines["relay" if obstacle == "quarantine" else "app"], tenant) as c:
        if obstacle == "audit":
            c.execute(
                text(
                    "INSERT INTO audit_log (id, tenant_id, request_id, correlation_id, actor_type, actor_id, actor_roles,"
                    " action, outcome, refusal_reason, error_code) VALUES (:i, :t, 'req-1', :i, 'human', 'p-1',"
                    " ARRAY['business_owner'], 'goal.command', 'refused', 'goal_not_found', 'not_found')"
                ),
                {"i": uuid.uuid4(), "t": tenant},
            )
            guard = "m0003_down_audit_empty"
        elif obstacle == "inbox":
            add_inbox(c, tenant, event)
            guard = "m0003_down_inbox_empty"
        elif obstacle == "quarantine":
            c.execute(text(QUARANTINE), {"e": event})
            guard = "m0003_down_no_quarantine"
        elif obstacle == "goal":
            c.execute(text("UPDATE goals SET status = 'cancelled', row_version = 2 WHERE id = :g"), {"g": goal})
            guard = "m0003_down_no_goal_moved"
        else:
            c.execute(INSERT_GOAL_REQUEST, goal_request_row(tenant, goal, response_status=200))
            guard = "goal_requests_response_status_check"
    down = ready.migrate("downgrade", S01_HEAD)
    assert down.returncode != 0 and guard in down.stderr
    assert ready.version() == HEAD
    with app.connect() as c:
        assert catalog_differences(c, purge_granted=True) == []


def test_downgrade_takes_the_purge_right_away_first(ready: Stack) -> None:
    assert ready.migrate("downgrade", S01_HEAD).returncode == 0
    with ready.engines["owner"].connect() as c:
        grants = text(
            "SELECT count(*) FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x JOIN pg_roles r ON r.oid = x.grantee"
            " WHERE r.rolname IN ('revenueos_relay', 'revenueos_purge')"
        )
        assert c.execute(grants).scalar() == 0
        assert rls_catalog_problems(c) == []
    assert sqlstate(ready.engines["purge"], "DELETE FROM goal_requests") == "42501"
    # Put back by hand, without the policies: step A reports it, step B does not add to it.
    with ready.engines["owner"].begin() as c:
        c.execute(text("GRANT DELETE ON goal_requests TO revenueos_purge"))
    a, b = ready.operator("before-migration"), ready.operator("after-migration")
    assert a.returncode == 1 and "holds DELETE without its two policies" in a.stderr
    assert b.returncode == 1 and "missing or differ" in b.stderr


# ---- the pinned catalog can fail (N-16) -----------------------------------------------------------

_RECEIPT_FK = "ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk"


@pytest.mark.parametrize(
    ("mutation", "named"),
    [
        ("GRANT SELECT (payload) ON outbox_events TO revenueos_relay", ["revenueos_relay", "outbox_events", "payload"]),
        ("GRANT SELECT ON goals TO revenueos_relay", ["revenueos_relay", "goals", "SELECT"]),
        ("GRANT UPDATE ON goals TO revenueos_app", ["revenueos_app", "goals", "UPDATE"]),
        ("GRANT SELECT ON goals TO PUBLIC", ["PUBLIC", "goals"]),
        ("DROP POLICY goal_requests_purge_limit ON goal_requests", ["goal_requests_purge_limit"]),
        ("ALTER POLICY outbox_events_relay_limit ON outbox_events USING (true)", ["outbox_events_relay_limit"]),
        ("CREATE POLICY extra ON audit_log FOR SELECT TO revenueos_relay USING (true)", ["audit_log", "extra"]),
        (_RECEIPT_FK, ["outbox_events_receipt_fk"]),
        ("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_published_needs_receipt",
         ["outbox_events_published_needs_receipt"]),
    ],
)  # fmt: skip
def test_catalog_check_names_each_change(stack: Stack, mutation: str, named: list[str]) -> None:
    if stack.version() != HEAD:
        stack.ready()
    with stack.engines["owner"].connect() as c:
        before = catalog_differences(c, purge_granted=True)
        c.execute(text(mutation))
        changed = [d for d in catalog_differences(c, purge_granted=True) if d not in before]
        problems = rls_catalog_problems(c)
        c.rollback()
    assert changed and all(any(word in d for d in changed) for word in named), changed
    if " POLICY " in mutation:
        assert problems, "the RLS check must see a changed policy too"


def test_step_b_refuses_a_changed_policy(ready: Stack) -> None:
    owner = ready.engines["owner"]
    with owner.begin() as c:
        c.execute(text("REVOKE DELETE ON goal_requests FROM revenueos_purge"))
        c.execute(text("ALTER POLICY goal_requests_purge_limit ON goal_requests USING (true)"))
    r = ready.operator("after-migration")
    assert r.returncode == 1 and "missing or differ" in r.stderr
    assert sqlstate(ready.engines["purge"], "DELETE FROM goal_requests") == "42501"


# ---- the roles, as themselves -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["app", "relay", "purge"])
def test_each_role_can_check_itself(ready: Stack, name: str) -> None:
    with ready.engines[name].connect() as c:
        assert_db_role_safe(c, migration_role="revenueos_owner")
        assert role_differences(c, ROLES[name]) == []
    with ready.engines["owner"].begin() as c:
        c.execute(text(f"GRANT SELECT ON tenants TO {RELAY_ROLE}, {PURGE_ROLE}"))
        c.execute(text("GRANT UPDATE ON tenants TO revenueos_app"))
        c.execute(text(_RECEIPT_FK))
    with ready.engines[name].connect() as c:
        found = role_differences(c, ROLES[name])
    assert any("unexpected grant" in d and "tenants" in d for d in found)
    assert any("outbox_events_receipt_fk" in d for d in found) is (name == "relay")
    assert set(RECEIPT_CONSTRAINTS) >= {"outbox_events_receipt_fk"}


def test_relay_reads_delivery_state_only(ready: Stack) -> None:
    relay = ready.engines["relay"]
    a, b = (seed_tenant(ready.engines["owner"]) for _ in range(2))
    (_, event), _ = add_goal(ready, a), add_goal(ready, b)
    assert sqlstate(relay, "SELECT id, tenant_id, aggregate_id, attempts FROM outbox_events") == "rowcount=2"
    for column in ("payload", "event_type", "actor_id", "correlation_id", "trace_id", "*"):
        assert sqlstate(relay, f"SELECT {column} FROM outbox_events") == "42501", column
    for table in ("tenants", "goals", "goal_requests", "domain_events", "consumer_inbox", "audit_log", "alembic_version"):
        assert sqlstate(relay, f"SELECT count(*) FROM {table}", tenant=a) == "42501", table
    for column in ("payload = '{}'", "tenant_id = gen_random_uuid()", "id = gen_random_uuid()"):
        assert sqlstate(relay, f"UPDATE outbox_events SET {column}") == "42501", column
    assert sqlstate(relay, "DELETE FROM outbox_events WHERE id = :e", {"e": event}) == "42501"


def test_published_needs_a_committed_receipt_of_the_same_tenant(ready: Stack) -> None:
    relay, app = ready.engines["relay"], ready.engines["app"]
    a, b = (seed_tenant(ready.engines["owner"]) for _ in range(2))
    (_, ea), (_, eb) = add_goal(ready, a), add_goal(ready, b)
    publish = {"by": "delivery_probe", "e": ea}
    assert sqlstate(relay, "UPDATE outbox_events SET published_at = now() WHERE id = :e", {"e": ea}) == "23514"
    assert sqlstate(relay, "UPDATE outbox_events SET delivered_by = 'delivery_probe' WHERE id = :e", {"e": ea}) == "23514"
    for tenant in (None, a, b):
        assert sqlstate(relay, PUBLISH, publish, tenant) == "23503"
    with tenant_transaction(app, b) as c:
        add_inbox(c, b, eb)
    assert sqlstate(relay, PUBLISH, publish, b) == "23503"  # B's receipt is no receipt for A
    with pytest.raises(exc.IntegrityError), tenant_transaction(app, b) as c:
        add_inbox(c, b, ea)
    with app.connect() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(a)})
        add_inbox(c, a, ea)
        assert sqlstate(relay, PUBLISH, publish) == "23503"  # not committed yet
        c.commit()
    assert sqlstate(relay, PUBLISH, publish | {"by": "other_consumer"}) == "23503"
    assert sqlstate(relay, PUBLISH, publish) == "rowcount=1"
    assert sqlstate(relay, PUBLISH.replace("now()", "now() - interval '1 day'"), publish) == "42501"
    with relay.begin() as c:
        assert c.execute(text(PUBLISH), publish).rowcount == 1
    undo = "UPDATE outbox_events SET published_at = NULL, delivered_by = NULL WHERE id = :e"
    assert sqlstate(relay, undo, {"e": ea}, a) == "rowcount=0"


def test_relay_cannot_release_or_park_an_event(ready: Stack) -> None:
    relay = ready.engines["relay"]
    tenant = seed_tenant(ready.engines["owner"])
    _, event = add_goal(ready, tenant)
    p = {"e": event}
    wait = "UPDATE outbox_events SET next_attempt_at = {} WHERE id = :e"
    claim = "UPDATE outbox_events SET claim_token = gen_random_uuid(), claimed_until = {} WHERE id = :e"
    for sql in (wait, claim):
        assert sqlstate(relay, sql.format("now() + interval '300 seconds'"), p) == "rowcount=1"
        for far in ("'infinity'", "now() + interval '301 seconds'", "now() + interval '100 years'"):
            assert sqlstate(relay, sql.format(far), p) == "42501", (sql, far)
    with relay.begin() as c:
        assert c.execute(text(QUARANTINE), p).rowcount == 1
    release = "UPDATE outbox_events SET quarantined_at = NULL, quarantine_reason = NULL WHERE id = :e"
    for tenant_context in (None, tenant):
        assert sqlstate(relay, release, p, tenant_context) == "rowcount=0"
        assert sqlstate(relay, "UPDATE outbox_events SET attempts = 0 WHERE id = :e", p, tenant_context) == "rowcount=0"
    assert sqlstate(relay, "SELECT id FROM outbox_events WHERE id = :e", p) == "rowcount=1"


def test_app_changes_only_a_transition_of_its_own_tenant(ready: Stack) -> None:
    app = ready.engines["app"]
    a, b = (seed_tenant(ready.engines["owner"]) for _ in range(2))
    goal, event = add_goal(ready, a)
    p = {"g": goal}
    cancel = "UPDATE goals SET status = 'cancelled', row_version = 2, updated_at = now() WHERE id = :g"
    assert sqlstate(app, cancel, p, a) == "rowcount=1"
    assert sqlstate(app, cancel, p, b) == sqlstate(app, cancel, p) == "rowcount=0"
    for column in ("tenant_id = gen_random_uuid()", "original_intent = 'x'", "max_model_spend_minor = 1", "deadline = now()"):
        assert sqlstate(app, f"UPDATE goals SET {column} WHERE id = :g", p, a) == "42501", column
    for status, interrupted in (("paused", "NULL"), ("cancelled", "'running'"), ("paused_budget", "'accepted'"),
                                ("blocked", "'blocked'")):  # fmt: skip
        sql = f"UPDATE goals SET status = '{status}', interrupted_status = {interrupted} WHERE id = :g"
        assert sqlstate(app, sql, p, a) == "23514", status
    assert sqlstate(app, "UPDATE goals SET status = 'paused', interrupted_status = 'accepted' WHERE id = :g", p, a) == (
        "rowcount=1"
    )
    for table in ("outbox_events", "domain_events", "consumer_inbox", "audit_log", "goal_requests"):
        assert sqlstate(app, f"UPDATE {table} SET tenant_id = tenant_id", tenant=a) == "42501", table
        assert sqlstate(app, f"DELETE FROM {table}", tenant=a) == "42501", table
    assert sqlstate(app, "SELECT count(*) FROM audit_log", tenant=a) == "42501"
    with tenant_transaction(app, b) as c:
        assert c.execute(text("SELECT count(*) FROM domain_events WHERE id = :e"), {"e": event}).scalar() == 0


def test_the_ledger_row_comes_first(ready: Stack) -> None:
    """What the S01 API does fails closed on 0003: 23503, nothing stored (D-51, ticket S02-T4)."""
    tenant = seed_tenant(ready.engines["owner"])
    with pytest.raises(exc.IntegrityError) as ei:
        add_goal(ready, tenant, ledger=False)
    assert "outbox_events_in_ledger_fk" in str(ei.value)
    with tenant_transaction(ready.engines["app"], tenant) as c:
        assert c.execute(text("SELECT (SELECT count(*) FROM goals) + (SELECT count(*) FROM goal_requests)")).scalar() == 0
    goal, _ = add_goal(ready, tenant)
    with pytest.raises(exc.IntegrityError) as ei, tenant_transaction(ready.engines["app"], tenant) as c:
        c.execute(INSERT_LEDGER, event_row(tenant, goal))  # the same goal and version again
    assert "domain_events_aggregate_version_key" in str(ei.value)


def test_purge_deletes_expired_keys_only(ready: Stack) -> None:
    purge, owner = ready.engines["purge"], ready.engines["owner"]
    tenant = seed_tenant(owner)
    goal, _ = add_goal(ready, tenant)
    old = goal_request_row(tenant, goal)
    aged = str(INSERT_GOAL_REQUEST).replace("response_summary)", "response_summary, created_at, expires_at)").replace(
        "AS jsonb))", "AS jsonb), now() - interval '7 days 1 second', now() - interval '1 second')"
    )
    with tenant_transaction(ready.engines["app"], tenant) as c:
        c.execute(text(aged), old)
    assert sqlstate(purge, "DELETE FROM goal_requests") == "rowcount=1"
    assert sqlstate(purge, "DELETE FROM goal_requests", tenant=tenant) == "rowcount=1"
    assert sqlstate(purge, "SELECT id FROM goal_requests") == "42501"
    assert sqlstate(purge, "DELETE FROM goal_requests RETURNING id") == "42501"
    for table in ("goals", "outbox_events", "domain_events", "consumer_inbox", "audit_log", "tenants"):
        assert sqlstate(purge, f"DELETE FROM {table}", tenant=tenant) == "42501", table
    with purge.begin() as c:
        c.execute(text("DELETE FROM goal_requests"))
    with tenant_transaction(owner, tenant) as c:
        keys = c.execute(text("SELECT id FROM goal_requests")).scalars().all()
    assert len(keys) == 1 and old["id"] not in keys


# ---- held events (SR-85) ------------------------------------------------------------------------------


def test_operator_and_inspector_find_the_same_held_events(ready: Stack) -> None:
    owner, inspector = ready.engines["owner"], ready.engines["inspector"]
    a, b = (seed_tenant(owner) for _ in range(2))
    clean = ready.operator("check-events")
    assert clean.returncode == 0 and "check-events: 0 finding(s)" in clean.stdout
    now = datetime.now(UTC)
    add_goal(ready, a, occurred_at=now - timedelta(minutes=50))  # retries may last 48 minutes
    _, late = add_goal(ready, a, occurred_at=now - timedelta(minutes=61))
    _, stopped = add_goal(ready, b)
    _, hidden = add_goal(ready, b)
    with ready.engines["relay"].begin() as c:
        c.execute(text(QUARANTINE), {"e": stopped})
    with owner.begin() as c:  # only the owner can suppress an event: it removes both constraints
        for name in RECEIPT_CONSTRAINTS:
            c.execute(text(f"ALTER TABLE outbox_events DROP CONSTRAINT {name}"))
    with ready.engines["relay"].begin() as c:
        c.execute(text("UPDATE outbox_events SET published_at = now() WHERE id = :e"), {"e": hidden})
    want = {(late, a, "waiting_too_long"), (stopped, b, "quarantined"), (hidden, b, "published_without_inbox_row")}
    with inspector.connect() as c:
        assert {(h.event_id, h.tenant_id, h.finding) for h in held_events(c)} == want
    r = ready.operator("check-events")
    assert r.returncode == 3
    lines = [line for line in r.stdout.splitlines() if line.startswith("HELD EVENT ")]
    assert len(lines) == 3 and "check-events: 3 finding(s)" in r.stdout
    for event, tenant, finding in want:
        assert any(line.startswith(f"HELD EVENT {finding} event_id={event} tenant_id={tenant} ") for line in lines)


@pytest.mark.parametrize("limit", ["2879", "0", "-1", "abc", "3600; DROP TABLE goals"])
def test_event_check_refuses_a_limit_shorter_than_the_retries(stack: Stack, limit: str) -> None:
    r = stack.operator("check-events", REVENUEOS_HELD_EVENT_LIMIT_SECONDS=limit)
    assert r.returncode == 2 and "at least 2880" in r.stderr


def test_event_check_that_cannot_run_is_not_clean(stack: Stack) -> None:
    r = stack.operator("check-events", REVENUEOS_OPERATOR_DB="no_such_database")
    assert r.returncode == 1 and "NOT a clean result" in r.stderr
