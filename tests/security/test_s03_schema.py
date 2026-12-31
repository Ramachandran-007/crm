"""S03-SEC-01 and S03-SEC-02, widened to schema 0005 by S04-SEC-15 (S04 list, section 5): the catalog of the newest schema, and ``goal_operations`` for the app role. GATE.

The mutations of row 01, the monitor's own rows (03 to 07) and the start and end of 0004 are in
``tests/failure_injection/test_s03_schema.py``: they need a throwaway cluster, and the monitor string may not be held
by a process that holds another string (D-53, S03-ratified section 2), so this gate process never gets it.
"""

from __future__ import annotations

import uuid

import pytest

from ._db import insert_sql, run
from ._s02 import create_goal, pinned_problems, rolled_back
from ._s02_checks import CHECK, DENIED, FOREIGN_KEY, expect

pytestmark = [pytest.mark.security, pytest.mark.needs_impl]
UNIQUE, NOT_NULL = "23505", "23502"


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


# Written by hand from S03_WORKFLOW_DESIGN.md section 4.3 and S04_PLANNER_DESIGN.md section 16, step 6
KEY_FORM = (
    "CHECK ((operation_key ~ '^((planning|failed|plan_accepted|blocked|budget_paused|budget_expired):[1-9][0-9]{0,8}|step:[1-3]"
    "|used:(plan|task:([1-9]|1[0-2]):[1-3]):[1-9][0-9]{0,2})$'::text))"
)
OPERATION_CONSTRAINTS = {
    "PRIMARY KEY (tenant_id, goal_id, operation_key)",
    "FOREIGN KEY (tenant_id) REFERENCES tenants(id)",
    "FOREIGN KEY (tenant_id, goal_id) REFERENCES goals(tenant_id, id)",
    KEY_FORM,
    "CHECK (((result_digest IS NULL) OR (result_digest ~ '^[0-9a-f]{64}$'::text)))",
}
OPERATION_COLUMNS = {  # name: (type, NOT NULL)
    "tenant_id": ("uuid", True), "goal_id": ("uuid", True), "operation_key": ("text", True), "result_digest": ("text", False),
    "created_at": ("timestamp with time zone", True),
}


@sec(1)
def test_catalog_after_0005_is_exactly_the_reviewed_one(inspector) -> None:
    """S03-SEC-01 (D-53, D-60): grants, policies, attributes and constraints; the shape of ``goal_operations``; and in ``goals``
    no new column but ``requested_roles`` (S04), so there is no separate event counter."""
    problems = pinned_problems(inspector)
    assert problems == [], "catalog differs from the reviewed list:\n  " + "\n  ".join(problems)
    columns = inspector.query(
        "SELECT attname::text, format_type(atttypid, atttypmod), attnotnull FROM pg_attribute "
        "WHERE attrelid = 'public.goal_operations'::regclass AND attnum > 0 AND NOT attisdropped")
    assert {name: (kind, required) for name, kind, required in columns} == OPERATION_COLUMNS
    constraints = inspector.query(
        "SELECT pg_get_constraintdef(oid), convalidated FROM pg_constraint "
        "WHERE conrelid = 'public.goal_operations'::regclass AND contype <> 'n'")
    assert set(constraints) == {(definition, True) for definition in OPERATION_CONSTRAINTS}
    goals = {r[0] for r in inspector.query(
        "SELECT attname::text FROM pg_attribute WHERE attrelid = 'public.goals'::regclass AND attnum > 0 AND NOT attisdropped")}
    assert goals == set("id tenant_id status goal_type industry_pack requested_by original_intent goal_spec outbound_enabled "
                        "max_model_spend_minor currency deadline policy_version row_version created_at updated_at "
                        "interrupted_status status_entered_at requested_roles".split())


@sec(2)
def test_app_role_adds_operations_and_changes_none(env, app_conn, inspector, tenants) -> None:
    """S03-SEC-02 (N3-12): no UPDATE, DELETE or TRUNCATE; no row for another tenant or for another tenant's goal; only the
    key forms of S03 and S04; one row per key."""
    goal_a, goal_b = (uuid.UUID(create_goal(env.api_url, token)) for token in (env.token_a, env.token_b))
    before = inspector.table_counts()
    conn = app_conn()

    def insert(tenant, goal, key, digest=None):
        q, params = insert_sql("goal_operations", {"tenant_id": tenant, "goal_id": goal, "operation_key": key, "result_digest": digest})
        return run(conn, q.as_string(conn), params)

    for good in ("planning:1", "planning:999999999", "step:1", "step:2", "step:3", "failed:1", "plan_accepted:1", "blocked:7",
                 "budget_paused:2", "budget_expired:999999999", "used:plan:1", "used:task:1:1:1", "used:task:12:3:999"):  # control
        with rolled_back(conn, tenants.a):
            expect(insert(tenants.a, goal_a, good, "0" * 64), rowcount=1, what=good)
            expect(insert(tenants.a, goal_a, good), sqlstate=UNIQUE, what=f"{good} a second time")
    for column in OPERATION_COLUMNS:
        with rolled_back(conn, tenants.a):
            expect(insert(tenants.a, goal_a, "step:1"), rowcount=1, what="setup")
            expect(run(conn, f"UPDATE goal_operations SET {column} = {column}"), sqlstate=DENIED, what=f"UPDATE {column}")
    for statement in ("DELETE FROM goal_operations", "TRUNCATE goal_operations", "TRUNCATE goals CASCADE"):
        with rolled_back(conn, tenants.a):
            expect(run(conn, statement), sqlstate=DENIED, what=statement)
    for context in (tenants.a, None):
        with rolled_back(conn, context):
            out = insert(tenants.b, goal_b, "step:1")
            expect(out, sqlstate=DENIED, what=f"row of T_B in context {context}")
            assert "row-level security" in out.message, out.message
    with rolled_back(conn, tenants.a):
        expect(insert(tenants.a, goal_b, "step:1"), sqlstate=FOREIGN_KEY, what="own row for a goal of T_B")
    for bad in ("step:4", "step:0", "step:", "step:1 ", " step:1", "step:1\n", "STEP:1", "planning:", "planning:0", "planning:01",
                "planning:1000000000", "planning:-1", "planning: 1", "failed:0", "x:1", "", "step:1;step:2",
                "blocked:0", "blocked", "plan_accepted:01", "plan_accepted:1000000000", "budget_resumed:1", "used:plan", "used:plan:0",
                "used:plan:1000", "used:task:0:1:1", "used:task:13:1:1", "used:task:1:4:1", "used:task:1:1:0", "used:task:1:1", "used:task:01:1:1"):
        with rolled_back(conn, tenants.a):
            expect(insert(tenants.a, goal_a, bad), sqlstate=CHECK, what=f"key {bad!r}")
    for bad in ("", "0" * 63, "0" * 65, "G" * 64, "A" * 64, "goal text"):
        with rolled_back(conn, tenants.a):
            expect(insert(tenants.a, goal_a, "step:1", bad), sqlstate=CHECK, what=f"digest {bad!r}")
    with rolled_back(conn, tenants.a):
        expect(insert(tenants.a, goal_a, None), sqlstate=NOT_NULL, what="no key")
    assert inspector.table_counts() == before
