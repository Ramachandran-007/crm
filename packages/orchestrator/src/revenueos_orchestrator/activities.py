"""The four activities of the goal workflow (docs/architecture/S03_WORKFLOW_DESIGN.md section 4).

An effect is one transaction: lock the goal, insert the operation key, check, write. The key makes a repeated attempt
harmless, and a refused operation rolls back, so that it leaves no key behind. Goal state and events are written only by
``revenueos_persistence.goal_writes``; which transition is allowed is read from the contracts.

The input is not trusted: Temporal has no login. An activity can only do what the real workflow would do in that state.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Protocol
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from temporalio import activity
from temporalio.exceptions import ApplicationError

from revenueos_contracts import (
    GOAL_WORKFLOW_ACTOR_ID,
    NOT_THIS_GOAL,
    ActorType,
    EventEnvelopeV1,
    GoalActivity,
    GoalRef,
    GoalStatus,
    GoalTransitionInput,
    Snapshot,
    SnapshotOutcome,
    SyntheticStepInput,
    SystemReasonCode,
    envelope_row,
    goal_workflow_id,
    system_event_allowed_from,
)
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.goal_writes import change_status, write_event

__all__ = ["FaultHook", "GoalActivities"]

# Shorter than the workflow's start-to-close (10 s): an attempt that timed out has ended here before the next one starts.
_LIMIT_SQL: Final = text("SET LOCAL transaction_timeout = '5s'")

# ``seconds_left`` is rounded up on database time, so zero or less means that the deadline has passed.
_GOAL_SQL: Final = """
    SELECT g.status, g.row_version, t.status AS tenant_status, now() AS db_now,
           CAST(ceil(extract(epoch FROM g.deadline - now())) AS bigint) AS seconds_left
      FROM goals g JOIN tenants t ON t.id = g.tenant_id
     WHERE g.tenant_id = :tenant_id AND g.id = :goal_id
"""
_READ_SQL: Final = text(_GOAL_SQL)
_LOCK_SQL: Final = text(_GOAL_SQL + " FOR UPDATE OF g")
_OPERATION_SQL: Final = text(
    """
    INSERT INTO goal_operations (tenant_id, goal_id, operation_key, result_digest)
    VALUES (:tenant_id, :goal_id, :operation_key, :result_digest)
    ON CONFLICT DO NOTHING
    """
)
_CAUSE_SQL: Final = text(
    """
    SELECT id, correlation_id FROM domain_events
     WHERE tenant_id = :tenant_id AND aggregate_type = 'goal' AND aggregate_id = :goal_id
       AND aggregate_version = :row_version
    """
)


class FaultHook(Protocol):
    """``revenueos_workers.faults.Faults``. Does nothing outside a fault test."""

    def at(self, point: str, subject: UUID | None = None) -> None: ...


@dataclass(frozen=True)
class _Transition:
    key: str
    event_type: str
    to_status: GoalStatus
    reason: SystemReasonCode


_PLANNING: Final = _Transition(
    "planning", "goal.planning_started", GoalStatus.PLANNING, SystemReasonCode.WORKFLOW_STARTED
)
_FAILED: Final = _Transition("failed", "goal.failed", GoalStatus.FAILED, SystemReasonCode.DEADLINE_PASSED)


class _RefusedError(Exception):
    """Raised inside the transaction, so that nothing of it is kept, not even the key."""

    def __init__(self, answer: Snapshot) -> None:
        super().__init__("refused")
        self.answer = answer


def _snapshot(outcome: SnapshotOutcome, row: Any) -> Snapshot:
    return Snapshot(
        outcome=outcome, status=GoalStatus(row.status), row_version=row.row_version, seconds_left=row.seconds_left
    )


def _ids(goal: GoalRef) -> dict[str, Any]:
    return {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}


def _require_own_goal(goal: GoalRef) -> None:
    """A check against mistakes, not an authorization: whoever starts a workflow chooses its ID."""
    if activity.info().workflow_id != goal_workflow_id(goal.tenant_id, goal.goal_id):
        raise ApplicationError(NOT_THIS_GOAL, type=NOT_THIS_GOAL, non_retryable=True)


class GoalActivities:
    """Built once per process. ``engine`` connects as the app role."""

    def __init__(self, engine: Engine, faults: FaultHook) -> None:
        self._engine = engine
        self._faults = faults

    def all(self) -> list[Callable[..., Any]]:
        return [self.read_goal, self.start_planning, self.synthetic_step, self.fail_goal]

    @activity.defn(name=GoalActivity.READ_GOAL.value)
    def read_goal(self, goal: GoalRef) -> Snapshot:
        _require_own_goal(goal)
        with tenant_transaction(self._engine, goal.tenant_id) as conn:
            conn.execute(_LIMIT_SQL)
            row = conn.execute(_READ_SQL, _ids(goal)).one_or_none()
        if row is None:
            return Snapshot(outcome=SnapshotOutcome.GOAL_NOT_FOUND)
        active = row.tenant_status == "active"
        return _snapshot(SnapshotOutcome.READ if active else SnapshotOutcome.TENANT_NOT_ACTIVE, row)

    @activity.defn(name=GoalActivity.START_PLANNING.value)
    def start_planning(self, goal: GoalTransitionInput) -> Snapshot:
        return self._transition(GoalActivity.START_PLANNING, goal, _PLANNING, lambda row: True)

    @activity.defn(name=GoalActivity.FAIL_GOAL.value)
    def fail_goal(self, goal: GoalTransitionInput) -> Snapshot:
        """Only the deadline fails a goal, on database time (D-56)."""
        return self._transition(GoalActivity.FAIL_GOAL, goal, _FAILED, lambda row: row.seconds_left <= 0)

    @activity.defn(name=GoalActivity.SYNTHETIC_STEP.value)
    def synthetic_step(self, goal: SyntheticStepInput) -> Snapshot:
        """Stands for real work, which comes with S04: it only records that the step ran."""
        digest = hashlib.sha256(f"{goal.goal_id}:{goal.step}".encode()).hexdigest()

        def step(_conn: Connection, row: Any) -> Snapshot:
            if row.status != GoalStatus.PLANNING:
                raise _RefusedError(_snapshot(SnapshotOutcome.STALE, row))
            return _snapshot(SnapshotOutcome.APPLIED, row)

        return self._effect(GoalActivity.SYNTHETIC_STEP, goal, f"step:{goal.step}", digest, step)

    def _transition(
        self, name: GoalActivity, goal: GoalTransitionInput, change: _Transition, due: Callable[[Any], bool]
    ) -> Snapshot:
        def apply(conn: Connection, row: Any) -> Snapshot:
            stale = _RefusedError(_snapshot(SnapshotOutcome.STALE, row))
            status = GoalStatus(row.status)
            if (
                row.row_version != goal.row_version
                or not system_event_allowed_from(change.event_type, status)
                or not due(row)
            ):
                raise stale
            if not change_status(
                conn,
                goal.tenant_id,
                goal.goal_id,
                from_status=status.value,
                to_status=change.to_status.value,
                row_version=row.row_version,
                interrupted_status=None,
            ):
                raise stale  # never a second try with a newer version
            cause = conn.execute(_CAUSE_SQL, {**_ids(goal), "row_version": row.row_version}).one()
            event = EventEnvelopeV1(
                event_id=new_id(),
                event_type=change.event_type,
                event_version=1,
                tenant_id=goal.tenant_id,
                aggregate_type="goal",
                aggregate_id=goal.goal_id,
                aggregate_version=row.row_version + 1,
                occurred_at_utc=row.db_now,
                correlation_id=cause.correlation_id,
                causation_id=cause.id,
                actor_type=ActorType.SYSTEM,
                actor_id=GOAL_WORKFLOW_ACTOR_ID,
                trace_id=None,
                payload={
                    "goal_id": str(goal.goal_id),
                    "from_status": status.value,
                    "to_status": change.to_status.value,
                    "reason_code": change.reason.value,
                },
            )
            write_event(conn, envelope_row(event))
            return Snapshot(
                outcome=SnapshotOutcome.APPLIED,
                status=change.to_status,
                row_version=row.row_version + 1,
                seconds_left=row.seconds_left,
            )

        return self._effect(name, goal, f"{change.key}:{goal.row_version}", None, apply)

    def _effect(
        self,
        name: GoalActivity,
        goal: GoalRef,
        operation_key: str,
        digest: str | None,
        apply: Callable[[Connection, Any], Snapshot],
    ) -> Snapshot:
        """The transaction of design section 4.2, the same for every effect."""
        _require_own_goal(goal)
        self._faults.at(f"{name.value}_kill_before_transaction", goal.goal_id)
        self._faults.at(f"{name.value}_hold_before_transaction", goal.goal_id)
        try:
            with tenant_transaction(self._engine, goal.tenant_id) as conn:
                conn.execute(_LIMIT_SQL)
                row = conn.execute(_LOCK_SQL, _ids(goal)).one_or_none()
                if row is None:  # unknown, or another tenant's: the same answer (A-01)
                    return Snapshot(outcome=SnapshotOutcome.GOAL_NOT_FOUND)
                new = conn.execute(
                    _OPERATION_SQL, {**_ids(goal), "operation_key": operation_key, "result_digest": digest}
                ).rowcount
                if new != 1:
                    return _snapshot(SnapshotOutcome.REPEATED, row)
                if row.tenant_status != "active":  # read without a lock: SR-122
                    raise _RefusedError(_snapshot(SnapshotOutcome.TENANT_NOT_ACTIVE, row))
                answer = apply(conn, row)
                self._faults.at(f"{name.value}_slow", goal.goal_id)
                self._faults.at(f"{name.value}_kill_before_commit", goal.goal_id)
        except _RefusedError as refused:
            return refused.answer
        self._faults.at(f"{name.value}_kill_after_commit", goal.goal_id)
        return answer
