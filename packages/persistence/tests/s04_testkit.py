"""Rows of migration 0005 for the tests: goals, runs, calls and settlements with an age.

The times of a run and of a call come from the database, and no runtime role may write them. A test that needs an
old one writes it as the owner of the tables, inside the tenant's context (FORCE RLS holds for the owner too).
"""

from __future__ import annotations

import uuid
from typing import Any, NamedTuple

import psycopg
from sqlalchemy import Engine, exc, text
from stack_testkit import Stack, add_goal

from revenueos_persistence import tenant_transaction

HASH = "0a" * 32
KEY = ("tenant_id", "goal_id", "phase", "run_no")
SAME_RUN = "tenant_id = :t AND goal_id = :g AND phase = :p AND run_no = :n"


class Run(NamedTuple):
    tenant: uuid.UUID
    goal: uuid.UUID
    phase: str = "plan"
    no: int = 1

    @property
    def key(self) -> dict[str, Any]:
        return {"t": self.tenant, "g": self.goal, "p": self.phase, "n": self.no}


class Refused(NamedTuple):
    """How PostgreSQL refused. ``privilege`` tells a missing right from a policy: both are 42501."""

    state: str
    constraint: str | None
    privilege: bool


DENIED = Refused("42501", None, True)  # no such right
POLICY = Refused("42501", None, False)  # the right is there, the policy refuses the row


def run_sql(engine: Engine, sql: str, params: dict[str, Any] | None = None, tenant: uuid.UUID | None = None, *,
            commit: bool = False) -> int | Refused:  # fmt: skip
    """The number of rows, or how it was refused. Rolled back, except with ``commit``.

    The read-only setting of the monitor is switched off first, as any session may."""
    with engine.connect() as c:
        c.execute(text("SET default_transaction_read_only = off"))
        c.commit()
        try:
            if tenant is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
            count = c.execute(text(sql), params or {}).rowcount
            if commit:
                c.commit()
            return count
        except exc.DBAPIError as e:
            assert isinstance(e.orig, psycopg.Error)
            message = e.orig.diag.message_primary or ""
            return Refused(str(e.orig.sqlstate), e.orig.diag.constraint_name, message.startswith("permission denied"))
        finally:
            c.rollback()


RUN_COLUMNS = {
    "agent": "revenue_director", "agent_version": "director@1", "model_id": "mock-1", "prompt_revision": "prompt@1",
    "release_hash": HASH, "rights": ["goal.read"], "estimate_minor": 410,
}  # fmt: skip


def run_row(run: Run, **overrides: Any) -> dict[str, Any]:
    row = {**dict(zip(KEY, run, strict=True)), **RUN_COLUMNS}
    if run.phase != "plan":
        row["agent"] = "research"
    return row | {"day_start": "2026-12-26T18:30:00Z", "month_start": "2026-11-30T18:30:00Z"} | overrides


def insert(table: str, row: dict[str, Any]) -> str:
    """An INSERT with the names of ``row`` as binds."""
    json = {"answer", "plan", "arguments", "result"}
    values = ", ".join(f"CAST(:{c} AS jsonb)" if c in json else f":{c}" for c in row)
    return f"INSERT INTO {table} ({', '.join(row)}) VALUES ({values})"


def new_goal(stack: Stack, tenant: uuid.UUID) -> Run:
    """A goal, as the key of its first planning run. The run does not exist yet."""
    return Run(tenant, add_goal(stack, tenant)[0])


def add_run(stack: Stack, run: Run, *, age: float = 0, **overrides: Any) -> Run:
    """A run that was granted ``age`` seconds ago."""
    row = run_row(run, **overrides)
    sql = (
        f"INSERT INTO agent_runs ({', '.join(row)}, created_at, expires_at)"
        f" SELECT {', '.join(f'CAST(:{c} AS {_TYPES.get(c, 'text')})' for c in row)}, t.x, t.x + interval '450 seconds'"
        " FROM (SELECT clock_timestamp() - make_interval(secs => :age) AS x OFFSET 0) t"
    )
    with tenant_transaction(stack.engines["owner"], run.tenant) as c:
        c.execute(text(sql), row | {"age": age})
    return run


_TYPES = {
    "tenant_id": "uuid", "goal_id": "uuid", "run_no": "integer", "rights": "text[]", "estimate_minor": "bigint",
    "day_start": "timestamptz", "month_start": "timestamptz",
}  # fmt: skip


def add_call(stack: Stack, run: Run, *, age: float = 0, by: str = "agent", finished: bool = False) -> Run:
    """A claim made ``age`` seconds ago; with ``finished``, answered in the same moment."""
    sql = (
        "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by, started_at, finished_at, outcome,"
        " tokens_in, tokens_out, answer) SELECT :t, :g, :p, :n, :by, t.x"
        + (", t.x, 'valid', 10, 20, '{\"secret\": \"text of the model\"}'" if finished else ", NULL, NULL, NULL, NULL, NULL")
        + " FROM (SELECT clock_timestamp() - make_interval(secs => :age) AS x OFFSET 0) t"
    )
    with tenant_transaction(stack.engines["owner"], run.tenant) as c:
        c.execute(text(sql), run.key | {"by": by, "age": age})
    return run


SETTLE = (
    "INSERT INTO usage_settlements (tenant_id, goal_id, phase, run_no, outcome, reserved_minor, charged_minor)"
    " VALUES (:t, :g, :p, :n, :outcome, :reserved, :charged)"
)


def settle(stack: Stack, run: Run, outcome: str = "measured", charged: int = 7, reserved: int = 410) -> int | Refused:
    params = run.key | {"outcome": outcome, "reserved": reserved, "charged": charged}
    return run_sql(stack.engines["app"], SETTLE, params, run.tenant, commit=True)


CLAIM = "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES (:t, :g, :p, :n, 'agent')"


def add_texts(stack: Stack, run: Run) -> None:
    """A plan, a tool call and a decision that belong to the goal of ``run`` (a run of a task)."""
    key = dict(zip(KEY, run, strict=True))
    rows = {
        "goal_plans": {"tenant_id": run.tenant, "goal_id": run.goal, "plan_no": 1, "plan": '{"tasks": []}'},
        "tool_calls": key | {"tool": "read_goal_summary", "arguments": "{}", "result": '{"text": "synthetic"}'},
        "policy_decisions": key | decision_columns(),
    }
    with tenant_transaction(stack.engines["app"], run.tenant) as c:
        for table, row in rows.items():
            c.execute(text(insert(table, row)), row)


def decision_columns(**overrides: Any) -> dict[str, Any]:
    return {
        "decision_phase": "request", "decision": "allow", "tool": "read_goal_summary", "tier": "R0",
        "actor_id": "research@1", "on_behalf_of": "synthetic-principal-1", "policy_version": "policy@0.2.0",
        "arguments_hash": HASH,
    } | overrides  # fmt: skip
