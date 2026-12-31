"""The first row of a day or of a month, wanted by several transactions of the same time zone at the same moment.

ON CONFLICT looks at the primary key before it inserts. If another transaction adds the row right after that look, the second
unique index of the table refuses ours, although both are from the same zone. That is no conflict of zones. All the dates here
are fixed and far away, so no other test uses them and nothing depends on today.
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from typing import Any

import pytest
from conftest import Clock
from sqlalchemy import Connection, TextClause, event, exc, text
from test_check_budget_db import check_on
from test_ledger_db import Stop
from test_ledger_zones_db import counters, everything, reserve_in, starts
from usage_testkit import EST, NOON, TZ, Stack, reserve_on, together

from revenueos_contracts import GoalRef
from revenueos_persistence import tenant_transaction
from revenueos_usage import LedgerError, LimitKind, Refused, Reserved, Settlement, ledger, settle

CONFLICT = Refused(LimitKind.WINDOW_CONFLICT)
THREADS, ROUNDS = 50, 40


def months(year: int) -> list[datetime]:
    """A moment in each of ``ROUNDS`` months. Its day is as unused as its month."""
    return [datetime(year + i // 12, i % 12 + 1, 15, 6, 30, tzinfo=UTC) for i in range(ROUNDS)]


def use(c: Connection, goal: GoalRef, caller: str, zone: str = TZ) -> Any:
    """``reserve`` or ``check_budget``: both add and lock the counters."""
    return reserve_on(c, goal, tz=zone) if caller == "reserve" else check_on(c, goal, EST, zone)


def use_alone(stack: Stack, goal: GoalRef, caller: str) -> Any:
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        return use(c, goal, caller)


FINE = {"reserve": Reserved("plan", 1), "check_budget": None}
BOOKED = {"reserve": EST, "check_budget": 0}


@contextmanager
def refused_by_the_index(stack: Stack) -> Iterator[Counter[str]]:
    """How often PostgreSQL refused a row for one of the two indexes."""
    seen: Counter[str] = Counter()

    def note(context: Any) -> None:
        if isinstance(context.sqlalchemy_exception, exc.IntegrityError):
            seen[str(context.original_exception.diag.constraint_name)] += 1

    event.listen(stack.app, "handle_error", note)
    try:
        yield seen
    finally:
        event.remove(stack.app, "handle_error", note)


# ---- real races ------------------------------------------------------------------------------------------------------------


RACES = {
    ("day", "check_budget", "commit"): 2300, ("day", "check_budget", "some_roll_back"): 2310, ("day", "reserve", "commit"): 2320,
    ("month", "check_budget", "commit"): 2330, ("month", "check_budget", "some_roll_back"): 2340,
    ("month", "reserve", "commit"): 2350,
}  # fmt: skip


@pytest.mark.parametrize(("row", "caller", "ends"), RACES)
def test_the_first_row_of_a_window_is_no_conflict(
    stack: Stack, clock: Clock, caplog: pytest.LogCaptureFixture, row: str, caller: str, ends: str
) -> None:
    """50 connections, and in every round a day and a month without a row. All of them wait right before the insert that they
    race for: the goals of one tenant for the day, those of different tenants for the month. One round alone would prove little:
    the gap in PostgreSQL is short."""
    moments = months(RACES[row, caller, ends])
    tenant = stack.tenant()
    goals = [stack.goal(tenant if row == "day" else None) for _ in range(THREADS)]
    rounds = iter(moments)
    begin = threading.Barrier(THREADS, action=lambda: setattr(clock, "now", next(rounds)))
    insert = threading.Barrier(THREADS)
    waiting = threading.local()
    raced_for = ledger._ADD_DAY_SQL if row == "day" else ledger._ADD_MONTH_SQL

    def released_together(_conn: Any, statement: Any, *_: Any) -> None:
        if statement is raced_for and getattr(waiting, "first", False):  # a second try does not wait
            waiting.first = False
            insert.wait(30)

    def job(number: int, goal: GoalRef) -> Counter[str]:
        answers: Counter[str] = Counter()
        with stack.app.connect() as c:
            for turn in range(ROUNDS):
                begin.wait(30)
                waiting.first = True
                try:
                    with tenant_transaction(c, goal.tenant_id):
                        answer = use(c, goal, caller)
                        answers[str(answer.limit_kind) if isinstance(answer, Refused) else "fine"] += 1
                        if ends == "some_roll_back" and (number + turn) % 2:
                            raise Stop
                    if caller == "reserve" and not isinstance(answer, Refused):  # so that it can reserve in the next round
                        with tenant_transaction(c, goal.tenant_id):
                            assert isinstance(settle(c, goal), Settlement)
                except Stop:
                    pass
                except exc.DBAPIError as e:
                    answers[type(e.orig).__name__] += 1
        return answers

    event.listen(stack.app, "before_execute", released_together)
    try:
        with refused_by_the_index(stack) as refused:
            found = together([partial(job, i, goal) for i, goal in enumerate(goals)])
    finally:
        event.remove(stack.app, "before_execute", released_together)
    assert all(isinstance(f, Counter) for f in found), found
    total = sum(found, Counter())
    print(f"\nfirst row of a {row}, {caller}, {ends}: {dict(total)}; refused by the index: {dict(refused)}")
    assert total == {"fine": THREADS * ROUNDS}
    assert caplog.records == []
    days_kept, months_kept = counters(stack, goals[0])
    assert [months_kept.get(starts(m, TZ)[1]) for m in moments] == [0] * ROUNDS
    if row == "day":
        assert days_kept == {starts(m, TZ)[0]: 0 for m in moments}


@pytest.mark.parametrize("ends", ["commit", "rollback"])
@pytest.mark.parametrize("zone", [TZ, "UTC"])
@pytest.mark.parametrize("row", ["day", "month"])
def test_the_other_one_decides_only_if_it_commits(stack: Stack, clock: Clock, row: str, zone: str, ends: str) -> None:
    """The other transaction has added the row and is not finished. Ours waits. After a rollback the window is free, whatever
    the zone of the other one was; after a commit another zone holds it, and the same zone is no conflict."""
    turn = ["day", "month"].index(row) * 4 + [TZ, "UTC"].index(zone) * 2 + ["commit", "rollback"].index(ends)
    clock.now = datetime(2380 + turn, 6, 15, 6, 30, tzinfo=UTC)
    other = stack.goal()
    goal = stack.goal(other.tenant_id if row == "day" else None)
    waits = text("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND datname = current_database()")
    added = threading.Event()

    def holder() -> None:
        with tenant_transaction(stack.app, other.tenant_id) as c:
            assert reserve_on(c, other, tz=zone) == Reserved("plan", 1)
            added.set()
            until = time.monotonic() + 10
            while time.monotonic() < until and not c.execute(waits).scalar_one():
                c.execute(text("SELECT pg_stat_clear_snapshot()"))
                time.sleep(0.01)
            assert c.execute(waits).scalar_one() == 1
            if ends == "rollback":
                raise Stop

    def waiter() -> Any:
        assert added.wait(30)
        return stack.reserve(goal)

    held, answer = together([holder, waiter])
    assert held is None if ends == "commit" else isinstance(held, Stop), held
    assert answer == (CONFLICT if (zone, ends) == ("UTC", "commit") else Reserved("plan", 1))
    booked = {(TZ, "commit"): 2 * EST, (TZ, "rollback"): EST, ("UTC", "rollback"): EST, ("UTC", "commit"): None}[zone, ends]
    assert counters(stack, goal)[1].get(starts(clock.now, TZ)[1]) == booked


# ---- the same step by step: the index refuses exactly when the test says so ------------------------------------------------

OWN = {"day": "CAST(:day_start AS timestamptz)", "month": "CAST(:month_start AS timestamptz)"}
# One second later is another primary key and the same window: the refusal is a real one, and our own row stays where it is.
BESIDE = {
    "day": "INSERT INTO spend_days (tenant_id, window_start) VALUES (:tenant_id, {0} + interval '1 second')"
    " ON CONFLICT (tenant_id, window_start) DO NOTHING",
    "month": "INSERT INTO spend_months (window_start) VALUES ({0} + interval '1 second') ON CONFLICT (window_start) DO NOTHING",
}
# Both in one statement: refused as well, and after the savepoint there is no row at all, as if the other one had left.
GONE = {
    "day": "INSERT INTO spend_days (tenant_id, window_start) VALUES (:tenant_id, {0}), (:tenant_id, {0} + interval '1 second')"
    " ON CONFLICT (tenant_id, window_start) DO NOTHING",
    "month": "INSERT INTO spend_months (window_start) VALUES ({0}), ({0} + interval '1 second')"
    " ON CONFLICT (window_start) DO NOTHING",
}


@contextmanager
def refusing(stack: Stack, how: dict[str, str], times: dict[str, int]) -> Iterator[Counter[str]]:
    """The first ``times[row]`` inserts of a row are replaced by one that its index refuses. Counts all inserts."""
    own: dict[TextClause, str] = {ledger._ADD_DAY_SQL: "day", ledger._ADD_MONTH_SQL: "month"}
    tries: Counter[str] = Counter()

    def replace(_conn: Any, statement: Any, multi: Any, params: Any, _options: Any) -> Any:
        row = own.get(statement) if isinstance(statement, TextClause) else None
        if row is not None:
            tries[row] += 1
            if tries[row] <= times.get(row, 0):
                statement = text(how[row].format(OWN[row]))
        return statement, multi, params

    event.listen(stack.app, "before_execute", replace, retval=True)
    try:
        yield tries
    finally:
        event.remove(stack.app, "before_execute", replace)


@pytest.mark.parametrize(
    ("times", "tries"),
    [
        ({"day": 1}, {"day": 2, "month": 1}),
        ({"month": 1}, {"day": 2, "month": 2}),
        ({"day": 1, "month": 1}, {"day": 3, "month": 2}),  # the most that can happen: each row is added by others once
    ],
)
@pytest.mark.parametrize("caller", FINE)
def test_our_own_row_is_there_after_the_refusal(
    stack: Stack, caplog: pytest.LogCaptureFixture, caller: str, times: dict[str, int], tries: dict[str, int]
) -> None:
    goal = stack.goal()
    stack.set_counters(goal.tenant_id, day=0)
    with refusing(stack, BESIDE, times) as seen, refused_by_the_index(stack) as refused:
        assert use_alone(stack, goal, caller) == FINE[caller]
    assert seen == tries
    assert refused == {f"spend_{row}s_one_zone": n for row, n in times.items()}
    assert (stack.day(goal.tenant_id), stack.month()) == (BOOKED[caller], BOOKED[caller])
    assert caplog.records == []


@pytest.mark.parametrize("caller", FINE)
@pytest.mark.parametrize("row", ["day", "month"])
def test_no_row_is_there_after_the_refusal(stack: Stack, clock: Clock, row: str, caller: str) -> None:
    clock.now = datetime(2390 + ["day", "month"].index(row), 6 + list(FINE).index(caller), 15, 6, 30, tzinfo=UTC)
    goal = stack.goal()
    with refusing(stack, GONE, {row: 1}) as seen, refused_by_the_index(stack) as refused:
        assert use_alone(stack, goal, caller) == FINE[caller]
    assert seen[row] == 2 and refused == {f"spend_{row}s_one_zone": 1}
    day, month = starts(clock.now, TZ)
    days_kept, months_kept = counters(stack, goal)
    assert days_kept == {day: BOOKED[caller]} and months_kept[month] == BOOKED[caller]


@pytest.mark.parametrize("how", [BESIDE, GONE], ids=["own_row", "no_row"])
@pytest.mark.parametrize("caller", FINE)
@pytest.mark.parametrize("row", ["day", "month"])
def test_a_second_refusal_is_an_error_and_not_a_pause(
    stack: Stack, caplog: pytest.LogCaptureFixture, row: str, caller: str, how: dict[str, str]
) -> None:
    """It cannot happen while nobody deletes a counter. If it does, nothing is booked, and the activity is tried again."""
    goal = stack.goal()
    if how is BESIDE:
        stack.set_counters(goal.tenant_id, day=0)
    before = everything(stack, goal)
    with refusing(stack, how, {row: 99}) as seen, pytest.raises(LedgerError, match="cannot be added"):
        use_alone(stack, goal, caller)
    assert seen[row] == 2
    assert everything(stack, goal) == before
    assert caplog.records == []  # nothing about time zones
    assert stack.reserve(goal) == Reserved("plan", 1)


@pytest.mark.parametrize("caller", FINE)
@pytest.mark.parametrize("row", ["day", "month"])
def test_a_row_of_another_zone_is_still_a_conflict(
    stack: Stack, clock: Clock, caplog: pytest.LogCaptureFixture, row: str, caller: str
) -> None:
    """Seen after the first refusal, with the line for the operator, and nothing is added or left locked."""
    clock.now = datetime(2394 + ["day", "month"].index(row), 6 + list(FINE).index(caller), 15, 6, 30, tzinfo=UTC)
    other = stack.goal()
    assert reserve_in(stack, other, "UTC") == Reserved("plan", 1)
    goal = stack.goal(other.tenant_id if row == "day" else None)
    before = everything(stack, goal)
    with refusing(stack, {}, {}) as seen, refused_by_the_index(stack) as refused:
        assert use_alone(stack, goal, caller) == CONFLICT
    assert seen == ({"day": 1} if row == "day" else {"day": 1, "month": 1})
    assert refused == {f"spend_{row}s_one_zone": 1}
    assert [r.__dict__["event"] for r in caplog.records] == ["spend_window_conflict"]
    assert everything(stack, goal) == before


def test_the_dates_of_this_file_are_fixed() -> None:
    years = [{m.year for m in months(first)} for first in RACES.values()]
    assert NOON.year < 2300 and max(max(y) for y in years) < 2380 and sum(map(len, years)) == len(set().union(*years))
