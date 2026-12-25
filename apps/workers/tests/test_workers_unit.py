"""No database: settings, startup refusals, log format and the limits of the source itself."""

from __future__ import annotations

import ast
import json
import logging
import os
import re
import subprocess
import sys
from typing import Any

import pytest
from workers_testkit import SRC, clean_env

from revenueos_workers.config import ConfigError, RelaySettings
from revenueos_workers.jsonlog import JsonFormatter
from revenueos_workers.safety import SafetyError, check_consumers

PKG = SRC / "revenueos_workers"
NOWHERE = "127.0.0.1:1/revenueos_test"  # nothing listens there: a refusal must come before a connection


def dsn(user: str) -> str:
    return f"postgresql://{user}:example-not-a-secret@{NOWHERE}"


RELAY = {
    "REVENUEOS_ENV": "test",
    "REVENUEOS_RELAY_DATABASE_URL": dsn("revenueos_relay"),
    "REVENUEOS_APP_DATABASE_URL": dsn("revenueos_app"),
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


OTHER_FOR_RELAY = ["MIGRATION_DATABASE_URL", "PURGE_DATABASE_URL", "INSPECTOR_DATABASE_URL", "NEW_DATABASE_URL"]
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
    env = {"REVENUEOS_RELAY_BATCH": "29", "REVENUEOS_RELAY_LEASE_S": "300", "REVENUEOS_RELAY_MAX_ATTEMPTS": "6"}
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


@pytest.mark.parametrize("names", [[], ["other"], ["delivery_probe", "other"], ["delivery_probe"] * 2])
def test_n48_exactly_the_one_consumer(names: list[str]) -> None:
    check_consumers(["delivery_probe"])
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
    allowed = {"__future__", "json", "logging", "os", "sys", "signal", "time", "uuid", "datetime", "types", "typing",
               "collections", "dataclasses", "sqlalchemy", "revenueos_contracts", "revenueos_persistence"}  # fmt: skip
    for path in PKG.glob("*.py"):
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
