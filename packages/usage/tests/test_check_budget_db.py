"""``check_budget`` on a real PostgreSQL, and the rule that each use of the ledger has a transaction of its own
(S04_PLANNER_DESIGN.md §5.5, review 31.3)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import Connection, event, exc, text
from test_ledger_db import DAY_CAP, GOAL_CAP, MONTH_CAP, Stop, left_for, remaining_of
from usage_testkit import (
    EST,
    HIGH,
    NOON,
    PLAN,
    TZ,
    Limited,
    Stack,
    day_of,
    ids,
    month_of,
    reserve_on,
    together,
)

from revenueos_contracts import GoalRef
from revenueos_persistence import tenant_transaction
from revenueos_persistence.effect_guard import LockedGoal, lock_goal_for_effect
from revenueos_persistence.goal_writes import change_status
from revenueos_usage import (
    Existing,
    GoalNotFoundError,
    LedgerError,
    LimitKind,
    NothingOpen,
    NotYet,
    Refused,
    Reserved,
    check_budget,
    remaining,
    reserve,
    settle,
    window_closed,
)

COST = 5 * EST  # a plan with five calls


def check_on(c: Connection, goal: GoalRef, amount: Any = COST, tz: str = TZ) -> Refused | None:
    locked = lock_goal_for_effect(c, goal.tenant_id, goal.goal_id)
    assert isinstance(locked, LockedGoal)
    return check_budget(c, locked, amount, tz=tz)


def check(stack: Stack, goal: GoalRef, amount: Any = COST, tz: str = TZ) -> Refused | None:
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        return check_on(c, goal, amount, tz)


# ---- the answer ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("missing", [1, 0])
@pytest.mark.parametrize("limit", ["goal", "customer", "tenant_day", "global_month"])
def test_the_border_of_each_limit(stack: Stack, limit: str, missing: int) -> None:
    """Exactly enough fits, one paisa less does not. Nothing is booked, and ``reserve`` says the same."""
    goal = left_for(stack, limit, COST - missing)
    stack.set_counters(goal.tenant_id, day=stack.day(goal.tenant_id), month=stack.month())  # both rows are there
    before = stack.image(goal)
    expected = Refused(LimitKind("goal" if limit == "customer" else limit)) if missing else None
    assert check(stack, goal) == expected
    assert stack.image(goal) == before
    assert remaining_of(stack, goal) == COST - missing
    assert stack.reserve(goal, estimate=COST) == (expected or Reserved("plan", 1))


@pytest.mark.parametrize(
    ("goal_left", "day_left", "month_left", "named"),
    [(EST, EST, EST, "goal"), (COST, EST, EST, "tenant_day"), (EST + 1, COST, EST, "global_month"), (0, 0, 0, "goal")],
)
def test_the_lowest_limit_is_named_as_in_reserve(
    stack: Stack, goal_left: int, day_left: int, month_left: int, named: str
) -> None:
    goal = stack.goal(limit=goal_left)
    stack.set_counters(goal.tenant_id, day=DAY_CAP - day_left, month=MONTH_CAP - month_left)
    assert check(stack, goal) == stack.reserve(goal, estimate=COST) == Refused(LimitKind(named))


def test_the_goal_s_own_open_reservation_counts(stack: Stack) -> None:
    goal = stack.goal(limit=EST + COST)
    assert stack.reserve(goal) == Reserved("plan", 1)
    assert check(stack, goal) is None
    assert check(stack, goal, COST + 1) == Refused(LimitKind.GOAL)


def test_it_holds_no_money_back(stack: Stack) -> None:
    """A stored plan is not a paid plan: two goals can both be told yes, and ``reserve`` still stops the second."""
    tenant = stack.tenant()
    first, second = stack.goal(tenant), stack.goal(tenant)
    stack.set_counters(tenant, day=DAY_CAP - COST)
    assert check(stack, first) is check(stack, second) is None
    assert stack.reserve(first, estimate=COST) == Reserved("plan", 1)
    assert stack.reserve(second) == check(stack, second) == Refused(LimitKind.TENANT_DAY)


@pytest.mark.parametrize("amount", [0, -1, True, 410.0, "410", None, 2**53])
def test_a_bad_amount_is_an_error(stack: Stack, amount: Any) -> None:
    goal = stack.goal()
    before = stack.image(goal)
    with pytest.raises((TypeError, ValueError)):
        check(stack, goal, amount)
    assert stack.image(goal) == before


def test_a_goal_of_another_tenant_is_not_found(stack: Stack) -> None:
    goal, other = stack.goal(), stack.tenant()
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        locked = lock_goal_for_effect(c, goal.tenant_id, goal.goal_id)
    assert isinstance(locked, LockedGoal)
    with pytest.raises(GoalNotFoundError), tenant_transaction(stack.app, other) as c:
        check_budget(c, locked, EST, tz=TZ)


def test_another_zone_is_a_refusal_and_the_goal_can_pause(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    goal = stack.goal()
    counters = "SELECT window_start, used_minor FROM %s ORDER BY 1"
    before = [stack.rows(goal.tenant_id, counters % t) for t in ("spend_days", "spend_months")]
    with caplog.at_level(logging.DEBUG, "revenueos_usage"), tenant_transaction(stack.app, goal.tenant_id) as c:
        assert check_on(c, goal, tz="UTC") == Refused(LimitKind.WINDOW_CONFLICT)
        version = c.execute(text("SELECT row_version FROM goals WHERE id = :g"), ids(goal)).scalar_one()
        assert change_status(c, goal.tenant_id, goal.goal_id, "planning", "paused_budget", version, "planning")
    assert [stack.rows(goal.tenant_id, counters % t) for t in ("spend_days", "spend_months")] == before
    (line,) = caplog.records
    assert (line.levelname, line.__dict__["event"]) == ("ERROR", "spend_window_conflict")
    assert (line.__dict__["tenant_id"], line.__dict__["goal_id"]) == (str(goal.tenant_id), str(goal.goal_id))


# ---- the locks -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("ends", ["commit", "rollback"])
@pytest.mark.parametrize("limit", ["tenant_day", "global_month"])
def test_it_waits_for_the_open_reservation_of_another_goal(stack: Stack, limit: str, ends: str) -> None:
    """Otherwise it would not see that money, and say yes to a plan that has none any more."""
    goal = left_for(stack, limit, COST)
    stack.set_counters(goal.tenant_id, day=stack.day(goal.tenant_id))
    other = stack.goal(goal.tenant_id if limit == "tenant_day" else None)
    waits = text("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND datname = current_database()")

    def holder() -> None:
        with tenant_transaction(stack.app, other.tenant_id) as c:
            assert isinstance(reserve_on(c, other), Reserved)
            reserved.append(True)
            until = time.monotonic() + 10
            while time.monotonic() < until and not c.execute(waits).scalar_one():
                c.execute(text("SELECT pg_stat_clear_snapshot()"))
                time.sleep(0.01)
            assert c.execute(waits).scalar_one() == 1
            if ends == "rollback":
                raise Stop

    def waiter() -> Any:
        while not reserved:
            time.sleep(0.01)
        return check(stack, goal)

    reserved: list[bool] = []
    held, answer = together([holder, waiter])
    assert held is None if ends == "commit" else isinstance(held, Stop)
    assert answer == (Refused(LimitKind(limit)) if ends == "commit" else None)


@pytest.mark.parametrize("counter", ["spend_days", "spend_months"])
def test_the_answer_stays_true_until_the_commit(stack: Stack, counter: str) -> None:
    """Both rows stay locked, so nobody can spend the money between the check and the commit of the plan."""
    goal = stack.goal()
    stack.set_counters(goal.tenant_id, day=0)
    start = day_of(NOON) if counter == "spend_days" else month_of(NOON)
    lock = text(f"SELECT 1 FROM {counter} WHERE window_start = :w FOR UPDATE NOWAIT")
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        assert check_on(c, goal) is None
        with pytest.raises(exc.DBAPIError, match="could not obtain lock"):
            with tenant_transaction(stack.app, goal.tenant_id) as other:
                other.execute(lock, {"w": start})
    with tenant_transaction(stack.app, goal.tenant_id) as other:
        assert other.execute(lock, {"w": start}).scalar_one() == 1


# ---- one use in a transaction ----------------------------------------------------------------------------------------------

Use = Callable[[Connection, GoalRef], Any]
USES: dict[str, Use] = {"reserve": reserve_on, "settle": settle, "check_budget": check_on}
OWN = "need a transaction of their own"


@contextmanager
def statements(stack: Stack) -> Iterator[list[str]]:
    """What is sent to the database."""
    sent: list[str] = []

    def note(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        sent.append(statement)

    event.listen(stack.app, "before_cursor_execute", note)
    try:
        yield sent
    finally:
        event.remove(stack.app, "before_cursor_execute", note)


@pytest.mark.parametrize("second", USES)
@pytest.mark.parametrize("first", USES)
def test_two_uses_in_one_transaction_are_refused(stack: Stack, first: str, second: str) -> None:
    """Around midnight the second one could ask for a day while the first one holds the month. It is refused always, not only
    then, and before it has sent anything. The first use is rolled back with it."""
    tenant = stack.tenant()
    goal, other = stack.goal(tenant), stack.goal(tenant)
    before = stack.image(goal)
    with tenant_transaction(stack.app, tenant) as c:
        locked = lock_goal_for_effect(c, tenant, other.goal_id)
    assert isinstance(locked, LockedGoal)
    again: dict[str, Callable[[Connection], Any]] = {
        "reserve": lambda c: reserve(c, locked, "plan", EST, contract=PLAN, tz=TZ),
        "settle": lambda c: settle(c, other),
        "check_budget": lambda c: check_budget(c, locked, EST, tz=TZ),
    }
    with pytest.raises(LedgerError, match=OWN), tenant_transaction(stack.app, tenant) as c:
        USES[first](c, goal)
        with statements(stack) as sent, pytest.raises(LedgerError, match=OWN):
            again[second](c)
        assert sent == []
        with c.begin_nested():  # a savepoint is no transaction of its own
            again[second](c)
    assert stack.image(goal) == before


def test_the_next_transaction_of_the_same_connection_is_free(stack: Stack) -> None:
    goal = stack.goal()
    with stack.app.connect() as c:
        for use, expected in (
            (reserve_on, Reserved), (check_on, type(None)), (reserve_on, Existing), (settle, object), (settle, NothingOpen),
        ):  # fmt: skip
            with tenant_transaction(c, goal.tenant_id):
                assert isinstance(use(c, goal), expected)
        with pytest.raises(Stop), tenant_transaction(c, goal.tenant_id):
            reserve_on(c, goal)
            raise Stop
        with tenant_transaction(c, goal.tenant_id):
            assert reserve_on(c, goal) == Reserved("plan", 2)


def test_the_reads_are_free_beside_a_use(stack: Stack) -> None:
    goal = stack.goal()
    limited = Limited(goal.tenant_id, goal.goal_id, HIGH)
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        assert remaining(c, limited, TZ) == GOAL_CAP
        assert window_closed(c, goal.tenant_id, TZ) is None
        assert reserve_on(c, goal) == Reserved("plan", 1)
        assert remaining(c, limited, TZ) == GOAL_CAP - EST
        assert window_closed(c, goal.tenant_id, TZ) is None


def test_without_a_transaction_nothing_is_sent(stack: Stack) -> None:
    goal = stack.goal()
    with stack.app.connect() as c, statements(stack) as sent, pytest.raises(LedgerError, match="not in a transaction"):
        settle(c, goal)
    assert sent == []


def test_a_settlement_that_waits_can_be_asked_again_in_the_next_transaction(stack: Stack) -> None:
    goal = stack.goal()
    stack.reserve(goal)
    stack.claim(goal)
    for _ in range(2):
        assert isinstance(stack.settle(goal), NotYet)
