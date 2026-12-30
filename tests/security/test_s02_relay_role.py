"""S02-SEC-01 ... S02-SEC-07: the relay role (D-26, D-48, D-49, SR-84). GATE.

Every statement runs as ``revenueos_relay`` itself (``REVENUEOS_RELAY_DATABASE_URL``) in a transaction that is
rolled back, except where a row needs a commit: the app role commits a delivery receipt (one ``consumer_inbox``
row in the event's own tenant) and the relay commits the matching publish. Nothing is left quarantined.
Events come from accepted POSTs. The mutation half of rows 01, 04, 05 and 06 is in
``tests/failure_injection/test_s02_scratch_cluster.py``; the parts that need the relay PROCESS (the claim that keeps
holding a later version, the startup refusal N-49) wait for S02-T5.
"""

from __future__ import annotations

import uuid

import pytest

from ._db import app_role_name, connect_app, run
from ._s02 import (
    ENVELOPE, PURGE_DSN_ENV, RELAY_DSN_ENV, RELAY_READ, RELAY_WRITE, create_goal, goal_events, pinned_problems,
    purge_connect, relay_connect, rolled_back,
)
from ._s02_checks import (
    CONSUMER, DENIED, FOREIGN_KEY, PUBLISH, QUARANTINE, cannot_publish_without_receipt, expect,
    published_row_is_out_of_reach, quarantined_row_is_frozen,
)

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(RELAY_DSN_ENV)]
OTHER_TABLES = ("goals", "goal_requests", "tenants", "audit_log", "domain_events", "consumer_inbox", "goal_operations", "alembic_version")


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


@pytest.fixture
def relay():
    conn = relay_connect()
    yield conn
    conn.close()


@pytest.fixture
def new_event(env, inspector, tenants):
    """``new_event("a"|"b")`` -> the id of a fresh waiting ``goal.created`` event of that tenant."""

    def _make(which: str) -> uuid.UUID:
        goal = create_goal(env.api_url, env.token_a if which == "a" else env.token_b)
        event = goal_events(inspector, goal, "outbox_events")[0]
        assert event[1] == getattr(tenants, which)
        return event[0]

    return _make


def write_receipt(env, tenant, event, *, commit: bool = True):
    """The app role, in the tenant's context, records the delivery. Returns the open connection if uncommitted."""
    conn = connect_app(env.app_database_url, autocommit=False)
    conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))
    conn.execute(
        "INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES (%s, %s, %s, 'applied')",
        (tenant, CONSUMER, event),
    )
    if commit:
        conn.commit()
        conn.close()
    return conn


def image(inspector, event) -> str:
    return inspector.scalar("SELECT row_to_json(o)::text FROM outbox_events o WHERE id = %s", (event,))


@sec(1)
def test_catalog_is_exactly_the_reviewed_one(inspector) -> None:
    """S02-SEC-01 (D-26, D-48, SR-81, SR-86, N-16): PINNED. 15 SELECT and 9 UPDATE columns for the relay."""
    assert (len(set(RELAY_READ)), len(set(RELAY_WRITE)), len(set(ENVELOPE))) == (15, 9, 14)
    problems = pinned_problems(inspector)
    assert problems == [], "catalog differs from the reviewed list:\n  " + "\n  ".join(problems)


@sec(2)
@pytest.mark.parametrize("context", ["none", "tenant_a"])
def test_relay_cannot_read_business_data(relay, tenants, non_vacuity, context) -> None:
    """S02-SEC-02 (N-01, N-02, N-05): other tables, the unread columns, filters on them, and row_security=off."""
    tenant = tenants.a if context == "tenant_a" else None
    probes = [f"SELECT {what} FROM {t}" for t in OTHER_TABLES for what in ("*", "count(*)", "1")]
    unreadable = sorted(set(ENVELOPE) - set(RELAY_READ))
    assert unreadable == sorted(("payload", "event_type", "event_version", "actor_type", "actor_id", "correlation_id",
                                 "causation_id", "trace_id"))
    probes += [f"SELECT {c} FROM outbox_events" for c in (*unreadable, "*", "outbox_events", "row_to_json(outbox_events)")]
    probes += [
        "SELECT id FROM outbox_events WHERE payload IS NOT NULL",
        "SELECT id FROM outbox_events ORDER BY event_type",
        "UPDATE outbox_events SET attempts = attempts RETURNING payload",
        "UPDATE outbox_events SET attempts = attempts WHERE actor_id = 'x'",
        "COPY outbox_events TO STDOUT",
    ]
    failures = []
    for stmt in probes:
        with rolled_back(relay, tenant):
            out = run(relay, stmt)
            if out.sqlstate != DENIED:
                failures.append(f"{stmt}: {out.sqlstate} {out.message!r}")
    with rolled_back(relay, tenant):
        relay.execute("SET LOCAL row_security = off")
        out = run(relay, "SELECT id FROM outbox_events")
        if out.sqlstate != DENIED or "row-level security" not in out.message:
            failures.append(f"row_security=off: {out}")
    assert failures == [], "\n".join(failures)
    with rolled_back(relay, tenant):  # control: the 42501s are about these columns, not about the role as such
        seen = run(relay, f"SELECT {', '.join(RELAY_READ)} FROM outbox_events")
        assert seen.ok and {r[1] for r in seen.rows} >= {tenants.a, tenants.b}


@sec(3)
@pytest.mark.parametrize("context", ["none", "tenant_a"])
def test_relay_writes_only_its_nine_columns(relay, inspector, tenants, new_event, context) -> None:
    """S02-SEC-03 (N-03, N-04): every envelope column, INSERT, DELETE, TRUNCATE, DDL and role changes: 42501."""
    tenant = tenants.a if context == "tenant_a" else None
    event = new_event("a")
    before = image(inspector, event), inspector.table_counts()
    probes = [f"UPDATE outbox_events SET {c} = {c}" for c in ENVELOPE]
    probes += [f"UPDATE outbox_events SET {c} = NULL" for c in ENVELOPE]
    probes += [f"UPDATE {t} SET {'id' if t in ('goals', 'tenants') else 'tenant_id'} = NULL" for t in OTHER_TABLES if t != "alembic_version"]
    probes += [f"DELETE FROM {t}" for t in (*OTHER_TABLES, "outbox_events")]
    probes += [f"TRUNCATE {t} CASCADE" for t in (*OTHER_TABLES, "outbox_events")]
    probes += [f"INSERT INTO {t} DEFAULT VALUES" for t in (*OTHER_TABLES, "outbox_events")]
    probes += ["INSERT INTO outbox_events (attempts) VALUES (0)", "CREATE TABLE sec_probe (x int)",
               "CREATE TEMP TABLE sec_probe (x int)", "CREATE FUNCTION sec_probe() RETURNS int LANGUAGE sql AS 'select 1'"]
    for role in (app_role_name(), "revenueos_owner", "revenueos_purge"):
        probes += [f"SET ROLE {role}", f"SET SESSION AUTHORIZATION {role}"]
    failures = []
    for stmt in probes:
        with rolled_back(relay, tenant):
            out = run(relay, stmt)
            if out.sqlstate != DENIED:
                failures.append(f"{stmt}: {out.sqlstate} {out.message!r} rowcount={out.rowcount}")
    assert failures == [], "\n".join(failures)
    for column in RELAY_WRITE:  # control: the nine are granted
        with rolled_back(relay, tenant):
            expect(run(relay, f"UPDATE outbox_events SET {column} = {column} WHERE id = %s", (event,)), rowcount=1, what=column)
    assert (image(inspector, event), inspector.table_counts()) == before


@sec(4)
def test_published_rows_are_out_of_reach_and_publishing_cannot_be_backdated(env, relay, inspector, tenants, new_event) -> None:
    """S02-SEC-04 (D-26, D-48, N-06, N-07): one committed published row of T_A, then any other time than now()."""
    event, waiting = new_event("a"), new_event("a")
    write_receipt(env, tenants.a, event)
    write_receipt(env, tenants.a, waiting)
    relay.execute("BEGIN")
    expect(run(relay, PUBLISH, {"id": event, "consumer": CONSUMER}), rowcount=1, what="setup: publish")
    relay.execute("COMMIT")
    before = image(inspector, event)
    assert '"published_at":null' not in before
    published_row_is_out_of_reach(relay, event, tenants.a)
    for context in (None, tenants.a):
        for when in ("now() - interval '1 day'", "now() + interval '1 day'", "'infinity'", "clock_timestamp() + interval '1 second'"):
            with rolled_back(relay, context):
                out = run(relay, f"UPDATE outbox_events SET published_at = {when}, delivered_by = %s WHERE id = %s", (CONSUMER, waiting))
                expect(out, sqlstate=DENIED, what=f"publish at {when} (context {context})")
    assert image(inspector, event) == before


@sec(5)
def test_nobody_releases_a_quarantined_event(app_conn, relay, inspector, tenants, new_event) -> None:
    """S02-SEC-05 (D-49, SR-79, N-43), with the controls on a waiting row and the app role."""
    event = new_event("a")
    before = image(inspector, event)
    quarantined_row_is_frozen(relay, event, tenants.a)
    for context in (None, tenants.a):  # control: a failure with backoff on a waiting row is allowed
        with rolled_back(relay, context):
            out = run(relay, "UPDATE outbox_events SET attempts = attempts + 1, last_error_code = 'handler_failed', "
                             "next_attempt_at = now() + interval '5 seconds' WHERE id = %s", (event,))
            expect(out, rowcount=1, what="fail with backoff")
    app = app_conn()
    for context in (None, tenants.a):
        for column in RELAY_WRITE:
            with rolled_back(app, context):
                expect(run(app, f"UPDATE outbox_events SET {column} = {column}"), sqlstate=DENIED, what=f"app: {column}")
    assert image(inspector, event) == before


@sec(6)
def test_publishing_needs_a_committed_inbox_row_of_the_same_tenant(env, app_conn, relay, inspector, tenants, new_event) -> None:
    """S02-SEC-06 (SR-84, N-42): no receipt, an invented one, an uncommitted one, another tenant's one."""
    event_a, event_b = new_event("a"), new_event("b")
    cannot_publish_without_receipt(relay, event_a, event_b, tenants.a, tenants.b)

    open_conn = write_receipt(env, tenants.a, event_a, commit=False)
    try:
        for context in (None, tenants.a, tenants.b):
            with rolled_back(relay, context):
                expect(run(relay, PUBLISH, {"id": event_a, "consumer": CONSUMER}), sqlstate=FOREIGN_KEY, what="uncommitted inbox row")
    finally:
        open_conn.rollback()
        open_conn.close()

    write_receipt(env, tenants.b, event_b)  # only T_B's row exists now
    for context in (None, tenants.a, tenants.b):
        with rolled_back(relay, context):
            expect(run(relay, PUBLISH, {"id": event_a, "consumer": CONSUMER}), sqlstate=FOREIGN_KEY, what="only the other tenant's row")
    app = app_conn()
    with rolled_back(app, tenants.b):  # the app role in T_B cannot write a receipt for T_A's event
        out = run(app, "INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES (%s, %s, %s, 'applied')",
                  (tenants.b, CONSUMER, event_a))
        expect(out, sqlstate=FOREIGN_KEY, what="inbox row of T_B for T_A's event")

    write_receipt(env, tenants.a, event_a)
    for context in (None, tenants.a, tenants.b):
        with rolled_back(relay, context):
            expect(run(relay, PUBLISH, {"id": event_a, "consumer": CONSUMER}), rowcount=1, what="with the committed row")
        with rolled_back(relay, context):
            expect(run(relay, "SELECT 1 FROM consumer_inbox"), sqlstate=DENIED, what="relay reads the inbox")
    assert '"published_at":null' in image(inspector, event_a)


@sec(16)
@pytest.mark.parametrize(
    "change",
    ["claim_token = gen_random_uuid()", "claimed_until = now()", "quarantined_at = now()", "quarantine_reason = 'rejected'",
     "quarantined_at = now(), quarantine_reason = 'No such reason'", "attempts = -1", "last_error_code = 'Not A Code'",
     "quarantined_at = now(), quarantine_reason = 'rejected', claim_token = gen_random_uuid(), claimed_until = now()",
     "published_at = now(), delivered_by = 'delivery_probe', quarantined_at = now(), quarantine_reason = 'rejected'",
     "published_at = now(), delivered_by = 'delivery_probe', claim_token = gen_random_uuid(), claimed_until = now()"],
)
def test_schema_refuses_inconsistent_delivery_state(env, relay, tenants, new_event, change) -> None:
    """S02-SEC-16 as the relay role, on an event that has its receipt, so only the named rule can refuse: 23514."""
    event = new_event("a")
    write_receipt(env, tenants.a, event)
    with rolled_back(relay):  # control
        expect(run(relay, PUBLISH, {"id": event, "consumer": CONSUMER}), rowcount=1, what="publish with the receipt")
    with rolled_back(relay):
        expect(run(relay, f"UPDATE outbox_events SET {change} WHERE id = %s", (event,)), sqlstate="23514", what=change)


@sec(51)
def test_relay_cannot_park_an_event(relay, tenants, new_event) -> None:
    """The schema bound of S02-SEC-51 (SR-85, N-51): at most 300 s ahead, for the wait and for the lease. The
    operator check and the inspector check of the same row are in tests/failure_injection."""
    event = new_event("a")
    lease = "UPDATE outbox_events SET claim_token = gen_random_uuid(), claimed_until = {} WHERE id = %s"
    wait = "UPDATE outbox_events SET next_attempt_at = {} WHERE id = %s"
    for context in (None, tenants.a):
        for statement in (wait, lease):
            for far in ("'infinity'", "now() + interval '100 years'", "now() + interval '301 seconds'"):
                with rolled_back(relay, context):
                    expect(run(relay, statement.format(far), (event,)), sqlstate=DENIED, what=statement.format(far))
            with rolled_back(relay, context):
                expect(run(relay, statement.format("now() + interval '300 seconds'"), (event,)), rowcount=1, what="300 s")


@sec(7)
@pytest.mark.requires_env(PURGE_DSN_ENV)
def test_catalog_visibility_is_what_was_recorded(env, inspector, tenants, new_event, app_conn) -> None:
    """S02-SEC-07 (SR-82): records the residual. A change in either direction must be looked at."""
    published, waiting = new_event("a"), new_event("b")
    write_receipt(env, tenants.a, published)
    app = app_conn()
    app.execute("SELECT 'sec-s02-other-session-text'")
    for connect in (relay_connect, purge_connect):
        conn = connect()
        try:
            seen = {r[0] for r in conn.execute("SELECT relname FROM pg_stat_user_tables").fetchall()}
            assert {"goals", "tenants", "audit_log"} <= seen, "recorded as visible: per-table statistics"
            assert run(conn, "SELECT reltuples FROM pg_class WHERE oid = 'goals'::regclass").ok
            assert conn.execute("SELECT count(*) FROM pg_policies").fetchone()[0] == 48  # 13 of S02, 13 of 0004, 22 of 0005
            assert conn.execute("SELECT count(*) FROM pg_stats WHERE schemaname = 'public' AND tablename <> 'alembic_version'").fetchone()[0] == 0
            texts = {r[0] for r in conn.execute(
                "SELECT query FROM pg_stat_activity WHERE usename <> current_user AND usename IS NOT NULL").fetchall()}
            assert texts <= {"<insufficient privilege>"} and texts, f"query text of another role is visible: {texts}"
            table = "outbox_events" if connect is relay_connect else "goal_requests"
            plan = run(conn, f"EXPLAIN {'SELECT id' if connect is relay_connect else 'DELETE'} FROM {table}")
            assert plan.ok and "rows=" in str(plan.rows), plan
        finally:
            conn.close()
    relay = relay_connect()
    try:
        relay.execute("BEGIN")
        expect(run(relay, PUBLISH, {"id": published, "consumer": CONSUMER}), rowcount=1, what="setup")
        relay.execute("COMMIT")
        trap = "SELECT count(*) FROM outbox_events WHERE 1 / (CASE WHEN id = %s THEN attempts - attempts ELSE 1 END) = 1"
        with rolled_back(relay, tenants.a):
            assert run(relay, trap, (published,)).ok, "a predicate ran on a hidden row before the RLS qualifiers"
        with rolled_back(relay, tenants.a):  # control: the same predicate does raise on a visible row
            assert run(relay, trap, (waiting,)).sqlstate == "22012"
        with rolled_back(relay):
            out = run(relay, "UPDATE outbox_events SET last_error_code = 'A sentence, not a code.' WHERE id = %s", (waiting,))
            expect(out, sqlstate="23514", what="CHECK violation")
            assert "Failing row" not in out.detail, "a CHECK violation shows the row"
        with rolled_back(relay):
            expect(run(relay, QUARANTINE, {"id": waiting}), rowcount=1, what="control: the relay may quarantine (rolled back)")
    finally:
        relay.close()
