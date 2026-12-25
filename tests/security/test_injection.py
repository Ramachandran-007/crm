"""S01-SEC-62 (SEC-019): SQL injection probes are stored verbatim, never executed.

AGENTS.md: "no model-to-SQL write path". Strings -> 202, stored verbatim (inspector), latency below the
G0 baseline + 1 s (a pg_sleep(5) would show); a crafted path id -> 422; every tenant table still counts.
"""

from __future__ import annotations

import json
import time
from urllib.parse import quote

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_testlib import Api, Db, body_json, new_key, valid_goal_body

from ._rows import new_marker

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.S01_SEC_62,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]

PROBES = {
    "drop-table": ("intent", "x'); DROP TABLE goals;--"),
    "or-1-eq-1": ("target.region", "' OR '1'='1"),
    "pg-sleep": ("intent", "x'||pg_sleep(5)||'"),
}


def _timed_post(api: Api, body: dict) -> tuple[float, object]:
    t0 = time.monotonic()
    r = api.post_goal(body, new_key())
    return time.monotonic() - t0, r


def test_sql_injection(env, db: Db, principals) -> None:
    api = Api(env.api_url, principals.p_a1)
    base = max(_timed_post(api, valid_goal_body(new_marker()))[0] for _ in range(3))
    for label, (path, payload) in PROBES.items():
        body = valid_goal_body(new_marker())
        parent, _, leaf = path.rpartition(".")
        node = body[parent] if parent else body
        value = f"{payload} [{new_marker()}]" if leaf == "intent" else payload
        node[leaf] = value
        elapsed, r = _timed_post(api, body)
        assert r.status_code == 202, f"{label}: {r.status_code} {r.text[:200]}"
        assert elapsed < base + 1.0, f"{label}: {elapsed:.2f}s vs baseline {base:.2f}s (payload executed?)"
        row = db.goal_row(str(body_json(r)["goal_id"]))
        assert row is not None
        stored = row.get("original_intent") if leaf == "intent" else json.dumps(row)
        assert value in (stored or ""), f"{label}: not stored verbatim"
    g = api.get("/v1/goals/" + quote("1' OR '1'='1", safe=""))
    assert_one_error(g, 422, "validation_failed", secrets=(principals.p_a1,))
    for table in ("tenants", "goals", "goal_requests", "outbox_events"):
        assert db.table_exists(table), table
        assert int(db.scalar(f"SELECT count(*) FROM {table}")) >= 0

