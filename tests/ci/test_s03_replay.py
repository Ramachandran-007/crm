"""S03-SEC-24 (GATE, W7): every recorded history replays against the workflow code of this tree; an incompatible change does not.

No server and no database. That a recorded file is never changed or removed is checked in ``test_s03_source_checks.py``.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from temporalio import workflow
from temporalio.client import WorkflowHistory
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Replayer, UnsandboxedWorkflowRunner
from temporalio.workflow import NondeterminismError

from revenueos_contracts import GoalRef
from revenueos_orchestrator.goal_workflow import GoalWorkflow

pytestmark = [pytest.mark.ci_check, pytest.mark.security, pytest.mark.S03_SEC_24]
HISTORIES = Path(__file__).resolve().parents[2] / "packages/orchestrator/tests/histories"
CASES = {"normal", "pause_resume", "cancel", "outside_cancel", "deadline", "retry", "parked", "continue_as_new"}


@workflow.defn(name="GoalWorkflow")
class WaitsFirst(GoalWorkflow):
    """An incompatible change: a new command before all others."""

    @workflow.run
    async def run(self, goal: GoalRef) -> None:
        await workflow.sleep(timedelta(seconds=5))
        await super().run(goal)


@workflow.defn(name="GoalWorkflow")
class WaitsFirstPatched(GoalWorkflow):
    """The same change, made as design section 10 asks for."""

    @workflow.run
    async def run(self, goal: GoalRef) -> None:
        if workflow.patched("qa-waits-first"):
            await workflow.sleep(timedelta(seconds=5))
        await super().run(goal)


def replay(history: dict[str, Any], code: type, **options: Any) -> None:
    asyncio.run(Replayer(workflows=[code], data_converter=pydantic_data_converter, **options).replay_workflow(
        WorkflowHistory.from_json("goal/replayed", history)))


def _files() -> dict[str, dict[str, Any]]:
    return {f"{p.parent.name}/{p.stem}": json.loads(p.read_text(encoding="utf-8")) for p in sorted(HISTORIES.rglob("*.json"))}


def test_every_history_replays() -> None:
    """In the sandbox, as in the worker."""
    files = _files()
    assert {name.split("/")[1] for name in files} >= CASES, "a recorded case is missing"
    for history in files.values():
        replay(history, GoalWorkflow)


def test_an_incompatible_change_fails_for_every_history_and_a_patched_one_passes() -> None:
    for name, history in _files().items():
        with pytest.raises(NondeterminismError):
            replay(history, WaitsFirst, workflow_runner=UnsandboxedWorkflowRunner())
            pytest.fail(f"{name} replayed")
        replay(history, WaitsFirstPatched, workflow_runner=UnsandboxedWorkflowRunner())


def test_a_changed_history_does_not_replay() -> None:
    history = _files()["0.5.0/normal"]
    asked = [e["activityTaskScheduledEventAttributes"] for e in history["events"] if "activityTaskScheduledEventAttributes" in e]
    assert asked[0]["activityType"]["name"] == "read_goal"
    asked[0]["activityType"]["name"] = "start_planning"
    with pytest.raises(NondeterminismError):
        replay(history, GoalWorkflow)
