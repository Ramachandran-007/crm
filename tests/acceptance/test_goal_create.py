"""ACC-001..ACC-005: valid goal creation, row evidence, owner read.

Blueprint §10.2, §19.3 items 4-5, §19.4 row "New goal"; kickoff EXIT S01 "Valid POST returns 202".
"""

from __future__ import annotations

import re

import pytest

from revenueos_testlib import (
    GOAL_CREATED_EVENT_TYPE,
    SCHEMA,
    Api,
    Db,
    body_json,
    is_uuid,
    new_key,
    new_marker,
    valid_goal_body,
)

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance]


def test_acc001_valid_post_returns_202_goal_accepted(api_a: Api, db: Db) -> None:
    """ACC-001: valid POST /v1/goals -> 202 with the D-10 GoalAcceptedV1 body."""
    resp = api_a.post_goal(valid_goal_body(new_marker()), new_key())
    assert resp.status_code == 202, resp.text[:500]
    data = body_json(resp)
    assert is_uuid(data.get("goal_id")), data
    assert data.get("status") == "accepted", data
    assert data.get("outbound_enabled") is False, data
    assert is_uuid(data.get("event_id")), data
    # D-10: exact 202 shape; ``next`` is the structured poll object, never free text.
    assert set(data) == {"goal_id", "status", "event_id", "outbound_enabled", "next"}, sorted(data)
    assert data["next"] == {"action": "poll", "href": f"/v1/goals/{data['goal_id']}"}, data["next"]


def test_acc002_exactly_one_goal_request_and_outbox_row(api_a: Api, db: Db, env) -> None:
    """ACC-002: one goals row, one goal_requests row, one goal.created outbox row, same tenant."""
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    resp = api_a.post_goal(valid_goal_body(marker), key)
    assert resp.status_code == 202, resp.text[:500]
    data = body_json(resp)
    goal_id = str(data["goal_id"])

    after = db.table_counts()
    assert {k: after[k] - before[k] for k in after if after[k] != before[k]} == {  # nothing in any other table of WRITE_TABLES
        "goals": 1, "goal_requests": 1, "outbox_events": 1, "domain_events": 1}

    assert db.count_rows_containing("goals", marker) == 1
    goal = db.goal_row(goal_id)
    assert goal is not None
    tenant_id = str(goal[SCHEMA["goals"]["tenant_id"]])
    assert goal.get(SCHEMA["goals"]["status"]) == "accepted", goal

    reqs = db.goal_requests_for_key(key)
    assert len(reqs) == 1, reqs
    r = SCHEMA["goal_requests"]
    assert str(reqs[0][r["goal_id"]]) == goal_id
    assert str(reqs[0][r["tenant_id"]]) == tenant_id
    fp = reqs[0][r["request_fingerprint"]]
    assert isinstance(fp, str) and re.fullmatch(r"[0-9a-f]{64}", fp), "request_fingerprint must be stored (64 hex)"
    assert reqs[0][r["response_status"]] == 202
    summary = reqs[0][r["response_summary"]]
    assert isinstance(summary, dict) and str(summary.get("goal_id")) == goal_id, summary

    events = db.outbox_for_aggregate(goal_id)
    assert len(events) == 1, events
    o = SCHEMA["outbox_events"]
    assert events[0][o["event_type"]] == GOAL_CREATED_EVENT_TYPE
    assert str(events[0][o["tenant_id"]]) == tenant_id
    assert str(data["event_id"]) in str(events[0]), "response event_id must identify the committed outbox event"


def test_acc003_event_payload_has_no_credentials(api_a: Api, db: Db, env) -> None:
    """ACC-003: the outbox event never stores the bearer token / Authorization value."""
    resp = api_a.post_goal(valid_goal_body(new_marker()), new_key())
    assert resp.status_code == 202
    events = db.outbox_for_aggregate(str(body_json(resp)["goal_id"]))
    assert len(events) == 1
    assert env.token_a not in str(events[0])
    assert "Bearer" not in str(events[0])


def test_acc004_owner_can_read_goal(api_a: Api, goal_a) -> None:
    """ACC-004: GET /v1/goals/{id} by the owning tenant -> 200 with id and status."""
    resp = api_a.get_goal(goal_a.goal_id)
    assert resp.status_code == 200, resp.text[:500]
    data = body_json(resp)
    assert str(data.get("goal_id", data.get("id"))) == goal_a.goal_id, data
    assert data.get("status") == "accepted", data


def test_acc005_goal_tenant_comes_from_principal(api_a: Api, api_b: Api, db: Db, goal_a, goal_b) -> None:
    """ACC-005: goals created by different principals land in different tenants."""
    assert goal_a.tenant_id != goal_b.tenant_id
