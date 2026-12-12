"""Event envelope ``revenueos.event.v1`` and event payloads (blueprint §9.3, D-02).

Field names are the blueprint §9.3 names, canonical since D-02, plus
``aggregate_type`` (an ``outbox_events`` column in blueprint §9.2, needed for
routing). Envelopes are written to ``outbox_events`` in the same transaction as
the domain change and published after commit. ``OUTBOX_COLUMN_MAP`` maps every
envelope field 1:1 to an ``outbox_events`` column; ``payload`` holds the inner
event payload only, never the whole envelope.

Registry rule: an envelope is valid only if ``event_type`` is registered in
``EVENT_PAYLOADS`` and ``payload`` validates against that model. Unknown or
incompatible events are rejected, never guessed at. Payloads carry references,
never free-text intent or PII.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import (
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from ._base import ContractModel, IntegerOnlyJsonObject, OpaqueId, PackRef, UtcDatetime
from .goals import OUTBOUND_DISABLED_MESSAGE, GoalType
from .lifecycle import GoalStatus

__all__ = [
    "EVENT_AGGREGATE_TYPES",
    "EVENT_PAYLOADS",
    "EVENT_SCHEMA_ID",
    "OUTBOX_BLUEPRINT_DDL_COLUMNS",
    "OUTBOX_COLUMNS",
    "OUTBOX_COLUMN_MAP",
    "OUTBOX_RELAY_COLUMNS",
    "ActorType",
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
    """``revenueos.event.v1`` envelope (blueprint §9.3 field names)."""

    event_id: UUID
    event_type: EventType
    event_version: Annotated[StrictInt, Field(ge=1, le=1_000, description="Payload version")] = 1
    tenant_id: Annotated[UUID, Field(description="Server-derived from the authenticated principal")]
    aggregate_type: AggregateType
    aggregate_id: UUID
    aggregate_version: Annotated[
        StrictInt, Field(ge=1, description="Aggregate row_version after this change")
    ]
    occurred_at_utc: Annotated[UtcDatetime, Field(description="UTC (offset +00:00 / Z) only")]
    correlation_id: UUID
    causation_id: UUID | None = None
    actor_type: ActorType
    actor_id: Annotated[OpaqueId, Field(description="Opaque principal/agent id; never an email or name")]
    trace_id: OpaqueId | None = None
    payload: IntegerOnlyJsonObject  # number rule (§8.2): no float anywhere inside

    @model_validator(mode="after")
    def _payload_matches_registry(self) -> EventEnvelopeV1:
        model = EVENT_PAYLOADS.get(self.event_type)
        if model is None:
            raise ValueError("event_type is not registered in revenueos.event.v1")
        if self.event_version != 1:
            raise ValueError("unsupported event_version for this event_type")
        expected_aggregate = EVENT_AGGREGATE_TYPES[self.event_type]
        if self.aggregate_type != expected_aggregate:
            raise ValueError(f"aggregate_type must be '{expected_aggregate}' for {self.event_type}")
        parsed = model.model_validate(self.payload)
        if self.event_type == "goal.created":
            assert isinstance(parsed, GoalCreatedPayloadV1)
            if parsed.goal_id != self.aggregate_id:
                raise ValueError("payload.goal_id must equal aggregate_id")
            if self.aggregate_version != 1:
                raise ValueError("goal.created must have aggregate_version 1")
        if self.causation_id is not None and self.causation_id == self.event_id:
            raise ValueError("causation_id must not equal event_id")
        return self

    def typed_payload(self) -> ContractModel:
        """Return the payload parsed into its registered model."""
        return EVENT_PAYLOADS[self.event_type].model_validate(self.payload)


# ---- envelope <-> outbox_events column map (D-02) -------------------------------

# Envelope field -> ``outbox_events`` column. 1:1 and total over
# ``EventEnvelopeV1.model_fields`` (asserted by a package test). Only two names
# differ from the envelope: the primary key ``id`` and ``occurred_at``.
OUTBOX_COLUMN_MAP: Mapping[str, str] = MappingProxyType(
    {
        "event_id": "id",
        "event_type": "event_type",
        "event_version": "event_version",
        "tenant_id": "tenant_id",
        "aggregate_type": "aggregate_type",
        "aggregate_id": "aggregate_id",
        "aggregate_version": "aggregate_version",
        "occurred_at_utc": "occurred_at",
        "correlation_id": "correlation_id",
        "causation_id": "causation_id",
        "actor_type": "actor_type",
        "actor_id": "actor_id",
        "trace_id": "trace_id",
        "payload": "payload",
    }
)

# Relay bookkeeping columns: not part of the envelope, never published.
OUTBOX_RELAY_COLUMNS: frozenset[str] = frozenset({"published_at", "attempts"})

# Every column the S01 ``outbox_events`` migration must have.
OUTBOX_COLUMNS: frozenset[str] = frozenset(OUTBOX_COLUMN_MAP.values()) | OUTBOX_RELAY_COLUMNS

# Columns present in the blueprint §9.2 illustrative DDL. The migration ADDS
# ``OUTBOX_COLUMNS - OUTBOX_BLUEPRINT_DDL_COLUMNS`` (aggregate_version,
# correlation_id, causation_id, actor_type, actor_id, trace_id).
OUTBOX_BLUEPRINT_DDL_COLUMNS: frozenset[str] = frozenset(
    {
        "id",
        "tenant_id",
        "aggregate_type",
        "aggregate_id",
        "event_type",
        "event_version",
        "payload",
        "occurred_at",
        "published_at",
        "attempts",
    }
)
