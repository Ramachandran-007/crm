"""Facts for the pure tests: everything allowed, and one thing changed at a time."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from revenueos_contracts import PlanV1, read_plan_answer

from revenueos_policy import Facts, RunFacts, load_release

NOW = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
RELEASE = load_release()
OWNER = ("business_owner",)
BOTH = ("read_goal_summary", "read_synthetic_accounts")


def task(no: int = 1, agent: str = "research", tools: tuple[str, ...] = BOTH, calls: int = 3) -> dict[str, Any]:
    return {"no": no, "agent": agent, "depends_on": [], "tools": list(tools), "max_calls": calls, "evidence": ["goal_summary"]}


def plan(*tasks: dict[str, Any]) -> PlanV1:
    answer = read_plan_answer(json.dumps({"kind": "plan", "tasks": list(tasks)}).encode())
    assert isinstance(answer, PlanV1), answer
    return answer


def run_facts(of: str = "research", *, phase: Any = "task:1:1", **over: Any) -> RunFacts:
    released = RELEASE.agents[of]
    values: dict[str, Any] = {
        "phase": phase, "agent": of, "agent_version": released.version, "model_id": released.model_id,
        "prompt_revision": released.prompt_revision, "release_hash": RELEASE.sha256, "expires_at": NOW + timedelta(seconds=1),
    }  # fmt: skip
    return RunFacts(**values | over)


def facts(**over: Any) -> Facts:
    values: dict[str, Any] = {
        "run": run_facts(), "db_now": NOW, "tenant_active": True, "held": False, "goal_status": "running",
        "seconds_left": 1, "requested_roles": OWNER, "plan": plan(task()),
        "tool": "read_synthetic_accounts", "arguments": {"limit": 5},
    }  # fmt: skip
    return Facts(**values | over)
