"""Temporal carries no authority and no content; what the S03 processes hold and connect to (S03_SECURITY_TEST_LIST.md rows S03-SEC-22,
-29 and -44 to -51).

``Stage.close`` scans every history of every test (rows 47 and 48) and ``Run`` checks every output (row 49); the tests here plant what
those checks must not find, and look at the places that they do not see.
"""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from temporalio.api.enums.v1 import EventType, TaskQueueType
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest

from revenueos_testlib import report_blocked
from security._proc import RUN_ENV, process_sockets
from security._relay import MARKER, TEMPORAL_ENV
from security._s03 import (
    ACTIVITY, CLEAN, DSN_ENV, MONITOR, READ_INTERVAL, RELAY, STRINGS, TC, USED, WORKFLOW, settle, work,
)
from security._s04_stage import AGENT, S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import IDENTITIES, decode, goal_ref, until, workflow_id
from security.test_outbound_disabled import Sink, _is_loopback

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV, *RUN_ENV)]
PROCESSES = (RELAY, WORKFLOW, ACTIVITY, MONITOR)  # the agent worker has the same tests in ``test_s04_processes.py``


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


def _reads(stage: AgentStage, goal: str) -> list[float]:
    """The times at which the workflow asked for a read."""
    return [e.event_time.seconds + e.event_time.nanos / 1e9 for e in stage.temporal.history(stage.workflow(goal))
            if e.activity_task_scheduled_event_attributes.activity_type.name == "read_goal"]


# ---------------------------------------------------------------------------
# S03-SEC-22, -29, -44: signals, queries, forged workflows
# ---------------------------------------------------------------------------
@sec(22)
def test_the_content_of_a_signal_is_not_used(stage: AgentStage) -> None:
    goal, = stage.goals_of(TA)
    stage.fleet()
    stage.wait_planned(goal)
    settle(3)  # the workflow has read what its own event caused
    with stage.no_effect():
        for value in (2147483647, 0, -1, "text"):
            before = len(_reads(stage, goal))
            stage.temporal.signal(stage.workflow(goal), value)
            until(lambda before=before: len(_reads(stage, goal)) > before, 15, "the read that a signal asks for")
            settle(2.5)
            assert len(_reads(stage, goal)) == before + 1, value
        start = time.time()
        while time.time() < start + 6:
            stage.temporal.signal(stage.workflow(goal), *[7] * 20)
        settle(2)
    times = _reads(stage, goal)
    assert all(b - a >= 0.95 for a, b in zip(times, times[1:], strict=False)), "more than one read in a second"
    assert len([t for t in times if t >= start]) >= 3
    assert stage.temporal.state(stage.workflow(goal))["status"] == "running"


@sec(22)
def test_a_suspended_tenant_with_a_passed_deadline_makes_no_loop(stage: AgentStage) -> None:
    """With the real read interval of an hour: one read for the start, whatever the deadline says. After it the workflow has
    asked for nothing but a timer of one hour, so no read can come in the ten minutes of the row (nor before the hour)."""
    stage.tenant(TC)
    goal, = stage.goals_of(TC)
    stage.set_goal(goal, deadline="-1 minute")
    stage.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TC}';")
    stage.fleet()
    until(lambda: stage.temporal.runs(stage.workflow(goal)) and _reads(stage, goal), 30, "the first read")
    settle(5)
    assert len(_reads(stage, goal)) == 1 and stage.state(goal) == ("accepted", 1)
    events = stage.temporal.history(stage.workflow(goal))
    timers = [e.timer_started_event_attributes for e in events if e.HasField("timer_started_event_attributes")]
    ended = {e.timer_fired_event_attributes.timer_id for e in events if e.HasField("timer_fired_event_attributes")}
    assert [t.start_to_fire_timeout.seconds for t in timers if t.timer_id not in ended] == [3600]
    assert EventType.Name(events[-1].event_type) == "EVENT_TYPE_TIMER_STARTED", "something is still under way"


@sec(29)
def test_queries_change_nothing_and_there_is_no_update(stage: AgentStage) -> None:
    asked, control = stage.goals_of(TA, TA)
    stage.fleet()
    until(lambda: stage.temporal.runs(stage.workflow(asked)), 30, "the workflow")
    for _ in range(100):
        state = stage.temporal.state(stage.workflow(asked))
        assert set(state) == {"status", "row_version", "steps_done", "parked"}
    stage.wait_planned(asked, control)
    assert (stage.ops(asked), stage.events(asked), stage.state(asked)) == (stage.ops(control), stage.events(control), stage.state(control))
    metadata = stage.temporal.call(lambda c: c.get_workflow_handle(stage.workflow(asked)).query("__temporal_workflow_metadata"))
    kinds = ("query_definitions", "signal_definitions", "update_definitions")
    names = [{d.name for d in getattr(metadata.definition, kind) if not d.name.startswith("__")} for kind in kinds]
    assert names == [{"state"}, {"goal_changed"}, set()], metadata.definition


@sec(44)
def test_nothing_in_temporal_carries_authority(stage: AgentStage) -> None:
    """Design section 9, from a separate client: each forged workflow ends by itself and changes nothing."""
    temporal = stage.temporal
    goal, other = stage.goals_of(TA, TB)
    stage.fleet()
    stage.wait_planned(goal, other)
    settle(3)
    with stage.no_effect():
        before = len(_reads(stage, goal))
        temporal.signal(stage.workflow(goal), 99)
        for identifier, argument, answer in (
            (f"qa/{uuid.uuid4()}", goal_ref(TA, goal), "not_this_goal"),  # another ID for a real goal
            (workflow_id(TB, goal), goal_ref(TB, goal), "goal_not_found"),  # a goal of A as B
            (workflow_id(TB, goal) + "x", goal_ref(TA, goal), "not_this_goal"),
            (workflow_id(TA, uuid.uuid4()), goal_ref(TA, goal), "not_this_goal"),  # the ID of a goal that does not exist
        ):
            temporal.start_workflow(identifier, argument)
            until(lambda i=identifier: temporal.status(i) == "COMPLETED", 30, answer)
            asked = temporal.activities(identifier)
            assert [name for name, *_ in asked] == ["read_goal"], (identifier, asked)
            snapshot = asked[0][3]
            if answer == "goal_not_found":
                assert snapshot["outcome"] == answer
            else:
                assert snapshot is None or snapshot.get("outcome") is None, asked
        settle(2)
        assert len(_reads(stage, goal)) <= before + 1
    stage.match()


# ---------------------------------------------------------------------------
# S03-SEC-45, -46: refused before any connection
# ---------------------------------------------------------------------------
@pytest.fixture
def sink():
    s = Sink()
    yield s
    s.close()


def _refused(stage: AgentStage, sink: Sink, name: str, line: str, rc: int, **extra) -> None:
    """Every string of the process and the Temporal address lead to a listener that counts connections."""
    def there(dsn: str) -> str:
        u = urlsplit(dsn)
        return urlunsplit((u.scheme, f"{u.username}:{u.password}@127.0.0.1:{sink.port}", u.path, "", ""))

    own = {DSN_ENV[s]: there(stage.dsn[s]) for s in STRINGS[name]} | {TEMPORAL_ENV: f"127.0.0.1:{sink.port}"}
    run = stage.once(name, **own | extra) if name in (RELAY, MONITOR) else stage.end(stage.start(name, **own | extra))
    assert (run.rc, run.stderr, run.of("startup")) == (rc, line + "\n", []), (name, sorted(extra), run.rc, run.stderr[-300:])
    assert sink.count == 0, f"{name}: a connection was opened before the refusal"


@sec(45)
@pytest.mark.parametrize("name", PROCESSES)
def test_only_a_loopback_temporal_and_a_local_profile(stage: AgentStage, sink: Sink, name: str) -> None:
    address = f"startup_refused:config:{TEMPORAL_ENV}"
    for value in ("10.0.0.1:7233", "[2001:db8::1]:7233", "[::1]:7233", "temporal.example:7233", "localhost:7233", "0.0.0.0:7233", "127.0.0.1",
                  "127.0.0.1:0x1c41", "127.0.0.1:70000", "127.0.0.1:7233,10.0.0.1:7233", "http://127.0.0.1:7233", " 127.0.0.1:7233", "", None):
        _refused(stage, sink, name, address, 2, **{TEMPORAL_ENV: value})
    for profile, line in ((None, "non_local_profile"), ("", "non_local_profile"), ("staging", "non_local_profile"),
                          ("production", "non_local_profile"), ("prod", "unknown_profile"), ("Test", "unknown_profile")):
        _refused(stage, sink, name, f"profile_safety_refused:{line}", 3, REVENUEOS_ENV=profile)


@sec(46)
@pytest.mark.parametrize("name", PROCESSES)
def test_every_process_holds_only_its_own_strings(stage: AgentStage, sink: Sink, name: str) -> None:
    own = {DSN_ENV[s] for s in STRINGS[name]}
    foreign = {*DSN_ENV.values(), "REVENUEOS_MIGRATION_DATABASE_URL", "REVENUEOS_INSPECTOR_DATABASE_URL", "REVENUEOS_WORKER_DATABASE_URL",
               "REVENUEOS_DATABASE_URL"} - own
    for variable in sorted(foreign):
        for value in (stage.dsn["app"], ""):
            _refused(stage, sink, name, "profile_safety_refused:other_role_url", 3, **{variable: value})
    for variable in own:
        _refused(stage, sink, name, f"startup_refused:config:{variable}", 2, **{variable: None})
        wrong = next(d for s, d in stage.dsn.items() if DSN_ENV[s] != variable)
        _refused(stage, sink, name, "profile_safety_refused:db_role", 3, **{variable: wrong})


# ---------------------------------------------------------------------------
# S03-SEC-47, -48, -49: content, names, logs
# ---------------------------------------------------------------------------
_MARKED = f"""
CREATE FUNCTION public.qa_refuse() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'refused {MARKER}' USING DETAIL = 'row {MARKER}', HINT = '{MARKER}'; END $$;
CREATE TRIGGER qa_refuse BEFORE INSERT ON goal_operations FOR EACH ROW WHEN (NEW.operation_key = '{USED[1]}') EXECUTE FUNCTION public.qa_refuse();
"""

# A copy of the worker whose first statement fails with the marker among its parameters.
_MARKED_PARAMETER = f"""
import revenueos_orchestrator.activities as a
from sqlalchemy import text
a._LIMIT_SQL = text("SELECT 1 / (length(CAST(:marker AS text)) * 0)").bindparams(marker='{MARKER}')
"""


@sec(47)
@sec(49)
def test_no_content_reaches_a_history_or_a_log(stage: AgentStage) -> None:
    """The marker is in the goal's text (every goal of a stage has it), in the error text of a statement, in the parameters of
    another one, and in the input of a workflow that fails its task. An outage of Temporal is part of the run."""
    temporal = stage.temporal
    goal, = stage.goals_of(TA)
    stage.db.sql(_MARKED)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    worker = stage.start(ACTIVITY, change=_MARKED_PARAMETER)
    until(lambda: any(n > 1 for _, n in stage.temporal.pending(stage.workflow(goal))), 30, "a second attempt")
    stage.end(worker, how="stop")
    stage.start(ACTIVITY)
    until(lambda: any(name == "use_run" and n > 1 for name, n in stage.temporal.pending(stage.workflow(goal))), 30, "the refused statement")
    settle(4)
    assert stage.ops(goal) == work()[:3], "the statement was not refused"
    with temporal.stopped("killed"):
        settle(5)
    stage.db.sql("DROP TRIGGER qa_refuse ON goal_operations;")
    stage.wait_planned(goal, timeout=90)
    causes = {(e.activity_task_started_event_attributes.last_failure.application_failure_info.type,
               e.activity_task_started_event_attributes.last_failure.message) for e in temporal.history(stage.workflow(goal))
              if e.activity_task_started_event_attributes.attempt > 1}
    assert causes == {("DataError", "activity_failed"), ("ProgrammingError", "activity_failed")}, causes

    bad = temporal.start_workflow(f"qa/{uuid.uuid4()}", {"tenant_id": MARKER, "goal_id": MARKER})
    identifier = next(i for i, r in temporal.all_runs(stage.since) if r == bad)
    failures = ("EVENT_TYPE_WORKFLOW_TASK_FAILED", "EVENT_TYPE_WORKFLOW_EXECUTION_FAILED")
    failed = until(lambda: [e for e in temporal.history(identifier) if EventType.Name(e.event_type) in failures], 30, "the failure")
    assert MARKER not in "".join(map(str, failed)) and all(MARKER not in str(decode(e.workflow_execution_started_event_attributes.input.payloads))
                                                           for e in failed), failed
    stage.own_forgery.add(identifier)  # the input itself is the test's: the scan of this one history is the assertion above
    stage.once(MONITOR)
    stage.end_all(how="stop")
    for name, run in stage.runs:
        assert run.stderr == "", f"{name}: something writes past the JSON log: {run.stderr[-300:]}"
        assert run.records, name


@sec(48)
def test_the_server_never_learns_the_name_of_this_computer(stage: AgentStage) -> None:
    """The histories are scanned after every test. Here: the pollers of the two queues, which are in no history."""
    goal, = stage.goals_of(TA)
    stage.fleet()
    stage.wait_planned(goal)

    async def pollers(client, queue: str) -> set[str]:
        out = set()
        for kind in (TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW, TaskQueueType.TASK_QUEUE_TYPE_ACTIVITY):
            answer = await client.workflow_service.describe_task_queue(DescribeTaskQueueRequest(
                namespace="default", task_queue=TaskQueue(name=queue), task_queue_type=kind))
            out |= {p.identity for p in answer.pollers}
        return out

    for queue, names in (("goal_control", {"revenueos-workflow-worker", "revenueos-activity-worker"}), ("agent_model", {"revenueos-agent-worker"})):
        assert until(lambda q=queue: stage.temporal.call(lambda c: pollers(c, q)), 30) == names < IDENTITIES


# ---------------------------------------------------------------------------
# S03-SEC-50, -51: ports and sockets
# ---------------------------------------------------------------------------
@sec(50)
def test_only_the_grpc_port_is_published(stage: AgentStage) -> None:
    """The server of these tests is the service of the profile ``workflow``. The UI (8233) is not published at all."""
    project = os.environ["REVENUEOS_FI_PROJECT"] + "-s02"
    names = subprocess.run(["docker", "ps", "--filter", f"label=com.docker.compose.project={project}", "--format", "{{.Names}} {{.Ports}}"],
                           capture_output=True, text=True, timeout=30, check=True).stdout.splitlines()
    ports = next(line.split(" ", 1)[1] for line in names if "temporal" in line)
    published = [p for p in ports.split(", ") if "->" in p]
    assert published == [f"{stage.temporal.address}->7233/tcp"], ports


@sec(51)
def test_connections_of_the_five_processes(stage: AgentStage, sink: Sink) -> None:
    """A-03: only PostgreSQL and Temporal over loopback, no listener, no UDP, with every proxy variable pointing at a counting sink."""
    if not Path("/proc/self/net/tcp").exists():
        report_blocked("/proc/<pid>/net not available on this platform (socket sampling needs Linux)")
    proxy = {k: f"http://127.0.0.1:{sink.port}" for n in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "GRPC_PROXY") for k in (n, n.lower())}
    postgres, temporal = urlsplit(stage.dsn["app"]).port, int(stage.temporal.address.split(":")[1])
    allowed = {name: {temporal} if name == WORKFLOW else {postgres, temporal} for name in (*PROCESSES, AGENT)}
    seen: dict[str, set] = {name: set() for name in allowed}
    goals = stage.goals_of(TA, TB)
    for name in allowed:
        stage.start(name, **proxy, **({READ_INTERVAL: 1000} if name == WORKFLOW else {}))
    end = time.monotonic() + 60
    while not (all(stage.planned(g) for g in goals) and all({s[4] for s in seen[n]} >= allowed[n] for n in allowed)):
        assert time.monotonic() < end, {n: sorted({s[4] for s in seen[n]}) for n in allowed}
        for name, process in stage.running:
            seen[name].update(process_sockets(process.popen.pid))
    assert sink.count == 0, f"the proxy sink received {sink.count} connection(s)"
    for name, sockets in seen.items():
        bad = [s for s in sockets if not (s[0].startswith("tcp") and _is_loopback(s[3]) and s[4] in allowed[name])]
        assert bad == [], f"{name}: a listener or another connection: {bad}"
    stage.end_all(how="stop")
    assert {run.rc for _, run in stage.runs} == {CLEAN}
