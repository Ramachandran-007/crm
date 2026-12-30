"""A good plan that costs more than is left (S04 design section 5.5; N4-41 to N4-52): the goal pauses and keeps the paid answer.

First what may not happen: money as the reason of a plan that has another fault, a second call, a second use, work without a person.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any

import pytest
from agent_testkit import ACCOUNTS, age, call, plan, task
from orchestrator_testkit import NoFaults, Stack, not_at_midnight, run_activity
from sqlalchemy import Engine, event, text
from test_model_activities_db import ELSEWHERE, PLAN, RUNS, ask, counters, last, planning, runs

from revenueos_contracts import (
    MAX_CALLS_PER_PHASE,
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    SPEND_WINDOW_TZ,
    GoalRef,
    PlanV1,
    plan_budget_minor,
    read_plan_answer,
)
from revenueos_orchestrator.runs import canonical
from revenueos_persistence import tenant_transaction
from revenueos_persistence.goal_writes import change_status

COST, CALL = 2_460, 5  # paise: ``PLAN``, and a planning call of ``agent_testkit.call``
LIMITS = ("goal", "tenant_day", "global_month")
TOO_DEAR = "a plan costs more than is left"
PAUSED = ("paused_budget", "budget_not_available", "planning")


@pytest.fixture(autouse=True)
def _month_as_before(stack: Stack) -> Iterator[None]:
    """All tests of the session share the row of the month. The bookings of the test go too, so the month is not the sum of the
    ledger afterwards; no test of this package compares them."""
    sql = "SELECT window_start, used_minor FROM spend_months"
    with stack.app.connect() as c:
        before = {r.window_start: r.used_minor for r in c.execute(text(sql))}
    yield
    with stack.app.begin() as c:
        for month in c.execute(text(sql)).all():
            c.execute(text("UPDATE spend_months SET used_minor = :u WHERE window_start = :w"),
                      {"u": before.get(month.window_start, 0), "w": month.window_start})  # fmt: skip


def _month(stack: Stack) -> int:
    with stack.app.connect() as c:  # only this role sees the table
        return int(c.execute(text("SELECT coalesce(sum(used_minor), 0) FROM spend_months")).scalar_one())


def leave(stack: Stack, goal: GoalRef, which: str, paise: int) -> None:
    """From now on ``which`` is the lowest limit, with exactly so much left."""
    if which == "goal":
        spent = """(SELECT coalesce(sum(coalesce(s.charged_minor, r.estimate_minor)), 0) FROM agent_runs r
                      LEFT JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no) WHERE r.goal_id = :g)"""
        stack.set_goal(goal, f"max_model_spend_minor = :p + {spent}", p=paise)
        return
    unit, table, cap = {
        "tenant_day": ("day", "spend_days", SPEND_CAP_PER_TENANT_DAY_MINOR),
        "global_month": ("month", "spend_months", SPEND_CAP_GLOBAL_MONTH_MINOR),
    }[which]
    not_at_midnight()
    start = f"date_trunc('{unit}', now() AT TIME ZONE '{SPEND_WINDOW_TZ}') AT TIME ZONE '{SPEND_WINDOW_TZ}'"
    key, value = ("tenant_id, ", ":t, ") if which == "tenant_day" else ("", "")
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        c.execute(text(f"INSERT INTO {table} ({key}window_start) SELECT {value}{start} ON CONFLICT DO NOTHING"), {"t": goal.tenant_id})
        done = c.execute(text(f"UPDATE {table} SET used_minor = :u WHERE window_start = {start}"), {"u": cap - paise})
        assert done.rowcount == 1


def paused(stack: Stack, which: str = "goal", paise: int = COST - 1, answer: Any = PLAN, **kw: Any) -> GoalRef:
    """A goal that has paid for a plan and has ``paise`` left."""
    goal = planning(stack, **kw)
    call(stack, goal, answer)
    leave(stack, goal, which, paise)
    assert ask(stack, "use_run", goal) == "paused_budget"
    return goal


def resume(stack: Stack, goal: GoalRef) -> None:
    stack.command(goal, "resume")
    assert stack.status(goal)[0] == "planning"


def plans(stack: Stack, goal: GoalRef) -> int:
    return len(stack.rows(goal, "SELECT 1 FROM goal_plans WHERE goal_id = :g"))


def spent(stack: Stack, goal: GoalRef) -> Any:
    return stack.rows(goal, "SELECT run_no, outcome, charged_minor FROM usage_settlements WHERE goal_id = :g ORDER BY run_no")


def limits_in(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.__dict__["limit_kind"] for r in caplog.records if r.getMessage() == TOO_DEAR]


# ---- the borders, for each of the three limits (N4-41) --------------------------------------------------------------


def test_what_the_plan_of_these_tests_costs() -> None:
    raw = canonical(json.dumps(PLAN))
    read = None if raw is None else read_plan_answer(raw)
    assert isinstance(read, PlanV1) and plan_budget_minor(read) == COST


@pytest.mark.parametrize("which", LIMITS)
@pytest.mark.parametrize("before_the_call", (414, 415, 2_464, 2_465))
def test_a_plan_runs_only_if_its_whole_cost_is_left(
    stack: Stack, which: str, before_the_call: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    goal = planning(stack)
    leave(stack, goal, which, before_the_call)
    call(stack, goal, PLAN)
    used, month = counters(stack, goal), _month(stack)
    enough = before_the_call - CALL >= COST
    assert ask(stack, "use_run", goal) == ("used" if enough else "paused_budget")
    if enough:
        assert stack.status(goal) == ("running", 3) and plans(stack, goal) == 1 and "used:plan:1" in stack.operations(goal)
    else:
        assert last(stack, goal) == PAUSED and stack.operations(goal) == ["budget_paused:2", "planning:1"]
        assert stack.events(goal) == ["1:goal.created", "2:goal.planning_started", "3:goal.budget_paused"]
        assert plans(stack, goal) == 0 and stack.rows(goal, "SELECT 1 FROM tool_calls WHERE goal_id = :g") == []
        assert stack.rows(goal, "SELECT 1 FROM policy_decisions WHERE goal_id = :g") == []
    assert limits_in(caplog) == ([] if enough else [which])
    assert (counters(stack, goal), _month(stack)) == (used, month) and runs(stack, goal) == [("plan", 1)]  # nothing is booked


# ---- another fault comes first (N4-42) ------------------------------------------------------------------------------


@pytest.mark.parametrize("fault", ("too late", "not permitted", "not valid"))
def test_a_plan_with_another_fault_is_no_question_of_money(
    stack: Stack, fault: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    goal = planning(stack, roles=["agent"] if fault == "not permitted" else None)
    leave(stack, goal, "goal", 1_000)
    if fault == "too late":
        stack.set_goal(goal, "deadline = now() + interval '600 seconds'")  # the plan needs 900
    for n in (1, 2):
        call(stack, goal, PLAN | {"budget": 1} if fault == "not valid" else PLAN, run_no=n)
        assert ask(stack, "use_run", goal) == "refused" and stack.status(goal) == ("planning", 2)
    assert ask(stack, "reserve_run", goal) == "blocked"
    assert last(stack, goal) == ("blocked", "plan_not_usable", "planning") and limits_in(caplog) == []


def _of_another_release(stack: Stack, goal: GoalRef) -> None:
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        c.execute(text("UPDATE agent_runs SET release_hash = :h WHERE goal_id = :g"), {"h": "0" * 64, "g": goal.goal_id})


def test_a_plan_of_another_release_is_asked_for_again_and_not_counted(stack: Stack) -> None:
    goal = planning(stack)
    for n in range(1, 4):
        call(stack, goal, PLAN, run_no=n)
        leave(stack, goal, "goal", 1_000)
        _of_another_release(stack, goal)
        assert ask(stack, "use_run", goal) == "refused"
    call(stack, goal, PLAN, run_no=4)
    assert ask(stack, "use_run", goal) == "paused_budget"


# ---- resumes (N4-43 to N4-46) ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("which", LIMITS)
def test_resumes_that_come_too_early_cost_nothing_and_then_the_same_plan_runs(stack: Stack, which: str) -> None:
    goal = paused(stack, which, 410)
    money = (spent(stack, goal), counters(stack, goal), _month(stack))
    for n in range(5):
        resume(stack, goal)
        assert ask(stack, "reserve_run", goal) == "ready" and ask(stack, "use_run", goal) == "paused_budget"
        assert last(stack, goal) == PAUSED and len(runs(stack, goal)) == 1, n
        assert (spent(stack, goal), counters(stack, goal), _month(stack)) == money
    leave(stack, goal, which, COST)
    resume(stack, goal)
    assert ask(stack, "reserve_run", goal) == "ready" and ask(stack, "use_run", goal) == "used"
    assert stack.status(goal)[0] == "running" and runs(stack, goal) == [("plan", 1)] and plans(stack, goal) == 1
    assert [k for k in stack.operations(goal) if k.startswith("used:")] == ["used:plan:1"]
    names = Counter(e.split(":")[1] for e in stack.events(goal))
    assert (names["goal.budget_paused"], names["goal.resumed"], names["goal.plan_accepted"]) == (6, 6, 1)
    call(stack, goal, ACCOUNTS, "task:1:1")  # and it works


@pytest.mark.parametrize(("change", "counted"), [("deadline", True), ("right", True), ("release", False)])
def test_a_kept_plan_is_checked_again_after_the_resume(stack: Stack, change: str, counted: bool) -> None:
    goal = paused(stack)
    leave(stack, goal, "goal", 50_000)
    if change == "deadline":
        stack.set_goal(goal, "deadline = now() + interval '600 seconds'")
    elif change == "right":
        stack.set_goal(goal, "requested_roles = ARRAY['agent']")
    else:
        _of_another_release(stack, goal)
    resume(stack, goal)
    assert ask(stack, "reserve_run", goal) == "ready" and ask(stack, "use_run", goal) == "refused"
    assert plans(stack, goal) == 0 and stack.status(goal)[0] == "planning"
    call(stack, goal, "schema", run_no=2)  # a new call, and a counted attempt
    if counted:
        assert ask(stack, "reserve_run", goal) == "blocked" and last(stack, goal)[1] == "plan_not_usable"
    else:
        assert run_activity(stack, "reserve_run", goal).run_no == 3


def test_the_plan_is_no_counted_attempt(stack: Stack) -> None:
    goal = planning(stack)
    call(stack, goal, "schema")
    call(stack, goal, PLAN, run_no=2)
    leave(stack, goal, "goal", 1_000)
    assert ask(stack, "use_run", goal) == "paused_budget"
    resume(stack, goal)
    assert ask(stack, "use_run", goal) == "paused_budget"
    leave(stack, goal, "goal", COST)
    resume(stack, goal)
    assert ask(stack, "use_run", goal) == "used"


def test_the_last_call_of_a_state(stack: Stack) -> None:
    """Too expensive: it pauses, because no call is needed to go on. No use: it blocks, as before."""
    for answer, want in ((PLAN, "paused_budget"), ("stopped", "nothing_due")):
        goal = planning(stack)
        for n in range(1, MAX_CALLS_PER_PHASE):
            call(stack, goal, "stopped", run_no=n)
        call(stack, goal, answer, run_no=MAX_CALLS_PER_PHASE)
        leave(stack, goal, "goal", 1_000)
        assert ask(stack, "use_run", goal) == want
        if answer != PLAN:
            assert ask(stack, "reserve_run", goal) == "blocked"
            continue
        leave(stack, goal, "goal", COST)
        resume(stack, goal)
        assert ask(stack, "reserve_run", goal) == "ready" and ask(stack, "use_run", goal) == "used"
        assert len(runs(stack, goal)) == MAX_CALLS_PER_PHASE


# ---- once, and never without a person (N4-47, N4-48) ------------------------------------------------------------------


def test_many_attempts_at_once_pause_once(stack: Stack) -> None:
    goal = planning(stack)
    call(stack, goal, PLAN)
    leave(stack, goal, "goal", 1_000)
    with ThreadPoolExecutor(10) as pool:
        answers = Counter(pool.map(lambda _: ask(stack, "use_run", goal), range(10)))
    assert answers == {"paused_budget": 1, "stale": 9} and stack.status(goal) == ("paused_budget", 3)


def test_a_paused_goal_never_runs_without_a_person(stack: Stack) -> None:
    goal = paused(stack)
    leave(stack, goal, "goal", 50_000)
    before = stack.image(goal)
    for name in RUNS:
        assert ask(stack, name, goal) == ("nothing_open" if name == "settle_run" else "stale")
    assert run_activity(stack, "start_planning", goal, row_version=3).outcome == "stale"
    assert run_activity(stack, "expire_budget_pause", goal, row_version=3).outcome == "stale"
    assert stack.image(goal) == before
    resume(stack, goal)
    assert ask(stack, "use_run", goal) == "used" and ask(stack, "use_run", goal) == "nothing_due"
    assert plans(stack, goal) == 1


@pytest.mark.parametrize("name", ("pause", "cancel"))
def test_the_first_of_a_person_and_the_program_wins(stack: Stack, name: str) -> None:
    goal = planning(stack)
    call(stack, goal, PLAN)
    leave(stack, goal, "goal", 1_000)
    answers: list[str] = []
    late = threading.Thread(target=lambda: answers.append(ask(stack, "use_run", goal)))
    to = {"pause": "paused", "cancel": "cancelled"}[name]
    with tenant_transaction(stack.app, goal.tenant_id) as c:  # the person has the row
        assert change_status(c, goal.tenant_id, goal.goal_id, "planning", to, 2, "planning" if name == "pause" else None)
        payload = {"from_status": "planning", "to_status": to, "reason_code": "operator_request"}
        stack._event(c, goal, f"goal.{to}", 3, payload)
        late.start()
        late.join(1)
        assert late.is_alive()  # it waits for the goal
    late.join()
    assert answers == ["stale"] and stack.status(goal) == (to, 3) and stack.operations(goal) == ["planning:1"]

    goal = planning(stack)
    call(stack, goal, PLAN)
    leave(stack, goal, "goal", 1_000)
    refused: list[bool] = []

    def person() -> None:
        with tenant_transaction(stack.app, goal.tenant_id) as c:  # has read version 2
            refused.append(not change_status(c, goal.tenant_id, goal.goal_id, "planning", to, 2, "planning" if name == "pause" else None))

    waiting = threading.Thread(target=person)

    class Hold(NoFaults):
        def at(self, point: str, _subject: Any = None) -> None:
            if point == "use_run_kill_before_commit":
                waiting.start()
                waiting.join(1)
                assert waiting.is_alive()  # the command waits for the goal

    assert ask(stack, "use_run", goal, faults=Hold()) == "paused_budget"
    waiting.join()
    assert refused == [True] and last(stack, goal) == PAUSED and stack.status(goal) == ("paused_budget", 3)


# ---- the locks (N4-49; condition 3 of review section 31.3. The ledger itself refuses a second use in one transaction) -----------------------------------------------------


@pytest.mark.parametrize("which", ("tenant_day", "global_month"))
def test_the_money_of_another_goal_is_seen(stack: Stack, which: str) -> None:
    """Another transaction has the counter and takes one paisa of it."""
    goal = planning(stack)
    call(stack, goal, PLAN)
    leave(stack, goal, which, COST)
    table = {"tenant_day": "spend_days", "global_month": "spend_months"}[which]
    answers: list[str] = []
    use = threading.Thread(target=lambda: answers.append(ask(stack, "use_run", goal)))
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        now = f"window_start = (SELECT max(window_start) FROM {table})"
        assert c.execute(text(f"UPDATE {table} SET used_minor = used_minor + 1 WHERE {now}")).rowcount == 1
        use.start()
        use.join(1)
        assert use.is_alive()
    use.join()
    assert answers == ["paused_budget"]


@contextmanager
def _statements(engine: Engine) -> Iterator[list[str]]:
    seen: list[str] = []

    def note(_conn: Any, _cursor: Any, sql: str, *_rest: Any) -> None:
        seen.append(" ".join(sql.split()))

    event.listen(engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", note)


@pytest.mark.parametrize("paise", (COST, COST - 1))
def test_the_day_and_the_month_are_locked_last(stack: Stack, paise: int) -> None:
    goal = planning(stack)
    call(stack, goal, PLAN)
    leave(stack, goal, "goal", paise)
    with _statements(stack.app) as seen:
        assert ask(stack, "use_run", goal) == ("used" if paise == COST else "paused_budget")
    counted = [n for n, sql in enumerate(seen) if re.search(r"spend_(days|months)", sql)]
    locks = [n for n, sql in enumerate(seen) if re.search(r"FOR (UPDATE|SHARE|NO KEY UPDATE|KEY SHARE)", sql)]
    month = [n for n in locks if "spend_months" in seen[n]]
    assert len(month) == 1 and [n for n in locks if n > month[0]] == []  # goal, tenant and day come before it
    assert [n for n in locks if n in counted and "spend_days" in seen[n]][0] < month[0]
    gateway = [n for n, sql in enumerate(seen) if "policy_decisions" in sql]  # it has judged before any counter is touched
    assert gateway and max(gateway) < min(counted) and not any(sql.startswith("UPDATE spend_") for sql in seen)
    after = [sql.split(" (")[0].split(" SET")[0] for sql in seen[month[0] + 1 :] if not sql.startswith("SELECT")]
    writes = {"INSERT INTO goal_operations", "INSERT INTO goal_plans", "UPDATE goals", "INSERT INTO domain_events", "INSERT INTO outbox_events"}
    assert set(after) == (writes if paise == COST else writes - {"INSERT INTO goal_plans"})


# ---- not known, not told, and the end (N4-50 to N4-52) ------------------------------------------------------------------


def test_another_time_zone_pauses_and_changes_no_counter(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    goal = planning(stack)
    call(stack, goal, PLAN)
    used, month = counters(stack, goal), _month(stack)
    assert ask(stack, "use_run", goal, tz=ELSEWHERE) == "paused_budget" and last(stack, goal) == PAUSED
    assert limits_in(caplog) == ["window_conflict"] and (counters(stack, goal), _month(stack)) == (used, month)
    resume(stack, goal)
    assert ask(stack, "use_run", goal) == "used" and len(runs(stack, goal)) == 1


def test_no_amount_and_no_limit_leaves_our_own_log(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    goal = planning(stack)
    call(stack, goal, PLAN)
    leave(stack, goal, "tenant_day", 1_000)
    answer = run_activity(stack, "use_run", goal)
    assert {k: v for k, v in answer.model_dump().items() if v is not None} == {"outcome": "paused_budget"}
    told = str(stack.rows(goal, "SELECT payload::text FROM domain_events WHERE aggregate_id = :g AND aggregate_version = 3"))
    assert not any(word in told for word in ("limit", "day", "month", "minor", "2460", "1000"))
    (record,) = [r for r in caplog.records if r.getMessage() == TOO_DEAR]
    ours = {k: v for k, v in record.__dict__.items() if k in ("event", "goal_id", "phase", "run_no", "limit_kind")}
    assert ours == {"event": "use_run", "goal_id": str(goal.goal_id), "phase": "plan", "run_no": 1, "limit_kind": "tenant_day"}
    assert not any(k.endswith("_minor") for k in record.__dict__)


@pytest.mark.parametrize("end", ("cancel", "seven days"))
def test_an_unused_answer_does_nothing_after_the_end(stack: Stack, end: str) -> None:
    goal = paused(stack)
    money = (spent(stack, goal), counters(stack, goal))
    if end == "cancel":
        stack.command(goal, "cancel")
    else:
        age(stack, goal, 7 * 86_400)
        assert run_activity(stack, "expire_budget_pause", goal, row_version=3).outcome == "applied"
    assert stack.status(goal) == ("cancelled", 4)
    before = stack.image(goal)
    for name in RUNS:
        assert ask(stack, name, goal) == ("nothing_open" if name == "settle_run" else "stale")
    assert stack.image(goal) == before and (spent(stack, goal), counters(stack, goal)) == money == ([(1, "measured", CALL)], CALL)


def test_each_pause_has_its_own_seven_days(stack: Stack) -> None:
    goal = paused(stack)
    age(stack, goal, 7 * 86_400 - 60)
    resume(stack, goal)
    assert ask(stack, "use_run", goal) == "paused_budget"
    assert run_activity(stack, "expire_budget_pause", goal, row_version=5).outcome == "stale"


def test_the_smallest_plan_costs_one_call(stack: Stack) -> None:
    """So the 410 paise that a resume asks for are never too many (section 11)."""
    goal = paused(stack, paise=409, answer=plan(task(1, calls=1)))
    leave(stack, goal, "goal", 410)
    resume(stack, goal)
    assert ask(stack, "use_run", goal) == "used"
