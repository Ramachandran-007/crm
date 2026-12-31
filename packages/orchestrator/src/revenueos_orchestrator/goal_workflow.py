"""The durable workflow of one goal (S03_WORKFLOW_DESIGN.md sections 3 and 6, S04_PLANNER_DESIGN.md sections 2, 9 and 15).

It decides only which activity to ask next. PostgreSQL is the authority: every activity checks the goal again in its own
transaction, so a late, lost or forged signal can cost a read and nothing else. No model is called here, no answer of a model
arrives here, and no decision about a tool, a plan or money is made here: the activities answer with codes.

Recorded histories (tests/histories) are replayed against this file. A change to the order or the kind of its commands
goes behind ``workflow.patched`` (S03 design section 10). The turns of S03 stay as they were (``_s03_turn``): the open
workflows of that stage replay them.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any, Final

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError, is_cancelled_exception

with workflow.unsafe.imports_passed_through():
    from revenueos_contracts import (
        AGENT_TASK_QUEUE,
        CLAIM_WAIT_SECONDS,
        GOAL_CHANGED_SIGNAL,
        GOAL_STATE_QUERY,
        GOAL_WORKFLOW_TYPE,
        HEARTBEAT_TIMEOUT_SECONDS,
        MODEL_CALL_LIMIT_SECONDS,
        NOT_THIS_GOAL,
        SETTLE_RETRY_SECONDS,
        SYNTHETIC_STEPS,
        TERMINAL_GOAL_STATUSES,
        GoalActivity,
        GoalRef,
        GoalStatus,
        GoalTransitionInput,
        GoalWorkflowState,
        ModelCallInput,
        RunAnswer,
        RunOutcome,
        Snapshot,
        SnapshotOutcome,
        SyntheticStepInput,
        system_event_allowed_from,
    )
    from revenueos_orchestrator.timers import current_timers

__all__ = ["GoalWorkflow"]

START_TO_CLOSE: Final = timedelta(seconds=10)  # longer than the transaction limit in activities.py
RETRY: Final = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=60),
    maximum_attempts=10,
)
READ_GAP: Final = timedelta(seconds=1)  # between two reads, whatever happens
AFTER_DEADLINE: Final = timedelta(seconds=1)
AGAIN: Final = timedelta(0)
# A settlement that fails must not hold up the deadline: three attempts, and then it counts as "not yet" (section 5.4).
SETTLE_RETRY: Final = replace(RETRY, maximum_attempts=3)
SETTLE_AGAIN: Final = timedelta(seconds=SETTLE_RETRY_SECONDS)
PATCH: Final = "s04-plan-"  # and the number of the turn (section 15)
_NOTHING_NOW: Final = frozenset({RunOutcome.NOTHING_DUE, RunOutcome.HELD, RunOutcome.TENANT_NOT_ACTIVE})


def _asked_from_outside(error: ActivityError) -> bool:
    return is_cancelled_exception(error) and workflow.cancellation_reason() is not None


def _is_another_goal(error: ActivityError) -> bool:
    return isinstance(error.cause, ApplicationError) and error.cause.type == NOT_THIS_GOAL


@workflow.defn(name=GOAL_WORKFLOW_TYPE)
class GoalWorkflow:
    def __init__(self) -> None:
        self._dirty = False
        self._read_at = workflow.now() - READ_GAP
        self._steps_done = 0
        self._parked = False
        self._last: Snapshot | None = None
        self._turns = 0
        self._s04 = False
        # Perhaps the workflow before this one left a call open. Asking costs nothing.
        self._call_open = True
        self._settled: RunOutcome | None = None

    @workflow.run
    async def run(self, goal: GoalRef) -> None:
        while True:
            if (gap := self._read_at + READ_GAP - workflow.now()) > timedelta(0):
                await workflow.sleep(gap)
            if workflow.info().is_continue_as_new_suggested():
                workflow.continue_as_new(goal)
            try:
                wait = await self._turn(goal)
            except ActivityError as error:
                if _asked_from_outside(error):
                    raise  # the monitor starts the goal again
                if _is_another_goal(error):
                    return
                # Technical trouble never ends the workflow and never fails the goal.
                self._parked = True
                self._call_open = True  # nobody knows how far the last activity came
                await workflow.sleep(current_timers().park)
                continue
            if wait is None:
                return
            if wait > AGAIN:
                try:
                    await workflow.wait_condition(lambda: self._dirty, timeout=wait)
                except TimeoutError:
                    pass

    async def _turn(self, goal: GoalRef) -> timedelta | None:
        """One read and what follows from it. Returns how long to wait for a signal; ``None`` ends the workflow.

        The SDK remembers the first answer about a patch for the whole run. So every turn asks with a name of its own until
        one is new: turns that are in the history stay as they were, and the first turn after the deployment is an S04 turn.
        """
        if not self._s04:
            self._turns += 1
            self._s04 = workflow.patched(f"{PATCH}{self._turns}")
        self._dirty = False  # before the read: a signal during the read causes one more
        seen = await self._ask(GoalActivity.READ_GOAL, goal)
        self._read_at = workflow.now()
        self._parked = False
        return await (self._s04_turn(goal, seen) if self._s04 else self._s03_turn(goal, seen))

    async def _s04_turn(self, goal: GoalRef, seen: Snapshot) -> timedelta | None:
        if seen.status is None or seen.row_version is None or seen.seconds_left is None:
            return None  # not found
        # Money first, whatever the state of goal and tenant is. An open call does not hold up a transition of the goal.
        open_for = await self._settle(goal) if self._call_open else None
        if seen.status in TERMINAL_GOAL_STATUSES:
            return open_for
        interval = current_timers().read_interval
        quiet = interval if open_for is None else min(interval, open_for)
        if seen.outcome is SnapshotOutcome.TENANT_NOT_ACTIVE:
            return quiet

        transition = GoalTransitionInput(tenant_id=goal.tenant_id, goal_id=goal.goal_id, row_version=seen.row_version)
        if seen.status is GoalStatus.PAUSED_BUDGET:  # the deadline does not end it
            expired = await self._ask(GoalActivity.EXPIRE_BUDGET_PAUSE, transition)
            # By status, not by outcome: a second attempt after a lost answer says ``repeated``, and the goal is over too.
            return quiet if expired.status is GoalStatus.PAUSED_BUDGET else AGAIN
        if seen.seconds_left <= 0:
            if not system_event_allowed_from("goal.failed", seen.status):
                return quiet
            await self._ask(GoalActivity.FAIL_GOAL, transition)
            return AGAIN
        quiet = min(quiet, timedelta(seconds=seen.seconds_left) + AFTER_DEADLINE)
        if system_event_allowed_from("goal.planning_started", seen.status):
            started = await self._ask(GoalActivity.START_PLANNING, transition)
            return quiet if started.outcome in (SnapshotOutcome.HELD, SnapshotOutcome.TENANT_NOT_ACTIVE) else AGAIN
        if seen.status in (GoalStatus.PLANNING, GoalStatus.RUNNING) and not self._call_open:
            return await self._next_step(goal, quiet)
        return quiet  # for a person, for the deadline, or for the end of the call

    async def _next_step(self, goal: GoalRef, quiet: timedelta) -> timedelta:
        """One model call and what its answer is good for. Every activity finds in the database what is due."""
        run = await self._ask_run(GoalActivity.RESERVE_RUN, goal)
        if run.outcome is RunOutcome.RESERVED:
            await self._call(goal, run)
            if await self._settle(goal) is not None:
                return AGAIN  # the call may still be running; look at the goal first
            if self._settled is RunOutcome.NOT_STARTED:
                # No agent worker, or it refuses this run. Not a loop, and a change of the goal is seen at once.
                self._parked = True
                return min(quiet, current_timers().park)
            if self._settled is not RunOutcome.MEASURED:
                return AGAIN
        elif run.outcome is RunOutcome.CALL_OPEN:
            self._call_open = True
            return AGAIN
        elif run.outcome is not RunOutcome.READY:
            return quiet if run.outcome in _NOTHING_NOW else AGAIN

        used = await self._ask_run(GoalActivity.USE_RUN, goal)
        if used.outcome is RunOutcome.TOOL_DUE:
            used = await self._ask_run(GoalActivity.RUN_TOOL, goal)
        return quiet if used.outcome in (RunOutcome.HELD, RunOutcome.TENANT_NOT_ACTIVE) else AGAIN

    async def _call(self, goal: GoalRef, run: RunAnswer) -> None:
        """The answer is not looked at: only the settlement says what the call came to. A lost call is no trouble here."""
        self._call_open = True
        call = ModelCallInput.model_validate(goal.model_dump() | {"phase": run.phase, "run_no": run.run_no})
        try:
            await workflow.execute_activity(
                GoalActivity.CALL_MODEL.value,
                call,
                task_queue=AGENT_TASK_QUEUE,
                result_type=RunAnswer,
                schedule_to_start_timeout=timedelta(seconds=CLAIM_WAIT_SECONDS),
                start_to_close_timeout=timedelta(seconds=MODEL_CALL_LIMIT_SECONDS),
                heartbeat_timeout=timedelta(seconds=HEARTBEAT_TIMEOUT_SECONDS),
                retry_policy=RetryPolicy(maximum_attempts=1),  # a repeat needs a new reservation
                cancellation_type=workflow.ActivityCancellationType.ABANDON,  # only the database stops a call (OD-21)
            )
        except ActivityError as error:
            if _asked_from_outside(error) or _is_another_goal(error):
                raise

    async def _settle(self, goal: GoalRef) -> timedelta | None:
        """``None``: no call is open any more. Otherwise how long to wait before asking again."""
        try:
            answer: RunAnswer = await self._ask_run(GoalActivity.SETTLE_RUN, goal, SETTLE_RETRY)
        except ActivityError as error:
            if _asked_from_outside(error) or _is_another_goal(error):
                raise
            return SETTLE_AGAIN
        if answer.outcome is RunOutcome.NOT_YET and answer.seconds is not None:
            return timedelta(seconds=answer.seconds)
        self._call_open = False
        self._settled = answer.outcome
        return None

    async def _s03_turn(self, goal: GoalRef, seen: Snapshot) -> timedelta | None:
        """Only for replay, and for the rest of a turn that was running when S04 came."""
        if seen.status is None or seen.row_version is None or seen.seconds_left is None:
            return None  # not found
        if seen.status in TERMINAL_GOAL_STATUSES:
            return None
        interval = current_timers().read_interval
        if seen.outcome is SnapshotOutcome.TENANT_NOT_ACTIVE:
            return interval  # not the deadline: it may have passed, and nothing may be done about it now

        transition = GoalTransitionInput(tenant_id=goal.tenant_id, goal_id=goal.goal_id, row_version=seen.row_version)
        left = seen.seconds_left
        if left <= 0:
            if not system_event_allowed_from("goal.failed", seen.status):
                return interval
            await self._ask(GoalActivity.FAIL_GOAL, transition)
            return AGAIN
        if system_event_allowed_from("goal.planning_started", seen.status):
            await self._ask(GoalActivity.START_PLANNING, transition)
            return AGAIN
        if seen.status is GoalStatus.PLANNING:
            for step in SYNTHETIC_STEPS[self._steps_done :]:
                answer = await self._ask(
                    GoalActivity.SYNTHETIC_STEP,
                    SyntheticStepInput(tenant_id=goal.tenant_id, goal_id=goal.goal_id, step=step),
                )
                if answer.outcome not in (SnapshotOutcome.APPLIED, SnapshotOutcome.REPEATED):
                    return AGAIN
                self._steps_done = step
                left = answer.seconds_left if answer.seconds_left is not None else left
        # Waiting for a person, for the deadline, or for work that comes with S04.
        if left >= interval.total_seconds():
            return interval
        return min(interval, timedelta(seconds=max(left, 0)) + AFTER_DEADLINE)

    async def _ask_run(self, activity: GoalActivity, goal: GoalRef, retry: RetryPolicy = RETRY) -> RunAnswer:
        answer: RunAnswer = await workflow.execute_activity(
            activity.value, goal, result_type=RunAnswer, start_to_close_timeout=START_TO_CLOSE, retry_policy=retry
        )
        return answer

    async def _ask(self, activity: GoalActivity, argument: GoalRef) -> Snapshot:
        """By name: workflow code never imports an activity."""
        answer: Snapshot = await workflow.execute_activity(
            activity.value, argument, result_type=Snapshot, start_to_close_timeout=START_TO_CLOSE, retry_policy=RETRY
        )
        self._last = answer
        return answer

    @workflow.signal(name=GOAL_CHANGED_SIGNAL)
    def goal_changed(self, *_content: Any) -> None:
        """The version is not used and not stored: whoever sent it may have made it up. Any number of arguments is
        accepted, because an error here would stop the workflow for good: the signal stays in its history."""
        self._dirty = True

    @workflow.query(name=GOAL_STATE_QUERY)
    def state(self) -> GoalWorkflowState:
        return GoalWorkflowState(
            status=self._last.status if self._last else None,
            row_version=self._last.row_version if self._last else None,
            steps_done=self._steps_done,
            parked=self._parked,
        )
