"""S01-SEC-70 (FI-003, D-12): the fault hook cannot be triggered by a request. e2e, normal API.

S01_SECURITY_TEST_LIST §4.14. The boot-time side of D-12 (refusal outside test, module not
imported) is in ``test_profile_safety.py``.
"""

from __future__ import annotations

import json

import pytest

pytestmark = [pytest.mark.security, pytest.mark.needs_impl]

FAULT = "after_goal_insert"


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


@sec(70)
def test_fault_not_request_triggerable(env, db, principals) -> None:
    """S01-SEC-70 (FI-003, D-12): fault headers / query param on the NORMAL API are ignored (202 and
    exactly one goal, request row and event); a ``fault`` body field is a 422 (unknown field)."""
    import httpx

    from revenueos_testlib import Api, assert_no_write, body_json, new_key, valid_goal_body

    from ._rows import new_marker

    api = Api(env.api_url, principals.p_a1)
    for headers, params in (
        ({"X-Fault-Inject": FAULT}, None),
        ({"X-Revenueos-Fault-Inject": FAULT}, None),
        ({}, {"fault": FAULT}),
    ):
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
    body["fault"] = FAULT
    before = db.table_counts()
    r = api.post_goal(body, key)
    assert r.status_code == 422 and r.json()["code"] == "validation_failed", r.text[:200]
    assert_no_write(db, before, marker=marker, key=key)
