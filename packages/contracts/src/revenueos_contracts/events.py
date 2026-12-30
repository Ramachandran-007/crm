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

Unknown fields (D-29, 0.4.0): producers use ``EventEnvelopeV1``, which rejects
them everywhere. Consumers use ``parse_event_for_consumer``, which drops and
counts unknown **payload** fields and is as strict as the producer in everything
else. The relay uses neither: it delivers the stored event unchanged (SR-71).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any, Final, Literal, get_args
from uuid import UUID

from pydantic import (
    Field,
    StrictBool,
    StrictInt,
    TypeAdapter,
    field_validator,
    model_validator,
)

from ._base import ContractModel, IntegerOnlyJsonObject, OpaqueId, PackRef, UtcDatetime
from .commands import CommandReasonCode
from .goals import OUTBOUND_DISABLED_MESSAGE, GoalType
from .lifecycle import GoalStatus, can_transition

__all__ = [
    "EVENT_AGGREGATE_TYPES",
    "EVENT_PAYLOADS",
    "EVENT_SCHEMA_ID",
    "GOAL_WORKFLOW_ACTOR_ID",
    "OUTBOX_BLUEPRINT_DDL_COLUMNS",
    "OUTBOX_COLUMNS",
    "OUTBOX_COLUMN_MAP",
    "OUTBOX_RELAY_COLUMNS",
    "SYSTEM_EVENT_TYPES",
    "ActorType",
    "EventEnvelopeV1",
    "GoalBlockedPayloadV1",
    "GoalBudgetExpiredPayloadV1",
    "GoalBudgetPausedPayloadV1",
    "GoalCancelledPayloadV1",
    "GoalCreatedPayloadV1",
    "GoalFailedPayloadV1",
    "GoalPausedPayloadV1",
    "GoalPlanAcceptedPayloadV1",
    "GoalPlanningStartedPayloadV1",
    "GoalResumedPayloadV1",
    "SystemReasonCode",
    "envelope_row",
    "parse_event_for_consumer",
    "system_event_allowed_from",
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


# Payloads of the three command events (0.4.0; S02_COMMAND_CONTRACT.md §5.1). The
# value lists equal the *applied* cells of the state table and
# ``COMMAND_REASON_CODES`` (asserted by package tests).
_S = GoalStatus
_RC = CommandReasonCode


class GoalPausedPayloadV1(ContractModel):
    """Payload of ``goal.paused``."""

    goal_id: UUID
    from_status: Literal[
        _S.ACCEPTED, _S.PLANNING, _S.RUNNING, _S.AWAITING_APPROVAL, _S.BLOCKED
    ]
    to_status: Literal[_S.PAUSED]
    reason_code: Literal[_RC.OPERATOR_REQUEST, _RC.SAFETY_STOP, _RC.REVIEW_NEEDED]


class GoalResumedPayloadV1(ContractModel):
    """Payload of ``goal.resumed``. Always a person's command, also from ``paused_budget`` (0.6.0, D-63)."""

    goal_id: UUID
    from_status: Literal[_S.PAUSED, _S.PAUSED_BUDGET]
    to_status: Literal[_S.ACCEPTED, _S.PLANNING, _S.RUNNING]  # accepted: D-55 (0.5.0)
    reason_code: Literal[_RC.OPERATOR_REQUEST, _RC.REVIEW_COMPLETED]

    @model_validator(mode="after")
    def _allowed_transition(self) -> GoalResumedPayloadV1:
        if not can_transition(self.from_status, self.to_status):
            raise ValueError("a goal in paused_budget goes back to planning or running")
        return self


class GoalCancelledPayloadV1(ContractModel):
    """Payload of ``goal.cancelled``."""

    goal_id: UUID
    from_status: Literal[
        _S.ACCEPTED,
        _S.PLANNING,
        _S.RUNNING,
        _S.AWAITING_APPROVAL,
        _S.PAUSED,
        _S.PAUSED_BUDGET,
        _S.BLOCKED,
    ]
    to_status: Literal[_S.CANCELLED]
    reason_code: Literal[
        _RC.OPERATOR_REQUEST, _RC.SAFETY_STOP, _RC.NO_LONGER_NEEDED, _RC.CREATED_IN_ERROR
    ]


# Payloads of the transitions the goal workflow makes by itself (0.5.0, S03_WORKFLOW_DESIGN.md §5;
# 0.6.0, S04_PLANNER_DESIGN.md §12). No person asked for them, so they have reasons of their own.
# They name both states and the reason: never a plan, an amount, a cap or a word of a model.


class SystemReasonCode(StrEnum):
    """Why the system changed a goal. Closed list; never accepted in a command."""

    WORKFLOW_STARTED = "workflow_started"
    DEADLINE_PASSED = "deadline_passed"
    # 0.6.0
    PLAN_ACCEPTED = "plan_accepted"
    CLARIFICATION_NEEDED = "clarification_needed"
    PLAN_NOT_USABLE = "plan_not_usable"
    MODEL_NOT_AVAILABLE = "model_not_available"
    CONTEXT_TOO_LARGE = "context_too_large"
    TASK_NOT_DONE = "task_not_done"
    BUDGET_NOT_AVAILABLE = "budget_not_available"  # used up, or not known at the moment
    COST_OVERRUN = "cost_overrun"
    BUDGET_PAUSE_EXPIRED = "budget_pause_expired"


_SR = SystemReasonCode


class GoalPlanningStartedPayloadV1(ContractModel):
    """Payload of ``goal.planning_started``."""

    goal_id: UUID
    from_status: Literal[_S.ACCEPTED]
    to_status: Literal[_S.PLANNING]
    reason_code: Literal[SystemReasonCode.WORKFLOW_STARTED]


class GoalFailedPayloadV1(ContractModel):
    """Payload of ``goal.failed``. Only a deadline fails a goal, never technical trouble (D-56).
    From ``running`` and ``blocked`` since 0.6.0 (D-65); never from ``paused_budget``."""

    goal_id: UUID
    from_status: Literal[_S.ACCEPTED, _S.PLANNING, _S.RUNNING, _S.PAUSED, _S.BLOCKED]
    to_status: Literal[_S.FAILED]
    reason_code: Literal[SystemReasonCode.DEADLINE_PASSED]


class GoalPlanAcceptedPayloadV1(ContractModel):
    """Payload of ``goal.plan_accepted``."""

    goal_id: UUID
    from_status: Literal[_S.PLANNING]
    to_status: Literal[_S.RUNNING]
    reason_code: Literal[_SR.PLAN_ACCEPTED]


class GoalBlockedPayloadV1(ContractModel):
    """Payload of ``goal.blocked``: the goal needs a person."""

    goal_id: UUID
    from_status: Literal[_S.PLANNING, _S.RUNNING]
    to_status: Literal[_S.BLOCKED]
    reason_code: Literal[
        _SR.CLARIFICATION_NEEDED,
        _SR.PLAN_NOT_USABLE,
        _SR.MODEL_NOT_AVAILABLE,
        _SR.CONTEXT_TOO_LARGE,
        _SR.TASK_NOT_DONE,
    ]


class GoalBudgetPausedPayloadV1(ContractModel):
    """Payload of ``goal.budget_paused``. It does not say which cap was reached (§6)."""

    goal_id: UUID
    from_status: Literal[_S.PLANNING, _S.RUNNING]
    to_status: Literal[_S.PAUSED_BUDGET]
    reason_code: Literal[_SR.BUDGET_NOT_AVAILABLE, _SR.COST_OVERRUN]


class GoalBudgetExpiredPayloadV1(ContractModel):
    """Payload of ``goal.budget_expired``: 7 x 24 h in ``paused_budget``. An event of its own, so that
    the system never writes ``goal.cancelled``."""

    goal_id: UUID
    from_status: Literal[_S.PAUSED_BUDGET]
    to_status: Literal[_S.CANCELLED]
    reason_code: Literal[_SR.BUDGET_PAUSE_EXPIRED]


GoalEventPayload = (
    GoalCreatedPayloadV1
    | GoalPausedPayloadV1
    | GoalResumedPayloadV1
    | GoalCancelledPayloadV1
    | GoalPlanningStartedPayloadV1
    | GoalFailedPayloadV1
    | GoalPlanAcceptedPayloadV1
    | GoalBlockedPayloadV1
    | GoalBudgetPausedPayloadV1
    | GoalBudgetExpiredPayloadV1
)

EVENT_PAYLOADS: Mapping[str, type[GoalEventPayload]] = MappingProxyType(
    {
        "goal.created": GoalCreatedPayloadV1,
        "goal.paused": GoalPausedPayloadV1,
        "goal.resumed": GoalResumedPayloadV1,
        "goal.cancelled": GoalCancelledPayloadV1,
        "goal.planning_started": GoalPlanningStartedPayloadV1,
        "goal.failed": GoalFailedPayloadV1,
        "goal.plan_accepted": GoalPlanAcceptedPayloadV1,
        "goal.blocked": GoalBlockedPayloadV1,
        "goal.budget_paused": GoalBudgetPausedPayloadV1,
        "goal.budget_expired": GoalBudgetExpiredPayloadV1,
    }
)
# Written by the goal workflow only, and nothing else is written by the system (OD-5): ``actor_type``
# is ``system``, ``actor_id`` is the one below, and ``causation_id`` names the goal event the
# decision was based on.
SYSTEM_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "goal.planning_started",
        "goal.failed",
        "goal.plan_accepted",
        "goal.blocked",
        "goal.budget_paused",
        "goal.budget_expired",
    }
)
GOAL_WORKFLOW_ACTOR_ID: Final = "goal-workflow"


def system_event_allowed_from(event_type: str, status: GoalStatus) -> bool:
    """May the goal workflow make the transition of ``event_type`` on a goal in ``status``?

    The answer is the ``from_status`` list of the event's payload, so there is no second list. A
    package test keeps that list inside ``GOAL_TRANSITIONS``.
    """
    if event_type not in SYSTEM_EVENT_TYPES:
        raise ValueError("not a system event type")
    return status in get_args(EVENT_PAYLOADS[event_type].model_fields["from_status"].annotation)


EVENT_AGGREGATE_TYPES: Mapping[str, str] = MappingProxyType(
    {event_type: "goal" for event_type in EVENT_PAYLOADS}
)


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
        if parsed.goal_id != self.aggregate_id:
            raise ValueError("payload.goal_id must equal aggregate_id")
        if self.event_type == "goal.created":
            if self.aggregate_version != 1:
                raise ValueError("goal.created must have aggregate_version 1")
        elif self.aggregate_version < 2:
            raise ValueError(f"{self.event_type} must have aggregate_version 2 or more")
        if self.event_type in SYSTEM_EVENT_TYPES:
            if self.actor_type is not ActorType.SYSTEM or self.actor_id != GOAL_WORKFLOW_ACTOR_ID:
                raise ValueError(f"{self.event_type} needs actor_type 'system' and actor_id '{GOAL_WORKFLOW_ACTOR_ID}'")
            if self.causation_id is None:
                raise ValueError(f"{self.event_type} needs a causation_id")
        elif self.actor_type is ActorType.SYSTEM:
            raise ValueError(f"the system never writes {self.event_type}")
        if self.causation_id is not None and self.causation_id == self.event_id:
            raise ValueError("causation_id must not equal event_id")
        return self

    def typed_payload(self) -> GoalEventPayload:
        """Return the payload parsed into its registered model."""
        return EVENT_PAYLOADS[self.event_type].model_validate(self.payload)


# ---- consumer side (D-29) ----------------------------------------------------------

_JSON_OBJECT: TypeAdapter[dict[str, Any]] = TypeAdapter(
    IntegerOnlyJsonObject, config={"hide_input_in_errors": True}
)


def parse_event_for_consumer(
    data: object, *, on_dropped_fields: Callable[[str, int], None]
) -> EventEnvelopeV1:
    """Validate a delivered event for a consumer (S02_COMMAND_CONTRACT.md §8).

    ``data`` is the envelope with ``payload`` as parsed JSON. Unknown fields
    **inside ``payload``** are removed, so the handler never sees them: an unknown
    ``tenant_id`` or ``status`` there can never become authority. Everything else
    is rejected as on the producer side (``ValidationError``): unknown envelope
    fields, a known field that is missing or wrong, an unregistered
    ``event_type``, an unsupported ``event_version``, and a number that breaks the
    number rule anywhere in the payload, also inside an unknown field.

    ``on_dropped_fields(event_type, count)`` is the metric hook (M3). It is a
    required argument so that no consumer can forget to count. It is called once
    for each accepted event that had unknown payload fields, and it gets only the
    registered event type and the number of fields, never a name or a value.
    """
    if not isinstance(data, Mapping):
        return EventEnvelopeV1.model_validate(data)  # raises
    event_type, payload = data.get("event_type"), data.get("payload")
    model = EVENT_PAYLOADS.get(event_type) if isinstance(event_type, str) else None
    if model is None or not isinstance(payload, dict):
        return EventEnvelopeV1.model_validate(dict(data))  # raises: nothing to tolerate here
    _JSON_OBJECT.validate_python(payload)  # before dropping: also covers unknown fields
    known = {name: value for name, value in payload.items() if name in model.model_fields}
    envelope = EventEnvelopeV1.model_validate({**data, "payload": known})
    if len(known) != len(payload):
        on_dropped_fields(envelope.event_type, len(payload) - len(known))
    return envelope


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


def envelope_row(envelope: EventEnvelopeV1) -> dict[str, Any]:
    """The envelope as one row of ``domain_events`` or ``outbox_events``; ``payload`` as JSON text."""
    row = {column: getattr(envelope, field) for field, column in OUTBOX_COLUMN_MAP.items()}
    row["actor_type"] = envelope.actor_type.value
    row["payload"] = json.dumps(envelope.payload, separators=(",", ":"), ensure_ascii=False)
    return row


# Delivery columns: not part of the envelope, never published. These nine are
# exactly the columns the relay role may UPDATE (S02_DB_RELAY_DESIGN.md §1.2, W).
# S01 had only ``published_at`` and ``attempts``; migration 0003 adds the rest.
OUTBOX_RELAY_COLUMNS: frozenset[str] = frozenset(
    {
        "published_at",
        "delivered_by",
        "attempts",
        "claim_token",
        "claimed_until",
        "next_attempt_at",
        "last_error_code",
        "quarantined_at",
        "quarantine_reason",
    }
)

# Every column ``outbox_events`` must have after migration 0003.
OUTBOX_COLUMNS: frozenset[str] = frozenset(OUTBOX_COLUMN_MAP.values()) | OUTBOX_RELAY_COLUMNS

# Columns present in the blueprint §9.2 illustrative DDL. The migrations ADD
# ``OUTBOX_COLUMNS - OUTBOX_BLUEPRINT_DDL_COLUMNS``: six envelope columns in 0001
# (aggregate_version, correlation_id, causation_id, actor_type, actor_id,
# trace_id) and the seven delivery columns that S01 did not have in 0003.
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
