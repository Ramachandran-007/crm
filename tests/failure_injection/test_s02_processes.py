"""S02-SEC-12 (e), -13, -19, -20, -31, -32 (corrupt rows, wrong clock), -53, -55 for ``revenueos-relay`` and ``revenueos-purge`` as processes, and the S01 rows
-SEC-10 and -SEC-19 widened to them (S02_SECURITY_TEST_LIST section 5).

Startup rules and exit codes: S02_DB_RELAY_DESIGN section 10.1 and 10.2 (N-17, N-37, N-48, N-49, N-52 to N-55). A refusal is
one line on stderr without a value; settings are refused with exit 2, safety checks with exit 3 (N-54).
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from revenueos_testlib import Api, new_key, report_blocked, valid_goal_body
from security._proc import RUN_ENV, process_sockets
from security._relay import APP_DSN_ENV, KILLED, RELAY_ENV, Bench, Run
from security._s02 import PINNED_CONSTRAINTS, PURGE_DSN_ENV, RELAY_DSN_ENV, Commands, applied, command_body
from security._scratch import TA
from security.test_outbound_disabled import Sink, _is_loopback

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*RELAY_ENV, *RUN_ENV)]
OWNER_DSN_ENV, INSPECTOR_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL", "REVENUEOS_INSPECTOR_DATABASE_URL"


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def _one_event(bench: Bench) -> str:
    with bench.api() as cast:
        return bench.event_of(cast.goal("a"))


def _untouched(bench: Bench, event: str) -> None:
    e = bench.queue()[event]
    assert (e.published, e.attempts, e.claimed, bench.inbox()) == (False, 0, False, Counter()), vars(e)


# ---------------------------------------------------------------------------
# Refused before any connection
# ---------------------------------------------------------------------------
@pytest.fixture
def sink():
    s = Sink()
    yield s
    s.close()


class Unconnected:
    """Every string points at a listener that counts connections, so "before connecting" is measured."""

    def __init__(self, bench: Bench, sink: Sink) -> None:
        self.bench, self.sink = bench, sink
        self.dsn = {role: self._at_sink(dsn) for role, dsn in bench.dsn.items()}
        for role, user in (("owner", "revenueos_owner"), ("inspector", "revenueos_qa_inspector"),
                           ("superuser", "revenueos_local_" + "superuser")):
            self.dsn[role] = self.dsn["app"].replace("revenueos_app:", f"{user}:")

    def _at_sink(self, dsn: str) -> str:
        u = urlsplit(dsn)
        return urlunsplit((u.scheme, f"{u.username}:{u.password}@127.0.0.1:{self.sink.port}", u.path, "", ""))

    def refused(self, command: str, line: str, rc: int, **extra) -> None:
        extra = {k: self.dsn.get(v, v) for k, v in extra.items()}
        if command == "relay":
            run = self.bench.relay(**{RELAY_DSN_ENV: self.dsn["relay"], APP_DSN_ENV: self.dsn["app"], **extra})
        else:
            run = self.bench.purge(**{PURGE_DSN_ENV: self.dsn["purge"], **extra})
        run.refused(line, rc)
        assert self.sink.count == 0, "a connection was opened before the refusal"


@pytest.fixture
def unconnected(bench: Bench, sink: Sink) -> Unconnected:
    return Unconnected(bench, sink)


@sec(19)
@sec(20)
def test_only_the_ruled_strings(unconnected: Unconnected) -> None:
    """S02-SEC-19, -20 (D-27, N-52): any other database string in the environment, also empty and also under an unknown
    name, refuses. A missing own string is never replaced by another one."""
    other = "profile_safety_refused:other_role_url"
    for name, role in ((OWNER_DSN_ENV, "owner"), (INSPECTOR_DSN_ENV, "inspector"), (PURGE_DSN_ENV, "purge"),
                       ("REVENUEOS_WORKER_DATABASE_URL", "relay")):
        for value in (role, ""):
            unconnected.refused("relay", other, 3, **{name: value})
    for name, role in ((OWNER_DSN_ENV, "owner"), (INSPECTOR_DSN_ENV, "inspector"), (RELAY_DSN_ENV, "relay"), (APP_DSN_ENV, "app"),
                       ("REVENUEOS_WORKER_DATABASE_URL", "purge")):
        for value in (role, ""):
            unconnected.refused("purge", other, 3, **{name: value})
    for name in (RELAY_DSN_ENV, APP_DSN_ENV):
        unconnected.refused("relay", f"startup_refused:config:{name}", 2, **{name: None})
    unconnected.refused("purge", f"startup_refused:config:{PURGE_DSN_ENV}", 2, **{PURGE_DSN_ENV: None})


@sec(19)
def test_each_string_names_its_own_role(unconnected: Unconnected) -> None:
    """S02-SEC-19 (N-17, N-53): another role in a process's own variable."""
    refusal = "profile_safety_refused:db_role"
    for role in ("app", "purge", "owner", "inspector", "superuser"):
        unconnected.refused("relay", refusal, 3, **{RELAY_DSN_ENV: role})
    for role in ("relay", "purge", "owner", "inspector", "superuser"):
        unconnected.refused("relay", refusal, 3, **{APP_DSN_ENV: role})
    for role in ("relay", "app", "owner", "inspector", "superuser"):
        unconnected.refused("purge", refusal, 3, **{PURGE_DSN_ENV: role})


@sec(19)
def test_settings_that_break_a_rule(unconnected: Unconnected) -> None:
    """S02-SEC-19 (N-37, N-54; design 3.1): each just outside its bound. The value is not repeated."""
    for name, extra in (
        ("REVENUEOS_RELAY_LEASE_S", {"REVENUEOS_RELAY_LEASE_S": 59}),  # 5 x 1 x 10 s + 10 s = 60 s
        ("REVENUEOS_RELAY_LEASE_S", {"REVENUEOS_RELAY_LEASE_S": 301}),
        ("REVENUEOS_RELAY_LEASE_S", {"REVENUEOS_RELAY_BATCH": 6}),
        ("REVENUEOS_RELAY_BATCH", {"REVENUEOS_RELAY_BATCH": 30, "REVENUEOS_RELAY_LEASE_S": 300}),  # SR-94: at most 29
        ("REVENUEOS_RELAY_PER_TENANT", {"REVENUEOS_RELAY_PER_TENANT": 6}),
        ("REVENUEOS_RELAY_MAX_ATTEMPTS", {"REVENUEOS_RELAY_MAX_ATTEMPTS": 0}),
        ("REVENUEOS_RELAY_MAX_ATTEMPTS", {"REVENUEOS_RELAY_MAX_ATTEMPTS": 101}),
        ("REVENUEOS_RELAY_BACKOFF_CAP_S", {"REVENUEOS_RELAY_BACKOFF_CAP_S": 301}),
        ("REVENUEOS_HELD_EVENT_LIMIT_SECONDS", {"REVENUEOS_HELD_EVENT_LIMIT_SECONDS": 2879}),  # 8 x (60 + 300) s
        ("REVENUEOS_HELD_EVENT_LIMIT_SECONDS", {"REVENUEOS_HELD_EVENT_LIMIT_SECONDS": 3601}),
        ("REVENUEOS_HELD_EVENT_LIMIT_SECONDS", {"REVENUEOS_RELAY_MAX_ATTEMPTS": 11}),
    ):
        unconnected.refused("relay", f"startup_refused:config:{name}", 2, **extra)


@sec(19)
def test_profiles_and_test_variables(unconnected: Unconnected) -> None:
    """S02-SEC-19 (SR-83, D-12, N-54): the relay is local only; a test variable refuses outside ``test``."""
    for command in ("relay", "purge"):
        for profile in ("ci", "Test", " test"):
            unconnected.refused(command, "profile_safety_refused:unknown_profile", 3, REVENUEOS_ENV=profile)
        for name, value in (("REVENUEOS_FAULT_INJECT", "relay_kill_after_ack" if command == "relay" else "purge_kill"),
                            ("REVENUEOS_FAULT_EVENT_ID", str(TA)), ("REVENUEOS_RELAY_TEST_LEASE_MS", "50")):
            unconnected.refused(command, "profile_safety_refused:fault_inject", 3, REVENUEOS_ENV="local", **{name: value})
        unconnected.refused(command, "profile_safety_refused:fault_inject", 3, REVENUEOS_FAULT_INJECT="no_such_point")
    for profile in (None, "", "staging", "pilot", "production"):
        unconnected.refused("relay", "profile_safety_refused:non_local_profile", 3, REVENUEOS_ENV=profile)


@sec(19)
@pytest.mark.parametrize("subscribed", ["()", "c.SUBSCRIBED * 2"], ids=["none", "two"])
def test_exactly_one_consumer(bench: Bench, subscribed: str) -> None:
    """S02-SEC-19 (N-48; design 2.9). The consumer list is code, so a copy of the command changes it before it starts."""
    try:
        import revenueos_workers.cli  # noqa: F401
    except ImportError:
        report_blocked("revenueos_workers is not installed in the test environment")
    event = _one_event(bench)
    bench.changed_relay(f"c.SUBSCRIBED = {subscribed}").refused("profile_safety_refused:consumers")
    _untouched(bench, event)
    assert bench.changed_relay("").rc == 0  # control: the same program with the reviewed list


# ---------------------------------------------------------------------------
# Refused by the connected checks
# ---------------------------------------------------------------------------
_FK, _CHECK = "outbox_events_receipt_fk", "outbox_events_published_needs_receipt"


def _constraint(name: str, valid: bool = True) -> str:
    return f"ALTER TABLE outbox_events ADD CONSTRAINT {name} {PINNED_CONSTRAINTS[name]}{'' if valid else ' NOT VALID'};"


def _drop(name: str) -> str:
    return f"ALTER TABLE outbox_events DROP CONSTRAINT {name};"


# (id, give, take)
_FOR_EACH_ROLE = [
    ("bypassrls", "ALTER ROLE {r} BYPASSRLS;", "ALTER ROLE {r} NOBYPASSRLS;"),
    ("membership", "CREATE ROLE qa_group NOLOGIN; GRANT qa_group TO {r};", "DROP ROLE qa_group;"),
    ("owns-a-table", "CREATE TABLE qa_owned (); ALTER TABLE qa_owned OWNER TO {r};", "DROP TABLE qa_owned;"),
]
_RELAY_FAULTS = [
    *[(f"relay-{i}", g.format(r="revenueos_relay"), t.format(r="revenueos_relay")) for i, g, t in _FOR_EACH_ROLE],
    ("relay-reads-payload", "GRANT SELECT (payload) ON outbox_events TO revenueos_relay;",
     "REVOKE SELECT (payload) ON outbox_events FROM revenueos_relay;"),
    ("app-updates-audit", "GRANT UPDATE ON audit_log TO revenueos_app;", "REVOKE UPDATE ON audit_log FROM revenueos_app;"),
    ("receipt-key-missing", _drop(_FK), _constraint(_FK)),
    ("receipt-check-missing", _drop(_CHECK), _constraint(_CHECK)),
    ("receipt-key-not-validated", _drop(_FK) + _constraint(_FK, valid=False), f"ALTER TABLE outbox_events VALIDATE CONSTRAINT {_FK};"),
    ("receipt-check-not-validated", _drop(_CHECK) + _constraint(_CHECK, valid=False),
     f"ALTER TABLE outbox_events VALIDATE CONSTRAINT {_CHECK};"),
]
_POLICY = "CREATE POLICY {n} ON goal_requests AS {k} FOR DELETE TO revenueos_purge USING ({c});"
_PURGE_FAULTS = [
    *[(f"purge-{i}", g.format(r="revenueos_purge"), t.format(r="revenueos_purge")) for i, g, t in _FOR_EACH_ROLE],
    ("purge-reads-keys", "GRANT SELECT ON goal_requests TO revenueos_purge;", "REVOKE SELECT ON goal_requests FROM revenueos_purge;"),
]
for _name, _kind in (("goal_requests_purge", "PERMISSIVE"), ("goal_requests_purge_limit", "RESTRICTIVE")):
    _back = f"DROP POLICY IF EXISTS {_name} ON goal_requests;" + _POLICY.format(n=_name, k=_kind, c="expires_at <= now()")
    _PURGE_FAULTS += [
        (f"{_name}-missing", f"DROP POLICY {_name} ON goal_requests;", _back),
        (f"{_name}-altered", f"ALTER POLICY {_name} ON goal_requests USING (true);", _back),
    ]


@contextmanager
def _fault(bench: Bench, give: str, take: str):
    bench.db.sql(give)
    try:
        yield
    finally:
        bench.db.sql(take)


@sec(19)
@pytest.mark.parametrize("give, take", [pytest.param(g, t, id=i) for i, g, t in _RELAY_FAULTS])
def test_relay_refuses_an_unsound_role_or_schema(bench: Bench, give: str, take: str) -> None:
    """S02-SEC-19 (SR-84; N-17, N-49, N-53): refused with the fault and nothing claimed; without it the same start works."""
    event = _one_event(bench)
    with _fault(bench, give, take):
        bench.relay().refused("profile_safety_refused:db_role")
        _untouched(bench, event)
    assert bench.relay().rc == 0
    bench.delivered_exactly_once()


@sec(12)
@sec(19)
@pytest.mark.parametrize("give, take", [pytest.param(g, t, id=i) for i, g, t in _PURGE_FAULTS])
def test_purge_refuses_an_unsound_role_or_policy(bench: Bench, give: str, take: str) -> None:
    """S02-SEC-19 and S02-SEC-12 (e) (SR-77): with an expired and a live key present, nothing is deleted."""
    with bench.api() as cast:
        cast.goal("a")
        cast.goal("b")
    bench.db.sql(f"UPDATE goal_requests SET created_at = now() - interval '8 days', expires_at = now() - interval '1 day' "
                 f"WHERE tenant_id = '{TA}';")
    with _fault(bench, give, take):
        bench.purge().refused("profile_safety_refused:db_role")
        assert bench.db.one("SELECT count(*) FROM goal_requests") == "2"
    run = bench.purge()
    assert (run.rc, [r["count"] for r in run.of("purge")]) == (0, [1])


@sec(19)
def test_two_databases_are_refused(bench: Bench, relay_cluster, relay_template) -> None:
    """S02-SEC-19 (N-55): the app string leads to another database of the same server."""
    event = _one_event(bench)
    other = Bench(relay_cluster, relay_template)
    bench.relay(**{APP_DSN_ENV: other.dsn["app"]}).refused("profile_safety_refused:different_database")
    _untouched(bench, event)


_LOGINS = """
CREATE SCHEMA qa;
CREATE TABLE qa.logins (who text, app text, tcp boolean);
CREATE FUNCTION qa.note_login() RETURNS event_trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN INSERT INTO qa.logins VALUES (session_user, current_setting('application_name'), inet_client_addr() IS NOT NULL); END $$;
CREATE EVENT TRIGGER qa_note_login ON login EXECUTE FUNCTION qa.note_login();
"""


@pytest.mark.S01_SEC_10
@pytest.mark.S01_SEC_19
def test_every_session_of_both_processes(bench: Bench) -> None:
    """S01-SEC-10 and -19 widened (A-06, A-13; design 10.1): the server itself notes every login (PostgreSQL 17 login
    trigger). Each process connects only as its own roles, and the superuser only as the operator, over the socket."""
    _one_event(bench)
    bench.db.sql(_LOGINS)
    assert bench.relay().rc == 0 and bench.purge().rc == 0
    bench.delivered_exactly_once()
    seen = {tuple(r) for r in bench.db.sql("SELECT DISTINCT who, app, tcp FROM qa.logins")}
    assert seen == {
        ("revenueos_relay", "revenueos-relay", "t"), ("revenueos_app", "revenueos-relay-dispatcher", "t"),
        ("revenueos_purge", "revenueos-purge", "t"), ("revenueos_local_" + "superuser", "psql", "f"),
    }, seen


# ---------------------------------------------------------------------------
# S02-SEC-13: purge and live keys
# ---------------------------------------------------------------------------
@sec(13)
def test_purge_never_breaks_a_live_key(bench: Bench) -> None:
    """S02-SEC-13 (D-01, D-23, D-37; contract 1.3 rule 5): both kinds of key, expired and live."""
    with bench.api() as cast:
        api = Api(cast.url, cast.own.token)
        old, live = ((valid_goal_body(f"qa-purge-{i}"), new_key()) for i in range(2))
        goals = [api.post_goal(*request).json()["goal_id"] for request in (old, live)]
        sent = [(g, command_body("pause", 1), new_key()) for g in goals]
        first = [applied(cast.own.send(*c), status="paused", version=2) for c in sent]
        bench.db.sql("UPDATE goal_requests SET created_at = now() - interval '8 days', expires_at = now() - interval '1 day' "
                     f"WHERE goal_id = '{goals[0]}';")
        assert bench.db.one("SELECT count(*) FROM goal_requests WHERE expires_at <= now()") == "2", "one key of each kind"
        run = bench.purge()
        assert run.rc == 0 and [r["count"] for r in run.of("purge")] == [2]
        assert not any("_id" in k for r in run.records for k in r) and not any(g in run.stdout for g in goals)
        # live keys replay
        again = api.post_goal(*live)
        assert (again.status_code, again.json()["goal_id"]) == (202, goals[1])
        assert applied(cast.own.send(*sent[1]), status="paused", version=2) == first[1]
        assert bench.db.one("SELECT count(*) FROM goals") == "2"
        # expired keys are new requests
        r = cast.own.send(*sent[0])
        assert (r.status_code, r.json()["code"]) == (409, "version_conflict"), r.text[:300]
        r = api.post_goal(*old)
        assert r.status_code == 202 and r.json()["goal_id"] not in goals
    assert bench.db.one("SELECT count(*) FROM goals") == "3"
    assert [e.version for e in bench.queue().values() if e.goal == goals[0]] == [1, 2]


# ---------------------------------------------------------------------------
# S02-SEC-53: the database's clock
# ---------------------------------------------------------------------------
_CLOCK = """
import datetime, time
import psycopg, sqlalchemy  # first: their tables of types must know the real datetime
_shift = {shift}
_time, _time_ns, _datetime = time.time, time.time_ns, datetime.datetime
time.time = lambda: _time() + _shift
time.time_ns = lambda: _time_ns() + int(_shift) * 10**9
class _AnyDatetime(type(_datetime)):  # a time from the database is still a datetime
    def __instancecheck__(cls, value):
        return isinstance(value, _datetime)
class _Shifted(_datetime, metaclass=_AnyDatetime):
    @classmethod
    def now(cls, tz=None):
        return _datetime.now(tz) + datetime.timedelta(seconds=_shift)
    @classmethod
    def utcnow(cls):
        return _datetime.utcnow() + datetime.timedelta(seconds=_shift)
datetime.datetime = _Shifted
"""


_EDGES = """
BEGIN;
LOCK TABLE goal_requests IN SHARE ROW EXCLUSIVE MODE;
DO $$
DECLARE began timestamptz;
BEGIN
  FOR i IN 1..400 LOOP
    PERFORM pg_stat_clear_snapshot();
    SELECT xact_start INTO began FROM pg_stat_activity
     WHERE usename = 'revenueos_purge' AND wait_event_type = 'Lock' AND query LIKE 'DELETE FROM goal_requests%';
    EXIT WHEN began IS NOT NULL;
    PERFORM pg_sleep(0.05);
  END LOOP;
  IF began IS NULL THEN RAISE EXCEPTION 'the purge never waited for the table'; END IF;
  UPDATE goal_requests r SET expires_at = began + e.edge, created_at = began + e.edge - interval '7 days'
    FROM (VALUES ('{0}'::uuid, interval '-1 second'), ('{1}', interval '1 second'), ('{2}', interval '7 days')) e(goal, edge)
   WHERE r.goal_id = e.goal;
END $$;
COMMIT;
"""


def _until(done, timeout: float = 20) -> None:
    end = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < end, "condition not reached in time"
        time.sleep(0.05)


@sec(53)
@pytest.mark.parametrize("days", [1, -1])
def test_a_wrong_host_clock_changes_nothing(bench: Bench, tmp_path: Path, days: int) -> None:
    """S02-SEC-53 (N-36, N-38): the process's clock is one day wrong (Python's clock functions, replaced at start-up; the
    time stamps of its log prove it). A live lease stays live, an ended one is taken, a due key is deleted, others stay."""
    (tmp_path / "sitecustomize.py").write_text(_CLOCK.format(shift=days * 86400), encoding="utf-8")
    wrong = {"PYTHONPATH": str(tmp_path)}

    def shifted(run: Run) -> Run:
        ts = datetime.fromisoformat(run.records[0]["ts"])
        assert abs(ts - datetime.now(UTC) - timedelta(days=days)) < timedelta(minutes=5), f"the clock was not shifted: {ts}"
        return run

    with bench.api() as cast:
        cast.goal("a")
        cast.goal("b")
        cast.goal("b")
    assert bench.relay(REVENUEOS_FAULT_INJECT="relay_kill_after_claim").rc == KILLED
    waiting = shifted(bench.relay(**wrong))
    assert (waiting.rc, waiting.outcomes()) == (4, Counter())
    bench.end_leases()
    assert shifted(bench.relay(**wrong)).rc == 0
    bench.delivered_exactly_once()
    # One key ended 1 s before the purge's own transaction began and one ends 1 s after it. The DELETE waits for the table
    # lock while the rows are set, relative to its ``now()``, so the time that a process needs to start does not matter.
    keys = [r[0] for r in bench.db.sql("SELECT goal_id FROM goal_requests ORDER BY created_at")]
    with ThreadPoolExecutor(1) as pool:
        edges = pool.submit(bench.db.sql, _EDGES.format(*keys))
        _until(lambda: bench.db.one("SELECT count(*) FROM pg_locks WHERE mode = 'ShareRowExclusiveLock' AND granted "
                                    "AND relation = 'goal_requests'::regclass") == "1")
        run = shifted(bench.purge(**wrong))
        edges.result()
    assert (run.rc, [r["count"] for r in run.of("purge")]) == (0, [1])
    assert {r[0] for r in bench.db.sql("SELECT goal_id FROM goal_requests")} == set(keys[1:])


# ---------------------------------------------------------------------------
# S02-SEC-31, -32: corrupt stored statuses, and the API host's clock
# ---------------------------------------------------------------------------
_AUDIT = "SELECT outcome, coalesce(refusal_reason, ''), coalesce(alert, '') FROM audit_log WHERE goal_id = '{}' ORDER BY occurred_at"
_CORRUPT = ("invalid_previous_state",) * 2


@sec(31)
@sec(32)
@pytest.mark.parametrize("status", ["paused", "paused_budget"])
def test_corrupt_stored_status(bench: Bench, status: str) -> None:
    """S02-SEC-31, -32 (NEG-19, -21, -22; S01-ratified 8.5), end to end. The schema refuses such rows, so this database of the
    test's own loses three constraints first, as the contract allows. Resume: 409, an alert, still paused. Cancel: 200, an alert."""
    stored = ("NULL", "'failed'", "'cancelled'", "'Planning'")
    with bench.api() as cast:
        goals = [cast.goal("a") for _ in stored]
        bench.db.sql("".join(f"ALTER TABLE goals DROP CONSTRAINT goals_interrupted_status_{c}; " for c in ("values", "presence", "origin")))
        for goal, value in zip(goals, stored, strict=True):
            bench.db.sql(f"UPDATE goals SET status = '{status}', interrupted_status = {value}, status_entered_at = now() WHERE id = '{goal}';")
            row = f"SELECT status, coalesce(interrupted_status, 'NULL'), row_version FROM goals WHERE id = '{goal}'"
            before = bench.db.sql(row)
            r = cast.own.send(goal, command_body("resume", 1))
            assert (r.status_code, r.json()["code"]) == (409, "invalid_transition") and _CORRUPT[0] not in r.text, r.text[:300]
            assert bench.db.sql(row) == before == [[status, value.strip("'"), "1"]]
            assert bench.db.sql(_AUDIT.format(goal)) == [["refused", *_CORRUPT]]
            applied(cast.own.send(goal, command_body("cancel", 1)), status="cancelled", version=2)
            assert bench.db.sql(row) == [["cancelled", "NULL", "2"]]
            assert bench.db.sql(_AUDIT.format(goal)) == [["refused", *_CORRUPT], ["applied", "", _CORRUPT[0]]]
        _until(lambda: cast.log().count('"goal_command_alert"') >= 2 * len(goals))
        alerts = Counter((r["goal_id"], r["alert"]) for r in map(json.loads, cast.log().splitlines()) if r.get("event") == "goal_command_alert")
    assert alerts == Counter({(goal, _CORRUPT[0]): 2 for goal in goals})


@sec(32)
@pytest.mark.parametrize("days", [30, -30])
def test_a_wrong_api_clock_changes_no_paused_budget_exit(bench: Bench, tmp_path: Path, days: int) -> None:
    """S02-SEC-32 (NEG-21, NEG-22): the API's clock is 30 days wrong. The refusal of day 1 and of day 7, the cancels at 1 and at
    8 days, and every stored time follow the database. Judged by the API's clock, one of the two refusals would differ."""
    ages = {"1 day": "paused_budget_resume_unavailable", "7 days": "auto_cancel_due", "8 days": "auto_cancel_due"}
    with bench.api() as cast:
        goals = {age: cast.goal("a") for age in ages}
    for age, goal in goals.items():
        bench.db.sql(f"UPDATE goals SET status = 'paused_budget', interrupted_status = 'running', "
                     f"status_entered_at = now() - interval '{age}' WHERE id = '{goal}';")
    (tmp_path / "sitecustomize.py").write_text(_CLOCK.format(shift=days * 86400), encoding="utf-8")
    with bench.api(PYTHONPATH=tmp_path) as cast:
        assert cast.own.events(goals["1 day"]).status_code == 401, "a token of today is valid: the clock was not shifted"
        now = int(time.time()) + days * 86400
        own = Commands(cast.url, cast.p.mint(str(TA), "sec-s02-own", ["business_owner"], iat=now, nbf=now, exp=now + 600))
        for age, goal in goals.items():
            for command in ("pause", "resume"):
                r = own.send(goal, command_body(command, 1))
                assert (r.status_code, r.json()["code"]) == (409, "invalid_transition"), (age, r.text[:300])
            applied(own.send(goal, command_body("cancel", 1)), status="cancelled", version=2)
            assert bench.db.sql(_AUDIT.format(goal)) == [
                ["refused", "paused_budget_pause_refused", ""], ["refused", ages[age], ""], ["applied", "", ""]]
        # Control: S01's goal.created carries the API's own time (contract 5.3), so a wrong clock can be seen in the database.
        body = valid_goal_body("qa-clock")
        body["execution"]["deadline"] = (datetime.now(UTC) + timedelta(days=days + 10)).isoformat()
        r = Api(cast.url, own.token).post_goal(body, new_key())
        assert r.status_code == 202, r.text[:300]
        assert bench.db.one(f"SELECT round(extract(epoch FROM occurred_at - now()) / 86400) FROM domain_events WHERE id = '{r.json()['event_id']}'") == str(days)
    times = {"audit": "SELECT occurred_at AS t FROM audit_log", "event": "SELECT occurred_at AS t FROM domain_events WHERE aggregate_version = 2",
             "entered": "SELECT status_entered_at AS t FROM goals", "updated": "SELECT updated_at AS t FROM goals",
             "key": "SELECT created_at AS t FROM goal_requests"}
    wrong = {n: bench.db.one(f"SELECT count(*) FROM ({q}) x WHERE t NOT BETWEEN now() - interval '5 minutes' AND now()") for n, q in times.items()}
    assert wrong == dict.fromkeys(times, "0")


# ---------------------------------------------------------------------------
# S02-SEC-55: no egress, no listener
# ---------------------------------------------------------------------------
@sec(55)
def test_no_egress_and_no_listener(bench: Bench, sink: Sink) -> None:
    """S02-SEC-55 (A-03; S01-SEC-58 widened): sockets of both processes, sampled while they work, with every proxy variable
    pointing at a counting sink. Only PostgreSQL, over loopback; no listening socket, no UDP."""
    if not Path("/proc/self/net/tcp").exists():
        report_blocked("/proc/<pid>/net not available on this platform (socket sampling needs Linux)")
    proxy = {k: f"http://127.0.0.1:{sink.port}" for n in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY") for k in (n, n.lower())}
    pg_port = urlsplit(bench.dsn["relay"]).port
    seen: dict[str, set] = {"relay": set(), "purge": set()}

    def sample(name: str, pid: int, until, timeout: float = 30) -> None:
        end = time.monotonic() + timeout
        while not until():
            assert time.monotonic() < end, f"{name}: condition not reached"
            seen[name].update(process_sockets(pid))
            time.sleep(0.02)

    with bench.api() as cast:
        relay = bench.start_relay(REVENUEOS_RELAY_POLL_INTERVAL_MS=10, **proxy)
        try:
            sample("relay", relay.popen.pid, lambda: '"startup"' in relay.read("out"))
            goals = [cast.goal(t) for t in "abab"]
            sample("relay", relay.popen.pid, lambda: relay.read("out").count('"acknowledged"') == len(goals))
        finally:
            assert relay.stop().rc == 0
    # The purge is over in a moment, so an operator session holds the table while its sockets are read.
    locker = subprocess.Popen([*shlex.split(os.environ["REVENUEOS_S02_SCRATCH_CMD"]), "sql", bench.db.name], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    locker.stdin.write("BEGIN; LOCK TABLE goal_requests IN SHARE MODE; SELECT pg_sleep(3); COMMIT;")
    locker.stdin.close()
    held = "SELECT count(*) FROM pg_locks WHERE relation = 'goal_requests'::regclass AND mode = 'ShareLock' AND granted"
    while bench.db.one(held) != "1":
        assert locker.poll() is None, "the lock was never taken"
    purge = bench.start_purge(**proxy)
    try:
        sample("purge", purge.popen.pid, lambda: purge.popen.poll() is not None)
    finally:
        done = purge.finish()
    locker.wait(30)
    assert done.rc in (0, 7), done.stderr  # 7: it waited longer than its own lock timeout, which is no matter here
    assert sink.count == 0, f"the proxy sink received {sink.count} connection(s)"
    for name, sockets in seen.items():
        assert any(rport == pg_port for *_, rport in sockets), f"{name}: no PostgreSQL socket seen (sampler blind?)"
        bad = [s for s in sockets if not (s[0].startswith("tcp") and _is_loopback(s[3]) and s[4] == pg_port)]
        assert bad == [], f"{name}: a listener or another connection: {bad}"
