"""Revenue OS versioned contracts (pure: stdlib + pydantic only).

Stable public surface for S01 consumers (API, persistence, QA):
``GoalCreateV1, GoalAcceptedV1, GoalReadV1, ErrorV1, ErrorCode,
EventEnvelopeV1, canonical_request_hash, validate_idempotency_key`` plus the
pre-S01 amendments (docs/decisions/S01-ratified.md §6): ``parse_json_strict``,
``CanonicalJsonError``, ``request_fingerprint``, ``OUTBOX_COLUMN_MAP``,
``safe_validation_details``, ``error_code_for_validation``.

0.3.0 (S01-ratified §8, §8.2, §8.3 step 1): contract-wide number rule in
``parse_json_strict``, ``ErrorCode.SPEND_CAP_REACHED`` (429),
``ERROR_CHECK_ORDER`` (Q-71 (Q-9) precedence, amends D-04), ``GoalStatus.PAUSED_BUDGET``
and the Q-70 (Q-8) spend-cap constants (enforced from S04).

0.3.1 (S01-ratified §8.4): ``ErrorCode.METHOD_NOT_ALLOWED`` (405 + ``Allow``,
Q-66 (ADR-Q7)) and the routing steps at the head of ``ERROR_CHECK_ORDER``; Q-86 (Q-12)
``paused_budget`` exits (``resume_target``, ``can_exit_paused_budget``,
7-day auto-cancel); Q-85 (Q-11) ``remaining_budget_minor`` / ``reservation_allowed``;
Q-87 (Q-13) calendar windows (``SPEND_WINDOW_TZ``, ``window_reset_utc``,
``retry_after_seconds``).

0.3.2 (S01-ratified §8.5, SR-16, SR-17): exit decisions for ``paused_budget`` as
a structured result (``decide_paused_budget_exit`` ->
``PausedBudgetExitDecision`` with ``reason`` and ``alert``); resume refused once
the auto-cancel is due, judged on database time (keyword ``db_now``); an invalid
stored previous state refuses resume, allows cancel and raises
``PausedBudgetAlert.INVALID_PREVIOUS_STATE``; elapsed-time and deadline checks
compare in UTC; pinned ``tzdata`` and ``load_spend_window_zone`` /
``SpendWindowZoneError`` for the startup refusal.

0.4.0 (S02-ratified D-28 to D-47; docs/architecture/S02_COMMAND_CONTRACT.md): goal
commands (``GoalCommandV1``, ``GoalCommandResultV1``, ``decide_goal_command``), the
codes ``version_conflict`` and ``invalid_transition`` (409), ``COMMAND_CHECK_ORDER``,
the events ``goal.paused``, ``goal.resumed`` and ``goal.cancelled``,
``parse_event_for_consumer``, ``AuditRecordV1``, the event page and its opaque
cursor, the goal id in ``request_fingerprint`` for routes with path parameters,
and the column names of migration 0003. No S01 model, status, transition, check
order or stored fingerprint changes.

0.5.0 (S03-ratified D-53 to D-60; docs/architecture/S03_WORKFLOW_DESIGN.md): the system
events ``goal.planning_started`` and ``goal.failed`` with ``SystemReasonCode``; resume of
a goal that was paused in ``accepted`` (D-55, one new transition); the names, types and
ID functions of the goal workflow (``workflow``); ``WORKFLOW_STARTER_CONSUMER`` and
``RETIRED_CONSUMERS``.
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
from .audit import (
    AUDIT_ACTION_GOAL_COMMAND,
    AUDIT_RECORD_MAX_BYTES,
    ActorRole,
    AuditRecordV1,
)
from .columns import (
    AUDIT_LOG_COLUMN_MAP,
    AUDIT_LOG_COLUMNS,
    CONSUMER_INBOX_COLUMNS,
    CONSUMER_INBOX_OUTCOMES,
    DELIVERY_PROBE_CONSUMER,
    DOMAIN_EVENTS_COLUMNS,
    GOAL_REQUEST_RESPONSE_STATUSES,
    GOAL_TRANSITION_COLUMNS,
    OUTBOX_QUARANTINE_REASONS,
    OUTBOX_RELAY_READ_COLUMNS,
    RETIRED_CONSUMERS,
    WORKFLOW_STARTER_CONSUMER,
)
from .commands import (
    COMMAND_EVENT_TYPES,
    COMMAND_REASON_CODES,
    GOAL_COMMANDS_ROUTE,
    INTERRUPTED_GOAL_STATUSES,
    MAX_ROW_VERSION,
    REFUSAL_CHECK_STEPS,
    REFUSAL_ERROR_CODES,
    RESUMABLE_INTERRUPTED_STATUSES,
    CommandOutcome,
    CommandReasonCode,
    CommandRefusalReason,
    GoalCommand,
    GoalCommandDecision,
    GoalCommandResultV1,
    GoalCommandV1,
    decide_goal_command,
)
from .currency import ISO_4217_CODES, is_iso4217
from .errors import (
    ALLOW_HEADER_ERROR_CODES,
    COMMAND_CHECK_ORDER,
    DEFAULT_MAX_BODY_BYTES,
    ERROR_CHECK_ORDER,
    HTTP_STATUS_BY_ERROR_CODE,
    RETRY_AFTER_ERROR_CODES,
    UNSUPPORTED_GOAL_TYPE_ERROR_TYPE,
    ErrorCheck,
    ErrorCode,
    ErrorV1,
    http_status_for,
    requires_allow_header,
    requires_retry_after,
)
from .event_page import (
    EVENT_CURSOR_PATTERN,
    EVENT_PAGE_DATA,
    EVENT_PAGE_DEFAULT_LIMIT,
    EVENT_PAGE_MAX_LIMIT,
    GOAL_EVENTS_ROUTE,
    GoalCreatedEventDataV1,
    GoalEventItemV1,
    GoalEventPageV1,
    GoalEventsQuery,
    GoalEventsQueryV1,
    GoalStatusChangeEventDataV1,
    GoalSystemChangeEventDataV1,
    InvalidEventCursorError,
    build_goal_event_page,
    decode_event_cursor,
    encode_event_cursor,
    parse_goal_events_query,
    project_goal_event,
)
from .events import (
    EVENT_AGGREGATE_TYPES,
    EVENT_PAYLOADS,
    EVENT_SCHEMA_ID,
    GOAL_WORKFLOW_ACTOR_ID,
    OUTBOX_BLUEPRINT_DDL_COLUMNS,
    OUTBOX_COLUMN_MAP,
    OUTBOX_COLUMNS,
    OUTBOX_RELAY_COLUMNS,
    SYSTEM_EVENT_TYPES,
    ActorType,
    EventEnvelopeV1,
    GoalCancelledPayloadV1,
    GoalCreatedPayloadV1,
    GoalFailedPayloadV1,
    GoalPausedPayloadV1,
    GoalPlanningStartedPayloadV1,
    GoalResumedPayloadV1,
    SystemReasonCode,
    envelope_row,
    parse_event_for_consumer,
    system_event_allowed_from,
)
from .goals import (
    GOAL_HREF_PREFIX,
    OUTBOUND_DISABLED_MESSAGE,
    S01_GOAL_TYPES,
    S01_INDUSTRY_PACK,
    GoalAcceptedV1,
    GoalCreateV1,
    GoalExecutionV1,
    GoalNextV1,
    GoalReadV1,
    GoalSuccessV1,
    GoalTargetV1,
    GoalType,
    check_deadline_window,
    goal_href,
)
from .hashing import canonical_json, canonical_request_hash, request_fingerprint
from .idempotency import (
    IDEMPOTENCY_KEY_MAX_LENGTH,
    IDEMPOTENCY_KEY_MIN_LENGTH,
    IDEMPOTENCY_KEY_PATTERN,
    IDEMPOTENCY_RETENTION_DAYS,
    InvalidIdempotencyKeyError,
    is_valid_idempotency_key,
    validate_idempotency_key,
)
from .industry_pack import IndustryPackManifestV1, PackEntity, PackReleaseStatus
from .jcs import (
    MAX_JSON_DEPTH,
    MAX_SAFE_INTEGER,
    CanonicalJsonError,
    CanonicalJsonReason,
    jcs_canonicalize,
    parse_json_strict,
)
from .lifecycle import (
    GOAL_TRANSITIONS,
    INITIAL_GOAL_STATUS,
    PAUSED_BUDGET_AUTO_CANCEL_AFTER,
    PAUSED_BUDGET_RESUMABLE_STATES,
    TERMINAL_GOAL_STATUSES,
    GoalStatus,
    PausedBudgetAlert,
    PausedBudgetExitDecision,
    PausedBudgetExitReason,
    can_exit_paused_budget,
    can_transition,
    decide_paused_budget_exit,
    paused_budget_auto_cancel_due,
    resume_target,
)
from .money import (
    AMOUNT_MINOR_MAX,
    SUPPORTED_CURRENCIES,
    AmountMinor,
    Currency,
    DecimalString,
)
from .spend_caps import (
    SPEND_CAP_CURRENCY,
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_GOAL_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    SPEND_WINDOW_TZ,
    SpendWindow,
    SpendWindowZoneError,
    SpendWindowZoneErrorReason,
    load_spend_window_zone,
    remaining_budget_minor,
    reservation_allowed,
    retry_after_seconds,
    window_remaining_minor,
    window_reset_utc,
    window_start_utc,
)
from .validation import (
    MAX_VALIDATION_DETAILS,
    error_code_for_validation,
    is_unsupported_goal_type,
    safe_validation_details,
)
from .workflow import (
    GOAL_CHANGED_SIGNAL,
    GOAL_STATE_QUERY,
    GOAL_TASK_QUEUE,
    GOAL_WORKFLOW_TYPE,
    NOT_THIS_GOAL,
    SYNTHETIC_STEPS,
    GoalActivity,
    GoalRef,
    GoalTransitionInput,
    GoalWorkflowState,
    InvalidGoalWorkflowIdError,
    Snapshot,
    SnapshotOutcome,
    SyntheticStepInput,
    goal_workflow_id,
    parse_goal_workflow_id,
)

__version__ = "0.5.0"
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
    # pre-S01 amendments (S01-ratified §6)
    "parse_json_strict",
    "CanonicalJsonError",
    "request_fingerprint",
    "OUTBOX_COLUMN_MAP",
    "safe_validation_details",
    "error_code_for_validation",
    # goals
    "GoalType",
    "GoalTargetV1",
    "GoalSuccessV1",
    "GoalExecutionV1",
    "GoalNextV1",
    "S01_GOAL_TYPES",
    "S01_INDUSTRY_PACK",
    "GOAL_HREF_PREFIX",
    "goal_href",
    "OUTBOUND_DISABLED_MESSAGE",
    "check_deadline_window",
    # lifecycle
    "GoalStatus",
    "GOAL_TRANSITIONS",
    "TERMINAL_GOAL_STATUSES",
    "INITIAL_GOAL_STATUS",
    "can_transition",
    # paused_budget exits (Q-86 (Q-12))
    "PAUSED_BUDGET_RESUMABLE_STATES",
    "PAUSED_BUDGET_AUTO_CANCEL_AFTER",
    "resume_target",
    "decide_paused_budget_exit",
    "PausedBudgetExitDecision",
    "PausedBudgetExitReason",
    "PausedBudgetAlert",
    "can_exit_paused_budget",
    "paused_budget_auto_cancel_due",
    # errors / validation
    "HTTP_STATUS_BY_ERROR_CODE",
    "RETRY_AFTER_ERROR_CODES",
    "ALLOW_HEADER_ERROR_CODES",
    "UNSUPPORTED_GOAL_TYPE_ERROR_TYPE",
    "DEFAULT_MAX_BODY_BYTES",
    "MAX_VALIDATION_DETAILS",
    "ERROR_CHECK_ORDER",
    "COMMAND_CHECK_ORDER",
    "ErrorCheck",
    "http_status_for",
    "requires_retry_after",
    "requires_allow_header",
    "is_unsupported_goal_type",
    # events
    "EVENT_SCHEMA_ID",
    "EVENT_PAYLOADS",
    "EVENT_AGGREGATE_TYPES",
    "OUTBOX_COLUMNS",
    "OUTBOX_RELAY_COLUMNS",
    "OUTBOX_BLUEPRINT_DDL_COLUMNS",
    "ActorType",
    "GoalCreatedPayloadV1",
    "GoalPausedPayloadV1",
    "GoalResumedPayloadV1",
    "GoalCancelledPayloadV1",
    "envelope_row",
    "parse_event_for_consumer",
    "system_event_allowed_from",
    # system events (0.5.0)
    "GoalPlanningStartedPayloadV1",
    "GoalFailedPayloadV1",
    "SystemReasonCode",
    "SYSTEM_EVENT_TYPES",
    "GOAL_WORKFLOW_ACTOR_ID",
    # goal workflow (0.5.0)
    "GoalRef",
    "GoalTransitionInput",
    "SyntheticStepInput",
    "Snapshot",
    "SnapshotOutcome",
    "GoalWorkflowState",
    "GoalActivity",
    "goal_workflow_id",
    "parse_goal_workflow_id",
    "InvalidGoalWorkflowIdError",
    "GOAL_WORKFLOW_TYPE",
    "GOAL_TASK_QUEUE",
    "GOAL_CHANGED_SIGNAL",
    "GOAL_STATE_QUERY",
    "NOT_THIS_GOAL",
    "SYNTHETIC_STEPS",
    # goal commands (0.4.0)
    "GoalCommandV1",
    "GoalCommandResultV1",
    "GoalCommand",
    "CommandReasonCode",
    "CommandOutcome",
    "CommandRefusalReason",
    "GoalCommandDecision",
    "decide_goal_command",
    "COMMAND_REASON_CODES",
    "COMMAND_EVENT_TYPES",
    "REFUSAL_CHECK_STEPS",
    "REFUSAL_ERROR_CODES",
    "INTERRUPTED_GOAL_STATUSES",
    "RESUMABLE_INTERRUPTED_STATUSES",
    "GOAL_COMMANDS_ROUTE",
    "MAX_ROW_VERSION",
    # audit records (0.4.0)
    "AuditRecordV1",
    "ActorRole",
    "AUDIT_ACTION_GOAL_COMMAND",
    "AUDIT_RECORD_MAX_BYTES",
    # event page (0.4.0)
    "GoalEventPageV1",
    "GoalEventItemV1",
    "GoalCreatedEventDataV1",
    "GoalStatusChangeEventDataV1",
    "GoalSystemChangeEventDataV1",
    "GoalEventsQuery",
    "GoalEventsQueryV1",
    "InvalidEventCursorError",
    "EVENT_CURSOR_PATTERN",
    "EVENT_PAGE_DATA",
    "EVENT_PAGE_DEFAULT_LIMIT",
    "EVENT_PAGE_MAX_LIMIT",
    "GOAL_EVENTS_ROUTE",
    "build_goal_event_page",
    "decode_event_cursor",
    "encode_event_cursor",
    "parse_goal_events_query",
    "project_goal_event",
    # database columns shared with migration 0003, the relay and the API (0.4.0)
    "AUDIT_LOG_COLUMNS",
    "AUDIT_LOG_COLUMN_MAP",
    "CONSUMER_INBOX_COLUMNS",
    "CONSUMER_INBOX_OUTCOMES",
    "DELIVERY_PROBE_CONSUMER",
    "DOMAIN_EVENTS_COLUMNS",
    "GOAL_REQUEST_RESPONSE_STATUSES",
    "GOAL_TRANSITION_COLUMNS",
    "OUTBOX_QUARANTINE_REASONS",
    "OUTBOX_RELAY_READ_COLUMNS",
    # consumer names (0.5.0)
    "WORKFLOW_STARTER_CONSUMER",
    "RETIRED_CONSUMERS",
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
    # canonical JSON / hashing / idempotency
    "canonical_json",
    "jcs_canonicalize",
    "CanonicalJsonReason",
    "MAX_JSON_DEPTH",
    "MAX_SAFE_INTEGER",
    "InvalidIdempotencyKeyError",
    "is_valid_idempotency_key",
    "IDEMPOTENCY_KEY_MIN_LENGTH",
    "IDEMPOTENCY_KEY_MAX_LENGTH",
    "IDEMPOTENCY_KEY_PATTERN",
    "IDEMPOTENCY_RETENTION_DAYS",
    # money / currency
    "AmountMinor",
    "AMOUNT_MINOR_MAX",
    "Currency",
    "SUPPORTED_CURRENCIES",
    "DecimalString",
    "ISO_4217_CODES",
    "is_iso4217",
    # spend caps (Q-70 (Q-8), Q-85 (Q-11), Q-87 (Q-13); enforced from S04)
    "SPEND_CAP_PER_GOAL_MINOR",
    "SPEND_CAP_PER_TENANT_DAY_MINOR",
    "SPEND_CAP_GLOBAL_MONTH_MINOR",
    "SPEND_CAP_CURRENCY",
    "SPEND_WINDOW_TZ",
    "SpendWindow",
    "load_spend_window_zone",
    "SpendWindowZoneError",
    "SpendWindowZoneErrorReason",
    "window_remaining_minor",
    "remaining_budget_minor",
    "reservation_allowed",
    "window_start_utc",
    "window_reset_utc",
    "retry_after_seconds",
    "__version__",
    "CONTRACTS_VERSION",
]
