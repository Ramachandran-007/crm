"""Mechanics of ``tenant_transaction``, ``create_app_engine`` and the schema constraints,
against the compose PostgreSQL. Functional checks of the helper's contract only; the
S01 RLS security rows (S01-SEC-01..08) are QA's (D-07).
"""

from __future__ import annotations

import uuid

import psycopg
import pytest
from conftest import INSERT_GOAL, INSERT_GOAL_REQUEST, goal_request_row, goal_row, seed_tenant
from sqlalchemy import Engine, exc, text

from revenueos_persistence import TenantContextError, create_app_engine, tenant_transaction

pytestmark = pytest.mark.usefixtures("migrated")

READ = text("SELECT current_setting('app.tenant_id', true)")


@pytest.fixture(scope="module")
def two_tenants(owner_engine: Engine, app_engine: Engine) -> tuple[uuid.UUID, uuid.UUID]:
    a, b = seed_tenant(owner_engine), seed_tenant(owner_engine)
    for tid in (a, b):
        with tenant_transaction(app_engine, tid) as c:
            c.execute(INSERT_GOAL, goal_row(tid))
    return a, b


def test_setting_is_transaction_local_on_same_connection(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, _ = two_tenants
    with app_engine.connect() as conn:
        pid = conn.execute(text("SELECT pg_backend_pid()")).scalar()
        conn.rollback()
        with tenant_transaction(conn, a):
            assert conn.execute(READ).scalar() == str(a)
            assert conn.execute(text("SELECT count(*) FROM goals")).scalar() == 1
        # committed: the same backend no longer carries the tenant
        assert conn.execute(text("SELECT pg_backend_pid()")).scalar() == pid
        assert conn.execute(READ).scalar() in (None, "")
        assert conn.execute(text("SELECT count(*) FROM goals")).scalar() == 0
        conn.rollback()

        with pytest.raises(RuntimeError, match="boom"), tenant_transaction(conn, a):
            raise RuntimeError("boom")
        assert conn.execute(READ).scalar() in (None, "")
        conn.rollback()


def test_scopes_reads_to_the_given_tenant(app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]) -> None:
    a, b = two_tenants
    for tid in (a, b):
        with tenant_transaction(app_engine, tid) as c:
            assert set(c.execute(text("SELECT DISTINCT tenant_id FROM goals")).scalars()) == {tid}
            assert list(c.execute(text("SELECT id FROM tenants")).scalars()) == [tid]


def test_refuses_connection_already_in_transaction(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, _ = two_tenants
    with app_engine.connect() as conn:
        conn.execute(text("SELECT 1"))  # autobegin
        with pytest.raises(TenantContextError), tenant_transaction(conn, a):
            pytest.fail("must not enter")
        conn.rollback()


def test_refuses_leaked_session_level_setting(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, b = two_tenants
    with app_engine.connect() as conn:
        # Simulate forbidden code: a session-level (is_local = false) setting.
        conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(b)})
        conn.commit()
        with pytest.raises(TenantContextError), tenant_transaction(conn, a):
            pytest.fail("must not enter")


def test_engine_checkout_discards_connection_with_leaked_setting(
    app_dsn: str, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    _, b = two_tenants
    eng = create_app_engine(app_dsn, application_name="revenueos-persistence-tests-pool", pool_size=1)
    try:
        with eng.connect() as conn:
            pid1 = conn.execute(text("SELECT pg_backend_pid()")).scalar()
            assert conn.execute(text("SELECT current_setting('application_name')")).scalar() == (
                "revenueos-persistence-tests-pool"
            )
            assert conn.execute(text("SHOW lock_timeout")).scalar() == "5s"
            conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(b)})
            conn.commit()
        with eng.connect() as conn:
            pid2 = conn.execute(text("SELECT pg_backend_pid()")).scalar()
            assert conn.execute(READ).scalar() in (None, "")
            conn.rollback()
        assert pid2 != pid1
    finally:
        eng.dispose()


def test_create_app_engine_refuses_owner(owner_dsn: str) -> None:
    with pytest.raises(Exception) as ei:
        create_app_engine(owner_dsn, application_name="revenueos-persistence-tests")
    assert "db_role" in str(ei.value)


# ---- schema constraints (as the app role, rolled back) -----------------------------


def _insert_goal_with(column: str, value_sql: str) -> object:
    sql = str(INSERT_GOAL)
    sql = sql.replace("deadline, policy_version)", f"deadline, policy_version, {column})", 1)
    sql = sql.replace(":deadline, :policy_version)", f":deadline, :policy_version, {value_sql})", 1)
    assert column in sql and value_sql in sql
    return text(sql)


def _expect_sqlstate(engine: Engine, tid: uuid.UUID, stmt: object, params: dict[str, object], state: str) -> None:
    with pytest.raises(exc.DBAPIError) as ei, tenant_transaction(engine, tid) as c:
        c.execute(stmt, params)  # type: ignore[arg-type]
        c.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    orig = ei.value.orig
    assert isinstance(orig, psycopg.Error)
    assert orig.sqlstate == state, (orig.sqlstate, str(orig))


@pytest.mark.parametrize(
    "override",
    [
        {"currency": "USD"},
        {"max_model_spend_minor": 2**53},
        {"max_model_spend_minor": -1},
        {"status": "unknown"},
        {"goal_type": "arrange_meetings"},
        {"industry_pack": "b2b_technology_services@0.2.0"},
        {"requested_by": "bad principal with spaces"},
        {"goal_spec": "[]"},
    ],
)
def test_goal_check_constraints(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID], override: dict[str, object]
) -> None:
    a, _ = two_tenants
    row = goal_row(a, **override)
    stmt = _insert_goal_with("status", ":status") if "status" in override else INSERT_GOAL
    _expect_sqlstate(app_engine, a, stmt, row, "23514")


def test_outbound_enabled_cannot_be_true(app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]) -> None:
    a, _ = two_tenants
    _expect_sqlstate(app_engine, a, _insert_goal_with("outbound_enabled", "true"), goal_row(a), "23514")


@pytest.mark.parametrize(
    "override",
    [
        {"request_fingerprint": "A" * 64},
        {"request_fingerprint": "a" * 63},
        {"idempotency_key": "short"},
        {"response_status": 201},
        {"response_status": 409},
        {"response_summary": '{"x": "' + "y" * 5000 + '"}'},
    ],
)
def test_goal_request_check_constraints(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID], override: dict[str, object]
) -> None:
    a, _ = two_tenants
    with tenant_transaction(app_engine, a) as c:
        goal_id = c.execute(text("SELECT id FROM goals LIMIT 1")).scalar_one()
    _expect_sqlstate(app_engine, a, INSERT_GOAL_REQUEST, goal_request_row(a, goal_id, **override), "23514")


def test_goal_request_accepts_a_command_answer(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    """0003: goal creation (202) and commands (200) share one key space; nothing else is stored."""
    a, _ = two_tenants
    with tenant_transaction(app_engine, a) as c:
        goal_id = c.execute(text("SELECT id FROM goals LIMIT 1")).scalar_one()
        for status in (200, 202):
            c.execute(INSERT_GOAL_REQUEST, goal_request_row(a, goal_id, response_status=status))
        c.rollback()


def test_goal_request_expiry_is_exactly_seven_days(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, _ = two_tenants
    with tenant_transaction(app_engine, a) as c:
        goal_id = c.execute(text("SELECT id FROM goals LIMIT 1")).scalar_one()
        c.execute(INSERT_GOAL_REQUEST, goal_request_row(a, goal_id))
        assert c.execute(text("SELECT bool_and(expires_at - created_at = interval '7 days') FROM goal_requests")).scalar()
        c.rollback()
    bad = text(str(INSERT_GOAL_REQUEST).replace("response_summary)", "response_summary, expires_at)").replace(
        "AS jsonb))", "AS jsonb), now() + interval '30 days')"))
    _expect_sqlstate(app_engine, a, bad, goal_request_row(a, goal_id), "23514")


def test_idempotency_key_unique_per_tenant_only(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, b = two_tenants
    key = f"pers-{uuid.uuid4().hex}"
    for tid in (a, b):  # same key in two tenants: both allowed
        with tenant_transaction(app_engine, tid) as c:
            goal_id = c.execute(text("SELECT id FROM goals LIMIT 1")).scalar_one()
            c.execute(INSERT_GOAL_REQUEST, goal_request_row(tid, goal_id, idempotency_key=key))
            c.rollback()
    with tenant_transaction(app_engine, a) as c:
        goal_id = c.execute(text("SELECT id FROM goals LIMIT 1")).scalar_one()
        c.execute(INSERT_GOAL_REQUEST, goal_request_row(a, goal_id, idempotency_key=key))
        inserted = c.execute(
            text(str(INSERT_GOAL_REQUEST) + " ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id"),
            goal_request_row(a, goal_id, idempotency_key=key),
        ).all()
        assert inserted == []
        c.rollback()


def test_goal_request_cannot_reference_other_tenants_goal(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, b = two_tenants
    with tenant_transaction(app_engine, b) as c:
        b_goal = c.execute(text("SELECT id FROM goals LIMIT 1")).scalar_one()
    # Composite FK (tenant_id, goal_id) -> goals(tenant_id, id): 23503 at constraint check.
    _expect_sqlstate(app_engine, a, INSERT_GOAL_REQUEST, goal_request_row(a, b_goal), "23503")


def test_goal_request_before_goal_in_one_transaction(
    app_engine: Engine, two_tenants: tuple[uuid.UUID, uuid.UUID]
) -> None:
    """D-09 order: goal_requests row first (ON CONFLICT DO NOTHING), goal later, FK checked at commit."""
    a, _ = two_tenants
    g = goal_row(a)
    with tenant_transaction(app_engine, a) as c:
        c.execute(INSERT_GOAL_REQUEST, goal_request_row(a, g["id"]))
        c.execute(INSERT_GOAL, g)
        c.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        c.rollback()
