#!/usr/bin/env python3
"""Records the histories of the replay test from real runs on a throwaway stack (S03 design section 10, S04 design section 15).

``record_histories.py [CASE ...]`` writes ``histories/<contract version>/<case>.json``; without a name, every case that has
no file yet. A file that exists is never written again: it stands for the workflows that are open while new code arrives.
Synthetic data and a scripted model only. Those of 0.5.0 came from this file as S03 delivered it (commit 8ec51bf).
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from collections.abc import Awaitable, Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import s03_workflow
from agent_testkit import Script, age, all_workers, good
from history_rules import problems
from orchestrator_testkit import Stack, state, until
from temporalio.client import WorkflowExecutionStatus, WorkflowHandle

from revenueos_contracts import GOAL_CHANGED_SIGNAL, GoalRef
from revenueos_orchestrator.timers import GoalTimers, set_timers

HISTORIES = Path(__file__).parent / "histories" / version("revenueos-contracts")
Handle = WorkflowHandle[Any, Any]


def first(said: Any, phase: str = "plan") -> Script:
    """``said`` in the first call of ``phase``, and good answers in all others."""
    return lambda p, n: said if (p, n) == (phase, 1) else good(p, n)


async def done(stack: Stack, goal: GoalRef) -> None:
    await until(lambda: "used:task:2:2:1" in stack.operations(goal), 90)


async def status(stack: Stack, goal: GoalRef, wanted: str) -> None:
    await until(lambda: stack.status(goal)[0] == wanted, 60)


async def closed(handle: Handle) -> None:
    async def is_closed() -> bool:
        return (await handle.describe()).status == WorkflowExecutionStatus.COMPLETED

    await until(is_closed, 60)


async def plan_and_tasks(stack: Stack) -> Handle:
    goal = stack.goal()
    async with all_workers(stack):
        handle = await stack.start(goal)
        await done(stack, goal)
        await asyncio.sleep(3)  # one periodic read
    return handle


async def invalid_twice(stack: Stack) -> Handle:
    goal = stack.goal()
    async with all_workers(stack, lambda *_: "schema"):
        handle = await stack.start(goal)
        await status(stack, goal, "blocked")
        await asyncio.sleep(3)
    return handle


async def budget_pause_and_resume(stack: Stack) -> Handle:
    """No money for the second call. The plan that costs too much is ``plan_too_expensive``."""
    goal = stack.goal(limit=414)
    async with all_workers(stack, first("schema")):
        handle = await stack.start(goal)
        await status(stack, goal, "paused_budget")
        await asyncio.sleep(3)
        stack.set_goal(goal, "max_model_spend_minor = 50000")  # no command of S04 raises it
        stack.command(goal, "resume")
        await handle.signal(GOAL_CHANGED_SIGNAL, 5)
        await done(stack, goal)
    return handle


async def budget_expired(stack: Stack) -> Handle:
    goal = stack.goal(limit=414)
    async with all_workers(stack, first("schema")):
        handle = await stack.start(goal)
        await status(stack, goal, "paused_budget")
        await asyncio.sleep(3)
        stack.set_goal(goal, "status_entered_at = now() - interval '7 days'")
        await closed(handle)
    return handle


async def plan_too_expensive(stack: Stack) -> Handle:
    """A resume that comes too early, and one with enough money. One planning call in all."""
    goal = stack.goal(limit=1_000)
    async with all_workers(stack) as agent:
        handle = await stack.start(goal)
        await status(stack, goal, "paused_budget")
        await asyncio.sleep(3)
        for state_no, limit in ((4, 1_000), (6, 50_000)):
            stack.set_goal(goal, "max_model_spend_minor = :m", m=limit)  # no command of S04 raises it
            stack.command(goal, "resume")
            await handle.signal(GOAL_CHANGED_SIGNAL, state_no)
            await until(lambda v=state_no: stack.status(goal)[1] > v, 60)
        await done(stack, goal)
        assert agent.calls.count(("plan", 1)) == 1 and ("plan", 2) not in agent.calls
    return handle


async def pause_in_call(stack: Stack) -> Handle:
    goal = stack.goal()
    async with all_workers(stack, first("hang", "task:1:1")) as agent:
        handle = await stack.start(goal)
        await until(lambda: ("task:1:1", 1) in agent.calls, 60)
        stack.command(goal, "pause")
        await handle.signal(GOAL_CHANGED_SIGNAL, 4)
        await asyncio.sleep(4)
        stack.command(goal, "resume")
        await handle.signal(GOAL_CHANGED_SIGNAL, 5)
        await done(stack, goal)
    return handle


async def heartbeat_lost(stack: Stack) -> Handle:
    goal = stack.goal()
    async with all_workers(stack, first("silent")) as agent:
        handle = await stack.start(goal)
        await until(lambda: agent.calls == [("plan", 1)])
        await asyncio.sleep(25)
        age(stack, goal, 151)
        await handle.signal(GOAL_CHANGED_SIGNAL, 2)
        await done(stack, goal)
    return handle


async def taken_over(stack: Stack) -> Handle:
    """Begun by the workflow of S03, which left the goal in ``planning`` with its three steps."""
    goal = stack.goal()
    async with stack.workflow_worker(s03_workflow.GoalWorkflow), stack.activity_worker():
        handle = await stack.start(goal)

        async def idle() -> bool:
            return (await state(handle)).steps_done == 3

        await until(idle, 60)
        await asyncio.sleep(3)
    async with all_workers(stack):
        await done(stack, goal)
    return handle


async def cancelled_with_open_call(stack: Stack) -> Handle:
    """Nobody knows how the call ended, so the workflow stays until it is settled."""
    goal = stack.goal()
    async with all_workers(stack, first("lost")) as agent:
        handle = await stack.start(goal)
        await until(lambda: agent.calls == [("plan", 1)])
        await asyncio.sleep(2)
        stack.command(goal, "cancel")
        await handle.signal(GOAL_CHANGED_SIGNAL, 3)
        await asyncio.sleep(3)
        age(stack, goal, 151)
        await handle.signal(GOAL_CHANGED_SIGNAL, 3)
        await closed(handle)
    return handle


CASES: dict[str, Callable[[Stack], Awaitable[Handle]]] = {
    f.__name__: f
    for f in (plan_and_tasks, invalid_twice, budget_pause_and_resume, budget_expired, plan_too_expensive, pause_in_call, heartbeat_lost, taken_over,
              cancelled_with_open_call)  # fmt: skip
}


async def record(stack: Stack, name: str) -> None:
    handle = await CASES[name](stack)
    history = (await handle.fetch_history()).to_json()
    if found := problems(history):
        raise SystemExit(f"{name}: {found}")
    HISTORIES.mkdir(parents=True, exist_ok=True)
    with (HISTORIES / f"{name}.json").open("x", encoding="utf-8") as f:  # never overwrites
        f.write(json.dumps(json.loads(history), indent=1) + "\n")
    print(f"recorded {name}", flush=True)


def main(names: list[str]) -> None:
    wanted = names or [n for n in CASES if not (HISTORIES / f"{n}.json").exists()]
    set_timers(GoalTimers(read_interval_ms=2_000, park_ms=2_000))  # replayed later with the real ones
    with tempfile.TemporaryDirectory() as work:
        stack = Stack(Path(work), suggest_after=5_000)  # each case in one history
        try:
            stack.up()
            for name in wanted:  # one after the other: they share the task queues
                asyncio.run(record(stack, name))
        finally:
            stack.down()


if __name__ == "__main__":
    main(sys.argv[1:])
