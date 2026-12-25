"""S02-SEC-36 ... S02-SEC-39: tenant isolation of the command route and the event read (A-01, D-19, D-31). GATE.

End to end over HTTP. Row 38 is the part without the relay PROCESS here; that part, and row 39 with a stopped relay, are in
``tests/failure_injection/test_s02_relay_delivery.py``.
"""

from __future__ import annotations

import base64
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_testlib import Api

from ._assertions import SAME_BODY
from ._s02 import Cast, Commands, applied, command_body, goal_events, watch
from .test_rls import _api_backends, sec08_single_api_instance  # noqa: F401 - fixture

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV)]
ITEM_MEMBERS = {"event_id", "event_type", "event_version", "aggregate_version", "occurred_at_utc", "actor_type", "data"}


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def page(who: Commands, goal: str, **params) -> dict:
    r = who.events(goal, params or None)
    assert r.status_code == 200, r.text[:300]
    data = r.json()
    assert set(data) == {"goal_id", "events", "next_cursor", "has_more"} and data["goal_id"] == goal
    return data


def foreign_events(data: dict, inspector, goal: str) -> list[str]:
    """The event ids of a page that the ledger does not hold for this goal, in page order. Type and version cannot show a
    leak: the first event of every goal is ``goal.created`` at version 1."""
    own = {str(row[0]) for row in inspector.query("SELECT id FROM domain_events WHERE aggregate_id = %s", (uuid.UUID(goal),))}
    return [e["event_id"] for e in data["events"] if e["event_id"] not in own]


def encode(content: dict) -> str:
    """QA's own cursor writer (RFC 8785 form of a flat object), independent of the contract package."""
    raw = json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def decode(cursor: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))


@sec(36)
@pytest.mark.parametrize("command", ["pause", "resume", "cancel"])
def test_cross_tenant_command_is_an_unknown_goal(cast: Cast, inspector, command) -> None:
    """S02-SEC-36 (A-01, NEG-27)."""
    goal, who = cast.goal(), cast.own_b
    with watch(inspector, goal) as w:
        foreign, unknown = who.send(goal, command_body(command)), who.send(uuid.uuid4(), command_body(command))
        stale = who.send(goal, command_body(command, 7))
    for r in (foreign, unknown, stale):
        assert_one_error(r, 404, "not_found")
        SAME_BODY(r, unknown)
        assert goal not in r.text
    SAME_BODY(unknown, Api(who.base_url, who.token).get_goal(str(uuid.uuid4())))
    w.unchanged()
    for record in w.audit(*[(cast.p.tenant_b, "goal_not_found")] * 3):
        assert (record["from_status"], record["row_version"], record["alert"]) == (None, None, None)


@sec(37)
def test_event_read_does_not_cross_tenants(cast: Cast, inspector) -> None:
    """S02-SEC-37 (NEG-46, NEG-47): a foreign goal is an unknown goal, with no cursor and with a forged one."""
    goal, who = cast.goal(), cast.own_b
    applied(cast.own.send(goal, command_body("pause")), status="paused", version=2)
    unknown = str(uuid.uuid4())
    with watch(inspector, goal) as w:
        plain = [who.events(goal), who.events(unknown)]
        forged = [who.events(g, {"cursor": encode({"g": g, "p": 999, "v": 1})}) for g in (goal, unknown)]
        own = cast.own.events(goal, {"cursor": encode({"g": goal, "p": 999, "v": 1})})
    for r in (*plain, *forged):
        assert_one_error(r, 404, "not_found")
        SAME_BODY(r, plain[1])
    assert_one_error(own, 422, "validation_failed")
    w.unchanged()
    w.no_audit()


@sec(37)
def test_cursor_is_bound_to_its_goal(cast: Cast) -> None:
    """S02-SEC-37 (D-19, D-31, NEG-45, NEG-54): one 422 for a goal of the same tenant, of another one, and unknown."""
    g1, g2, g_b = cast.goal(), cast.goal(), cast.goal("b")
    cursor, cursor_b = page(cast.own, g1)["next_cursor"], page(cast.own_b, g_b)["next_cursor"]
    got = [cast.own.events(g, {"cursor": cursor}) for g in (g2, g_b, str(uuid.uuid4()))]
    for r in got:
        assert_one_error(r, 422, "validation_failed")
        SAME_BODY(r, got[0])
        assert cursor not in r.text and g1 not in r.text
    assert decode(cursor) == {"g": g1, "p": 1, "v": 1}
    assert decode(cursor_b) == {"g": g_b, "p": 1, "v": 1}
    assert cursor == encode({"g": g1, "p": 1, "v": 1})


@sec(37)
def test_event_items_show_no_identity(cast: Cast, inspector) -> None:
    """S02-SEC-37 (NEG-50): exact members, and none of the envelope's identifiers anywhere in the page."""
    goal, own = cast.goal(), cast.own
    applied(own.send(goal, command_body("pause")), status="paused", version=2)
    applied(own.send(goal, command_body("cancel", 2)), status="cancelled", version=3)
    r = own.events(goal)
    data = r.json()
    assert [(e["event_type"], e["aggregate_version"]) for e in data["events"]] == [
        ("goal.created", 1), ("goal.paused", 2), ("goal.cancelled", 3)]
    assert all(set(e) == ITEM_MEMBERS for e in data["events"])
    assert foreign_events(data, inspector, goal) == []
    assert [set(e["data"]) for e in data["events"]] == [{"status"}, *[{"from_status", "to_status", "reason_code"}] * 2]
    columns = "tenant_id::text, actor_id::text, correlation_id::text, trace_id::text"
    private = {v for row in inspector.query(f"SELECT {columns} FROM domain_events WHERE aggregate_id = %s", (uuid.UUID(goal),))
               for v in row if v}
    assert len(private) >= 4
    assert [v for v in private if v in r.text] == []


@sec(37)
def test_the_leak_check_notices_a_foreign_event(cast: Cast, inspector) -> None:
    """S02_SECURITY_REVIEW section 21.2: a broken event read answers 500 by itself, so no response ever showed that the
    check would see a leak. Here the check gets real pages with a foreign event put in: of another goal, and of another
    tenant; added, and swapped for the goal's own event of the same type and version."""
    goal, sibling, other = cast.goal(), cast.goal(), cast.goal("b")
    data = page(cast.own, goal)
    assert len(data["events"]) == 1 and foreign_events(data, inspector, goal) == []  # control: the page as it was
    for source, stranger in ((page(cast.own, sibling), sibling), (page(cast.own_b, other), other)):
        foreign = source["events"][0]
        assert foreign_events(source, inspector, stranger) == []
        assert [(e["event_type"], e["aggregate_version"]) for e in (foreign, data["events"][0])] == [("goal.created", 1)] * 2
        for events in ([*data["events"], foreign], [foreign, *data["events"]], [foreign]):
            assert foreign_events(data | {"events": events}, inspector, goal) == [foreign["event_id"]]


@sec(38)
@pytest.mark.S01_SEC_08
def test_interleaved_commands_and_event_reads(env, cast: Cast, inspector, tenants, sec08_single_api_instance) -> None:  # noqa: F811
    """S02-SEC-38 without the relay process (A-07, A-01): one pooled connection, two tenants, 20 rounds, then
    a concurrent mix."""
    if os.environ.get("REVENUEOS_DB_POOL_SIZE") != "1":
        pytest.fail("S02-SEC-38 precondition: the API must run with REVENUEOS_DB_POOL_SIZE=1")
    a, b, backends = cast.own, cast.own_b, []
    for _ in range(20):
        g_a, g_b = cast.goal(), cast.goal("b")
        applied(a.send(g_a, command_body("pause")), status="paused", version=2)
        assert_one_error(b.events(g_a), 404, "not_found")
        assert_one_error(b.send(g_a, command_body("cancel", 2)), 404, "not_found")
        applied(b.send(g_b, command_body("cancel")), status="cancelled", version=2)
        assert_one_error(a.send(g_b, command_body("pause", 2)), 404, "not_found")
        assert_one_error(a.events(g_b), 404, "not_found")
        seen_a, seen_b = page(a, g_a), page(b, g_b)
        assert [e["event_type"] for e in seen_a["events"]] == ["goal.created", "goal.paused"]
        assert [e["event_type"] for e in seen_b["events"]] == ["goal.created", "goal.cancelled"]
        assert foreign_events(seen_a, inspector, g_a) == foreign_events(seen_b, inspector, g_b) == []
        backends.append(_api_backends(inspector))
    assert set(backends) == {1}, f"API backends per round: {backends}"

    goals = [(a, cast.goal(), b) for _ in range(10)] + [(b, cast.goal("b"), a) for _ in range(10)]

    def one(entry) -> list[int]:
        owner, goal, stranger = entry
        out = [stranger.send(goal, command_body("cancel")).status_code]
        r = owner.send(goal, command_body("pause"))
        applied(r, status="paused", version=2)
        assert r.json()["goal_id"] == goal
        out.append(stranger.events(goal).status_code)
        assert [e["aggregate_version"] for e in page(owner, goal)["events"]] == [1, 2]
        return out

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(one, goals)) == [[404, 404]] * 20
    for owner, goal, _ in goals:
        tenant = tenants.a if owner is a else tenants.b
        assert {e[1] for e in goal_events(inspector, goal)} == {tenant}


@sec(39)
@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=101", "limit=-1", "limit=%2B5", "limit=05", "limit=1.0", "limit=", "limit=5&limit=5", "limit=5&limit=6",
     "limit=%205", "limit=٣", "foo=sec-value", "limit=5&foo=sec-value", "cursor=", "cursor=" + "A" * 129, "cursor=sec-random-text",
     "cursor=%00", "Limit=5"],
)
def test_bad_event_queries(cast: Cast, query) -> None:
    """S02-SEC-39 (NEG-43, NEG-44): 422 and the value is not repeated."""
    r = cast.own.raw("GET", f"/v1/goals/{cast.goal()}/events?{query}")
    assert_one_error(r, 422, "validation_failed")
    assert not any(v in r.text for v in ("sec-value", "sec-random-text", "A" * 20, "foo")), r.text[:300]


@sec(39)
def test_changed_cursors(cast: Cast) -> None:
    """S02-SEC-39 (NEG-44): every single changed character, padding, and non-canonical spellings of the same content."""
    goal = cast.goal()
    good = page(cast.own, goal)["next_cursor"]
    assert page(cast.own, goal, cursor=good)["events"] == []  # control
    bad = [good + "=", good[:-1], good + "A", encode({"g": goal.upper(), "p": 1, "v": 1}), encode({"g": goal, "p": 1, "v": 2}),
           encode({"g": goal, "p": -1, "v": 1}), encode({"g": goal, "p": True, "v": 1}), encode({"g": goal, "p": 1}),
           encode({"g": goal, "p": 1, "v": 1, "x": 1}), encode({"g": goal, "p": "1", "v": 1}), encode({"g": goal, "p": 2, "v": 1}),
           base64.urlsafe_b64encode(json.dumps({"g": goal, "p": 1, "v": 1}).encode()).rstrip(b"=").decode()]
    bad += [good[:i] + ("A" if good[i] != "A" else "B") + good[i + 1:] for i in range(0, len(good), 5)]
    first = None
    for cursor in bad:
        if "p" in (content := _try_decode(cursor)) and content == {"g": goal, "p": 0, "v": 1}:
            continue  # a changed character that spells position 0 is a valid cursor of the own goal
        r = cast.own.events(goal, {"cursor": cursor})
        assert_one_error(r, 422, "validation_failed")
        first = first or r
        SAME_BODY(r, first)
        assert cursor not in r.text


def _try_decode(cursor: str) -> dict:
    try:
        out = decode(cursor)
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


@sec(39)
def test_paging_while_commands_commit(cast: Cast) -> None:
    """S02-SEC-39 (NEG-42, NEG-48): ``limit=1`` to the end while a pause and a cancel commit in between."""
    own, goal, cursor, seen = cast.own, cast.goal(), None, []
    steps = {1: ("pause", 1), 3: ("cancel", 2)}
    for turn in range(8):
        data = page(own, goal, limit="1", **({"cursor": cursor} if cursor else {}))
        assert len(data["events"]) <= 1 and data["next_cursor"]
        seen += [e["aggregate_version"] for e in data["events"]]
        if not data["events"]:
            assert data["has_more"] is False and (cursor is None or data["next_cursor"] == cursor)
        cursor = data["next_cursor"]
        if turn in steps:
            command, version = steps[turn]
            assert own.send(goal, command_body(command, version)).status_code == 200
    assert seen == [1, 2, 3]
    full = page(own, goal)
    assert [e["aggregate_version"] for e in full["events"]] == seen and full["has_more"] is False
    assert page(own, goal, limit="2")["has_more"] is True


@sec(39)
def test_event_read_is_open_to_reading_roles_only(cast: Cast) -> None:
    """NEG-53 (contract section 3): the same roles that may read a goal."""
    goal = cast.goal()
    for role in ("business_owner", "enterprise_supervisor", "security_compliance", "platform_sre", "agent"):
        who = cast.as_roles(role, sub="sec-s02-reader")
        read, events = Api(who.base_url, who.token).get_goal(goal), who.events(goal)
        assert events.status_code == read.status_code, f"{role}: events {events.status_code}, goal {read.status_code}"
        if events.status_code != 200:
            assert_one_error(events, 403, "forbidden")
    assert cast.as_roles("business_owner").events(goal).status_code == 200
    assert cast.as_roles("agent").events(goal).status_code == 403
