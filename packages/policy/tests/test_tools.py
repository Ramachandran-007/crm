"""The two tools (S04 design §7.1): what they give, how much, and nothing of anybody else."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from revenueos_contracts import MAX_TOOL_RESULT_BYTES, GoalCreateV1

from revenueos_policy.tools import ToolFailed, goal_summary, synthetic_accounts

SPEC: dict[str, Any] = {
    "goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0",
    "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu"},
    "success": {"qualified_accounts": 5, "verified_meetings": 0},
    "execution": {"outbound_enabled": False, "max_research_sources": 5, "max_model_spend_minor": 20_000, "currency": "INR",
                  "deadline": "2027-01-01T00:00:00Z"},
}  # fmt: skip


@pytest.mark.parametrize("spec", [
    None, [], {}, "x", SPEC | {"target": None}, SPEC | {"target": {"industry": "electronics"}}, SPEC | {"success": {}},
    SPEC | {"success": {"qualified_accounts": "5", "verified_meetings": 0}}, SPEC | {"goal_type": 1},
    SPEC | {"target": {"industry": "electronics", "region": "x" * 121}}, SPEC | {"target": {"industry": "x" * 65, "region": "Goa"}},
], ids=lambda s: str(s)[:40])
def test_a_goal_that_cannot_be_read_gives_no_half_answer(spec: Any) -> None:
    with pytest.raises(ToolFailed) as e:
        goal_summary(spec)
    assert "electronics" not in str(e.value)


def test_the_summary_has_five_facts_and_nothing_else() -> None:
    result = goal_summary(SPEC | {"intent": "PLANTED", "requested_by": "PLANTED"})
    assert result == {
        "goal_type": "research_accounts", "industry": "electronics_manufacturing", "region": "Tamil Nadu",
        "qualified_accounts": 5, "verified_meetings": 0,
    }  # fmt: skip


def test_the_largest_goal_fits() -> None:
    body = SPEC | {
        "intent": "x", "target": {"industry": "x" * 64, "region": "\U0001f600" * 120},
        "success": {"qualified_accounts": 10_000, "verified_meetings": 1_000},
    }  # fmt: skip
    spec = GoalCreateV1.model_validate(body).model_dump(mode="json", exclude={"intent"})
    assert len(json.dumps(goal_summary(spec)).encode()) <= MAX_TOOL_RESULT_BYTES


@pytest.mark.parametrize("limit", [0, 21, -1, True, None, "5"])
def test_a_limit_outside_the_schema_is_not_repaired(limit: Any) -> None:
    with pytest.raises(ToolFailed):
        synthetic_accounts(limit)


def test_accounts_are_invented_the_same_each_time_and_fit() -> None:
    everything = synthetic_accounts(20)
    assert everything == synthetic_accounts(20) and len(everything["accounts"]) == 20
    for n in range(1, 21):
        assert synthetic_accounts(n)["accounts"] == everything["accounts"][:n]
    raw = json.dumps(everything)
    assert len(raw.encode()) <= MAX_TOOL_RESULT_BYTES
    assert all(re.fullmatch(r"Invented Company [0-9]{2}", a["name"]) for a in everything["accounts"])
    assert not re.search(r"@|https?:|www\.|[0-9]{7,}", raw)  # no address of any kind
    everything["accounts"].clear()
    assert len(synthetic_accounts(20)["accounts"]) == 20  # a caller cannot change it for the next one
