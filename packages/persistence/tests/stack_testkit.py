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
from revenueos_persistence.role_catalog import MONITOR_ROLE, PURGE_ROLE, RELAY_ROLE

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
sys.path.append(str(LOCAL))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)
OPERATOR = LOCAL / "s02-operator.sh"
S03_OPERATOR = LOCAL / "s03-operator.sh"
INSPECTOR = REPO / "tests" / "fixtures" / "create_inspector_role.sh"
HEAD, S02_HEAD, S01_HEAD = "0004", "0003_s02_events", "0002_paused_budget"
ROLES = {
    "owner": "revenueos_owner",
    "app": "revenueos_app",
    "relay": RELAY_ROLE,
    "purge": PURGE_ROLE,
    "monitor": MONITOR_ROLE,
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
            **self.passwords("relay", "purge", "monitor", "inspector"),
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
        """Blank database at head, S02 step B done, inspector provisioned."""
        self.reset("head")
        for r in (self.operator("after-migration"), self.script(INSPECTOR)):
            assert r.returncode == 0, r.stderr

def new_stack(work: Path) -> Iterator[Stack]:
    """A running cluster without the relay, purge and monitor roles; removed at the end."""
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
    """Both operator steps that come before the migration."""
    for r in (stack.operator("before-migration"), stack.s03("before-migration")):
        assert r.returncode == 0, r.stderr
    return stack


# Version, grants, policies, constraints, memberships and roles: two equal images mean "nothing changed".
IMAGE = """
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
