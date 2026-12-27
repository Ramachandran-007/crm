"""Goal commands: ``POST /v1/goals/{goal_id}/commands`` (contract 0.4.0).

Design: ``docs/architecture/S02_COMMAND_CONTRACT.md`` §1, §2 and §6.3 (D-28,
D-34, D-36, D-43 to D-46). This module holds the request and result models, the
two closed lists (``CommandReasonCode``, ``CommandRefusalReason``) and the pure
decision function ``decide_goal_command``. It reads no database and no clock.

What a caller of ``decide_goal_command`` must still do: check who may send the
command (steps 4 and 6a), read the goal and the database's ``now()`` in the same
transaction, write the change with a conditional ``UPDATE`` (zero rows updated is
``version_conflict``, never a retry loop), and write the event, the key record
and the audit record with it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, NoReturn
from uuid import UUID

from pydantic import Field, StrictInt, ValidationInfo, field_validator, model_validator

from ._base import ContractModel
from .errors import ErrorCode
from .lifecycle import (
    PAUSED_BUDGET_RESUMABLE_STATES,
    TERMINAL_GOAL_STATUSES,
    GoalStatus,
    PausedBudgetAlert,
    PausedBudgetExitReason,
    decide_paused_budget_exit,
)
from .prices import MODEL_CALL_ESTIMATE_MINOR
from .spend_caps import reservation_allowed

__all__ = [
    "COMMAND_EVENT_TYPES",
    "COMMAND_REASON_CODES",
    "GOAL_COMMANDS_ROUTE",
    "INTERRUPTED_GOAL_STATUSES",
    "MAX_ROW_VERSION",
    "REFUSAL_CHECK_STEPS",
    "REFUSAL_ERROR_CODES",
    "RESUMABLE_INTERRUPTED_STATUSES",
    "CommandOutcome",
    "CommandReasonCode",
    "CommandRefusalReason",
    "GoalCommand",
    "GoalCommandDecision",
    "GoalCommandResultV1",
    "GoalCommandV1",
    "decide_goal_command",
]

# The route template, exactly as ``request_fingerprint`` must receive it.
GOAL_COMMANDS_ROUTE: Final = "/v1/goals/{goal_id}/commands"

# ``goals.row_version`` is a 32-bit integer column.
MAX_ROW_VERSION: Final = 2_147_483_647

S = GoalStatus


class GoalCommand(StrEnum):
    PAUSE = "pause"
    RESUME = "resume"
    CANCEL = "cancel"


class CommandReasonCode(StrEnum):
    """Why the caller acts. Recorded, never used to decide anything.

    Closed list, confirmed by the security reviewer (S02_SECURITY_REVIEW.md
    §3.2). A new value needs a contract MINOR, the reviewer's confirmation, and
    consumers deployed before producers.
    """

    OPERATOR_REQUEST = "operator_request"
    SAFETY_STOP = "safety_stop"
    REVIEW_NEEDED = "review_needed"
    REVIEW_COMPLETED = "review_completed"
    NO_LONGER_NEEDED = "no_longer_needed"
    CREATED_IN_ERROR = "created_in_error"


COMMAND_REASON_CODES: Mapping[GoalCommand, frozenset[CommandReasonCode]] = MappingProxyType(
    {
        GoalCommand.PAUSE: frozenset(
            {
                CommandReasonCode.OPERATOR_REQUEST,
                CommandReasonCode.SAFETY_STOP,
                CommandReasonCode.REVIEW_NEEDED,
            }
        ),
        GoalCommand.RESUME: frozenset(
            {CommandReasonCode.OPERATOR_REQUEST, CommandReasonCode.REVIEW_COMPLETED}
        ),
        GoalCommand.CANCEL: frozenset(
            {
                CommandReasonCode.OPERATOR_REQUEST,
                CommandReasonCode.SAFETY_STOP,
                CommandReasonCode.NO_LONGER_NEEDED,
                CommandReasonCode.CREATED_IN_ERROR,
            }
        ),
    }
)

# The event an applied command writes. *No change* and refused commands write none.
COMMAND_EVENT_TYPES: Mapping[GoalCommand, str] = MappingProxyType(
    {
        GoalCommand.PAUSE: "goal.paused",
        GoalCommand.RESUME: "goal.resumed",
        GoalCommand.CANCEL: "goal.cancelled",
    }
)

# ---- request and result ---------------------------------------------------------


class GoalCommandV1(ContractModel):
    """Body of ``POST /v1/goals/{goal_id}/commands``: closed, all fields required.

    There is no free-text field, so nothing personal can reach an event, an
    audit record or a log through a command.
    """

    command: GoalCommand
    expected_row_version: Annotated[
        StrictInt,
        Field(ge=1, le=MAX_ROW_VERSION, description="The row_version the caller last read"),
    ]
    reason_code: Annotated[
        CommandReasonCode,
        Field(
            description=(
                "pause: operator_request, safety_stop, review_needed. "
                "resume: operator_request, review_completed. "
                "cancel: operator_request, safety_stop, no_longer_needed, created_in_error."
            )
        ),
    ]

    # A field validator, not a model validator: the error must name ``reason_code``.
    @field_validator("reason_code")
    @classmethod
    def _allowed_for_command(cls, value: CommandReasonCode, info: ValidationInfo) -> CommandReasonCode:
        command = info.data.get("command")  # absent if ``command`` itself is invalid
        if command is not None and value not in COMMAND_REASON_CODES[command]:
            raise ValueError("not allowed for this command")
        return value


class GoalCommandResultV1(ContractModel):
    """The 200 answer, also stored and replayed for the same key.

    It describes the moment of the command, not the present.
    """

    goal_id: UUID
    command: GoalCommand
    status: Annotated[GoalStatus, Field(description="The goal's status after the command")]
    row_version: Annotated[
        StrictInt, Field(ge=1, description="The goal's row_version after the command")
    ]
    event_id: Annotated[UUID | None, Field(description="The event written; null means no change")]

    @model_validator(mode="after")
    def _status_fits_command(self) -> GoalCommandResultV1:
        if self.command is GoalCommand.RESUME:
            if self.status not in RESUMABLE_INTERRUPTED_STATUSES or self.event_id is None:
                raise ValueError("a resume always changes the goal to accepted, planning or running")
        elif self.status is not _COMMAND_TARGET[self.command]:
            raise ValueError("status does not fit the command")
        return self


# ---- refusal reasons (audit only, never sent to the client) ------------------------


class CommandOutcome(StrEnum):
    APPLIED = "applied"
    NO_CHANGE = "no_change"
    REFUSED = "refused"


class CommandRefusalReason(StrEnum):
    """Why a command was refused (D-36). For the audit record only: the client
    gets the error code and never the reason."""

    TENANT_NOT_ACTIVE = "tenant_not_active"
    AGENT_NOT_PERMITTED = "agent_not_permitted"
    CAPABILITY_MISSING = "capability_missing"
    RATE_LIMITED = "rate_limited"
    BODY_INVALID = "body_invalid"
    IDEMPOTENCY_KEY_INVALID = "idempotency_key_invalid"
    STEP_UP_UNAVAILABLE = "step_up_unavailable"
    COMMAND_NOT_PERMITTED = "command_not_permitted"
    IDEMPOTENCY_KEY_CONFLICT = "idempotency_key_conflict"
    VALIDATION_FAILED = "validation_failed"
    GOAL_NOT_FOUND = "goal_not_found"
    VERSION_CONFLICT = "version_conflict"
    GOAL_CLOSED = "goal_closed"
    GOAL_NOT_PAUSED = "goal_not_paused"
    INTERRUPTED_STATUS_NOT_RESUMABLE = "interrupted_status_not_resumable"
    INVALID_PREVIOUS_STATE = "invalid_previous_state"
    PAUSED_BUDGET_PAUSE_REFUSED = "paused_budget_pause_refused"
    AUTO_CANCEL_DUE = "auto_cancel_due"
    PAUSED_BUDGET_RESUME_UNAVAILABLE = "paused_budget_resume_unavailable"  # S02 and S03: no budget check
    BUDGET_NOT_AVAILABLE = "budget_not_available"  # 0.6.0: less than one model call is left


R = CommandRefusalReason

# reason -> (step of ``COMMAND_CHECK_ORDER``, code returned to the client).
_REFUSALS: Final[Mapping[CommandRefusalReason, tuple[str, ErrorCode]]] = MappingProxyType(
    {
        R.TENANT_NOT_ACTIVE: ("tenant_status_and_capability", ErrorCode.FORBIDDEN),
        R.AGENT_NOT_PERMITTED: ("tenant_status_and_capability", ErrorCode.FORBIDDEN),
        R.CAPABILITY_MISSING: ("tenant_status_and_capability", ErrorCode.FORBIDDEN),
        R.RATE_LIMITED: ("rate_and_spend", ErrorCode.RATE_LIMITED),
        R.BODY_INVALID: ("parse_canonical", ErrorCode.VALIDATION_FAILED),
        R.IDEMPOTENCY_KEY_INVALID: ("parse_canonical", ErrorCode.VALIDATION_FAILED),
        R.STEP_UP_UNAVAILABLE: ("command_authorization", ErrorCode.FORBIDDEN),
        R.COMMAND_NOT_PERMITTED: ("command_authorization", ErrorCode.FORBIDDEN),
        R.IDEMPOTENCY_KEY_CONFLICT: ("idempotency", ErrorCode.IDEMPOTENCY_KEY_CONFLICT),
        R.VALIDATION_FAILED: ("validation", ErrorCode.VALIDATION_FAILED),
        R.GOAL_NOT_FOUND: ("resource", ErrorCode.NOT_FOUND),
        R.VERSION_CONFLICT: ("row_version", ErrorCode.VERSION_CONFLICT),
        R.GOAL_CLOSED: ("transition", ErrorCode.INVALID_TRANSITION),
        R.GOAL_NOT_PAUSED: ("transition", ErrorCode.INVALID_TRANSITION),
        R.INTERRUPTED_STATUS_NOT_RESUMABLE: ("transition", ErrorCode.INVALID_TRANSITION),
        R.INVALID_PREVIOUS_STATE: ("transition", ErrorCode.INVALID_TRANSITION),
        R.PAUSED_BUDGET_PAUSE_REFUSED: ("transition", ErrorCode.INVALID_TRANSITION),
        R.AUTO_CANCEL_DUE: ("transition", ErrorCode.INVALID_TRANSITION),
        R.PAUSED_BUDGET_RESUME_UNAVAILABLE: ("transition", ErrorCode.INVALID_TRANSITION),
        R.BUDGET_NOT_AVAILABLE: ("transition", ErrorCode.INVALID_TRANSITION),
    }
)
REFUSAL_CHECK_STEPS: Mapping[CommandRefusalReason, str] = MappingProxyType(
    {reason: step for reason, (step, _) in _REFUSALS.items()}
)
REFUSAL_ERROR_CODES: Mapping[CommandRefusalReason, ErrorCode] = MappingProxyType(
    {reason: code for reason, (_, code) in _REFUSALS.items()}
)

# ---- the state table (30 combinations, §2) -----------------------------------------

# What a pause can interrupt, and so what ``goals.interrupted_status`` can hold.
INTERRUPTED_GOAL_STATUSES: frozenset[GoalStatus] = frozenset(
    {S.ACCEPTED, S.PLANNING, S.RUNNING, S.AWAITING_APPROVAL, S.BLOCKED}
)
# The only statuses a paused goal can go back to: D-28, and ``accepted`` since D-55 (0.5.0).
# ``awaiting_approval`` and ``blocked`` stay refused.
RESUMABLE_INTERRUPTED_STATUSES: frozenset[GoalStatus] = PAUSED_BUDGET_RESUMABLE_STATES | {S.ACCEPTED}

_COMMAND_TARGET: Final[Mapping[GoalCommand, GoalStatus]] = MappingProxyType(
    {GoalCommand.PAUSE: S.PAUSED, GoalCommand.CANCEL: S.CANCELLED}
)


@dataclass(frozen=True, slots=True)
class GoalCommandDecision:
    """Result of ``decide_goal_command``.

    - ``to_status``: the status after the command; ``None`` if refused.
    - ``row_version``: the version after the command. Applied: one more than
      before. *No change* and refused: the current one.
    - ``interrupted_status``: the value to store, **only when applied**. ``None``
      clears the column. On *no change* leave the column alone.
    - ``alert``: the stored interrupted status is corrupt. The caller MUST emit
      and record it whatever the outcome is, an allowed cancel included.

    Like ``PausedBudgetExitDecision`` it has no truth value: use ``.outcome``.
    """

    command: GoalCommand
    outcome: CommandOutcome
    from_status: GoalStatus
    to_status: GoalStatus | None
    row_version: int
    interrupted_status: GoalStatus | None = None
    refusal_reason: CommandRefusalReason | None = None
    alert: PausedBudgetAlert | None = None

    def __post_init__(self) -> None:
        refused = self.outcome is CommandOutcome.REFUSED
        if refused is not (self.refusal_reason is not None) or refused is not (self.to_status is None):
            raise ValueError("a refusal has a reason and no target status, and nothing else has")
        if self.interrupted_status is not None and self.outcome is not CommandOutcome.APPLIED:
            raise ValueError("only an applied command changes the interrupted status")

    def __bool__(self) -> NoReturn:
        raise TypeError("GoalCommandDecision has no truth value; use .outcome")

    @property
    def error_code(self) -> ErrorCode | None:
        """The code to return: ``version_conflict`` or ``invalid_transition`` if refused."""
        return None if self.refusal_reason is None else REFUSAL_ERROR_CODES[self.refusal_reason]

    @property
    def event_type(self) -> str | None:
        """The event to write; ``None`` unless the command was applied."""
        return COMMAND_EVENT_TYPES[self.command] if self.outcome is CommandOutcome.APPLIED else None


def _stored_status(value: object) -> GoalStatus | None:
    """The stored interrupted status, or ``None`` if it is missing or unknown."""
    if isinstance(value, str):
        try:
            return GoalStatus(value)
        except ValueError:
            return None
    return None


def _version(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{name} must be an integer of at least 1")
    return value


def decide_goal_command(
    command: GoalCommand | str,
    *,
    expected_row_version: int,
    status: GoalStatus | str,
    row_version: int,
    interrupted_status: GoalStatus | str | None,
    status_entered_at: datetime | None,
    db_now: datetime,
    budget_remaining_minor: int | None = None,
) -> GoalCommandDecision:
    """Decide steps 10 (``row_version``) and 11 (``transition``) for one command.

    Pure. ``status``, ``row_version``, ``interrupted_status`` and
    ``status_entered_at`` are the goal as read in the deciding transaction, and
    ``db_now`` is that transaction's PostgreSQL ``now()``, never the API host's
    clock. The two times are used only for a goal in ``paused_budget``.

    - A version that is not the current one is refused with ``version_conflict``
      in every state, also where the goal already has the wanted status.
    - ``pause`` applies from the five statuses in ``INTERRUPTED_GOAL_STATUSES``
      and stores the one it interrupted.
    - ``resume`` applies only to a ``paused`` goal whose stored interrupted
      status is exactly ``accepted``, ``planning`` or ``running``, and goes back to
      that one. The status comes from the database, never from the request (D-55).
      ``can_transition`` is not enough here: it also allows ``paused -> failed | cancelled | blocked``, so
      a corrupt stored status would end the goal.
    - ``cancel`` applies from every status that is not closed, whatever is
      stored, so no goal is ever stuck.
    - ``paused_budget`` goes through ``decide_paused_budget_exit``. Its resume also needs
      ``budget_remaining_minor`` (0.6.0, D-63): the lowest of the three limits, read in the
      same transaction (``remaining_budget_minor``). Less than one model call is refused with
      ``budget_not_available``. Without the argument the resume is always refused. That the
      caller is a ``business_owner`` is step 6a and not checked here.
    - A missing or unknown stored status of a ``paused`` or ``paused_budget`` goal
      gives ``alert`` for every command, also when the version is stale.

    A malformed argument (unknown command or status, a version below 1, a naive
    time for ``paused_budget``) is a programming error or corrupt data: ``ValueError``.
    """
    cmd = GoalCommand(command)
    current = GoalStatus(status)
    version = _version(row_version, "row_version")
    expected = _version(expected_row_version, "expected_row_version")

    alert: PausedBudgetAlert | None = None

    def refused(reason: CommandRefusalReason) -> GoalCommandDecision:
        return GoalCommandDecision(
            cmd, CommandOutcome.REFUSED, current, None, version, refusal_reason=reason, alert=alert
        )

    def applied(to: GoalStatus, *, interrupted: GoalStatus | None = None) -> GoalCommandDecision:
        return GoalCommandDecision(
            cmd, CommandOutcome.APPLIED, current, to, version + 1, interrupted_status=interrupted, alert=alert
        )

    # First, so that a corrupt stored status is reported whatever the outcome is (SR-91).
    stored = _stored_status(interrupted_status)
    budget_reason: PausedBudgetExitReason | None = None
    if current is S.PAUSED_BUDGET:
        if status_entered_at is None:
            raise ValueError("status_entered_at is required for a goal in paused_budget")
        budget = decide_paused_budget_exit(
            interrupted_status,
            # A resume goes to the stored status. If that is not a legal one, any legal
            # target gives the true reason, ``invalid_previous_state``.
            _COMMAND_TARGET.get(
                cmd, stored if stored is not None and stored in PAUSED_BUDGET_RESUMABLE_STATES else S.PLANNING
            ),
            actor_type="human",
            entered_at=status_entered_at,
            db_now=db_now,
        )
        budget_reason, alert = budget.reason, budget.alert
    elif current is S.PAUSED and stored not in INTERRUPTED_GOAL_STATUSES:
        alert = PausedBudgetAlert.INVALID_PREVIOUS_STATE

    if expected != version:
        return refused(R.VERSION_CONFLICT)

    # The wanted status is already there: nothing to do (D-34).
    if current is _COMMAND_TARGET.get(cmd):
        return GoalCommandDecision(cmd, CommandOutcome.NO_CHANGE, current, current, version, alert=alert)
    if current in TERMINAL_GOAL_STATUSES:
        return refused(R.GOAL_CLOSED)

    if budget_reason is not None:
        if budget_reason is PausedBudgetExitReason.HUMAN_CANCEL:
            return applied(S.CANCELLED)
        if cmd is GoalCommand.PAUSE:
            return refused(R.PAUSED_BUDGET_PAUSE_REFUSED)
        if budget_reason is PausedBudgetExitReason.INVALID_PREVIOUS_STATE:
            return refused(R.INVALID_PREVIOUS_STATE)
        if budget_reason is PausedBudgetExitReason.AUTO_CANCEL_DUE:
            return refused(R.AUTO_CANCEL_DUE)
        if budget_reason is not PausedBudgetExitReason.HUMAN_RESUME or stored is None or budget_remaining_minor is None:
            return refused(R.PAUSED_BUDGET_RESUME_UNAVAILABLE)
        if not reservation_allowed(MODEL_CALL_ESTIMATE_MINOR, budget_remaining_minor):
            return refused(R.BUDGET_NOT_AVAILABLE)
        return applied(stored)

    if cmd is GoalCommand.CANCEL:
        return applied(S.CANCELLED)
    if cmd is GoalCommand.PAUSE:
        return applied(S.PAUSED, interrupted=current)

    # resume
    if current is not S.PAUSED:
        return refused(R.GOAL_NOT_PAUSED)
    if stored is None or alert is not None:
        return refused(R.INVALID_PREVIOUS_STATE)
    if stored not in RESUMABLE_INTERRUPTED_STATUSES:
        return refused(R.INTERRUPTED_STATUS_NOT_RESUMABLE)
    return applied(stored)
