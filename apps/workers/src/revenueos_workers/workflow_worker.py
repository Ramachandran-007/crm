"""``revenueos-workflow-worker``: runs the code of the goal workflow (S03 design, section 9).

It holds no database string at all. The workflow decides only which activity is next; the activities check.
"""

from __future__ import annotations

from collections.abc import Mapping

from temporalio.client import Client
from temporalio.worker import Worker

from revenueos_contracts.workflow import GOAL_TASK_QUEUE
from revenueos_orchestrator.goal_workflow import GoalWorkflow
from revenueos_orchestrator.timers import GoalTimers, set_timers

from .config import WORKFLOW_WORKER, WorkflowTimers, temporal_address
from .process import EXIT_CONFIG, StopFlag, guarded, usage
from .safety import check_environment
from .temporal_client import run_worker


def main(argv: list[str] | None = None) -> int:
    return EXIT_CONFIG if usage(argv, ()) is None else guarded(_work)


def _work(env: Mapping[str, str]) -> int:
    stop = StopFlag()
    stop.install(WORKFLOW_WORKER.name)
    profile = check_environment(env, WORKFLOW_WORKER)
    timers = WorkflowTimers.from_env(env)
    set_timers(GoalTimers(read_interval_ms=timers.read_interval_ms, park_ms=timers.park_ms))

    def build(client: Client) -> Worker:
        return Worker(client, task_queue=GOAL_TASK_QUEUE, workflows=[GoalWorkflow])

    return run_worker(temporal_address(env), WORKFLOW_WORKER, build, stop, profile=profile)
