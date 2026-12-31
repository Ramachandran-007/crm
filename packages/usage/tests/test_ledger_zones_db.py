"""Two processes with different REVENUEOS_SPEND_WINDOW_TZ (S04_SECURITY_REVIEW.md 8.5, SR-146). Only one zone may count a window."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from functools import partial
from itertools import count
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from conftest import Clock
from sqlalchemy import exc, text
from usage_testkit import EST, HIGH, NOON, TZ, Limited, Stack, ids, reserve_on, together

from revenueos_contracts import (
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_GOAL_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    GoalRef,
    SpendWindow,
    window_start_utc,
)
from revenueos_persistence import tenant_transaction
from revenueos_persistence.goal_writes import change_status
from revenueos_usage import (
    LedgerError,
    Refused,
    Reserved,
    Settlement,
    SpendWindowConflictError,
    ledger,
    remaining,
    window_closed,
)

CONFLICT = Refused(ledger.LimitKind.WINDOW_CONFLICT)
NEAR = ("UTC", "America/New_York", "Asia/Tokyo", "Pacific/Honolulu")
FAR = ("Pacific/Kiritimati", "Pacific/Pago_Pago")  # their days are among those that the index of the days misses
_unused = count(0)


def fresh_month(zone: str = TZ) -> datetime:
    """The start of a month that no other test uses, nor the month beside it: the rows of the counters cannot be deleted."""
    n = 3 * next(_unused)
    return datetime(2030 + n // 12, n % 12 + 1, 1, tzinfo=ZoneInfo(zone)).astimezone(UTC)


def starts(now: datetime, zone: str) -> tuple[datetime, datetime]:
    return window_start_utc(now, zone, SpendWindow.DAY), window_start_utc(now, zone, SpendWindow.MONTH)


def reserve_in(stack: Stack, goal: GoalRef, zone: str) -> Any:
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        return reserve_on(c, goal, tz=zone)


def remaining_in(stack: Stack, goal: GoalRef, zone: str) -> int:
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        return remaining(c, Limited(goal.tenant_id, goal.goal_id, HIGH), zone)


def closed_in(stack: Stack, goal: GoalRef, zone: str) -> Any:
    with tenant_transaction(stack.app, goal.tenant_id) as c:
        return window_closed(c, goal.tenant_id, zone)


def counters(stack: Stack, goal: GoalRef) -> list[Any]:
    """The rows of the tenant's days and of all months."""
    return [
        dict(stack.rows(goal.tenant_id, f"SELECT window_start, used_minor FROM {t}")) for t in ("spend_days", "spend_months")
    ]


def everything(stack: Stack, goal: GoalRef) -> list[Any]:
    return [*stack.image(goal), *counters(stack, goal)]


def refused_everywhere(stack: Stack, goal: GoalRef, zone: str) -> None:
    """The three answers agree, and nothing is left behind, not even an empty day."""
    before = everything(stack, goal)
    assert reserve_in(stack, goal, zone) == CONFLICT
    for read in (remaining_in, closed_in):
        with pytest.raises(SpendWindowConflictError):
            read(stack, goal, zone)
    assert everything(stack, goal) == before


def test_the_reads_fail_as_every_other_error_of_the_ledger() -> None:
    assert issubclass(SpendWindowConflictError, LedgerError)  # the API answers 503 and makes no goal


@pytest.mark.parametrize("row", ["day", "month"])
@pytest.mark.parametrize("zone", [*NEAR, *FAR])
def test_a_process_with_another_zone_books_nothing(stack: Stack, zone: str, row: str) -> None:
    """It would count the same day and month in rows of its own, so that two processes spend twice the cap."""
    goal = stack.goal()
    if row == "day":  # without it only the month is there already
        stack.set_counters(goal.tenant_id, day=0)
    refused_everywhere(stack, goal, zone)
    assert stack.rows(goal.tenant_id, "SELECT 1 FROM agent_runs") == []
    assert stack.reserve(goal) == Reserved("plan", 1)


@pytest.mark.parametrize("other_first", [False, True])
@pytest.mark.parametrize("other", [*NEAR, *FAR])
def test_the_first_zone_holds_the_month_at_every_hour(stack: Stack, clock: Clock, other: str, other_first: bool) -> None:
    """Also while the two disagree about the date, in both directions."""
    first, second = (other, TZ) if other_first else (TZ, other)
    middle = fresh_month() + timedelta(days=14)
    tenant = stack.tenant()
    late = stack.goal(tenant)
    clock.now = middle
    assert reserve_in(stack, stack.goal(tenant), first) == Reserved("plan", 1)
    same_date = set()
    for hours in range(0, 48, 3):
        clock.now = middle + timedelta(hours=hours)
        same_date.add(clock.now.astimezone(ZoneInfo(first)).date() == clock.now.astimezone(ZoneInfo(second)).date())
        refused_everywhere(stack, late, second)
    assert same_date == {True, False}
    assert reserve_in(stack, late, first) == Reserved("plan", 1)


# ---- the start of a month ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("west", ["UTC", "America/New_York", "Pacific/Honolulu"])
def test_known_at_a_month_s_start_two_zones_use_two_rows(stack: Stack, clock: Clock, west: str) -> None:
    """Accepted in the review (8.5): India is in the new month, the other zone still in the old one, for up to 26 hours. What the
    old month has left can be spent beside the new one. It ends exactly when the other zone gets into the new month."""
    new = fresh_month()
    clock.now = new + timedelta(hours=1)
    tenant = stack.tenant()
    old_goal, new_goal, late = (stack.goal(tenant) for _ in range(3))
    assert reserve_in(stack, old_goal, west) == Reserved("plan", 1)
    assert reserve_in(stack, new_goal, TZ) == Reserved("plan", 1)
    (old_day, old_month), (new_day, new_month) = starts(clock.now, west), starts(clock.now, TZ)
    days, months = counters(stack, late)
    assert days == {old_day: EST, new_day: EST}
    assert (months[old_month], months[new_month]) == (EST, EST)

    with tenant_transaction(stack.app, tenant) as c:  # the one is full, and the other does not see it
        full = {"u": SPEND_CAP_GLOBAL_MONTH_MINOR, "w": old_month}
        c.execute(text("UPDATE spend_months SET used_minor = :u WHERE window_start = :w"), full)
    assert (remaining_in(stack, late, west), remaining_in(stack, late, TZ)) == (0, SPEND_CAP_PER_GOAL_MINOR)
    assert closed_in(stack, late, west).limit_kind == "global_month" and closed_in(stack, late, TZ) is None
    assert reserve_in(stack, late, west) == Refused(ledger.LimitKind.GLOBAL_MONTH)

    end = new.astimezone(ZoneInfo(TZ)).replace(tzinfo=ZoneInfo(west)).astimezone(UTC)
    assert timedelta(0) < end - new <= timedelta(hours=26)
    clock.now = end - timedelta(microseconds=1)
    assert closed_in(stack, late, west).limit_kind == "global_month"
    clock.now = end
    refused_everywhere(stack, late, west)
    clock.now = new - timedelta(microseconds=1)  # and India may not book in the old month
    refused_everywhere(stack, late, TZ)


def test_at_a_month_s_start_a_far_zone_is_refused_for_the_same_tenant(stack: Stack, clock: Clock) -> None:
    """Pago Pago's last day of the month has the key of India's first one, so the day decides although the months differ."""
    new = fresh_month()
    clock.now = new + timedelta(hours=1)
    tenant = stack.tenant()
    assert reserve_in(stack, stack.goal(tenant), "Pacific/Pago_Pago") == Reserved("plan", 1)
    refused_everywhere(stack, stack.goal(tenant), TZ)


# ---- settle ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("west", ["UTC", "Pacific/Honolulu"])
def test_settle_uses_the_rows_of_the_run_whoever_holds_the_present_window(
    stack: Stack, clock: Clock, monkeypatch: pytest.MonkeyPatch, west: str
) -> None:
    new = fresh_month()
    clock.now = new + timedelta(hours=1)
    tenant = stack.tenant()
    old_goal, new_goal = stack.goal(tenant), stack.goal(tenant)
    windows = starts(clock.now, west), starts(clock.now, TZ)
    assert reserve_in(stack, old_goal, west) == reserve_in(stack, new_goal, TZ) == Reserved("plan", 1)
    for goal in (old_goal, new_goal):
        stack.claim(goal)
        assert stack.finish(goal) == 1
    clock.now = new + timedelta(days=3)  # now India holds the month, and the other zone could not reserve
    refused_everywhere(stack, stack.goal(tenant), west)

    def never(*_: Any) -> Any:
        raise AssertionError("settle asked for the window of now")

    monkeypatch.setattr(ledger, "_windows", never)
    monkeypatch.setattr(ledger, "_lock_used", never)
    for goal, expected in ((old_goal, (5, EST)), (new_goal, (5, 5))):
        assert stack.settle(goal) == Settlement("plan", 1, ledger.SettlementOutcome.MEASURED, EST, 5)
        days, months = counters(stack, goal)
        assert tuple(days[day] for day, _ in windows) == tuple(months[month] for _, month in windows) == expected


# ---- the refusal inside the caller's transaction ---------------------------------------------------------------------------


def test_after_the_refusal_the_caller_pauses_the_goal_in_the_same_transaction(
    stack: Stack, caplog: pytest.LogCaptureFixture
) -> None:
    goal = stack.goal()
    before = counters(stack, goal)
    with caplog.at_level(logging.DEBUG, "revenueos_usage"), tenant_transaction(stack.app, goal.tenant_id) as c:
        assert reserve_on(c, goal, tz="UTC") == CONFLICT
        version = c.execute(text("SELECT row_version FROM goals WHERE id = :g"), ids(goal)).scalar_one()
        assert change_status(c, goal.tenant_id, goal.goal_id, "planning", "paused_budget", version, "planning")
    assert stack.rows(goal.tenant_id, "SELECT status FROM goals") == [("paused_budget",)]
    assert counters(stack, goal) == before
    (line,) = caplog.records
    usual = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}
    assert {k: v for k, v in line.__dict__.items() if k not in usual} == {
        "event": "spend_window_conflict", "tenant_id": str(goal.tenant_id), "goal_id": str(goal.goal_id),
    }  # fmt: skip
    assert (line.levelname, line.msg, line.args) == ("ERROR", "another time zone holds the spending window", ())


def test_an_ordinary_refusal_has_no_such_line(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    goal = stack.goal()
    stack.set_counters(goal.tenant_id, day=SPEND_CAP_PER_TENANT_DAY_MINOR)
    with caplog.at_level(logging.DEBUG, "revenueos_usage"):
        assert stack.reserve(goal) == Refused(ledger.LimitKind.TENANT_DAY)
    assert caplog.records == []


def test_the_refusal_holds_no_counter(stack: Stack) -> None:
    """The day that it had added is gone at once, and not only when the caller commits."""
    tenant = stack.tenant()
    wrong, right = stack.goal(tenant), stack.goal(tenant)
    with tenant_transaction(stack.app, tenant) as c:
        # 27 December in Honolulu: the day is accepted beside India's, the month is not
        assert reserve_on(c, wrong, tz="Pacific/Honolulu") == CONFLICT
        assert c.execute(text("SELECT count(*) FROM spend_days")).scalar_one() == 0
        with tenant_transaction(stack.app, tenant) as other:
            other.execute(text("SET LOCAL lock_timeout = '500ms'"))
            assert reserve_on(other, right) == Reserved("plan", 1)


def test_any_other_violation_is_an_exception(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    goal = stack.goal()
    before = everything(stack, goal)
    plain = text("INSERT INTO spend_months (window_start) VALUES (:month_start)")
    monkeypatch.setattr(ledger, "_ADD_MONTH_SQL", plain)
    with pytest.raises(exc.IntegrityError, match="spend_months_pkey"):
        stack.reserve(goal)
    assert everything(stack, goal) == before


def test_two_zones_at_once_give_one_of_them_the_month(stack: Stack, clock: Clock) -> None:
    """The first rows of a new month, wanted by both at the same moment."""
    clock.now = fresh_month() + timedelta(days=14)
    each = 10
    zones = [TZ, "UTC"] * each
    goals = [stack.goal() for _ in zones]
    answers = together([partial(reserve_in, stack, goal, zone) for goal, zone in zip(goals, zones, strict=True)])
    by_zone = {zone: {str(a) for a, z in zip(answers, zones, strict=True) if z == zone} for zone in (TZ, "UTC")}
    assert sorted(by_zone.values(), key=str) == sorted([{str(Reserved("plan", 1))}, {str(CONFLICT)}], key=str)
    months = counters(stack, goals[0])[1]
    assert [months[m] for _, m in (starts(clock.now, z) for z in (TZ, "UTC")) if m in months] == [each * EST]


# ---- the key ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("table", "index", "columns", "key"),
    [
        ("spend_days", "spend_days_one_zone", "tenant_id, ", ledger._DAY_KEY),
        ("spend_months", "spend_months_one_zone", "", ledger._MONTH_KEY),
    ],
)
def test_the_reads_use_the_key_of_the_live_index(stack: Stack, table: str, index: str, columns: str, key: str) -> None:
    """PostgreSQL writes an expression in its own way, so it writes ours too: as an index that is rolled back again."""
    assert index in ledger._ONE_ZONE_INDEXES and len(ledger._ONE_ZONE_INDEXES) == 2
    definition = text("SELECT pg_get_indexdef(CAST(:name AS regclass))")
    with stack.owner.connect() as c:
        c.execute(text(f"CREATE UNIQUE INDEX own_key ON {table} ({columns}{key.format(start='window_start')})"))
        ours, live = (c.execute(definition, {"name": name}).scalar_one() for name in ("own_key", index))
        c.rollback()
    assert "date_trunc" in live and ours.replace("own_key", index) == live
    read = {"spend_days": ledger._READ_DAY_SQL, "spend_months": ledger._READ_MONTH_SQL}[table].text
    own_start = {"spend_days": ":day_start", "spend_months": ":month_start"}[table]
    both = (key.format(start="window_start"), key.format(start=f"CAST({own_start} AS timestamptz)"))
    assert " = ".join(both) in read


def test_the_clock_of_these_tests_is_in_the_month_of_the_fixture() -> None:
    assert {starts(NOON, z)[1] == starts(NOON, TZ)[1] for z in (*NEAR, *FAR)} == {False}  # each zone starts it elsewhere
    assert {NOON.astimezone(ZoneInfo(z)).month for z in (TZ, *NEAR, *FAR)} == {12}
