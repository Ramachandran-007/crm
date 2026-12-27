"""One worker process for the crash tests: ``worker_process.py activity|workflow``. Not a product program.

Environment: TEST_STACK (JSON: address, dsn), TEST_POINT (the process kills itself there, or sleeps).
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from orchestrator_testkit import RUNTIME
from temporalio.client import Client
from temporalio.worker import Worker

from revenueos_contracts import GOAL_TASK_QUEUE
from revenueos_orchestrator.activities import GoalActivities
from revenueos_orchestrator.failures import DATA_CONVERTER, FixedErrorInterceptor
from revenueos_orchestrator.goal_workflow import GoalWorkflow
from revenueos_persistence.engine import create_app_engine

POINT = os.environ.get("TEST_POINT", "")


class Faults:
    held = False

    def at(self, point: str, subject: uuid.UUID | None = None) -> None:
        if point != POINT:
            return
        if "_kill_" in point:
            os.kill(os.getpid(), signal.SIGKILL)
        elif "_hold_" in point and not self.held:
            self.held = True
            time.sleep(12)
        elif point.endswith("_slow"):
            time.sleep(2)


async def main(kind: str) -> None:
    stack = json.loads(os.environ["TEST_STACK"])
    client = await Client.connect(
        stack["address"], identity=f"revenueos-{kind}-worker", data_converter=DATA_CONVERTER, runtime=RUNTIME
    )
    if kind == "workflow":
        worker = Worker(client, task_queue=GOAL_TASK_QUEUE, workflows=[GoalWorkflow])
    else:
        engine = create_app_engine(stack["dsn"], application_name="revenueos-t4-test", pool_size=5)
        worker = Worker(
            client, task_queue=GOAL_TASK_QUEUE, activities=GoalActivities(engine, Faults()).all(),
            activity_executor=ThreadPoolExecutor(5), max_concurrent_activities=5, interceptors=[FixedErrorInterceptor()],
        )  # fmt: skip
    print("ready", flush=True)
    await worker.run()


asyncio.run(main(sys.argv[1]))
