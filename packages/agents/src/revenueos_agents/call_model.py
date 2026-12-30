"""The activity ``call_model``: claim a reserved run, ask the model, store the result (S04 design sections 5.4 and 9.1).

The claim is one inserted row. It is the permission to call, and it works once. **Any error there means: no call.** The
transaction is closed before the adapter starts. While it works, this module asks the database every 5 s whether goal,
tenant, deadline and end time still allow the call; an answer that does not come counts as no.

**Only the database stops a call** (OD-21). A cancellation from Temporal (terminate, reset, late heartbeat) does not: the
call is paid for, and its answer still counts. The one exception is an orderly stop of our own process.

Nothing that a customer, a model or an adapter wrote leaves this module, except into ``model_calls.answer``, and there only
a valid answer. A log line has fixed words, IDs, codes and the class of an error; an error that is raised has a fixed text
and no cause; the answer to Temporal is one word, and a heartbeat is empty.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final, Protocol
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from temporalio import activity
from temporalio.exceptions import ApplicationError

from revenueos_contracts import (
    HEARTBEAT_SECONDS,
    MAX_OUTPUT_TOKENS,
    MAX_SAFE_INTEGER,
    MODEL_CALL_SECONDS,
    NOT_THIS_GOAL,
    AnswerRefusalCode,
    AnswerRefused,
    CallFailureCode,
    GoalActivity,
    ModelCallInput,
    ModelCallOutcome,
    PlanV1,
    RunAnswer,
    RunOutcome,
    goal_workflow_id,
    parse_phase,
    read_plan_answer,
    read_step_answer,
    task_phase,
)
from revenueos_persistence import tenant_transaction

from .context import ContextTooLargeError, GoalFacts, ToolResult, director_data, specialist_data
from .port import ModelAgentAdapter, ModelAnswer, ModelRequest
from .prompts import PROMPTS

__all__ = ["CALL_FAULT_POINTS", "RESULT_NOT_STORED", "CallModel", "FaultHook"]

_log = logging.getLogger(__name__)

# Type and text of the one error of this activity besides ``NOT_THIS_GOAL``. The run is then settled as ``unknown``.
RESULT_NOT_STORED: Final = "result_not_stored"

DB_SECONDS: Final = 5  # one transaction; also how long this process waits for it
ADAPTER_STOP_SECONDS: Final = 2  # how long a cancelled adapter may take to end

# The moments of design section 5.6. ``FaultHook.at`` is called at each one.
_BEFORE_CLAIM: Final = "call_model_kill_before_claim"
_AFTER_CLAIM: Final = "call_model_kill_after_claim"
_AFTER_ANSWER: Final = "call_model_kill_after_answer"
_AFTER_STORE: Final = "call_model_kill_after_store"
CALL_FAULT_POINTS: Final = frozenset({_BEFORE_CLAIM, _AFTER_CLAIM, _AFTER_ANSWER, _AFTER_STORE})

_LIMIT_SQL: Final = text(f"SET LOCAL transaction_timeout = '{DB_SECONDS}s'")
_CLAIM_SQL: Final = text(
    """
    INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by)
    VALUES (:tenant_id, :goal_id, :phase, :run_no, 'agent')
    """
)
# The run, its goal and its tenant. A plan is made for a goal in ``planning``, a task is done for one in ``running``.
_RUN_SQL: Final = text(
    """
    SELECT t.status = 'active'
           AND g.status = CASE WHEN r.phase = 'plan' THEN 'planning' ELSE 'running' END
           AND g.deadline > clock_timestamp()
           AND r.expires_at > clock_timestamp() AS allowed,
           r.agent, r.model_id, r.prompt_revision, g.goal_type, g.goal_spec, g.original_intent,
           CAST(floor(extract(epoch FROM g.deadline - clock_timestamp()) / 86400) AS integer) AS days_left
      FROM agent_runs r
      JOIN goals g ON g.tenant_id = r.tenant_id AND g.id = r.goal_id
      JOIN tenants t ON t.id = r.tenant_id
     WHERE r.tenant_id = :tenant_id AND r.goal_id = :goal_id AND r.phase = :phase AND r.run_no = :run_no
    """
)
_PLAN_SQL: Final = text(
    "SELECT plan FROM goal_plans WHERE tenant_id = :tenant_id AND goal_id = :goal_id ORDER BY plan_no DESC LIMIT 1"
)
_TOOLS_SQL: Final = text(
    """
    SELECT tool, arguments, result FROM tool_calls
     WHERE tenant_id = :tenant_id AND goal_id = :goal_id AND phase = ANY(:phases)
     ORDER BY phase COLLATE "C", run_no
    """
)
_STORE_SQL: Final = text(
    """
    UPDATE model_calls
       SET finished_at = clock_timestamp(), outcome = :outcome, refusal_code = :refusal_code,
           tokens_in = :tokens_in, tokens_out = :tokens_out, answer = CAST(:answer AS jsonb)
     WHERE tenant_id = :tenant_id AND goal_id = :goal_id AND phase = :phase AND run_no = :run_no
       AND claimed_by = 'agent' AND finished_at IS NULL
    """
)


class FaultHook(Protocol):
    """``revenueos_workers.faults.Faults``. Does nothing outside a fault test."""

    def at(self, point: str, subject: UUID | None = None) -> None: ...


class _NoFaults:
    def at(self, point: str, subject: UUID | None = None) -> None:
        pass


class _RunRefusedError(Exception):
    """This process cannot make this call: a prompt or model it does not have, or a run that does not fit its plan."""


class _NotStoredError(Exception):
    """The database did not take the result: the run is settled already, or it is too late."""


@dataclass(frozen=True, slots=True)
class _Result:
    outcome: ModelCallOutcome
    code: AnswerRefusalCode | CallFailureCode | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    answer: str | None = field(default=None, repr=False)  # valid, and written again by our own code


def _count(value: object) -> int | None:
    """A whole number from 0 that the column can hold. Anything else is a missing count: the full estimate is charged."""
    return value if type(value) is int and 0 <= value <= MAX_SAFE_INTEGER else None


def _read(phase: str, answer: object) -> _Result:
    if not isinstance(answer, ModelAnswer):
        return _Result(ModelCallOutcome.INVALID, CallFailureCode.MODEL_ERROR)
    tokens_in, tokens_out = _count(answer.tokens_in), _count(answer.tokens_out)
    value = read_plan_answer(answer.output) if parse_phase(phase) is None else read_step_answer(answer.output)
    if isinstance(value, AnswerRefused):
        return _Result(ModelCallOutcome.INVALID, value.code, tokens_in, tokens_out)
    return _Result(ModelCallOutcome.VALID, None, tokens_in, tokens_out, value.model_dump_json())


def _key(call: ModelCallInput) -> dict[str, Any]:
    return {"tenant_id": call.tenant_id, "goal_id": call.goal_id, "phase": call.phase, "run_no": call.run_no}


def _store(conn: Connection, call: ModelCallInput, result: _Result) -> None:
    row = {
        "outcome": result.outcome.value,
        "refusal_code": None if result.code is None else result.code.value,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "answer": result.answer,
    }
    if conn.execute(_STORE_SQL, _key(call) | row).rowcount != 1:
        raise _NotStoredError


def _build_data(conn: Connection, call: ModelCallInput, run: Any) -> str:
    goal = GoalFacts(run.goal_type, run.goal_spec, run.original_intent, run.days_left)
    phase = parse_phase(call.phase)
    if phase is None:
        return director_data(goal)
    stored = conn.execute(_PLAN_SQL, _key(call)).scalar_one()
    plan = read_plan_answer(json.dumps(stored).encode("utf-8"))
    if not isinstance(plan, PlanV1) or phase.task_no > len(plan.tasks):
        raise _RunRefusedError
    task = plan.tasks[phase.task_no - 1]
    if task.agent != run.agent:
        raise _RunRefusedError
    earlier = [task_phase(phase.task_no, call_no) for call_no in range(1, phase.call_no)]
    rows = conn.execute(_TOOLS_SQL, _key(call) | {"phases": earlier}).all()
    return specialist_data(goal, task, [ToolResult(r.tool, r.arguments, r.result) for r in rows])


def _forget(task: asyncio.Task[Any]) -> None:
    """Take the error of a task that nobody waits for. Otherwise asyncio logs it, with the text of the adapter."""
    if not task.cancelled():
        task.exception()


class CallModel:
    """Built once per process. ``engine`` connects as ``revenueos_agent``.

    The two times can only be made shorter; the agent worker does so only in profile ``test``.
    """

    def __init__(
        self,
        engine: Engine,
        adapter: ModelAgentAdapter,
        *,
        faults: FaultHook | None = None,
        heartbeat_seconds: float = HEARTBEAT_SECONDS,
        call_seconds: float = MODEL_CALL_SECONDS,
    ) -> None:
        if not 0 < heartbeat_seconds <= HEARTBEAT_SECONDS or not 0 < call_seconds <= MODEL_CALL_SECONDS:
            raise ValueError("the times of a model call can only be shortened")
        self._engine = engine
        self._adapter = adapter
        self._faults: FaultHook = faults or _NoFaults()
        self._heartbeat_seconds = heartbeat_seconds
        self._call_seconds = call_seconds

    @activity.defn(name=GoalActivity.CALL_MODEL.value)
    async def call_model(self, call: ModelCallInput) -> RunAnswer:
        # A check against mistakes, as in every activity of the goal: whoever starts a workflow chooses its ID.
        if activity.info().workflow_id != goal_workflow_id(call.tenant_id, call.goal_id):
            raise ApplicationError(NOT_THIS_GOAL, type=NOT_THIS_GOAL, non_retryable=True)
        # The work is a task of its own, so that a cancellation from Temporal reaches only the wait for it (OD-21).
        work = asyncio.create_task(self._work(call))
        while not work.done():
            try:
                await asyncio.wait({work})
            except asyncio.CancelledError:
                if (waiting := asyncio.current_task()) is not None:
                    waiting.uncancel()
        if work.cancelled():  # not by Temporal: the event loop of this process is closing
            raise asyncio.CancelledError
        error = work.exception()
        if error is not None:
            _report(logging.ERROR, "the result of a model call is not stored", call, error=error)
            raise ApplicationError(RESULT_NOT_STORED, type=RESULT_NOT_STORED, non_retryable=True)
        return RunAnswer(outcome=work.result())

    async def _work(self, call: ModelCallInput) -> RunOutcome:
        activity.heartbeat()
        if activity.is_worker_shutdown():
            return RunOutcome.NOT_CLAIMED
        self._faults.at(_BEFORE_CLAIM, call.goal_id)
        try:
            claimed = await self._in_database(call, lambda conn: self._claim(conn, call))
        except Exception as error:  # whatever it was: no call
            _report(logging.WARNING, "a run was not claimed", call, outcome=RunOutcome.NOT_CLAIMED, error=error)
            return RunOutcome.NOT_CLAIMED
        self._faults.at(_AFTER_CLAIM, call.goal_id)
        if isinstance(claimed, _Result):
            result = claimed
        else:
            result = await self._ask(call, claimed)
            self._faults.at(_AFTER_ANSWER, call.goal_id)
            activity.heartbeat()
            await self._in_database(call, lambda conn: _store(conn, call, result))
            self._faults.at(_AFTER_STORE, call.goal_id)
        refused = isinstance(result.code, AnswerRefusalCode)
        _report(
            logging.INFO if result.code is None else logging.WARNING,
            "the answer of a model was refused" if refused else "a model call has ended",
            call,
            outcome=result.outcome,
            finding="model_answer_refused" if refused else None,
            reason_code=result.code,
        )
        return RunOutcome(result.outcome.value)

    def _claim(self, conn: Connection, call: ModelCallInput) -> ModelRequest | _Result:
        """One transaction. An error takes the claim back, so the run stays as it was."""
        conn.execute(_CLAIM_SQL, _key(call))  # a second claim raises (security review: no ON CONFLICT here)
        run = conn.execute(_RUN_SQL, _key(call)).one()
        prompt = PROMPTS[run.agent]
        if run.prompt_revision != prompt.revision or run.model_id != self._adapter.model_id:
            raise _RunRefusedError
        # Nothing is sent in these two cases, so there are no tokens.
        ended = _Result(ModelCallOutcome.STOPPED, tokens_in=0, tokens_out=0)
        if run.allowed is True:
            try:
                return ModelRequest(
                    agent=run.agent,
                    model_id=run.model_id,
                    prompt_revision=run.prompt_revision,
                    instructions=prompt.text,
                    data=_build_data(conn, call, run),
                    max_output_tokens=MAX_OUTPUT_TOKENS,
                    time_limit_s=self._call_seconds,
                )
            except ContextTooLargeError:
                ended = _Result(ModelCallOutcome.INVALID, CallFailureCode.CONTEXT_TOO_LARGE, tokens_in=0, tokens_out=0)
        _store(conn, call, ended)
        return ended

    async def _ask(self, call: ModelCallInput, request: ModelRequest) -> _Result:
        """The adapter against our own timer, the database, and a stop of this process. An answer that is there counts."""

        async def ask() -> ModelAnswer:
            return await self._adapter.run(request)

        model = asyncio.create_task(ask())
        not_allowed = asyncio.create_task(self._until_not_allowed(call))
        stopping = asyncio.create_task(activity.wait_for_worker_shutdown())
        tasks: set[asyncio.Task[Any]] = {model, not_allowed, stopping}
        try:
            await asyncio.wait(tasks, timeout=self._call_seconds, return_when=asyncio.FIRST_COMPLETED)
            if model.done():
                if model.cancelled() or model.exception() is not None:
                    return _Result(ModelCallOutcome.INVALID, CallFailureCode.MODEL_ERROR)
                return _read(call.phase, model.result())
            if not_allowed.done() or stopping.done():
                return _Result(ModelCallOutcome.STOPPED)
            return _Result(ModelCallOutcome.INVALID, CallFailureCode.MODEL_TIMEOUT)
        finally:
            for task in tasks:
                task.add_done_callback(_forget)
                task.cancel()
            if not model.done():
                await asyncio.wait({model}, timeout=ADAPTER_STOP_SECONDS)  # after that we go on without it

    async def _until_not_allowed(self, call: ModelCallInput) -> None:
        while True:
            await asyncio.sleep(self._heartbeat_seconds)
            activity.heartbeat()
            try:
                run = await self._in_database(call, lambda conn: conn.execute(_RUN_SQL, _key(call)).one_or_none())
            except Exception as error:  # cannot be asked: counts as no
                _report(logging.WARNING, "the database cannot be asked during a model call", call, error=error)
                return
            if run is None or run.allowed is not True:
                return

    async def _in_database[T](self, call: ModelCallInput, work: Callable[[Connection], T]) -> T:
        """One short transaction in a thread, under the tenant. After ``DB_SECONDS`` this process does not wait for it."""

        def transaction() -> T:
            with tenant_transaction(self._engine, call.tenant_id) as conn:
                conn.execute(_LIMIT_SQL)
                return work(conn)

        return await asyncio.wait_for(asyncio.to_thread(transaction), DB_SECONDS)


def _report(
    level: int,
    message: str,
    call: ModelCallInput,
    *,
    outcome: str | None = None,
    finding: str | None = None,
    reason_code: str | None = None,
    error: BaseException | None = None,
) -> None:
    """Never the text of ``error``: a driver repeats values in it, and an adapter may repeat the prompt."""
    fields = {
        "event": GoalActivity.CALL_MODEL.value,
        "tenant_id": str(call.tenant_id),
        "goal_id": str(call.goal_id),
        "phase": call.phase,
        "run_no": call.run_no,
        "outcome": None if outcome is None else str(outcome),
        "finding": finding,
        "reason_code": None if reason_code is None else str(reason_code),
        "exc_type": None if error is None else type(error).__name__,
        "sqlstate": getattr(getattr(error, "orig", None), "sqlstate", None),
    }
    _log.log(level, message, extra=fields)
