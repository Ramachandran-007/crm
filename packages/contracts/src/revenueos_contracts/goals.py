"""Goal intake contracts: ``POST /v1/goals`` and ``GET /v1/goals/{id}`` (blueprint §10.2).

Tenant identity is NEVER part of a goal request. It is derived solely from the
authenticated principal; because ``extra="forbid"``, a body containing
``tenant_id`` (or any unknown field) fails validation with ``validation_failed``.

S01 allowlist (ratified D-14, D-22): ``goal_type`` is only
``research_accounts`` (any other string -> 422 ``unsupported_goal_type``),
``industry_pack`` is exactly ``b2b_technology_services@0.1.0``, ``currency``
is ``INR`` and amounts are integer paise (``money.AmountMinor``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import (
    BeforeValidator,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from ._base import ContractModel, PackRef, Rfc3339Datetime, SafeText, ShortText, Slug
from .errors import UNSUPPORTED_GOAL_TYPE_ERROR_TYPE
from .lifecycle import GoalStatus
from .money import AmountMinor, Currency

__all__ = [
    "DEADLINE_MAX",
    "DEADLINE_MIN",
    "GOAL_HREF_PREFIX",
    "OUTBOUND_DISABLED_MESSAGE",
    "S01_GOAL_TYPES",
    "S01_INDUSTRY_PACK",
    "GoalAcceptedV1",
    "GoalCreateV1",
    "GoalExecutionV1",
    "GoalNextV1",
    "GoalReadV1",
    "GoalSuccessV1",
    "GoalTargetV1",
    "GoalType",
    "check_deadline_window",
    "goal_href",
]

OUTBOUND_DISABLED_MESSAGE = (
    "outbound_enabled must be false in V1 (ADR-009: sandbox-only, no outbound contact)"
)

# Absolute sanity bounds (deterministic). Relative bounds (deadline in the
# future, within a horizon) need a clock and are enforced by the API layer
# via ``check_deadline_window``.
DEADLINE_MIN = datetime(2025, 1, 1, tzinfo=UTC)
DEADLINE_MAX = datetime(2100, 1, 1, tzinfo=UTC)


class GoalType(StrEnum):
    """Goal-type vocabulary of the ``b2b_technology_services`` pack (blueprint §2.2).

    The pack manifest and read models use the full vocabulary; ``GoalCreateV1``
    accepts only ``S01_GOAL_TYPES`` (D-14).
    """

    RESEARCH_ACCOUNTS = "research_accounts"
    QUALIFY_PROSPECTS = "qualify_prospects"
    ARRANGE_MEETINGS = "arrange_meetings"


S01_GOAL_TYPES: frozenset[GoalType] = frozenset({GoalType.RESEARCH_ACCOUNTS})
S01_INDUSTRY_PACK: Final = "b2b_technology_services@0.1.0"
GOAL_HREF_PREFIX: Final = "/v1/goals/"


def _s01_goal_type(value: object) -> object:
    # Any *string* outside the S01 allowlist is a distinct, client-actionable
    # error (422 unsupported_goal_type). Non-strings fall through to normal
    # type validation (422 validation_failed). The value is never echoed.
    if isinstance(value, str) and value not in {t.value for t in S01_GOAL_TYPES}:
        raise PydanticCustomError(
            UNSUPPORTED_GOAL_TYPE_ERROR_TYPE,
            "goal_type is not supported in this release; supported: research_accounts",
        )
    return value


class GoalTargetV1(ContractModel):
    industry: Annotated[Slug, Field(description="snake_case industry slug, e.g. electronics_manufacturing")]
    region: Annotated[ShortText, Field(min_length=2, max_length=120, description="Free-text region label")]


class GoalSuccessV1(ContractModel):
    qualified_accounts: Annotated[StrictInt, Field(ge=0, le=10_000)]
    verified_meetings: Annotated[StrictInt, Field(ge=0, le=1_000)]

    @model_validator(mode="after")
    def _at_least_one_positive(self) -> GoalSuccessV1:
        if self.qualified_accounts == 0 and self.verified_meetings == 0:
            raise ValueError("at least one success target must be greater than zero")
        return self


class GoalExecutionV1(ContractModel):
    outbound_enabled: Annotated[
        StrictBool,
        Field(
            description="Must be false in V1. Present and explicit so clients state intent.",
            json_schema_extra={"const": False},
        ),
    ]
    max_research_sources: Annotated[StrictInt, Field(ge=1, le=1_000)]
    max_model_spend_minor: Annotated[
        AmountMinor,
        Field(description="Model budget ceiling in integer paise (D-22 money rule)"),
    ]
    currency: Annotated[Currency, Field(description="ISO 4217; INR only (D-22)")]
    deadline: Annotated[
        Rfc3339Datetime,
        Field(description="RFC 3339 timestamp WITH offset; naive timestamps are rejected"),
    ]

    @field_validator("outbound_enabled")
    @classmethod
    def _outbound_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(OUTBOUND_DISABLED_MESSAGE)
        return value

    @field_validator("deadline")
    @classmethod
    def _deadline_bounds(cls, value: datetime) -> datetime:
        if not (DEADLINE_MIN <= value < DEADLINE_MAX):
            raise ValueError("deadline is outside the supported range [2025-01-01, 2100-01-01)")
        return value


class GoalCreateV1(ContractModel):
    """Body of ``POST /v1/goals``. Requires header ``Idempotency-Key``."""

    intent: Annotated[SafeText, Field(min_length=1, max_length=2_000)]
    goal_type: Annotated[
        Literal[GoalType.RESEARCH_ACCOUNTS],
        BeforeValidator(_s01_goal_type),
        Field(description="S01: research_accounts only; other strings -> 422 unsupported_goal_type"),
    ]
    industry_pack: Annotated[
        Literal["b2b_technology_services@0.1.0"],
        Field(description="Pinned exactly (D-14); no ranges"),
    ]
    target: GoalTargetV1
    success: GoalSuccessV1
    execution: GoalExecutionV1


def goal_href(goal_id: UUID) -> str:
    """Canonical poll URL of a goal: ``/v1/goals/<lower-case hyphenated uuid>``."""
    return f"{GOAL_HREF_PREFIX}{goal_id}"


GoalHref = Annotated[
    str,
    Field(
        pattern=r"^/v1/goals/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        max_length=46,
    ),
]


class GoalNextV1(ContractModel):
    """Structured next step (D-10). No free text: S01 does no planning, so the
    only truthful next step is to poll the goal."""

    action: Literal["poll"]
    href: GoalHref


class GoalAcceptedV1(ContractModel):
    """``202 Accepted`` body of ``POST /v1/goals`` (also returned verbatim on replay).

    D-10 shape: ``{"goal_id", "status": "accepted", "event_id",
    "outbound_enabled": false, "next": {"action": "poll", "href": "/v1/goals/<goal_id>"}}``.
    """

    goal_id: UUID
    status: Literal[GoalStatus.ACCEPTED]
    event_id: UUID
    outbound_enabled: Annotated[StrictBool, Field(json_schema_extra={"const": False})]
    next: GoalNextV1

    @field_validator("outbound_enabled")
    @classmethod
    def _outbound_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(OUTBOUND_DISABLED_MESSAGE)
        return value

    @model_validator(mode="after")
    def _href_matches_goal(self) -> GoalAcceptedV1:
        if self.next.href != goal_href(self.goal_id):
            raise ValueError("next.href must equal /v1/goals/<goal_id>")
        if self.event_id == self.goal_id:
            raise ValueError("event_id must differ from goal_id")
        return self

    @classmethod
    def build(cls, *, goal_id: UUID, event_id: UUID) -> GoalAcceptedV1:
        """The only 202 body the API should construct (server-side helper)."""
        return cls(
            goal_id=goal_id,
            status=GoalStatus.ACCEPTED,
            event_id=event_id,
            outbound_enabled=False,
            next=GoalNextV1(action="poll", href=goal_href(goal_id)),
        )


class GoalReadV1(ContractModel):
    """``200 OK`` body of ``GET /v1/goals/{id}``. Contains no tenant_id and no
    principal identity; cross-tenant reads are ``404 not_found``."""

    goal_id: UUID
    status: GoalStatus
    goal_type: GoalType
    industry_pack: PackRef
    outbound_enabled: Annotated[StrictBool, Field(json_schema_extra={"const": False})]
    created_at: Rfc3339Datetime
    updated_at: Rfc3339Datetime
    row_version: Annotated[StrictInt, Field(ge=1)] = 1

    @field_validator("outbound_enabled")
    @classmethod
    def _outbound_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(OUTBOUND_DISABLED_MESSAGE)
        return value

    @model_validator(mode="after")
    def _timestamps_ordered(self) -> GoalReadV1:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be earlier than created_at")
        return self


def check_deadline_window(
    deadline: datetime,
    now: datetime,
    *,
    min_lead: timedelta = timedelta(minutes=5),
    max_horizon: timedelta = timedelta(days=366),
) -> None:
    """Clock-dependent deadline check for the API layer (inject ``now``).

    Raises ``ValueError`` unless ``now + min_lead <= deadline <= now + max_horizon``.
    Kept out of the model so contract validation stays deterministic.

    Both values are converted to UTC first (SR-16, contract 0.3.2): two
    datetimes sharing one non-UTC ``tzinfo`` are otherwise added and compared
    as wall-clock times, which is wrong across a DST change. Naive or
    non-datetime values raise ``ValueError``.
    """
    if (
        not isinstance(deadline, datetime)
        or not isinstance(now, datetime)
        or deadline.utcoffset() is None
        or now.utcoffset() is None
    ):
        raise ValueError("deadline and now must be timezone-aware")
    deadline = deadline.astimezone(UTC)
    now = now.astimezone(UTC)
    if deadline < now + min_lead:
        raise ValueError("deadline must be in the future")
    if deadline > now + max_horizon:
        raise ValueError("deadline exceeds the maximum planning horizon")

