"""Event envelope ``revenueos.event.v1`` and event payloads (blueprint §9.3).

Envelopes are written to ``outbox_events`` in the same transaction as the
domain change and published after commit.

Registry rule: an envelope is valid only if ``event_type`` is registered in
``EVENT_PAYLOADS`` and ``payload`` validates against that model. Unknown or
incompatible events are rejected, never guessed at.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any, Final, Literal
from uuid import UUID

from pydantic import (
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from ._base import ContractModel, OpaqueId, PackRef, UtcDatetime
from .goals import OUTBOUND_DISABLED_MESSAGE, GoalType
from .lifecycle import GoalStatus

__all__ = [
    "EVENT_AGGREGATE_TYPES",
    "EVENT_PAYLOADS",
    "EVENT_SCHEMA_ID",
    "ActorRefV1",
    "ActorType",
    "AggregateRefV1",
    "EventEnvelopeV1",
    "GoalCreatedPayloadV1",
]

EVENT_SCHEMA_ID: Final = "revenueos.event.v1"

EventType = Annotated[
    str,
    Field(pattern=r"^[a-z][a-z_]{0,31}(\.[a-z][a-z_]{0,31}){1,3}$", max_length=96),
]
AggregateType = Annotated[str, Field(pattern=r"^[a-z][a-z_]{0,31}$")]


class ActorType(StrEnum):
    HUMAN = "human"
    AGENT = "agent"
    SYSTEM = "system"


class AggregateRefV1(ContractModel):
    type: AggregateType
    id: UUID


class ActorRefV1(ContractModel):
    type: ActorType
    id: Annotated[OpaqueId, Field(description="Opaque principal/agent id; never an email or name")]


class GoalCreatedPayloadV1(ContractModel):
    """Payload of ``goal.created``. Deliberately excludes the free-text
    ``intent`` and target details: consumers load the tenant-scoped goal record
    by ``goal_id`` (no PII duplication into generalized events)."""

    goal_id: UUID
    goal_type: GoalType
    industry_pack: PackRef
    status: Literal[GoalStatus.ACCEPTED] = GoalStatus.ACCEPTED
    outbound_enabled: Annotated[StrictBool, Field(json_schema_extra={"const": False})] = False

    @field_validator("outbound_enabled")
    @classmethod
    def _outbound_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(OUTBOUND_DISABLED_MESSAGE)
        return value


EVENT_PAYLOADS: Mapping[str, type[ContractModel]] = MappingProxyType(
    {"goal.created": GoalCreatedPayloadV1}
)
EVENT_AGGREGATE_TYPES: Mapping[str, str] = MappingProxyType({"goal.created": "goal"})


class EventEnvelopeV1(ContractModel):
    event_id: UUID
    event_type: EventType
    schema_version: Literal["revenueos.event.v1"] = EVENT_SCHEMA_ID
    event_version: Annotated[StrictInt, Field(ge=1, le=1_000, description="Payload version")] = 1
    tenant_id: Annotated[UUID, Field(description="Server-derived from the authenticated principal")]
    aggregate: AggregateRefV1
    actor: ActorRefV1
    causation_id: UUID | None = None
    correlation_id: UUID
    occurred_at: Annotated[UtcDatetime, Field(description="UTC (offset +00:00 / Z) only")]
    trace_id: OpaqueId | None = None
    payload: dict[str, Any]

    @model_validator(mode="after")
    def _payload_matches_registry(self) -> EventEnvelopeV1:
        model = EVENT_PAYLOADS.get(self.event_type)
        if model is None:
            raise ValueError("event_type is not registered in revenueos.event.v1")
        if self.event_version != 1:
            raise ValueError("unsupported event_version for this event_type")
        expected_aggregate = EVENT_AGGREGATE_TYPES[self.event_type]
        if self.aggregate.type != expected_aggregate:
            raise ValueError(f"aggregate.type must be '{expected_aggregate}' for {self.event_type}")
        parsed = model.model_validate(self.payload)
        if self.event_type == "goal.created":
            assert isinstance(parsed, GoalCreatedPayloadV1)
            if parsed.goal_id != self.aggregate.id:
                raise ValueError("payload.goal_id must equal aggregate.id")
        if self.causation_id is not None and self.causation_id == self.event_id:
            raise ValueError("causation_id must not equal event_id")
        return self

    def typed_payload(self) -> ContractModel:
        """Return the payload parsed into its registered model."""
        return EVENT_PAYLOADS[self.event_type].model_validate(self.payload)

