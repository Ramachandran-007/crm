"""Per-table synthetic row factories for the A-07 DB-level rows (S01-SEC-04/05/06/07).

QA-owned. THE ONE PLACE TO ADJUST when the tenant-table columns change.

Rules (S01_SECURITY_TEST_LIST §4.1, S01-SEC-04):
  * Every TENANT_TABLE discovered from the catalog must have a factory here.
    A tenant table with no factory FAILS the test (``factory_for``).
  * Each factory builds a minimal VALID row for the given tenant. Validity is
    checked against the live catalog (``check_factory_against_catalog``): a
    column the table does not have, or a NOT NULL column without a default that
    the factory omits, fails the test, so a schema change cannot make the
    INSERT probes fail for the wrong reason (NOT NULL / unknown column instead
    of row-level security).
  * The rows are only ever written inside transactions that are rolled back.
  * All values are synthetic. Text values carry the ``sec-s01-`` marker.

Column knowledge comes from packages/persistence migration 0001_a07
(tenants, goals, goal_requests, outbox_events) and 0003_s02_events (domain_events,
consumer_inbox, audit_log), 0004 (goal_operations; an outbox row needs its ledger row with the same id) and 0005
(the seven of S04; the run is always task 1, attempt 1, run 1, so a goal has at most one of these rows).
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

MARKER_PREFIX = "sec-s01-"


def new_marker() -> str:
    return f"{MARKER_PREFIX}{uuid.uuid4().hex}"


def _jsonb(value: dict) -> Any:
    from psycopg.types.json import Jsonb

    return Jsonb(value)


def _key() -> str:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
    return "sec-" + "".join(secrets.choice(alphabet) for _ in range(36))


# Each factory: (tenant_id, parents, marker) -> {column: value}. ``tenant_id`` is
# the value for the table's tenant KEY column (``id`` for ``tenants``).
# ``parents`` maps a parent table name to a row id already inserted in the same
# transaction (positive controls); negative probes pass {} and get random ids,
# because RLS WITH CHECK runs before constraint and (deferred) FK checks.
Factory = Callable[[uuid.UUID, dict[str, uuid.UUID], str], dict[str, Any]]


def _tenants(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return {"id": tenant_id, "legal_name": f"Synthetic Tenant {marker}", "region": "local", "status": "active"}


def _goals(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "goal_type": "research_accounts",
        "industry_pack": "b2b_technology_services@0.1.0",
        "requested_by": "sec-probe-principal",
        "original_intent": f"Synthetic RLS probe {marker}",
        "goal_spec": _jsonb({"probe": marker}),
        "max_model_spend_minor": 0,
        "currency": "INR",
        "deadline": datetime.now(UTC) + timedelta(days=30),
        "policy_version": "policy@0.1.0",
    }


def _goal_requests(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "idempotency_key": _key(),
        "principal_id": "sec-probe-principal",
        "request_fingerprint": secrets.token_hex(32),
        "goal_id": parents.get("goals", uuid.uuid4()),
        "response_status": 202,
        "response_summary": _jsonb({"probe": marker}),
    }


def _domain_events(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "event_type": "goal.created",
        "event_version": 1,
        "aggregate_type": "goal",
        "aggregate_id": parents.get("goals", uuid.uuid4()),
        "aggregate_version": 1,
        "correlation_id": uuid.uuid4(),
        "actor_type": "human",
        "actor_id": "sec-probe-principal",
        "payload": _jsonb({"probe": marker}),
    }


def _outbox_events(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    """The same 14 envelope columns as the ledger row, and its id (outbox_events_in_ledger_fk)."""
    row = _domain_events(tenant_id, parents, marker)
    row["id"] = parents.get("domain_events", row["id"])
    return row


def _consumer_inbox(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id,
        "consumer": "sec_probe",
        "event_id": parents.get("domain_events", uuid.uuid4()),
        "outcome": "ignored",
    }


def _audit_log(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    """A refused command: the only outcome that needs no event."""
    return {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "request_id": f"req-{marker}",
        "correlation_id": uuid.uuid4(),
        "actor_type": "human",
        "actor_id": "sec-probe-principal",
        "actor_roles": ["business_owner"],
        "action": "goal.command",
        "outcome": "refused",
        "refusal_reason": "goal_not_found",
        "error_code": "not_found",
    }


def _goal_operations(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    """The key of an effect that no workflow has: ``planning`` at a version far above every real one."""
    return {"tenant_id": tenant_id, "goal_id": parents.get("goals", uuid.uuid4()), "operation_key": "planning:999999999"}


def _run_key(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID]) -> dict[str, Any]:
    return {"tenant_id": tenant_id, "goal_id": parents.get("goals", uuid.uuid4()), "phase": "task:1:1", "run_no": 1}


def _agent_runs(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    """Without the two times: they come from the defaults, and the app role may not write them."""
    now = datetime.now(UTC)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return _run_key(tenant_id, parents) | {
        "agent": "research", "agent_version": "research@0.1.0", "model_id": "mock-1", "prompt_revision": "research.v1",
        "release_hash": secrets.token_hex(32), "rights": ["goal.read", "evidence.read"], "estimate_minor": 410,
        "day_start": day, "month_start": day.replace(day=1),
    }


def _model_calls(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return _run_key(tenant_id, parents) | {"claimed_by": "settlement"}


def _usage_settlements(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return _run_key(tenant_id, parents) | {"outcome": "not_started", "reserved_minor": 410, "charged_minor": 0}


def _goal_plans(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return {"tenant_id": tenant_id, "goal_id": parents.get("goals", uuid.uuid4()), "plan_no": 1, "plan": _jsonb({"probe": marker})}


def _tool_calls(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return _run_key(tenant_id, parents) | {"tool": "read_goal_summary", "arguments": _jsonb({}), "result": _jsonb({"probe": marker})}


def _policy_decisions(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    return _run_key(tenant_id, parents) | {
        "decision_phase": "request", "decision": "deny", "reason": "unknown_tool", "actor_id": "research",
        "on_behalf_of": "sec-probe-principal", "policy_version": "policy@0.1.0",
    }


def _spend_days(tenant_id: uuid.UUID, parents: dict[str, uuid.UUID], marker: str) -> dict[str, Any]:
    """A day of long ago, so the row never counts against a cap and never meets a real one."""
    return {"tenant_id": tenant_id, "window_start": datetime(2001, 1, 1, tzinfo=UTC) + timedelta(days=secrets.randbelow(3000))}


FACTORIES: dict[str, Factory] = {
    "tenants": _tenants,
    "goals": _goals,
    "goal_requests": _goal_requests,
    "outbox_events": _outbox_events,
    "domain_events": _domain_events,
    "consumer_inbox": _consumer_inbox,
    "audit_log": _audit_log,
    "goal_operations": _goal_operations,
    "agent_runs": _agent_runs,
    "model_calls": _model_calls,
    "usage_settlements": _usage_settlements,
    "goal_plans": _goal_plans,
    "tool_calls": _tool_calls,
    "policy_decisions": _policy_decisions,
    "spend_days": _spend_days,
}

# Parents a positive-control row needs inserted first, in this order, in the same transaction.
PARENTS: dict[str, tuple[str, ...]] = {
    "tenants": (),
    "goals": (),
    "goal_requests": ("goals",),
    "outbox_events": ("goals", "domain_events"),
    "domain_events": ("goals",),
    "consumer_inbox": ("goals", "domain_events"),
    "audit_log": (),
    "goal_operations": ("goals",),
    "agent_runs": ("goals",),
    "model_calls": ("goals", "agent_runs"),
    "usage_settlements": ("goals", "agent_runs", "model_calls"),
    "goal_plans": ("goals",),
    "tool_calls": ("goals", "agent_runs"),
    "policy_decisions": ("goals", "agent_runs"),
    "spend_days": (),
}


class MissingFactoryError(AssertionError):
    pass


def factory_for(table: str) -> Factory:
    try:
        return FACTORIES[table]
    except KeyError:
        raise MissingFactoryError(
            f"tenant table {table!r} has no row factory in tests/security/_rows.py; "
            "every TENANT_TABLE needs one (S01-SEC-04)"
        ) from None


def build_row(table: str, tenant_id: uuid.UUID, parents: dict[str, uuid.UUID] | None = None) -> dict[str, Any]:
    return factory_for(table)(tenant_id, parents or {}, new_marker())


def check_factory_against_catalog(table: str, columns: list[dict[str, Any]]) -> list[str]:
    """Problems with the factory for ``table`` given its catalog columns.

    ``columns``: dicts with name, not_null, has_default, generated, identity.
    """
    row = build_row(table, uuid.uuid4())
    names = {c["name"] for c in columns}
    problems = [f"{table}: factory sets unknown column {c!r}" for c in sorted(set(row) - names)]
    for c in columns:
        required = c["not_null"] and not c["has_default"] and not c["generated"] and not c["identity"]
        if required and c["name"] not in row:
            problems.append(f"{table}: factory omits required column {c['name']!r}")
        if (c["generated"] or c["identity"] == "a") and c["name"] in row:
            problems.append(f"{table}: factory sets generated/identity column {c['name']!r}")
    return problems
