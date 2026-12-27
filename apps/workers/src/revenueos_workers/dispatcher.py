"""Delivers one event in three parts (S03 design, section 2.2): check, tell the consumer, receipt.

The app role only. The relay passes the two ids and nothing else; the event is read again here,
under the tenant's row level security, so a pair that does not belong together finds nothing.
The first and the last part are one transaction each. Between them the consumer makes its network
call, with no transaction open. A crash there repeats the call; the consumer allows that.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC
from typing import Final
from uuid import UUID

import sqlalchemy.exc as sa_exc
from sqlalchemy import Connection, Engine, text

from revenueos_contracts import OUTBOX_COLUMN_MAP, EventEnvelopeV1
from revenueos_contracts.columns import RETIRED_CONSUMERS
from revenueos_persistence import TenantContextError, tenant_transaction

from .consumer import Consumer, DeliveredEvent, InvalidEvent, Refused, ServiceUnavailable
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
_RECEIVED_SQL = text(
    "SELECT 1 FROM consumer_inbox WHERE tenant_id = :tenant_id AND consumer = :consumer AND event_id = :event_id"
)
_INBOX_SQL = text(
    "INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome)"
    " VALUES (:tenant_id, :consumer, :event_id, 'applied') ON CONFLICT DO NOTHING RETURNING event_id"
)
_PREDECESSOR_SQL = text(
    """
    SELECT 1 FROM domain_events d
      JOIN consumer_inbox i ON i.tenant_id = d.tenant_id AND i.event_id = d.id AND i.consumer = ANY(:accepted)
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


# Shares of the dispatch timeout: 4 s, 4 s and 2 s of 10 s. The lease is planned with the whole.
CHECK_SHARE: Final = 0.4
TELL_SHARE: Final = 0.4
RECEIPT_SHARE: Final = 0.2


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
        self._timeout_seconds = timeout_seconds
        self._accepted = [consumer.name, *RETIRED_CONSUMERS]  # whose receipts count for the event before (SR-121)
        self._dropped_total = 0

    @property
    def consumer_name(self) -> str:
        return self._consumer.name

    def deliver(self, tenant_id: UUID, event_id: UUID) -> bool:
        """True: processed now. False: this consumer had already processed it. Both are success."""
        self._faults.at("relay_poison_kill", event_id)
        dropped: list[int] = []
        with self._transaction(tenant_id, CHECK_SHARE) as conn:
            event = self._check(conn, tenant_id, event_id, dropped)
        if event is None:
            return False
        self._tell(event)
        self._faults.at("relay_kill_after_signal", event_id)
        try:
            with self._transaction(tenant_id, RECEIPT_SHARE) as conn:
                receipt = {"tenant_id": tenant_id, "consumer": self._consumer.name, "event_id": event_id}
                fresh = conn.execute(_INBOX_SQL, receipt).one_or_none() is not None
                self._faults.at("consumer_kill_before_commit", event_id)
                if self._faults.loses_commit(event_id):
                    raise _LostCommit
        except _LostCommit:
            return True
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

    def _tell(self, event: EventEnvelopeV1) -> None:
        """No transaction is open here."""
        try:
            self._faults.at("relay_error_before_signal", event.event_id)
            self._consumer.tell(event, self._timeout_seconds * TELL_SHARE)
        except (ServiceUnavailable, Refused):
            raise
        except Exception as exc:  # a fault of our own call: like a refusal, about this one workflow
            raise Refused("call_error", type(exc).__name__) from None

    @contextmanager
    def _transaction(self, tenant_id: UUID, share: float) -> Iterator[Connection]:
        """One transaction of the tenant with its time limit. Every error leaves it as one of ours."""
        try:
            connection = self._engine.connect()
        except sa_exc.SQLAlchemyError:
            raise DispatcherUnavailable from None
        with connection:
            try:
                with tenant_transaction(connection, tenant_id) as conn:
                    conn.execute(_LIMIT_TIME_SQL, {"ms": str(int(self._timeout_seconds * share * 1000))})
                    yield conn
            except (Rejected, _LostCommit):
                raise
            except sa_exc.SQLAlchemyError as exc:
                state = sqlstate(exc)
                code = "dispatch_timeout" if state in TIMEOUT_STATES else "db_error"
                raise DeliveryFailed(code, type(exc).__name__, state) from None
            except TenantContextError as exc:
                raise DeliveryFailed("db_error", type(exc).__name__, None) from None
            except Exception as exc:  # any fault of a consumer: bounded attempts, then quarantine
                raise DeliveryFailed("consumer_error", type(exc).__name__, None) from None

    def _check(
        self, conn: Connection, tenant_id: UUID, event_id: UUID, dropped: list[int]
    ) -> EventEnvelopeV1 | None:
        """The event, or None if this consumer has its receipt already. Writes nothing."""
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
        if conn.execute(_GOAL_SQL, {"goal_id": event.aggregate_id, "tenant_id": tenant_id}).one_or_none() is None:
            raise Rejected("aggregate_not_found")
        receipt = {"tenant_id": tenant_id, "consumer": self._consumer.name, "event_id": event_id}
        if conn.execute(_RECEIVED_SQL, receipt).one_or_none() is not None:
            return None
        if event.aggregate_version > 1:
            before = {
                "tenant_id": tenant_id,
                "accepted": self._accepted,
                "aggregate_type": event.aggregate_type,
                "aggregate_id": event.aggregate_id,
                "version": event.aggregate_version - 1,
            }
            if conn.execute(_PREDECESSOR_SQL, before).one_or_none() is None:
                raise Rejected("predecessor_missing")
        self._faults.at("consumer_error", event_id)
        return event

    def published_without_inbox_row(self, tenants: Iterable[UUID]) -> list[tuple[UUID, UUID]]:
        """The relay's own second check (SR-78 c): ``(event, tenant)`` pairs of the given tenants."""
        found: list[tuple[UUID, UUID]] = []
        for tenant_id in sorted(tenants):
            with tenant_transaction(self._engine, tenant_id) as conn:
                rows = conn.execute(_WITHOUT_INBOX_ROW_SQL, {"tenant_id": tenant_id}).scalars()
                found += [(event_id, tenant_id) for event_id in rows]
        return found
