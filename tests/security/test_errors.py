"""S01-SEC-60, S01-SEC-61 (REV-08, SEC-023, S01-R9): error bodies never echo input or leak internals.

S01-SEC-61 is split by where it can run:
  (a) the faulty instance (H-SEC-12) -> 503: ``tests/failure_injection/test_atomic_rollback.py::test_fi001``
      (run in the separate failure-injection invocation; asserts exactly this row's expectation);
  (b) postgres stopped -> 503: ``tests/failure_injection/test_db_outage.py`` (needs operator stop/start
      commands; never run against a shared stack);
  (d) GET /v1/admin -> 404: here.
"""

from __future__ import annotations

import copy
import json
import uuid

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error, auth, error_locs, raw_http
from revenueos_testlib import Api, Db, assert_no_write, new_key, valid_goal_body

from ._rows import new_marker

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _canary() -> str:
    return f"qacanary{uuid.uuid4().hex[:16]}"


def _body_cases(c: str) -> dict[str, tuple[dict, str]]:
    base = valid_goal_body(new_marker())
    cases: dict[str, tuple[dict, str]] = {}

    def put(label: str, path: str, value, code: str = "validation_failed") -> None:
        b = copy.deepcopy(base)
        *parents, leaf = path.split(".")
        node = b
        for p in parents:
            node = node[p]
        node[leaf] = value
        cases[label] = (b, code)

    put("tenant_id", "tenant_id", c)
    put("unknown-field", "zz", c)
    put("intent-too-long", "intent", c + "x" * 3000)
    put("currency", "execution.currency", c)
    put("goal_type", "goal_type", c, "unsupported_goal_type")
    put("industry_pack", "industry_pack", c)
    put("deadline", "execution.deadline", c)
    return cases


@sec(60)
@pytest.mark.parametrize(
    "case", ["tenant_id", "unknown-field", "intent-too-long", "currency", "goal_type", "industry_pack", "deadline"]
)
def test_422_no_echo(env, db: Db, principals, case: str) -> None:
    """Body cases: 422 (validation_failed; unsupported_goal_type for goal_type) and NOECHO(C); an
    invented key appears as ``"*"`` in loc, never by name."""
    c = _canary()
    body, code = _body_cases(c)[case]
    key = new_key()
    before = db.table_counts()
    r = Api(env.api_url, principals.p_a1).post_goal(body, key)
    data = assert_one_error(r, 422, code, secrets=(principals.p_a1,))
    assert c not in r.text, f"{case}: the canary is echoed"
    if case == "unknown-field":
        assert "zz" not in json.dumps(error_locs(data)) and ("body", "*") in error_locs(data), error_locs(data)
    assert_no_write(db, before, key=key)


@sec(60)
def test_422_no_echo_header_and_path(env, db: Db, principals) -> None:
    """``Idempotency-Key: !C`` -> 422 loc [header, idempotency_key], NOECHO; GET /v1/goals/C -> 422, NOECHO."""
    c = _canary()
    raw = json.dumps(valid_goal_body(new_marker())).encode()
    before = db.table_counts()
    r = raw_http(
        env.api_url, "POST", "/v1/goals",
        [*auth(principals.p_a1), ("Content-Type", "application/json"), ("Idempotency-Key", "!" + c),
         ("Content-Length", str(len(raw)))],
        [raw],
    )
    data = assert_one_error(r, 422, "validation_failed", secrets=(principals.p_a1,))
    assert ("header", "idempotency_key") in error_locs(data) and c not in r.text
    g = Api(env.api_url, principals.p_a1).get_goal(c)
    assert_one_error(g, 422, "validation_failed", secrets=(principals.p_a1,))
    assert c not in g.text
    assert_no_write(db, before)


@sec(61)
@pytest.mark.parametrize("path", ["/v1/admin", "/admin", "/v1/goals/x/y", "/v2/goals"])
def test_no_internal_leak_404(env, path: str) -> None:
    """S01-SEC-61(d): unknown paths -> 404 not_found, ErrorV1, NOLEAK; no token needed or used."""
    r = raw_http(env.api_url, "GET", path, [])
    assert_one_error(r, 404, "not_found")
