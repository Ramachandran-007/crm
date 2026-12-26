"""S02-SEC-41 ... S02-SEC-44: the audit log (D-32, D-36, D-47, SR-75). GATE.

Rows 41, 42 and the 429 of row 43 use SEPARATE test-profile instances with a fault point
(``REVENUEOS_FAULT_INJECT``, API_DESIGN section 7.1): **forced by test hook**. The search in relay logs of row 44
waits for S02-T5.
"""

from __future__ import annotations

import json
import uuid

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_forced import api_instance
from revenueos_testlib import new_key

from ._proc import RUN_ENV
from ._s02 import HUMAN_ROLES, ApiLog, Cast, Commands, applied, command_body, create_goal, watch
from ._tokens import tamper_signature

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV)]
AUDIT_LIMIT_BYTES = 4096  # "one fixed size limit" of contract section 6.2, QA's upper bound on the stored row


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def access_record(api, resp) -> dict:
    lines = [json.loads(x) for x in (api.read("stdout") + "\n" + api.read("stderr")).splitlines() if x.startswith("{")]
    (rec,) = [r for r in lines if r.get("event") == "request" and r.get("request_id") == resp.headers["x-request-id"]]
    return rec


def metric_total(api, name: str) -> int:
    lines = [json.loads(x) for x in (api.read("stdout") + "\n" + api.read("stderr")).splitlines() if x.startswith("{")]
    return max((r["total"] for r in lines if r.get("event") == f"metric.{name}"), default=0)


@sec(41)
@pytest.mark.requires_env(*RUN_ENV)
@pytest.mark.parametrize("point", ["after_goal_update", "after_event_insert", "after_audit_insert"])
def test_forced_fault_keeps_nothing(cast: Cast, inspector, point) -> None:
    """S02-SEC-41 (D-32, NEG-38), forced by test hook: 503, all four parts absent; the same key then works."""
    own, goal, key = cast.own, cast.goal(), new_key()
    with api_instance(inspector, point) as api:
        with watch(inspector, goal) as w:
            r = Commands(api.url, own.token).send(goal, command_body("pause"), key)
        assert_one_error(r, 503, "dependency_unavailable", secrets=(own.token or "",))
        assert "fault" not in r.text.lower() and point not in r.text
        assert access_record(api, r)["reason"] == "injected_db_fault"  # the hook fired, not another failure
    w.unchanged()
    w.no_audit()
    with watch(inspector, goal) as w:
        applied(own.send(goal, command_body("pause"), key), status="paused", version=2)
    w.one_event(goal, 2)


@sec(42)
@pytest.mark.requires_env(*RUN_ENV)
def test_forced_audit_failure_of_a_refusal_is_503(cast: Cast, inspector) -> None:
    """S02-SEC-42 (D-36, NEG-39), forced by test hook: never an unrecorded refusal; counted, without content."""
    own, goal, marker = cast.own, cast.goal(), "sec-s02-refusal-marker"
    with api_instance(inspector, "refusal_audit_write") as api:
        who, sup = Commands(api.url, own.token), Commands(api.url, cast.sup.token)
        assert metric_total(api, "command_audit_write_failed") == 0
        with watch(inspector, goal) as w:
            refused = [who.send(goal, command_body("pause", 9)), who.send(uuid.uuid4(), command_body("pause")),
                       sup.send(goal, command_body("resume")), who.send(goal, command_body(note=marker))]
        for n, r in enumerate(refused, 1):
            assert_one_error(r, 503, "dependency_unavailable")
            assert access_record(api, r)["reason"] == "command_audit_unavailable", n
        w.unchanged()
        w.no_audit()
        assert metric_total(api, "command_audit_write_failed") == len(refused)
        assert marker not in api.read("stdout") + api.read("stderr")
        applied(who.send(goal, command_body("pause")), status="paused", version=2)  # an applied command is not affected


@sec(43)
def test_refusals_before_authentication_leave_no_record(cast: Cast, inspector) -> None:
    """S02-SEC-43 (contract section 6.4, SR-75, NEG-30, NEG-57)."""
    own, goal = cast.own, cast.goal()
    path = f"/v1/goals/{goal}/commands"
    body, json_type = json.dumps(command_body()).encode(), {"Content-Type": "application/json", "Idempotency-Key": new_key()}
    anonymous, bad_signature = Commands(own.base_url, None), Commands(own.base_url, tamper_signature(own.token))
    unknown_tenant = cast.as_roles("business_owner", tenant=str(uuid.uuid4()))
    with watch(inspector, goal) as w:
        got = [
            (404, "not_found", own.raw("POST", path + "/x", content=body, headers=json_type)),
            (405, "method_not_allowed", own.raw("PUT", path, content=body, headers=json_type)),
            (413, "payload_too_large", own.raw("POST", path, content=b" " * 65537, headers=json_type)),
            (415, "unsupported_media_type", own.raw("POST", path, content=body, headers={"Content-Type": "text/plain"})),
            *[(401, "unauthenticated", who.send(goal, body)) for who in (anonymous, bad_signature, unknown_tenant, cast.mix)],
        ]
    for status, code, r in got:
        assert_one_error(r, status, code)
    w.unchanged()
    w.no_audit()


@sec(43)
@pytest.mark.requires_env(*RUN_ENV)
def test_forced_429_is_recorded_once(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-43 (D-36, NEG-57), forced by test hook: not evidence of a rate limiter."""
    own, goal = cast.own, cast.goal()
    with api_instance(inspector, "rate_limited") as api:
        with watch(inspector, goal) as w:
            r = Commands(api.url, own.token).send(goal, command_body("pause"))
    assert_one_error(r, 429, "rate_limited")
    w.unchanged()
    (record,) = w.audit((tenants.a, "rate_limited"))
    assert (record["command"], record["error_code"]) == (None, "rate_limited")


@sec(44)
@pytest.mark.requires_env("REVENUEOS_API_LOG_FILE")
def test_no_free_text_and_bounded_records(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-44 (D-34, D-36, NEG-40, NEG-58): marker M in the token, the key, an unknown field and the intent."""
    m = f"secm{uuid.uuid4().hex}"
    log = ApiLog()
    own = cast.as_roles("business_owner", m, sub="sec-s02-marker")  # M is an unknown role name in the token
    goal = create_goal(own.base_url, own.token, f"Intent {m}")
    big = "x" * 60_000
    with watch(inspector, goal) as w:
        applied(own.send(goal, command_body("pause"), f"{m}-1"), status="paused", version=2)
        assert own.send(goal, command_body("pause", 2), f"{m}-2").json()["event_id"] is None
        refused = [
            own.send(goal, command_body("pause", 9), f"{m}-3"),
            own.send(goal, command_body(**{m: m, "note": m + big}), f"{m}-4"),
            own.send(goal, command_body(reason=m + big), f"{m}-5"),
            own.send(goal, command_body(command=m + big), f"{m}-6"),
            own.send(goal, f'{{"{m}": 1.0}}'.encode(), f"{m}-8"),
            own.send(goal, command_body("pause", 2), f"{m} bad key"),
        ]
        resumed = own.send(goal, command_body("resume", 2), f"{m}-7")  # D-55: S03_SECURITY_TEST_LIST.md section 5.1
        applied(resumed, status="accepted", version=3)
    assert [r.status_code for r in refused] == [409, 422, 422, 422, 422, 422]
    records = w.new_audit()
    assert sorted(r["refusal_reason"] or r["outcome"] for r in records) == sorted([
        "applied", "applied", "no_change", "version_conflict", "validation_failed", "validation_failed", "validation_failed",
        "body_invalid", "idempotency_key_invalid"])
    for record in records:
        assert record["actor_roles"] == ["business_owner"], record["actor_roles"]
        assert set(record["actor_roles"]) <= set(HUMAN_ROLES)
        assert len(json.dumps(record)) <= AUDIT_LIMIT_BYTES
        if record["refusal_reason"] in ("validation_failed", "body_invalid", "idempotency_key_invalid"):
            assert (record["expected_row_version"], record["reason_code"]) == (None, None)
        assert record["command"] in ("pause", "resume", None)
    stored = json.dumps(records) + "".join(
        str(inspector.query(f"SELECT row_to_json(t)::text FROM {t} t WHERE aggregate_id = %s", (uuid.UUID(goal),)))
        for t in ("domain_events", "outbox_events"))
    assert m not in stored, "marker in an audit record or an event"
    assert not any(m in r.text for r in (*refused, resumed)), "marker in a response"
    text = log.text()
    assert m not in text and big[:200] not in text, "marker or body text in the API log"
