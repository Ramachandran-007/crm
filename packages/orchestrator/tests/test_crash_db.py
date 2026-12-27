"""Crashes with real processes, SIGKILL at a fixed point (design 12.1: W1 to W4, W4b, W6). Not the gate's rows (T8)."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from orchestrator_testkit import APP, Stack, clean_env, scheduled, state, until
from temporalio.client import WorkflowHandle

from revenueos_contracts import goal_workflow_id

ALL_KEYS = ["planning:1", "step:1", "step:2", "step:3"]
STARTED = ["1:goal.created", "2:goal.planning_started"]


class Processes:
    def __init__(self, stack: Stack) -> None:
        self.stack, self.all = stack, list[subprocess.Popen[str]]()

    def start(self, kind: str, point: str = "") -> subprocess.Popen[str]:
        env = clean_env() | {
            "TEST_STACK": json.dumps({"address": self.stack.temporal_address, "dsn": self.stack.dsn(APP)}),
            "TEST_POINT": point,
        }
        program = Path(__file__).with_name("worker_process.py")
        process = subprocess.Popen([sys.executable, str(program), kind], env=env, stdout=subprocess.PIPE, text=True)
        self.all.append(process)
        assert process.stdout is not None and process.stdout.readline() == "ready\n"
        return process

    async def killed(self, process: subprocess.Popen[str]) -> None:
        await until(lambda: process.poll() is not None)
        assert process.returncode == -signal.SIGKILL


@pytest.fixture
def processes(stack: Stack) -> Iterator[Processes]:
    made = Processes(stack)
    yield made
    for process in made.all:
        if process.poll() is None:
            os.kill(process.pid, signal.SIGKILL)
        process.wait()


async def attempts(handle: WorkflowHandle[Any, Any]) -> dict[str, int]:
    """The highest attempt of each activity in the history."""
    names, highest = {}, dict[str, int]()
    for e in (await handle.fetch_history()).events:
        if e.HasField("activity_task_scheduled_event_attributes"):
            names[e.event_id] = e.activity_task_scheduled_event_attributes.activity_type.name
        elif e.HasField("activity_task_started_event_attributes"):
            a = e.activity_task_started_event_attributes
            name = names[a.scheduled_event_id]
            highest[name] = max(highest.get(name, 0), a.attempt)
    return highest


@pytest.mark.parametrize("moment", ("before_transaction", "before_commit", "after_commit"))
@pytest.mark.parametrize("name", ("start_planning", "synthetic_step", "fail_goal"))
def test_a_killed_activity_worker_repeats_no_effect(stack: Stack, processes: Processes, name: str, moment: str) -> None:
    async def main() -> None:
        goal = stack.goal(deadline="-1 second" if name == "fail_goal" else "30 days")
        processes.start("workflow")
        first = processes.start("activity", f"{name}_kill_{moment}")
        handle = await stack.start(goal)
        await processes.killed(first)
        if name == "fail_goal":
            keys, events = ["failed:1"], ["1:goal.created", "2:goal.failed"]
        else:
            keys, events = ALL_KEYS, STARTED
        committed = moment == "after_commit"
        done = {"start_planning": ["planning:1"], "synthetic_step": ["planning:1", "step:1"], "fail_goal": keys}[name]
        assert stack.operations(goal) == (done if committed else done[:-1])
        processes.start("activity")
        await until(lambda: stack.operations(goal) == keys and stack.events(goal) == events)
        if name == "fail_goal":
            await until(lambda: over(handle))
        else:
            await until(lambda: three_steps(handle))
        assert (await attempts(handle))[name] == 2
        assert (stack.operations(goal), stack.events(goal)) == (keys, events)

    asyncio.run(main())


async def three_steps(handle: WorkflowHandle[Any, Any]) -> bool:
    return (await state(handle)).steps_done == 3


async def over(handle: WorkflowHandle[Any, Any]) -> bool:
    return (await handle.describe()).close_time is not None


def test_a_killed_workflow_worker_runs_no_finished_step_again(stack: Stack, processes: Processes) -> None:
    async def main() -> None:
        goal = stack.goal()
        first = processes.start("workflow")
        processes.start("activity", "synthetic_step_slow")
        handle = await stack.start(goal)
        await until(lambda: "step:1" in stack.operations(goal))
        os.kill(first.pid, signal.SIGKILL)
        await asyncio.sleep(3)
        assert "step:3" not in stack.operations(goal)
        processes.start("workflow")
        await until(lambda: three_steps(handle))
        assert set((await attempts(handle)).values()) == {1}
        assert (await scheduled(handle)).count("synthetic_step") == 3 and stack.operations(goal) == ALL_KEYS

    asyncio.run(main())


def test_a_late_attempt_finds_the_key(stack: Stack, processes: Processes) -> None:
    """S03-SEC-13: the first attempt sleeps 12 s before its transaction; the second one is done long before."""

    async def main() -> None:
        goal = stack.goal()
        processes.start("workflow")
        holder = processes.start("activity", "synthetic_step_hold_before_transaction")
        handle = await stack.start(goal)
        await until(lambda: three_steps(handle), 40)
        before = stack.image(goal)
        assert (await attempts(handle))["synthetic_step"] == 2
        await asyncio.sleep(4)  # the late attempt has arrived
        assert stack.image(goal) == before and stack.operations(goal) == ALL_KEYS
        assert holder.poll() is None

    asyncio.run(main())


def test_a_killed_server_keeps_the_run_and_a_lost_volume_repeats_nothing(stack: Stack, processes: Processes) -> None:
    """W4 and W4b. The second start is what the monitor does."""

    async def main() -> None:
        goal = stack.goal()
        processes.start("workflow")
        processes.start("activity", "synthetic_step_slow")
        handle = await stack.start(goal)
        run_id = (await handle.describe()).run_id
        await until(lambda: "step:1" in stack.operations(goal))
        stack.compose("kill", "temporal")
        stack.compose("up", "-d", "--wait", "temporal")
        handle = (await stack.client()).get_workflow_handle(handle.id)
        await until(lambda: three_steps(handle), 60)
        assert (await handle.describe()).run_id == run_id and stack.operations(goal) == ALL_KEYS

        before = stack.image(goal)
        stack.compose("rm", "--stop", "--force", "temporal")
        stack.remove_volume()
        stack.compose("up", "-d", "--wait", "temporal")
        with pytest.raises(Exception, match="not found"):
            await (await stack.client()).get_workflow_handle(goal_workflow_id(goal.tenant_id, goal.goal_id)).describe()
        processes.start("workflow")
        processes.start("activity")
        again = await stack.start(goal)
        await until(lambda: three_steps(again), 60)
        assert stack.image(goal) == before

    asyncio.run(main())
