"""What the runs of a goal came to, and what is due next (docs/architecture/S04_PLANNER_DESIGN.md sections 2 and 5.5).

``read_runs`` and ``read_plan`` read under the caller's lock on the goal. ``next_step`` is pure: goal state, plan and runs in,
one answer out. ``reserve_run``, ``use_run`` and ``run_tool`` all go by it, so they cannot disagree, and a workflow that was
restarted or forged hears the same as the real one.

**The settlement decides whether an answer counts**, never the word of the agent process in ``model_calls`` alone.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Final

from sqlalchemy import Connection, text

from revenueos_contracts import (
    DIRECTOR_AGENT,
    MAX_COUNTED_ATTEMPTS,
    PLAN_PHASE,
    CallFailureCode,
    FinishResult,
    FinishV1,
    GoalStatus,
    ModelCallOutcome,
    PlanV1,
    PolicyDecision,
    PolicyReasonCode,
    SettlementOutcome,
    SystemReasonCode,
    jcs_canonicalize,
    parse_json_strict,
    read_plan_answer,
    read_step_answer,
    task_phase,
)
from revenueos_persistence.effect_guard import LockedGoal
from revenueos_policy import UNCOUNTED_REASONS

__all__ = ["Ready", "Run", "RunState", "Step", "asks_for_tool", "canonical", "next_step", "read_plan", "read_runs"]

# In the order of the work: the plan, then task, call and attempt. No clock decides.
_RUNS_SQL: Final = text(
    """
    SELECT r.phase, r.run_no, r.expires_at <= :now AS expired, s.outcome AS settled, c.claimed_by, c.outcome AS call_outcome,
           c.refusal_code, CAST(c.answer AS text) AS answer, o.operation_key IS NOT NULL AS used,
           d1.decision AS request, d1.reason AS request_reason, d2.decision AS dispatch, d2.reason AS dispatch_reason
      FROM agent_runs r
      LEFT JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no)
      LEFT JOIN model_calls c USING (tenant_id, goal_id, phase, run_no)
      LEFT JOIN goal_operations o ON o.tenant_id = r.tenant_id AND o.goal_id = r.goal_id
            AND o.operation_key = 'used:' || r.phase || ':' || r.run_no
      LEFT JOIN policy_decisions d1 ON (d1.tenant_id, d1.goal_id, d1.phase, d1.run_no, d1.decision_phase)
                                     = (r.tenant_id, r.goal_id, r.phase, r.run_no, 'request')
      LEFT JOIN policy_decisions d2 ON (d2.tenant_id, d2.goal_id, d2.phase, d2.run_no, d2.decision_phase)
                                     = (r.tenant_id, r.goal_id, r.phase, r.run_no, 'pre_dispatch')
     WHERE r.tenant_id = :tenant_id AND r.goal_id = :goal_id
     ORDER BY CAST(nullif(split_part(r.phase, ':', 2), '') AS integer) NULLS FIRST,
              CAST(nullif(split_part(r.phase, ':', 3), '') AS integer) NULLS FIRST, r.run_no
    """
)
_PLAN_SQL: Final = text(
    """
    SELECT CAST(plan AS text) FROM goal_plans WHERE tenant_id = :tenant_id AND goal_id = :goal_id ORDER BY plan_no DESC LIMIT 1
    """
)


class RunState(Enum):
    OPEN = auto()  # no settlement yet
    READY = auto()  # paid, valid and not used yet
    TOOL_DONE = auto()  # its tool ran: the task has another call
    DONE = auto()  # its task has ended
    FAILED = auto()  # a counted attempt
    SPENT = auto()  # stopped, never started, or the situation changed: not counted


@dataclass(frozen=True, slots=True)
class Run:
    phase: str
    run_no: int
    state: RunState
    claimed: bool = False
    failure: SystemReasonCode | None = None  # exactly for ``FAILED``
    tool_allowed: bool = False  # by the first decision, and there is no second one yet
    answer: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Ready:
    run: Run


@dataclass(frozen=True, slots=True)
class Step:
    """The phase that is due, and who does it."""

    phase: str
    agent: str
    tools: tuple[str, ...] = ()


def canonical(stored: str) -> bytes | None:
    """The bytes of a stored answer for the readers of the contract. ``None`` if it is not strict JSON.

    jsonb gives its text with spaces. Without them it is not longer than what the model wrote.
    """
    try:
        return jcs_canonicalize(parse_json_strict(stored.encode()))
    except ValueError:
        return None


def asks_for_tool(stored: str) -> bool:
    """The gateway judges every such answer, also one that is wrong in some other way."""
    try:
        return parse_json_strict(stored.encode()).get("kind") == "tool_request"
    except ValueError:  # also for JSON that is no object
        return False


def read_runs(conn: Connection, goal: LockedGoal) -> list[Run]:
    rows = conn.execute(_RUNS_SQL, {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id, "now": goal.db_now})
    return [_run(row) for row in rows]


def read_plan(conn: Connection, goal: LockedGoal) -> PlanV1 | None:
    """The plan in force, checked again. ``None``: there is none, or it cannot be read."""
    stored = conn.execute(_PLAN_SQL, {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}).scalar_one_or_none()
    raw = None if stored is None else canonical(stored)
    plan = None if raw is None else read_plan_answer(raw)
    return plan if isinstance(plan, PlanV1) else None


def next_step(status: str, plan: PlanV1 | None, runs: Sequence[Run]) -> Run | Ready | Step | SystemReasonCode | None:
    """An open run, an unused answer, the next call, why the goal cannot go on, or ``None``: every task is done."""
    for run in runs:
        if run.state is RunState.OPEN:
            return run
    if status == GoalStatus.PLANNING:
        return _attempt(Step(PLAN_PHASE, DIRECTOR_AGENT), runs)
    if plan is None:
        return SystemReasonCode.PLAN_NOT_USABLE
    for task in plan.tasks:
        for call_no in range(1, task.max_calls + 1):
            phase = task_phase(task.no, call_no)
            states = {run.state for run in runs if run.phase == phase}
            if RunState.DONE in states:
                break
            if RunState.TOOL_DONE not in states:
                return _attempt(Step(phase, task.agent, tuple(task.tools)), runs)
        else:
            return SystemReasonCode.TASK_NOT_DONE  # cannot happen: the gateway allows no tool in the last call
    return None


def _attempt(step: Step, runs: Iterable[Run]) -> Ready | Step | SystemReasonCode:
    failures = []
    for run in runs:
        if run.phase != step.phase:
            continue
        if run.state is RunState.READY:
            return Ready(run)
        if run.failure is not None:
            failures.append(run.failure)
    # The same text is too large every time, so there is no second attempt.
    if failures and (len(failures) >= MAX_COUNTED_ATTEMPTS or failures[-1] is SystemReasonCode.CONTEXT_TOO_LARGE):
        return failures[-1]
    return step


def _run(row: Any) -> Run:
    state, failure = _outcome(row)
    return Run(
        phase=row.phase,
        run_no=row.run_no,
        state=state,
        claimed=row.claimed_by is not None,
        failure=failure,
        tool_allowed=row.request == PolicyDecision.ALLOW and row.dispatch is None and not row.used,
        answer=row.answer,
    )


def _outcome(row: Any) -> tuple[RunState, SystemReasonCode | None]:
    is_plan = row.phase == PLAN_PHASE
    unusable = RunState.FAILED, SystemReasonCode.PLAN_NOT_USABLE if is_plan else SystemReasonCode.TASK_NOT_DONE
    if row.settled is None:
        return RunState.OPEN, None
    if row.settled in (SettlementOutcome.STOPPED, SettlementOutcome.NOT_STARTED):
        return RunState.SPENT, None
    if row.call_outcome is None or row.refusal_code in (CallFailureCode.MODEL_ERROR, CallFailureCode.MODEL_TIMEOUT):
        return RunState.FAILED, SystemReasonCode.MODEL_NOT_AVAILABLE
    if row.refusal_code == CallFailureCode.CONTEXT_TOO_LARGE:
        return RunState.FAILED, SystemReasonCode.CONTEXT_TOO_LARGE
    if row.settled != SettlementOutcome.MEASURED or row.call_outcome != ModelCallOutcome.VALID:
        return unusable

    refusal = row.dispatch_reason or row.request_reason
    if refusal is not None:
        return (RunState.SPENT, None) if PolicyReasonCode(refusal) in UNCOUNTED_REASONS else unusable
    if row.dispatch is not None:
        return RunState.TOOL_DONE, None
    if row.used:
        return (RunState.DONE, None) if not is_plan and _ends_the_task(row.answer) else unusable
    if row.expired and not is_plan and asks_for_tool(row.answer):
        return RunState.SPENT, None  # too late for its tool (section 7.2): the step is asked again
    return RunState.READY, None


def _ends_the_task(stored: str) -> bool:
    raw = canonical(stored)
    step = None if raw is None else read_step_answer(raw)
    return isinstance(step, FinishV1) and step.result is not FinishResult.CANNOT_DO
