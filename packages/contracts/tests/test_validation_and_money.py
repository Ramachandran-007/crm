"""REV-08 safe 422 details, and the D-22 money rule over every contract model."""

from __future__ import annotations

import json
import re
import typing
from typing import Any

import pytest
from pydantic import BaseModel, Strict, ValidationError, field_validator
from pydantic.fields import FieldInfo

import revenueos_contracts
from revenueos_contracts import (
    AMOUNT_MINOR_MAX,
    MAX_VALIDATION_DETAILS,
    CanonicalJsonError,
    ErrorCode,
    ErrorV1,
    GoalCreateV1,
    InvalidIdempotencyKeyError,
    error_code_for_validation,
    parse_json_strict,
    safe_validation_details,
    validate_idempotency_key,
)
from revenueos_contracts._base import ContractModel

CANARY = "sk-SYNTHETIC-SECRET-CANARY-4417"
ALLOWED_KEYS = {"loc", "type", "msg"}


def _details(body: dict[str, Any]) -> list[dict[str, Any]]:
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(body)
    return safe_validation_details(exc.value)


# ---- REV-08: safe_validation_details -------------------------------------------

@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.__setitem__("tenant_id", CANARY),
        lambda d: d["execution"].__setitem__("tenant_id", CANARY),
        lambda d: d["execution"].__setitem__("currency", CANARY),
        lambda d: d.__setitem__("goal_type", CANARY),
        lambda d: d.__setitem__("industry_pack", CANARY),
        lambda d: d.__setitem__("intent", CANARY + "\x00"),
        lambda d: d["target"].__setitem__("region", CANARY + "\n"),
        lambda d: d["execution"].__setitem__("deadline", CANARY),
        lambda d: d["execution"].__setitem__("max_model_spend_minor", CANARY),
        lambda d: d.__setitem__(CANARY, 1),  # unknown key: the key itself is input
        lambda d: d["target"].__setitem__(CANARY.lower().replace("-", "_"), 1),
    ],
)
def test_safe_details_never_echo_input(valid_goal: dict[str, Any], mutate: Any) -> None:
    mutate(valid_goal)
    details = _details(valid_goal)
    assert details
    dumped = json.dumps(details)
    assert CANARY not in dumped
    assert CANARY.lower().replace("-", "_") not in dumped
    for entry in details:
        assert set(entry) == ALLOWED_KEYS, "only loc/type/msg; never input, ctx or url"
        assert isinstance(entry["loc"], list) and isinstance(entry["type"], str) and isinstance(entry["msg"], str)
    # and the result fits in an ErrorV1 body
    ErrorV1.model_validate({"code": "validation_failed", "message": "Request validation failed.",
                            "request_id": "req-1", "details": {"errors": details}})


def test_raw_pydantic_errors_do_leak_which_is_why_the_helper_exists(valid_goal: dict[str, Any]) -> None:
    # Documents REV-08: errors()/json() include the input despite hide_input_in_errors.
    valid_goal["tenant_id"] = CANARY
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert CANARY in exc.value.json()
    assert CANARY not in json.dumps(safe_validation_details(exc.value))


def test_safe_details_keep_field_name_locations(valid_goal: dict[str, Any]) -> None:
    valid_goal["execution"]["tenant_id"] = CANARY
    valid_goal["success"]["qualified_accounts"] = -1
    details = _details(valid_goal)
    locs = {tuple(d["loc"]) for d in details}
    assert ("body", "execution", "tenant_id") in locs
    assert ("body", "success", "qualified_accounts") in locs
    assert {d["type"] for d in details} == {"extra_forbidden", "greater_than_equal"}


@pytest.mark.parametrize("key", ["Weird Key!", "my_api_key_value", "x"])
def test_safe_details_redact_client_invented_keys(valid_goal: dict[str, Any], key: str) -> None:
    valid_goal[key] = 1
    (entry,) = _details(valid_goal)
    assert entry["loc"] == ["body", "*"]
    assert entry["type"] == "extra_forbidden"


def test_safe_details_location_prefix(valid_goal: dict[str, Any]) -> None:
    valid_goal["intent"] = ""
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert safe_validation_details(exc.value, location="query")[0]["loc"] == ["query", "intent"]


def test_safe_details_drop_message_containing_input() -> None:
    class Bad(ContractModel):
        v: str

        @field_validator("v")
        @classmethod
        def _leak(cls, value: str) -> str:
            raise ValueError(f"bad value {value}")  # a buggy validator interpolating input

    with pytest.raises(ValidationError) as exc:
        Bad.model_validate({"v": CANARY})
    (entry,) = safe_validation_details(exc.value)
    assert CANARY not in entry["msg"]
    assert entry["msg"] == "Invalid value."


def test_safe_details_are_bounded() -> None:
    class Many(ContractModel):
        items: list[int]

    with pytest.raises(ValidationError) as exc:
        Many.model_validate({"items": ["x"] * 500})
    assert len(safe_validation_details(exc.value)) == MAX_VALIDATION_DETAILS


def test_safe_details_for_canonical_json_error() -> None:
    raw = ('{"' + CANARY + '":1,"' + CANARY + '":2}').encode()
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(raw)
    details = safe_validation_details(exc.value)
    assert details == [{"loc": ["body"], "type": "json_duplicate_key",
                        "msg": "JSON object contains a duplicate member name."}]
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


def test_safe_details_for_idempotency_key_error() -> None:
    with pytest.raises(InvalidIdempotencyKeyError) as exc:
        validate_idempotency_key(CANARY + " !")
    details = safe_validation_details(exc.value)
    assert CANARY not in json.dumps(details)
    assert details[0]["loc"] == ["header", "idempotency_key"]
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


def test_safe_details_rejects_other_exceptions() -> None:
    with pytest.raises(TypeError):
        safe_validation_details(ValueError("x"))  # type: ignore[arg-type]


# ---- D-22 money rule over every contract model ---------------------------------

def _contract_models() -> list[type[BaseModel]]:
    seen: list[type[BaseModel]] = []
    for name in revenueos_contracts.__all__:
        obj = getattr(revenueos_contracts, name)
        if isinstance(obj, type) and issubclass(obj, ContractModel) and obj is not ContractModel:
            seen.append(obj)
    # include nested models reachable from exported ones
    stack = list(seen)
    while stack:
        model = stack.pop()
        for field in model.model_fields.values():
            for arg in _flatten(field.annotation):
                if isinstance(arg, type) and issubclass(arg, ContractModel) and arg not in seen:
                    seen.append(arg)
                    stack.append(arg)
    return seen


def _flatten(annotation: Any) -> list[Any]:
    args = typing.get_args(annotation)
    if not args:
        return [annotation]
    return [annotation, *[a for arg in args for a in _flatten(arg)]]


MODELS = _contract_models()
NUMERIC = {"integer", "number"}


def _schema_types(node: Any, defs: dict[str, Any], depth: int = 0) -> set[str]:
    """All JSON types a (sub)schema can accept."""
    if depth > 20 or not isinstance(node, dict):
        return set()
    if "$ref" in node:
        return _schema_types(defs[node["$ref"].split("/")[-1]], defs, depth + 1)
    types: set[str] = set()
    t = node.get("type")
    if isinstance(t, str):
        types.add(t)
    elif isinstance(t, list):
        types.update(t)
    if "const" in node:
        types.add(type(node["const"]).__name__)
    for key in ("anyOf", "oneOf", "allOf"):
        for sub in node.get(key, []):
            types |= _schema_types(sub, defs, depth + 1)
    return types


def test_contract_model_discovery_is_not_vacuous() -> None:
    names = {m.__name__ for m in MODELS}
    assert {"GoalCreateV1", "GoalExecutionV1", "GoalAcceptedV1", "GoalNextV1", "EventEnvelopeV1",
            "ErrorV1", "ApprovalRequestV1"} <= names


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
@pytest.mark.parametrize("mode", ["validation", "serialization"])
def test_no_field_schema_accepts_both_number_and_string(model: type[BaseModel], mode: str) -> None:
    schema = model.model_json_schema(mode=mode)  # type: ignore[arg-type]
    defs = schema.get("$defs", {})
    for name, prop in schema.get("properties", {}).items():
        types = _schema_types(prop, defs)
        assert not (types & NUMERIC and "string" in types), f"{model.__name__}.{name} accepts {types}"


def _is_strict(field: FieldInfo) -> bool:
    return any(isinstance(m, Strict) and m.strict for m in field.metadata)


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_every_int_and_bool_field_is_strict(model: type[BaseModel]) -> None:
    # A lax int would accept "100" and 100.0 and a lax bool would accept "false":
    # both would make one field accept two JSON forms.
    for name, field in model.model_fields.items():
        base = [a for a in _flatten(field.annotation) if a is not type(None)]
        assert float not in base, f"{model.__name__}.{name}: floats are not allowed in contracts (D-22)"
        if int in base or bool in base:
            assert _is_strict(field), f"{model.__name__}.{name} must be StrictInt/StrictBool"


AMOUNT_NAME = re.compile(r"(_minor|_paise|^amount|_amount)$|^amount_")
RATE_NAME = re.compile(r"(_rate|_price|_percent|_percentage|_pct)$")


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_amount_and_rate_fields_follow_money_rule(model: type[BaseModel]) -> None:
    props = model.model_json_schema(mode="validation").get("properties", {})
    for name, prop in props.items():
        if AMOUNT_NAME.search(name):
            assert prop.get("type") == "integer", f"{name}: amounts are integer paise"
            assert prop.get("minimum") == 0 and prop.get("maximum") == AMOUNT_MINOR_MAX, name
            assert "currency" in props, f"{name}: an amount needs a currency field next to it"
        if RATE_NAME.search(name):
            assert prop.get("type") == "string" and "pattern" in prop, f"{name}: rates are decimal strings"


def test_amount_fields_exist_and_are_covered() -> None:
    hits = [(m.__name__, n) for m in MODELS for n in m.model_fields if AMOUNT_NAME.search(n)]
    assert ("GoalExecutionV1", "max_model_spend_minor") in hits
