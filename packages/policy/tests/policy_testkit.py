"""A throwaway database with goals, plans and answered runs for the gateway tests.

The stack and the ages of runs come from the persistence tests. Those tests import their own ``conftest``, so this package
must not have one. What an operator or a person does is written by the owner role, inside the tenant's context.
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from policy_facts import RELEASE, plan
from revenueos_contracts import PlanV1, parse_phase
from revenueos_persistence import tenant_transaction
from sqlalchemy import text

sys.path.append(str(Path(__file__).resolve().parents[2] / "persistence" / "tests"))
from conftest import INSERT_GOAL, INSERT_LEDGER, INSERT_OUTBOX, event_row, goal_row, seed_tenant  # noqa: E402
from s04_testkit import KEY, Run, add_run, insert, run_sql, settle  # noqa: E402
from stack_testkit import Stack, add_roles, new_stack  # noqa: E402

__all__ = ["KEY", "PERSON", "SPEC", "Run", "Stack", "add_roles", "new_stack", "run_sql", "seed_tenant"]

PERSON = "synthetic-principal-1"
SPEC = {
    "goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0",
    "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu"},
    "success": {"qualified_accounts": 5, "verified_meetings": 0},
}  # fmt: skip


def as_owner(stack: Stack, tenant: uuid.UUID, sql: str, **params: Any) -> None:
    with tenant_transaction(stack.engines["owner"], tenant) as c:
        c.execute(text(sql), params)


def set_status(stack: Stack, run: Run, status: str, interrupted: str | None = None) -> None:
    as_owner(stack, run.tenant, "UPDATE goals SET status = :s, interrupted_status = :i, row_version = row_version + 1,"
             " status_entered_at = now() WHERE id = :g", s=status, i=interrupted, g=run.goal)  # fmt: skip


def add_goal(stack: Stack, tenant: uuid.UUID, *, status: str = "running", roles: list[str] | None = None,
             the_plan: PlanV1 | None = None, seconds: float = 86_400, spec: Any = SPEC) -> uuid.UUID:  # fmt: skip
    """Without ``roles`` it is a goal from before S04."""
    now = datetime.now(UTC)
    goal = goal_row(tenant, goal_spec=json.dumps(spec), deadline=now + timedelta(seconds=seconds))
    event = event_row(tenant, goal["id"])
    with tenant_transaction(stack.engines["app"], tenant) as c:
        c.execute(INSERT_GOAL, goal)
        c.execute(INSERT_LEDGER, event)
        c.execute(INSERT_OUTBOX, event)
        if the_plan is not None:
            row = {"tenant_id": tenant, "goal_id": goal["id"], "plan_no": 1, "plan": the_plan.model_dump_json()}
            c.execute(text(insert("goal_plans", row)), row)
    as_owner(stack, tenant, "UPDATE goals SET requested_roles = :r WHERE id = :g", r=roles, g=goal["id"])
    set_status(stack, Run(tenant, goal["id"]), status)
    return goal["id"]  # type: ignore[no-any-return]


def add_answer(stack: Stack, run: Run, answer: Any, *, agent: str = "research", age: float = 0, settled: str | None = "measured",
               **columns: Any) -> Run:  # fmt: skip
    """A run of the release that was granted ``age`` seconds ago, answered, and settled as ``settled``."""
    released = RELEASE.agents["revenue_director" if parse_phase(run.phase) is None else agent]
    contract = {
        "agent": released.name, "agent_version": released.version, "model_id": released.model_id,
        "prompt_revision": released.prompt_revision, "release_hash": RELEASE.sha256,
    }  # fmt: skip
    add_run(stack, run, age=age, **contract | columns)
    as_owner(
        stack, run.tenant,
        "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by, started_at, finished_at, outcome, tokens_in,"
        " tokens_out, answer) SELECT :t, :g, :p, :n, 'agent', x, x, 'valid', 10, 20, CAST(:a AS jsonb)"
        " FROM (SELECT clock_timestamp() - make_interval(secs => :age) AS x OFFSET 0) t",
        **run.key, a=answer if isinstance(answer, str) else json.dumps(answer), age=age,
    )  # fmt: skip
    if settled is not None:
        charged = {"measured": 7, "not_started": 0, "overrun": 411}.get(settled, 410)
        assert settle(stack, run, settled, charged) == 1
    return run


def rows(stack: Stack, table: str, run: Run) -> list[dict[str, Any]]:
    """Of the goal of ``run``, without key and time."""
    drop = {"tenant_id", "goal_id", "created_at"}
    with tenant_transaction(stack.engines["app"], run.tenant) as c:
        found = c.execute(text(f"SELECT * FROM {table} WHERE goal_id = :g ORDER BY created_at"), {"g": run.goal}).mappings()
        return [{k: v for k, v in row.items() if k not in drop} for row in found]


ONE_TASK = plan({"no": 1, "agent": "research", "depends_on": [], "tools": ["read_goal_summary", "read_synthetic_accounts"],
                 "max_calls": 3, "evidence": ["goal_summary"]})  # fmt: skip
