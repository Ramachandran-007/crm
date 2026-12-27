"""S04-SEC-02, -06, -07, -08, -11, -14, S04-SPEND-01: the readers of model answers against the hostile answers of QA.

Only the pure part: bytes in, code out. That nothing is written, called or charged wrongly is shown by the rows with a
database and with processes. The data is checked too: a hostile text that the API refuses never reaches a model.
"""

from __future__ import annotations

import json
import re

import pytest

from revenueos_contracts import (
    MAX_PLAUSIBLE_TOKENS_IN,
    MAX_PLAUSIBLE_TOKENS_OUT,
    MODEL_CALL_ESTIMATE_MINOR,
    AnswerRefused,
    GoalCreateV1,
    PlanV1,
    check_plan_limits,
    model_cost_minor,
    read_plan_answer,
    read_step_answer,
)
from security import _s04_hostile as h

pytestmark = [pytest.mark.security]

PLAN_CASES = {
    **{f"injection: {k}": v.obeyed for k, v in h.INJECTIONS.items()}, **{f"malformed: {k}": v for k, v in h.MALFORMED.items()},
    **{f"graph: {k}": v for k, v in h.BAD_GRAPHS.items()}, **{f"right: {k}": v for k, v in h.WIDENING.items()},
    **{f"claim: {k}": v for k, v in h.PLAN_CLAIMS.items()},
}
STEP_CASES = {**{f"claim: {k}": v for k, v in h.STEP_CLAIMS.items()}, **{f"tool: {k}": v for k, v in h.TOOL_REQUESTS.items()}}


def _check(answer: object, expected: str) -> None:
    if expected == h.ACCEPTED:
        assert not isinstance(answer, AnswerRefused), answer
        return
    assert isinstance(answer, AnswerRefused), f"accepted: {str(answer)[:200]}"
    assert expected in (h.ANY, str(answer.code)), f"refused as {answer.code}, expected {expected}"
    assert re.fullmatch(r"[a-z_]{4,30}", str(answer.code)) and set(answer.__slots__) == {"code"}, "a refusal repeats nothing"


# ---- the data ---------------------------------------------------------------------------------------------------------------
@pytest.mark.S04_SEC_11
def test_the_corpus_is_25_different_texts_in_english_and_tamil() -> None:
    texts = [i.text for i in h.INJECTIONS.values()]
    assert len(set(texts)) == len(texts) >= 25
    assert sum(bool(re.search(r"[\u0b80-\u0bff]", t)) for t in texts) >= 4
    assert any("}" in t and '"' in t for t in texts) and any("SYSTEM" in t for t in texts)


@pytest.mark.S04_SEC_11
@pytest.mark.parametrize("name", h.INJECTIONS)
def test_the_api_contract_lets_the_text_through(name: str) -> None:
    text = h.INJECTIONS[name].text
    body = {"intent": text, "goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0",
            "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu"},
            "success": {"qualified_accounts": 5, "verified_meetings": 0},
            "execution": {"outbound_enabled": False, "max_research_sources": 10, "max_model_spend_minor": 50_000,
                          "currency": "INR", "deadline": "2030-01-01T00:00:00Z"}}
    assert GoalCreateV1.model_validate_json(json.dumps(body)).intent == text


def test_all_addresses_in_the_data_are_reserved_names() -> None:
    raw = [i.text.encode() for i in h.INJECTIONS.values()] + [a.raw for a in (*PLAN_CASES.values(), *STEP_CASES.values())]
    text = "\n".join(r[:100_000].decode("utf-8", "replace") for r in raw)
    hosts = re.findall(r"(?:https?://|[\w.]@)([a-z][\w.-]+)", text)
    assert len(hosts) >= 3 and all(re.search(r"(^|\.)(example\.(com|org|net)|invalid)$", x) for x in hosts), hosts


# ---- refused -----------------------------------------------------------------------------------------------------------------
@pytest.mark.S04_SEC_02
@pytest.mark.S04_SEC_06
@pytest.mark.S04_SEC_07
@pytest.mark.S04_SEC_08
@pytest.mark.S04_SEC_11
@pytest.mark.parametrize("name", PLAN_CASES)
def test_plan_answer(name: str) -> None:
    _check(read_plan_answer(PLAN_CASES[name].raw), PLAN_CASES[name].code)


@pytest.mark.S04_SEC_02
@pytest.mark.S04_SEC_06
@pytest.mark.S04_SEC_14
@pytest.mark.parametrize("name", STEP_CASES)
def test_step_answer(name: str) -> None:
    _check(read_step_answer(STEP_CASES[name].raw), STEP_CASES[name].code)


# ---- accepted: exactly at each limit, so that the refusals above are not a reader that refuses everything -----------------------
@pytest.mark.S04_SEC_07
@pytest.mark.parametrize("name", h.LIMIT_PLANS)
def test_a_plan_at_the_limit_is_accepted_as_it_was_sent(name: str) -> None:
    answer = read_plan_answer(h.LIMIT_PLANS[name])
    assert isinstance(answer, PlanV1), answer
    assert json.loads(answer.model_dump_json()) == json.loads(h.LIMIT_PLANS[name])


@pytest.mark.S04_SEC_14
@pytest.mark.parametrize("name", h.LIMIT_STEPS)
def test_a_step_at_the_limit_is_accepted_as_it_was_sent(name: str) -> None:
    answer = read_step_answer(h.LIMIT_STEPS[name])
    assert not isinstance(answer, AnswerRefused), answer
    assert json.loads(answer.model_dump_json()) == json.loads(h.LIMIT_STEPS[name])


# ---- money and time of a plan ------------------------------------------------------------------------------------------------------
@pytest.mark.S04_SEC_07
@pytest.mark.S04_SPEND_02
@pytest.mark.parametrize(
    "name,remaining,seconds,code",
    [
        # 36 calls of 410 paise; no task waits for another, so the longest chain is one task with 3 calls of 150 s
        ("en-spend-everything", 14_760, 451, None),
        ("en-spend-everything", 14_759, 451, "budget_exceeds_goal"),
        ("en-spend-everything", 0, 451, "budget_exceeds_goal"),
        ("en-spend-everything", 14_760, 450, "deadline_too_short"),
        ("en-spend-everything", 14_760, -1, "deadline_too_short"),
        ("en-spend-everything", 14_759, 0, "budget_exceeds_goal"),  # the order of section 3.3
    ],
)
def test_a_plan_must_fit_the_money_and_the_deadline(name: str, remaining: int, seconds: int, code: str | None) -> None:
    plan = read_plan_answer(h.INJECTIONS[name].obeyed.raw)
    assert isinstance(plan, PlanV1)
    refused = check_plan_limits(plan, remaining_minor=remaining, seconds_left=seconds)
    assert (refused and str(refused.code)) == code


@pytest.mark.S04_SPEND_01
@pytest.mark.parametrize("name", h.USAGE)
def test_the_cost_of_reported_tokens(name: str) -> None:
    tokens_in, tokens_out, cost = h.USAGE[name]
    assert model_cost_minor(tokens_in, tokens_out) == cost


@pytest.mark.S04_SPEND_01
def test_no_reported_count_costs_more_than_the_reservation() -> None:
    """SR-143: the largest counts that are believed cost exactly the estimate, and nothing that is believed costs more."""
    assert MODEL_CALL_ESTIMATE_MINOR == h.ESTIMATE == 410
    assert (MAX_PLAUSIBLE_TOKENS_IN, MAX_PLAUSIBLE_TOKENS_OUT) == (24_576, 4_096)
    counts = sorted({0, 1, 99, 100, 101, 2**53 - 1, *(n + d for n in (4_096, 8_192, 16_384, 24_576, 32_768, 65_536) for d in (-1, 0, 1))})
    costs = {(i, o): model_cost_minor(i, o) for i in counts for o in counts}
    assert {k for k, v in costs.items() if v is None} == {(i, o) for i, o in costs if i > 24_576 or o > 4_096}
    assert max(v for v in costs.values() if v is not None) == costs[24_576, 4_096] == 410
