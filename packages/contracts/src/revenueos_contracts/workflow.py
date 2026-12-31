"""Names and payload types of the durable goal workflow (contract 0.5.0, extended in 0.6.0).

Design: ``docs/architecture/S03_WORKFLOW_DESIGN.md`` §2.1, §3, §4.1 and §9;
``S04_PLANNER_DESIGN.md`` §2 and §12. The types around a model call are in ``agent_runs``. Pure data:
this module does not import the Temporal SDK. The workflow, the activities, the relay
and the monitor use these names and types, so that each of them exists once.

Everything here ends up in the Temporal history, which any local process can read. So
the models are closed and bounded, and hold IDs, states and numbers only: never the
goal's text, a name, a principal, an amount or an error text. ``GoalRef`` and the
types built on it come from whoever started the workflow. They are not an
authorization; the activity checks the goal in the database.

The models are Pydantic v2: use ``temporalio.contrib.pydantic.pydantic_data_converter``.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Final
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, model_validator

from ._base import ContractModel
from ._limits import MAX_SAFE_INTEGER
from .commands import MAX_ROW_VERSION
from .lifecycle import GoalStatus

__all__ = [
    "GOAL_CHANGED_SIGNAL",
    "GOAL_STATE_QUERY",
    "GOAL_TASK_QUEUE",
    "GOAL_WORKFLOW_TYPE",
    "NOT_THIS_GOAL",
    "SYNTHETIC_STEPS",
    "GoalActivity",
    "GoalRef",
    "GoalTransitionInput",
    "GoalWorkflowState",
    "InvalidGoalWorkflowIdError",
    "Snapshot",
    "SnapshotOutcome",
    "SyntheticStepInput",
    "goal_workflow_id",
    "parse_goal_workflow_id",
]

GOAL_WORKFLOW_TYPE: Final = "GoalWorkflow"
GOAL_TASK_QUEUE: Final = "goal_control"
GOAL_CHANGED_SIGNAL: Final = "goal_changed"
GOAL_STATE_QUERY: Final = "state"
SYNTHETIC_STEPS: Final = (1, 2, 3)

# Type of the error an activity raises when its own workflow ID does not belong to the
# goal in its input. Never retried. It is an error, not a ``SnapshotOutcome``.
NOT_THIS_GOAL: Final = "not_this_goal"


class GoalActivity(StrEnum):
    READ_GOAL = "read_goal"
    START_PLANNING = "start_planning"
    SYNTHETIC_STEP = "synthetic_step"
    FAIL_GOAL = "fail_goal"
    # 0.6.0 (S04). Input and answer: see ``agent_runs``; ``expire_budget_pause`` as ``fail_goal``.
    RESERVE_RUN = "reserve_run"
    CALL_MODEL = "call_model"  # the only one on the queue ``agent_model``
    SETTLE_RUN = "settle_run"
    USE_RUN = "use_run"
    RUN_TOOL = "run_tool"
    EXPIRE_BUDGET_PAUSE = "expire_budget_pause"


# ---- inputs ------------------------------------------------------------------------

_RowVersion = Annotated[StrictInt, Field(ge=1, le=MAX_ROW_VERSION)]
_KnownRowVersion = Annotated[int | None, Field(ge=1, le=MAX_ROW_VERSION, strict=True)]


class GoalRef(ContractModel):
    """Input of the workflow and of ``read_goal``."""

    tenant_id: UUID
    goal_id: UUID


class GoalTransitionInput(GoalRef):
    """Input of ``start_planning``, ``fail_goal`` and ``expire_budget_pause``."""

    row_version: Annotated[_RowVersion, Field(description="The version the decision is based on")]


class SyntheticStepInput(GoalRef):
    """Input of ``synthetic_step``."""

    step: Annotated[StrictInt, Field(ge=SYNTHETIC_STEPS[0], le=SYNTHETIC_STEPS[-1])]


# ---- answers -----------------------------------------------------------------------


class SnapshotOutcome(StrEnum):
    READ = "read"
    APPLIED = "applied"
    REPEATED = "repeated"  # the operation key was there: nothing changed now
    STALE = "stale"  # status, version or deadline does not allow the operation: nothing changed
    HELD = "held"  # an event of the goal is quarantined (D-59): nothing changed (0.6.0)
    TENANT_NOT_ACTIVE = "tenant_not_active"
    GOAL_NOT_FOUND = "goal_not_found"


class Snapshot(ContractModel):
    """Answer of an activity that reads or changes the goal: what happened, and the goal as it is now.

    ``seconds_left`` is the time to the deadline on database time, **rounded up**, so
    that zero or less means that the deadline has passed and never that it is close.
    The three goal fields are absent exactly when the goal was not found.
    """

    outcome: SnapshotOutcome
    status: GoalStatus | None = None
    row_version: _KnownRowVersion = None
    seconds_left: Annotated[
        int | None, Field(ge=-MAX_SAFE_INTEGER, le=MAX_SAFE_INTEGER, strict=True)
    ] = None

    @model_validator(mode="after")
    def _goal_fields_fit_outcome(self) -> Snapshot:
        missing = {value is None for value in (self.status, self.row_version, self.seconds_left)}
        if missing != {self.outcome is SnapshotOutcome.GOAL_NOT_FOUND}:
            raise ValueError("status, row_version and seconds_left are absent exactly when the goal was not found")
        return self


class GoalWorkflowState(ContractModel):
    """Answer of the query ``state``, for tests and operators. PostgreSQL is the authority.

    ``status`` and ``row_version`` are those of the last read; absent before the first one.
    """

    status: GoalStatus | None = None
    row_version: _KnownRowVersion = None
    steps_done: Annotated[
        StrictInt, Field(ge=0, le=len(SYNTHETIC_STEPS), description="Steps run in order: 2 means 1 and 2")
    ] = 0
    parked: StrictBool = False

    @model_validator(mode="after")
    def _known_together(self) -> GoalWorkflowState:
        if (self.status is None) is not (self.row_version is None):
            raise ValueError("status and row_version are known together")
        return self


# ---- workflow ID ----------------------------------------------------------------------

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_WORKFLOW_ID_RE = re.compile(rf"goal/({_UUID})/({_UUID})")


class InvalidGoalWorkflowIdError(ValueError):
    """The ID is not one that ``goal_workflow_id`` makes. It never repeats the value."""

    def __init__(self) -> None:
        super().__init__("not the workflow ID of a goal")


def goal_workflow_id(tenant_id: UUID, goal_id: UUID) -> str:
    """``goal/<tenant_id>/<goal_id>``, both as lower-case UUIDs. The only place that builds it."""
    if not isinstance(tenant_id, UUID) or not isinstance(goal_id, UUID):
        raise TypeError("tenant_id and goal_id must be UUIDs")
    return f"goal/{tenant_id}/{goal_id}"


def parse_goal_workflow_id(workflow_id: object) -> GoalRef:
    """The goal of a workflow ID, or ``InvalidGoalWorkflowIdError``. The only place that parses it.

    Exactly the spelling of ``goal_workflow_id`` is accepted. The result names a goal;
    it does not say that the goal exists.
    """
    match = _WORKFLOW_ID_RE.fullmatch(workflow_id) if isinstance(workflow_id, str) else None
    if match is None:
        raise InvalidGoalWorkflowIdError
    return GoalRef(tenant_id=UUID(match[1]), goal_id=UUID(match[2]))
