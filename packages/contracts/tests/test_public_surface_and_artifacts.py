"""Public import surface, purity, committed examples and schema drift."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

import revenueos_contracts
from revenueos_contracts import (
    AnswerRefusalCode,
    AnswerRefused,
    ApprovalDecisionV1,
    ApprovalRequestV1,
    AuditRecordV1,
    CanonicalJsonError,
    CanonicalJsonReason,
    ErrorCode,
    ErrorV1,
    EventEnvelopeV1,
    GoalAcceptedV1,
    GoalCommandResultV1,
    GoalCommandV1,
    GoalCreateV1,
    GoalEventPageV1,
    GoalReadV1,
    GoalRef,
    IndustryPackManifestV1,
    ModelCallInput,
    RunAnswer,
    Snapshot,
    error_code_for_validation,
    parse_json_strict,
    read_plan_answer,
    read_step_answer,
)

from .conftest import EXAMPLES_DIR

PKG_DIR = Path(revenueos_contracts.__file__).parent
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_schemas.py"


def test_s01_surface_importable() -> None:
    from revenueos_contracts import (  # noqa: F401
        ErrorCode,
        ErrorV1,
        EventEnvelopeV1,
        GoalAcceptedV1,
        GoalCreateV1,
        GoalReadV1,
        canonical_request_hash,
        validate_idempotency_key,
    )

    for name in ("GoalCreateV1", "GoalAcceptedV1", "GoalReadV1", "ErrorV1", "ErrorCode",
                 "EventEnvelopeV1", "canonical_request_hash", "validate_idempotency_key",
                 "parse_json_strict", "CanonicalJsonError", "request_fingerprint", "OUTBOX_COLUMN_MAP",
                 "safe_validation_details", "error_code_for_validation"):
        assert name in revenueos_contracts.__all__
        assert hasattr(revenueos_contracts, name)


def test_all_names_resolve() -> None:
    missing = [n for n in revenueos_contracts.__all__ if not hasattr(revenueos_contracts, n)]
    assert not missing


FORBIDDEN_IMPORTS = {"fastapi", "starlette", "sqlalchemy", "alembic", "temporalio", "openai",
                     "requests", "httpx", "psycopg", "psycopg2", "asyncpg", "yaml", "boto3", "agents"}


@pytest.mark.parametrize("path", sorted(PKG_DIR.glob("*.py")), ids=lambda p: p.name)
def test_contracts_are_pure(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots = {node.module.split(".")[0]}
        else:
            continue
        assert not roots & FORBIDDEN_IMPORTS, f"{path.name} imports {roots & FORBIDDEN_IMPORTS}"


def test_import_does_not_load_frameworks() -> None:
    code = (
        "import sys, revenueos_contracts; "
        f"bad = {sorted(FORBIDDEN_IMPORTS)!r}; "
        "print([m for m in bad if m in sys.modules])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


# ---- committed examples -------------------------------------------------------

EXAMPLE_MODELS: dict[str, type[BaseModel]] = {
    "goal_create": GoalCreateV1,
    "goal_accepted": GoalAcceptedV1,
    "goal_read": GoalReadV1,
    "goal_command": GoalCommandV1,
    "goal_command_result": GoalCommandResultV1,
    "goal_event_page": GoalEventPageV1,
    "audit_record": AuditRecordV1,
    "event": EventEnvelopeV1,
    "goal_ref": GoalRef,
    "goal_snapshot": Snapshot,
    "model_call_input": ModelCallInput,
    "run_answer": RunAnswer,
    "error": ErrorV1,
    "approval_request": ApprovalRequestV1,
    "approval_decision": ApprovalDecisionV1,
    "industry_pack": IndustryPackManifestV1,
}

examples_present = pytest.mark.skipif(not EXAMPLES_DIR.is_dir(), reason="docs/contracts/examples not present")


def _all_examples() -> list[Path]:
    found = sorted(EXAMPLES_DIR.glob("*.json")) if EXAMPLES_DIR.is_dir() else []
    return [p for p in found if p.name.split(".")[0] not in ANSWER_READERS]


# Answers of a model are read by their own readers, which give a code and never raise (0.6.0).
ANSWER_READERS: dict[str, Callable[[bytes], object]] = {"plan_answer": read_plan_answer, "step_answer": read_step_answer}


@pytest.mark.skipif(not EXAMPLES_DIR.is_dir(), reason="docs/contracts/examples not present")
def test_answer_examples() -> None:
    """``<reader>.invalid.<code>.json`` is refused with that code; every other one is accepted."""
    seen = set()
    for path in sorted(EXAMPLES_DIR.glob("*_answer.*json")):
        prefix, *middle = path.name.removesuffix(".json").split(".")
        if prefix not in ANSWER_READERS:
            continue
        answer = ANSWER_READERS[prefix](path.read_bytes())
        seen.add((prefix, *middle))
        if middle[0] == "invalid":
            assert answer == AnswerRefused(AnswerRefusalCode(middle[1])), path.name
        else:
            assert not isinstance(answer, AnswerRefused), path.name
    assert seen == {
        ("plan_answer", "plan"), ("plan_answer", "needs_clarification"), ("plan_answer", "cannot_plan"),
        ("plan_answer", "invalid", "schema"), ("plan_answer", "invalid", "dependency_order"), ("plan_answer", "invalid", "tool_not_allowed"),
        ("step_answer", "tool_request"), ("step_answer", "finish"), ("step_answer", "invalid", "schema")}


# Number-rule examples fail at parse time (step parse_canonical), with this reason.
NUMBER_RULE_EXAMPLES: dict[str, CanonicalJsonReason] = {
    "goal_create.invalid.amount_float.json": CanonicalJsonReason.NON_INTEGER_NUMBER,
    "goal_create.invalid.number_fraction_zero.json": CanonicalJsonReason.NON_INTEGER_NUMBER,
    "goal_create.invalid.number_fraction.json": CanonicalJsonReason.NON_INTEGER_NUMBER,
    "goal_create.invalid.number_exponent.json": CanonicalJsonReason.NON_INTEGER_NUMBER,
    "goal_create.invalid.number_exponent_upper.json": CanonicalJsonReason.NON_INTEGER_NUMBER,
    "goal_create.invalid.number_negative_zero.json": CanonicalJsonReason.NEGATIVE_ZERO,
    "goal_create.invalid.amount_above_2_53_minus_1.json": CanonicalJsonReason.INTEGER_OUT_OF_RANGE,
    "goal_command.invalid.number_fraction_zero.json": CanonicalJsonReason.NON_INTEGER_NUMBER,
    # NEG-51: not a number, but refused at the same step.
    "goal_command.invalid.duplicate_command.json": CanonicalJsonReason.DUPLICATE_KEY,
}


def _validate_raw(model: type[BaseModel], raw: bytes) -> BaseModel:
    """What the API does: strict parse (number rule, I-JSON) THEN model validation."""
    return model.model_validate(parse_json_strict(raw))


@examples_present
@pytest.mark.parametrize("path", _all_examples(), ids=lambda p: p.name)
def test_examples(path: Path) -> None:
    prefix = path.name.split(".")[0]
    model = EXAMPLE_MODELS[prefix]
    raw = path.read_bytes()
    if path.name in NUMBER_RULE_EXAMPLES:
        with pytest.raises(CanonicalJsonError) as exc:
            parse_json_strict(raw)
        assert exc.value.reason is NUMBER_RULE_EXAMPLES[path.name]
    elif ".invalid." in path.name:
        parse_json_strict(raw)  # syntactically fine; the model must reject it
        with pytest.raises(ValidationError):
            _validate_raw(model, raw)
    else:
        _validate_raw(model, raw)


@examples_present
def test_number_rule_examples_exist_and_negative_zero_needs_the_parser() -> None:
    names = {p.name for p in _all_examples()}
    assert set(NUMBER_RULE_EXAMPLES) <= names
    assert {p.name for p in EXAMPLES_DIR.glob("goal_create.invalid.number_*.json")} <= set(NUMBER_RULE_EXAMPLES)
    # json.loads turns -0 into 0, which the model accepts: only the raw-token
    # check in parse_json_strict can reject it.
    lax = json.loads((EXAMPLES_DIR / "goal_create.invalid.number_negative_zero.json").read_text())
    GoalCreateV1.model_validate(lax)


@examples_present
def test_examples_cover_required_cases() -> None:
    names = {p.name for p in _all_examples()}
    for required in ("goal_create.valid.json", "goal_create.invalid.outbound_enabled_true.json",
                     "goal_create.invalid.tenant_id_in_body.json", "event.goal_created.json",
                     "goal_create.invalid.unsupported_goal_type.json", "goal_create.invalid.currency_not_inr.json",
                     "goal_create.invalid.amount_float.json", "goal_accepted.json",
                     "goal_accepted.invalid.free_text_next.json", "event.invalid.legacy_s00_nested_shape.json",
                     "error.spend_cap_reached.json", "error.method_not_allowed.json",
                     "goal_create.invalid.number_negative_zero.json",
                     "goal_create.invalid.number_exponent.json", "goal_create.invalid.number_fraction_zero.json",
                     "goal_command.valid.json", "goal_command.invalid.reason_not_allowed.json",
                     "goal_command_result.applied.json", "goal_command_result.no_change.json",
                     "event.goal_paused.json", "event.goal_resumed.json", "event.goal_cancelled.json",
                     "goal_command_result.resumed_to_accepted.json", "goal_ref.json", "goal_snapshot.json",
                     "event.goal_planning_started.json", "event.goal_failed.json",
                     "event.goal_plan_accepted.json", "event.goal_blocked.json", "event.goal_budget_paused.json",
                     "event.goal_budget_expired.json", "event.goal_resumed_from_budget_pause.json",
                     "model_call_input.json", "run_answer.reserved.json", "run_answer.not_yet.json",
                     "goal_event_page.json", "audit_record.applied.json", "audit_record.refused.json"):
        assert required in names
    for code in ErrorCode:
        assert f"error.{code.value}.json" in names, f"no example for {code.value}"
    assert "error.idempotency_conflict.json" not in names


@examples_present
@pytest.mark.parametrize("path", [p for p in _all_examples() if p.name.startswith("error.")
                                  and ".invalid." not in p.name], ids=lambda p: p.name)
def test_error_example_filename_matches_code(path: Path) -> None:
    body = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == f"error.{body['code']}.json"


@examples_present
@pytest.mark.parametrize("path", [p for p in _all_examples() if p.name.startswith("goal_create.invalid.")],
                         ids=lambda p: p.name)
def test_invalid_goal_examples_map_to_the_right_422_code(path: Path) -> None:
    with pytest.raises((ValidationError, CanonicalJsonError)) as exc:
        _validate_raw(GoalCreateV1, path.read_bytes())
    expected = ErrorCode.UNSUPPORTED_GOAL_TYPE if "goal_type" in path.name else ErrorCode.VALIDATION_FAILED
    assert error_code_for_validation(exc.value) is expected


# ---- schema drift --------------------------------------------------------------

def test_committed_schemas_up_to_date() -> None:
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, check=False
    )
    assert out.returncode == 0, out.stderr


def test_export_writes_valid_json(tmp_path: Path) -> None:
    subprocess.run([sys.executable, str(SCRIPT), "--out", str(tmp_path)], check=True, capture_output=True)
    files = sorted(tmp_path.glob("*.json"))
    assert len(files) == 31  # 9 in S01, 7 added by 0.4.0, 7 by 0.5.0, 8 by 0.6.0
    goal = json.loads((tmp_path / "goal_create.v1.json").read_text(encoding="utf-8"))
    assert goal["additionalProperties"] is False
    assert "tenant_id" not in goal["properties"]
    assert goal["$schema"] == "https://json-schema.org/draft/2020-12/schema"


_ALL_SOURCES = sorted(
    [*PKG_DIR.glob("*.py"), *Path(__file__).parent.glob("*.py"), SCRIPT]
)


@pytest.mark.parametrize("path", _ALL_SOURCES, ids=lambda p: p.name)
def test_no_invisible_or_bidi_characters_in_source(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    bad = [c for c in text if c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200b\ufeff"]
    assert not bad
