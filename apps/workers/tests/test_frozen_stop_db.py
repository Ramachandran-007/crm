"""A stop while the database is frozen (S04 design, section 5.6). ``docker compose pause`` stops every process of PostgreSQL, while
the kernel keeps the connections open and confirms what is sent. So nothing answers, and no limit of TCP or of the server ends the
wait. Implementer tests, no gate evidence (D-41)."""

from __future__ import annotations

import signal
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from test_agent_worker_db import calls, open_calls
from test_agent_worker_db import fleet as fleet  # a fixture
from test_worker_processes_db import ALL_DONE, new_goal, operations, start
from test_worker_processes_db import quiet as quiet  # a fixture
from workers_testkit import Run, Stack, wait_until

from revenueos_agents import MOCK_SCRIPT_ENV
from revenueos_persistence import tenant_transaction
from revenueos_workers.activity_worker import LAST_TRANSACTION
from revenueos_workers.agent_worker import LAST_CALL
from revenueos_workers.config import RelaySettings
from revenueos_workers.process import EXIT_STILL_WAITING, STOP_SECONDS

CONNECTED = "SELECT count(*) AS n FROM pg_stat_activity WHERE application_name = :name"


@contextmanager
def frozen(stack: Stack, service: str = "postgres") -> Iterator[None]:
    stack.compose("pause", service)
    try:
        yield
    finally:
        stack.compose("unpause", service)


def forced_to_end(stack: Stack, process: subprocess.Popen[str], name: str) -> Run:
    """SIGTERM, while the server is frozen: the process ends at its limit, not before and not much later."""
    since = time.monotonic()
    process.send_signal(signal.SIGTERM)
    run = stack.finish(process, timeout=STOP_SECONDS + 10)
    took = time.monotonic() - since
    assert STOP_SECONDS - 1 < took < STOP_SECONDS + 4, took
    assert (run.code, run.err) == (EXIT_STILL_WAITING, "") and EXIT_STILL_WAITING == 10
    last = {k: v for k, v in run.records[-1].items() if k not in ("ts", "logger", "msg")}
    assert last == {"level": "ERROR", "event": "stop", "error_code": "still_waiting", "component": name}
    assert not any(word in run.out for word in ("MARKER", "Synthetic State"))
    return run


def test_the_limit_leaves_time_for_everything_that_may_still_be_stored() -> None:
    needed = (LAST_CALL.total_seconds(), LAST_TRANSACTION.total_seconds(), RelaySettings().dispatch_timeout_seconds)
    assert max(needed) + 5 <= STOP_SECONDS


def test_the_agent_worker_ends_and_the_call_is_settled_after_the_thaw(quiet: Stack, fleet: Any) -> None:
    """Its transactions run in threads, which Python joins at the end, for ever."""
    fleet("workflow_worker"), fleet("activity_worker")
    agent = fleet("agent_worker", **{MOCK_SCRIPT_ENV: "hang"})
    tenant, goal = new_goal(quiet)
    wait_until(lambda: open_calls(quiet) == 1, 40)
    with frozen(quiet):
        time.sleep(7)  # within 5 s it asks if the goal still allows the call, and 5 s later it no longer waits for the answer
        forced_to_end(quiet, agent, "revenueos-agent-worker")
    assert [c[:4] for c in calls(quiet, goal)] == [("plan", 1, "agent", None)]  # nothing was stored, nothing is lost
    with tenant_transaction(quiet.engines["owner"], tenant) as c:  # the 150 s after the claim, as in test_agent_worker_db.py
        c.exec_driver_sql("UPDATE model_calls SET started_at = started_at - interval '150 seconds'")
    fleet("agent_worker")
    wait_until(lambda: "used:task:2:2:1" in operations(quiet, goal), 120)
    plans = [c for c in calls(quiet, goal) if c[0] == "plan"]
    assert plans == [("plan", 1, "agent", None, "unknown"), ("plan", 2, "agent", "valid", "measured")]


def test_the_activity_worker_ends_and_the_goal_goes_on_after_the_thaw(quiet: Stack, fleet: Any) -> None:
    fleet("workflow_worker"), fleet("agent_worker")
    worker = fleet("activity_worker", REVENUEOS_FAULT_INJECT="start_planning_hold_before_transaction")
    _, goal = new_goal(quiet)
    time.sleep(4)  # it is held for 12 s in front of its transaction
    assert operations(quiet, goal) == []
    with frozen(quiet):
        time.sleep(12)  # so the transaction has met the frozen database
        forced_to_end(quiet, worker, "revenueos-activity-worker")
    fleet("activity_worker")
    wait_until(lambda: "used:task:2:2:1" in operations(quiet, goal), 120)
    assert [k.replace("used:plan:2", "used:plan:1") for k in operations(quiet, goal)] == ALL_DONE


def test_the_relay_ends_and_the_event_is_delivered_after_the_thaw(quiet: Stack) -> None:
    relay = quiet.start("relay")
    try:
        wait_until(lambda: quiet.rows(CONNECTED, name="revenueos-relay")[0].n == 1, 30)
        time.sleep(2)
        with frozen(quiet):
            time.sleep(3)
            forced_to_end(quiet, relay, "revenueos-relay")
    finally:
        relay.kill()
        relay.wait()
    quiet.new_event()
    assert quiet.relay().outcomes() == ["acknowledged"]


def test_the_monitor_ends_also_when_it_has_only_begun_to_connect(quiet: Stack, fleet: Any) -> None:
    with frozen(quiet):
        monitor = fleet("monitor", REVENUEOS_MONITOR_DATABASE_URL=quiet.dsn("monitor"))
        time.sleep(5)
        forced_to_end(quiet, monitor, "revenueos-monitor")


def test_a_purge_has_no_stop_of_its_own_and_ends_at_once(quiet: Stack) -> None:
    with frozen(quiet):
        purge = quiet.start("purge")
        time.sleep(4)
        assert purge.poll() is None
        purge.send_signal(signal.SIGTERM)
        assert quiet.finish(purge, timeout=3).code == -signal.SIGTERM


def test_the_workflow_worker_ends_when_temporal_is_frozen(quiet: Stack, fleet: Any) -> None:
    """It has no database. Whatever its SDK does, it is gone soon after the limit."""
    worker = fleet("workflow_worker")
    time.sleep(4)
    with frozen(quiet, "temporal"):
        time.sleep(1)
        worker.send_signal(signal.SIGTERM)
        since = time.monotonic()
        run = quiet.finish(worker, timeout=STOP_SECONDS + 10)
    assert run.code in (0, EXIT_STILL_WAITING) and time.monotonic() - since < STOP_SECONDS + 5


def test_a_fatal_error_does_not_wait_for_a_thread_either(quiet: Stack) -> None:
    """The class of the error is in the line, because the error itself is never reported any more."""
    change = """
import asyncio, time
from revenueos_workers import process, temporal_client
async def ends(*_):
    asyncio.get_running_loop().run_in_executor(None, time.sleep, 600)
    raise RuntimeError("MARKER text")
process.STOP_SECONDS, temporal_client._work = 1.0, ends
"""
    run = quiet.finish(start(quiet, "workflow_worker", before=change), timeout=20)
    assert (run.code, run.err, run.records[-1]["exc_type"]) == (EXIT_STILL_WAITING, "", "RuntimeError")
    assert run.records[-1]["error_code"] == "still_waiting" and "MARKER" not in run.out


def test_a_log_that_nobody_reads_does_not_hold_up_the_end(quiet: Stack) -> None:
    """The main thread waits in the middle of a line, with the lock of the log. So the last line can not be written."""
    change = """
import logging, os, signal
from revenueos_workers import process, temporal_client
async def ends(*_):
    os.kill(os.getpid(), signal.SIGTERM)
    logging.getLogger("revenueos_workers").warning("x" * 1_000_000)
process.STOP_SECONDS, temporal_client._work = 1.0, ends
"""
    process = start(quiet, "workflow_worker", before=change)  # nothing reads its stdout
    try:
        assert process.wait(timeout=15) == EXIT_STILL_WAITING
        assert process.stdout is not None and "still_waiting" not in process.stdout.read()
    finally:
        process.kill()


@pytest.mark.parametrize("command", ["agent_worker", "activity_worker", "workflow_worker", "monitor", "relay"])
def test_without_a_freeze_each_ends_soon_with_code_0(quiet: Stack, fleet: Any, command: str) -> None:
    if command == "relay":
        process, begun = quiet.start("relay"), "relay started"
    else:
        begun = "monitor started" if command == "monitor" else "worker connected"
        process = fleet(command, **({"REVENUEOS_MONITOR_DATABASE_URL": quiet.dsn("monitor")} if command == "monitor" else {}))
    assert process.stdout is not None
    while begun not in (line := process.stdout.readline()):
        assert line, "it has ended"
    time.sleep(1)
    since = time.monotonic()
    process.send_signal(signal.SIGTERM)
    run = quiet.finish(process, timeout=30)
    assert (run.code, run.err) == (0, "") and time.monotonic() - since < 10
    assert run.records[-1]["event"] == "stop" and "still_waiting" not in run.out


# A commit that was sent into the frozen server. Before the COMMIT of a transaction that holds this statement, the process says so
# and sleeps, so that the freeze is there first. ``limit`` False takes the server's own limits away (5 s for a transaction, 15 s for
# an idle one): with them the server mostly ends it at the thaw, before it reads the COMMIT; without them the COMMIT always lands.
BEFORE_THE_COMMIT = """
import sys, time
from sqlalchemy import Engine, event
seen = []
@event.listens_for(Engine, "before_cursor_execute", retval=True)
def look(conn, cursor, statement, parameters, context, executemany):
    if {words!r} in statement:
        conn.info["held"] = True
    if not {limit} and statement.startswith("SET LOCAL transaction_timeout"):
        statement = "SET LOCAL transaction_timeout = 0; SET LOCAL idle_in_transaction_session_timeout = 0"
    return statement, parameters
@event.listens_for(Engine, "commit")
def hold(conn):
    if conn.info.pop("held", False) and not seen:
        seen.append(1)
        print("{{}}", flush=True)
        time.sleep(4)
"""


@pytest.mark.parametrize("limit", [True, False], ids=["server_limit", "it_lands"])
@pytest.mark.parametrize(
    ("command", "words"),
    [("agent_worker", "INSERT INTO model_calls"), ("agent_worker", "UPDATE model_calls"), ("activity_worker", "INSERT INTO agent_runs"),
     ("activity_worker", "INSERT INTO usage_settlements")],
    ids=["claim", "answer", "reservation", "settlement"],
)  # fmt: skip
def test_a_commit_that_was_sent_before_the_end_settles_correctly(
    quiet: Stack, fleet: Any, command: str, words: str, limit: bool
) -> None:
    others = {"workflow_worker", "activity_worker", "agent_worker"} - {command}
    held = start(quiet, command, before=BEFORE_THE_COMMIT.format(words=words, limit=limit))
    try:
        for other in others:
            fleet(other)
        tenant, goal = new_goal(quiet)
        assert held.stdout is not None
        while held.stdout.readline() != "{}\n":
            assert held.poll() is None
        with frozen(quiet):
            time.sleep(5)  # the COMMIT is sent
            forced_to_end(quiet, held, f"revenueos-{command.replace('_', '-')}")
    finally:
        held.kill()
        held.wait()
    time.sleep(2)
    first = [c for c in calls(quiet, goal) if c[:2] == ("plan", 1)]
    print("after the thaw:", first)
    landed = {
        "INSERT INTO model_calls": [("plan", 1, "agent", None)], "UPDATE model_calls": [("plan", 1, "agent", "valid")],
        "INSERT INTO agent_runs": [("plan", 1, None, None)], "INSERT INTO usage_settlements": [("plan", 1, "agent", "valid")],
    }[words]  # fmt: skip
    if not limit:
        assert [c[:4] for c in first] == landed
        if words == "INSERT INTO usage_settlements":
            assert first[0][4] == "measured"
    if first and first[0][4] == "not_started":  # the claim was lost: no question, no charge. The workflow asks again after 5 minutes
        assert first == [("plan", 1, "settlement", None, "not_started")]
        assert quiet.rows("SELECT charged_minor AS n FROM usage_settlements WHERE goal_id = :g", g=goal)[0].n == 0
        assert quiet.rows("SELECT coalesce(sum(used_minor), 0) AS n FROM spend_days WHERE tenant_id = :t", t=tenant)[0].n == 0
        return
    with tenant_transaction(quiet.engines["owner"], tenant) as c:  # no wait for the 150 s of a call that nobody finishes
        c.exec_driver_sql("UPDATE model_calls SET started_at = started_at - interval '150 seconds' WHERE finished_at IS NULL")
    fleet(command)
    wait_until(lambda: "used:task:2:2:1" in operations(quiet, goal), 150)
    after = calls(quiet, goal)
    plans = [c for c in after if c[0] == "plan" and c[4] != "not_started"]
    good = ("agent", "valid", "measured")
    if plans[0][3] is None:  # the claim is there and its answer is not: paid in full, and asked again
        assert plans == [("plan", 1, "agent", None, "unknown"), ("plan", 2, *good)]
    else:
        assert [p[2:] for p in plans] == [good]  # one question only
    assert all(c[4] is not None for c in after) and [k for k in operations(quiet, goal) if k.startswith("used:plan")]
    charged = quiet.rows("SELECT sum(charged_minor) AS n FROM usage_settlements WHERE goal_id = :g", g=goal)[0].n
    counters = quiet.rows("SELECT sum(used_minor) AS n FROM spend_days WHERE tenant_id = :t", t=tenant)[0].n
    assert charged == counters  # every reservation was replaced by its own charge, once
