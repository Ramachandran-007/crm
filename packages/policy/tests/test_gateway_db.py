"""The gateway against PostgreSQL with migration 0005, as the app role (S04 design §7.2 to §7.4). Refusals come first.

S04-SEC-12, -13 and -14 are QA's rows, with processes and barriers. These are the cases of the code itself.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Iterator
from typing import Any, get_args

import pytest
from policy_facts import BOTH, RELEASE, plan, task
from policy_testkit import (
    ONE_TASK,
    PERSON,
    Run,
    Stack,
    add_answer,
    add_goal,
    add_roles,
    as_owner,
    new_stack,
    rows,
    run_sql,
    seed_tenant,
    set_status,
)
from revenueos_contracts import GoalRef
from revenueos_contracts import PolicyReasonCode as R
from revenueos_contracts import RunOutcome as O
from revenueos_persistence import tenant_transaction
from revenueos_persistence.effect_guard import NotAllowed, NotAllowedReason, lock_goal_for_effect
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from revenueos_policy import Gateway, GatewayAnswer, ToolFailed, gateway
from revenueos_policy.decision import decide

GATEWAY = Gateway(RELEASE)
OWNER = ["business_owner"]
ASK = {"kind": "tool_request", "tool": "read_synthetic_accounts", "arguments": {"limit": 2}}
SUMMARY = {"kind": "tool_request", "tool": "read_goal_summary", "arguments": {}}
DONE = {"kind": "finish", "result": "done"}
SUSPEND = "UPDATE tenants SET status = 'suspended'"
QUARANTINE = "UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected'"


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    for one in new_stack(tmp_path_factory.mktemp("policy")):
        add_roles(one).ready()
        yield one


@pytest.fixture
def tenant(stack: Stack) -> uuid.UUID:
    return seed_tenant(stack.engines["owner"])


def call(stack: Stack, what: str, run: Run, *, tenant: uuid.UUID | None = None) -> GatewayAnswer:
    asking = tenant or run.tenant
    with tenant_transaction(stack.engines["app"], asking) as c:
        answer = getattr(GATEWAY, what)(c, GoalRef(tenant_id=asking, goal_id=run.goal))
    assert isinstance(answer, GatewayAnswer)
    return answer


def asked(stack: Stack, tenant: uuid.UUID, answer: Any = ASK, *, phase: str = "task:1:1", no: int = 1, **goal: Any) -> Run:
    """A running goal whose latest run wants a tool. Names of ``add_answer`` go there, the others to the goal."""
    here = {k: goal.pop(k) for k in ("agent", "age", "settled", "rights", "release_hash", "model_id") if k in goal}
    wanted = {"roles": OWNER, "the_plan": ONE_TASK} | goal
    return add_answer(stack, Run(tenant, add_goal(stack, tenant, **wanted), phase, no), answer, **here)


def allowed(stack: Stack, tenant: uuid.UUID, answer: Any = ASK, **goal: Any) -> Run:
    run = asked(stack, tenant, answer, **goal)
    assert call(stack, "request_tool", run) == GatewayAnswer(O.TOOL_DUE, None, run.phase, run.no)
    return run


def decisions(stack: Stack, run: Run) -> list[tuple[str, str, str | None]]:
    return [(d["decision_phase"], d["decision"], d["reason"]) for d in rows(stack, "policy_decisions", run)]


def nothing(stack: Stack, run: Run) -> bool:
    return not rows(stack, "tool_calls", run) and not rows(stack, "policy_decisions", run)


# ---- no run that may ask (S04-SEC-12) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("what", ["request_tool", "run_tool", "review_plan"])
def test_a_goal_that_is_not_there_or_belongs_to_somebody_else(stack: Stack, tenant: uuid.UUID, what: str) -> None:
    run, other = allowed(stack, tenant), seed_tenant(stack.engines["owner"])
    missing = GatewayAnswer(O.GOAL_NOT_FOUND)
    assert call(stack, what, Run(tenant, uuid.uuid4())) == missing
    assert call(stack, what, run, tenant=other) == missing
    with tenant_transaction(stack.engines["app"], other) as c:  # the IDs do not decide, the tenant of the transaction does
        assert getattr(GATEWAY, what)(c, GoalRef(tenant_id=tenant, goal_id=run.goal)) == missing
    assert len(rows(stack, "policy_decisions", run)) == 1 and not rows(stack, "tool_calls", run)


@pytest.mark.parametrize("settled", [None, "unknown", "stopped", "overrun"])
def test_an_answer_that_is_not_settled_as_measured(stack: Stack, tenant: uuid.UUID, settled: str | None) -> None:
    run = asked(stack, tenant, settled=settled)
    for what in ("request_tool", "run_tool"):
        assert call(stack, what, run) == GatewayAnswer(O.NOTHING_DUE)
    assert nothing(stack, run)


@pytest.mark.parametrize("answer", [
    DONE, {"tool": "read_goal_summary", "arguments": {}}, {"kind": "Tool_request", "tool": "read_goal_summary", "arguments": {}},
    '{"kind": "tool_request", "tool": "read_synthetic_accounts", "arguments": {"limit": 5.0}}', {"deep": [[[[[[[[[[1]]]]]]]]]]},
], ids=str)
def test_an_answer_that_asks_for_no_tool(stack: Stack, tenant: uuid.UUID, answer: Any) -> None:
    run = asked(stack, tenant, answer)
    assert call(stack, "request_tool", run) == GatewayAnswer(O.NOTHING_DUE) and nothing(stack, run)


MARKER = "synthetic-marker"
STORED: dict[str, tuple[Any, R | None]] = {  # what the agent role can store as ``valid``, and the reason on record
    "free text": ({"note": MARKER}, None),
    "free text up to the limit of the column": ({"note": MARKER + "x" * 23_000}, None),
    "a request with a remark": (ASK | {"note": MARKER}, R.BAD_ARGUMENTS),
    "a request above the limit of the program": (ASK | {"note": MARKER + "x" * 5_000}, R.BAD_ARGUMENTS),
    "a remark in the arguments": (ASK | {"arguments": {"limit": 2, "note": MARKER}}, R.BAD_ARGUMENTS),
    "a text for the number": (ASK | {"arguments": {"limit": MARKER}}, R.BAD_ARGUMENTS),
    "a text for the arguments": (ASK | {"arguments": MARKER}, R.BAD_ARGUMENTS),
    "a text for the tool": (ASK | {"tool": MARKER}, R.UNKNOWN_TOOL),
    "an object for the tool": (ASK | {"tool": {"name": MARKER}}, R.UNKNOWN_TOOL),
    "a finish with a remark": (DONE | {"note": MARKER}, None),
}


@pytest.mark.parametrize("answer,reason", STORED.values(), ids=STORED)
def test_a_stored_answer_is_read_again_and_never_shown(
    stack: Stack, tenant: uuid.UUID, answer: Any, reason: R | None, caplog: pytest.LogCaptureFixture
) -> None:
    """Review section 8.4 (3): ``valid`` is only the word of the agent process."""
    caplog.set_level(logging.DEBUG)
    run = asked(stack, tenant, answer)
    said = call(stack, "request_tool", run)
    assert said == (GatewayAnswer(O.NOTHING_DUE) if reason is None else GatewayAnswer(O.TOOL_DENIED, reason, run.phase, run.no))
    assert call(stack, "run_tool", run) == GatewayAnswer(O.NOTHING_DUE)
    records = rows(stack, "policy_decisions", run)
    assert [r["reason"] for r in records] == ([] if reason is None else [reason]) and not rows(stack, "tool_calls", run)
    assert MARKER not in repr((said, records)) + caplog.text


def test_a_plan_with_free_text_is_not_used_and_never_shown(stack: Stack, tenant: uuid.UUID, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    for answer in ({"note": MARKER}, PLAN | {"note": MARKER}, PLAN | {"note": MARKER + "x" * 17_000},
                   PLAN | {"tasks": [PLAN["tasks"][0] | {"note": MARKER}]}):  # fmt: skip
        run = planned(stack, tenant, answer)
        assert call(stack, "review_plan", run) == GatewayAnswer(O.NOTHING_DUE) and nothing(stack, run)
    assert MARKER not in caplog.text


def test_a_goal_without_a_run(stack: Stack, tenant: uuid.UUID) -> None:
    run = Run(tenant, add_goal(stack, tenant, roles=OWNER, the_plan=ONE_TASK), "task:1:1")
    for what in ("request_tool", "run_tool"):
        assert call(stack, what, run) == GatewayAnswer(O.NOTHING_DUE)


def test_run_tool_without_a_first_decision(stack: Stack, tenant: uuid.UUID) -> None:
    """The planner is bypassed: a perfectly good request goes straight to the effect."""
    run = asked(stack, tenant)
    assert call(stack, "run_tool", run) == GatewayAnswer(O.NOTHING_DUE) and nothing(stack, run)


def test_run_tool_after_a_first_no(stack: Stack, tenant: uuid.UUID) -> None:
    run = asked(stack, tenant, roles=["platform_sre"])
    assert call(stack, "request_tool", run).reason == R.NOT_PERMITTED
    as_owner(stack, tenant, "UPDATE goals SET requested_roles = :r", r=OWNER)  # it would be permitted now
    assert call(stack, "run_tool", run) == GatewayAnswer(O.NOTHING_DUE)
    assert call(stack, "request_tool", run).outcome == O.TOOL_DENIED  # the stored no stays
    assert decisions(stack, run) == [("request", "deny", "not_permitted")] and not rows(stack, "tool_calls", run)


def test_only_the_latest_run_counts(stack: Stack, tenant: uuid.UUID) -> None:
    """An older request, allowed or not, never comes back. The order is by number: 10 is after 9."""
    tasks = [task(n) for n in range(1, 11)]
    for old, new, no in (("task:1:1", "task:1:1", 2), ("task:1:1", "task:1:2", 1), ("task:9:3", "task:10:1", 1), ("plan", "task:1:1", 1)):
        run = asked(stack, tenant, phase=old, the_plan=plan(*tasks), age=5)
        call(stack, "request_tool", run)
        add_answer(stack, Run(tenant, run.goal, new, no), DONE, age=9)  # the clock says the opposite
        assert call(stack, "run_tool", run) == call(stack, "request_tool", run) == GatewayAnswer(O.NOTHING_DUE), new
        assert not rows(stack, "tool_calls", run)


# ---- the first decision: every no is on record ------------------------------------------------------------------------

RELEASED = ("read_synthetic_accounts", "R0")
DENIED: list[tuple[str, dict[str, Any], R, tuple[str | None, str | None]]] = [
    ("expired", {"age": 451}, R.RUN_NOT_VALID, RELEASED),
    ("another release", {"release_hash": "0" * 64}, R.RELEASE_CHANGED, RELEASED),
    ("another model", {"model_id": "other-model@0.1.0"}, R.RUN_NOT_VALID, RELEASED),
    ("another agent than the task", {"agent": "qualification"}, R.RUN_NOT_VALID, RELEASED),
    ("a task that is not in the plan", {"phase": "task:2:1"}, R.RUN_NOT_VALID, RELEASED),
    ("no plan", {"the_plan": None}, R.RUN_NOT_VALID, RELEASED),
    ("an unknown tool", {"answer": ASK | {"tool": "send_email"}}, R.UNKNOWN_TOOL, (None, None)),
    ("another spelling", {"answer": ASK | {"tool": "read_synthetic_\u0430ccounts"}}, R.UNKNOWN_TOOL, (None, None)),
    ("no role", {"roles": []}, R.NOT_PERMITTED, RELEASED),
    ("a role without the right", {"roles": ["platform_sre"]}, R.NOT_PERMITTED, RELEASED),
    ("an agent asked", {"roles": ["agent", "business_owner"]}, R.NOT_PERMITTED, RELEASED),
    ("rights only in the row", {"roles": [], "rights": ["goal.read", "evidence.read"]}, R.NOT_PERMITTED, RELEASED),
    ("not a tool of the task", {"the_plan": plan(task(tools=("read_goal_summary",)))}, R.NOT_PERMITTED, RELEASED),
    ("the last call", {"phase": "task:1:3"}, R.NOT_PERMITTED, RELEASED),
    ("an address", {"answer": ASK | {"arguments": {"limit": 2, "url": "https://example.com"}}}, R.BAD_ARGUMENTS, RELEASED),
    ("too many", {"answer": ASK | {"arguments": {"limit": 21}}}, R.BAD_ARGUMENTS, RELEASED),
    ("an ID beside the arguments", {"answer": ASK | {"goal_id": str(uuid.uuid4())}}, R.BAD_ARGUMENTS, RELEASED),
]  # fmt: skip


@pytest.mark.parametrize("over,reason,tool", [c[1:] for c in DENIED], ids=[c[0] for c in DENIED])
def test_denied(stack: Stack, tenant: uuid.UUID, over: dict[str, Any], reason: R, tool: tuple[str | None, str | None]) -> None:
    run = asked(stack, tenant, **over)
    for _ in range(2):  # the second time from the record
        assert call(stack, "request_tool", run) == GatewayAnswer(O.TOOL_DENIED, reason, run.phase, run.no)
    assert call(stack, "run_tool", run) == GatewayAnswer(O.NOTHING_DUE)
    (record,) = rows(stack, "policy_decisions", run)
    assert (record["decision"], record["reason"], record["tool"], record["tier"]) == ("deny", reason, *tool)
    assert not rows(stack, "tool_calls", run)


@pytest.mark.parametrize("change,outcome", [
    (lambda s, r: set_status(s, r, "paused", "running"), O.STALE), (lambda s, r: set_status(s, r, "cancelled"), O.STALE),
    (lambda s, r: as_owner(s, r.tenant, SUSPEND), O.TENANT_NOT_ACTIVE), (lambda s, r: as_owner(s, r.tenant, QUARANTINE), O.HELD),
], ids=["paused", "cancelled", "suspended", "held"])
def test_a_request_of_a_goal_that_is_not_running_is_kept(stack: Stack, tenant: uuid.UUID, change: Any, outcome: O) -> None:
    run = asked(stack, tenant)
    change(stack, run)
    assert call(stack, "request_tool", run) == GatewayAnswer(outcome) and nothing(stack, run)


def test_a_request_can_be_used_after_a_short_pause(stack: Stack, tenant: uuid.UUID) -> None:
    run = asked(stack, tenant)
    set_status(stack, run, "paused", "running")
    assert call(stack, "request_tool", run).outcome == O.STALE
    set_status(stack, run, "running")
    assert call(stack, "request_tool", run).outcome == O.TOOL_DUE


# ---- something changes between the two decisions (S04-SEC-13) -------------------------------------------------------------

CHANGES: dict[str, tuple[Any, O, R]] = {
    "paused": (lambda s, r: set_status(s, r, "paused", "running"), O.STALE, R.GOAL_NOT_ACTIVE),
    "cancelled": (lambda s, r: set_status(s, r, "cancelled"), O.STALE, R.GOAL_NOT_ACTIVE),
    "budget": (lambda s, r: set_status(s, r, "paused_budget", "running"), O.STALE, R.GOAL_NOT_ACTIVE),
    "deadline": (lambda s, r: as_owner(s, r.tenant, "UPDATE goals SET deadline = created_at + interval '1 microsecond'"),
                 O.STALE, R.GOAL_NOT_ACTIVE),
    "suspended": (lambda s, r: as_owner(s, r.tenant, SUSPEND), O.TENANT_NOT_ACTIVE, R.GOAL_NOT_ACTIVE),
    "held": (lambda s, r: as_owner(s, r.tenant, QUARANTINE), O.HELD, R.GOAL_NOT_ACTIVE),
    "role removed": (lambda s, r: as_owner(s, r.tenant, "UPDATE goals SET requested_roles = '{}'"), O.TOOL_DENIED, R.NOT_PERMITTED),
    "ended": (lambda s, r: as_owner(s, r.tenant, "UPDATE agent_runs SET created_at = created_at - interval '1 hour',"
                                    " expires_at = expires_at - interval '1 hour'"), O.TOOL_DENIED, R.RUN_NOT_VALID),
    "new plan": (lambda s, r: as_owner(s, r.tenant, "UPDATE goal_plans SET plan = :p",
                                       p=plan(task(tools=())).model_dump_json()), O.TOOL_DENIED, R.NOT_PERMITTED),
    "another request": (lambda s, r: as_owner(s, r.tenant, "UPDATE model_calls SET answer = jsonb_set(answer, '{arguments,limit}', '20')"),
                        O.TOOL_DENIED, R.RUN_NOT_VALID),
}  # fmt: skip


@pytest.mark.parametrize("name", list(CHANGES))
def test_a_change_after_the_first_yes_stops_the_tool(stack: Stack, tenant: uuid.UUID, name: str) -> None:
    change, outcome, reason = CHANGES[name]
    run = allowed(stack, tenant)
    change(stack, run)
    assert call(stack, "run_tool", run) == GatewayAnswer(outcome, reason, run.phase, run.no)
    assert decisions(stack, run) == [("request", "allow", None), ("pre_dispatch", "deny", str(reason))]
    assert not rows(stack, "tool_calls", run)
    # The run is spent: also when the goal goes on, this request never runs.
    set_status(stack, run, "running")
    as_owner(stack, tenant, "UPDATE tenants SET status = 'active'")
    as_owner(stack, tenant, "UPDATE outbox_events SET quarantined_at = NULL, quarantine_reason = NULL")
    assert call(stack, "run_tool", run) == GatewayAnswer(O.TOOL_DENIED, reason, run.phase, run.no)
    assert len(decisions(stack, run)) == 2 and not rows(stack, "tool_calls", run)


# ---- SR-156: every refusal means no, also one that this code does not know ---------------------------------------------

UNKNOWN = ("nobody_knows_this", "stopped")  # ``stopped`` is an outcome too, and means something else there
REASONS = (*get_args(NotAllowedReason), *UNKNOWN)


def refuse_with(monkeypatch: pytest.MonkeyPatch, reason: Any) -> O:
    """From now on the effect guard says no, after its real locks. Returns the outcome that the caller must give."""

    def refused(*args: Any) -> NotAllowed:
        locked = lock_goal_for_effect(*args)
        goal = locked.goal if isinstance(locked, NotAllowed) else locked
        return NotAllowed(reason, None if reason == "goal_not_found" else goal)

    monkeypatch.setattr(gateway, "lock_goal_for_effect", refused)
    return O.HELD if reason in UNKNOWN else O(reason)


@pytest.mark.parametrize("reason", REASONS)
def test_no_tool_runs_after_any_refusal(stack: Stack, tenant: uuid.UUID, monkeypatch: pytest.MonkeyPatch, reason: str) -> None:
    run = allowed(stack, tenant)
    outcome = refuse_with(monkeypatch, reason)
    answer = call(stack, "run_tool", run)
    assert not rows(stack, "tool_calls", run), "the tool has run"
    first = ("request", "allow", None)
    if reason == "goal_not_found":
        assert answer == GatewayAnswer(outcome) and decisions(stack, run) == [first]
    else:
        assert answer == GatewayAnswer(outcome, R.GOAL_NOT_ACTIVE, run.phase, run.no)
        assert decisions(stack, run) == [first, ("pre_dispatch", "deny", "goal_not_active")]


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("what", ["request_tool", "review_plan"])
def test_a_first_decision_waits_after_any_refusal(
    stack: Stack, tenant: uuid.UUID, monkeypatch: pytest.MonkeyPatch, what: str, reason: str
) -> None:
    run = asked(stack, tenant) if what == "request_tool" else planned(stack, tenant, PLAN)
    outcome = refuse_with(monkeypatch, reason)
    assert call(stack, what, run) == GatewayAnswer(outcome) and nothing(stack, run)
    monkeypatch.undo()
    assert call(stack, what, run).outcome == (O.TOOL_DUE if what == "request_tool" else O.READY)  # it was only a wait


def test_another_release_between_the_two_decisions(stack: Stack, tenant: uuid.UUID) -> None:
    import dataclasses

    run = allowed(stack, tenant)
    new = Gateway(dataclasses.replace(RELEASE, sha256="1" * 64))
    with tenant_transaction(stack.engines["app"], tenant) as c:
        answer = new.run_tool(c, GoalRef(tenant_id=tenant, goal_id=run.goal))
    assert (answer.outcome, answer.reason) == (O.TOOL_DENIED, R.RELEASE_CHANGED) and not rows(stack, "tool_calls", run)


def test_a_suspension_waits_for_the_effect_and_stops_the_next_one(stack: Stack, tenant: uuid.UUID) -> None:
    """SR-122: the tenant row is locked in the transaction of the effect."""
    run = allowed(stack, tenant)
    done = threading.Event()

    def suspend() -> None:
        as_owner(stack, tenant, SUSPEND)
        done.set()

    with tenant_transaction(stack.engines["app"], tenant) as c:
        assert GATEWAY.run_tool(c, GoalRef(tenant_id=tenant, goal_id=run.goal)).outcome == O.TOOL_DONE
        other = threading.Thread(target=suspend, daemon=True)
        other.start()
        assert not done.wait(0.7)
    assert done.wait(10)
    again = add_answer(stack, Run(tenant, run.goal, "task:1:2"), ASK)
    assert call(stack, "request_tool", again).outcome == O.TENANT_NOT_ACTIVE


# ---- a yes ------------------------------------------------------------------------------------------------------------------


def test_the_records_of_a_yes(stack: Stack, tenant: uuid.UUID) -> None:
    run = allowed(stack, tenant, rights=[])  # the rights in the row are only a record
    assert call(stack, "run_tool", run) == GatewayAnswer(O.TOOL_DONE, None, "task:1:1", 1)
    first, second = rows(stack, "policy_decisions", run)
    digest = decide(RELEASE, _facts_with(ASK["arguments"])).arguments_hash
    assert first == {
        "phase": "task:1:1", "run_no": 1, "decision_phase": "request", "decision": "allow", "reason": None,
        "tool": "read_synthetic_accounts", "tier": "R0", "actor_type": "agent", "actor_id": "research@0.1.0",
        "on_behalf_of": PERSON, "policy_version": "policy@0.1.0", "arguments_hash": digest,
    }  # fmt: skip
    assert second == first | {"decision_phase": "pre_dispatch"}
    (effect,) = rows(stack, "tool_calls", run)
    assert (effect["tool"], effect["arguments"], len(effect["result"]["accounts"])) == (ASK["tool"], {"limit": 2}, 2)


def _facts_with(arguments: object) -> Any:
    from policy_facts import facts

    return facts(arguments=arguments)


def test_the_summary_is_of_the_goal_of_the_run(stack: Stack, tenant: uuid.UUID) -> None:
    other = asked(stack, tenant, SUMMARY, spec={"goal_type": "research_accounts", "target": {"industry": "x", "region": "OTHER"}})
    run = allowed(stack, tenant, SUMMARY, roles=None)  # from before S04
    assert call(stack, "run_tool", run).outcome == O.TOOL_DONE
    (effect,) = rows(stack, "tool_calls", run)
    assert effect["result"] == {"goal_type": "research_accounts", "industry": "electronics_manufacturing", "region": "Tamil Nadu",
                                "qualified_accounts": 5, "verified_meetings": 0}  # fmt: skip
    assert nothing(stack, other)


def test_qualification_can_read_the_summary_and_no_accounts(stack: Stack, tenant: uuid.UUID) -> None:
    the_plan = plan(task(1, "qualification", ("read_goal_summary",)))
    run = allowed(stack, tenant, SUMMARY, agent="qualification", the_plan=the_plan)
    assert call(stack, "run_tool", run).outcome == O.TOOL_DONE
    run = asked(stack, tenant, ASK, agent="qualification", the_plan=the_plan)
    assert call(stack, "request_tool", run).reason == R.NOT_PERMITTED


def test_a_repeated_call_does_nothing_more(stack: Stack, tenant: uuid.UUID) -> None:
    run = allowed(stack, tenant)
    assert call(stack, "run_tool", run) == call(stack, "run_tool", run) == GatewayAnswer(O.TOOL_DONE, None, "task:1:1", 1)
    as_owner(stack, tenant, SUSPEND)
    assert call(stack, "run_tool", run).outcome == O.TOOL_DONE  # what happened stays told
    assert len(rows(stack, "tool_calls", run)) == 1 and len(decisions(stack, run)) == 2


def test_eight_calls_at_once_give_one_effect(stack: Stack, tenant: uuid.UUID) -> None:
    run, got = asked(stack, tenant), []
    for what in ("request_tool", "run_tool"):
        gate = threading.Barrier(8)

        def one(name: str = what, gate: threading.Barrier = gate) -> None:
            gate.wait()
            got.append(call(stack, name, run).outcome)

        threads = [threading.Thread(target=one) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
    assert got == [O.TOOL_DUE] * 8 + [O.TOOL_DONE] * 8
    assert len(rows(stack, "tool_calls", run)) == 1 and len(decisions(stack, run)) == 2


def test_a_failed_transaction_leaves_nothing(stack: Stack, tenant: uuid.UUID) -> None:
    run = allowed(stack, tenant)
    with pytest.raises(RuntimeError), tenant_transaction(stack.engines["app"], tenant) as c:
        assert GATEWAY.run_tool(c, GoalRef(tenant_id=tenant, goal_id=run.goal)).outcome == O.TOOL_DONE
        raise RuntimeError
    assert len(decisions(stack, run)) == 1 and not rows(stack, "tool_calls", run)
    assert call(stack, "run_tool", run).outcome == O.TOOL_DONE


def test_a_goal_that_cannot_be_summarised(stack: Stack, tenant: uuid.UUID) -> None:
    run = allowed(stack, tenant, SUMMARY, spec={})
    with pytest.raises(ToolFailed):
        call(stack, "run_tool", run)
    assert len(decisions(stack, run)) == 1 and not rows(stack, "tool_calls", run)


def test_a_result_that_is_too_large(stack: Stack, tenant: uuid.UUID, monkeypatch: pytest.MonkeyPatch) -> None:
    """4,096 bytes of JSON as the model gets it. The database would take more, because its text has spaces."""
    for size, fits in ((4_096, True), (4_097, False)):
        run = allowed(stack, tenant)
        monkeypatch.setattr("revenueos_policy.gateway.synthetic_accounts", lambda _limit, n=size: {"a": "x" * (n - 8)})
        if fits:
            assert call(stack, "run_tool", run).outcome == O.TOOL_DONE
            continue
        with pytest.raises(ToolFailed):
            call(stack, "run_tool", run)
        assert len(decisions(stack, run)) == 1 and not rows(stack, "tool_calls", run)


@pytest.mark.parametrize("what", ["request_tool", "run_tool"])
def test_a_lock_that_does_not_come_is_never_a_yes(stack: Stack, tenant: uuid.UUID, what: str) -> None:
    run = allowed(stack, tenant) if what == "run_tool" else asked(stack, tenant)
    before = decisions(stack, run)
    with tenant_transaction(stack.engines["owner"], tenant) as holder:
        holder.execute(text("SELECT 1 FROM goals FOR UPDATE"))
        with pytest.raises(DBAPIError) as e, tenant_transaction(stack.engines["app"], tenant) as c:
            c.execute(text("SET LOCAL lock_timeout = '200ms'"))
            getattr(GATEWAY, what)(c, GoalRef(tenant_id=tenant, goal_id=run.goal))
    assert getattr(e.value.orig, "sqlstate", None) == "55P03"
    assert decisions(stack, run) == before and not rows(stack, "tool_calls", run)


def test_nobody_can_change_a_grant_or_a_record(stack: Stack, tenant: uuid.UUID) -> None:
    run = allowed(stack, tenant)
    call(stack, "run_tool", run)
    for role in ("app", "agent", "relay", "purge", "monitor"):
        for table in ("agent_runs", "policy_decisions", "tool_calls"):
            for sql in (f"UPDATE {table} SET run_no = run_no", f"DELETE FROM {table}"):
                refused = run_sql(stack.engines[role], sql, tenant=tenant)
                assert not isinstance(refused, int) and refused.state == "42501" and refused.privilege, (role, sql, refused)


# ---- a plan --------------------------------------------------------------------------------------------------------------------

PLAN = {"kind": "plan", "tasks": [task(tools=BOTH), task(2, "qualification", ("read_goal_summary",))]}


def planned(stack: Stack, tenant: uuid.UUID, answer: Any = PLAN, *, roles: list[str] | None = None, **over: Any) -> Run:
    status = over.pop("status", "planning")
    return add_answer(stack, Run(tenant, add_goal(stack, tenant, roles=roles, status=status)), answer, **over)


def test_a_plan_above_the_rights_of_the_person(stack: Stack, tenant: uuid.UUID) -> None:
    run = planned(stack, tenant, roles=["platform_sre"])
    for _ in range(2):
        assert call(stack, "review_plan", run) == GatewayAnswer(O.REFUSED, R.NOT_PERMITTED, "plan", 1)
    (record,) = rows(stack, "policy_decisions", run)
    assert (record["decision_phase"], record["decision"], record["reason"], record["tool"], record["actor_id"]) == (
        "request", "deny", "not_permitted", "read_goal_summary", "revenue_director@0.1.0")  # fmt: skip


def test_plans_that_are_not_due(stack: Stack, tenant: uuid.UUID) -> None:
    for answer in ({"kind": "cannot_plan", "reason": "out_of_scope"}, PLAN | {"tasks": []}, PLAN | {"budget": 1}):
        run = planned(stack, tenant, answer)
        assert call(stack, "review_plan", run) == GatewayAnswer(O.NOTHING_DUE) and nothing(stack, run)
    for over, outcome in (({"status": "running"}, O.STALE), ({"settled": None}, O.NOTHING_DUE), ({"settled": "unknown"}, O.NOTHING_DUE)):
        run = planned(stack, tenant, **over)
        assert call(stack, "review_plan", run) == GatewayAnswer(outcome) and nothing(stack, run)
    run = planned(stack, tenant, release_hash="0" * 64)
    assert call(stack, "review_plan", run).reason == R.RELEASE_CHANGED
    run = planned(stack, tenant)
    as_owner(stack, tenant, SUSPEND)
    assert call(stack, "review_plan", run) == GatewayAnswer(O.TENANT_NOT_ACTIVE) and nothing(stack, run)


def test_a_good_plan_leaves_no_record(stack: Stack, tenant: uuid.UUID) -> None:
    for age in (0, 6 * 86_400):  # also after a long pause: a plan gives no right by itself (§7.2)
        run = planned(stack, tenant, age=age)
        assert call(stack, "review_plan", run) == GatewayAnswer(O.READY, None, "plan", 1) and nothing(stack, run)
        assert call(stack, "request_tool", run).outcome == O.STALE  # and a plan is no tool request


def test_the_plan_with_most_tasks_is_read_back(stack: Stack, tenant: uuid.UUID) -> None:
    tasks = [task(n) | {"depends_on": [n - 1] if n % 4 != 1 else []} for n in range(1, 13)]
    run = planned(stack, tenant, {"kind": "plan", "tasks": tasks})
    assert call(stack, "review_plan", run).outcome == O.READY
