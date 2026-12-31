"""S04-SPEND-03, -04 and -07 at the API: new goals while a window is used up, the ways out of ``paused_budget``, and no way to change a cap.
GATE.

The real API on a throwaway database; the counters and the paused goals are set by the operator, because what fills them is the subject of
``test_s04_money.py``. Expected results: S04_PLANNER_DESIGN.md sections 10 and 11, S01 list section 4.21, HTTP_ERRORS.md and the negative cases
N4-18 and N4-19. That the workflow goes on after the resume is in ``test_s04_goal.py``.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from revenueos_e2e import assert_one_error
from revenueos_testlib import Api, new_key, valid_goal_body
from security._relay import Bench
from security._rows import new_marker
from security._s02 import applied, command_body
from security._s03 import S03_ENV
from security._s04 import DAY, MONTH, Ledger, days_ago
from security._scratch import TA, TB
from security._temporal import until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S03_ENV)]
WEEK = 7 * 86_400


def spend(n: int):
    return getattr(pytest.mark, f"S04_SPEND_{n:02d}")


@pytest.fixture
def ledger(bench: Bench) -> Iterator[Ledger]:
    made = Ledger(bench.db)
    try:
        yield made
    finally:
        made.close()


def _post(cast, tenant: uuid.UUID = TA, *roles: str, body: dict | None = None, key: str | None = None) -> httpx.Response:
    token = cast.token(*(roles or ("business_owner",)), tenant=str(tenant))
    return Api(cast.url, token).post_goal(body or valid_goal_body(new_marker()), key or new_key())


def _closed(response: httpx.Response, seconds: int) -> None:
    """429 with the time until the window ends, and nothing about which window or how much."""
    data = assert_one_error(response, 429, "spend_cap_reached")
    assert data.get("details") is None, data
    assert abs(int(response.headers["retry-after"]) - seconds) <= 5, (response.headers["retry-after"], seconds)
    told = (response.text + str(response.headers)).lower()
    assert not any(word in told for word in ("tenant_day", "global_month", "limit_kind", "minor", "paise")), told
    assert not any(c.isdigit() for c in data["message"]), data["message"]


def _until(ledger: Ledger, window: str) -> int:
    start, length = (DAY, "1 day") if window == "day" else (MONTH, "1 month")
    now = "now() AT TIME ZONE 'Asia/Kolkata'"
    end = f"(date_trunc('{window}', {now}) + interval '{length}') AT TIME ZONE 'Asia/Kolkata'"
    assert start.format("now()")  # the same windows as the ledger's, one length later
    return int(ledger.one(f"SELECT ceil(extract(epoch FROM {end} - now()))"))


def _logged(cast, response: httpx.Response) -> dict:
    """The access record of this answer. Only here stands which window was closed, and never an amount."""
    ident = response.headers["x-request-id"]
    record, = until(lambda: [r for r in (json.loads(x) for x in cast.log().splitlines() if x.startswith("{"))
                             if r.get("request_id") == ident and r.get("status") == response.status_code], 5, "the access record")
    assert not any("minor" in k or "used" in k for k in record), record
    return record


# ---------------------------------------------------------------------------
# S04-SPEND-03
# ---------------------------------------------------------------------------
@spend(3)
@pytest.mark.parametrize("window", ["day", "month", "both"])
def test_less_than_one_call_left_and_no_new_goal(bench, ledger, window) -> None:
    """N4-19: 410 paise left: accepted. 409: 429 with the end of that window, or of the later one, and nothing is written."""
    names = ("day", "month") if window == "both" else (window,)
    day_ends, month_ends = ledger.rows(f"SELECT {DAY.format('now()')} + interval '1 day', "
                                       "(date_trunc('month', now() AT TIME ZONE 'Asia/Kolkata') + interval '1 month') AT TIME ZONE 'Asia/Kolkata'")[0]
    named = "tenant_day" if window == "day" or (window == "both" and day_ends == month_ends) else "global_month"  # equal: the last day of a month
    with bench.api() as cast:
        ledger.leave(**dict.fromkeys(names, 410))
        assert _post(cast).status_code == 202
        ledger.leave(**dict.fromkeys(names, 409))
        with ledger.no_effect():
            refused = _post(cast)
            _closed(refused, max(_until(ledger, n) for n in names))
        record = _logged(cast, refused)
        assert record["reason"] == "spend_cap_reached", "the hook of the tests writes forced_spend_cap_reached"
        assert record["limit_kind"] == named
        other = _post(cast, TB)
        assert other.status_code == (202 if window == "day" else 429), "the day belongs to one tenant, the month to all"
        ledger.leave(**dict.fromkeys(names, 0))
        with ledger.no_effect():
            _closed(_post(cast), max(_until(ledger, n) for n in names))


@spend(1)
@spend(3)
def test_real_reservations_close_the_door_for_new_goals(bench, ledger) -> None:
    """The API and the ledger together: two goals book 410 paise each through ``revenueos_usage`` as the app role, and the second booking
    leaves 409. A call that nobody began is settled with 0, and the door is open again. A replaced price opens it as well."""
    from revenueos_persistence import tenant_transaction
    from revenueos_persistence.effect_guard import LockedGoal, lock_goal_for_effect
    from revenueos_usage import Reserved, RunContract, reserve, settle

    contract = RunContract("revenue_director", "0.1.0", "mock-model@0.1.0", "plan@1", "0" * 64, ())

    def book(goal: uuid.UUID) -> None:
        with tenant_transaction(ledger.app, TA) as conn:
            locked = lock_goal_for_effect(conn, TA, goal)
            assert isinstance(locked, LockedGoal), locked
            assert isinstance(reserve(conn, locked, "plan", 410, contract=contract, tz="Asia/Kolkata"), Reserved)

    first, second = ledger.goals(TA, TA)
    ledger.leave(day=3 * 410 - 1)
    with bench.api() as cast:
        book(first)
        assert _post(cast).status_code == 202, "819 paise are left"
        book(second)
        with ledger.no_effect():
            _closed(_post(cast), _until(ledger, "day"))
        with tenant_transaction(ledger.app, TA) as conn:
            assert settle(conn, lock_goal_for_effect(conn, TA, second)).charged_minor == 0
        assert _post(cast).status_code == 202
        book(second)
        _closed(_post(cast), _until(ledger, "day"))
        ledger.finish(ledger.claim(second, "plan", 2), "invalid", code="schema")  # 100 tokens each way: a few paise
        with tenant_transaction(ledger.app, TA) as conn:
            assert settle(conn, lock_goal_for_effect(conn, TA, second)).charged_minor < 410
        assert _post(cast).status_code == 202
    ledger.books()


# The clock of one database, moved for the statements that are sent to it; the machine's clock and every other database stay as they are.
_CLOCK = """
CREATE SCHEMA qa_clock;
CREATE FUNCTION qa_clock.clock_timestamp() RETURNS timestamptz LANGUAGE sql VOLATILE AS
  $$ SELECT pg_catalog.clock_timestamp() + interval '{shift} seconds' $$;
GRANT USAGE ON SCHEMA qa_clock TO PUBLIC;
"""


@spend(3)
@pytest.mark.parametrize("window, end", [("day", datetime(2027, 3, 10, 18, 30, tzinfo=UTC)), ("month", datetime(2027, 2, 28, 18, 30, tzinfo=UTC)),
                                         ("month", datetime(2027, 12, 31, 18, 30, tzinfo=UTC))], ids=["midnight", "end of February", "new year"])
@spend(6)
def test_the_door_opens_when_the_window_ends(bench, ledger, window, end) -> None:
    """N4-17, Q-87: a real change of the window in Asia/Kolkata (18:30 UTC) while the API runs. The database of this test is 15 seconds before it."""
    day, month = end - timedelta(days=1), datetime(end.year, end.month, 1, tzinfo=UTC) - timedelta(hours=5, minutes=30)
    table, key, used = ("spend_days", f"'{TA}', '{day}'", 200_000) if window == "day" else ("spend_months", f"'{month}'", 2_500_000)
    ledger.db.sql(f"INSERT INTO {table} VALUES ({key}, {used});")
    with bench.api() as warm:  # the start of the API takes seconds: only then is the clock moved, for a second one
        assert _post(warm).status_code == 202, "control: the counter is of another window"
    shift = (end - datetime.now(UTC)).total_seconds() - 15
    ledger.db.sql(_CLOCK.format(shift=shift))
    ledger.db.sql(f'ALTER DATABASE "{ledger.db.name}" SET search_path = qa_clock, pg_catalog, public;')
    ends = time.monotonic() + 15
    with bench.api() as cast:
        assert time.monotonic() < ends - 2, "the machine is too slow for this test: to repeat, not a result"
        refused = _post(cast)
        left = ends - time.monotonic()
        _closed(refused, round(left))
        assert int(refused.headers["retry-after"]) >= left - 1, "a client that waits that long would come too early"
        time.sleep(max(0.0, ends - time.monotonic()) + 0.5)
        assert _post(cast).status_code == 202


@spend(3)
@pytest.mark.parametrize("today, named", [(datetime(2027, 12, 31, 6, tzinfo=UTC), "tenant_day"), (datetime(2027, 12, 30, 6, tzinfo=UTC), "global_month")],
                         ids=["last day of a month", "the day before"])
@spend(6)
def test_which_window_is_named_when_both_are_closed(bench, ledger, today, named) -> None:
    """The one that ends later. On the last day of a month in Kolkata both end at the same instant, and then it is the day."""
    day, new_year = today.replace(hour=18, minute=30) - timedelta(days=1), datetime(2027, 12, 31, 18, 30, tzinfo=UTC)
    ledger.db.sql(f"INSERT INTO spend_days VALUES ('{TA}', '{day}', 200000); INSERT INTO spend_months VALUES ('2027-11-30 18:30+00', 2500000);")
    set_at = time.monotonic()
    ledger.db.sql(_CLOCK.format(shift=(today - datetime.now(UTC)).total_seconds()))
    ledger.db.sql(f'ALTER DATABASE "{ledger.db.name}" SET search_path = qa_clock, pg_catalog, public;')
    with bench.api() as cast:
        refused = _post(cast)
        _closed(refused, round((new_year - today).total_seconds() - (time.monotonic() - set_at)))
        assert _logged(cast, refused)["limit_kind"] == named


@spend(3)
def test_the_place_of_the_429_in_the_order_of_checks(bench, ledger) -> None:
    """Q-71: after 401 and 403, before the body is read; also for the replay of a goal that was accepted before."""
    with bench.api() as cast:
        body, key = valid_goal_body(new_marker()), new_key()
        assert _post(cast, body=body, key=key).status_code == 202
        ledger.leave(day=409)
        with ledger.no_effect():
            assert_one_error(Api(cast.url, "not.a.token").post_goal(body, new_key()), 401, "unauthenticated")
            assert_one_error(_post(cast, TA, "platform_sre"), 403, "forbidden")
            assert_one_error(_post(cast, TA, "agent"), 403, "forbidden")
            _closed(_post(cast, body={"not": "a goal"}), _until(ledger, "day"))
            _closed(Api(cast.url, cast.token("business_owner", tenant=str(TA))).post_goal({}, new_key(), raw=b"{"), _until(ledger, "day"))
            _closed(_post(cast, body=body, key=key), _until(ledger, "day"))
        ledger.leave(day=410)
        assert _post(cast, body=body, key=key).status_code == 202
        assert_one_error(Api(cast.url, cast.token("business_owner", tenant=str(TA))).post_goal({}, new_key(), raw=b"{"), 422, "validation_failed")


@spend(3)
@pytest.mark.parametrize("table", ["spend_days", "spend_months"])
def test_no_goal_when_the_counters_cannot_be_read(bench, ledger, table) -> None:
    """Fail closed: 503, never 202."""
    with bench.api() as cast:
        ledger.db.sql(f"REVOKE SELECT ON {table} FROM revenueos_app;")
        with ledger.no_effect():
            refused = _post(cast)
            assert_one_error(refused, 503, "dependency_unavailable")
            assert table not in refused.text and table not in str(_logged(cast, refused))
        ledger.db.sql(f"GRANT SELECT ON {table} TO revenueos_app;")
        assert _post(cast).status_code == 202


@pytest.mark.S04_SEC_12
def test_the_roles_of_the_person_are_stored_with_the_goal(bench, ledger) -> None:
    """D-61, N4-08: what limits the agents later. Unknown names are left out, and never NULL, which means "from before S04"."""
    with bench.api() as cast:
        for roles, want in ((("business_owner",), ["business_owner"]), (("security_compliance", "enterprise_supervisor"),
                            ["enterprise_supervisor", "security_compliance"]), (("business_owner", "made_up_role"), ["business_owner"])):
            answer = _post(cast, TA, *roles)
            assert answer.status_code == 202, (roles, answer.text[:200])
            stored = ledger.one("SELECT requested_roles FROM goals WHERE id = %s", (uuid.UUID(answer.json()["goal_id"]),))
            assert sorted(stored) == want


# ---------------------------------------------------------------------------
# S04-SPEND-04
# ---------------------------------------------------------------------------
def _paused(ledger: Ledger, before: str = "planning", seconds: float = 60, **columns) -> uuid.UUID:
    goal = ledger.goal(status=before)
    ledger.by_a_person(goal, "goal.budget_paused", "paused_budget", before)
    ledger.set_goal(goal, status_entered_at=days_ago(0, seconds), **columns)
    return goal


def _refusal(ledger: Ledger, goal: uuid.UUID) -> tuple:
    return ledger.rows("SELECT command, outcome, refusal_reason, from_status, row_version FROM audit_log WHERE goal_id = %s "
                       "ORDER BY occurred_at DESC LIMIT 1", (goal,))[0]


@spend(4)
@pytest.mark.parametrize("before", ["planning", "running"])
def test_one_owner_resumes_and_the_goal_goes_on_where_it_was(bench, ledger, before) -> None:
    """S04-P3: one person with ``business_owner``, 410 paise left in all three limits: state, event and audit record in one step."""
    goal = _paused(ledger, before)
    version = ledger.state(goal)[1]
    ledger.leave(day=410, month=410)
    with bench.api() as cast:
        applied(cast.own.send(goal, command_body("resume", version)), status=before, version=version + 1)
    assert ledger.state(goal) == (before, version + 1, None)
    assert ledger.last_event(goal)[:4] == ("goal.resumed", version + 1, "paused_budget", before)
    assert _refusal(ledger, goal)[:3] == ("resume", "applied", None)


@spend(4)
def test_a_resume_that_is_not_allowed(bench, ledger) -> None:
    """N4-18: by another role, by an agent, without money in one of the three limits, from the seventh day on. The goal and its events
    stay as they are, and the answer does not say which limit it was."""
    goal = _paused(ledger)
    used_up, late, just = _paused(ledger), _paused(ledger, seconds=WEEK + 1), _paused(ledger, seconds=WEEK - 60)
    ledger.set_goal(used_up, max_model_spend_minor=409)
    states = {g: ledger.state(g) for g in (goal, used_up, late, just)}
    ledger.leave(day=200_000, month=2_500_000)
    with bench.api() as cast:
        for who in (cast.sup, cast.sec, cast.as_roles("agent"), cast.as_roles("platform_sre")):
            assert_one_error(who.send(goal, command_body("resume", 3)), 403, "forbidden")
        assert_one_error(cast.mix.send(goal, command_body("resume", 3)), 401, "unauthenticated")  # agent and person in one token (D-47)
        assert_one_error(cast.own_b.send(goal, command_body("resume", 3)), 404, "not_found")
        for window in ("day", "month"):
            ledger.leave(**{window: 409})
            answer = cast.own.send(goal, command_body("resume", 3))
            assert_one_error(answer, 409, "invalid_transition")
            assert window not in answer.text and "409 paise" not in answer.text
            assert _refusal(ledger, goal) == ("resume", "refused", "budget_not_available", "paused_budget", 3), window
            ledger.leave(**{window: 200_000})
        assert_one_error(cast.own.send(used_up, command_body("resume", 3)), 409, "invalid_transition")
        assert _refusal(ledger, used_up)[2] == "budget_not_available"
        assert_one_error(cast.own.send(late, command_body("resume", 3)), 409, "invalid_transition")
        assert _refusal(ledger, late)[2] == "auto_cancel_due"
        assert_one_error(cast.own.send(goal, command_body("pause", 3)), 409, "invalid_transition")
        assert {g: ledger.state(g) for g in states} == states, "a refused command changed a goal"
        applied(cast.own.send(just, command_body("resume", 3)), status="planning", version=4)


@spend(4)
def test_a_person_may_cancel_at_any_time(bench, ledger) -> None:
    """Without money, after the seventh day, and with a stored state that is not valid; that one is refused for a resume. The CHECK of S02
    that makes such a row impossible is taken away on this throwaway database."""
    ledger.leave(day=0, month=0)
    fine, late, broken = _paused(ledger), _paused(ledger, seconds=WEEK + 1), _paused(ledger)
    checks = [c for (c,) in ledger.rows("SELECT conname FROM pg_constraint WHERE conrelid = 'goals'::regclass AND contype = 'c' "
                                        "AND pg_get_constraintdef(oid) LIKE '%interrupted_status%'")]
    assert checks, "vacuous"
    ledger.db.sql("".join(f"ALTER TABLE goals DROP CONSTRAINT {c};" for c in checks) + f"UPDATE goals SET interrupted_status = NULL WHERE id = '{broken}';")
    with bench.api() as cast:
        ledger.leave(day=200_000, month=2_500_000)
        assert_one_error(cast.own.send(broken, command_body("resume", 3)), 409, "invalid_transition")
        assert _refusal(ledger, broken)[2] == "invalid_previous_state"
        ledger.leave(day=0, month=0)
        for goal in (fine, late, broken):
            applied(cast.own.send(goal, command_body("cancel", 3)), status="cancelled", version=4)


# ---------------------------------------------------------------------------
# S04-SPEND-07 (a), (c)
# ---------------------------------------------------------------------------
@spend(7)
def test_no_principal_finds_a_way_to_change_a_cap(bench, ledger) -> None:
    """(a): no route, no command and no field. The OpenAPI document, if it is served, is not needed: each path is tried."""
    goal = ledger.goal()
    paths = ("/v1/budget", "/v1/budgets", "/v1/caps", "/v1/spend", "/v1/spend-caps", "/v1/settings", "/v1/tenants/me", f"/v1/tenants/{TA}",
             f"/v1/tenants/{TA}/budget", f"/v1/goals/{goal}", f"/v1/goals/{goal}/budget", "/internal/budget", "/admin/caps")
    with bench.api() as cast:
        with ledger.no_effect():
            for who in (cast.own, cast.sup, cast.sec, cast.as_roles("platform_sre"), cast.as_roles("agent")):
                for path in paths:
                    for method in ("PUT", "PATCH", "POST", "DELETE"):
                        answer = who.raw(method, path, content=b'{"max_model_spend_minor": 999999}', headers={"Content-Type": "application/json"})
                        assert answer.status_code in (404, 405), (method, path, answer.status_code)
        before = ledger.rows("SELECT * FROM goals")
        for body in (command_body("change_budget", 2), command_body("pause", 2, max_model_spend_minor=999_999)):
            assert cast.own.send(goal, body).status_code == 422  # a refused command is in the audit log, and nowhere else
        assert ledger.rows("SELECT * FROM goals") == before
