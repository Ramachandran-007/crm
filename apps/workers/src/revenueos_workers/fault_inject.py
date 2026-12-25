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

from .config import FAULT_EVENT_ENV, FAULT_INJECT_ENV, PURGE_FAULT_POINTS, RELAY_FAULT_POINTS
from .faults import Faults

_NOT_KILLS = frozenset({"relay_slow_past_lease", "consumer_no_receipt", "consumer_error"})
_KILLS = (RELAY_FAULT_POINTS | PURGE_FAULT_POINTS) - _NOT_KILLS


class InjectedConsumerError(Exception):
    """A consumer that always fails."""


class InjectedFaults(Faults):
    def __init__(self, point: str, only: UUID | None, lease_ms: int) -> None:
        self.point: str | None = point
        self._only, self._lease_ms = only, lease_ms

    def _hit(self, point: str, event_id: UUID | None) -> bool:
        return point == self.point and (self._only is None or event_id is None or event_id == self._only)

    def at(self, point: str, event_id: UUID | None = None) -> None:
        if not self._hit(point, event_id):
            return
        if point in _KILLS:
            os.kill(os.getpid(), signal.SIGKILL)
        elif point == "relay_slow_past_lease":
            self.point = None  # one long pause, not one per delivery
            time.sleep(self._lease_ms / 1000 + 0.5)
        elif point == "consumer_error":
            raise InjectedConsumerError

    def loses_commit(self, event_id: UUID) -> bool:
        return self._hit("consumer_no_receipt", event_id)


def build_faults(env: Mapping[str, str], lease_ms: int = 0) -> Faults:
    if env.get("REVENUEOS_ENV") != "test":  # second line: the startup check refused already
        raise RuntimeError("fault injection is available only when REVENUEOS_ENV=test")
    point = env[FAULT_INJECT_ENV]
    if point not in RELAY_FAULT_POINTS | PURGE_FAULT_POINTS:
        raise RuntimeError("unsupported fault point")
    only = env.get(FAULT_EVENT_ENV)
    return InjectedFaults(point, UUID(only) if only else None, lease_ms)
