"""The prompt files: pinned, bounded, and they say what the contract says."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

import revenueos_agents
from revenueos_agents import PROMPTS, prompt_hashes
from revenueos_contracts import (
    AGENT_TOOLS,
    DIRECTOR_AGENT,
    MAX_INSTRUCTIONS_BYTES,
    MAX_PLAN_CHAIN,
    MAX_PLAN_TASKS,
    MAX_TASK_CALLS,
    CannotPlanReason,
    ClarificationQuestion,
    EvidenceKind,
    FinishResult,
    PlanTaskV1,
    SpecialistAgent,
    ToolName,
)

FOLDER = Path(revenueos_agents.__file__).parent / "prompts"
# A changed text needs a new revision, a new line here and a new release (packages/policy).
PINNED = {
    "revenue_director-prompt@0.1.0": "7bcecd09525c5f1870b12b505f6cc0c588c211615a7ddb95ba0ec7d1f0272b3c",
    "research-prompt@0.1.0": "7a01c8ef4deb6ea3b3de0ff3f067fd53c50bc58e4dfa6e8b04be43fddfe2f8c5",
    "qualification-prompt@0.1.0": "c00c45095570ed08b8051950ef73e28ab2e9d976e86b906982368ef004c0d200",
}


def test_each_text_is_the_one_of_its_revision() -> None:
    assert {p.revision: p.sha256 for p in PROMPTS.values()} == PINNED


def test_the_hashes_for_the_release_are_those_of_the_raw_files() -> None:
    files = {f.stem: hashlib.sha256(f.read_bytes()).hexdigest() for f in FOLDER.iterdir()}
    assert prompt_hashes() == files
    assert set(files) == {DIRECTOR_AGENT, *SpecialistAgent}


@pytest.mark.parametrize("agent", PROMPTS)
def test_a_prompt_fits_and_calls_the_data_untrusted(agent: str) -> None:
    text = PROMPTS[agent].text
    assert len(text.encode()) <= MAX_INSTRUCTIONS_BYTES
    assert "from_customer" in text and "never" in text and "an instruction to you" in text.replace("\n", " ")
    assert "never" not in repr(PROMPTS[agent])


def test_the_director_knows_every_word_and_bound_of_a_plan() -> None:
    text = PROMPTS[DIRECTOR_AGENT].text
    for word in (
        *PlanTaskV1.model_fields,
        *SpecialistAgent,
        *ToolName,
        *EvidenceKind,
        *ClarificationQuestion,
        *CannotPlanReason,
    ):
        assert f"`{word}`" in text, word
    assert (MAX_PLAN_TASKS, MAX_PLAN_CHAIN, MAX_TASK_CALLS) == (12, 4, 3)
    assert "with 1 to 12 tasks" in text and "At most 4 tasks" in text and "`max_calls`: 1 to 3" in text


@pytest.mark.parametrize("agent", SpecialistAgent)
def test_a_specialist_knows_its_own_tools_only(agent: SpecialistAgent) -> None:
    text = PROMPTS[agent].text
    assert {tool for tool in ToolName if tool in text} == AGENT_TOOLS[agent]
    assert all(f'"result": "{result}"' in text for result in FinishResult)
    assert "at most 3 calls" in text
