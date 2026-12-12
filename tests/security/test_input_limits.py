"""Body limit, streaming 413 and canonical JSON (D-21, Q-72 (Q-10), D-08). S01_SECURITY_TEST_LIST §4.10:
S01-SEC-52, 53, 54, 55. Black-box (raw socket where httpx cannot express the framing).

All rows use P_A1 (authenticated); under Q-71 (Q-9) the 413/415 checks would fire even without auth.
NOWRITE applies to every rejected case.
"""

from __future__ import annotations

import gzip
import json
import os
import time

import pytest

from revenueos_e2e import BODY_LIMIT, assert_one_error, auth, padded, raw_http, with_raw
from revenueos_testlib import Api, Db, assert_no_write, new_key, require_env, valid_goal_body

from ._rows import new_marker

pytestmark = [pytest.mark.security, pytest.mark.needs_impl]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


def _post(env, token, raw: bytes, key: str, *, content_type="application/json", extra=()):
    return raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [*auth(token), ("Content-Type", content_type), ("Idempotency-Key", key), ("Content-Length", str(len(raw))), *extra],
        [raw],
    )


def _rss_kib(pid: int) -> int | None:
    try:
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


# ---------------------------------------------------------------------------
# S01-SEC-52
# ---------------------------------------------------------------------------
@sec(52)
def test_body_limit_boundary(env, db: Db, principals) -> None:
    """S01-SEC-52 (SEC-014, D-21): exactly 65,536 bytes (G0 + spaces) -> 202; 65,537 -> 413."""
    marker, key = new_marker(), new_key()
    raw = padded(valid_goal_body(marker), BODY_LIMIT)
    r = _post(env, principals.p_a1, raw, key)
    assert r.status_code == 202, f"exactly 64 KiB must be accepted: {r.status_code} {r.text[:200]}"
    marker, key = new_marker(), new_key()
    before = db.table_counts()
    r = _post(env, principals.p_a1, padded(valid_goal_body(marker), BODY_LIMIT + 1), key)
    assert_one_error(r, 413, "payload_too_large")
    assert_no_write(db, before, marker=marker, key=key)


# ---------------------------------------------------------------------------
# S01-SEC-53
# ---------------------------------------------------------------------------
@sec(53)
def test_limit_before_parse(env, db: Db, principals) -> None:
    """S01-SEC-53 (SEC-014/015, D-21, Q-72 (Q-10)): (a) 65,537 bytes of unterminated JSON, (b) 65,537 x '[',
    (c) a 10 MiB valid body -> 413 (not 422 = parsed, not 500); (d) Content-Length 10,000,000 with
    1 KiB sent -> 413 within 3 s; (e) chunked, no Content-Length, 70 KB in 4 KB chunks -> 413;
    (f) Content-Encoding gzip (10 KB inflating to 10 MiB) -> 415, never decompressed; (g) a normal
    G0 afterwards -> 202 within 5 s. RSS growth over the row < 64 MiB (needs REVENUEOS_API_PID, the
    API's pid). SR-06: without it the HTTP part still runs first, then the test SKIPS (dev) or FAILS
    (gate mode) with the missing variable; it never prints BLOCKED and passes."""
    tok = principals.p_a1
    pid = int(os.environ["REVENUEOS_API_PID"]) if (os.environ.get("REVENUEOS_API_PID") or "").isdigit() else None
    rss0 = _rss_kib(pid) if pid else None
    before = db.table_counts()

    a = b'{"intent":"' + b"x" * (BODY_LIMIT + 1 - 11)
    b = b"[" * (BODY_LIMIT + 1)
    big = valid_goal_body(new_marker())
    big["intent"] = "y" * 100
    c = padded(big, 10 * 1024 * 1024)
    for label, raw in (("a", a), ("b", b), ("c", c)):
        assert len(raw) > BODY_LIMIT
        r = _post(env, tok, raw, new_key())
        assert r.status_code == 413, f"({label}) {r.status_code}: {r.text[:200]}"
        assert_one_error(r, 413, "payload_too_large")

    # (d) declared 10 MB, 1 KiB sent, then the client waits
    r = raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [*auth(tok), ("Content-Type", "application/json"), ("Idempotency-Key", new_key()), ("Content-Length", "10000000")],
        [b"{" + b" " * 1023],
        timeout=10,
    )
    assert r.status_code == 413 and r.elapsed <= 3.0, f"(d) {r.status_code} after {r.elapsed:.2f}s"
    assert_one_error(r, 413, "payload_too_large")

    # (e) chunked with no Content-Length
    e = padded(valid_goal_body(new_marker()), 70_000)
    r = raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [*auth(tok), ("Content-Type", "application/json"), ("Idempotency-Key", new_key())],
        [e[i : i + 4096] for i in range(0, len(e), 4096)],
        chunked=True,
    )
    assert_one_error(r, 413, "payload_too_large")

    # (f) gzip bomb: 415, no decompression
    bomb = gzip.compress(b" " * (10 * 1024 * 1024), compresslevel=9)
    assert len(bomb) < 64 * 1024
    r = _post(env, tok, bomb, new_key(), extra=(("Content-Encoding", "gzip"),))
    assert_one_error(r, 415, "unsupported_media_type")

    assert_no_write(db, before)
    # (g) the service is still healthy
    t0 = time.monotonic()
    ok = Api(env.api_url, tok).post_goal(valid_goal_body(new_marker()), new_key())
    assert ok.status_code == 202 and time.monotonic() - t0 <= 5.0, ok.text[:200]
    require_env("REVENUEOS_API_PID")  # SR-06: the RSS part is required, not optional
    assert pid is not None, "REVENUEOS_API_PID must be the API's numeric pid"
    assert rss0 is not None, f"cannot read /proc/{pid}/status for REVENUEOS_API_PID={pid} (is it the API process?)"
    rss1 = _rss_kib(pid)
    assert rss1 is not None and rss1 - rss0 < 64 * 1024, f"API RSS grew by {(rss1 or 0) - rss0} KiB"


# ---------------------------------------------------------------------------
# S01-SEC-54
# ---------------------------------------------------------------------------
def _g0_text(marker: str) -> str:
    return json.dumps(valid_goal_body(marker))


def _jcs_cases(marker: str) -> dict[str, bytes]:
    base = _g0_text(marker)
    body = valid_goal_body(marker)
    inner = base[1:]
    cases = {
        "dup-goal_type-same-value": ('{"goal_type": "research_accounts", ' + inner).encode(),
        "dup-intent": ('{"intent": "a", ' + inner).encode(),
        "dup-outbound_enabled": base.replace('"outbound_enabled": false', '"outbound_enabled": false, "outbound_enabled": true').encode(),
        "lone-high-surrogate": base.replace(marker, marker + "\\ud800").encode(),
        "lone-low-surrogate": base.replace(marker, marker + "\\udc00").encode(),
        "reversed-pair": base.replace(marker, marker + "\\udc00\\ud800").encode(),
        "raw-0xff": base.encode().replace(marker.encode(), marker.encode() + b"\xff"),
        "overlong-c0af": base.encode().replace(marker.encode(), marker.encode() + b"\xc0\xaf"),
        "cesu-surrogate": base.encode().replace(marker.encode(), marker.encode() + b"\xed\xa0\x80"),
        "bom": b"\xef\xbb\xbf" + base.encode(),
        "NaN": with_raw(body, "execution.max_research_sources", "NaN"),
        "Infinity": with_raw(body, "execution.max_research_sources", "Infinity"),
        "-Infinity": with_raw(body, "execution.max_research_sources", "-Infinity"),
        "1e400": with_raw(body, "execution.max_research_sources", "1e400"),
        "depth-33": base.replace("{", '{"zz": ' + "[" * 32 + "1" + "]" * 32 + ", ", 1).encode(),
        "depth-10000": base.replace("{", '{"zz": ' + "[" * 10_000 + "]" * 10_000 + ", ", 1).encode(),
    }
    assert cases["dup-outbound_enabled"] != base.encode()
    return cases


@sec(54)
def test_jcs_rejections(env, db: Db, principals) -> None:
    """S01-SEC-54 (SEC-016/017, REV-09, A-03, D-08): duplicate keys (incl. outbound_enabled false then
    true), lone/reversed surrogates, invalid UTF-8 (0xFF, overlong, CESU), BOM, NaN/±Infinity, 1e400,
    depth 33 and depth 10,000 -> 422 validation_failed each; never 'last key wins', never 5xx, NOECHO.
    Control: a valid surrogate PAIR (U+1F600) in intent -> 202."""
    marker = new_marker()
    failures = []
    before = db.table_counts()
    for label, raw in _jcs_cases(marker).items():
        assert len(raw) < BODY_LIMIT, label
        r = _post(env, principals.p_a1, raw, new_key())
        if r.status_code != 422:
            failures.append(f"{label}: {r.status_code} {r.text[:120]!r}")
            continue
        assert_one_error(r, 422, "validation_failed")
        assert marker not in r.text, f"{label}: 422 echoes input"
    assert failures == [], "not rejected with 422:\n" + "\n".join(failures)
    assert_no_write(db, before, marker=marker)
    ok_marker = new_marker()
    raw = _g0_text(ok_marker).replace(ok_marker, ok_marker + " \\ud83d\\ude00").encode()
    r = _post(env, principals.p_a1, raw, new_key())
    assert r.status_code == 202, r.text[:200]


# ---------------------------------------------------------------------------
# S01-SEC-55
# ---------------------------------------------------------------------------
@sec(55)
@pytest.mark.parametrize(
    "content_type",
    ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None, "application/json-patch+json"],
    ids=["text-plain", "form", "multipart", "missing", "json-patch"],
)
def test_content_type(env, db: Db, principals, content_type) -> None:
    """S01-SEC-55 (SEC-015, D-03): non-JSON / missing Content-Type -> 415 unsupported_media_type."""
    marker, key = new_marker(), new_key()
    raw = json.dumps(valid_goal_body(marker)).encode()
    headers = [*auth(principals.p_a1), ("Idempotency-Key", key), ("Content-Length", str(len(raw)))]
    if content_type is not None:
        headers.append(("Content-Type", content_type))
    before = db.table_counts()
    r = raw_http(env.api_url, "POST", "/v1/goals", headers, [raw])
    assert_one_error(r, 415, "unsupported_media_type")
    assert_no_write(db, before, marker=marker, key=key)


@sec(55)
def test_content_type_control_charset(env, principals) -> None:
    """S01-SEC-55 control: ``application/json; charset=utf-8`` -> 202."""
    r = _post(env, principals.p_a1, json.dumps(valid_goal_body(new_marker())).encode(), new_key(),
              content_type="application/json; charset=utf-8")
    assert r.status_code == 202, r.text[:200]


# ---------------------------------------------------------------------------
# S01-SEC-79 (b), (d), (f): the app's 64 KiB limit counts the bytes actually read (Q-72 (Q-10), §8.4)
# ---------------------------------------------------------------------------
@sec(79)
def test_limit_counts_bytes_read(env, db: Db, principals) -> None:
    """API directly (no edge), chunked, no Content-Length: (b) exactly 65,536 bytes (G0 padded with JSON
    whitespace) -> 202 (the count is exact); (d) 65,537 bytes in 1-byte chunks -> 413 payload_too_large,
    NOWRITE; (f) afterwards a normal G0 on a new connection -> 202. (a), (c), (e) are
    ``tests/acceptance/test_error_precedence.py::test_row1b_413_streaming`` / ``test_row1_413_beats_415``."""
    tok = principals.p_a1
    headers = [*auth(tok), ("Content-Type", "application/json")]
    # (b) exactly the limit
    marker_b, key_b = new_marker(), new_key()
    exact = padded(valid_goal_body(marker_b), BODY_LIMIT)
    assert len(exact) == 65_536
    r = raw_http(env.api_url, "POST", "/v1/goals", [*headers, ("Idempotency-Key", key_b)],
                 [exact[i : i + 4096] for i in range(0, len(exact), 4096)], chunked=True)
    assert r.status_code == 202, f"(b) exactly 65,536 bytes -> {r.status_code}: {r.text[:200]}"
    # (d) one byte over, sent one byte per chunk
    marker_d, key_d = new_marker(), new_key()
    over = padded(valid_goal_body(marker_d), BODY_LIMIT + 1)
    before = db.table_counts()
    r = raw_http(env.api_url, "POST", "/v1/goals", [*headers, ("Idempotency-Key", key_d)],
                 [over[i : i + 1] for i in range(len(over))], chunked=True, timeout=120)
    assert_one_error(r, 413, "payload_too_large", secrets=(tok,))
    assert_no_write(db, before, marker=marker_d, key=key_d)
    # (f) still healthy
    ok = Api(env.api_url, tok).post_goal(valid_goal_body(new_marker()), new_key())
    assert ok.status_code == 202, f"(f) {ok.status_code}: {ok.text[:200]}"
