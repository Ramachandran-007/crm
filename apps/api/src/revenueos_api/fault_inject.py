"""TEST-ONLY fault-injection hook (D-12, S01_TEST_PLAN H1). H-SEC-8 module name:

    REVENUEOS_FAULT_MODULE = revenueos_api.fault_inject

Imported ONLY by ``bootstrap.build_runtime`` and ONLY when ``REVENUEOS_ENV=test`` and
``REVENUEOS_FAULT_INJECT`` is set; every other profile has already been refused by
``assert_profile_safety()`` (check ``fault_inject``). Nothing else imports it, so
``python -X importtime`` of a non-test boot never names it (S01-SEC-69). It is process
configuration only: no header, query parameter or body field can trigger it (FI-003, S01-SEC-70).

Points (``config.SUPPORTED_FAULT_POINTS``):

* ``after_goal_insert``: a simulated **database fault** inside the goal transaction, after the
  ``goal_requests`` and ``goals`` inserts and before the ``outbox_events`` insert. The hook raises
  ``InjectedFault``, a ``store.DependencyUnavailable`` (reason ``injected_db_fault``), so the
  transaction context rolls back (nothing is committed: no goal, request or outbox row) and the
  request ends with exactly **503** ``dependency_unavailable`` + ``Retry-After`` (SR-05, §8.4),
  the same response as a real DB outage at that point.
* ``after_goal_update``, ``after_event_insert``, ``after_audit_insert`` (S02 NEG-38): the same
  ``InjectedFault`` inside the transaction of a command, after the guarded ``UPDATE``, after both
  event rows, and after the audit row but before COMMIT. Nothing is committed, so the same key
  works again on a healthy instance.
* ``refusal_audit_write`` (S02 NEG-39): ``InjectedFault`` in the separate transaction that records
  a refused command. The answer is **503**, never the unrecorded 4xx.
* ``rate_limited`` / ``spend_cap_reached``: the reserved step 5 of ``ERROR_CHECK_ORDER`` reports
  that limit for every request that reaches it (429 + ``Retry-After``). S01 has no limiter and
  no spend enforcement (Q-70 (Q-8) ships in S04); this exists only so QA can exercise the 429 rows of
  HTTP_ERRORS.md §2.5 instead of leaving them BLOCKED.
* ``unhandled_exception`` (Q-99 (SRQ-2), S01-ratified §8.5): every request routed to one of the
  ``/v1/goals`` routes raises ``InjectedUnhandledError``, a plain ``Exception`` subclass (NOT a
  ``DependencyUnavailable`` and not a SQLAlchemy error), as the first statement of the handler,
  before step 1. Its message deliberately holds SQL-like text, a file path and a fake
  secret-looking marker (``UNHANDLED_FAULT_CANARIES``). The response must be exactly
  **500** ``internal_error`` with ``details: null``, and neither the response nor any log line may
  contain any of the canaries; the logs carry only ``exc_type: "InjectedUnhandledError"``.
  Routing (404/405) still wins, and the health routes are unaffected (readiness polling works).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .config import SUPPORTED_FAULT_POINTS
from .store import DependencyUnavailable

__all__ = [
    "INJECTED_DB_FAULT_REASON",
    "UNHANDLED_FAULT_CANARIES",
    "UNHANDLED_FAULT_MESSAGE",
    "FaultHook",
    "InjectedFault",
    "InjectedUnhandledError",
    "build_fault_hook",
]

INJECTED_DB_FAULT_REASON = "injected_db_fault"  # access-log ``reason``: marks the 503 as forced

# Q-99 (SRQ-2): substrings that must never reach a response (body or headers) or a log line. Synthetic:
# the "secret" is an ``example-*`` placeholder (secret-scan allowlist (b)), the path does not exist.
UNHANDLED_FAULT_CANARIES = (
    "INJECTED-UNHANDLED-500",
    "SELECT api_secret FROM goal_requests WHERE tenant_id = 'example-tenant'",
    "/srv/revenueos/example-secrets/settings.py",
    "api_key=example-srq2-canary-6c1f0e",
)
# Points at which ``FaultHook.at`` raises: the value of the point is the place in ``store``.
_RAISING_POINTS = frozenset(
    {"after_goal_insert", "after_goal_update", "after_event_insert", "after_audit_insert", "refusal_audit_write"}
)
UNHANDLED_FAULT_MESSAGE = " ; ".join(UNHANDLED_FAULT_CANARIES)


class InjectedFault(DependencyUnavailable):
    """Deliberate test-only database fault (-> rollback, 503). Carries no request data."""

    def __init__(self) -> None:
        super().__init__(INJECTED_DB_FAULT_REASON)


class InjectedUnhandledError(Exception):
    """Deliberate test-only unexpected exception (-> 500 ``internal_error``). Deliberately a plain
    ``Exception``: the API must treat it like any real bug, with no special case anywhere."""


@dataclass(frozen=True)
class FaultHook:
    point: str

    def at(self, current: str) -> None:
        """Raise ``InjectedFault`` when execution reaches the configured raising point."""
        if current == self.point and current in _RAISING_POINTS:
            raise InjectedFault()

    def in_request(self) -> None:
        """Called first by the /v1/goals handlers: raise the unexpected exception (Q-99 (SRQ-2))."""
        if self.point == "unhandled_exception":
            raise InjectedUnhandledError(UNHANDLED_FAULT_MESSAGE)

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
