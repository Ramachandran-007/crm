"""ACC-020..ACC-021: concurrent duplicate requests (database uniqueness, not check-then-insert).

Blueprint §19.4 "Two concurrent clients, same key"; §16.3 day 8; kickoff ROS-007.
Threads are released together by a barrier; each uses its own HTTP connection.
"""

from __future__ import annotations

import copy
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from revenueos_testlib import Api, Db, body_json, new_key, new_marker, valid_goal_body

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance, pytest.mark.concurrency]

N = int(os.environ.get("REVENUEOS_CONCURRENCY_N", "16"))


def _fire(api: Api, bodies: list[dict], key: str) -> list[httpx.Response]:
    barrier = threading.Barrier(len(bodies))

    def one(body: dict) -> httpx.Response:
        with httpx.Client(timeout=30.0) as client:
            barrier.wait()
            return api.post_goal(body, key, client=client)

    with ThreadPoolExecutor(max_workers=len(bodies)) as pool:
        return list(pool.map(one, bodies))


def _check_identical_202_only(responses: list[httpx.Response]) -> list[httpx.Response]:
    """D-09: every identical concurrent request returns 202 (losers wait and replay the winner)."""
    statuses = [r.status_code for r in responses]
    assert all(s == 202 for s in statuses), f"D-09 requires 202 only for identical concurrent requests: {statuses}"
    return responses


def _check_conflicting(responses: list[httpx.Response]) -> list[httpx.Response]:
    """Distinct bodies under one key: one 202, every other request 409 idempotency_key_conflict, never 5xx."""
    statuses = [r.status_code for r in responses]
    assert all(s in (202, 409) for s in statuses), f"unexpected statuses (5xx = race not handled): {statuses}"
    conflicts = [r for r in responses if r.status_code == 409]
    for r in conflicts:
        assert body_json(r)["code"] == "idempotency_key_conflict", r.text[:300]
    bodies = [{k: v for k, v in body_json(r).items() if k != "request_id"} for r in conflicts]
    assert all(b == bodies[0] for b in bodies), "409 bodies must be identical apart from request_id (D-01)"
    winners = [r for r in responses if r.status_code == 202]
    assert winners, f"no request succeeded: {statuses}"
    return winners


def test_acc020_concurrent_identical_requests_create_exactly_one_goal(api_a: Api, db: Db) -> None:
    """ACC-020 (D-09): N parallel identical requests -> all 202, exactly one goal, one request row, one event."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    before = db.table_counts()
    winners = _check_identical_202_only(_fire(api_a, [copy.deepcopy(body) for _ in range(N)], key))
    goal_ids = {str(body_json(r)["goal_id"]) for r in winners}
    assert len({str(body_json(r)["event_id"]) for r in winners}) == 1, "replays must return the winner's event_id"
    assert len(goal_ids) == 1, f"race produced several goals: {goal_ids}"
    (goal_id,) = goal_ids
    assert db.count_rows_containing("goals", marker) == 1
    assert len(db.goal_requests_for_key(key)) == 1
    assert len(db.outbox_for_aggregate(goal_id)) == 1
    after = db.table_counts()
    assert {k: after[k] - before[k] for k in after if after[k] != before[k]} == {  # nothing in any other table of WRITE_TABLES
        "goals": 1, "goal_requests": 1, "outbox_events": 1, "domain_events": 1}


def test_acc021_concurrent_different_bodies_same_key_one_winner(api_a: Api, db: Db) -> None:
    """ACC-021: N parallel requests, same key, distinct bodies -> one goal; others 409."""
    key = new_key()
    markers = [new_marker() for _ in range(N)]
    before = db.table_counts()
    responses = _fire(api_a, [valid_goal_body(m) for m in markers], key)
    winners = _check_conflicting(responses)
    assert len({str(body_json(r)["goal_id"]) for r in winners}) == 1
    assert len(winners) == 1, "distinct bodies must not all succeed under one key"
    assert sum(db.count_rows_containing("goals", m) for m in markers) == 1
    assert len(db.goal_requests_for_key(key)) == 1
    after = db.table_counts()
    assert {k: after[k] - before[k] for k in after if after[k] != before[k]} == {  # nothing in any other table of WRITE_TABLES
        "goals": 1, "goal_requests": 1, "outbox_events": 1, "domain_events": 1}
