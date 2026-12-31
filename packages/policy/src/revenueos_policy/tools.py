"""The two tools of S04 (S04_PLANNER_DESIGN.md §7.1). Both only read, inside the transaction of the gateway.

There is no other tool code, so a wrong decision could not send, write or delete anything. Neither takes an ID, an address
or a text: the goal comes from the gateway, which found it from the run.
"""

from __future__ import annotations

import json
from typing import Any, Final

from revenueos_contracts import GoalSuccessV1, GoalTargetV1, GoalType, parse_json_strict

from .release import package_file

__all__ = ["ToolFailed", "goal_summary", "synthetic_accounts"]


class ToolFailed(Exception):
    """The tool has no result. The text is fixed and holds nothing of the goal."""


def goal_summary(goal_spec: object) -> dict[str, Any]:
    """Goal type, industry, region and success numbers. ``region`` is a text of the customer: data for a model, no order."""
    try:
        if not isinstance(goal_spec, dict):
            raise ValueError("not an object")
        goal_type = GoalType(goal_spec["goal_type"])
        target = GoalTargetV1.model_validate(goal_spec["target"])
        success = GoalSuccessV1.model_validate(goal_spec["success"])
    except (KeyError, ValueError):
        raise ToolFailed("the stored goal cannot be summarised") from None
    return {
        "goal_type": goal_type.value,
        "industry": target.industry,
        "region": target.region,
        "qualified_accounts": success.qualified_accounts,
        "verified_meetings": success.verified_meetings,
    }


_ACCOUNTS: Final = json.dumps(parse_json_strict(package_file("synthetic_accounts.json"))["accounts"])


def synthetic_accounts(limit: object) -> dict[str, Any]:
    """The first ``limit`` invented companies of the released file."""
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ToolFailed("the limit is not in the schema")
    return {"accounts": json.loads(_ACCOUNTS)[:limit]}
