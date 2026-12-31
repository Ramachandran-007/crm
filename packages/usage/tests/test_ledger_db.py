"""The ledger on a real PostgreSQL, one step after the other. Negative cases first."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import Clock
from sqlalchemy import exc, text
from usage_testkit import (
    CLAIM,
    EST,
    HIGH,
    NOON,
    PLAN,
    TZ,
    Limited,
    Stack,
    clean_env,
    day_of,
    finish_on,
    ids,
    month_of,
    reserve_on,
)

from revenueos_contracts import (
    MAX_CALLS_PER_PHASE,
    MAX_PLAUSIBLE_TOKENS_IN,
    MAX_PLAUSIBLE_TOKENS_OUT,
    MODEL_CALL_LIMIT_SECONDS,
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_GOAL_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    GoalRef,
)
from revenueos_persistence import tenant_transaction
from revenueos_persistence.effect_guard import LockedGoal, lock_goal_for_effect
from revenueos_usage import (
    CallsUsedUp,
    Existing,
    GoalNotFoundError,
    LedgerError,
    LimitKind,
    NothingOpen,
    NotYet,
    Refused,
    Reserved,
    Settlement,
    WindowClosed,
    ledger,
    remaining,
    reserve,
    settle,
    window_closed,
)

GOAL_CAP, DAY_CAP, MONTH_CAP = SPEND_CAP_PER_GOAL_MINOR, SPEND_CAP_PER_TENANT_DAY_MINOR, SPEND_CAP_GLOBAL_MONTH_MINOR
IN, OUT = MAX_PLAUSIBLE_TOKENS_IN, MAX_PLAUSIBLE_TOKENS_OUT


def left_for(stack: Stack, limit: str, left: int) -> GoalRef:
    """A goal for which ``limit`` is the lowest one, with ``left`` paise."""
    if limit == "customer":
        return stack.goal(limit=left)
    goal = stack.goal()
    if limit == "goal":
        stack.use(goal, GOAL_CAP - left)
    if limit == "tenant_day":
        stack.set_counters(goal.tenant_id, day=DAY_CAP - left)
    if limit == "global_month":
        stack.set_counters(goal.tenant_id, month=MONTH_CAP - left)
    return goal


def remaining_of(stack: Stack, goal: GoalRef) -> int:
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        locked = lock_goal_for_effect(c, goal.tenant_id, goal.goal_id)
        assert isinstance(locked, LockedGoal)
        return remaining(c, locked, TZ)


def closed(stack: Stack, tenant: Any) -> WindowClosed | None:
    with tenant_transaction(stack.app, tenant) as c:
        return window_closed(c, tenant, TZ)


def call(stack: Stack, goal: GoalRef, tokens: tuple[int | None, int | None] = (100, 100), outcome: str = "valid") -> None:
    """A reserved, claimed and finished call."""
    assert stack.reserve(goal) == Reserved("plan", 1)
    stack.claim(goal)
    assert stack.finish(goal, tokens, outcome) == 1


# ---- refused reservations ------------------------------------------------------------------------------


@pytest.mark.parametrize("estimate", [0, -1, True, 410.0, "410", None, 2**53])
def test_a_bad_estimate_books_nothing(stack: Stack, estimate: Any) -> None:
    goal = stack.goal()
    before = stack.image(goal)
    with pytest.raises((TypeError, ValueError)):
        stack.reserve(goal, estimate=estimate)
    assert stack.image(goal) == before


@pytest.mark.parametrize("phase", ["", "plan ", "task:0:1", "task:13:1", "task:1:4", "task:1", "plan\n"])
def test_a_bad_phase_books_nothing(stack: Stack, phase: str) -> None:
    goal = stack.goal()
    before = stack.image(goal)
    with pytest.raises(ValueError, match="phase"):
        stack.reserve(goal, phase)
    assert stack.image(goal) == before


@pytest.mark.parametrize("limit", ["goal", "customer", "tenant_day", "global_month"])
def test_one_paisa_less_is_refused_and_books_nothing(stack: Stack, limit: str) -> None:
    goal = left_for(stack, limit, EST - 1)
    stack.set_counters(goal.tenant_id, day=stack.day(goal.tenant_id), month=stack.month())  # both rows are there
    before = stack.image(goal)
    refused = stack.reserve(goal)
    assert isinstance(refused, Refused)
    assert refused.limit_kind == {"customer": "goal"}.get(limit, limit)
    assert stack.image(goal) == before
    assert remaining_of(stack, goal) == EST - 1


@pytest.mark.parametrize("limit", ["goal", "customer", "tenant_day", "global_month"])
def test_exactly_enough_is_reserved(stack: Stack, limit: str) -> None:
    goal = left_for(stack, limit, EST)
    assert isinstance(stack.reserve(goal), Reserved)
    assert remaining_of(stack, goal) == 0


def test_a_limit_of_zero_allows_nothing(stack: Stack) -> None:
    goal = stack.goal(limit=0)
    assert remaining_of(stack, goal) == 0
    assert isinstance(stack.reserve(goal, estimate=1), Refused)


def test_a_higher_limit_of_the_customer_does_not_raise_the_cap(stack: Stack) -> None:
    goal = stack.goal(limit=HIGH)
    assert remaining_of(stack, goal) == GOAL_CAP
    assert isinstance(stack.reserve(goal, estimate=GOAL_CAP + 1), Refused)
    assert stack.reserve(goal, estimate=GOAL_CAP) == Reserved("plan", 1)


def test_a_window_that_is_over_its_cap_has_nothing_left_not_less(stack: Stack) -> None:
    goal = stack.goal()
    stack.set_counters(goal.tenant_id, day=DAY_CAP + 7, month=MONTH_CAP + 7)
    assert remaining_of(stack, goal) == 0
    assert isinstance(stack.reserve(goal, estimate=1), Refused)


def test_the_run_numbers_end_and_do_not_start_again(stack: Stack) -> None:
    goal = stack.goal()
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        for table, columns, values in (
            ("agent_runs", ", agent, agent_version, model_id, prompt_revision, release_hash, rights, estimate_minor, day_start, month_start",
             ", 'revenue_director', 'd', 'm', 'p', repeat('0a', 32), '{}', 410, :d, :m"),
            ("model_calls", ", claimed_by", ", 'settlement'"),
            ("usage_settlements", ", outcome, reserved_minor, charged_minor", ", 'not_started', 410, 0"),
        ):
            c.execute(text(f"INSERT INTO {table} (tenant_id, goal_id, phase, run_no{columns}) SELECT :t, :g, 'plan', n{values}"
                           " FROM generate_series(1, 999) n"), ids(goal) | {"d": day_of(NOON), "m": month_of(NOON)})
    assert stack.reserve(goal) == CallsUsedUp(0)
    assert stack.day(goal.tenant_id) == 0
    assert stack.reserve(goal, "task:1:1") == Reserved("task:1:1", 1)


@pytest.mark.parametrize(
    ("tokens", "outcome"),
    [((0, 0), "invalid"), ((0, 0), "valid"), ((None, None), "stopped"), ((100, 100), "invalid"), (None, "lost")],
)
def test_a_phase_has_a_fixed_number_of_calls_whatever_the_agent_process_says(
    stack: Stack, tokens: tuple[Any, Any], outcome: str
) -> None:
    """SR-143: also calls that are reported as free, stopped or never answered."""
    goal = stack.goal()
    stack.reserve(goal)
    stack.settle(goal)  # never started: does not count
    for no in range(2, MAX_CALLS_PER_PHASE + 2):
        assert stack.reserve(goal) == Reserved("plan", no)
        stack.claim(goal, no=no)
        if outcome == "lost":
            stack.age(goal, MODEL_CALL_LIMIT_SECONDS)
        else:
            assert stack.finish(goal, tokens, outcome, no=no) == 1
        assert isinstance(stack.settle(goal), Settlement)
    before = stack.image(goal)
    assert stack.reserve(goal) == CallsUsedUp(MAX_CALLS_PER_PHASE)
    assert stack.image(goal) == before
    stack.set_counters(goal.tenant_id, day=DAY_CAP)
    assert stack.reserve(goal) == CallsUsedUp(MAX_CALLS_PER_PHASE)  # not a question of money
    stack.set_counters(goal.tenant_id, day=0)
    assert stack.reserve(goal, "task:1:1") == Reserved("task:1:1", 1)


def stopped_call(stack: Stack, goal: GoalRef) -> None:
    reserved = stack.reserve(goal)
    assert isinstance(reserved, Reserved)
    stack.claim(goal, no=reserved.run_no)
    assert stack.finish(goal, (None, None), "stopped", no=reserved.run_no) == 1
    assert stack.settle(goal) == Settlement("plan", reserved.run_no, "stopped", EST, EST)


def test_a_person_who_pauses_and_resumes_is_not_blocked(stack: Stack) -> None:
    goal = stack.goal()
    for _ in range(MAX_CALLS_PER_PHASE + 2):
        stopped_call(stack, goal)
        stack.pause_and_resume(goal)
    assert stack.reserve(goal) == Reserved("plan", MAX_CALLS_PER_PHASE + 3)  # the numbers go on


def test_false_stops_after_a_real_pause_are_counted_from_the_resume(stack: Stack) -> None:
    goal = stack.goal()
    for _ in range(3):
        stopped_call(stack, goal)
    stack.pause_and_resume(goal)
    for _ in range(MAX_CALLS_PER_PHASE):
        stopped_call(stack, goal)
    assert stack.reserve(goal) == CallsUsedUp(MAX_CALLS_PER_PHASE)


def test_a_goal_without_a_time_of_its_state_counts_every_call(stack: Stack) -> None:
    """The database allows that only in ``accepted``, where no call is made."""
    goal = stack.goal()
    for _ in range(MAX_CALLS_PER_PHASE):
        stopped_call(stack, goal)
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        c.execute(text("UPDATE goals SET status = 'accepted', status_entered_at = NULL"))
    assert stack.reserve(goal) == CallsUsedUp(MAX_CALLS_PER_PHASE)


def test_the_agent_role_cannot_start_a_new_count(stack: Stack) -> None:
    """Also while it sees the goal, because its call is open."""
    goal = stack.goal()
    stack.reserve(goal)
    stack.claim(goal)
    for column, value in (("status_entered_at", "clock_timestamp()"), ("status", "'paused'")):
        with pytest.raises(exc.ProgrammingError, match="permission denied"), tenant_transaction(stack.agent, goal.tenant_id) as c:
            c.execute(text(f"UPDATE goals SET {column} = {value} WHERE id = :g"), ids(goal))


# ---- the wrong tenant ------------------------------------------------------------------------------------


def test_a_goal_of_another_tenant_is_not_found(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    goal, other = stack.goal(), stack.tenant()
    assert isinstance(stack.reserve(goal), Reserved)
    before = stack.image(goal)
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        locked = lock_goal_for_effect(c, goal.tenant_id, goal.goal_id)
    assert isinstance(locked, LockedGoal)
    for use in (
        lambda c: settle(c, goal),
        lambda c: settle(c, GoalRef(tenant_id=other, goal_id=goal.goal_id)),
        lambda c: reserve(c, locked, "plan", EST, contract=PLAN, tz=TZ),
    ):
        with pytest.raises(GoalNotFoundError), tenant_transaction(stack.app, other) as c:
            use(c)
    # A hidden counter must not read as "nothing used"
    for use in (lambda c: remaining(c, locked, TZ), lambda c: window_closed(c, goal.tenant_id, TZ)):
        with pytest.raises(LedgerError), tenant_transaction(stack.app, other) as c:
            use(c)
        with pytest.raises(LedgerError), stack.app.connect() as c:
            use(c)
    assert stack.image(goal) == before


# ---- one open run ------------------------------------------------------------------------------------------


def test_an_open_run_is_returned_and_no_money_is_looked_at(stack: Stack) -> None:
    goal = stack.goal()
    assert stack.reserve(goal) == Reserved("plan", 1)
    stack.set_counters(goal.tenant_id, day=DAY_CAP, month=MONTH_CAP)
    before = stack.image(goal)
    assert stack.reserve(goal) == Existing("plan", 1, claimed=False)
    assert stack.reserve(goal, "task:1:1") == Existing("plan", 1, claimed=False)
    assert stack.image(goal) == before
    stack.claim(goal)
    assert stack.reserve(goal) == Existing("plan", 1, claimed=True)
    assert stack.finish(goal) == 1
    assert stack.reserve(goal) == Existing("plan", 1, claimed=True)


# ---- settlements ---------------------------------------------------------------------------------------------


def test_nothing_open(stack: Stack) -> None:
    goal = stack.goal()
    before = stack.image(goal)
    assert stack.settle(goal) == NothingOpen()
    assert stack.image(goal) == before


def test_a_running_call_is_left_alone(stack: Stack) -> None:
    goal = stack.goal()
    stack.reserve(goal)
    stack.claim(goal)
    before = stack.image(goal)
    answer = stack.settle(goal)
    assert isinstance(answer, NotYet)
    assert 145 <= answer.seconds <= MODEL_CALL_LIMIT_SECONDS
    assert stack.image(goal) == before
    stack.age(goal, 140)
    answer = stack.settle(goal)
    assert isinstance(answer, NotYet)
    assert 1 <= answer.seconds <= 10
    assert stack.settlements(goal) == []
    assert stack.finish(goal) == 1  # the agent process can still end it
    assert stack.settle(goal) == Settlement("plan", 1, "measured", EST, 5)


def test_a_lost_call_keeps_the_full_estimate_for_good(stack: Stack) -> None:
    goal = stack.goal()
    stack.reserve(goal)
    stack.claim(goal)
    stack.age(goal, MODEL_CALL_LIMIT_SECONDS)
    assert stack.settle(goal) == Settlement("plan", 1, "unknown", EST, EST)
    assert stack.finish(goal) == 0  # too late
    assert stack.settle(goal) == NothingOpen()
    assert stack.day(goal.tenant_id) == stack.month() == stack.ledger(goal.tenant_id) == EST
    assert stack.reserve(goal) == Reserved("plan", 2)
    assert stack.day(goal.tenant_id) == 2 * EST


def test_a_call_that_nobody_claimed_is_free_and_can_never_start(stack: Stack) -> None:
    goal = stack.goal()
    stack.reserve(goal)
    assert stack.settle(goal) == Settlement("plan", 1, "not_started", EST, 0)
    assert stack.day(goal.tenant_id) == stack.month() == 0
    with pytest.raises(exc.DBAPIError):
        stack.claim(goal)
    assert stack.settle(goal) == NothingOpen()


@pytest.mark.parametrize(
    ("tokens", "outcome", "expected"),
    [
        ((None, None), "valid", ("unknown", EST)),
        ((IN + 1, 1), "valid", ("unknown", EST)),
        ((1, OUT + 1), "invalid", ("unknown", EST)),
        ((HIGH, HIGH), "valid", ("unknown", EST)),
        ((1, 1), "stopped", ("stopped", EST)),
        ((IN, OUT + 1), "valid", ("unknown", EST)),
        ((IN, OUT), "valid", ("measured", EST)),
        ((100, 100), "invalid", ("measured", 5)),
        ((0, 0), "invalid", ("measured", 0)),
    ],
)
def test_a_finished_call(stack: Stack, tokens: tuple[Any, Any], outcome: str, expected: tuple[str, int]) -> None:
    goal = stack.goal()
    call(stack, goal, tokens, outcome)
    assert stack.settle(goal) == Settlement("plan", 1, expected[0], EST, expected[1])
    assert stack.day(goal.tenant_id) == stack.month() == expected[1]
    after = stack.image(goal)
    assert stack.settle(goal) == NothingOpen()  # twice
    assert stack.image(goal) == after


def test_an_overrun_is_booked_in_full(stack: Stack) -> None:
    """Only a reservation below the real estimate can have one."""
    goal = stack.goal(limit=EST - 1)
    assert isinstance(stack.reserve(goal, estimate=100), Reserved)
    stack.claim(goal)
    stack.finish(goal, (IN, OUT))
    assert stack.settle(goal) == Settlement("plan", 1, "overrun", 100, EST)
    assert stack.day(goal.tenant_id) == stack.month() == EST
    assert remaining_of(stack, goal) == 0


def test_settling_looks_at_neither_goal_nor_tenant(stack: Stack) -> None:
    goal = stack.goal()
    call(stack, goal)
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        c.execute(text("UPDATE goals SET status = 'cancelled', deadline = now() - interval '1 day'"))
        c.execute(text("UPDATE tenants SET status = 'suspended'"))
    assert stack.settle(goal) == Settlement("plan", 1, "measured", EST, 5)


def test_the_ledger_never_changes_a_goal(stack: Stack) -> None:
    goal = stack.goal(limit=EST)
    row = stack.image(goal)[0]
    call(stack, goal, (IN, OUT))
    stack.settle(goal)
    assert stack.reserve(goal) == Refused(LimitKind.GOAL)
    assert stack.image(goal)[0] == row


def test_a_missing_counter_is_an_error_not_a_free_call(stack: Stack) -> None:
    goal = stack.goal()
    call(stack, goal)
    with tenant_transaction(stack.owner, goal.tenant_id) as c:
        c.execute(text("DELETE FROM spend_days"))
    with pytest.raises(LedgerError):
        stack.settle(goal)
    assert stack.settlements(goal) == []


# ---- windows ----------------------------------------------------------------------------------------------------

MIDNIGHT = datetime(2026, 12, 27, 18, 30, tzinfo=UTC)  # 28 December in India
NEW_YEAR = datetime(2026, 12, 31, 18, 30, tzinfo=UTC)
SECOND = timedelta(microseconds=1)


@pytest.mark.parametrize("change", [MIDNIGHT, NEW_YEAR])
def test_a_call_belongs_to_the_window_of_its_reservation(stack: Stack, clock: Clock, change: datetime) -> None:
    before = change - SECOND
    stack.set_counters(stack.tenant(), month=0, now=NEW_YEAR)
    goal = stack.goal()
    clock.now = before
    call(stack, goal)
    clock.now = change
    assert stack.day(goal.tenant_id, change) == 0
    stack.settle(goal)
    assert (stack.day(goal.tenant_id, before), stack.day(goal.tenant_id, change)) == (5, 0)
    assert stack.reserve(goal) == Reserved("plan", 2)
    assert (stack.day(goal.tenant_id, before), stack.day(goal.tenant_id, change)) == (5, EST)
    if change == NEW_YEAR:
        assert (stack.month(before), stack.month(change)) == (5, EST)
    else:
        assert stack.month(change) == 5 + EST


@pytest.mark.parametrize(("change", "limit"), [(MIDNIGHT, "day"), (NEW_YEAR, "month")])
def test_a_full_window_is_empty_again_at_its_end_and_not_before(
    stack: Stack, clock: Clock, change: datetime, limit: str
) -> None:
    before = change - SECOND
    goal = stack.goal()
    stack.set_counters(goal.tenant_id, month=0, now=NEW_YEAR)
    stack.set_counters(goal.tenant_id, now=before, **{limit: DAY_CAP if limit == "day" else MONTH_CAP})
    clock.now = before
    assert stack.reserve(goal) == Refused(LimitKind.TENANT_DAY if limit == "day" else LimitKind.GLOBAL_MONTH)
    assert closed(stack, goal.tenant_id) == WindowClosed("tenant_day" if limit == "day" else "global_month", 1)
    clock.now = change
    assert closed(stack, goal.tenant_id) is None
    assert isinstance(stack.reserve(goal), Reserved)


def test_utc_midnight_changes_nothing(stack: Stack, clock: Clock) -> None:
    goal = stack.goal()
    clock.now = datetime(2026, 12, 27, 23, 59, tzinfo=UTC)
    stack.set_counters(goal.tenant_id, day=DAY_CAP, now=clock.now)
    clock.now = datetime(2026, 12, 28, 0, 1, tzinfo=UTC)
    assert stack.reserve(goal) == Refused(LimitKind.TENANT_DAY)  # not just any refusal: another zone gives one too


def test_the_goals_own_cap_has_no_window(stack: Stack, clock: Clock) -> None:
    goal = left_for(stack, "goal", EST - 1)
    clock.now = NEW_YEAR + timedelta(days=400)
    assert stack.reserve(goal) == Refused(LimitKind.GOAL)


def test_the_time_is_the_database_s(_running: Stack) -> None:
    """Not the start of the transaction, and in UTC whatever the session says. Without the fixed clock of the others."""
    with _running.app.begin() as c:
        c.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
        started = c.execute(text("SELECT now()")).scalar_one()
        c.execute(text("SELECT pg_sleep(0.05)"))
        now = ledger._database_time(c)
    assert now.utcoffset() == timedelta(0)
    assert timedelta(seconds=0.05) <= now - started < timedelta(seconds=10)


# ---- 429 for new goals -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day_left", "month_left", "expected"),
    [
        (EST - 1, MONTH_CAP, WindowClosed("tenant_day", 12 * 3600)),
        (DAY_CAP, EST - 1, WindowClosed("global_month", (4 * 24 + 12) * 3600)),
        (0, 0, WindowClosed("global_month", (4 * 24 + 12) * 3600)),
        (-5, MONTH_CAP, WindowClosed("tenant_day", 12 * 3600)),
        (EST, EST, None),
    ],
)
def test_window_closed(stack: Stack, day_left: int, month_left: int, expected: WindowClosed | None) -> None:
    tenant = stack.tenant()
    stack.set_counters(tenant, day=DAY_CAP - day_left, month=MONTH_CAP - month_left)
    assert closed(stack, tenant) == expected


def test_on_the_last_day_of_the_month_both_windows_end_together(stack: Stack, clock: Clock) -> None:
    tenant = stack.tenant()
    clock.now = NEW_YEAR - timedelta(seconds=90, microseconds=1)
    stack.set_counters(tenant, day=DAY_CAP, month=MONTH_CAP, now=clock.now)
    found = closed(stack, tenant)
    assert found is not None
    assert found.retry_after_seconds == 91


def test_reading_waits_for_nobody_and_writes_nothing(stack: Stack) -> None:
    goal = stack.goal()
    stack.set_counters(goal.tenant_id, day=0)  # a row that is only just added would be hidden, not locked
    with tenant_transaction(stack.app, goal.tenant_id) as holder:
        reserve_on(holder, goal)  # holds goal, day and month
        with tenant_transaction(stack.app, goal.tenant_id) as c:
            c.execute(text("SET LOCAL lock_timeout = '1ms'"))
            assert window_closed(c, goal.tenant_id, TZ) is None
            assert remaining(c, Limited(goal.tenant_id, goal.goal_id, HIGH), TZ) == GOAL_CAP
    fresh = stack.tenant()
    assert closed(stack, fresh) is None
    assert stack.rows(fresh, "SELECT * FROM spend_days") == []


# ---- rollback and crash ----------------------------------------------------------------------------------------------------


class Stop(Exception):
    pass


def test_a_rollback_books_nothing_and_releases_nothing(stack: Stack) -> None:
    goal = stack.goal()
    before = stack.image(goal)
    with pytest.raises(Stop), tenant_transaction(stack.app, goal.tenant_id) as c:
        assert isinstance(reserve_on(c, goal), Reserved)
        raise Stop
    assert stack.image(goal) == before
    call(stack, goal)
    booked = stack.image(goal)
    with pytest.raises(Stop), tenant_transaction(stack.app, goal.tenant_id) as c:
        assert isinstance(settle(c, goal), Settlement)
        raise Stop
    assert stack.image(goal) == booked
    assert stack.day(goal.tenant_id) == EST
    assert isinstance(stack.settle(goal), Settlement)


CRASH = Path(__file__).with_name("crash_step.py")


def crash(stack: Stack, goal: GoalRef, step: str, when: str) -> None:
    """Runs one step in a process of its own that kills itself with SIGKILL before or after the commit."""
    r = subprocess.run(
        [sys.executable, str(CRASH), step, when, str(goal.tenant_id), str(goal.goal_id)],
        env=clean_env() | {"CRASH_DSN": stack.dsn("app"), "PYTHONPATH": os.pathsep.join(sys.path)},
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert (r.returncode, r.stdout.strip()) == (-signal.SIGKILL, "at the point"), r.stderr[-600:]


@pytest.mark.parametrize("when", ["before_commit", "after_commit"])
def test_killed_in_reserve(stack: Stack, when: str) -> None:
    goal = stack.goal()
    crash(stack, goal, "reserve", when)
    expected = Reserved("plan", 1) if when == "before_commit" else Existing("plan", 1, claimed=False)
    assert stack.reserve(goal) == expected
    assert len(stack.rows(goal.tenant_id, "SELECT 1 FROM agent_runs")) == 1
    assert stack.rows(goal.tenant_id, "SELECT used_minor FROM spend_days") == [(EST,)]


@pytest.mark.parametrize("when", ["before_commit", "after_commit"])
def test_killed_in_settle(stack: Stack, when: str) -> None:
    goal = stack.goal()
    call(stack, goal)
    crash(stack, goal, "settle", when)
    expected = Settlement("plan", 1, "measured", EST, 5) if when == "before_commit" else NothingOpen()
    assert stack.settle(goal) == expected
    assert stack.settlements(goal) == [("plan", 1, "measured", 5)]
    assert stack.day(goal.tenant_id) == stack.month() == 5


# ---- the agent process and the settlement -------------------------------------------------------------------------------------


def test_a_claim_that_is_not_committed_holds_the_settlement_back(stack: Stack) -> None:
    goal = stack.goal()
    stack.reserve(goal)
    before = stack.image(goal)
    with pytest.raises(Stop), tenant_transaction(stack.agent, goal.tenant_id) as holder:
        holder.execute(text(CLAIM), ids(goal) | {"p": "plan", "n": 1})
        with pytest.raises(exc.DBAPIError, match="lock timeout"), tenant_transaction(stack.app, goal.tenant_id) as c:
            c.execute(text("SET LOCAL lock_timeout = '200ms'"))
            settle(c, goal)
        assert stack.image(goal) == before
        raise Stop
    assert stack.settle(goal) == Settlement("plan", 1, "not_started", EST, 0)


@pytest.mark.parametrize("ends", ["commit", "rollback"])
def test_an_answer_on_its_way_at_the_limit_is_waited_for(stack: Stack, ends: str) -> None:
    """The app role may not lock the call, but its INSERT waits for a change of the same key that is not committed."""
    goal = stack.goal()
    stack.reserve(goal)
    stack.claim(goal)
    stack.age(goal, MODEL_CALL_LIMIT_SECONDS - 3)
    before = stack.image(goal)
    with stack.agent.connect() as c, c.begin() as transaction:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(goal.tenant_id)})
        assert finish_on(c, goal, (100, 100), "valid", "plan", 1) == 1
        time.sleep(3.2)
        with pytest.raises(exc.DBAPIError, match="lock timeout"), tenant_transaction(stack.app, goal.tenant_id) as other:
            other.execute(text("SET LOCAL lock_timeout = '200ms'"))
            settle(other, goal)
        assert stack.image(goal) == before
        transaction.commit() if ends == "commit" else transaction.rollback()
    expected = ("measured", 5) if ends == "commit" else ("unknown", EST)
    assert stack.settle(goal) == Settlement("plan", 1, expected[0], EST, expected[1])
    assert stack.day(goal.tenant_id) == expected[1]
