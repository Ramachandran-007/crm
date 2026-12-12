"""TEST-ONLY fault-injection hook (D-12, S01_TEST_PLAN H1). H-SEC-8 module name:

    REVENUEOS_FAULT_MODULE = revenueos_api.fault_inject

Imported ONLY by ``bootstrap.build_runtime`` and ONLY when ``REVENUEOS_ENV=test`` and
``REVENUEOS_FAULT_INJECT`` is set; every other profile has already been refused by
``assert_profile_safety()`` (check ``fault_inject``). Nothing else imports it, so
``python -X importtime`` of a non-test boot never names it (S01-SEC-69). It is process
configuration only: no header, query parameter or body field can trigger it (FI-003, S01-SEC-70).

Points (``config.SUPPORTED_FAULT_POINTS``):

* ``after_goal_insert``: raise inside the goal transaction after the ``goal_requests`` and
  ``goals`` inserts and before the ``outbox_events`` insert; the transaction rolls back and the
  request ends with 500 ``internal_error``.
* ``rate_limited`` / ``spend_cap_reached``: the reserved step 5 of ``ERROR_CHECK_ORDER`` reports
  that limit for every request that reaches it (429 + ``Retry-After``). S01 has no limiter and
  no spend enforcement (Q-8 ships in S04); this exists only so QA can exercise the 429 rows of
  HTTP_ERRORS.md §2.5 instead of leaving them BLOCKED.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .config import SUPPORTED_FAULT_POINTS

__all__ = ["FaultHook", "InjectedFault", "build_fault_hook"]


class InjectedFault(RuntimeError):
    """Deliberate test failure. Carries no request data."""


@dataclass(frozen=True)
class FaultHook:
    point: str

    def at(self, current: str) -> None:
        """Raise ``InjectedFault`` when execution reaches the configured raising point."""
        if current == self.point == "after_goal_insert":
            raise InjectedFault("injected fault")

    def forced_limit(self) -> str | None:
        """``"rate_limited"`` / ``"spend_cap_reached"`` if step 5 is forced, else ``None``."""
        return self.point if self.point in ("rate_limited", "spend_cap_reached") else None


def build_fault_hook(point: str) -> FaultHook:
    # Defence in depth: the startup guard already refused every other profile.
    if os.environ.get("REVENUEOS_ENV") != "test":
        raise RuntimeError("fault injection is available only when REVENUEOS_ENV=test")
    if point not in SUPPORTED_FAULT_POINTS:
        raise RuntimeError("unsupported fault point")
    return FaultHook(point)
