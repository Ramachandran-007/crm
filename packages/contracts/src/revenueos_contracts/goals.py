"""Goal intake contracts: ``POST /v1/goals`` and ``GET /v1/goals/{id}`` (blueprint §10.2).

Tenant identity is NEVER part of a goal request. It is derived solely from the
authenticated principal; because ``extra="forbid"``, a body containing
``tenant_id`` (or any unknown field) fails validation with ``validation_failed``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import (
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from ._base import ContractModel, PackRef, Rfc3339Datetime, SafeText, ShortText, Slug
from .currency import CurrencyCode
from .lifecycle import GoalStatus

__all__ = [
    "DEADLINE_MAX",
    "DEADLINE_MIN",
    "OUTBOUND_DISABLED_MESSAGE",
    "GoalAcceptedV1",
    "GoalCreateV1",
    "GoalExecutionV1",
    "GoalReadV1",
    "GoalSuccessV1",
    "GoalTargetV1",
    "GoalType",
    "check_deadline_window",
]

OUTBOUND_DISABLED_MESSAGE = (
    "outbound_enabled must be false in V1 (ADR-009: sandbox-only, no outbound contact)"
)

# Absolute sanity bounds (deterministic). Relative bounds (deadline in the
# future, within a horizon) need a clock and are enforced by the API layer
# via ``check_deadline_window``.
DEADLINE_MIN = datetime(2025, 1, 1, tzinfo=UTC)
DEADLINE_MAX = datetime(2100, 1, 1, tzinfo=UTC)

MAX_MODEL_SPEND_MINOR = 100_000_000  # e.g. 1,000,000.00 INR; tenant budgets are stricter.


class GoalType(StrEnum):
    """Goal types (from the ``b2b_technology_services`` pack, blueprint §2.2)."""

    RESEARCH_ACCOUNTS = "research_accounts"
    QUALIFY_PROSPECTS = "qualify_prospects"
    ARRANGE_MEETINGS = "arrange_meetings"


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
        StrictInt,
        Field(ge=0, le=MAX_MODEL_SPEND_MINOR, description="Budget ceiling in currency minor units"),
    ]
    currency: CurrencyCode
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
    goal_type: GoalType
    industry_pack: Annotated[
        PackRef, Field(description="`pack_id@MAJOR.MINOR.PATCH`, e.g. b2b_technology_services@0.1.0")
    ]
    target: GoalTargetV1
    success: GoalSuccessV1
    execution: GoalExecutionV1


NextText = Annotated[ShortText, Field(min_length=1, max_length=200)]


class GoalAcceptedV1(ContractModel):
    """``202 Accepted`` body of ``POST /v1/goals`` (also returned verbatim on replay)."""

    goal_id: UUID
    status: GoalStatus
    outbound_enabled: Annotated[StrictBool, Field(json_schema_extra={"const": False})]
    next: NextText
    event_id: UUID

    @field_validator("outbound_enabled")
    @classmethod
    def _outbound_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(OUTBOUND_DISABLED_MESSAGE)
        return value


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
    """
    if deadline.utcoffset() is None or now.utcoffset() is None:
        raise ValueError("deadline and now must be timezone-aware")
    if deadline < now + min_lead:
        raise ValueError("deadline must be in the future")
    if deadline > now + max_horizon:
        raise ValueError("deadline exceeds the maximum planning horizon")

