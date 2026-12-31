"""The tool gateway: the only way from an answer of a model to a tool (S04_PLANNER_DESIGN.md §7.2 to §7.4).

* **The caller names only the goal.** Which run asks, for which tool and with which arguments, is read from the database.
* **Two decisions.** ``request_tool`` records the first one. ``run_tool`` decides again under the locks of §9.3, records
  that, and only then reads. A run is good for one ``run_tool``: whatever it decided, the run is spent.
* **The caller owns the transaction**, as the app role in the tenant's context (``tenant_transaction``). The locks stay until
  it ends. So a pause or a suspension that was committed first is seen, and a later one waits. If the transaction fails,
  neither the record nor the result exists.
* The gateway changes no goal. The caller acts on the answer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Final

from revenueos_contracts import (
    MAX_TOOL_RESULT_BYTES,
    PLAN_PHASE,
    AnswerRefused,
    ClaimedBy,
    GoalRef,
    ModelCallOutcome,
    PlanV1,
    PolicyDecision,
    PolicyPhase,
    PolicyReasonCode,
    RunOutcome,
    SettlementOutcome,
    ToolName,
    jcs_canonicalize,
    parse_json_strict,
    read_plan_answer,
    read_step_answer,
)
from revenueos_persistence.effect_guard import LockedGoal, NotAllowed, lock_goal_for_effect
from sqlalchemy import Connection, Row, text

from .decision import Decision, Facts, RunFacts, decide, decide_plan
from .release import Release
from .tools import ToolFailed, goal_summary, synthetic_accounts

__all__ = ["Gateway", "GatewayAnswer"]

_O = RunOutcome
_NOT_ALLOWED: Final = {"goal_not_found": _O.GOAL_NOT_FOUND, "tenant_not_active": _O.TENANT_NOT_ACTIVE, "held": _O.HELD}

# The latest run of the goal in the order of the work: the plan, then task, call and attempt. No clock decides.
_LATEST_RUN_SQL: Final = text(
    """
    SELECT r.phase, r.run_no, r.agent, r.agent_version, r.model_id, r.prompt_revision, r.release_hash, r.expires_at,
           s.outcome AS settled, c.claimed_by, c.outcome AS call_outcome, CAST(c.answer AS text) AS answer
      FROM agent_runs r
      LEFT JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no)
      LEFT JOIN model_calls c USING (tenant_id, goal_id, phase, run_no)
     WHERE r.tenant_id = :tenant_id AND r.goal_id = :goal_id
     ORDER BY CAST(nullif(split_part(r.phase, ':', 2), '') AS integer) DESC NULLS LAST,
              CAST(nullif(split_part(r.phase, ':', 3), '') AS integer) DESC NULLS LAST, r.run_no DESC
     LIMIT 1
    """
)
_PLAN_SQL: Final = text(
    """
    SELECT CAST(plan AS text) FROM goal_plans WHERE tenant_id = :tenant_id AND goal_id = :goal_id ORDER BY plan_no DESC LIMIT 1
    """
)
_GOAL_SPEC_SQL: Final = text("SELECT goal_spec FROM goals WHERE tenant_id = :tenant_id AND id = :goal_id")
_RECORDS_SQL: Final = text(
    """
    SELECT decision_phase, decision, reason, tool, arguments_hash FROM policy_decisions
     WHERE tenant_id = :tenant_id AND goal_id = :goal_id AND phase = :phase AND run_no = :run_no
    """
)
_RECORD_SQL: Final = text(
    """
    INSERT INTO policy_decisions (tenant_id, goal_id, phase, run_no, decision_phase, decision, reason, tool, tier, actor_id,
                                  on_behalf_of, policy_version, arguments_hash)
    VALUES (:tenant_id, :goal_id, :phase, :run_no, :decision_phase, :decision, :reason, :tool, :tier, :actor_id,
            :on_behalf_of, :policy_version, :arguments_hash)
    """
)
_TOOL_CALL_SQL: Final = text(
    """
    INSERT INTO tool_calls (tenant_id, goal_id, phase, run_no, tool, arguments, result)
    VALUES (:tenant_id, :goal_id, :phase, :run_no, :tool, CAST(:arguments AS jsonb), CAST(:result AS jsonb))
    """
)


@dataclass(frozen=True, slots=True)
class GatewayAnswer:
    """``reason`` is set for a refusal that is on record; ``phase`` and ``run_no`` if a run was found."""

    outcome: RunOutcome
    reason: PolicyReasonCode | None = None
    phase: str | None = None
    run_no: int | None = None


class Gateway:
    def __init__(self, release: Release) -> None:
        self._release = release

    def request_tool(self, conn: Connection, ref: GoalRef) -> GatewayAnswer:
        """The first decision about the tool request of the latest run: ``tool_due``, or ``tool_denied`` with a reason.

        A goal that is not running gets no record, so the request can still be used if the goal goes on in time.
        """
        goal = lock_goal_for_effect(conn, ref.tenant_id, ref.goal_id)
        if isinstance(goal, NotAllowed):
            return GatewayAnswer(_NOT_ALLOWED[goal.reason])
        if goal.status != "running" or goal.seconds_left <= 0:
            return GatewayAnswer(_O.STALE)
        run = _latest_answer(conn, goal)
        asked = None if run is None else _asked(run.answer)
        if run is None or asked is None or run.phase == PLAN_PHASE:
            return GatewayAnswer(_O.NOTHING_DUE)
        record = _records(conn, goal, run).get(PolicyPhase.REQUEST)
        if record is None:
            made = decide(self._release, _facts(goal, None, run, _plan_in_force(conn, goal), *asked))
            self._write(conn, goal, run, PolicyPhase.REQUEST, made)
            decision, reason = made.decision, made.reason
        else:
            decision, reason = _stored(record)
        return _answer(_O.TOOL_DUE if decision is PolicyDecision.ALLOW else _O.TOOL_DENIED, run, reason)

    def run_tool(self, conn: Connection, ref: GoalRef) -> GatewayAnswer:
        """The second decision, and if it is yes the read and its result, all in this transaction.

        Only for a request that was allowed. A repeated call gives the stored outcome and does nothing. ``ToolFailed`` and a
        lock that does not come are raised: then the caller's transaction ends, and nothing is recorded.
        """
        locked = lock_goal_for_effect(conn, ref.tenant_id, ref.goal_id)
        refusal = locked if isinstance(locked, NotAllowed) else None
        goal = locked.goal if isinstance(locked, NotAllowed) else locked
        if goal is None:
            return GatewayAnswer(_O.GOAL_NOT_FOUND)
        run = _latest_answer(conn, goal)
        asked = None if run is None else _asked(run.answer)
        if run is None or asked is None:
            return GatewayAnswer(_O.NOTHING_DUE)
        records = _records(conn, goal, run)
        request, done = records.get(PolicyPhase.REQUEST), records.get(PolicyPhase.PRE_DISPATCH)
        if request is None or request.decision != PolicyDecision.ALLOW:
            return GatewayAnswer(_O.NOTHING_DUE)
        if done is not None:
            decision, reason = _stored(done)
            return _answer(_O.TOOL_DONE if decision is PolicyDecision.ALLOW else _O.TOOL_DENIED, run, reason)

        made = decide(self._release, _facts(goal, refusal, run, _plan_in_force(conn, goal), *asked))
        if made.decision is PolicyDecision.ALLOW and (made.tool, made.arguments_hash) != (request.tool, request.arguments_hash):
            # Not what was allowed first. No role can change an answer, so this is a defect: no.
            made = Decision(PolicyDecision.DENY, PolicyReasonCode.RUN_NOT_VALID, made.tool, made.tier, made.arguments_hash)
        self._write(conn, goal, run, PolicyPhase.PRE_DISPATCH, made)
        if made.decision is PolicyDecision.DENY:
            outcome = _O.TOOL_DENIED
            if made.reason is PolicyReasonCode.GOAL_NOT_ACTIVE:
                outcome = _O.STALE if refusal is None else _NOT_ALLOWED[refusal.reason]
            return _answer(outcome, run, made.reason)

        arguments = asked[1]
        result = _read(conn, goal, ToolName(str(made.tool)), arguments)
        conn.execute(
            _TOOL_CALL_SQL,
            _key(goal, run) | {"tool": made.tool, "arguments": json.dumps(arguments), "result": result},
        )
        return _answer(_O.TOOL_DONE, run)

    def review_plan(self, conn: Connection, ref: GoalRef) -> GatewayAnswer:
        """May the plan of the latest run be used? ``ready``, or ``refused`` with a reason and a record.

        Only rights and tools. The caller checks the form of the plan, its cost and its time (§3).
        """
        goal = lock_goal_for_effect(conn, ref.tenant_id, ref.goal_id)
        if isinstance(goal, NotAllowed):
            return GatewayAnswer(_NOT_ALLOWED[goal.reason])
        if goal.status != "planning" or goal.seconds_left <= 0:
            return GatewayAnswer(_O.STALE)
        run = _latest_answer(conn, goal)
        plan = None if run is None else _plan(run.answer)
        if run is None or plan is None:
            return GatewayAnswer(_O.NOTHING_DUE)
        record = _records(conn, goal, run).get(PolicyPhase.REQUEST)
        if record is not None:
            return _answer(_O.REFUSED, run, _stored(record)[1])
        made = decide_plan(self._release, _facts(goal, None, run, plan))
        if made.decision is PolicyDecision.ALLOW:
            return _answer(_O.READY, run)
        self._write(conn, goal, run, PolicyPhase.REQUEST, made)
        return _answer(_O.REFUSED, run, made.reason)

    def _write(self, conn: Connection, goal: LockedGoal, run: Row[Any], phase: PolicyPhase, made: Decision) -> None:
        conn.execute(
            _RECORD_SQL,
            _key(goal, run)
            | {
                "decision_phase": phase.value,
                "decision": made.decision.value,
                "reason": None if made.reason is None else made.reason.value,
                "tool": made.tool,
                "tier": made.tier,
                "actor_id": run.agent_version,
                "on_behalf_of": goal.requested_by,
                "policy_version": self._release.policy_version,
                "arguments_hash": made.arguments_hash,
            },
        )


# ---- what the database says ------------------------------------------------------------------------------------------


def _latest_answer(conn: Connection, goal: LockedGoal) -> Row[Any] | None:
    """The latest run, if its call has an answer that may be used. An older run never comes back.

    Only ``measured``: an answer whose cost is not known, or that came after its settlement, is not used (§5.5).
    """
    run = conn.execute(_LATEST_RUN_SQL, _ids(goal)).one_or_none()
    if (
        run is None
        or run.settled != SettlementOutcome.MEASURED
        or run.claimed_by != ClaimedBy.AGENT
        or run.call_outcome != ModelCallOutcome.VALID
    ):
        return None
    return run


def _asked(answer: str) -> tuple[object, object] | None:
    """Tool and arguments as the model wrote them, ``None`` if the answer is no tool request.

    ``valid`` is only the word of the agent process, so the contract reads the answer again. What it refuses gets no
    arguments, and so ``decide`` can only say no to it. The name of the tool stays, for the reason on record.
    """
    value = _strict(answer)
    if not isinstance(value, dict) or value.get("kind") != "tool_request":
        return None
    refused = isinstance(read_step_answer(jcs_canonicalize(value)), AnswerRefused)
    return value.get("tool"), None if refused else value.get("arguments")


def _plan_in_force(conn: Connection, goal: LockedGoal) -> PlanV1 | None:
    stored = conn.execute(_PLAN_SQL, _ids(goal)).scalar_one_or_none()
    return None if stored is None else _plan(stored)


def _plan(stored: str) -> PlanV1 | None:
    value = _strict(stored)
    # jsonb gives its text with spaces. Without them it is not longer than what the model wrote.
    plan = None if value is None else read_plan_answer(jcs_canonicalize(value))
    return plan if isinstance(plan, PlanV1) else None


def _strict(stored: str) -> Any:
    try:
        return parse_json_strict(stored.encode())
    except ValueError:
        return None


def _records(conn: Connection, goal: LockedGoal, run: Row[Any]) -> dict[str, Row[Any]]:
    return {row.decision_phase: row for row in conn.execute(_RECORDS_SQL, _key(goal, run))}


def _stored(record: Row[Any]) -> tuple[PolicyDecision, PolicyReasonCode | None]:
    return PolicyDecision(record.decision), None if record.reason is None else PolicyReasonCode(record.reason)


def _facts(
    goal: LockedGoal, refusal: NotAllowed | None, run: Row[Any], plan: PlanV1 | None, tool: object = None, arguments: object = None
) -> Facts:
    reason = None if refusal is None else refusal.reason
    return Facts(
        run=RunFacts(
            phase=run.phase,
            agent=run.agent,
            agent_version=run.agent_version,
            model_id=run.model_id,
            prompt_revision=run.prompt_revision,
            release_hash=run.release_hash,
            expires_at=run.expires_at,
        ),
        db_now=goal.db_now,
        tenant_active=reason != "tenant_not_active",
        held=reason == "held",
        goal_status=goal.status,
        seconds_left=goal.seconds_left,
        requested_roles=goal.requested_roles,
        plan=plan,
        tool=tool,
        arguments=arguments,
    )


def _read(conn: Connection, goal: LockedGoal, tool: ToolName, arguments: Any) -> str:
    """The tool itself. The goal is the one that is locked, so no answer can name another one."""
    if tool is ToolName.READ_GOAL_SUMMARY:
        result = goal_summary(conn.execute(_GOAL_SPEC_SQL, _ids(goal)).scalar_one())
    else:
        result = synthetic_accounts(arguments["limit"])
    raw = jcs_canonicalize(result)
    if len(raw) > MAX_TOOL_RESULT_BYTES:
        raise ToolFailed("the result is too large")
    return raw.decode()


def _ids(goal: LockedGoal) -> dict[str, Any]:
    return {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}


def _key(goal: LockedGoal, run: Row[Any]) -> dict[str, Any]:
    return _ids(goal) | {"phase": run.phase, "run_no": run.run_no}


def _answer(outcome: RunOutcome, run: Row[Any], reason: PolicyReasonCode | None = None) -> GatewayAnswer:
    return GatewayAnswer(outcome, reason, run.phase, run.run_no)
