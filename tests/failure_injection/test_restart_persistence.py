"""FI-010: accepted goal survives an API + PostgreSQL restart.

Blueprint §16.3 day 10, §19.4 row "Restart container and API"; kickoff EXIT S01
"restart preserves data".

Automated path: set REVENUEOS_RESTART_CMD to a command that restarts BOTH the API
and PostgreSQL and returns when the restart has been issued, e.g.

    REVENUEOS_RESTART_CMD="docker compose -f infra/local/compose.yaml restart postgres api"

The command is split with shlex and run WITHOUT a shell (wrap pipelines in a
script). After it exits 0 the test polls GET /health/ready until 200 (timeout
REVENUEOS_RESTART_TIMEOUT_S, default 180 s) and then re-reads the goal.

Manual path (evidence for S01_GATE when compose is unavailable): see
docs/evidence/S01_TEST_PLAN.md §7.2.
"""

from __future__ import annotations

import shlex
import subprocess
import time

import httpx
import pytest

from revenueos_testlib import Api, Db, body_json, create_goal, snapshot

pytestmark = [pytest.mark.needs_impl, pytest.mark.restart]


def _wait_ready(api: Api, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    last = "no response"
    while time.monotonic() < deadline:
        try:
            r = api.get("/health/ready")
            if r.status_code == 200:
                return
            last = f"{r.status_code}"
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        time.sleep(2)
    raise AssertionError(f"API not ready {timeout_s}s after restart (last: {last})")


@pytest.mark.requires_env("REVENUEOS_RESTART_CMD")
def test_fi010_goal_readable_after_api_and_db_restart(env, api_a: Api, api_b: Api, db: Db) -> None:
    """FI-010: create goal, restart API+DB, same goal readable with same status; rows unchanged; isolation kept.
    REVENUEOS_RESTART_CMD unset -> skip (dev) / FAIL (gate mode, SR-06); manual procedure in test plan §7.2."""
    goal = create_goal(api_a, db)
    before = snapshot(db, goal.goal_id, goal.key)
    before.pop("counts")
    before.pop("outbox")  # a relay may legitimately mark it published; checked by count below

    proc = subprocess.run(shlex.split(env.restart_cmd), capture_output=True, text=True, timeout=env.restart_timeout_s)
    assert proc.returncode == 0, f"restart command failed ({proc.returncode}): {proc.stderr[-1000:]}"
    _wait_ready(api_a, env.restart_timeout_s)

    resp = api_a.get_goal(goal.goal_id)
    assert resp.status_code == 200, resp.text[:300]
    data = body_json(resp)
    assert str(data.get("goal_id", data.get("id"))) == goal.goal_id
    assert data.get("status") == "accepted"

    after = snapshot(db, goal.goal_id, goal.key)
    after.pop("counts")
    after.pop("outbox")
    assert after == before, "goal/goal_requests rows changed across restart"
    assert len(db.outbox_for_aggregate(goal.goal_id)) == 1, "outbox event lost or duplicated across restart"

    replay = api_a.post_goal(goal.body, goal.key)
    assert replay.status_code == 202 and str(body_json(replay)["goal_id"]) == goal.goal_id
    assert api_b.get_goal(goal.goal_id).status_code == 404
