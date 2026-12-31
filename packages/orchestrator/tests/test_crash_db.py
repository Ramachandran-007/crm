"""Crashes with real processes, SIGKILL at a fixed point (S03 design 12.1: W1 to W4, W4b, W6; S04 design section 9.1).

Not the gate's rows (QA). In each test the goal has to end up exactly as if nothing had happened, except where a call was lost.
"""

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
from agent_testkit import age
from orchestrator_testkit import AGENT, APP, Stack, chain, clean_env, state, until
from temporalio.client import WorkflowHandle

from revenueos_contracts import GOAL_CHANGED_SIGNAL, GoalRef, goal_workflow_id

KEYS = ["plan_accepted:2", "planning:1", "used:plan:1", "used:task:1:2:1", "used:task:2:2:1"]
EVENTS = ["1:goal.created", "2:goal.planning_started", "3:goal.plan_accepted"]
CALLS = [("plan", 1, "measured"), *((f"task:{t}:{c}", 1, "measured") for t in (1, 2) for c in (1, 2))]
# What stands in the database before and after the first effect of each activity: the operations, and the number of runs,
# settlements and tool calls.
EFFECTS: dict[str, tuple[Any, Any]] = {
    "start_planning": (([], 0, 0, 0), (["planning:1"], 0, 0, 0)),
    "reserve_run": ((["planning:1"], 0, 0, 0), (["planning:1"], 1, 0, 0)),
    "settle_run": ((["planning:1"], 1, 0, 0), (["planning:1"], 1, 1, 0)),
    "use_run": ((["planning:1"], 1, 1, 0), (KEYS[:3], 1, 1, 0)),
    "run_tool": ((KEYS[:3], 2, 2, 0), (KEYS[:3], 2, 2, 1)),
}


class Processes:
    def __init__(self, stack: Stack) -> None:
        self.stack, self.all = stack, list[subprocess.Popen[str]]()

    def start(self, kind: str, point: str = "", park_ms: int = 300_000) -> subprocess.Popen[str]:
        where = {"address": self.stack.temporal_address, "dsn": self.stack.dsn(APP), "agent_dsn": self.stack.dsn(AGENT)}
        env = clean_env() | {"TEST_STACK": json.dumps(where), "TEST_POINT": point, "TEST_PARK_MS": str(park_ms)}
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


async def attempts(stack: Stack, handle: WorkflowHandle[Any, Any], run_id: str) -> dict[str, int]:
    """The highest attempt of each activity in all runs of the workflow."""
    highest = dict[str, int]()
    for history in await chain(stack, handle, run_id):
        names = {}
        for e in history.events:
            if e.HasField("activity_task_scheduled_event_attributes"):
                names[e.event_id] = e.activity_task_scheduled_event_attributes.activity_type.name
            elif e.HasField("activity_task_started_event_attributes"):
                a = e.activity_task_started_event_attributes
                name = names[a.scheduled_event_id]
                highest[name] = max(highest.get(name, 0), a.attempt)
    return highest


def settled(stack: Stack, goal: GoalRef) -> list[tuple[str, int, str]]:
    sql = """SELECT s.phase, s.run_no, s.outcome FROM usage_settlements s JOIN agent_runs r USING (tenant_id, goal_id, phase, run_no)
              WHERE s.goal_id = :g ORDER BY r.created_at"""
    return [tuple(r) for r in stack.rows(goal, sql)]


def effects(stack: Stack, goal: GoalRef) -> tuple[list[str], int, int, int]:
    ((runs, settlements, tools),) = stack.rows(goal, """SELECT (SELECT count(*) FROM agent_runs WHERE goal_id = :g),
        (SELECT count(*) FROM usage_settlements WHERE goal_id = :g), (SELECT count(*) FROM tool_calls WHERE goal_id = :g)""")  # fmt: skip
    return stack.operations(goal), runs, settlements, tools


def finished(stack: Stack, goal: GoalRef) -> bool:
    return KEYS[-1] in stack.operations(goal)


def check_done(stack: Stack, goal: GoalRef, calls: list[tuple[str, int, str]] = CALLS, keys: list[str] = KEYS) -> None:
    """Everything once: nothing lost and nothing twice."""
    assert (stack.operations(goal), stack.events(goal), stack.status(goal)) == (keys, EVENTS, ("running", 3))
    assert settled(stack, goal) == calls
    assert stack.rows(goal, "SELECT count(*) FROM agent_runs WHERE goal_id = :g") == [(len(calls),)]
    assert stack.rows(goal, "SELECT phase, run_no FROM tool_calls WHERE goal_id = :g ORDER BY 1") == [("task:1:1", 1), ("task:2:1", 1)]
    assert stack.rows(goal, "SELECT count(*), count(DISTINCT decision) FROM policy_decisions WHERE goal_id = :g") == [(4, 1)]
    ((charged, counted),) = stack.rows(goal, """SELECT (SELECT sum(charged_minor) FROM usage_settlements WHERE goal_id = :g),
        (SELECT sum(used_minor) FROM spend_days WHERE tenant_id = :t)""")  # fmt: skip
    assert charged == counted > 0


@pytest.mark.parametrize("moment", ("before_transaction", "before_commit", "after_commit"))
@pytest.mark.parametrize("name", EFFECTS)
def test_a_killed_activity_worker_repeats_no_effect(stack: Stack, processes: Processes, name: str, moment: str) -> None:
    async def main() -> None:
        goal = stack.goal()
        processes.start("workflow")
        processes.start("agent")
        first = processes.start("activity", f"{name}_kill_{moment}")
        handle = await stack.start(goal)
        run_id = str((await handle.describe()).run_id)
        await processes.killed(first)
        before, after = EFFECTS[name]
        if (name, moment) == ("settle_run", "before_transaction"):  # its first call comes before the planning and finds nothing open
            before = EFFECTS["start_planning"][0]
        assert effects(stack, goal) == (after if moment == "after_commit" else before)
        processes.start("activity")
        await until(lambda: finished(stack, goal), 60)
        check_done(stack, goal)
        assert (await attempts(stack, handle, run_id))[name] == 2

    asyncio.run(main())


@pytest.mark.parametrize("moment", ("before_transaction", "before_commit", "after_commit"))
@pytest.mark.parametrize("name", ("fail_goal", "expire_budget_pause"))
def test_a_killed_worker_ends_a_goal_once(stack: Stack, processes: Processes, name: str, moment: str) -> None:
    async def main() -> None:
        goal = stack.goal(deadline="-1 second")
        event, key = "2:goal.failed", "failed:1"
        if name == "expire_budget_pause":
            stack.force(goal, "paused_budget")
            stack.set_goal(goal, "status_entered_at = now() - interval '8 days'")
            event, key = "2:goal.budget_expired", "budget_expired:1"
        processes.start("workflow")
        first = processes.start("activity", f"{name}_kill_{moment}")
        handle = await stack.start(goal)
        run_id = str((await handle.describe()).run_id)
        await processes.killed(first)
        assert stack.operations(goal) == ([key] if moment == "after_commit" else [])
        processes.start("activity")
        await until(lambda: over(handle))
        assert (stack.operations(goal), stack.events(goal)) == ([key], ["1:goal.created", event])
        assert (await attempts(stack, handle, run_id))[name] == 2

    asyncio.run(main())


@pytest.mark.parametrize("moment", ("before_transaction", "before_commit", "after_commit"))
def test_a_killed_worker_pauses_once_for_a_plan_that_costs_too_much(stack: Stack, processes: Processes, moment: str) -> None:
    async def main() -> None:
        goal = stack.goal(limit=1_000)
        processes.start("workflow")
        processes.start("agent")
        first = processes.start("activity", f"use_run_kill_{moment}")
        handle = await stack.start(goal)
        run_id = str((await handle.describe()).run_id)
        await processes.killed(first)
        assert (stack.status(goal)[0] == "paused_budget") == (moment == "after_commit")
        processes.start("activity")

        async def waits() -> bool:
            return (await state(handle)).status == "paused_budget"

        await until(waits, 60)
        assert stack.status(goal) == ("paused_budget", 3) and stack.operations(goal) == ["budget_paused:2", "planning:1"]
        assert stack.events(goal) == [*EVENTS[:2], "3:goal.budget_paused"] and settled(stack, goal) == CALLS[:1]
        assert (await attempts(stack, handle, run_id))["use_run"] == 2

    asyncio.run(main())


async def over(handle: WorkflowHandle[Any, Any]) -> bool:
    return (await handle.describe()).close_time is not None


@pytest.mark.parametrize("name", ("reserve_run", "settle_run", "use_run", "run_tool"))
def test_a_late_attempt_changes_nothing(stack: Stack, processes: Processes, name: str) -> None:
    """S03-SEC-13: the first attempt sleeps 12 s before its transaction; the second one is done long before."""

    async def main() -> None:
        goal = stack.goal()
        processes.start("workflow")
        processes.start("agent")
        holder = processes.start("activity", f"{name}_hold_before_transaction")
        handle = await stack.start(goal)
        run_id = str((await handle.describe()).run_id)
        await until(lambda: finished(stack, goal), 60)
        await asyncio.sleep(6)  # the late attempt has arrived
        check_done(stack, goal)
        assert (await attempts(stack, handle, run_id))[name] == 2 and holder.poll() is None

    asyncio.run(main())


@pytest.mark.parametrize("name", ("reserve_run", "use_run", "run_tool"))
def test_a_killed_workflow_worker_starts_no_second_call(stack: Stack, processes: Processes, name: str) -> None:
    async def main() -> None:
        goal = stack.goal()
        first = processes.start("workflow")
        processes.start("agent")
        processes.start("activity", f"{name}_slow")
        handle = await stack.start(goal)
        run_id = str((await handle.describe()).run_id)
        reached = {"reserve_run": "planning:1", "use_run": "planning:1", "run_tool": "used:plan:1"}[name]
        await until(lambda: reached in stack.operations(goal))
        await asyncio.sleep(2)
        os.kill(first.pid, signal.SIGKILL)
        await asyncio.sleep(3)
        assert not finished(stack, goal)
        processes.start("workflow")
        await until(lambda: finished(stack, goal), 90)
        check_done(stack, goal)
        assert set((await attempts(stack, handle, run_id)).values()) == {1}  # no activity, the calls included, was begun again
        assert (await handle.describe()).close_time is None

    asyncio.run(main())


def test_a_killed_agent_process_loses_one_call_and_nothing_else(stack: Stack, processes: Processes) -> None:
    """After the claim. The heartbeat limit is real (20 s), the limit of the call is shortened by making it older."""

    async def main() -> None:
        goal = stack.goal()
        processes.start("workflow")
        processes.start("activity")
        agent = processes.start("agent", "hang")
        handle = await stack.start(goal)
        await until(lambda: stack.rows(goal, "SELECT 1 FROM model_calls WHERE goal_id = :g") != [])
        await asyncio.sleep(1)
        os.kill(agent.pid, signal.SIGKILL)
        processes.start("agent")
        await asyncio.sleep(25)
        assert settled(stack, goal) == [] and stack.rows(goal, "SELECT count(*) FROM agent_runs WHERE goal_id = :g") == [(1,)]
        age(stack, goal, 151)
        await handle.signal(GOAL_CHANGED_SIGNAL, 2)
        await until(lambda: finished(stack, goal), 60)
        check_done(stack, goal, [("plan", 1, "unknown"), ("plan", 2, "measured"), *CALLS[1:]],
                   [k.replace("used:plan:1", "used:plan:2") for k in KEYS])  # fmt: skip

    asyncio.run(main())


def test_an_agent_process_killed_before_its_claim_costs_nothing(stack: Stack, processes: Processes) -> None:
    async def main() -> None:
        goal = stack.goal()
        processes.start("workflow", park_ms=2_000)
        processes.start("activity")
        agent = processes.start("agent", "kill")
        await stack.start(goal)
        await processes.killed(agent)
        processes.start("agent")
        await until(lambda: finished(stack, goal), 60)
        check_done(stack, goal, [("plan", 1, "not_started"), ("plan", 2, "measured"), *CALLS[1:]],
                   [k.replace("used:plan:1", "used:plan:2") for k in KEYS])  # fmt: skip

    asyncio.run(main())


def test_a_killed_server_keeps_the_run_and_a_lost_volume_repeats_nothing(stack: Stack, processes: Processes) -> None:
    """W4 and W4b. The second start is what the monitor does."""

    async def main() -> None:
        goal = stack.goal()
        for kind in ("workflow", "activity", "agent"):
            processes.start(kind)
        handle = await stack.start(goal)
        run_id = (await handle.describe()).run_id
        await until(lambda: "used:plan:1" in stack.operations(goal))
        stack.compose("kill", "temporal")
        stack.compose("up", "-d", "--wait", "temporal")
        handle = (await stack.client()).get_workflow_handle(handle.id)
        await until(lambda: finished(stack, goal), 90)
        check_done(stack, goal)
        # The same run, or one that continues it as new (the test server suggests that after 200 events).
        begun = (await handle.fetch_history()).events[0].workflow_execution_started_event_attributes
        assert begun.first_execution_run_id == run_id

        before = stack.image(goal)
        stack.compose("rm", "--stop", "--force", "temporal")
        stack.remove_volume()
        stack.compose("up", "-d", "--wait", "temporal")
        with pytest.raises(Exception, match="not found"):
            await (await stack.client()).get_workflow_handle(goal_workflow_id(goal.tenant_id, goal.goal_id)).describe()
        for kind in ("workflow", "activity", "agent"):
            processes.start(kind)
        again = await stack.start(goal)
        await until(lambda: said(again, "running"), 60)
        await asyncio.sleep(3)
        assert stack.image(goal) == before

    asyncio.run(main())


async def said(handle: WorkflowHandle[Any, Any], status: str) -> bool:
    return (await state(handle)).status == status


# ---- the upgrade (S04 design section 15) -----------------------------------------------------------------------


@pytest.mark.parametrize("when", ("between two steps", "idle", "paused"))
def test_a_goal_of_s03_goes_on_with_the_new_code(stack: Stack, processes: Processes, when: str) -> None:
    """The old workflow is a word-for-word copy. The steps of a turn that had begun are finished, and then S04 plans the goal."""

    async def main() -> None:
        goal = stack.goal()
        old = processes.start("s03_workflow")
        slow = processes.start("activity", "synthetic_step_slow" if when == "between two steps" else "")
        handle = await stack.start(goal)
        steps = 1 if when == "between two steps" else 3
        await until(lambda: f"step:{steps}" in stack.operations(goal))
        events, version = list(EVENTS), 2
        if when == "paused":
            stack.command(goal, "pause")
            await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            await until(lambda: said(handle, "paused"))
        os.kill(old.pid, signal.SIGKILL)
        os.kill(slow.pid, signal.SIGKILL)
        await asyncio.sleep(1)
        assert steps == 3 or "step:3" not in stack.operations(goal)
        for kind in ("workflow", "activity", "agent"):
            processes.start(kind)
        if when == "paused":
            await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            await asyncio.sleep(3)
            assert settled(stack, goal) == []
            stack.command(goal, "resume")
            events, version = [*EVENTS[:2], "3:goal.paused", "4:goal.resumed", "5:goal.plan_accepted"], 4
        await handle.signal(GOAL_CHANGED_SIGNAL, 4)
        await until(lambda: finished(stack, goal), 90)
        assert stack.operations(goal) == sorted([*(k.replace(":2", f":{version}") if k.startswith("plan_a") else k for k in KEYS),
                                                 "step:1", "step:2", "step:3"])  # fmt: skip
        assert settled(stack, goal) == CALLS and stack.events(goal) == events

    asyncio.run(main())
