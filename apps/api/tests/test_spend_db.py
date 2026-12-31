"""S04 against PostgreSQL: the closed window, the resume from ``paused_budget``, ``requested_roles`` and the new events.

Rows: S04-SPEND-03, -04, -06, S04-SEC-13(d), S04-SEC-15 (S04_SECURITY_TEST_LIST.md). The counters are set as the app role:
nobody else may. The month row is one for all tenants, and the first time zone that writes it holds the month, so the
owner empties that table before and after each test that sets a counter.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pg_testkit import APP_ENV, Api, command, err, goal_body, key, same, together
from sqlalchemy import exc, text

from revenueos_contracts import EventEnvelopeV1, window_reset_utc, window_start_utc
from revenueos_contracts.events import ActorType, envelope_row
from revenueos_persistence import create_app_engine, new_id, tenant_transaction
from revenueos_persistence.goal_writes import write_event

IST = "Asia/Kolkata"
DAY_CAP, MONTH_CAP, GOAL_CAP, CALL = 200_000, 2_500_000, 50_000, 410  # paise, as ruled


class Counters:
    def __init__(self, api: Api) -> None:
        self.engine = create_app_engine(os.environ[APP_ENV], application_name="api-tests-app")
        self.owner = api.db.engine

    def no_months(self) -> None:
        with self.owner.begin() as c:
            c.execute(text("TRUNCATE spend_months"))

    def now(self) -> datetime:
        with self.engine.connect() as c:
            now: datetime = c.execute(text("SELECT clock_timestamp()")).scalar_one()
        return now.astimezone(UTC)

    def away_from_midnight(self) -> None:
        """The tests work out a day or month and then act in it: near an end of the day in one of their zones, wait for the next day."""
        now = self.now()
        left = min((window_reset_utc(now, tz, "day") - now).total_seconds() for tz in (IST, "America/New_York"))
        if left < 30:
            time.sleep(left + 1)

    def day(self, tenant: uuid.UUID, used: int, *, start: datetime | None = None, tz: str = IST) -> None:
        w = {"t": tenant, "w": start or window_start_utc(self.now(), tz, "day"), "u": used}
        with tenant_transaction(self.engine, tenant) as c:
            c.execute(text("INSERT INTO spend_days (tenant_id, window_start) VALUES (:t, :w) ON CONFLICT DO NOTHING"), w)
            c.execute(text("UPDATE spend_days SET used_minor = :u WHERE tenant_id = :t AND window_start = :w"), w)

    def month(self, used: int, *, start: datetime | None = None, tz: str = IST) -> None:
        w = {"w": start or window_start_utc(self.now(), tz, "month"), "u": used}
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO spend_months (window_start) VALUES (:w) ON CONFLICT DO NOTHING"), w)
            c.execute(text("UPDATE spend_months SET used_minor = :u WHERE window_start = :w"), w)

    def rows(self, tenant: uuid.UUID) -> list[Any]:
        with tenant_transaction(self.engine, tenant) as c:
            return [tuple(r) for sql in ("SELECT * FROM spend_days ORDER BY 1, 2", "SELECT * FROM spend_months ORDER BY 1")
                    for r in c.execute(text(sql))]

    def run_of(self, tenant: uuid.UUID, goal: uuid.UUID, run_no: int, charged: int | None) -> None:
        """A run of 410 paise; settled with ``charged``, or open."""
        ids = {"t": tenant, "g": goal, "n": run_no, "d": window_start_utc(self.now(), IST, "day"),
               "m": window_start_utc(self.now(), IST, "month"), "h": "0" * 64}
        with tenant_transaction(self.engine, tenant) as c:
            c.execute(text(
                "INSERT INTO agent_runs (tenant_id, goal_id, phase, run_no, agent, agent_version, model_id, prompt_revision,"
                " release_hash, rights, estimate_minor, day_start, month_start) VALUES (:t, :g, 'plan', :n,"
                " 'revenue_director', 'director@1', 'mock-1', 'prompt@1', :h, ARRAY['goal.read'], 410, :d, :m)"), ids)
            if charged is None:
                return
            c.execute(text("INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by)"
                           " VALUES (:t, :g, 'plan', :n, 'settlement')"), ids)
            c.execute(text("INSERT INTO usage_settlements (tenant_id, goal_id, phase, run_no, outcome, reserved_minor,"
                           " charged_minor) VALUES (:t, :g, 'plan', :n, :o, 410, :c)"),
                      ids | {"c": charged, "o": "overrun" if charged > CALL else "measured"})


@pytest.fixture
def counters(api: Api) -> Iterator[Counters]:
    c = Counters(api)
    c.away_from_midnight()
    c.no_months()
    try:
        yield c
    finally:
        c.no_months()
        c.engine.dispose()


@pytest.fixture
def tenant(api: Api) -> uuid.UUID:
    return api.db.tenant()


@pytest.fixture
def own(api: Api, tenant: uuid.UUID) -> str:
    return api.token(tenant)


def new(api: Api, tok: str, k: str | None = None, **kw: Any) -> Any:
    return api.post("/v1/goals", tok, goal_body(), k or key(), **kw)


def closed(api: Api, counters: Counters, tok: str, period: str, tz: str = IST, *, both: bool = False) -> dict[str, Any]:
    """429 with exactly the seconds, rounded up, to the end of the window; the clock is the database's.

    ``both``: the caller has closed the day and the month. On the last day of a month they end at the same instant, and then the
    answer names the day.
    """
    before = counters.now()
    r = new(api, tok)
    after = counters.now()
    data = err(r, 429, "spend_cap_reached")
    same_end = window_reset_utc(before, tz, "day") == window_reset_utc(before, tz, "month")
    most, least = ((window_reset_utc(before, tz, period) - t).total_seconds() for t in (before, after))
    assert re.fullmatch(r"[1-9][0-9]*", r.headers["retry-after"])
    assert least <= int(r.headers["retry-after"]) < most + 1
    record = api.logs.of_request(data["request_id"])
    assert (record["reason"], record["limit_kind"]) == (
        "spend_cap_reached", "tenant_day" if period == "day" or both and same_end else "global_month")
    return data


# -- S04-SPEND-03: new goals while a window is closed ------------------------------------------------------
@pytest.mark.parametrize("left", [409, 1, 0, -5_000])
@pytest.mark.parametrize("period", ["day", "month"])
def test_less_than_one_call_left_refuses_a_new_goal(api: Api, counters: Counters, tenant: uuid.UUID, own: str,
                                                    period: str, left: int) -> None:
    if period == "day":
        counters.day(tenant, DAY_CAP - left)
    else:
        counters.month(MONTH_CAP - left)
    rows = counters.rows(tenant)
    closed(api, counters, own, period)
    everything = api.db.everything(tenant)
    assert not any(everything.values()) and api.db.audits(tenant) == []  # no goal, event, delivery or key
    assert counters.rows(tenant) == rows


def test_exactly_one_call_left_accepts_and_books_nothing(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    counters.day(tenant, DAY_CAP - CALL)
    counters.month(MONTH_CAP - CALL)
    rows = counters.rows(tenant)
    assert new(api, own).status_code == 202
    assert counters.rows(tenant) == rows


def test_both_closed_gives_the_later_end_and_the_same_answer(api: Api, counters: Counters, tenant: uuid.UUID,
                                                             own: str) -> None:
    counters.day(tenant, DAY_CAP)
    day = new(api, own)
    counters.month(MONTH_CAP)
    data = closed(api, counters, own, "month", both=True)
    assert {**day.json(), "request_id": ""} == {**data, "request_id": ""}
    assert "tenant" not in day.text and "month" not in json.dumps(data)


def test_another_tenants_day_closes_nothing_here(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    counters.day(api.db.tenant(), DAY_CAP)
    assert new(api, own).status_code == 202
    counters.month(MONTH_CAP)  # but the month is for all
    closed(api, counters, own, "month")
    closed(api, counters, api.token(api.db.tenant()), "month")


def test_order_403_then_429_then_422_and_409_and_replay(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    k = key()
    first = new(api, own, k)
    assert first.status_code == 202
    counters.day(tenant, DAY_CAP)
    before = api.db.everything(tenant)
    err(new(api, api.token(tenant, "security_compliance"), k), 403, "forbidden")
    invalid = {**goal_body(), "goal_type": "nothing"}
    for r in (new(api, own, k), new(api, own, raw=b"{"), new(api, own, "bad key"), api.post("/v1/goals", own, invalid, k),
              api.post("/v1/goals", own, invalid, key())):
        err(r, 429, "spend_cap_reached")
    api.db.set_status(tenant, "suspended")
    err(new(api, own), 403, "forbidden")
    api.db.set_status(tenant, "active")
    assert api.db.everything(tenant) == before
    counters.day(tenant, 0)
    err(new(api, own, raw=b"{"), 422, "validation_failed")
    err(api.post("/v1/goals", own, invalid, k), 409, "idempotency_key_conflict")


def test_a_replay_gets_429_and_later_its_stored_answer(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    k, body = key(), goal_body()
    first = api.post("/v1/goals", own, body, k)
    counters.day(tenant, DAY_CAP)
    err(api.post("/v1/goals", own, body, k), 429, "spend_cap_reached")
    counters.day(tenant, DAY_CAP - CALL)
    again = api.post("/v1/goals", own, body, k)
    assert (first.status_code, again.status_code) == (202, 202) and first.content == again.content


def test_a_closed_window_stops_only_new_goals(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    counters.day(tenant, DAY_CAP)
    counters.month(MONTH_CAP)
    assert api.goal(own, g).status_code == 200 and api.events(own, g).status_code == 200
    for n, name in enumerate(("pause", "resume", "cancel"), 1):  # this resume is from ``paused``
        assert api.send(own, g, command(name, n)).status_code == 200


@pytest.mark.parametrize("table", ["spend_days", "spend_months"])
def test_counters_that_cannot_be_read_are_503(api: Api, counters: Counters, tenant: uuid.UUID, own: str, table: str) -> None:
    budget = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=GOAL_CAP)
    before = api.db.everything(tenant)
    with api.db.engine.begin() as c:
        c.execute(text(f"REVOKE SELECT ON {table} FROM revenueos_app"))
    try:
        data = err(new(api, own), 503, "dependency_unavailable")
        assert api.logs.of_request(data["request_id"])["reason"] == "spend_check_failed"
        err(api.send(own, budget, command("resume", 5)), 503, "dependency_unavailable")
        assert api.db.everything(tenant) == before
        assert api.send(own, budget, command("cancel", 5)).json()["status"] == "cancelled"
    finally:
        with api.db.engine.begin() as c:
            c.execute(text(f"GRANT SELECT ON {table} TO revenueos_app"))
    assert new(api, own).status_code == 202


def test_the_check_does_not_wait_for_a_reservation(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    counters.day(tenant, 0)
    counters.month(0)
    with tenant_transaction(counters.engine, tenant) as c:
        c.execute(text("SELECT 1 FROM spend_days FOR UPDATE"))
        c.execute(text("SELECT 1 FROM spend_months FOR UPDATE"))
        start = datetime.now(UTC)
        assert new(api, own).status_code == 202
        assert datetime.now(UTC) - start < timedelta(seconds=3)


# -- S04-SPEND-06: the windows ------------------------------------------------------------------------------
def test_only_the_window_of_now_counts(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    now = counters.now()
    day, month = window_start_utc(now, IST, "day"), window_start_utc(now, IST, "month")
    for start in (day - timedelta(days=1), window_reset_utc(now, IST, "day")):
        counters.day(tenant, DAY_CAP, start=start)
    for start in (window_start_utc(month - timedelta(days=1), IST, "month"), window_reset_utc(now, IST, "month")):
        counters.month(MONTH_CAP, start=start)
    assert new(api, own).status_code == 202
    counters.day(tenant, DAY_CAP, start=day)
    closed(api, counters, own, "day")
    counters.month(MONTH_CAP, start=month)
    closed(api, counters, own, "month", both=True)


def test_the_configured_zone_is_used(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    """Everything here is counted in New York, and so the API that is set to New York can say what is left."""
    other = "America/New_York"
    today = window_start_utc(counters.now(), other, "day")
    counters.day(tenant, DAY_CAP, start=window_start_utc(today - timedelta(hours=1), other, "day"))  # yesterday there
    budget = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=GOAL_CAP)
    with api.another(REVENUEOS_SPEND_WINDOW_TZ=other) as second:
        assert new(second, own).status_code == 202
        counters.day(tenant, DAY_CAP, start=today)
        closed(second, counters, own, "day", other)
        err(second.send(own, budget, command("resume", 5)), 409, "invalid_transition")
        refused(api, tenant, "budget_not_available")
        counters.day(tenant, DAY_CAP - CALL, start=today)
        assert new(second, own).status_code == 202
        assert second.send(own, budget, command("resume", 5)).status_code == 200


@pytest.mark.parametrize("used", [0, 10_000_000])
@pytest.mark.parametrize("zone", ["UTC", "America/New_York"])
@pytest.mark.parametrize("period", ["day", "month"])
def test_a_window_held_by_another_zone_is_503(api: Api, counters: Counters, tenant: uuid.UUID, own: str, period: str,
                                              zone: str, used: int) -> None:
    """SR-146 (b). A process with another zone counts this day or month. What it has used is not known here, whether its
    row says nothing or too much: no goal, no resume, nothing booked. It is not a 429, because no cap is known to be reached."""
    k, body = key(), goal_body()
    assert api.post("/v1/goals", own, body, k).status_code == 202
    budget = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=GOAL_CAP)
    here = counters.now().astimezone(ZoneInfo(IST))  # the same date, begun at another instant
    start = datetime(here.year, here.month, here.day if period == "day" else 1, tzinfo=ZoneInfo(zone)).astimezone(UTC)
    if period == "day":
        counters.day(tenant, used, start=start)
    else:
        counters.month(used, start=start)
    rows, before = counters.rows(tenant), api.db.everything(tenant)

    for r in (new(api, own), api.post("/v1/goals", own, body, k), new(api, own, raw=b"{")):  # new, replay, not JSON
        data = err(r, 503, "dependency_unavailable")
        assert r.headers["retry-after"] == "2"
        record = api.logs.of_request(data["request_id"])
        assert (record["reason"], record["exc_type"]) == ("spend_check_failed", "SpendWindowConflictError")
        assert "limit_kind" not in record and zone not in json.dumps(record)
    r = api.send(own, budget, command("resume", 5))
    data = err(r, 503, "dependency_unavailable")
    assert api.logs.of_request(data["request_id"])["reason"] == "spend_check_failed"
    err(new(api, api.token(tenant, "security_compliance")), 403, "forbidden")  # still first
    assert api.db.everything(tenant) == before and counters.rows(tenant) == rows and api.db.audits(tenant) == []

    assert api.send(own, budget, command("cancel", 5)).json()["status"] == "cancelled"
    neighbour = new(api, api.token(api.db.tenant()))  # a day belongs to one tenant, the month to all
    assert neighbour.status_code == (202 if period == "day" else 503), neighbour.text


# -- S04-SPEND-04: leaving paused_budget -----------------------------------------------------------------
def refused(api: Api, tenant: uuid.UUID, reason: str) -> dict[str, Any]:
    row = api.db.audits(tenant)[-1]
    assert (row["outcome"], row["refusal_reason"], row["event_id"]) == ("refused", reason, None)
    return row


@pytest.mark.parametrize("stored", ["planning", "running"])
def test_the_owner_resumes_to_the_stored_state(api: Api, tenant: uuid.UUID, own: str, stored: str) -> None:
    g, k = api.db.fixture_goal(tenant, "paused_budget", interrupted=stored, limit=CALL), key()
    r = api.send(own, g, command("resume", 5), k)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["row_version"]) == (stored, 6)
    goal = api.db.goal(tenant, g)
    assert (goal["status"], goal["row_version"], goal["interrupted_status"]) == (stored, 6, None)
    (event,) = api.db.events(tenant)
    assert event["event_type"] == "goal.resumed" and (event["actor_type"], event["actor_id"]) == ("human", "it-principal-1")
    assert event["payload"] == {"goal_id": str(g), "from_status": "paused_budget", "to_status": stored,
                                "reason_code": "operator_request"}
    (audit,) = api.db.audits(tenant)
    assert (audit["outcome"], audit["from_status"], audit["to_status"], audit["actor_id"], audit["event_id"]) == (
        "applied", "paused_budget", stored, "it-principal-1", event["id"])
    assert audit["actor_roles"] == ["business_owner"]
    (item,) = api.events(own, g).json()["events"]
    assert item["data"] == {"from_status": "paused_budget", "to_status": stored, "reason_code": "operator_request"}
    assert api.send(own, g, command("resume", 5), k).content == r.content and len(api.db.audits(tenant)) == 1


@pytest.mark.parametrize("which", ["goal", "ruled goal cap", "day", "month"])
def test_410_left_in_every_limit_or_no_resume(api: Api, counters: Counters, tenant: uuid.UUID, own: str, which: str) -> None:
    limit = {"goal": 1_000 + CALL, "ruled goal cap": 10_000_000}.get(which, GOAL_CAP)
    g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=limit)
    used = (GOAL_CAP if which == "ruled goal cap" else limit) - CALL

    def leave(one_less: int) -> None:
        if which == "day":
            counters.day(tenant, DAY_CAP - CALL + one_less)
        elif which == "month":
            counters.month(MONTH_CAP - CALL + one_less)

    if which in ("day", "month"):
        leave(1)
    else:  # a settled run counts with its cost, an open one with its estimate
        counters.run_of(tenant, g, 1, used - CALL + 1)
        counters.run_of(tenant, g, 2, None)
    before = api.db.everything(tenant)
    r = api.send(own, g, command("resume", 5))
    assert err(r, 409, "invalid_transition")["message"] == "The goal cannot make this change from its current state."
    refused(api, tenant, "budget_not_available")
    assert api.db.everything(tenant) == before
    if which in ("day", "month"):
        leave(0)
    else:  # the goal's cap is for its whole life: one paisa less was needed
        g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=limit)
        counters.run_of(tenant, g, 1, used - CALL)
        counters.run_of(tenant, g, 2, None)
    assert api.send(own, g, command("resume", 5)).status_code == 200


@pytest.mark.parametrize(("roles", "reason"), [
    (["enterprise_supervisor"], "step_up_unavailable"),
    (["business_owner", "enterprise_supervisor"], "step_up_unavailable"),
    (["security_compliance"], "command_not_permitted"),
    (["platform_sre"], "capability_missing"),
    (["agent"], "agent_not_permitted"),
    ([], "capability_missing"),
])
def test_nobody_else_resumes(api: Api, tenant: uuid.UUID, roles: list[str], reason: str) -> None:
    g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=GOAL_CAP)
    before = api.db.everything(tenant)
    err(api.send(api.token_with(tenant, roles), g, command("resume", 5)), 403, "forbidden")
    refused(api, tenant, reason)
    assert api.db.everything(tenant) == before


def test_an_agent_with_a_human_role_and_another_tenants_owner(api: Api, tenant: uuid.UUID) -> None:
    g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=GOAL_CAP)
    before = api.db.everything(tenant)
    err(api.send(api.token_with(tenant, ["agent", "business_owner"]), g, command("resume", 5)), 401, "unauthenticated")
    stranger = api.token(api.db.tenant())
    foreign, unknown = (api.send(stranger, x, command("resume", 5)) for x in (g, uuid.uuid4()))
    err(foreign, 404, "not_found")
    same(foreign, unknown)
    assert api.db.everything(tenant) == before


def test_seven_days_come_before_the_budget(api: Api, tenant: uuid.UUID, own: str) -> None:
    for limit in (1, GOAL_CAP):
        g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", entered="7 days", limit=limit)
        err(api.send(own, g, command("resume", 5)), 409, "invalid_transition")
        refused(api, tenant, "auto_cancel_due")
        assert api.send(own, g, command("cancel", 5)).status_code == 200


def test_cancel_and_nothing_else_works_without_budget(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    counters.day(tenant, DAY_CAP)
    counters.month(MONTH_CAP)
    g = api.db.fixture_goal(tenant, "paused_budget", interrupted="planning")
    err(api.send(own, g, command("pause", 5)), 409, "invalid_transition")
    err(api.send(own, g, command("resume", 5)), 409, "invalid_transition")
    r = api.send(api.token(tenant, "security_compliance"), g, {**command("cancel", 5), "reason_code": "safety_stop"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text


def test_two_owners_resume_at_once(api: Api, tenant: uuid.UUID) -> None:
    for n in range(1, 11):
        g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=GOAL_CAP)
        toks = [api.token(tenant, sub=f"it-principal-{i}") for i in range(8)]
        answers = together([lambda t=t, g=g: api.send(t, g, command("resume", 5)) for t in toks])
        assert sorted(r.status_code for r in answers) == [200] + [409] * 7, [r.text for r in answers]
        assert {r.json()["code"] for r in answers if r.status_code == 409} == {"version_conflict"}
        assert len(api.db.events(tenant)) == n


def test_a_resume_waits_for_the_goal_and_decides_on_what_it_finds(api: Api, tenant: uuid.UUID, own: str) -> None:
    """Somebody holds the goal: the automatic cancel, say. The answer for this goal would be "no budget"; it must not be
    given on a state that is about to change."""
    g = api.db.fixture_goal(tenant, "paused_budget", interrupted="running", limit=1)
    before = api.db.everything(tenant)
    with api.another(REVENUEOS_DB_LOCK_TIMEOUT_MS="300") as impatient, tenant_transaction(api.db.engine, tenant) as c:
        c.execute(text("SELECT 1 FROM goals WHERE id = :g FOR UPDATE"), {"g": g})
        data = err(impatient.send(own, g, command("resume", 5)), 503, "dependency_unavailable")
        assert api.logs.of_request(data["request_id"])["reason"] == "lock_timeout"
    assert api.db.everything(tenant) == before


# -- S04-SEC-13(d), S04-SEC-15: requested_roles -----------------------------------------------------------
@pytest.mark.parametrize(("roles", "stored"), [
    (["business_owner"], ["business_owner"]),
    (["enterprise_supervisor"], ["enterprise_supervisor"]),
    (["security_compliance", "enterprise_supervisor", "business_owner"],
     ["business_owner", "enterprise_supervisor", "security_compliance"]),
    (["superadmin", "business_owner", "Agent"], ["business_owner"]),  # unknown names grant nothing and are not kept
])
def test_the_known_roles_are_kept_with_the_goal(api: Api, tenant: uuid.UUID, roles: list[str], stored: list[str]) -> None:
    g = api.create(api.token_with(tenant, roles))
    (row,) = api.db.run(tenant, "SELECT requested_roles, requested_by FROM goals WHERE id = :g", g=g)
    assert (row["requested_roles"], row["requested_by"]) == (stored, "it-principal-1")


def test_nothing_changes_the_roles_later(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    k, body = key(), goal_body()
    g = uuid.UUID(api.post("/v1/goals", own, body, k).json()["goal_id"])
    more = api.token(tenant, "business_owner", "security_compliance")
    assert api.post("/v1/goals", more, body, k).json()["goal_id"] == str(g)  # a replay with other roles
    for n, name in enumerate(("pause", "resume"), 1):
        assert api.send(more, g, command(name, n)).status_code == 200
    kept = "SELECT requested_roles FROM goals WHERE id = :g"
    assert api.db.run(tenant, kept, g=g) == [{"requested_roles": ["business_owner"]}]
    with pytest.raises(exc.ProgrammingError) as info, tenant_transaction(counters.engine, tenant) as c:
        c.execute(text("UPDATE goals SET requested_roles = ARRAY['security_compliance'] WHERE id = :g"), {"g": g})
    assert info.value.orig.sqlstate == "42501"  # type: ignore[union-attr]
    for r in (api.goal(own, g), api.events(own, g)):
        assert "role" not in r.text


# -- the new events in the list (S04 §12) -----------------------------------------------------------------
NEW_EVENTS = [
    ("goal.plan_accepted", "planning", "running", "plan_accepted"),
    ("goal.budget_paused", "running", "paused_budget", "budget_not_available"),
    ("goal.budget_paused", "planning", "paused_budget", "cost_overrun"),
    ("goal.blocked", "running", "blocked", "task_not_done"),
    ("goal.blocked", "planning", "blocked", "clarification_needed"),
    ("goal.budget_expired", "paused_budget", "cancelled", "budget_pause_expired"),
]


def test_new_events_are_listed_without_private_content(api: Api, counters: Counters, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own, "PRIVATE-7731")
    created = api.db.events(tenant)[0]
    for version, (name, before, after, reason) in enumerate(NEW_EVENTS, 2):
        envelope = EventEnvelopeV1(
            event_id=new_id(), event_type=name, event_version=1, tenant_id=tenant, aggregate_type="goal", aggregate_id=g,
            aggregate_version=version, occurred_at_utc=counters.now(), correlation_id=created["correlation_id"],
            causation_id=created["id"], actor_type=ActorType.SYSTEM, actor_id="goal-workflow", trace_id="trace-7731",
            payload={"goal_id": str(g), "from_status": before, "to_status": after, "reason_code": reason},
        )
        with tenant_transaction(counters.engine, tenant) as c:
            write_event(c, envelope_row(envelope))
    page = api.events(own, g)
    assert page.status_code == 200, page.text
    items = page.json()["events"][1:]
    assert [(e["event_type"], *e["data"].values()) for e in items] == NEW_EVENTS
    for e in items:
        assert set(e) == {"event_id", "event_type", "event_version", "aggregate_version", "occurred_at_utc", "actor_type",
                          "data"} and set(e["data"]) == {"from_status", "to_status", "reason_code"}
        assert e["actor_type"] == "system"
    private = ("PRIVATE-7731", "trace-7731", "goal-workflow", str(tenant), str(created["correlation_id"]), "it-principal-1")
    assert not any(p in page.text for p in private)
    same(page, api.events(api.token(tenant, "security_compliance"), g))
