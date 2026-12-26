"""The one consumer, ``workflow_starter`` (S03 design, section 2): it tells Temporal that a goal has changed.

It replaces ``delivery_probe`` of S02. Its effect is a network call, so the dispatcher makes that call between
two transactions, never inside one.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, ClassVar, Final, NoReturn, Protocol

from temporalio.client import Client
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RetryConfig, RPCError, RPCStatusCode

from revenueos_contracts import EventEnvelopeV1, parse_event_for_consumer
from revenueos_contracts.columns import WORKFLOW_STARTER_CONSUMER
from revenueos_contracts.workflow import (
    GOAL_CHANGED_SIGNAL,
    GOAL_TASK_QUEUE,
    GOAL_WORKFLOW_TYPE,
    GoalRef,
    goal_workflow_id,
)

from .config import RELAY
from .temporal_client import connect


@dataclass(frozen=True, repr=False)  # no repr: the content must not reach a log by accident
class DeliveredEvent:
    """The committed event as stored (SR-71). ``payload_text`` is ``payload::text``, untouched."""

    envelope: Mapping[str, Any]  # contract field names, without ``payload``
    payload_text: str


class InvalidEvent(Exception):
    """The consumer refuses the event. Trying again cannot help."""


class ServiceUnavailable(Exception):
    """The workflow service is away, for every event alike. Holds names only."""

    def __init__(self, code: str, exc_type: str | None = None) -> None:
        self.code, self.exc_type = code, exc_type
        super().__init__(code)


class Refused(Exception):
    """The service, or our own call, refuses this one workflow. Holds names only."""

    def __init__(self, code: str, exc_type: str | None = None) -> None:
        self.code, self.exc_type = code, exc_type
        super().__init__(code)


class Consumer(Protocol):
    @property
    def name(self) -> str: ...

    def validate(self, event: DeliveredEvent, on_dropped_fields: Callable[[int], None]) -> EventEnvelopeV1:
        """Contract section 8. Raises ``InvalidEvent``. Reports how many unknown fields it dropped."""
        ...

    def tell(self, event: EventEnvelopeV1, timeout_seconds: float) -> None:
        """The effect. It may happen twice. Raises ``ServiceUnavailable`` or ``Refused``."""
        ...


def _no_constant(_name: str) -> NoReturn:
    raise ValueError("not a JSON number")


def parse_event(event: DeliveredEvent, on_dropped_fields: Callable[[int], None]) -> EventEnvelopeV1:
    try:
        payload = json.loads(event.payload_text, parse_constant=_no_constant)
        return parse_event_for_consumer(
            {**event.envelope, "payload": payload}, on_dropped_fields=lambda _type, n: on_dropped_fields(n)
        )
    except (ValueError, RecursionError):  # pydantic's ValidationError is a ValueError
        raise InvalidEvent from None


# These say that the service is away. Every other status says no to one workflow (S03 design 2.4, SR-116).
# CANCELLED is what a frozen server gave.
UNAVAILABLE_STATUSES: Final = frozenset(
    {
        RPCStatusCode.UNAVAILABLE,
        RPCStatusCode.DEADLINE_EXCEEDED,
        RPCStatusCode.CANCELLED,
        RPCStatusCode.RESOURCE_EXHAUSTED,
    }
)


def _is_away(exc: RPCError) -> bool:
    """A connection cut during the call comes as UNKNOWN with exactly this text from the SDK, not from the server.
    Any other text stays a refusal: that delays one event, while a wrong "away" would stop all tenants."""
    return exc.status in UNAVAILABLE_STATUSES or (
        exc.status is RPCStatusCode.UNKNOWN and exc.message == "transport error"
    )


class WorkflowStarter:
    name: ClassVar[str] = WORKFLOW_STARTER_CONSUMER

    def __init__(self, address: str) -> None:
        self._address = address
        self._client: Client | None = None
        self._runner = asyncio.Runner()  # one loop for the whole life: the client belongs to it

    def close(self) -> None:
        self._client = None
        self._runner.close()

    def validate(self, event: DeliveredEvent, on_dropped_fields: Callable[[int], None]) -> EventEnvelopeV1:
        return parse_event(event, on_dropped_fields)

    def tell(self, event: EventEnvelopeV1, timeout_seconds: float) -> None:
        """Start the goal's workflow, or signal it if it is open. The limit covers connecting and the call: the
        SDK's own limit is per try, and took 6 to 9 s instead of 4 s with a stopped server."""
        try:
            self._runner.run(self._within(event, timeout_seconds))
        except ServiceUnavailable:
            self._client = None  # connect anew next time: a connection to a frozen server can stay dead
            raise

    async def _within(self, event: EventEnvelopeV1, timeout_seconds: float) -> None:
        try:
            await asyncio.wait_for(self._signal_with_start(event, timeout_seconds), timeout_seconds)
        except TimeoutError:
            raise ServiceUnavailable("temporal_timeout") from None

    async def _signal_with_start(self, event: EventEnvelopeV1, timeout_seconds: float) -> None:
        if self._client is None:
            try:
                # The relay repeats by itself, so that it sees each failure and can pause.
                self._client = await connect(self._address, RELAY, retry=RetryConfig(max_retries=1))
            except Exception as exc:  # no workflow is involved yet, so this is never about one of them
                raise ServiceUnavailable("temporal_not_connected", type(exc).__name__) from None
        try:
            await self._client.start_workflow(
                GOAL_WORKFLOW_TYPE,
                GoalRef(tenant_id=event.tenant_id, goal_id=event.aggregate_id),
                id=goal_workflow_id(event.tenant_id, event.aggregate_id),
                task_queue=GOAL_TASK_QUEUE,
                id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                start_signal=GOAL_CHANGED_SIGNAL,
                start_signal_args=[event.aggregate_version],
                rpc_timeout=timedelta(seconds=timeout_seconds),
            )
        except WorkflowAlreadyStartedError:
            return  # it has ended: success (S03 design 2.3)
        except RPCError as exc:
            if exc.status is RPCStatusCode.ALREADY_EXISTS:
                return
            code = f"temporal_{exc.status.name.lower()}"
            kind = ServiceUnavailable if _is_away(exc) else Refused
            raise kind(code, type(exc).__name__) from None
        except OSError as exc:  # TimeoutError is one too
            raise ServiceUnavailable("temporal_not_connected", type(exc).__name__) from None


# The startup check refuses any other content (SR-84). The next consumer needs delivery rows of its own first.
SUBSCRIBED: tuple[type[WorkflowStarter], ...] = (WorkflowStarter,)
