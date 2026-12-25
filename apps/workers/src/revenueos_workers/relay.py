"""The relay: sweep, claim, deliver, acknowledge (design section 3).

Log rule (SR-78): every state change writes exactly one ``delivery`` record, after its commit.
"""

from __future__ import annotations

import logging
import signal
import time
from collections.abc import Sequence
from types import FrameType
from typing import Final
from uuid import UUID

import sqlalchemy.exc as sa_exc

from .config import RelaySettings
from .db import RECEIPT_STATES, is_transient, sqlstate
from .dispatcher import DeliveryFailed, Dispatcher, DispatcherUnavailable, Rejected
from .faults import Faults
from .queue import Claim, OutboxQueue

log = logging.getLogger("revenueos_workers.relay")

EXIT_DONE: Final = 0
EXIT_WAITING: Final = 4
EXIT_STOPPED_EVENTS: Final = 5
EXIT_FINDING: Final = 6
EXIT_DB_UNAVAILABLE: Final = 7

_ALERTS: Final = {
    "quarantined_attempts_exhausted": "event_quarantined",
    "quarantined_rejected": "event_quarantined",
    "sweep_quarantined": "event_quarantined",
    "receipt_missing": "receipt_missing",
}


class StopFlag:
    """Set by SIGTERM or SIGINT. A plain flag: a handler must not take a lock."""

    def __init__(self) -> None:
        self._stop = False

    def __call__(self) -> bool:
        return self._stop

    def set(self, _signum: int = 0, _frame: FrameType | None = None) -> None:
        self._stop = True

    def install(self) -> None:
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, self.set)

    def sleep(self, seconds: float) -> None:
        """Sleep, but notice a stop within 50 ms."""
        end = time.monotonic() + seconds
        while not self._stop and (left := end - time.monotonic()) > 0:
            time.sleep(min(left, 0.05))


class Relay:
    def __init__(
        self,
        queue: OutboxQueue,
        dispatcher: Dispatcher,
        settings: RelaySettings,
        *,
        stop: StopFlag | None = None,
        faults: Faults | None = None,
    ) -> None:
        self._queue, self._dispatcher, self._settings = queue, dispatcher, settings
        self._stop, self._faults = stop or StopFlag(), faults or Faults()
        self._tenants: set[UUID] = set()
        self._findings = 0

    # -- the two modes -----------------------------------------------------------------------
    def run_once(self) -> int:
        """Work until nothing can be claimed. Returns the exit code of design 3.6."""
        try:
            self._reconcile()
            self._drain()
            self._reconcile()
            state = self._queue.state()
        except DispatcherUnavailable as exc:
            self._log_unavailable(exc)
            return EXIT_DB_UNAVAILABLE
        except sa_exc.SQLAlchemyError as exc:
            if not is_transient(exc):
                raise
            self._log_unavailable(exc)
            return EXIT_DB_UNAVAILABLE
        if self._findings:
            code = EXIT_FINDING
        elif state.waiting:
            code = EXIT_WAITING
        else:
            code = EXIT_STOPPED_EVENTS if state.stopped else EXIT_DONE
        log.info("run finished", extra={"event": "run_once", "count": state.waiting + state.stopped, "outcome": str(code)})
        return code

    def run_forever(self) -> None:
        """Until a stop signal. An outage is waited out."""
        checked = False
        while not self._stop():
            try:
                if not checked:
                    self._reconcile()
                    checked = True
                self._drain()
            except DispatcherUnavailable as exc:
                self._log_unavailable(exc)
            except sa_exc.SQLAlchemyError as exc:
                if not is_transient(exc):
                    raise
                self._log_unavailable(exc)
            self._stop.sleep(self._settings.poll_interval_ms / 1000)

    # -- one pass ----------------------------------------------------------------------------
    def _drain(self) -> None:
        """First attempts in batches and retries one by one, in turn, until neither is left."""
        while not self._stop():
            worked = [self._pass(retry=False), self._pass(retry=True)]
            if not any(worked):
                return

    def _pass(self, *, retry: bool) -> bool:
        if self._stop():
            return False
        for swept in self._queue.sweep():
            self._record("sweep_quarantined", swept.event_id, swept.tenant_id, swept.attempts)
        claims = self._queue.claim(retry=retry)
        self._tenants.update(c.tenant_id for c in claims)
        for i, claim in enumerate(claims):
            if self._stop():
                self._give_back(claims[i:])
                break
            try:
                self._deliver(claim)
            except DispatcherUnavailable:
                self._give_back(claims[i:])
                raise
        return bool(claims)

    def _deliver(self, claim: Claim) -> None:
        try:
            self._dispatcher.deliver(claim.tenant_id, claim.event_id)
        except Rejected as exc:
            done = self._queue.quarantine(claim, "rejected", exc.code)
            self._finish(claim, done, "quarantined_rejected", error_code=exc.code)
            return
        except DeliveryFailed as exc:
            facts = {"error_code": exc.code, "exc_type": exc.exc_type, "sqlstate": exc.sqlstate}
            if claim.attempts >= self._settings.max_attempts:
                done = self._queue.quarantine(claim, "attempts_exhausted", exc.code)
                self._finish(claim, done, "quarantined_attempts_exhausted", **facts)
            else:
                self._finish(claim, self._queue.fail(claim, exc.code), "failed", **facts)
            return
        self._faults.at("relay_kill_after_deliver", claim.event_id)
        self._faults.at("relay_slow_past_lease", claim.event_id)
        try:
            done = self._queue.acknowledge(claim, self._dispatcher.consumer_name)
        except sa_exc.IntegrityError as exc:
            if sqlstate(exc) not in RECEIPT_STATES:
                raise
            # The consumer said yes, but no inbox row is committed. Not repeated: the lease ends,
            # the event is delivered again, and the sweep stops it if the fault stays.
            self._findings += 1
            self._finish(claim, True, "receipt_missing", sqlstate=sqlstate(exc))
            return
        self._faults.at("relay_kill_after_ack", claim.event_id)
        self._finish(claim, done, "acknowledged")

    def _give_back(self, claims: Sequence[Claim]) -> None:
        for claim in claims:
            self._finish(claim, self._queue.give_back(claim), "released")

    # -- records -----------------------------------------------------------------------------
    def _finish(self, claim: Claim, done: bool, outcome: str, **facts: str | None) -> None:
        self._record(outcome if done else "lease_lost", claim.event_id, claim.tenant_id, claim.attempts, **facts)

    def _record(self, outcome: str, event_id: UUID, tenant_id: UUID, attempts: int, **facts: str | None) -> None:
        alert = _ALERTS.get(outcome)
        level = logging.ERROR if alert else logging.INFO
        if outcome in ("failed", "lease_lost"):
            level = logging.WARNING
        log.log(
            level,
            "delivery state changed" if outcome != "lease_lost" else "lease lost, nothing changed",
            extra={
                "event": "delivery",
                "outcome": outcome,
                "event_id": str(event_id),
                "tenant_id": str(tenant_id),
                "attempts": attempts,
                "alert": alert,
                **facts,
            },
        )

    def _reconcile(self) -> None:
        """Published rows without an inbox row, for each tenant this relay knows of (design 3.8)."""
        self._tenants |= self._queue.waiting_tenants()
        found = self._dispatcher.published_without_inbox_row(self._tenants)
        self._findings += len(found)
        for event_id, tenant_id in found:
            log.error(
                "published event without an inbox row",
                extra={
                    "event": "reconciliation",
                    "alert": "published_without_inbox_row",
                    "event_id": str(event_id),
                    "tenant_id": str(tenant_id),
                },
            )
        log.info("reconciliation finished", extra={"event": "reconciliation", "count": len(found)})

    @staticmethod
    def _log_unavailable(exc: Exception) -> None:
        log.error(
            "database not available",
            extra={"event": "db_unavailable", "exc_type": type(exc).__name__, "sqlstate": sqlstate(exc)},
        )
