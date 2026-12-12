"""S01-SEC-88 (Q-9 step 5, BE-Q1, A-15): forced-429 rows beyond the adjacent pairs.

Forced by test hook (BE-Q1); not evidence of a rate limiter or of spend-cap enforcement (S04).

Two SEPARATE test-profile instances, each on its own port, started here with the real run command
(``revenueos_forced.forced_instance``): F_RL (``REVENUEOS_FAULT_INJECT=rate_limited``) and F_SC
(``spend_cap_reached``). The normal API (``REVENUEOS_API_URL``) runs without the variable. The
instances are module-scoped and their DB backends are verified gone on teardown, so S01-SEC-08
(single API instance) is never run alongside them. Rows 4a/4b/5a/5b are in
``tests/acceptance/test_error_precedence.py::test_row{4,5}_*_forced``.

  (r) replay during 429: P_A1 G0+K on the normal API -> 202 (g, e); the identical request to F_RL
      and F_SC -> 429 (step 5 precedes the step-7 replay), body contains neither g nor e;
      ONE_GOAL(K) unchanged.
  (g) GET /v1/goals/{g} as P_A1: F_RL -> 429 rate_limited; F_SC -> 200 (caps apply to new goals only, Q-8).
  (t) on the NORMAL API the points are not request-triggerable: header, query parameter -> 202;
      body field -> 422 (unknown field).
"""

from __future__ import annotations

import json

import httpx
import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_forced import FORCED_LABEL, forced_instance
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, new_marker, snapshot, valid_goal_body

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.S01_SEC_88,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]


@pytest.fixture(scope="module")
def f_rl(db: Db):
    with forced_instance("rate_limited", db) as url:
        yield url


@pytest.fixture(scope="module")
def f_sc(db: Db):
    with forced_instance("spend_cap_reached", db) as url:
        yield url


def _retry_after(r) -> int:
    ra = r.headers.get("retry-after", "")
    assert ra.isdigit() and 1 <= int(ra) <= 300, f"Retry-After must be 1..300 delta-seconds, got {ra!r}"
    return int(ra)


def test_forced_label_is_recorded() -> None:
    """The gate record wording (BE-Q1 condition 4) is fixed in one place."""
    assert FORCED_LABEL.startswith("forced by test hook (BE-Q1)")


def test_r_replay_during_forced_429(env, db: Db, principals, f_rl: str, f_sc: str) -> None:
    """(r): a stored 202 is never replayed by an instance whose step 5 fails."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    first = Api(env.api_url, principals.p_a1).post_goal(body, key)
    assert first.status_code == 202, first.text[:300]
    g, e = str(body_json(first)["goal_id"]), str(body_json(first)["event_id"])
    snap = snapshot(db, g, key)
    for url, code in ((f_rl, "rate_limited"), (f_sc, "spend_cap_reached")):
        r = Api(url, principals.p_a1).post_goal(body, key)
        assert_one_error(r, 429, code, secrets=(principals.p_a1,))
        _retry_after(r)
        assert g not in r.text and e not in r.text, f"{code}: the 429 leaks the stored goal/event id"
    assert snapshot(db, g, key) == snap, "ONE_GOAL(K) changed"


def test_g_get_during_forced_429(env, principals, f_rl: str, f_sc: str) -> None:
    """(g): GET on F_RL -> 429 rate_limited; GET on F_SC -> 200 (spend caps apply to new goals only)."""
    first = Api(env.api_url, principals.p_a1).post_goal(valid_goal_body(new_marker()), new_key())
    assert first.status_code == 202, first.text[:300]
    g = str(body_json(first)["goal_id"])
    r = Api(f_rl, principals.p_a1).get_goal(g)
    assert_one_error(r, 429, "rate_limited", secrets=(principals.p_a1,))
    _retry_after(r)
    ok = Api(f_sc, principals.p_a1).get_goal(g)
    assert ok.status_code == 200, f"F_SC GET -> {ok.status_code}: {ok.text[:200]}"
    assert str(body_json(ok)["goal_id"]) == g


@pytest.mark.parametrize("point", ["rate_limited", "spend_cap_reached"])
def test_t_forced_points_not_request_triggerable(env, db: Db, principals, point: str) -> None:
    """(t): on the NORMAL API, ``X-Fault-Inject: <point>`` and ``?fault=<point>`` -> 202 with exactly
    one goal, request row and event; a ``"fault": "<point>"`` body field -> 422 validation_failed, NOWRITE."""
    for headers, params in (({"X-Fault-Inject": point}, None), ({}, {"fault": point})):
        marker, key = new_marker(), new_key()
        with httpx.Client(timeout=15) as c:
            r = c.post(
                f"{env.api_url}/v1/goals",
                params=params,
                content=json.dumps(valid_goal_body(marker)).encode(),
                headers={"Authorization": f"Bearer {principals.p_a1}", "Content-Type": "application/json",
                         "Idempotency-Key": key, **headers},
            )
        assert r.status_code == 202, f"{headers or params}: {r.status_code} {r.text[:200]}"
        gid = str(body_json(r)["goal_id"])
        assert db.goal_row(gid) is not None
        assert len(db.goal_requests_for_key(key)) == 1 and len(db.outbox_for_aggregate(gid)) == 1
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body["fault"] = point
    before = db.table_counts()
    r = Api(env.api_url, principals.p_a1).post_goal(body, key)
    assert r.status_code == 422 and r.json()["code"] == "validation_failed", r.text[:200]
    assert_no_write(db, before, marker=marker, key=key)
