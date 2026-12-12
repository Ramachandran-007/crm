"""Root pytest configuration for the Revenue OS S01 acceptance suite.

Skip policy (never xfail-as-pass):
  * Tests marked ``needs_impl`` (acceptance, failure_injection, restart) need
    REVENUEOS_API_URL, REVENUEOS_DATABASE_URL, REVENUEOS_TOKEN_TENANT_A and
    REVENUEOS_TOKEN_TENANT_B. If any is unset they are SKIPPED with the reason
    "S01 implementation not available".
  * With REVENUEOS_REQUIRE_IMPLEMENTATION=1 (CI gate mode) a missing variable or
    a missing contracts package is a hard error instead of a skip, so a gate run
    can never be green by skipping.
  * Any use of ``pytest.mark.xfail`` in this suite is rejected at collection.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from revenueos_testlib import Api, Db, Env  # noqa: E402

ENV = Env.load()
SKIP_REASON = "S01 implementation not available"

MARKERS = {
    "needs_impl": "requires a running S01 API + PostgreSQL + synthetic tokens (skipped otherwise)",
    "acceptance": "black-box HTTP acceptance test with DB inspection",
    "security": "authentication / tenant isolation / input-trust negative test",
    "concurrency": "parallel-request race test",
    "failure_injection": "forced-failure transaction test (needs REVENUEOS_FAULTY_API_URL)",
    "restart": "restart-persistence test (needs REVENUEOS_RESTART_CMD)",
    "contract": "revenueos_contracts package unit/contract test",
}


def pytest_configure(config: pytest.Config) -> None:
    for name, doc in MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {doc}")
    if ENV.require_implementation and ENV.missing:
        raise pytest.UsageError(
            "REVENUEOS_REQUIRE_IMPLEMENTATION=1 but required env vars are unset: " + ", ".join(ENV.missing)
        )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    offenders = [i.nodeid for i in items if i.get_closest_marker("xfail")]
    if offenders:
        raise pytest.UsageError("xfail is forbidden in the S01 suite (never xfail-as-pass): " + ", ".join(offenders))
    if ENV.missing:
        skip = pytest.mark.skip(reason=f"{SKIP_REASON}: unset {', '.join(ENV.missing)}")
        for item in items:
            if item.get_closest_marker("needs_impl"):
                item.add_marker(skip)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def env() -> Env:
    return ENV


@pytest.fixture(scope="session")
def api_a(env: Env) -> Api:
    return Api(env.api_url, env.token_a)


@pytest.fixture(scope="session")
def api_b(env: Env) -> Api:
    return Api(env.api_url, env.token_b)


@pytest.fixture(scope="session")
def api_anon(env: Env) -> Api:
    return Api(env.api_url, None)


@pytest.fixture(scope="session")
def db(env: Env) -> Db:
    inspector = Db(env.database_url)
    for table in ("tenants", "goals", "goal_requests", "outbox_events"):
        assert inspector.table_exists(table), f"S01 table {table!r} not found via REVENUEOS_DATABASE_URL"
    blind = inspector.rls_blind_tables()
    if blind:
        pytest.fail(
            "REVENUEOS_DATABASE_URL role is subject to row-level security on "
            f"{blind}; row-count evidence would be blind to other tenants' rows. Use the "
            "local-only read-only inspection role (BYPASSRLS, SELECT only) described in "
            "docs/evidence/S01_TEST_PLAN.md section 4.",
            pytrace=False,
        )
    return inspector


@pytest.fixture
def make_api(env: Env):
    """Build an Api with an arbitrary Authorization value (or none)."""

    def _make(token: str | None, base_url: str | None = None) -> Api:
        return Api(base_url or env.api_url, token)

    return _make
