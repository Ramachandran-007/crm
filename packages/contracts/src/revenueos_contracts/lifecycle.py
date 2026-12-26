"""Goal lifecycle states and the allowed-transition table (blueprint §9.5).

Blueprint: ``accepted -> planning -> running -> {awaiting_approval, paused,
blocked} -> {running, completed, failed, cancelled}``.

Interpretation (restrictive default, recorded as an ADR question in
docs/contracts/STATE_MACHINES.md):
- ``completed`` is reachable ONLY from ``running`` (the success predicate is
  evaluated by running work, never from a paused/blocked/awaiting state);
- ``failed`` and ``cancelled`` are reachable from every non-terminal state;
- ``paused`` and ``blocked`` resume to the phase they interrupted
  (``planning`` or ``running``; ``paused`` also to ``accepted``, D-55, 0.5.0);
- terminal states have no outgoing transitions; self-transitions are invalid.

``paused_budget`` (owner Q-70 (Q-8), contract 0.3.0; exits ruled by owner Q-86 (Q-12), 0.3.1,
amended by the fourth owner ruling set, S01-ratified §8.5, 0.3.2):
a hard spend cap was reached. Rules:
- entered ONLY from ``planning`` or ``running`` (the only phases that reserve
  provider spend before a call);
- left ONLY explicitly (Q-86): either an **audited resume by an authorised
  human approver**, when budget is available, back to the **previous state**
  (the persisted ``planning`` / ``running`` it interrupted, see
  ``resume_target``), or **cancel**. **No auto-resume**: no system or agent
  actor ever resumes a goal. **Auto-cancel** (system) after
  ``PAUSED_BUDGET_AUTO_CANCEL_AFTER`` (7 x 24 h, UTC) in ``paused_budget``;
- once the auto-cancel is **due** (judged on **database time**), resume is
  refused and cancel is the only exit (SR-17, §8.5);
- an **invalid stored previous state** refuses resume, still allows cancel
  (human, or the due auto-cancel) and raises ``PausedBudgetAlert.
  INVALID_PREVIOUS_STATE`` (Q-86 change, §8.5);
- **never permanently stuck**: a human cancel is allowed at any time, and the
  system auto-cancel is allowed whenever it is due, whatever the stored
  previous state;
- never to ``completed``, ``failed``, ``paused``, ``blocked`` or
  ``awaiting_approval``.

``GOAL_TRANSITIONS`` is a static table, so it lists ``paused_budget ->
planning | running | cancelled``. It cannot see the previous state, the actor
or the time: for an exit from ``paused_budget`` callers MUST use
``decide_paused_budget_exit`` (or its bool wrapper ``can_exit_paused_budget``),
never ``can_transition`` alone.

S01 only ever writes ``accepted``. The transition table is enforced from S02;
``paused_budget`` is written from S04 (first provider call). The persistence
``goals.status`` CHECK must list every ``GoalStatus`` value.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Final, NoReturn

__all__ = [
    "GOAL_TRANSITIONS",
    "INITIAL_GOAL_STATUS",
    "PAUSED_BUDGET_AUTO_CANCEL_AFTER",
    "PAUSED_BUDGET_RESUMABLE_STATES",
    "TERMINAL_GOAL_STATUSES",
    "GoalStatus",
    "PausedBudgetAlert",
    "PausedBudgetExitDecision",
    "PausedBudgetExitReason",
    "can_exit_paused_budget",
    "can_transition",
    "decide_paused_budget_exit",
    "paused_budget_auto_cancel_due",
    "resume_target",
]


class GoalStatus(StrEnum):
    ACCEPTED = "accepted"
    PLANNING = "planning"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    PAUSED = "paused"
    PAUSED_BUDGET = "paused_budget"  # Q-70 (Q-8): hard spend cap reached (written from S04)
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
        S.PAUSED: frozenset({S.ACCEPTED, S.PLANNING, S.RUNNING, S.BLOCKED, S.FAILED, S.CANCELLED}),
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


# ---- paused_budget exits (owner Q-86 (Q-12), 0.3.1; fourth ruling set §8.5, 0.3.2) -------------

# The only states a goal can have been in when it entered ``paused_budget``,
# and therefore the only states it can be resumed to.
PAUSED_BUDGET_RESUMABLE_STATES: frozenset[GoalStatus] = frozenset({S.PLANNING, S.RUNNING})

# Q-86 (Q-12) (§8.5: "7 x 24 h measured in UTC"): a goal still in ``paused_budget``
# after this much elapsed time is cancelled by the system. Elapsed time between
# two UTC instants, never wall-clock or calendar days.
PAUSED_BUDGET_AUTO_CANCEL_AFTER: Final = timedelta(days=7)

# Actor type values (``events.ActorType``; repeated here to avoid an import
# cycle, a package test keeps them equal).
_HUMAN: Final = "human"
_SYSTEM: Final = "system"
_AGENT: Final = "agent"


class PausedBudgetAlert(StrEnum):
    """Conditions an exit decision reports for the caller (S04) to alert on."""

    # The persisted previous state is not ``planning`` / ``running`` (missing,
    # unknown, mis-cased or a state with no legal path into ``paused_budget``).
    # The data is corrupt: resume is refused, cancel is still allowed (§8.5).
    INVALID_PREVIOUS_STATE = "invalid_previous_state"


class PausedBudgetExitReason(StrEnum):
    """Why ``decide_paused_budget_exit`` allowed or refused an exit."""

    # allowed
    HUMAN_RESUME = "human_resume"
    HUMAN_CANCEL = "human_cancel"
    SYSTEM_AUTO_CANCEL = "system_auto_cancel"
    # refused
    UNKNOWN_TARGET = "unknown_target"  # to_status is not a GoalStatus
    NOT_AN_EXIT = "not_an_exit"  # a GoalStatus that is never an exit from paused_budget
    UNKNOWN_ACTOR = "unknown_actor"  # not exactly "human" / "system" / "agent"
    AGENT_NEVER_EXITS = "agent_never_exits"  # agents never resume or cancel
    NO_AUTO_RESUME = "no_auto_resume"  # a system actor never resumes
    AUTO_CANCEL_NOT_DUE = "auto_cancel_not_due"  # system cancel before 7 x 24 h
    INVALID_PREVIOUS_STATE = "invalid_previous_state"  # resume refused; cancel still allowed
    AUTO_CANCEL_DUE = "auto_cancel_due"  # SR-17: resume refused once auto-cancel is due
    NOT_PREVIOUS_STATE = "not_previous_state"  # resume to the other phase


_ALLOWED_REASONS: Final = frozenset(
    {
        PausedBudgetExitReason.HUMAN_RESUME,
        PausedBudgetExitReason.HUMAN_CANCEL,
        PausedBudgetExitReason.SYSTEM_AUTO_CANCEL,
    }
)


@dataclass(frozen=True, slots=True)
class PausedBudgetExitDecision:
    """Result of ``decide_paused_budget_exit``.

    ``allowed`` is the decision. ``reason`` says why (for the audit record and
    the refusal). ``alert`` is set whenever the stored data needs a human to
    look at it, **whether or not the exit is allowed**: S04 MUST emit the alert
    for every decision with ``alert is not None`` (including allowed cancels).

    The object deliberately has no truth value: ``if decision:`` raises
    ``TypeError``, so a caller cannot mistake "a decision exists" for
    "allowed". Use ``decision.allowed``.
    """

    allowed: bool
    reason: PausedBudgetExitReason
    alert: PausedBudgetAlert | None = None

    def __post_init__(self) -> None:
        if type(self.allowed) is not bool:
            raise TypeError("allowed must be a bool")
        if not isinstance(self.reason, PausedBudgetExitReason):
            raise TypeError("reason must be a PausedBudgetExitReason")
        if self.alert is not None and not isinstance(self.alert, PausedBudgetAlert):
            raise TypeError("alert must be a PausedBudgetAlert or None")
        if self.allowed is not (self.reason in _ALLOWED_REASONS):
            raise ValueError("allowed does not match reason")

    def __bool__(self) -> NoReturn:
        raise TypeError("PausedBudgetExitDecision has no truth value; use .allowed")


def resume_target(previous_state: GoalStatus | str) -> GoalStatus:
    """The state a resume from ``paused_budget`` goes back to (Q-86 (Q-12)).

    ``previous_state`` is the **persisted** state the goal was in when it
    entered ``paused_budget``; it is never inferred. Only ``planning`` and
    ``running`` are valid; anything else (another state, a mis-cased or unknown
    string, a non-string) raises ``ValueError``, because no legal path into
    ``paused_budget`` starts there. (``decide_paused_budget_exit`` reports that
    case as ``PausedBudgetAlert.INVALID_PREVIOUS_STATE`` instead of raising.)
    """
    state = _coerce(previous_state)
    if state is None or state not in PAUSED_BUDGET_RESUMABLE_STATES:
        raise ValueError("previous_state must be 'planning' or 'running'")
    return state


def _as_utc(value: object, name: str) -> datetime:
    """SR-16: an aware datetime converted to UTC; naive or non-datetime -> ``ValueError``.

    Converting first matters: Python subtracts and compares two datetimes that
    share one ``tzinfo`` object as **wall-clock** times, which is wrong across a
    DST change. After ``astimezone(UTC)`` the arithmetic is on instants.
    """
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(UTC)


def paused_budget_auto_cancel_due(entered_at: datetime, *, db_now: datetime) -> bool:
    """``True`` iff a goal that entered ``paused_budget`` at ``entered_at`` is due
    for auto-cancel at ``db_now`` (elapsed >= ``PAUSED_BUDGET_AUTO_CANCEL_AFTER``).

    **``db_now`` MUST be the database's time** (owner ruling SR-17, §8.5): the
    PostgreSQL ``now()`` (= ``transaction_timestamp()``) of the transaction
    that applies the decision, read in that same transaction. Never the app
    host's clock, a worker's clock, or any time sent by a caller. It is
    keyword-only so every call site names its source. ``entered_at`` is the
    persisted entry time, itself written from the database's ``now()``.

    Both values are converted to UTC before subtracting (SR-16), so the result
    is the same in every time zone and across DST changes. Naive or
    non-datetime values raise ``ValueError``. A ``db_now`` earlier than
    ``entered_at`` is never due.
    """
    start = _as_utc(entered_at, "entered_at")
    current = _as_utc(db_now, "db_now")
    return current - start >= PAUSED_BUDGET_AUTO_CANCEL_AFTER


def _is_actor(value: object, literal: str) -> bool:
    # Exact string equality on a real str: a mis-cased value, a non-string or an
    # object with a permissive ``__eq__`` matches nothing.
    return isinstance(value, str) and str.__eq__(value, literal) is True


def decide_paused_budget_exit(
    previous_state: GoalStatus | str | None,
    to_status: GoalStatus | str,
    *,
    actor_type: str,
    entered_at: datetime,
    db_now: datetime,
) -> PausedBudgetExitDecision:
    """Decide whether a goal in ``paused_budget`` may move to ``to_status``.

    Owner Q-86 (Q-12) (§8.4) as amended by §8.5. Allowed exits, and nothing else
    (deny by default):

    - ``human``, ``to_status == cancelled``: explicit cancel, **at any time and
      whatever the stored previous state** (``HUMAN_CANCEL``);
    - ``system``, ``to_status == cancelled``, auto-cancel due on ``db_now``:
      the 7-day auto-cancel, **whatever the stored previous state**
      (``SYSTEM_AUTO_CANCEL``);
    - ``human``, ``to_status == resume_target(previous_state)``, the stored
      previous state is valid **and the auto-cancel is not yet due**: the
      audited resume (``HUMAN_RESUME``). The contract checks only the target,
      the actor kind and the time; the caller MUST also check that the human
      is an authorised approver, write the audit record, and re-check budget
      (``reservation_allowed``) before resuming.

    Refused: ``agent`` (never resumes or cancels); ``system`` resume (no
    auto-resume); ``system`` cancel before due; resume once due (SR-17);
    resume with an invalid stored previous state; resume to the other phase;
    targets that are not ``planning`` / ``running`` / ``cancelled``; unknown
    actor types.

    ``alert`` is ``PausedBudgetAlert.INVALID_PREVIOUS_STATE`` whenever the
    stored previous state is not ``planning`` / ``running`` (``None``, an
    unknown or mis-cased string, any other state), for **every** actor and
    target, allowed or not. The caller must emit it.

    Invariant (§8.5): a goal can never be permanently stuck here. Human cancel
    is always allowed, and system auto-cancel is always allowed once due.

    ``db_now`` MUST be the database's ``now()`` of the deciding transaction
    (see ``paused_budget_auto_cancel_due``). Naive or non-datetime times raise
    ``ValueError`` (a caller bug; ``timestamptz`` values are always aware).
    """
    due = paused_budget_auto_cancel_due(entered_at, db_now=db_now)
    prev = _coerce(previous_state)
    prev_valid = prev is not None and prev in PAUSED_BUDGET_RESUMABLE_STATES
    alert = None if prev_valid else PausedBudgetAlert.INVALID_PREVIOUS_STATE
    reason = _decide(prev if prev_valid else None, _coerce(to_status), actor_type, due)
    return PausedBudgetExitDecision(
        allowed=reason in _ALLOWED_REASONS, reason=reason, alert=alert
    )


def _decide(
    prev: GoalStatus | None, dst: GoalStatus | None, actor_type: object, due: bool
) -> PausedBudgetExitReason:
    R = PausedBudgetExitReason
    if dst is None:
        return R.UNKNOWN_TARGET
    if dst is not S.CANCELLED and dst not in PAUSED_BUDGET_RESUMABLE_STATES:
        return R.NOT_AN_EXIT
    if _is_actor(actor_type, _HUMAN):
        if dst is S.CANCELLED:
            return R.HUMAN_CANCEL
        if prev is None:
            return R.INVALID_PREVIOUS_STATE
        if due:
            return R.AUTO_CANCEL_DUE
        if dst is not prev:
            return R.NOT_PREVIOUS_STATE
        return R.HUMAN_RESUME
    if _is_actor(actor_type, _SYSTEM):
        if dst is not S.CANCELLED:
            return R.NO_AUTO_RESUME
        return R.SYSTEM_AUTO_CANCEL if due else R.AUTO_CANCEL_NOT_DUE
    if _is_actor(actor_type, _AGENT):
        return R.AGENT_NEVER_EXITS
    return R.UNKNOWN_ACTOR


def can_exit_paused_budget(
    previous_state: GoalStatus | str | None,
    to_status: GoalStatus | str,
    *,
    actor_type: str,
    entered_at: datetime,
    db_now: datetime,
) -> bool:
    """Bool wrapper: ``decide_paused_budget_exit(...).allowed``.

    It **drops the alert**. S04 code that applies an exit MUST call
    ``decide_paused_budget_exit`` and emit ``decision.alert``; this wrapper is
    for read-only checks (for example, whether to show a "Resume" button).
    """
    return decide_paused_budget_exit(
        previous_state, to_status, actor_type=actor_type, entered_at=entered_at, db_now=db_now
    ).allowed
