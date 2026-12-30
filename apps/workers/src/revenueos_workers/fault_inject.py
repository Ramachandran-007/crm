"""TEST-ONLY faults (D-12, design 10.5): SIGKILL to the own process at a fixed point, and others.

Imported only by ``cli`` and only when ``REVENUEOS_ENV=test`` and ``REVENUEOS_FAULT_INJECT`` is
set; the startup check has already refused every other profile. Nothing in the database and no
event can switch a fault on.
"""

from __future__ import annotations

import os
import signal
import time
from collections.abc import Mapping
from uuid import UUID

from .config import (
    ACTIVITY_FAULT_POINTS,
    AGENT_FAULT_POINTS,
    FAULT_EVENT_ENV,
    FAULT_INJECT_ENV,
    MONITOR_FAULT_POINTS,
    PURGE_FAULT_POINTS,
    RELAY_FAULT_POINTS,
)
from .faults import Faults

_SLOW = frozenset(p for p in ACTIVITY_FAULT_POINTS if p.endswith("_slow"))
_HOLD = frozenset(p for p in ACTIVITY_FAULT_POINTS if p.endswith("_hold_before_transaction"))
_ALL = RELAY_FAULT_POINTS | PURGE_FAULT_POINTS | ACTIVITY_FAULT_POINTS | AGENT_FAULT_POINTS | MONITOR_FAULT_POINTS
_NOT_KILLS = frozenset(
    {"relay_slow_past_lease", "relay_error_before_signal", "consumer_no_receipt", "consumer_error"}
)
_KILLS = _ALL - _NOT_KILLS - _SLOW - _HOLD
SLOW_STEP_SECONDS = 2  # shorter than the transaction limit of an activity (5 s)
HOLD_STEP_SECONDS = 12  # longer than start-to-close (10 s): the old attempt arrives after the new one


class InjectedConsumerError(Exception):
    """A consumer that always fails."""


class InjectedFaults(Faults):
    def __init__(self, point: str, only: UUID | None, lease_ms: int) -> None:
        self.point: str | None = point
        self._only, self._lease_ms = only, lease_ms
        self._held: set[UUID | None] = set()

    def _hit(self, point: str, subject: UUID | None) -> bool:
        return point == self.point and (self._only is None or subject is None or subject == self._only)

    def at(self, point: str, subject: UUID | None = None) -> None:
        if not self._hit(point, subject):
            return
        if point in _KILLS:
            os.kill(os.getpid(), signal.SIGKILL)
        elif point == "relay_slow_past_lease":
            self.point = None  # one long pause, not one per delivery
            time.sleep(self._lease_ms / 1000 + 0.5)
        elif point in _SLOW:
            time.sleep(SLOW_STEP_SECONDS)
        elif point in _HOLD:
            if subject not in self._held:  # one attempt per goal; the next one passes while this one sleeps
                self._held.add(subject)
                time.sleep(HOLD_STEP_SECONDS)
        elif point in ("consumer_error", "relay_error_before_signal"):
            raise InjectedConsumerError

    def loses_commit(self, event_id: UUID) -> bool:
        return self._hit("consumer_no_receipt", event_id)


def build_faults(env: Mapping[str, str], lease_ms: int = 0) -> Faults:
    if env.get("REVENUEOS_ENV") != "test":  # second line: the startup check refused already
        raise RuntimeError("fault injection is available only when REVENUEOS_ENV=test")
    point = env[FAULT_INJECT_ENV]
    if point not in _ALL:
        raise RuntimeError("unsupported fault point")
    only = env.get(FAULT_EVENT_ENV)
    return InjectedFaults(point, UUID(only) if only else None, lease_ms)
