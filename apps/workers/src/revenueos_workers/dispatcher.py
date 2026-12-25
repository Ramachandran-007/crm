"""Runs the consumer for one event, inside one transaction of that event's tenant (design 3.4).

The app role only. The relay passes the two ids and nothing else; the event is read again here,
under the tenant's row level security, so a pair that does not belong together finds nothing.
The inbox row and the effect commit together or not at all.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC
from uuid import UUID

import sqlalchemy.exc as sa_exc
from sqlalchemy import Connection, Engine, text

from revenueos_contracts import OUTBOX_COLUMN_MAP
from revenueos_persistence import TenantContextError, tenant_transaction

from .consumer import Consumer, DeliveredEvent, InvalidEvent
from .db import TIMEOUT_STATES, sqlstate
from .faults import Faults

log = logging.getLogger("revenueos_workers.dispatcher")

_FIELDS = [field for field in OUTBOX_COLUMN_MAP if field != "payload"]
_READ_EVENT_SQL = text(
    f"SELECT {', '.join(OUTBOX_COLUMN_MAP[f] for f in _FIELDS)}, payload::text"  # noqa: S608 - contract constants
    " FROM outbox_events WHERE id = :event_id AND tenant_id = :tenant_id"
)
_LIMIT_TIME_SQL = text("SELECT set_config('transaction_timeout', :ms, true)")
_GOAL_SQL = text("SELECT 1 FROM goals WHERE id = :goal_id AND tenant_id = :tenant_id")
_INBOX_SQL = text(
    "INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome)"
    " VALUES (:tenant_id, :consumer, :event_id, 'applied') ON CONFLICT DO NOTHING RETURNING event_id"
)
_PREDECESSOR_SQL = text(
    """
    SELECT 1 FROM domain_events d
      JOIN consumer_inbox i ON i.tenant_id = d.tenant_id AND i.event_id = d.id AND i.consumer = :consumer
     WHERE d.tenant_id = :tenant_id AND d.aggregate_type = :aggregate_type
       AND d.aggregate_id = :aggregate_id AND d.aggregate_version = :version
    """
)
_WITHOUT_INBOX_ROW_SQL = text(
    """
    SELECT o.id FROM outbox_events o
     WHERE o.tenant_id = :tenant_id AND o.published_at IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM consumer_inbox i
                        WHERE i.tenant_id = o.tenant_id AND i.event_id = o.id AND i.consumer = o.delivered_by)
     ORDER BY o.occurred_at, o.id
    """
)


class Rejected(Exception):
    """Trying again cannot help."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class DeliveryFailed(Exception):
    """Trying again may help. Holds names only, never the text of the cause."""

    def __init__(self, code: str, exc_type: str, state: str | None) -> None:
        self.code, self.exc_type, self.sqlstate = code, exc_type, state
        super().__init__(code)


class DispatcherUnavailable(Exception):
    """No connection, so nothing was tried."""


class _LostCommit(Exception):
    """Test only: roll back and still report success."""


class Dispatcher:
    def __init__(
        self, engine: Engine, consumer: Consumer, *, timeout_seconds: int, faults: Faults | None = None
    ) -> None:
        self._engine, self._consumer, self._faults = engine, consumer, faults or Faults()
        self._timeout_ms = str(timeout_seconds * 1000)
        self._dropped_total = 0

    @property
    def consumer_name(self) -> str:
        return self._consumer.name

    def deliver(self, tenant_id: UUID, event_id: UUID) -> bool:
        """True: processed now. False: this consumer had already processed it. Both are success."""
        self._faults.at("relay_poison_kill", event_id)
        try:
            connection = self._engine.connect()
        except sa_exc.SQLAlchemyError:
            raise DispatcherUnavailable from None
        dropped: list[int] = []
        with connection:
            try:
                with tenant_transaction(connection, tenant_id) as conn:
                    fresh = self._process(conn, tenant_id, event_id, dropped)
                    self._faults.at("consumer_kill_before_commit", event_id)
                    if self._faults.loses_commit(event_id):
                        raise _LostCommit
            except (Rejected, DispatcherUnavailable):
                raise
            except _LostCommit:
                return True
            except sa_exc.SQLAlchemyError as exc:
                state = sqlstate(exc)
                code = "dispatch_timeout" if state in TIMEOUT_STATES else "db_error"
                raise DeliveryFailed(code, type(exc).__name__, state) from None
            except TenantContextError as exc:
                raise DeliveryFailed("db_error", type(exc).__name__, None) from None
            except Exception as exc:  # any fault of a consumer: bounded attempts, then quarantine
                raise DeliveryFailed("consumer_error", type(exc).__name__, None) from None
        if fresh and dropped:  # counted once per processed event, after its commit (M3)
            self._dropped_total += sum(dropped)
            log.warning(
                "unknown payload fields dropped",
                extra={
                    "event": "metric.event_payload_fields_dropped",
                    "count": sum(dropped),
                    "total": self._dropped_total,
                },
            )
        return fresh

    def _process(self, conn: Connection, tenant_id: UUID, event_id: UUID, dropped: list[int]) -> bool:
        conn.execute(_LIMIT_TIME_SQL, {"ms": self._timeout_ms})
        row = conn.execute(_READ_EVENT_SQL, {"event_id": event_id, "tenant_id": tenant_id}).one_or_none()
        if row is None:
            raise Rejected("event_not_found")
        *values, payload_text = row
        stored = dict(zip(_FIELDS, values, strict=True))
        stored["occurred_at_utc"] = stored["occurred_at_utc"].astimezone(UTC)  # the same instant
        try:
            event = self._consumer.validate(DeliveredEvent(stored, payload_text), dropped.append)
        except InvalidEvent:
            raise Rejected("event_invalid") from None
        if (event.tenant_id, event.event_id) != (tenant_id, event_id):
            raise Rejected("event_invalid")
        ids = {"tenant_id": tenant_id, "consumer": self._consumer.name}
        if conn.execute(_GOAL_SQL, {"goal_id": event.aggregate_id, "tenant_id": tenant_id}).one_or_none() is None:
            raise Rejected("aggregate_not_found")
        if conn.execute(_INBOX_SQL, {**ids, "event_id": event_id}).one_or_none() is None:
            return False
        if event.aggregate_version > 1:
            before = {
                **ids,
                "aggregate_type": event.aggregate_type,
                "aggregate_id": event.aggregate_id,
                "version": event.aggregate_version - 1,
            }
            if conn.execute(_PREDECESSOR_SQL, before).one_or_none() is None:
                raise Rejected("predecessor_missing")
        self._faults.at("consumer_error", event_id)
        self._consumer.apply(conn, event)
        return True

    def published_without_inbox_row(self, tenants: Iterable[UUID]) -> list[tuple[UUID, UUID]]:
        """The relay's own second check (SR-78 c): ``(event, tenant)`` pairs of the given tenants."""
        found: list[tuple[UUID, UUID]] = []
        for tenant_id in sorted(tenants):
            with tenant_transaction(self._engine, tenant_id) as conn:
                rows = conn.execute(_WITHOUT_INBOX_ROW_SQL, {"tenant_id": tenant_id}).scalars()
                found += [(event_id, tenant_id) for event_id in rows]
        return found
