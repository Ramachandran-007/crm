"""H-SEC-8 / S01-SEC-69 (unit level): the fault module is never imported unless
the test profile explicitly enables it. QA's black-box check uses -X importtime;
this is the in-repo regression guard for the implementer side."""

from __future__ import annotations

import subprocess
import sys

import pytest

from revenueos_api.fault_inject import InjectedFault, build_fault_hook

PROBE = (
    "import sys\n"
    "import revenueos_api.cli, revenueos_api.app, revenueos_api.bootstrap, revenueos_api.store\n"
    "import revenueos_api.profile_safety, revenueos_api.dev.token_cli\n"
    "print('revenueos_api.fault_inject' in sys.modules)\n"
)


def test_fault_module_not_imported_by_runtime_modules() -> None:
    out = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, check=True, timeout=60)
    assert out.stdout.strip() == "False"


@pytest.mark.parametrize("profile", ["local", "staging", "pilot", "production", "", "TEST"])
def test_fault_hook_refused_outside_test_profile(monkeypatch: pytest.MonkeyPatch, profile: str) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", profile)
    with pytest.raises(RuntimeError):
        build_fault_hook("after_goal_insert")


def test_fault_hook_refuses_unknown_point(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    with pytest.raises(RuntimeError):
        build_fault_hook("before_commit")


def test_fault_hook_fires_only_at_its_point(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    hook = build_fault_hook("after_goal_insert")
    hook.at("some_other_point")
    assert hook.forced_limit() is None
    with pytest.raises(InjectedFault):
        hook.at("after_goal_insert")


@pytest.mark.parametrize("point", ["rate_limited", "spend_cap_reached"])
def test_forced_limit_points_never_raise(monkeypatch: pytest.MonkeyPatch, point: str) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    hook = build_fault_hook(point)
    hook.at("after_goal_insert")
    assert hook.forced_limit() == point
