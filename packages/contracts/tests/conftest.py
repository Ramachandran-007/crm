from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLES_DIR = REPO_ROOT / "docs" / "contracts" / "examples"
SCHEMAS_DIR = REPO_ROOT / "docs" / "contracts" / "schemas"

VALID_GOAL: dict[str, Any] = {
    "intent": "Prepare a permitted B2B manufacturing services prospecting campaign",
    "goal_type": "research_accounts",
    "industry_pack": "b2b_technology_services@0.1.0",
    "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu, India"},
    "success": {"qualified_accounts": 30, "verified_meetings": 5},
    "execution": {
        "outbound_enabled": False,
        "max_research_sources": 100,
        "max_model_spend_minor": 20000,
        "currency": "INR",
        "deadline": "2026-12-31T18:30:00+05:30",
    },
}


@pytest.fixture
def valid_goal() -> dict[str, Any]:
    return copy.deepcopy(VALID_GOAL)
