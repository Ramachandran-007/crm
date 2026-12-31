"""The ledger of model costs (docs/architecture/S04_PLANNER_DESIGN.md §5, §6 and §10; D-64, Q-85 to Q-87).

A call is paid for before it starts: ``reserve`` books the full estimate, ``settle`` replaces it with what the call cost.
``check_budget`` only answers whether an amount would fit now. All three run inside the caller's ``tenant_transaction`` as the
app role, and book everything or, after a rollback, nothing. They never change a goal: the caller does that, in the same
transaction, from their answer.

**Lock order everywhere: goal, tenant (shared), tenant-day, month.** The month row is the same for all tenants, so it comes
last and is held only for the last statements before the commit. That lock is what keeps 50 reservations at once under a cap.
So each of the three needs a transaction of its own, and a second one in the same transaction is refused: around midnight
``settle`` can hold the old day and the month, and asking for the new day after that would break the order.

Amounts are whole paise. Nothing is clamped: an estimate above what is left is refused. An unknown outcome keeps the full
estimate for good. Any exception from here means that nothing may be called or charged: the caller must roll back.

``tz`` is REVENUEOS_SPEND_WINDOW_TZ, the same in every process that uses the ledger. The first zone that books in a window holds
it (two unique indexes of migration 0005). With another zone ``reserve`` refuses, and the two reads raise (SR-146). What
remains: at the start of a month, for up to 26 hours, one zone can still book in the old month and another in the new one.

The caller sets the time limits of its transaction. The isolation level must be READ COMMITTED, PostgreSQL's default: each
statement after a lock has to see what was committed while it waited. A stricter level fails, it does not overspend.
"""

from __future__ import annotations

import logging
import uuid
import weakref
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Final, Protocol

from sqlalchemy import Connection, TextClause, text
from sqlalchemy.exc import IntegrityError

from revenueos_contracts import (
    MAX_CALLS_PER_PHASE,
    MAX_RUN_NO,
    MAX_SAFE_INTEGER,
    MODEL_CALL_ESTIMATE_MINOR,
    MODEL_CALL_LIMIT_SECONDS,
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_GOAL_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    ModelCallOutcome,
    SettlementOutcome,
    SpendWindow,
    model_cost_minor,
    parse_phase,
    remaining_budget_minor,
    reservation_allowed,
    retry_after_seconds,
    window_remaining_minor,
    window_start_utc,
)
from revenueos_persistence.effect_guard import LockedGoal

__all__ = [
    "CallsUsedUp",
    "Existing",
    "GoalKey",
    "GoalNotFoundError",
    "LedgerError",
    "LimitKind",
    "LimitedGoal",
    "NotYet",
    "NothingOpen",
    "Refused",
    "Reserved",
    "RunContract",
    "Settlement",
    "SpendWindowConflictError",
    "WindowClosed",
    "check_budget",
    "remaining",
    "reserve",
    "settle",
    "window_closed",
]

_log = logging.getLogger(__name__)
_LAST_USE: Final = "revenueos_usage.last_use"  # in ``Connection.info``: the transaction that used the ledger last


class LedgerError(RuntimeError):
    """The ledger cannot answer safely. Nothing was booked, if the caller rolls back."""


class GoalNotFoundError(LedgerError):
    """No such goal for this tenant: unknown, or another tenant's (the same answer, A-01)."""


class SpendWindowConflictError(LedgerError):
    """A counter of this day or month was started with another time zone, so what is left is not known here."""


class GoalKey(Protocol):
    """``GoalRef`` or ``LockedGoal``."""

    @property
    def tenant_id(self) -> uuid.UUID: ...
    @property
    def goal_id(self) -> uuid.UUID: ...


class LimitedGoal(GoalKey, Protocol):
    """What ``remaining`` reads of a goal. ``LockedGoal`` has it."""

    @property
    def max_model_spend_minor(self) -> int: ...


class LimitKind(StrEnum):
    """Why there is no money. For our own log only: never in an event or an answer of the API (§6)."""

    GOAL = "goal"
    TENANT_DAY = "tenant_day"
    GLOBAL_MONTH = "global_month"
    WINDOW_CONFLICT = "window_conflict"  # no limit: a process with another time zone holds the day or the month


@dataclass(frozen=True, slots=True)
class RunContract:
    """Which agent, model and prompt the call is for, and its rights. From the release file, never from a model."""

    agent: str
    agent_version: str
    model_id: str
    prompt_revision: str
    release_hash: str
    rights: tuple[str, ...]


# ---- answers of ``reserve``. ``check_budget`` gives ``Refused`` too ----


@dataclass(frozen=True, slots=True)
class Reserved:
    """A new run. Its estimate is booked."""

    phase: str
    run_no: int


@dataclass(frozen=True, slots=True)
class Existing:
    """The goal has a run without a settlement, perhaps of another phase. No money was looked at, nothing was booked."""

    phase: str
    run_no: int
    claimed: bool  # settle it first; otherwise it is still the reservation for one call


@dataclass(frozen=True, slots=True)
class Refused:
    """The estimate is above what is left, or what is left is not known (``WINDOW_CONFLICT``). Nothing was booked."""

    limit_kind: LimitKind


@dataclass(frozen=True, slots=True)
class CallsUsedUp:
    """The phase may not have another call, whatever money is left (SR-143). Nothing was booked.

    ``calls``: those that started since the goal came into its present state. If they are fewer than
    ``MAX_CALLS_PER_PHASE``, the run numbers of the phase are used up. The caller blocks the goal in both cases.
    """

    calls: int


# ---- answers of ``settle`` ----


@dataclass(frozen=True, slots=True)
class Settlement:
    """The run is settled now. After ``overrun`` the caller pauses the goal."""

    phase: str
    run_no: int
    outcome: SettlementOutcome
    reserved_minor: int
    charged_minor: int


@dataclass(frozen=True, slots=True)
class NotYet:
    """The call may still be running. Nothing was changed; ask again after ``seconds`` (1 to 150)."""

    seconds: int


@dataclass(frozen=True, slots=True)
class NothingOpen:
    """Every run of the goal is settled."""


# ---- answer of ``window_closed`` ----


@dataclass(frozen=True, slots=True)
class WindowClosed:
    limit_kind: LimitKind
    retry_after_seconds: int


# ---- SQL ----

_LOCK_GOAL_SQL: Final = text(
    "SELECT max_model_spend_minor FROM goals WHERE tenant_id = :tenant_id AND id = :goal_id FOR UPDATE"
)
_OPEN_RUN_SQL: Final = text(
    """
    SELECT r.phase, r.run_no, r.estimate_minor, r.day_start, r.month_start, c.run_no IS NOT NULL AS claimed
      FROM agent_runs r
      LEFT JOIN model_calls c USING (tenant_id, goal_id, phase, run_no)
     WHERE r.tenant_id = :tenant_id AND r.goal_id = :goal_id
       AND NOT EXISTS (SELECT 1 FROM usage_settlements s
                        WHERE s.tenant_id = r.tenant_id AND s.goal_id = r.goal_id
                          AND s.phase = r.phase AND s.run_no = r.run_no)
     ORDER BY r.created_at, r.phase, r.run_no LIMIT 1
    """
)
# sum() of bigint is numeric, so the CAST gives a whole number back
_GOAL_USED_SQL: Final = text(
    """
    SELECT CAST(coalesce(sum(coalesce(s.charged_minor, r.estimate_minor)), 0) AS bigint)
      FROM agent_runs r LEFT JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no)
     WHERE r.tenant_id = :tenant_id AND r.goal_id = :goal_id
    """
)
# Counted are the calls that started since the goal came into its present state, whatever their outcome and cost: the agent
# process can report any of them. It cannot change the state; a person who pauses and resumes starts a new count (SR-143).
_PHASE_SQL: Final = text(
    """
    SELECT coalesce(max(r.run_no), 0) AS last_run_no,
           count(*) FILTER (WHERE s.outcome <> 'not_started'
                              AND r.created_at >= coalesce(g.status_entered_at, '-infinity')) AS calls
      FROM agent_runs r
      JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no)
      JOIN goals g ON g.tenant_id = r.tenant_id AND g.id = r.goal_id
     WHERE r.tenant_id = :tenant_id AND r.goal_id = :goal_id AND r.phase = :phase
    """
)
_INSERT_RUN_SQL: Final = text(
    """
    INSERT INTO agent_runs (tenant_id, goal_id, phase, run_no, agent, agent_version, model_id, prompt_revision, release_hash,
                            rights, estimate_minor, day_start, month_start)
    VALUES (:tenant_id, :goal_id, :phase, :run_no, :agent, :agent_version, :model_id, :prompt_revision, :release_hash,
            :rights, :estimate, :day_start, :month_start)
    """
)

_TENANT_SQL: Final = text("SELECT current_setting('app.tenant_id', true)")
_NOW_SQL: Final = text("SELECT clock_timestamp()")

# The expressions of the two unique indexes in migration 0005: one key for the starts of the same window in all time zones.
# A test compares them with the indexes of the live database.
_ONE_ZONE_INDEXES: Final = ("spend_days_one_zone", "spend_months_one_zone")
_DAY_KEY: Final = "date_trunc('day', ({start} AT TIME ZONE 'UTC') + interval '13 hours 45 minutes')"
_MONTH_KEY: Final = "date_trunc('month', ({start} AT TIME ZONE 'UTC') + interval '15 days')"


def _same_window(key: str, own_start: str) -> str:
    """Both parameters are constants of this module, never a value."""
    return key.format(start="window_start") + " = " + key.format(start=f"CAST({own_start} AS timestamptz)")


# The reads look for the window in any zone, so that a row of another one is noticed and not read as "nothing used".
_READ_DAY_SQL: Final = text(
    "SELECT window_start, used_minor FROM spend_days"  # noqa: S608 - constants only
    " WHERE tenant_id = :tenant_id AND " + _same_window(_DAY_KEY, ":day_start")
)
_READ_MONTH_SQL: Final = text(
    "SELECT window_start, used_minor FROM spend_months"  # noqa: S608 - constants only
    " WHERE " + _same_window(_MONTH_KEY, ":month_start")
)
_LOCK_DAY_SQL: Final = text(
    "SELECT used_minor FROM spend_days WHERE tenant_id = :tenant_id AND window_start = :day_start FOR UPDATE"
)
_LOCK_MONTH_SQL: Final = text("SELECT used_minor FROM spend_months WHERE window_start = :month_start FOR UPDATE")
# The conflict target is the primary key and nothing else. A process with another time zone would start the same day at another
# instant: the second unique index of these tables must then refuse the row, not be passed over. But that index can refuse a row
# of our own zone too: ON CONFLICT looks at the primary key first and inserts after that, and another transaction can add the
# same row in between (SR-151). So a refusal alone says nothing about zones: ``_lock_used`` looks at what is there.
_ADD_DAY_SQL: Final = text(
    "INSERT INTO spend_days (tenant_id, window_start) VALUES (:tenant_id, :day_start)"
    " ON CONFLICT (tenant_id, window_start) DO NOTHING"
)
_ADD_MONTH_SQL: Final = text(
    "INSERT INTO spend_months (window_start) VALUES (:month_start) ON CONFLICT (window_start) DO NOTHING"
)
_CHANGE_DAY_SQL: Final = text(
    "UPDATE spend_days SET used_minor = used_minor + :change WHERE tenant_id = :tenant_id AND window_start = :day_start"
)
_CHANGE_MONTH_SQL: Final = text(
    "UPDATE spend_months SET used_minor = used_minor + :change WHERE window_start = :month_start"
)

# The primary key decides who was first: the agent process with its claim, or the settlement.
_CLOSE_UNCLAIMED_SQL: Final = text(
    """
    INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by)
    VALUES (:tenant_id, :goal_id, :phase, :run_no, 'settlement')
    ON CONFLICT (tenant_id, goal_id, phase, run_no) DO NOTHING
    """
)
_CALL_SQL: Final = text(
    """
    SELECT finished_at IS NOT NULL AS finished, outcome, tokens_in, tokens_out,
           CAST(ceil(extract(epoch FROM started_at + make_interval(secs => :limit) - clock_timestamp())) AS bigint) AS seconds_left
      FROM model_calls
     WHERE tenant_id = :tenant_id AND goal_id = :goal_id AND phase = :phase AND run_no = :run_no
    """
)
_INSERT_SETTLEMENT_SQL: Final = text(
    """
    INSERT INTO usage_settlements (tenant_id, goal_id, phase, run_no, outcome, reserved_minor, charged_minor)
    VALUES (:tenant_id, :goal_id, :phase, :run_no, :outcome, :reserved, :charged)
    """
)


# ---- parts ----


def _ids(goal: GoalKey) -> dict[str, Any]:
    return {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}


def _first_use(conn: Connection) -> None:
    """Refuses a second use of the ledger in one transaction, before anything is locked. The two reads do not count."""
    transaction = conn.get_transaction()
    if transaction is None:
        raise LedgerError("not in a transaction")
    last = conn.info.get(_LAST_USE)
    if last is not None and last() is transaction:
        raise LedgerError("reserve, settle and check_budget need a transaction of their own")
    conn.info[_LAST_USE] = weakref.ref(transaction)


def _lock_goal(conn: Connection, goal: GoalKey) -> int:
    """The customer's limit. A lock that the caller has already is only confirmed."""
    row = conn.execute(_LOCK_GOAL_SQL, _ids(goal)).one_or_none()
    if row is None:
        raise GoalNotFoundError("no such goal for this tenant")
    return int(row.max_model_spend_minor)


def _require_tenant(conn: Connection, tenant_id: uuid.UUID) -> None:
    """Without the tenant's context every row is hidden, and a hidden counter would read as "nothing used"."""
    if conn.execute(_TENANT_SQL).scalar_one() != str(tenant_id):
        raise LedgerError("not in a transaction of this tenant")


def _database_time(conn: Connection) -> datetime:
    now: datetime = conn.execute(_NOW_SQL).scalar_one()
    return now.astimezone(UTC)


def _windows(now: datetime, tenant_id: uuid.UUID, tz: str) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id,
        "day_start": window_start_utc(now, tz, SpendWindow.DAY),
        "month_start": window_start_utc(now, tz, SpendWindow.MONTH),
    }


def _read_used(conn: Connection, windows: dict[str, Any]) -> tuple[int, int]:
    """Used on the day and in the month, without a lock. No row yet: nothing used."""
    day = _read_window(conn, _READ_DAY_SQL, windows, "day_start")
    return day, _read_window(conn, _READ_MONTH_SQL, windows, "month_start")


def _read_window(conn: Connection, sql: TextClause, windows: dict[str, Any], own_start: str) -> int:
    row = conn.execute(sql, windows).one_or_none()
    if row is None:
        return 0
    if row.window_start != windows[own_start]:
        raise SpendWindowConflictError("a process with another time zone holds this spending window")
    return int(row.used_minor)


def _lock_used(conn: Connection, windows: dict[str, Any]) -> tuple[int, int] | None:
    """The same with both rows locked, or ``None`` if another zone holds one of the windows: then neither is added or locked.

    The day is finished before the month is touched: adding a row locks it too. The savepoint ends before the wait for the
    month, so it costs no time under that lock.

    After a refusal by one of the two indexes everything is undone and the rows are read. PostgreSQL refuses only for a row
    that is committed, and in READ COMMITTED the next statement sees it. Another start: another zone. Our own start, or no row
    any more: once more from the beginning. Nobody deletes a counter, so each index can refuse for our own zone only once. The
    second time is an error, never a pause: the caller rolls back and is tried again.
    """
    refused: set[str] = set()
    while True:
        try:
            with conn.begin_nested():
                if refused:
                    _read_used(conn, windows)
                conn.execute(_ADD_DAY_SQL, windows)
                day = conn.execute(_LOCK_DAY_SQL, windows).scalar_one()
                conn.execute(_ADD_MONTH_SQL, windows)
            break
        except SpendWindowConflictError:
            return None
        except IntegrityError as e:
            index = getattr(getattr(e.orig, "diag", None), "constraint_name", None)
            if index not in _ONE_ZONE_INDEXES:
                raise
            if index in refused:
                raise LedgerError("a counter of this window cannot be added") from e
            refused.add(index)
    return day, conn.execute(_LOCK_MONTH_SQL, windows).scalar_one()


def _change_counters(conn: Connection, windows: dict[str, Any], change: int) -> None:
    for sql in (_CHANGE_DAY_SQL, _CHANGE_MONTH_SQL):
        if conn.execute(sql, windows | {"change": change}).rowcount != 1:
            raise LedgerError("a counter of this window is missing")


def _goal_left(conn: Connection, goal: GoalKey, customer_limit: int) -> int:
    used = conn.execute(_GOAL_USED_SQL, _ids(goal)).scalar_one()
    return window_remaining_minor(min(SPEND_CAP_PER_GOAL_MINOR, customer_limit), used)


def _left(goal_left: int, day_used: int, month_used: int) -> dict[LimitKind, int]:
    return {
        LimitKind.GOAL: goal_left,
        LimitKind.TENANT_DAY: window_remaining_minor(SPEND_CAP_PER_TENANT_DAY_MINOR, day_used),
        LimitKind.GLOBAL_MONTH: window_remaining_minor(SPEND_CAP_GLOBAL_MONTH_MINOR, month_used),
    }


def _lowest(left: dict[LimitKind, int]) -> int:
    return remaining_budget_minor(left[LimitKind.GOAL], left[LimitKind.TENANT_DAY], left[LimitKind.GLOBAL_MONTH])


def _within_limits(
    conn: Connection, goal: GoalKey, customer_limit: int, amount: int, tz: str
) -> dict[str, Any] | Refused:
    """The windows of now if ``amount`` fits into all three limits. The day and the month are locked then, in this order."""
    windows = _windows(_database_time(conn), goal.tenant_id, tz)
    goal_left = _goal_left(conn, goal, customer_limit)  # before the locks that others wait for
    used = _lock_used(conn, windows)
    if used is None:
        ids = {"tenant_id": str(goal.tenant_id), "goal_id": str(goal.goal_id)}
        _log.error("another time zone holds the spending window", extra={"event": "spend_window_conflict", **ids})
        return Refused(LimitKind.WINDOW_CONFLICT)
    left = _left(goal_left, *used)
    if not reservation_allowed(amount, _lowest(left)):
        return Refused(min(left, key=lambda kind: left[kind]))
    return windows


# ---- the ledger ----


def remaining(conn: Connection, goal: LimitedGoal, tz: str) -> int:
    """What the goal may still spend: the lowest of its own limit, the tenant's day and the month. Never below 0.

    Without a lock on the counters, so it is a forecast. Only ``reserve`` decides. If another time zone holds the day or the
    month, it raises ``SpendWindowConflictError``.
    """
    _require_tenant(conn, goal.tenant_id)
    used = _read_used(conn, _windows(_database_time(conn), goal.tenant_id, tz))
    return _lowest(_left(_goal_left(conn, goal, goal.max_model_spend_minor), *used))


def window_closed(conn: Connection, tenant_id: uuid.UUID, tz: str) -> WindowClosed | None:
    """``None`` while the day and the month both have room for one call. Otherwise the 429 for a new goal (§10).

    If both are closed, the answer is the one that ends later. No lock and no write. If another time zone holds one of them,
    it raises ``SpendWindowConflictError``.
    """
    _require_tenant(conn, tenant_id)
    now = _database_time(conn)
    day_used, month_used = _read_used(conn, _windows(now, tenant_id, tz))
    closed = [
        WindowClosed(kind, retry_after_seconds(now, tz, period))
        for kind, period, cap, used in (
            (LimitKind.TENANT_DAY, SpendWindow.DAY, SPEND_CAP_PER_TENANT_DAY_MINOR, day_used),
            (LimitKind.GLOBAL_MONTH, SpendWindow.MONTH, SPEND_CAP_GLOBAL_MONTH_MINOR, month_used),
        )
        if not reservation_allowed(MODEL_CALL_ESTIMATE_MINOR, window_remaining_minor(cap, used))
    ]
    return max(closed, key=lambda c: c.retry_after_seconds, default=None)


def reserve(
    conn: Connection, goal: LockedGoal, phase: str, estimate: int, *, contract: RunContract, tz: str
) -> Reserved | Existing | Refused | CallsUsedUp:
    """Book ``estimate`` for the next call of ``phase`` (§5.3, steps 6 to 9).

    The caller comes from ``lock_goal_for_effect`` and has decided from status, deadline and earlier runs that this phase is
    due. It must commit before the call starts.
    """
    _first_use(conn)
    parse_phase(phase)
    reservation_allowed(estimate, MAX_SAFE_INTEGER)  # refuses 0 and everything that is not a whole amount (Q-95)
    customer_limit = _lock_goal(conn, goal)
    open_run = conn.execute(_OPEN_RUN_SQL, _ids(goal)).one_or_none()
    if open_run is not None:
        return Existing(open_run.phase, open_run.run_no, open_run.claimed)
    earlier = conn.execute(_PHASE_SQL, _ids(goal) | {"phase": phase}).one()  # all of them are settled
    if earlier.calls >= MAX_CALLS_PER_PHASE or earlier.last_run_no >= MAX_RUN_NO:
        return CallsUsedUp(earlier.calls)
    run_no = earlier.last_run_no + 1

    windows = _within_limits(conn, goal, customer_limit, estimate, tz)
    if isinstance(windows, Refused):
        return windows
    run = {
        "phase": phase, "run_no": run_no, "estimate": estimate, "agent": contract.agent,
        "agent_version": contract.agent_version, "model_id": contract.model_id, "prompt_revision": contract.prompt_revision,
        "release_hash": contract.release_hash, "rights": list(contract.rights),
    }  # fmt: skip
    conn.execute(_INSERT_RUN_SQL, _ids(goal) | windows | run)
    _change_counters(conn, windows, estimate)
    return Reserved(phase, run_no)


def check_budget(conn: Connection, goal: LockedGoal, amount: int, *, tz: str) -> Refused | None:
    """Would ``amount`` fit into all three limits now? ``None``: yes. Books nothing (§5.5, a plan that costs too much).

    With the locks and the answers of ``reserve``. It holds no money back: after the commit others can spend it, and
    ``reserve`` still decides for each call. The month is locked for all tenants until the caller commits, so call it last.
    """
    _first_use(conn)
    reservation_allowed(amount, MAX_SAFE_INTEGER)  # as in ``reserve``: only a whole amount of at least 1 paisa
    found = _within_limits(conn, goal, _lock_goal(conn, goal), amount, tz)
    return found if isinstance(found, Refused) else None


def settle(conn: Connection, goal: GoalKey) -> Settlement | NotYet | NothingOpen:
    """Settle the open call of the goal, whatever the state of goal and tenant is (§5.4). Locks the goal itself.

    A call that nobody claimed is closed for good and costs nothing. One that was claimed and has not finished is left alone
    until its limit has passed on database time; then nobody knows, and the full estimate stays charged.
    """
    _first_use(conn)
    _lock_goal(conn, goal)
    run = conn.execute(_OPEN_RUN_SQL, _ids(goal)).one_or_none()
    if run is None:
        return NothingOpen()
    key = _ids(goal) | {"phase": run.phase, "run_no": run.run_no}
    if conn.execute(_CLOSE_UNCLAIMED_SQL, key).rowcount == 1:
        outcome, charged = SettlementOutcome.NOT_STARTED, 0
    else:
        call = conn.execute(_CALL_SQL, key | {"limit": MODEL_CALL_LIMIT_SECONDS}).one()
        if not call.finished and call.seconds_left > 0:
            return NotYet(min(call.seconds_left, MODEL_CALL_LIMIT_SECONDS))
        outcome, charged = _charge(call, run.estimate_minor)
    conn.execute(
        _INSERT_SETTLEMENT_SQL, key | {"outcome": outcome.value, "reserved": run.estimate_minor, "charged": charged}
    )
    if charged != run.estimate_minor:  # in the windows of the reservation, not of now
        windows = {"tenant_id": goal.tenant_id, "day_start": run.day_start, "month_start": run.month_start}
        _change_counters(conn, windows, charged - run.estimate_minor)
    return Settlement(run.phase, run.run_no, outcome, run.estimate_minor, charged)


def _charge(call: Any, estimate: int) -> tuple[SettlementOutcome, int]:
    """Outcome and cost of a call that is finished or lost."""
    if call.outcome == ModelCallOutcome.STOPPED:
        return SettlementOutcome.STOPPED, estimate
    cost = model_cost_minor(call.tokens_in, call.tokens_out) if call.finished else None
    if cost is None:
        return SettlementOutcome.UNKNOWN, estimate
    return (SettlementOutcome.OVERRUN if cost > estimate else SettlementOutcome.MEASURED), cost
