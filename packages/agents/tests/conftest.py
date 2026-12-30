"""Implementer tests of the model side. The S04-SEC rows are QA's own (D-07, D-41)."""

from __future__ import annotations

import shutil
from collections.abc import Iterator

import pytest
from agents_testkit import Stack


@pytest.fixture(scope="session")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway stack")  # never a skip
    made = Stack(tmp_path_factory.mktemp("s04a6"))
    try:
        made.up()
        yield made
    finally:
        made.down()
