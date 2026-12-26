"""Workflows that are wrong on purpose. In a file of their own, because the sandbox loads the whole file."""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from revenueos_contracts import GOAL_WORKFLOW_TYPE, GoalRef

MARKER = "marker-4711"


@workflow.defn(name=GOAL_WORKFLOW_TYPE)
class BrokenWorkflow:
    @workflow.run
    async def run(self, _goal: GoalRef) -> None:
        raise ValueError(MARKER)


@workflow.defn(name="Forged")
class ForgedWorkflow:
    @workflow.run
    async def run(self) -> None:
        await workflow.execute_activity(
            "synthetic_step",
            {"step": 9, "goal_id": MARKER},
            start_to_close_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(maximum_attempts=2),
        )
