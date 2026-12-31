"""The support of the database tests: which database a connection must be in. W10 of ``test_s03_kill.py`` works in a thread of its own, and
the identity check (A-13) reads the expected name from the environment, which all threads of a process share."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from security import _scratch

NAME = "REVENUEOS_TEST_DB"


class _NoCluster:
    def ok(self, _command: str, _role: str, name: str) -> str:
        return name


@pytest.mark.parametrize("outside", ["revenueos_test", None])
def test_two_threads_never_check_against_the_database_of_the_other(monkeypatch: pytest.MonkeyPatch, outside: str | None) -> None:
    """Each thread opens 300 connections, and a third copies the environment for children. Without the lock nearly every check is wrong."""
    monkeypatch.setenv(NAME, outside) if outside else monkeypatch.delenv(NAME, raising=False)
    before, wrong, seen = dict(os.environ), [], set()

    def check(dsn: str, **_options: object) -> None:
        time.sleep(0.0005)  # the real one asks the database here
        if os.environ.get(NAME) != dsn:
            wrong.append((dsn, os.environ.get(NAME)))

    def connect(name: str) -> None:
        for _ in range(300):
            _scratch.Database(_NoCluster(), name).connect("app")

    def copy() -> None:
        for _ in range(300):
            seen.add(_scratch._environment().get(NAME))
            time.sleep(0.0005)

    monkeypatch.setattr(_scratch, "checked_connect", check)
    with ThreadPoolExecutor(3) as pool:
        for done in [pool.submit(connect, "s02_t2"), pool.submit(connect, "s02_t9"), pool.submit(copy)]:
            done.result(60)
    assert wrong == [], f"{len(wrong)} of 600 connections were checked against another name: {wrong[:3]}"
    assert seen == {outside}, "a child process would have got the name of a scratch database"
    assert dict(os.environ) == before


def test_a_refused_connection_puts_the_name_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(NAME, "revenueos_test")

    def refuse(dsn: str, **_options: object) -> None:
        assert os.environ[NAME] == dsn == "s02_t2"
        raise RuntimeError("refused")

    monkeypatch.setattr(_scratch, "checked_connect", refuse)
    with pytest.raises(RuntimeError, match="refused"):
        _scratch.Database(_NoCluster(), "s02_t2").connect("inspector")
    assert os.environ[NAME] == "revenueos_test"
    assert not _scratch._IDENTITY.locked()
