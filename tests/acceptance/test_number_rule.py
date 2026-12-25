"""Contract-wide number rule over HTTP (S01-ratified §8.2; HTTP_ERRORS.md §1, §2 step 6, §4).

JSON numbers are integers within ±(2^53-1). Any number token containing ``.``, ``e`` or ``E``
is rejected (``json_non_integer_number``), ``-0`` is rejected (``json_negative_zero``), and an
integer outside the range is rejected (``json_integer_out_of_range``). All at parse time:
**422 validation_failed** with exactly ONE ``details.errors`` entry (``loc: ["body"]``) naming
the reason, before any idempotency lookup, and nothing is written.

Also here: step 8 lists **all** field errors (Q-71 (Q-9)), and the money boundary (D-22) round-trips
without float rounding.

Black-box HTTP; uses the env tokens (REVENUEOS_TOKEN_TENANT_A) and the inspector DB.
"""

from __future__ import annotations

import pytest

from revenueos_e2e import assert_one_error, error_locs, error_types, with_raw
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, new_marker, valid_goal_body

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance, pytest.mark.number_rule]

# token -> reason. The task's four required forms first, then more spellings of each rule.
NUMBER_CASES = {
    "1.0": "json_non_integer_number",
    "1e2": "json_non_integer_number",
    "-0": "json_negative_zero",
    "9007199254740992": "json_integer_out_of_range",  # 2^53
    "1E2": "json_non_integer_number",
    "0.0": "json_non_integer_number",
    "-0.0": "json_non_integer_number",
    "100.5": "json_non_integer_number",
    "2e-1": "json_non_integer_number",
    "1e400": "json_non_integer_number",
    "-9007199254740992": "json_integer_out_of_range",
    "18446744073709551616": "json_integer_out_of_range",
}
FIELDS = ["execution.max_model_spend_minor", "execution.max_research_sources", "success.qualified_accounts"]


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("token", list(NUMBER_CASES))
def test_number_rule_rejected_at_parse_time(api_a: Api, db: Db, env, token: str, field: str) -> None:
    """422 validation_failed, exactly one parse-step error with the documented reason, no echo
    of the rejected token, no write."""
    marker, key = new_marker(), new_key()
    raw = with_raw(valid_goal_body(marker), field, token)
    before = db.table_counts()
    r = api_a.post_goal(raw=raw, key=key)
    data = assert_one_error(r, 422, "validation_failed", secrets=(env.token_a,))
    assert error_types(data) == [NUMBER_CASES[token]], data
    assert error_locs(data) == [("body",)], data
    if len(token) >= 4:
        assert token not in r.text, "422 body echoes the rejected number"
    assert_no_write(db, before, marker=marker, key=key)


def test_number_rule_runs_before_the_idempotency_lookup(api_a: Api, db: Db) -> None:
    """A rejected ``-0`` does not reserve the key: the valid body with the same key afterwards is a
    fresh 202, and replays to the same goal (the key was not burnt by the parse failure)."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    r = api_a.post_goal(raw=with_raw(body, "success.verified_meetings", "-0"), key=key)
    assert_one_error(r, 422, "validation_failed")
    assert db.goal_requests_for_key(key) == []
    ok = api_a.post_goal(body, key)
    assert ok.status_code == 202, ok.text[:300]
    replay = api_a.post_goal(body, key)
    assert replay.status_code == 202 and body_json(replay)["goal_id"] == body_json(ok)["goal_id"]


@pytest.mark.parametrize("token", ["0", "9007199254740991"])
def test_money_boundary_controls_round_trip_exactly(api_a: Api, db: Db, token: str) -> None:
    """Controls (D-22): amount 0 and 2^53-1 are accepted; the stored row text contains the exact
    integer, with no float rounding (no ``9007199254740992``, ``e+``, ``.0``)."""
    marker, key = new_marker(), new_key()
    r = api_a.post_goal(raw=with_raw(valid_goal_body(marker), "execution.max_model_spend_minor", token), key=key)
    assert r.status_code == 202, r.text[:300]
    goal_id = str(body_json(r)["goal_id"])
    row = db.goal_row(goal_id)
    assert row is not None
    import json

    text = json.dumps(row)
    if token != "0":
        assert token in text, "the 2^53-1 amount was not stored verbatim"
        assert "9007199254740992" not in text and "e+" not in text.lower()
    got = api_a.get_goal(goal_id)
    assert got.status_code == 200
    if "max_model_spend_minor" in got.text:
        assert "9007199254740992" not in got.text and f"{token}.0" not in got.text


def test_decimal_strings_are_not_numbers(api_a: Api, db: Db) -> None:
    """A money amount sent as a STRING is a validation error (D-22: no field accepts both forms),
    raised at step 8 (field-level loc), not at parse time."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body["execution"]["max_model_spend_minor"] = "20000"
    before = db.table_counts()
    data = assert_one_error(api_a.post_goal(body, key), 422, "validation_failed")
    assert ("body", "execution", "max_model_spend_minor") in error_locs(data), data
    assert_no_write(db, before, marker=marker, key=key)


def test_validation_lists_every_field_error(api_a: Api, db: Db, env) -> None:
    """Q-71 (Q-9) step 8: ALL field errors are listed in details.errors (not just the first). Four
    independent faults -> >= 4 entries; an invented key name is redacted to "*" in loc; no
    entry carries ``input``/``ctx``/``url``."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body["tenant_id"] = "00000000-0000-4000-8000-000000000000"
    body["success"]["qualified_accounts"] = -1
    body["execution"]["currency"] = "USD"
    body["zz_invented_field_" + marker[-8:]] = "x"
    before = db.table_counts()
    r = api_a.post_goal(body, key)
    data = assert_one_error(r, 422, "validation_failed")
    errors = data["details"]["errors"]
    locs = error_locs(data)
    assert len(errors) >= 4, data
    assert ("body", "tenant_id") in locs
    assert ("body", "success", "qualified_accounts") in locs
    assert ("body", "execution", "currency") in locs
    assert ("body", "*") in locs, f"invented key not redacted: {locs}"
    assert marker[-8:] not in r.text, "422 echoes a client-invented key name"
    for e in errors:
        assert set(e) <= {"loc", "msg", "type"}, e
    assert_no_write(db, before, marker=marker, key=key)
