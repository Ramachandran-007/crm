"""W7: every recorded history replays against the present workflow (design section 10). No server, no database."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest
from changed_workflows import OneMoreStep, PatchedStep
from history_rules import problems
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer
from temporalio.workflow import NondeterminismError

from revenueos_contracts import goal_workflow_id
from revenueos_orchestrator.failures import DATA_CONVERTER
from revenueos_orchestrator.goal_workflow import GoalWorkflow
from revenueos_orchestrator.timers import GoalTimers, set_timers

ROOT = Path(__file__).parent / "histories"
FILES = sorted(ROOT.rglob("*.json"))
CASES = {"normal", "pause_resume", "cancel", "outside_cancel", "deadline", "retry", "parked", "continue_as_new"}


def replay(path: Path, workflow: type) -> None:
    history = WorkflowHistory.from_json(goal_workflow_id(uuid4(), uuid4()), path.read_text(encoding="utf-8"))
    asyncio.run(Replayer(workflows=[workflow], data_converter=DATA_CONVERTER).replay_workflow(history))


def test_every_case_is_there() -> None:
    assert {p.stem for p in (ROOT / "0.5.0").iterdir()} >= CASES


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_replays_with_any_timers(path: Path) -> None:
    """The recording used 2 s; a worker uses an hour."""
    for timers in (GoalTimers(), GoalTimers(read_interval_ms=1, park_ms=1)):
        set_timers(timers)
        replay(path, GoalWorkflow)


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_holds_only_what_is_allowed(path: Path) -> None:
    assert problems(path.read_text(encoding="utf-8")) == []


def test_the_cases_are_what_they_say() -> None:
    def events(case: str) -> list[str]:
        return [e["eventType"].removeprefix("EVENT_TYPE_") for e in json.loads((ROOT / "0.5.0" / f"{case}.json").read_text())["events"]]

    text = {c: (ROOT / "0.5.0" / f"{c}.json").read_text() for c in CASES}
    assert "ACTIVITY_TASK_FAILED" in events("parked") and '"attempt": 10' in text["parked"]
    assert '"attempt": 2' in text["retry"] and '"activity_failed"' in text["retry"]
    assert events("continue_as_new")[-1] == "WORKFLOW_EXECUTION_CONTINUED_AS_NEW"
    assert events("outside_cancel")[-1] == "WORKFLOW_EXECUTION_CANCELED"
    assert events("cancel")[-1] == events("deadline")[-1] == "WORKFLOW_EXECUTION_COMPLETED"
    assert '"fail_goal"' in text["deadline"] and '"fail_goal"' not in text["cancel"]


def test_an_incompatible_change_fails_and_a_patched_one_passes() -> None:
    path = ROOT / "0.5.0" / "normal.json"
    with pytest.raises(NondeterminismError):
        replay(path, OneMoreStep)
    replay(path, PatchedStep)
