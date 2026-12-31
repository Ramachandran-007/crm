"""What the model sees: one JSON document, built from named fields only (S04 design section 4.4; S04-SEC-04, -11).

Every text that a customer or a tool wrote stands in it as a JSON string, below ``from_customer`` or ``tool_results``. JSON
escapes quotes and line breaks, so no text can close its field. The document never becomes a part of the instructions.

A value gets in only if it is named here. So neither an ID nor the customer's own spending limit, which is a part of
``goal_spec``, can come along (S04-ratified section 2.1). Nothing is cut: a document that is too large is an error.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from revenueos_contracts import (
    AGENT_TOOLS,
    MAX_CONTEXT_BYTES,
    GoalSuccessV1,
    GoalTargetV1,
    GoalType,
    PlanTaskV1,
    ToolName,
)

__all__ = ["ContextTooLargeError", "GoalFacts", "ToolResult", "director_data", "specialist_data"]

_AGENTS: Final = [
    {"agent": agent.value, "tools": sorted(tool.value for tool in tools)}
    for agent, tools in sorted(AGENT_TOOLS.items(), key=lambda item: item[0].value)
]


class ContextTooLargeError(Exception):
    """The call is not made (``context_too_large``)."""

    def __init__(self) -> None:
        super().__init__("the context is too large")


@dataclass(frozen=True, slots=True)
class GoalFacts:
    """The columns of the goal that the agent role reads. Only the two functions below choose what is sent."""

    goal_type: str
    goal_spec: Mapping[str, Any] = field(repr=False)
    text: str = field(repr=False)
    days_left: int


@dataclass(frozen=True, slots=True)
class ToolResult:
    tool: str
    arguments: Mapping[str, Any] = field(repr=False)
    result: Mapping[str, Any] = field(repr=False)


def director_data(goal: GoalFacts) -> str:
    target = GoalTargetV1.model_validate(goal.goal_spec["target"])
    success = GoalSuccessV1.model_validate(goal.goal_spec["success"])
    return _document(
        {
            "from_customer": {
                "goal_text": goal.text,
                "goal_type": GoalType(goal.goal_type).value,
                "industry": target.industry,
                "region": target.region,
                "success": {
                    "qualified_accounts": success.qualified_accounts,
                    "verified_meetings": success.verified_meetings,
                },
            },
            "days_left": goal.days_left,
            "agents": _AGENTS,
        }
    )


def specialist_data(goal: GoalFacts, task: PlanTaskV1, results: Sequence[ToolResult]) -> str:
    """The goal's own text is not in it."""
    target = GoalTargetV1.model_validate(goal.goal_spec["target"])
    return _document(
        {
            "task": {
                "agent": task.agent.value,
                "tools": [tool.value for tool in task.tools],
                "evidence": [kind.value for kind in task.evidence],
            },
            "from_customer": {"industry": target.industry, "region": target.region},
            "tool_results": [
                {"tool": ToolName(r.tool).value, "arguments": dict(r.arguments), "result": dict(r.result)}
                for r in results
            ],
        }
    )


def _document(value: dict[str, Any]) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(text.encode("utf-8")) > MAX_CONTEXT_BYTES:
        raise ContextTooLargeError
    return text
