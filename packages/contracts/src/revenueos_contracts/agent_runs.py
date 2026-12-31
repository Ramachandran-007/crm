"""Runs: phases, value lists, and the types of the activities around a model call (contract 0.6.0).

Design: ``docs/architecture/S04_PLANNER_DESIGN.md`` §2, §5, §7.3, §12 and §13. A run is one model
call with its reservation. Its key is tenant, goal, ``phase`` and ``run_no``.

``ModelCallInput`` and ``RunAnswer`` end up in the Temporal history. They hold IDs, codes and two
small numbers, and never an amount, a token count, a tool, an answer or an error text. Only
``call_model`` is told a run; the other activities get a ``GoalRef`` and find the run in the
database. The database checks the run that ``call_model`` was told, so it is not an authorization.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, NamedTuple

from pydantic import Field, StrictInt, model_validator

from ._base import ContractModel
from .agent_answers import AnswerRefusalCode
from .agent_limits import MAX_PLAN_TASKS, MAX_RUN_NO, MAX_TASK_CALLS, MODEL_CALL_LIMIT_SECONDS
from .workflow import GoalActivity, GoalRef

__all__ = [
    "AGENT_TASK_QUEUE",
    "PHASE_PATTERN",
    "PLAN_PHASE",
    "REFUSAL_CODES",
    "RUN_OUTCOMES",
    "CallFailureCode",
    "ClaimedBy",
    "ModelCallInput",
    "ModelCallOutcome",
    "PolicyDecision",
    "PolicyPhase",
    "PolicyReasonCode",
    "RunAnswer",
    "RunOutcome",
    "SettlementOutcome",
    "TaskPhase",
    "parse_phase",
    "task_phase",
]

# The queue of ``call_model``. All other activities stay on ``GOAL_TASK_QUEUE``.
AGENT_TASK_QUEUE: Final = "agent_model"

# ---- phases ----------------------------------------------------------------------------------------

PLAN_PHASE: Final = "plan"
# Also the CHECK in migration 0005.
PHASE_PATTERN: Final = r"^(plan|task:([1-9]|1[0-2]):[1-3])$"
_TASK_PHASE_RE = re.compile(r"task:([1-9]|1[0-2]):([1-3])")
_BAD_PHASE: Final = "not the phase of a run"


class TaskPhase(NamedTuple):
    task_no: int
    call_no: int


def task_phase(task_no: int, call_no: int) -> str:
    """``task:<task_no>:<call_no>``. The only place that builds it."""
    for value, highest in ((task_no, MAX_PLAN_TASKS), (call_no, MAX_TASK_CALLS)):
        if type(value) is not int or not 1 <= value <= highest:
            raise ValueError(_BAD_PHASE)
    return f"task:{task_no}:{call_no}"


def parse_phase(phase: object) -> TaskPhase | None:
    """The task and call of a phase, or ``None`` for ``plan``. Anything else raises ``ValueError``."""
    if not isinstance(phase, str):
        raise ValueError(_BAD_PHASE)  # noqa: TRY004 - one error for every bad phase
    if phase == PLAN_PHASE:
        return None
    match = _TASK_PHASE_RE.fullmatch(phase)
    if match is None:
        raise ValueError(_BAD_PHASE)
    return TaskPhase(int(match[1]), int(match[2]))


# ---- value lists of the tables of migration 0005 -----------------------------------------------------


class ClaimedBy(StrEnum):
    """``model_calls.claimed_by``: a call that the settlement claimed never started and never will."""

    AGENT = "agent"
    SETTLEMENT = "settlement"


class ModelCallOutcome(StrEnum):
    """``model_calls.outcome``, written by the agent role."""

    VALID = "valid"
    INVALID = "invalid"  # with a ``refusal_code``
    STOPPED = "stopped"  # goal, tenant or deadline did not allow it any more


class CallFailureCode(StrEnum):
    """``model_calls.refusal_code`` if there was no answer to refuse."""

    CONTEXT_TOO_LARGE = "context_too_large"  # the adapter was not called: 0 tokens
    MODEL_ERROR = "model_error"
    MODEL_TIMEOUT = "model_timeout"


# Every value of ``model_calls.refusal_code``.
REFUSAL_CODES: frozenset[AnswerRefusalCode | CallFailureCode] = frozenset({*AnswerRefusalCode, *CallFailureCode})


class SettlementOutcome(StrEnum):
    """``usage_settlements.outcome`` (§5.4). Only the answer of a ``measured`` run may be used.

    ``overrun`` cannot happen with the prices and limits of this version (SR-143); it guards a later change.
    """

    MEASURED = "measured"
    NOT_STARTED = "not_started"
    STOPPED = "stopped"
    OVERRUN = "overrun"
    UNKNOWN = "unknown"


class PolicyDecision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"


class PolicyPhase(StrEnum):
    """When the gateway decided: each tool call has up to two records (§7.3)."""

    REQUEST = "request"
    PRE_DISPATCH = "pre_dispatch"


class PolicyReasonCode(StrEnum):
    """Why the gateway said no, in the order of its checks. An ``allow`` has no reason."""

    RUN_NOT_VALID = "run_not_valid"
    RELEASE_CHANGED = "release_changed"
    GOAL_NOT_ACTIVE = "goal_not_active"
    UNKNOWN_TOOL = "unknown_tool"
    TIER_NOT_ALLOWED = "tier_not_allowed"
    NOT_PERMITTED = "not_permitted"
    BAD_ARGUMENTS = "bad_arguments"


# ---- activity types ------------------------------------------------------------------------------------

_Phase = Annotated[str, Field(pattern=PHASE_PATTERN, max_length=9, strict=True)]
_RunNo = Annotated[StrictInt, Field(ge=1, le=MAX_RUN_NO)]


class ModelCallInput(GoalRef):
    """Input of ``call_model``: the run that ``reserve_run`` answered."""

    phase: _Phase
    run_no: _RunNo


class RunOutcome(StrEnum):
    """What one of the activities in ``RUN_OUTCOMES`` found or did."""

    # nothing was done
    TENANT_NOT_ACTIVE = "tenant_not_active"
    GOAL_NOT_FOUND = "goal_not_found"
    STALE = "stale"  # the goal's status or deadline does not allow it
    HELD = "held"  # an event of the goal is quarantined (D-59)
    NOTHING_DUE = "nothing_due"
    # reserve_run
    RESERVED = "reserved"  # the only outcome with ``phase`` and ``run_no``: call the model
    READY = "ready"  # a settled, unused, valid answer exists: no new call
    CALL_OPEN = "call_open"  # settle first
    PAUSED_BUDGET = "paused_budget"
    BLOCKED = "blocked"  # also use_run
    # call_model
    VALID = "valid"
    INVALID = "invalid"
    STOPPED = "stopped"  # also settle_run
    NOT_CLAIMED = "not_claimed"  # the claim was refused or already used: no call was made
    # settle_run
    NOTHING_OPEN = "nothing_open"
    NOT_YET = "not_yet"  # the only outcome with ``seconds``: the call may still be running
    MEASURED = "measured"
    NOT_STARTED = "not_started"
    OVERRUN = "overrun"
    UNKNOWN = "unknown"
    # use_run
    USED = "used"
    TOOL_DUE = "tool_due"
    REFUSED = "refused"  # the second validation refused the answer
    # run_tool
    TOOL_DONE = "tool_done"
    TOOL_DENIED = "tool_denied"


_O = RunOutcome
_NOT_NOW: Final = frozenset({_O.TENANT_NOT_ACTIVE, _O.GOAL_NOT_FOUND, _O.STALE, _O.HELD})

# Which outcomes each activity can give. ``settle_run`` ignores the state of goal and tenant (§5.4).
# ``expire_budget_pause`` is not here: it takes ``GoalTransitionInput`` and answers a ``Snapshot``.
RUN_OUTCOMES: Mapping[GoalActivity, frozenset[RunOutcome]] = MappingProxyType(
    {
        GoalActivity.RESERVE_RUN: _NOT_NOW
        | {_O.NOTHING_DUE, _O.RESERVED, _O.READY, _O.CALL_OPEN, _O.PAUSED_BUDGET, _O.BLOCKED},
        GoalActivity.CALL_MODEL: frozenset({_O.VALID, _O.INVALID, _O.STOPPED, _O.NOT_CLAIMED}),
        GoalActivity.SETTLE_RUN: frozenset(
            {
                _O.GOAL_NOT_FOUND, _O.NOTHING_OPEN, _O.NOT_YET, _O.MEASURED,
                _O.NOT_STARTED, _O.STOPPED, _O.OVERRUN, _O.UNKNOWN,
            }
        ),
        GoalActivity.USE_RUN: _NOT_NOW
        | {_O.NOTHING_DUE, _O.USED, _O.TOOL_DUE, _O.REFUSED, _O.PAUSED_BUDGET, _O.BLOCKED},
        GoalActivity.RUN_TOOL: _NOT_NOW | {_O.NOTHING_DUE, _O.TOOL_DONE, _O.TOOL_DENIED},
    }
)


class RunAnswer(ContractModel):
    """Answer of the activities in ``RUN_OUTCOMES``."""

    outcome: RunOutcome
    phase: _Phase | None = None
    run_no: Annotated[int | None, Field(ge=1, le=MAX_RUN_NO, strict=True)] = None
    seconds: Annotated[
        int | None, Field(ge=1, le=MODEL_CALL_LIMIT_SECONDS, strict=True, description="Until the call can be settled")
    ] = None

    @model_validator(mode="after")
    def _fields_fit_outcome(self) -> RunAnswer:
        reserved, not_yet = self.outcome is _O.RESERVED, self.outcome is _O.NOT_YET
        if (self.phase is not None, self.run_no is not None, self.seconds is not None) != (reserved, reserved, not_yet):
            raise ValueError("phase and run_no belong to reserved, seconds to not_yet, and nothing else has them")
        return self
