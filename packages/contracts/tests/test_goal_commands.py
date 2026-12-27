"""Goal commands (0.4.0): models, state table, check order, refusal lists, fingerprint.

NEG numbers are those of docs/architecture/S02_COMMAND_CONTRACT.md §10. The
expected values are written out from that document, not computed from the package.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from itertools import product
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from revenueos_contracts import (
    COMMAND_CHECK_ORDER,
    COMMAND_EVENT_TYPES,
    COMMAND_REASON_CODES,
    ERROR_CHECK_ORDER,
    EVENT_PAYLOADS,
    GOAL_COMMANDS_ROUTE,
    INTERRUPTED_GOAL_STATUSES,
    MAX_ROW_VERSION,
    MODEL_CALL_ESTIMATE_MINOR,
    REFUSAL_CHECK_STEPS,
    REFUSAL_ERROR_CODES,
    RESUMABLE_INTERRUPTED_STATUSES,
    SYSTEM_EVENT_TYPES,
    CanonicalJsonError,
    CommandOutcome,
    CommandReasonCode,
    CommandRefusalReason,
    ErrorCode,
    GoalCommand,
    GoalCommandDecision,
    GoalCommandResultV1,
    GoalCommandV1,
    GoalStatus,
    PausedBudgetAlert,
    can_transition,
    decide_goal_command,
    error_code_for_validation,
    http_status_for,
    parse_json_strict,
    request_fingerprint,
    requires_allow_header,
    requires_retry_after,
    safe_validation_details,
)

GOAL = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"
OTHER_GOAL = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a99"
E1: dict[str, Any] = {"command": "pause", "expected_row_version": 1, "reason_code": "operator_request"}
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
ALERT = PausedBudgetAlert.INVALID_PREVIOUS_STATE


# ---- request (NEG-01 to NEG-05, NEG-51) ----------------------------------------------

ALLOWED_REASONS = {
    "pause": {"operator_request", "safety_stop", "review_needed"},
    "resume": {"operator_request", "review_completed"},
    "cancel": {"operator_request", "safety_stop", "no_longer_needed", "created_in_error"},
}
ALL_REASONS = {
    "operator_request", "safety_stop", "review_needed", "review_completed", "no_longer_needed",
    "created_in_error",
}


def test_reason_codes_are_exactly_the_reviewed_table() -> None:
    assert {r.value for r in CommandReasonCode} == ALL_REASONS
    assert {c.value: {r.value for r in rs} for c, rs in COMMAND_REASON_CODES.items()} == ALLOWED_REASONS


@pytest.mark.parametrize(("command", "reason"), sorted(product(ALLOWED_REASONS, ALL_REASONS)))
def test_every_command_and_reason_pair(command: str, reason: str) -> None:
    body = {"command": command, "expected_row_version": 1, "reason_code": reason}
    if reason in ALLOWED_REASONS[command]:
        assert GoalCommandV1.model_validate(body).model_dump(mode="json") == body
        return
    with pytest.raises(ValidationError) as exc:
        GoalCommandV1.model_validate(body)
    # Example E6, exactly.
    assert safe_validation_details(exc.value) == [
        {"loc": ["body", "reason_code"], "type": "value_error",
         "msg": "Value error, not allowed for this command"}
    ]
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


@pytest.mark.parametrize("field", ["command", "expected_row_version", "reason_code"])
def test_neg01_every_field_is_required(field: str) -> None:
    with pytest.raises(ValidationError) as exc:
        GoalCommandV1.model_validate({k: v for k, v in E1.items() if k != field})
    assert safe_validation_details(exc.value) == [
        {"loc": ["body", field], "type": "missing", "msg": "Field required"}
    ]


@pytest.mark.parametrize("command", ["Pause", "PAUSE", "stop", " pause", "pause ", "", 1, True, None, ["pause"]])
def test_neg01_command_is_exact(command: object) -> None:
    with pytest.raises(ValidationError) as exc:
        GoalCommandV1.model_validate({**E1, "command": command})
    assert [d["loc"] for d in safe_validation_details(exc.value)] == [["body", "command"]]


@pytest.mark.parametrize("name", ["tenant_id", "status", "actor_type", "previous_state", "note", "goal_id"])
def test_neg02_unknown_field_name_and_value_are_not_repeated(name: str) -> None:
    with pytest.raises(ValidationError) as exc:
        GoalCommandV1.model_validate({**E1, name: "marker-7f3a"})
    details = safe_validation_details(exc.value)
    assert [(d["loc"], d["type"]) for d in details] == [(["body", "*"], "extra_forbidden")]
    assert name not in json.dumps(details) and "marker-7f3a" not in json.dumps(details)


@pytest.mark.parametrize("version", [0, -1, "1", True, 2_147_483_648, 1.0, None])
def test_neg03_expected_row_version_bounds_and_type(version: object) -> None:
    with pytest.raises(ValidationError) as exc:
        GoalCommandV1.model_validate({**E1, "expected_row_version": version})
    assert [d["loc"] for d in safe_validation_details(exc.value)] == [["body", "expected_row_version"]]


def test_expected_row_version_accepts_the_whole_column_range() -> None:
    for version in (1, MAX_ROW_VERSION):
        assert GoalCommandV1.model_validate({**E1, "expected_row_version": version})
    assert MAX_ROW_VERSION == 2**31 - 1


@pytest.mark.parametrize(("token", "reason"), [
    ("1.0", "json_non_integer_number"), ("1e0", "json_non_integer_number"), ("-0", "json_negative_zero"),
])
def test_neg04_number_forms_fail_at_parsing(token: str, reason: str) -> None:
    raw = f'{{"command":"pause","expected_row_version":{token},"reason_code":"operator_request"}}'
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(raw.encode())
    assert exc.value.reason.value == reason


@pytest.mark.parametrize("reason", ["because", "Please stop, the customer called", "", 5, None, "Operator_Request"])
def test_neg05_unknown_reason_is_refused_and_not_repeated(reason: object) -> None:
    with pytest.raises(ValidationError) as exc:
        GoalCommandV1.model_validate({**E1, "reason_code": reason})
    details = safe_validation_details(exc.value)
    assert [d["loc"] for d in details] == [["body", "reason_code"]]
    if isinstance(reason, str) and reason:
        assert reason not in json.dumps(details)


def test_neg51_duplicate_command_member_fails_at_parsing() -> None:
    raw = b'{"command":"pause","command":"resume","expected_row_version":1,"reason_code":"operator_request"}'
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(raw)
    assert exc.value.reason.value == "json_duplicate_key"


# ---- result (E2, E3) -------------------------------------------------------------------

EVENT = "9d0c5a10-3b7e-4c61-8f20-5a1e6b7c8d04"


@pytest.mark.parametrize(("command", "status", "event_id", "ok"), [
    ("pause", "paused", EVENT, True), ("pause", "paused", None, True),
    ("cancel", "cancelled", EVENT, True), ("cancel", "cancelled", None, True),
    ("resume", "planning", EVENT, True), ("resume", "running", EVENT, True),
    ("resume", "running", None, False),  # resume never succeeds without a change
    ("resume", "accepted", EVENT, True),  # D-55
    ("resume", "accepted", None, False), ("resume", "awaiting_approval", EVENT, False), ("resume", "paused", EVENT, False),
    ("pause", "cancelled", EVENT, False), ("cancel", "paused", EVENT, False),
])
def test_result_status_fits_the_command(command: str, status: str, event_id: str | None, ok: bool) -> None:
    body = {"goal_id": GOAL, "command": command, "status": status, "row_version": 2, "event_id": event_id}
    if ok:
        stored = GoalCommandResultV1.model_validate(body).model_dump(mode="json")
        assert stored == body  # what is stored is what is replayed (NEG-08)
    else:
        with pytest.raises(ValidationError):
            GoalCommandResultV1.model_validate(body)


def test_result_requires_event_id_even_when_null() -> None:
    with pytest.raises(ValidationError):
        GoalCommandResultV1.model_validate(
            {"goal_id": GOAL, "command": "pause", "status": "paused", "row_version": 2})


# ---- state table (NEG-15 to NEG-22) ------------------------------------------------------

# §2.1, for a current version. "A" applied, "N" no change, otherwise the refusal
# reason of §6.3. ``paused`` + resume is decided by the stored status (below).
TABLE: dict[str, tuple[str, str, str]] = {
    "accepted": ("A", "goal_not_paused", "A"),
    "planning": ("A", "goal_not_paused", "A"),
    "running": ("A", "goal_not_paused", "A"),
    "awaiting_approval": ("A", "goal_not_paused", "A"),
    "paused": ("N", "A", "A"),
    "paused_budget": ("paused_budget_pause_refused", "paused_budget_resume_unavailable", "A"),
    "blocked": ("A", "goal_not_paused", "A"),
    "completed": ("goal_closed", "goal_closed", "goal_closed"),
    "failed": ("goal_closed", "goal_closed", "goal_closed"),
    "cancelled": ("goal_closed", "goal_closed", "N"),
}
COMMANDS = ("pause", "resume", "cancel")
CELLS = [(s, c, TABLE[s][i]) for s in TABLE for i, c in enumerate(COMMANDS)]
# A legal stored status for each status that has one.
STORED = {"paused": "running", "paused_budget": "running", "blocked": "running"}


def decide(command: str, status: str, **over: Any) -> GoalCommandDecision:
    args: dict[str, Any] = {
        "expected_row_version": 4, "row_version": 4, "status": status,
        "interrupted_status": STORED.get(status), "status_entered_at": NOW - timedelta(days=1), "db_now": NOW,
    }
    return decide_goal_command(command, **{**args, **over})


def test_table_covers_all_30_cells() -> None:
    assert set(TABLE) == {s.value for s in GoalStatus}
    assert {c.value for c in GoalCommand} == set(COMMANDS)
    assert len(CELLS) == 30


@pytest.mark.parametrize(("status", "command", "expected"), CELLS)
def test_neg15_every_cell_with_a_current_version(status: str, command: str, expected: str) -> None:
    d = decide(command, status)
    assert d.command == command and d.from_status == status and d.alert is None
    if expected == "A":
        target = {"pause": "paused", "resume": "running", "cancel": "cancelled"}[command]
        assert (d.outcome, d.to_status, d.row_version) == ("applied", target, 5)
        assert d.refusal_reason is None and d.error_code is None
        assert can_transition(status, target)
        # Pause stores what it interrupted; resume and cancel clear it.
        assert d.interrupted_status == (status if command == "pause" else None)
        assert d.event_type == {"pause": "goal.paused", "resume": "goal.resumed", "cancel": "goal.cancelled"}[command]
        EVENT_PAYLOADS[d.event_type].model_validate(
            {"goal_id": GOAL, "from_status": d.from_status, "to_status": d.to_status,
             "reason_code": "operator_request"})
    elif expected == "N":
        assert (d.outcome, d.to_status, d.row_version) == ("no_change", status, 4)
        assert d.refusal_reason is d.error_code is d.event_type is None
    else:
        assert (d.outcome, d.refusal_reason, d.error_code) == ("refused", expected, "invalid_transition")
        assert (d.to_status, d.event_type, d.row_version) == (None, None, 4)


def test_cell_counts_match_the_design() -> None:
    kinds = [e if e in "AN" else "refused" for s, c, e in CELLS if (s, c) != ("paused", "resume")]
    assert {k: kinds.count(k) for k in set(kinds)} == {"A": 12, "N": 2, "refused": 15}


@pytest.mark.parametrize("offset", [-1, 1])
@pytest.mark.parametrize(("status", "command"), [(s, c) for s, c, _ in CELLS])
def test_neg16_stale_version_wins_in_every_cell(status: str, command: str, offset: int) -> None:
    d = decide(command, status, expected_row_version=4 + offset)
    assert (d.outcome, d.refusal_reason, d.error_code) == ("refused", "version_conflict", "version_conflict")
    assert (d.from_status, d.to_status, d.row_version, d.alert) == (status, None, 4, None)


@pytest.mark.parametrize("offset", [-1, 1])
@pytest.mark.parametrize("command", ["pause", "resume", "cancel"])
@pytest.mark.parametrize("status", ["paused", "paused_budget"])
@pytest.mark.parametrize("stored", [None, "failed", "Planning", "running"])
def test_sr91_stale_version_still_reports_a_corrupt_status(
    stored: str | None, status: str, command: str, offset: int
) -> None:
    d = decide(command, status, interrupted_status=stored, expected_row_version=4 + offset)
    assert (d.outcome, d.refusal_reason, d.to_status, d.row_version) == ("refused", "version_conflict", None, 4)
    assert d.alert is (None if stored == "running" else ALERT)


def test_neg36_stale_version_before_transition() -> None:
    assert decide("resume", "completed", expected_row_version=3).error_code is ErrorCode.VERSION_CONFLICT


RESUME_BY_STORED: dict[str | None, str] = {
    "accepted": "A", "planning": "A", "running": "A",  # accepted: D-55
    "awaiting_approval": "interrupted_status_not_resumable",
    "blocked": "interrupted_status_not_resumable",
    **{s: "invalid_previous_state" for s in (
        None, "", "Planning", "RUNNING", "running ", "nonsense", "paused", "paused_budget", "completed",
        "failed", "cancelled")},
}


@pytest.mark.parametrize("stored", list(RESUME_BY_STORED), ids=repr)
def test_neg17_18_19_resume_follows_only_the_stored_status(stored: str | None) -> None:
    expected = RESUME_BY_STORED[stored]
    d = decide("resume", "paused", interrupted_status=stored)
    corrupt = expected == "invalid_previous_state"
    if expected == "A":
        assert (d.outcome, d.to_status) == ("applied", stored)
    else:
        assert (d.outcome, d.refusal_reason, d.to_status) == ("refused", expected, None)
    assert d.alert is (ALERT if corrupt else None)
    # Never stuck: cancel works whatever is stored, and still reports the damage.
    c = decide("cancel", "paused", interrupted_status=stored)
    assert (c.outcome, c.to_status, c.interrupted_status) == ("applied", "cancelled", None)
    assert c.alert is (ALERT if corrupt else None)
    n = decide("pause", "paused", interrupted_status=stored)
    assert n.outcome == "no_change" and n.alert is (ALERT if corrupt else None)


def test_can_transition_alone_would_let_a_corrupt_status_end_the_goal() -> None:
    for stored in ("failed", "cancelled", "blocked"):
        assert can_transition("paused", stored)
        assert decide("resume", "paused", interrupted_status=stored).outcome == "refused"


def test_neg17_d55_a_goal_paused_while_accepted_goes_back_to_accepted_only() -> None:
    pause = decide("pause", "accepted", expected_row_version=1, row_version=1)
    assert (pause.interrupted_status, pause.row_version) == ("accepted", 2)
    state: dict[str, Any] = {"interrupted_status": pause.interrupted_status, "row_version": 2, "expected_row_version": 2}
    resume = decide("resume", "paused", **state)
    assert (resume.outcome, resume.to_status, resume.row_version, resume.interrupted_status) == ("applied", "accepted", 3, None)
    cancel = decide("cancel", "paused", **state)
    assert (cancel.outcome, cancel.row_version) == ("applied", 3)


def test_neg20_second_pause_does_not_replace_the_stored_status() -> None:
    again = decide("pause", "paused", interrupted_status="running")
    assert again.outcome == "no_change" and again.row_version == 4 and again.interrupted_status is None
    # "No change" writes nothing, so the stored status is still there for the resume.
    assert decide("resume", "paused", interrupted_status="running").to_status == "running"


WEEK = timedelta(days=7)


@pytest.mark.parametrize(("command", "elapsed", "stored", "reason", "alert"), [
    ("pause", timedelta(days=1), "running", "paused_budget_pause_refused", None),
    ("pause", timedelta(days=8), None, "paused_budget_pause_refused", ALERT),
    ("resume", timedelta(days=1), "planning", "paused_budget_resume_unavailable", None),
    ("resume", WEEK - timedelta(microseconds=1), "running", "paused_budget_resume_unavailable", None),
    ("resume", WEEK, "running", "auto_cancel_due", None),
    ("resume", timedelta(days=1), None, "invalid_previous_state", ALERT),
    ("resume", timedelta(days=1), "accepted", "invalid_previous_state", ALERT),
    ("resume", timedelta(days=8), "Running", "invalid_previous_state", ALERT),
])
def test_neg21_paused_budget_refusals(
    command: str, elapsed: timedelta, stored: str | None, reason: str, alert: object
) -> None:
    d = decide(command, "paused_budget", interrupted_status=stored, status_entered_at=NOW - elapsed)
    assert (d.outcome, d.refusal_reason, d.error_code, d.alert) == ("refused", reason, "invalid_transition", alert)


# ---- resume from paused_budget with a budget check (0.6.0; D-63, N4-18) -------------------------


@pytest.mark.parametrize(("elapsed", "stored", "left", "version", "reason"), [
    (timedelta(days=1), "running", 0, 4, "budget_not_available"),
    (timedelta(days=1), "planning", MODEL_CALL_ESTIMATE_MINOR - 1, 4, "budget_not_available"),
    (timedelta(days=1), "planning", None, 4, "paused_budget_resume_unavailable"),
    (WEEK, "running", 50_000, 4, "auto_cancel_due"),
    (WEEK, "running", 0, 4, "auto_cancel_due"),
    (timedelta(days=1), None, 50_000, 4, "invalid_previous_state"),
    (timedelta(days=1), "accepted", 50_000, 4, "invalid_previous_state"),
    (timedelta(days=1), "blocked", 0, 4, "invalid_previous_state"),
    (timedelta(days=1), "running", 50_000, 3, "version_conflict"),
])
def test_n4_18_resume_from_a_budget_pause_is_refused(
    elapsed: timedelta, stored: str | None, left: int | None, version: int, reason: str
) -> None:
    d = decide("resume", "paused_budget", interrupted_status=stored, status_entered_at=NOW - elapsed,
               budget_remaining_minor=left, expected_row_version=version)
    assert (d.outcome, d.refusal_reason, d.to_status, d.event_type) == ("refused", reason, None, None)
    assert d.alert is (ALERT if reason == "invalid_previous_state" else None)


@pytest.mark.parametrize("left", [-1, 1.0, "410", True])
def test_a_wrong_amount_is_not_a_budget(left: Any) -> None:
    with pytest.raises((TypeError, ValueError)):
        decide("resume", "paused_budget", budget_remaining_minor=left)


@pytest.mark.parametrize("stored", ["planning", "running"])
@pytest.mark.parametrize("elapsed", [timedelta(0), WEEK - timedelta(microseconds=1)])
def test_a_budget_pause_ends_with_one_more_call_paid_for(elapsed: timedelta, stored: str) -> None:
    d = decide("resume", "paused_budget", interrupted_status=stored, status_entered_at=NOW - elapsed,
               budget_remaining_minor=MODEL_CALL_ESTIMATE_MINOR)
    assert (d.outcome, d.to_status, d.row_version, d.interrupted_status) == ("applied", stored, 5, None)
    EVENT_PAYLOADS["goal.resumed"].model_validate(
        {"goal_id": GOAL, "from_status": d.from_status, "to_status": d.to_status, "reason_code": "operator_request"})


def test_the_budget_changes_no_other_cell() -> None:
    for status, command, _ in CELLS:
        if (status, command) != ("paused_budget", "resume"):
            assert decide(command, status, budget_remaining_minor=0) == decide(command, status)


@pytest.mark.parametrize(("elapsed", "stored", "alert"), [
    (timedelta(days=1), "running", None), (timedelta(days=8), "planning", None),
    (timedelta(days=1), None, ALERT), (timedelta(days=8), "failed", ALERT),
])
def test_neg22_paused_budget_cancel_always_works(elapsed: timedelta, stored: str | None, alert: object) -> None:
    d = decide("cancel", "paused_budget", interrupted_status=stored, status_entered_at=NOW - elapsed)
    assert (d.outcome, d.to_status, d.interrupted_status, d.alert) == ("applied", "cancelled", None, alert)


@pytest.mark.parametrize("over", [
    {"command": "Pause"}, {"command": "stop"}, {"status": "Accepted"}, {"status": "unknown"},
    {"row_version": 0}, {"row_version": True}, {"expected_row_version": "4"}, {"expected_row_version": 0},
    {"status": "paused_budget", "status_entered_at": None},
    {"status": "paused_budget", "db_now": datetime(2026, 12, 25)},  # noqa: DTZ001 - naive on purpose
])
def test_malformed_arguments_raise(over: dict[str, Any]) -> None:
    args = {"command": "pause", "status": "accepted", **over}
    with pytest.raises(ValueError):
        decide(args.pop("command"), args.pop("status"), **args)


def test_decision_has_no_truth_value_and_is_consistent() -> None:
    d = decide("pause", "accepted")
    with pytest.raises(TypeError):
        bool(d)
    for kwargs in (
        {"outcome": CommandOutcome.REFUSED, "to_status": None},  # refused without a reason
        {"outcome": CommandOutcome.APPLIED, "to_status": None},
        {"outcome": CommandOutcome.APPLIED, "to_status": GoalStatus.PAUSED,
         "refusal_reason": CommandRefusalReason.GOAL_CLOSED},
        {"outcome": CommandOutcome.NO_CHANGE, "to_status": GoalStatus.PAUSED,
         "interrupted_status": GoalStatus.RUNNING},
    ):
        with pytest.raises(ValueError):
            GoalCommandDecision(command=GoalCommand.PAUSE, from_status=GoalStatus.ACCEPTED, row_version=2, **kwargs)


def test_status_sets() -> None:
    assert {s.value for s in INTERRUPTED_GOAL_STATUSES} == {
        "accepted", "planning", "running", "awaiting_approval", "blocked"}
    assert {s.value for s in RESUMABLE_INTERRUPTED_STATUSES} == {"accepted", "planning", "running"}
    assert set(COMMAND_EVENT_TYPES) == set(GoalCommand)
    assert set(COMMAND_EVENT_TYPES.values()) == set(EVENT_PAYLOADS) - {"goal.created"} - SYSTEM_EVENT_TYPES


# ---- codes and check order (NEG-31 to NEG-36, M2) ----------------------------------------


@pytest.mark.parametrize("code", ["version_conflict", "invalid_transition"])
def test_new_codes_are_409_without_special_headers(code: str) -> None:
    assert http_status_for(code) == 409
    assert not requires_retry_after(code) and not requires_allow_header(code)


INSERTED = ["command_authorization", "resource", "row_version", "transition"]


def test_m2_command_order_is_the_ratified_order_with_four_steps_inserted() -> None:
    kept = [c for c in COMMAND_CHECK_ORDER if c.step not in INSERTED]
    assert [(c.step, c.http_status) for c in kept] == [(c.step, c.http_status) for c in ERROR_CHECK_ORDER]
    # The ratified steps answer nothing new; two codes cannot occur on this route.
    dropped = set()
    for mine, ratified in zip(kept, ERROR_CHECK_ORDER, strict=True):
        assert mine.codes and set(mine.codes) <= set(ratified.codes)
        dropped |= set(ratified.codes) - set(mine.codes)
    assert dropped == {ErrorCode.SPEND_CAP_REACHED, ErrorCode.UNSUPPORTED_GOAL_TYPE}
    assert [c.step for c in COMMAND_CHECK_ORDER if c.step in INSERTED] == INSERTED


def test_command_order_is_the_table_of_the_design() -> None:
    assert [(c.step, c.http_status, [x.value for x in c.codes]) for c in COMMAND_CHECK_ORDER] == [
        ("route", 404, ["not_found"]),
        ("method", 405, ["method_not_allowed"]),
        ("body_size", 413, ["payload_too_large"]),
        ("content_type", 415, ["unsupported_media_type"]),
        ("authn", 401, ["unauthenticated"]),
        ("tenant_status_and_capability", 403, ["forbidden"]),
        ("rate_and_spend", 429, ["rate_limited"]),
        ("parse_canonical", 422, ["validation_failed"]),
        ("command_authorization", 403, ["forbidden"]),
        ("idempotency", 409, ["idempotency_key_conflict"]),
        ("validation", 422, ["validation_failed"]),
        ("resource", 404, ["not_found"]),
        ("row_version", 409, ["version_conflict"]),
        ("transition", 409, ["invalid_transition"]),
    ]
    for check in COMMAND_CHECK_ORDER:
        assert all(http_status_for(code) == check.http_status for code in check.codes)


# §6.3: reason -> (step, code).
REFUSALS = {
    "tenant_not_active": ("tenant_status_and_capability", "forbidden"),
    "agent_not_permitted": ("tenant_status_and_capability", "forbidden"),
    "capability_missing": ("tenant_status_and_capability", "forbidden"),
    "rate_limited": ("rate_and_spend", "rate_limited"),
    "body_invalid": ("parse_canonical", "validation_failed"),
    "idempotency_key_invalid": ("parse_canonical", "validation_failed"),
    "step_up_unavailable": ("command_authorization", "forbidden"),
    "command_not_permitted": ("command_authorization", "forbidden"),
    "idempotency_key_conflict": ("idempotency", "idempotency_key_conflict"),
    "validation_failed": ("validation", "validation_failed"),
    "goal_not_found": ("resource", "not_found"),
    "version_conflict": ("row_version", "version_conflict"),
    **{r: ("transition", "invalid_transition") for r in (
        "goal_closed", "goal_not_paused", "interrupted_status_not_resumable", "invalid_previous_state",
        "paused_budget_pause_refused", "auto_cancel_due", "paused_budget_resume_unavailable", "budget_not_available")},
}


def test_refusal_reasons_are_exactly_the_closed_list() -> None:
    assert {r.value for r in CommandRefusalReason} == set(REFUSALS)
    assert {r.value: (REFUSAL_CHECK_STEPS[r], REFUSAL_ERROR_CODES[r].value) for r in CommandRefusalReason} == REFUSALS
    codes_of = {c.step: set(c.codes) for c in COMMAND_CHECK_ORDER}
    for reason in CommandRefusalReason:
        assert REFUSAL_ERROR_CODES[reason] in codes_of[REFUSAL_CHECK_STEPS[reason]]


# ---- fingerprint (NEG-10, NEG-56, SR-72) ---------------------------------------------------

VECTORS = {
    GOAL: "e28fe21632aff3778436321e27308335c01af1db998ee2a5ece6b452d0d93527",
    OTHER_GOAL: "60529740d89dd793073c27623ccea6d209a713d9e0cbf4475f46acd0973d3372",
}


@pytest.mark.parametrize(("goal", "digest"), VECTORS.items())
def test_neg10_neg56_fingerprint_binds_the_goal_in_any_letter_case(goal: str, digest: str) -> None:
    assert GOAL_COMMANDS_ROUTE == "/v1/goals/{goal_id}/commands"
    for spelling in (goal, goal.upper(), UUID(goal)):
        assert request_fingerprint("POST", GOAL_COMMANDS_ROUTE, E1, {"goal_id": spelling}) == digest


@pytest.mark.parametrize("path", [
    None, {}, {"id": GOAL}, {"goal_id": GOAL, "extra": GOAL}, {"Goal_id": GOAL}, GOAL,
    {"goal_id": "not-a-uuid"}, {"goal_id": GOAL.replace("-", "")}, {"goal_id": "{" + GOAL + "}"},
    {"goal_id": f"urn:uuid:{GOAL}"}, {"goal_id": GOAL + "\n"}, {"goal_id": None}, {"goal_id": 1},
], ids=repr)
def test_neg56_wrong_path_raises(path: Any) -> None:
    with pytest.raises(ValueError):
        request_fingerprint("POST", GOAL_COMMANDS_ROUTE, E1, path)


@pytest.mark.parametrize("path", [{}, {"goal_id": GOAL}])
def test_route_without_parameters_takes_no_path(path: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        request_fingerprint("POST", "/v1/goals", E1, path)
    assert request_fingerprint("POST", "/v1/goals", E1, None) == request_fingerprint("POST", "/v1/goals", E1)


def test_route_with_a_repeated_parameter_raises() -> None:
    with pytest.raises(ValueError):
        request_fingerprint("POST", "/v1/{goal_id}/{goal_id}", E1, {"goal_id": GOAL})


def test_one_key_space_two_routes_never_share_a_fingerprint() -> None:
    """NEG-13, contract part: the same body on both routes gives two fingerprints."""
    assert request_fingerprint("POST", "/v1/goals", E1) != VECTORS[GOAL]
