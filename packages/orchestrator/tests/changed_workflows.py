"""Two later versions of the workflow, for the replay test: one changes the order of the commands openly, one with a patch."""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from revenueos_contracts import GOAL_WORKFLOW_TYPE, GoalRef

from revenueos_orchestrator.goal_workflow import GoalWorkflow


@workflow.defn(name=GOAL_WORKFLOW_TYPE)
class OneMoreStep(GoalWorkflow):
    @workflow.run
    async def run(self, goal: GoalRef) -> None:
        await workflow.sleep(timedelta(seconds=1))
        await super().run(goal)


@workflow.defn(name=GOAL_WORKFLOW_TYPE)
class PatchedStep(GoalWorkflow):
    @workflow.run
    async def run(self, goal: GoalRef) -> None:
        if workflow.patched("sleep-first"):
            await workflow.sleep(timedelta(seconds=1))
        await super().run(goal)
