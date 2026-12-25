"""ACC-040..ACC-051: input validation, outbound guard and Idempotency-Key format.

Blueprint §10.2 (422 invalid fields), §16.3 day 9 ("invalid inputs, budget bounds,
no client scope trust"); S00 conventions (outbound_enabled=true -> 422; key 8-128 [A-Za-z0-9_-]).
Every rejection must also leave the database untouched.
"""

from __future__ import annotations

import json

import pytest

from revenueos_testlib import (
    Api,
    Db,
    assert_error_v1,
    assert_no_write,
    new_key,
    new_marker,
    valid_goal_body,
)

pytestmark = [pytest.mark.needs_impl, pytest.mark.acceptance]


def _reject(api: Api, db: Db, body, key: str, marker: str, status: int = 422, code: str = "validation_failed") -> dict:
    before = db.table_counts()
    data = assert_error_v1(api.post_goal(body, key), status, code)
    assert_no_write(db, before, marker=marker, key=key)
    return data


@pytest.mark.security
def test_acc040_outbound_enabled_true_is_422(api_a: Api, db: Db) -> None:
    """ACC-040: execution.outbound_enabled=true is rejected in S01."""
    marker = new_marker()
    body = valid_goal_body(marker)
    body["execution"]["outbound_enabled"] = True
    _reject(api_a, db, body, new_key(), marker)


def _set(path: str, value):
    def apply(b: dict) -> None:
        *parents, leaf = path.split(".")
        node = b
        for p in parents:
            node = node[p]
        node[leaf] = value

    return apply


def _drop(path: str):
    def apply(b: dict) -> None:
        *parents, leaf = path.split(".")
        node = b
        for p in parents:
            node = node[p]
        del node[leaf]

    return apply


INVALID = {
    "intent-missing": _drop("intent"),
    "intent-empty": _set("intent", ""),
    "intent-whitespace": _set("intent", "   \t  "),
    "intent-not-string": _set("intent", 12345),
    # Q-71 (Q-9): 413 (body size) is checked before 422, so the long-intent case stays BELOW the 64 KiB
    # body limit (D-21); the >64 KiB variant is test_acc041b (413).
    "intent-2001-chars": _set("intent", "x" * 2_001),
    "intent-60k-chars": _set("intent", "x" * 60_000),
    "goal_type-missing": _drop("goal_type"),
    "goal_type-unknown": _set("goal_type", "send_bulk_email"),
    "target-not-object": _set("target", "everyone"),
    "success-negative": _set("success.qualified_accounts", -1),
    "spend-negative": _set("execution.max_model_spend_minor", -1),
    "spend-float": _set("execution.max_model_spend_minor", 12.5),
    "sources-negative": _set("execution.max_research_sources", -5),
    "sources-absurd": _set("execution.max_research_sources", 10**12),
    "currency-invalid": _set("execution.currency", "rupees"),
    "deadline-not-datetime": _set("execution.deadline", "tomorrow"),
    "deadline-past": _set("execution.deadline", "2020-01-01T00:00:00+00:00"),
    "deadline-naive": _set("execution.deadline", "2027-01-15T10:00:00"),
    "intent-bidi-override": _set("intent", "Research accounts \u202e evil"),
    "industry_pack-unversioned": _set("industry_pack", "b2b_technology_services"),
    "outbound-not-bool": _set("execution.outbound_enabled", "maybe"),
    "unknown-top-level-field": _set("debug", True),
    "unknown-nested-field": _set("execution.bypass_policy", True),
}


@pytest.mark.parametrize("case", list(INVALID))
def test_acc041_invalid_input_is_422_error_v1(api_a: Api, db: Db, case: str) -> None:
    """ACC-041: invalid field values -> 422 validation_failed (unsupported_goal_type per D-14), ErrorV1, no write."""
    marker = new_marker()
    body = valid_goal_body(marker)
    INVALID[case](body)
    # D-14: a goal_type STRING outside the S01 allowlist has its own 422 code.
    code = "unsupported_goal_type" if case == "goal_type-unknown" else "validation_failed"
    data = _reject(api_a, db, body, new_key(), marker, code=code)
    if case.startswith("intent-") and case.endswith("k-chars"):
        assert len(json.dumps(body).encode()) < 65_536, "case must stay below the body limit (else Q-71 (Q-9) -> 413)"
        assert len(json.dumps(data)) < 10_000, "error body must not echo huge input back"


def test_acc041b_oversize_intent_body_is_413(api_a: Api, db: Db) -> None:
    """ACC-041b (Q-71 (Q-9) row 1 order, D-21): a 100k-character intent makes the body exceed 64 KiB,
    so the answer is 413 payload_too_large (body size beats validation), with no echo and no write."""
    marker = new_marker()
    body = valid_goal_body(marker)
    body["intent"] = marker + " " + "x" * 100_000
    assert len(json.dumps(body).encode()) > 65_536
    data = _reject(api_a, db, body, new_key(), marker, status=413, code="payload_too_large")
    assert len(json.dumps(data)) < 10_000, "error body must not echo huge input back"


@pytest.mark.parametrize(
    "raw",
    [b"{not json", b"[]", b"null", b'"a string"', b"", b'{"intent": "y"'],
    ids=["malformed", "array", "null", "string", "empty", "truncated"],
)
def test_acc042_non_object_or_malformed_body_is_422(api_a: Api, db: Db, raw: bytes) -> None:
    """ACC-042: body that is not a JSON object -> 422 validation_failed, no write."""
    key = new_key()
    before = db.table_counts()
    assert_error_v1(api_a.post_goal(raw=raw, key=key), 422, "validation_failed")
    assert_no_write(db, before, key=key)


def test_acc043_wrong_content_type_is_rejected(api_a: Api, db: Db) -> None:
    """ACC-043: explicit content type required (blueprint §10.1) -> 415 unsupported_media_type (D-03), no write."""
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    resp = api_a.post_goal(
        raw=json.dumps(valid_goal_body(marker)).encode(), key=key, headers={"Content-Type": "text/plain"}
    )
    assert_error_v1(resp, 415, "unsupported_media_type")
    assert_no_write(db, before, marker=marker, key=key)


BAD_KEYS = {
    "too-short-7": "abcdefg",
    "too-long-129": "k" * 129,
    "space": "abc def ghi",
    "punctuation": "key!with$chars",
    "slash": "abc/def/ghi",
    "unicode": "clé-idempotence",
    "embedded-tab": "abc\tdefghi",
}


def test_acc050_missing_idempotency_key_is_422(api_a: Api, db: Db) -> None:
    """ACC-050a: POST without Idempotency-Key -> 422 validation_failed, no write."""
    marker = new_marker()
    before = db.table_counts()
    assert_error_v1(api_a.post_goal(valid_goal_body(marker), None), 422, "validation_failed")
    assert_no_write(db, before, marker=marker)


@pytest.mark.parametrize("case", list(BAD_KEYS))
def test_acc050_invalid_idempotency_key_is_422(api_a: Api, db: Db, case: str) -> None:
    """ACC-050b: malformed Idempotency-Key -> 422 validation_failed, no write."""
    marker = new_marker()
    before = db.table_counts()
    key = BAD_KEYS[case]
    try:
        resp = api_a.post_goal(valid_goal_body(marker), key)
    except UnicodeEncodeError:
        resp = api_a.post_goal(valid_goal_body(marker), None, headers={"Idempotency-Key": key.encode("utf-8")})
    assert_error_v1(resp, 422, "validation_failed")
    assert_no_write(db, before, marker=marker)


@pytest.mark.parametrize("length", [8, 128])
def test_acc051_boundary_key_lengths_are_accepted(api_a: Api, db: Db, length: int) -> None:
    """ACC-051: keys of exactly 8 and 128 chars are valid -> 202 and one goal."""
    marker = new_marker()
    key = new_key(length)
    assert len(key) == length
    resp = api_a.post_goal(valid_goal_body(marker), key)
    assert resp.status_code == 202, resp.text[:300]
    assert db.count_rows_containing("goals", marker) == 1
