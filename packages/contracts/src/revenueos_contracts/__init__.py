"""Revenue OS versioned contracts (pure: stdlib + pydantic only).

Stable public surface for S01 consumers (API, persistence, QA):
``GoalCreateV1, GoalAcceptedV1, GoalReadV1, ErrorV1, ErrorCode,
EventEnvelopeV1, canonical_request_hash, validate_idempotency_key``.
"""

from __future__ import annotations

from .approvals import (
    ApprovalChannel,
    ApprovalDecisionKind,
    ApprovalDecisionV1,
    ApprovalKind,
    ApprovalRequestV1,
    ApprovalScopeV1,
    RiskTier,
    approval_scope_hash,
)
from .currency import ISO_4217_CODES, is_iso4217
from .errors import HTTP_STATUS_BY_ERROR_CODE, ErrorCode, ErrorV1, http_status_for
from .events import (
    EVENT_PAYLOADS,
    EVENT_SCHEMA_ID,
    ActorRefV1,
    ActorType,
    AggregateRefV1,
    EventEnvelopeV1,
    GoalCreatedPayloadV1,
)
from .goals import (
    OUTBOUND_DISABLED_MESSAGE,
    GoalAcceptedV1,
    GoalCreateV1,
    GoalExecutionV1,
    GoalReadV1,
    GoalSuccessV1,
    GoalTargetV1,
    GoalType,
    check_deadline_window,
)
from .hashing import canonical_json, canonical_request_hash
from .idempotency import (
    IDEMPOTENCY_KEY_MAX_LENGTH,
    IDEMPOTENCY_KEY_MIN_LENGTH,
    IDEMPOTENCY_KEY_PATTERN,
    InvalidIdempotencyKeyError,
    is_valid_idempotency_key,
    validate_idempotency_key,
)
from .industry_pack import IndustryPackManifestV1, PackEntity, PackReleaseStatus
from .lifecycle import (
    GOAL_TRANSITIONS,
    INITIAL_GOAL_STATUS,
    TERMINAL_GOAL_STATUSES,
    GoalStatus,
    can_transition,
)

__version__ = "0.1.0"
CONTRACTS_VERSION = __version__

__all__ = [  # noqa: RUF022 - grouped by topic on purpose
    # S01 stable surface
    "GoalCreateV1",
    "GoalAcceptedV1",
    "GoalReadV1",
    "ErrorV1",
    "ErrorCode",
    "EventEnvelopeV1",
    "canonical_request_hash",
    "validate_idempotency_key",
    # goals
    "GoalType",
    "GoalTargetV1",
    "GoalSuccessV1",
    "GoalExecutionV1",
    "OUTBOUND_DISABLED_MESSAGE",
    "check_deadline_window",
    # lifecycle
    "GoalStatus",
    "GOAL_TRANSITIONS",
    "TERMINAL_GOAL_STATUSES",
    "INITIAL_GOAL_STATUS",
    "can_transition",
    # errors
    "HTTP_STATUS_BY_ERROR_CODE",
    "http_status_for",
    # events
    "EVENT_SCHEMA_ID",
    "EVENT_PAYLOADS",
    "ActorType",
    "ActorRefV1",
    "AggregateRefV1",
    "GoalCreatedPayloadV1",
    # approvals
    "RiskTier",
    "ApprovalKind",
    "ApprovalChannel",
    "ApprovalDecisionKind",
    "ApprovalScopeV1",
    "ApprovalRequestV1",
    "ApprovalDecisionV1",
    "approval_scope_hash",
    # industry packs
    "IndustryPackManifestV1",
    "PackEntity",
    "PackReleaseStatus",
    # hashing / idempotency / currency
    "canonical_json",
    "InvalidIdempotencyKeyError",
    "is_valid_idempotency_key",
    "IDEMPOTENCY_KEY_MIN_LENGTH",
    "IDEMPOTENCY_KEY_MAX_LENGTH",
    "IDEMPOTENCY_KEY_PATTERN",
    "ISO_4217_CODES",
    "is_iso4217",
    "__version__",
    "CONTRACTS_VERSION",
]
