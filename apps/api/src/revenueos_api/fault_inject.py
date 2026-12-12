"""TEST-ONLY fault-injection hook (D-12, S01_TEST_PLAN H1). H-SEC-8 module name:

    REVENUEOS_FAULT_MODULE = revenueos_api.fault_inject

This module is imported ONLY by ``bootstrap.build_runtime`` and ONLY when ``REVENUEOS_ENV=test``
and ``REVENUEOS_FAULT_INJECT`` is set (any other profile refuses to boot first, see
``profile_safety``). Nothing else imports it, so ``python -X importtime`` of a non-test boot never
names it (S01-SEC-69). It is process configuration only: no header, query parameter or body field
can trigger it (FI-003, S01-SEC-70).

``after_goal_insert``: raise inside the goal transaction after the ``goal_requests`` and ``goals``
inserts and before the ``outbox_events`` insert; the transaction rolls back and the request ends
with 500 ``internal_error``.
"""

from __future__ import annotations

import os
from collections.abc import Callable

__all__ = ["InjectedFault", "build_fault_hook"]


class InjectedFault(RuntimeError):
    """Deliberate test failure. Carries no request data."""


def build_fault_hook(point: str) -> Callable[[str], None]:
    # Defence in depth: the startup guard already refused every other profile.
    if os.environ.get("REVENUEOS_ENV") != "test":
        raise RuntimeError("fault injection is available only when REVENUEOS_ENV=test")
    if point != "after_goal_insert":
        raise RuntimeError("unsupported fault point")

    def hook(current: str) -> None:
        if current == point:
            raise InjectedFault("injected fault")

    return hook
