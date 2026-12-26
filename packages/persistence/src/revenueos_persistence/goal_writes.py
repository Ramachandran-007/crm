"""The one writer of goal state and events (docs/architecture/S03_WORKFLOW_DESIGN.md §4.4).

The API and the workflow activities change a goal only through this module: ``change_status``, then
``write_event``, in the same transaction. ``tests/ci/check_one_writer.py`` (S03-SEC-19) refuses
``UPDATE goals`` and an ``INSERT`` into either event table anywhere else.

Nothing here decides whether a change is allowed, and nothing here opens a transaction. The caller
decides from ``GOAL_TRANSITIONS`` (contracts package) on the row it has read, and holds a
``tenant_transaction``; without one, row-level security leaves no row to change. This module does not
import the contracts package: statuses and event rows arrive as plain values.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any, Final

from sqlalchemy import Connection, text

__all__ = ["EVENT_COLUMNS", "change_status", "write_event"]

# The envelope columns, the same in both event tables. The outbox's delivery columns belong to the relay.
EVENT_COLUMNS: Final = (
    "id",
    "tenant_id",
    "event_type",
    "event_version",
    "aggregate_type",
    "aggregate_id",
    "aggregate_version",
    "occurred_at",
    "correlation_id",
    "causation_id",
    "actor_type",
    "actor_id",
    "trace_id",
    "payload",
)

# Exactly the five columns the app role may update, guarded by the state that the caller has read.
_UPDATE_GOAL_SQL = text(
    """
    UPDATE goals
       SET status = :to_status, row_version = :new_row_version, interrupted_status = :interrupted_status,
           status_entered_at = now(), updated_at = now()
     WHERE tenant_id = :tenant_id AND id = :goal_id AND status = :from_status AND row_version = :row_version
    """
)

_EVENT_VALUES = (
    f"({', '.join(EVENT_COLUMNS)}) "
    f"VALUES ({', '.join('CAST(:payload AS jsonb)' if c == 'payload' else ':' + c for c in EVENT_COLUMNS)})"
)
_INSERT_LEDGER_SQL = text("INSERT INTO domain_events " + _EVENT_VALUES)
_INSERT_OUTBOX_SQL = text("INSERT INTO outbox_events " + _EVENT_VALUES)


def change_status(
    conn: Connection,
    tenant_id: uuid.UUID,
    goal_id: uuid.UUID,
    from_status: str,
    to_status: str,
    row_version: int,
    interrupted_status: str | None,
) -> bool:
    """Move the goal from ``from_status`` at ``row_version`` to ``to_status`` at ``row_version + 1``.

    ``interrupted_status`` is stored as given; ``None`` clears it. ``False`` means that the goal is no
    longer in that state, or is not visible to this tenant: nothing was changed. The caller must then
    give up and roll back. It must never try again with a newer version, because the decision was made
    on the old one.
    """
    changed = conn.execute(
        _UPDATE_GOAL_SQL,
        {
            "tenant_id": tenant_id,
            "goal_id": goal_id,
            "from_status": from_status,
            "to_status": to_status,
            "row_version": row_version,
            "new_row_version": row_version + 1,
            "interrupted_status": interrupted_status,
        },
    ).rowcount
    return bool(changed == 1)


def write_event(conn: Connection, row: Mapping[str, Any]) -> None:
    """Write one event: the ledger row, then the delivery row, from the same values
    (S02_DB_RELAY_DESIGN.md §2.4). ``row`` has exactly ``EVENT_COLUMNS``; ``payload`` is JSON text."""
    if row.keys() != set(EVENT_COLUMNS):
        # Names only. A value may be content.
        raise ValueError(f"an event row has exactly these columns: {', '.join(EVENT_COLUMNS)}")
    conn.execute(_INSERT_LEDGER_SQL, row)
    conn.execute(_INSERT_OUTBOX_SQL, row)
