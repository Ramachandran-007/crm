"""The one way to connect to Temporal (S03 design, section 9): loopback address, fixed identity, no log of its own,
and no error text or file path in what is sent. Also the common life of the two worker processes.

The caller has the address from ``config.temporal_address``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from datetime import timedelta
from functools import cache
from typing import Final

from temporalio.api.workflowservice.v1 import DescribeNamespaceRequest
from temporalio.client import Client
from temporalio.runtime import Runtime, TelemetryConfig
from temporalio.service import RetryConfig, RPCError
from temporalio.worker import Worker

from revenueos_orchestrator.failures import DATA_CONVERTER

from .config import Process
from .process import StopFlag

log = logging.getLogger("revenueos_workers.temporal")

NAMESPACE = "default"
CONNECT_SECONDS: Final = 5
TRY_AGAIN_SECONDS: Final = 1.0
LOOK_SECONDS: Final = 0.05  # how soon a stop is noticed
FIRST_ANSWER_SECONDS: Final = 30  # as long as the SDK waits for the answer to its own first question

# A worker first asks the server for the namespace. If Temporal goes away between our connect and that answer, the SDK ends
# the worker with a RuntimeError that holds this text and the status of the call. Any other status (NotFound) stays fatal.
FIRST_CHECK: Final = "Worker validation failed: "
AWAY: Final = tuple(f"Status {{ code: {c}," for c in ("Unavailable", "Cancelled", "DeadlineExceeded", "ResourceExhausted")) + (
    'Status { code: Unknown, message: "transport error"',  # a connection cut during the call, as in consumer.py
)


@cache
def _runtime() -> Runtime:
    """No native logger, and no worker heartbeat: a heartbeat describes the computer (SR-119)."""
    return Runtime(
        telemetry=TelemetryConfig(logging=None), worker_heartbeat_interval=None, disable_environment_info=True
    )


async def connect(address: str, process: Process, *, retry: RetryConfig | None = None) -> Client:
    """``retry`` is for calls. Without it, the SDK repeats a failed call for up to 10 s."""
    return await Client.connect(
        address,
        namespace=NAMESPACE,
        identity=process.name,
        data_converter=DATA_CONVERTER,
        runtime=_runtime(),
        retry_config=retry,
    )


def run_worker(
    address: str,
    process: Process,
    build: Callable[[Client], Worker],
    stop: StopFlag,
    *,
    profile: str,
    fault_inject: str | None = None,
) -> int:
    """Run the worker that ``build`` makes until ``stop``. A Temporal that is away is waited for, at the start and
    later. An error that the SDK calls fatal ends the process."""
    said = {"component": process.name, "profile": profile, "fault_inject": fault_inject}
    log.info("worker started", extra={"event": "startup", **said})

    async def work() -> None:
        try:
            await _work(address, process, build, stop)
        except Exception as exc:
            stop.failed(exc)  # ``asyncio.run`` first joins the threads, and one of them may wait for ever
            raise

    asyncio.run(work())
    log.info("worker stopped", extra={"event": "stop", "component": process.name})
    return 0


async def _work(address: str, process: Process, build: Callable[[Client], Worker], stop: Callable[[], bool]) -> None:
    said = False  # that Temporal is away: said when it changes, not at every try
    while (client := await _connected(address, process, stop, said)) is not None:
        try:
            return await _run(build(client), client, process, stop)
        except RuntimeError as exc:
            if not away_at_first_check(exc):
                raise
            _log_waiting(process, exc)
            said = True
        await asyncio.sleep(TRY_AGAIN_SECONDS)


async def _run(worker: Worker, client: Client, process: Process, stop: Callable[[], bool]) -> None:
    """Until ``stop``. A fatal error of the worker is raised."""
    running = asyncio.create_task(worker.run())
    answered = asyncio.create_task(_first_answer(client, process))
    while not (stop() or running.done()):
        await asyncio.sleep(LOOK_SECONDS)
    if not running.done():
        if answered.done():
            await worker.shutdown()
        else:
            running.cancel()  # a shutdown would first wait up to 30 s for the answer
    answered.cancel()
    with suppress(asyncio.CancelledError):
        await running


async def _first_answer(client: Client, process: Process) -> None:
    """The SDK does not tell when its worker's first question is answered. So the same question is asked after it, over the
    same connection, and "connected" is said only when that is answered."""
    ask = DescribeNamespaceRequest(namespace=NAMESPACE)
    while True:
        try:
            await client.workflow_service.describe_namespace(ask, timeout=timedelta(seconds=FIRST_ANSWER_SECONDS))
            break
        except RPCError:  # if it matters, the worker ends with an error of its own
            await asyncio.sleep(TRY_AGAIN_SECONDS)
    log.info("worker connected", extra={"event": "temporal", "outcome": "connected", "component": process.name})


def away_at_first_check(exc: RuntimeError) -> bool:
    text = str(exc)
    return text.startswith(FIRST_CHECK) and any(status in text for status in AWAY)


def _log_waiting(process: Process, exc: Exception) -> None:
    """The class only: the text can hold an address."""
    state = {"event": "temporal", "error_code": "temporal_not_connected", "exc_type": type(exc).__name__}
    log.warning("waiting for Temporal", extra={**state, "component": process.name})


async def _connected(address: str, process: Process, stop: Callable[[], bool], said: bool) -> Client | None:
    """None: stopped first. ``said``: the log has it already that Temporal is away."""
    while not stop():
        try:
            return await asyncio.wait_for(connect(address, process), CONNECT_SECONDS)
        except (RuntimeError, OSError) as exc:  # RuntimeError is what the SDK raises; TimeoutError is an OSError
            if not said:
                _log_waiting(process, exc)
            said = True
        await asyncio.sleep(TRY_AGAIN_SECONDS)
    return None
