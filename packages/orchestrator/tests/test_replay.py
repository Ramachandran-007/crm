"""W7: every recorded history replays against the present workflow (S03 design section 10, S04 design section 15). No server,
no database."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from itertools import pairwise
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import s03_workflow
from changed_workflows import OneMoreStep, PatchedStep
from history_rules import problems
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer
from temporalio.workflow import NondeterminismError

from revenueos_contracts import NOT_STARTED_WAIT_SECONDS, goal_workflow_id
from revenueos_orchestrator.failures import DATA_CONVERTER
from revenueos_orchestrator.goal_workflow import GoalWorkflow
from revenueos_orchestrator.timers import GoalTimers, set_timers

ROOT = Path(__file__).parent / "histories"
FILES = sorted(ROOT.rglob("*.json"))
CASES = {"normal", "pause_resume", "cancel", "outside_cancel", "deadline", "retry", "parked", "continue_as_new"}
S04 = {"plan_and_tasks", "invalid_twice", "budget_pause_and_resume", "budget_expired", "plan_too_expensive", "pause_in_call",
       "heartbeat_lost", "taken_over", "cancelled_with_open_call"}  # fmt: skip
OF_S03 = [p for p in FILES if p.parent.name == "0.5.0"]
OF_S04 = [p for p in FILES if p.parent.name == "0.6.0"]


def replay(path: Path, workflow: type) -> None:
    history = WorkflowHistory.from_json(goal_workflow_id(uuid4(), uuid4()), path.read_text(encoding="utf-8"))
    asyncio.run(Replayer(workflows=[workflow], data_converter=DATA_CONVERTER).replay_workflow(history))


def test_every_case_is_there() -> None:
    assert {p.stem for p in OF_S03} >= CASES and {p.stem for p in OF_S04} >= S04


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_replays_with_any_timers(path: Path) -> None:
    """The recording used 2 s; a worker uses an hour."""
    for timers in (GoalTimers(), GoalTimers(read_interval_ms=1, park_ms=1)):
        set_timers(timers)
        replay(path, GoalWorkflow)


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_holds_only_what_is_allowed(path: Path) -> None:
    assert problems(path.read_text(encoding="utf-8")) == []


def _payload(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return {"metadata": {"encoding": "anNvbi9wbGFpbg=="}, "data": base64.b64encode(raw).decode()}


@pytest.mark.parametrize(("node", "found"), [
    ({"failure": {"message": "activity_failed", "stackTrace": "File x, line 1"}}, ["a stack trace"]),
    ({"failure": {"message": "synthetic text"}}, ["a failure with a text of its own"]),
    ({"lastFailure": {"message": "synthetic text"}}, ["a failure with a text of its own"]),
    ({"failure": {"message": "activity_failed", "cause": {"message": ""}}}, ["a failure with a cause"]),
    ({"input": {"payloads": [_payload({"phase": "two words"})]}}, ["a payload with a text"]),
    ({"input": {"payloads": [_payload({"phase": "x" * 65})]}}, ["a payload with a text"]),
    ({"result": _payload({"outcome": "used", "amount": 5})}, ["payload fields ['amount']"]),
    ({"result": _payload("used")}, ["a payload that is neither an object nor a number"]),
    ({"result": _payload(["used"])}, ["a payload that is neither an object nor a number"]),
    ({"result": _payload(b" " * 1_024 + b"1")}, ["a payload of more than 1 KB"]),
    ({"details": _payload({"id": "another-patch", "deprecated": False})}, ["payload fields ['deprecated', 'id']"]),
    ({"details": _payload({"id": "s04-plan-1", "deprecated": True})}, ["payload fields ['deprecated', 'id']"]),
    ({"searchAttributes": _payload(["s04-plan-1", "another-patch"])}, ["a payload that is neither an object nor a number"]),
    ({"failure": {"message": "synthetic text", "cause": {"stackTrace": "x"}}},
     ["a failure with a cause", "a failure with a text of its own", "a stack trace"]),
])  # fmt: skip
def test_the_rules_find_what_is_not_allowed(node: dict[str, Any], found: list[str]) -> None:
    allowed = [{"failure": {"message": "activity_failed", "stackTrace": ""}}, {"result": _payload({"outcome": "used", "run_no": 1})},
               {"result": _payload(3)}, {"details": _payload({"id": "s04-plan-1", "deprecated": False})}]  # fmt: skip
    assert problems(json.dumps({"events": allowed})) == []
    assert problems(json.dumps({"events": [*allowed, {"attributes": node}]})) == found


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


def asked(case: str) -> list[str]:
    """The activities that the workflow asked for, in order."""
    events = json.loads((ROOT / "0.6.0" / f"{case}.json").read_text())["events"]
    return [e["activityTaskScheduledEventAttributes"]["activityType"]["name"] for e in events if "activityTaskScheduledEventAttributes" in e]


def test_the_cases_of_s04_are_what_they_say() -> None:
    text = {p.stem: p.read_text() for p in OF_S04}
    ends = {c: json.loads(t)["events"][-1]["eventType"] == "EVENT_TYPE_WORKFLOW_EXECUTION_COMPLETED" for c, t in text.items()}
    assert {c for c, over in ends.items() if over} == {"budget_expired", "cancelled_with_open_call"}
    calls = {c: asked(c).count("call_model") for c in S04}
    # The two older budget cases were recorded before a plan that costs too much paused the goal: ``use_run`` refused it, and the
    # next reservation found no money. Such an answer is still possible for a plan with another fault.
    assert calls == {"plan_and_tasks": 5, "invalid_twice": 2, "budget_pause_and_resume": 6, "budget_expired": 1, "plan_too_expensive": 5,
                     "pause_in_call": 6, "heartbeat_lost": 6, "taken_over": 5, "cancelled_with_open_call": 1}  # fmt: skip
    assert {c for c in S04 if "synthetic_step" in asked(c)} == {"taken_over"}
    assert {c for c in S04 if "expire_budget_pause" in asked(c)} == {"budget_expired", "budget_pause_and_resume", "plan_too_expensive"}
    assert {c for c in S04 if "activity Heartbeat timeout" in text[c]} == {"heartbeat_lost"}
    assert all("fail_goal" not in asked(c) for c in S04)


# Events of one run; Temporal ends the run there. ``limit.historyCount.error`` in common/dynamicconfig/constants.go of server 1.32.3,
# which is in the pinned image (temporal 1.10.2). We do not change the default. Read it again when the image changes. The same
# file has 4,096 events for the suggestion to continue as new, which comes long before.
HISTORY_LIMIT = 51_200
LEAST_EVENTS_OF_A_TURN = 6  # its read (scheduled, started, completed) and the workflow task that follows from it


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_the_number_in_the_patch_name_has_at_most_four_digits(path: Path) -> None:
    """Only turns of S03 are counted, in one run: the first turn of S04 stops the count, and a run that continues as new starts
    again at 1. So the number is never above the turns that fit into one history."""
    assert HISTORY_LIMIT // LEAST_EVENTS_OF_A_TURN + 1 <= 9_999
    events = json.loads(path.read_text())["events"]
    reads = [n for n, e in enumerate(events)
             if e.get("activityTaskScheduledEventAttributes", {}).get("activityType", {}).get("name") == "read_goal"]  # fmt: skip
    assert reads and min((b - a for a, b in pairwise(reads)), default=99) >= LEAST_EVENTS_OF_A_TURN
    names = set(re.findall(r"s04-plan-\d+", base64_texts(events)))
    if path.parent.name == "0.5.0":
        assert names == set()
    else:
        assert len(names) == 1 and (path.stem == "taken_over" or names == {"s04-plan-1"})


def base64_texts(events: list[Any]) -> str:
    """The markers of a history, decoded."""
    details = [e["markerRecordedEventAttributes"]["details"] for e in events if "markerRecordedEventAttributes" in e]
    return " ".join(base64.b64decode(p["data"]).decode() for d in details for v in d.values() for p in v["payloads"])


@pytest.mark.parametrize("path", OF_S04, ids=lambda p: p.stem)
def test_the_workflow_of_s03_cannot_go_on_with_a_history_of_s04(path: Path) -> None:
    """Going back fails loudly and does nothing (section 15, point 6)."""
    with pytest.raises(NondeterminismError):
        replay(path, s03_workflow.GoalWorkflow)


@pytest.mark.parametrize("path", OF_S03, ids=lambda p: p.stem)
def test_the_copy_of_the_s03_workflow_is_right(path: Path) -> None:
    replay(path, s03_workflow.GoalWorkflow)


def test_the_time_after_a_call_that_nobody_claimed_is_the_one_in_the_contract() -> None:
    assert GoalTimers().park_ms == NOT_STARTED_WAIT_SECONDS * 1000


@pytest.mark.parametrize("case", ("0.5.0/normal", "0.6.0/plan_and_tasks"))
def test_an_incompatible_change_fails_and_a_patched_one_passes(case: str) -> None:
    path = ROOT / f"{case}.json"
    with pytest.raises(NondeterminismError):
        replay(path, OneMoreStep)
    replay(path, PatchedStep)
