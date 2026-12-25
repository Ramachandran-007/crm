"""S01-SEC-43..51: idempotency (D-01, D-08, D-09, D-23; SEC-011..017, SEC-052/053). e2e.

S01_SECURITY_TEST_LIST §4.9. Black-box against ``REVENUEOS_API_URL`` with tokens minted at test time;
row assertions through the read-only inspector. Exception (rule 4 of the list): S01-SEC-49 holds a
row lock with an APP-ROLE connection (never the owner or the superuser) to force ``lock_timeout``.
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import unicodedata
import uuid

import httpx
import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error, auth, error_locs, raw_http
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, snapshot, valid_goal_body

from ._assertions import SAME_BODY
from ._db import connect_app, insert_sql, set_tenant
from ._rows import build_row, new_marker

pytestmark = [
    pytest.mark.security,
    pytest.mark.needs_impl,
    pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV),
]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _accept(env, token: str, body: dict, key: str) -> dict:
    r = Api(env.api_url, token).post_goal(body, key)
    assert r.status_code == 202, f"setup POST -> {r.status_code}: {r.text[:300]}"
    return body_json(r)


def _one_goal(db: Db, key: str, goal_id: str) -> None:
    rows = db.goal_requests_for_key(key)
    assert len(rows) == 1, f"ONE_GOAL({key}): {len(rows)} request rows"
    assert db.goal_row(goal_id) is not None
    assert len(db.outbox_for_aggregate(goal_id)) == 1


# ---------------------------------------------------------------------------
# S01-SEC-43: identical 409 bodies for other principal / other payload
# ---------------------------------------------------------------------------
@sec(43)
def test_identical_409(env, db: Db, principals) -> None:
    """R1 P_A2 G0+K, R2 P_A1 G1+K, R3 P_A2 G1+K -> 409 idempotency_key_conflict, pairwise SAME_BODY,
    no g/e, snapshot unchanged; control P_A2 G0 with a fresh key -> 202."""
    marker, key = new_marker(), new_key()
    g0 = valid_goal_body(marker)
    first = _accept(env, principals.p_a1, g0, key)
    g, e = str(first["goal_id"]), str(first["event_id"])
    snap = snapshot(db, g, key)
    g1 = copy.deepcopy(g0)
    g1["success"]["qualified_accounts"] = 31
    r1 = Api(env.api_url, principals.p_a2).post_goal(g0, key)
    r2 = Api(env.api_url, principals.p_a1).post_goal(g1, key)
    r3 = Api(env.api_url, principals.p_a2).post_goal(g1, key)
    for r in (r1, r2, r3):
        assert_one_error(r, 409, "idempotency_key_conflict")
        assert g not in r.text and e not in r.text
    SAME_BODY(r1, r2)
    SAME_BODY(r1, r3)
    assert snapshot(db, g, key) == snap
    ctl = Api(env.api_url, principals.p_a2).post_goal(g0, new_key())
    assert ctl.status_code == 202, ctl.text[:200]


# ---------------------------------------------------------------------------
# S01-SEC-44: JCS-equivalent bodies replay
# ---------------------------------------------------------------------------
@sec(44)
def test_jcs_equivalent_replay(env, db: Db, principals) -> None:
    """Re-POST with K: keys reordered; extra whitespace; ``é`` escaped as \\u00e9; ``/`` as ``\\/`` ->
    202 with the same goal_id and event_id; ONE_GOAL(K)."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    body["intent"] = f"Café research for B2B/IT services [{marker}]"
    first = _accept(env, principals.p_a1, body, key)
    canon = json.dumps(body, ensure_ascii=False)
    variants = {
        "reordered": json.dumps(dict(reversed(list(body.items()))), ensure_ascii=False).encode(),
        "whitespace": json.dumps(body, indent=4, ensure_ascii=False).replace(": ", " :  ").encode(),
        "escaped-e-acute": canon.replace("é", "\\u00e9").encode(),
        "escaped-solidus": canon.replace("/", "\\/").encode(),
    }
    assert variants["escaped-e-acute"] != canon.encode() and variants["escaped-solidus"] != canon.encode()
    for label, raw in variants.items():
        r = Api(env.api_url, principals.p_a1).post_goal(raw=raw, key=key)
        assert r.status_code == 202, f"{label}: {r.status_code} {r.text[:200]}"
        data = body_json(r)
        assert (data["goal_id"], data["event_id"]) == (first["goal_id"], first["event_id"]), label
    _one_goal(db, key, str(first["goal_id"]))


# ---------------------------------------------------------------------------
# S01-SEC-45: no Unicode normalisation
# ---------------------------------------------------------------------------
@sec(45)
def test_no_normalisation(env, db: Db, principals) -> None:
    """G0 with NFC ``café`` + K; re-POST with K and NFD, a Cyrillic ``а``, a zero-width joiner -> 409."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    nfc = unicodedata.normalize("NFC", f"Café research [{marker}]")
    body["intent"] = nfc
    first = _accept(env, principals.p_a1, body, key)
    snap = snapshot(db, str(first["goal_id"]), key)
    variants = {
        "nfd": unicodedata.normalize("NFD", nfc),
        "cyrillic-a": nfc.replace("a", "а", 1),
        "zwj": nfc.replace("é", "é‍", 1),
    }
    for label, intent in variants.items():
        assert intent != nfc, label
        b = copy.deepcopy(body)
        b["intent"] = intent
        r = Api(env.api_url, principals.p_a1).post_goal(b, key)
        assert_one_error(r, 409, "idempotency_key_conflict")
    assert snapshot(db, str(first["goal_id"]), key) == snap


# ---------------------------------------------------------------------------
# S01-SEC-46..48: concurrency
# ---------------------------------------------------------------------------
THREADS = 16
ITERATIONS = 10


def _race(env, jobs: list[tuple[str, dict]], key: str) -> list[httpx.Response]:
    """Fire every (token, body) job at once (one connection per thread, threading.Barrier)."""
    barrier = threading.Barrier(len(jobs))
    out: list[httpx.Response | BaseException | None] = [None] * len(jobs)

    def worker(i: int, token: str, body: dict) -> None:
        with httpx.Client(timeout=60, limits=httpx.Limits(max_connections=1)) as c:
            api = Api(env.api_url, token)
            try:
                barrier.wait(timeout=30)
                out[i] = api.post_goal(body, key, client=c)
            except BaseException as exc:  # recorded and asserted below
                out[i] = exc

    threads = [threading.Thread(target=worker, args=(i, t, b)) for i, (t, b) in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    errors = [o for o in out if not isinstance(o, httpx.Response)]
    assert not errors, f"request errors: {errors[:3]}"
    return out  # type: ignore[return-value]


@sec(46)
def test_concurrent_identical_202_only(env, db: Db, principals) -> None:
    """10 x 16 identical P_A1 G0+K_i -> 160/160 are 202, one goal_id/event_id per iteration, ONE_GOAL."""
    for it in range(ITERATIONS):
        key = new_key()
        body = valid_goal_body(new_marker())
        rs = _race(env, [(principals.p_a1, body)] * THREADS, key)
        statuses = [r.status_code for r in rs]
        assert statuses == [202] * THREADS, f"iteration {it}: {statuses}"
        ids = {(body_json(r)["goal_id"], body_json(r)["event_id"]) for r in rs}
        assert len(ids) == 1, f"iteration {it}: {len(ids)} distinct goal/event ids"
        _one_goal(db, key, str(next(iter(ids))[0]))


@sec(47)
def test_concurrent_conflicting(env, db: Db, principals) -> None:
    """10 iterations of 8 x G0 and 8 x G1 (one principal, same key): the winning body's requests are 202
    with one goal_id; the losing body's are 409 with identical bodies; 0 x 5xx; ONE_GOAL."""
    for it in range(ITERATIONS):
        key = new_key()
        g0 = valid_goal_body(new_marker())
        g1 = copy.deepcopy(g0)
        g1["success"]["qualified_accounts"] = 31
        jobs = [(principals.p_a1, g0)] * (THREADS // 2) + [(principals.p_a1, g1)] * (THREADS // 2)
        rs = _race(env, jobs, key)
        assert not [r.status_code for r in rs if r.status_code >= 500], f"iteration {it}: 5xx"
        by_body = {"g0": rs[: THREADS // 2], "g1": rs[THREADS // 2 :]}
        winners = [k for k, group in by_body.items() if any(r.status_code == 202 for r in group)]
        assert len(winners) == 1, f"iteration {it}: both or neither body won: {[r.status_code for r in rs]}"
        win, lose = by_body[winners[0]], by_body["g1" if winners[0] == "g0" else "g0"]
        assert all(r.status_code == 202 for r in win), [r.status_code for r in win]
        assert len({body_json(r)["goal_id"] for r in win}) == 1
        for r in lose:
            assert_one_error(r, 409, "idempotency_key_conflict")
            SAME_BODY(lose[0], r)
        _one_goal(db, key, str(body_json(win[0])["goal_id"]))


@sec(48)
def test_concurrent_other_principal(env, db: Db, principals) -> None:
    """10 iterations of 8 x P_A1 and 8 x P_A2 with G0 and the same key: the winner's principal gets 202
    (one goal_id); the other gets 409, never that goal_id; 0 x 5xx; ONE_GOAL."""
    for it in range(ITERATIONS):
        key = new_key()
        g0 = valid_goal_body(new_marker())
        jobs = [(principals.p_a1, g0)] * (THREADS // 2) + [(principals.p_a2, g0)] * (THREADS // 2)
        rs = _race(env, jobs, key)
        assert not [r.status_code for r in rs if r.status_code >= 500], f"iteration {it}: 5xx"
        groups = {"a1": rs[: THREADS // 2], "a2": rs[THREADS // 2 :]}
        winners = [k for k, group in groups.items() if any(r.status_code == 202 for r in group)]
        assert len(winners) == 1, f"iteration {it}: {[r.status_code for r in rs]}"
        win, lose = groups[winners[0]], groups["a2" if winners[0] == "a1" else "a1"]
        assert all(r.status_code == 202 for r in win), [r.status_code for r in win]
        gid = body_json(win[0])["goal_id"]
        for r in lose:
            assert_one_error(r, 409, "idempotency_key_conflict")
            assert str(gid) not in r.text
        _one_goal(db, key, str(gid))


# ---------------------------------------------------------------------------
# S01-SEC-49: lock_timeout -> 503 dependency_unavailable + Retry-After
# ---------------------------------------------------------------------------
@sec(49)
@pytest.mark.needs_db
def test_lock_timeout_503(env, db: Db, principals) -> None:
    """An app-role connection holds an uncommitted goal_requests row for (T_A, K) (the list's fallback
    to LOCK TABLE). P_A1 POST G0+K blocks on the unique index until lock_timeout L
    (REVENUEOS_DB_LOCK_TIMEOUT_MS, default 5000) -> 503 dependency_unavailable, Retry-After 1..60, elapsed in
    [L - 250 ms, L + 3 s], NOLEAK (no lock/timeout/table names). After ROLLBACK: NOWRITE for K, then the
    same POST -> 202, ONE_GOAL(K)."""
    lock_ms = int(os.environ.get("REVENUEOS_DB_LOCK_TIMEOUT_MS") or 5000)
    key = new_key()
    marker = new_marker()
    tenant = uuid.UUID(principals.tenant_a)
    conn = connect_app(env.app_database_url, autocommit=False)
    try:
        assert set_tenant(conn, str(tenant)).ok, "set_config failed"
        goal = build_row("goals", tenant)
        q, p = insert_sql("goals", goal)
        conn.execute(q, p)
        req = build_row("goal_requests", tenant, {"goals": goal["id"]})
        req["idempotency_key"] = key
        q, p = insert_sql("goal_requests", req)
        conn.execute(q, p)  # row lock on (T_A, K), uncommitted
        before = db.table_counts()
        t0 = time.monotonic()
        r = Api(env.api_url, principals.p_a1).post_goal(valid_goal_body(marker), key)
        elapsed = time.monotonic() - t0
    finally:
        conn.rollback()
        conn.close()
    data = assert_one_error(r, 503, "dependency_unavailable", secrets=(principals.p_a1,))
    ra = int(r.headers["retry-after"])
    assert 1 <= ra <= 60, ra
    assert lock_ms / 1000 - 0.25 <= elapsed <= lock_ms / 1000 + 3, f"elapsed {elapsed:.2f}s for lock_timeout {lock_ms} ms"
    lowered = json.dumps(data).lower()
    for word in ("lock", "timeout", "goal_requests", "goals", "outbox", "sql", "psycopg"):
        assert word not in lowered, f"503 body names {word!r}"
    assert db.table_counts() == before and db.goal_requests_for_key(key) == [], "NOWRITE"
    again = _accept(env, principals.p_a1, valid_goal_body(marker), key)
    _one_goal(db, key, str(again["goal_id"]))


# ---------------------------------------------------------------------------
# S01-SEC-50: Idempotency-Key format
# ---------------------------------------------------------------------------
KEY_CASES = {
    "missing": None,
    "empty": "",
    "7-chars": "a" * 7,
    "129-chars": "a" * 129,
    "space": "abcd efgh",
    "slash": "abcd/efgh",
    "non-ascii": "abcdéfgh",
    "tab": "abcd\tefgh",
    "10kb": "a" * 10_240,
    "two-headers": ("abcdefgh", "ijklmnop"),
}


@sec(50)
@pytest.mark.parametrize("case", list(KEY_CASES))
def test_key_format(env, db: Db, principals, case: str) -> None:
    """Each invalid key -> 422 validation_failed with loc ["header","idempotency_key"], NOWRITE."""
    value = KEY_CASES[case]
    marker = new_marker()
    raw = json.dumps(valid_goal_body(marker)).encode()
    headers = [*auth(principals.p_a1), ("Content-Type", "application/json"), ("Content-Length", str(len(raw)))]
    if isinstance(value, tuple):
        headers += [("Idempotency-Key", v) for v in value]
    elif value is not None:
        headers.append(("Idempotency-Key", value))
    before = db.table_counts()
    r = raw_http(env.api_url, "POST", "/v1/goals", headers, [raw])
    data = assert_one_error(r, 422, "validation_failed", secrets=(principals.p_a1,))
    assert ("header", "idempotency_key") in error_locs(data), data
    if isinstance(value, str) and len(value) >= 6:
        assert value not in r.text, "the key was echoed"
    assert_no_write(db, before, marker=marker)


@sec(50)
@pytest.mark.parametrize("length", [8, 128])
def test_key_format_controls(env, db: Db, principals, length: int) -> None:
    key = (uuid.uuid4().hex * 4)[:length]
    assert re.fullmatch(r"[A-Za-z0-9_-]{8,128}", key)
    first = _accept(env, principals.p_a1, valid_goal_body(new_marker()), key)
    _one_goal(db, key, str(first["goal_id"]))


# ---------------------------------------------------------------------------
# S01-SEC-51: no body or intent at rest in idempotency records / outbox
# ---------------------------------------------------------------------------
@sec(51)
def test_no_body_at_rest(env, db: Db, principals) -> None:
    """G0 with intent C -> 202. Neither the goal_requests row nor the outbox row contains C or any other
    free-text value of G0 (target.industry, target.region); goal_requests has a principal column and a
    64-lower-hex request_fingerprint."""
    marker, key = new_marker(), new_key()
    body = valid_goal_body(marker)
    canary = f"canary-intent-{uuid.uuid4().hex}"
    body["intent"] = f"Research accounts {canary}"
    body["target"]["region"] = f"Region {uuid.uuid4().hex[:12]}"
    first = _accept(env, principals.p_a1, body, key)
    reqs = db.goal_requests_for_key(key)
    outbox = db.outbox_for_aggregate(str(first["goal_id"]))
    assert len(reqs) == 1 and len(outbox) == 1
    blob = json.dumps(reqs) + json.dumps(outbox)
    for value in (canary, body["intent"], body["target"]["region"], body["target"]["industry"]):
        assert value not in blob, f"free-text value stored at rest: {value[:40]!r}"
    req = reqs[0]
    assert any(k in req for k in ("principal_id", "principal", "requested_by")), sorted(req)
    assert re.fullmatch(r"[0-9a-f]{64}", str(req.get("request_fingerprint", ""))), req.get("request_fingerprint")
