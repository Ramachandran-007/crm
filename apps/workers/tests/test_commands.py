"""Entry points of the S03 processes: a module that does not exist yet is one clear line, not a stack trace."""

from __future__ import annotations

import sys
from types import ModuleType

import pytest

from revenueos_workers import commands

COMMANDS = ["workflow_worker", "activity_worker", "agent_worker", "monitor"]


class _Missing:
    """Makes one module look absent, also after it has been written."""

    def __init__(self, module: str, missing: str) -> None:
        self.module, self.missing = module, missing

    def find_spec(self, name: str, path: object = None, target: object = None) -> None:
        if name == self.module:
            raise ModuleNotFoundError(f"No module named {self.missing!r}", name=self.missing)


@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_whose_module_does_not_exist_says_so_and_exits_2(
    command: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = f"revenueos_workers.{command}"
    monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "meta_path", [_Missing(name, name), *sys.meta_path])
    assert getattr(commands, command)() == 2
    out, err = capsys.readouterr()
    shown = f"revenueos-{command.replace('_', '-')}"
    assert out == "" and err == f"startup_refused:not_built:{shown} (this command does not exist yet)\n"


@pytest.mark.parametrize("command", COMMANDS)
def test_a_missing_library_is_not_reported_as_a_missing_command(command: str, monkeypatch: pytest.MonkeyPatch) -> None:
    name = f"revenueos_workers.{command}"
    monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "meta_path", [_Missing(name, "some_library"), *sys.meta_path])
    with pytest.raises(ModuleNotFoundError, match="some_library"):
        getattr(commands, command)()


@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_runs_main_of_its_module_and_returns_its_exit_code(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = ModuleType(f"revenueos_workers.{command}")
    module.main = lambda: 7  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    assert getattr(commands, command)() == 7
