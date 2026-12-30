"""S03-SEC-47, -48 and S04-SEC-05: the scan of the Temporal histories can fail. Each case puts one thing that must not be there into a recorded history.

No server. ``history_problems`` runs at the end of every test that uses a ``Stage``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from temporalio.api.common.v1 import Payload
from temporalio.api.enums.v1 import EventType
from temporalio.api.history.v1 import HistoryEvent
from temporalio.client import WorkflowHistory

from security._temporal import MAX_PAYLOAD_BYTES, history_problems

pytestmark = [pytest.mark.security, pytest.mark.S03_SEC_47, pytest.mark.S03_SEC_48]
HISTORIES = sorted((Path(__file__).resolve().parents[3] / "packages/orchestrator/tests/histories").rglob("*.json"))
MARKER = "sec-s03-histscan-marker"


def _events(path: Path) -> list[HistoryEvent]:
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


def _patched(events: list[HistoryEvent], name: str = "s04-plan-1", *, attribute: str = "TemporalChangeVersion", more: str = "") -> None:
    """The two events that ``workflow.patched`` writes, as recorded from a real run."""
    marker = HistoryEvent(event_id=5, event_type=EventType.EVENT_TYPE_MARKER_RECORDED)
    marker.marker_recorded_event_attributes.marker_name = "core_patch"
    data = marker.marker_recorded_event_attributes.details["patch-data"].payloads
    data.append(_json(f'{{"id":{json.dumps(name)},"deprecated":false{more}}}'))
    names = HistoryEvent(event_id=6, event_type=EventType.EVENT_TYPE_UPSERT_WORKFLOW_SEARCH_ATTRIBUTES)
    fields = names.upsert_workflow_search_attributes_event_attributes.search_attributes.indexed_fields
    fields[attribute].CopyFrom(Payload(metadata={"encoding": b"json/plain", "type": b"KeywordList"}, data=json.dumps([name]).encode()))
    events += [marker, names]


def _other_marker(events: list[HistoryEvent]) -> None:
    _patched(events)
    events[-2].marker_recorded_event_attributes.marker_name = "core_local_activity"


def _second_payload(events: list[HistoryEvent]) -> None:
    _patched(events)
    events[-2].marker_recorded_event_attributes.details["patch-data"].payloads.append(_json("1"))


ANOTHER = "a marker that is not the one of a patch"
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
    **{f"patch-{n}": (lambda e, n=n: _patched(e, n), ANOTHER) for n in ("s04-plan-", "s04-plan-12345", "s05-plan-1", "sleep_first", "a title")},
    "patch-with-more": (lambda e: _patched(e, more=',"title":1'), ANOTHER),
    "patch-with-a-second-payload": (_second_payload, ANOTHER),
    "another-marker": (_other_marker, ANOTHER),
    "patch-name-in-another-attribute": (lambda e: _patched(e, attribute="Goal"), "search_attributes is set"),
    "patch-name-of-another-form": (lambda e: _patched(e, "a title"), "search_attributes is set"),
    "agent-worker-x": (lambda e: setattr(e[0].workflow_execution_started_event_attributes, "identity", "revenueos-agent-worker-x"),
                       "identity 'revenueos-agent-worker-x'"),
    "failure-text-of-a-cause": (lambda e: _failure(e, "value 'x' [SQL: SELECT 1]"), "failure text"),
}


def test_the_recorded_histories_pass() -> None:
    assert len(HISTORIES) >= 8
    assert {str(p): found for p in HISTORIES if (found := history_problems(_events(p), markers=[MARKER]))} == {}


@pytest.mark.parametrize("case", CASES)
def test_the_scan_finds(case: str) -> None:
    change, want = CASES[case]
    # the only recorded history with a failed activity that did not end in a time-out
    events = _events(next(p for p in HISTORIES if p.parts[-2:] == ("0.5.0", "parked.json")))
    assert history_problems(events, markers=[MARKER]) == []
    change(events)
    found = history_problems(events, markers=[MARKER])
    assert any(want in f for f in found), found


@pytest.mark.S04_SEC_05
def test_the_scan_allows_what_a_patch_of_a_turn_writes() -> None:
    events = _events(HISTORIES[0])
    _patched(events)
    _patched(events, "s04-plan-9999")
    assert history_problems(events, markers=[MARKER]) == []
    assert history_problems(events, markers=["s04-plan-1"]), "the search for secrets does not look into it"
