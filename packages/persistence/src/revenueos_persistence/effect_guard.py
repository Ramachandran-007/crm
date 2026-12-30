"""The locks and checks before every effect on a goal (docs/architecture/S04_PLANNER_DESIGN.md §5.3, steps 2 to 4).

``lock_goal_for_effect`` runs inside the transaction that records the effect, before anything else in it:

2. lock the goal row, ``FOR UPDATE``;
3. lock the tenant row, ``FOR SHARE`` (§9.3, SR-122): a suspension that was committed first stops the effect, and one that
   comes later waits until the effect is committed. Two effects of one tenant do not wait for each other;
4. refuse a goal that has a quarantined event (§9.4, D-59).

**Lock order everywhere: goal, tenant (shared), tenant-day, month.** No transaction may hold one of the later locks when it
calls this, and none may call it for two goals.

Not decided here: the goal's status, its version and its deadline (step 5). They depend on the effect, so the caller checks
them on the row it gets back. ``settle_run`` does not call this at all: money is recorded for a suspended tenant too.

Like ``goal_writes``, this module opens no transaction and does not import the contracts package. The caller holds a
``tenant_transaction`` as the app role and sets its own time limits; a lock that is not free in time raises, and an effect
that cannot be checked does not happen.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from sqlalchemy import Connection, text

__all__ = ["LockedGoal", "NotAllowed", "NotAllowedReason", "lock_goal_for_effect"]

NotAllowedReason = Literal["goal_not_found", "tenant_not_active", "held"]


@dataclass(frozen=True)
class LockedGoal:
    """The goal as it is now, and as it stays until this transaction ends.

    ``db_now`` is ``clock_timestamp()`` after the locks were taken: waiting for them does not make it old.
    ``seconds_left`` is rounded up, so zero or less means that the deadline has passed.
    ``requested_roles`` is ``None`` for a goal from before S04 (§7.3).
    """

    tenant_id: uuid.UUID
    goal_id: uuid.UUID
    status: str
    row_version: int
    interrupted_status: str | None
    status_entered_at: datetime | None
    deadline: datetime
    seconds_left: int
    db_now: datetime
    max_model_spend_minor: int
    requested_by: str
    requested_roles: tuple[str, ...] | None


@dataclass(frozen=True)
class NotAllowed:
    """No effect. ``goal`` is ``None`` exactly when the goal was not found, or belongs to another tenant."""

    reason: NotAllowedReason
    goal: LockedGoal | None


_LOCK_GOAL_SQL: Final = text(
    """
    SELECT status, row_version, interrupted_status, status_entered_at, deadline, max_model_spend_minor,
           requested_by, requested_roles
      FROM goals WHERE tenant_id = :tenant_id AND id = :goal_id
       FOR UPDATE
    """
)
# Permitted by the right to update tenants.effect_lock, which can hold one value only (migration 0005).
_LOCK_TENANT_SQL: Final = text("SELECT status FROM tenants WHERE id = :tenant_id FOR SHARE")
# A statement of its own, after both locks, so that it sees what was committed while this one waited.
_AFTER_LOCKS_SQL: Final = text(
    """
    SELECT t.now AS db_now, CAST(ceil(extract(epoch FROM CAST(:deadline AS timestamptz) - t.now)) AS bigint) AS seconds_left,
           EXISTS (SELECT 1 FROM outbox_events
                    WHERE tenant_id = :tenant_id AND aggregate_type = 'goal' AND aggregate_id = :goal_id
                      AND quarantined_at IS NOT NULL) AS held
      FROM (SELECT clock_timestamp() AS now OFFSET 0) t
    """
)


def lock_goal_for_effect(conn: Connection, tenant_id: uuid.UUID, goal_id: uuid.UUID) -> LockedGoal | NotAllowed:
    """Take both locks and do checks 2 to 4. The locks stay until the caller's transaction ends, also after a refusal."""
    ids = {"tenant_id": tenant_id, "goal_id": goal_id}
    row = conn.execute(_LOCK_GOAL_SQL, ids).one_or_none()
    if row is None:
        return NotAllowed("goal_not_found", None)
    tenant_status = conn.execute(_LOCK_TENANT_SQL, {"tenant_id": tenant_id}).scalar_one()
    after = conn.execute(_AFTER_LOCKS_SQL, ids | {"deadline": row.deadline}).one()
    goal = LockedGoal(
        tenant_id=tenant_id,
        goal_id=goal_id,
        status=row.status,
        row_version=row.row_version,
        interrupted_status=row.interrupted_status,
        status_entered_at=row.status_entered_at,
        deadline=row.deadline,
        seconds_left=after.seconds_left,
        db_now=after.db_now,
        max_model_spend_minor=row.max_model_spend_minor,
        requested_by=row.requested_by,
        requested_roles=None if row.requested_roles is None else tuple(row.requested_roles),
    )
    if tenant_status != "active":
        return NotAllowed("tenant_not_active", goal)
    if after.held:
        return NotAllowed("held", goal)
    return goal
