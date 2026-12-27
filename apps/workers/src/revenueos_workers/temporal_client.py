"""The one way to connect to Temporal (S03 design, section 9): loopback address, fixed identity, no log of its own,
and no error text or file path in what is sent. Also the common life of the two worker processes.

The caller has the address from ``config.temporal_address``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from functools import cache
from typing import Final

from temporalio.client import Client
from temporalio.runtime import Runtime, TelemetryConfig
from temporalio.service import RetryConfig
from temporalio.worker import Worker

from revenueos_orchestrator.failures import DATA_CONVERTER

from .config import Process

log = logging.getLogger("revenueos_workers.temporal")

NAMESPACE = "default"
CONNECT_SECONDS: Final = 5
TRY_AGAIN_SECONDS: Final = 1.0
LOOK_SECONDS: Final = 0.05  # how soon a stop is noticed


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
    stop: Callable[[], bool],
    *,
    profile: str,
    fault_inject: str | None = None,
) -> int:
    """Run the worker that ``build`` makes until ``stop``. A Temporal that is away is waited for, at the start and
    later. An error that the SDK calls fatal ends the process."""
    said = {"component": process.name, "profile": profile, "fault_inject": fault_inject}
    log.info("worker started", extra={"event": "startup", **said})
    asyncio.run(_work(address, process, build, stop))
    log.info("worker stopped", extra={"event": "stop", "component": process.name})
    return 0


async def _work(address: str, process: Process, build: Callable[[Client], Worker], stop: Callable[[], bool]) -> None:
    client = await _connected(address, process, stop)
    if client is None:
        return
    async with build(client):  # a fatal error of the worker ends this block, and is raised
        log.info("worker connected", extra={"event": "temporal", "outcome": "connected", "component": process.name})
        while not stop():
            await asyncio.sleep(LOOK_SECONDS)


async def _connected(address: str, process: Process, stop: Callable[[], bool]) -> Client | None:
    """None: stopped first. The state is logged when it changes, not at every try."""
    said = False
    while not stop():
        try:
            return await asyncio.wait_for(connect(address, process), CONNECT_SECONDS)
        except (RuntimeError, OSError) as exc:  # RuntimeError is what the SDK raises; TimeoutError is an OSError
            if not said:
                state = {"event": "temporal", "error_code": "temporal_not_connected", "exc_type": type(exc).__name__}
                log.warning("waiting for Temporal", extra={**state, "component": process.name})
            said = True
        await asyncio.sleep(TRY_AGAIN_SECONDS)
    return None
