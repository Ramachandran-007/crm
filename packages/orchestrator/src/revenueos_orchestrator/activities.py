"""The activities of the goal workflow on ``goal_control`` (S03_WORKFLOW_DESIGN.md section 4, S04_PLANNER_DESIGN.md
sections 5, 7 to 9 and 11).

An effect is one transaction with the locks of ``effect_guard``. Goal state and events are written only by
``revenueos_persistence.goal_writes``; which transition is allowed is read from the contracts.

* The transitions and the synthetic step insert an operation key first. It makes a repeated attempt harmless, and a refused
  operation rolls back, so that it leaves no key behind.
* ``reserve_run``, ``settle_run``, ``use_run`` and ``run_tool`` are told only the goal. What is due they find in the database
  (``runs``), so a repeated, late or forged one does what is due now, or nothing. Their answers are codes: no amount, tool,
  plan or text goes back to Temporal.

The input is not trusted: Temporal has no login. An activity can only do what the real workflow would do in that state.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final, Protocol
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from temporalio import activity
from temporalio.exceptions import ApplicationError

from revenueos_contracts import (
    GOAL_WORKFLOW_ACTOR_ID,
    MODEL_CALL_ESTIMATE_MINOR,
    NOT_THIS_GOAL,
    PLAN_PHASE,
    ActorType,
    CannotPlanV1,
    EventEnvelopeV1,
    FinishResult,
    FinishV1,
    GoalActivity,
    GoalRef,
    GoalStatus,
    GoalTransitionInput,
    NeedsClarificationV1,
    PlanV1,
    RunAnswer,
    RunOutcome,
    Snapshot,
    SnapshotOutcome,
    SyntheticStepInput,
    SystemReasonCode,
    check_plan_limits,
    decide_paused_budget_exit,
    envelope_row,
    goal_workflow_id,
    load_spend_window_zone,
    parse_phase,
    plan_budget_minor,
    read_plan_answer,
    read_step_answer,
    system_event_allowed_from,
)
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.effect_guard import LockedGoal, NotAllowed, NotAllowedReason, lock_goal_for_effect
from revenueos_persistence.goal_writes import change_status, write_event
from revenueos_policy import UNCOUNTED_REASONS, Gateway, Release, ToolFailed, run_rights
from revenueos_usage import (
    CallsUsedUp,
    Existing,
    GoalNotFoundError,
    NothingOpen,
    NotYet,
    Refused,
    Reserved,
    RunContract,
    Settlement,
    check_budget,
    reserve,
    settle,
)

from .runs import Ready, Run, RunState, Step, asks_for_tool, canonical, next_step, read_plan, read_runs

__all__ = ["FAULT_POINTS", "FaultHook", "GoalActivities"]

_log = logging.getLogger(__name__)
_O = RunOutcome

# Shorter than the workflow's start-to-close (10 s): an attempt that timed out has ended here before the next one starts.
_LIMIT_SQL: Final = text("SET LOCAL transaction_timeout = '5s'")

# ``seconds_left`` is rounded up on database time, so zero or less means that the deadline has passed.
_READ_SQL: Final = text(
    """
    SELECT g.status, g.row_version, t.status AS tenant_status,
           CAST(ceil(extract(epoch FROM g.deadline - now())) AS bigint) AS seconds_left
      FROM goals g JOIN tenants t ON t.id = g.tenant_id
     WHERE g.tenant_id = :tenant_id AND g.id = :goal_id
    """
)
_OPERATION_SQL: Final = text(
    """
    INSERT INTO goal_operations (tenant_id, goal_id, operation_key, result_digest)
    VALUES (:tenant_id, :goal_id, :operation_key, :result_digest)
    ON CONFLICT DO NOTHING
    """
)
_CAUSE_SQL: Final = text(
    """
    SELECT id, correlation_id, now() AS db_now FROM domain_events
     WHERE tenant_id = :tenant_id AND aggregate_type = 'goal' AND aggregate_id = :goal_id
       AND aggregate_version = :row_version
    """
)
_NOW_SQL: Final = text("SELECT now()")
# After ``settle``, which holds the goal's lock. The tenant is not locked: that would be against the order of the locks.
_STATE_SQL: Final = text("SELECT status, row_version FROM goals WHERE tenant_id = :tenant_id AND id = :goal_id")
_INSERT_PLAN_SQL: Final = text(
    "INSERT INTO goal_plans (tenant_id, goal_id, plan_no, plan) VALUES (:tenant_id, :goal_id, 1, CAST(:plan AS jsonb))"
)

# The moments at which ``FaultHook.at`` is called: ``<activity>_<moment>``. The last three only if something was changed.
_MOMENTS: Final = ("kill_before_transaction", "hold_before_transaction", "slow", "kill_before_commit", "kill_after_commit")
_NO_EFFECTS: Final = {GoalActivity.READ_GOAL, GoalActivity.CALL_MODEL}
FAULT_POINTS: Final = frozenset(f"{a.value}_{moment}" for a in GoalActivity if a not in _NO_EFFECTS for moment in _MOMENTS)

_UNCHANGED: Final = frozenset(
    {
        _O.GOAL_NOT_FOUND, _O.TENANT_NOT_ACTIVE, _O.HELD, _O.STALE, _O.NOTHING_DUE, _O.READY, _O.CALL_OPEN,
        _O.NOTHING_OPEN, _O.NOT_YET,
    }
)  # fmt: skip
_AT_WORK: Final = frozenset({GoalStatus.PLANNING, GoalStatus.RUNNING})
# The deadline and the end of a budget pause end work and start none, so they pass these over. Any other reason, also one that
# nobody has thought about here, stops them like every effect.
_NO_BAR_TO_AN_END: Final[frozenset[NotAllowedReason]] = frozenset({"held"})


class FaultHook(Protocol):
    """``revenueos_workers.faults.Faults``. Does nothing outside a fault test."""

    def at(self, point: str, subject: UUID | None = None) -> None: ...


class _GoalNow(Protocol):
    """``LockedGoal``, or the row of ``_STATE_SQL`` with its IDs."""

    @property
    def tenant_id(self) -> UUID: ...
    @property
    def goal_id(self) -> UUID: ...
    @property
    def status(self) -> str: ...
    @property
    def row_version(self) -> int: ...


@dataclass(frozen=True)
class _State:
    tenant_id: UUID
    goal_id: UUID
    status: str
    row_version: int


@dataclass(frozen=True)
class _Transition:
    key: str
    event_type: str
    to_status: GoalStatus
    reason: SystemReasonCode
    keeps_state: bool = False  # the state before it is stored, for a later resume


_PLANNING: Final = _Transition(
    "planning", "goal.planning_started", GoalStatus.PLANNING, SystemReasonCode.WORKFLOW_STARTED
)
_FAILED: Final = _Transition("failed", "goal.failed", GoalStatus.FAILED, SystemReasonCode.DEADLINE_PASSED)
_RUNNING: Final = _Transition("plan_accepted", "goal.plan_accepted", GoalStatus.RUNNING, SystemReasonCode.PLAN_ACCEPTED)
_EXPIRED: Final = _Transition(
    "budget_expired", "goal.budget_expired", GoalStatus.CANCELLED, SystemReasonCode.BUDGET_PAUSE_EXPIRED
)


def _blocked(reason: SystemReasonCode) -> _Transition:
    return _Transition("blocked", "goal.blocked", GoalStatus.BLOCKED, reason, keeps_state=True)


def _budget_paused(reason: SystemReasonCode) -> _Transition:
    return _Transition("budget_paused", "goal.budget_paused", GoalStatus.PAUSED_BUDGET, reason, keeps_state=True)


class _RefusedError(Exception):
    """Raised inside the transaction, so that nothing of it is kept, not even the key."""

    def __init__(self, answer: Snapshot) -> None:
        super().__init__("refused")
        self.answer = answer


def _change(conn: Connection, goal: _GoalNow, change: _Transition) -> bool:
    """State and event, in the caller's transaction. ``False``: the goal is not as it was read, so nothing was changed."""
    status = GoalStatus(goal.status)
    if not system_event_allowed_from(change.event_type, status):
        raise ValueError("this transition does not start from the state of the goal")
    if not change_status(
        conn,
        goal.tenant_id,
        goal.goal_id,
        from_status=status.value,
        to_status=change.to_status.value,
        row_version=goal.row_version,
        interrupted_status=status.value if change.keeps_state else None,
    ):
        return False
    ids = {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}
    cause = conn.execute(_CAUSE_SQL, ids | {"row_version": goal.row_version}).one()
    event = EventEnvelopeV1(
        event_id=new_id(),
        event_type=change.event_type,
        event_version=1,
        tenant_id=goal.tenant_id,
        aggregate_type="goal",
        aggregate_id=goal.goal_id,
        aggregate_version=goal.row_version + 1,
        occurred_at_utc=cause.db_now,
        correlation_id=cause.correlation_id,
        causation_id=cause.id,
        actor_type=ActorType.SYSTEM,
        actor_id=GOAL_WORKFLOW_ACTOR_ID,
        trace_id=None,
        payload={
            "goal_id": str(goal.goal_id),
            "from_status": status.value,
            "to_status": change.to_status.value,
            "reason_code": change.reason.value,
        },
    )
    write_event(conn, envelope_row(event))
    return True


def _change_once(conn: Connection, goal: _GoalNow, change: _Transition) -> None:
    """For a goal that this transaction has locked and read: anything else than a change is a defect, and rolls back."""
    if not _operation(conn, goal, f"{change.key}:{goal.row_version}") or not _change(conn, goal, change):
        raise RuntimeError("a locked goal has changed")


def _operation(conn: Connection, goal: _GoalNow | GoalRef, key: str, digest: str | None = None) -> bool:
    """``False``: the key was there already."""
    values = {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id, "operation_key": key, "result_digest": digest}
    return bool(conn.execute(_OPERATION_SQL, values).rowcount == 1)


def _use_up(conn: Connection, goal: LockedGoal, run: Run) -> None:
    """The answer was looked at and is never looked at again. What came of it follows from the answer itself (``runs``)."""
    if not _operation(conn, goal, f"used:{run.phase}:{run.run_no}"):
        raise RuntimeError("an answer cannot be used twice")


def _snapshot(outcome: SnapshotOutcome, row: Any) -> Snapshot:
    return Snapshot(
        outcome=outcome, status=GoalStatus(row.status), row_version=row.row_version, seconds_left=row.seconds_left
    )


def _ids(goal: GoalRef) -> dict[str, Any]:
    return {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}


def _require_own_goal(goal: GoalRef) -> None:
    """A check against mistakes, not an authorization: whoever starts a workflow chooses its ID."""
    if activity.info().workflow_id != goal_workflow_id(goal.tenant_id, goal.goal_id):
        raise ApplicationError(NOT_THIS_GOAL, type=NOT_THIS_GOAL, non_retryable=True)


class GoalActivities:
    """Built once per process. ``engine`` connects as the app role.

    ``release`` comes from ``load_release`` after ``check_prompts``; ``tz`` is REVENUEOS_SPEND_WINDOW_TZ, the same as in the
    API. A zone that cannot be loaded raises here, and the process must not start.
    """

    def __init__(self, engine: Engine, faults: FaultHook, *, release: Release, tz: str) -> None:
        load_spend_window_zone(tz)
        self._engine = engine
        self._faults = faults
        self._release = release
        self._gateway = Gateway(self._release)
        self._tz = tz

    def all(self) -> list[Callable[..., Any]]:
        return [
            self.read_goal, self.start_planning, self.synthetic_step, self.fail_goal, self.reserve_run, self.settle_run,
            self.use_run, self.run_tool, self.expire_budget_pause,
        ]  # fmt: skip

    # -- read ----------------------------------------------------------------------------------------------------------

    @activity.defn(name=GoalActivity.READ_GOAL.value)
    def read_goal(self, goal: GoalRef) -> Snapshot:
        _require_own_goal(goal)
        with tenant_transaction(self._engine, goal.tenant_id) as conn:
            conn.execute(_LIMIT_SQL)
            row = conn.execute(_READ_SQL, _ids(goal)).one_or_none()
        if row is None:
            return Snapshot(outcome=SnapshotOutcome.GOAL_NOT_FOUND)
        active = row.tenant_status == "active"
        return _snapshot(SnapshotOutcome.READ if active else SnapshotOutcome.TENANT_NOT_ACTIVE, row)

    # -- transitions that the workflow asks for, with the version it has read --------------------------------------------

    @activity.defn(name=GoalActivity.START_PLANNING.value)
    def start_planning(self, goal: GoalTransitionInput) -> Snapshot:
        return self._transition(GoalActivity.START_PLANNING, goal, _PLANNING, lambda _conn, _goal: True)

    @activity.defn(name=GoalActivity.FAIL_GOAL.value)
    def fail_goal(self, goal: GoalTransitionInput) -> Snapshot:
        """Only the deadline fails a goal, on database time (D-56, D-65). A held goal too."""
        return self._transition(
            GoalActivity.FAIL_GOAL, goal, _FAILED, lambda _conn, now: now.seconds_left <= 0, despite=_NO_BAR_TO_AN_END
        )

    @activity.defn(name=GoalActivity.EXPIRE_BUDGET_PAUSE.value)
    def expire_budget_pause(self, goal: GoalTransitionInput) -> Snapshot:
        """The automatic cancel after 7 x 24 h on database time. A held goal too: this ends work, it does not start any."""

        def due(conn: Connection, now: LockedGoal) -> bool:
            if now.status != GoalStatus.PAUSED_BUDGET or now.status_entered_at is None:
                return False
            return decide_paused_budget_exit(
                now.interrupted_status,
                GoalStatus.CANCELLED,
                actor_type="system",
                entered_at=now.status_entered_at,
                db_now=conn.execute(_NOW_SQL).scalar_one(),
            ).allowed

        return self._transition(GoalActivity.EXPIRE_BUDGET_PAUSE, goal, _EXPIRED, due, despite=_NO_BAR_TO_AN_END)

    @activity.defn(name=GoalActivity.SYNTHETIC_STEP.value)
    def synthetic_step(self, goal: SyntheticStepInput) -> Snapshot:
        """From S03. New workflow code does not ask for it; a run that was open when S04 came may still do so once."""
        digest = hashlib.sha256(f"{goal.goal_id}:{goal.step}".encode()).hexdigest()

        def step(_conn: Connection, now: LockedGoal) -> Snapshot:
            if now.status != GoalStatus.PLANNING:
                raise _RefusedError(_snapshot(SnapshotOutcome.STALE, now))
            return _snapshot(SnapshotOutcome.APPLIED, now)

        return self._effect(GoalActivity.SYNTHETIC_STEP, goal, f"step:{goal.step}", digest, step)

    def _transition(
        self,
        name: GoalActivity,
        goal: GoalTransitionInput,
        change: _Transition,
        due: Callable[[Connection, LockedGoal], bool],
        *,
        despite: frozenset[NotAllowedReason] = frozenset(),
    ) -> Snapshot:
        def apply(conn: Connection, now: LockedGoal) -> Snapshot:
            if (
                now.row_version != goal.row_version
                or not system_event_allowed_from(change.event_type, GoalStatus(now.status))
                or not due(conn, now)
                or not _change(conn, now, change)  # never a second try with a newer version
            ):
                raise _RefusedError(_snapshot(SnapshotOutcome.STALE, now))
            return Snapshot(
                outcome=SnapshotOutcome.APPLIED,
                status=change.to_status,
                row_version=now.row_version + 1,
                seconds_left=now.seconds_left,
            )

        return self._effect(name, goal, f"{change.key}:{goal.row_version}", None, apply, despite=despite)

    def _effect(
        self,
        name: GoalActivity,
        goal: GoalRef,
        operation_key: str,
        digest: str | None,
        apply: Callable[[Connection, LockedGoal], Snapshot],
        *,
        despite: frozenset[NotAllowedReason] = frozenset(),
    ) -> Snapshot:
        """The transaction of S03 design section 4.2, with the locks of S04 design section 9.3."""
        try:
            with self._transaction(name, goal) as (conn, before_commit):
                locked = lock_goal_for_effect(conn, goal.tenant_id, goal.goal_id)
                now = locked.goal if isinstance(locked, NotAllowed) else locked
                if now is None:  # unknown, or another tenant's: the same answer (A-01)
                    raise _RefusedError(Snapshot(outcome=SnapshotOutcome.GOAL_NOT_FOUND))
                if not _operation(conn, goal, operation_key, digest):
                    raise _RefusedError(_snapshot(SnapshotOutcome.REPEATED, now))
                if isinstance(locked, NotAllowed) and locked.reason not in despite:
                    _report_unknown(locked, goal)
                    raise _RefusedError(_snapshot(SnapshotOutcome(locked.outcome), now))
                answer = apply(conn, now)
                before_commit()
        except _RefusedError as refused:
            return refused.answer
        return answer

    @contextmanager
    def _transaction(self, name: GoalActivity, goal: GoalRef) -> Iterator[tuple[Connection, Callable[[], None]]]:
        """One transaction of an effect. The caller calls the second value at its end if it has changed something."""
        _require_own_goal(goal)
        self._faults.at(f"{name.value}_kill_before_transaction", goal.goal_id)
        self._faults.at(f"{name.value}_hold_before_transaction", goal.goal_id)
        changed = False

        def before_commit() -> None:
            nonlocal changed
            changed = True
            self._faults.at(f"{name.value}_slow", goal.goal_id)
            self._faults.at(f"{name.value}_kill_before_commit", goal.goal_id)

        with tenant_transaction(self._engine, goal.tenant_id) as conn:
            conn.execute(_LIMIT_SQL)
            yield conn, before_commit
        if changed:
            self._faults.at(f"{name.value}_kill_after_commit", goal.goal_id)

    # -- a model call and its answer ---------------------------------------------------------------------------------------

    @activity.defn(name=GoalActivity.RESERVE_RUN.value)
    def reserve_run(self, goal: GoalRef) -> RunAnswer:
        """Reserve the money of the call that is due (S04 design section 5.3)."""
        return self._run(GoalActivity.RESERVE_RUN, goal, self._reserve)

    @activity.defn(name=GoalActivity.SETTLE_RUN.value)
    def settle_run(self, goal: GoalRef) -> RunAnswer:
        """Settle the open call, whatever the state of goal and tenant is (section 5.4)."""
        return self._run(GoalActivity.SETTLE_RUN, goal, self._settle)

    @activity.defn(name=GoalActivity.USE_RUN.value)
    def use_run(self, goal: GoalRef) -> RunAnswer:
        """Act on the paid and valid answer that nobody has used: store the plan, end the task, or ask for the tool."""
        return self._run(GoalActivity.USE_RUN, goal, self._use)

    @activity.defn(name=GoalActivity.RUN_TOOL.value)
    def run_tool(self, goal: GoalRef) -> RunAnswer:
        """Run the tool that the gateway has allowed. It decides again (section 7.4)."""
        return self._run(GoalActivity.RUN_TOOL, goal, self._run_tool)

    def _run(
        self, name: GoalActivity, goal: GoalRef, work: Callable[[Connection, GoalRef], RunAnswer | RunOutcome]
    ) -> RunAnswer:
        with self._transaction(name, goal) as (conn, before_commit):
            answer = work(conn, goal)
            if isinstance(answer, RunOutcome):
                answer = RunAnswer(outcome=answer)
            if answer.outcome not in _UNCHANGED:
                before_commit()
        return answer

    def _reserve(self, conn: Connection, ref: GoalRef) -> RunAnswer | RunOutcome:
        goal = _goal_at_work(conn, ref)
        if isinstance(goal, RunOutcome):
            return goal
        due = next_step(goal.status, read_plan(conn, goal), read_runs(conn, goal))
        if due is None:
            return _O.NOTHING_DUE
        if isinstance(due, Ready):
            return _O.READY
        if isinstance(due, SystemReasonCode):
            return _block(conn, goal, due)
        if isinstance(due, Run):  # no second reservation, and no money is looked at
            return _O.CALL_OPEN if due.claimed else _reserved(due.phase, due.run_no)

        booked = reserve(
            conn, goal, due.phase, MODEL_CALL_ESTIMATE_MINOR, contract=self._contract(goal, due), tz=self._tz
        )
        match booked:
            case Reserved():
                return _reserved(booked.phase, booked.run_no)
            case Refused():
                _report("a money limit is reached", ref, phase=due.phase, limit_kind=booked.limit_kind)
                return _pause_for_budget(conn, goal)
            case CallsUsedUp():
                return _block(conn, goal, SystemReasonCode.MODEL_NOT_AVAILABLE)
            case Existing():
                raise RuntimeError("a run appeared under the lock of its goal")

    def _contract(self, goal: LockedGoal, step: Step) -> RunContract:
        agent = self._release.agents[step.agent]
        return RunContract(
            agent=agent.name,
            agent_version=agent.version,
            model_id=agent.model_id,
            prompt_revision=agent.prompt_revision,
            release_hash=self._release.sha256,
            rights=run_rights(self._release, agent.name, step.tools, goal.requested_roles),
        )

    def _settle(self, conn: Connection, ref: GoalRef) -> RunAnswer | RunOutcome:
        try:
            settled = settle(conn, ref)
        except GoalNotFoundError:
            return _O.GOAL_NOT_FOUND
        match settled:
            case NothingOpen():
                return _O.NOTHING_OPEN
            case NotYet():
                return RunAnswer(outcome=_O.NOT_YET, seconds=settled.seconds)
            case Settlement():
                outcome = RunOutcome(settled.outcome.value)
                _report(
                    "a model call is settled", ref, phase=settled.phase, run_no=settled.run_no, outcome=outcome,
                    charged_minor=settled.charged_minor,
                )  # fmt: skip
                if outcome is _O.OVERRUN:
                    now = _State(ref.tenant_id, ref.goal_id, *conn.execute(_STATE_SQL, _ids(ref)).one())
                    if now.status in _AT_WORK:
                        _change_once(conn, now, _budget_paused(SystemReasonCode.COST_OVERRUN))
                return outcome

    def _use(self, conn: Connection, ref: GoalRef) -> RunOutcome:
        goal = _goal_at_work(conn, ref)
        if isinstance(goal, RunOutcome):
            return goal
        plan = read_plan(conn, goal)
        due = next_step(goal.status, plan, read_runs(conn, goal))
        if not isinstance(due, Ready):
            return _O.NOTHING_DUE
        if due.run.phase == PLAN_PHASE:
            return self._use_plan(conn, ref, goal, due.run)
        return self._use_step(conn, ref, goal, due.run, plan)

    def _use_plan(self, conn: Connection, ref: GoalRef, goal: LockedGoal, run: Run) -> RunOutcome:
        """The second validation is the authority (section 3.3): the agent process may have lied about the first."""
        answer = _read(run, read_plan_answer)
        if isinstance(answer, NeedsClarificationV1 | CannotPlanV1):
            _use_up(conn, goal, run)
            asks = isinstance(answer, NeedsClarificationV1)
            return _block(
                conn, goal, SystemReasonCode.CLARIFICATION_NEEDED if asks else SystemReasonCode.PLAN_NOT_USABLE
            )
        if not isinstance(answer, PlanV1):
            _use_up(conn, goal, run)
            return _O.REFUSED
        reviewed = self._gateway.review_plan(conn, ref)
        if reviewed.outcome is not _O.READY:
            return reviewed.outcome  # refused: its record uses the answer up
        cost = plan_budget_minor(answer)
        # Here only the time can refuse it. The money comes last, because a plan with another fault is no use, whatever it costs.
        if check_plan_limits(answer, remaining_minor=cost, seconds_left=goal.seconds_left) is not None:
            _use_up(conn, goal, run)
            return _O.REFUSED
        # The month stays locked from here to the commit, so nothing slow and no other lock may follow.
        short = check_budget(conn, goal, cost, tz=self._tz)
        if short is not None:  # the answer is not used up: after a resume it is looked at again, without a new call (section 5.5)
            _report("a plan costs more than is left", ref, phase=run.phase, run_no=run.run_no, limit_kind=short.limit_kind)
            return _pause_for_budget(conn, goal)
        _use_up(conn, goal, run)
        conn.execute(_INSERT_PLAN_SQL, _ids(ref) | {"plan": answer.model_dump_json()})
        _change_once(conn, goal, _RUNNING)
        return _O.USED

    def _use_step(
        self, conn: Connection, ref: GoalRef, goal: LockedGoal, run: Run, plan: PlanV1 | None
    ) -> RunOutcome:
        if run.answer is not None and asks_for_tool(run.answer):
            decided = self._gateway.request_tool(conn, ref)
            if decided.outcome is not _O.TOOL_DENIED:
                return decided.outcome
            # A refusal is on record and uses the answer up. The last call of a task has to end it (section 8).
            counted = decided.reason not in UNCOUNTED_REASONS
            return _block_task(conn, goal) if counted and _is_last_call(plan, run) else _O.REFUSED
        answer = _read(run, read_step_answer)
        _use_up(conn, goal, run)
        if not isinstance(answer, FinishV1):
            return _O.REFUSED
        return _block_task(conn, goal) if answer.result is FinishResult.CANNOT_DO else _O.USED

    def _run_tool(self, conn: Connection, ref: GoalRef) -> RunOutcome:
        locked = lock_goal_for_effect(conn, ref.tenant_id, ref.goal_id)
        goal = locked.goal if isinstance(locked, NotAllowed) else locked
        if goal is None:
            return _O.GOAL_NOT_FOUND
        run = next(iter(reversed(read_runs(conn, goal))), None)
        if run is None or not run.tool_allowed or run.state is RunState.OPEN:
            now = _goal_at_work(conn, ref)
            return now if isinstance(now, RunOutcome) else _O.NOTHING_DUE
        if isinstance(locked, NotAllowed):
            _report_unknown(locked, ref)
        # The gateway also records why an allowed tool does not run any more, so it is asked in every state of the goal.
        try:
            with conn.begin_nested():
                return self._gateway.run_tool(conn, ref).outcome
        except ToolFailed:  # nothing of the gateway is kept; without a record the step would be tried for ever
            _report("a tool failed", ref, phase=run.phase, run_no=run.run_no, level=logging.ERROR)
            _use_up(conn, goal, run)
            return _O.TOOL_DENIED


# ---- parts of the four activities above --------------------------------------------------------------------------------


def _goal_at_work(conn: Connection, ref: GoalRef) -> LockedGoal | RunOutcome:
    """Locks, and steps 2 to 5 of section 5.3."""
    goal = lock_goal_for_effect(conn, ref.tenant_id, ref.goal_id)
    if isinstance(goal, NotAllowed):
        _report_unknown(goal, ref)
        return RunOutcome(goal.outcome)
    return goal if goal.status in _AT_WORK and goal.seconds_left > 0 else _O.STALE


def _reserved(phase: str, run_no: int) -> RunAnswer:
    return RunAnswer(outcome=_O.RESERVED, phase=phase, run_no=run_no)


def _block(conn: Connection, goal: LockedGoal, reason: SystemReasonCode) -> RunOutcome:
    _change_once(conn, goal, _blocked(reason))
    return _O.BLOCKED


def _pause_for_budget(conn: Connection, goal: LockedGoal) -> RunOutcome:
    _change_once(conn, goal, _budget_paused(SystemReasonCode.BUDGET_NOT_AVAILABLE))
    return _O.PAUSED_BUDGET


def _block_task(conn: Connection, goal: LockedGoal) -> RunOutcome:
    return _block(conn, goal, SystemReasonCode.TASK_NOT_DONE)


def _read[A](run: Run, reader: Callable[[bytes], A]) -> A | None:
    raw = None if run.answer is None else canonical(run.answer)
    return None if raw is None else reader(raw)


def _is_last_call(plan: PlanV1 | None, run: Run) -> bool:
    phase = parse_phase(run.phase)
    task = next((t for t in plan.tasks if phase is not None and t.no == phase.task_no), None) if plan else None
    return phase is not None and task is not None and phase.call_no >= task.max_calls


def _report_unknown(refusal: NotAllowed, goal: GoalRef) -> None:
    """The answer says only ``held`` then, so the real reason has to be in the log."""
    if refusal.outcome != refusal.reason:
        _report("no effect, for a reason without an outcome of its own", goal, level=logging.WARNING, reason_code=refusal.reason)


def _report(message: str, goal: GoalRef, *, level: int = logging.INFO, **fields: str | int) -> None:
    """Fixed words, IDs, codes and numbers. Amounts stay in our own log: they are never in an event or in Temporal."""
    ids = {"tenant_id": str(goal.tenant_id), "goal_id": str(goal.goal_id)}
    _log.log(level, message, extra={"event": activity.info().activity_type, **ids, **fields})
