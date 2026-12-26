"""Database column names that S02 code and migration 0003 share (contract 0.4.0),
and the consumer names (0.5.0).

Pure data: this module reads no database. It mirrors
``docs/architecture/S02_DB_RELAY_DESIGN.md`` §1.2 and §2, so that the migration,
the relay, the API and the tests compare against one list. The two
``outbox_events`` lists that S01 already had (``OUTBOX_COLUMN_MAP`` and
``OUTBOX_RELAY_COLUMNS``) stay in ``events``.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from .events import OUTBOX_COLUMN_MAP, OUTBOX_RELAY_COLUMNS

__all__ = [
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
    "RETIRED_CONSUMERS",
    "WORKFLOW_STARTER_CONSUMER",
]

# ``domain_events`` (permanent ledger, D-30): exactly the 14 envelope columns,
# with the same names as in ``outbox_events``, and no delivery column.
DOMAIN_EVENTS_COLUMNS: frozenset[str] = frozenset(OUTBOX_COLUMN_MAP.values())

# What the relay role may SELECT on ``outbox_events`` (R, 15 columns): the nine
# columns it may UPDATE (``OUTBOX_RELAY_COLUMNS``, W) plus what it needs to pick
# and order events. Never ``payload``, ``actor_id`` or ``trace_id``.
OUTBOX_RELAY_READ_COLUMNS: frozenset[str] = OUTBOX_RELAY_COLUMNS | {
    "id",
    "tenant_id",
    "aggregate_type",
    "aggregate_id",
    "aggregate_version",
    "occurred_at",
}

# Values of ``outbox_events.quarantine_reason``.
OUTBOX_QUARANTINE_REASONS: frozenset[str] = frozenset({"attempts_exhausted", "rejected"})

# ``consumer_inbox`` (insert only) and its outcomes.
CONSUMER_INBOX_COLUMNS: frozenset[str] = frozenset(
    {"tenant_id", "consumer", "event_id", "processed_at", "outcome"}
)
CONSUMER_INBOX_OUTCOMES: frozenset[str] = frozenset({"applied", "ignored"})
# The one live consumer since S03 (S03_WORKFLOW_DESIGN.md §2.2), and those before it. Receipts
# of a retired consumer still count as "the previous event was processed" (§2.5, SR-121).
WORKFLOW_STARTER_CONSUMER: Final = "workflow_starter"
DELIVERY_PROBE_CONSUMER: Final = "delivery_probe"  # S02
RETIRED_CONSUMERS: Final[tuple[str, ...]] = (DELIVERY_PROBE_CONSUMER,)

# The only ``goals`` columns the app role may UPDATE: exactly those a command writes.
GOAL_TRANSITION_COLUMNS: frozenset[str] = frozenset(
    {"status", "row_version", "updated_at", "status_entered_at", "interrupted_status"}
)

# Stored answers: 202 for ``POST /v1/goals``, 200 for ``POST /v1/goals/{goal_id}/commands``.
GOAL_REQUEST_RESPONSE_STATUSES: frozenset[int] = frozenset({200, 202})

# ``AuditRecordV1`` field -> ``audit_log`` column. 1:1 and total over the model
# (asserted by a package test). Only two names differ, as for the outbox.
AUDIT_LOG_COLUMN_MAP: Mapping[str, str] = MappingProxyType(
    {
        "record_version": "record_version",
        "audit_id": "id",
        "tenant_id": "tenant_id",
        "occurred_at_utc": "occurred_at",
        "request_id": "request_id",
        "correlation_id": "correlation_id",
        "actor_type": "actor_type",
        "actor_id": "actor_id",
        "actor_roles": "actor_roles",
        "action": "action",
        "command": "command",
        "goal_id": "goal_id",
        "expected_row_version": "expected_row_version",
        "reason_code": "reason_code",
        "outcome": "outcome",
        "refusal_reason": "refusal_reason",
        "error_code": "error_code",
        "from_status": "from_status",
        "to_status": "to_status",
        "row_version": "row_version",
        "event_id": "event_id",
        "alert": "alert",
    }
)
AUDIT_LOG_COLUMNS: frozenset[str] = frozenset(AUDIT_LOG_COLUMN_MAP.values())
