"""ACC-010..ACC-014: idempotent replay, canonical hashing, conflict, cross-tenant key scope.

Blueprint §10.2 idempotency semantics, §19.4 rows "Retry same request" and
"Same key changed body"; kickoff EXIT S01 "replay does not duplicate; conflicting key returns 409".
"""

from __future__ import annotations

import copy
import json

import pytest

from revenueos_testlib import (
    Api,
    Db,
    assert_error_v1,
    body_json,
    reorder,
    snapshot,
)

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance]


def test_acc010_replay_same_key_same_body_returns_original(api_a: Api, db: Db, goal_a) -> None:
    """ACC-010: same key + same body -> 202, same goal_id/event_id, no extra rows."""
    before = snapshot(db, goal_a.goal_id, goal_a.key)
    resp = api_a.post_goal(goal_a.body, goal_a.key)
    assert resp.status_code == 202, resp.text[:500]
    data = body_json(resp)
    assert str(data["goal_id"]) == goal_a.goal_id
    assert str(data.get("event_id")) == str(goal_a.event_id)
    assert snapshot(db, goal_a.goal_id, goal_a.key) == before
    assert len(db.outbox_for_aggregate(goal_a.goal_id)) == 1


def test_acc011_replay_with_reordered_keys_is_same_request(api_a: Api, db: Db, goal_a) -> None:
    """ACC-011: canonical hash ignores key order and whitespace -> replay, not conflict."""
    before = snapshot(db, goal_a.goal_id, goal_a.key)
    raw = json.dumps(reorder(goal_a.body), indent=4).encode()
    resp = api_a.post_goal(raw=raw, key=goal_a.key)
    assert resp.status_code == 202, resp.text[:500]
    assert str(body_json(resp)["goal_id"]) == goal_a.goal_id
    assert snapshot(db, goal_a.goal_id, goal_a.key) == before


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda b: b.__setitem__("intent", b["intent"] + " changed"), id="intent"),
        pytest.param(lambda b: b["success"].__setitem__("qualified_accounts", 31), id="nested-number"),
        pytest.param(lambda b: b["execution"].__setitem__("currency", "USD"), id="nested-string"),
    ],
)
def test_acc012_same_key_changed_body_is_409_without_mutation(api_a: Api, db: Db, goal_a, mutate) -> None:
    """ACC-012: same key + different canonical body -> 409 idempotency_key_conflict, nothing changes."""
    changed = copy.deepcopy(goal_a.body)
    mutate(changed)
    before = snapshot(db, goal_a.goal_id, goal_a.key)
    resp = api_a.post_goal(changed, goal_a.key)
    assert_error_v1(resp, 409, "idempotency_key_conflict")
    assert snapshot(db, goal_a.goal_id, goal_a.key) == before


def test_acc013_conflict_does_not_poison_original_replay(api_a: Api, db: Db, goal_a) -> None:
    """ACC-013: after a 409, the original body still replays to the original goal."""
    changed = copy.deepcopy(goal_a.body)
    changed["intent"] += " v2"
    assert api_a.post_goal(changed, goal_a.key).status_code == 409
    resp = api_a.post_goal(goal_a.body, goal_a.key)
    assert resp.status_code == 202
    assert str(body_json(resp)["goal_id"]) == goal_a.goal_id
    assert len(db.goal_requests_for_key(goal_a.key)) == 1


def test_acc014_same_key_two_tenants_creates_independent_goals(api_b: Api, db: Db, goal_a) -> None:
    """ACC-014: idempotency scope is per tenant; tenant B reusing A's key+body gets its own goal."""
    resp = api_b.post_goal(goal_a.body, goal_a.key)
    assert resp.status_code == 202, resp.text[:500]
    goal_b_id = str(body_json(resp)["goal_id"])
    assert goal_b_id != goal_a.goal_id
    tenant_b = db.goal_tenant(goal_b_id)
    assert tenant_b and tenant_b != goal_a.tenant_id
    reqs = db.goal_requests_for_key(goal_a.key)
    assert len(reqs) == 2, reqs
    assert len(db.outbox_for_aggregate(goal_a.goal_id)) == 1
    assert len(db.outbox_for_aggregate(goal_b_id)) == 1
