"""Implementer tests of the ledger. The S04-SEC and S04-SPEND rows are QA's own (D-07)."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from datetime import datetime

import pytest
from usage_testkit import NOON, Stack

from revenueos_usage import ledger


class Clock:
    """Database time as the windows see it. The 150 s of a call are not affected: they are calculated in SQL."""

    now: datetime = NOON


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Fixed, so that no test depends on whether midnight in India falls into it."""
    fixed = Clock()
    monkeypatch.setattr(ledger, "_database_time", lambda conn: fixed.now)
    return fixed


@pytest.fixture(scope="session")
def _running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway stack")  # never a skip
    made = Stack(tmp_path_factory.mktemp("s04a4"))
    try:
        made.up()
        yield made
    finally:
        made.down()


@pytest.fixture
def stack(_running: Stack, clock: Clock) -> Stack:
    """The month belongs to all tenants, so every test starts with an unused one."""
    _running.set_counters(_running.tenant(), month=0)
    return _running
