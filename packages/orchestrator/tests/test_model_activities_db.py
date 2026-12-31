"""``reserve_run``, ``settle_run``, ``use_run``, ``run_tool`` and ``expire_budget_pause`` on a real PostgreSQL, without Temporal.

First what they must refuse (S04 design sections 5, 7 to 9 and 11). The other side is written with the real agent role.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from agent_testkit import (
    ACCOUNTS,
    CANNOT_DO,
    CANNOT_PLAN,
    CLARIFY,
    DONE,
    SUMMARY,
    age,
    call,
    claim,
    finish,
    plan,
    task,
)
from orchestrator_testkit import NoFaults, Stack, activities_of, not_at_midnight, run_activity
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from temporalio.exceptions import ApplicationError

from revenueos_contracts import (
    MAX_CALLS_PER_PHASE,
    RUN_OUTCOMES,
    SPEND_WINDOW_TZ,
    GoalActivity,
    GoalRef,
    GoalStatus,
    SpendWindowZoneError,
    goal_workflow_id,
)
from revenueos_orchestrator.activities import FAULT_POINTS
from revenueos_persistence import new_id, tenant_transaction

RUNS = ("reserve_run", "settle_run", "use_run", "run_tool")
AT_WORK = ("reserve_run", "use_run", "run_tool")  # what a goal that does not work refuses
PLAN = plan(task(1), task(2, agent="qualification", tools=["read_goal_summary"], after=(1,)))


def ask(stack: Stack, name: str, goal: GoalRef, **kw: Any) -> str:
    answer = run_activity(stack, name, goal, **kw)
    assert answer.outcome in RUN_OUTCOMES[GoalActivity(name)]
    return str(answer.outcome)


def planning(stack: Stack, **kw: Any) -> GoalRef:
    goal = stack.goal(**kw)
    assert run_activity(stack, "start_planning", goal, row_version=1).outcome == "applied"
    return goal


def running(stack: Stack, the_plan: Any = PLAN, **kw: Any) -> GoalRef:
    goal = planning(stack, **kw)
    call(stack, goal, the_plan)
    assert ask(stack, "use_run", goal) == "used"
    return goal


def tool_due(stack: Stack, request: Any = ACCOUNTS, **kw: Any) -> GoalRef:
    goal = running(stack, **kw)
    call(stack, goal, request, "task:1:1")
    assert ask(stack, "use_run", goal) == "tool_due"
    return goal


def runs(stack: Stack, goal: GoalRef) -> list[Any]:
    return stack.rows(goal, "SELECT phase, run_no FROM agent_runs WHERE goal_id = :g ORDER BY created_at")


def last(stack: Stack, goal: GoalRef) -> tuple[str, str, str | None]:
    """Status, reason of the last event, and the state before."""
    ((status, version, before),) = stack.rows(goal, "SELECT status, row_version, interrupted_status FROM goals WHERE id = :g")
    ((reason, payload),) = stack.rows(goal, f"""SELECT payload ->> 'reason_code', payload FROM domain_events
        WHERE aggregate_id = :g AND aggregate_version = {version}""")  # fmt: skip
    assert payload.keys() <= {"goal_id", "from_status", "to_status", "reason_code"}
    return status, reason, before


def counters(stack: Stack, goal: GoalRef) -> int:
    return sum(r.used_minor for r in stack.rows(goal, "SELECT used_minor FROM spend_days WHERE tenant_id = :t"))


# ---- refused, and nothing written ------------------------------------------------------------------------


@pytest.mark.parametrize("name", RUNS)
def test_another_workflow_id_is_refused_and_not_retried(stack: Stack, name: str) -> None:
    goal, other = tool_due(stack), stack.goal()
    before = stack.image(goal)
    for workflow_id in (goal_workflow_id(other.tenant_id, other.goal_id), "something-else"):
        with pytest.raises(ApplicationError) as e:
            ask(stack, name, goal, workflow_id=workflow_id)
        assert (e.value.message, e.value.type, e.value.non_retryable) == ("not_this_goal", "not_this_goal", True)
    assert stack.image(goal) == before


@pytest.mark.parametrize("name", RUNS)
def test_another_tenants_goal_looks_like_no_goal(stack: Stack, name: str) -> None:
    goal = tool_due(stack)
    before = stack.image(goal)
    crossed = GoalRef(tenant_id=stack.tenant(), goal_id=goal.goal_id)
    unknown = GoalRef(tenant_id=goal.tenant_id, goal_id=new_id())
    assert ask(stack, name, crossed) == ask(stack, name, unknown) == "goal_not_found"
    assert stack.image(goal) == before


@pytest.mark.parametrize("name", AT_WORK)
@pytest.mark.parametrize("why", [*(s for s in GoalStatus if s not in ("planning", "running")), "late", "suspended", "held"])
def test_no_new_work_for_a_goal_that_does_not_work(stack: Stack, name: str, why: str) -> None:
    """Also for an answer that is paid and ready."""
    goal = planning(stack)
    if name != "reserve_run":
        call(stack, goal, PLAN)
    if why == "late":
        stack.set_goal(goal, "deadline = now()")
    elif why == "suspended":
        stack.set_tenant(goal.tenant_id, why)
    elif why == "held":
        stack.quarantine(goal)
    else:
        stack.force(goal, why)
    before, used = stack.image(goal), counters(stack, goal)
    assert ask(stack, name, goal) == {"suspended": "tenant_not_active", "held": "held"}.get(why, "stale")
    assert stack.image(goal) == before and counters(stack, goal) == used


@pytest.mark.parametrize("name", RUNS)
def test_a_lock_that_does_not_come_is_an_error_and_nothing_else(stack: Stack, name: str) -> None:
    """The attempt ends before the workflow's 10 s are over. The next one does the work."""
    goal = tool_due(stack) if name == "run_tool" else planning(stack)
    if name == "use_run":
        call(stack, goal, PLAN)
    elif name == "settle_run":
        run_activity(stack, "reserve_run", goal)
    before, used = stack.image(goal), counters(stack, goal)
    with stack.owner.connect() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(goal.tenant_id)})
        c.execute(text("SET LOCAL idle_in_transaction_session_timeout = '9s'"))
        c.execute(text("SELECT 1 FROM goals WHERE id = :g FOR UPDATE"), {"g": goal.goal_id})
        start = time.monotonic()
        with pytest.raises(DBAPIError):
            ask(stack, name, goal)
        assert 4 < time.monotonic() - start < 8
    assert stack.image(goal) == before and counters(stack, goal) == used
    after = {"reserve_run": "reserved", "settle_run": "not_started", "use_run": "used", "run_tool": "tool_done"}
    assert ask(stack, name, goal) == after[name]


def test_no_reservation_while_the_month_cannot_be_locked(stack: Stack) -> None:
    not_at_midnight()
    goal, first = planning(stack), planning(stack)
    call(stack, first, "stopped")  # the month row exists
    before = stack.image(goal)
    with stack.app.connect() as c:  # only this role sees the table
        c.execute(text("SET LOCAL idle_in_transaction_session_timeout = '9s'"))
        assert c.execute(text("SELECT 1 FROM spend_months FOR UPDATE")).rowcount >= 1
        with pytest.raises(DBAPIError):
            ask(stack, "reserve_run", goal)
    assert stack.image(goal) == before and counters(stack, goal) == 0


def test_the_process_does_not_start_with_an_unknown_time_zone(stack: Stack) -> None:
    for tz in ("", "Mars/Olympus", "../etc/passwd"):
        with pytest.raises(SpendWindowZoneError):
            activities_of(stack.app, tz=tz)


# ---- one reservation, one use --------------------------------------------------------------------------------


def test_a_reservation_is_made_once(stack: Stack) -> None:
    goal = planning(stack)
    first = run_activity(stack, "reserve_run", goal)
    before = stack.image(goal)
    assert (first.outcome, first.phase, first.run_no) == ("reserved", "plan", 1)
    assert run_activity(stack, "reserve_run", goal) == first and stack.image(goal) == before
    claim(stack, goal, "plan", 1)
    before = stack.image(goal)
    assert ask(stack, "reserve_run", goal) == "call_open"
    not_yet = run_activity(stack, "settle_run", goal)
    assert not_yet.outcome == "not_yet" and 140 < not_yet.seconds <= 150
    assert ask(stack, "use_run", goal) == ask(stack, "run_tool", goal) == "nothing_due"
    assert stack.image(goal) == before and counters(stack, goal) == 410
    finish(stack, goal, "plan", 1, PLAN)
    assert ask(stack, "use_run", goal) == "nothing_due"  # not paid yet
    assert ask(stack, "settle_run", goal) == "measured" and ask(stack, "settle_run", goal) == "nothing_open"
    assert ask(stack, "reserve_run", goal) == "ready" and runs(stack, goal) == [("plan", 1)]


@pytest.mark.parametrize(("name", "once", "rest"), [
    ("reserve_run", "reserved", "reserved"), ("settle_run", "not_started", "nothing_open"),
    ("use_run", "used", "nothing_due"), ("run_tool", "tool_done", "nothing_due"),
])  # fmt: skip
def test_ten_at_once_do_it_once(stack: Stack, name: str, once: str, rest: str) -> None:
    goal = tool_due(stack) if name == "run_tool" else planning(stack)
    if name == "use_run":
        call(stack, goal, PLAN)
    elif name == "settle_run":
        run_activity(stack, "reserve_run", goal)
    with ThreadPoolExecutor(10) as pool:
        answers = Counter(pool.map(lambda _: ask(stack, name, goal), range(10)))
    assert answers == (Counter({once: 10}) if once == rest else Counter({once: 1, rest: 9}))
    if name == "use_run":
        assert stack.status(goal) == ("running", 3) and len(stack.events(goal)) == 3
        assert len(stack.rows(goal, "SELECT 1 FROM goal_plans WHERE goal_id = :g")) == 1
    elif name == "reserve_run":
        assert runs(stack, goal) == [("plan", 1)] and counters(stack, goal) == 410  # ten answers, one booking
    assert len(stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g")) == (name == "run_tool")


def test_the_run_is_reserved_for_the_released_agent(stack: Stack) -> None:
    goal = running(stack, roles=["business_owner"])
    call(stack, goal, "stopped", "task:1:1")
    release = activities_of(stack.app)._release
    rows = stack.rows(goal, """SELECT agent, agent_version, model_id, prompt_revision, release_hash, rights, estimate_minor
        FROM agent_runs WHERE goal_id = :g ORDER BY created_at""")  # fmt: skip
    for row, name, rights in zip(rows, ("revenue_director", "research"), (["goal.read"], ["evidence.read", "goal.read"]), strict=True):
        agent = release.agents[name]
        assert row == (name, agent.version, agent.model_id, agent.prompt_revision, release.sha256, rights, 410)


# ---- only the settlement says whether an answer counts ---------------------------------------------------------


@pytest.mark.parametrize("outcome", ("unknown", "stopped", "overrun"))
def test_a_valid_answer_beside_another_settlement_is_never_used(stack: Stack, outcome: str) -> None:
    goal = planning(stack)
    run_activity(stack, "reserve_run", goal)
    claim(stack, goal, "plan", 1)
    finish(stack, goal, "plan", 1, PLAN)
    charged = 411 if outcome == "overrun" else 410
    with tenant_transaction(stack.owner, goal.tenant_id) as c:  # the answer came while the settlement was written
        c.execute(text("INSERT INTO usage_settlements (tenant_id, goal_id, phase, run_no, outcome, reserved_minor, charged_minor)"
                       " VALUES (:t, :g, 'plan', 1, :o, 410, :c)"),
                  {"t": goal.tenant_id, "g": goal.goal_id, "o": outcome, "c": charged})  # fmt: skip
    before = stack.image(goal)
    assert ask(stack, "use_run", goal) == "nothing_due" and stack.image(goal) == before
    again = run_activity(stack, "reserve_run", goal)
    assert (again.outcome, again.run_no) == ("reserved", 2)


def test_an_answer_at_the_end_of_the_limit_is_settled_once(stack: Stack) -> None:
    """The race of review section 8.6. ``settle_run`` waits for an answer that is written and not committed, so ``valid`` beside
    ``unknown`` cannot come from it. The test above makes such rows by force."""
    write = text("UPDATE model_calls SET finished_at = clock_timestamp(), outcome = 'valid', tokens_in = 100, tokens_out = 100,"
                 " answer = CAST(:a AS jsonb) WHERE goal_id = :g")  # fmt: skip

    def called(seconds: int) -> tuple[GoalRef, dict[str, Any]]:
        goal = planning(stack)
        run_activity(stack, "reserve_run", goal)
        claim(stack, goal, "plan", 1)
        age(stack, goal, seconds)
        return goal, {"a": json.dumps(PLAN), "g": goal.goal_id}

    goal, row = called(148)
    before = stack.image(goal)
    with tenant_transaction(stack.agent, goal.tenant_id) as late:
        assert late.execute(write, row).rowcount == 1
        time.sleep(2.5)
        with pytest.raises(DBAPIError):  # Temporal asks again
            ask(stack, "settle_run", goal)
        assert stack.image(goal) == before and counters(stack, goal) == 410
    assert ask(stack, "settle_run", goal) == "measured" and ask(stack, "use_run", goal) == "used"

    goal, row = called(151)  # after the limit the agent's role writes nothing, settled or not
    for outcome in ("unknown", "nothing_open"):
        with tenant_transaction(stack.agent, goal.tenant_id) as late:
            assert late.execute(write, row).rowcount == 0
        assert ask(stack, "settle_run", goal) == outcome
    assert ask(stack, "use_run", goal) == "nothing_due" and counters(stack, goal) == 410


@pytest.mark.parametrize("of", ("plan", "task:1:1"))
def test_a_refused_stored_answer_is_never_logged_or_returned(stack: Stack, caplog: pytest.LogCaptureFixture, of: str) -> None:
    caplog.set_level(0)
    goal = planning(stack) if of == "plan" else running(stack)
    call(stack, goal, {"kind": "plan" if of == "plan" else "finish", "result": "synthetic-marker"}, of)
    answer = run_activity(stack, "use_run", goal)
    assert answer.outcome == "refused" and "synthetic-marker" not in answer.model_dump_json()
    assert "synthetic-marker" not in str([r.__dict__ for r in caplog.records])
    kept = stack.rows(goal, "SELECT payload::text FROM domain_events WHERE aggregate_id = :g")
    kept += stack.rows(goal, "SELECT row_to_json(o)::text FROM goal_operations o WHERE goal_id = :g")
    kept += stack.rows(goal, "SELECT row_to_json(d)::text FROM policy_decisions d WHERE goal_id = :g")
    assert kept and "synthetic-marker" not in str(kept)


# ---- another time zone holds the window (SR-146) ----------------------------------------------------------------

# It must be in the same month as India: on the 1st, Los Angeles is not until 13:30 in India, and then nothing is in conflict.
ELSEWHERE = "Asia/Tokyo" if datetime.now(ZoneInfo(SPEND_WINDOW_TZ)).day == 1 else "America/Los_Angeles"


def test_another_time_zone_pauses_the_goal_and_says_nothing_false(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """The customer reads "no budget available", never "used up"; the cause is in our own log only."""
    caplog.set_level(0)
    run_activity(stack, "reserve_run", planning(stack))  # the month is held by the configured zone
    goal = planning(stack)
    assert ask(stack, "reserve_run", goal, tz=ELSEWHERE) == "paused_budget"
    assert last(stack, goal) == ("paused_budget", "budget_not_available", "planning")
    assert runs(stack, goal) == [] and counters(stack, goal) == 0
    told = stack.rows(goal, "SELECT payload::text FROM domain_events WHERE aggregate_id = :g")
    assert "window" not in str(told) and "limit_kind" not in str(told)
    assert [r.__dict__["limit_kind"] for r in caplog.records if r.getMessage() == "a money limit is reached"] == ["window_conflict"]

    stack.set_goal(goal, "status_entered_at = now() - interval '7 days'")  # the end does not read the budget
    assert run_activity(stack, "expire_budget_pause", goal, row_version=3, tz=ELSEWHERE).outcome == "applied"
    assert last(stack, goal) == ("cancelled", "budget_pause_expired", None)


def test_impossible_token_counts_make_the_answer_useless(stack: Stack) -> None:
    goal = planning(stack)
    call(stack, goal, PLAN, tokens=(24_577, 1), settled="unknown")
    assert ask(stack, "use_run", goal) == "nothing_due"
    call(stack, goal, PLAN, run_no=2, tokens=(None, 5), settled="unknown")
    assert ask(stack, "reserve_run", goal) == "blocked"
    assert last(stack, goal) == ("blocked", "plan_not_usable", "planning") and counters(stack, goal) == 820


# ---- counted attempts and the reason of the block (section 5.5) ---------------------------------------------------

BAD, ERROR = "schema", "model_error"


@pytest.mark.parametrize(("said", "plan_reason", "task_reason"), [
    ((BAD, "not_json"), "plan_not_usable", "task_not_done"),
    ((ERROR, "model_timeout"), "model_not_available", "model_not_available"),
    (("lost", "lost"), "model_not_available", "model_not_available"),
    ((BAD, ERROR), "model_not_available", "model_not_available"),  # the last one decides
    ((ERROR, BAD), "plan_not_usable", "task_not_done"),
    (("lost", BAD), "plan_not_usable", "task_not_done"),
    (("context_too_large",), "context_too_large", "context_too_large"),
    ((ERROR, "context_too_large"), "context_too_large", "context_too_large"),
    (("stopped", BAD, "not_started", "stopped", BAD), "plan_not_usable", "task_not_done"),  # only two of them count
])  # fmt: skip
@pytest.mark.parametrize("of", ("plan", "task:1:1"))
def test_two_counted_attempts_block_with_the_reason_of_the_last(
    stack: Stack, said: tuple[str, ...], plan_reason: str, task_reason: str, of: str
) -> None:
    goal = planning(stack) if of == "plan" else running(stack)
    status, version = stack.status(goal)
    for n, one in enumerate(said, 1):
        call(stack, goal, one, of, n)
        assert ask(stack, "use_run", goal) == "nothing_due" and stack.status(goal) == (status, version)
    assert ask(stack, "reserve_run", goal) == "blocked"
    assert last(stack, goal) == ("blocked", plan_reason if of == "plan" else task_reason, status)
    assert stack.status(goal)[1] == version + 1 and stack.operations(goal).count(f"blocked:{version}") == 1
    before = stack.image(goal)
    assert ask(stack, "reserve_run", goal) == "stale" and stack.image(goal) == before


@pytest.mark.parametrize("bad", [
    {"kind": "plan", "tasks": []}, plan(task(2)), plan(task(1, agent="qualification")), plan(task(1), task(2, after=(2,))),
    plan() | {"budget": 1}, {"kind": "finish", "result": "done"}, {"x": 1}, plan(task(1, tools=["send_email"])),
])  # fmt: skip
def test_a_stored_answer_is_validated_again(stack: Stack, bad: Any) -> None:
    """The agent process said ``valid``. No plan, no event, and the second one like it ends the attempts."""
    goal = planning(stack)
    for n in (1, 2):
        call(stack, goal, bad, run_no=n)
        assert ask(stack, "use_run", goal) == "refused" and ask(stack, "use_run", goal) == "nothing_due"
    assert stack.status(goal) == ("planning", 2) and stack.rows(goal, "SELECT 1 FROM goal_plans WHERE goal_id = :g") == []
    assert ask(stack, "reserve_run", goal) == "blocked" and last(stack, goal)[1] == "plan_not_usable"


def test_the_plan_has_to_fit_the_time(stack: Stack) -> None:
    """The money is in test_plan_money_db.py."""
    three = plan(task(1, calls=3))  # 450 s
    for seconds, want in ((460, "used"), (449, "refused")):
        goal = planning(stack)
        call(stack, goal, three)
        stack.set_goal(goal, "deadline = now() + make_interval(secs => :s)", s=seconds)
        assert ask(stack, "use_run", goal) == want, seconds


@pytest.mark.parametrize(("answer", "of", "reason"), [
    (CLARIFY, "plan", "clarification_needed"), (CANNOT_PLAN, "plan", "plan_not_usable"),
    (CANNOT_DO, "task:1:1", "task_not_done"),
])  # fmt: skip
def test_an_honest_no_blocks_at_once(stack: Stack, answer: Any, of: str, reason: str) -> None:
    goal = planning(stack) if of == "plan" else running(stack)
    before = stack.status(goal)[0]
    call(stack, goal, answer, of)
    assert ask(stack, "use_run", goal) == "blocked" and last(stack, goal) == ("blocked", reason, before)


def test_a_tool_request_in_the_last_call_blocks(stack: Stack) -> None:
    goal = running(stack, plan(task(1, calls=1)))
    call(stack, goal, SUMMARY, "task:1:1")
    assert ask(stack, "use_run", goal) == "blocked" and last(stack, goal) == ("blocked", "task_not_done", "running")
    assert stack.rows(goal, "SELECT decision, reason FROM policy_decisions WHERE goal_id = :g") == [("deny", "not_permitted")]


@pytest.mark.parametrize("bad", [
    {"kind": "tool_request", "tool": "send_email", "arguments": {}},
    ACCOUNTS | {"arguments": {"limit": 21}}, SUMMARY | {"arguments": {"goal_id": "x"}}, {"kind": "finish", "result": "won"}, {"x": 1},
])  # fmt: skip
def test_two_useless_steps_block_the_task(stack: Stack, bad: Any) -> None:
    goal = running(stack)
    for n in (1, 2):
        call(stack, goal, bad, "task:1:1", n)
        assert ask(stack, "use_run", goal) == "refused"
        assert ask(stack, "use_run", goal) == ask(stack, "run_tool", goal) == "nothing_due"
    assert ask(stack, "reserve_run", goal) == "blocked" and last(stack, goal) == ("blocked", "task_not_done", "running")
    assert stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g") == []


# ---- at most five calls, and the agent side cannot start the count again (N4-40, SR-143) --------------------------------


def _stopped(stack: Stack, goal: GoalRef, of: str, first: int = 1, count: int = MAX_CALLS_PER_PHASE) -> None:
    for n in range(first, first + count):
        call(stack, goal, "stopped", of, n)
        assert ask(stack, "use_run", goal) == "nothing_due"


def _used_up(stack: Stack, goal: GoalRef, status: str) -> None:
    n = len(runs(stack, goal))
    assert ask(stack, "reserve_run", goal) == "blocked"
    assert last(stack, goal) == ("blocked", "model_not_available", status) and len(runs(stack, goal)) == n


def test_the_sixth_call_is_never_made(stack: Stack) -> None:
    goal = planning(stack)
    entered = stack.rows(goal, "SELECT status_entered_at FROM goals WHERE id = :g")
    _stopped(stack, goal, "plan")
    assert stack.rows(goal, "SELECT status_entered_at FROM goals WHERE id = :g") == entered  # what the count starts from
    _used_up(stack, goal, "planning")
    assert counters(stack, goal) == 5 * 410


def test_a_good_plan_starts_no_new_count_for_a_phase(stack: Stack) -> None:
    """Four stops, then a plan: the transition starts the count of the tasks, which had no call before."""
    goal = planning(stack)
    _stopped(stack, goal, "plan", count=4)
    call(stack, goal, plan(task(1), task(2)), run_no=5)
    assert ask(stack, "use_run", goal) == "used"
    _stopped(stack, goal, "task:1:1")
    _used_up(stack, goal, "running")


def test_a_budget_pause_starts_no_new_count_without_a_person(stack: Stack) -> None:
    """The money of the goal ends at the third call. Nothing that the system does leads back to work."""
    goal = planning(stack, limit=3 * 410 - 1)
    _stopped(stack, goal, "plan", count=2)
    assert ask(stack, "reserve_run", goal) == "paused_budget"
    assert last(stack, goal) == ("paused_budget", "budget_not_available", "planning")
    for name in RUNS:
        assert ask(stack, name, goal) == ("nothing_open" if name == "settle_run" else "stale")
    assert run_activity(stack, "expire_budget_pause", goal, row_version=3).outcome == "stale"
    assert run_activity(stack, "start_planning", goal, row_version=3).outcome == "stale"
    assert stack.status(goal) == ("paused_budget", 3) and len(runs(stack, goal)) == 2


def test_a_suspension_counts_and_a_persons_pause_does_not(stack: Stack) -> None:
    goal = planning(stack)
    _stopped(stack, goal, "plan", count=4)
    stack.set_tenant(goal.tenant_id, "suspended")
    stack.set_tenant(goal.tenant_id, "active")
    _stopped(stack, goal, "plan", 5, 1)
    stack.command(goal, "pause")
    stack.command(goal, "resume")
    _stopped(stack, goal, "plan", 6)
    _used_up(stack, goal, "planning")


def test_every_transition_and_nothing_else_moves_the_start_of_the_count(stack: Stack) -> None:
    """The second condition of the ruling (review section 7.4)."""
    def entered(goal: GoalRef) -> Any:
        ((when,),) = stack.rows(goal, "SELECT status_entered_at FROM goals WHERE id = :g")
        return when

    seen: Counter[str] = Counter()

    def check(goal: GoalRef, step: Callable[[], Any]) -> None:
        version, when = stack.status(goal)[1], entered(goal)
        step()
        after, now = stack.status(goal)[1], entered(goal)
        assert (now > when if when else now) if after > version else now == when
        if after > version:
            seen[stack.events(goal)[-1].split(":")[1]] += 1

    def act(goal: GoalRef, name: str, **more: int) -> None:
        check(goal, lambda: run_activity(stack, name, goal, **more))

    for limit, answer, end in ((50_000, PLAN, "budget"), (50_000, CLARIFY, ""), (409, None, "expire"), (50_000, None, "fail")):
        goal = stack.goal(limit=limit)
        act(goal, "start_planning", row_version=1)
        act(goal, "reserve_run")
        if answer:
            claim(stack, goal, "plan", 1)
            finish(stack, goal, "plan", 1, answer)
            act(goal, "settle_run")
            act(goal, "use_run")
        if end == "budget":
            stack.set_goal(goal, "max_model_spend_minor = 409")
            act(goal, "reserve_run")
        elif end == "expire":
            stack.set_goal(goal, "status_entered_at = now() - interval '8 days'")
            act(goal, "expire_budget_pause", row_version=3)
        elif end == "fail":
            stack.set_goal(goal, "deadline = now()")
            act(goal, "fail_goal", row_version=2)
        for name in RUNS:
            act(goal, name)
    assert seen.keys() == {"goal.planning_started", "goal.plan_accepted", "goal.blocked", "goal.budget_paused", "goal.budget_expired",
                           "goal.failed"}  # fmt: skip


# ---- tools ---------------------------------------------------------------------------------------------------------


def test_the_tasks_one_after_the_other(stack: Stack) -> None:
    goal = running(stack)
    for phase, answer, used, tool in (
        ("task:1:1", ACCOUNTS, "tool_due", True), ("task:1:2", SUMMARY, "tool_due", True), ("task:1:3", DONE, "used", False),
        ("task:2:1", SUMMARY, "tool_due", True), ("task:2:2", {"kind": "finish", "result": "nothing_found"}, "used", False),
    ):  # fmt: skip
        assert ask(stack, "run_tool", goal) == "nothing_due"
        call(stack, goal, answer, phase)
        assert ask(stack, "reserve_run", goal) == "ready"
        assert ask(stack, "use_run", goal) == used
        if tool:
            assert ask(stack, "use_run", goal) == "tool_due" and ask(stack, "reserve_run", goal) == "ready"  # a restarted workflow
            assert ask(stack, "run_tool", goal) == "tool_done"
        before = stack.image(goal)
        assert ask(stack, "use_run", goal) == ask(stack, "run_tool", goal) == "nothing_due" and stack.image(goal) == before
    assert ask(stack, "reserve_run", goal) == "nothing_due"
    assert stack.status(goal) == ("running", 3)  # never completed (OD-7)
    assert [r.phase for r in stack.rows(goal, "SELECT phase FROM tool_calls WHERE goal_id = :g ORDER BY phase")] == [
        "task:1:1", "task:1:2", "task:2:1"]  # fmt: skip


@pytest.mark.parametrize(("change", "want", "reason"), [
    ("pause", "stale", "goal_not_active"), ("cancel", "stale", "goal_not_active"), ("suspended", "tenant_not_active", "goal_not_active"),
    ("late", "stale", "goal_not_active"), ("held", "held", "goal_not_active"), ("roles", "tool_denied", "not_permitted"),
    ("old", "tool_denied", "run_not_valid"),
])  # fmt: skip
def test_a_change_after_the_first_decision_stops_the_tool(stack: Stack, change: str, want: str, reason: str) -> None:
    goal = tool_due(stack, roles=["business_owner"])
    {
        "suspended": lambda: stack.set_tenant(goal.tenant_id, "suspended"), "held": lambda: stack.quarantine(goal),
        "late": lambda: stack.set_goal(goal, "deadline = now()"), "roles": lambda: stack.set_goal(goal, "requested_roles = '{}'"),
        "old": lambda: age(stack, goal, 451),
    }.get(change, lambda: stack.command(goal, change))()  # fmt: skip
    assert ask(stack, "run_tool", goal) == want
    before = stack.image(goal)
    ask(stack, "run_tool", goal)
    assert stack.image(goal) == before and stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g") == []
    decided = "SELECT decision_phase, decision, reason FROM policy_decisions WHERE goal_id = :g ORDER BY created_at"
    assert stack.rows(goal, decided) == [("request", "allow", None), ("pre_dispatch", "deny", reason)]


def test_after_a_long_pause_the_step_is_asked_again_and_not_counted(stack: Stack) -> None:
    """N4-39, also if the tool was never looked at, or if ``run_tool`` came too late."""
    for moment in ("request", "run_tool", "not used"):
        goal = running(stack)
        call(stack, goal, ACCOUNTS, "task:1:1")
        if moment != "not used":
            assert ask(stack, "use_run", goal) == "tool_due"
        age(stack, goal, 451)
        if moment == "run_tool":
            assert ask(stack, "run_tool", goal) == "tool_denied"
        for n in (2, 3):
            call(stack, goal, BAD, "task:1:1", n)
        assert ask(stack, "reserve_run", goal) == "blocked", moment
        assert last(stack, goal)[1] == "task_not_done" and stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g") == []


def test_a_plan_is_used_after_a_day(stack: Stack) -> None:
    goal = planning(stack)
    call(stack, goal, PLAN)
    age(stack, goal, 86_400)
    assert ask(stack, "reserve_run", goal) == "ready" and ask(stack, "use_run", goal) == "used"


def test_a_tool_that_fails_is_a_counted_attempt_and_no_endless_retry(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """Its second decision is not kept: the read did not happen. The log has IDs and a fixed text."""
    goal = running(stack)
    stack.set_goal(goal, "goal_spec = '{\"target\": \"synthetic-marker\"}'")
    for n in (1, 2):
        call(stack, goal, SUMMARY, "task:1:1", n)
        assert ask(stack, "use_run", goal) == "tool_due"
        assert ask(stack, "run_tool", goal) == "tool_denied" and ask(stack, "run_tool", goal) == "nothing_due"
        assert f"used:task:1:1:{n}" in stack.operations(goal)
    assert ask(stack, "reserve_run", goal) == "blocked" and last(stack, goal) == ("blocked", "task_not_done", "running")
    assert stack.rows(goal, "SELECT decision_phase FROM policy_decisions WHERE goal_id = :g") == [("request",)] * 2
    assert stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g") == []
    records = [r for r in caplog.records if r.getMessage() == "a tool failed"]
    assert len(records) == 2 and "synthetic-marker" not in str([r.__dict__ for r in caplog.records])


# ---- money, whatever the state is ------------------------------------------------------------------------------------


@pytest.mark.parametrize("why", ("pause", "cancel", "late", "suspended", "held"))
def test_a_lost_call_is_settled_and_the_goal_is_not_touched(stack: Stack, why: str) -> None:
    goal = planning(stack)
    run_activity(stack, "reserve_run", goal)
    claim(stack, goal, "plan", 1)
    age(stack, goal, 151)
    {
        "suspended": lambda: stack.set_tenant(goal.tenant_id, "suspended"), "held": lambda: stack.quarantine(goal),
        "late": lambda: stack.set_goal(goal, "deadline = now()"),
    }.get(why, lambda: stack.command(goal, why))()  # fmt: skip
    before = stack.image(goal)[:5]
    assert ask(stack, "settle_run", goal) == "unknown"
    assert stack.image(goal)[:5] == before and counters(stack, goal) == 410


def test_an_overrun_pauses_a_goal_at_work_and_no_other(stack: Stack) -> None:
    for command, want in ((None, ("paused_budget", 3)), ("pause", ("paused", 3)), ("cancel", ("cancelled", 3))):
        goal = planning(stack)
        run_activity(stack, "reserve_run", goal)
        claim(stack, goal, "plan", 1)
        with tenant_transaction(stack.owner, goal.tenant_id) as c:  # as if a price had changed
            c.execute(text("UPDATE agent_runs SET estimate_minor = 1 WHERE goal_id = :g"), {"g": goal.goal_id})
        finish(stack, goal, "plan", 1, PLAN)
        if command:
            stack.command(goal, command)
        assert ask(stack, "settle_run", goal) == "overrun" and stack.status(goal) == want
        if command is None:
            assert last(stack, goal) == ("paused_budget", "cost_overrun", "planning")


# ---- seven days (section 11) --------------------------------------------------------------------------------------------


def test_the_budget_pause_ends_after_seven_days_on_database_time(stack: Stack) -> None:
    def paused(entered: str) -> GoalRef:
        goal = planning(stack, limit=409)
        assert ask(stack, "reserve_run", goal) == "paused_budget"
        stack.set_goal(goal, f"status_entered_at = now() - interval '{entered}'")
        return goal

    def expire(goal: GoalRef, version: int = 3) -> str:
        return str(run_activity(stack, "expire_budget_pause", goal, row_version=version).outcome)

    early, suspended = paused("6 days 23:59:50"), paused("8 days")
    stack.set_tenant(suspended.tenant_id, "suspended")
    for goal, want in ((early, "stale"), (suspended, "tenant_not_active")):
        before = stack.image(goal)
        assert expire(goal) == want and stack.image(goal) == before
    for status in ("planning", "paused", "blocked"):
        goal = paused("8 days")
        stack.force(goal, status)
        assert expire(goal) == "stale"
    late, held = paused("7 days"), paused("7 days")
    stack.set_goal(late, "deadline = now()")  # the deadline does not end this state
    stack.quarantine(held)
    assert expire(late, 2) == "stale" and run_activity(stack, "fail_goal", late, row_version=3).outcome == "stale"
    for goal in (late, held):
        assert expire(goal) == "applied" and expire(goal) == "repeated"
        assert last(stack, goal) == ("cancelled", "budget_pause_expired", None)


# ---- what leaves an activity ------------------------------------------------------------------------------------------------


def test_the_fault_points_are_called_in_order_and_only_for_a_change(stack: Stack) -> None:
    seen: list[str] = []

    class Look(NoFaults):
        def at(self, point: str, subject: uuid.UUID | None = None) -> None:
            assert subject is not None and point in FAULT_POINTS
            seen.append(point)

    def points(name: str, goal: GoalRef) -> list[str]:
        seen.clear()
        ask(stack, name, goal, faults=Look())
        return [p.removeprefix(f"{name}_") for p in seen]

    every = ["kill_before_transaction", "hold_before_transaction", "slow", "kill_before_commit", "kill_after_commit"]
    goal = planning(stack)
    assert points("settle_run", goal) == points("use_run", goal) == points("run_tool", goal) == every[:2]
    assert points("reserve_run", goal) == every
    claim(stack, goal, "plan", 1)
    finish(stack, goal, "plan", 1, PLAN)
    assert points("settle_run", goal) == points("use_run", goal) == every
    call(stack, goal, ACCOUNTS, "task:1:1")
    assert points("use_run", goal) == points("run_tool", goal) == every


@pytest.mark.parametrize(("name", "point"), [(n, p) for n in RUNS for p in ("slow", "kill_before_commit")])
def test_an_error_before_the_commit_keeps_nothing(stack: Stack, name: str, point: str) -> None:
    class Fail(NoFaults):
        def at(self, at: str, subject: uuid.UUID | None = None) -> None:
            if at == f"{name}_{point}":
                raise RuntimeError("synthetic")

    goal = tool_due(stack) if name == "run_tool" else planning(stack)
    if name == "use_run":
        call(stack, goal, PLAN)
    elif name == "settle_run":
        run_activity(stack, "reserve_run", goal)
    before, used = stack.image(goal), counters(stack, goal)
    with pytest.raises(RuntimeError):
        ask(stack, name, goal, faults=Fail())
    assert stack.image(goal) == before and counters(stack, goal) == used


def test_only_codes_and_ids_come_back(stack: Stack) -> None:
    """No amount, tool, plan or text (section 13)."""
    goal = running(stack, intent="synthetic-marker")
    said = []
    for answer, phase in ((ACCOUNTS, "task:1:1"), (DONE, "task:1:2")):
        said.append(run_activity(stack, "reserve_run", goal))
        claim(stack, goal, phase, 1)
        said.append(run_activity(stack, "settle_run", goal))
        finish(stack, goal, phase, 1, answer)
        said += [run_activity(stack, name, goal) for name in ("settle_run", "use_run", "run_tool")]
    for one in said:
        value = {k: v for k, v in json.loads(one.model_dump_json()).items() if v is not None}
        assert value.keys() <= {"outcome", "phase", "run_no", "seconds"} and re.fullmatch(r"[a-z_]+", value["outcome"])


# ---- fifty goals at once --------------------------------------------------------------------------------------------------------


def test_fifty_reservations_at_once_stay_under_the_cap_and_inside_the_time_limit(stack: Stack, record_property: Any) -> None:
    """The month row is held until the commit, so the transactions queue. Their limit is 5 s."""
    tenant = stack.tenant()
    goals = [planning(stack, tenant=tenant) for _ in range(50)]
    not_at_midnight()
    with tenant_transaction(stack.owner, tenant) as c:  # room for 20 calls and one paisa less than a 21st
        start = c.execute(text("SELECT date_trunc('day', now() AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'")).scalar_one()
        c.execute(text("INSERT INTO spend_days (tenant_id, window_start, used_minor) VALUES (:t, :s, :u)"),
                  {"t": tenant, "s": start, "u": 200_000 - 21 * 410 + 1})  # fmt: skip
    took: list[float] = []
    ready = threading.Barrier(50)

    def reserve(goal: GoalRef) -> str:
        ready.wait()
        begin = time.monotonic()
        answer = ask(stack, "reserve_run", goal, engine=wide)
        took.append(time.monotonic() - begin)
        return answer

    wide = stack.wide_engine(50)
    try:
        with ThreadPoolExecutor(50) as pool:
            answers = Counter(pool.map(reserve, goals))
    finally:
        wide.dispose()
    assert answers == {"reserved": 20, "paused_budget": 30} and counters(stack, goals[0]) == 200_000 - 410 + 1
    record_property("median_seconds", round(median(took), 2))
    record_property("longest_seconds", round(max(took), 2))
    assert max(took) < 5
