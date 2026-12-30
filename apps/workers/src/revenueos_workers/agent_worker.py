"""``revenueos-agent-worker``: runs the one activity ``call_model`` on its own queue (S04 design, sections 4, 9 and 14).

It holds the agent string only (D-61). With it, it can read a goal while a call for that goal is open, and write the result
of that call; everything else about a goal is done by the activity worker. The model is always the mock (D-62).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Final

from temporalio.client import Client
from temporalio.worker import Worker

from revenueos_contracts import AGENT_TASK_QUEUE, MAX_CALLS_PER_AGENT_PROCESS
from revenueos_orchestrator.failures import FixedErrorInterceptor
from revenueos_persistence.role_catalog import AGENT_ROLE

from .config import AGENT_DSN_ENV, AGENT_WORKER, ConfigError, required_dsn, startup_wait_seconds, temporal_address
from .db import agent_engine
from .process import EXIT_CONFIG, StopFlag, guarded, load_faults, usage
from .release import checked_release
from .safety import check_dsn_user, check_environment, check_role
from .temporal_client import run_worker

CONNECTIONS: Final = MAX_CALLS_PER_AGENT_PROCESS + 1  # the connection limit of the role
# At a stop, a call may still claim its run (5 s), end the adapter (2 s) and store that it was stopped (5 s).
LAST_CALL: Final = timedelta(seconds=12)


def main(argv: list[str] | None = None) -> int:
    return EXIT_CONFIG if usage(argv, ()) is None else guarded(_work)


def _work(env: Mapping[str, str]) -> int:
    stop = StopFlag()
    stop.install(AGENT_WORKER.name)
    profile = check_environment(env, AGENT_WORKER)
    wait_s = startup_wait_seconds(env, 30)
    dsn = required_dsn(env, AGENT_DSN_ENV)
    check_dsn_user(AGENT_DSN_ENV, dsn, AGENT_ROLE)
    checked_release()
    from revenueos_agents import CallModel, MockModelAdapter, MockSettingError  # loads files of the release, as above

    faults = load_faults(env)
    try:
        adapter = MockModelAdapter.from_env(env)
    except MockSettingError as exc:
        raise ConfigError(exc.var) from None
    engine = agent_engine(dsn, AGENT_WORKER.name, CONNECTIONS)
    call_model = CallModel(engine, adapter, faults=faults).call_model
    try:
        check_role(engine, AGENT_ROLE, env, wait_s=wait_s, stopped=stop)

        def build(client: Client) -> Worker:
            return Worker(
                client,
                task_queue=AGENT_TASK_QUEUE,
                activities=[call_model],
                max_concurrent_activities=MAX_CALLS_PER_AGENT_PROCESS,
                interceptors=[FixedErrorInterceptor()],
                graceful_shutdown_timeout=LAST_CALL,
            )

        return run_worker(temporal_address(env), AGENT_WORKER, build, stop, profile=profile, fault_inject=faults.point)
    finally:
        engine.dispose()
