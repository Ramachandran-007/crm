"""Audit record of a goal command (D-32, D-36; S02_COMMAND_CONTRACT.md §6).

One record for each applied, *no change* and refused command. It holds no body
text, no unknown field name or value, no ``Idempotency-Key``, no token and no
goal text. Every field is bounded, so a record never grows with the request.
``columns.AUDIT_LOG_COLUMN_MAP`` maps the fields to ``audit_log``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import Field, StrictInt, model_validator

from ._base import ContractModel, OpaqueId, UtcDatetime
from .commands import (
    COMMAND_REASON_CODES,
    MAX_ROW_VERSION,
    REFUSAL_CHECK_STEPS,
    REFUSAL_ERROR_CODES,
    CommandOutcome,
    CommandReasonCode,
    CommandRefusalReason,
    GoalCommand,
)
from .errors import ErrorCode
from .events import ActorType
from .lifecycle import GoalStatus, PausedBudgetAlert, can_transition

__all__ = ["AUDIT_ACTION_GOAL_COMMAND", "AUDIT_RECORD_MAX_BYTES", "ActorRole", "AuditRecordV1"]

AUDIT_ACTION_GOAL_COMMAND: Final = "goal.command"

# Upper bound of one record as RFC 8785 JSON, whatever the request was (NEG-58).
AUDIT_RECORD_MAX_BYTES: Final = 2048


class ActorRole(StrEnum):
    """The role names an audit record may hold (CAPABILITY_POLICY.md §2)."""

    AGENT = "agent"
    BUSINESS_OWNER = "business_owner"
    ENTERPRISE_SUPERVISOR = "enterprise_supervisor"
    PLATFORM_SRE = "platform_sre"
    SECURITY_COMPLIANCE = "security_compliance"


_RowVersion = Annotated[int | None, Field(ge=1, le=MAX_ROW_VERSION, strict=True)]
R = CommandRefusalReason

# Refused before the body was read, or because it could not be read.
_NO_COMMAND: Final = frozenset(
    {R.AGENT_NOT_PERMITTED, R.CAPABILITY_MISSING, R.RATE_LIMITED, R.BODY_INVALID}
)
# Can also be found inside the transaction, after validation passed (a tenant
# suspended meanwhile, a key taken by a concurrent request): the two request
# fields are then either both recorded or both ``null``.
_FOUND_TWICE: Final = frozenset({R.TENANT_NOT_ACTIVE, R.IDEMPOTENCY_KEY_CONFLICT})
_AFTER_VALIDATION: Final = frozenset({"resource", "row_version", "transition"})
_AFTER_GOAL_READ: Final = frozenset({"row_version", "transition"})


class AuditRecordV1(ContractModel):
    """``audit_log`` record, version 1. All fields are set by the server.

    ``goal_id`` is a recorded value, not a reference: it may name a goal that is
    not in this tenant. A request value that failed validation is ``null``, never
    the value as sent.
    """

    record_version: Annotated[StrictInt, Field(ge=1, le=1)] = 1
    audit_id: UUID
    tenant_id: Annotated[UUID, Field(description="Tenant of the principal")]
    occurred_at_utc: Annotated[UtcDatetime, Field(description="Database now()")]
    request_id: OpaqueId
    correlation_id: UUID
    actor_type: Literal[ActorType.HUMAN, ActorType.AGENT]
    actor_id: OpaqueId
    actor_roles: Annotated[
        tuple[ActorRole, ...],
        Field(max_length=len(ActorRole), description="Known role names only, sorted, no repeats"),
    ]
    action: Literal["goal.command"] = AUDIT_ACTION_GOAL_COMMAND
    command: GoalCommand | None
    goal_id: UUID | None
    expected_row_version: _RowVersion
    reason_code: CommandReasonCode | None
    outcome: CommandOutcome
    refusal_reason: CommandRefusalReason | None
    error_code: ErrorCode | None
    from_status: GoalStatus | None
    to_status: GoalStatus | None
    row_version: _RowVersion
    event_id: UUID | None
    alert: PausedBudgetAlert | None

    @model_validator(mode="after")
    def _actor_is_consistent(self) -> AuditRecordV1:
        if list(self.actor_roles) != sorted(set(self.actor_roles)):
            raise ValueError("actor_roles must be sorted and without repeats")
        # D-47: a token with ``agent`` and a human role never gets this far.
        if ActorRole.AGENT in self.actor_roles and len(self.actor_roles) > 1:
            raise ValueError("agent cannot be combined with another role")
        is_agent = self.actor_roles == (ActorRole.AGENT,)
        if is_agent is not (self.actor_type is ActorType.AGENT):
            raise ValueError("actor_type must be agent exactly when the only known role is agent")
        return self

    @model_validator(mode="after")
    def _fields_fit_outcome(self) -> AuditRecordV1:
        if (self.expected_row_version is None) is not (self.reason_code is None):
            raise ValueError("expected_row_version and reason_code are recorded together")
        if self.reason_code is not None and (
            self.command is None or self.reason_code not in COMMAND_REASON_CODES[self.command]
        ):
            raise ValueError("reason_code is not allowed for this command")
        if self.reason_code is not None and self.goal_id is None:
            # Request fields mean that step 8 passed, and step 8 needs a goal id (SR-92).
            raise ValueError("a record with request fields names the goal")
        if (self.event_id is not None) is not (self.outcome is CommandOutcome.APPLIED):
            raise ValueError("event_id is set exactly when the command was applied")
        if self.outcome is CommandOutcome.REFUSED:
            self._check_refused()
        else:
            self._check_done()
        return self

    def _check_done(self) -> None:
        if self.refusal_reason is not None or self.error_code is not None:
            raise ValueError("refusal_reason and error_code are set only when refused")
        if (
            self.command is None
            or self.goal_id is None
            or self.expected_row_version is None
            or self.from_status is None
            or self.to_status is None
            or self.row_version is None
        ):
            raise ValueError("a command that was not refused records the request and the goal")
        if self.outcome is CommandOutcome.APPLIED:
            if not can_transition(self.from_status, self.to_status):
                raise ValueError("not an allowed transition")
            if self.row_version != self.expected_row_version + 1:
                raise ValueError("an applied command raises row_version by one")
        elif self.from_status is not self.to_status or self.row_version != self.expected_row_version:
            raise ValueError("no change leaves the status and row_version as they were")

    def _check_refused(self) -> None:
        reason = self.refusal_reason
        if reason is None or self.error_code is not REFUSAL_ERROR_CODES[reason]:
            raise ValueError("a refusal records its reason and the code that belongs to it")
        step = REFUSAL_CHECK_STEPS[reason]
        if self.to_status is not None:
            raise ValueError("a refused command has no to_status")
        if step in _AFTER_VALIDATION:
            if self.command is None or self.goal_id is None or self.reason_code is None:
                raise ValueError("a refusal after validation records the request")
        elif self.reason_code is not None and reason not in _FOUND_TWICE:
            raise ValueError("request fields are recorded only after validation passed")
        if reason in _NO_COMMAND and self.command is not None:
            raise ValueError("command is unknown at this step")
        if step == "command_authorization" and self.command is not GoalCommand.RESUME:
            raise ValueError("only resume is refused at this step")
        goal_was_read = step in _AFTER_GOAL_READ
        if goal_was_read is not (self.from_status is not None) or goal_was_read is not (
            self.row_version is not None
        ):
            raise ValueError("from_status and row_version are recorded exactly when the goal was read")
        if step == "transition" and self.row_version != self.expected_row_version:
            raise ValueError("a transition is judged only on the current version")
        if self.alert is not None and not goal_was_read:
            raise ValueError("no alert before the goal was read")
        if reason is R.INVALID_PREVIOUS_STATE and self.alert is None:
            raise ValueError("a corrupt stored status raises an alert")
