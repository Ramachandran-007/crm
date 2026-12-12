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
written. The request must then fail with a 5xx ErrorV1 body and the
transaction must roll back.

The suite reaches that instance through REVENUEOS_FAULTY_API_URL: a second API
process started with the hook, sharing the same PostgreSQL database as
REVENUEOS_API_URL. Optional REVENUEOS_FAULT_INJECT_POINT documents which point
it was started with (default after_goal_insert); any in-transaction point
before COMMIT must satisfy the same assertions.
"""

from __future__ import annotations

import pytest

from revenueos_testlib import (
    ERROR_KEYS,
    LEAK_MARKERS,
    Api,
    Db,
    body_json,
    new_key,
    new_marker,
    valid_goal_body,
)

pytestmark = [pytest.mark.needs_impl, pytest.mark.failure_injection]


@pytest.fixture
def faulty_api(env, make_api) -> Api:
    if not env.faulty_api_url:
        pytest.skip(
            "S01 implementation not available: REVENUEOS_FAULTY_API_URL unset "
            "(start an API with REVENUEOS_FAULT_INJECT=after_goal_insert in test mode)"
        )
    return make_api(env.token_a, env.faulty_api_url)


def test_fi001_failure_after_goal_insert_rolls_back_everything(faulty_api: Api, db: Db, env) -> None:
    """FI-001: forced error after goal insert -> 5xx, and neither goal, request nor outbox row persists."""
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    resp = faulty_api.post_goal(valid_goal_body(marker), key)
    assert 500 <= resp.status_code < 600, f"fault hook not active? got {resp.status_code}: {resp.text[:300]}"
    data = body_json(resp)
    assert ERROR_KEYS <= set(data), data
    lowered = resp.text.lower()
    assert not any(m in lowered for m in LEAK_MARKERS), f"5xx body leaks internals: {resp.text[:300]}"
    assert db.table_counts() == before, f"half-commit detected at fault point {env.fault_point}"
    for table in ("goals", "goal_requests", "outbox_events"):
        assert db.count_rows_containing(table, marker) == 0, f"{table} row survived rollback"
    assert db.goal_requests_for_key(key) == []


def test_fi002_failed_attempt_does_not_poison_idempotency_key(faulty_api: Api, api_a: Api, db: Db) -> None:
    """FI-002: after a rolled-back attempt, the same key+body on a healthy API -> 202, exactly one goal/event."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    assert faulty_api.post_goal(body, key).status_code >= 500
    resp = api_a.post_goal(body, key)
    assert resp.status_code == 202, resp.text[:300]
    goal_id = str(body_json(resp)["goal_id"])
    assert db.count_rows_containing("goals", marker) == 1
    assert len(db.goal_requests_for_key(key)) == 1
    assert len(db.outbox_for_aggregate(goal_id)) == 1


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
