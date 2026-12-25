"""The empty throwaway cluster of ``tests/fixtures/s02_scratch.sh``, as a Python object (QA-owned).

Set-up, mutations and evidence are operator SQL inside the container. This process connects only as the app, relay,
purge and inspector role, and only to a database named ``s02_*`` of that cluster.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest import mock

from psycopg import sql

from revenueos_testlib import checked_connect

from ._rows import build_row

S01, S02 = "0002_paused_budget", "0003_s02_events"
TA, TB = uuid.UUID("5ec02000-0000-4000-8000-00000000000a"), uuid.UUID("5ec02000-0000-4000-8000-00000000000b")


class Scratch:
    """The fixture script, one database at a time."""

    def __init__(self) -> None:
        self.n = 0

    def call(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([*shlex.split(os.environ["REVENUEOS_S02_SCRATCH_CMD"]), *args], input=stdin, text=True,
                              capture_output=True, timeout=300)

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
        with mock.patch.dict(os.environ, {"REVENUEOS_TEST_DB": self.name}):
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

    def leftovers(self) -> list[list[str]]:
        """Temporary objects of migration 0003."""
        return self.sql(
            "SELECT 'policy', policyname FROM pg_policies WHERE policyname LIKE 'm0003%' UNION ALL "
            "SELECT 'column', attname FROM pg_attribute WHERE attname LIKE 'm0003%' AND NOT attisdropped UNION ALL "
            "SELECT 'constraint', conname FROM pg_constraint WHERE conname LIKE 'm0003%'")

    def s02_objects(self) -> list[list[str]]:
        """What must be gone at 0002: role-bound policies, any grant to the two roles, the receipt column, the tables."""
        return self.sql(
            "SELECT 'policy', policyname::text FROM pg_policies WHERE roles <> '{public}' UNION ALL "
            "SELECT 'grant', table_name || '.' || privilege_type FROM information_schema.table_privileges "
            " WHERE grantee IN ('revenueos_relay', 'revenueos_purge') UNION ALL "
            "SELECT 'column grant', table_name || '.' || column_name FROM information_schema.column_privileges "
            " WHERE grantee IN ('revenueos_relay', 'revenueos_purge') UNION ALL "
            "SELECT 'column', attname::text FROM pg_attribute WHERE attname = 'delivered_by' AND NOT attisdropped UNION ALL "
            "SELECT 'table', tablename::text FROM pg_tables WHERE schemaname = 'public' "
            " AND tablename IN ('domain_events', 'consumer_inbox', 'audit_log')")

    # -- the two schemas ----------------------------------------------------------------------------
    def make_s01(self) -> "Database":
        """Step A done, schema 0002, one accepted goal for each of two tenants."""
        assert self.step("step-a").returncode == 0
        p = self.migrate("upgrade", S01)
        assert p.returncode == 0, p.stderr[-600:]
        self.tenants()
        for tenant in (TA, TB):
            self.goal(tenant, ledger=False)
        return self

    def make_empty_s02(self) -> "Database":
        """Schema 0003 with both operator steps and the two tenants, no goal and no event."""
        assert self.step("step-a").returncode == 0
        p = self.migrate("upgrade", S02)
        assert p.returncode == 0, p.stderr[-600:]
        b = self.step("step-b")
        assert b.returncode == 0, b.stderr[-600:]
        self.tenants()
        return self

    def make_s02(self) -> "Database":
        """Schema 0003 and step B on top of ``make_s01``."""
        p = self.migrate("upgrade", S02)
        assert p.returncode == 0, p.stderr[-600:]
        b = self.step("step-b")
        assert b.returncode == 0, b.stderr[-600:]
        return self


@contextmanager
def scratch_cluster() -> Iterator[Scratch]:
    """Start the cluster empty and remove it, whatever happened in between."""
    s = Scratch()
    s.call("down")
    s.ok("up")
    try:
        yield s
    finally:
        down = s.call("down")
    assert down.returncode == 0, f"scratch cluster not removed: {down.stdout} {down.stderr}"
