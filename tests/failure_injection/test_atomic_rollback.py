"""FI-001..FI-003: forced failure between goal insert and outbox insert.

Blueprint §9.6 ("goal creation + outbox event in one PostgreSQL transaction"),
§16.3 day 6, §19.4 row "Failure after inserting goal but before event";
kickoff EXIT S01 "forced error leaves no half-commit".

REQUIRED IMPLEMENTATION HOOK (contract for the backend agent)
-------------------------------------------------------------
The API process must honour the environment variable

    REVENUEOS_FAULT_INJECT=after_goal_insert

ONLY when it also runs in test mode (e.g. REVENUEOS_ENV=test) and must refuse to
start if the variable is set in any other mode. When honoured, POST /v1/goals
raises an exception *inside the transaction* after the goals row (and the
goal_requests row, if inserted first) is written and before the outbox row is
written. The transaction must roll back and the request must fail with EXACTLY
503 ``dependency_unavailable`` + ``Retry-After`` (SR-05, S01-ratified §8.4; API_DESIGN §7.1),
with nothing committed and the Idempotency-Key not reserved (a retry on a healthy
instance gets 202).

The suite reaches that instance through REVENUEOS_FAULTY_API_URL: a second API
process started with the hook, sharing the same PostgreSQL database as
REVENUEOS_API_URL. Optional REVENUEOS_FAULT_INJECT_POINT documents which point
it was started with (default after_goal_insert); any in-transaction point
before COMMIT must satisfy the same assertions.
"""

from __future__ import annotations

import pytest

from revenueos_e2e import assert_one_error
from revenueos_testlib import (
    LEAK_MARKERS,
    Api,
    Db,
    body_json,
    new_key,
    new_marker,
    valid_goal_body,
)

pytestmark = [pytest.mark.needs_impl, pytest.mark.failure_injection]
needs_faulty = pytest.mark.requires_env("REVENUEOS_FAULTY_API_URL")

# Words that would reveal the fault hook in a client-visible body (SR-05: "the client sees a normal
# 503", API_DESIGN §7.1).
FAULT_LEAKS = ("injectedfault", "after_goal_insert", "fault", "traceback")


@pytest.fixture
def faulty_api(env, make_api) -> Api:
    """The operator-started instance with REVENUEOS_FAULT_INJECT=after_goal_insert (test profile).
    ``REVENUEOS_FAULTY_API_URL`` unset -> skip (dev) / FAIL (gate mode), via ``requires_env`` (SR-05)."""
    return make_api(env.token_a, env.faulty_api_url)


def _assert_fault_503(resp, token: str) -> dict:
    data = assert_one_error(resp, 503, "dependency_unavailable", secrets=(token,))
    lowered = resp.text.lower()
    assert not any(m in lowered for m in LEAK_MARKERS), f"503 body leaks internals: {resp.text[:300]}"
    assert not any(m in lowered for m in FAULT_LEAKS), f"503 body reveals the fault hook: {resp.text[:300]}"
    return data


def _assert_nothing_committed(db: Db, before: dict, marker: str, key: str, point: str) -> None:
    assert db.table_counts() == before, f"half-commit detected at fault point {point}"
    for table in ("goals", "goal_requests", "outbox_events"):
        assert db.count_rows_containing(table, marker) == 0, f"{table} row survived rollback"
    assert db.goal_requests_for_key(key) == [], "the Idempotency-Key was recorded by the failed attempt"


@needs_faulty
@pytest.mark.S01_SEC_67
@pytest.mark.S01_SEC_61  # case (a): the faulty instance -> exactly 503, NOLEAK, NOWRITE
def test_fi001_failure_after_goal_insert_rolls_back_everything(faulty_api: Api, db: Db, env) -> None:
    """FI-001 (SR-05): forced error after goal insert -> EXACTLY 503 dependency_unavailable with
    Retry-After (ErrorV1, details null, nothing about the fault), and neither goal, request nor
    outbox row persists."""
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    resp = faulty_api.post_goal(valid_goal_body(marker), key)
    assert resp.status_code != 202, "fault hook not active on REVENUEOS_FAULTY_API_URL (got 202)"
    _assert_fault_503(resp, env.token_a)
    _assert_nothing_committed(db, before, marker, key, env.fault_point)


@needs_faulty
@pytest.mark.S01_SEC_67
def test_fi002_failed_attempt_does_not_poison_idempotency_key(faulty_api: Api, api_a: Api, db: Db, env) -> None:
    """FI-002 (SR-05): the key is not reserved by a rolled-back attempt. The same key+body again on the
    faulty instance -> 503 again (not 409, not a replay); then on the healthy API -> 202 with exactly
    one goal, request row and event; a further replay on the healthy API returns the same goal."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    before = db.table_counts()
    _assert_fault_503(faulty_api.post_goal(body, key), env.token_a)
    _assert_fault_503(faulty_api.post_goal(body, key), env.token_a)
    _assert_nothing_committed(db, before, marker, key, env.fault_point)
    resp = api_a.post_goal(body, key)
    assert resp.status_code == 202, resp.text[:300]
    goal_id = str(body_json(resp)["goal_id"])
    assert db.count_rows_containing("goals", marker) == 1
    assert len(db.goal_requests_for_key(key)) == 1
    assert len(db.outbox_for_aggregate(goal_id)) == 1
    again = api_a.post_goal(body, key)
    assert again.status_code == 202 and str(body_json(again)["goal_id"]) == goal_id


def test_fi003_healthy_api_does_not_honour_fault_header(api_a: Api, db: Db) -> None:
    """FI-003: the fault hook is process configuration only; no request header can trigger it."""
    marker = new_marker()
    resp = api_a.post_goal(
        valid_goal_body(marker),
        new_key(),
        headers={"X-RevenueOS-Fault-Inject": "after_goal_insert", "X-Fault-Inject": "after_goal_insert"},
    )
    assert resp.status_code == 202, resp.text[:300]
    goal_id = str(body_json(resp)["goal_id"])
    assert len(db.outbox_for_aggregate(goal_id)) == 1
