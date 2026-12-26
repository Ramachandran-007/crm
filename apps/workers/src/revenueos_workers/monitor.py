"""``revenueos-monitor [--once]``: finds held events, goals without a workflow, workflows without a goal and workflows
that stand still.

S03 design, section 8. It holds the monitor string only, reads fixed columns and writes nothing to the database.
Of Temporal it uses list, describe and start. It starts a missing workflow, but never for a goal with a
quarantined event (D-59), and it never ends, signals or resets one. Nobody watches the monitor itself (S10).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Final
from uuid import UUID

import sqlalchemy.exc as sa_exc
from sqlalchemy import Connection, Engine, text
from temporalio.api.enums.v1 import PendingWorkflowTaskState
from temporalio.client import Client, WorkflowExecution, WorkflowExecutionDescription, WorkflowExecutionStatus
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RetryConfig, RPCError, RPCStatusCode

from revenueos_contracts import TERMINAL_GOAL_STATUSES
from revenueos_contracts.workflow import (
    GOAL_TASK_QUEUE,
    GOAL_WORKFLOW_TYPE,
    GoalRef,
    InvalidGoalWorkflowIdError,
    goal_workflow_id,
    parse_goal_workflow_id,
)
from revenueos_persistence.held_events import HELD_EVENT_LIMIT_SECONDS, held_events
from revenueos_persistence.role_catalog import MONITOR_ROLE

from .config import (
    MONITOR,
    MONITOR_DSN_ENV,
    TEST_MONITOR_LIMIT_ENV,
    required_dsn,
    shortened_ms,
    startup_wait_seconds,
    temporal_address,
)
from .consumer import UNAVAILABLE_STATUSES
from .db import is_transient, one_connection_engine, sqlstate
from .faults import Faults
from .process import EXIT_CONFIG, StopFlag, guarded, load_faults, usage
from .safety import DatabaseUnavailable, check_dsn_user, check_environment, check_role
from .temporal_client import connect

log = logging.getLogger("revenueos_workers.monitor")

CLEAN: Final = 0
COULD_NOT_CHECK: Final = 1
FINDINGS: Final = 4  # 2, 3 and 7 are refusals to start (process.py)

FAILING_ATTEMPT: Final = 3  # of one workflow task (SR-129)
CALL_SECONDS: Final = 10  # for one call to Temporal, with everything the SDK does around it


@dataclass(frozen=True)
class Limits:
    """Seconds. A test can shorten all of them at once."""

    waiting_event: float = HELD_EVENT_LIMIT_SECONDS
    missing_workflow: float = 300  # also for a workflow that no worker takes
    ended_goal: float = 7_200
    overdue: float = 900
    accepted: float = 3_600
    between_rounds: float = 60

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Limits:
        most = shortened_ms(env, TEST_MONITOR_LIMIT_ENV, int(cls.ended_goal * 1000)) / 1000
        return cls(**{name: min(most, getattr(cls, name)) for name in cls.__dataclass_fields__})


@dataclass(frozen=True)
class Goal:
    tenant_id: UUID
    goal_id: UUID
    ended: bool
    startable: bool  # old enough, and no event that waits or is quarantined
    overdue: bool
    accepted_too_long: bool


# Open goals, and those that ended a short time ago: their workflow may still be open.
# Only a goal in ``accepted`` can lack ``status_entered_at``: one from before S02 that nobody has touched.
_GOALS: Final = """
SELECT g.tenant_id, g.id AS goal_id, g.status = ANY(:terminal) AS ended,
       g.status <> ALL(:terminal)
         AND g.created_at < now() - make_interval(secs => :missing_workflow)
         AND NOT EXISTS (SELECT 1 FROM outbox_events o
                          WHERE o.tenant_id = g.tenant_id AND o.aggregate_id = g.id
                            AND (o.published_at IS NULL OR o.quarantined_at IS NOT NULL)) AS startable,
       g.status <> ALL(:terminal) AND t.status = 'active'
         AND g.deadline < now() - make_interval(secs => :overdue) AS overdue,
       g.status = 'accepted' AND t.status = 'active'
         AND COALESCE(g.status_entered_at, g.created_at) < now() - make_interval(secs => :accepted) AS accepted_too_long
  FROM goals g JOIN tenants t ON t.id = g.tenant_id
 WHERE (g.status <> ALL(:terminal) OR g.status_entered_at >= now() - make_interval(secs => :ended_goal))
   AND (CAST(:goal_id AS uuid) IS NULL OR g.id = :goal_id)
 ORDER BY g.id
"""
# held_events.sql, which the operator script uses too, names no goal. An operator can pause or cancel only a goal.
_GOALS_OF_EVENTS: Final = text("SELECT id, aggregate_id FROM outbox_events WHERE id = ANY(:events)")
_ONE_VIEW: Final = text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
_NOT_PLAIN: Final = re.compile(r"[^A-Za-z0-9_./:-]")


class CannotCheck(Exception):
    """Holds names only. ``away``: every further call would fail in the same way."""

    def __init__(self, code: str, exc: BaseException | None = None, *, away: bool = True) -> None:
        self.code, self.away = code, away
        self.exc_type = type(exc).__name__ if exc is not None else None
        self.sqlstate = sqlstate(exc) if exc is not None else None
        super().__init__(code)


class StopAsked(Exception):
    """Somebody asked the monitor to stop, in the middle of a round."""


def _of_goal(goal: Goal | GoalRef) -> dict[str, UUID]:
    return {"tenant_id": goal.tenant_id, "goal_id": goal.goal_id}


class Monitor:
    def __init__(
        self,
        engine: Engine,
        connect_client: Callable[[], Awaitable[Client]],
        limits: Limits | None = None,
        *,
        faults: Faults | None = None,
        stop: Callable[[], bool] = lambda: False,
    ) -> None:
        self._engine, self._connect = engine, connect_client
        self._limits, self._faults, self._stop = limits or Limits(), faults or Faults(), stop
        self._client: Client | None = None
        self._runner = asyncio.Runner()  # one loop for the whole life: the client belongs to it
        self._found = 0
        self._complete = True

    def close(self) -> None:
        self._client = None
        self._runner.close()

    def check(self) -> int:
        """One round. No transaction is open during a call to Temporal."""
        self._found, self._complete, total = 0, True, None
        try:
            total = self._round()
        except StopAsked:  # no fault, so no alert; but the round is not complete, so it is not clean either
            log.info("round not finished", extra={"event": "check_stopped"})
            return COULD_NOT_CHECK
        except CannotCheck as exc:
            self._failed(exc)
        except sa_exc.SQLAlchemyError as exc:
            if not is_transient(exc):
                raise
            self._failed(CannotCheck("database_unavailable", exc))
        if not self._complete:
            return COULD_NOT_CHECK
        log.info("round finished", extra={"event": "check", "count": self._found, "total": total})
        return FINDINGS if self._found else CLEAN

    # -- reports -----------------------------------------------------------------------------------
    def _report(self, finding: str, **ids: object) -> None:
        self._found += 1
        log.error("finding", extra={"event": "finding", "finding": finding, **ids})

    def _failed(self, exc: CannotCheck, **ids: object) -> None:
        self._complete = False
        said = {"error_code": exc.code, "exc_type": exc.exc_type, "sqlstate": exc.sqlstate}
        log.error("could not check", extra={"event": "check_failed", "alert": "monitor_check_failed", **said, **ids})

    # -- the database ------------------------------------------------------------------------------
    def _goals(self, conn: Connection, goal_id: UUID | None = None) -> list[Goal]:
        values = {name: getattr(self._limits, name) for name in ("missing_workflow", "ended_goal", "overdue", "accepted")}
        values |= {"terminal": sorted(TERMINAL_GOAL_STATUSES), "goal_id": goal_id}
        return [Goal(**row) for row in conn.execute(text(_GOALS), values).mappings()]

    def _still_startable(self, goal: Goal) -> bool:
        with self._engine.begin() as conn:
            conn.execute(_ONE_VIEW)
            return any(g.startable for g in self._goals(conn, goal.goal_id))

    # -- Temporal ----------------------------------------------------------------------------------
    def _call[T](self, work: Callable[[Client], Awaitable[T]]) -> T:
        async def run() -> T:
            if self._client is None:
                try:
                    self._client = await self._connect()
                except Exception as exc:
                    raise CannotCheck("temporal_not_connected", exc) from None
            return await work(self._client)

        try:
            return self._runner.run(asyncio.wait_for(run(), CALL_SECONDS))
        except TimeoutError as exc:
            self._client = None  # a connection to a frozen server can stay dead
            raise CannotCheck("temporal_timeout", exc) from None
        except RPCError as exc:
            away = exc.status in UNAVAILABLE_STATUSES
            if away:
                self._client = None
            raise CannotCheck(f"temporal_{exc.status.name.lower()}", exc, away=away) from None

    def _open_workflows(self) -> dict[str, WorkflowExecution]:
        async def work(client: Client) -> dict[str, WorkflowExecution]:
            return {w.id: w async for w in client.list_workflows("CloseTime IS NULL")}

        return self._call(work)

    def _describe(self, workflow_id: str) -> WorkflowExecutionDescription | None:
        """The newest run, whatever its state, from the server itself: the list can be late."""

        async def work(client: Client) -> WorkflowExecutionDescription | None:
            try:
                return await client.get_workflow_handle(workflow_id).describe()
            except RPCError as exc:
                if exc.status is RPCStatusCode.NOT_FOUND:
                    return None
                raise

        return self._call(work)

    def _start(self, goal: Goal) -> bool:
        """False: a workflow is open under this ID, or one has completed. No memo, no search attribute (SR-120)."""

        async def work(client: Client) -> bool:
            with suppress(WorkflowAlreadyStartedError):
                await client.start_workflow(
                    GOAL_WORKFLOW_TYPE,
                    GoalRef(tenant_id=goal.tenant_id, goal_id=goal.goal_id),
                    id=goal_workflow_id(goal.tenant_id, goal.goal_id),
                    task_queue=GOAL_TASK_QUEUE,
                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
                    rpc_timeout=timedelta(seconds=CALL_SECONDS),
                )
                return True
            return False

        return self._call(work)

    # -- one round ---------------------------------------------------------------------------------
    def _round(self) -> int:
        # The list first: a goal is always older than its workflow, so a goal that is absent afterwards is absent.
        away: CannotCheck | None = None
        listed: dict[str, WorkflowExecution] = {}
        try:
            listed = self._open_workflows()
        except CannotCheck as exc:
            away = exc
        with self._engine.begin() as conn:
            conn.execute(_ONE_VIEW)
            held = held_events(conn, limit_seconds=max(1, round(self._limits.waiting_event)))
            of_event = {e.id: e.aggregate_id for e in conn.execute(_GOALS_OF_EVENTS, {"events": [h.event_id for h in held]})}
            goals = {goal_workflow_id(g.tenant_id, g.goal_id): g for g in self._goals(conn)}
        for h in held:
            self._report(h.finding, event_id=h.event_id, tenant_id=h.tenant_id, goal_id=of_event[h.event_id])
        for g in goals.values():
            if g.overdue:
                self._report("deadline_overdue", **_of_goal(g))
            if g.accepted_too_long:
                self._report("accepted_too_long", **_of_goal(g))
        if away is not None:
            raise away
        for workflow_id, execution in list(listed.items()):
            if _problem(workflow_id, execution, goals) is not None:
                self._each(partial(self._confirm, workflow_id, listed, goals))
            elif not goals[workflow_id].ended:
                self._each(partial(self._look, workflow_id, goals[workflow_id]), **_of_goal(goals[workflow_id]))
        for workflow_id, g in goals.items():
            if g.startable and workflow_id not in listed:
                self._each(partial(self._repair, g), **_of_goal(g))
        return sum(not g.ended for g in goals.values())

    def _each(self, work: Callable[[], None], **ids: object) -> None:
        """What goes wrong with one workflow must not hide the others."""
        if self._stop():
            raise StopAsked
        try:
            work()
        except CannotCheck as exc:
            if exc.away:
                raise
            self._failed(exc, **ids)

    def _confirm(self, workflow_id: str, listed: dict[str, WorkflowExecution], goals: Mapping[str, Goal]) -> None:
        now = self._describe(workflow_id)
        if now is None or now.close_time is not None:
            del listed[workflow_id]  # it has ended since
            return
        problem = _problem(workflow_id, now, goals)
        if problem == "unknown_workflow":  # anybody may have chosen this ID
            self._report(problem, workflow_id=_NOT_PLAIN.sub("?", workflow_id)[:120])
        elif problem is not None:
            self._report(problem, **_of_goal(parse_goal_workflow_id(workflow_id)))

    def _look(self, workflow_id: str, goal: Goal) -> None:
        """An open workflow can stand still while everything else looks healthy (SR-129). An alert only."""
        now = self._describe(workflow_id)
        if now is None or now.close_time is not None or not now.raw_description.HasField("pending_workflow_task"):
            return
        task = now.raw_description.pending_workflow_task
        waited = datetime.now(UTC) - task.scheduled_time.ToDatetime(UTC)
        if task.attempt >= FAILING_ATTEMPT:
            self._report("workflow_task_failing", **_of_goal(goal))
        elif (
            task.state == PendingWorkflowTaskState.PENDING_WORKFLOW_TASK_STATE_SCHEDULED
            and waited.total_seconds() > self._limits.missing_workflow
        ):
            self._report("workflow_not_running", **_of_goal(goal))

    def _repair(self, goal: Goal) -> None:
        ids = _of_goal(goal)
        for _ in range(2):  # the second time only if somebody else was faster
            now = self._describe(goal_workflow_id(goal.tenant_id, goal.goal_id))
            if now is not None and now.close_time is None:
                if _is_foreign(now):
                    self._report("foreign_workflow", **ids)
                return
            if now is not None and now.status is WorkflowExecutionStatus.COMPLETED:
                self._report("workflow_closed_early", **ids)
                return
            if not self._still_startable(goal):  # as late as possible: the event may be quarantined by now (D-59)
                return
            self._faults.at("monitor_kill_before_start", goal.goal_id)
            try:
                if self._start(goal):
                    self._report("missing_workflow", **ids, outcome="started", error_code=None)
                    return
            except CannotCheck as exc:
                self._report("missing_workflow", **ids, outcome="not_started", error_code=exc.code)
                if exc.away:
                    raise
                return
        self._report("missing_workflow", **ids, outcome="not_started", error_code="temporal_already_exists")


def _is_foreign(execution: WorkflowExecution) -> bool:
    return (execution.workflow_type, execution.task_queue) != (GOAL_WORKFLOW_TYPE, GOAL_TASK_QUEUE)


def _problem(workflow_id: str, execution: WorkflowExecution, goals: Mapping[str, Goal]) -> str | None:
    """What is wrong with an open workflow."""
    try:
        parse_goal_workflow_id(workflow_id)
    except InvalidGoalWorkflowIdError:
        return "unknown_workflow"
    if _is_foreign(execution):
        return "foreign_workflow"
    return None if workflow_id in goals else "orphan_workflow"


def main(argv: list[str] | None = None) -> int:
    args = usage(argv, ("--once",))
    if args is None:
        return EXIT_CONFIG
    return guarded(lambda env: _monitor(env, once=bool(args)))


def _monitor(env: Mapping[str, str], *, once: bool) -> int:
    stop = StopFlag()
    stop.install()
    profile = check_environment(env, MONITOR)
    limits = Limits.from_env(env)
    address = temporal_address(env)
    wait_s = startup_wait_seconds(env, 30)
    dsn = required_dsn(env, MONITOR_DSN_ENV)
    check_dsn_user(MONITOR_DSN_ENV, dsn, MONITOR_ROLE)
    faults = load_faults(env)
    engine = one_connection_engine(dsn, MONITOR.name)
    monitor: Monitor | None = None
    try:
        try:
            check_role(engine, MONITOR_ROLE, env, wait_s=wait_s, stopped=stop)
        except DatabaseUnavailable:
            if not once:
                raise
            said: dict[str, Any] = {"event": "check_failed", "alert": "monitor_check_failed"}
            log.error("could not check", extra={**said, "error_code": "database_unavailable"})
            return COULD_NOT_CHECK
        mode = "once" if once else "loop"
        started = {"event": "startup", "component": MONITOR.name, "mode": mode, "profile": profile}
        log.info("monitor started", extra={**started, "fault_inject": faults.point})
        # The monitor repeats by itself, in the next round.
        monitor = Monitor(
            engine, lambda: connect(address, MONITOR, retry=RetryConfig(max_retries=1)), limits, faults=faults, stop=stop
        )
        if once:
            return monitor.check()
        while not stop():
            monitor.check()
            stop.sleep(limits.between_rounds)
        log.info("monitor stopped", extra={"event": "stop"})
        return 0
    finally:
        if monitor is not None:
            monitor.close()
        engine.dispose()
