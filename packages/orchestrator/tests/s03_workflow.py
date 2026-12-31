"""The goal workflow as S03 delivered it, word for word (commit 8ec51bf). Never edited: it stands for the workers before the upgrade.

The durable workflow of one goal (docs/architecture/S03_WORKFLOW_DESIGN.md sections 3 and 6).

It decides only which activity to ask next. PostgreSQL is the authority: every activity checks the goal again in its own
transaction, so a late, lost or forged signal can cost a read and nothing else.

Recorded histories (tests/histories) are replayed against this file. A change to the order or the kind of its commands
goes behind ``workflow.patched`` (design section 10).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Final

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError, is_cancelled_exception

with workflow.unsafe.imports_passed_through():
    from revenueos_contracts import (
        GOAL_CHANGED_SIGNAL,
        GOAL_STATE_QUERY,
        GOAL_WORKFLOW_TYPE,
        NOT_THIS_GOAL,
        SYNTHETIC_STEPS,
        TERMINAL_GOAL_STATUSES,
        GoalActivity,
        GoalRef,
        GoalStatus,
        GoalTransitionInput,
        GoalWorkflowState,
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


@workflow.defn(name=GOAL_WORKFLOW_TYPE)
class GoalWorkflow:
    def __init__(self) -> None:
        self._dirty = False
        self._read_at = workflow.now() - READ_GAP
        self._steps_done = 0
        self._parked = False
        self._last: Snapshot | None = None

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
                if is_cancelled_exception(error) and workflow.cancellation_reason() is not None:
                    raise  # asked for from outside; the monitor starts the goal again
                if isinstance(error.cause, ApplicationError) and error.cause.type == NOT_THIS_GOAL:
                    return
                # Technical trouble never ends the workflow and never fails the goal.
                self._parked = True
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
        """One read and what follows from it. Returns how long to wait for a signal; ``None`` ends the workflow."""
        self._dirty = False  # before the read: a signal during the read causes one more
        seen = await self._ask(GoalActivity.READ_GOAL, goal)
        self._read_at = workflow.now()
        self._parked = False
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
