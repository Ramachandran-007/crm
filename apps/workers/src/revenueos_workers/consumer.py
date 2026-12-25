"""Consumers. S02 has one, ``delivery_probe``: its whole effect is its inbox row (D-33)."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, NoReturn, Protocol

from sqlalchemy import Connection

from revenueos_contracts import EventEnvelopeV1, parse_event_for_consumer
from revenueos_contracts.columns import DELIVERY_PROBE_CONSUMER


@dataclass(frozen=True, repr=False)  # no repr: the content must not reach a log by accident
class DeliveredEvent:
    """The committed event as stored (SR-71). ``payload_text`` is ``payload::text``, untouched."""

    envelope: Mapping[str, Any]  # contract field names, without ``payload``
    payload_text: str


class InvalidEvent(Exception):
    """The consumer refuses the event. Trying again cannot help."""


class Consumer(Protocol):
    @property
    def name(self) -> str: ...

    def validate(self, event: DeliveredEvent, on_dropped_fields: Callable[[int], None]) -> EventEnvelopeV1:
        """Contract section 8. Raises ``InvalidEvent``. Reports how many unknown fields it dropped."""
        ...

    def apply(self, conn: Connection, event: EventEnvelopeV1) -> None:
        """The effect, in the tenant's transaction that also holds the inbox row."""
        ...


def _no_constant(_name: str) -> NoReturn:
    raise ValueError("not a JSON number")


class DeliveryProbe:
    name = DELIVERY_PROBE_CONSUMER

    def validate(self, event: DeliveredEvent, on_dropped_fields: Callable[[int], None]) -> EventEnvelopeV1:
        try:
            payload = json.loads(event.payload_text, parse_constant=_no_constant)
            return parse_event_for_consumer(
                {**event.envelope, "payload": payload}, on_dropped_fields=lambda _type, n: on_dropped_fields(n)
            )
        except (ValueError, RecursionError):  # pydantic's ValidationError is a ValueError
            raise InvalidEvent from None

    def apply(self, conn: Connection, event: EventEnvelopeV1) -> None:
        """Nothing: it changes no goal and writes no audit row."""


SUBSCRIBED: tuple[Consumer, ...] = (DeliveryProbe(),)
