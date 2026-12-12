from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from revenueos_contracts import (
    OUTBOUND_DISABLED_MESSAGE,
    GoalAcceptedV1,
    GoalCreateV1,
    GoalReadV1,
    GoalStatus,
    GoalType,
    check_deadline_window,
)


def _errors(exc: pytest.ExceptionInfo[ValidationError]) -> list[dict[str, Any]]:
    return exc.value.errors()


def test_blueprint_example_is_valid(valid_goal: dict[str, Any]) -> None:
    goal = GoalCreateV1.model_validate(valid_goal)
    assert goal.goal_type is GoalType.RESEARCH_ACCOUNTS
    assert goal.execution.outbound_enabled is False
    assert goal.execution.deadline.utcoffset() == timedelta(hours=5, minutes=30)


def test_valid_goal_json_roundtrip(valid_goal: dict[str, Any]) -> None:
    goal = GoalCreateV1.model_validate_json(json.dumps(valid_goal))
    again = GoalCreateV1.model_validate_json(goal.model_dump_json())
    assert again == goal


def test_model_is_frozen(valid_goal: dict[str, Any]) -> None:
    goal = GoalCreateV1.model_validate(valid_goal)
    with pytest.raises(ValidationError):
        goal.intent = "changed"  # type: ignore[misc]


def test_no_tenant_field_in_schema() -> None:
    assert "tenant_id" not in GoalCreateV1.model_fields
    schema = json.dumps(GoalCreateV1.model_json_schema())
    assert "tenant_id" not in schema


@pytest.mark.parametrize("field", ["tenant_id", "principal_id", "status", "goal_id", "id"])
def test_server_owned_fields_rejected(valid_goal: dict[str, Any], field: str) -> None:
    valid_goal[field] = "00000000-0000-4000-8000-0000000000aa"
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert _errors(exc)[0]["type"] == "extra_forbidden"


def test_nested_extra_field_rejected(valid_goal: dict[str, Any]) -> None:
    valid_goal["execution"]["tenant_id"] = "x"
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert _errors(exc)[0]["loc"] == ("execution", "tenant_id")


def test_outbound_enabled_true_rejected(valid_goal: dict[str, Any]) -> None:
    valid_goal["execution"]["outbound_enabled"] = True
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    err = _errors(exc)[0]
    assert err["loc"] == ("execution", "outbound_enabled")
    assert OUTBOUND_DISABLED_MESSAGE in err["msg"]


@pytest.mark.parametrize("value", ["false", 0, "0", None])
def test_outbound_enabled_must_be_strict_bool(valid_goal: dict[str, Any], value: Any) -> None:
    valid_goal["execution"]["outbound_enabled"] = value
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


def test_outbound_enabled_is_required(valid_goal: dict[str, Any]) -> None:
    del valid_goal["execution"]["outbound_enabled"]
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize(
    "deadline",
    ["2026-12-31T18:30:00", "2026-12-31", "not-a-date", "", 1798732800],
)
def test_deadline_must_be_timezone_aware(valid_goal: dict[str, Any], deadline: Any) -> None:
    valid_goal["execution"]["deadline"] = deadline
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize("deadline", ["1999-12-31T00:00:00Z", "2100-01-01T00:00:00Z"])
def test_deadline_absolute_bounds(valid_goal: dict[str, Any], deadline: str) -> None:
    valid_goal["execution"]["deadline"] = deadline
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize("currency", ["inr", "XYZ", "XTS", "XXX", "XAU", "HRK", "IN", "INRR", "", 356])
def test_currency_must_be_active_iso4217(valid_goal: dict[str, Any], currency: Any) -> None:
    valid_goal["execution"]["currency"] = currency
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize("currency", ["INR", "USD", "EUR", "JPY", "XOF"])
def test_currency_accepts_real_codes(valid_goal: dict[str, Any], currency: str) -> None:
    valid_goal["execution"]["currency"] = currency
    assert GoalCreateV1.model_validate(valid_goal).execution.currency == currency


@pytest.mark.parametrize(
    "pack",
    [
        "b2b_technology_services",
        "b2b_technology_services@0.1",
        "b2b_technology_services@v0.1.0",
        "b2b_technology_services@01.0.0",
        "b2b_technology_services@0.1.0-beta",
        "B2B@0.1.0",
        "../etc@0.1.0",
        "b@0.1.0",
        "b2b_technology_services@0.1.0\n",
    ],
)
def test_industry_pack_ref_format(valid_goal: dict[str, Any], pack: str) -> None:
    valid_goal["industry_pack"] = pack
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize("goal_type", ["send_cold_emails", "RESEARCH_ACCOUNTS", "", None])
def test_goal_type_enum(valid_goal: dict[str, Any], goal_type: Any) -> None:
    valid_goal["goal_type"] = goal_type
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize(
    "intent", ["", "   ", "x" * 2001, "bad\x00byte", "bell\x07", "rtl\u202eoverride"]
)
def test_intent_bounds_and_content(valid_goal: dict[str, Any], intent: str) -> None:
    valid_goal["intent"] = intent
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


def test_intent_allows_unicode_and_newlines(valid_goal: dict[str, Any]) -> None:
    valid_goal["intent"] = "Research Chennai suppliers\nதமிழ்நாடு — électronique"
    GoalCreateV1.model_validate(valid_goal)
    valid_goal["intent"] = "x" * 2000
    GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("execution", "max_research_sources"), 0),
        (("execution", "max_research_sources"), 1001),
        (("execution", "max_research_sources"), "100"),
        (("execution", "max_research_sources"), 10.5),
        (("execution", "max_research_sources"), True),
        (("execution", "max_model_spend_minor"), -1),
        (("execution", "max_model_spend_minor"), 100_000_001),
        (("success", "qualified_accounts"), -1),
        (("success", "qualified_accounts"), 10_001),
        (("success", "verified_meetings"), 1_001),
        (("target", "industry"), "Electronics Manufacturing"),
        (("target", "industry"), "x"),
        (("target", "region"), ""),
        (("target", "region"), "x" * 121),
        (("target", "region"), "line\nbreak"),
    ],
)
def test_numeric_and_string_bounds(
    valid_goal: dict[str, Any], path: tuple[str, str], value: Any
) -> None:
    valid_goal[path[0]][path[1]] = value
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


def test_success_requires_a_positive_target(valid_goal: dict[str, Any]) -> None:
    valid_goal["success"] = {"qualified_accounts": 0, "verified_meetings": 0}
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize("missing", ["intent", "goal_type", "industry_pack", "target", "success", "execution"])
def test_required_fields(valid_goal: dict[str, Any], missing: str) -> None:
    del valid_goal[missing]
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


def test_validation_errors_do_not_echo_input(valid_goal: dict[str, Any]) -> None:
    secret = "sk-SYNTHETIC-SECRET-DO-NOT-ECHO"
    valid_goal["execution"]["currency"] = secret
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert secret not in str(exc.value)
    assert all("input" not in e or e["input"] != secret for e in exc.value.errors(include_input=False))


# ---- responses -------------------------------------------------------------

def _accepted(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "goal_id": str(uuid4()),
        "status": "accepted",
        "outbound_enabled": False,
        "next": "Planning with approved research tools",
        "event_id": str(uuid4()),
    }
    base.update(overrides)
    return base


def test_goal_accepted_valid() -> None:
    model = GoalAcceptedV1.model_validate(_accepted())
    assert model.status is GoalStatus.ACCEPTED


@pytest.mark.parametrize(
    "overrides",
    [
        {"outbound_enabled": True},
        {"goal_id": "not-a-uuid"},
        {"status": "done"},
        {"next": ""},
        {"tenant_id": str(uuid4())},
    ],
)
def test_goal_accepted_invalid(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        GoalAcceptedV1.model_validate(_accepted(**overrides))


def test_goal_read_valid_and_invalid() -> None:
    now = datetime(2026, 12, 12, 7, 0, tzinfo=UTC)
    body = {
        "goal_id": str(uuid4()),
        "status": "accepted",
        "goal_type": "research_accounts",
        "industry_pack": "b2b_technology_services@0.1.0",
        "outbound_enabled": False,
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    assert GoalReadV1.model_validate(body).row_version == 1
    with pytest.raises(ValidationError):
        GoalReadV1.model_validate({**body, "tenant_id": str(uuid4())})
    with pytest.raises(ValidationError):
        GoalReadV1.model_validate({**body, "updated_at": (now - timedelta(seconds=1)).isoformat()})
    with pytest.raises(ValidationError):
        GoalReadV1.model_validate({**body, "created_at": "2026-12-12T07:00:00"})


# ---- clock-dependent helper -----------------------------------------------

def test_check_deadline_window() -> None:
    now = datetime(2026, 12, 12, tzinfo=UTC)
    check_deadline_window(now + timedelta(days=30), now)
    with pytest.raises(ValueError):
        check_deadline_window(now - timedelta(seconds=1), now)
    with pytest.raises(ValueError):
        check_deadline_window(now + timedelta(days=400), now)
    with pytest.raises(ValueError):
        check_deadline_window(datetime(2027, 1, 1), now)
