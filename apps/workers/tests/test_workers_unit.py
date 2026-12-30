"""No database: settings, startup refusals, log format and the limits of the source itself."""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from importlib.metadata import version
from typing import Any

import pytest
from temporalio.service import RPCError, RPCStatusCode
from workers_testkit import REPO, SRC, clean_env

from revenueos_contracts import EventEnvelopeV1
from revenueos_contracts.workflow import GoalRef
from revenueos_workers import config, consumer
from revenueos_workers.config import ConfigError, RelaySettings, WorkflowTimers
from revenueos_workers.jsonlog import JsonFormatter
from revenueos_workers.dispatcher import DispatcherUnavailable
from revenueos_workers.process import StopFlag
from revenueos_workers.relay import Relay
from revenueos_workers.safety import SafetyError, check_consumers, check_environment
from revenueos_workers.temporal_client import away_at_first_check

PKG = SRC / "revenueos_workers"
NOWHERE = "127.0.0.1:1/revenueos_test"  # nothing listens there: a refusal must come before a connection


def dsn(user: str) -> str:
    return f"postgresql://{user}:example-not-a-secret@{NOWHERE}"


RELAY = {
    "REVENUEOS_ENV": "test",
    "REVENUEOS_RELAY_DATABASE_URL": dsn("revenueos_relay"),
    "REVENUEOS_APP_DATABASE_URL": dsn("revenueos_app"),
    "REVENUEOS_TEMPORAL_ADDRESS": "127.0.0.1:1",
}
PURGE = {"REVENUEOS_ENV": "test", "REVENUEOS_PURGE_DATABASE_URL": dsn("revenueos_purge")}


def run(command: str, env: dict[str, str | None], *args: str) -> tuple[int, str]:
    base = RELAY if command == "relay" else PURGE
    merged = clean_env() | {"PYTHONPATH": str(SRC), "REVENUEOS_DB_STARTUP_WAIT_S": "0"}
    merged |= {k: v for k, v in (base | env).items() if v is not None}
    code = f"from revenueos_workers.cli import {command}_main; raise SystemExit({command}_main())"
    r = subprocess.run([sys.executable, "-c", code, *args], env=merged, capture_output=True, text=True, timeout=60)
    assert r.stdout == ""
    assert r.stderr.count("\n") == 1
    return r.returncode, r.stderr.strip()


ADDRESS = "REVENUEOS_TEMPORAL_ADDRESS"
WITH_TEMPORAL = [config.RELAY, config.WORKFLOW_WORKER, config.ACTIVITY_WORKER, config.AGENT_WORKER, config.MONITOR]
EVERY_DSN = {f"REVENUEOS_{n}_DATABASE_URL" for n in ("APP", "RELAY", "PURGE", "MONITOR", "AGENT", "MIGRATION", "INSPECTOR", "NEW")}


def by_name(process: config.Process) -> str:
    return process.name


@pytest.mark.parametrize(
    "value",
    ["", "57233", ":57233", "127.0.0.1", "127.0.0.1:", "127.0.0.1:0", "127.0.0.1:065", "127.0.0.1:65536", "127.0.0.1:57233 ",
     "127.0.0.1:57233\n", "http://127.0.0.1:57233", "127.0.0.1:57233/x", "127.0.0.1:1,10.0.0.1:1", "user@127.0.0.1:57233",
     "localhost:57233", "0.0.0.0:57233", "127.0.0.2:57233", "10.0.0.1:57233", "[::1]:57233", "[2001:db8::1]:57233",
     "temporal.example:7233", "127.0.0.1.example:7233", "127.1:7233", "127.0.0.1:١٢"],
)  # fmt: skip
def test_sec45_only_127_0_0_1_with_a_port(value: str) -> None:
    for process in WITH_TEMPORAL:
        for profile in ("local", "test"):
            with pytest.raises(ConfigError) as caught:
                check_environment({"REVENUEOS_ENV": profile, ADDRESS: value}, process)
            assert caught.value.var == ADDRESS and (not value or value not in str(caught.value))
    if "\0" not in value:
        assert run("relay", {ADDRESS: value}) == (2, f"startup_refused:config:{ADDRESS}")


@pytest.mark.parametrize("process", WITH_TEMPORAL, ids=by_name)
def test_sec45_a_missing_address_and_other_profiles_refuse(process: config.Process) -> None:
    with pytest.raises(ConfigError):
        check_environment({"REVENUEOS_ENV": "test"}, process)
    for profile in (None, "", "staging", "pilot", "production", "prod", "Local"):
        env = {ADDRESS: "127.0.0.1:57233"} | ({} if profile is None else {"REVENUEOS_ENV": profile})
        with pytest.raises(SafetyError) as caught:
            check_environment(env, process)
        assert caught.value.check in ("non_local_profile", "unknown_profile")
    assert check_environment({"REVENUEOS_ENV": "local", ADDRESS: "127.0.0.1:57233"}, process) == "local"


@pytest.mark.parametrize("process", [*WITH_TEMPORAL, config.PURGE], ids=by_name)
def test_sec46_each_process_holds_only_its_own_strings(process: config.Process) -> None:
    base = {"REVENUEOS_ENV": "test", ADDRESS: "127.0.0.1:57233"}
    assert check_environment(base | dict.fromkeys(process.dsns, "x"), process) == "test"
    others = EVERY_DSN - set(process.dsns)
    assert len(others) == len(EVERY_DSN) - len(process.dsns)
    for var in others:
        for value in ("", dsn("revenueos_app")):
            with pytest.raises(SafetyError, match="^other_role_url$"):
                check_environment(base | {var: value}, process)


@pytest.mark.parametrize("process", [*WITH_TEMPORAL, config.PURGE], ids=by_name)
def test_test_only_settings_are_refused_outside_the_test_profile(process: config.Process) -> None:
    for var in config.TEST_ONLY_ENV:
        with pytest.raises(SafetyError, match="^fault_inject$"):
            check_environment({"REVENUEOS_ENV": "local", ADDRESS: "127.0.0.1:57233", var: "100"}, process)
    every = {p for other in (*WITH_TEMPORAL, config.PURGE) for p in other.fault_points}
    for point in every:
        env = {"REVENUEOS_ENV": "test", ADDRESS: "127.0.0.1:57233", "REVENUEOS_FAULT_INJECT": point}
        if point in process.fault_points:
            assert check_environment(env, process) == "test"
        else:
            with pytest.raises(SafetyError, match="^fault_inject$"):
                check_environment(env, process)


def test_a_test_time_can_only_shorten() -> None:
    read, park = "REVENUEOS_WORKFLOW_TEST_READ_INTERVAL_MS", "REVENUEOS_WORKFLOW_TEST_PARK_MS"
    assert WorkflowTimers.from_env({}) == WorkflowTimers(3_600_000, 300_000)
    assert WorkflowTimers.from_env({read: "2000", park: "10"}) == WorkflowTimers(2000, 10)
    for env in ({read: ""}, {read: "9"}, {read: "3600001"}, {park: "300001"}, {park: "-1"}, {park: "1.5"}):
        with pytest.raises(ConfigError):
            WorkflowTimers.from_env(env)


OTHER_FOR_RELAY = ["MIGRATION_DATABASE_URL", "PURGE_DATABASE_URL", "INSPECTOR_DATABASE_URL", "MONITOR_DATABASE_URL",
                   "NEW_DATABASE_URL"]  # fmt: skip
OTHER_FOR_PURGE = ["MIGRATION_DATABASE_URL", "RELAY_DATABASE_URL", "APP_DATABASE_URL", "INSPECTOR_DATABASE_URL"]


@pytest.mark.parametrize("value", ["", dsn("revenueos_owner")])
@pytest.mark.parametrize(
    ("command", "var"), [("relay", v) for v in OTHER_FOR_RELAY] + [("purge", v) for v in OTHER_FOR_PURGE]
)
def test_n52_refuses_the_string_of_another_role(command: str, var: str, value: str) -> None:
    assert run(command, {"REVENUEOS_" + var: value}) == (3, "profile_safety_refused:other_role_url")


@pytest.mark.parametrize(
    ("command", "var"), [("relay", "RELAY_DATABASE_URL"), ("relay", "APP_DATABASE_URL"), ("purge", "PURGE_DATABASE_URL")]
)
def test_n52_refuses_without_its_own_string(command: str, var: str) -> None:
    assert run(command, {"REVENUEOS_" + var: None}) == (2, f"startup_refused:config:REVENUEOS_{var}")


@pytest.mark.parametrize(
    ("command", "var", "user"),
    [
        ("relay", "RELAY_DATABASE_URL", "revenueos_app"),
        ("relay", "RELAY_DATABASE_URL", "postgres"),
        ("relay", "APP_DATABASE_URL", "revenueos_relay"),
        ("relay", "APP_DATABASE_URL", "revenueos_owner"),
        ("purge", "PURGE_DATABASE_URL", "revenueos_app"),
        ("purge", "PURGE_DATABASE_URL", "revenueos_owner"),
    ],
)
def test_n53_refuses_a_string_with_the_wrong_user(command: str, var: str, user: str) -> None:
    assert run(command, {"REVENUEOS_" + var: dsn(user)}) == (3, "profile_safety_refused:db_role")


@pytest.mark.parametrize(
    ("command", "env", "expected"),
    [
        ("relay", {"REVENUEOS_ENV": None}, (3, "non_local_profile")),
        ("relay", {"REVENUEOS_ENV": "staging"}, (3, "non_local_profile")),
        ("relay", {"REVENUEOS_ENV": "Test"}, (3, "unknown_profile")),
        ("purge", {"REVENUEOS_ENV": "dev"}, (3, "unknown_profile")),
        ("relay", {"REVENUEOS_ENV": "local", "REVENUEOS_FAULT_INJECT": ""}, (3, "fault_inject")),
        ("relay", {"REVENUEOS_ENV": "local", "REVENUEOS_RELAY_TEST_LEASE_MS": "20"}, (3, "fault_inject")),
        ("purge", {"REVENUEOS_ENV": None, "REVENUEOS_FAULT_INJECT": "purge_kill"}, (3, "fault_inject")),
        ("relay", {"REVENUEOS_FAULT_INJECT": "purge_kill"}, (3, "fault_inject")),
        ("purge", {"REVENUEOS_FAULT_INJECT": "relay_kill_after_ack"}, (3, "fault_inject")),
        ("relay", {"REVENUEOS_FAULT_EVENT_ID": "x"}, (3, "fault_inject")),
    ],
)
def test_n54_refuses_profiles_and_test_variables(command: str, env: Any, expected: tuple[int, str]) -> None:
    assert run(command, env) == (expected[0], "profile_safety_refused:" + expected[1])


@pytest.mark.parametrize("command", ["relay", "purge"])
def test_usage_and_no_database(command: str) -> None:
    assert run(command, {}, "--all") == (2, "startup_refused:usage")
    assert run(command, {}) == (7, "startup_refused:db_unavailable")


@pytest.mark.parametrize(
    ("env", "var"),
    [
        ({"REVENUEOS_RELAY_LEASE_S": "59"}, "REVENUEOS_RELAY_LEASE_S"),  # 5 x 10 s + 10 s
        ({"REVENUEOS_RELAY_LEASE_S": "301"}, "REVENUEOS_RELAY_LEASE_S"),
        ({"REVENUEOS_RELAY_BATCH": "6"}, "REVENUEOS_RELAY_LEASE_S"),
        ({"REVENUEOS_RELAY_BATCH": "0"}, "REVENUEOS_RELAY_BATCH"),
        ({"REVENUEOS_RELAY_BATCH": "30", "REVENUEOS_RELAY_LEASE_S": "300"}, "REVENUEOS_RELAY_BATCH"),  # SR-94
        ({"REVENUEOS_RELAY_DISPATCH_TIMEOUT_S": "60"}, "REVENUEOS_RELAY_BATCH"),
        ({"REVENUEOS_RELAY_PER_TENANT": "6"}, "REVENUEOS_RELAY_PER_TENANT"),
        ({"REVENUEOS_RELAY_BACKOFF_CAP_S": "301"}, "REVENUEOS_RELAY_BACKOFF_CAP_S"),
        ({"REVENUEOS_RELAY_MAX_ATTEMPTS": "-1"}, "REVENUEOS_RELAY_MAX_ATTEMPTS"),
        ({"REVENUEOS_RELAY_MAX_ATTEMPTS": "7"}, "REVENUEOS_RELAY_MAX_ATTEMPTS"),  # a refusal keeps up to 4 + 1
        ({"REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS": "300001"}, "REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS"),
        ({"REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS": ""}, "REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS"),
        ({"REVENUEOS_RELAY_MAX_ATTEMPTS": "11"}, "REVENUEOS_HELD_EVENT_LIMIT_SECONDS"),  # 11 x 360 s > 1 h
        ({"REVENUEOS_HELD_EVENT_LIMIT_SECONDS": "2879"}, "REVENUEOS_HELD_EVENT_LIMIT_SECONDS"),  # 8 x 360 s
        ({"REVENUEOS_HELD_EVENT_LIMIT_SECONDS": "3601"}, "REVENUEOS_HELD_EVENT_LIMIT_SECONDS"),
        ({"REVENUEOS_RELAY_TEST_LEASE_MS": "9"}, "REVENUEOS_RELAY_TEST_LEASE_MS"),
        ({"REVENUEOS_RELAY_TEST_LEASE_MS": ""}, "REVENUEOS_RELAY_TEST_LEASE_MS"),
    ],
)
def test_n54_refuses_settings(env: dict[str, str], var: str) -> None:
    with pytest.raises(ConfigError) as caught:
        RelaySettings.from_env(env)
    assert caught.value.var == var


def test_the_largest_batch_with_the_largest_lease() -> None:
    # Eight attempts fit into the reviewed hour only with a shorter longest wait: 8 x (300 + 150) s.
    env = {"REVENUEOS_RELAY_BATCH": "29", "REVENUEOS_RELAY_LEASE_S": "300", "REVENUEOS_RELAY_BACKOFF_CAP_S": "150"}
    assert RelaySettings.from_env(env).batch == 29


def test_a_refused_setting_stops_the_process() -> None:
    assert run("relay", {"REVENUEOS_RELAY_MAX_ATTEMPTS": "11"}) == (
        2,
        "startup_refused:config:REVENUEOS_HELD_EVENT_LIMIT_SECONDS",
    )


def test_defaults_and_backoff() -> None:
    s = RelaySettings.from_env({})
    assert s == RelaySettings()
    assert (s.batch, s.per_tenant, s.lease_ms, s.max_attempts) == (5, 3, 60_000, 8)
    assert [s.backoff_seconds(n) for n in range(1, 11)] == [1, 2, 4, 8, 16, 32, 64, 128, 256, 300]
    assert s.backoff_seconds(10_000) == 300
    assert [s.refusal_wait(n) for n in range(1, 7)] == [1000, 2000, 4000, 300_000, 300_000, 300_000]
    short = RelaySettings.from_env({"REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS": "50"})
    assert [short.refusal_wait(n) for n in (3, 4, 5)] == [4000, 50, 50]


@pytest.mark.parametrize("names", [[], ["other"], ["delivery_probe"], ["workflow_starter", "delivery_probe"],
                                   ["workflow_starter", "other"], ["workflow_starter"] * 2])  # fmt: skip
def test_n3_16_exactly_the_one_live_consumer(names: list[str]) -> None:
    check_consumers(["workflow_starter"])
    with pytest.raises(SafetyError):
        check_consumers(names)


def test_n61_the_formatter_drops_everything_not_listed() -> None:
    def line(name: str, **extra: Any) -> dict[str, Any]:
        try:
            raise ValueError("MARKER")
        except ValueError:
            record = logging.LogRecord(name, logging.ERROR, "f", 1, "text %s", ("MARKER",), sys.exc_info())
        record.__dict__ |= extra
        text = JsonFormatter().format(record)
        assert "MARKER" not in text
        parsed: dict[str, Any] = json.loads(text)
        return parsed

    own = line("revenueos_workers.relay", event="delivery", payload="MARKER", actor_id="MARKER", dsn="MARKER")
    assert set(own) == {"ts", "level", "logger", "msg", "event", "exc_type"}
    assert line("sqlalchemy.pool", event="MARKER")["msg"] == "library message withheld"


def _tree(name: str) -> ast.Module:
    return ast.parse((PKG / name).read_text())


def test_n63_the_relay_part_names_no_content_and_no_author() -> None:
    """Text constants and names, not comments: what the relay could send to the database."""
    words = re.compile(r"payload|event_type|event_version|actor|causation|correlation|trace_id|domain_events|SELECT \*")
    for name in ("queue.py", "relay.py", "purge.py"):
        tree = _tree(name)
        docs = {ast.get_docstring(n, clean=False) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value not in docs:
                assert not words.search(node.value), f"{name}:{node.lineno}"
            if isinstance(node, (ast.Name, ast.Attribute)):
                assert not words.search(node.id if isinstance(node, ast.Name) else node.attr), f"{name}:{node.lineno}"


def test_n63_no_network_model_or_api_import() -> None:
    general = {"__future__", "contextlib", "functools", "re", "json", "logging", "os", "sys", "signal", "time", "uuid", "datetime", "types", "typing",
               "collections", "dataclasses", "sqlalchemy", "revenueos_contracts", "revenueos_persistence"}  # fmt: skip
    # S03: Temporal only, and only in the modules that talk to it.
    temporal = {
        "temporal_client.py": {"temporalio", "asyncio", "revenueos_orchestrator"},
        "consumer.py": {"temporalio", "asyncio"},
        "monitor.py": {"temporalio", "asyncio"},
        "workflow_worker.py": {"temporalio", "revenueos_orchestrator"},
        "activity_worker.py": {"temporalio", "revenueos_orchestrator", "concurrent"},
        # S04: the agent package (with the mock, D-62) in the agent worker, and the release where it is checked.
        "agent_worker.py": {"temporalio", "revenueos_orchestrator", "revenueos_agents"},
        "release.py": {"revenueos_agents", "revenueos_policy"},
        "process.py": {"threading"},  # SR-149: the end of a process whose main thread waits for a frozen server
    }
    for path in PKG.glob("*.py"):
        allowed = general | temporal.get(path.name, set())
        for node in ast.walk(_tree(path.name)):
            if isinstance(node, ast.Import):
                assert {a.name.split(".")[0] for a in node.names} <= allowed, path.name
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                assert (node.module or "").split(".")[0] in allowed, path.name


def test_the_fault_module_is_not_loaded_without_a_fault() -> None:
    code = (
        "import sys; from revenueos_workers.cli import relay_main; relay_main(['--once']);"
        "raise SystemExit('revenueos_workers.fault_inject' in sys.modules)"
    )
    env = clean_env() | RELAY | {"PYTHONPATH": str(SRC), "REVENUEOS_DB_STARTUP_WAIT_S": "0"}
    assert subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=60).returncode == 0
    assert "REVENUEOS_FAULT_INJECT" not in os.environ


# -- S03: sorting of the errors of part B (design 2.4, N3-25) ------------------------------------------
EVENT = EventEnvelopeV1.model_validate(json.loads((REPO / "docs/contracts/examples/event.goal_created.json").read_text()))
AWAY = {"UNAVAILABLE", "DEADLINE_EXCEEDED", "CANCELLED", "RESOURCE_EXHAUSTED"}


class FakeClient:
    """Only the answer is fake: a real server cannot be made to give each status."""

    def __init__(self, answer: BaseException | None, seconds: float = 0) -> None:
        self.answer, self.seconds, self.calls = answer, seconds, []

    async def start_workflow(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append((args, kwargs))
        await asyncio.sleep(self.seconds)
        if self.answer is not None:
            raise self.answer


@pytest.fixture
def starter() -> Iterator[Callable[[FakeClient | None], consumer.WorkflowStarter]]:
    made: list[consumer.WorkflowStarter] = []

    def make(client: FakeClient | None) -> consumer.WorkflowStarter:
        made.append(consumer.WorkflowStarter("127.0.0.1:1"))
        made[-1]._client = client  # type: ignore[assignment]
        return made[-1]

    yield make
    for s in made:
        s.close()


@pytest.mark.parametrize("status", [s for s in RPCStatusCode if s.name != "OK"], ids=lambda s: s.name)
def test_n3_25_each_status_is_an_outage_a_refusal_or_success(status: RPCStatusCode, starter: Any) -> None:
    client = FakeClient(RPCError("MARKER", status, b""))
    s = starter(client)
    if status.name == "ALREADY_EXISTS":
        s.tell(EVENT, 1)
        assert s._client is client
        return
    kind = consumer.ServiceUnavailable if status.name in AWAY else consumer.Refused
    with pytest.raises(kind) as caught:
        s.tell(EVENT, 1)
    assert (str(caught.value), caught.value.exc_type) == (f"temporal_{status.name.lower()}", "RPCError")
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert (s._client is None) is (status.name in AWAY)


@pytest.mark.parametrize(("status", "text", "away"), [("UNKNOWN", "transport error", True), ("UNKNOWN", "a transport error", False),
                                                      ("INTERNAL", "transport error", False)])  # fmt: skip
def test_n3_25_only_the_exact_text_of_a_cut_connection_is_an_outage(status: str, text: str, away: bool, starter: Any) -> None:
    with pytest.raises(consumer.ServiceUnavailable if away else consumer.Refused):
        starter(FakeClient(RPCError(text, RPCStatusCode[status], b""))).tell(EVENT, 1)


def test_n3_25_a_hang_ends_at_the_limit_and_a_closed_port_is_an_outage(starter: Any) -> None:
    started = time.monotonic()
    with pytest.raises(consumer.ServiceUnavailable, match="^temporal_timeout$"):
        starter(FakeClient(None, 30)).tell(EVENT, 0.3)
    assert 0.3 <= time.monotonic() - started < 0.8
    with pytest.raises(consumer.ServiceUnavailable, match="^temporal_(not_connected|timeout)$"):
        starter(None).tell(EVENT, 1)


def test_sec47_the_start_call_holds_ids_and_the_version_only(starter: Any) -> None:
    client = FakeClient(None)
    starter(client).tell(EVENT, 1)
    ((args, kwargs),) = client.calls
    assert args == ("GoalWorkflow", GoalRef(tenant_id=EVENT.tenant_id, goal_id=EVENT.aggregate_id))
    assert set(kwargs) == {"id", "task_queue", "id_reuse_policy", "start_signal", "start_signal_args", "rpc_timeout"}
    assert kwargs["id"] == f"goal/{EVENT.tenant_id}/{EVENT.aggregate_id}"
    assert (kwargs["task_queue"], kwargs["start_signal"], kwargs["start_signal_args"]) == ("goal_control", "goal_changed", [1])
    assert kwargs["id_reuse_policy"].name == "REJECT_DUPLICATE"


# -- S03: Temporal goes away while a worker starts ------------------------------------------------------
CHECK = "Worker validation failed: Namespace default was not found or otherwise could not be described: "


@pytest.mark.parametrize(
    ("text", "away"),
    [
        # the first two as seen with temporalio 1.38.0 and a server that was frozen, or killed, at that moment
        (CHECK + 'Status { code: Cancelled, message: "Timeout expired", source: None }', True),
        (CHECK + 'Status { code: Unavailable, message: "tcp connect error", source: None }', True),
        (CHECK + 'Status { code: DeadlineExceeded, message: "", source: None }', True),
        (CHECK + 'Status { code: ResourceExhausted, message: "", source: None }', True),
        (CHECK + 'Status { code: Unknown, message: "transport error", source: None }', True),
        (CHECK + 'Status { code: Unknown, message: "other", source: None }', False),
        (CHECK + 'Status { code: NotFound, message: "Namespace default is not found.", source: None }', False),
        (CHECK + 'Status { code: PermissionDenied, message: "", source: None }', False),
        ('Poll failure: Status { code: Unavailable, message: "tcp connect error", source: None }', False),
        ("Already started", False),
    ],
)
def test_only_an_outage_at_the_first_check_of_a_worker_is_waited_out(text: str, away: bool) -> None:
    assert away_at_first_check(RuntimeError(text)) is away


def test_the_texts_of_the_first_check_were_seen_with_this_sdk() -> None:
    """``away_at_first_check`` reads the SDK's text. With another version: freeze and kill a server while a worker starts
    (test_w9_an_outage_while_a_worker_starts), compare the texts above, then change the number."""
    assert version("temporalio") == "1.38.0"


# -- S03: the pause while a service is away (SR-103) ---------------------------------------------------
def test_sr103_the_pause_doubles_to_60_seconds_and_a_delivery_resets_it() -> None:
    class Stop(StopFlag):
        slept: list[float] = []

        def sleep(self, seconds: float) -> None:
            self.slept.append(seconds)
            if len(self.slept) == 14:
                self.set()

    class Broken(Relay):
        round = 0

        def _reconcile(self) -> None:
            pass

        def _drain(self) -> None:
            self.round += 1
            if self.round == 9:
                self._delivered += 1  # something was delivered, then the service went away again
            if self.round == 12:
                return  # a clean round
            raise [DispatcherUnavailable(), consumer.ServiceUnavailable("temporal_timeout")][self.round % 2]

    stop = Stop()
    Broken(None, None, RelaySettings(), stop=stop).run_forever()  # type: ignore[arg-type]
    assert stop.slept == [1, 2, 4, 8, 16, 32, 60, 60, 1, 2, 4, 1.0, 1, 2]


def test_the_hold_fault_stops_one_attempt_of_each_goal(monkeypatch: pytest.MonkeyPatch) -> None:
    from revenueos_workers import fault_inject

    slept: list[float] = []
    monkeypatch.setattr(fault_inject.time, "sleep", slept.append)
    point = "synthetic_step_hold_before_transaction"
    faults = fault_inject.build_faults({"REVENUEOS_ENV": "test", "REVENUEOS_FAULT_INJECT": point})
    one, two = EVENT.aggregate_id, EVENT.tenant_id
    for goal in (one, one, two, one):
        faults.at(point, goal)
    faults.at("synthetic_step_kill_before_transaction", one)
    assert slept == [12, 12]
