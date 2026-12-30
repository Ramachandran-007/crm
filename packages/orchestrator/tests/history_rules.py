"""What a history of the goal workflow may contain (S03 design section 9, S04 design section 13), as a check for tests and
for the recorder."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Iterator
from typing import Any

from revenueos_contracts import GoalTransitionInput, ModelCallInput, RunAnswer, Snapshot, SyntheticStepInput
from revenueos_orchestrator.failures import ACTIVITY_FAILED, HIDDEN, INVALID_INPUT

MODELS = (GoalTransitionInput, SyntheticStepInput, Snapshot, ModelCallInput, RunAnswer)
PAYLOAD_FIELDS = {field for model in MODELS for field in model.model_fields}
FAILURE_TEXTS = {ACTIVITY_FAILED, INVALID_INPUT, HIDDEN, "not_this_goal", ""} | {
    f"activity {kind} timeout" for kind in ("StartToClose", "ScheduleToStart", "Heartbeat")
}  # the timeouts are texts of the server
# Codes, IDs and times. A text of a person or of a model has a space or more characters.
VALUE = re.compile(r"[A-Za-z0-9_:.+-]{1,64}")
PATCH = re.compile(r"s04-plan-[0-9]{1,4}")  # the SDK writes it into a marker and into a search attribute


def _is_patch(value: Any) -> bool:
    if isinstance(value, dict):
        return value.keys() == {"id", "deprecated"} and bool(PATCH.fullmatch(value["id"])) and value["deprecated"] is False
    return isinstance(value, list) and all(isinstance(v, str) and PATCH.fullmatch(v) for v in value)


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
            if _is_patch(value):
                continue
            if isinstance(value, dict) and any(isinstance(v, str) and not VALUE.fullmatch(v) for v in value.values()):
                found.append("a payload with a text")
            if isinstance(value, dict) and not value.keys() <= PAYLOAD_FIELDS:
                found.append(f"payload fields {sorted(value.keys() - PAYLOAD_FIELDS)}")
            elif not isinstance(value, dict | int | None):
                found.append("a payload that is neither an object nor a number")
    return sorted(set(found))
