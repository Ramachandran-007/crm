"""What a history of the goal workflow may contain (design section 9), as a check for tests and for the recorder."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from typing import Any

from revenueos_contracts import GoalTransitionInput, Snapshot, SyntheticStepInput
from revenueos_orchestrator.failures import ACTIVITY_FAILED, HIDDEN, INVALID_INPUT

PAYLOAD_FIELDS = {*GoalTransitionInput.model_fields, *SyntheticStepInput.model_fields, *Snapshot.model_fields}
# The last but one is a text of the server.
FAILURE_TEXTS = {ACTIVITY_FAILED, INVALID_INPUT, HIDDEN, "not_this_goal", "activity StartToClose timeout", ""}


def _walk(node: Any, key: str = "") -> Iterator[tuple[str, Any]]:
    yield key, node
    for name, value in node.items() if isinstance(node, dict) else ((key, v) for v in node) if isinstance(node, list) else ():
        yield from _walk(value, name)


def problems(history: str) -> list[str]:
    found = []
    for key, node in _walk(json.loads(history)):
        if key == "stackTrace" and node:
            found.append("a stack trace")
        if not isinstance(node, dict):
            continue
        if key in ("failure", "lastFailure") and node.get("message", "") not in FAILURE_TEXTS:
            found.append("a failure with a text of its own")
        if key in ("failure", "lastFailure") and "cause" in node:
            found.append("a failure with a cause")
        if isinstance(node.get("data"), str) and "metadata" in node:
            raw = base64.b64decode(node["data"])
            value = json.loads(raw) if raw else None
            if len(raw) > 1024:
                found.append("a payload of more than 1 KB")
            if isinstance(value, dict) and not value.keys() <= PAYLOAD_FIELDS:
                found.append(f"payload fields {sorted(value.keys() - PAYLOAD_FIELDS)}")
            elif not isinstance(value, dict | int | None):
                found.append("a payload that is neither an object nor a number")
    return sorted(set(found))
