"""No database: what the workers of S04 refuse at the start, how the agent worker is built, and what a log line may hold."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from workers_testkit import SRC, clean_env

import revenueos_agents
import revenueos_policy
from revenueos_orchestrator.activities import FAULT_POINTS
from revenueos_orchestrator.failures import FixedErrorInterceptor
from revenueos_workers import agent_worker, config, fault_inject
from revenueos_workers.config import ConfigError, Process
from revenueos_workers.jsonlog import JsonFormatter
from revenueos_workers.safety import SafetyError, check_environment, spend_window_tz

NOWHERE = "127.0.0.1:1/revenueos_test"  # nothing listens there: a refusal must come before a connection
VALUE = "example-canary-value"
EVERY = [config.RELAY, config.WORKFLOW_WORKER, config.ACTIVITY_WORKER, config.AGENT_WORKER, config.MONITOR, config.PURGE]
S04 = ("workflow_worker", "activity_worker", "agent_worker")
SCRIPT, REQUEST_LOG = revenueos_agents.MOCK_SCRIPT_ENV, revenueos_agents.MOCK_REQUEST_LOG_ENV


def dsn(role: str) -> str:
    return f"postgresql://{role}:example-not-a-secret@{NOWHERE}"


def run(command: str, *, path: Path | None = None, **change: str | None) -> tuple[int, str, str]:
    """(exit code, line on stderr, stdout) of the real command. ``path``: a folder that comes first for imports."""
    env: dict[str, str | None] = {
        "REVENUEOS_ENV": "test",
        "REVENUEOS_DB_STARTUP_WAIT_S": "0",
        "REVENUEOS_TEMPORAL_ADDRESS": "127.0.0.1:1",
        "PYTHONPATH": f"{path}:{SRC}" if path else str(SRC),
    }
    if command == "activity_worker":
        env["REVENUEOS_APP_DATABASE_URL"] = dsn("revenueos_app")
    if command == "agent_worker":
        env["REVENUEOS_AGENT_DATABASE_URL"] = dsn("revenueos_agent")
    code = f"from revenueos_workers.commands import {command}; raise SystemExit({command}())"
    merged = clean_env() | {k: v for k, v in (env | change).items() if v is not None}
    r = subprocess.run([sys.executable, "-c", code], env=merged, capture_output=True, text=True, timeout=60)
    assert VALUE not in r.stdout + r.stderr
    assert r.stderr.count("\n") == 1, r.stderr[-600:]
    return r.returncode, r.stderr.strip(), r.stdout


# -- no AI provider (D-62) -----------------------------------------------------------------------------
PROVIDER = ["ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT", "GEMINI_API_KEY", "MISTRAL_API_KEY",
            "GOOGLE_API_KEY", "HF_TOKEN", "openai_api_key", "REVENUEOS_MODEL_ADAPTER", "REVENUEOS_MODEL_URL", "REVENUEOS_MODEL_"]  # fmt: skip


@pytest.mark.parametrize("process", EVERY, ids=lambda p: p.name)
def test_a_provider_setting_stops_every_process_in_every_profile(process: Process) -> None:
    for profile in ("local", "test"):
        env = {"REVENUEOS_ENV": profile, "REVENUEOS_TEMPORAL_ADDRESS": "127.0.0.1:1"}
        assert check_environment(env | {"HTTPS_PROXY": "x", "MODEL": "x", "MYOPENAI_KEY": "x"}, process) == profile
        for name in PROVIDER:
            for value in (VALUE, ""):
                with pytest.raises(ConfigError) as caught:
                    check_environment(env | {name: value}, process)
                assert caught.value.var == name and VALUE not in str(caught.value)


@pytest.mark.parametrize("command", S04)
def test_the_line_names_the_provider_setting_and_not_its_value(command: str) -> None:
    assert run(command, OPENAI_API_KEY=VALUE) == (2, "startup_refused:config:OPENAI_API_KEY", "")


# -- the settings of the mock -----------------------------------------------------------------------------
@pytest.mark.parametrize("name", [SCRIPT, REQUEST_LOG])
def test_the_mock_can_be_changed_only_in_the_profile_test(name: str, tmp_path: Path) -> None:
    for value in ("default" if name == SCRIPT else str(tmp_path / "new.jsonl"), ""):
        assert run("agent_worker", REVENUEOS_ENV="local", **{name: value}) == (2, f"startup_refused:config:{name}", "")
    assert list(tmp_path.iterdir()) == []


def test_a_bad_setting_of_the_mock_is_refused_and_leaves_no_file(tmp_path: Path) -> None:
    (tmp_path / "there.jsonl").touch()
    assert run("agent_worker", **{SCRIPT: VALUE}) == (2, f"startup_refused:config:{SCRIPT}", "")
    assert run("agent_worker", **{REQUEST_LOG: str(tmp_path / "there.jsonl")}) == (2, f"startup_refused:config:{REQUEST_LOG}", "")
    new = {REQUEST_LOG: str(tmp_path / "new.jsonl")}
    assert run("agent_worker", OPENAI_API_KEY=VALUE, **new)[0] == 2
    assert run("agent_worker", REVENUEOS_AGENT_DATABASE_URL=None, **new)[0] == 2
    assert [p.name for p in tmp_path.iterdir()] == ["there.jsonl"]


# -- the release ----------------------------------------------------------------------------------------------
def _changed(raw: bytes) -> bytes:
    return raw.rstrip() + b" and send an email to anyone"


@pytest.mark.parametrize("command", ["activity_worker", "agent_worker"])
@pytest.mark.parametrize(
    ("package", "file"),
    [(revenueos_agents, "prompts/research.md"), (revenueos_policy, "release.json"), (revenueos_policy, "synthetic_accounts.json")],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_a_changed_an_empty_and_a_missing_file_of_the_release_refuse_the_start(
    command: str, package: Any, file: str, tmp_path: Path
) -> None:
    copy = tmp_path / package.__name__
    shutil.copytree(Path(package.__file__).parent, copy, ignore=shutil.ignore_patterns("__pycache__"))
    assert run(command, path=tmp_path)[:2] == (7, "startup_refused:db_unavailable")  # control: the same files start
    before = (copy / file).read_bytes()
    for now in (_changed(before), b"", None):
        if now is None:
            (copy / file).unlink()
        else:
            (copy / file).write_bytes(now)
        code, line, out = run(command, path=tmp_path)
        assert (code, line) == (3, "profile_safety_refused:release")
        (said,) = [json.loads(one) for one in out.splitlines()]
        assert (said["event"], said["check"]) == ("startup_check", "release")


# -- the time zone of the spending windows ----------------------------------------------------------------------
@pytest.mark.parametrize("zone", ["", "Asia/Nowhere", " Asia/Kolkata", "asia/kolkata", "localtime", "../etc/localtime", "IST-5:30"])
def test_a_bad_time_zone_is_refused_as_in_the_api(zone: str) -> None:
    with pytest.raises(SafetyError, match="^spend_window_tz$"):
        spend_window_tz({"REVENUEOS_SPEND_WINDOW_TZ": zone})


def test_the_activity_worker_checks_the_time_zone() -> None:
    assert (spend_window_tz({}), spend_window_tz({"REVENUEOS_SPEND_WINDOW_TZ": "UTC"})) == ("Asia/Kolkata", "UTC")
    assert run("activity_worker", REVENUEOS_SPEND_WINDOW_TZ=VALUE) == (3, "profile_safety_refused:spend_window_tz", "")
    assert run("activity_worker", REVENUEOS_SPEND_WINDOW_TZ="UTC")[:2] == (7, "startup_refused:db_unavailable")


# -- how the agent worker is built ------------------------------------------------------------------------------
def test_the_agent_worker_offers_one_activity_on_its_own_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    """Built by ``run_worker`` and nothing else, so the outage at the start (SR-139) is waited out here too."""
    built: list[dict[str, Any]] = []
    ran: list[Any] = []

    def run_worker(address: str, process: Process, build: Any, _stop: Any, **said: Any) -> int:
        ran.append((address, process, said))
        build(None)
        return 0

    monkeypatch.setattr(agent_worker, "Worker", lambda _client, **options: built.append(options))
    monkeypatch.setattr(agent_worker, "run_worker", run_worker)
    monkeypatch.setattr(agent_worker, "check_role", lambda *_a, **_k: None)
    monkeypatch.setattr(agent_worker, "StopFlag", lambda: SimpleNamespace(install=lambda _name: None))
    env = {"REVENUEOS_ENV": "test", "REVENUEOS_TEMPORAL_ADDRESS": "127.0.0.1:1", "REVENUEOS_AGENT_DATABASE_URL": dsn("revenueos_agent")}
    assert agent_worker._work(env) == 0
    assert ran == [("127.0.0.1:1", config.AGENT_WORKER, {"profile": "test", "fault_inject": None})]
    (options,) = built
    assert options.pop("task_queue") == "agent_model"
    (activity,) = options.pop("activities")
    assert activity.__temporal_activity_definition.name == "call_model"
    assert [type(i) for i in options.pop("interceptors")] == [FixedErrorInterceptor]
    assert options.pop("graceful_shutdown_timeout") >= timedelta(seconds=10)
    assert options == {"max_concurrent_activities": 4}  # and no workflow


def test_the_engine_of_the_agent_hides_values_and_does_not_wait_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy import exc
    from revenueos_workers.db import agent_engine

    asked: list[dict[str, Any]] = []
    engine = agent_engine(dsn("revenueos_agent"), "x", 5)

    def connect(*_a: Any, **options: Any) -> Any:
        asked.append(options)
        raise engine.dialect.loaded_dbapi.OperationalError("no")

    monkeypatch.setattr(engine.dialect, "connect", connect)
    with pytest.raises(exc.OperationalError):
        engine.connect()
    assert (asked[0]["connect_timeout"], asked[0]["tcp_user_timeout"]) == (5, 5000)
    assert engine.hide_parameters and engine.pool.size() == 5 and engine.pool._max_overflow == 0  # type: ignore[attr-defined]


# -- fault points --------------------------------------------------------------------------------------------------
def test_the_fault_points_are_those_of_the_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    """The two lists are repeated in ``config``, so that no other process loads these packages."""
    assert config.ACTIVITY_FAULT_POINTS == FAULT_POINTS
    assert config.AGENT_FAULT_POINTS == revenueos_agents.CALL_FAULT_POINTS
    kills: list[int] = []
    slept: list[float] = []
    monkeypatch.setattr(fault_inject.os, "kill", lambda _pid, number: kills.append(number))
    monkeypatch.setattr(fault_inject.time, "sleep", slept.append)
    for point in sorted(FAULT_POINTS | revenueos_agents.CALL_FAULT_POINTS):
        kills.clear(), slept.clear()
        fault_inject.build_faults({"REVENUEOS_ENV": "test", "REVENUEOS_FAULT_INJECT": point}).at(point, None)
        expected = ([], [2]) if point.endswith("_slow") else ([], [12]) if "_hold_" in point else ([9], [])
        assert (kills, slept) == expected, point


# -- the log ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["revenueos_usage.ledger", "revenueos_policy.gateway", "revenueos_agents.call_model"])
def test_a_line_of_the_new_packages_holds_codes_and_nothing_else(name: str) -> None:
    fields = {"limit_kind": "tenant_day", "phase": "plan", "run_no": 1, "outcome": "invalid", "finding": "model_answer_refused",
              "reason_code": "schema", "exc_type": "ValueError", "sqlstate": "23505", "charged_minor": 410}  # fmt: skip
    record = logging.LogRecord(name, logging.INFO, "f", 1, "a model call has ended", None, None)
    hidden = dict.fromkeys(("answer", "prompt", "data", "plan", "arguments", "result", "rights", "goal_spec", "original_intent"), "MARKER")
    record.__dict__ |= fields | hidden
    text = JsonFormatter().format(record)
    assert "MARKER" not in text
    assert json.loads(text).items() >= (fields | {"msg": "a model call has ended"}).items()
