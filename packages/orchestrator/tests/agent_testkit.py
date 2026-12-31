"""The model side for the tests of this package: a script instead of a model, written with the real agent role.

The real ``call_model`` belongs to ``packages/agents``, which this package may not import. This one keeps to the same
database rules, because the policies of migration 0005 enforce them, and it can lie where the real one does not.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from orchestrator_testkit import Stack, run_activity
from sqlalchemy import text
from temporalio import activity
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from revenueos_contracts import AGENT_TASK_QUEUE, GoalRef, ModelCallInput, RunAnswer
from revenueos_orchestrator.failures import FixedErrorInterceptor
from revenueos_persistence import tenant_transaction

BOTH = ["read_goal_summary", "read_synthetic_accounts"]
ACCOUNTS = {"kind": "tool_request", "tool": "read_synthetic_accounts", "arguments": {"limit": 3}}
SUMMARY = {"kind": "tool_request", "tool": "read_goal_summary", "arguments": {}}
DONE = {"kind": "finish", "result": "done"}
CANNOT_DO = {"kind": "finish", "result": "cannot_do"}
CLARIFY = {"kind": "needs_clarification", "questions": ["target_market_unclear"]}
CANNOT_PLAN = {"kind": "cannot_plan", "reason": "outside_scope"}

Script = Callable[[str, int], Any]


def task(no: int = 1, *, agent: str = "research", tools: list[str] | None = None, calls: int = 3, after: tuple[int, ...] = ()) -> Any:
    return {"no": no, "agent": agent, "depends_on": list(after), "tools": BOTH if tools is None else tools, "max_calls": calls,
            "evidence": ["goal_summary"]}  # fmt: skip


def plan(*tasks: Any) -> dict[str, Any]:
    return {"kind": "plan", "tasks": list(tasks or [task()])}


def good(phase: str, _run_no: int) -> Any:
    """Two tasks with one tool each."""
    if phase == "plan":
        return plan(task(1), task(2, agent="qualification", tools=["read_goal_summary"], after=(1,)))
    return {"task:1:1": ACCOUNTS, "task:2:1": SUMMARY}.get(phase, DONE)


def claim(stack: Stack, goal: GoalRef, phase: str, run_no: int) -> None:
    with tenant_transaction(stack.agent, goal.tenant_id) as c:
        c.execute(
            text("INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES (:t, :g, :p, :n, 'agent')"),
            {"t": goal.tenant_id, "g": goal.goal_id, "p": phase, "n": run_no},
        )


def finish(stack: Stack, goal: GoalRef, phase: str, run_no: int, said: Any, tokens: tuple[int | None, int | None] = (100, 100)) -> str:
    """``said``: an answer, ``"stopped"``, or the code of a refusal. Returns the outcome."""
    outcome = "valid" if isinstance(said, dict) else "stopped" if said == "stopped" else "invalid"
    if said in ("model_error", "model_timeout", "stopped"):
        tokens = (None, None)
    with tenant_transaction(stack.agent, goal.tenant_id) as c:
        changed = c.execute(
            text("UPDATE model_calls SET finished_at = clock_timestamp(), outcome = :o, refusal_code = :c, tokens_in = :i,"
                 " tokens_out = :u, answer = CAST(:a AS jsonb) WHERE goal_id = :g AND phase = :p AND run_no = :n"),
            {"g": goal.goal_id, "p": phase, "n": run_no, "o": outcome, "c": said if outcome == "invalid" else None,
             "i": tokens[0], "u": tokens[1], "a": json.dumps(said) if outcome == "valid" else None},
        ).rowcount  # fmt: skip
        assert changed == 1
    return outcome


def call(stack: Stack, goal: GoalRef, said: Any, phase: str = "plan", run_no: int = 1, *, settled: str | None = None, **kw: Any) -> None:
    """Reserve, claim, answer, settle. ``said`` may also be ``"lost"`` or ``"not_started"``."""
    run = run_activity(stack, "reserve_run", goal)
    assert (run.outcome, run.phase, run.run_no) == ("reserved", phase, run_no), run
    expected = settled or {"stopped": "stopped", "lost": "unknown", "model_error": "unknown", "model_timeout": "unknown",
                           "not_started": "not_started"}.get(said if isinstance(said, str) else "", "measured")  # fmt: skip
    if said != "not_started":
        claim(stack, goal, phase, run_no)
        if said == "lost":
            age(stack, goal, 151)
        else:
            finish(stack, goal, phase, run_no, said, **kw)
    assert run_activity(stack, "settle_run", goal).outcome == expected


def age(stack: Stack, goal: GoalRef, seconds: float) -> None:
    """Every run and call of the goal, and its state, are this much older. Written by the owner."""
    back = f"- make_interval(secs => {seconds})"
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        for sql in (f"UPDATE goals SET status_entered_at = status_entered_at {back} WHERE id = :g",
                    f"UPDATE agent_runs SET created_at = created_at {back}, expires_at = expires_at {back} WHERE goal_id = :g",
                    f"UPDATE model_calls SET started_at = started_at {back}, finished_at = finished_at {back} WHERE goal_id = :g"):  # fmt: skip
            c.execute(text(sql), {"g": goal.goal_id})


class Agent:
    """``call_model`` as an activity. ``script(phase, run_no)`` gives an answer, or a word:

    ``hang``: works until the database says no; ``silent``: the same without a heartbeat and without a look at the database;
    ``lost``: claims and fails; ``refuse``: does not claim; or as in ``finish``.
    """

    def __init__(self, stack: Stack, script: Script = good) -> None:
        self.stack, self.script = stack, script
        self.calls: list[tuple[str, int]] = []

    @activity.defn(name="call_model")
    async def call_model(self, run: ModelCallInput) -> RunAnswer:
        goal = GoalRef(tenant_id=run.tenant_id, goal_id=run.goal_id)
        said = self.script(run.phase, run.run_no)
        if said == "refuse" or not await asyncio.to_thread(self._allowed, goal):
            return RunAnswer(outcome="not_claimed")
        await asyncio.to_thread(claim, self.stack, goal, run.phase, run.run_no)
        self.calls.append((run.phase, run.run_no))
        if said == "lost":
            raise ApplicationError("lost", non_retryable=True)
        if said == "silent":
            await asyncio.sleep(3600)  # until the worker stops
        while said == "hang":
            activity.heartbeat()
            await asyncio.shield(asyncio.sleep(0.2))
            if not await asyncio.to_thread(self._allowed, goal):
                said = "stopped"
        return RunAnswer(outcome=await asyncio.to_thread(finish, self.stack, goal, run.phase, run.run_no, said))

    def _allowed(self, goal: GoalRef) -> bool:
        with tenant_transaction(self.stack.agent, goal.tenant_id) as c:
            sql = """SELECT t.status = 'active' AND g.status IN ('planning', 'running') AND g.deadline > clock_timestamp()
                       FROM goals g JOIN tenants t ON t.id = g.tenant_id WHERE g.id = :g"""
            return bool(c.execute(text(sql), {"g": goal.goal_id}).scalar_one_or_none())  # ``None``: no open run

    @asynccontextmanager
    async def worker(self) -> AsyncIterator[Agent]:
        client = await self.stack.client("revenueos-agent-worker")
        async with Worker(client, task_queue=AGENT_TASK_QUEUE, activities=[self.call_model], interceptors=[FixedErrorInterceptor()]):
            yield self


@asynccontextmanager
async def all_workers(stack: Stack, script: Script = good, **kw: Any) -> AsyncIterator[Agent]:
    """The three workers of S04. ``kw`` as in ``Stack.workers``."""
    async with stack.workers(**kw), Agent(stack, script).worker() as agent:
        yield agent
