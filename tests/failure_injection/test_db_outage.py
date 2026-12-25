"""S01-SEC-61(b) and the outage part of S01-SEC-71: PostgreSQL unavailable -> 503, no leak.

Destructive for the stack it runs on (PostgreSQL is stopped and started again), so it runs only in the
separate failure-injection invocation and only when the operator provides both commands (split with
shlex, run WITHOUT a shell):

    REVENUEOS_PG_STOP_CMD   e.g. "docker compose -f infra/local/docker-compose.yml stop postgres"
    REVENUEOS_PG_START_CMD  e.g. "docker compose -f infra/local/docker-compose.yml start postgres"

Never point these at a shared stack while someone else uses it. Unset -> skip (dev) / FAIL (gate
mode, SR-06). The start command ALWAYS runs (finally), then the test waits for /health/ready = 200.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from urllib.parse import urlsplit

import httpx
import pytest

from revenueos_e2e import assert_one_error
from revenueos_testlib import Api, Db, new_key, new_marker, valid_goal_body

pytestmark = [
    pytest.mark.needs_impl,
    pytest.mark.failure_injection,
    pytest.mark.S01_SEC_61,
    pytest.mark.requires_env("REVENUEOS_PG_STOP_CMD", "REVENUEOS_PG_START_CMD", "REVENUEOS_API_LOG_FILE"),
]


def _run(var: str) -> None:
    p = subprocess.run(shlex.split(os.environ[var]), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, f"{var} failed (rc={p.returncode})"


def _wait_ready(url: str, timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}/health/ready", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise AssertionError(f"API not ready {timeout}s after PostgreSQL was started again")


def test_postgres_stopped_gives_503_without_leak(env, db: Db) -> None:
    """(b) PostgreSQL stopped: POST G0 -> 503 dependency_unavailable + Retry-After, NOLEAK; /health/ready
    -> 503. After restart: ready, and the attempted goal was not written. The API log lines written during
    the outage are JSON objects with no DSN and no DB password (S01-SEC-71)."""
    log = os.environ["REVENUEOS_API_LOG_FILE"]
    start_size = os.path.getsize(log) if os.path.exists(log) else 0
    marker, key = new_marker(), new_key()
    try:
        _run("REVENUEOS_PG_STOP_CMD")
        time.sleep(1)
        r = Api(env.api_url, env.token_a).post_goal(valid_goal_body(marker), key)
        ready = httpx.get(f"{env.api_url}/health/ready", timeout=10)
    finally:
        _run("REVENUEOS_PG_START_CMD")
    _wait_ready(env.api_url)
    data = assert_one_error(r, 503, "dependency_unavailable", secrets=(env.token_a,))
    assert "postgres" not in json.dumps(data).lower()
    assert ready.status_code == 503, ready.status_code
    assert db.count_rows_containing("goals", marker) == 0 and db.goal_requests_for_key(key) == []
    with open(log, errors="replace") as fh:
        fh.seek(start_size)
        lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    assert lines, "no API log lines during the outage"
    pw = urlsplit(os.environ.get("REVENUEOS_APP_DATABASE_URL", "")).password
    for ln in lines:
        assert isinstance(json.loads(ln), dict)
        assert "postgresql://" not in ln and "postgres://" not in ln
        assert not (pw and len(pw) >= 4 and pw in ln), "a log line contains the DB password"
