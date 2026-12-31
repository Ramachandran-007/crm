"""A throwaway PostgreSQL stack for the persistence tests that need an operator (a superuser).

The stack is the repository's compose file plus the gate override (same pinned image, data on
tmpfs), its own project name, a free loopback port and random passwords. The tests never open a
superuser session: the operator scripts do, over the container's Unix socket.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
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
)
from sqlalchemy import Connection, Engine, create_engine, exc, pool, text

from revenueos_persistence import tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_persistence.role_catalog import AGENT_ROLE, MONITOR_ROLE, PURGE_ROLE, RELAY_ROLE

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
sys.path.append(str(LOCAL))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)
OPERATOR = LOCAL / "s02-operator.sh"
S03_OPERATOR = LOCAL / "s03-operator.sh"
S04_OPERATOR = LOCAL / "s04-operator.sh"
INSPECTOR = REPO / "tests" / "fixtures" / "create_inspector_role.sh"
HEAD, S03_HEAD, S02_HEAD, S01_HEAD = "0005", "0004", "0003_s02_events", "0002_paused_budget"
ROLES = {
    "owner": "revenueos_owner",
    "app": "revenueos_app",
    "relay": RELAY_ROLE,
    "purge": PURGE_ROLE,
    "monitor": MONITOR_ROLE,
    "agent": AGENT_ROLE,
    "inspector": "revenueos_qa_inspector",
}


# Role -> variable that carries its password. Every value is generated in ``Stack.__init__``.
PASSWORD_VARS = {
    "bootstrap": "POSTGRES_SUPERUSER_PASSWORD",
    "owner": "REVENUEOS_OWNER_PASSWORD",
    "app": "REVENUEOS_APP_PASSWORD",
    "relay": "REVENUEOS_RELAY_PASSWORD",
    "purge": "REVENUEOS_PURGE_PASSWORD",
    "monitor": "REVENUEOS_MONITOR_PASSWORD",
    "agent": "REVENUEOS_AGENT_PASSWORD",
    "inspector": "REVENUEOS_INSPECTOR_PASSWORD",
}


def clean_env() -> dict[str, str]:
    """The caller's environment without this project's settings: under ``run-with-env.sh`` they name
    another stack, and compose prefers the environment to its env file."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}


class Stack:
    def __init__(self, work: Path) -> None:
        self.port = free_test_ports(1)[0]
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
            **self.passwords("relay", "purge", "monitor", "agent", "inspector"),
        }
        env |= {k: v for k, v in (values | overrides).items() if v is not None}
        return subprocess.run(
            [str(path), *args], env=env, capture_output=True, text=True, timeout=120, check=False
        )

    def operator(self, step: str, script: Path = OPERATOR, **overrides: str | None) -> subprocess.CompletedProcess[str]:
        r = self.script(script, step, **overrides)
        assert not any(p in r.stdout + r.stderr for p in self.pw.values()), "a password was printed"
        return r

    def s03(self, step: str, **overrides: str | None) -> subprocess.CompletedProcess[str]:
        return self.operator(step, S03_OPERATOR, **overrides)

    def s04(self, step: str, **overrides: str | None) -> subprocess.CompletedProcess[str]:
        return self.operator(step, S04_OPERATOR, **overrides)

    def as_operator(self, sql: str, database: str = "revenueos_test") -> str:
        """SQL as the bootstrap superuser inside the container, over the Unix socket, in one transaction."""
        psql = 'exec psql -X -q -A -t -v ON_ERROR_STOP=1 -1 -U "$POSTGRES_USER" -d "$2" -c "$1"'
        r = self.compose("exec", "-T", "postgres", "bash", "-c", psql, "_", sql, database)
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
        """Blank database at head, S02 step B done, inspector provisioned."""
        self.reset("head")
        for r in (self.operator("after-migration"), self.script(INSPECTOR)):
            assert r.returncode == 0, r.stderr

def new_stack(work: Path) -> Iterator[Stack]:
    """A running cluster without the relay, purge, monitor and agent roles; removed at the end."""
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway stack")
    stack = Stack(work)
    try:
        up = stack.compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres")
        assert up.returncode == 0, up.stderr[-600:]
        yield stack
    finally:
        for engine in stack.engines.values():
            engine.dispose()
        stack.compose("down", "--remove-orphans")
        stack.env_file.unlink(missing_ok=True)


def add_roles(stack: Stack) -> Stack:
    """The three operator steps that come before the migration."""
    for r in (stack.operator("before-migration"), stack.s03("before-migration"), stack.s04("before-migration")):
        assert r.returncode == 0, r.stderr
    return stack


# Version, grants, policies, constraints, memberships and roles: two equal images mean "nothing changed".
IMAGE = """
    SELECT (SELECT version_num FROM alembic_version),
           (SELECT md5(string_agg(concat_ws('|', c.relname, c.relkind, c.relacl), ',' ORDER BY c.oid))
              FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace),
           (SELECT md5(string_agg(concat_ws('|', a.attrelid, a.attname, a.attacl), ',' ORDER BY a.attrelid, a.attnum))
              FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
             WHERE c.relnamespace = 'public'::regnamespace AND NOT a.attisdropped),
           (SELECT md5(string_agg(p::text, ',' ORDER BY policyname)) FROM pg_policies p),
           (SELECT md5(string_agg(concat_ws('|', conrelid::regclass, conname, pg_get_constraintdef(oid)), ','
                                  ORDER BY conrelid::regclass::text, conname, oid)) FROM pg_constraint),
           (SELECT md5(string_agg(m::text, ',' ORDER BY oid)) FROM pg_auth_members m),
           (SELECT md5(string_agg(r::text, ',' ORDER BY rolname)) FROM pg_roles r)
"""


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


# ---- a wrong role, for the operator steps of S03 and S04 ---------------------------------------

Fault = tuple[str, str, str, str]  # make it wrong, undo, what the operator step must say, what the migration must say


def role_faults(role: str, group: str, *, limit: int, setting: tuple[str, str]) -> dict[str, Fault]:
    """Each way in which ``role`` can differ. ``setting``: a wrong setting and the reviewed one."""
    m, wrong, right = role, *setting
    return {
        "superuser": (f"ALTER ROLE {m} SUPERUSER", f"ALTER ROLE {m} NOSUPERUSER", "is a superuser", "target_superuser"),
        "bypassrls": (f"ALTER ROLE {m} BYPASSRLS", f"ALTER ROLE {m} NOBYPASSRLS", "has bypassrls", "target_bypassrls"),
        "createrole": (f"ALTER ROLE {m} CREATEROLE", f"ALTER ROLE {m} NOCREATEROLE", "has createrole", "createrole"),
        "createdb": (f"ALTER ROLE {m} CREATEDB", f"ALTER ROLE {m} NOCREATEDB", "has createdb", "createdb"),
        "replication": (f"ALTER ROLE {m} REPLICATION", f"ALTER ROLE {m} NOREPLICATION", "has replication", "replication"),
        "inherit": (f"ALTER ROLE {m} INHERIT", f"ALTER ROLE {m} NOINHERIT", "has inherit", "inherit is True"),
        "no login": (f"ALTER ROLE {m} NOLOGIN", f"ALTER ROLE {m} LOGIN", "cannot log in", "login is False"),
        "one connection more": (f"ALTER ROLE {m} CONNECTION LIMIT {limit + 1}", f"ALTER ROLE {m} CONNECTION LIMIT {limit}",
                                f"connection limit {limit + 1}, not {limit}", f"connection_limit is {limit + 1}"),
        "no limit": (f"ALTER ROLE {m} CONNECTION LIMIT -1", f"ALTER ROLE {m} CONNECTION LIMIT {limit}",
                     f"connection limit -1, not {limit}", "connection_limit is -1"),
        "setting": (f"ALTER ROLE {m} SET {wrong}", f"ALTER ROLE {m} SET {right}", "other settings", "settings are"),
        "member of a role": (f"GRANT {group} TO {m} WITH INHERIT FALSE, SET FALSE", f"REVOKE {group} FROM {m}",
                             f"is a member of {group}", "role_membership"),
        "member of the owner": (f"GRANT revenueos_owner TO {m}", f"REVOKE revenueos_owner FROM {m}",
                                "is a member of revenueos_owner", "member_of_migration_role"),
        "has a member": (f"GRANT {m} TO {group} WITH INHERIT FALSE, SET FALSE", f"REVOKE {m} FROM {group}",
                         f"has the member {group}", "has_members"),
        "admin held by a third role": (f"GRANT {m} TO {group} WITH ADMIN OPTION, INHERIT FALSE, SET FALSE",
                                       f"REVOKE {m} FROM {group}", f"has the member {group}", "has_members"),
        "owns a table": (f"ALTER TABLE goals OWNER TO {m}", "ALTER TABLE goals OWNER TO revenueos_owner",
                         "DELETE on goals", "owns_tenant_table"),
        "owns a schema": (f"CREATE SCHEMA {group} AUTHORIZATION {m}", f"DROP SCHEMA {group}", "owns an object", "owns_schemas"),
    }  # fmt: skip


@contextmanager
def fault(stack: Stack, wrong: Fault) -> Iterator[tuple[str, str]]:
    give, take, operator_says, migration_says = wrong
    stack.as_operator(give)
    try:
        yield operator_says, migration_says
    finally:
        stack.as_operator(take)


# ---- an operator step that never reaches a real stack -----------------------------------------
# ``docker`` is a stub that answers ``ps`` and ``inspect``, writes down every call, and fails on ``exec``, which is the
# only way the operator scripts have to a database.

LOCAL_VOLUME = "revenueos_local_pgdata"
STUB = """#!/usr/bin/env bash
echo "$*" >>"$STUB_CALLS"
case " $* " in
  *" ps -q postgres "*) echo 0123abcd ;;
  " ps -a --filter "*) echo "$STUB_FOLDER|" ;;
  *" inspect "*) echo "$STUB_FACTS" ;;
  *) echo "stub: no database here" >&2; exit 1 ;;
esac
"""


def stub_env(tmp_path: Path, role: str) -> dict[str, str]:
    (tmp_path / "docker").write_text(STUB)
    (tmp_path / "docker").chmod(0o755)
    env_file = tmp_path / "stub.env"
    env_file.write_text((LOCAL / ".env.example").read_text())
    env = {k: v for k, v in clean_env().items() if k != "DOCKER_HOST"}
    return env | {
        "PATH": f"{tmp_path}:{env['PATH']}", "STUB_CALLS": str(tmp_path / "calls"), "STUB_FACTS": "",
        "STUB_FOLDER": str(LOCAL),
        "REVENUEOS_ENV": "local", "REVENUEOS_COMPOSE_ENV_FILE": str(env_file),
        "REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": "revenueos_test",
        PASSWORD_VARS[role]: secrets.token_hex(16),
    }  # fmt: skip


def run_stubbed(env: dict[str, str], *command: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    r = subprocess.run([*command], env=env, capture_output=True, text=True, timeout=60, check=False)
    calls = Path(env["STUB_CALLS"])
    return r, calls.read_text().splitlines() if calls.exists() else []
