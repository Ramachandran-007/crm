"""Implementer tests of the workflow and its activities. The S03-SEC rows are QA's own (D-07, D-41)."""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import Iterator

import pytest
from orchestrator_testkit import Stack

from revenueos_orchestrator.timers import GoalTimers, set_timers


@pytest.fixture(scope="session")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway stack")  # never a skip
    made = Stack(tmp_path_factory.mktemp("s03t4"))
    try:
        made.up()
        yield made
    finally:
        made.down()


@pytest.fixture(autouse=True)
def _own_timers() -> Iterator[None]:
    yield
    set_timers(GoalTimers())


@pytest.fixture(autouse=True)
def _no_open_workflow(request: pytest.FixtureRequest) -> Iterator[None]:
    yield
    if "stack" in request.fixturenames:
        asyncio.run(request.getfixturevalue("stack").end_workflows())
