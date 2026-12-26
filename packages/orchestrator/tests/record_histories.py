#!/usr/bin/env python3
"""Records the histories of the replay test from real runs on a throwaway stack (design section 10).

``record_histories.py [CASE ...]`` writes ``histories/<contract version>/<case>.json``; without a name, every case that has
no file yet. A file that exists is never written again: it stands for the workflows that are open while new code arrives.
Synthetic data only. The case ``parked`` waits for ten real attempts, about four minutes.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

from history_rules import problems
from orchestrator_testkit import APP, Stack, state, until
from sqlalchemy import create_engine
from temporalio.client import WorkflowExecutionStatus, WorkflowHandle

from revenueos_contracts import GOAL_CHANGED_SIGNAL
from revenueos_orchestrator.timers import GoalTimers, set_timers
from revenueos_persistence.dsn import to_sqlalchemy_url

HISTORIES = Path(__file__).parent / "histories" / version("revenueos-contracts")
Handle = WorkflowHandle[Any, Any]


async def steps(handle: Handle, n: int = 3) -> None:
    async def done() -> bool:
        return (await state(handle)).steps_done >= n

    await until(done, 60)


async def closed(handle: Handle, status: WorkflowExecutionStatus = WorkflowExecutionStatus.COMPLETED) -> None:
    async def is_closed() -> bool:
        return (await handle.describe()).status == status

    await until(is_closed, 60)


async def normal(stack: Stack) -> Handle:
    async with stack.workers():
        handle = await stack.start(stack.goal())
        await steps(handle)
        await asyncio.sleep(3)  # one periodic read
    return handle


async def pause_resume(stack: Stack) -> Handle:
    goal = stack.goal()

    class PauseInStepOne:
        paused = False

        def at(self, point: str, subject: uuid.UUID | None = None) -> None:
            if point == "synthetic_step_kill_after_commit" and not self.paused:
                self.paused = True
                stack.command(goal, "pause")

    async with stack.workers(faults=PauseInStepOne()):
        handle = await stack.start(goal)
        await until(lambda: stack.status(goal) == ("paused", 3))
        await handle.signal(GOAL_CHANGED_SIGNAL, 3)
        await asyncio.sleep(3)
        stack.command(goal, "resume")
        await handle.signal(GOAL_CHANGED_SIGNAL, 4)
        await steps(handle)
    return handle


async def cancel(stack: Stack) -> Handle:
    goal = stack.goal()
    async with stack.workers():
        handle = await stack.start(goal)
        await steps(handle)
        stack.command(goal, "cancel")
        await handle.signal(GOAL_CHANGED_SIGNAL, 3)
        await closed(handle)
    return handle


async def outside_cancel(stack: Stack) -> Handle:
    async with stack.workers():
        handle = await stack.start(stack.goal())
        await steps(handle)
        await handle.cancel()
        await closed(handle, WorkflowExecutionStatus.CANCELED)
    return handle


async def deadline(stack: Stack) -> Handle:
    async with stack.workers():
        handle = await stack.start(stack.goal(deadline="5 seconds"))
        await closed(handle)
    return handle


async def retry(stack: Stack) -> Handle:
    class FailOnce:
        failed = False

        def at(self, point: str, subject: uuid.UUID | None = None) -> None:
            if point == "synthetic_step_kill_before_commit" and not self.failed:
                self.failed = True
                raise RuntimeError("synthetic trouble")

    async with stack.workers(faults=FailOnce()):
        handle = await stack.start(stack.goal())
        await steps(handle)
    return handle


async def parked(stack: Stack) -> Handle:
    nowhere = create_engine(to_sqlalchemy_url(stack.dsn(APP).replace(f":{stack.port}/", ":1/")))
    async with stack.workflow_worker():
        async with stack.activity_worker(engine=nowhere):
            handle = await stack.start(stack.goal())

            async def is_parked() -> bool:
                return (await state(handle)).parked

            await until(is_parked, 400)
        async with stack.activity_worker():
            await steps(handle)
    return handle


async def continue_as_new(stack: Stack) -> Handle:
    """The history of the first run, which ends with the new one."""
    async with stack.workers():
        handle = await stack.start(stack.goal())
        run_id = (await handle.describe()).run_id
        await steps(handle)
        for _ in range(30):
            await handle.signal(GOAL_CHANGED_SIGNAL, 2)

        async def continued() -> bool:
            return (await handle.describe()).run_id != run_id

        await until(continued, 60)
    return (await stack.client()).get_workflow_handle(handle.id, run_id=run_id)


CASES: dict[str, Callable[[Stack], Awaitable[Handle]]] = {
    f.__name__: f for f in (normal, pause_resume, cancel, outside_cancel, deadline, retry, parked, continue_as_new)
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
        stack = Stack(Path(work), suggest_after=60)
        try:
            stack.up()
            for name in wanted:  # one after the other: they share one task queue
                asyncio.run(record(stack, name))
        finally:
            stack.down()


if __name__ == "__main__":
    main(sys.argv[1:])
