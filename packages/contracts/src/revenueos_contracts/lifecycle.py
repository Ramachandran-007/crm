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

``paused_budget`` (owner Q-8, contract 0.3.0; exits ruled by owner Q-12, 0.3.1):
a hard spend cap was reached. Rules:
- entered ONLY from ``planning`` or ``running`` (the only phases that reserve
  provider spend before a call);
- left ONLY explicitly (Q-12): either an **audited resume by an authorised
  human approver**, when budget is available, back to the **previous state**
  (the persisted ``planning`` / ``running`` it interrupted, see
  ``resume_target``), or **cancel**. **No auto-resume**: no system or agent
  actor ever resumes a goal. **Auto-cancel** (system) after
  ``PAUSED_BUDGET_AUTO_CANCEL_AFTER`` (7 days) in ``paused_budget``;
- never to ``completed``, ``failed``, ``paused``, ``blocked`` or
  ``awaiting_approval``.

``GOAL_TRANSITIONS`` is a static table, so it lists ``paused_budget ->
planning | running | cancelled``. It cannot see the previous state: for an exit
from ``paused_budget`` callers MUST use ``can_exit_paused_budget`` (which also
checks the previous state and the actor), never ``can_transition`` alone.

S01 only ever writes ``accepted``. The transition table is enforced from S02;
``paused_budget`` is written from S04 (first provider call). The persistence
``goals.status`` CHECK must list every ``GoalStatus`` value.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Final

__all__ = [
    "GOAL_TRANSITIONS",
    "INITIAL_GOAL_STATUS",
    "PAUSED_BUDGET_AUTO_CANCEL_AFTER",
    "PAUSED_BUDGET_RESUMABLE_STATES",
    "TERMINAL_GOAL_STATUSES",
    "GoalStatus",
    "can_exit_paused_budget",
    "can_transition",
    "paused_budget_auto_cancel_due",
    "resume_target",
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


# ---- paused_budget exits (owner Q-12, contract 0.3.1) ------------------------------------

# The only states a goal can have been in when it entered ``paused_budget``,
# and therefore the only states it can be resumed to.
PAUSED_BUDGET_RESUMABLE_STATES: frozenset[GoalStatus] = frozenset({S.PLANNING, S.RUNNING})

# Q-12: a goal still in ``paused_budget`` after this long is cancelled by the
# system. Elapsed time measured on UTC instants (not calendar days).
PAUSED_BUDGET_AUTO_CANCEL_AFTER: Final = timedelta(days=7)

# Actor type values (``events.ActorType``; repeated here to avoid an import
# cycle, a package test keeps them equal).
_HUMAN: Final = "human"
_SYSTEM: Final = "system"


def resume_target(previous_state: GoalStatus | str) -> GoalStatus:
    """The state a resume from ``paused_budget`` goes back to (Q-12).

    ``previous_state`` is the **persisted** state the goal was in when it
    entered ``paused_budget``; it is never inferred. Only ``planning`` and
    ``running`` are valid; anything else (another state, a mis-cased or unknown
    string, a non-string) raises ``ValueError``, because no legal path into
    ``paused_budget`` starts there.
    """
    state = _coerce(previous_state)
    if state is None or state not in PAUSED_BUDGET_RESUMABLE_STATES:
        raise ValueError("previous_state must be 'planning' or 'running'")
    return state


def _require_aware(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value


def paused_budget_auto_cancel_due(entered_at: datetime, now: datetime) -> bool:
    """``True`` iff a goal that entered ``paused_budget`` at ``entered_at`` is due
    for auto-cancel at ``now`` (elapsed >= ``PAUSED_BUDGET_AUTO_CANCEL_AFTER``).

    Both datetimes must be timezone-aware (naive -> ``ValueError``). A clock
    that reads earlier than ``entered_at`` is never due.
    """
    start = _require_aware(entered_at, "entered_at")
    current = _require_aware(now, "now")
    return current - start >= PAUSED_BUDGET_AUTO_CANCEL_AFTER


def can_exit_paused_budget(
    previous_state: GoalStatus | str,
    to_status: GoalStatus | str,
    *,
    actor_type: str,
    entered_at: datetime,
    now: datetime,
) -> bool:
    """Whether a goal in ``paused_budget`` may move to ``to_status`` (owner Q-12).

    Allowed exits, and nothing else (deny by default):

    - ``human`` actor, ``to_status == resume_target(previous_state)``: the
      audited resume. The contract checks only the target and the actor kind;
      the caller MUST also check that the human is an authorised approver,
      write the audit record, and re-check budget (``reservation_allowed``)
      before resuming;
    - ``human`` actor, ``to_status == cancelled``: an explicit cancel;
    - ``system`` actor, ``to_status == cancelled`` and
      ``paused_budget_auto_cancel_due(entered_at, now)``: the 7-day auto-cancel.

    A ``system`` or ``agent`` actor can never resume (no auto-resume). An
    ``agent`` actor can never cancel. A resume to the other phase (e.g.
    ``running`` when the goal was ``planning``) is refused. Unknown states or
    actor types return ``False``; naive datetimes raise ``ValueError``.
    """
    dst = _coerce(to_status)
    due = paused_budget_auto_cancel_due(entered_at, now)
    prev = _coerce(previous_state)
    if dst is None or prev not in PAUSED_BUDGET_RESUMABLE_STATES:
        return False
    # Exact string equality: a non-string or mis-cased actor type matches neither.
    if actor_type == _HUMAN:
        return dst is S.CANCELLED or dst is prev
    if actor_type == _SYSTEM:
        return dst is S.CANCELLED and due
    return False
