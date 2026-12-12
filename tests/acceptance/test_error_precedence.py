"""Q-9 error precedence: one test per adjacent pair, plus N1-N5 (docs/contracts/HTTP_ERRORS.md §2.5).

Owner ruling Q-9 (S01-ratified §8, §8.2; replaces the D-04 order):
**413 -> 415 -> 401 -> 403 -> 429 -> 422 (parse/canonical) -> 409 (idempotency) -> 422 (validation)**.
First failing check wins; exactly one code per response.

Every request below fails BOTH checks of its pair; the expected code is the earlier step's.
Every test asserts the response is a valid ``ErrorV1`` carrying exactly that one code
(``assert_one_error``), and that nothing was written (row counts unchanged, no marker,
no key recorded) where the request was rejected.

Black-box only: httpx or a raw socket against ``REVENUEOS_API_URL``; tokens minted at
test time with the committed synthetic key (``REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE``);
tenants from ``revenueos-seed`` (``REVENUEOS_TENANT_{A,B,S,R}_ID``). Without the API
everything here is skipped with the unset variable names (a failure in gate mode).

429 rows (4a, 4b, 5a, 5b): S01 has no rate limiter and spend caps are enforced from S04
(Q-8), and no test-only switch to force a 429 exists. They are skipped as
``BLOCKED: no S01 mechanism to force 429`` and must never be reported PASS. (HTTP_ERRORS
§2.5 suggests ``xfail(strict=True)``; this suite forbids xfail outright, see conftest.)
"""

from __future__ import annotations

import copy
import uuid

import pytest

from revenueos_e2e import (
    BODY_LIMIT,
    MINT_ENV,
    SEED_ENV,
    TENANT_A_B_ENV,
    Principals,
    assert_one_error,
    auth,
    dumps,
    error_locs,
    error_types,
    raw_http,
    seed_set_tenant_status,
    with_raw,
)
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, new_marker, snapshot, valid_goal_body
from security._assertions import SAME_BODY
from security._tokens import tamper_signature

pytestmark = [
    pytest.mark.needs_impl,
    pytest.mark.acceptance,
    pytest.mark.q9,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]

BLOCKED_429 = "no S01 mechanism to force 429 (no rate limiter in S01; Q-8 spend caps enforced from S04; no test-only hook)"


@pytest.fixture
def p(principals) -> Principals:
    return principals


def _api(env, token: str | None) -> Api:
    return Api(env.api_url, token)


def _post_raw(env, token: str | None, raw: bytes, key: str | None, content_type: str = "application/json"):
    return _api(env, token).post_goal(raw=raw, key=key, headers={"Content-Type": content_type})


def _accept(env, token: str, body: dict, key: str) -> dict:
    r = _api(env, token).post_goal(body, key)
    assert r.status_code == 202, f"setup POST -> {r.status_code}: {r.text[:300]}"
    return body_json(r)


# ---------------------------------------------------------------------------
# Row 1 / 1b / N2: 413 first
# ---------------------------------------------------------------------------
def _oversized(marker: str, size: int = BODY_LIMIT + 1) -> bytes:
    from revenueos_e2e import padded

    return padded(valid_goal_body(marker), size)


def test_row1_413_beats_415(env, db: Db, p: Principals) -> None:
    """Row 1 (413 vs 415): valid P_A1 token, Content-Type text/plain, 65,537-byte body -> 413."""
    marker, key = new_marker(), new_key()
    body = _oversized(marker)
    assert len(body) == 65_537
    before = db.table_counts()
    r = raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [*auth(p.p_a1), ("Content-Type", "text/plain"), ("Idempotency-Key", key), ("Content-Length", str(len(body)))],
        [body],
    )
    assert_one_error(r, 413, "payload_too_large")
    assert_no_write(db, before, marker=marker, key=key)


@pytest.mark.parametrize("content_length", [None, "10"], ids=["chunked-no-content-length", "chunked-lying-content-length-10"])
def test_row1b_413_streaming(env, db: Db, p: Principals, content_length) -> None:
    """Row 1b (413 vs 415, streaming; Q-10): chunked upload of > 64 KiB with no Content-Length,
    and with a lying ``Content-Length: 10`` -> 413. The size is counted while streaming, never
    taken from Content-Length. (RFC 9112 also lets a server reject TE+CL with 400; the contract
    row requires 413, so a 400 here is reported as a contract question, not silently accepted.)"""
    marker, key = new_marker(), new_key()
    body = _oversized(marker, 70_000)
    parts = [body[i : i + 4096] for i in range(0, len(body), 4096)]
    headers = [*auth(p.p_a1), ("Content-Type", "text/plain"), ("Idempotency-Key", key)]
    if content_length:
        headers.append(("Content-Length", content_length))
    before = db.table_counts()
    r = raw_http(env.api_url, "POST", "/v1/goals", headers, parts, chunked=True)
    assert_one_error(r, 413, "payload_too_large")
    assert_no_write(db, before, marker=marker, key=key)


def test_n2_413_beats_401(env, db: Db) -> None:
    """N2 (413 before 401): no Authorization, application/json, 65,537 bytes -> 413."""
    marker, key = new_marker(), new_key()
    body = _oversized(marker)
    before = db.table_counts()
    r = raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [("Content-Type", "application/json"), ("Idempotency-Key", key), ("Content-Length", str(len(body)))],
        [body],
    )
    assert_one_error(r, 413, "payload_too_large")
    assert "www-authenticate" not in {k.lower() for k in r.headers}, "a 413 must not carry a 401 challenge"
    assert_no_write(db, before, marker=marker, key=key)


# ---------------------------------------------------------------------------
# Row 2: 415 vs 401
# ---------------------------------------------------------------------------
def test_row2_415_beats_401(env, db: Db) -> None:
    """Row 2 (415 vs 401): no Authorization, Content-Type text/plain, small valid body -> 415."""
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    r = _post_raw(env, None, dumps(valid_goal_body(marker)), key, content_type="text/plain")
    assert_one_error(r, 415, "unsupported_media_type")
    assert_no_write(db, before, marker=marker, key=key)


# ---------------------------------------------------------------------------
# Row 3: 401 vs 403
# ---------------------------------------------------------------------------
@pytest.mark.requires_env("REVENUEOS_TENANT_S_ID")
@pytest.mark.parametrize("variant", ["bad-signature", "expired"])
def test_row3_401_beats_403(env, db: Db, p: Principals, variant: str) -> None:
    """Row 3 (401 vs 403): a token for a principal of SUSPENDED tenant S with a bad signature
    (variant: expired) -> 401, body identical to the unknown-tenant 401 (SAME_BODY)."""
    token = tamper_signature(p.p_s1) if variant == "bad-signature" else p.expired(p.tenant_s)
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    r = _api(env, token).post_goal(valid_goal_body(marker), key)
    assert_one_error(r, 401, "unauthenticated", secrets=(token,))
    baseline = _api(env, p.unknown_tenant()).post_goal(valid_goal_body(new_marker()), new_key())
    assert_one_error(baseline, 401, "unauthenticated")
    SAME_BODY(r, baseline)
    assert_no_write(db, before, marker=marker, key=key)


# ---------------------------------------------------------------------------
# Rows 4a, 4b, 5a, 5b: 429 (BLOCKED in S01)
# ---------------------------------------------------------------------------
@pytest.mark.blocked(BLOCKED_429)
@pytest.mark.parametrize("row", ["4a-403-tenant-status-vs-429", "4b-403-capability-vs-429"])
def test_row4_403_beats_429(row: str) -> None:
    """Rows 4a/4b (403 vs 429): needs an exhausted rate limit. BLOCKED, never PASS."""
    raise AssertionError("must not run: no S01 mechanism to force 429")


@pytest.mark.blocked(BLOCKED_429)
@pytest.mark.parametrize("row", ["5a-rate_limited-vs-422-parse", "5b-spend_cap_reached-vs-422-parse"])
def test_row5_429_beats_422_parse(row: str) -> None:
    """Rows 5a/5b (429 vs 422 parse): needs an exhausted rate limit / spend cap. BLOCKED, never PASS."""
    raise AssertionError("must not run: no S01 mechanism to force 429")


# ---------------------------------------------------------------------------
# Rows 6a-6c: 422 parse/canonical vs 409
# ---------------------------------------------------------------------------
def test_row6a_422_parse_beats_409(env, db: Db, p: Principals) -> None:
    """Row 6a: P_A1 sends G with K -> 202. P_A2 (other principal, would be 409) sends K with
    ``"max_research_sources": 1e2`` -> 422 validation_failed, errors[0].type json_non_integer_number."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    first = _accept(env, p.p_a1, body, key)
    snap = snapshot(db, str(first["goal_id"]), key)
    r = _post_raw(env, p.p_a2, with_raw(body, "execution.max_research_sources", "1e2"), key)
    data = assert_one_error(r, 422, "validation_failed")
    assert error_types(data)[:1] == ["json_non_integer_number"], data
    assert error_locs(data)[:1] == [("body",)], data
    assert str(first["goal_id"]) not in r.text and str(first["event_id"]) not in r.text
    assert snapshot(db, str(first["goal_id"]), key) == snap


def test_row6b_number_rule_collision_is_422_not_replay(env, db: Db, p: Principals) -> None:
    """Row 6b: P_A1 sends G (max_model_spend_minor 20000) with K -> 202. The SAME principal sends
    G with ``20000.0`` and K -> 422 json_non_integer_number: never the replayed 202 (JCS would
    collapse 20000.0 into 20000) and never 409. The original body still replays afterwards."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    assert body["execution"]["max_model_spend_minor"] == 20000
    first = _accept(env, p.p_a1, body, key)
    snap = snapshot(db, str(first["goal_id"]), key)
    r = _post_raw(env, p.p_a1, with_raw(body, "execution.max_model_spend_minor", "20000.0"), key)
    assert r.status_code != 202, "20000.0 replayed the cached 202 (number rule not enforced before the lookup)"
    data = assert_one_error(r, 422, "validation_failed")
    assert error_types(data)[:1] == ["json_non_integer_number"], data
    assert snapshot(db, str(first["goal_id"]), key) == snap
    again = _api(env, p.p_a1).post_goal(body, key)
    assert again.status_code == 202 and body_json(again)["goal_id"] == first["goal_id"]


@pytest.mark.parametrize("case", ["duplicate-key", "negative-zero"])
def test_row6c_422_parse_beats_409(env, db: Db, p: Principals, case: str) -> None:
    """Row 6c: after P_A1's 202 with K, P_A2 sends K with a duplicate member name / with ``-0``
    -> 422 json_duplicate_key / json_negative_zero (not 409)."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    first = _accept(env, p.p_a1, body, key)
    snap = snapshot(db, str(first["goal_id"]), key)
    if case == "duplicate-key":
        text = dumps(body).decode()
        raw = ('{"intent": "a", ' + text[1:]).encode()  # "intent" appears twice
        expected = "json_duplicate_key"
    else:
        raw = with_raw(body, "success.verified_meetings", "-0")
        expected = "json_negative_zero"
    r = _post_raw(env, p.p_a2, raw, key)
    data = assert_one_error(r, 422, "validation_failed")
    assert error_types(data)[:1] == [expected], data
    assert snapshot(db, str(first["goal_id"]), key) == snap


# ---------------------------------------------------------------------------
# Rows 7a / 7b: 409 vs 422 validation
# ---------------------------------------------------------------------------
def test_row7_409_beats_422_validation(env, db: Db, p: Principals) -> None:
    """Row 7a: P_A1 sends G+K -> 202; P_A1 sends K with G + ``tenant_id`` (strict I-JSON, fails
    GoalCreateV1) -> 409. Row 7b: P_A2 sends K with ``goal_type: arrange_meetings`` -> 409, body
    identical to 7a (only request_id differs). The key's record is unchanged."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    first = _accept(env, p.p_a1, body, key)
    snap = snapshot(db, str(first["goal_id"]), key)
    bad_7a = copy.deepcopy(body)
    bad_7a["tenant_id"] = p.tenant_b
    r7a = _api(env, p.p_a1).post_goal(bad_7a, key)
    assert_one_error(r7a, 409, "idempotency_key_conflict")
    assert p.tenant_b not in r7a.text
    bad_7b = copy.deepcopy(body)
    bad_7b["goal_type"] = "arrange_meetings"
    r7b = _api(env, p.p_a2).post_goal(bad_7b, key)
    assert_one_error(r7b, 409, "idempotency_key_conflict")
    SAME_BODY(r7a, r7b)
    for r in (r7a, r7b):
        assert str(first["goal_id"]) not in r.text and str(first["event_id"]) not in r.text
    assert snapshot(db, str(first["goal_id"]), key) == snap


# ---------------------------------------------------------------------------
# N1: D-04 property kept (suspended tenant cannot replay a cached 202)
# ---------------------------------------------------------------------------
@pytest.mark.requires_env("REVENUEOS_TENANT_R_ID", *SEED_ENV)
def test_n1_suspended_tenant_cannot_replay_cached_202(env, db: Db, p: Principals) -> None:
    """N1: tenant R (active) sends G with K -> 202; ``revenueos-seed set-tenant-status R suspended``;
    the same principal replays the identical request -> 403 forbidden, never the cached 202.
    R is always set back to active, and the replay then returns the original 202 (the record
    existed and was withheld)."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    token = p.p_r1
    first = _accept(env, token, body, key)
    snap = snapshot(db, str(first["goal_id"]), key)
    try:
        seed_set_tenant_status(p.tenant_r, "suspended")
        r = _api(env, token).post_goal(body, key)  # immediately, no sleep (ADR-Q10: no status cache)
        assert_one_error(r, 403, "forbidden", secrets=(token,))
        assert str(first["goal_id"]) not in r.text and str(first["event_id"]) not in r.text
        assert snapshot(db, str(first["goal_id"]), key) == snap
    finally:
        seed_set_tenant_status(p.tenant_r, "active")
    again = _api(env, token).post_goal(body, key)
    assert again.status_code == 202, again.text[:300]
    data = body_json(again)
    assert (data["goal_id"], data["event_id"]) == (first["goal_id"], first["event_id"])


# ---------------------------------------------------------------------------
# N3 / N4: step 8 lists all errors; unsupported_goal_type wins inside step 8
# ---------------------------------------------------------------------------
def test_n3_validation_lists_all_errors(env, db: Db, p: Principals) -> None:
    """N3: fresh key, G + ``tenant_id`` AND ``success.qualified_accounts: -1`` -> 422
    validation_failed with >= 2 entries in details.errors (both fields named)."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body["tenant_id"] = p.tenant_b
    body["success"]["qualified_accounts"] = -1
    before = db.table_counts()
    data = assert_one_error(_api(env, p.p_a1).post_goal(body, key), 422, "validation_failed")
    locs = error_locs(data)
    assert len(locs) >= 2, data
    assert ("body", "tenant_id") in locs and ("body", "success", "qualified_accounts") in locs, locs
    assert_no_write(db, before, marker=marker, key=key)


def test_n4_unsupported_goal_type_wins_and_lists_all(env, db: Db, p: Principals) -> None:
    """N4: fresh key, ``goal_type: arrange_meetings`` and ``intent: ""`` -> 422
    unsupported_goal_type, both errors listed."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body["goal_type"] = "arrange_meetings"
    body["intent"] = ""
    before = db.table_counts()
    data = assert_one_error(_api(env, p.p_a1).post_goal(body, key), 422, "unsupported_goal_type")
    locs = error_locs(data)
    assert ("body", "goal_type") in locs and ("body", "intent") in locs, locs
    assert_no_write(db, before, key=key)


# ---------------------------------------------------------------------------
# N5: edge 413 shape (Q-10)
# ---------------------------------------------------------------------------
@pytest.mark.requires_env("REVENUEOS_EDGE_URL")
@pytest.mark.parametrize("framing", ["content-length", "chunked", "chunked-lying-content-length"])
def test_n5_edge_413_is_error_v1(db: Db, p: Principals, framing: str) -> None:
    """N5 (Q-10): through the edge proxy (``REVENUEOS_EDGE_URL``), a 65,537-byte body -> 413 whose
    body validates as ErrorV1 (not a proxy HTML page); bytes are counted while streaming."""
    import os

    edge = os.environ["REVENUEOS_EDGE_URL"]
    marker, key = new_marker(), new_key()
    body = _oversized(marker)
    headers = [*auth(p.p_a1), ("Content-Type", "application/json"), ("Idempotency-Key", key)]
    before = db.table_counts()
    if framing == "content-length":
        r = raw_http(edge, "POST", "/v1/goals", [*headers, ("Content-Length", str(len(body)))], [body])
    else:
        if framing == "chunked-lying-content-length":
            headers.append(("Content-Length", "10"))
        r = raw_http(edge, "POST", "/v1/goals", headers, [body[i : i + 4096] for i in range(0, len(body), 4096)], chunked=True)
    assert_one_error(r, 413, "payload_too_large")
    assert_no_write(db, before, marker=marker, key=key)


def test_unknown_tenant_baseline_is_not_a_tenant_oracle(env, p: Principals) -> None:
    """Support for row 3: two unknown-tenant tokens give SAME_BODY 401s (the baseline is stable)."""
    a = _api(env, p.unknown_tenant()).post_goal(valid_goal_body(new_marker()), new_key())
    b = _api(env, p.mint(str(uuid.uuid4()), "qa-other")).post_goal(valid_goal_body(new_marker()), new_key())
    assert_one_error(a, 401, "unauthenticated")
    SAME_BODY(a, b)
