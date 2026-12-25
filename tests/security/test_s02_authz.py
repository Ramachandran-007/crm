"""S02-SEC-21, -22, -23, -25: who may command (D-35, D-43, D-47). GATE. Contract section 3.

End to end over HTTP; evidence through the inspector. S02-SEC-24 is in ``unit/test_s02_units.py``.
"""

from __future__ import annotations

import json
import uuid

import pytest

from revenueos_e2e import MINT_ENV, SEED_ENV, TENANT_A_B_ENV, TENANT_ALL_ENV, assert_one_error, seed_set_tenant_status
from revenueos_testlib import Api, new_key, valid_goal_body

from ._assertions import NOLEAK, SAME_BODY
from ._fixture_goals import VERSION, fixture_goal
from ._s02 import HUMAN_ROLES, ApiLog, Cast, Commands, applied, command_body, watch
from ._tokens import tamper_signature

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV)]
COMMANDS = ("pause", "resume", "cancel")
MAY_STOP = {"business_owner", "enterprise_supervisor", "security_compliance"}


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def refusal_for(roles: tuple[str, ...], command: str) -> str | None:
    """Contract section 3 and 6.3, written out: None = the request goes on to the next check."""
    if roles and set(roles) & {"agent"}:
        return "agent_not_permitted"
    if not set(roles) & MAY_STOP:
        return "capability_missing"
    if command != "resume":
        return None
    if "enterprise_supervisor" in roles:
        return "step_up_unavailable"
    return None if "business_owner" in roles else "command_not_permitted"


@sec(21)
@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize(
    "roles",
    [("business_owner",), ("enterprise_supervisor",), ("security_compliance",), ("platform_sre",), ("agent",), (),
     ("superadmin",), ("agent", "superadmin"), ("external_customer",), ("business_owner", "superadmin"),
     ("business_owner", "enterprise_supervisor"), ("business_owner", "security_compliance"), ("Business_Owner",)],
    ids=lambda r: "+".join(r) or "none",
)
def test_command_capability_matrix(cast: Cast, inspector, tenants, roles, command) -> None:
    """S02-SEC-21 (D-35, D-36, NEG-25, NEG-26): allowed roles reach the goal; every other pair is one 403 body for
    an existing and an unknown goal, unchanged, and audited in tenant A with the listed reason."""
    who, goal = cast.as_roles(*roles, sub="sec-s02-matrix"), cast.goal()
    expected = refusal_for(roles, command)
    if expected is None:
        r = who.send(goal, command_body(command))
        if command == "resume":  # allowed, then refused by the state table
            assert_one_error(r, 409, "invalid_transition")
        else:
            applied(r, status={"pause": "paused", "cancel": "cancelled"}[command], version=2)
        assert_one_error(who.send(uuid.uuid4(), command_body(command)), 404, "not_found")
        return
    with watch(inspector, goal) as w:
        existing, unknown = who.send(goal, command_body(command)), who.send(uuid.uuid4(), command_body(command))
    for r in (existing, unknown):
        assert_one_error(r, 403, "forbidden", secrets=(who.token or "",))
        assert expected not in r.text and command not in r.text
    SAME_BODY(existing, unknown)
    w.unchanged()
    for record in w.audit((tenants.a, expected), (tenants.a, expected)):
        assert (record["outcome"], record["error_code"], record["actor_id"]) == ("refused", "forbidden", "sec-s02-matrix")
        assert record["actor_roles"] == sorted(set(roles) & {*HUMAN_ROLES, "agent"})
        assert record["actor_type"] == ("agent" if set(record["actor_roles"]) == {"agent"} else "human")


@sec(22)
def test_second_permission_check_sits_between_parse_and_key(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-22 (D-43, NEG-31, -32, -33, -51, -52)."""
    goal, goal_b = cast.goal(), cast.goal("b")
    used = new_key()
    applied(cast.own.send(goal, command_body("pause"), used), status="paused", version=2)
    sup = cast.sup
    with watch(inspector, goal, goal_b) as w:
        parse = sup.send(goal, b'{"command":"resume","expected_row_version":1.0,"reason_code":"operator_request"}')
        doubled = sup.send(goal, b'{"command":"pause","command":"resume","expected_row_version":2,"reason_code":"operator_request"}')
        foreign_key = sup.send(goal, command_body("resume", 2), used)
        incomplete = sup.send(goal, {"command": "resume"})
        unknown, foreign = sup.send(uuid.uuid4(), command_body("resume")), sup.send(goal_b, command_body("resume"))
        bad_path = sup.send("not-a-uuid", command_body("resume"))
    for r in (parse, doubled):
        assert_one_error(r, 422, "validation_failed")
    for r in (foreign_key, incomplete, unknown, foreign, bad_path):
        assert_one_error(r, 403, "forbidden")
        SAME_BODY(r, foreign_key)
    w.unchanged()
    w.audit(*[(tenants.a, "body_invalid")] * 2, *[(tenants.a, "step_up_unavailable")] * 5)


@sec(22)
def test_stored_resume_is_never_replayed_to_a_supervisor(env, cast: Cast, inspector, tenants) -> None:
    """S02-SEC-22 (NEG-29, NEG-52). Resume success on a FIXTURE goal only (D-45): no product path reaches it.
    The four 403s are one answer: stored key, running goal, unknown goal, goal of another tenant."""
    goal = fixture_goal(env.app_database_url, tenants.a, "paused", "running")
    running = fixture_goal(env.app_database_url, tenants.a, "running")
    key, body = new_key(), command_body("resume", VERSION)
    applied(cast.own.send(goal, body, key), status="running", version=VERSION + 1)
    demoted = cast.as_roles("enterprise_supervisor")  # the same sub as OWN
    foreign = cast.goal("b")
    with watch(inspector, goal, running, foreign) as w:
        replay = demoted.send(goal, body, key)
        others = [demoted.send(g, body) for g in (running, str(uuid.uuid4()), foreign)]
    for r in (replay, *others):
        assert_one_error(r, 403, "forbidden")
        SAME_BODY(r, replay)
    w.unchanged()
    w.audit(*[(tenants.a, "step_up_unavailable")] * 4)


# ---------------------------------------------------------------------------
# S02-SEC-23: agent together with a human role (D-47)
# ---------------------------------------------------------------------------
MIXES = [pair for h in HUMAN_ROLES for pair in ((h, "agent"), ("agent", h))] + [
    (*HUMAN_ROLES, "agent"), ("agent", "business_owner", "agent"), ("agent", "agent", "security_compliance"),
    ("business_owner", "agent", "superadmin"), ("superadmin", "agent", "platform_sre"),
]


def every_route(who: Commands, goal_ids: tuple[str, ...], goal_key: tuple[str, dict], command_key: tuple[str, dict]) -> dict:
    """One request per (route, target): label -> response. The last ones carry OWN's stored key and body."""
    api = Api(who.base_url, who.token)
    out = {
        "create new": api.post_goal(valid_goal_body("sec-s02-mix"), new_key()),
        "create stored": api.post_goal(goal_key[1], goal_key[0]),
        "command stored": who.send(goal_ids[0], command_key[1], command_key[0]),
        "events malformed cursor": who.events(goal_ids[0], {"cursor": "=="}),
    }
    for gid in goal_ids:
        out[f"read {gid}"] = api.get_goal(gid)
        out[f"events {gid}"] = who.events(gid)
        for command in COMMANDS:
            out[f"{command} {gid}"] = who.send(gid, command_body(command))
    return out


@sec(23)
@pytest.mark.requires_env("REVENUEOS_API_LOG_FILE")
@pytest.mark.parametrize("roles", MIXES, ids="+".join)
def test_agent_with_a_human_role_is_refused_everywhere(cast: Cast, inspector, roles) -> None:
    """S02-SEC-23 (D-47, SR-76, NEG-60 ... NEG-64): on every route the 401 of a bad signature, no write, no audit
    record, never a stored answer; the reason only in the access log, without tenant, principal or role."""
    own = cast.own
    goal_key = (new_key(), valid_goal_body("sec-s02-mix-stored"))
    stored = Api(own.base_url, own.token).post_goal(goal_key[1], goal_key[0])
    assert stored.status_code == 202, stored.text[:200]
    goal = str(stored.json()["goal_id"])
    command_key = (new_key(), command_body("pause"))
    first = applied(own.send(goal, command_key[1], command_key[0]), status="paused", version=2)
    ids = (goal, cast.goal("b"), str(uuid.uuid4()), "not-a-uuid")
    mix = cast.as_roles(*roles)
    log = ApiLog()
    with watch(inspector, *ids[:3]) as w:
        got = every_route(mix, ids, goal_key, command_key)
        reference = every_route(Commands(mix.base_url, tamper_signature(own.token)), ids, goal_key, command_key)
    for label, r in got.items():
        assert_one_error(r, 401, "unauthenticated", secrets=(mix.token or "",))
        SAME_BODY(r, reference[label])
        assert "role" not in r.text.lower() and "agent" not in r.text.lower(), label
        record = log.request(r)
        assert record.get("auth_reason") == "agent_with_human_role", (label, record)
        flat = json.dumps(record)
        for private in (cast.p.tenant_a, "sec-s02-own", *HUMAN_ROLES):
            assert private not in flat, f"{label}: the access log names {private!r}"
    w.unchanged()
    w.no_audit()
    again = own.send(goal, command_key[1], command_key[0])  # OWN still gets its replay
    assert again.status_code == 200 and again.json() == first


@sec(23)
@pytest.mark.S01_SEC_65
def test_controls_for_single_kind_tokens(cast: Cast, inspector) -> None:
    """S02-SEC-23 (NEG-65), and the control added to S01-SEC-65: ``agent`` alone is a principal without
    rights (403 on all four routes); two human roles still work together, except resume."""
    goal = cast.goal()
    for roles in (("agent",), ("agent", "superadmin"), ("superadmin",)):
        who = cast.as_roles(*roles, sub="sec-s02-agent")
        api = Api(who.base_url, who.token)
        for r in (api.post_goal(valid_goal_body("sec-s02-agent"), new_key()), api.get_goal(goal), who.events(goal),
                  who.send(goal, command_body("pause"))):
            assert_one_error(r, 403, "forbidden")
    two = cast.as_roles("business_owner", "enterprise_supervisor", sub="sec-s02-two")
    api = Api(two.base_url, two.token)
    assert api.post_goal(valid_goal_body("sec-s02-two"), new_key()).status_code == 202
    assert (api.get_goal(goal).status_code, two.events(goal).status_code) == (200, 200)
    applied(two.send(goal, command_body("pause")), status="paused", version=2)
    assert_one_error(two.send(goal, command_body("resume", 2)), 403, "forbidden")
    applied(two.send(goal, command_body("cancel", 2)), status="cancelled", version=3)


@sec(23)
@pytest.mark.S02_SEC_40
@pytest.mark.requires_env(*TENANT_ALL_ENV, "REVENUEOS_API_LOG_FILE")
def test_mixed_token_keeps_the_check_order(cast: Cast, inspector) -> None:
    """S02-SEC-23 (NEG-66): 405, 413 and 415 come first and do not read the token; a suspended tenant and a
    body that is not JSON come later and give the 401."""
    goal, mix, log = cast.goal(), cast.mix, ApiLog()
    path, json_type = f"/v1/goals/{goal}/commands", {"Content-Type": "application/json", "Idempotency-Key": new_key()}
    with watch(inspector, goal) as w:
        early = {
            (405, "method_not_allowed"): mix.raw("GET", path),
            (413, "payload_too_large"): mix.raw("POST", path, content=b" " * 65537, headers=json_type),
            (415, "unsupported_media_type"): mix.raw("POST", path, content=b"{}", headers={"Content-Type": "text/plain"}),
        }
        suspended = cast.as_roles("business_owner", "agent", tenant=cast.p.tenant_s)
        late = [suspended.send(goal, command_body()), mix.send(goal, b"not json")]
    for (status, code), r in early.items():
        assert_one_error(r, status, code)
        assert "auth_reason" not in log.request(r), f"{status}: the token was read"
    for r in late:
        assert_one_error(r, 401, "unauthenticated")
        assert log.request(r)["auth_reason"] == "agent_with_human_role"
    w.unchanged()
    w.no_audit()


@sec(25)
@pytest.mark.S01_SEC_37
@pytest.mark.requires_env(*TENANT_ALL_ENV, *SEED_ENV)
def test_suspended_tenant_cannot_command_or_replay(cast: Cast, inspector) -> None:
    """S02-SEC-25 (D-04 kept by D-43, NEG-28): 403 before any lookup, never the stored 200; the audit write
    succeeds for the suspended tenant; the event read is refused and not audited."""
    tenant = cast.p.tenant_r
    who = cast.as_roles("business_owner", sub="sec-s02-r", tenant=tenant)
    seed_set_tenant_status(tenant, "active")
    r = Api(who.base_url, who.token).post_goal(valid_goal_body("sec-s02-suspend"), new_key())
    assert r.status_code == 202, r.text[:200]
    goal, key, body = str(r.json()["goal_id"]), new_key(), command_body("pause")
    applied(who.send(goal, body, key), status="paused", version=2)
    seed_set_tenant_status(tenant, "suspended")
    try:
        with watch(inspector, goal) as w:
            refused = [who.send(goal, body, key), who.send(goal, command_body("cancel", 2)), who.send(uuid.uuid4(), body)]
            events = who.events(goal)
    finally:
        seed_set_tenant_status(tenant, "active")
    for r in (*refused, events):
        assert_one_error(r, 403, "forbidden")
        SAME_BODY(r, refused[0])
        NOLEAK(r, secrets=(who.token or "",))
    w.unchanged()
    w.audit(*[(tenant, "tenant_not_active")] * 3)
    assert who.send(goal, body, key).json()["row_version"] == 2, "control: active again, the stored answer is back"


