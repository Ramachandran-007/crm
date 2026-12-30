"""Durable workflows (0.5.0): system events, resume to ``accepted`` (D-55), workflow ID and types.
Extended in 0.6.0: the system events of S04, ``goal.failed`` from ``running`` and ``blocked`` (D-65), ``held``.

Rules: docs/architecture/S03_WORKFLOW_DESIGN.md §2.1, §4, §5, §9; docs/decisions/S03-ratified.md D-53 to D-60;
docs/architecture/S04_PLANNER_DESIGN.md §12.
"""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

import revenueos_contracts
from revenueos_contracts import (
    DELIVERY_PROBE_CONSUMER,
    EVENT_PAGE_DATA,
    GOAL_CHANGED_SIGNAL,
    GOAL_STATE_QUERY,
    GOAL_TASK_QUEUE,
    GOAL_WORKFLOW_ACTOR_ID,
    GOAL_WORKFLOW_TYPE,
    MAX_ROW_VERSION,
    NOT_THIS_GOAL,
    RETIRED_CONSUMERS,
    SYNTHETIC_STEPS,
    SYSTEM_EVENT_TYPES,
    WORKFLOW_STARTER_CONSUMER,
    CommandReasonCode,
    EventEnvelopeV1,
    GoalActivity,
    GoalEventItemV1,
    GoalRef,
    GoalStatus,
    GoalTransitionInput,
    GoalWorkflowState,
    InvalidGoalWorkflowIdError,
    Snapshot,
    SnapshotOutcome,
    SyntheticStepInput,
    SystemReasonCode,
    can_transition,
    goal_workflow_id,
    parse_event_for_consumer,
    parse_goal_workflow_id,
    project_goal_event,
    system_event_allowed_from,
)

from .conftest import EXAMPLES_DIR

TENANT = UUID("0b6f5d3c-1111-4aaa-9bbb-000000000001")
GOAL = UUID("3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01")
WORKFLOW_ID = f"goal/{TENANT}/{GOAL}"
PLANNING, FAILED = "goal.planning_started", "goal.failed"
# 0.6.0: event -> (from, to, reasons). All of them are written by the system.
S04_EVENTS: dict[str, tuple[set[str], str, set[str]]] = {
    "goal.plan_accepted": ({"planning"}, "running", {"plan_accepted"}),
    "goal.blocked": ({"planning", "running"}, "blocked", {
        "clarification_needed", "plan_not_usable", "model_not_available", "context_too_large", "task_not_done"}),
    "goal.budget_paused": ({"planning", "running"}, "paused_budget", {"budget_not_available", "cost_overrun"}),
    "goal.budget_expired": ({"paused_budget"}, "cancelled", {"budget_pause_expired"}),
}
S04_REASONS = set().union(*[reasons for _, _, reasons in S04_EVENTS.values()])
SYSTEM_EVENTS = [PLANNING, FAILED, *S04_EVENTS]


def example(event_type: str) -> dict[str, Any]:
    return json.loads((EXAMPLES_DIR / f"event.{event_type.replace('.', '_')}.json").read_text(encoding="utf-8"))


def changed(event_type: str, envelope: dict[str, Any] | None = None, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = example(event_type)
    body.update(envelope or {})
    body["payload"].update(payload or {})
    return body


def dropped(event_type: str, name: str) -> dict[str, Any]:
    body = example(event_type)
    del body["payload"][name]
    return body


# ---- system events: refused ----------------------------------------------------------------

OTHER_STATUSES = {
    PLANNING: set(GoalStatus) - {GoalStatus.ACCEPTED},
    FAILED: set(GoalStatus) - {GoalStatus.ACCEPTED, GoalStatus.PLANNING, GoalStatus.PAUSED,
                               GoalStatus.RUNNING, GoalStatus.BLOCKED},  # the last two: D-65
}
BAD_EVENTS = {
    **{f"{t}-from-{s}": changed(t, payload={"from_status": s.value}) for t, bad in OTHER_STATUSES.items() for s in bad},
    **{f"{t}-by-{actor}": changed(t, {"actor_type": actor}) for t in (PLANNING, FAILED) for actor in ("human", "agent")},
    **{f"{t}-without-cause": changed(t, {"causation_id": None}) for t in (PLANNING, FAILED)},
    **{f"{t}-version-1": changed(t, {"aggregate_version": 1}) for t in (PLANNING, FAILED)},
    **{f"{t}-command-reason": changed(t, payload={"reason_code": "operator_request"}) for t in (PLANNING, FAILED)},
    **{f"{t}-error-text": changed(t, payload={"error": "connection refused"}) for t in (PLANNING, FAILED)},
    **{f"{t}-other-goal": changed(t, payload={"goal_id": str(TENANT)}) for t in (PLANNING, FAILED)},
    **{f"{t}-no-reason": dropped(t, "reason_code") for t in (PLANNING, FAILED)},
    "planning-to-running": changed(PLANNING, payload={"to_status": "running"}),
    "planning-deadline-reason": changed(PLANNING, payload={"reason_code": "deadline_passed"}),
    "failed-workflow-reason": changed(FAILED, payload={"reason_code": "workflow_started"}),
    "failed-technical-reason": changed(FAILED, payload={"reason_code": "activity_failed"}),
    "failed-to-cancelled": changed(FAILED, payload={"to_status": "cancelled"}),
    "completed-is-not-an-event": changed(FAILED, {"event_type": "goal.completed"}),
}


@pytest.mark.parametrize("name", list(BAD_EVENTS))
def test_a_wrong_system_event_is_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(BAD_EVENTS[name])
    if not name.endswith("-error-text"):  # a consumer drops an unknown payload field (D-29)
        with pytest.raises(ValidationError):
            parse_event_for_consumer(BAD_EVENTS[name], on_dropped_fields=lambda kind, n: None)


def test_a_command_event_cannot_carry_a_system_reason() -> None:
    for name in ("event.goal_paused.json", "event.goal_cancelled.json"):
        body = json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))
        for reason in SystemReasonCode:
            with pytest.raises(ValidationError):
                EventEnvelopeV1.model_validate({**body, "payload": {**body["payload"], "reason_code": reason}})


# ---- system events: accepted ------------------------------------------------------------------


@pytest.mark.parametrize("event_type", list(S04_EVENTS))
def test_s04_events_have_exactly_the_transitions_and_reasons_of_the_design(event_type: str) -> None:
    """Every status with every status and every reason, the ones of a command included."""
    sources, target, reasons = S04_EVENTS[event_type]
    allowed = set()
    for a, b, r in itertools.product(GoalStatus, GoalStatus, [*SystemReasonCode, *CommandReasonCode]):
        try:
            EventEnvelopeV1.model_validate(changed(event_type, payload={"from_status": a, "to_status": b, "reason_code": r}))
        except ValidationError:
            continue
        allowed.add((a.value, b.value, r.value))
    assert allowed == {(a, target, r) for a in sources for r in reasons}
    assert all(can_transition(a, b) for a, b, _ in allowed)


@pytest.mark.parametrize("event_type", list(S04_EVENTS))
@pytest.mark.parametrize("change", [
    {"actor_type": "human"}, {"actor_type": "agent"}, {"actor_id": "agent-worker"}, {"causation_id": None}, {"aggregate_version": 1},
    {"payload": {"goal_id": str(TENANT)}}, {"payload": {"limit_kind": "global_month"}}, {"payload": {"charged_minor": 410}},
    {"payload": {"plan": []}}, {"payload": {"detail": "text of a model"}},
], ids=str)
def test_s04_events_are_the_systems_and_hold_nothing_else(event_type: str, change: dict[str, Any]) -> None:
    body = changed(event_type, {k: v for k, v in change.items() if k != "payload"}, change.get("payload"))
    with pytest.raises(ValidationError):
        EventEnvelopeV1.model_validate(body)


@pytest.mark.parametrize("event_type", SYSTEM_EVENTS)
def test_example_is_valid_for_producer_consumer_and_page(event_type: str) -> None:
    body = example(event_type)
    event = EventEnvelopeV1.model_validate(body)
    assert event.model_dump(mode="json") == body
    assert (event.actor_type, event.actor_id) == ("system", GOAL_WORKFLOW_ACTOR_ID)
    calls: list[tuple[str, int]] = []
    assert parse_event_for_consumer(body, on_dropped_fields=lambda kind, n: calls.append((kind, n))) == event
    assert calls == []
    item = project_goal_event(event).model_dump(mode="json")
    assert item["data"] == {k: v for k, v in body["payload"].items() if k != "goal_id"}
    assert GOAL_WORKFLOW_ACTOR_ID not in json.dumps(item)


def test_failed_is_possible_from_exactly_five_statuses() -> None:
    for status in ("accepted", "planning", "paused", "running", "blocked"):  # D-56, D-65
        EventEnvelopeV1.model_validate(changed(FAILED, payload={"from_status": status}))


def test_system_reasons_are_closed_and_apart_from_command_reasons() -> None:
    assert {r.value for r in SystemReasonCode} == {"workflow_started", "deadline_passed"} | S04_REASONS
    assert not {r.value for r in SystemReasonCode} & {r.value for r in CommandReasonCode}
    assert set(SYSTEM_EVENTS) == SYSTEM_EVENT_TYPES


def test_system_transitions_come_from_the_payloads_and_fit_the_table() -> None:
    sources = {e: {s.value for s in GoalStatus if system_event_allowed_from(e, s)} for e in SYSTEM_EVENT_TYPES}
    assert sources == {PLANNING: {"accepted"}, FAILED: {"accepted", "planning", "paused", "running", "blocked"},
                       **{e: froms for e, (froms, _, _) in S04_EVENTS.items()}}
    targets = {PLANNING: "planning", FAILED: "failed", **{e: to for e, (_, to, _) in S04_EVENTS.items()}}
    for event_type, target in targets.items():
        assert all(can_transition(source, target) for source in sources[event_type])
    for other in ("goal.cancelled", "goal.created", ""):
        with pytest.raises(ValueError, match="not a system event type"):
            system_event_allowed_from(other, GoalStatus.ACCEPTED)


def test_page_item_keeps_the_two_kinds_of_reason_apart() -> None:
    item = project_goal_event(EventEnvelopeV1.model_validate(example(PLANNING))).model_dump(mode="json")
    GoalEventItemV1.model_validate(item)
    assert EVENT_PAGE_DATA[PLANNING] is EVENT_PAGE_DATA[FAILED] is not EVENT_PAGE_DATA["goal.paused"]
    for change in ({"event_type": "goal.paused"}, {"data": {**item["data"], "reason_code": "operator_request"}}):
        with pytest.raises(ValidationError):
            GoalEventItemV1.model_validate({**item, **change})


# ---- workflow ID (§2.1, §4.2 step 1) -------------------------------------------------------------

BAD_IDS = {
    "empty": "", "none": None, "bytes": WORKFLOW_ID.encode(), "number": 5,
    "upper-case": WORKFLOW_ID.upper(), "upper-case-uuid": f"goal/{str(TENANT).upper()}/{GOAL}",
    "prefix-case": WORKFLOW_ID.replace("goal/", "Goal/"), "other-prefix": WORKFLOW_ID.replace("goal/", "task/"),
    "no-prefix": f"{TENANT}/{GOAL}", "one-id": f"goal/{TENANT}", "three-ids": f"{WORKFLOW_ID}/{GOAL}",
    "trailing-slash": f"{WORKFLOW_ID}/", "newline": f"{WORKFLOW_ID}\n", "leading-space": f" {WORKFLOW_ID}",
    "no-hyphens": f"goal/{TENANT.hex}/{GOAL.hex}", "braces": f"goal/{{{TENANT}}}/{GOAL}",
    "urn": f"goal/urn:uuid:{TENANT}/{GOAL}", "not-hex": WORKFLOW_ID.replace("a", "g"),
    "full-width-digit": WORKFLOW_ID.replace("1", "\uff11"), "percent": WORKFLOW_ID.replace("/", "%2F"),
}


@pytest.mark.parametrize("name", list(BAD_IDS))
def test_only_the_one_spelling_of_a_workflow_id_is_parsed(name: str) -> None:
    with pytest.raises(InvalidGoalWorkflowIdError) as exc:
        parse_goal_workflow_id(BAD_IDS[name])
    assert str(exc.value) == "not the workflow ID of a goal"  # never repeats the value


@pytest.mark.parametrize("args", [(str(TENANT), GOAL), (TENANT, str(GOAL)), (TENANT, None)])
def test_workflow_id_is_built_from_uuids_only(args: tuple[Any, Any]) -> None:
    with pytest.raises(TypeError):
        goal_workflow_id(*args)


def test_workflow_id_round_trip() -> None:
    assert goal_workflow_id(TENANT, GOAL) == WORKFLOW_ID
    assert parse_goal_workflow_id(WORKFLOW_ID) == GoalRef(tenant_id=TENANT, goal_id=GOAL)
    assert goal_workflow_id(GOAL, TENANT) != WORKFLOW_ID  # tenant first


# ---- types in the history (§4.1, §9) ----------------------------------------------------------------

REF = {"tenant_id": str(TENANT), "goal_id": str(GOAL)}
SEEN = {"outcome": "applied", "status": "planning", "row_version": 2, "seconds_left": 3600}


@pytest.mark.parametrize("extra", ["original_intent", "reason", "workflow_id", "attempt", "status"])
@pytest.mark.parametrize("model", [GoalRef, GoalTransitionInput, SyntheticStepInput])
def test_inputs_are_closed(model: type[GoalRef], extra: str) -> None:
    own = {GoalTransitionInput: {"row_version": 1}, SyntheticStepInput: {"step": 1}}.get(model, {})
    model.model_validate({**REF, **own})
    with pytest.raises(ValidationError):
        model.model_validate({**REF, **own, extra: "x"})


@pytest.mark.parametrize("value", [0, -1, MAX_ROW_VERSION + 1, True, 1.0, "1", None])
def test_transition_input_needs_a_real_row_version(value: object) -> None:
    with pytest.raises(ValidationError):
        GoalTransitionInput.model_validate({**REF, "row_version": value})


@pytest.mark.parametrize("value", [0, 4, -1, True, 1.0, "1", None])
def test_there_are_exactly_three_steps(value: object) -> None:
    assert SYNTHETIC_STEPS == (1, 2, 3)
    with pytest.raises(ValidationError):
        SyntheticStepInput.model_validate({**REF, "step": value})


@pytest.mark.parametrize("change", [
    {"outcome": "failed"}, {"outcome": "not_this_goal"}, {"status": "Planning"}, {"status": None},
    {"row_version": 0}, {"row_version": None}, {"seconds_left": None}, {"seconds_left": 1.5}, {"seconds_left": True},
    {"seconds_left": 2**53}, {"outcome": "goal_not_found"}, {"original_intent": "x"}, {"error": "x"},
])
def test_a_wrong_snapshot_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Snapshot.model_validate({**SEEN, **change})


def test_snapshot_says_nothing_about_a_goal_that_was_not_found() -> None:
    nothing = {"status": None, "row_version": None, "seconds_left": None}
    assert Snapshot(outcome=SnapshotOutcome.GOAL_NOT_FOUND).model_dump(mode="json") == {"outcome": "goal_not_found", **nothing}
    for outcome in set(SnapshotOutcome) - {SnapshotOutcome.GOAL_NOT_FOUND}:
        Snapshot.model_validate({**SEEN, "outcome": outcome})
        with pytest.raises(ValidationError):
            Snapshot.model_validate({"outcome": outcome, **nothing})


@pytest.mark.parametrize("change", [
    {"steps_done": -1}, {"steps_done": 4}, {"steps_done": True}, {"steps_done": "2"}, {"steps_done": [1, 2]},
    {"parked": None}, {"parked": 1}, {"status": None}, {"row_version": None}, {"tenant_id": str(TENANT)},
])
def test_a_wrong_workflow_state_is_refused(change: dict[str, Any]) -> None:
    good = {"status": "planning", "row_version": 2, "steps_done": 2, "parked": False}
    assert GoalWorkflowState.model_validate(good).model_dump(mode="json") == good
    with pytest.raises(ValidationError):
        GoalWorkflowState.model_validate({**good, **change})


def test_state_before_the_first_read() -> None:
    assert GoalWorkflowState().model_dump(mode="json") == {
        "status": None, "row_version": None, "steps_done": 0, "parked": False}


def test_payloads_hold_only_the_allowed_fields_and_stay_small() -> None:
    longest = [
        GoalTransitionInput(tenant_id=TENANT, goal_id=GOAL, row_version=MAX_ROW_VERSION),
        SyntheticStepInput(tenant_id=TENANT, goal_id=GOAL, step=3),
        Snapshot(outcome=SnapshotOutcome.TENANT_NOT_ACTIVE, status=GoalStatus.AWAITING_APPROVAL,
                 row_version=MAX_ROW_VERSION, seconds_left=-(2**53 - 1)),
        GoalWorkflowState(status=GoalStatus.AWAITING_APPROVAL, row_version=MAX_ROW_VERSION, steps_done=3, parked=True),
    ]
    assert {name for m in longest for name in type(m).model_fields} == {
        "tenant_id", "goal_id", "row_version", "step", "outcome", "status", "seconds_left", "steps_done", "parked"}
    assert all(len(m.model_dump_json()) <= 1024 for m in longest)


def test_validation_errors_do_not_repeat_values() -> None:
    for model in (GoalRef, Snapshot):
        with pytest.raises(ValidationError) as exc:
            model.model_validate({"tenant_id": "marker-7f3a", "outcome": "marker-7f3a"})
        assert "marker-7f3a" not in str(exc.value)


# ---- names ----------------------------------------------------------------------------------------


def test_fixed_names() -> None:
    assert (GOAL_WORKFLOW_TYPE, GOAL_TASK_QUEUE, GOAL_CHANGED_SIGNAL, GOAL_STATE_QUERY) == (
        "GoalWorkflow", "goal_control", "goal_changed", "state")
    assert {a.value for a in GoalActivity} == {
        "read_goal", "start_planning", "synthetic_step", "fail_goal",
        "reserve_run", "call_model", "settle_run", "use_run", "run_tool", "expire_budget_pause"}  # 0.6.0
    assert {o.value for o in SnapshotOutcome} == {
        "read", "applied", "repeated", "stale", "held", "tenant_not_active", "goal_not_found"}
    assert NOT_THIS_GOAL == "not_this_goal" and GOAL_WORKFLOW_ACTOR_ID == "goal-workflow"


def test_the_live_consumer_is_not_a_retired_one() -> None:
    assert WORKFLOW_STARTER_CONSUMER == "workflow_starter"
    assert RETIRED_CONSUMERS == (DELIVERY_PROBE_CONSUMER,) == ("delivery_probe",)
    assert WORKFLOW_STARTER_CONSUMER not in RETIRED_CONSUMERS


def test_the_contracts_do_not_load_the_temporal_package() -> None:
    code = "import sys, revenueos_contracts; print('temporalio' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "False"
    assert revenueos_contracts.__version__ == "0.6.0"
