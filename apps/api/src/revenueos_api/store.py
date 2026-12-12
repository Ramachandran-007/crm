"""Goal intake persistence (ROS-005, ROS-006, ROS-007). No FastAPI import.

Every statement runs inside ``revenueos_persistence.tenant_transaction(engine, tenant_id)``,
the only sanctioned way to set tenant context (D-05). ``tenant_id`` always comes from the
authenticated ``Principal`` (A-01). All SQL uses bound parameters; no model or client text is
ever turned into SQL.

``create_goal`` is ONE transaction (D-09), with no external side effect before COMMIT:

1. re-read the tenant status (a suspension between the auth check and the write is honoured);
2. ``INSERT INTO goal_requests … ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id``.
   A concurrent identical request blocks here on the winner's uncommitted row until the winner
   commits or rolls back (``lock_timeout`` bounds the wait -> 503);
3. if nothing was inserted: ``SELECT`` the winner's row. Same principal AND same fingerprint ->
   replay its stored 202 body; otherwise -> one identical 409;
4. otherwise: ``INSERT INTO goals``; [test-only fault point ``after_goal_insert``];
   ``INSERT INTO outbox_events`` (the ``goal.created`` envelope mapped with ``OUTBOX_COLUMN_MAP``);
   COMMIT. The deferred FK ``goal_requests -> goals`` is checked at COMMIT.

``goal_requests`` stores ``principal_id``, ``request_fingerprint``, ``response_status`` = 202 and
``response_summary`` = the ``GoalAcceptedV1`` body (ids only). Never the request body (D-23).
``created_at``/``expires_at`` use the column defaults, so ``expires_at = created_at + 7 days``.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

import sqlalchemy.exc as sa_exc
from sqlalchemy import Connection, Engine, text

from revenueos_contracts import (
    OUTBOX_COLUMN_MAP,
    EventEnvelopeV1,
    GoalAcceptedV1,
    GoalCreateV1,
    GoalReadV1,
)
from revenueos_contracts.events import ActorType, GoalCreatedPayloadV1
from revenueos_contracts.goals import GoalType
from revenueos_persistence import new_id, tenant_transaction

from .tokens import Principal

__all__ = [
    "POLICY_VERSION",
    "Conflict",
    "Created",
    "DependencyUnavailable",
    "GoalStore",
    "Replayed",
    "TenantNotActive",
    "TenantUnknown",
    "classify_db_error",
]

# ADR Q-24: no policy engine exists in S01. A static marker, never a granted policy.
POLICY_VERSION: Final = "policy@0.0.0-s01"
FAULT_POINT_AFTER_GOAL_INSERT: Final = "after_goal_insert"

# SQLSTATEs that mean "a dependency is unavailable or contended; retry later" -> 503.
_RETRYABLE_SQLSTATES: Final = {
    "55P03": "lock_timeout",  # lock_not_available (lock_timeout expired, D-09)
    "57014": "query_canceled",  # statement_timeout / cancel
    "40001": "serialization_failure",
    "40P01": "deadlock_detected",
    "57P01": "db_admin_shutdown",
    "57P02": "db_crash_shutdown",
    "57P03": "db_cannot_connect_now",
    "53300": "db_too_many_connections",
}

_IDENT_RE = re.compile(r"[a-z_][a-z0-9_]{0,62}")


class TenantUnknown(Exception):
    """The token's tenant does not exist (-> the identical 401, D-04)."""


class TenantNotActive(Exception):
    """The tenant exists but is not active (-> 403, D-04)."""


class DependencyUnavailable(Exception):
    """The DB is unreachable, contended or timed out (-> 503 + Retry-After)."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class _WinnerVanished(Exception):
    """ON CONFLICT skipped but the winner's row is not visible (cannot happen without a purge)."""


@dataclass(frozen=True)
class Created:
    accepted: GoalAcceptedV1


@dataclass(frozen=True)
class Replayed:
    accepted: GoalAcceptedV1


@dataclass(frozen=True)
class Conflict:
    pass


CreateOutcome = Created | Replayed | Conflict


def classify_db_error(exc: BaseException) -> str | None:
    """Return a 503 reason for retryable DB failures, ``None`` for anything else (-> 500)."""
    if isinstance(exc, sa_exc.TimeoutError):
        return "db_pool_timeout"
    if isinstance(exc, sa_exc.DisconnectionError):
        return "db_disconnected"
    if isinstance(exc, sa_exc.DBAPIError):
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate in _RETRYABLE_SQLSTATES:
            return _RETRYABLE_SQLSTATES[sqlstate]
        if exc.connection_invalidated:
            return "db_disconnected"
        if isinstance(exc, (sa_exc.OperationalError, sa_exc.InterfaceError)) and sqlstate is None:
            return "db_unavailable"  # connection refused / closed: no SQLSTATE from the server
    return None


_TENANT_STATUS_SQL = text("SELECT status FROM tenants WHERE id = :tenant_id")

_INSERT_REQUEST_SQL = text(
    """
    INSERT INTO goal_requests (id, tenant_id, idempotency_key, principal_id, request_fingerprint,
                               goal_id, response_status, response_summary)
    VALUES (:id, :tenant_id, :idempotency_key, :principal_id, :request_fingerprint,
            :goal_id, 202, CAST(:response_summary AS jsonb))
    ON CONFLICT (tenant_id, idempotency_key) DO NOTHING
    RETURNING id
    """
)

_SELECT_REQUEST_SQL = text(
    """
    SELECT principal_id, request_fingerprint, response_status, response_summary
      FROM goal_requests
     WHERE tenant_id = :tenant_id AND idempotency_key = :idempotency_key
    """
)

_INSERT_GOAL_SQL = text(
    """
    INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent,
                       goal_spec, outbound_enabled, max_model_spend_minor, currency, deadline, policy_version)
    VALUES (:id, :tenant_id, 'accepted', :goal_type, :industry_pack, :requested_by, :original_intent,
            CAST(:goal_spec AS jsonb), false, :max_model_spend_minor, :currency, :deadline, :policy_version)
    """
)

_READ_GOAL_SQL = text(
    """
    SELECT id, status, goal_type, industry_pack, outbound_enabled, created_at, updated_at, row_version
      FROM goals
     WHERE tenant_id = :tenant_id AND id = :goal_id
    """
)


def _outbox_insert_sql() -> Any:
    columns = [OUTBOX_COLUMN_MAP[field] for field in EventEnvelopeV1.model_fields]
    if len(set(columns)) != len(columns) or not all(_IDENT_RE.fullmatch(c) for c in columns):
        raise RuntimeError("OUTBOX_COLUMN_MAP must map 1:1 to plain identifiers")
    values = [f"CAST(:{c} AS jsonb)" if c == "payload" else f":{c}" for c in columns]
    return text(f"INSERT INTO outbox_events ({', '.join(columns)}) VALUES ({', '.join(values)})")  # noqa: S608


_INSERT_OUTBOX_SQL = _outbox_insert_sql()


def _envelope_row(envelope: EventEnvelopeV1) -> dict[str, Any]:
    """Map the validated envelope 1:1 onto ``outbox_events`` columns (D-02)."""
    row: dict[str, Any] = {}
    for field, column in OUTBOX_COLUMN_MAP.items():
        value = getattr(envelope, field)
        if field == "payload":
            value = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
        elif isinstance(value, ActorType):
            value = value.value
        row[column] = value
    return row


class GoalStore:
    def __init__(
        self,
        engine: Engine,
        *,
        fault_hook: Callable[[str], None] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._engine = engine
        self._fault_hook = fault_hook
        self._clock = clock

    # -- helpers ---------------------------------------------------------------------------
    @staticmethod
    def _require_active(conn: Connection, tenant_id: uuid.UUID) -> None:
        status = conn.execute(_TENANT_STATUS_SQL, {"tenant_id": tenant_id}).scalar_one_or_none()
        if status is None:
            raise TenantUnknown()
        if status != "active":
            raise TenantNotActive()

    @staticmethod
    def _db_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except sa_exc.SQLAlchemyError as exc:
            reason = classify_db_error(exc)
            if reason is not None:
                raise DependencyUnavailable(reason) from None
            raise

    # -- public API ------------------------------------------------------------------------
    def ping(self) -> None:
        """Readiness: a round trip to PostgreSQL with the app role. Raises DependencyUnavailable."""

        def _ping() -> None:
            with self._engine.connect() as conn:
                conn.execute(text("SELECT 1")).scalar_one()
                conn.rollback()

        self._db_call(_ping)

    def check_tenant_active(self, tenant_id: uuid.UUID) -> None:
        """D-04 step 2. Never cached (ADR-Q10): every request reads the current status."""

        def _check() -> None:
            with tenant_transaction(self._engine, tenant_id) as conn:
                self._require_active(conn, tenant_id)

        self._db_call(_check)

    def read_goal(self, *, tenant_id: uuid.UUID, goal_id: uuid.UUID) -> GoalReadV1 | None:
        def _read() -> GoalReadV1 | None:
            with tenant_transaction(self._engine, tenant_id) as conn:
                row = conn.execute(_READ_GOAL_SQL, {"tenant_id": tenant_id, "goal_id": goal_id}).one_or_none()
            if row is None:
                return None
            return GoalReadV1(
                goal_id=row.id,
                status=row.status,
                goal_type=row.goal_type,
                industry_pack=row.industry_pack,
                outbound_enabled=row.outbound_enabled,
                created_at=row.created_at,
                updated_at=row.updated_at,
                row_version=row.row_version,
            )

        return self._db_call(_read)

    def create_goal(
        self,
        *,
        principal: Principal,
        idempotency_key: str,
        fingerprint: str,
        goal: GoalCreateV1,
        request_id: str,
        correlation_id: uuid.UUID,
    ) -> CreateOutcome:
        for _attempt in range(2):
            try:
                return self._db_call(
                    lambda: self._create_once(principal, idempotency_key, fingerprint, goal, request_id, correlation_id)
                )
            except _WinnerVanished:
                continue
        raise DependencyUnavailable("idempotency_record_unavailable")

    def _create_once(
        self,
        principal: Principal,
        idempotency_key: str,
        fingerprint: str,
        goal: GoalCreateV1,
        request_id: str,
        correlation_id: uuid.UUID,
    ) -> CreateOutcome:
        tenant_id = principal.tenant_id
        goal_id, event_id = new_id(), new_id()
        accepted = GoalAcceptedV1.build(goal_id=goal_id, event_id=event_id)
        with tenant_transaction(self._engine, tenant_id) as conn:
            self._require_active(conn, tenant_id)
            inserted = conn.execute(
                _INSERT_REQUEST_SQL,
                {
                    "id": new_id(),
                    "tenant_id": tenant_id,
                    "idempotency_key": idempotency_key,
                    "principal_id": principal.sub,
                    "request_fingerprint": fingerprint,
                    "goal_id": goal_id,
                    "response_summary": accepted.model_dump_json(),
                },
            ).scalar_one_or_none()
            if inserted is None:
                winner = conn.execute(
                    _SELECT_REQUEST_SQL, {"tenant_id": tenant_id, "idempotency_key": idempotency_key}
                ).one_or_none()
                if winner is None:
                    raise _WinnerVanished()
                if winner.principal_id != principal.sub or winner.request_fingerprint != fingerprint:
                    return Conflict()
                if winner.response_status != 202:
                    raise RuntimeError("stored idempotency record has an unexpected status")
                return Replayed(GoalAcceptedV1.model_validate(winner.response_summary))

            execution = goal.execution
            conn.execute(
                _INSERT_GOAL_SQL,
                {
                    "id": goal_id,
                    "tenant_id": tenant_id,
                    "goal_type": GoalType(goal.goal_type).value,
                    "industry_pack": goal.industry_pack,
                    "requested_by": principal.sub,
                    "original_intent": goal.intent,
                    "goal_spec": json.dumps(
                        goal.model_dump(mode="json", exclude={"intent"}), separators=(",", ":"), ensure_ascii=False
                    ),
                    "max_model_spend_minor": execution.max_model_spend_minor,
                    "currency": execution.currency,
                    "deadline": execution.deadline,
                    "policy_version": POLICY_VERSION,
                },
            )
            if self._fault_hook is not None:
                self._fault_hook(FAULT_POINT_AFTER_GOAL_INSERT)  # test-only; raises inside the transaction

            payload = GoalCreatedPayloadV1(
                goal_id=goal_id, goal_type=GoalType(goal.goal_type), industry_pack=goal.industry_pack
            ).model_dump(mode="json")
            envelope = EventEnvelopeV1(
                event_id=event_id,
                event_type="goal.created",
                event_version=1,
                tenant_id=tenant_id,
                aggregate_type="goal",
                aggregate_id=goal_id,
                aggregate_version=1,
                occurred_at_utc=self._clock(),
                correlation_id=correlation_id,
                causation_id=None,
                actor_type=ActorType.HUMAN,
                actor_id=principal.sub,
                trace_id=request_id,
                payload=payload,
            )
            conn.execute(_INSERT_OUTBOX_SQL, _envelope_row(envelope))
        return Created(accepted)
