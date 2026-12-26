"""The monitor against a real PostgreSQL and a real Temporal dev server (S03 design, section 8).

Implementer tests, no gate evidence (D-41). The S03-SEC rows are QA's own.
"""

from __future__ import annotations

import ast
import asyncio
import json
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine, pool, text
from temporalio import workflow
from temporalio.api.enums.v1 import EventType, PendingWorkflowTaskState
from temporalio.api.common.v1 import Payload
from temporalio.api.workflow.v1 import PendingWorkflowTaskInfo
from temporalio.api.workflowservice.v1 import DescribeWorkflowExecutionResponse
from temporalio.client import Client, WorkflowExecutionStatus, WorkflowHandle
from temporalio.common import RawValue
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode
from temporalio.worker import UnsandboxedWorkflowRunner, Worker
from workers_testkit import KILLED, SRC, Run, Stack, clean_env, wait_until

from revenueos_contracts.workflow import GOAL_TASK_QUEUE, GOAL_WORKFLOW_TYPE, GoalRef, goal_workflow_id
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_workers.monitor import CLEAN, COULD_NOT_CHECK, FINDINGS, Monitor

CODE = "from revenueos_workers.commands import monitor; raise SystemExit(monitor())"
RUNNING, TERMINATED = WorkflowExecutionStatus.RUNNING, WorkflowExecutionStatus.TERMINATED
NOT_FOUND = RPCError("MARKER", RPCStatusCode.NOT_FOUND, b"")
DAY = 86_400
SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./:?-")


# -- helpers ---------------------------------------------------------------------------------------
def env(stack: Stack, **overrides: str | None) -> dict[str, str]:
    values: dict[str, str | None] = {
        "REVENUEOS_ENV": "test",
        "PYTHONPATH": str(SRC),
        "REVENUEOS_DB_STARTUP_WAIT_S": "0",
        "REVENUEOS_TEMPORAL_ADDRESS": stack.temporal_address,
        "REVENUEOS_MONITOR_DATABASE_URL": stack.dsn("monitor"),
    }
    return clean_env() | {k: v for k, v in (values | overrides).items() if v is not None}


def start(stack: Stack, *args: str, **overrides: str | None) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", CODE, *args],
        env=env(stack, **overrides), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )  # fmt: skip


def once(stack: Stack, **overrides: str | None) -> Run:
    return stack.finish(start(stack, "--once", **overrides))


def found(run: Run) -> list[tuple[str, str]]:
    """(finding, goal ID). Every finding is one line of level ERROR with IDs and fixed names only."""
    records = run.of("finding")
    fixed = {"ts", "level", "logger", "msg", "event", "finding"}
    others = {"tenant_id", "goal_id", "event_id", "workflow_id", "outcome", "error_code"}
    assert all(r["level"] == "ERROR" and fixed <= set(r) <= fixed | others for r in records)
    assert "MARKER" not in run.out + run.err
    return sorted((r["finding"], r.get("goal_id", "")) for r in records)


def goal(
    stack: Stack, tenant: uuid.UUID, status: str = "planning", *, age: int = DAY, in_status: int | None = 60, due: int = DAY
) -> uuid.UUID:
    """A goal made ``age`` seconds ago, ``in_status`` seconds in its status (None: not recorded), with a deadline in ``due`` seconds."""
    gid = new_id()
    with tenant_transaction(stack.engines["owner"], tenant) as c:
        c.execute(
            text(
                "INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent,"
                " goal_spec, max_model_spend_minor, currency, deadline, policy_version, created_at, status_entered_at,"
                " interrupted_status)"
                " VALUES (:g, :t, :s, 'research_accounts', 'b2b_technology_services@0.1.0', 'synthetic-1',"
                " 'MARKER synthetic goal', '{}', 1, 'INR', now() + make_interval(secs => :due), 'policy@0.0.0-s01',"
                " now() - make_interval(secs => :age), now() - make_interval(secs => :in_status),"
                " CASE WHEN :s = 'paused' THEN 'planning' END)"
            ),
            {"g": gid, "t": tenant, "s": status, "due": due, "age": age, "in_status": in_status},
        )
    return gid


def quarantine(stack: Stack, event: uuid.UUID) -> None:
    with stack.engines["relay"].begin() as c:
        done = c.execute(
            text("UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected' WHERE id = :e"),
            {"e": event},
        )
        assert done.rowcount == 1


async def listed(client: Client) -> list[str]:
    return sorted([w.id async for w in client.list_workflows("CloseTime IS NULL")])


def open_ids(stack: Stack) -> list[str]:
    return stack.temporal(listed)


def answers(stack: Stack) -> bool:
    try:
        open_ids(stack)
    except (RPCError, RuntimeError):
        return False
    return True


def newest(stack: Stack, wid: str) -> tuple[Any, str]:
    """(status, run ID) of the newest run."""
    d = stack.temporal(lambda c: c.get_workflow_handle(wid).describe())
    return d.status, d.run_id


def begin(stack: Stack, wid: str, *, kind: str = GOAL_WORKFLOW_TYPE, queue: str = GOAL_TASK_QUEUE, **kw: Any) -> str:
    """A workflow that somebody else starts. It is on the server's list of open workflows afterwards."""

    async def work(c: Client) -> str:
        return str((await c.start_workflow(kind, id=wid, task_queue=queue, **kw)).first_execution_run_id)

    run = stack.temporal(work)
    wait_until(lambda: wid in open_ids(stack))
    return run


def end(stack: Stack, wid: str) -> None:
    stack.temporal(lambda c: c.get_workflow_handle(wid).terminate())
    wait_until(lambda: wid not in open_ids(stack))


@pytest.fixture
def quiet(stack: Stack) -> Stack:
    """Empty tables, and no open workflow of an earlier test."""

    async def end_all(c: Client) -> None:
        for wid in await listed(c):
            await c.get_workflow_handle(wid).terminate()

    stack.temporal(end_all)
    wait_until(lambda: open_ids(stack) == [])
    return stack


class Server:
    """A Temporal client whose answers the test decides: what the real server shows only by chance."""

    def __init__(
        self,
        on_describe: Callable[[str], Any],
        on_start: Callable[[str], Any] = lambda _wid: None,
        shown: tuple[Any, ...] = (),
    ) -> None:
        self.on_describe, self.on_start, self.shown, self.started = on_describe, on_start, shown, []

    async def list_workflows(self, _query: str, **_: Any) -> Any:
        for one in self.shown:
            yield one

    def get_workflow_handle(self, wid: str) -> Any:
        async def describe(**_: Any) -> Any:
            answer = self.on_describe(wid)
            if isinstance(answer, BaseException):
                raise answer
            return answer

        return SimpleNamespace(describe=describe)

    async def start_workflow(self, *_args: Any, id: str, **_: Any) -> None:
        self.on_start(id)
        self.started.append(id)


def check(stack: Stack, server: Server, stop: Callable[[], bool] = lambda: False) -> int:
    """One round of the monitor with this stand-in and the real database."""

    async def connect() -> Any:
        return server

    options = {"application_name": "t6"}
    engine = create_engine(to_sqlalchemy_url(stack.dsn("monitor")), poolclass=pool.NullPool, connect_args=options)
    monitor = Monitor(engine, connect, stop=stop)
    try:
        return monitor.check()
    finally:
        monitor.close()
        engine.dispose()


def execution(
    status: WorkflowExecutionStatus, *, id: str = "x", kind: str = GOAL_WORKFLOW_TYPE, queue: str = GOAL_TASK_QUEUE,
    task: PendingWorkflowTaskInfo | None = None,
) -> Any:
    ended = None if status is RUNNING else object()
    raw = DescribeWorkflowExecutionResponse(pending_workflow_task=task)
    return SimpleNamespace(
        id=id, status=status, close_time=ended, workflow_type=kind, task_queue=queue, raw_description=raw
    )  # fmt: skip


# -- refusals to start -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("change", "code", "line"),
    [
        ({"REVENUEOS_APP_DATABASE_URL": "x"}, 3, "profile_safety_refused:other_role_url"),
        ({"REVENUEOS_RELAY_DATABASE_URL": "x"}, 3, "profile_safety_refused:other_role_url"),
        ({"REVENUEOS_ENV": None}, 3, "profile_safety_refused:non_local_profile"),
        ({"REVENUEOS_ENV": "staging"}, 3, "profile_safety_refused:non_local_profile"),
        ({"REVENUEOS_ENV": "prod"}, 3, "profile_safety_refused:unknown_profile"),
        ({"REVENUEOS_ENV": "local", "REVENUEOS_MONITOR_TEST_LIMIT_MS": "50"}, 3, "profile_safety_refused:fault_inject"),
        ({"REVENUEOS_MONITOR_TEST_LIMIT_MS": "7200001"}, 2, "startup_refused:config:REVENUEOS_MONITOR_TEST_LIMIT_MS"),
        ({"REVENUEOS_MONITOR_DATABASE_URL": None}, 2, "startup_refused:config:REVENUEOS_MONITOR_DATABASE_URL"),
        *[
            ({"REVENUEOS_TEMPORAL_ADDRESS": a}, 2, "startup_refused:config:REVENUEOS_TEMPORAL_ADDRESS")
            for a in (None, "temporal.example.com:7233", "[2001:db8::1]:7233", "localhost:7233", "0.0.0.0:7233")
        ],
    ],
)
def test_it_refuses_to_start(stack: Stack, change: dict[str, str | None], code: int, line: str) -> None:
    run = once(stack, **change)
    assert (run.code, run.err, run.records) == (code, line + "\n", [])


def test_it_refuses_the_string_of_another_role(stack: Stack) -> None:
    run = once(stack, REVENUEOS_MONITOR_DATABASE_URL=stack.dsn("app"))
    assert (run.code, run.err, run.records) == (3, "profile_safety_refused:db_role\n", [])


def test_it_refuses_an_unknown_argument(stack: Stack) -> None:
    run = stack.finish(start(stack, "--fix"))
    assert (run.code, run.err, run.records) == (2, "startup_refused:usage\n", [])


# -- could not check is never clean -------------------------------------------------------------------
def test_no_database_is_exit_1(stack: Stack) -> None:
    away = stack.dsn("monitor").replace(f":{stack.port}/", ":1/")
    run = once(stack, REVENUEOS_MONITOR_DATABASE_URL=away)
    assert run.code == 1 == COULD_NOT_CHECK
    assert [(r["level"], r["error_code"]) for r in run.of("check_failed")] == [("ERROR", "database_unavailable")]


def test_no_temporal_is_exit_1_and_the_findings_of_the_database_are_still_said(quiet: Stack) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)
    quarantine(quiet, quiet.event(tenant, g))
    run = once(quiet, REVENUEOS_TEMPORAL_ADDRESS="127.0.0.1:1")
    assert run.code == 1
    assert [r["error_code"] for r in run.of("check_failed")] == ["temporal_not_connected"]
    assert found(run) == [("quarantined", str(g))]


def test_a_frozen_temporal_is_exit_1_in_bounded_time(quiet: Stack) -> None:
    goal(quiet, quiet.tenant())
    quiet.compose("pause", "temporal")
    try:
        since = time.monotonic()
        assert once(quiet).code == 1 and time.monotonic() - since < 30
    finally:
        quiet.compose("unpause", "temporal")
        wait_until(lambda: answers(quiet), 60)


# -- nothing to report ----------------------------------------------------------------------------------
def test_nothing_to_report_is_exit_0(quiet: Stack) -> None:
    tenant = quiet.tenant()
    begin(quiet, goal_workflow_id(tenant, goal(quiet, tenant)))
    for status in ("completed", "failed", "cancelled"):
        goal(quiet, tenant, status, due=-DAY, in_status=DAY)
    run = once(quiet)
    assert run.code == 0 == CLEAN and found(run) == []
    assert [(r["count"], r["total"]) for r in run.of("check")] == [(0, 1)]


# -- a goal without a workflow -----------------------------------------------------------------------------
def test_a_missing_workflow_is_started_once(quiet: Stack) -> None:
    tenants = [quiet.tenant(), quiet.tenant()]
    goals = [(t, goal(quiet, t, s)) for t in tenants for s in ("accepted", "planning", "paused")]
    before = quiet.rows("SELECT * FROM goals ORDER BY id")
    run = once(quiet)
    assert run.code == 4 == FINDINGS
    assert found(run) == sorted(("missing_workflow", str(g)) for _, g in goals)
    assert {r["outcome"] for r in run.of("finding")} == {"started"}
    for t, g in goals:
        events = quiet.history(t, g)
        kinds = {EventType.Name(e.event_type) for e in events}
        assert kinds == {"EVENT_TYPE_WORKFLOW_EXECUTION_STARTED", "EVENT_TYPE_WORKFLOW_TASK_SCHEDULED"}  # no signal
        a = events[0].workflow_execution_started_event_attributes
        assert (a.workflow_type.name, a.task_queue.name, a.identity) == ("GoalWorkflow", "goal_control", "revenueos-monitor")
        assert [json.loads(p.data) for p in a.input.payloads] == [{"tenant_id": str(t), "goal_id": str(g)}]
        assert not a.memo.fields and not a.search_attributes.indexed_fields and not a.header.fields
    runs = {g: newest(quiet, goal_workflow_id(t, g)) for t, g in goals}
    wait_until(lambda: len(open_ids(quiet)) == len(goals))
    again = once(quiet)
    assert again.code == 0 and found(again) == []
    assert runs == {g: newest(quiet, goal_workflow_id(t, g)) for t, g in goals}
    assert quiet.rows("SELECT * FROM goals ORDER BY id") == before


def test_a_goal_of_a_suspended_tenant_gets_its_workflow_too(quiet: Stack) -> None:
    tenant = quiet.tenant("suspended")
    g = goal(quiet, tenant, "accepted", in_status=DAY, due=-DAY)  # its time alerts are for active tenants only
    assert found(once(quiet)) == [("missing_workflow", str(g))]
    wait_until(lambda: open_ids(quiet) == [goal_workflow_id(tenant, g)])


def test_a_young_goal_or_one_with_a_waiting_event_is_left_to_the_relay(quiet: Stack) -> None:
    tenant = quiet.tenant()
    goal(quiet, tenant, age=240)
    quiet.event(tenant, goal(quiet, tenant))
    run = once(quiet)
    assert run.code == 0 and found(run) == [] and open_ids(quiet) == []


def test_a_goal_with_a_quarantined_event_is_never_started(quiet: Stack) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)
    event = quiet.event(tenant, g)
    quarantine(quiet, event)
    wid = goal_workflow_id(tenant, g)
    begin(quiet, wid)
    end(quiet, wid)  # also not when an earlier workflow was ended
    for _ in range(2):
        run = once(quiet)
        assert run.code == 4 and found(run) == [("quarantined", str(g))]
        assert [(r["event_id"], r["tenant_id"]) for r in run.of("finding")] == [(str(event), str(tenant))]
    assert open_ids(quiet) == [] and newest(quiet, wid)[0] is TERMINATED


def test_an_event_quarantined_during_the_round_stops_the_start(quiet: Stack) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)

    def on_describe(_wid: str) -> Any:
        quarantine(quiet, quiet.event(tenant, g))
        return NOT_FOUND

    server = Server(on_describe)
    assert check(quiet, server) == CLEAN and server.started == []  # the next round reports the event


# -- a goal whose workflow has ended --------------------------------------------------------------------------
@workflow.defn(name=GOAL_WORKFLOW_TYPE, sandboxed=False)
class _EndsAtOnce:
    @workflow.run
    async def run(self) -> None:
        return None


@workflow.defn(name="Waits", sandboxed=False)
class _Waits:
    @workflow.run
    async def run(self) -> None:
        await workflow.wait_condition(lambda: False)


def ends(stack: Stack, wid: str, kind: Any, act: Callable[[Any], Awaitable[Any]] | None = None) -> None:
    """Run a workflow under ``wid`` with a worker of the test until it has ended."""

    async def work(c: Client) -> None:
        async with Worker(c, task_queue="t6", workflows=[kind], workflow_runner=UnsandboxedWorkflowRunner()):
            handle = await c.start_workflow(kind.run, id=wid, task_queue="t6")
            if act is not None:
                await act(handle)
            while (await handle.describe()).status is RUNNING:
                await asyncio.sleep(0.05)

    stack.temporal(work)
    wait_until(lambda: wid not in open_ids(stack))


def test_a_workflow_that_ended_early_is_reported_and_not_started_again(quiet: Stack) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)
    wid = goal_workflow_id(tenant, g)
    ends(quiet, wid, _EndsAtOnce)
    before = newest(quiet, wid)
    run = once(quiet)
    assert run.code == 4 and found(run) == [("workflow_closed_early", str(g))]
    assert newest(quiet, wid) == before


@pytest.mark.parametrize("how", ["terminated", "cancelled", "timed_out"])
def test_a_workflow_that_was_stopped_from_outside_is_started_again(quiet: Stack, how: str) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)
    wid = goal_workflow_id(tenant, g)
    if how == "terminated":
        begin(quiet, wid)
        end(quiet, wid)
    elif how == "cancelled":
        ends(quiet, wid, _Waits, lambda handle: handle.cancel())
    else:
        quiet.temporal(
            lambda c: c.start_workflow("GoalWorkflow", id=wid, task_queue="goal_control", run_timeout=timedelta(seconds=1))
        )
        wait_until(lambda: newest(quiet, wid)[0] is not RUNNING and wid not in open_ids(quiet))
    old = newest(quiet, wid)[1]
    run = once(quiet)
    assert run.code == 4 and found(run) == [("missing_workflow", str(g))]
    status, new = newest(quiet, wid)
    assert status is RUNNING and new != old


# -- workflows that should not be there --------------------------------------------------------------------------
@pytest.mark.parametrize("foreign", [{"kind": "Other"}, {"queue": "other"}, {"kind": "Other", "queue": "other"}], ids=str)
def test_a_foreign_workflow_is_reported_and_left_alone(quiet: Stack, foreign: dict[str, str]) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)
    wid = goal_workflow_id(tenant, g)
    run_id = begin(quiet, wid, **foreign)
    for _ in range(2):
        run = once(quiet)
        assert run.code == 4 and found(run) == [("foreign_workflow", str(g))]
    assert newest(quiet, wid) == (RUNNING, run_id)
    end(quiet, wid)  # the operator's step; then the real one can start
    assert found(once(quiet)) == [("missing_workflow", str(g))]
    wait_until(lambda: open_ids(quiet) == [wid])


def test_a_foreign_workflow_that_the_list_does_not_show_yet_is_reported(quiet: Stack) -> None:
    goal(quiet, quiet.tenant())
    server = Server(lambda _wid: execution(RUNNING, queue="other"))
    assert check(quiet, server) == FINDINGS and server.started == []


def test_an_open_workflow_without_an_open_goal_is_reported(quiet: Stack) -> None:
    a, b = quiet.tenant(), quiet.tenant()
    long_ended = goal(quiet, a, "cancelled", in_status=7_300)
    just_ended = goal(quiet, a, "cancelled", in_status=7_000)
    absent = new_id()
    of_a = goal(quiet, a)
    ids = [
        goal_workflow_id(a, long_ended), goal_workflow_id(a, just_ended), goal_workflow_id(a, absent),
        goal_workflow_id(a, of_a), goal_workflow_id(b, of_a),  # the goal of A under the ID of B
    ]  # fmt: skip
    for wid in ids:
        begin(quiet, wid)
    run = once(quiet)
    assert run.code == 4
    assert found(run) == sorted(("orphan_workflow", str(g)) for g in (long_ended, absent, of_a))
    assert {r["tenant_id"] for r in run.of("finding") if r["goal_id"] == str(of_a)} == {str(b)}
    assert open_ids(quiet) == sorted(ids)


def test_an_unknown_id_is_reported_in_a_harmless_form(quiet: Stack) -> None:
    upper = goal_workflow_id(new_id(), new_id()).upper()
    ids = ["something", upper, 'a\n{"level":"INFO"} \u00e9 user:pw@host', "x" * 900]
    for wid in ids:
        begin(quiet, wid)
    run = once(quiet)
    assert run.code == 4 and found(run) == [("unknown_workflow", "")] * 4
    shown = {r["workflow_id"] for r in run.of("finding")}
    assert {"something", upper} <= shown and all(len(s) <= 120 and set(s) <= SAFE for s in shown)
    assert open_ids(quiet) == sorted(ids)


def test_a_workflow_that_ended_after_the_list_is_not_reported(quiet: Stack) -> None:
    shown = tuple(execution(RUNNING, id=i, kind="Other") for i in ("something", goal_workflow_id(new_id(), new_id())))
    assert check(quiet, Server(lambda _wid: execution(TERMINATED), shown=shown)) == CLEAN


# -- workflows that stand still (SR-129) ---------------------------------------------------------------------------
@workflow.defn(name=GOAL_WORKFLOW_TYPE, sandboxed=False)
class _WrongCode:
    @workflow.run
    async def run(self, _: Any) -> None:
        raise RuntimeError("MARKER")  # fails the task, not the workflow: the same as code that does not fit the history


@workflow.defn(name=GOAL_WORKFLOW_TYPE, sandboxed=False)
class _Healthy:
    @workflow.run
    async def run(self, _: Any) -> None:
        await workflow.wait_condition(lambda: False)


def with_worker(stack: Stack, kind: Any, wid: str, ready: Callable[[PendingWorkflowTaskInfo | None], bool]) -> None:
    """A worker of the test serves the goal queue until the server's view of the pending task is ``ready``."""

    async def work(c: Client) -> None:
        async with Worker(c, task_queue=GOAL_TASK_QUEUE, workflows=[kind], workflow_runner=UnsandboxedWorkflowRunner()):
            for _ in range(600):
                raw = (await c.get_workflow_handle(wid).describe()).raw_description
                if ready(raw.pending_workflow_task if raw.HasField("pending_workflow_task") else None):
                    return
                await asyncio.sleep(0.1)
            raise AssertionError("the pending task never came into the expected state")

    stack.temporal(work)


def a_goal_with_a_workflow(stack: Stack, status: str = "planning") -> tuple[uuid.UUID, uuid.UUID, str]:
    tenant = stack.tenant()
    g = goal(stack, tenant, status)
    wid = goal_workflow_id(tenant, g)
    begin(stack, wid, arg={})
    return tenant, g, wid


def test_a_workflow_whose_code_fails_again_and_again_is_reported(quiet: Stack) -> None:
    tenant, g, wid = a_goal_with_a_workflow(quiet)
    with_worker(quiet, _WrongCode, wid, lambda task: task is not None and task.attempt >= 3)
    before = newest(quiet, wid)
    run = once(quiet)
    assert run.code == 4 and found(run) == [("workflow_task_failing", str(g))]
    assert run.of("finding")[0]["tenant_id"] == str(tenant)
    assert newest(quiet, wid) == before == (RUNNING, before[1])  # an alert only


def test_a_forged_start_that_cannot_be_decoded_is_reported_and_can_be_repaired(quiet: Stack) -> None:
    """SR-130, row 67 (d): right ID, type and queue, but an input that the real worker cannot read."""
    tenant = quiet.tenant()
    unknown = RawValue(Payload(metadata={"encoding": b"binary/unknown"}, data=b"MARKER"))
    right = GoalRef(tenant_id=tenant, goal_id=new_id())
    forms: list[list[Any]] = [[{"wrong": "MARKER"}], [unknown], [], [right, right]]
    goals = {str(goal(quiet, tenant)): form for form in forms}
    wids = {g: goal_workflow_id(tenant, uuid.UUID(g)) for g in goals}
    before = quiet.rows("SELECT * FROM goals ORDER BY id")

    def attempts() -> list[int]:
        async def work(c: Client) -> list[int]:
            seen = [await c.get_workflow_handle(w).describe() for w in wids.values()]
            return [d.raw_description.pending_workflow_task.attempt for d in seen]

        return quiet.temporal(work)

    code = "from revenueos_workers.commands import workflow_worker; raise SystemExit(workflow_worker())"
    worker_env = env(quiet, REVENUEOS_MONITOR_DATABASE_URL=None)
    worker = subprocess.Popen([sys.executable, "-c", code], env=worker_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for g, form in goals.items():
            begin(quiet, wids[g], args=form)
        wait_until(lambda: min(attempts()) >= 3, 60)
        run = once(quiet)
        assert run.code == 4 and found(run) == sorted(("workflow_task_failing", g) for g in goals)
        assert {r["tenant_id"] for r in run.of("finding")} == {str(tenant)}

        for wid in wids.values():  # the operator's step
            end(quiet, wid)
        run = once(quiet)
        assert run.code == 4 and found(run) == sorted(("missing_workflow", g) for g in goals)
        assert {r["outcome"] for r in run.of("finding")} == {"started"}

        def asked(g: str) -> list[str]:
            attributes = [e.activity_task_scheduled_event_attributes for e in quiet.history(tenant, uuid.UUID(g))]
            return [a.activity_type.name for a in attributes if a.activity_type.name]

        wait_until(lambda: all(asked(g) == ["read_goal"] for g in goals))  # the right one gets past its input
    finally:
        worker.kill()
        worker.wait()
    assert quiet.rows("SELECT * FROM goals ORDER BY id") == before
    assert quiet.rows("SELECT * FROM goal_operations") == [] == quiet.rows("SELECT * FROM domain_events")


def test_a_workflow_that_no_worker_takes_is_reported(quiet: Stack) -> None:
    tenant, g, wid = a_goal_with_a_workflow(quiet)
    assert once(quiet).code == 0  # not yet
    time.sleep(1.1)
    before = newest(quiet, wid)
    run = once(quiet, REVENUEOS_MONITOR_TEST_LIMIT_MS="1000")
    assert run.code == 4 and found(run) == [("workflow_not_running", str(g))]
    assert run.of("finding")[0]["tenant_id"] == str(tenant)
    assert newest(quiet, wid) == before == (RUNNING, before[1])


def test_a_healthy_workflow_that_waits_is_no_finding(quiet: Stack) -> None:
    _, _, wid = a_goal_with_a_workflow(quiet)
    with_worker(quiet, _Healthy, wid, lambda task: task is None)
    time.sleep(1.1)
    run = once(quiet, REVENUEOS_MONITOR_TEST_LIMIT_MS="1000")
    assert run.code == 0 and found(run) == []


@pytest.mark.parametrize(
    ("attempt", "state", "age", "finding"),
    [
        (2, "STARTED", 0, None),
        (3, "STARTED", 0, "workflow_task_failing"),
        (3, "SCHEDULED", 400, "workflow_task_failing"),  # one finding, the more exact one
        (1, "SCHEDULED", 290, None),
        (1, "SCHEDULED", 310, "workflow_not_running"),
        (1, "STARTED", 310, None),  # the server itself ends a task that a worker holds for too long
    ],
)
def test_the_limits_of_a_workflow_that_stands_still(
    quiet: Stack, caplog: pytest.LogCaptureFixture, attempt: int, state: str, age: int, finding: str | None
) -> None:
    tenant = quiet.tenant()
    goals = {goal_workflow_id(tenant, g): g for g in (goal(quiet, tenant), goal(quiet, tenant, "cancelled"))}
    task = PendingWorkflowTaskInfo(
        attempt=attempt, state=PendingWorkflowTaskState.Value(f"PENDING_WORKFLOW_TASK_STATE_{state}")
    )  # fmt: skip
    task.scheduled_time.FromDatetime(datetime.now(UTC) - timedelta(seconds=age))
    shown = tuple(execution(RUNNING, id=wid) for wid in goals)
    server = Server(lambda wid: execution(RUNNING, id=wid, task=task), shown=shown)
    assert check(quiet, server) == (FINDINGS if finding else CLEAN) and server.started == []
    said = [(vars(r)["finding"], vars(r)["goal_id"]) for r in caplog.records if "finding" in vars(r)]
    assert said == ([(finding, next(iter(goals.values())))] if finding else [])  # never for the goal that has ended


@pytest.mark.parametrize("status", [RPCStatusCode.PERMISSION_DENIED, RPCStatusCode.UNAVAILABLE], ids=lambda s: s.name)
def test_a_workflow_that_could_not_be_looked_at_is_not_a_clean_round(quiet: Stack, status: RPCStatusCode) -> None:
    tenant = quiet.tenant()
    shown = (execution(RUNNING, id=goal_workflow_id(tenant, goal(quiet, tenant))),)
    assert check(quiet, Server(lambda _wid: RPCError("MARKER", status, b""), shown=shown)) == COULD_NOT_CHECK


@pytest.mark.parametrize("answer", [NOT_FOUND, execution(TERMINATED)], ids=["gone", "ended"])
def test_a_workflow_that_ends_during_the_round_does_not_stand_still(quiet: Stack, answer: Any) -> None:
    tenant = quiet.tenant()
    shown = (execution(RUNNING, id=goal_workflow_id(tenant, goal(quiet, tenant))),)
    server = Server(lambda _wid: answer, shown=shown)
    assert check(quiet, server) == CLEAN and server.started == []  # the next round looks at the goal


# -- late goals -----------------------------------------------------------------------------------------------------
def test_late_goals_of_active_tenants_are_reported(quiet: Stack) -> None:
    active, suspended = quiet.tenant(), quiet.tenant("suspended")
    overdue = goal(quiet, active, "paused", due=-901)
    stuck = goal(quiet, active, "accepted", in_status=3_601)
    both = goal(quiet, active, "accepted", in_status=3_601, due=-901)
    old = goal(quiet, active, "accepted", in_status=None)  # from before S02
    fine = [goal(quiet, active, "planning", due=-800), goal(quiet, active, "accepted", in_status=3_000)]
    goal(quiet, active, "failed", in_status=60, due=-DAY)
    of_suspended = goal(quiet, suspended, "accepted", in_status=DAY, due=-DAY)
    for t, g in [*((active, g) for g in (overdue, stuck, both, old, *fine)), (suspended, of_suspended)]:
        begin(quiet, goal_workflow_id(t, g))
    run = once(quiet)
    assert run.code == 4
    expected = {"deadline_overdue": (overdue, both), "accepted_too_long": (stuck, both, old)}
    assert found(run) == sorted((name, str(g)) for name, goals in expected.items() for g in goals)


# -- held events ----------------------------------------------------------------------------------------------------
def test_an_event_that_waits_too_long_is_reported(quiet: Stack) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant, in_status=0)
    event = quiet.event(tenant, g)
    assert once(quiet).code == 0
    wait_until(lambda: quiet.rows("SELECT 1 FROM outbox_events WHERE occurred_at < now() - interval '1.1 seconds'"))
    run = once(quiet, REVENUEOS_MONITOR_TEST_LIMIT_MS="1000")
    assert run.code == 4 and found(run) == [("waiting_too_long", str(g))]
    assert run.of("finding")[0]["event_id"] == str(event)


def test_a_published_event_without_its_inbox_row_is_reported(quiet: Stack) -> None:
    """The database refuses this state, so the two constraints are taken away for the length of the test."""
    names = ("outbox_events_receipt_fk", "outbox_events_published_needs_receipt")
    definition = text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = :n")
    with quiet.engines["owner"].begin() as c:
        kept = {n: c.execute(definition, {"n": n}).scalar_one() for n in names}
        for n in names:
            c.execute(text(f"ALTER TABLE outbox_events DROP CONSTRAINT {n}"))
    try:
        tenant = quiet.tenant()
        g = goal(quiet, tenant)
        event = quiet.event(tenant, g)
        with quiet.engines["relay"].begin() as c:
            c.execute(text("UPDATE outbox_events SET published_at = now() WHERE id = :e"), {"e": event})
        begin(quiet, goal_workflow_id(tenant, g))
        run = once(quiet)
        assert run.code == 4 and found(run) == [("published_without_inbox_row", str(g))]
        assert run.of("finding")[0]["event_id"] == str(event)
    finally:
        quiet.empty()
        with quiet.engines["owner"].begin() as c:
            for n in reversed(names):
                c.execute(text(f"ALTER TABLE outbox_events ADD CONSTRAINT {n} {kept[n]}"))


# -- races, kills and refusals of one start ---------------------------------------------------------------------------
def test_a_workflow_that_the_list_does_not_show_yet_is_no_finding(quiet: Stack) -> None:
    goal(quiet, quiet.tenant())
    server = Server(lambda _wid: execution(RUNNING))
    assert check(quiet, server) == CLEAN and server.started == []


def test_a_start_by_somebody_else_in_between_is_no_finding(quiet: Stack) -> None:
    goal(quiet, quiet.tenant())
    said = [NOT_FOUND, execution(RUNNING)]

    def on_start(wid: str) -> None:
        raise WorkflowAlreadyStartedError(wid, GOAL_WORKFLOW_TYPE)

    assert check(quiet, Server(lambda _wid: said.pop(0), on_start)) == CLEAN and said == []


def test_one_refused_start_does_not_stop_the_others(quiet: Stack, caplog: pytest.LogCaptureFixture) -> None:
    tenant = quiet.tenant()
    goals = sorted(str(goal(quiet, tenant)) for _ in range(3))

    def on_start(wid: str) -> None:
        if goals[0] in wid:
            raise RPCError("MARKER", RPCStatusCode.INVALID_ARGUMENT, b"")

    server = Server(lambda _wid: NOT_FOUND, on_start)
    assert check(quiet, server) == FINDINGS
    assert sorted(w.rsplit("/", 1)[1] for w in server.started) == goals[1:]
    said = {str(vars(r)["goal_id"]): (vars(r)["outcome"], vars(r)["error_code"]) for r in caplog.records if "outcome" in vars(r)}
    assert said == {goals[0]: ("not_started", "temporal_invalid_argument")} | {g: ("started", None) for g in goals[1:]}


@pytest.mark.parametrize("status", [RPCStatusCode.PERMISSION_DENIED, RPCStatusCode.UNAVAILABLE], ids=lambda s: s.name)
def test_a_goal_that_could_not_be_looked_at_is_not_a_clean_round(quiet: Stack, status: RPCStatusCode) -> None:
    goal(quiet, quiet.tenant())
    server = Server(lambda _wid: RPCError("MARKER", status, b""))
    assert check(quiet, server) == COULD_NOT_CHECK and server.started == []


def test_a_stop_during_the_round_is_no_alert_and_no_clean_round(quiet: Stack, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    goal(quiet, quiet.tenant())
    server = Server(lambda _wid: NOT_FOUND)
    assert check(quiet, server, stop=lambda: True) == COULD_NOT_CHECK and server.started == []
    assert [(r.levelname, vars(r)["event"]) for r in caplog.records if r.name == "revenueos_workers.monitor"] == [
        ("INFO", "check_stopped")
    ]


def test_a_failure_before_the_stop_is_still_an_alert(quiet: Stack, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    tenant = quiet.tenant()
    wids = [goal_workflow_id(tenant, goal(quiet, tenant)) for _ in range(2)]
    looked_at: list[str] = []

    def refuse(wid: str) -> RPCError:
        looked_at.append(wid)
        return RPCError("MARKER", RPCStatusCode.PERMISSION_DENIED, b"")

    server = Server(refuse, shown=tuple(execution(RUNNING, id=wid) for wid in wids))
    assert check(quiet, server, stop=lambda: bool(looked_at)) == COULD_NOT_CHECK
    assert looked_at == wids[:1]
    said = [vars(r) for r in caplog.records if r.name == "revenueos_workers.monitor"]
    assert [(r["levelname"], r["event"], r.get("error_code")) for r in said] == [
        ("ERROR", "check_failed", "temporal_permission_denied"),
        ("INFO", "check_stopped", None),
    ]


def test_no_transaction_is_open_during_a_call_to_temporal(quiet: Stack) -> None:
    goal(quiet, quiet.tenant())
    seen: list[Any] = []
    sessions = text("SELECT state FROM pg_stat_activity WHERE application_name = 't6' AND state <> 'idle'")

    def look(_wid: str) -> Any:
        with quiet.engines["monitor"].connect() as c:  # a role sees the state of its own sessions
            seen.append(c.execute(sessions).scalars().all())
        return NOT_FOUND

    assert check(quiet, Server(look, look)) == FINDINGS and seen == [[], []]


def test_w12_a_kill_between_describe_and_start_is_repaired_by_the_next_round(quiet: Stack) -> None:
    tenant = quiet.tenant()
    g = goal(quiet, tenant)
    assert once(quiet, REVENUEOS_FAULT_INJECT="monitor_kill_before_start").code == KILLED
    assert open_ids(quiet) == []
    assert found(once(quiet)) == [("missing_workflow", str(g))]
    wait_until(lambda: open_ids(quiet) == [goal_workflow_id(tenant, g)])
    assert once(quiet).code == 0


def test_the_loop_survives_an_outage_of_temporal_and_stops_on_a_signal(quiet: Stack) -> None:
    tenant = quiet.tenant()
    process = start(quiet, REVENUEOS_MONITOR_TEST_LIMIT_MS="1000")  # also the time between two rounds
    try:
        time.sleep(2)
        quiet.compose("stop", "temporal")
        time.sleep(3)
        quiet.compose("start", "temporal")
        wait_until(lambda: answers(quiet), 60)
        g = goal(quiet, tenant)
        wait_until(lambda: goal_workflow_id(tenant, g) in open_ids(quiet), 40)
        time.sleep(2)
        process.send_signal(signal.SIGTERM)
        run = quiet.finish(process, timeout=30)
    finally:
        process.kill()
    assert (run.code, run.err, run.records[-1]["event"]) == (0, "", "stop")
    assert run.of("check_failed") and run.of("check_failed")[-1]["ts"] < run.of("finding")[0]["ts"]
    # No worker runs in this test, so the new workflow stands still from the second round on.
    assert found(run)[0] == ("missing_workflow", str(g)) and set(found(run)[1:]) == {("workflow_not_running", str(g))}


# -- what the monitor can do at all ------------------------------------------------------------------------------------
def test_the_monitor_only_lists_describes_and_starts() -> None:
    """On the text of the module: no other call of the SDK's client or handle, and no statement that writes."""
    tree = ast.parse((SRC / "revenueos_workers" / "monitor.py").read_text())
    offered = {n for kind in (Client, WorkflowHandle) for n in dir(kind) if n[0] != "_"}
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert used & offered <= {"list_workflows", "describe", "get_workflow_handle", "start_workflow", "id"}
    words = ("INSERT ", "UPDATE ", "DELETE ", "TRUNCATE ", "SET ROLE", "READ WRITE")
    texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not [t for t in texts if any(w in t for w in words)]
