"""The ledger under load: S04-SEC-16 as the implementer sees it. Each job is a transaction on a connection of its own."""

from __future__ import annotations

import random
import statistics
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from typing import Any

import pytest
from conftest import Clock
from sqlalchemy import exc, text
from test_check_budget_db import check as check_plan
from usage_testkit import EST, NOON, Stack, day_of, month_of, reserve_on, together

from revenueos_contracts import (
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_GOAL_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    GoalRef,
)
from revenueos_persistence import tenant_transaction
from revenueos_usage import Existing, NothingOpen, NotYet, Refused, Reserved, Settlement, ledger

PARALLEL = 50
GOAL_CAP, DAY_CAP, MONTH_CAP = SPEND_CAP_PER_GOAL_MINOR, SPEND_CAP_PER_TENANT_DAY_MINOR, SPEND_CAP_GLOBAL_MONTH_MINOR


def kinds(answers: list[Any]) -> dict[str, int]:
    return dict(Counter(type(a).__name__ for a in answers))


def race(stack: Stack, goals: list[GoalRef], label: str) -> list[Any]:
    """All goals reserve at once, each on an open connection. Prints the measured times (``pytest -s``)."""
    times: list[int] = []

    def job(goal: GoalRef) -> Any:
        started = time.perf_counter_ns()
        try:
            return stack.reserve(goal)
        finally:
            times.append(time.perf_counter_ns() - started)

    started = time.perf_counter_ns()
    answers = together([partial(job, goal) for goal in goals])
    wall = time.perf_counter_ns() - started
    print(f"\n{label}: {kinds(answers)} wall {wall // 10**6} ms, median {int(statistics.median(times)) // 10**6} ms,"
          f" max {max(times) // 10**6} ms")
    return answers


@pytest.mark.parametrize("missing", [0, 1])  # one paisa less: one call fewer
@pytest.mark.parametrize("limit", ["tenant_day", "global_month"])
def test_50_goals_never_go_over_a_cap(stack: Stack, limit: str, missing: int) -> None:
    fit = 10
    if limit == "tenant_day":
        tenant = stack.tenant()
        goals = [stack.goal(tenant) for _ in range(PARALLEL)]
        stack.set_counters(tenant, day=DAY_CAP - fit * EST + missing)
    else:
        goals = [stack.goal() for _ in range(PARALLEL)]
        stack.set_counters(goals[0].tenant_id, month=MONTH_CAP - fit * EST + missing)
    answers = race(stack, goals, f"{limit}, {missing} paise missing")
    assert kinds(answers) == {"Reserved": fit - missing, "Refused": PARALLEL - fit + missing}
    assert {a.limit_kind for a in answers if isinstance(a, Refused)} == {limit}
    left = EST - 1 if missing else 0
    used, cap = (stack.day(goals[0].tenant_id), DAY_CAP) if limit == "tenant_day" else (stack.month(), MONTH_CAP)
    assert cap - used == left


@pytest.mark.parametrize("limit", ["goal", "customer"])
def test_50_reservations_of_one_goal_give_one_run(stack: Stack, limit: str) -> None:
    goal = stack.goal(limit=EST) if limit == "customer" else stack.goal()
    if limit == "goal":
        stack.use(goal, GOAL_CAP - EST)
    answers = race(stack, [goal] * PARALLEL, f"one goal, lowest limit: {limit}")
    assert kinds(answers) == {"Reserved": 1, "Existing": PARALLEL - 1}
    assert stack.day(goal.tenant_id) == stack.month() == EST


@pytest.mark.parametrize("missing", [0, 1])
@pytest.mark.parametrize("limit", ["goal", "customer"])
def test_50_reserve_and_settle_of_one_goal_never_go_over_its_cap(stack: Stack, limit: str, missing: int) -> None:
    """Each job reserves, and settles what it reserved as lost: so the goal's own cap is what ends it."""
    fit = 10
    goal = stack.goal(limit=fit * EST - missing) if limit == "customer" else stack.goal()
    if limit == "goal":
        stack.use(goal, GOAL_CAP - fit * EST + missing)

    def job(phase: str) -> Any:
        while isinstance(answer := stack.reserve(goal, phase), Existing):
            time.sleep(random.random() * 0.05)
        if isinstance(answer, Reserved):
            stack.claim(goal, phase, answer.run_no)
            stack.age(goal, 150)
            assert isinstance(stack.settle(goal), Settlement)
        return answer

    answers = together([partial(job, f"task:{i % 11 + 1}:{i % 3 + 1}") for i in range(PARALLEL)])
    assert kinds(answers) == {"Reserved": fit - missing, "Refused": PARALLEL - fit + missing}
    assert stack.day(goal.tenant_id) == stack.month() == (fit - missing) * EST


def test_50_reservations_below_every_cap_all_succeed(stack: Stack) -> None:
    """The first of a new day and month: all of them want to add the same counter rows."""
    goals = [stack.goal() for _ in range(PARALLEL)]
    answers = race(stack, goals, "no cap reached")
    assert kinds(answers) == {"Reserved": PARALLEL}
    assert stack.month() == PARALLEL * EST


def test_the_first_reservations_of_a_month_add_one_row(stack: Stack, clock: Clock) -> None:
    clock.now = NOON + timedelta(days=62 + random.randrange(10**4) * 40)  # a month without a row
    tenant = stack.tenant()
    goals = [stack.goal(tenant) for _ in range(25)] + [stack.goal() for _ in range(25)]
    assert kinds(together([partial(stack.reserve, g) for g in goals])) == {"Reserved": PARALLEL}
    assert stack.month(clock.now) == PARALLEL * EST
    assert stack.day(tenant, clock.now) == 25 * EST


def test_50_settlements_of_one_call_book_once(stack: Stack) -> None:
    goal = stack.goal()
    stack.reserve(goal)
    stack.claim(goal)
    stack.finish(goal)
    assert kinds(together([partial(stack.settle, goal)] * PARALLEL)) == {"Settlement": 1, "NothingOpen": PARALLEL - 1}
    assert stack.day(goal.tenant_id) == stack.month() == 5


def test_a_claim_and_a_settlement_at_once_exactly_one_wins(stack: Stack) -> None:
    tenant, seen = stack.tenant(), Counter[str]()
    for _ in range(60):
        goal = stack.goal(tenant)
        stack.reserve(goal)
        claim, settled = together([partial(stack.claim, goal), partial(stack.settle, goal)])
        if claim is None:
            assert isinstance(settled, NotYet), settled
            seen["claimed"] += 1
        else:
            assert isinstance(claim, exc.DBAPIError), claim
            assert settled == Settlement("plan", 1, "not_started", EST, 0)
            seen["settled"] += 1
    print(f"\nclaim against settle: {dict(seen)}")
    assert stack.day(tenant) == stack.ledger(tenant) == seen["claimed"] * EST


@pytest.mark.parametrize("step", ["reserve", "settle", "check_budget"])
def test_the_month_is_not_touched_while_the_day_is_waited_for(stack: Stack, step: str) -> None:
    """The lock order. Whoever waits for a day while it holds the month stops all tenants."""
    goal, other = stack.goal(), stack.goal()
    if step == "settle":
        stack.reserve(goal)
        stack.claim(goal)
        stack.finish(goal)
    stack.set_counters(goal.tenant_id, day=EST if step == "settle" else 0)
    waits = text("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND datname = current_database()")

    def during() -> Any:
        with tenant_transaction(stack.app, goal.tenant_id) as holder:
            holder.execute(text("SELECT 1 FROM spend_days WHERE window_start = :w FOR UPDATE"), {"w": day_of(NOON)})
            until = time.monotonic() + 10
            while time.monotonic() < until and not holder.execute(waits).scalar_one():
                holder.execute(text("SELECT pg_stat_clear_snapshot()"))
                time.sleep(0.01)
            assert holder.execute(waits).scalar_one() == 1
            with tenant_transaction(stack.app, other.tenant_id) as c:
                sql = "SELECT 1 FROM spend_months WHERE window_start = :w FOR UPDATE NOWAIT"
                return c.execute(text(sql), {"w": month_of(NOON)}).scalar_one()

    def waiting() -> Any:
        time.sleep(0.2)
        if step == "check_budget":
            return check_plan(stack, goal)
        return stack.reserve(goal) if step == "reserve" else stack.settle(goal)

    free, done = together([during, waiting])
    assert free == 1
    assert isinstance(done, {"reserve": Reserved, "settle": Settlement, "check_budget": type(None)}[step]), done


def test_a_random_mix_ends_with_counters_equal_to_the_ledger(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Five tenants, 25 goals, 50 threads, three days in two months, with rollbacks. No deadlock."""
    moments = [NOON, NOON + timedelta(days=1), NOON + timedelta(days=5)]
    tenants = [stack.tenant() for _ in range(5)]
    goals = [stack.goal(tenants[i % 5]) for i in range(25)]
    for now in moments:
        stack.set_counters(tenants[0], month=0, now=now)
    monkeypatch.setattr(ledger, "_database_time", lambda conn: random.choice(moments))
    phases = ["plan", *(f"task:{task}:1" for task in range(1, 7))]
    seen: Counter[str] = Counter()

    def agent(goal: GoalRef, dice: random.Random) -> None:
        """Claims what is open, and finishes it cheaper, dearer or never."""
        found = stack.rows(goal.tenant_id, "SELECT phase, run_no FROM agent_runs LEFT JOIN model_calls c"
                           " USING (tenant_id, goal_id, phase, run_no) WHERE goal_id = :g AND c.run_no IS NULL", g=goal.goal_id)
        for phase, no in found:
            stack.claim(goal, phase, no)
            if dice.random() < 0.3:
                stack.age(goal, 150)
                return
            tokens = dice.choice([(100, 100), (24_576, 4_096), (24_576, 4_096), (None, None), (10**9, 1)])
            stack.finish(goal, tokens, dice.choice(["valid", "invalid", "stopped"]), phase, no)

    def rolled_back(goal: GoalRef) -> None:
        with stack.app.connect() as c, c.begin() as transaction:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(goal.tenant_id)})
            reserve_on(c, goal)
            transaction.rollback()

    def thread(seed: int) -> None:
        dice = random.Random(seed)
        for _ in range(12):
            goal = dice.choice(goals)
            steps: list[Callable[[], Any]] = [
                partial(stack.reserve, goal, dice.choice(phases), dice.choice([EST, 100])),
                partial(agent, goal, dice), partial(stack.settle, goal), partial(rolled_back, goal), partial(check_plan, stack, goal),
            ]  # fmt: skip
            step = dice.choices(steps, (3, 4, 1, 1, 1))[0]
            try:
                answer = step()
            except exc.DBAPIError as e:
                # The agent role lost against a settlement or another claim. Nothing else may fail, a deadlock least of all.
                state = getattr(e.orig, "sqlstate", None)
                assert step is steps[1] and state in ("42501", "23505"), e
                seen[f"claim refused {state}"] += 1
            else:
                seen[answer.outcome.value if isinstance(answer, Settlement) else type(answer).__name__] += 1

    started = time.perf_counter_ns()
    assert together([partial(thread, seed) for seed in range(PARALLEL)]) == [None] * PARALLEL
    print(f"\nmix: {dict(seen)} {(time.perf_counter_ns() - started) // 10**6} ms")
    assert seen["Reserved"] >= 25

    def check() -> None:
        for now in moments:
            assert {t: stack.day(t, now) for t in tenants} == {t: stack.ledger(t, now) for t in tenants}
            assert stack.month(now) == sum(stack.ledger(t, now, "month") for t in tenants)

    check()
    for goal in goals:  # what is still running is lost
        stack.age(goal, 150)
        if isinstance(answer := stack.settle(goal), Settlement):
            seen[answer.outcome.value] += 1
        assert stack.settle(goal) == NothingOpen()
    check()
    print(f"settled: { {k: n for k, n in seen.items() if k.islower() and 'claim' not in k} }")


def test_different_tenants_wait_only_for_the_month(stack: Stack) -> None:
    """A reservation that stands still before its commit holds back every other one, and nothing else."""
    slow, fast = stack.goal(), stack.goal()
    stack.reserve(fast)
    with tenant_transaction(stack.app, slow.tenant_id) as c:
        assert isinstance(reserve_on(c, slow), Reserved)
        assert isinstance(stack.settle(stack.goal(uuid.UUID(str(fast.tenant_id)))), NothingOpen)
        with pytest.raises(exc.DBAPIError, match="lock timeout"), tenant_transaction(stack.app, fast.tenant_id) as other:
            other.execute(text("SET LOCAL lock_timeout = '100ms'"))
            reserve_on(other, stack.goal(fast.tenant_id))
