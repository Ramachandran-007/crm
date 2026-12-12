"""Goal lifecycle states and the allowed-transition table (blueprint §9.5).

Blueprint: ``accepted -> planning -> running -> {awaiting_approval, paused,
blocked} -> {running, completed, failed, cancelled}``.

Interpretation (restrictive default, recorded as an ADR question in
docs/contracts/STATE_MACHINES.md):
- ``completed`` is reachable ONLY from ``running`` (the success predicate is
  evaluated by running work, never from a paused/blocked/awaiting state);
- ``failed`` and ``cancelled`` are reachable from every non-terminal state;
- ``paused`` and ``blocked`` resume to the phase they interrupted
  (``planning`` or ``running``);
- terminal states have no outgoing transitions; self-transitions are invalid.

``paused_budget`` (owner Q-8, contract 0.3.0): a hard spend cap was reached.
Restrictive rules:
- entered ONLY from ``planning`` or ``running`` (the only phases that reserve
  provider spend before a call);
- leaves ONLY to the interrupted phase (``planning`` / ``running``, resumed
  after the cap allows the reservation, e.g. a new day or an audited owner cap
  change) or to ``cancelled``;
- never directly to ``completed`` (or to ``failed``, ``paused``, ``blocked``;
  see STATE_MACHINES.md ADR question Q-12).

S01 only ever writes ``accepted``. The transition table is enforced from S02;
``paused_budget`` is written from S04 (first provider call). The persistence
``goals.status`` CHECK must list every ``GoalStatus`` value.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

__all__ = [
    "GOAL_TRANSITIONS",
    "INITIAL_GOAL_STATUS",
    "TERMINAL_GOAL_STATUSES",
    "GoalStatus",
    "can_transition",
]


class GoalStatus(StrEnum):
    ACCEPTED = "accepted"
    PLANNING = "planning"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    PAUSED = "paused"
    PAUSED_BUDGET = "paused_budget"  # Q-8: hard spend cap reached (written from S04)
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


S = GoalStatus

INITIAL_GOAL_STATUS: GoalStatus = S.ACCEPTED
TERMINAL_GOAL_STATUSES: frozenset[GoalStatus] = frozenset({S.COMPLETED, S.FAILED, S.CANCELLED})

GOAL_TRANSITIONS: Mapping[GoalStatus, frozenset[GoalStatus]] = MappingProxyType(
    {
        S.ACCEPTED: frozenset({S.PLANNING, S.PAUSED, S.BLOCKED, S.FAILED, S.CANCELLED}),
        S.PLANNING: frozenset(
            {S.RUNNING, S.PAUSED, S.PAUSED_BUDGET, S.BLOCKED, S.FAILED, S.CANCELLED}
        ),
        S.RUNNING: frozenset(
            {
                S.AWAITING_APPROVAL,
                S.PAUSED,
                S.PAUSED_BUDGET,
                S.BLOCKED,
                S.COMPLETED,
                S.FAILED,
                S.CANCELLED,
            }
        ),
        S.AWAITING_APPROVAL: frozenset({S.RUNNING, S.PAUSED, S.BLOCKED, S.FAILED, S.CANCELLED}),
        S.PAUSED: frozenset({S.PLANNING, S.RUNNING, S.BLOCKED, S.FAILED, S.CANCELLED}),
        S.PAUSED_BUDGET: frozenset({S.PLANNING, S.RUNNING, S.CANCELLED}),
        S.BLOCKED: frozenset({S.PLANNING, S.RUNNING, S.PAUSED, S.FAILED, S.CANCELLED}),
        S.COMPLETED: frozenset(),
        S.FAILED: frozenset(),
        S.CANCELLED: frozenset(),
    }
)


def _coerce(value: object) -> GoalStatus | None:
    if isinstance(value, GoalStatus):
        return value
    if isinstance(value, str):
        try:
            return GoalStatus(value)
        except ValueError:
            return None
    return None


def can_transition(from_status: GoalStatus | str, to_status: GoalStatus | str) -> bool:
    """Pure, total function: ``True`` iff ``from_status -> to_status`` is allowed.

    Unknown or non-string states return ``False`` (deny by default).
    """
    src = _coerce(from_status)
    dst = _coerce(to_status)
    if src is None or dst is None:
        return False
    return dst in GOAL_TRANSITIONS[src]
