"""S02-SEC-26 ... S02-SEC-29: idempotency keys on the command route (D-01, D-09, D-44, M1). GATE.

End to end over HTTP; evidence through the inspector. The unit half of row 26 is in ``unit/test_s02_units.py``.
"""

from __future__ import annotations

import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_testlib import Api, new_key, valid_goal_body

from ._assertions import SAME_BODY
from ._s02 import Cast, applied, command_body, watch

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV)]
CONFLICT = (409, "idempotency_key_conflict")


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


@sec(26)
def test_key_is_bound_to_one_goal(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-26 (D-44, SR-72, NEG-10, NEG-56)."""
    own, g1, g2, key, body = cast.own, cast.goal(), cast.goal(), new_key(), command_body("pause")
    with watch(inspector, g1) as w:
        first = own.send(g1, body, key)
    data = applied(first, status="paused", version=2)
    event = w.one_event(g1, 2)
    assert str(event[0]) == data["event_id"]
    with watch(inspector, g1, g2) as w:
        other_goal = own.send(g2, body, key)
        upper = own.send(g1.upper(), body, key)
    assert_one_error(other_goal, *CONFLICT)
    assert g1 not in other_goal.text
    assert upper.status_code == 200 and upper.content == first.content, upper.text[:300]
    w.unchanged()
    (record,) = w.audit((tenants.a, "idempotency_key_conflict"))
    assert record["goal_id"] == g2


@sec(27)
def test_non_uuid_path(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-27 (SR-72 rule 2, NEG-07): 422 with an unused key, 409 with a used one."""
    own, goal, used = cast.own, cast.goal(), new_key()
    applied(own.send(goal, command_body("pause"), used), status="paused", version=2)
    with watch(inspector, goal) as w:
        fresh, taken = own.send("not-a-uuid", command_body("pause")), own.send("not-a-uuid", command_body("pause"), used)
    assert_one_error(fresh, 422, "validation_failed")
    assert_one_error(taken, *CONFLICT)
    assert "not-a-uuid" not in fresh.text + taken.text
    w.unchanged()
    records = w.audit((tenants.a, "validation_failed"), (tenants.a, "idempotency_key_conflict"))
    assert [r["goal_id"] for r in records] == [None, None]


@sec(28)
def test_one_key_space_for_both_routes(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-28 (M1, NEG-13): 409 both ways, never 500 and never the other route's answer."""
    own, goal = cast.own, cast.goal()
    api = Api(own.base_url, own.token)
    command_key, goal_key, goal_body = new_key(), new_key(), valid_goal_body("sec-s02-keyspace")
    applied(own.send(goal, command_body("pause"), command_key), status="paused", version=2)
    assert api.post_goal(goal_body, goal_key).status_code == 202
    with watch(inspector, goal) as w:
        create = [api.post_goal(goal_body, command_key), api.post_goal(command_body("pause"), command_key)]
    for r in create:
        assert_one_error(r, *CONFLICT)
    w.unchanged()
    w.no_audit()  # not a command
    with watch(inspector, goal) as w:
        command = own.send(goal, command_body("cancel", 2), goal_key)
    assert_one_error(command, *CONFLICT)
    w.unchanged()
    w.audit((tenants.a, "idempotency_key_conflict"))


@sec(29)
def test_replay_gives_the_stored_answer(cast: Cast, inspector) -> None:
    """S02-SEC-29 (1), (2) (NEG-08, NEG-09): also after the goal has moved on."""
    own, goal, key, body = cast.own, cast.goal(), new_key(), command_body("pause")
    with watch(inspector, goal) as w:
        first, second = own.send(goal, body, key), own.send(goal, body, key)
    data = applied(first, status="paused", version=2)
    assert second.status_code == 200 and second.content == first.content
    w.one_event(goal, 2)
    (record,) = w.new_audit()
    assert (record["outcome"], record["event_id"]) == ("applied", data["event_id"])
    applied(own.send(goal, command_body("cancel", 2)), status="cancelled", version=3)
    with watch(inspector, goal) as w:
        late = own.send(goal, body, key)
    assert late.status_code == 200 and late.content == first.content
    w.unchanged()
    w.no_audit()
    assert inspector.scalar("SELECT status FROM goals WHERE id = %s", (uuid.UUID(goal),)) == "cancelled"


@sec(29)
def test_key_conflicts_do_not_tell_why(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-29 (3) (NEG-11): another body and another principal give one and the same 409."""
    goal, key = cast.goal(), new_key()
    applied(cast.own.send(goal, command_body("pause"), key), status="paused", version=2)
    with watch(inspector, goal) as w:
        bodies = [cast.own.send(goal, command_body("pause", 2), key), cast.own.send(goal, command_body("cancel"), key)]
        principal = cast.sec.send(goal, command_body("pause"), key)
    for r in (*bodies, principal):
        assert_one_error(r, *CONFLICT)
        SAME_BODY(r, principal)
    w.unchanged()
    w.audit(*[(tenants.a, "idempotency_key_conflict")] * 3)


@sec(29)
def test_a_refusal_reserves_nothing(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-29 (4) (NEG-12)."""
    own, goal, key = cast.own, cast.goal(), new_key()
    with watch(inspector, goal) as w:
        stale = own.send(goal, command_body("pause", 2), key)
    assert_one_error(stale, 409, "version_conflict")
    w.unchanged()
    w.audit((tenants.a, "version_conflict"))
    applied(own.send(goal, command_body("pause", 1), key), status="paused", version=2)


@sec(29)
def test_same_key_in_two_tenants(cast: Cast, inspector) -> None:
    """S02-SEC-29 (5) (NEG-55): two independent answers and events."""
    goal_a, goal_b, key = cast.goal(), cast.goal("b"), new_key()
    with watch(inspector, goal_a, goal_b) as w:
        a = applied(cast.own.send(goal_a, command_body("pause"), key), status="paused", version=2)
        b = applied(cast.own_b.send(goal_b, command_body("pause"), key), status="paused", version=2)
    assert (a["goal_id"], b["goal_id"]) == (goal_a, goal_b) and a["event_id"] != b["event_id"]
    assert (w.new_rows("goal_requests"), w.new_rows("domain_events"), w.new_rows("outbox_events")) == (2, 2, 2)
    assert Counter((r["tenant_id"], r["outcome"]) for r in w.new_audit()) == {
        (cast.p.tenant_a, "applied"): 1, (cast.p.tenant_b, "applied"): 1}


@sec(29)
def test_concurrent_identical_requests(cast: Cast, inspector) -> None:
    """S02-SEC-29 (6) (NEG-14): 20 at once: 20 equal 200s, one event, one audit record."""
    own, goal, key = cast.own, cast.goal(), new_key()
    with watch(inspector, goal) as w, ThreadPoolExecutor(20) as pool:
        got = list(pool.map(lambda _: own.send(goal, command_body("pause"), key), range(20)))
    assert Counter(r.status_code for r in got) == {200: 20}, [r.text[:200] for r in got if r.status_code != 200][:3]
    assert len({r.content for r in got}) == 1
    applied(got[0], status="paused", version=2)
    w.one_event(goal, 2)
    assert (w.new_rows("goal_requests"), [r["outcome"] for r in w.new_audit()]) == (1, ["applied"])
