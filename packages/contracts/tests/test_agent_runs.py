"""Model calls (0.6.0): phases, limits, prices, and the types of the new activities.

Rules: docs/architecture/S04_PLANNER_DESIGN.md §5, §8, §9.2, §12, §13; docs/decisions/S04-ratified.md D-62, D-64, D-65.
"""

from __future__ import annotations

import json
from fractions import Fraction
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

import revenueos_contracts as rc
from revenueos_contracts import (
    MAX_RUN_NO,
    MAX_SAFE_INTEGER,
    MOCK_PRICES,
    MODEL_CALL_ESTIMATE_MINOR,
    PLAN_PHASE,
    RUN_OUTCOMES,
    GoalActivity,
    ModelCallInput,
    PriceTable,
    RunAnswer,
    RunOutcome,
    TaskPhase,
    model_cost_minor,
    parse_phase,
    task_phase,
)

REF = {"tenant_id": "0b6f5d3c-1111-4aaa-9bbb-000000000001", "goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"}

# ---- phases --------------------------------------------------------------------------------------------------

BAD_PHASES = ("", "Plan", "plan ", "plan\n", " plan", "plans", "task", "task:1", "task:0:1", "task:13:1", "task:1:0", "task:1:4",
              "task:01:1", "task:1:1:1", "task:1:1\n", "task:\uff11:1", "Task:1:1", "task:-1:1", None, 1, b"plan", True)


@pytest.mark.parametrize("phase", BAD_PHASES, ids=repr)
def test_a_wrong_phase_is_refused_everywhere(phase: object) -> None:
    with pytest.raises(ValueError, match="not the phase of a run"):
        parse_phase(phase)
    with pytest.raises(ValidationError):
        ModelCallInput.model_validate({**REF, "phase": phase, "run_no": 1})
    with pytest.raises(ValidationError):
        RunAnswer.model_validate({"outcome": "reserved", "phase": phase, "run_no": 1})


@pytest.mark.parametrize("args", [(0, 1), (13, 1), (1, 0), (1, 4), (True, 1), (1, True), ("1", 1), (1.0, 1)])
def test_a_phase_is_not_built_from_wrong_numbers(args: tuple[Any, Any]) -> None:
    with pytest.raises(ValueError, match="not the phase of a run"):
        task_phase(*args)


def test_there_are_exactly_37_phases() -> None:
    assert parse_phase(PLAN_PHASE) is None
    phases = {task_phase(no, call): TaskPhase(no, call) for no in range(1, 13) for call in range(1, 4)}
    assert len(phases) == 36 and all(parse_phase(text) == phase for text, phase in phases.items())
    assert task_phase(12, 3) == "task:12:3"


# ---- types in the history --------------------------------------------------------------------------------------


@pytest.mark.parametrize("change", [
    {"run_no": 0}, {"run_no": MAX_RUN_NO + 1}, {"run_no": True}, {"run_no": "1"}, {"run_no": None}, {"tenant_id": "x"},
    {"agent": "research"}, {"model_id": "x"}, {"estimate_minor": 410}, {"prompt": "x"},
])
def test_call_model_gets_the_run_and_nothing_else(change: dict[str, Any]) -> None:
    good = {**REF, "phase": "task:1:1", "run_no": MAX_RUN_NO}
    assert ModelCallInput.model_validate(good).model_dump(mode="json") == good
    with pytest.raises(ValidationError):
        ModelCallInput.model_validate({**good, **change})


@pytest.mark.parametrize("answer", [
    {}, {"outcome": "failed"}, {"outcome": "Reserved"},
    {"outcome": "reserved"}, {"outcome": "reserved", "phase": "plan"}, {"outcome": "reserved", "run_no": 1},
    {"outcome": "ready", "phase": "plan", "run_no": 1}, {"outcome": "measured", "run_no": 1},
    {"outcome": "not_yet"}, {"outcome": "not_yet", "seconds": 0}, {"outcome": "not_yet", "seconds": 151},
    {"outcome": "not_yet", "seconds": 1.5}, {"outcome": "not_yet", "seconds": True}, {"outcome": "unknown", "seconds": 5},
    {"outcome": "reserved", "phase": "plan", "run_no": 1, "seconds": 5},
    *[{"outcome": "overrun", name: 1} for name in ("charged_minor", "estimate_minor", "tokens_out", "tool", "error", "refusal_code")],
])
def test_a_wrong_run_answer_is_refused(answer: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        RunAnswer.model_validate(answer)


def test_run_answers_by_activity() -> None:
    """Every outcome belongs to an activity; an activity that acts for a goal can say why it does not."""
    values = {a.value: {o.value for o in outcomes} for a, outcomes in RUN_OUTCOMES.items()}
    cannot = {"tenant_not_active", "goal_not_found", "stale", "held"}
    assert values == {
        "reserve_run": {"reserved", "ready", "call_open", "nothing_due", "paused_budget", "blocked"} | cannot,
        "call_model": {"valid", "invalid", "stopped", "not_claimed"},
        "settle_run": {"nothing_open", "not_yet", "measured", "not_started", "stopped", "overrun", "unknown", "goal_not_found"},
        "use_run": {"used", "tool_due", "refused", "paused_budget", "blocked", "nothing_due"} | cannot,
        "run_tool": {"tool_done", "tool_denied", "nothing_due"} | cannot,
    }
    assert set().union(*values.values()) == {o.value for o in RunOutcome}
    assert {o.value for o in rc.ModelCallOutcome} == values["call_model"] - {"not_claimed"}
    assert {o.value for o in rc.SettlementOutcome} == values["settle_run"] - {"nothing_open", "not_yet", "goal_not_found"}
    for outcome in RunOutcome:
        more = {"reserved": {"phase": "task:12:3", "run_no": 999}, "not_yet": {"seconds": 150}}.get(outcome.value, {})
        answer = RunAnswer.model_validate({"outcome": outcome, **more})
        assert len(answer.model_dump_json()) <= 128
    assert len(ModelCallInput.model_validate({**REF, "phase": "task:12:3", "run_no": 999}).model_dump_json()) <= 256


def test_names_of_queue_and_activities() -> None:
    assert (rc.GOAL_TASK_QUEUE, rc.AGENT_TASK_QUEUE) == ("goal_control", "agent_model")
    assert set(GoalActivity) - set(RUN_OUTCOMES) == {"read_goal", "start_planning", "synthetic_step", "fail_goal", "expire_budget_pause"}
    assert rc.DIRECTOR_AGENT == "revenue_director" and rc.DIRECTOR_AGENT not in set(rc.SpecialistAgent)


# ---- value lists shared with migration 0005 ------------------------------------------------------------------


def test_value_lists_of_the_new_tables() -> None:
    assert {c.value for c in rc.ClaimedBy} == {"agent", "settlement"}
    assert {o.value for o in rc.ModelCallOutcome} == {"valid", "invalid", "stopped"}
    assert {o.value for o in rc.SettlementOutcome} == {"measured", "not_started", "stopped", "overrun", "unknown"}
    assert {c.value for c in rc.CallFailureCode} == {"context_too_large", "model_error", "model_timeout"}
    assert {*rc.CallFailureCode, *rc.AnswerRefusalCode} == rc.REFUSAL_CODES and len(rc.REFUSAL_CODES) == 15
    assert {d.value for d in rc.PolicyDecision} == {"allow", "deny"}
    assert {p.value for p in rc.PolicyPhase} == {"request", "pre_dispatch"}
    assert {r.value for r in rc.PolicyReasonCode} == {
        "run_not_valid", "goal_not_active", "unknown_tool", "tier_not_allowed", "not_permitted", "bad_arguments", "release_changed"}


# ---- limits ----------------------------------------------------------------------------------------------------


def test_limits_have_the_reviewed_values() -> None:
    """A change needs a review (OD-10). ``MODEL_CALL_LIMIT_SECONDS`` and ``RUN_SECONDS`` are in migration 0005 too."""
    assert (rc.MAX_PLAN_TASKS, rc.MAX_PLAN_CHAIN, rc.MAX_TASK_CALLS, rc.MAX_TASK_TOOL_CALLS) == (12, 4, 3, 2)
    assert (rc.MAX_COUNTED_ATTEMPTS, rc.MAX_CALLS_PER_PHASE, rc.MAX_RUN_NO, rc.MAX_CALLS_PER_AGENT_PROCESS) == (2, 5, 999, 4)
    assert (rc.MAX_ANSWER_BYTES, rc.MAX_STEP_ANSWER_BYTES, rc.MAX_ANSWER_DEPTH) == (16_384, 4_096, 8)
    assert (rc.MAX_INSTRUCTIONS_BYTES, rc.MAX_CONTEXT_BYTES, rc.MAX_OUTPUT_TOKENS, rc.MAX_TOOL_RESULT_BYTES) == (8_192, 16_384, 4_096, 4_096)
    assert (rc.MODEL_CALL_SECONDS, rc.MODEL_CALL_LIMIT_SECONDS, rc.RUN_SECONDS) == (120, 150, 450)
    assert (rc.HEARTBEAT_SECONDS, rc.HEARTBEAT_TIMEOUT_SECONDS, rc.CLAIM_WAIT_SECONDS) == (5, 20, 300)
    assert (rc.SETTLE_RETRY_SECONDS, rc.NOT_STARTED_WAIT_SECONDS, rc.SETTLEMENT_MISSING_AFTER_SECONDS) == (60, 300, 900)


def test_limits_fit_together() -> None:
    assert rc.HEARTBEAT_SECONDS < rc.HEARTBEAT_TIMEOUT_SECONDS < rc.MODEL_CALL_SECONDS < rc.MODEL_CALL_LIMIT_SECONDS
    assert rc.RUN_SECONDS == rc.CLAIM_WAIT_SECONDS + rc.MODEL_CALL_LIMIT_SECONDS
    assert rc.MAX_TASK_TOOL_CALLS == rc.MAX_TASK_CALLS - 1  # the last call must be ``finish``


def test_caps_have_the_ruled_values() -> None:
    """Q-70: 500, 2,000 and 25,000 rupees. Only a dated section of the owner changes one (OD-14)."""
    assert (rc.SPEND_CAP_PER_GOAL_MINOR, rc.SPEND_CAP_PER_TENANT_DAY_MINOR, rc.SPEND_CAP_GLOBAL_MONTH_MINOR) == (50_000, 200_000, 2_500_000)


# ---- prices ------------------------------------------------------------------------------------------------------

BAD_COUNTS = (None, -1, 1.0, 1.5, "1", True, float("nan"), MAX_SAFE_INTEGER + 1)


@pytest.mark.parametrize("bad", BAD_COUNTS, ids=repr)
def test_a_wrong_token_count_has_no_cost(bad: Any) -> None:
    """``None`` means: charge the full estimate, outcome ``unknown`` (§5.4, N4-15). Never 0 and never an error."""
    assert model_cost_minor(bad, 1) is None and model_cost_minor(1, bad) is None and model_cost_minor(bad, bad) is None


def test_no_reported_count_costs_more_than_the_reservation() -> None:
    """SR-143: the largest plausible counts cost exactly the estimate, and every higher count has no cost."""
    assert (rc.MAX_PLAUSIBLE_TOKENS_IN, rc.MAX_PLAUSIBLE_TOKENS_OUT) == (24_576, 4_096) == (24_576, rc.MAX_OUTPUT_TOKENS)
    assert model_cost_minor(rc.MAX_PLAUSIBLE_TOKENS_IN, rc.MAX_PLAUSIBLE_TOKENS_OUT) == MODEL_CALL_ESTIMATE_MINOR == 410
    for tokens in ((24_577, 0), (0, 4_097), (24_577, 4_097), (MAX_SAFE_INTEGER, 1), (1, MAX_SAFE_INTEGER)):
        assert model_cost_minor(*tokens) is None


@pytest.mark.parametrize("rate", ["", "-1", "1,5", " 1", "1e3", "NaN", "0", "0.0", 10, 1.5, None])
def test_a_wrong_rate_makes_no_table(rate: Any) -> None:
    for rates in ((rate, "1"), ("1", rate)):
        with pytest.raises(ValueError, match="rate"):
            PriceTable("x@0.1.0", *rates)


def test_cost_is_a_whole_number_of_paise_rounded_up() -> None:
    table = {(0, 0): 0, (1, 0): 1, (0, 1): 1, (100, 0): 1, (101, 0): 2, (25, 0): 1, (0, 25): 1, (0, 26): 2, (50, 12): 1, (50, 13): 2, (1_000, 1_000): 50}
    assert {counts: model_cost_minor(*counts) for counts in table} == table
    for tokens in ((7, 3), (24_576, 4_096), (999, 999), (24_576, 0)):
        cost = model_cost_minor(*tokens)
        exact = Fraction(tokens[0] * 10 + tokens[1] * 40, 1000)
        assert type(cost) is int and exact <= cost < exact + 1
    # Fractions of a paisa in a rate stay exact.
    assert PriceTable("x@0.1.0", "0.1", "0.2").cost_minor(10_000, 10_000) == 3
    assert PriceTable("x@0.1.0", "0.1", "0.2").cost_minor(10_000, 10_001) == 4


def test_the_estimate_covers_every_call_within_the_limits() -> None:
    assert (MOCK_PRICES.version, MOCK_PRICES.input_per_1000_price, MOCK_PRICES.output_per_1000_price) == ("mock-prices@0.1.0", "10", "40")
    largest = rc.MAX_INSTRUCTIONS_BYTES + rc.MAX_CONTEXT_BYTES
    assert MODEL_CALL_ESTIMATE_MINOR == model_cost_minor(largest, rc.MAX_OUTPUT_TOKENS) == 410
    assert (MOCK_PRICES.cost_minor(largest, rc.MAX_OUTPUT_TOKENS + 100) or 0) > MODEL_CALL_ESTIMATE_MINOR
    # Design §5.2: 12 tasks with 3 calls, and the plan, everything twice.
    assert 2 * (12 * 3 + 1) * MODEL_CALL_ESTIMATE_MINOR == 30_340 < rc.SPEND_CAP_PER_GOAL_MINOR


def test_errors_do_not_repeat_values() -> None:
    for model in (ModelCallInput, RunAnswer):
        with pytest.raises(ValidationError) as exc:
            model.model_validate({"phase": "marker-7f3a", "outcome": "marker-7f3a", "goal_id": "marker-7f3a"})
        assert "marker-7f3a" not in str(exc.value)
    assert UUID(json.loads(ModelCallInput.model_validate({**REF, "phase": "plan", "run_no": 1}).model_dump_json())["goal_id"])
