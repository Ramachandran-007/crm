"""The agent worker with a real PostgreSQL and a real Temporal dev server (S04 design, sections 4, 9 and 14). Implementer
tests, no gate evidence (D-41). What one call does is tested in packages/agents; here: what the process holds, how it stops, and
that the call works inside a real Temporal worker."""

from __future__ import annotations

import json
import socket
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from test_monitor_db import once as monitor_once
from test_worker_processes_db import command_line_is_clean, identities, new_goal, sockets, start, stop
from test_worker_processes_db import quiet as quiet  # a fixture
from workers_testkit import KILLED, LOCAL, Stack, wait_until

from revenueos_agents import MOCK_REQUEST_LOG_ENV, MOCK_SCRIPT_ENV
from revenueos_persistence import tenant_transaction

AGENT_URL = "REVENUEOS_AGENT_DATABASE_URL"
PLAN_AND_TASKS = ["plan", "task:1:1", "task:1:2", "task:2:1", "task:2:2"]


@pytest.fixture
def fleet(quiet: Stack) -> Any:
    """Starts worker processes, and ends those that are left."""
    started = []

    def begin(command: str, **overrides: str | None) -> Any:
        if command == "agent_worker":
            overrides = {AGENT_URL: quiet.dsn("agent")} | overrides
        started.append(start(quiet, command, **overrides))
        return started[-1]

    yield begin
    for process in started:
        process.kill()
        process.wait()


def calls(stack: Stack, goal: uuid.UUID) -> list[tuple[Any, ...]]:
    """(phase, run, claimed by, outcome of the call, outcome of the settlement), oldest first."""
    sql = """
        SELECT r.phase, r.run_no, c.claimed_by, c.outcome AS call, s.outcome AS settled FROM agent_runs r
          LEFT JOIN model_calls c USING (tenant_id, goal_id, phase, run_no)
          LEFT JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no)
         WHERE r.goal_id = :g ORDER BY r.created_at
    """
    return [tuple(r) for r in stack.rows(sql, g=goal)]


def open_calls(stack: Stack) -> int:
    return int(stack.rows("SELECT count(*) AS n FROM model_calls WHERE claimed_by = 'agent' AND finished_at IS NULL")[0].n)


# -- refusals to start ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["APP", "RELAY", "MONITOR", "PURGE", "MIGRATION"])
@pytest.mark.parametrize("value", ["x", ""])
def test_any_other_string_refuses_the_start(stack: Stack, role: str, value: str) -> None:
    run = stack.finish(start(stack, "agent_worker", **{AGENT_URL: stack.dsn("agent"), f"REVENUEOS_{role}_DATABASE_URL": value}))
    assert (run.code, run.err, run.records) == (3, "profile_safety_refused:other_role_url\n", [])


@pytest.mark.parametrize("command", ["workflow_worker", "activity_worker"])
def test_the_other_workers_refuse_the_string_of_the_agent(stack: Stack, command: str) -> None:
    run = stack.finish(start(stack, command, **{AGENT_URL: stack.dsn("agent")}))
    assert (run.code, run.err, run.records) == (3, "profile_safety_refused:other_role_url\n", [])


@pytest.mark.parametrize("role", ["app", "relay", "monitor", "purge", "owner"])
def test_the_string_of_another_role_refuses_the_start(stack: Stack, role: str) -> None:
    run = stack.finish(start(stack, "agent_worker", **{AGENT_URL: stack.dsn(role)}))
    assert (run.code, run.err, run.records) == (3, "profile_safety_refused:db_role\n", [])


@pytest.mark.parametrize(
    ("change", "code", "line"),
    [
        ({AGENT_URL: None}, 2, f"startup_refused:config:{AGENT_URL}"),
        ({"REVENUEOS_ENV": None}, 3, "profile_safety_refused:non_local_profile"),
        ({"REVENUEOS_ENV": "staging"}, 3, "profile_safety_refused:non_local_profile"),
        ({"REVENUEOS_TEMPORAL_ADDRESS": "[2001:db8::1]:7233"}, 2, "startup_refused:config:REVENUEOS_TEMPORAL_ADDRESS"),
        ({"REVENUEOS_FAULT_INJECT": "settle_run_slow"}, 3, "profile_safety_refused:fault_inject"),
        ({"REVENUEOS_ENV": "local", "REVENUEOS_FAULT_INJECT": "call_model_kill_after_claim"}, 3, "profile_safety_refused:fault_inject"),
    ],
    ids=lambda v: "" if isinstance(v, dict) else str(v),
)
def test_it_refuses_to_start(stack: Stack, change: dict[str, str | None], code: int, line: str) -> None:
    run = stack.finish(start(stack, "agent_worker", **({AGENT_URL: stack.dsn("agent")} | change)))
    assert (run.code, run.err, run.records) == (code, line + "\n", [])


def test_a_role_with_one_more_right_refuses_the_start(stack: Stack) -> None:
    """The check looks at the rights in the database, not at the name."""
    with stack.engines["owner"].begin() as c:
        c.exec_driver_sql("GRANT UPDATE (used_minor) ON spend_days TO revenueos_agent")
    try:
        run = stack.finish(start(stack, "agent_worker", **{AGENT_URL: stack.dsn("agent")}))
    finally:
        with stack.engines["owner"].begin() as c:
            c.exec_driver_sql("REVOKE UPDATE (used_minor) ON spend_days FROM revenueos_agent")
    assert (run.code, run.err) == (3, "profile_safety_refused:db_role\n")


def test_no_program_starts_on_a_database_without_the_rights_to_advisory_locks(quiet: Stack) -> None:
    """SR-153: newer code, older rights. Each one says what is missing before it does anything, so no effect fails half way."""
    tenant = quiet.tenant()
    goal = quiet.goal(tenant)
    event = quiet.event(tenant, goal)
    quiet.key(tenant, goal, "-1 second")
    psql = 'exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d revenueos_test -c "$1"'
    quiet.compose("exec", "-T", "postgres", "bash", "-c", psql, "_", "GRANT EXECUTE ON FUNCTION pg_advisory_lock(bigint) TO PUBLIC")
    try:
        runs = {
            "relay": quiet.relay(),
            "purge": quiet.purge(),
            "monitor": monitor_once(quiet),
            "activity worker": quiet.finish(start(quiet, "activity_worker")),
            "agent worker": quiet.finish(start(quiet, "agent_worker", **{AGENT_URL: quiet.dsn("agent")})),
        }
    finally:
        done = quiet.script(LOCAL / "s04-operator.sh", "lock-rights")
    assert done.returncode == 0, done.stderr
    for name, run in runs.items():
        assert (run.code, run.err) == (3, "profile_safety_refused:db_role\n"), name
        [line] = [r["msg"] for r in run.records if "s04-operator.sh lock-rights" in r["msg"]]
        assert "docs/runbooks/S04_LOCAL_UPGRADE.md" in line, name
    assert quiet.row(event).attempts == 0 and len(quiet.rows("SELECT id FROM goal_requests")) == 1
    assert quiet.relay().code == 0


# -- the three workers together ------------------------------------------------------------------------------------
def test_a_goal_is_planned_and_worked_on_and_nothing_private_is_shown(quiet: Stack, fleet: Any, tmp_path: Path) -> None:
    log = tmp_path / "requests.jsonl"
    processes = {c: fleet(c) for c in ("workflow_worker", "activity_worker")}
    agent = fleet("agent_worker", **{MOCK_REQUEST_LOG_ENV: str(log)})
    tenant, goal = new_goal(quiet)
    wait_until(lambda: [c[0] for c in calls(quiet, goal) if c[4]] == PLAN_AND_TASKS, 60)
    assert calls(quiet, goal) == [(phase, 1, "agent", "valid", "measured") for phase in PLAN_AND_TASKS]
    seen = sockets(agent.pid)
    assert seen and all(state != "0A" for _, _, state in seen), "a listener"
    own = {quiet.port, int(quiet.temporal_address.split(":")[1])}
    assert all(address == "127.0.0.1" and port in own for address, port, _ in seen), seen
    assert command_line_is_clean(agent.pid, quiet)
    for process in (*processes.values(), agent):
        run = stop(quiet, process)
        assert (run.code, run.err) == (0, "")
        assert not any(word in run.out for word in ("MARKER", "Synthetic State", "electronics", socket.gethostname()))
    assert "MARKER" in log.read_text()  # so the marker was in the requests, and its absence elsewhere says something
    events = quiet.history(tenant, goal)
    said = "".join(str(e) for e in events)
    assert "MARKER intent" not in said and "Synthetic State" not in said and socket.gethostname() not in said and "/home/" not in said
    assert identities(events) <= {f"revenueos-{p}-worker" for p in ("workflow", "activity", "agent")}
    queues = {}
    for e in events:
        if e.HasField("activity_task_scheduled_event_attributes"):
            a = e.activity_task_scheduled_event_attributes
            queues.setdefault(a.task_queue.name, set()).add(a.activity_type.name)
    assert queues["agent_model"] == {"call_model"} and "call_model" not in set().union(*(v for k, v in queues.items() if k != "agent_model"))


def test_each_start_needs_a_new_file_for_the_requests(quiet: Stack, fleet: Any, tmp_path: Path) -> None:
    log = {MOCK_REQUEST_LOG_ENV: str(tmp_path / "requests.jsonl")}
    first = fleet("agent_worker", **log)
    wait_until(lambda: (tmp_path / "requests.jsonl").exists())
    run = quiet.finish(fleet("agent_worker", **log))
    assert (run.code, run.err) == (2, f"startup_refused:config:{MOCK_REQUEST_LOG_ENV}\n")
    assert first.poll() is None


# -- stop, kill and trouble --------------------------------------------------------------------------------------------
def test_a_stop_during_a_call_is_stored_as_stopped(quiet: Stack, fleet: Any) -> None:
    """The gap that packages/agents could not close: an orderly stop of a real worker. The next process does the next run."""
    fleet("workflow_worker"), fleet("activity_worker")
    agent = fleet("agent_worker", **{MOCK_SCRIPT_ENV: "hang"})
    _, goal = new_goal(quiet)
    wait_until(lambda: open_calls(quiet) == 1, 40)
    since = time.monotonic()
    run = stop(quiet, agent)
    took = time.monotonic() - since
    assert (run.code, run.err) == (0, "") and took < 12, took
    assert calls(quiet, goal)[0][:4] == ("plan", 1, "agent", "stopped")
    assert [r["outcome"] for r in run.of("call_model")] == ["stopped"]
    assert run.records[-1]["event"] == "stop"
    fleet("agent_worker")
    wait_until(lambda: ("plan", 2, "agent", "valid", "measured") in calls(quiet, goal), 60)
    assert calls(quiet, goal)[0] == ("plan", 1, "agent", "stopped", "stopped")


def test_a_kill_during_a_call_costs_the_estimate_and_the_goal_goes_on(quiet: Stack, fleet: Any) -> None:
    fleet("workflow_worker"), fleet("activity_worker")
    tenant, goal = new_goal(quiet)
    killed = quiet.finish(fleet("agent_worker", REVENUEOS_FAULT_INJECT="call_model_kill_after_claim"))
    assert killed.code == KILLED and calls(quiet, goal)[0][:4] == ("plan", 1, "agent", None)
    # The money is recorded 150 s after the claim (SR-134). The stored time is moved, so that the test does not wait for it.
    with tenant_transaction(quiet.engines["owner"], tenant) as c:
        c.exec_driver_sql("UPDATE model_calls SET started_at = started_at - interval '150 seconds'")
    fleet("agent_worker")
    wait_until(lambda: ("plan", 2, "agent", "valid", "measured") in calls(quiet, goal), 90)
    assert calls(quiet, goal)[0] == ("plan", 1, "agent", None, "unknown")


def test_the_errors_of_a_call_reach_neither_the_log_nor_the_history(quiet: Stack, fleet: Any) -> None:
    """The error of the mock repeats the whole request, like that of a real provider."""
    fleet("workflow_worker"), fleet("activity_worker")
    agent = fleet("agent_worker", **{MOCK_SCRIPT_ENV: "error_500"})
    tenant, goal = new_goal(quiet)
    wait_until(lambda: bool(calls(quiet, goal)) and calls(quiet, goal)[0][4] is not None, 60)
    run = stop(quiet, agent)
    first = run.of("call_model")[0]
    assert (first["outcome"], first["reason_code"], first["level"]) == ("invalid", "model_error", "WARNING")
    assert run.err == "" and not any(word in run.out for word in ("MARKER", "500 internal", "MockProviderError", "Traceback"))
    said = "".join(str(e) for e in quiet.history(tenant, goal))
    assert not any(word in said for word in ("MARKER intent", "500 internal", "MockProviderError"))


def test_four_calls_at_once_and_at_most_five_connections(quiet: Stack, fleet: Any) -> None:
    fleet("workflow_worker"), fleet("activity_worker")
    agent = fleet("agent_worker", **{MOCK_SCRIPT_ENV: "slow/plan"})
    goals = [new_goal(quiet)[1] for _ in range(6)]
    sql = "SELECT count(*) AS n FROM pg_stat_activity WHERE application_name = 'revenueos-agent-worker'"
    most_calls = most = 0
    end = time.monotonic() + 90
    while not all(any(c[0] == "plan" and c[4] == "measured" for c in calls(quiet, g)) for g in goals):
        assert time.monotonic() < end and agent.poll() is None
        most_calls, most = max(most_calls, open_calls(quiet)), max(most, quiet.rows(sql)[0].n)
    assert most_calls == 4 and 1 <= most <= 5, (most_calls, most)
    run = stop(quiet, agent)
    assert (run.code, run.err) == (0, "") and json.dumps(run.records).count("sqlstate") == 0
