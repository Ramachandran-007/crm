"""The turns of S04 on a real Temporal and a real PostgreSQL (S04 design sections 2, 5, 9 and 11), with a scripted model.

First what may not happen: work for a goal that was stopped, a second call for one permission, a loop, a text in the history.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import pytest
import revenueos_contracts
from agent_testkit import Agent, Script, age, all_workers, claim, finish, good
from history_rules import problems
from odd_workflows import MARKER
from orchestrator_testkit import NoFaults, Stack, activities_of, chain, names, scheduled, signal_the_end, state, until
from temporalio import activity
from temporalio.client import WorkflowExecutionStatus, WorkflowHandle

from revenueos_contracts import AGENT_TASK_QUEUE, GOAL_CHANGED_SIGNAL, GoalRef, ModelCallInput, RunAnswer
from revenueos_orchestrator.timers import GoalTimers, set_timers

Handle = WorkflowHandle[Any, Any]
CALLS = [("plan", 1), ("task:1:1", 1), ("task:1:2", 1), ("task:2:1", 1), ("task:2:2", 1)]
SOON = GoalTimers(read_interval_ms=2_000, park_ms=2_000)
STEP = ["reserve_run", "call_model", "settle_run", "use_run"]


async def is_(handle: Handle, status: WorkflowExecutionStatus) -> bool:
    return (await handle.describe()).status == status


async def completed(handle: Handle) -> bool:
    return await is_(handle, WorkflowExecutionStatus.COMPLETED)


def settled(stack: Stack, goal: GoalRef) -> list[tuple[str, int, str]]:
    sql = """SELECT s.phase, s.run_no, s.outcome FROM usage_settlements s JOIN agent_runs r USING (tenant_id, goal_id, phase, run_no)
              WHERE s.goal_id = :g ORDER BY r.created_at"""
    return [tuple(r) for r in stack.rows(goal, sql)]


def calls(stack: Stack, goal: GoalRef) -> list[tuple[str, int]]:
    return [tuple(r) for r in stack.rows(goal, "SELECT phase, run_no FROM model_calls WHERE goal_id = :g ORDER BY started_at")]


def tools(stack: Stack, goal: GoalRef) -> list[str]:
    return [r.phase for r in stack.rows(goal, "SELECT phase FROM tool_calls WHERE goal_id = :g ORDER BY phase")]


def finished(stack: Stack, goal: GoalRef) -> bool:
    """The last task is done; the goal stays ``running`` (OD-7)."""
    return "used:task:2:2:1" in stack.operations(goal)


def once(what: Any, phase: str = "plan", rest: Script = good) -> Script:
    """``what`` for the first call of ``phase``."""
    return lambda p, n: what if (p, n) == (phase, 1) else rest(p, n)


# ---- the whole way, and what the history holds -------------------------------------------------------------


@pytest.mark.parametrize("stored", ("good", "a text of the model"))
def test_the_way_of_a_goal_leaves_only_codes_in_the_history(stack: Stack, stored: str) -> None:
    async def main() -> None:
        goal = stack.goal(intent=MARKER, roles=["business_owner"])
        stack.set_goal(goal, "goal_spec = jsonb_set(goal_spec, '{target,region}', to_jsonb(CAST(:m AS text)))", m=MARKER)
        script = good if stored == "good" else once({"note": MARKER})
        async with all_workers(stack, script) as agent:
            handle = await stack.start(goal)
            first = str((await handle.describe()).run_id)
            await until(lambda: finished(stack, goal), 60)
            await asyncio.sleep(3)
            assert await is_(handle, WorkflowExecutionStatus.RUNNING)
        again = [] if stored == "good" else [("plan", 2)]
        assert agent.calls == calls(stack, goal) == [CALLS[0], *again, *CALLS[1:]]
        assert {o for *_, o in settled(stack, goal)} == {"measured"} and tools(stack, goal) == ["task:1:1", "task:2:1"]
        assert stack.status(goal) == ("running", 3)
        assert stack.events(goal) == ["1:goal.created", "2:goal.planning_started", "3:goal.plan_accepted"]
        histories = await chain(stack, handle, first)  # the test server suggests to continue as new after 200 events
        turn, ran = ["read_goal", *STEP], []
        for history in histories:
            of_this_run = names(history)
            assert of_this_run[:2] == ["read_goal", "settle_run"]  # a new run does not know if a call is open
            ran += of_this_run[:1] + of_this_run[2:]
            assert problems(history.to_json()) == [] and MARKER not in history.to_json()
        limits = {(a.retry_policy.maximum_attempts, a.schedule_to_start_timeout.seconds, a.start_to_close_timeout.seconds,
                   a.heartbeat_timeout.seconds, a.task_queue.name) for h in histories for e in h.events
                  if (a := e.activity_task_scheduled_event_attributes).activity_type.name == "call_model"}  # fmt: skip
        assert limits == {(1, 300, 150, 20, AGENT_TASK_QUEUE)}  # one attempt: a repeat needs a new reservation (section 9.2)
        refused = [] if stored == "good" else turn
        assert ran == ["read_goal", "start_planning", *refused, *turn, *turn, "run_tool", *turn, *turn, "run_tool", *turn, "read_goal",
                       "reserve_run"]  # fmt: skip
        assert MARKER not in repr((await handle.describe()).raw_description)

    asyncio.run(main())


# ---- a stop during a call, in each phase (section 9.1) ----------------------------------------------------------


@pytest.mark.parametrize("phase", ("plan", "task:1:1", "task:1:2"))
@pytest.mark.parametrize("stop", ("pause", "cancel", "suspended", "late"))
def test_a_stop_during_a_call(stack: Stack, phase: str, stop: str) -> None:
    """No signal at all. The call ends by itself, is paid, and nothing follows until the goal may go on."""
    set_timers(SOON)

    async def main() -> None:
        goal = stack.goal()
        async with all_workers(stack, once("hang", phase)) as agent:
            handle = await stack.start(goal)
            await until(lambda: (phase, 1) in agent.calls, 60)
            before = stack.status(goal)
            made = len(agent.calls)
            {"suspended": lambda: stack.set_tenant(goal.tenant_id, "suspended"),
             "late": lambda: stack.set_goal(goal, "deadline = now()")}.get(stop, lambda: stack.command(goal, stop))()  # fmt: skip
            await until(lambda: len(settled(stack, goal)) == made, 15)
            assert settled(stack, goal)[-1] == (phase, 1, "stopped")
            if stop in ("cancel", "late"):
                await until(lambda: completed(handle), 15)
                assert stack.status(goal) == ({"cancel": "cancelled", "late": "failed"}[stop], before[1] + 1)
            else:
                image = stack.image(goal)
                await asyncio.sleep(4)
                assert stack.image(goal) == image and len(agent.calls) == made
                if stop == "pause":
                    stack.command(goal, "resume")
                else:
                    stack.set_tenant(goal.tenant_id, "active")
                await until(lambda: finished(stack, goal), 60)
                at = CALLS.index((phase, 1)) + 1
                assert agent.calls == [*CALLS[:at], (phase, 2), *CALLS[at:]]
        assert problems((await handle.fetch_history()).to_json()) == []

    asyncio.run(main())


# ---- a stop between two activities ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ("start_planning", "reserve_run", "settle_run", "use_run", "run_tool"))
@pytest.mark.parametrize("stop", ("pause", "cancel", "suspended", "late"))
def test_a_stop_after_a_commit(stack: Stack, name: str, stop: str) -> None:
    """The next activity sees it, whatever the workflow believes. No signal at all."""
    set_timers(SOON)

    async def main() -> None:
        goal = stack.goal()
        images: list[Any] = []

        class Stop(NoFaults):
            def at(self, point: str, subject: uuid.UUID | None = None) -> None:
                if point != f"{name}_kill_after_commit" or images:
                    return
                if stop == "suspended":
                    stack.set_tenant(goal.tenant_id, stop)
                elif stop == "late":
                    stack.set_goal(goal, "deadline = now()")
                else:
                    stack.command(goal, stop)
                images.append(stack.image(goal))

        async with all_workers(stack, faults=Stop()) as agent:
            handle = await stack.start(goal)
            await until(lambda: bool(images), 60)
            made = len(agent.calls)
            if stop in ("cancel", "late"):
                await until(lambda: completed(handle), 20)
                assert stack.status(goal)[0] == {"cancel": "cancelled", "late": "failed"}[stop]
            else:
                await asyncio.sleep(5)
                kept = 1 if name == "reserve_run" else len(stack.image(goal))  # the run that nobody claimed is closed, for 0 paise
                assert stack.image(goal)[:kept] == images[0][:kept]
                stack.command(goal, "resume") if stop == "pause" else stack.set_tenant(goal.tenant_id, "active")
                assert len(agent.calls) == made
                await until(lambda: finished(stack, goal), 60)
                # An answer that was paid is used and not asked for again. A run that was not claimed is no call.
                assert agent.calls == ([("plan", 2), *CALLS[1:]] if name == "reserve_run" else CALLS)
        if stop in ("cancel", "late"):
            assert len(agent.calls) == made
            assert len(settled(stack, goal)) == len(stack.rows(goal, "SELECT 1 FROM agent_runs WHERE goal_id = :g"))

    asyncio.run(main())


# ---- nobody answers (sections 5.4, 5.5 and 9.2) --------------------------------------------------------------------------


@pytest.mark.parametrize("why", ("no agent process", "not claimed"))
def test_a_run_that_nobody_claims_costs_nothing_and_is_no_loop(stack: Stack, why: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(revenueos_contracts, "CLAIM_WAIT_SECONDS", 2)

    async def main() -> None:
        goal = stack.goal()
        ready = why == "no agent process"
        agent = Agent(stack, lambda p, n: good(p, n) if ready else "refuse")

        async def is_parked() -> bool:
            return (await state(handle)).parked and settled(stack, goal) == [("plan", 1, "not_started")]

        async with stack.workers():
            handle = await stack.start(goal)
            if why == "no agent process":
                await until(is_parked)
                await asyncio.sleep(5)
                assert settled(stack, goal) == [("plan", 1, "not_started")] and stack.status(goal) == ("planning", 2)
                assert (await scheduled(handle)).count("reserve_run") == 1
            async with agent.worker():
                await until(is_parked) if why == "not claimed" else None
                await asyncio.sleep(3)
                assert (await scheduled(handle)).count("reserve_run") == 1 and agent.calls == []
                ready = True
                await handle.signal(GOAL_CHANGED_SIGNAL, 2)
                await until(lambda: finished(stack, goal), 60)
            assert not (await state(handle)).parked
        assert calls(stack, goal)[1] == ("plan", 2)
        charged = [r.charged_minor for r in stack.rows(goal, """SELECT s.charged_minor FROM usage_settlements s
            JOIN agent_runs r USING (tenant_id, goal_id, phase, run_no) WHERE s.goal_id = :g ORDER BY r.created_at""")]  # fmt: skip
        ((used,),) = stack.rows(goal, "SELECT sum(used_minor) FROM spend_days WHERE tenant_id = :t")
        assert len(charged) == 6 and charged[0] == 0 and used == sum(charged) > 0  # the estimate of the first run is given back
        assert problems((await handle.fetch_history()).to_json()) == []

    asyncio.run(main())


@pytest.mark.parametrize("then", ("wait", "cancel", "late", "suspended"))
def test_a_lost_call_is_settled_later_and_holds_nothing_up(stack: Stack, then: str) -> None:
    """The table of section 9.1. 150 s are shortened by making the call older."""

    async def main() -> None:
        goal = stack.goal()
        async with all_workers(stack, once("lost")) as agent:
            handle = await stack.start(goal)
            await until(lambda: agent.calls == [("plan", 1)])
            await asyncio.sleep(2)
            assert settled(stack, goal) == [] and stack.status(goal) == ("planning", 2)
            if then == "suspended":
                stack.set_tenant(goal.tenant_id, then)
            elif then == "late":
                stack.set_goal(goal, "deadline = now()")
            elif then == "cancel":
                stack.command(goal, then)
            await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            if then == "late":
                await until(lambda: stack.status(goal) == ("failed", 3))
            await asyncio.sleep(3)
            assert settled(stack, goal) == [] and len(agent.calls) == 1
            assert await is_(handle, WorkflowExecutionStatus.RUNNING)  # somebody has to settle
            assert (await scheduled(handle)).count("settle_run") <= 5  # a timer, no loop

            age(stack, goal, 151)
            if then in ("cancel", "late"):
                await signal_the_end(handle, 3)
            else:
                await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            await until(lambda: settled(stack, goal)[:1] == [("plan", 1, "unknown")])
            if then in ("cancel", "late"):
                await until(lambda: completed(handle))
                assert len(agent.calls) == 1
            elif then == "wait":
                await until(lambda: finished(stack, goal), 60)
                assert agent.calls == [("plan", 1), ("plan", 2), *CALLS[1:]]
            else:
                await asyncio.sleep(3)
                assert len(agent.calls) == 1 and stack.status(goal) == ("planning", 2)

    asyncio.run(main())


def test_a_settlement_that_fails_does_not_hold_up_the_deadline(stack: Stack) -> None:
    """Three attempts, then "not yet" for a minute (section 5.4)."""

    async def main() -> None:
        goal = stack.goal()
        broken = True
        real = activities_of(stack.app)

        @activity.defn(name="settle_run")
        def settle_run(ref: GoalRef) -> RunAnswer:
            if broken and calls(stack, goal):
                raise RuntimeError("synthetic trouble")
            return real.settle_run(ref)

        others = [a for a in real.all() if a.__name__ != "settle_run"]
        async with all_workers(stack, activities=[settle_run, *others]) as agent:
            handle = await stack.start(goal)
            await until(lambda: agent.calls == [("plan", 1)])
            stack.set_goal(goal, "deadline = now() + interval '1 second'")
            await until(lambda: stack.status(goal) == ("failed", 3), 20)
            assert settled(stack, goal) == [] and await is_(handle, WorkflowExecutionStatus.RUNNING)
            assert not (await state(handle)).parked
            broken = False
            await signal_the_end(handle, 3)
            await until(lambda: completed(handle))
        assert settled(stack, goal) == [("plan", 1, "measured")] and len(agent.calls) == 1

    asyncio.run(main())


# ---- cancel, terminate and start again from outside while a call runs --------------------------------------------------------


@pytest.mark.parametrize("how", ("cancel", "terminate"))
def test_a_new_workflow_uses_the_call_of_the_old_one(stack: Stack, how: str) -> None:
    async def main() -> None:
        goal = stack.goal()
        go_on = asyncio.Event()

        class Slow(Agent):
            @activity.defn(name="call_model")
            async def call_model(self, run: ModelCallInput) -> RunAnswer:
                if (run.phase, run.run_no) != ("plan", 1):
                    return await super().call_model(run)
                ref = GoalRef(tenant_id=run.tenant_id, goal_id=run.goal_id)
                await asyncio.to_thread(claim, self.stack, ref, run.phase, run.run_no)
                self.calls.append((run.phase, run.run_no))
                while not go_on.is_set():  # only the database stops a call, not Temporal
                    try:
                        await asyncio.sleep(0.1)
                    except asyncio.CancelledError:
                        pass
                return RunAnswer(outcome=await asyncio.to_thread(finish, self.stack, ref, run.phase, run.run_no, good("plan", 1)))

        agent = Slow(stack)
        async with stack.workers(), agent.worker():
            handle = await stack.start(goal)
            await until(lambda: agent.calls == [("plan", 1)])
            await getattr(handle, how)()
            ended = {"cancel": WorkflowExecutionStatus.CANCELED, "terminate": WorkflowExecutionStatus.TERMINATED}[how]
            await until(lambda: is_(handle, ended), 5)
            again = await stack.start(goal)
            await asyncio.sleep(3)
            assert agent.calls == [("plan", 1)] and settled(stack, goal) == []
            go_on.set()
            await until(lambda: bool(calls(stack, goal)) and bool(stack.rows(
                goal, "SELECT 1 FROM model_calls WHERE goal_id = :g AND finished_at IS NOT NULL")))  # fmt: skip
            await again.signal(GOAL_CHANGED_SIGNAL, 2)
            await until(lambda: finished(stack, goal), 60)
        assert agent.calls == CALLS and {o for *_, o in settled(stack, goal)} == {"measured"}

    asyncio.run(main())


# ---- no answer that is good for anything -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("said", "reason", "count"), [
    ("schema", "plan_not_usable", 2), ({"note": MARKER}, "plan_not_usable", 2), ("model_error", "model_not_available", 2),
    ("context_too_large", "context_too_large", 1), ("stopped", "model_not_available", 5),
])  # fmt: skip
def test_a_model_that_is_no_use_ends_in_a_block(stack: Stack, said: Any, reason: str, count: int) -> None:
    async def main() -> None:
        goal = stack.goal()
        async with all_workers(stack, lambda *_: said) as agent:
            handle = await stack.start(goal)
            await until(lambda: stack.status(goal) == ("blocked", 3), 40)
            for _ in range(3):
                await handle.signal(GOAL_CHANGED_SIGNAL, 3)
                await asyncio.sleep(1.2)
            assert len(agent.calls) == count and await is_(handle, WorkflowExecutionStatus.RUNNING)
            ((stored,),) = stack.rows(goal, "SELECT payload ->> 'reason_code' FROM domain_events WHERE aggregate_id = :g AND aggregate_version = 3")
            assert stored == reason
            stack.set_goal(goal, "deadline = now()")  # D-65
            await signal_the_end(handle, 3)
            await until(lambda: completed(handle))
        assert stack.status(goal) == ("failed", 4) and MARKER not in (await handle.fetch_history()).to_json()

    asyncio.run(main())


# ---- money (section 11) ---------------------------------------------------------------------------------------------------------


def test_no_money_pauses_the_goal_and_seven_days_end_it(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal(limit=414)  # 410 fit; the first call costs 5, and then only 409 are left
        async with all_workers(stack, lambda *_: "schema") as agent:
            handle = await stack.start(goal)
            await until(lambda: stack.status(goal)[0] == "paused_budget", 30)
            state_then = stack.status(goal)
            image = stack.image(goal)
            for _ in range(3):
                await handle.signal(GOAL_CHANGED_SIGNAL, 3)
                await asyncio.sleep(1.2)
            assert stack.image(goal) == image and await is_(handle, WorkflowExecutionStatus.RUNNING)
            assert state_then == ("paused_budget", 3) and agent.calls == [("plan", 1)]
            stack.set_goal(goal, "deadline = now()")  # it does not end this state
            await handle.signal(GOAL_CHANGED_SIGNAL, 3)
            await asyncio.sleep(2)
            assert stack.status(goal) == state_then
            stack.set_goal(goal, "status_entered_at = now() - interval '7 days'")
            await signal_the_end(handle, 3)
            await until(lambda: completed(handle))
        assert stack.status(goal)[0] == "cancelled" and stack.events(goal)[-1].endswith("goal.budget_expired")

    asyncio.run(main())


def test_a_plan_that_costs_too_much_waits_for_money_and_is_not_asked_for_again(stack: Stack) -> None:
    async def main() -> None:
        goal = stack.goal(limit=1_000)
        async with all_workers(stack) as agent:
            handle = await stack.start(goal)
            await until(lambda: stack.status(goal) == ("paused_budget", 3), 30)
            stack.command(goal, "resume")  # too early
            await handle.signal(GOAL_CHANGED_SIGNAL, 4)
            await until(lambda: stack.status(goal) == ("paused_budget", 5), 30)
            image = stack.image(goal)
            await handle.signal(GOAL_CHANGED_SIGNAL, 5)
            await asyncio.sleep(3)
            assert stack.image(goal) == image and agent.calls == [("plan", 1)]
            stack.set_goal(goal, "max_model_spend_minor = 50000")
            stack.command(goal, "resume")
            await handle.signal(GOAL_CHANGED_SIGNAL, 6)
            await until(lambda: finished(stack, goal), 60)
        assert agent.calls == CALLS and stack.status(goal) == ("running", 7)
        assert problems((await handle.fetch_history()).to_json()) == []

    asyncio.run(main())


# ---- held, and trouble ------------------------------------------------------------------------------------------------------------


def test_a_quarantined_event_stops_the_work_without_a_loop(stack: Stack) -> None:
    set_timers(SOON)

    async def main() -> None:
        goal = stack.goal()
        async with all_workers(stack, once("hang", "task:1:1")) as agent:
            handle = await stack.start(goal)
            await until(lambda: ("task:1:1", 1) in agent.calls)
            stack.quarantine(goal)
            stack.set_tenant(goal.tenant_id, "suspended")  # ends the call
            await until(lambda: len(settled(stack, goal)) == 2)
            stack.set_tenant(goal.tenant_id, "active")
            start, before = time.monotonic(), (await scheduled(handle)).count("reserve_run")
            await asyncio.sleep(7)
            asked = (await scheduled(handle)).count("reserve_run") - before
            assert 1 <= asked <= (time.monotonic() - start) / 2 + 1 and len(agent.calls) == 2

    asyncio.run(main())


def test_the_old_activity_is_still_there(stack: Stack) -> None:
    """Open histories of S03 need it, new workflows never ask for it (section 2)."""
    assert {a.__name__ for a in activities_of(stack.app).all()} == {"read_goal", "start_planning", "synthetic_step", "fail_goal", "reserve_run", "settle_run", "use_run", "run_tool",
                     "expire_budget_pause"}  # fmt: skip
