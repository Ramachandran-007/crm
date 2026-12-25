"""Audit records of goal commands (D-32, D-36; S02_COMMAND_CONTRACT.md §6). No FastAPI, no I/O.

``CommandAttempt`` collects what is known about one request to the command route, step by step.
``audit_record`` turns it into a validated ``AuditRecordV1``: the contract model refuses a record
whose fields do not fit its outcome. Nothing here ever holds body text, an unknown field, the
``Idempotency-Key`` or the token.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from revenueos_contracts import (
    AUDIT_LOG_COLUMN_MAP,
    REFUSAL_ERROR_CODES,
    ActorRole,
    ActorType,
    AuditRecordV1,
    CommandOutcome,
    CommandRefusalReason,
    GoalCommand,
    GoalCommandV1,
    GoalStatus,
    PausedBudgetAlert,
)

from .capabilities import is_agent, known_roles
from .tokens import Principal

__all__ = ["CommandAttempt", "Refusal", "audit_record", "audit_row"]


@dataclass
class CommandAttempt:
    """One authenticated request to the command route, for a tenant that exists."""

    principal: Principal
    request_id: str
    correlation_id: uuid.UUID
    goal_id: uuid.UUID | None  # the path id; None if it is not a UUID
    command: GoalCommand | None = None  # known after parsing, if it is one of the three
    request: GoalCommandV1 | None = None  # only after validation passed


@dataclass(frozen=True)
class Refusal:
    """Why a command was refused. ``from_status`` and ``row_version`` only if the goal was read."""

    reason: CommandRefusalReason
    from_status: GoalStatus | None = None
    row_version: int | None = None
    alert: PausedBudgetAlert | None = None


def audit_record(
    attempt: CommandAttempt,
    *,
    audit_id: uuid.UUID,
    db_now: datetime,
    outcome: CommandOutcome,
    refusal: Refusal | None = None,
    from_status: GoalStatus | None = None,
    to_status: GoalStatus | None = None,
    row_version: int | None = None,
    event_id: uuid.UUID | None = None,
    alert: PausedBudgetAlert | None = None,
) -> AuditRecordV1:
    principal, request = attempt.principal, attempt.request
    if refusal is not None:
        from_status, row_version, alert = refusal.from_status, refusal.row_version, refusal.alert
    return AuditRecordV1(
        audit_id=audit_id,
        tenant_id=principal.tenant_id,
        occurred_at_utc=db_now,
        request_id=attempt.request_id,
        correlation_id=attempt.correlation_id,
        actor_type=ActorType.AGENT if is_agent(principal.roles) else ActorType.HUMAN,
        actor_id=principal.sub,
        actor_roles=tuple(ActorRole(role) for role in known_roles(principal.roles)),
        command=attempt.command,
        goal_id=attempt.goal_id,
        expected_row_version=None if request is None else request.expected_row_version,
        reason_code=None if request is None else request.reason_code,
        outcome=outcome,
        refusal_reason=None if refusal is None else refusal.reason,
        error_code=None if refusal is None else REFUSAL_ERROR_CODES[refusal.reason],
        from_status=from_status,
        to_status=to_status,
        row_version=row_version,
        event_id=event_id,
        alert=alert,
    )


def _plain(value: Any) -> Any:
    return value.value if isinstance(value, Enum) else value


def audit_row(record: AuditRecordV1) -> dict[str, Any]:
    """Map the record 1:1 onto ``audit_log`` columns."""
    row = {column: _plain(getattr(record, field)) for field, column in AUDIT_LOG_COLUMN_MAP.items()}
    row["actor_roles"] = [role.value for role in record.actor_roles]
    return row
