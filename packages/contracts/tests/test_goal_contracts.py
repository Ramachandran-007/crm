from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from revenueos_contracts import (
    AMOUNT_MINOR_MAX,
    OUTBOUND_DISABLED_MESSAGE,
    UNSUPPORTED_GOAL_TYPE_ERROR_TYPE,
    ErrorCode,
    GoalAcceptedV1,
    GoalCreateV1,
    GoalNextV1,
    GoalReadV1,
    GoalStatus,
    GoalType,
    check_deadline_window,
    error_code_for_validation,
    goal_href,
    is_unsupported_goal_type,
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


@pytest.mark.parametrize(
    "currency", ["USD", "EUR", "JPY", "inr", "Inr", "XYZ", "XTS", "XXX", "IN", "INRR", "", " INR", 356, None]
)
def test_currency_is_inr_only(valid_goal: dict[str, Any], currency: Any) -> None:
    # D-22: ISO 4217 code, INR only for now.
    valid_goal["execution"]["currency"] = currency
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


def test_currency_inr_accepted(valid_goal: dict[str, Any]) -> None:
    assert GoalCreateV1.model_validate(valid_goal).execution.currency == "INR"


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
        "b2b_technology_services@0.1.1",  # pinned exactly (D-14), no ranges
        "b2b_technology_services@0.2.0",
        "b2b_technology_services@^0.1.0",
        "b2b_technology_services@0.1.x",
        "b2b_technology_services@>=0.1.0",
        "other_pack@0.1.0",
        " b2b_technology_services@0.1.0",
        None,
    ],
)
def test_industry_pack_ref_format(valid_goal: dict[str, Any], pack: str) -> None:
    valid_goal["industry_pack"] = pack
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate(valid_goal)


@pytest.mark.parametrize(
    "goal_type",
    ["qualify_prospects", "arrange_meetings", "send_cold_emails", "RESEARCH_ACCOUNTS",
     "research_accounts ", "", "SECRET-CANARY-goal-type"],
)
def test_goal_type_outside_s01_is_unsupported_goal_type(valid_goal: dict[str, Any], goal_type: str) -> None:
    # D-14: any string other than research_accounts -> 422 unsupported_goal_type.
    valid_goal["goal_type"] = goal_type
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    errors = exc.value.errors(include_input=False)
    assert [(e["loc"], e["type"]) for e in errors] == [(("goal_type",), UNSUPPORTED_GOAL_TYPE_ERROR_TYPE)]
    assert is_unsupported_goal_type(exc.value)
    assert error_code_for_validation(exc.value) is ErrorCode.UNSUPPORTED_GOAL_TYPE
    assert "SECRET-CANARY" not in str(exc.value)


@pytest.mark.parametrize("goal_type", [None, 1, True, ["research_accounts"], {"v": "research_accounts"}])
def test_goal_type_wrong_json_type_is_validation_failed(valid_goal: dict[str, Any], goal_type: Any) -> None:
    valid_goal["goal_type"] = goal_type
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert not is_unsupported_goal_type(exc.value)
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


def test_missing_goal_type_is_validation_failed(valid_goal: dict[str, Any]) -> None:
    del valid_goal["goal_type"]
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


def test_unsupported_goal_type_wins_over_other_errors(valid_goal: dict[str, Any]) -> None:
    valid_goal["goal_type"] = "arrange_meetings"
    valid_goal["execution"]["currency"] = "USD"
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert len(exc.value.errors()) == 2
    assert error_code_for_validation(exc.value) is ErrorCode.UNSUPPORTED_GOAL_TYPE


def test_goal_type_json_mode(valid_goal: dict[str, Any]) -> None:
    assert GoalCreateV1.model_validate_json(json.dumps(valid_goal)).goal_type is GoalType.RESEARCH_ACCOUNTS
    valid_goal["goal_type"] = "qualify_prospects"
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate_json(json.dumps(valid_goal))
    assert error_code_for_validation(exc.value) is ErrorCode.UNSUPPORTED_GOAL_TYPE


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


# ---- money rule (D-22) ---------------------------------------------------------

@pytest.mark.parametrize("amount", [0, 1, 20_000, 100_000_001, AMOUNT_MINOR_MAX])
def test_amount_accepts_integer_paise_in_range(valid_goal: dict[str, Any], amount: int) -> None:
    valid_goal["execution"]["max_model_spend_minor"] = amount
    goal = GoalCreateV1.model_validate(valid_goal)
    assert goal.execution.max_model_spend_minor == amount
    assert type(goal.execution.max_model_spend_minor) is int


@pytest.mark.parametrize(
    "amount",
    [1.0, 0.0, 20000.0, 1.5, 0.1, -0.0, "20000", "1.0", "", True, False, None, -1,
     AMOUNT_MINOR_MAX + 1, 2**64, -(2**53), [20000], {"value": 20000}],
)
def test_amount_rejects_non_integer_or_out_of_range(valid_goal: dict[str, Any], amount: Any) -> None:
    valid_goal["execution"]["max_model_spend_minor"] = amount
    with pytest.raises(ValidationError) as exc:
        GoalCreateV1.model_validate(valid_goal)
    assert error_code_for_validation(exc.value) is ErrorCode.VALIDATION_FAILED


@pytest.mark.parametrize("raw_amount", ["1.0", "2e4", "20000.0", '"20000"', "true", "9007199254740992"])
def test_amount_rejected_in_json_mode(valid_goal: dict[str, Any], raw_amount: str) -> None:
    text = json.dumps(valid_goal).replace('"max_model_spend_minor": 20000', '"max_model_spend_minor": ' + raw_amount)
    assert raw_amount in text
    with pytest.raises(ValidationError):
        GoalCreateV1.model_validate_json(text)


# ---- responses -------------------------------------------------------------

def _accepted(**overrides: Any) -> dict[str, Any]:
    goal_id = overrides.pop("goal_id", str(uuid4()))
    base: dict[str, Any] = {
        "goal_id": goal_id,
        "status": "accepted",
        "event_id": str(uuid4()),
        "outbound_enabled": False,
        "next": {"action": "poll", "href": f"/v1/goals/{goal_id}"},
    }
    base.update(overrides)
    return base


def test_goal_accepted_valid() -> None:
    model = GoalAcceptedV1.model_validate(_accepted())
    assert model.status is GoalStatus.ACCEPTED
    assert model.next.action == "poll"
    assert model.next.href == goal_href(model.goal_id)


def test_goal_accepted_build_matches_d10_shape() -> None:
    goal_id, event_id = uuid4(), uuid4()
    body = GoalAcceptedV1.build(goal_id=goal_id, event_id=event_id).model_dump(mode="json")
    assert body == {
        "goal_id": str(goal_id),
        "status": "accepted",
        "event_id": str(event_id),
        "outbound_enabled": False,
        "next": {"action": "poll", "href": f"/v1/goals/{goal_id}"},
    }
    assert GoalAcceptedV1.model_validate_json(json.dumps(body)).model_dump(mode="json") == body


def test_goal_accepted_upper_case_goal_id_normalizes() -> None:
    goal_id = str(uuid4())
    body = _accepted(goal_id=goal_id.upper())
    body["next"]["href"] = f"/v1/goals/{goal_id}"
    assert str(GoalAcceptedV1.model_validate(body).goal_id) == goal_id


@pytest.mark.parametrize(
    "overrides",
    [
        {"outbound_enabled": True},
        {"goal_id": "not-a-uuid"},
        {"status": "done"},
        {"status": "planning"},  # 202 is always "accepted"
        {"next": "Planning with approved research tools"},  # free text removed (D-10)
        {"next": ""},
        {"next": None},
        {"next": {"action": "poll"}},
        {"next": {"action": "wait", "href": "/v1/goals/00000000-0000-4000-8000-000000000001"}},
        {"next": {"action": "poll", "href": "/v1/goals/00000000-0000-4000-8000-000000000001"}},  # other goal
        {"next": {"action": "poll", "href": "https://evil.example/v1/goals/x"}},
        {"next": {"action": "poll", "href": "/v1/goals/x", "text": "hi"}},
        {"tenant_id": str(uuid4())},
    ],
)
def test_goal_accepted_invalid(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        GoalAcceptedV1.model_validate(_accepted(**overrides))


def test_goal_accepted_href_must_match_goal_id_exactly() -> None:
    goal_id = str(uuid4())
    for href in (f"/v1/goals/{goal_id.upper()}", f"/v1/goals/{goal_id}/", f"/v1/goals/{goal_id}?x=1",
                 f"/v1/goals/{{{goal_id}}}", f"v1/goals/{goal_id}"):
        with pytest.raises(ValidationError):
            GoalAcceptedV1.model_validate(_accepted(goal_id=goal_id, next={"action": "poll", "href": href}))


def test_goal_accepted_event_id_differs_from_goal_id() -> None:
    goal_id = str(uuid4())
    with pytest.raises(ValidationError):
        GoalAcceptedV1.model_validate(_accepted(goal_id=goal_id, event_id=goal_id))


def test_goal_next_is_closed() -> None:
    assert set(GoalNextV1.model_fields) == {"action", "href"}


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


def test_check_deadline_window_compares_utc_instants() -> None:
    # SR-16 (0.3.2): with one shared non-UTC tzinfo, Python adds and compares wall-clock
    # times. Across the 2026-11-01 New York fall-back, now + 5 min (wall clock) and the
    # deadline are the same wall-clock time but an hour apart as instants.
    ny = ZoneInfo("America/New_York")
    now = datetime(2026, 11, 1, 1, 30, tzinfo=ny)  # 05:30Z (first 01:30, EDT; fold=0)
    deadline = datetime(2026, 11, 1, 1, 34, fold=1, tzinfo=ny)  # 06:34Z (second 01:34, EST)
    assert deadline < now + timedelta(minutes=5)  # the wall-clock trap: looks too soon
    assert deadline.astimezone(UTC) - now.astimezone(UTC) == timedelta(hours=1, minutes=4)
    check_deadline_window(deadline, now)  # 64 minutes ahead in real time: accepted
    # and the reverse: 4 real minutes ahead, but wall-clock says 1 h 4 min
    now2 = datetime(2026, 11, 1, 1, 58, fold=0, tzinfo=ny)  # 05:58Z
    deadline2 = datetime(2026, 11, 1, 1, 2, fold=1, tzinfo=ny)  # 06:02Z
    assert deadline2.astimezone(UTC) - now2.astimezone(UTC) == timedelta(minutes=4)
    with pytest.raises(ValueError):
        check_deadline_window(deadline2, now2)


@pytest.mark.parametrize("bad", [None, "2027-01-01T00:00:00Z", 1_797_100_000, datetime(2027, 1, 1)])
def test_check_deadline_window_rejects_non_aware(bad: Any) -> None:
    now = datetime(2026, 12, 12, tzinfo=UTC)
    with pytest.raises(ValueError):
        check_deadline_window(bad, now)
    with pytest.raises(ValueError):
        check_deadline_window(now + timedelta(days=30), bad)
