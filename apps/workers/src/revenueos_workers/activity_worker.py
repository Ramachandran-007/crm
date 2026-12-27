"""``revenueos-activity-worker``: runs the four activities of the goal workflow (S03 design, sections 4 and 9).

It holds the app string only, and at most five activities run at once, each with a connection of its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Final

from temporalio.client import Client
from temporalio.worker import Worker

from revenueos_contracts.workflow import GOAL_TASK_QUEUE
from revenueos_orchestrator.activities import GoalActivities
from revenueos_orchestrator.failures import FixedErrorInterceptor
from revenueos_persistence import create_app_engine
from revenueos_persistence.role_catalog import APP_ROLE

from .config import ACTIVITY_WORKER, APP_DSN_ENV, required_dsn, startup_wait_seconds, temporal_address
from .process import EXIT_CONFIG, StopFlag, guarded, load_faults, usage
from .safety import check_dsn_user, check_environment, check_role
from .temporal_client import run_worker

AT_ONCE: Final = 5
LAST_TRANSACTION: Final = timedelta(seconds=8)  # at a stop: longer than the transaction limit of an activity (5 s)


def main(argv: list[str] | None = None) -> int:
    return EXIT_CONFIG if usage(argv, ()) is None else guarded(_work)


def _work(env: Mapping[str, str]) -> int:
    stop = StopFlag()
    stop.install()
    profile = check_environment(env, ACTIVITY_WORKER)
    wait_s = startup_wait_seconds(env, 30)
    dsn = required_dsn(env, APP_DSN_ENV)
    check_dsn_user(APP_DSN_ENV, dsn, APP_ROLE)
    faults = load_faults(env)
    engine = create_app_engine(dsn, application_name=ACTIVITY_WORKER.name, pool_size=AT_ONCE, check_role=False)
    try:
        check_role(engine, APP_ROLE, env, wait_s=wait_s, stopped=stop)
        with ThreadPoolExecutor(AT_ONCE) as threads:

            def build(client: Client) -> Worker:
                return Worker(
                    client,
                    task_queue=GOAL_TASK_QUEUE,
                    activities=GoalActivities(engine, faults).all(),
                    activity_executor=threads,
                    max_concurrent_activities=AT_ONCE,
                    interceptors=[FixedErrorInterceptor()],
                    graceful_shutdown_timeout=LAST_TRANSACTION,
                )

            return run_worker(
                temporal_address(env), ACTIVITY_WORKER, build, stop, profile=profile, fault_inject=faults.point
            )
    finally:
        engine.dispose()
