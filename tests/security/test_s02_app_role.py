"""S02-SEC-08 ... S02-SEC-10: the app role after migration 0003 (D-30, D-32, M7, Q-73). GATE.

As ``revenueos_app`` itself, every transaction rolled back, evidence through the inspector.
"""

from __future__ import annotations

import uuid

import pytest

from ._db import in_savepoint, insert_sql, run
from ._rows import build_row
from ._s02 import ENVELOPE, GOAL_TRANSITION, RELAY_WRITE, create_goal, goal_events, goal_image, rolled_back
from ._s02_checks import CHECK, DENIED, FOREIGN_KEY, expect

pytestmark = [pytest.mark.security, pytest.mark.needs_impl]
APPEND_ONLY = ("outbox_events", "domain_events", "consumer_inbox", "audit_log", "goal_requests", "goal_operations")


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def insert(conn, table: str, row: dict, returning: str = ""):
    q, params = insert_sql(table, row)
    return run(conn, q.as_string(conn) + (f" RETURNING {returning}" if returning else ""), params)


def add_event(conn, tenant, goal: uuid.UUID, version: int, **changes) -> dict:
    """One ledger row through the app role; returns it. ``changes`` override envelope columns."""
    row = build_row("domain_events", tenant, {"goals": goal}) | {"aggregate_version": version} | changes
    expect(insert(conn, "domain_events", row), rowcount=1, what="setup: ledger row")
    return row


@sec(8)
def test_goal_update_goes_through_the_policy(env, app_conn, inspector, tenants, non_vacuity) -> None:
    """S02-SEC-08 (Q-73, N-08, N-09): rowcount 0 (the policy) for another tenant's goal and without a context;
    42501 for every column outside the five."""
    goal_a, goal_b = create_goal(env.api_url, env.token_a), create_goal(env.api_url, env.token_b)
    before = goal_image(inspector, goal_a), goal_image(inspector, goal_b)
    conn = app_conn()
    for column in GOAL_TRANSITION:
        with rolled_back(conn, tenants.a):
            expect(run(conn, f"UPDATE goals SET {column} = {column} WHERE id = %s", (goal_b,)), rowcount=0, what=f"T_B goal, {column}")
        with rolled_back(conn, tenants.a):  # control: the same statement reaches the own goal
            expect(run(conn, f"UPDATE goals SET {column} = {column} WHERE id = %s", (goal_a,)), rowcount=1, what=f"own goal, {column}")
        with rolled_back(conn):
            expect(run(conn, f"UPDATE goals SET {column} = {column}"), rowcount=0, what=f"no context, {column}")
    columns = {r[0] for r in inspector.query(
        "SELECT column_name::text FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'goals'")}
    fixed = sorted(columns - set(GOAL_TRANSITION))
    assert {"tenant_id", "original_intent", "goal_spec", "max_model_spend_minor", "deadline", "industry_pack", "created_at"} <= set(fixed)
    for column in fixed:
        for context in (None, tenants.a):
            with rolled_back(conn, context):
                expect(run(conn, f"UPDATE goals SET {column} = {column}"), sqlstate=DENIED, what=f"UPDATE goals.{column}")
    with rolled_back(conn, tenants.a):
        out = run(conn, "UPDATE goals SET tenant_id = %s WHERE id = %s", (tenants.b, goal_a))
        expect(out, sqlstate=DENIED, what="move a goal to T_B")
    assert (goal_image(inspector, goal_a), goal_image(inspector, goal_b)) == before


@sec(9)
@pytest.mark.parametrize("table", APPEND_ONLY)
def test_append_only_tables(app_conn, inspector, tenants, non_vacuity, table) -> None:
    """S02-SEC-09 (D-30, D-32, N-10): UPDATE of every column, DELETE and TRUNCATE are 42501, own tenant's context."""
    before = inspector.table_counts()
    columns = [r[0] for r in inspector.query(
        "SELECT column_name::text FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s", (table,))]
    assert len(columns) >= 5
    conn = app_conn()
    for stmt in [f"UPDATE {table} SET {c} = {c}" for c in columns] + [f"DELETE FROM {table}", f"TRUNCATE {table} CASCADE"]:
        with rolled_back(conn, tenants.a):
            expect(run(conn, stmt), sqlstate=DENIED, what=stmt)
    assert inspector.table_counts() == before


@sec(9)
def test_app_cannot_insert_a_finished_event_or_read_the_audit_log(app_conn, tenants, non_vacuity) -> None:
    """S02-SEC-09 (OQ-3, N-11): no outbox INSERT names a delivery column; SELECT on audit_log is 42501."""
    conn = app_conn()
    values = {"published_at": "now()", "quarantined_at": "now()", "delivered_by": "'delivery_probe'", "attempts": "0",
              "claim_token": "gen_random_uuid()", "claimed_until": "now()", "next_attempt_at": "'infinity'",
              "last_error_code": "'x'", "quarantine_reason": "'rejected'"}
    assert set(values) == set(RELAY_WRITE)
    for column, value in values.items():
        with rolled_back(conn, tenants.a):
            goal = build_row("goals", tenants.a)
            expect(insert(conn, "goals", goal), rowcount=1, what="setup: goal")
            row = add_event(conn, tenants.a, goal["id"], 1)
            q, params = insert_sql("outbox_events", row)
            text = q.as_string(conn)
            assert text.count(") VALUES (") == 1
            text = text.replace(") VALUES (", f", {column}) VALUES (")[:-1] + f", {value})"
            expect(run(conn, text, params), sqlstate=DENIED, what=f"INSERT with {column}")
    with rolled_back(conn, tenants.a):  # control: exactly the 14 envelope columns are accepted
        goal = build_row("goals", tenants.a)
        insert(conn, "goals", goal)
        row = add_event(conn, tenants.a, goal["id"], 1)
        assert set(row) <= set(ENVELOPE)
        expect(insert(conn, "outbox_events", row), rowcount=1, what="envelope only")
    for context in (None, tenants.a):
        for what in ("*", "1", "count(*)", "id"):
            with rolled_back(conn, context):
                expect(run(conn, f"SELECT {what} FROM audit_log"), sqlstate=DENIED, what=f"SELECT {what} FROM audit_log")


@sec(10)
def test_audit_and_inbox_rows_cannot_cross_tenants(env, app_conn, inspector, tenants) -> None:
    """S02-SEC-10 (D-32, M7, SR-81, N-12): the positive tests that pair with the audit_log SELECT exception."""
    import os

    suspended = uuid.UUID(os.environ["REVENUEOS_TENANT_S_ID"])
    assert inspector.scalar("SELECT status FROM tenants WHERE id = %s", (suspended,)) == "suspended"
    before = inspector.table_counts()
    conn = app_conn()
    for context, tenant in ((tenants.a, tenants.b), (None, tenants.b), (None, tenants.a)):
        with rolled_back(conn, context):
            out = insert(conn, "audit_log", build_row("audit_log", tenant))
            expect(out, sqlstate=DENIED, what=f"audit row for {tenant} in context {context}")
            assert "row-level security" in out.message, out.message
    for tenant in (tenants.a, suspended):
        with rolled_back(conn, tenant):
            expect(insert(conn, "audit_log", build_row("audit_log", tenant)), rowcount=1, what="own context")
    for returning in ("id", "*", "audit_log"):  # any column; a constant (RETURNING 1) reads nothing and is allowed
        with rolled_back(conn, tenants.a):
            out = insert(conn, "audit_log", build_row("audit_log", tenants.a), returning)
            expect(out, sqlstate=DENIED, what=f"INSERT ... RETURNING {returning}")
    event_b = goal_events(inspector, create_goal(env.api_url, env.token_b))[0][0]
    row = build_row("consumer_inbox", tenants.a, {"domain_events": event_b})
    with rolled_back(conn, tenants.a):
        expect(insert(conn, "consumer_inbox", row), sqlstate=FOREIGN_KEY, what="inbox row naming T_B's event")
    with rolled_back(conn, tenants.a):
        expect(insert(conn, "consumer_inbox", row | {"tenant_id": tenants.b}), sqlstate=DENIED, what="inbox row for T_B")
    after = inspector.table_counts()
    grown = {k: after[k] - before[k] for k in after if after[k] != before[k]}
    assert grown == {"goals": 1, "goal_requests": 1, "domain_events": 1, "outbox_events": 1}, grown  # the one POST


# ---------------------------------------------------------------------------
# S02-SEC-16: the schema refuses inconsistent rows (where the app role has the grant)
# ---------------------------------------------------------------------------
UNIQUE = "23505"


@pytest.fixture
def ctx(app_conn, tenants):
    """The app connection inside T_A's context with one fresh goal and its ledger row; rolled back."""
    conn = app_conn()
    with rolled_back(conn, tenants.a):
        goal = build_row("goals", tenants.a)
        expect(insert(conn, "goals", goal), rowcount=1, what="setup: goal")
        yield conn, tenants.a, goal["id"], add_event(conn, tenants.a, goal["id"], 1)


@sec(16)
@pytest.mark.S02_SEC_18
def test_outbox_row_needs_its_ledger_row(ctx) -> None:
    """S02-SEC-16 (N-21) and S02-SEC-18 (D-51): the 0.3.2 API's write shape (goal, key, outbox row, no ledger row)
    fails with 23503, so an S01 API on schema 0003 stores nothing."""
    conn, tenant, goal, _event = ctx
    old_goal = build_row("goals", tenant)
    expect(insert(conn, "goals", old_goal), rowcount=1, what="S01 goal")
    expect(insert(conn, "goal_requests", build_row("goal_requests", tenant, {"goals": old_goal["id"]})), rowcount=1, what="S01 key")
    out = insert(conn, "outbox_events", build_row("outbox_events", tenant, {"goals": old_goal["id"]}))
    if out.ok:  # a deferred key would only fire here
        out = run(conn, "SET CONSTRAINTS ALL IMMEDIATE")
    expect(out, sqlstate=FOREIGN_KEY, what="outbox row without a ledger row")


@sec(16)
@pytest.mark.parametrize("table", ["domain_events", "outbox_events"])
def test_two_events_with_one_version(ctx, table) -> None:
    """S02-SEC-16 (N-20): same goal and aggregate version twice."""
    conn, tenant, goal, event = ctx
    if table == "domain_events":
        out = insert(conn, table, event | {"id": uuid.uuid4()})
    else:
        expect(insert(conn, table, event), rowcount=1, what="first outbox row")
        other = add_event(conn, tenant, goal, 2)
        out = insert(conn, table, other | {"aggregate_version": 1})
    expect(out, sqlstate=UNIQUE, what=f"{table}: second event with version 1")


@sec(16)
@pytest.mark.parametrize(
    ("status", "interrupted"),
    [("paused", None), ("paused", "paused"), ("paused", "failed"), ("paused", "Planning"), ("cancelled", "accepted"),
     ("accepted", "accepted"), ("running", "planning"), ("blocked", "blocked"), ("blocked", None),
     ("paused_budget", "accepted"), ("paused_budget", "blocked"), ("paused_budget", None), ("no_such_status", None)],
)
def test_goal_status_pairs(ctx, status, interrupted) -> None:
    """S02-SEC-16 (N-22): the interrupted status is there exactly when it must be, by INSERT and by UPDATE."""
    conn, tenant, goal, _event = ctx
    out = in_savepoint(conn, "UPDATE goals SET status = %s, interrupted_status = %s WHERE id = %s", (status, interrupted, goal))
    expect(out, sqlstate=CHECK, what=f"UPDATE to {status}/{interrupted}")
    row = build_row("goals", tenant) | {"status": status, "interrupted_status": interrupted}
    expect(insert(conn, "goals", row), sqlstate=CHECK, what=f"INSERT with {status}/{interrupted}")


@sec(16)
@pytest.mark.parametrize(
    "changes",
    [{"outcome": "applied", "refusal_reason": None, "error_code": None}, {"refusal_reason": None}, {"error_code": None},
     {"outcome": "no_change"}, {"command": "stop"}, {"action": "goal.create"}, {"actor_type": "root"},
     {"actor_roles": ["superadmin"]}, {"refusal_reason": "A sentence, not a reason."}, {"record_version": 2},
     {"expected_row_version": 0}, {"request_id": "has space"}],
    ids=lambda c: ",".join(c),
)
def test_audit_rows_are_consistent(ctx, changes) -> None:
    """S02-SEC-16 (N-26, D-32): applied without an event, refused without a reason, values outside the lists."""
    conn, tenant, _goal, _event = ctx
    expect(insert(conn, "audit_log", build_row("audit_log", tenant) | changes), sqlstate=CHECK, what=str(changes))


@sec(16)
def test_audit_event_must_exist_and_be_used_once(ctx) -> None:
    """S02-SEC-16: an applied record names an event of its own tenant; one event has at most one record."""
    conn, tenant, _goal, event = ctx
    done = build_row("audit_log", tenant) | {"outcome": "applied", "refusal_reason": None, "error_code": None, "event_id": event["id"]}
    expect(insert(conn, "audit_log", done), rowcount=1, what="control: applied record")
    expect(insert(conn, "audit_log", done | {"id": uuid.uuid4()}), sqlstate=UNIQUE, what="second record for one event")


@sec(16)
@pytest.mark.parametrize(("status", "ok"), [(200, True), (202, True), (201, False), (404, False), (409, False), (500, False)])
def test_stored_key_status(ctx, status, ok) -> None:
    """S02-SEC-16 (M1): a stored key answers 200 or 202 and nothing else."""
    conn, tenant, goal, _event = ctx
    out = insert(conn, "goal_requests", build_row("goal_requests", tenant, {"goals": goal}) | {"response_status": status})
    expect(out, sqlstate=None if ok else CHECK, what=f"response_status {status}")


@sec(17)
def test_no_sequence_exists(inspector) -> None:
    """S02-SEC-17 (D-19): no number is shared between tenants."""
    assert inspector.query("SELECT relname::text FROM pg_class WHERE relkind = 'S' AND relnamespace = 'public'::regnamespace") == []
