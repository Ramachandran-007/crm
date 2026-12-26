"""S03: operation keys of workflow activities, and the read-only rights of the monitor role.

Revision ID: 0004
Revises: 0003_s02_events
Create Date: 2026-12-26

Design: docs/architecture/S03_WORKFLOW_DESIGN.md sections 4.3, 8 and 11. Rulings: D-53 and
section 2 (the monitor's columns), D-55 and D-56 (docs/decisions/S03-ratified.md).

* New table: goal_operations. One row is one effect of a workflow that was committed.
* The role revenueos_monitor must exist first (operator step infra/local/s03-operator.sh
  before-migration). env.py refuses to migrate if it is missing, has another attribute, setting
  or connection limit than the reviewed ones, is a member of a role, or has a member.
* The monitor reads named columns of four tables for every tenant. Its boundary is that it has no
  write privilege; the restrictive policies hold even if somebody gives it one by mistake.
* No column of an S02 table changes. Files 0001 to 0003 are not edited.

For authors: every policy below is one literal string, because tests/ci/check_migrations.py
compares its text with a reviewed list. Privileges are at the end of the file. This file is a
frozen snapshot: it imports nothing from the package.
"""

from __future__ import annotations

import re

from alembic import op

revision = "0004"
down_revision = "0003_s02_events"
branch_labels = None
depends_on = None

# D-53, section 2 of the decision record. role_catalog.py and check_migrations.py hold the same lists.
MONITOR_OUTBOX = "id, tenant_id, aggregate_id, occurred_at, published_at, delivered_by, quarantined_at"
MONITOR_INBOX = "tenant_id, consumer, event_id"
MONITOR_GOALS = "id, tenant_id, status, deadline, created_at, status_entered_at"
MONITOR_TENANTS = "id, status"

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _app_role() -> str:
    ctx = op.get_context()
    role = (ctx.config.attributes.get("app_role") if ctx.config is not None else None) or "revenueos_app"
    if not _IDENT.fullmatch(role):
        raise RuntimeError("unsafe app role identifier")
    return role


def upgrade() -> None:
    x = op.execute
    x("SET LOCAL lock_timeout = '5s'")

    # -- goal_operations: the primary key is what blocks a repeated effect -------------------
    x("""CREATE TABLE goal_operations (
        tenant_id      uuid        NOT NULL REFERENCES tenants (id),
        goal_id        uuid        NOT NULL,
        operation_key  text        NOT NULL CONSTRAINT goal_operations_key_form CHECK (
                           operation_key ~ '^(planning:[1-9][0-9]{0,8}|step:[1-3]|failed:[1-9][0-9]{0,8})$'),
        result_digest  text        NULL CONSTRAINT goal_operations_digest_form CHECK (
                           result_digest IS NULL OR result_digest ~ '^[0-9a-f]{64}$'),
        created_at     timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, goal_id, operation_key),
        CONSTRAINT goal_operations_goal_fk FOREIGN KEY (tenant_id, goal_id) REFERENCES goals (tenant_id, id)
    )""")
    x("ALTER TABLE goal_operations ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE goal_operations FORCE ROW LEVEL SECURITY")
    x("""CREATE POLICY goal_operations_tenant_isolation ON goal_operations
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")

    # -- the monitor exception (D-53): per table one policy that shows every tenant's rows, and two
    # that take every write away. Two, because a DELETE is checked against USING only, and USING
    # must stay true for the SELECT.
    x("CREATE POLICY outbox_events_monitor ON outbox_events FOR SELECT TO revenueos_monitor USING (true)")
    x("""CREATE POLICY outbox_events_monitor_limit ON outbox_events AS RESTRICTIVE FOR ALL TO revenueos_monitor
        USING (true) WITH CHECK (false)""")
    x("""CREATE POLICY outbox_events_monitor_no_delete ON outbox_events AS RESTRICTIVE FOR DELETE TO revenueos_monitor
        USING (false)""")
    x("CREATE POLICY consumer_inbox_monitor ON consumer_inbox FOR SELECT TO revenueos_monitor USING (true)")
    x("""CREATE POLICY consumer_inbox_monitor_limit ON consumer_inbox AS RESTRICTIVE FOR ALL TO revenueos_monitor
        USING (true) WITH CHECK (false)""")
    x("""CREATE POLICY consumer_inbox_monitor_no_delete ON consumer_inbox AS RESTRICTIVE FOR DELETE TO revenueos_monitor
        USING (false)""")
    x("CREATE POLICY goals_monitor ON goals FOR SELECT TO revenueos_monitor USING (true)")
    x("""CREATE POLICY goals_monitor_limit ON goals AS RESTRICTIVE FOR ALL TO revenueos_monitor
        USING (true) WITH CHECK (false)""")
    x("""CREATE POLICY goals_monitor_no_delete ON goals AS RESTRICTIVE FOR DELETE TO revenueos_monitor
        USING (false)""")
    x("CREATE POLICY tenants_monitor ON tenants FOR SELECT TO revenueos_monitor USING (true)")
    x("""CREATE POLICY tenants_monitor_limit ON tenants AS RESTRICTIVE FOR ALL TO revenueos_monitor
        USING (true) WITH CHECK (false)""")
    x("""CREATE POLICY tenants_monitor_no_delete ON tenants AS RESTRICTIVE FOR DELETE TO revenueos_monitor
        USING (false)""")

    for statement in _privileges(_app_role()):
        x(statement)


def downgrade() -> None:
    x = op.execute
    x("SET LOCAL lock_timeout = '5s'")
    # CHECK validation reads every physical row, so these guards work although RLS hides rows from
    # the owner. The S02 programs do not know what the guarded rows say: the relay would quarantine
    # the events for good, and the API could not show them.
    x("ALTER TABLE goal_operations ADD CONSTRAINT m0004_down_no_operation CHECK (false)")
    x("""ALTER TABLE domain_events ADD CONSTRAINT m0004_down_no_new_event
        CHECK (event_type NOT IN ('goal.planning_started', 'goal.failed'))""")
    x("""ALTER TABLE domain_events ADD CONSTRAINT m0004_down_no_resume_to_accepted
        CHECK ((event_type = 'goal.resumed' AND payload ->> 'to_status' = 'accepted') IS NOT TRUE)""")
    x("ALTER TABLE domain_events DROP CONSTRAINT m0004_down_no_new_event, DROP CONSTRAINT m0004_down_no_resume_to_accepted")
    # First the privileges, then the policies that limit them (SR-77)
    x(f"REVOKE SELECT ({MONITOR_OUTBOX}) ON outbox_events FROM revenueos_monitor")
    x(f"REVOKE SELECT ({MONITOR_INBOX}) ON consumer_inbox FROM revenueos_monitor")
    x(f"REVOKE SELECT ({MONITOR_GOALS}) ON goals FROM revenueos_monitor")
    x(f"REVOKE SELECT ({MONITOR_TENANTS}) ON tenants FROM revenueos_monitor")
    x("DROP POLICY outbox_events_monitor ON outbox_events")
    x("DROP POLICY outbox_events_monitor_limit ON outbox_events")
    x("DROP POLICY outbox_events_monitor_no_delete ON outbox_events")
    x("DROP POLICY consumer_inbox_monitor ON consumer_inbox")
    x("DROP POLICY consumer_inbox_monitor_limit ON consumer_inbox")
    x("DROP POLICY consumer_inbox_monitor_no_delete ON consumer_inbox")
    x("DROP POLICY goals_monitor ON goals")
    x("DROP POLICY goals_monitor_limit ON goals")
    x("DROP POLICY goals_monitor_no_delete ON goals")
    x("DROP POLICY tenants_monitor ON tenants")
    x("DROP POLICY tenants_monitor_limit ON tenants")
    x("DROP POLICY tenants_monitor_no_delete ON tenants")
    x("DROP TABLE goal_operations")


# The owner's default privileges give the app role three privileges on every new table, UPDATE among
# them, so they are taken away first.
def _privileges(app: str) -> list[str]:
    return [
        f"REVOKE SELECT, INSERT, UPDATE ON goal_operations FROM {app}",
        f"GRANT SELECT, INSERT ON goal_operations TO {app}",
        f"GRANT SELECT ({MONITOR_OUTBOX}) ON outbox_events TO revenueos_monitor",
        f"GRANT SELECT ({MONITOR_INBOX}) ON consumer_inbox TO revenueos_monitor",
        f"GRANT SELECT ({MONITOR_GOALS}) ON goals TO revenueos_monitor",
        f"GRANT SELECT ({MONITOR_TENANTS}) ON tenants TO revenueos_monitor",
    ]
