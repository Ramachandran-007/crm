"""Forced-429 API instances (Q-90 (BE-Q1) reviewer ruling, S01-ratified §8.4; S01-SEC-88).

S01 has no rate limiter, and spend caps are enforced from S04 (Q-70 (Q-8)). To test the Q-71 (Q-9) step-5 rows,
the API's TEST-PROFILE-ONLY fault points force the outcome:

  * ``REVENUEOS_FAULT_INJECT=rate_limited``      -> 429 ``rate_limited`` on POST and GET;
  * ``REVENUEOS_FAULT_INJECT=spend_cap_reached`` -> 429 ``spend_cap_reached`` on POST only.

Q-90 (BE-Q1) conditions honoured here:
  (1) test profile only: each instance is started with ``REVENUEOS_ENV=test`` (the boot matrix,
      S01-SEC-68 P19/P20, proves the points are refused in every other profile);
  (2) a SEPARATE instance on its own free port, started by the test with the real run command
      (``REVENUEOS_API_RUN_CMD``); the normal API (``REVENUEOS_API_URL``) never runs a fault point;
  (3) not request-triggerable (S01-SEC-70, S01-SEC-88(t));
  (4) labelled: every test id contains ``forced``, the gate record carries ``FORCED_LABEL``, and the
      API's own access record of every forced 429 says ``reason: forced_<point>`` (asserted by
      ``tests/security/test_forced_429.py::test_forced_429_is_labelled_forced_in_the_access_log``);
  (5) never during S01-SEC-08 or ``make gate-a07``: instances are module-scoped, and on teardown the
      process group is killed and the test WAITS until the inspector sees the number of
      ``revenueos-api`` backends drop back to the count before the start (asserted), so the later
      S01-SEC-08 single-instance precondition is not polluted.

QA-owned; imports no implementation code. The private signing key is never passed to the API.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

from revenueos_testlib import Db, require_env

FORCED_LABEL = "forced by test hook (Q-90 (BE-Q1)); not evidence of a rate limiter or of spend-cap enforcement (S04)"
FORCED_POINTS = ("rate_limited", "spend_cap_reached")
API_APPLICATION_NAME = "revenueos-api"  # H-SEC-3
_BACKENDS_SQL = (
    "SELECT count(*) FROM pg_stat_activity "
    "WHERE application_name = %s AND usename = %s AND datname = current_database()"
)


def _app_role() -> str:
    from security._db import app_role_name

    return app_role_name()


def api_backends(db: Db) -> int:
    return int(db.scalar(_BACKENDS_SQL, (API_APPLICATION_NAME, _app_role())))


def wait_backends_at_most(db: Db, ceiling: int, timeout: float = 15.0) -> int:
    deadline = time.monotonic() + timeout
    n = api_backends(db)
    while n > ceiling and time.monotonic() < deadline:
        time.sleep(0.1)
        n = api_backends(db)
    return n


@contextlib.contextmanager
def api_instance(db: Db, fault: str | None = None) -> Iterator:
    """Start a SEPARATE test-profile API (real run command, free port, pool of 1), optionally with
    ``REVENUEOS_FAULT_INJECT=<fault>``; yield the ``ApiProcess`` (``.url``, ``.read("stdout"|"stderr")``).
    Always stopped; on exit, waits until its DB backends are gone and asserts it."""
    from security._proc import RUN_ENV, ApiProcess, key_file_var, public_pem, synthetic_public_key

    require_env(*RUN_ENV)
    before = api_backends(db)
    with tempfile.TemporaryDirectory(prefix="qa-instance-") as d:
        pub = Path(os.environ.get("REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE") or "")
        if not pub.is_file():
            pub = Path(d) / "synthetic_public.pem"
            pub.write_bytes(public_pem(synthetic_public_key()))
        case_env = {
            "REVENUEOS_ENV": "test",
            "REVENUEOS_APP_DATABASE_URL": os.environ["REVENUEOS_APP_DATABASE_URL"],
            key_file_var(): str(pub),
            "REVENUEOS_DB_POOL_SIZE": "1",
        }
        if fault:
            case_env["REVENUEOS_FAULT_INJECT"] = fault
        with ApiProcess(case_env, timeout=30.0) as api:
            o = api.wait()
            assert o.booted, (
                f"test instance (fault={fault}) did not boot: rc={o.returncode}, refused={o.refused_checks()}, "
                f"stderr tail: {o.stderr[-300:]!r}"
            )
            yield api
    after = wait_backends_at_most(db, before)
    assert after <= before, (
        f"test instance (fault={fault}) left {after - before} revenueos-api backend(s) behind; S01-SEC-08 would see them"
    )


@contextlib.contextmanager
def forced_process(point: str, db: Db) -> Iterator:
    """Start a test-profile API with ``REVENUEOS_FAULT_INJECT=<point>`` (a forced-429 point) on a free
    port; yield the ``ApiProcess`` (``.url``; ``.read("stdout"|"stderr")`` = its JSON log)."""
    assert point in FORCED_POINTS, point
    with api_instance(db, point) as api:
        yield api


@contextlib.contextmanager
def forced_instance(point: str, db: Db) -> Iterator[str]:
    """As ``forced_process``, yielding only the URL."""
    with forced_process(point, db) as api:
        yield api.url
