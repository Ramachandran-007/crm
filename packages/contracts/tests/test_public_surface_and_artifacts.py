"""Public import surface, purity, committed examples and schema drift."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

import revenueos_contracts
from revenueos_contracts import (
    ApprovalDecisionV1,
    ApprovalRequestV1,
    ErrorCode,
    ErrorV1,
    EventEnvelopeV1,
    GoalAcceptedV1,
    GoalCreateV1,
    GoalReadV1,
    IndustryPackManifestV1,
    error_code_for_validation,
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
    "event": EventEnvelopeV1,
    "error": ErrorV1,
    "approval_request": ApprovalRequestV1,
    "approval_decision": ApprovalDecisionV1,
    "industry_pack": IndustryPackManifestV1,
}

examples_present = pytest.mark.skipif(not EXAMPLES_DIR.is_dir(), reason="docs/contracts/examples not present")


def _all_examples() -> list[Path]:
    return sorted(EXAMPLES_DIR.glob("*.json")) if EXAMPLES_DIR.is_dir() else []


@examples_present
@pytest.mark.parametrize("path", _all_examples(), ids=lambda p: p.name)
def test_examples(path: Path) -> None:
    prefix = path.name.split(".")[0]
    model = EXAMPLE_MODELS[prefix]
    data = json.loads(path.read_text(encoding="utf-8"))
    if ".invalid." in path.name:
        with pytest.raises(ValidationError):
            model.model_validate(data)
    else:
        model.model_validate(data)


@examples_present
def test_examples_cover_required_cases() -> None:
    names = {p.name for p in _all_examples()}
    for required in ("goal_create.valid.json", "goal_create.invalid.outbound_enabled_true.json",
                     "goal_create.invalid.tenant_id_in_body.json", "event.goal_created.json",
                     "goal_create.invalid.unsupported_goal_type.json", "goal_create.invalid.currency_not_inr.json",
                     "goal_create.invalid.amount_float.json", "goal_accepted.json",
                     "goal_accepted.invalid.free_text_next.json", "event.invalid.legacy_s00_nested_shape.json"):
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
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(json.loads(path.read_text(encoding="utf-8")))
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
    assert len(files) == 9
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
