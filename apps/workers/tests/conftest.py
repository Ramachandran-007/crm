"""Implementer tests of the workers. The S02-SEC rows are QA's own (D-07)."""

from __future__ import annotations

import shutil
from collections.abc import Iterator

import pytest
from workers_testkit import Stack


@pytest.fixture(scope="session")
def _stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway PostgreSQL stack")  # never a skip
    stack = Stack(tmp_path_factory.mktemp("s02t5"))
    try:
        stack.compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres", "temporal")
        stack.prepare()
        yield stack
    finally:
        for engine in stack.engines.values():
            engine.dispose()
        stack.compose("down", "--remove-orphans")
        stack.env_file.unlink(missing_ok=True)


@pytest.fixture
def stack(_stack: Stack) -> Stack:
    """The shared stack with empty tables."""
    _stack.empty()
    return _stack
