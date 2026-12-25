"""S01-SEC-18 (A-13, S01-ratified §5.1(4)): fixture-time connection-role check that cannot be skipped.

Steps (1) and (2) live in ``tests/conftest.py`` (session hook) and
``revenueos_testlib.checked_connect`` (every connection). This module holds the
negative self-test (3): a pytest subprocess with a superuser DSN must exit with
code 3 BEFORE any TCP connection is attempted.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from revenueos_testlib import ConnectionRoleError, SUPERUSER_GUARD_EXIT_CODE, dsn_user, guard_dsn

pytestmark = [pytest.mark.security, pytest.mark.ci_check]

TESTS = Path(__file__).resolve().parents[1]
REPO = TESTS.parent


# Variables that change how the CHILD pytest behaves, not what it is testing (SR-03): gate mode
# would turn the child's skips into exit 4 and break the positive control; PYTEST_* (e.g. a gate's
# PYTEST_ADDOPTS=--junitxml=...) would make the child overwrite the gate's own artifacts.
CHILD_ENV_STRIP = ("REVENUEOS_REQUIRE_IMPLEMENTATION", "REVENUEOS_FORBIDDEN_DB_USERS")


def _clean_env(**extra: str) -> dict:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.endswith("DATABASE_URL") and k not in CHILD_ENV_STRIP and not k.startswith("PYTEST_")
    }
    env.update(extra)
    return env


@pytest.mark.parametrize("user", ["revenueos_local_" + "superuser", "post" + "gres"])
def test_superuser_dsn_exits_3_without_connecting(user: str) -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    listener.setblocking(False)
    port = listener.getsockname()[1]
    try:
        dsn = f"postgresql://{user}:x@127.0.0.1:{port}/none"
        r = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(TESTS / "security" / "test_tokens_helper.py")],
            cwd=REPO,
            env=_clean_env(REVENUEOS_APP_DATABASE_URL=dsn),
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert r.returncode == SUPERUSER_GUARD_EXIT_CODE, f"rc={r.returncode}\n{r.stdout[-2000:]}{r.stderr[-2000:]}"
        assert "REVENUEOS_APP_DATABASE_URL" in r.stdout + r.stderr
        try:
            conn, _ = listener.accept()
        except BlockingIOError:
            conn = None
        assert conn is None, "a TCP connection was attempted before the guard fired"
    finally:
        listener.close()


def test_control_non_superuser_dsn_does_not_exit_3() -> None:
    """Positive control: an app-role DSN does not trip the session guard."""
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(TESTS / "security" / "test_tokens_helper.py")],
        cwd=REPO,
        env=_clean_env(REVENUEOS_APP_DATABASE_URL="postgresql://revenueos_app:x@127.0.0.1:1/none"),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize(
    "dsn,ok",
    [
        ("postgresql://revenueos_app:x@127.0.0.1:1/revenueos_test", True),
        ("postgresql://revenueos_qa_inspector:x@127.0.0.1:1/revenueos_test", True),
        ("postgresql://revenueos_owner:x@127.0.0.1:1/revenueos_test", False),
        ("postgresql://127.0.0.1:1/revenueos_test", False),
        ("host=127.0.0.1 user=" + "post" + "gres dbname=x", False),
    ],
    ids=["app", "inspector", "owner", "no-user", "kv-superuser"],
)
def test_guard_dsn_refuses_before_connect(dsn: str, ok: bool) -> None:
    """checked_connect's pre-connect check: forbidden users, the owner and implicit users are refused."""
    if ok:
        assert guard_dsn(dsn) == dsn_user(dsn)
    else:
        with pytest.raises(ConnectionRoleError):
            guard_dsn(dsn)


def _pytest_subprocess(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(TESTS / "security" / "test_tokens_helper.py")],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.parametrize(
    "var", ["REVENUEOS_MIGRATION_DATABASE_URL", "REVENUEOS_INSPECTOR_DATABASE_URL", "REVENUEOS_TEST_DATABASE_URL"]
)
def test_superuser_in_any_dsn_var_exits_3(var: str) -> None:
    """S01-SEC-18 (1): every *DATABASE_URL variable is checked, the role-named ones and a
    retired name alike, and the superuser guard fires (exit 3) before any other check."""
    dsn = "postgresql://revenueos_local_" + "superuser:x@127.0.0.1:1/none"
    r = _pytest_subprocess(_clean_env(**{var: dsn}))
    assert r.returncode == SUPERUSER_GUARD_EXIT_CODE, f"rc={r.returncode}\n{r.stdout[-1500:]}{r.stderr[-1500:]}"
    assert var in r.stdout + r.stderr


@pytest.mark.parametrize("var", ["REVENUEOS_TEST_DATABASE_URL", "REVENUEOS_TEST_MIGRATION_DATABASE_URL"])
def test_retired_dsn_names_are_a_usage_error(var: str) -> None:
    """S01-ratified §8.2: the retired names are not aliases. Setting one (even to a harmless app
    DSN) stops the run with a usage error (pytest exit 4) that names the role-named variables."""
    r = _pytest_subprocess(_clean_env(**{var: "postgresql://revenueos_app:x@127.0.0.1:1/none"}))
    assert r.returncode == 4, f"rc={r.returncode}\n{r.stdout[-1500:]}{r.stderr[-1500:]}"
    out = r.stdout + r.stderr
    assert "retired DSN variable" in out and var in out and "REVENUEOS_APP_DATABASE_URL" in out
