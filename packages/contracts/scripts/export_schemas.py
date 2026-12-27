#!/usr/bin/env python3
"""Export JSON Schemas (draft 2020-12) for every public contract.

Usage:
    python scripts/export_schemas.py            # write docs/contracts/schemas/*.json
    python scripts/export_schemas.py --check    # exit 1 if committed schemas drift
    python scripts/export_schemas.py --out DIR  # write elsewhere

Output is deterministic (sorted keys, 2-space indent, trailing newline).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter

from revenueos_contracts import (
    ApprovalDecisionV1,
    ApprovalRequestV1,
    AuditRecordV1,
    ErrorV1,
    EventEnvelopeV1,
    GoalAcceptedV1,
    GoalBlockedPayloadV1,
    GoalBudgetExpiredPayloadV1,
    GoalBudgetPausedPayloadV1,
    GoalCancelledPayloadV1,
    GoalCommandResultV1,
    GoalCommandV1,
    GoalCreatedPayloadV1,
    GoalCreateV1,
    GoalEventPageV1,
    GoalFailedPayloadV1,
    GoalPausedPayloadV1,
    GoalPlanAcceptedPayloadV1,
    GoalPlanningStartedPayloadV1,
    GoalReadV1,
    GoalRef,
    GoalResumedPayloadV1,
    GoalTransitionInput,
    GoalWorkflowState,
    IndustryPackManifestV1,
    ModelCallInput,
    PlanAnswerV1,
    RunAnswer,
    Snapshot,
    StepAnswerV1,
    SyntheticStepInput,
    __version__,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO_ROOT / "docs" / "contracts" / "schemas"

# file stem -> (model, JSON Schema mode). Requests use "validation" (what we
# accept); server-produced bodies use "serialization" (what we emit). An answer of a
# model is a union of models.
SCHEMAS: dict[str, tuple[Any, str]] = {
    "goal_create.v1": (GoalCreateV1, "validation"),
    "goal_accepted.v1": (GoalAcceptedV1, "serialization"),
    "goal_read.v1": (GoalReadV1, "serialization"),
    "error.v1": (ErrorV1, "serialization"),
    "event_envelope.v1": (EventEnvelopeV1, "serialization"),
    "event_payload.goal_created.v1": (GoalCreatedPayloadV1, "serialization"),
    "event_payload.goal_paused.v1": (GoalPausedPayloadV1, "serialization"),
    "event_payload.goal_resumed.v1": (GoalResumedPayloadV1, "serialization"),
    "event_payload.goal_cancelled.v1": (GoalCancelledPayloadV1, "serialization"),
    "event_payload.goal_planning_started.v1": (GoalPlanningStartedPayloadV1, "serialization"),
    "event_payload.goal_failed.v1": (GoalFailedPayloadV1, "serialization"),
    "event_payload.goal_plan_accepted.v1": (GoalPlanAcceptedPayloadV1, "serialization"),
    "event_payload.goal_blocked.v1": (GoalBlockedPayloadV1, "serialization"),
    "event_payload.goal_budget_paused.v1": (GoalBudgetPausedPayloadV1, "serialization"),
    "event_payload.goal_budget_expired.v1": (GoalBudgetExpiredPayloadV1, "serialization"),
    "plan_answer.v1": (PlanAnswerV1, "validation"),
    "step_answer.v1": (StepAnswerV1, "validation"),
    "model_call_input.v1": (ModelCallInput, "serialization"),
    "run_answer.v1": (RunAnswer, "serialization"),
    "goal_ref.v1": (GoalRef, "serialization"),
    "goal_transition_input.v1": (GoalTransitionInput, "serialization"),
    "synthetic_step_input.v1": (SyntheticStepInput, "serialization"),
    "goal_snapshot.v1": (Snapshot, "serialization"),
    "goal_workflow_state.v1": (GoalWorkflowState, "serialization"),
    "goal_command.v1": (GoalCommandV1, "validation"),
    "goal_command_result.v1": (GoalCommandResultV1, "serialization"),
    "goal_event_page.v1": (GoalEventPageV1, "serialization"),
    "audit_record.v1": (AuditRecordV1, "serialization"),
    "approval_request.v1": (ApprovalRequestV1, "serialization"),
    "approval_decision.v1": (ApprovalDecisionV1, "validation"),
    "industry_pack_manifest.v1": (IndustryPackManifestV1, "validation"),
}


def render(stem: str, model: Any, mode: str) -> str:
    is_model = isinstance(model, type) and issubclass(model, BaseModel)
    schema = model.model_json_schema(mode=mode) if is_model else TypeAdapter(model).json_schema(mode=mode)  # type: ignore[arg-type]
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"urn:revenueos:contracts:{stem}",
        "x-revenueos-contracts-version": __version__,
        **schema,
    }
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    out: Path = args.out
    drift: list[str] = []
    if not args.check:
        out.mkdir(parents=True, exist_ok=True)
    for stem, (model, mode) in SCHEMAS.items():
        path = out / f"{stem}.json"
        text = render(stem, model, mode)
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                drift.append(path.name)
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path}")
    if args.check:
        if drift:
            print("schema drift: " + ", ".join(drift), file=sys.stderr)
            return 1
        print(f"schemas up to date ({len(SCHEMAS)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
