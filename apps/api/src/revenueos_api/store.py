"""Goal, command and event persistence (ROS-005 to ROS-007; S02-T4). No FastAPI import.

Every statement on a tenant table runs inside
``revenueos_persistence.tenant_transaction(engine, tenant_id)``, the only sanctioned way to set
tenant context (D-05). ``tenant_id`` always comes from the authenticated ``Principal`` (A-01).
All SQL is static text with bound parameters; no model or client text is ever turned into SQL.

Methods, by step of ``ERROR_CHECK_ORDER`` (docs/contracts/HTTP_ERRORS.md §2.2):

* ``tenant_status`` (step 3/4): current status of the principal's tenant, read on every
  request, never cached (H-SEC-4, Q-69 (ADR-Q10)).
* ``lookup_request`` (step 7): **read-only** ``SELECT`` of ``(tenant_id, idempotency_key)``.
  An invalid body never reserves a key, because nothing is written here.
* ``closed_spend_window`` (step 5, S04): is less than one model call left in the tenant's day or in the
  month? Read-only. If that cannot be answered, for whatever reason, it is ``DependencyUnavailable``
  (-> 503): no goal is accepted without the check.
* ``create_goal`` (step 9): ONE transaction (D-09), no external side effect before COMMIT:

  1. re-read the tenant status (a suspension after step 4 is still honoured);
  2. ``INSERT INTO goal_requests … ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id``.
     A concurrent request with the same key blocks here on the winner's uncommitted row until
     the winner commits or rolls back (``lock_timeout`` bounds the wait -> 503);
  3. if nothing was inserted: ``SELECT`` the winner's row and re-apply the step-7 comparison:
     same principal AND same fingerprint -> the winner's stored 202; otherwise one identical 409;
  4. otherwise: ``INSERT INTO goals``, with the known roles of the person (``requested_roles``; no runtime
     role can change them later, S04_PLANNER_DESIGN.md §7.3); [test-only fault point
     ``after_goal_insert``: raises a ``DependencyUnavailable`` inside the transaction -> rollback
     -> 503, SR-05];
     ``write_event`` (the ``goal.created`` ``EventEnvelopeV1`` mapped through ``OUTBOX_COLUMN_MAP``:
     first the ``domain_events`` row, then the ``outbox_events`` row, D-30, D-51); COMMIT. The
     deferred FK ``goal_requests -> goals`` is checked at COMMIT.

* ``execute_command`` (steps 9 to 11 of ``COMMAND_CHECK_ORDER`` and the write, S02): ONE transaction.

  1. re-read the tenant status;
  2. read the goal and the database's ``now()``, **then** read the key again. In that order, a
     concurrent request with the same key whose change is visible in the goal is also visible as a
     key, so an identical request gets its stored answer and never ``version_conflict``. ``resume``
     locks the goal row while it reads it (S04_PLANNER_DESIGN.md §11);
  3. ``decide_goal_command`` (pure, contracts). For ``resume`` from ``paused_budget`` it also gets what
     the goal may still spend, read in this transaction (D-63). No other command asks for that, so
     cancel works whatever the counters say;
  4. ``INSERT INTO goal_requests`` with the 200 answer. A concurrent identical request blocks here;
  5. applied only: ``UPDATE goals … WHERE status = … AND row_version = …``. Zero rows means another
     command won: ``version_conflict``, never a retry. Then ``write_event``. Both statements live in
     ``revenueos_persistence.goal_writes``, the one writer that the workflow activities use too;
  6. the audit record (never with ``RETURNING``: the app role cannot read ``audit_log``, M7).

  Any refusal raises inside the transaction, so nothing of it is kept, not even the key.
* ``record_refusal``: the audit record of a refused command, in its own transaction, after the
  command's transaction has ended. It needs no active tenant.
* ``read_events``: the goal and one page of ``domain_events`` in one transaction.

Stored answers: both POST routes share the key space, so a key can hold the answer of the other
route. Principal and fingerprint (which covers method, route and goal id) are compared BEFORE the
stored body is parsed (M1, NEG-13).

``goal_requests`` stores ``principal_id``, ``request_fingerprint``, ``response_status`` (202 for a
goal, 200 for a command) and ``response_summary`` = the answer (ids, status, version), never the
request body (D-23).
``created_at`` / ``expires_at`` come from the column defaults, so ``expires_at = created_at + 7
days`` (the migration's CHECK enforces it).
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Protocol, TypeVar, cast

import sqlalchemy.exc as sa_exc
from sqlalchemy import Connection, Engine, text

import revenueos_usage as usage
from revenueos_contracts import (
    AUDIT_LOG_COLUMN_MAP,
    OUTBOX_COLUMN_MAP,
    SPEND_WINDOW_TZ,
    AuditRecordV1,
    CommandOutcome,
    CommandRefusalReason,
    EventEnvelopeV1,
    GoalAcceptedV1,
    GoalCommand,
    GoalCommandDecision,
    GoalCommandResultV1,
    GoalCommandV1,
    GoalCreateV1,
    GoalReadV1,
    GoalStatus,
    PausedBudgetAlert,
    decide_goal_command,
    parse_event_for_consumer,
)
from revenueos_contracts.events import ActorType, GoalCreatedPayloadV1, envelope_row
from revenueos_contracts.goals import GoalType
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.effect_guard import LockedGoal
from revenueos_persistence.goal_writes import change_status, write_event

from . import metrics
from .audit import CommandAttempt, Refusal, audit_record, audit_row
from .capabilities import known_roles
from .tokens import Principal

__all__ = [
    "FAULT_POINT_AFTER_AUDIT_INSERT",
    "FAULT_POINT_AFTER_EVENT_INSERT",
    "FAULT_POINT_AFTER_GOAL_INSERT",
    "FAULT_POINT_AFTER_GOAL_UPDATE",
    "FAULT_POINT_REFUSAL_AUDIT",
    "POLICY_VERSION",
    "SUPPORTED_SCHEMA_REVISIONS",
    "CommandDone",
    "CommandReplayed",
    "Conflict",
    "Created",
    "DependencyUnavailable",
    "EventSlice",
    "ExecuteOutcome",
    "GoalStore",
    "Refusal",
    "Replayed",
    "StoredRequest",
    "TenantNotActive",
    "TenantUnknown",
    "classify_db_error",
    "decide_existing",
    "decide_existing_command",
]

# No policy engine exists in S01. A static marker recorded on the goal, never a granted policy.
POLICY_VERSION: Final = "policy@0.0.0-s01"
# The schema revisions this code runs on (S03_WORKFLOW_DESIGN.md §7, OD-6). A new migration adds its own here.
# 0004 has neither the spend counters nor ``requested_roles``: no goal can be accepted on it.
SUPPORTED_SCHEMA_REVISIONS: Final = frozenset({"0005"})
FAULT_POINT_AFTER_GOAL_INSERT: Final = "after_goal_insert"
FAULT_POINT_AFTER_GOAL_UPDATE: Final = "after_goal_update"
FAULT_POINT_AFTER_EVENT_INSERT: Final = "after_event_insert"
FAULT_POINT_AFTER_AUDIT_INSERT: Final = "after_audit_insert"
FAULT_POINT_REFUSAL_AUDIT: Final = "refusal_audit_write"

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
    "08000": "db_connection_exception",
    "08003": "db_connection_does_not_exist",
    "08006": "db_connection_failure",
}

_T = TypeVar("_T")

_IDENT_RE = re.compile(r"[a-z_][a-z0-9_]{0,62}")


class FaultHook(Protocol):  # implemented only by revenueos_api.fault_inject (test profile)
    def at(self, point: str) -> None: ...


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
    """ON CONFLICT skipped but the winner's row is not visible (only possible with a purge)."""


class _RefusedInTransaction(Exception):
    """Ends a command's transaction with a rollback; carries the refusal out."""

    def __init__(self, refusal: Refusal) -> None:
        self.refusal = refusal
        super().__init__(refusal.reason.value)


@dataclass(frozen=True)
class StoredRequest:
    """A key record as stored. ``response_summary`` is NOT parsed here: it may be the answer of the
    other route. ``decide_existing`` / ``decide_existing_command`` compare first, then parse (M1)."""

    principal_id: str
    request_fingerprint: str
    response_status: int
    response_summary: Any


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


@dataclass(frozen=True)
class CommandDone:
    """The command was applied, or there was nothing to change (``result.event_id`` is None)."""

    result: GoalCommandResultV1
    alert: PausedBudgetAlert | None = None


@dataclass(frozen=True)
class CommandReplayed:
    result: GoalCommandResultV1


ExecuteOutcome = CommandDone | CommandReplayed | Refusal


@dataclass(frozen=True)
class EventSlice:
    """Events after the requested position, oldest first. ``beyond_end``: the position is after the
    goal's last event, so the cursor is not valid."""

    envelopes: tuple[EventEnvelopeV1, ...]
    has_more: bool
    beyond_end: bool = False


def _is_same_request(stored: StoredRequest, principal_sub: str, fingerprint: str, status: int) -> bool:
    """D-01: same principal AND same fingerprint. Decided before the stored answer is looked at (M1).
    The fingerprint covers the route, so an equal one with another status is corrupt data."""
    if stored.principal_id != principal_sub or stored.request_fingerprint != fingerprint:
        return False
    if stored.response_status != status:
        raise RuntimeError("stored idempotency record has an unexpected status")
    return True


def decide_existing(stored: StoredRequest, *, principal_sub: str, fingerprint: str) -> Replayed | Conflict:
    """``POST /v1/goals``: replay the stored 202, or one identical 409."""
    if _is_same_request(stored, principal_sub, fingerprint, 202):
        return Replayed(GoalAcceptedV1.model_validate(stored.response_summary))
    return Conflict()


def decide_existing_command(
    stored: StoredRequest, *, principal_sub: str, fingerprint: str
) -> CommandReplayed | Conflict:
    """``POST /v1/goals/{goal_id}/commands``: replay the stored 200, or one identical 409."""
    if _is_same_request(stored, principal_sub, fingerprint, 200):
        return CommandReplayed(GoalCommandResultV1.model_validate(stored.response_summary))
    return Conflict()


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
            :goal_id, :response_status, CAST(:response_summary AS jsonb))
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
    INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, requested_roles,
                       original_intent, goal_spec, outbound_enabled, max_model_spend_minor, currency, deadline, policy_version)
    VALUES (:id, :tenant_id, 'accepted', :goal_type, :industry_pack, :requested_by, CAST(:requested_roles AS text[]),
            :original_intent, CAST(:goal_spec AS jsonb), false, :max_model_spend_minor, :currency, :deadline, :policy_version)
    """
)

_READ_GOAL_SQL = text(
    """
    SELECT id, status, goal_type, industry_pack, outbound_enabled, created_at, updated_at, row_version
      FROM goals
     WHERE tenant_id = :tenant_id AND id = :goal_id
    """
)


# The goal and the transaction's now(): everything ``decide_goal_command`` needs but the budget,
# and the names that ``usage.remaining`` reads.
_COMMAND_GOAL = """
    SELECT tenant_id, id AS goal_id, status, row_version, interrupted_status, status_entered_at,
           max_model_spend_minor, now() AS db_now
      FROM goals
     WHERE tenant_id = :tenant_id AND id = :goal_id
"""
_COMMAND_GOAL_SQL = text(_COMMAND_GOAL)
_RESUME_GOAL_SQL = text(_COMMAND_GOAL + "       FOR UPDATE")

_DB_NOW_SQL = text("SELECT now()")
_SCHEMA_REVISION_SQL = text("SELECT version_num FROM alembic_version")


def _identifiers(columns: Iterable[str]) -> tuple[str, ...]:
    """Column names from a contract constant, never from input."""
    names = tuple(columns)
    if len(set(names)) != len(names) or not all(_IDENT_RE.fullmatch(c) for c in names):
        raise RuntimeError("a contract column map must map 1:1 to plain identifiers")
    return names


_EVENT_COLUMNS: Final = _identifiers(OUTBOX_COLUMN_MAP[field] for field in EventEnvelopeV1.model_fields)
_AUDIT_COLUMNS: Final = _identifiers(AUDIT_LOG_COLUMN_MAP.values())
_INSERT_AUDIT_SQL = text(
    f"INSERT INTO audit_log ({', '.join(_AUDIT_COLUMNS)}) VALUES "  # noqa: S608 - checked by _identifiers
    f"({', '.join('CAST(:actor_roles AS text[])' if c == 'actor_roles' else ':' + c for c in _AUDIT_COLUMNS)})"
)

_READ_EVENTS_SQL = text(
    f"""
    SELECT {', '.join(_EVENT_COLUMNS)}
      FROM domain_events
     WHERE tenant_id = :tenant_id AND aggregate_type = 'goal' AND aggregate_id = :goal_id
       AND aggregate_version > :after
     ORDER BY aggregate_version
     LIMIT :row_limit
    """  # noqa: S608 - checked by _identifiers
)
_LAST_EVENT_SQL = text(
    """
    SELECT COALESCE(max(aggregate_version), 0)
      FROM domain_events
     WHERE tenant_id = :tenant_id AND aggregate_type = 'goal' AND aggregate_id = :goal_id
    """
)


def _write_audit(conn: Connection, record: AuditRecordV1) -> None:
    conn.execute(_INSERT_AUDIT_SQL, audit_row(record))


def _stored(row: Any) -> StoredRequest:
    return StoredRequest(
        principal_id=row.principal_id,
        request_fingerprint=row.request_fingerprint,
        response_status=row.response_status,
        response_summary=row.response_summary,
    )


def _decide(request: GoalCommandV1, goal: Any, budget_remaining_minor: int | None = None) -> GoalCommandDecision:
    """Steps 10 and 11 on a row of ``_COMMAND_GOAL_SQL``. Database time only, never this host's clock."""
    return decide_goal_command(
        request.command,
        expected_row_version=request.expected_row_version,
        status=goal.status,
        row_version=goal.row_version,
        interrupted_status=goal.interrupted_status,
        status_entered_at=goal.status_entered_at,
        db_now=goal.db_now,
        budget_remaining_minor=budget_remaining_minor,
    )


def _spend_check(fn: Callable[[], _T]) -> _T:
    """Fail closed: whatever goes wrong, the budget is then not known (503). It is never taken as available."""
    try:
        return fn()
    except Exception as exc:
        raise DependencyUnavailable(classify_db_error(exc) or "spend_check_failed") from exc


def _refusal_of(decision: GoalCommandDecision) -> Refusal:
    if decision.refusal_reason is None:
        raise RuntimeError("not a refusal")
    return Refusal(decision.refusal_reason, decision.from_status, decision.row_version, decision.alert)


def _event_from_row(row: Any) -> EventEnvelopeV1:
    """Read as a consumer (D-29): an unknown payload field is dropped and counted, never shown."""
    data = {field: getattr(row, column) for field, column in OUTBOX_COLUMN_MAP.items()}
    return parse_event_for_consumer(
        data,
        on_dropped_fields=lambda event_type, dropped: metrics.count(
            metrics.EVENT_PAYLOAD_FIELDS_DROPPED, dropped, event_type=event_type
        ),
    )


class GoalStore:
    def __init__(
        self,
        engine: Engine,
        *,
        fault_hook: FaultHook | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        spend_window_tz: str = SPEND_WINDOW_TZ,
    ) -> None:
        self._engine = engine
        self._fault_hook = fault_hook
        self._clock = clock
        self._spend_window_tz = spend_window_tz

    # -- helpers ---------------------------------------------------------------------------
    @staticmethod
    def _require_active(conn: Connection, tenant_id: uuid.UUID) -> None:
        status = conn.execute(_TENANT_STATUS_SQL, {"tenant_id": tenant_id}).scalar_one_or_none()
        if status is None:
            raise TenantUnknown()
        if status != "active":
            raise TenantNotActive()

    @staticmethod
    def _db_call(fn: Callable[[], _T]) -> _T:
        try:
            return fn()
        except sa_exc.SQLAlchemyError as exc:
            reason = classify_db_error(exc)
            if reason is not None:
                raise DependencyUnavailable(reason) from None
            raise

    def _fault(self, point: str) -> None:
        """Test profile only (D-12): a simulated DB fault at a named point inside the transaction."""
        if self._fault_hook is not None:
            self._fault_hook.at(point)

    # -- public API ------------------------------------------------------------------------
    def ping(self) -> None:
        """Readiness: PostgreSQL answers the app role, and its schema is one this code supports.
        Raises DependencyUnavailable. The revision itself goes neither to the client nor to the log."""

        def _ping() -> None:
            with self._engine.connect() as conn:
                revisions = list(conn.execute(_SCHEMA_REVISION_SQL).scalars())
                conn.rollback()
            if len(revisions) != 1 or revisions[0] not in SUPPORTED_SCHEMA_REVISIONS:
                raise DependencyUnavailable("schema_revision")

        try:
            self._db_call(_ping)
        except sa_exc.ProgrammingError:  # no such table, or no right to read it
            raise DependencyUnavailable("schema_unreadable") from None

    def tenant_status(self, tenant_id: uuid.UUID) -> str | None:
        """Current status of the tenant (``None`` = unknown). Never cached (Q-69 (ADR-Q10))."""

        def _read() -> str | None:
            with tenant_transaction(self._engine, tenant_id) as conn:
                value = conn.execute(_TENANT_STATUS_SQL, {"tenant_id": tenant_id}).scalar_one_or_none()
                return None if value is None else str(value)

        status: str | None = self._db_call(_read)
        return status

    def closed_spend_window(self, tenant_id: uuid.UUID) -> usage.WindowClosed | None:
        """Step 5: ``None`` while a new goal could still pay for its first call."""

        def _read() -> usage.WindowClosed | None:
            with tenant_transaction(self._engine, tenant_id) as conn:
                return usage.window_closed(conn, tenant_id, self._spend_window_tz)

        return _spend_check(_read)

    def lookup_request(self, *, tenant_id: uuid.UUID, idempotency_key: str) -> StoredRequest | None:
        """Step 7: read-only lookup of ``(tenant_id, idempotency_key)``. Writes nothing."""

        def _read() -> StoredRequest | None:
            with tenant_transaction(self._engine, tenant_id) as conn:
                row = conn.execute(
                    _SELECT_REQUEST_SQL, {"tenant_id": tenant_id, "idempotency_key": idempotency_key}
                ).one_or_none()
            return None if row is None else _stored(row)

        stored: StoredRequest | None = self._db_call(_read)
        return stored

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
                outcome: CreateOutcome = self._db_call(
                    lambda: self._create_once(principal, idempotency_key, fingerprint, goal, request_id, correlation_id)
                )
                return outcome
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
                    "response_status": 202,
                    "response_summary": accepted.model_dump_json(),
                },
            ).scalar_one_or_none()
            if inserted is None:
                # Lost the race (D-09): re-apply the step-7 comparison on the winner's row.
                row = conn.execute(
                    _SELECT_REQUEST_SQL, {"tenant_id": tenant_id, "idempotency_key": idempotency_key}
                ).one_or_none()
                if row is None:
                    raise _WinnerVanished()
                return decide_existing(_stored(row), principal_sub=principal.sub, fingerprint=fingerprint)

            execution = goal.execution
            conn.execute(
                _INSERT_GOAL_SQL,
                {
                    "id": goal_id,
                    "tenant_id": tenant_id,
                    "goal_type": GoalType(goal.goal_type).value,
                    "industry_pack": goal.industry_pack,
                    "requested_by": principal.sub,
                    "requested_roles": list(known_roles(principal.roles)),  # never NULL: that means "before S04"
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
            # INSIDE the transaction, so tenant_transaction rolls everything back (SR-05).
            self._fault(FAULT_POINT_AFTER_GOAL_INSERT)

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
            write_event(conn, envelope_row(envelope))
        return Created(accepted)

    # -- commands (S02) --------------------------------------------------------------------
    def execute_command(self, attempt: CommandAttempt, *, idempotency_key: str, fingerprint: str) -> ExecuteOutcome:
        """Steps 9 to 11 and the write. ``attempt.request`` and ``attempt.goal_id`` are set (step 8)."""
        request, goal_id = attempt.request, attempt.goal_id
        if request is None or goal_id is None:
            raise ValueError("execute_command needs a validated request")
        for _attempt in range(2):
            try:
                return self._db_call(
                    lambda: self._execute_once(attempt, request, goal_id, idempotency_key, fingerprint)
                )
            except _RefusedInTransaction as refused:  # rolled back
                return refused.refusal
            except _WinnerVanished:
                continue
        raise DependencyUnavailable("idempotency_record_unavailable")

    def _execute_once(
        self,
        attempt: CommandAttempt,
        request: GoalCommandV1,
        goal_id: uuid.UUID,
        idempotency_key: str,
        fingerprint: str,
    ) -> CommandDone | CommandReplayed:
        principal = attempt.principal
        tenant_id = principal.tenant_id
        goal_ref = {"tenant_id": tenant_id, "goal_id": goal_id}
        key_ref = {"tenant_id": tenant_id, "idempotency_key": idempotency_key}

        def replay_or_conflict(row: Any) -> CommandReplayed:
            decided = decide_existing_command(_stored(row), principal_sub=principal.sub, fingerprint=fingerprint)
            if isinstance(decided, Conflict):
                raise _RefusedInTransaction(Refusal(CommandRefusalReason.IDEMPOTENCY_KEY_CONFLICT))
            return decided

        with tenant_transaction(self._engine, tenant_id) as conn:
            self._require_active(conn, tenant_id)
            resume = request.command is GoalCommand.RESUME
            goal = conn.execute(_RESUME_GOAL_SQL if resume else _COMMAND_GOAL_SQL, goal_ref).one_or_none()
            # After the goal, never before it: see the module docstring.
            existing = conn.execute(_SELECT_REQUEST_SQL, key_ref).one_or_none()
            if existing is not None:
                return replay_or_conflict(existing)
            if goal is None:  # unknown or another tenant's: the same query, the same answer (A-01)
                raise _RefusedInTransaction(Refusal(CommandRefusalReason.GOAL_NOT_FOUND))

            budget = None
            if resume and goal.status == GoalStatus.PAUSED_BUDGET:
                # The row is locked and has every field that ``remaining`` reads. It is no whole LockedGoal.
                locked = cast(LockedGoal, goal)
                budget = _spend_check(lambda: usage.remaining(conn, locked, self._spend_window_tz))
            decision = _decide(request, goal, budget)
            if decision.to_status is None:
                raise _RefusedInTransaction(_refusal_of(decision))

            applied = decision.outcome is CommandOutcome.APPLIED
            event_id = new_id() if applied else None
            result = GoalCommandResultV1(
                goal_id=goal_id,
                command=request.command,
                status=decision.to_status,
                row_version=decision.row_version,
                event_id=event_id,
            )
            inserted = conn.execute(
                _INSERT_REQUEST_SQL,
                {
                    "id": new_id(),
                    **key_ref,
                    "principal_id": principal.sub,
                    "request_fingerprint": fingerprint,
                    "goal_id": goal_id,
                    "response_status": 200,
                    "response_summary": result.model_dump_json(),
                },
            ).scalar_one_or_none()
            if inserted is None:  # lost the race for the key: the winner has committed
                winner = conn.execute(_SELECT_REQUEST_SQL, key_ref).one_or_none()
                if winner is None:
                    raise _WinnerVanished()
                return replay_or_conflict(winner)

            if event_id is not None:
                self._apply(conn, attempt, request, decision, goal_ref, event_id, goal.db_now)
            _write_audit(
                conn,
                audit_record(
                    attempt,
                    audit_id=new_id(),
                    db_now=goal.db_now,
                    outcome=decision.outcome,
                    from_status=decision.from_status,
                    to_status=decision.to_status,
                    row_version=decision.row_version,
                    event_id=event_id,
                    alert=decision.alert,
                ),
            )
            self._fault(FAULT_POINT_AFTER_AUDIT_INSERT)
        return CommandDone(result, decision.alert)

    def _apply(
        self,
        conn: Connection,
        attempt: CommandAttempt,
        request: GoalCommandV1,
        decision: GoalCommandDecision,
        goal_ref: dict[str, uuid.UUID],
        event_id: uuid.UUID,
        db_now: datetime,
    ) -> None:
        """The goal change and its event, both through the shared writer (N-25)."""
        if decision.to_status is None or decision.event_type is None:
            raise RuntimeError("only an applied command changes the goal")
        changed = change_status(
            conn,
            goal_ref["tenant_id"],
            goal_ref["goal_id"],
            from_status=decision.from_status.value,
            to_status=decision.to_status.value,
            row_version=decision.row_version - 1,
            interrupted_status=None if decision.interrupted_status is None else decision.interrupted_status.value,
        )
        if not changed:  # another command committed first: refuse, never loop (§2.3 rule 8)
            # Decided again on the goal as it is now, so the record and the alert describe that goal.
            again = _decide(request, conn.execute(_COMMAND_GOAL_SQL, goal_ref).one())
            if again.refusal_reason is not CommandRefusalReason.VERSION_CONFLICT:
                raise RuntimeError("a goal changed without a new row_version")
            raise _RefusedInTransaction(_refusal_of(again))
        self._fault(FAULT_POINT_AFTER_GOAL_UPDATE)
        goal_id = goal_ref["goal_id"]
        envelope = EventEnvelopeV1(
            event_id=event_id,
            event_type=decision.event_type,
            event_version=1,
            tenant_id=attempt.principal.tenant_id,
            aggregate_type="goal",
            aggregate_id=goal_id,
            aggregate_version=decision.row_version,
            occurred_at_utc=db_now,  # the database's now(), not this host's clock (§5.3)
            correlation_id=attempt.correlation_id,
            causation_id=None,  # a person's request caused it, not an event
            actor_type=ActorType.HUMAN,
            actor_id=attempt.principal.sub,
            trace_id=attempt.request_id,
            payload={
                "goal_id": str(goal_id),
                "from_status": decision.from_status.value,
                "to_status": decision.to_status.value,
                "reason_code": request.reason_code.value,
            },
        )
        write_event(conn, envelope_row(envelope))
        self._fault(FAULT_POINT_AFTER_EVENT_INSERT)

    def record_refusal(self, attempt: CommandAttempt, refusal: Refusal) -> None:
        """The audit record of a refused command, alone in its own transaction (D-36). The caller
        answers 503 if this raises anything at all."""

        def _record() -> None:
            with tenant_transaction(self._engine, attempt.principal.tenant_id) as conn:
                record = audit_record(
                    attempt,
                    audit_id=new_id(),
                    db_now=conn.execute(_DB_NOW_SQL).scalar_one(),
                    outcome=CommandOutcome.REFUSED,
                    refusal=refusal,
                )
                _write_audit(conn, record)
                self._fault(FAULT_POINT_REFUSAL_AUDIT)

        self._db_call(_record)

    # -- event read (S02) --------------------------------------------------------------------
    def read_events(
        self, *, tenant_id: uuid.UUID, goal_id: uuid.UUID, limit: int, after: int
    ) -> EventSlice | None:
        """One page of the goal's committed events after position ``after``; ``None`` = no such goal
        in this tenant. Reads the permanent ledger, so delivery makes no difference."""
        ref = {"tenant_id": tenant_id, "goal_id": goal_id}

        def _read() -> tuple[list[Any], bool] | None:
            with tenant_transaction(self._engine, tenant_id) as conn:
                if conn.execute(_COMMAND_GOAL_SQL, ref).one_or_none() is None:
                    return None
                rows = list(conn.execute(_READ_EVENTS_SQL, {**ref, "after": after, "row_limit": limit + 1}))
                beyond = not rows and after > conn.execute(_LAST_EVENT_SQL, ref).scalar_one()
                return rows, beyond

        found = self._db_call(_read)
        if found is None:
            return None
        rows, beyond_end = found
        return EventSlice(tuple(_event_from_row(row) for row in rows[:limit]), len(rows) > limit, beyond_end)
