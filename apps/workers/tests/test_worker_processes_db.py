"""The Temporal worker processes with a real PostgreSQL and a real Temporal dev server (S03 design, section 9).

What the workflow and the activities do is tested in packages/orchestrator. Here: what each process holds, how it
starts and stops, and that nothing of this computer reaches Temporal or the log. No gate evidence (D-41).
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.service import RPCError
from workers_testkit import KILLED, SRC, Run, Stack, clean_env, wait_until

from revenueos_contracts.workflow import GOAL_TASK_QUEUE, GOAL_WORKFLOW_TYPE, GoalRef, goal_workflow_id
from revenueos_workers.config import ACTIVITY_WORKER
from revenueos_workers.temporal_client import connect

COMMANDS = ("workflow_worker", "activity_worker", "agent_worker")


def env(stack: Stack, command: str, **overrides: str | None) -> dict[str, str]:
    values: dict[str, str | None] = {
        "REVENUEOS_ENV": "test",
        "PYTHONPATH": str(SRC),
        "REVENUEOS_DB_STARTUP_WAIT_S": "0",
        "REVENUEOS_TEMPORAL_ADDRESS": stack.temporal_address,
    }
    if command == "activity_worker":
        values["REVENUEOS_APP_DATABASE_URL"] = stack.dsn("app")
    if command == "agent_worker":
        values["REVENUEOS_AGENT_DATABASE_URL"] = stack.dsn("agent")
    return clean_env() | {k: v for k, v in (values | overrides).items() if v is not None}


def start(stack: Stack, command: str, *args: str, before: str = "", **overrides: str | None) -> subprocess.Popen[str]:
    code = f"{before}\nfrom revenueos_workers.commands import {command}; raise SystemExit({command}())"
    return subprocess.Popen(
        [sys.executable, "-c", code, *args],
        env=env(stack, command, **overrides), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )  # fmt: skip


def stop(stack: Stack, process: subprocess.Popen[str]) -> Run:
    process.send_signal(signal.SIGTERM)
    return stack.finish(process, timeout=30)


@contextmanager
def running(stack: Stack, *commands: str, **overrides: str | None) -> Iterator[dict[str, subprocess.Popen[str]]]:
    processes = {c: start(stack, c, **overrides) for c in commands}
    try:
        yield processes
    finally:
        for p in processes.values():
            p.kill()
            p.wait()


@pytest.fixture
def quiet(stack: Stack) -> Stack:
    """Empty tables, and no open workflow of an earlier test."""

    async def end_all(c: Client) -> None:
        async for w in c.list_workflows("CloseTime IS NULL"):
            await c.get_workflow_handle(w.id).terminate()

    stack.temporal(end_all)
    return stack


def new_goal(stack: Stack) -> tuple[uuid.UUID, uuid.UUID]:
    """An accepted goal with its first event, and its open workflow."""
    tenant = stack.tenant()
    goal = stack.goal(tenant, "MARKER intent")
    stack.event(tenant, goal)

    async def begin(_c: Client) -> None:
        client = await connect(stack.temporal_address, ACTIVITY_WORKER)
        await client.start_workflow(
            GOAL_WORKFLOW_TYPE, GoalRef(tenant_id=tenant, goal_id=goal), id=goal_workflow_id(tenant, goal), task_queue=GOAL_TASK_QUEUE
        )

    stack.temporal(begin)
    return tenant, goal


def operations(stack: Stack, goal: uuid.UUID) -> list[str]:
    return [r.operation_key for r in stack.rows("SELECT operation_key FROM goal_operations WHERE goal_id = :g ORDER BY 1", g=goal)]


# What each use of a run leaves behind; ``used`` is written in the transaction of its effect.
ALL_DONE = ["plan_accepted:2", "planning:1", "used:plan:1", "used:task:1:2:1", "used:task:2:2:1"]


def sockets(pid: int) -> list[tuple[str, int, str]]:
    """(remote address, remote port, state) of each TCP socket of the process; the state 0A means that it listens."""
    own = set()
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        try:
            own.add(os.readlink(fd))
        except FileNotFoundError:
            continue
    found = []
    for table in ("tcp", "tcp6"):
        path = Path(f"/proc/{pid}/net/{table}")  # no tcp6 on a computer without IPv6
        for line in path.read_text().splitlines()[1:] if path.exists() else []:
            part = line.split()
            if f"socket:[{part[9]}]" in own:
                address, port = part[2].split(":")
                shown = socket.inet_ntoa(bytes.fromhex(address)[::-1]) if table == "tcp" else address
                found.append((shown, int(port, 16), part[3]))
    return found


# -- refusals to start -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("command", "change", "code", "line"),
    [
        *[
            ("workflow_worker", {f"REVENUEOS_{r}_DATABASE_URL": "x"}, 3, "profile_safety_refused:other_role_url")
            for r in ("APP", "RELAY", "MONITOR", "PURGE", "AGENT", "MIGRATION")
        ],
        *[
            ("activity_worker", {f"REVENUEOS_{r}_DATABASE_URL": "x"}, 3, "profile_safety_refused:other_role_url")
            for r in ("RELAY", "MONITOR", "PURGE", "AGENT", "MIGRATION")
        ],
        ("activity_worker", {"REVENUEOS_APP_DATABASE_URL": None}, 2, "startup_refused:config:REVENUEOS_APP_DATABASE_URL"),
        ("workflow_worker", {"REVENUEOS_WORKFLOW_TEST_PARK_MS": "9"}, 2, "startup_refused:config:REVENUEOS_WORKFLOW_TEST_PARK_MS"),
        ("workflow_worker", {"REVENUEOS_FAULT_INJECT": "reserve_run_slow"}, 3, "profile_safety_refused:fault_inject"),
        ("activity_worker", {"REVENUEOS_FAULT_INJECT": "monitor_kill_before_start"}, 3, "profile_safety_refused:fault_inject"),
        *[
            (c, change, code, line)
            for c in COMMANDS
            for change, code, line in (
                ({"REVENUEOS_ENV": None}, 3, "profile_safety_refused:non_local_profile"),
                ({"REVENUEOS_ENV": "staging"}, 3, "profile_safety_refused:non_local_profile"),
                ({"REVENUEOS_ENV": "local", "REVENUEOS_WORKFLOW_TEST_PARK_MS": "50"}, 3, "profile_safety_refused:fault_inject"),
                ({"REVENUEOS_TEMPORAL_ADDRESS": None}, 2, "startup_refused:config:REVENUEOS_TEMPORAL_ADDRESS"),
                ({"REVENUEOS_TEMPORAL_ADDRESS": "localhost:7233"}, 2, "startup_refused:config:REVENUEOS_TEMPORAL_ADDRESS"),
                ({"REVENUEOS_TEMPORAL_ADDRESS": "[2001:db8::1]:7233"}, 2, "startup_refused:config:REVENUEOS_TEMPORAL_ADDRESS"),
            )
        ],
    ],
)
def test_it_refuses_to_start(stack: Stack, command: str, change: dict[str, str | None], code: int, line: str) -> None:
    run = stack.finish(start(stack, command, **change))
    assert (run.code, run.err, run.records) == (code, line + "\n", [])


def test_the_activity_worker_refuses_the_string_of_another_role(stack: Stack) -> None:
    run = stack.finish(start(stack, "activity_worker", REVENUEOS_APP_DATABASE_URL=stack.dsn("relay")))
    assert (run.code, run.err, run.records) == (3, "profile_safety_refused:db_role\n", [])


def test_the_activity_worker_without_a_database_does_not_start(stack: Stack) -> None:
    away = stack.dsn("app").replace(f":{stack.port}/", ":1/")
    run = stack.finish(start(stack, "activity_worker", REVENUEOS_APP_DATABASE_URL=away))
    assert (run.code, run.err) == (7, "startup_refused:db_unavailable\n")


@pytest.mark.parametrize("command", COMMANDS)
def test_it_refuses_arguments(stack: Stack, command: str) -> None:
    run = stack.finish(start(stack, command, "--once"))
    assert (run.code, run.err, run.records) == (2, "startup_refused:usage\n", [])


# -- the processes together --------------------------------------------------------------------------
def test_together_they_run_a_goal_and_show_nothing_of_this_computer(quiet: Stack) -> None:
    with running(quiet, *COMMANDS) as processes:
        tenant, goal = new_goal(quiet)
        wait_until(lambda: operations(quiet, goal) == ALL_DONE, 40)
        for p in processes.values():
            seen = sockets(p.pid)
            assert seen and all(state != "0A" for _, _, state in seen), "a listener"
            own = {quiet.port, int(quiet.temporal_address.split(":")[1])}
            assert all(address == "127.0.0.1" and port in own for address, port, _ in seen), seen
            assert command_line_is_clean(p.pid, quiet)
        runs = {c: stop(quiet, p) for c, p in processes.items()}
    for c, run in runs.items():
        assert (run.code, run.err) == (0, ""), run.err
        assert "MARKER" not in run.out and socket.gethostname() not in run.out
        assert [r["event"] for r in run.records if r["event"] in ("startup", "stop")] == ["startup", "stop"]
        assert {r["component"] for r in run.of("startup")} == {f"revenueos-{c.replace('_', '-')}"}
    (row,) = quiet.rows("SELECT status, row_version FROM goals WHERE id = :g", g=goal)
    assert (row.status, row.row_version) == ("running", 3)
    events = quiet.history(tenant, goal)
    said = "".join(str(e) for e in events)
    assert "MARKER intent" not in said and socket.gethostname() not in said and "/home/" not in said
    assert identities(events) <= {f"revenueos-{c.replace('_', '-')}" for c in COMMANDS}


def command_line_is_clean(pid: int, stack: Stack) -> bool:
    shown = Path(f"/proc/{pid}/cmdline").read_text()
    return not any(p in shown for p in stack.pw.values())


def identities(events: list[Any]) -> set[str]:
    found = set()
    for e in events:
        for _, value in e.ListFields():
            if hasattr(value, "DESCRIPTOR") and "identity" in value.DESCRIPTOR.fields_by_name and value.identity:
                found.add(value.identity)
    assert found
    return found


def test_the_test_only_timer_reaches_the_workflow(quiet: Stack) -> None:
    with running(quiet, *COMMANDS, REVENUEOS_WORKFLOW_TEST_READ_INTERVAL_MS="1000"):
        tenant, goal = new_goal(quiet)
        wait_until(lambda: operations(quiet, goal) == ALL_DONE, 40)
        before = len(quiet.history(tenant, goal))
        wait_until(lambda: len(quiet.history(tenant, goal)) > before + 20, 30)  # it reads again and again


@pytest.mark.parametrize("command", COMMANDS)
def test_it_waits_for_a_temporal_that_is_away_and_then_works(quiet: Stack, command: str) -> None:
    others = [c for c in COMMANDS if c != command]
    quiet.compose("stop", "temporal")
    try:
        process = start(quiet, command)
        time.sleep(4)
        assert process.poll() is None
    finally:
        quiet.compose("start", "temporal")
        wait_until(lambda: answers(quiet), 60)
    with running(quiet, *others):
        _, goal = new_goal(quiet)
        wait_until(lambda: operations(quiet, goal) == ALL_DONE, 60)
    run = stop(quiet, process)
    assert (run.code, run.err) == (0, "")
    said = [r.get("error_code") or r["outcome"] for r in run.of("temporal")]
    assert said == ["temporal_not_connected", "connected"]  # said once, not at each try


@pytest.mark.parametrize("command", COMMANDS)
def test_it_stops_at_once_while_it_waits_for_temporal(stack: Stack, command: str) -> None:
    process = start(stack, command, REVENUEOS_TEMPORAL_ADDRESS="127.0.0.1:1")
    time.sleep(4)
    since = time.monotonic()
    run = stop(stack, process)
    assert (run.code, run.err) == (0, "") and time.monotonic() - since < 5
    assert run.records[-1]["event"] == "stop"


# A worker's first question to the server is held for 3 s, so that the server can go away before it.
HELD = "import time, temporalio.worker as w; make = w.Worker.__init__; w.Worker.__init__ = lambda *a, **k: (make(*a, **k), print('{}', flush=True), time.sleep(3))[0]"
OTHER_NAMESPACE = "import revenueos_workers.temporal_client as t; t.NAMESPACE = 'nobody'"


@pytest.mark.parametrize("command", COMMANDS)
def test_it_stops_at_once_while_its_first_question_has_no_answer(quiet: Stack, command: str) -> None:
    process = start(quiet, command, before=HELD)
    assert process.stdout is not None
    while process.stdout.readline() != "{}\n":
        assert process.poll() is None
    quiet.compose("pause", "temporal")
    try:
        time.sleep(5)
        assert process.poll() is None
        since = time.monotonic()
        run = stop(quiet, process)
        took = time.monotonic() - since
    finally:
        quiet.compose("unpause", "temporal")
    assert (run.code, run.err) == (0, "") and took < 5, took
    assert [r["event"] for r in run.records] == ["stop"]  # never "connected"


@pytest.mark.parametrize("command", COMMANDS)
def test_a_first_question_that_is_refused_ends_the_process(quiet: Stack, command: str) -> None:
    run = quiet.finish(start(quiet, command, before=OTHER_NAMESPACE))
    assert (run.code, run.err) == (1, "") and not run.of("temporal")
    assert (run.records[-1]["event"], run.records[-1]["exc_type"]) == ("stop", "RuntimeError")


def answers(stack: Stack) -> bool:
    async def count(c: Client) -> int:
        return (await c.count_workflows()).count

    try:
        return stack.temporal(count) >= 0
    except (RPCError, RuntimeError):
        return False


# -- the activity worker and its transactions --------------------------------------------------------------
def effects_open(stack: Stack) -> int:
    """Transactions that a fault holds open for 2 s. Without the last condition this would also count the short reads between two
    effects."""
    sql = """
        SELECT count(*) FROM pg_stat_activity
         WHERE application_name = 'revenueos-activity-worker' AND state = 'idle in transaction'
           AND clock_timestamp() - state_change > interval '1 second'
    """
    with stack.engines["app"].connect() as c:  # a role sees the state of its own sessions
        return int(c.execute(text(sql)).scalar_one())


def test_a_stop_lets_the_running_transaction_end(quiet: Stack) -> None:
    with running(quiet, "workflow_worker", "agent_worker"):
        slow = start(quiet, "activity_worker", REVENUEOS_FAULT_INJECT="use_run_slow")
        _, goal = new_goal(quiet)
        wait_until(lambda: operations(quiet, goal) == ["planning:1"], 40)
        wait_until(lambda: effects_open(quiet) == 1)  # the use of the plan holds it open for 2 s
        run = stop(quiet, slow)
        assert (run.code, run.err) == (0, "")
        assert operations(quiet, goal) == ["plan_accepted:2", "planning:1", "used:plan:1"]


def test_a_killed_activity_worker_repeats_no_effect(quiet: Stack) -> None:
    with running(quiet, "workflow_worker", "agent_worker"):
        tenant, goal = new_goal(quiet)
        killed = quiet.finish(start(quiet, "activity_worker", REVENUEOS_FAULT_INJECT="start_planning_kill_after_commit"))
        assert killed.code == KILLED and operations(quiet, goal) == ["planning:1"]
        with running(quiet, "activity_worker"):
            wait_until(lambda: operations(quiet, goal) == ALL_DONE, 60)
    assert [r.n for r in quiet.rows("SELECT count(*) AS n FROM domain_events WHERE aggregate_id = :g", g=goal)] == [3]
    status = quiet.of_goal(tenant, goal, lambda h: h.describe()).status
    assert status is WorkflowExecutionStatus.RUNNING


def test_the_activity_worker_uses_at_most_five_connections(quiet: Stack) -> None:
    with running(quiet, "workflow_worker"):
        worker = start(quiet, "activity_worker", REVENUEOS_FAULT_INJECT="start_planning_slow")
        try:
            goals = [new_goal(quiet)[1] for _ in range(8)]
            most, end = 0, time.monotonic() + 60
            sql = "SELECT count(*) AS n FROM pg_stat_activity WHERE application_name = 'revenueos-activity-worker'"
            while not all(operations(quiet, g) for g in goals):
                assert time.monotonic() < end
                most = max(most, quiet.rows(sql)[0].n)
            assert most == 5
        finally:
            worker.kill()
            worker.wait()
