"""``GET /v1/goals/{goal_id}/events``: page, cursor and query (contract 0.4.0).

Design: ``docs/architecture/S02_COMMAND_CONTRACT.md`` §7 (D-19, D-31).

The cursor is opaque to clients. It is a position and not a permission: the path
and the token decide the scope on every request. It holds a format version, the
goal id and the per-goal position (``aggregate_version``), and nothing that is
shared between tenants. It is not signed, because a forged cursor can only move
the reader within a goal the caller may already read.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Annotated, Any, Final, Literal
from uuid import UUID

from pydantic import (
    Field,
    StrictBool,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_validator,
)

from ._base import ContractModel, UtcDatetime
from .commands import MAX_ROW_VERSION, CommandReasonCode
from .events import ActorType, EventEnvelopeV1, SystemReasonCode
from .jcs import CanonicalJsonError, jcs_canonicalize, parse_json_strict
from .lifecycle import GoalStatus

__all__ = [
    "EVENT_CURSOR_PATTERN",
    "EVENT_PAGE_DATA",
    "EVENT_PAGE_DEFAULT_LIMIT",
    "EVENT_PAGE_MAX_LIMIT",
    "GOAL_EVENTS_ROUTE",
    "GoalCreatedEventDataV1",
    "GoalEventItemV1",
    "GoalEventPageV1",
    "GoalEventsQuery",
    "GoalEventsQueryV1",
    "GoalStatusChangeEventDataV1",
    "GoalSystemChangeEventDataV1",
    "InvalidEventCursorError",
    "build_goal_event_page",
    "decode_event_cursor",
    "encode_event_cursor",
    "parse_goal_events_query",
    "project_goal_event",
]

GOAL_EVENTS_ROUTE: Final = "/v1/goals/{goal_id}/events"
EVENT_PAGE_DEFAULT_LIMIT: Final = 50
EVENT_PAGE_MAX_LIMIT: Final = 100

# ---- cursor ----------------------------------------------------------------------

EVENT_CURSOR_PATTERN: Final = r"^[A-Za-z0-9_-]{1,128}$"
_CURSOR_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_CURSOR_FORMAT: Final = 1


class InvalidEventCursorError(ValueError):
    """The one error for every bad cursor (422, ``loc: ["query", "cursor"]``).

    It takes no arguments, so it cannot say what was wrong or repeat the value.
    The API also raises it for a cursor beyond the goal's last event, after the
    404 check.
    """

    def __init__(self) -> None:
        super().__init__("not a valid cursor for this goal")


def encode_event_cursor(goal_id: UUID, position: int) -> str:
    """The cursor for "after the event with ``aggregate_version`` ``position``".

    ``position`` 0 is "before the first event".
    """
    if not isinstance(goal_id, UUID):
        raise TypeError("goal_id must be a UUID")
    if type(position) is not int or not 0 <= position <= MAX_ROW_VERSION:
        raise ValueError("position must be an integer from 0 to 2147483647")
    raw = jcs_canonicalize({"g": str(goal_id), "p": position, "v": _CURSOR_FORMAT})
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode_event_cursor(cursor: object, *, goal_id: UUID | None) -> int:
    """Return the position, or raise ``InvalidEventCursorError``.

    Exactly one spelling is accepted for each position: the cursor must equal
    what ``encode_event_cursor`` makes. ``goal_id`` is the goal in the path. Pass
    ``None`` only if the path id itself is invalid, to report both errors; the
    position must then not be used.
    """
    if not isinstance(cursor, str) or _CURSOR_RE.fullmatch(cursor) is None:
        raise InvalidEventCursorError
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        content = parse_json_strict(raw)
        goal, position = content.get("g"), content.get("p")
        if not isinstance(goal, str) or type(position) is not int:
            raise InvalidEventCursorError
        own_goal = UUID(goal)
        canonical = encode_event_cursor(own_goal, position)
    except (binascii.Error, CanonicalJsonError, ValueError):
        raise InvalidEventCursorError from None
    if canonical != cursor or (goal_id is not None and own_goal != goal_id):
        raise InvalidEventCursorError
    return position


# ---- query string ------------------------------------------------------------------

_LIMIT_RE = re.compile(r"[1-9][0-9]{0,2}")


class GoalEventsQueryV1(ContractModel):
    """The query string, as text values. Use ``parse_goal_events_query``: it
    refuses repeated parameters and supplies the goal the cursor must belong to."""

    limit: StrictInt = Field(default=EVENT_PAGE_DEFAULT_LIMIT, validate_default=False)
    cursor: str | None = None

    @field_validator("limit", mode="before")
    @classmethod
    def _decimal_limit(cls, value: object) -> int:
        if isinstance(value, str) and _LIMIT_RE.fullmatch(value) and int(value) <= EVENT_PAGE_MAX_LIMIT:
            return int(value)
        raise ValueError("must be a whole number from 1 to 100, without sign or leading zero")

    @field_validator("cursor", mode="before")
    @classmethod
    def _cursor_of_goal(cls, value: object, info: ValidationInfo) -> object:
        if value is not None:
            decode_event_cursor(value, goal_id=(info.context or {}).get("goal_id"))
        return value


@dataclass(frozen=True, slots=True)
class GoalEventsQuery:
    """A valid query: read at most ``limit`` events with ``aggregate_version > after``."""

    limit: int
    after: int


def parse_goal_events_query(
    parameters: Iterable[tuple[str, str]], *, goal_id: UUID | None
) -> GoalEventsQuery:
    """Validate the decoded ``(name, value)`` pairs of the query string.

    Pass **every** pair, repeated names included: an unknown or repeated
    parameter is refused. Raises ``ValidationError`` with all errors, for
    ``safe_validation_details(exc, location="query")``. For ``goal_id=None`` see
    ``decode_event_cursor``.
    """
    collected: dict[str, list[str]] = {}
    for name, value in parameters:
        collected.setdefault(name, []).append(value)
    # A repeated parameter stays a list, which no field accepts.
    raw: dict[str, Any] = {n: v[0] if len(v) == 1 else v for n, v in collected.items()}
    query = GoalEventsQueryV1.model_validate(raw, context={"goal_id": goal_id})
    after = 0 if query.cursor is None else decode_event_cursor(query.cursor, goal_id=goal_id)
    return GoalEventsQuery(limit=query.limit, after=after)


# ---- page ------------------------------------------------------------------------


class GoalCreatedEventDataV1(ContractModel):
    status: GoalStatus


class GoalStatusChangeEventDataV1(ContractModel):
    from_status: GoalStatus
    to_status: GoalStatus
    reason_code: CommandReasonCode


class GoalSystemChangeEventDataV1(ContractModel):
    """The same fields for a change the system made (0.5.0), with its own reasons."""

    from_status: GoalStatus
    to_status: GoalStatus
    reason_code: SystemReasonCode


_EventData = GoalCreatedEventDataV1 | GoalStatusChangeEventDataV1 | GoalSystemChangeEventDataV1

# event_type -> the payload fields a client may see. Total over ``EVENT_PAYLOADS``
# (asserted by a package test): a new event type must decide what it shows.
EVENT_PAGE_DATA: Mapping[str, type[_EventData]] = MappingProxyType(
    {
        "goal.created": GoalCreatedEventDataV1,
        "goal.paused": GoalStatusChangeEventDataV1,
        "goal.resumed": GoalStatusChangeEventDataV1,
        "goal.cancelled": GoalStatusChangeEventDataV1,
        "goal.planning_started": GoalSystemChangeEventDataV1,
        "goal.failed": GoalSystemChangeEventDataV1,
        "goal.plan_accepted": GoalSystemChangeEventDataV1,
        "goal.blocked": GoalSystemChangeEventDataV1,
        "goal.budget_paused": GoalSystemChangeEventDataV1,
        "goal.budget_expired": GoalSystemChangeEventDataV1,
    }
)


class GoalEventItemV1(ContractModel):
    """A projection of one event. Never the envelope: no tenant, actor id,
    correlation, causation or trace id, and no delivery state."""

    event_id: UUID
    event_type: Literal[
        "goal.created",
        "goal.paused",
        "goal.resumed",
        "goal.cancelled",
        "goal.planning_started",
        "goal.failed",
        "goal.plan_accepted",
        "goal.blocked",
        "goal.budget_paused",
        "goal.budget_expired",
    ]
    event_version: Annotated[StrictInt, Field(ge=1, le=1_000)]
    aggregate_version: Annotated[StrictInt, Field(ge=1)]
    occurred_at_utc: UtcDatetime
    actor_type: ActorType
    data: _EventData

    @model_validator(mode="after")
    def _data_fits_type(self) -> GoalEventItemV1:
        if type(self.data) is not EVENT_PAGE_DATA[self.event_type]:
            raise ValueError("data does not fit event_type")
        return self


class GoalEventPageV1(ContractModel):
    """200 answer: the goal's committed events, oldest first."""

    goal_id: UUID
    events: Annotated[tuple[GoalEventItemV1, ...], Field(max_length=EVENT_PAGE_MAX_LIMIT)]
    next_cursor: Annotated[
        str,
        Field(
            pattern=EVENT_CURSOR_PATTERN,
            description="Opaque. Send it back unchanged to continue or to poll.",
        ),
    ]
    has_more: Annotated[
        StrictBool, Field(description="More events were committed when the page was read")
    ]

    @model_validator(mode="after")
    def _ordered(self) -> GoalEventPageV1:
        versions = [event.aggregate_version for event in self.events]
        if any(later <= earlier for earlier, later in zip(versions, versions[1:], strict=False)):
            raise ValueError("events must be ordered by aggregate_version, without repeats")
        if self.has_more and not self.events:
            raise ValueError("an empty page cannot have more")
        return self


def project_goal_event(envelope: EventEnvelopeV1) -> GoalEventItemV1:
    """The client-visible part of one event. An event type without an entry in
    ``EVENT_PAGE_DATA`` raises ``KeyError``; it is never skipped."""
    payload = envelope.typed_payload().model_dump()
    model = EVENT_PAGE_DATA[envelope.event_type]
    return GoalEventItemV1.model_validate(
        {
            "event_id": envelope.event_id,
            "event_type": envelope.event_type,
            "event_version": envelope.event_version,
            "aggregate_version": envelope.aggregate_version,
            "occurred_at_utc": envelope.occurred_at_utc,
            "actor_type": envelope.actor_type,
            "data": model.model_validate({name: payload[name] for name in model.model_fields}),
        }
    )


def build_goal_event_page(
    goal_id: UUID, envelopes: Sequence[EventEnvelopeV1], *, after: int, has_more: bool
) -> GoalEventPageV1:
    """Build the page for the events read after position ``after``.

    ``next_cursor`` is the position after the last item; on an empty page it is
    the position the request had. An event of another goal, or one at or before
    ``after``, raises ``ValueError`` (a wrong query, never a client error).
    """
    if any(envelope.aggregate_id != goal_id for envelope in envelopes):
        raise ValueError("every event must belong to the goal")
    if envelopes and envelopes[0].aggregate_version <= after:
        raise ValueError("every event must come after the requested position")
    last = envelopes[-1].aggregate_version if envelopes else after
    return GoalEventPageV1(
        goal_id=goal_id,
        events=tuple(project_goal_event(envelope) for envelope in envelopes),
        next_cursor=encode_event_cursor(goal_id, last),
        has_more=has_more,
    )
