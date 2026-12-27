"""The workflow on a real Temporal dev server and a real PostgreSQL (design sections 3, 5, 6 and 12.2)."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from history_rules import problems
from odd_workflows import MARKER, BrokenWorkflow, ForgedWorkflow
from orchestrator_testkit import SUGGEST_AFTER, Stack, scheduled, state, until
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from temporalio import activity, workflow
from temporalio.api.common.v1 import Payload, WorkflowExecution
from temporalio.api.workflowservice.v1 import ResetWorkflowExecutionRequest
from temporalio.client import WorkflowExecutionStatus, WorkflowFailureError, WorkflowHandle
from temporalio.common import RawValue
from temporalio.exceptions import ApplicationError

from revenueos_contracts import GOAL_CHANGED_SIGNAL, GOAL_TASK_QUEUE, GoalRef, Snapshot, goal_workflow_id
from revenueos_orchestrator.goal_workflow import GoalWorkflow
from revenueos_orchestrator.timers import GoalTimers, set_timers
from revenueos_persistence import new_id, tenant_transaction

ALL_KEYS = ["planning:1", "step:1", "step:2", "step:3"]
STARTED = ["1:goal.created", "2:goal.planning_started"]
D65 = pytest.mark.xfail(strict=True, reason="D-65: deadline also from running and blocked; A8")
STEPS = ["read_goal", "start_planning", "read_goal", "synthetic_step", "synthetic_step", "synthetic_step"]


def ended(status: WorkflowExecutionStatus) -> Callable[[WorkflowHandle[Any, Any]], Any]:
    async def check(handle: WorkflowHandle[Any, Any]) -> bool:
        return (await handle.describe()).status == status

    return check


completed, cancelled = ended(WorkflowExecutionStatus.COMPLETED), ended(WorkflowExecutionStatus.CANCELED)
running = ended(WorkflowExecutionStatus.RUNNING)


async def reads(handle: WorkflowHandle[Any, Any]) -> int:
    return (await scheduled(handle)).count("read_goal")


def fakes(read: Callable[[int], Snapshot]) -> list[Callable[..., Any]]:
    """Activities without a database. ``read`` gets the number of the call."""
    calls = 0

    @activity.defn(name="read_goal")
    def read_goal(_goal: GoalRef) -> Snapshot:
        nonlocal calls
        calls += 1
        return read(calls)

    def forbidden(_input: GoalRef) -> Snapshot:
        raise AssertionError("not expected")

    return [read_goal, *(activity.defn(name=n)(lambda i: forbidden(i)) for n in ("start_planning", "synthetic_step", "fail_goal"))]


# ---- nothing to do, or nothing allowed ---------------------------------------------------------------


def test_the_wrong_id_or_goal_ends_the_workflow_without_an_effect(stack: Stack) -> None:
    async def main() -> None:
        real, other = stack.goal(), stack.goal()
        crossed = GoalRef(tenant_id=stack.tenant(), goal_id=real.goal_id)
        before = [stack.image(g) for g in (real, other)]
        async with stack.workers():
            wrong = [
                await stack.start(real, workflow_id=f"goal/{real.tenant_id}/{new_id()}"),
                await stack.start(real, workflow_id="something-else"),
                await stack.start(other, workflow_id=goal_workflow_id(real.tenant_id, real.goal_id)),
                await stack.start(crossed),
                await stack.start(GoalRef(tenant_id=real.tenant_id, goal_id=new_id())),
            ]
            for handle in wrong:
                await until(lambda h=handle: completed(h))
                assert await scheduled(handle) == ["read_goal"]
                started = [e for e in (await handle.fetch_history()).events if e.HasField("activity_task_started_event_attributes")]
                assert [e.activity_task_started_event_attributes.attempt for e in started] == [1]  # never tried again
        assert [stack.image(g) for g in (real, other)] == before

    asyncio.run(main())


@pytest.mark.parametrize("status", ("completed", "failed", "cancelled"))
def test_a_finished_goal_ends_the_workflow(stack: Stack, status: str) -> None:
    async def main() -> None:
        goal = stack.goal(deadline="-1 second")
        stack.force(goal, status)
        before = stack.image(goal)
        async with stack.workers():
            handle = await stack.start(goal)
            await until(lambda: completed(handle))
        assert await scheduled(handle) == ["read_goal"] and stack.image(goal) == before

    asyncio.run(main())


def test_a_suspended_tenant_gets_nothing_until_it_is_active_again(stack: Stack) -> None:
    """Also no ``failed``, and no fast loop although the deadline has passed (D-54, S03-SEC-14, -22)."""
    set_timers(GoalTimers(read_interval_ms=3_000))

    async def main() -> None:
        tenant = stack.tenant()
        goals = [stack.goal(tenant), stack.goal(tenant, deadline="-1 hour"), stack.goal(tenant, deadline="-1 hour")]
        stack.force(goals[2], "planning")
        stack.set_tenant(tenant, "suspended")
        before = [stack.image(g) for g in goals]
        async with stack.workers():
            handles = [await stack.start(g) for g in goals]
            await asyncio.sleep(7)
            assert [stack.image(g) for g in goals] == before
            for handle in handles:
                assert await reads(handle) in (2, 3) and set(await scheduled(handle)) == {"read_goal"}
            stack.set_tenant(tenant, "active")
            await until(lambda: [stack.status(g)[0] for g in goals] == ["planning", "failed", "failed"])
            await until(lambda: stack.operations(goals[0]) == ALL_KEYS)

    asyncio.run(main())


@pytest.mark.parametrize("status", (
    pytest.param("running", marks=D65), "awaiting_approval", pytest.param("blocked", marks=D65), "paused_budget"))
def test_a_state_of_a_later_stage_is_only_watched(stack: Stack, status: str) -> None:
    async def main() -> None:
        goal = stack.goal(deadline="-1 second")
        stack.force(goal, status)
        before = stack.image(goal)
        async with stack.workers():
            handle = await stack.start(goal)
            await asyncio.sleep(3)
            assert await scheduled(handle) == ["read_goal"] and await running(handle)
        assert stack.image(goal) == before

    asyncio.run(main())


def test_the_content_of_a_signal_is_not_used(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal()
        contents: list[list[Any]] = [[2147483647], [0], [-1], ["text"], [], [None], [{"row_version": 9}], [1, 2], [[1] * 50]]
        async with stack.workers():
            handle = await stack.start(goal)
            await until(lambda: stack.operations(goal) == ALL_KEYS)
            await until(lambda: scheduled_is(handle, STEPS))
            before = stack.image(goal)
            for n, content in enumerate(contents, 1):
                await handle.signal(GOAL_CHANGED_SIGNAL, args=content)
                await until(lambda n=n: scheduled_is(handle, STEPS + ["read_goal"] * n))
            await handle.signal("no_such_signal", 1)
            unreadable = Payload(metadata={"encoding": b"no/such"}, data=b"x")
            await handle.signal(GOAL_CHANGED_SIGNAL, RawValue(unreadable))  # dropped by the SDK
            await asyncio.sleep(1.5)
            assert await scheduled(handle) == STEPS + ["read_goal"] * len(contents)
            assert (await state(handle)).model_dump() == {"status": "planning", "row_version": 2, "steps_done": 3, "parked": False}
            assert stack.image(goal) == before

    asyncio.run(main())


async def scheduled_is(handle: WorkflowHandle[Any, Any], expected: list[str]) -> bool:
    return await scheduled(handle) == expected


def test_a_flood_of_signals_costs_one_read_a_second_and_continues_as_new(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal()
        async with stack.workers():
            handle = await stack.start(goal)
            first_run = (await handle.describe()).run_id
            await until(lambda: stack.operations(goal) == ALL_KEYS)
            begin = time.monotonic()
            for _ in range(20):
                await asyncio.gather(*(handle.signal(GOAL_CHANGED_SIGNAL, 2) for _ in range(50)))
            stack.command(goal, "pause")
            await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            await until(lambda: said(handle, "paused"))
            took = time.monotonic() - begin
            now = await handle.describe()
            assert now.run_id != first_run and now.status == WorkflowExecutionStatus.RUNNING
            client = await stack.client()
            times, run_id, runs = [], first_run, 0
            while run_id:
                events = (await client.get_workflow_handle(handle.id, run_id=run_id).fetch_history()).events
                times += [e.event_time.ToNanoseconds() for e in events
                          if e.activity_task_scheduled_event_attributes.activity_type.name == "read_goal"]  # fmt: skip
                run_id = events[-1].workflow_execution_continued_as_new_event_attributes.new_execution_run_id
                runs += 1
            assert runs > 1 and len(times) <= took + 4  # each run starts with a read; two came before the flood
            assert stack.operations(goal) == ALL_KEYS and stack.events(goal) == [*STARTED, "3:goal.paused"]

    asyncio.run(main())


async def said(handle: WorkflowHandle[Any, Any], status: str) -> bool:
    return (await state(handle)).status == status


# ---- the way of a goal ---------------------------------------------------------------------------------


def test_a_goal_is_planned_once_and_stays_open(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal(intent=MARKER)
        async with stack.workers():
            handle = await stack.start(goal)
            await until(lambda: stack.operations(goal) == ALL_KEYS)
            await asyncio.sleep(1.5)
            for _ in range(100):
                assert (await state(handle)).steps_done == 3
            assert await scheduled(handle) == STEPS and await running(handle)
        assert stack.status(goal) == ("planning", 2) and stack.events(goal) == STARTED  # D-57: never completed
        history = (await handle.fetch_history()).to_json()
        assert problems(history) == [] and MARKER not in history

    asyncio.run(main())


@pytest.mark.parametrize("state_now", ("accepted", "planning", "paused"))
def test_the_deadline_fails_the_goal_without_a_signal(stack: Stack, state_now: str) -> None:
    async def main() -> None:
        goal = stack.goal(deadline="3 seconds")
        if state_now == "paused":
            stack.command(goal, "pause")
        if state_now == "accepted":
            await asyncio.sleep(3)  # it had passed when the workflow started
        async with stack.workers():
            handle = await stack.start(goal)
            await until(lambda: completed(handle), 12)
        version = 2 if state_now == "accepted" else 3
        assert stack.status(goal) == ("failed", version) and stack.events(goal)[-1] == f"{version}:goal.failed"
        assert stack.operations(goal)[0] == f"failed:{version - 1}"

    asyncio.run(main())


def test_a_lost_pause_stops_the_next_step_and_a_lost_resume_is_found(stack: Stack) -> None:
    """No signal at all: S03-SEC-26. The pause comes while step 1 holds the goal."""
    set_timers(GoalTimers(read_interval_ms=2_000))

    async def main() -> None:
        goal = stack.goal()
        commands: list[asyncio.Future[None]] = []
        loop = asyncio.get_running_loop()

        class PauseInStepOne:
            def at(self, point: str, subject: uuid.UUID | None = None) -> None:
                if point == "synthetic_step_slow" and not commands:
                    commands.append(loop.run_in_executor(None, stack.command, goal, "pause"))
                    time.sleep(0.5)

        async with stack.workers(faults=PauseInStepOne()):
            handle = await stack.start(goal)
            await until(lambda: stack.status(goal) == ("paused", 3))
            await asyncio.sleep(3)
            assert stack.operations(goal) == ["planning:1", "step:1"]
            assert await state(handle) and (await state(handle)).steps_done == 1
            stack.command(goal, "resume")
            await until(lambda: stack.operations(goal) == ALL_KEYS)
        ran = await scheduled(handle)
        assert ran.count("synthetic_step") == 4  # 1, 2 refused, 2, 3
        assert stack.status(goal) == ("planning", 4)

    asyncio.run(main())


def test_a_goal_paused_before_its_workflow_starts_waits(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal()
        stack.command(goal, "pause")
        async with stack.workers():
            handle = await stack.start(goal)
            await until(lambda: said(handle, "paused"))
            stack.command(goal, "resume")  # to accepted (D-55)
            await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            await until(lambda: stack.operations(goal) == ["planning:3", "step:1", "step:2", "step:3"])
            stack.command(goal, "cancel")
            await handle.signal(GOAL_CHANGED_SIGNAL, 5)
            await until(lambda: completed(handle))
        assert stack.status(goal) == ("cancelled", 5)

    asyncio.run(main())


# ---- trouble -------------------------------------------------------------------------------------------


def test_cancel_terminate_and_reset_from_outside_repeat_nothing(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal()
        async with stack.workers():
            handle = await stack.start(goal)
            await until(lambda: scheduled_is(handle, STEPS))
            await until(lambda: stack.operations(goal) == ALL_KEYS)
            before = stack.image(goal)

            client = await stack.client()
            run_id = (await handle.describe()).run_id
            await client.workflow_service.reset_workflow_execution(
                ResetWorkflowExecutionRequest(
                    namespace="default", workflow_execution=WorkflowExecution(workflow_id=handle.id, run_id=run_id),
                    workflow_task_finish_event_id=4, request_id=str(uuid.uuid4()), reason="test",
                )
            )  # fmt: skip
            again = client.get_workflow_handle(handle.id)
            await until(lambda: done_steps(again, run_id))
            assert stack.image(goal) == before

            await again.cancel()
            await until(lambda: cancelled(again))
            with pytest.raises(WorkflowFailureError):
                await again.result()
            third = await stack.start(goal)
            await until(lambda: done_steps(third, run_id))
            await third.terminate()
            fourth = await stack.start(goal)
            await until(lambda: done_steps(fourth, run_id))
        assert stack.image(goal) == before

    asyncio.run(main())


async def done_steps(handle: WorkflowHandle[Any, Any], not_run: str) -> bool:
    return (await handle.describe()).run_id != not_run and (await state(handle)).steps_done == 3


@pytest.mark.parametrize("moment", ("parked", "retrying"))
def test_an_outside_cancel_ends_the_run_at_any_moment(stack: Stack, moment: str) -> None:
    async def main() -> None:
        def read(_n: int) -> Snapshot:
            raise ApplicationError("away", non_retryable=moment == "parked")

        async with stack.workers(activities=fakes(read)):
            handle = await stack.start(stack.goal())
            await until(lambda: is_parked(handle)) if moment == "parked" else await asyncio.sleep(1)
            await handle.cancel()
            await until(lambda: cancelled(handle), 5)

    asyncio.run(main())


async def is_parked(handle: WorkflowHandle[Any, Any]) -> bool:
    return (await state(handle)).parked


def test_trouble_parks_the_workflow_and_it_goes_on(stack: Stack) -> None:
    set_timers(GoalTimers(park_ms=2_000))

    async def main() -> None:
        goal = stack.goal()

        def read(n: int) -> Snapshot:
            if n <= 2:
                raise ApplicationError(MARKER, non_retryable=True)
            return Snapshot(outcome="read", status="paused", row_version=5, seconds_left=1000)

        async with stack.workers(activities=fakes(read)):
            handle = await stack.start(goal)
            await until(lambda: is_parked(handle))
            for _ in range(5):
                await handle.signal(GOAL_CHANGED_SIGNAL, 1)  # does not shorten the time
            await until(lambda: said(handle, "paused"))
            assert not await is_parked(handle)
            assert await reads(handle) == 3 or await reads(handle) == 4  # the signals may cause one more
        events = (await handle.fetch_history()).events
        assert MARKER not in str(events)
        times = [e.event_time.ToNanoseconds() for e in events if e.HasField("activity_task_scheduled_event_attributes")]
        assert times[1] - times[0] > 2e9 and times[2] - times[1] > 2e9
        assert stack.status(goal) == ("accepted", 1)

    asyncio.run(main())


def test_no_error_text_reaches_the_history_or_the_log(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """SR-120: a database error carries its SQL and parameters, in itself and in its cause."""
    caplog.set_level(logging.DEBUG)

    async def main() -> None:
        goal = stack.goal()

        def read(n: int) -> Snapshot:
            if n == 1:
                try:
                    with tenant_transaction(stack.owner, goal.tenant_id) as c:
                        c.execute(text("INSERT INTO tenants (id, legal_name) VALUES (:i, :n)"), {"i": goal.tenant_id, "n": MARKER})
                except IntegrityError as e:
                    assert MARKER in str(e)
                    raise RuntimeError(f"second {MARKER}") from e
            return Snapshot(outcome="read", status="paused", row_version=5, seconds_left=1000)

        async with stack.workers(activities=fakes(read)):
            handle = await stack.start(goal)
            await until(lambda: said(handle, "paused"))
        history = (await handle.fetch_history()).to_json()
        assert problems(history) == [] and '"activity_failed"' in history and '"RuntimeError"' in history
        assert MARKER not in history and "File" not in history and "/revenueos_orchestrator/" not in history

    asyncio.run(main())
    assert "Completing activity as failed" in caplog.text and MARKER not in caplog.text


def test_an_error_in_a_workflow_task_has_no_text_either(stack: Stack) -> None:
    async def main() -> None:
        async with stack.workflow_worker(BrokenWorkflow):
            handle = await stack.start(stack.goal())

            async def failed_once() -> bool:
                return "WORKFLOW_TASK_FAILED" in (await handle.fetch_history()).to_json()

            await until(failed_once)
        history = (await handle.fetch_history()).to_json()
        assert MARKER not in history and problems(history) == [] and "ValueError" in history
        assert await running(handle)  # a wrong version stops the workflow, it does not fail it
        async with stack.workers():  # with corrected code it goes on
            await until(lambda: said(handle, "planning"))

    asyncio.run(main())


def test_an_input_that_does_not_fit_is_never_tried_again(stack: Stack) -> None:
    async def main() -> None:
        async with stack.workflow_worker(ForgedWorkflow), stack.activity_worker():
            client = await stack.client()
            handle = await client.start_workflow("Forged", id=f"forged-{uuid.uuid4()}", task_queue=GOAL_TASK_QUEUE)
            with pytest.raises(WorkflowFailureError):
                await handle.result()
        history = (await handle.fetch_history()).to_json()
        assert history.count('"invalid_input"') >= 2 and '"attempt": 2' not in history

    asyncio.run(main())


def test_one_signal_one_query_and_no_update() -> None:
    d = workflow._Definition.must_from_class(GoalWorkflow)
    assert (d.name, set(d.signals), set(d.queries), set(d.updates)) == ("GoalWorkflow", {"goal_changed"}, {"state"}, set())
    assert d.sandboxed and SUGGEST_AFTER > 50
