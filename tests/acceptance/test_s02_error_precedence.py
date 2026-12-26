"""S02-SEC-40: the check order of the command route, one request per adjacent pair (D-43, M2). GATE.

Contract section 4.2; NEG-31 ... NEG-37. A separate file: ``test_error_precedence.py`` is pinned by the S01 gate.
The derivation of ``COMMAND_CHECK_ORDER`` is tested in ``tests/contract``.
"""

from __future__ import annotations

import json
import uuid

import pytest

from revenueos_e2e import MINT_ENV, TENANT_ALL_ENV, assert_one_error, raw_http
from revenueos_forced import api_instance
from revenueos_testlib import new_key
from security._s02 import Cast, Commands, applied, command_body, watch
from security._tokens import tamper_signature

pytestmark = [pytest.mark.needs_impl, pytest.mark.S02_SEC_40, pytest.mark.requires_env(*MINT_ENV, *TENANT_ALL_ENV)]
NOT_JSON, TOO_BIG = b"not json", b" " * 65537
JSON_TYPE = "application/json"


@pytest.fixture
def cast(env, principals) -> Cast:
    return Cast(env, principals)


def send(who: Commands, path: str, body: bytes, *, method: str = "POST", content_type: str = JSON_TYPE, key: str | None = None):
    return who.raw(method, path, content=body, headers={"Content-Type": content_type, "Idempotency-Key": key or new_key()})


def test_each_adjacent_pair_first_check_wins(cast: Cast, db) -> None:
    """Every request fails two neighbouring checks; the answer is the first one's, and nothing changes."""
    goal, used = cast.goal(), new_key()
    own, sup = cast.own, cast.sup
    path = f"/v1/goals/{goal}/commands"
    applied(own.send(goal, command_body("pause"), used), status="paused", version=2)
    open_goal = cast.goal()  # still ``accepted``: a resume is refused there after D-55 too (S03 list, section 5.1)
    not_paused = f"/v1/goals/{open_goal}/commands"
    bad_token = Commands(own.base_url, tamper_signature(own.token))
    suspended = cast.as_roles("business_owner", tenant=cast.p.tenant_s)
    dump = lambda b: json.dumps(b).encode()  # noqa: E731
    with watch(db, goal, open_goal) as w:
        cases = {
            "404 route before 405": (send(own, path + "/x", TOO_BIG, method="PUT"), 404, "not_found"),
            "405 before 413": (send(own, path, TOO_BIG, method="PUT"), 405, "method_not_allowed"),
            "413 before 415": (send(own, path, TOO_BIG, content_type="text/plain"), 413, "payload_too_large"),
            "415 before 401": (send(bad_token, path, b"{}", content_type="text/plain"), 415, "unsupported_media_type"),
            "401 before 403": (send(Commands(own.base_url, tamper_signature(suspended.token)), path, b"{}"), 401, "unauthenticated"),
            "403 before 422 parse": (send(suspended, path, NOT_JSON), 403, "forbidden"),
            "403 role before 422 parse": (send(cast.as_roles("platform_sre"), path, NOT_JSON), 403, "forbidden"),
            "422 body before key": (own.raw("POST", path, content=NOT_JSON, headers={"Content-Type": JSON_TYPE}), 422, "validation_failed"),
            "NEG-31 422 parse before 403 command": (
                send(sup, path, b'{"command":"resume","expected_row_version":1.0}'), 422, "validation_failed"),
            "NEG-32 403 command before 409 key": (send(sup, path, dump(command_body("resume", 2)), key=used), 403, "forbidden"),
            "NEG-33 403 command before 422 validation": (send(sup, path, dump({"command": "resume"})), 403, "forbidden"),
            "NEG-34 409 key before 422 validation": (
                send(own, path, dump(command_body("pause", note="x")), key=used), 409, "idempotency_key_conflict"),
            "NEG-35 422 validation before 404": (
                send(own, f"/v1/goals/{uuid.uuid4()}/commands", dump(command_body(reason="x"))), 422, "validation_failed"),
            "404 before 409 version": (
                send(own, f"/v1/goals/{uuid.uuid4()}/commands", dump(command_body(version=99))), 404, "not_found"),
            "NEG-36 409 version before 409 transition": (send(own, not_paused, dump(command_body("resume", 9))), 409, "version_conflict"),
            "last: 409 transition": (send(own, not_paused, dump(command_body("resume", 1))), 409, "invalid_transition"),
        }
    for name, (r, status, code) in cases.items():
        try:
            assert_one_error(r, status, code)
        except AssertionError as exc:
            raise AssertionError(f"{name}: {exc}") from exc
    w.unchanged()


def test_forced_429_sits_between_403_and_422(cast: Cast, db) -> None:
    """Step 5, forced by test hook (Q-90): not evidence of a rate limiter. ``spend_cap_reached`` is for new goals only."""
    goal = cast.goal()
    path = f"/v1/goals/{goal}/commands"
    with api_instance(db, "rate_limited") as api:
        r403 = send(Commands(api.url, cast.as_roles("platform_sre").token), path, NOT_JSON)
        r429 = send(Commands(api.url, cast.own.token), path, NOT_JSON)
        events = Commands(api.url, cast.own.token).events(goal, {"limit": "0"})
    assert_one_error(r403, 403, "forbidden")
    assert_one_error(r429, 429, "rate_limited")
    assert_one_error(events, 429, "rate_limited")
    with api_instance(db, "spend_cap_reached") as api:
        applied(Commands(api.url, cast.own.token).send(goal, command_body("pause")), status="paused", version=2)


@pytest.mark.parametrize(
    ("suffix", "allow", "methods"),
    [("commands", "POST", ("GET", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")),
     ("events", "GET", ("POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"))],
)
def test_neg37_wrong_method_reads_no_body(cast: Cast, db, suffix, allow, methods) -> None:
    """NEG-37: 405 with ``Allow``. The request announces a body and never sends it: an answer inside the
    time-out proves that no body byte was waited for."""
    goal = cast.goal()
    with watch(db, goal) as w:
        for method in methods:
            headers = [("Content-Type", JSON_TYPE), ("Content-Length", "1000"), ("Authorization", f"Bearer {cast.own.token}")]
            r = raw_http(cast.url, method, f"/v1/goals/{goal}/{suffix}", headers, [], timeout=5.0)
            if method == "HEAD":
                assert (r.status_code, r.headers.get("allow")) == (405, allow)
            else:
                assert_one_error(r, 405, "method_not_allowed", allow=allow)
    w.unchanged()
    w.no_audit()
