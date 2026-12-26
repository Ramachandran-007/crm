"""The relay's statements on the delivery queue (design 3.3, 3.5). The relay role only.

This module names delivery columns and the event's position, nothing about its content or its
author (D-26). Every comparison of times uses the database's ``now()``. Each method is one
transaction. No method sets a tenant context.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import Engine, TextClause, text

from .config import RelaySettings
from .faults import Faults


class Claim(NamedTuple):
    event_id: UUID
    tenant_id: UUID
    aggregate_id: UUID
    aggregate_version: int
    attempts: int
    token: UUID
    occurred_at: datetime


class Swept(NamedTuple):
    event_id: UUID
    tenant_id: UUID
    attempts: int


class QueueState(NamedTuple):
    waiting: int  # leased, or waiting for an attempt or for an earlier version
    stopped: int  # quarantined, or held behind a quarantined version


# The conditions are repeated in ``locked`` on purpose: after it has the row lock, PostgreSQL checks
# only the conditions on the locked table again. Without them two relays can take one event (N-28).
#
# ``retry`` separates events without an attempt from events that had one. An event that kills the
# relay, or outlasts the lease, costs every event of its batch an attempt. So only first attempts
# share a batch, and a retry is claimed alone: one bad event can never use up the attempts of others.
CLAIM_SQL = text(
    """
    WITH eligible AS (
      SELECT o.id, row_number() OVER (PARTITION BY o.tenant_id ORDER BY o.occurred_at, o.id) AS rn
        FROM outbox_events o
       WHERE o.published_at IS NULL AND o.quarantined_at IS NULL
         AND o.attempts < :max_attempts AND (o.attempts > 0) = :retry AND o.next_attempt_at <= now()
         AND (o.claimed_until IS NULL OR o.claimed_until <= now())
         AND NOT EXISTS (SELECT 1 FROM outbox_events p
                          WHERE p.tenant_id = o.tenant_id AND p.aggregate_type = o.aggregate_type
                            AND p.aggregate_id = o.aggregate_id
                            AND p.aggregate_version < o.aggregate_version AND p.published_at IS NULL)
    ), locked AS (
      SELECT o.id FROM outbox_events o JOIN eligible e ON e.id = o.id
       WHERE e.rn <= :per_tenant
         AND o.published_at IS NULL AND o.quarantined_at IS NULL
         AND o.attempts < :max_attempts AND (o.attempts > 0) = :retry AND o.next_attempt_at <= now()
         AND (o.claimed_until IS NULL OR o.claimed_until <= now())
       ORDER BY o.occurred_at, o.id LIMIT :batch
         FOR UPDATE OF o SKIP LOCKED
    )
    UPDATE outbox_events o
       SET claim_token = gen_random_uuid(), attempts = o.attempts + 1,
           claimed_until = now() + make_interval(secs => CAST(:lease_s AS double precision))
      FROM locked WHERE o.id = locked.id
    RETURNING o.id, o.tenant_id, o.aggregate_id, o.aggregate_version, o.attempts, o.claim_token, o.occurred_at
    """
)


def _on_my_claim(changes: str) -> TextClause:
    """Token AND live lease: an expired token fails although nobody has claimed the row since."""
    return text(
        f"UPDATE outbox_events SET claim_token = NULL, claimed_until = NULL, {changes}"  # noqa: S608 - fixed texts below
        " WHERE id = :id AND claim_token = :token AND claimed_until > now() AND published_at IS NULL"
    )


_ACKNOWLEDGE_SQL = _on_my_claim("published_at = now(), delivered_by = :consumer, last_error_code = NULL")
_FAIL_SQL = _on_my_claim(
    "last_error_code = :code, next_attempt_at = now() + make_interval(secs => CAST(:wait_s AS double precision))"
)
# A refusal by the workflow service is counted, but never up to the limit that the sweep stops at. After the
# next claim the event has at most 5 attempts, so four claims in a row that never end still reach 8 (SR-116).
_REFUSE_SQL = _on_my_claim(
    "attempts = LEAST(attempts, 4), last_error_code = :code,"
    " next_attempt_at = now() + make_interval(secs => CAST(:wait_s AS double precision))"
)
_QUARANTINE_SQL = _on_my_claim("last_error_code = :code, quarantined_at = now(), quarantine_reason = :reason")
_GIVE_BACK_SQL = _on_my_claim("attempts = attempts - 1")

# The last condition: if the database clock was set back, one row that the policy
# outbox_events_relay_bounded_wait refuses must not stop the sweep of all others.
_SWEEP_SQL = text(
    """
    UPDATE outbox_events o
       SET claim_token = NULL, claimed_until = NULL, quarantined_at = now(), quarantine_reason = 'attempts_exhausted'
      FROM (SELECT id FROM outbox_events
             WHERE published_at IS NULL AND quarantined_at IS NULL AND attempts >= :max_attempts
               AND (claimed_until IS NULL OR claimed_until <= now())
               AND next_attempt_at <= now() + interval '300 seconds'
             ORDER BY occurred_at, id FOR UPDATE SKIP LOCKED) s
     WHERE o.id = s.id
    RETURNING o.id, o.tenant_id, o.attempts
    """
)
_STATE_SQL = text(
    """
    SELECT count(*) FILTER (WHERE NOT stopped), count(*) FILTER (WHERE stopped)
      FROM (SELECT o.quarantined_at IS NOT NULL
                   OR EXISTS (SELECT 1 FROM outbox_events p
                               WHERE p.tenant_id = o.tenant_id AND p.aggregate_type = o.aggregate_type
                                 AND p.aggregate_id = o.aggregate_id
                                 AND p.aggregate_version < o.aggregate_version
                                 AND p.quarantined_at IS NOT NULL) AS stopped
              FROM outbox_events o WHERE o.published_at IS NULL) q
    """
)
_TENANTS_SQL = text("SELECT DISTINCT tenant_id FROM outbox_events WHERE published_at IS NULL")


class OutboxQueue:
    def __init__(self, engine: Engine, settings: RelaySettings, faults: Faults | None = None) -> None:
        self._engine, self._settings, self._faults = engine, settings, faults or Faults()

    def claim(self, *, retry: bool = False) -> list[Claim]:
        """Take a batch of first attempts, or one retry. Committed before anything is delivered."""
        s = self._settings
        self._faults.at("relay_kill_before_claim")
        with self._engine.begin() as conn:
            rows = conn.execute(
                CLAIM_SQL,
                {
                    "max_attempts": s.max_attempts,
                    "per_tenant": s.per_tenant,
                    "batch": 1 if retry else s.batch,
                    "retry": retry,
                    "lease_s": s.lease_ms / 1000,
                },
            ).all()
            if rows:
                self._faults.at("relay_kill_before_claim_commit")
        if rows:
            self._faults.at("relay_kill_after_claim")
        return sorted((Claim(*row) for row in rows), key=lambda c: (c.occurred_at, c.event_id))

    def _update_mine(self, sql: TextClause, claim: Claim, point: str | None = None, **values: Any) -> bool:
        """False: the lease is lost, and nothing was changed."""
        with self._engine.begin() as conn:
            changed = conn.execute(sql, {"id": claim.event_id, "token": claim.token, **values}).rowcount
            if point is not None:
                self._faults.at(point, claim.event_id)
        return changed == 1

    def acknowledge(self, claim: Claim, consumer: str) -> bool:
        """Published, together with the receipt. 23503 or 23514: there is no committed inbox row."""
        return self._update_mine(_ACKNOWLEDGE_SQL, claim, "relay_kill_before_ack_commit", consumer=consumer)

    def fail(self, claim: Claim, code: str) -> bool:
        return self._update_mine(_FAIL_SQL, claim, code=code, wait_s=self._settings.backoff_seconds(claim.attempts))

    def refuse(self, claim: Claim, code: str) -> bool:
        """The event waits and is tried again for as long as it takes. It is never quarantined for this."""
        return self._update_mine(_REFUSE_SQL, claim, code=code, wait_s=self._settings.refusal_wait(claim.attempts) / 1000)

    def quarantine(self, claim: Claim, reason: str, code: str) -> bool:
        return self._update_mine(_QUARANTINE_SQL, claim, reason=reason, code=code)

    def give_back(self, claim: Claim) -> bool:
        """Undo a claim whose delivery never started, or found a service away (design 10.4, S03 design 2.4)."""
        return self._update_mine(_GIVE_BACK_SQL, claim)

    def sweep(self) -> list[Swept]:
        """Quarantine events that used all attempts without a recorded end."""
        with self._engine.begin() as conn:
            return [Swept(*row) for row in conn.execute(_SWEEP_SQL, {"max_attempts": self._settings.max_attempts})]

    def state(self) -> QueueState:
        with self._engine.begin() as conn:
            return QueueState(*conn.execute(_STATE_SQL).one())

    def waiting_tenants(self) -> set[UUID]:
        with self._engine.begin() as conn:
            return set(conn.execute(_TENANTS_SQL).scalars())
