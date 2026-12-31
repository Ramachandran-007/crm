"""Fixtures for the persistence package's own mechanical tests.

These are NOT the S01 security tests (D-07: QA implements S01-SEC-xx under
``tests/security/``). They check migration mechanics, the catalog shape, the
role guard and the tenant-context helper.

Environment: the three role-named URLs (S01-ratified §8.2; no ``TEST_`` variants). The
environment selects the *value*; ``make test`` / ``infra/local/run-with-env.sh --db test``
point them at database ``revenueos_test``:

* ``REVENUEOS_MIGRATION_DATABASE_URL``: ``revenueos_owner`` on ``revenueos_test``
  (used only to run the migration command, seed tenants and read catalogs).
* ``REVENUEOS_APP_DATABASE_URL``: ``revenueos_app`` on ``revenueos_test``.

The relay, purge, monitor and agent roles must exist before anything migrates: operator steps
``before-migration`` of ``infra/local/s02-operator.sh``, ``s03-operator.sh`` and ``s04-operator.sh``. They need a superuser, so they run once outside the test process; the
migration command refuses without them.

Both must point at database ``revenueos_test`` (the suite downgrades the schema), so a
URL aimed at the developer database ``revenueos`` is refused, not used.
Missing variables FAIL the DB tests; they never skip.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from sqlalchemy import Engine, create_engine, pool, text

from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.dsn import assert_dsn_user_allowed, to_sqlalchemy_url

OWNER_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"
APP_ENV = "REVENUEOS_APP_DATABASE_URL"
TEST_DB = "revenueos_test"


def _dsn(var: str, expected_user: str) -> str:
    value = (os.environ.get(var) or "").strip()
    if not value:
        pytest.fail(f"{var} is not set (run through 'make test' or infra/local/run-with-env.sh); DB tests cannot run")
    user = assert_dsn_user_allowed(value)
    if user != expected_user:
        pytest.fail(f"{var} must connect as {expected_user}, got {user}")
    if urlsplit(value).path.lstrip("/") != TEST_DB:
        pytest.fail(f"{var} must target database {TEST_DB}")
    return value


@pytest.fixture(scope="session")
def owner_dsn() -> str:
    return _dsn(OWNER_ENV, "revenueos_owner")


@pytest.fixture(scope="session")
def app_dsn() -> str:
    return _dsn(APP_ENV, "revenueos_app")


def run_migrate(*args: str, dsn: str | None, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run the real project migration command in a subprocess."""
    env = {k: v for k, v in os.environ.items() if k != "REVENUEOS_MIGRATION_DATABASE_URL"}
    env["REVENUEOS_ENV"] = "test"
    if dsn is not None:
        env["REVENUEOS_MIGRATION_DATABASE_URL"] = dsn
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-m", "revenueos_persistence.cli", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def run_seed(*args: str, dsn: str | None, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run the real project seed command in a subprocess (owner DSN via REVENUEOS_MIGRATION_DATABASE_URL)."""
    env = {k: v for k, v in os.environ.items() if k != "REVENUEOS_MIGRATION_DATABASE_URL"}
    env["REVENUEOS_ENV"] = "test"
    if dsn is not None:
        env["REVENUEOS_MIGRATION_DATABASE_URL"] = dsn
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-m", "revenueos_persistence.seed", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _engine(dsn: str, app_name: str) -> Engine:
    return create_engine(
        to_sqlalchemy_url(dsn),
        poolclass=pool.NullPool,
        connect_args={"application_name": app_name},
    )


@pytest.fixture(scope="session")
def owner_engine(owner_dsn: str) -> Iterator[Engine]:
    eng = _engine(owner_dsn, "revenueos-persistence-tests-owner")
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def app_engine(app_dsn: str) -> Iterator[Engine]:
    eng = _engine(app_dsn, "revenueos-persistence-tests-app")
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def migrated(owner_dsn: str) -> Iterator[None]:
    """Blank -> head at session start; back to a blank head at session end."""
    down = run_migrate("downgrade", "base", dsn=owner_dsn)
    assert "target_role_missing" not in down.stderr, (
        "run s02-, s03- and s04-operator.sh before-migration first (infra/local): " + down.stderr
    )
    assert down.returncode == 0, down.stderr
    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr
    yield
    # Leave revenueos_test migrated and empty (no synthetic rows) for the next user.
    down = run_migrate("downgrade", "base", dsn=owner_dsn)
    assert down.returncode == 0, down.stderr
    up = run_migrate("upgrade", "head", dsn=owner_dsn)
    assert up.returncode == 0, up.stderr


def seed_tenant(owner_engine: Engine, *, status: str = "active") -> uuid.UUID:
    """Insert a synthetic tenant as the owner. FORCE RLS applies to the owner too,
    so the insert runs inside the tenant's own context."""
    tid = new_id()
    with tenant_transaction(owner_engine, tid) as conn:
        conn.execute(
            text("INSERT INTO tenants (id, legal_name, region, status) VALUES (:id, :n, 'in-synthetic', :s)"),
            {"id": tid, "n": f"Synthetic Tenant {tid.hex[:8]}", "s": status},
        )
    return tid


def goal_row(tenant_id: uuid.UUID, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": new_id(),
        "tenant_id": tenant_id,
        "goal_type": "research_accounts",
        "industry_pack": "b2b_technology_services@0.1.0",
        "requested_by": "synthetic-principal-1",
        "original_intent": "synthetic persistence test goal",
        "goal_spec": "{}",
        "max_model_spend_minor": 20000,
        "currency": "INR",
        "deadline": datetime.now(UTC) + timedelta(days=30),
        "policy_version": "policy@0.1.0",
    }
    row.update(overrides)
    return row


INSERT_GOAL = text(
    """
    INSERT INTO goals (id, tenant_id, goal_type, industry_pack, requested_by, original_intent,
                       goal_spec, max_model_spend_minor, currency, deadline, policy_version)
    VALUES (:id, :tenant_id, :goal_type, :industry_pack, :requested_by, :original_intent,
            CAST(:goal_spec AS jsonb), :max_model_spend_minor, :currency, :deadline, :policy_version)
    """
)


def goal_request_row(tenant_id: uuid.UUID, goal_id: uuid.UUID, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": new_id(),
        "tenant_id": tenant_id,
        "idempotency_key": f"pers-{uuid.uuid4().hex}",
        "principal_id": "synthetic-principal-1",
        "request_fingerprint": "a" * 64,
        "goal_id": goal_id,
        "response_status": 202,
        "response_summary": '{"status": "accepted"}',
    }
    row.update(overrides)
    return row


INSERT_GOAL_REQUEST = text(
    """
    INSERT INTO goal_requests (id, tenant_id, idempotency_key, principal_id, request_fingerprint,
                               goal_id, response_status, response_summary)
    VALUES (:id, :tenant_id, :idempotency_key, :principal_id, :request_fingerprint,
            :goal_id, :response_status, CAST(:response_summary AS jsonb))
    """
)


def event_row(tenant_id: uuid.UUID, goal_id: uuid.UUID, **overrides: Any) -> dict[str, Any]:
    """The 14 envelope columns, for ``INSERT_LEDGER`` and ``INSERT_OUTBOX`` alike."""
    row: dict[str, Any] = {
        "id": new_id(),
        "tenant_id": tenant_id,
        "event_type": "goal.created",
        "event_version": 1,
        "aggregate_type": "goal",
        "aggregate_id": goal_id,
        "aggregate_version": 1,
        "occurred_at": datetime.now(UTC),
        "correlation_id": new_id(),
        "causation_id": None,
        "actor_type": "human",
        "actor_id": "synthetic-principal-1",
        "trace_id": None,
        "payload": '{"goal_type": "research_accounts"}',
    }
    row.update(overrides)
    return row


def _insert_event(table: str) -> str:
    return f"""
    INSERT INTO {table} (id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version,
                         occurred_at, correlation_id, causation_id, actor_type, actor_id, trace_id, payload)
    VALUES (:id, :tenant_id, :event_type, :event_version, :aggregate_type, :aggregate_id, :aggregate_version,
            :occurred_at, :correlation_id, :causation_id, :actor_type, :actor_id, :trace_id, CAST(:payload AS jsonb))
    """


# From 0003 on the ledger row comes first, in the same transaction (outbox_events_in_ledger_fk).
INSERT_LEDGER = text(_insert_event("domain_events"))
INSERT_OUTBOX = text(_insert_event("outbox_events"))
