"""Mechanism for goals in states S02 cannot reach (S02_SECURITY_TEST_LIST section 3.2 and 8 item 3).

Approved by the security reviewer on 2026-12-25 (docs/evidence/S02_SECURITY_REVIEW.md section 13) with one
condition, kept here: ``fixture_goal`` refuses any database except ``revenueos_test``, before it writes
(``test_s02_transitions.py::test_fixture_goals_refuse_any_other_database``).

Mechanism: the app role (``REVENUEOS_APP_DATABASE_URL``) inserts the goal in its own tenant's context, with
the INSERT grant it already has, together with its ``goal.created`` event in ledger and outbox, in one
committed transaction. Test code opens neither the migration URL nor a superuser session, drops no
constraint and changes no clock: ``status_entered_at`` is simply written in the past. Every row satisfies the
constraints of schema 0003, so corrupt stored statuses are NOT possible here (contract NEG-19, NEG-22: review
section 13.3 gives them to packages/persistence/tests and apps/api/tests).
Limits: such a goal has ``row_version`` 3 and only the event of version 1, so it must not be used for
"versions without gaps" checks. No product code writes these states (D-33, D-45), which every use must say.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from ._db import connect_app, insert_sql
from ._rows import build_row

ONLY_DATABASE = "revenueos_test"
VERSION = 3


class WrongDatabaseError(RuntimeError):
    """The connection is not to the test database. Nothing was written."""


def fixture_goal(dsn: str, tenant: uuid.UUID, status: str, interrupted: str | None = None, *, entered_days_ago: float = 0) -> str:
    entered = datetime.now(UTC) - timedelta(days=entered_days_ago)
    goal = build_row("goals", tenant) | {
        "status": status, "interrupted_status": interrupted, "row_version": VERSION, "status_entered_at": entered,
        "created_at": entered - timedelta(hours=1), "updated_at": entered,
    }
    conn = connect_app(dsn, autocommit=False)
    try:
        database = conn.execute("SELECT current_database()").fetchone()[0]
        if database != ONLY_DATABASE:
            raise WrongDatabaseError(f"fixture goals may only be written to {ONLY_DATABASE}, not to {database}")
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))
        event = build_row("domain_events", tenant, {"goals": goal["id"]})
        for table, row in (("goals", goal), ("domain_events", event), ("outbox_events", event)):
            conn.execute(*insert_sql(table, row))
        conn.commit()
    finally:
        conn.close()
    return str(goal["id"])
