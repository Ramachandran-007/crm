"""The empty throwaway cluster of ``tests/fixtures/s02_scratch.sh``, as a Python object (QA-owned).

Set-up, mutations and evidence are operator SQL inside the container. This process connects only as the app, relay,
purge, monitor, agent and inspector role, and only to a database named ``s02_*`` of that cluster.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from psycopg import sql

from revenueos_testlib import checked_connect

from ._rows import build_row

S01, S02, S03, S04 = "0002_paused_budget", "0003_s02_events", "0004", "0005"
HEAD = S04
TA, TB = uuid.UUID("5ec02000-0000-4000-8000-00000000000a"), uuid.UUID("5ec02000-0000-4000-8000-00000000000b")
TS = uuid.UUID("5ec02000-0000-4000-8000-00000000000c")  # suspended; only where a test adds it


_IDENTITY = threading.Lock()


@contextmanager
def _expects(database: str) -> Iterator[None]:
    """The identity check reads the expected database from the environment, which all threads share, and W10 has a thread of its own. So one
    connection is checked at a time, and only this one name changes (``mock.patch.dict`` empties the whole environment for a moment).
    The lock is not re-entrant: nothing inside may use ``Scratch.call`` or ``_environment``."""
    with _IDENTITY:
        before = os.environ.get("REVENUEOS_TEST_DB")
        os.environ["REVENUEOS_TEST_DB"] = database
        try:
            yield
        finally:
            if before is None:
                del os.environ["REVENUEOS_TEST_DB"]
            else:
                os.environ["REVENUEOS_TEST_DB"] = before


def _environment() -> dict[str, str]:
    """A copy for a child process, made while nobody is in ``_expects``: a child never gets the name of a scratch database from there."""
    with _IDENTITY:
        return dict(os.environ)


class Scratch:
    """The fixture script, one database at a time. ``slot`` names a second cluster (the script accepts only ``w10``)."""

    def __init__(self, slot: str = "") -> None:
        self.n, self.slot = 0, slot

    def call(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([*shlex.split(os.environ["REVENUEOS_S02_SCRATCH_CMD"]), *args], input=stdin, text=True,
                              capture_output=True, timeout=300, env=_environment() | {"REVENUEOS_S02_SCRATCH_SLOT": self.slot})

    def ok(self, *args: str, stdin: str | None = None) -> str:
        p = self.call(*args, stdin=stdin)
        assert p.returncode == 0, f"s02_scratch {args[0]} failed (rc={p.returncode}): {p.stderr[-600:]}"
        return p.stdout

    def new(self, template: str | None = None) -> "Database":
        self.n += 1
        name = f"s02_t{self.n}"
        self.ok("new", name, *([template] if template else []))
        return Database(self, name)


class Database:
    def __init__(self, scratch: Scratch, name: str) -> None:
        self.scratch, self.name = scratch, name

    def before_migration(self) -> None:
        """The operator steps that every migration needs since 0005: ``env.py`` checks all five roles at every revision."""
        for step in ("step-a", "monitor-before", "agent-before"):
            p = self.step(step)
            assert p.returncode == 0, f"{step}: {p.stderr[-600:]}"

    def step(self, step: str) -> subprocess.CompletedProcess:
        return self.scratch.call(step, self.name)

    def migrate(self, direction: str, revision: str) -> subprocess.CompletedProcess:
        return self.scratch.call("migrate", self.name, direction, revision)

    def sql(self, statement: str) -> list[list[str]]:
        out = self.scratch.ok("sql", self.name, stdin=statement)
        return [line.split("|") for line in out.splitlines() if line]

    def one(self, statement: str) -> str:
        return self.sql(statement)[0][0]

    def version(self) -> str:
        return self.one("SELECT version_num FROM alembic_version")

    def insert(self, table: str, row: dict) -> None:
        columns = ", ".join(row)
        values = ", ".join(sql.Literal(v).as_string(None) for v in row.values())
        self.sql(f"INSERT INTO {table} ({columns}) VALUES ({values});")

    def connect(self, role: str):
        """Identity-checked as everywhere (A-13), except that the expected database is this scratch database."""
        dsn = self.scratch.ok("dsn", role, self.name).strip()
        with _expects(self.name):
            return checked_connect(dsn, kind="inspector" if role == "inspector" else "app", autocommit=True)

    def query(self, statement: str, params=()):
        """The ``Db.query`` interface of ``security._s02``, as the app role (catalogs are readable by everyone)."""
        conn = self.connect("app")
        try:
            return conn.execute(statement, params or None).fetchall()
        finally:
            conn.close()

    def scalar(self, statement: str, params=()):
        rows = self.query(statement, params)
        return rows[0][0] if rows else None

    # -- content ------------------------------------------------------------------------------------
    def tenants(self) -> None:
        for tenant in (TA, TB):
            self.insert("tenants", build_row("tenants", tenant))

    def suspended_tenant(self) -> None:
        self.insert("tenants", build_row("tenants", TS) | {"status": "suspended"})

    def goal(self, tenant: uuid.UUID, *, ledger: bool, key_age_days: int = 0) -> tuple[uuid.UUID, uuid.UUID]:
        """(goal id, event id); at 0002 (``ledger=False``) the S01 shape."""
        goal = build_row("goals", tenant)
        event = build_row("domain_events", tenant, {"goals": goal["id"]})
        created = datetime.now(UTC) - timedelta(days=key_age_days)
        key = build_row("goal_requests", tenant, {"goals": goal["id"]}) | {
            "created_at": created, "expires_at": created + timedelta(days=7)}
        self.insert("goals", goal)
        self.insert("goal_requests", key)
        if ledger:
            self.insert("domain_events", event)
        self.insert("outbox_events", event)
        return goal["id"], event["id"]

    def s04_rows(self, tenant: uuid.UUID, goal: uuid.UUID) -> None:
        """One row in each table of S04: a run that was settled as never started, with everything that can hang on it."""
        for table in ("agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions", "spend_days"):
            self.insert(table, build_row(table, tenant, {"goals": goal}))
        self.sql("INSERT INTO spend_months (window_start) VALUES ('2001-01-01') ON CONFLICT DO NOTHING;")

    def leftovers(self) -> list[list[str]]:
        """Temporary objects of migration 0003."""
        return self.sql(
            "SELECT 'policy', policyname FROM pg_policies WHERE policyname LIKE 'm0003%' UNION ALL "
            "SELECT 'column', attname FROM pg_attribute WHERE attname LIKE 'm0003%' AND NOT attisdropped UNION ALL "
            "SELECT 'constraint', conname FROM pg_constraint WHERE conname LIKE 'm0003%'")

    def s02_objects(self) -> list[list[str]]:
        """What must be gone at 0002: role-bound policies, any grant to a role of S02 to S04, the new columns, the tables."""
        return self.sql(
            "SELECT 'policy', policyname::text FROM pg_policies WHERE roles <> '{public}' UNION ALL "
            "SELECT 'grant', table_name || '.' || privilege_type FROM information_schema.table_privileges "
            " WHERE grantee IN ('revenueos_relay', 'revenueos_purge', 'revenueos_monitor', 'revenueos_agent') UNION ALL "
            "SELECT 'column grant', table_name || '.' || column_name FROM information_schema.column_privileges "
            " WHERE grantee IN ('revenueos_relay', 'revenueos_purge', 'revenueos_monitor', 'revenueos_agent') UNION ALL "
            "SELECT 'column', attname::text FROM pg_attribute WHERE attname IN ('delivered_by', 'requested_roles', 'effect_lock') "
            " AND NOT attisdropped UNION ALL "
            "SELECT 'table', tablename::text FROM pg_tables WHERE schemaname = 'public' "
            " AND tablename IN ('domain_events', 'consumer_inbox', 'audit_log', 'goal_operations', 'agent_runs', 'model_calls', "
            " 'usage_settlements', 'goal_plans', 'tool_calls', 'policy_decisions', 'spend_days', 'spend_months')")

    # -- the two schemas ----------------------------------------------------------------------------
    def make_s01(self) -> "Database":
        """The roles exist, schema 0002, one accepted goal for each of two tenants."""
        self.before_migration()
        p = self.migrate("upgrade", S01)
        assert p.returncode == 0, p.stderr[-600:]
        self.tenants()
        for tenant in (TA, TB):
            self.goal(tenant, ledger=False)
        return self

    def make_empty_head(self) -> "Database":
        """The newest schema with every operator step and the two tenants, no goal and no event."""
        self.before_migration()
        self.make_head()
        self.tenants()
        return self

    def make_head(self) -> "Database":
        """The newest schema on top of ``make_s01`` or of a blank database; the operator compares it with the catalog."""
        for p in (self.migrate("upgrade", HEAD), self.step("step-b"), self.step("monitor-after"), self.step("agent-after")):
            assert p.returncode == 0, p.stderr[-600:]
        return self

    def make_s02(self) -> "Database":
        """Schema 0003 and step B on top of ``make_s01``."""
        p = self.migrate("upgrade", S02)
        assert p.returncode == 0, p.stderr[-600:]
        b = self.step("step-b")
        assert b.returncode == 0, b.stderr[-600:]
        return self


@contextmanager
def scratch_cluster(slot: str = "") -> Iterator[Scratch]:
    """Start the cluster empty and remove it, whatever happened in between."""
    s = Scratch(slot)
    s.call("down")
    s.ok("up")
    try:
        yield s
    finally:
        down = s.call("down")
    assert down.returncode == 0, f"scratch cluster not removed: {down.stdout} {down.stderr}"
