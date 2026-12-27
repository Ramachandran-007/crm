"""S03-SEC-47, -48: the scan of the Temporal histories can fail. Each case puts one thing that must not be there into a recorded history.

No server. ``history_problems`` runs at the end of every test that uses a ``Stage``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from temporalio.api.common.v1 import Payload
from temporalio.api.history.v1 import HistoryEvent
from temporalio.client import WorkflowHistory

from security._temporal import MAX_PAYLOAD_BYTES, history_problems

pytestmark = [pytest.mark.security, pytest.mark.S03_SEC_47, pytest.mark.S03_SEC_48]
HISTORIES = sorted((Path(__file__).resolve().parents[3] / "packages/orchestrator/tests/histories").rglob("*.json"))
MARKER = "sec-s03-histscan-marker"


def _events(name: str) -> list[HistoryEvent]:
    path = next(p for p in HISTORIES if p.stem == name)
    return list(WorkflowHistory.from_json("goal/scanned", path.read_text(encoding="utf-8")).events)


def _json(data: str) -> Payload:
    return Payload(metadata={"encoding": b"json/plain"}, data=data.encode())


def _input(events: list[HistoryEvent], data: str) -> None:
    events[0].workflow_execution_started_event_attributes.input.payloads[0].CopyFrom(_json(data))


def _failure(events: list[HistoryEvent], text: str) -> None:
    failed = next(e for e in events if e.HasField("activity_task_failed_event_attributes"))
    failed.activity_task_failed_event_attributes.failure.cause.message = text


def _memo(events: list[HistoryEvent]) -> None:
    events[0].workflow_execution_started_event_attributes.memo.fields["note"].CopyFrom(_json("1"))


def _search_attribute(events: list[HistoryEvent]) -> None:
    events[0].workflow_execution_started_event_attributes.search_attributes.indexed_fields["Goal"].CopyFrom(_json("1"))


def _result(events: list[HistoryEvent], data: str) -> None:
    done = next(e for e in events if e.HasField("activity_task_completed_event_attributes"))
    done.activity_task_completed_event_attributes.result.payloads.append(_json(data))


CASES: dict[str, tuple[Callable[[list[HistoryEvent]], None], str]] = {
    "field": (lambda e: _input(e, '{"original_intent": 1}'), "field 'original_intent'"),
    "nested-field": (lambda e: _input(e, '{"goal_id": [{"email": 1}]}'), "field 'email'"),
    "second-payload-of-a-result": (lambda e: _result(e, '{"title": 1}'), "field 'title'"),
    "size": (lambda e: _input(e, "1" * (MAX_PAYLOAD_BYTES + 1)), f"payload of {MAX_PAYLOAD_BYTES + 1} bytes"),
    "text": (lambda e: _input(e, '"a sentence\\nof somebody"'), "text 'a sentence"),
    "not-json": (lambda e: _input(e, "a sentence"), "a payload that is not JSON"),
    "identity": (lambda e: setattr(e[0].workflow_execution_started_event_attributes, "identity", "4711@computer"), "identity '4711@computer'"),
    "memo": (_memo, "memo is set"),
    "search-attribute": (_search_attribute, "search_attributes is set"),
    "marker": (lambda e: _input(e, f'"{MARKER}"'), "a marker or secret is in it"),
    "failure-text-of-a-cause": (lambda e: _failure(e, "value 'x' [SQL: SELECT 1]"), "failure text"),
}


def test_the_recorded_histories_pass() -> None:
    assert len(HISTORIES) >= 8
    assert {p.stem: found for p in HISTORIES if (found := history_problems(_events(p.stem), markers=[MARKER]))} == {}


@pytest.mark.parametrize("case", CASES)
def test_the_scan_finds(case: str) -> None:
    change, want = CASES[case]
    # the only recorded history with a failed activity that did not end in a time-out
    events = _events("parked")
    assert history_problems(events, markers=[MARKER]) == []
    change(events)
    found = history_problems(events, markers=[MARKER])
    assert any(want in f for f in found), found
