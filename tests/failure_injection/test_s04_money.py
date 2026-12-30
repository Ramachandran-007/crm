"""S04-SEC-16 and S04-SPEND-01, -02, -05, -06: the ledger, asked through the activities ``reserve_run``, ``settle_run`` and
``expire_budget_pause``, on a throwaway PostgreSQL and without Temporal. GATE, EXIT.

Expected results: S04_PLANNER_DESIGN.md sections 5, 6, 9.3, 9.4, 10 and 11, S01 list section 4.21 and the negative cases N4-03, -10, -12,
-15, -17, -27, -30, -33, -34. The agent's part of a call is written with SQL, so each outcome is made exactly; that the real
``call_model`` writes these rows is the subject of ``test_s04_call.py``. All amounts are paise.
"""

from __future__ import annotations

import sys
import threading
import time
import types
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from security._db import insert_sql, run
from security._s02 import rolled_back
from security._s04 import DAY, ESTIMATE, GOAL_CAP, MONTH, Ledger, days_ago
from security._scratch import TA, TB, TS, scratch_cluster

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection,
    pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT"),
]
PLANNED = {"outcome": "reserved", "phase": "plan", "run_no": 1}
PAUSED = {"outcome": "paused_budget"}


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


def spend(n: int):
    return getattr(pytest.mark, f"S04_SPEND_{n:02d}")


@pytest.fixture(scope="module")
def scratch() -> Iterator:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def template(scratch):
    db = scratch.new().make_empty_head()
    db.suspended_tenant()
    return db


@pytest.fixture
def ledger(scratch, template) -> Iterator[Ledger]:
    """A new database for each test, and after each test the counters must equal the ledger."""
    bench = Ledger(scratch.new(template.name))
    try:
        yield bench
        bench.books()
    finally:
        bench.close()


def _together(calls: list[Callable]) -> list:
    """All calls at once, each in its own thread, started by one barrier."""
    gate = threading.Barrier(len(calls))

    def one(call: Callable):
        gate.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(one, calls))


# ---------------------------------------------------------------------------
# S04-SPEND-02: refuse and pause, never less
# ---------------------------------------------------------------------------
@spend(2)
@pytest.mark.parametrize("lowest", ["goal", "day", "month"])
@pytest.mark.parametrize("left", [410, 409, 0])
def test_the_lowest_of_three_limits_decides(ledger, lowest, left) -> None:
    """S04-SPEND-02, N4-10: 410 paise left in the lowest limit is enough, 409 is not. Then nothing is reserved, no smaller call is
    tried, and the goal pauses with one event that names neither the limit nor an amount."""
    goal = ledger.goal(limit=left if lowest == "goal" else GOAL_CAP)
    ledger.leave(day=left if lowest == "day" else 100_000, month=left if lowest == "month" else 100_000)
    before = ledger.used()
    answer = ledger.ask("reserve_run", goal)
    if left == 410:
        assert answer == PLANNED and ledger.used() == (before[0] + 410, before[1] + 410)
        run_row = ledger.rows(
            f"SELECT agent, estimate_minor, day_start = {DAY.format('created_at')}, month_start = {MONTH.format('created_at')}, "
            "expires_at <= created_at + interval '450 seconds' FROM agent_runs WHERE goal_id = %s", (goal,))
        assert run_row == [("revenue_director", ESTIMATE, True, True, True)]
        assert ledger.state(goal) == ("planning", 2, None)
    else:
        assert answer == PAUSED and ledger.used() == before and ledger.runs(goal) == []
        assert ledger.state(goal) == ("paused_budget", 3, "planning")
        assert ledger.last_event(goal) == ("goal.budget_paused", 3, "planning", "paused_budget", "budget_not_available", "system")
        payload = ledger.one("SELECT payload FROM domain_events WHERE aggregate_id = %s AND aggregate_version = 3", (goal,))
        assert payload == {"goal_id": str(goal), "from_status": "planning", "to_status": "paused_budget", "reason_code": "budget_not_available"}
        with ledger.no_effect():
            assert ledger.ask("reserve_run", goal) == {"outcome": "stale"}, "a paused goal reserves nothing"


@spend(2)
def test_the_goals_own_cap(ledger) -> None:
    """D-64: the smaller of 500 rupees and the limit in the request, over the whole life of the goal; both windows are open here."""
    for limit, charged, want in ((1_000_000, 49_590, "reserved"), (1_000_000, 49_591, "paused_budget"), (5_000, 4_590, "reserved"),
                                 (5_000, 4_591, "paused_budget")):
        goal = ledger.goal(limit=limit)
        ledger.reserve(goal)
        ledger.claim(goal, "plan", 1)
        ledger.reprice(goal, charged)  # a lost call costs its estimate, so one run stands for all earlier ones
        ledger.move(goal, 160)
        assert ledger.ask("settle_run", goal) == {"outcome": "unknown"}
        assert ledger.ask("reserve_run", goal)["outcome"] == want, (limit, charged)


@spend(2)
def test_a_paused_goal_does_not_come_back_by_itself(ledger) -> None:
    """S04-SPEND-04 (activity part): new money, a new day and a new month do not move a goal out of ``paused_budget``."""
    goal = ledger.goal()
    ledger.leave(day=409)
    assert ledger.ask("reserve_run", goal) == PAUSED
    ledger.leave(day=200_000, month=2_500_000)
    with ledger.no_effect():
        for name in ("reserve_run", "use_run", "run_tool"):
            assert ledger.ask(name, goal) == {"outcome": "stale"}, name
        assert ledger.ask("settle_run", goal) == {"outcome": "nothing_open"}


# ---------------------------------------------------------------------------
# S04-SPEND-01: reserve before, settle after
# ---------------------------------------------------------------------------
@spend(1)
def test_a_reservation_is_made_once(ledger) -> None:
    """Section 5.3 step 6: the same reservation comes back until it is claimed; then the call is open and no money is looked at."""
    goal = ledger.goal()
    ledger.reserve(goal)
    with ledger.no_effect():
        assert ledger.ask("reserve_run", goal) == PLANNED
    ledger.claim(goal, "plan", 1)
    ledger.leave(day=0, month=0)
    with ledger.no_effect():
        assert ledger.ask("reserve_run", goal) == {"outcome": "call_open"}


# name: (what the agent left behind, seconds since, answer of settle_run, charge)
SETTLED = {
    "nobody claimed it": (None, 5, "not_started", 0),
    "measured": (("invalid", {"code": "schema", "tokens": (1_000, 1_000)}), 5, "measured", 50),
    "measured, rounded up": (("invalid", {"code": "schema", "tokens": (1, 0)}), 5, "measured", 1),
    "free": (("invalid", {"code": "context_too_large", "tokens": (0, 0)}), 5, "measured", 0),
    "exactly the estimate": (("invalid", {"code": "schema", "tokens": (24_576, 4_096)}), 5, "measured", 410),
    "one token too many in": (("invalid", {"code": "schema", "tokens": (24_577, 0)}), 5, "unknown", 410),
    "one token too many out": (("invalid", {"code": "schema", "tokens": (0, 4_097)}), 5, "unknown", 410),
    "a thousand million tokens": (("valid", {"answer": {"summary": "x"}, "tokens": (10**9, 10**9)}), 5, "unknown", 410),
    "no token count": (("invalid", {"code": "model_error", "tokens": (None, None)}), 5, "unknown", 410),
    "one count missing": (("invalid", {"code": "schema", "tokens": (500, None)}), 5, "unknown", 410),
    "stopped": (("stopped", {"tokens": (None, None)}), 5, "stopped", 410),
    "stopped with cheap counts": (("stopped", {"tokens": (1, 1)}), 5, "stopped", 410),
    "lost": ("claimed", 160, "unknown", 410),
    "lost long ago": ("claimed", 90_000, "unknown", 410),
}


@spend(1)
@pytest.mark.parametrize("case", list(SETTLED))
def test_what_a_call_costs_in_the_end(ledger, case) -> None:
    """The table of section 5.4: the charge of each outcome, in both counters; the second question finds nothing. An unknown call is
    never released, however old it is."""
    left, age, outcome, charged = SETTLED[case]
    goal = ledger.goal()
    key = ledger.reserve(goal)
    if left:
        ledger.claim(goal, "plan", 1)
    if isinstance(left, tuple):
        ledger.finish(key, left[0], **left[1])
    ledger.move(goal, age)
    assert ledger.ask("settle_run", goal) == {"outcome": outcome}
    assert ledger.runs(goal)[0][-2:] == (outcome, charged) and ledger.used() == (charged, charged)
    assert ledger.runs(goal)[0][2] == ("agent" if left else "settlement")
    assert ledger.state(goal) == ("planning", 2, None)
    with ledger.no_effect():
        assert ledger.ask("settle_run", goal) == {"outcome": "nothing_open"}


@spend(1)
@sec(10)
def test_a_running_call_is_not_settled(ledger) -> None:
    """S04-SEC-10 (d) (SR-134), N4-27: "not yet", with the seconds left of 150 on database time, and nothing changed."""
    goal = ledger.goal()
    key = ledger.reserve(goal)
    ledger.claim(goal, "plan", 1)
    for age, low, high in ((0, 140, 150), (100, 40, 50), (40, 1, 10)):  # 0 s, 100 s and 140 s after the claim
        ledger.move(goal, age)
        with ledger.no_effect():
            answer = ledger.ask("settle_run", goal)
        assert answer["outcome"] == "not_yet" and low <= answer["seconds"] <= high, (age, answer)
    ledger.finish(key, "invalid", code="schema", tokens=(1_000, 1_000))
    assert ledger.ask("settle_run", goal) == {"outcome": "measured"}, "its own result counts"
    assert ledger.used() == (50, 50)


@spend(1)
def test_an_overrun_is_charged_and_pauses(ledger) -> None:
    """S04-SPEND-01, N4-15, N4-30: more than was reserved is charged in full, also above every cap, and the goal pauses. No reported count can
    do that (SR-143), so the reservation is made smaller here, as if prices or bounds had changed since. The finding of the monitor is in
    ``test_s04_monitor.py``."""
    goal = ledger.goal()
    ledger.leave(day=410, month=410)
    key = ledger.reserve(goal)
    ledger.claim(goal, "plan", 1)
    ledger.reprice(goal, 100)
    ledger.leave(day=0, month=0)
    ledger.finish(key, "valid", answer={"summary": "x"}, tokens=(24_576, 4_096))
    assert ledger.ask("settle_run", goal) == {"outcome": "overrun"}
    assert ledger.runs(goal)[0][-2:] == ("overrun", 410)
    assert ledger.used() == (200_310, 2_500_310)
    assert ledger.state(goal) == ("paused_budget", 3, "planning")
    assert ledger.last_event(goal) == ("goal.budget_paused", 3, "planning", "paused_budget", "cost_overrun", "system")


@spend(1)
@sec(13)
@pytest.mark.parametrize("change", ["paused", "cancelled", "failed", "overdue", "suspended", "quarantined"])
def test_money_is_settled_whatever_happened_to_the_goal(ledger, change) -> None:
    """Section 5.4: the state of goal and tenant decides about new work, never about money that may have been spent. No state changes."""
    goal = ledger.goal()
    ledger.reserve(goal)
    ledger.claim(goal, "plan", 1)
    ledger.move(goal, 160)
    if change == "suspended":
        ledger.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TA}';")
    elif change == "quarantined":
        ledger.quarantine(goal)
    elif change == "overdue":
        ledger.set_goal(goal, deadline=days_ago(1))
    else:
        ledger.set_goal(goal, status=change, interrupted_status="planning" if change == "paused" else None)
    state = ledger.state(goal)
    assert ledger.ask("settle_run", goal) == {"outcome": "unknown"}
    assert ledger.state(goal) == state and ledger.used() == (410, 410)
    refused = {"suspended": "tenant_not_active", "quarantined": "held"}.get(change, "stale")
    with ledger.no_effect():
        assert ledger.ask("reserve_run", goal) == {"outcome": refused}


@spend(1)
@sec(13)
def test_who_may_reserve(ledger) -> None:
    """Section 5.3, steps 1 to 5: a foreign workflow ID, another tenant's goal, a suspended tenant, a quarantined event, every state
    but ``planning`` and ``running``, and a passed deadline: no reservation, no counter row, no event."""
    mine, other, held, late = ledger.goals(TA, TA, TA, TA)
    of_s, accepted = ledger.goal(TS), ledger.goal(status="accepted")
    ledger.quarantine(held)
    ledger.set_goal(late, deadline=days_ago(0, 1))
    states = {}
    for status, before in (("paused", "planning"), ("blocked", "planning"), ("paused_budget", "running"), ("cancelled", None), ("failed", None),
                           ("completed", None), ("awaiting_approval", None)):
        states[status] = ledger.goal()
        ledger.set_goal(states[status], status=status, interrupted_status=before)
    with ledger.no_effect():
        for name in ("reserve_run", "settle_run", "use_run", "run_tool"):
            assert ledger.ask(name, mine, under=f"goal/{TA}/{other}") == "not_this_goal", name
            assert ledger.ask(name, mine, tenant=TB) == {"outcome": "goal_not_found"}, name
            assert ledger.ask(name, uuid.uuid4()) == {"outcome": "goal_not_found"}, name
        for name in ("reserve_run", "use_run", "run_tool"):
            assert ledger.ask(name, of_s, tenant=TS) == {"outcome": "tenant_not_active"}, name
            assert ledger.ask(name, held) == {"outcome": "held"}, name
            for what, goal in ({"late": late, "accepted": accepted} | states).items():
                assert ledger.ask(name, goal) == {"outcome": "stale"}, (name, what)
    assert ledger.ask("reserve_run", mine) == PLANNED  # control


@spend(1)
def test_no_reservation_when_the_money_cannot_be_read(ledger) -> None:
    """S04-SPEND-01, fail closed: another process holds the month row for longer than the limit of the transaction, or the right is gone."""
    goal = ledger.goal()
    ledger.leave(day=100_000, month=100_000)
    holder = ledger.db.connect("app")
    try:
        with rolled_back(holder, TA):
            assert len(run(holder, "SELECT 1 FROM spend_months FOR UPDATE").rows) == 1
            with ledger.no_effect():
                answer = _error(lambda: ledger.ask("reserve_run", goal))
            assert answer is not None
    finally:
        holder.close()
    ledger.db.sql("REVOKE SELECT ON spend_months FROM revenueos_app;")
    with ledger.no_effect():
        assert _error(lambda: ledger.ask("reserve_run", goal)) is not None
    ledger.db.sql("GRANT SELECT ON spend_months TO revenueos_app;")
    assert ledger.ask("reserve_run", goal) == PLANNED


def _error(call: Callable) -> Exception | None:
    """An activity may raise any error here, but it must not answer."""
    try:
        answer = call()
    except pytest.fail.Exception:
        raise
    except Exception as exc:  # noqa: BLE001
        return exc
    raise AssertionError(f"answered {answer}")


# ---------------------------------------------------------------------------
# S04-SEC-10 (b): attempts
# ---------------------------------------------------------------------------
@sec(10)
@pytest.mark.parametrize(
    ("codes", "reason"),
    [(("schema", "not_json"), "plan_not_usable"), (("model_error", "model_error"), "model_not_available"),
     (("model_timeout", "model_error"), "model_not_available"), ((None, None), "model_not_available"),
     (("context_too_large",), "context_too_large")],
    ids=["two-bad-answers", "two-errors", "timeout-and-error", "two-lost-calls", "context"],
)
def test_two_counted_attempts_then_blocked(ledger, codes, reason) -> None:
    """N4-03, section 5.5: two attempts, each with its own reservation and its own charge, then ``blocked`` and never ``failed``."""
    goal = ledger.goal()
    for run_no, code in enumerate(codes, 1):
        key = ledger.reserve(goal, run_no=run_no)
        ledger.claim(goal, "plan", run_no)
        if code:
            ledger.finish(key, "invalid", code=code, tokens=(1_000, 1_000))
        ledger.move(goal, 160)
        assert ledger.ask("settle_run", goal) == {"outcome": "measured" if code else "unknown"}
    assert ledger.ask("reserve_run", goal) == {"outcome": "blocked"}
    assert ledger.state(goal) == ("blocked", 3, "planning")
    assert ledger.last_event(goal) == ("goal.blocked", 3, "planning", "blocked", reason, "system")
    assert len(ledger.runs(goal)) == len(codes) and ledger.used()[0] == sum(50 if c else 410 for c in codes)
    with ledger.no_effect():
        assert ledger.ask("reserve_run", goal) == {"outcome": "stale"}


@sec(10)
def test_a_stop_and_a_call_that_nobody_began_are_no_counted_attempt(ledger) -> None:
    """Section 5.5: ``stopped`` and ``not_started`` leave the two counted attempts untouched; the stopped ones stay paid. The four
    started calls stay below the bound of five."""
    goal = ledger.goal()
    for run_no, stopped in enumerate((True, False, True, False), 1):
        key = ledger.reserve(goal, run_no=run_no)
        if stopped:
            ledger.claim(goal, "plan", run_no)
            ledger.finish(key, "stopped", tokens=(None, None))
        assert ledger.ask("settle_run", goal) == {"outcome": "stopped" if stopped else "not_started"}
    for run_no in (5, 6):
        key = ledger.reserve(goal, run_no=run_no)
        ledger.claim(goal, "plan", run_no)
        ledger.finish(key, "invalid", code="schema", tokens=(0, 0))
        assert ledger.ask("settle_run", goal) == {"outcome": "measured"}
    assert ledger.ask("reserve_run", goal) == {"outcome": "blocked"} and ledger.used() == (820, 820)


def _stopped(ledger: Ledger, goal: uuid.UUID, run_no: int, *, paused: bool = False) -> None:
    """One call that the agent stores as ``stopped``: because a person paused the goal, or for no reason at all."""
    key = ledger.reserve(goal, run_no=run_no)
    ledger.claim(goal, "plan", run_no)
    if paused:
        ledger.pause(goal)
    ledger.finish(key, "stopped", tokens=(None, None))
    assert ledger.ask("settle_run", goal) == {"outcome": "stopped"}
    if paused:
        ledger.resume(goal)


def _no_more_calls(ledger: Ledger, goal: uuid.UUID, paid: int) -> None:
    """Nothing is reserved, and the goal waits for a person."""
    version, runs = ledger.state(goal)[1], len(ledger.runs(goal))
    assert ledger.ask("reserve_run", goal) == {"outcome": "blocked"}
    assert ledger.state(goal) == ("blocked", version + 1, "planning")
    assert ledger.last_event(goal) == ("goal.blocked", version + 1, "planning", "blocked", "model_not_available", "system")
    assert len(ledger.runs(goal)) == runs and ledger.used() == (paid, paid)


@spend(1)
@sec(10)
def test_five_false_stops_then_blocked(ledger) -> None:
    """SR-143, second condition: the agent process writes ``stopped`` itself. It costs the full estimate and is no counted attempt, so without a
    bound a taken-over agent could spend until a cap. ``MAX_CALLS_PER_PHASE`` = 5 started runs since the goal entered its state."""
    goal = ledger.goal()
    for run_no in range(1, 6):
        _stopped(ledger, goal, run_no)
    _no_more_calls(ledger, goal, 5 * 410)


@spend(1)
@sec(10)
def test_every_started_call_counts_and_an_unstarted_one_does_not(ledger) -> None:
    """A mix: an unusable answer that cost nothing, a ``model_error`` or a lost call, one of them for each goal because two are the counted
    attempts, then two runs that nobody began, which do not count, and four stops: five started calls."""
    for first in ("free", "model_error", "lost"):
        goal, paid = ledger.goal(), ledger.used()[0]
        key = ledger.reserve(goal)
        ledger.claim(goal, "plan", 1)
        if first == "lost":
            ledger.move(goal, 160)
        else:
            ledger.finish(key, "invalid", code="schema" if first == "free" else "model_error", tokens=(0, 0) if first == "free" else (None, None))
        assert ledger.ask("settle_run", goal) == {"outcome": "measured" if first == "free" else "unknown"}
        for run_no in (2, 3):
            ledger.reserve(goal, run_no=run_no)
            assert ledger.ask("settle_run", goal) == {"outcome": "not_started"}
        for run_no in (4, 5, 6, 7):
            _stopped(ledger, goal, run_no)
        assert len(ledger.runs(goal)) == 7, first
        _no_more_calls(ledger, goal, paid + 4 * 410 + (0 if first == "free" else 410))


@sec(10)
def test_a_person_may_pause_and_resume_five_times(ledger) -> None:
    """Five calls that a committed pause stopped: each is paid, each resume starts a new count, and the sixth reservation is made."""
    goal = ledger.goal()
    for run_no in range(1, 6):
        _stopped(ledger, goal, run_no, paused=True)
    assert ledger.ask("reserve_run", goal) == PLANNED | {"run_no": 6}
    assert ledger.state(goal) == ("planning", 12, None) and ledger.used() == (6 * 410, 6 * 410)


@spend(1)
@sec(10)
def test_a_real_pause_starts_the_count_once(ledger) -> None:
    """Four false stops, a real pause and resume, then false stops again: five more calls and not one above. What the agent writes never
    starts a new count."""
    goal = ledger.goal()
    for run_no in (1, 2, 3, 4):
        _stopped(ledger, goal, run_no)
    _stopped(ledger, goal, 5, paused=True)
    for run_no in range(6, 11):
        _stopped(ledger, goal, run_no)
    _no_more_calls(ledger, goal, 10 * 410)


@spend(1)
def test_a_paid_answer_is_used_without_a_second_call(ledger) -> None:
    """N4-16: a settled, valid answer that nobody used yet is ``ready``, also with no money left and after a day."""
    goal = ledger.goal()
    key = ledger.reserve(goal)
    ledger.claim(goal, "plan", 1)
    ledger.finish(key, "valid", answer={"summary": "x"})
    assert ledger.ask("settle_run", goal) == {"outcome": "measured"}
    ledger.leave(day=0, month=0)
    ledger.move(goal, 86_400)
    with ledger.no_effect():
        assert ledger.ask("reserve_run", goal) == {"outcome": "ready"}


# ---------------------------------------------------------------------------
# S04-SPEND-05, -06
# ---------------------------------------------------------------------------
@spend(6)
def test_a_call_belongs_to_the_window_of_its_reservation(ledger) -> None:
    """N4-17: reserved on the last day of a month in Kolkata, settled today. The old day and the old month are corrected, those of
    today are not touched."""
    goal = ledger.goal()
    key = ledger.reserve(goal)
    ledger.claim(goal, "plan", 1)
    ledger.finish(key, "invalid", code="schema", tokens=(1_000, 1_000))
    ledger.db.sql(
        "UPDATE agent_runs SET day_start = '2026-10-30 18:30:00+00', month_start = '2026-09-30 18:30:00+00'; "
        "DELETE FROM spend_days; DELETE FROM spend_months; "
        f"INSERT INTO spend_days VALUES ('{TA}', '2026-10-30 18:30:00+00', 410); INSERT INTO spend_months VALUES ('2026-09-30 18:30:00+00', 410);")
    assert ledger.ask("settle_run", goal) == {"outcome": "measured"}
    assert ledger.used() == (0, 0)
    assert ledger.rows("SELECT used_minor FROM spend_days WHERE window_start = '2026-10-30 18:30:00+00'") == [(50,)]
    assert ledger.rows("SELECT used_minor FROM spend_months WHERE window_start = '2026-09-30 18:30:00+00'") == [(50,)]


@spend(5)
def test_seven_days_on_database_time(ledger, monkeypatch) -> None:
    """S04-SPEND-05: 10 s before 7 x 24 h the goal is still paused, 1 s after them it is cancelled, by the system, with an event of its
    own and nothing deleted. A worker whose clock is a year ahead changes nothing."""
    early, due, held, version = ledger.goals(TA, TA, TA, TA)
    of_s = ledger.goal(TS)
    for goal, entered in ((early, days_ago(7, -10)), (due, days_ago(7, 1)), (held, days_ago(8)), (version, days_ago(8)), (of_s, days_ago(8))):
        ledger.set_goal(goal, status="paused_budget", interrupted_status="planning", status_entered_at=entered)
    ledger.activity("expire_budget_pause")
    _clock_a_year_ahead(monkeypatch)
    with ledger.no_effect():
        assert ledger.ask("expire_budget_pause", early, row_version=2)["outcome"] == "stale"
        assert ledger.ask("expire_budget_pause", version, row_version=1)["outcome"] == "stale"
        assert ledger.ask("expire_budget_pause", of_s, tenant=TS, row_version=2)["outcome"] == "tenant_not_active"
    counted = ledger.one("SELECT count(*) FROM goals")
    assert ledger.ask("expire_budget_pause", due, row_version=2)["outcome"] == "applied"
    assert ledger.state(due) == ("cancelled", 3, None) and ledger.one("SELECT count(*) FROM goals") == counted
    assert ledger.last_event(due) == ("goal.budget_expired", 3, "paused_budget", "cancelled", "budget_pause_expired", "system")
    with ledger.no_effect():
        assert ledger.ask("expire_budget_pause", due, row_version=2)["outcome"] in ("repeated", "stale")


@spend(5)
def test_the_last_second_of_the_seven_days(ledger) -> None:
    """Q-86 to the second: 1 s before 7 x 24 h the goal is still paused, and at 7 x 24 h it is cancelled. ``now()`` of this database stands still
    at the chosen moment, for the statements that are sent to it; the machine's clock is the same as ever."""
    entered = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    goal = ledger.goal()
    ledger.set_goal(goal, status="paused_budget", interrupted_status="planning", status_entered_at=entered)
    ledger.db.sql(f'CREATE SCHEMA qa_clock; GRANT USAGE ON SCHEMA qa_clock TO PUBLIC; ALTER DATABASE "{ledger.db.name}" '
                  "SET search_path = qa_clock, pg_catalog, public;")
    assert ledger.rows("SELECT rolname FROM pg_roles WHERE rolname LIKE 'revenueos_%%' AND NOT rolsuper AND has_schema_privilege(oid, 'qa_clock', 'CREATE')"
                       ) == [], "a role of the product could set this clock"

    def at(moment: datetime) -> str:
        ledger.db.sql(f"CREATE OR REPLACE FUNCTION qa_clock.now() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT '{moment}'::timestamptz $$;")
        ledger.app.dispose()
        return ledger.ask("expire_budget_pause", goal, row_version=2)["outcome"]

    end = entered + timedelta(days=7)
    with ledger.no_effect():
        assert at(end - timedelta(seconds=1)) == "stale"
        assert at(end - timedelta(microseconds=1)) == "stale"
    assert at(end) == "applied" and ledger.state(goal)[:2] == ("cancelled", 3)
    assert ledger.last_event(goal) == ("goal.budget_expired", 3, "paused_budget", "cancelled", "budget_pause_expired", "system")


def _clock_a_year_ahead(monkeypatch) -> None:
    """``time.time`` is what ``datetime.now`` does not use, so all of them are changed: the module ``time`` for everybody, and ``datetime`` in
    every module of the product and for whoever imports it from now on."""
    real, real_datetime, seconds, ns = sys.modules["datetime"], datetime, time.time, time.time_ns

    class AnyDatetime(type):
        def __instancecheck__(cls, value):  # the product also asks whether a value of the database is a datetime
            return isinstance(value, real_datetime)

    class Ahead(real_datetime, metaclass=AnyDatetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) + timedelta(days=365)

    ahead = types.ModuleType("datetime")
    vars(ahead).update({k: v for k, v in vars(real).items() if k != "datetime"}, datetime=Ahead)
    changed = {id(real): ahead, id(real_datetime): Ahead}
    for name, module in list(sys.modules.items()):
        if name.startswith("revenueos_") and id(getattr(module, "datetime", None)) in changed:
            monkeypatch.setattr(module, "datetime", changed[id(module.datetime)])
    monkeypatch.setitem(sys.modules, "datetime", ahead)
    monkeypatch.setattr(time, "time", lambda: seconds() + 365 * 86_400)
    monkeypatch.setattr(time, "time_ns", lambda: ns() + 365 * 86_400 * 10**9)
    assert __import__("datetime").datetime.now(UTC) - real_datetime.now(UTC) > timedelta(days=364), "vacuous: the clock is the same"


# ---------------------------------------------------------------------------
# S04-SEC-16: races
# ---------------------------------------------------------------------------
@pytest.fixture
def crowd(scratch, template) -> Iterator[Ledger]:
    bench = Ledger(scratch.new(template.name), pool=50)
    try:
        yield bench
        bench.books()
    finally:
        bench.close()


def _race(crowd: Ledger, tenants: list[uuid.UUID], fits: int) -> list[uuid.UUID]:
    goals = crowd.goals(*tenants)
    answers = _together([lambda g=g, t=t: crowd.ask("reserve_run", g, tenant=t)["outcome"] for g, t in zip(goals, tenants, strict=True)])
    assert Counter(answers) == {"reserved": fits, "paused_budget": len(goals) - fits}
    assert Counter(crowd.state(g)[0] for g in goals) == {"planning": fits, "paused_budget": len(goals) - fits}
    assert crowd.one("SELECT count(*) FROM agent_runs") == fits
    return [g for g, a in zip(goals, answers, strict=True) if a == "reserved"]


@sec(16)
def test_fifty_goals_of_one_tenant_share_one_day(crowd) -> None:
    """S04-SEC-16, N4-10: room for 20 calls and one paisa less than a 21st. Tolerance 0."""
    crowd.leave(day=21 * ESTIMATE - 1)
    _race(crowd, [TA] * 50, 20)
    assert crowd.used()[0] == 200_000 - 21 * ESTIMATE + 1 + 20 * ESTIMATE <= 200_000


@sec(16)
def test_fifty_goals_of_two_tenants_share_one_month(crowd) -> None:
    """S04-SEC-16, N4-10: the month is the lowest limit and belongs to no tenant."""
    crowd.leave(month=20 * ESTIMATE)
    _race(crowd, [TA, TB] * 25, 20)
    assert crowd.used()[1] == 2_500_000


@sec(16)
def test_the_same_goal_asked_fifty_times(crowd) -> None:
    """One goal, 50 forged or repeated activities: one reservation, one charge."""
    goal = crowd.goal()
    answers = _together([lambda: crowd.ask("reserve_run", goal) for _ in range(50)])
    assert answers == [PLANNED] * 50 and len(crowd.runs(goal)) == 1 and crowd.used() == (410, 410)


@sec(16)
@spend(1)
def test_claim_and_settlement_at_the_same_moment(crowd) -> None:
    """N4-34: 60 runs; the agent claims while the settlement closes the run. Exactly one of them wins, and the money follows."""
    goals = crowd.goals(*[TA] * 60)
    for goal in goals:
        crowd.reserve(goal)
    agents = [crowd.db.connect("agent") for _ in range(4)]
    won = Counter()
    try:
        def claim(conn, goal) -> str:
            conn.execute("BEGIN")
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TA),))
            out = run(conn, *insert_sql("model_calls", {"tenant_id": TA, "goal_id": goal, "phase": "plan", "run_no": 1, "claimed_by": "agent"}))
            conn.execute("COMMIT" if out.ok else "ROLLBACK")
            return "agent" if out.ok else str(out.sqlstate)

        for i in range(0, len(goals), 4):
            some = goals[i:i + 4]
            answers = _together([lambda c=c, g=g: claim(c, g) for c, g in zip(agents, some, strict=True)]
                                + [lambda g=g: crowd.ask("settle_run", g)["outcome"] for g in some])
            for goal, claimed, settled in zip(some, answers[:4], answers[4:], strict=True):
                (row,) = crowd.runs(goal)
                if claimed == "agent":
                    assert settled == "not_yet" and row[2:] == ("agent", None, None, None, None), (claimed, settled, row)
                else:
                    assert claimed in ("42501", "23505") and settled == "not_started", (claimed, settled)
                    assert row[2:] == ("settlement", None, None, "not_started", 0), row
                won[row[2]] += 1
    finally:
        for conn in agents:
            conn.close()
    assert crowd.used() == (410 * won["agent"],) * 2
    print(f"won by: {dict(won)}")


@sec(16)
def test_reservations_settlements_and_commands_mixed(crowd) -> None:
    """N4-12: 48 threads on 12 goals of two tenants reserve, settle, pause and resume. No deadlock, and the counters equal the ledger
    (the fixture compares them). A pause holds only the lock of its goal, as the API does."""
    tenants = [TA, TB] * 6
    goals = crowd.goals(*tenants)

    def work(i: int) -> set[str]:
        goal, tenant, seen = goals[i % 12], tenants[i % 12], set()
        for turn in range(6):
            if i < 24:
                name = "reserve_run" if (i + turn) % 2 else "settle_run"
                seen.add(crowd.ask(name, goal, tenant=tenant)["outcome"])
            else:
                _pause_or_resume(crowd, goal, tenant)
        return seen

    outcomes = set().union(*_together([lambda i=i: work(i) for i in range(48)]))
    assert outcomes <= {"reserved", "stale", "nothing_open", "not_started", "ready", "call_open"}, outcomes
    assert {"reserved", "not_started"} <= outcomes, f"vacuous: {outcomes}"


def _pause_or_resume(crowd: Ledger, goal: uuid.UUID, tenant: uuid.UUID) -> None:
    from sqlalchemy import text

    from revenueos_persistence import tenant_transaction

    with tenant_transaction(crowd.app, tenant) as conn:
        status = conn.execute(text("SELECT status FROM goals WHERE id = :g FOR UPDATE"), {"g": goal}).scalar_one()
        new, old = ("planning", None) if status == "paused" else ("paused", "planning")
        conn.execute(text("UPDATE goals SET status = :s, interrupted_status = :i WHERE id = :g"), {"s": new, "i": old, "g": goal})
