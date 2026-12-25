"""S02-T4 integration tests: ``GET /v1/goals/{goal_id}/events`` against PostgreSQL (contract §7, §10)."""

from __future__ import annotations

import base64
import json
import threading
import uuid

import pytest
from pg_testkit import Api, command, err, same

from revenueos_contracts import encode_event_cursor

READERS = {"business_owner", "enterprise_supervisor", "security_compliance"}


@pytest.fixture
def tenant(api: Api) -> uuid.UUID:
    return api.db.tenant()


@pytest.fixture
def own(api: Api, tenant: uuid.UUID) -> str:
    return api.token(tenant)


@pytest.fixture
def goal(api: Api, own: str) -> uuid.UUID:
    """Three events: created, paused, cancelled."""
    g = api.create(own)
    for name, version in (("pause", 1), ("cancel", 2)):
        assert api.send(own, g, command(name, version)).status_code == 200
    return g


def test_page_order_projection_and_cursor(api: Api, tenant: uuid.UUID, own: str, goal: uuid.UUID) -> None:
    page = api.events(own, goal, "?limit=2")
    assert page.status_code == 200
    body = page.json()
    assert set(body) == {"goal_id", "events", "next_cursor", "has_more"} and body["has_more"] is True
    assert [(e["event_type"], e["aggregate_version"]) for e in body["events"]] == [
        ("goal.created", 1), ("goal.paused", 2)]
    assert body["events"][1]["data"] == {"from_status": "accepted", "to_status": "paused",
                                         "reason_code": "operator_request"}
    rest = api.events(own, goal, f"?limit=2&cursor={body['next_cursor']}").json()
    assert [e["event_type"] for e in rest["events"]] == ["goal.cancelled"] and rest["has_more"] is False
    empty = api.events(own, goal, f"?cursor={rest['next_cursor']}").json()
    assert empty["events"] == [] and empty["next_cursor"] == rest["next_cursor"] and empty["has_more"] is False
    # NEG-50: nothing internal in any item. NEG-49: no relay runs here, and the events are there.
    internal = (str(tenant), "it-principal-1", str(api.db.events(tenant)[0]["correlation_id"]), "req-", "trace")
    assert not any(x in page.text for x in internal)


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=-1", "limit=%2B5", "limit=05", "limit=1.0",
                                   "limit=", "limit=1&limit=2", "foo=1", "cursor=a&cursor=a"])
def test_neg43_bad_query(api: Api, own: str, goal: uuid.UUID, query: str) -> None:
    err(api.events(own, goal, f"?{query}"), 422, "validation_failed")


def test_neg44_neg45_neg46_every_bad_cursor_is_one_422(api: Api, own: str, goal: uuid.UUID) -> None:
    good = api.events(own, goal, "?limit=1").json()["next_cursor"]
    other_own, foreign = api.create(own), api.create(api.token(api.db.tenant()))
    upper = base64.urlsafe_b64encode(json.dumps({"g": str(goal).upper(), "p": 1, "v": 1}, separators=(",", ":"))
                                     .encode()).rstrip(b"=").decode()
    changed = good[:-1] + ("A" if good[-1] != "A" else "B")
    bad = [api.events(own, goal, f"?cursor={c}")
           for c in ("", "a" * 129, good + "%3D", "random-text", changed, upper, encode_event_cursor(goal, 4),
                     encode_event_cursor(goal, 999))]
    bad += [api.events(own, g, f"?cursor={good}") for g in (other_own, foreign, uuid.uuid4())]  # NEG-45
    for r in bad:
        data = err(r, 422, "validation_failed")
        assert [e["loc"] for e in data["details"]["errors"]] == [["query", "cursor"]]
        assert good not in r.text and "random-text" not in r.text
    same(*bad)
    # NEG-46: for a goal of another tenant a forged position is the 404 of an unknown goal
    unknown = uuid.uuid4()
    a = api.events(own, foreign, f"?cursor={encode_event_cursor(foreign, 999)}")
    b = api.events(own, unknown, f"?cursor={encode_event_cursor(unknown, 999)}")
    err(a, 404, "not_found")
    same(a, b)


def test_all_errors_are_listed(api: Api, own: str) -> None:
    data = err(api.events(own, "not-a-uuid", "?limit=0&cursor=%3D&foo=1"), 422, "validation_failed")
    assert sorted(e["loc"] for e in data["details"]["errors"]) == [
        ["path", "goal_id"], ["query", "*"], ["query", "cursor"], ["query", "limit"]]


def test_neg47_another_tenant(api: Api, own: str, goal: uuid.UUID) -> None:
    own_b = api.token(api.db.tenant())
    foreign, unknown = api.events(own_b, goal), api.events(own_b, uuid.uuid4())
    err(foreign, 404, "not_found")
    same(foreign, unknown, api.goal(own_b, goal))


@pytest.mark.parametrize("role", ["business_owner", "enterprise_supervisor", "security_compliance", "platform_sre",
                                  "agent", "external_customer", ""])
def test_neg53_roles(api: Api, tenant: uuid.UUID, goal: uuid.UUID, role: str) -> None:
    audits = len(api.db.audits(tenant))
    tok = api.token_with(tenant, [role] if role else [])
    r = api.events(tok, goal)
    if role in READERS:
        assert r.status_code == 200
    else:
        err(r, 403, "forbidden")
        same(r, api.events(tok, uuid.uuid4()), api.events(tok, "not-a-uuid", "?limit=0"))
    assert len(api.db.audits(tenant)) == audits  # reads are not audited


def test_neg54_a_cursor_holds_version_goal_and_position_only(api: Api, own: str) -> None:
    decoded = []
    for tok in (own, api.token(api.db.tenant())):
        g = api.create(tok)
        cursor = api.events(tok, g).json()["next_cursor"]
        content = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        assert content.pop("g") == str(g)
        decoded.append(content)
    assert decoded == [{"p": 1, "v": 1}] * 2


def test_neg48_reading_while_commands_commit(api: Api, tenant: uuid.UUID, own: str) -> None:
    """Pause and resume a fixture goal 60 times while a reader follows with ``limit=1``."""
    g = api.db.fixture_goal(tenant, "running", version=1)
    total = 60
    failures: list[str] = []

    def write() -> None:
        for version in range(1, total + 1):
            r = api.send(own, g, command("pause" if version % 2 else "resume", version))
            if r.status_code != 200:
                failures.append(r.text)
                return

    writer = threading.Thread(target=write)
    writer.start()
    seen: list[int] = []
    query = "?limit=1"
    while True:
        finished = not writer.is_alive()  # read before the page, so an empty last page is really the end
        page = api.events(own, g, query).json()
        seen += [e["aggregate_version"] for e in page["events"]]
        query = f"?limit=1&cursor={page['next_cursor']}"
        if finished and not page["events"]:
            break
    assert failures == [] and seen == list(range(2, total + 2))


def test_unknown_payload_field_is_dropped_and_counted(api: Api, tenant: uuid.UUID, own: str) -> None:
    """D-29 and M3: the event read is a consumer. The row is a fixture; no S02 producer can write it."""
    g, event_id = api.create(own), uuid.uuid4()
    payload = {"goal_id": str(g), "from_status": "accepted", "to_status": "paused", "reason_code": "operator_request",
               "note_code": "MARKER-X"}
    api.db.run(
        tenant,
        "INSERT INTO domain_events (id, tenant_id, event_type, event_version, aggregate_type, aggregate_id,"
        " aggregate_version, occurred_at, correlation_id, actor_type, actor_id, payload) VALUES (:id, :t,"
        " 'goal.paused', 1, 'goal', :g, 2, now(), :id, 'human', 'synthetic-fixture', CAST(:p AS jsonb))",
        id=event_id, t=tenant, g=g, p=json.dumps(payload),
    )
    seen = len(api.logs.lines)
    r = api.events(own, g)
    assert r.status_code == 200 and "note_code" not in r.text and "MARKER-X" not in r.text
    (metric,) = [json.loads(x) for x in api.logs.lines[seen:] if "event_payload_fields_dropped" in x]
    assert (metric["event_type"], metric["count"]) == ("goal.paused", 1) and "note_code" not in json.dumps(metric)
