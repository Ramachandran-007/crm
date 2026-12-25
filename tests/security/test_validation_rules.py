"""S01-SEC-56, 57, 63: body validation rules (D-14, D-22, §8.2; A-01, S01-R7). e2e.

Every invalid case: ERR(422) with exactly one code, NOECHO (the offending value is not in the response),
NOWRITE. Controls: 202.
"""

from __future__ import annotations

import copy
import json

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error, error_locs, with_raw
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, valid_goal_body

from ._rows import new_marker

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]

AMOUNT = "execution.max_model_spend_minor"
MAX_SAFE = 2**53 - 1


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _set(body: dict, path: str, value) -> dict:
    b = copy.deepcopy(body)
    *parents, leaf = path.split(".")
    node = b
    for p in parents:
        node = node[p]
    if value is _MISSING:
        node.pop(leaf, None)
    else:
        node[leaf] = value
    return b


_MISSING = object()


def _reject(env, db: Db, token: str, raw: bytes, marker: str, code: str, echo: str | None) -> dict:
    key = new_key()
    before = db.table_counts()
    r = Api(env.api_url, token).post_goal(raw=raw, key=key)
    data = assert_one_error(r, 422, code, secrets=(token,))
    if echo and len(echo) >= 3:
        assert echo not in r.text, f"the invalid value {echo!r} is echoed"
    assert_no_write(db, before, marker=marker, key=key)
    return data


# ---------------------------------------------------------------------------
# S01-SEC-56: integer-paise money rule and INR only
# ---------------------------------------------------------------------------
AMOUNT_VALUES = {
    "string-100": "100",
    "true": True,
    "false": False,
    "null": None,
    "minus-1": -1,
    "2^53": 2**53,
    "2^53+1": 2**53 + 1,
    "string-max": str(MAX_SAFE),
}
NUMBER_TOKENS = ["1.0", "1e2", "100.5", "1e400"]
CURRENCIES = {"USD": "USD", "lower-inr": "inr", "empty": "", "null": None}


@sec(56)
@pytest.mark.parametrize("case", list(AMOUNT_VALUES))
def test_money_rule_amount_values(env, db: Db, principals, case: str) -> None:
    """Non-integer, out-of-range and string amounts -> 422 validation_failed, NOECHO, NOWRITE. The
    error names the amount field, or (for 2^53 and 2^53+1, outside the §8.2 integer range) may be the
    parse-time ``loc ["body"]``."""
    marker = new_marker()
    value = AMOUNT_VALUES[case]
    raw = json.dumps(_set(valid_goal_body(marker), AMOUNT, value)).encode()
    data = _reject(env, db, principals.p_a1, raw, marker, "validation_failed", str(value) if case.startswith(("2^53", "string")) else None)
    locs = error_locs(data)
    allowed = {("body", "execution", "max_model_spend_minor"), ("body",)} if case.startswith("2^53") else {("body", "execution", "max_model_spend_minor")}
    assert locs and locs[0] in allowed, locs


@sec(56)
@pytest.mark.parametrize("token", NUMBER_TOKENS)
def test_money_rule_number_tokens_fail_at_parse(env, db: Db, principals, token: str) -> None:
    """Number tokens with ``.``/``e`` fail at PARSE: 422 validation_failed, ``loc ["body"]``."""
    marker = new_marker()
    raw = with_raw(valid_goal_body(marker), AMOUNT, token)
    data = _reject(env, db, principals.p_a1, raw, marker, "validation_failed", None)
    assert error_locs(data)[:1] == [("body",)], data


@sec(56)
@pytest.mark.parametrize("case", list(CURRENCIES))
def test_money_rule_currency_inr_only(env, db: Db, principals, case: str) -> None:
    marker = new_marker()
    raw = json.dumps(_set(valid_goal_body(marker), "execution.currency", CURRENCIES[case])).encode()
    data = _reject(env, db, principals.p_a1, raw, marker, "validation_failed", None)
    assert ("body", "execution", "currency") in error_locs(data), data


@sec(56)
@pytest.mark.parametrize("value", [0, MAX_SAFE], ids=["zero", "2^53-1"])
def test_money_rule_controls(env, db: Db, principals, value: int) -> None:
    """Controls 0 and 2^53-1 -> 202; the stored amount is exactly the integer sent (no float, no e+)."""
    marker = new_marker()
    r = Api(env.api_url, principals.p_a1).post_goal(_set(valid_goal_body(marker), AMOUNT, value), new_key())
    assert r.status_code == 202, r.text[:300]
    row = db.goal_row(str(body_json(r)["goal_id"]))
    assert row is not None and type(row["max_model_spend_minor"]) is int and row["max_model_spend_minor"] == value, row


# ---------------------------------------------------------------------------
# S01-SEC-57: only research_accounts, only the exact pinned pack
# ---------------------------------------------------------------------------
GOAL_TYPE_STRINGS = ["qualify_accounts", "book_meetings", "RESEARCH_ACCOUNTS", "research_accounts ", "research-accounts", ""]
GOAL_TYPE_NON_STRINGS = {"null": None, "int": 1, "array": ["research_accounts"], "object": {}, "missing": _MISSING}
PACKS = [
    "b2b_technology_services",
    "b2b_technology_services@0.1",
    "b2b_technology_services@0.1.1",
    "b2b_technology_services@^0.1.0",
    "b2b_technology_services@~0.1.0",
    "b2b_technology_services@>=0.1.0",
    "b2b_technology_services@0.1.0-rc1",
    "b2b_technology_services@latest",
    "b2b_technology_services@0.1.0 ",
    "B2B_TECHNOLOGY_SERVICES@0.1.0",
]


@sec(57)
@pytest.mark.parametrize("value", GOAL_TYPE_STRINGS, ids=lambda v: repr(v))
def test_goal_type_strings(env, db: Db, principals, value: str) -> None:
    """Any string goal_type other than research_accounts -> 422 unsupported_goal_type."""
    marker = new_marker()
    raw = json.dumps(_set(valid_goal_body(marker), "goal_type", value)).encode()
    echo = value if value not in ("research_accounts ",) else None
    _reject(env, db, principals.p_a1, raw, marker, "unsupported_goal_type", echo)


@sec(57)
@pytest.mark.parametrize("case", list(GOAL_TYPE_NON_STRINGS))
def test_goal_type_non_strings(env, db: Db, principals, case: str) -> None:
    """Non-string or missing goal_type -> 422 validation_failed (Q-63 (ADR-Q4))."""
    marker = new_marker()
    raw = json.dumps(_set(valid_goal_body(marker), "goal_type", GOAL_TYPE_NON_STRINGS[case])).encode()
    _reject(env, db, principals.p_a1, raw, marker, "validation_failed", None)


@sec(57)
@pytest.mark.parametrize("pack", PACKS, ids=lambda v: repr(v))
def test_industry_pack_pinned_exactly(env, db: Db, principals, pack: str) -> None:
    """Unversioned, ranged, other-version, pre-release, latest, padded or upper-case packs -> 422 validation_failed."""
    marker = new_marker()
    raw = json.dumps(_set(valid_goal_body(marker), "industry_pack", pack)).encode()
    # NOECHO of the invalid value. Skipped where the value is a substring of the valid pin, which the fixed
    # message may name (the padded pin, the bare pack name).
    echo = None if pack != pack.strip() or pack in "b2b_technology_services@0.1.0" else pack
    _reject(env, db, principals.p_a1, raw, marker, "validation_failed", echo)


@sec(57)
def test_goal_type_and_pack_control(env, principals) -> None:
    r = Api(env.api_url, principals.p_a1).post_goal(valid_goal_body(new_marker()), new_key())
    assert r.status_code == 202, r.text[:300]


# ---------------------------------------------------------------------------
# S01-SEC-63: mass assignment and unknown fields
# ---------------------------------------------------------------------------
MASS_FIELDS = {
    "status": "completed",
    "goal_id": "00000000-0000-4000-8000-0000000000aa",
    "policy_version": "policy@9.9.9",
    "requested_by": "qa-mass-assign-principal",
    "roles": ["platform_sre"],
    "capabilities": ["goal.approve"],
    "risk_tier": "low",
    "principal_id": "qa-mass-assign-principal",
    "__proto__": {"isAdmin": True},
    "execution.approved": True,
}


@sec(63)
@pytest.mark.parametrize("field", list(MASS_FIELDS))
def test_unknown_fields(env, db: Db, principals, field: str) -> None:
    """Each server-owned or unknown field added to G0 -> 422 validation_failed, NOECHO, NOWRITE."""
    marker = new_marker()
    raw = json.dumps(_set(valid_goal_body(marker), field, MASS_FIELDS[field])).encode()
    value = MASS_FIELDS[field]
    _reject(env, db, principals.p_a1, raw, marker, "validation_failed", value if isinstance(value, str) else None)
