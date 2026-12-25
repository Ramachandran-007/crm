"""S02: permanent event ledger, delivery queue with receipts, consumer inbox, audit log.

Revision ID: 0003_s02_events
Revises: 0002_paused_budget
Create Date: 2026-12-25

Design: docs/architecture/S02_DB_RELAY_DESIGN.md sections 1 and 2 (accepted in
docs/evidence/S02_SECURITY_REVIEW.md section 7). Rulings: D-26, D-27, D-30, D-32, D-36,
D-37, D-48 to D-51 (docs/decisions/S02-ratified.md).

* New tables: domain_events, consumer_inbox, audit_log. Changed: goals, goal_requests,
  outbox_events. Files 0001 and 0002 are not edited.
* The roles revenueos_relay and revenueos_purge must exist first (operator step A,
  infra/local/s02-operator.sh before-migration). env.py refuses without them.
* The purge role gets its one privilege from operator step B, never from this file (D-37).
* Migration and API ship in one change (D-51): after 0003 every writer of an event inserts
  the domain_events row before the outbox_events row, in one transaction.
* An outbox row that is already published stops this migration: no receipt is invented.

For authors: every policy below is one literal string, because tests/ci/check_migrations.py
compares its text with a reviewed list (SR-80). Privileges are at the end of the file.

This file is a frozen snapshot: it does not import revenueos_contracts. Package tests assert
that the literal value sets below equal the contract.
"""

from __future__ import annotations

import re

from alembic import op

revision = "0003_s02_events"
down_revision = "0002_paused_budget"
branch_labels = None
depends_on = None

# Frozen copies of contract values (asserted equal by tests/test_schema_contract.py).
OPAQUE_ID_RE = r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$"
SHORT_NAME_RE = r"^[a-z][a-z0-9_]{0,63}$"
ENVELOPE = (
    "id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version, occurred_at, "
    "correlation_id, causation_id, actor_type, actor_id, trace_id, payload"
)
RELAY_WRITE = (
    "published_at, delivered_by, attempts, claim_token, claimed_until, next_attempt_at, last_error_code, "
    "quarantined_at, quarantine_reason"
)
RELAY_READ = "id, tenant_id, aggregate_type, aggregate_id, aggregate_version, occurred_at, " + RELAY_WRITE
GOAL_TRANSITION = "status, row_version, updated_at, status_entered_at, interrupted_status"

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

    # -- goals -----------------------------------------------------------------------------
    x("ALTER TABLE goals ADD COLUMN interrupted_status text NULL, ADD COLUMN status_entered_at timestamptz NULL")
    x("ALTER TABLE goals ALTER COLUMN status_entered_at SET DEFAULT now()")  # existing rows stay NULL
    x("""ALTER TABLE goals
        ADD CONSTRAINT goals_interrupted_status_values CHECK (interrupted_status IS NULL
            OR interrupted_status IN ('accepted', 'planning', 'running', 'awaiting_approval', 'blocked')),
        ADD CONSTRAINT goals_interrupted_status_presence CHECK (
            (status IN ('paused', 'paused_budget', 'blocked')) = (interrupted_status IS NOT NULL)),
        ADD CONSTRAINT goals_interrupted_status_origin CHECK (
            (status <> 'paused_budget' OR interrupted_status IN ('planning', 'running'))
            AND (status <> 'blocked' OR interrupted_status <> 'blocked')),
        ADD CONSTRAINT goals_status_entered_known CHECK (status_entered_at IS NOT NULL OR status = 'accepted')""")

    # -- goal_requests: one key namespace per tenant for goal creation (202) and commands (200)
    x("ALTER TABLE goal_requests DROP CONSTRAINT goal_requests_response_status_check")
    x("ALTER TABLE goal_requests ADD CONSTRAINT goal_requests_response_status_check CHECK (response_status IN (200, 202))")

    # -- domain_events ---------------------------------------------------------------------
    x(f"""CREATE TABLE domain_events (
        id                 uuid        PRIMARY KEY,
        tenant_id          uuid        NOT NULL REFERENCES tenants (id),
        event_type         text        NOT NULL CHECK (char_length(event_type) <= 96
                                           AND event_type ~ '^[a-z][a-z_]{{0,31}}(\\.[a-z][a-z_]{{0,31}}){{1,3}}$'),
        event_version      integer     NOT NULL CHECK (event_version BETWEEN 1 AND 1000),
        aggregate_type     text        NOT NULL CHECK (aggregate_type ~ '^[a-z][a-z_]{{0,31}}$'),
        aggregate_id       uuid        NOT NULL,
        aggregate_version  integer     NOT NULL CHECK (aggregate_version >= 1),
        occurred_at        timestamptz NOT NULL DEFAULT now(),
        correlation_id     uuid        NOT NULL,
        causation_id       uuid        NULL CHECK (causation_id IS NULL OR causation_id <> id),
        actor_type         text        NOT NULL CHECK (actor_type IN ('human', 'agent', 'system')),
        actor_id           text        NOT NULL CHECK (actor_id ~ '{OPAQUE_ID_RE}'),
        trace_id           text        NULL CHECK (trace_id IS NULL OR trace_id ~ '{OPAQUE_ID_RE}'),
        payload            jsonb       NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
        CONSTRAINT domain_events_tenant_id_id_key UNIQUE (tenant_id, id),
        CONSTRAINT domain_events_aggregate_version_key
            UNIQUE (tenant_id, aggregate_type, aggregate_id, aggregate_version)
    )""")

    # -- outbox_events ---------------------------------------------------------------------
    x("""ALTER TABLE outbox_events
        ADD COLUMN claim_token       uuid        NULL,
        ADD COLUMN claimed_until     timestamptz NULL,
        ADD COLUMN next_attempt_at   timestamptz NOT NULL DEFAULT now(),
        ADD COLUMN last_error_code   text        NULL,
        ADD COLUMN quarantined_at    timestamptz NULL,
        ADD COLUMN quarantine_reason text        NULL,
        ADD COLUMN delivered_by      text        NULL""")
    x(f"""ALTER TABLE outbox_events
        ADD CONSTRAINT outbox_events_aggregate_version_key
            UNIQUE (tenant_id, aggregate_type, aggregate_id, aggregate_version),
        ADD CONSTRAINT outbox_events_lease_pair CHECK ((claim_token IS NULL) = (claimed_until IS NULL)),
        ADD CONSTRAINT outbox_events_done_has_no_lease CHECK (
            claim_token IS NULL OR (published_at IS NULL AND quarantined_at IS NULL)),
        ADD CONSTRAINT outbox_events_one_end_state CHECK (published_at IS NULL OR quarantined_at IS NULL),
        ADD CONSTRAINT outbox_events_quarantine_pair CHECK ((quarantined_at IS NULL) = (quarantine_reason IS NULL)),
        ADD CONSTRAINT outbox_events_quarantine_reason_values CHECK (quarantine_reason IS NULL
            OR quarantine_reason IN ('attempts_exhausted', 'rejected')),
        ADD CONSTRAINT outbox_events_error_code_form CHECK (last_error_code IS NULL OR last_error_code ~ '{SHORT_NAME_RE}')""")
    x("""CREATE INDEX outbox_events_relay_idx ON outbox_events (occurred_at, id)
        WHERE published_at IS NULL AND quarantined_at IS NULL""")

    # -- consumer_inbox --------------------------------------------------------------------
    x(f"""CREATE TABLE consumer_inbox (
        tenant_id     uuid        NOT NULL REFERENCES tenants (id),
        consumer      text        NOT NULL CHECK (consumer ~ '{SHORT_NAME_RE}'),
        event_id      uuid        NOT NULL,
        processed_at  timestamptz NOT NULL DEFAULT now(),
        outcome       text        NOT NULL CHECK (outcome IN ('applied', 'ignored')),
        PRIMARY KEY (tenant_id, consumer, event_id),
        CONSTRAINT consumer_inbox_event_fk FOREIGN KEY (tenant_id, event_id) REFERENCES domain_events (tenant_id, id)
    )""")

    # -- audit_log -------------------------------------------------------------------------
    x(f"""CREATE TABLE audit_log (
        id                    uuid        PRIMARY KEY,
        tenant_id             uuid        NOT NULL REFERENCES tenants (id),
        record_version        integer     NOT NULL DEFAULT 1 CHECK (record_version = 1),
        occurred_at           timestamptz NOT NULL DEFAULT now(),
        request_id            text        NOT NULL CHECK (request_id ~ '{OPAQUE_ID_RE}'),
        correlation_id        uuid        NOT NULL,
        actor_type            text        NOT NULL CHECK (actor_type IN ('human', 'agent', 'system')),
        actor_id              text        NOT NULL CHECK (actor_id ~ '{OPAQUE_ID_RE}'),
        actor_roles           text[]      NOT NULL CHECK (actor_roles <@ ARRAY['agent', 'business_owner',
                                              'enterprise_supervisor', 'platform_sre', 'security_compliance']),
        action                text        NOT NULL CHECK (action = 'goal.command'),
        command               text        NULL CHECK (command IN ('pause', 'resume', 'cancel')),
        goal_id               uuid        NULL,
        expected_row_version  integer     NULL CHECK (expected_row_version >= 1),
        reason_code           text        NULL CHECK (reason_code ~ '{SHORT_NAME_RE}'),
        outcome               text        NOT NULL CHECK (outcome IN ('applied', 'no_change', 'refused')),
        refusal_reason        text        NULL CHECK (refusal_reason ~ '{SHORT_NAME_RE}'),
        error_code            text        NULL CHECK (error_code ~ '{SHORT_NAME_RE}'),
        from_status           text        NULL CHECK (from_status ~ '{SHORT_NAME_RE}'),
        to_status             text        NULL CHECK (to_status ~ '{SHORT_NAME_RE}'),
        row_version           integer     NULL CHECK (row_version >= 1),
        event_id              uuid        NULL,
        alert                 text        NULL CHECK (alert ~ '{SHORT_NAME_RE}'),
        CONSTRAINT audit_log_tenant_id_id_key UNIQUE (tenant_id, id),
        CONSTRAINT audit_log_tenant_event_key UNIQUE (tenant_id, event_id),
        CONSTRAINT audit_log_event_iff_applied CHECK ((outcome = 'applied') = (event_id IS NOT NULL)),
        CONSTRAINT audit_log_refusal_iff_refused CHECK (
            (outcome = 'refused') = (refusal_reason IS NOT NULL) AND (outcome = 'refused') = (error_code IS NOT NULL)),
        CONSTRAINT audit_log_event_fk FOREIGN KEY (tenant_id, event_id) REFERENCES domain_events (tenant_id, id)
    )""")
    x("CREATE INDEX audit_log_tenant_goal_idx ON audit_log (tenant_id, goal_id, occurred_at)")

    # -- row level security ----------------------------------------------------------------
    x("ALTER TABLE domain_events ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE domain_events FORCE ROW LEVEL SECURITY")
    x("""CREATE POLICY domain_events_tenant_isolation ON domain_events
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("ALTER TABLE consumer_inbox ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE consumer_inbox FORCE ROW LEVEL SECURITY")
    x("""CREATE POLICY consumer_inbox_tenant_isolation ON consumer_inbox
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE audit_log FORCE ROW LEVEL SECURITY")
    x("""CREATE POLICY audit_log_tenant_isolation ON audit_log
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")

    # -- backfill ----------------------------------------------------------------------------
    # The owner is bound by FORCE: without the two policies it sees 0 rows and copies nothing.
    # Foreign key validation is filtered by RLS too, so the FK alone would NOT notice. CHECK
    # validation reads every physical row: the marker column turns a missed row into an error.
    x("ALTER TABLE outbox_events ADD COLUMN m0003_copied boolean NULL")
    x("CREATE POLICY m0003_backfill ON outbox_events FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)")
    x("CREATE POLICY m0003_backfill ON domain_events FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)")
    x(f"""WITH copied AS (
            INSERT INTO domain_events ({ENVELOPE}) SELECT {ENVELOPE} FROM outbox_events RETURNING id)
        UPDATE outbox_events o SET m0003_copied = true FROM copied WHERE copied.id = o.id""")
    x("ALTER TABLE outbox_events ADD CONSTRAINT m0003_all_copied CHECK (m0003_copied IS TRUE)")
    x("""ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_in_ledger_fk
        FOREIGN KEY (tenant_id, id) REFERENCES domain_events (tenant_id, id)""")
    x("ALTER TABLE outbox_events DROP COLUMN m0003_copied")  # drops its CHECK as well
    x("DROP POLICY m0003_backfill ON outbox_events")
    x("DROP POLICY m0003_backfill ON domain_events")
    # Leftover check: nothing that opened the two tables to the owner may survive the copy.
    x("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_policies WHERE policyname LIKE 'm0003%')
           OR EXISTS (SELECT 1 FROM pg_constraint WHERE conname LIKE 'm0003%')
           OR EXISTS (SELECT 1 FROM pg_attribute WHERE attname LIKE 'm0003%' AND NOT attisdropped)
        THEN RAISE EXCEPTION '0003: a temporary copy object is left'; END IF;
    END $$""")

    # -- delivery receipt (SR-84). The CHECK reads every physical row, so a row that is already
    # published stops the migration: no receipt is ever invented for it.
    x("""ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_published_needs_receipt
        CHECK ((published_at IS NULL) = (delivered_by IS NULL))""")
    x("""ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_receipt_fk
        FOREIGN KEY (tenant_id, delivered_by, id) REFERENCES consumer_inbox (tenant_id, consumer, event_id)""")

    # -- the relay exception (D-26, D-48): the first policy gives access, the others only take away
    x("""CREATE POLICY outbox_events_relay ON outbox_events FOR ALL TO revenueos_relay
        USING (published_at IS NULL OR published_at = now())
        WITH CHECK (published_at IS NULL OR published_at = now())""")
    x("""CREATE POLICY outbox_events_relay_limit ON outbox_events AS RESTRICTIVE FOR ALL TO revenueos_relay
        USING (published_at IS NULL OR published_at = now())
        WITH CHECK (published_at IS NULL OR published_at = now())""")
    # SR-79: a quarantined row stays visible (the hold rule needs it) but cannot be updated again
    x("""CREATE POLICY outbox_events_relay_no_release ON outbox_events AS RESTRICTIVE FOR UPDATE TO revenueos_relay
        USING (quarantined_at IS NULL) WITH CHECK (true)""")
    # SR-85: one write cannot park an event for longer than 300 s
    x("""CREATE POLICY outbox_events_relay_bounded_wait ON outbox_events AS RESTRICTIVE FOR UPDATE TO revenueos_relay
        USING (true)
        WITH CHECK (next_attempt_at <= now() + interval '300 seconds'
            AND (claimed_until IS NULL OR claimed_until <= now() + interval '300 seconds'))""")
    # -- purge (D-37): same pattern
    x("""CREATE POLICY goal_requests_purge ON goal_requests FOR DELETE TO revenueos_purge
        USING (expires_at <= now())""")
    x("""CREATE POLICY goal_requests_purge_limit ON goal_requests AS RESTRICTIVE FOR DELETE TO revenueos_purge
        USING (expires_at <= now())""")

    for statement in _privileges(_app_role()):
        x(statement)


def downgrade() -> None:
    x = op.execute
    # CHECK validation reads every physical row, so these guards work although RLS hides rows
    # from the owner (a SELECT count(*) guard would always answer 0).
    x("ALTER TABLE audit_log ADD CONSTRAINT m0003_down_audit_empty CHECK (false)")
    x("ALTER TABLE consumer_inbox ADD CONSTRAINT m0003_down_inbox_empty CHECK (false)")  # covers every published row
    x("ALTER TABLE outbox_events ADD CONSTRAINT m0003_down_no_quarantine CHECK (quarantined_at IS NULL)")
    x("ALTER TABLE goals ADD CONSTRAINT m0003_down_no_goal_moved CHECK (status = 'accepted')")
    x("ALTER TABLE goal_requests DROP CONSTRAINT goal_requests_response_status_check")
    x("ALTER TABLE goal_requests ADD CONSTRAINT goal_requests_response_status_check CHECK (response_status = 202)")
    # SR-77: first the privilege, then the policies that limit it
    x("REVOKE DELETE ON goal_requests FROM revenueos_purge")
    x("DROP POLICY goal_requests_purge ON goal_requests")
    x("DROP POLICY goal_requests_purge_limit ON goal_requests")
    x("DROP POLICY outbox_events_relay ON outbox_events")
    x("DROP POLICY outbox_events_relay_limit ON outbox_events")
    x("DROP POLICY outbox_events_relay_no_release ON outbox_events")
    x("DROP POLICY outbox_events_relay_bounded_wait ON outbox_events")
    for statement in _privileges_of_0002(_app_role()):
        x(statement)
    x("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_in_ledger_fk")
    x("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk")
    x("DROP TABLE audit_log")
    x("DROP TABLE consumer_inbox")
    x("DROP TABLE domain_events")
    x("""ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_aggregate_version_key,
        DROP COLUMN claim_token, DROP COLUMN claimed_until, DROP COLUMN next_attempt_at,
        DROP COLUMN last_error_code, DROP COLUMN quarantined_at, DROP COLUMN quarantine_reason, DROP COLUMN delivered_by""")
    x("ALTER TABLE goals DROP CONSTRAINT m0003_down_no_goal_moved")
    x("ALTER TABLE goals DROP COLUMN interrupted_status, DROP COLUMN status_entered_at")


# Privileges: docs/architecture/S02_DB_RELAY_DESIGN.md section 1.2. The owner's default
# privileges give the runtime role three privileges on every new table, so they are taken
# away first.
def _privileges(app: str) -> list[str]:
    return [
        f"REVOKE SELECT, INSERT, UPDATE ON domain_events, consumer_inbox, audit_log FROM {app}",
        f"REVOKE INSERT ON outbox_events FROM {app}",
        f"GRANT INSERT ({ENVELOPE}) ON outbox_events TO {app}",
        f"GRANT SELECT, INSERT ON domain_events, consumer_inbox TO {app}",
        f"GRANT INSERT ON audit_log TO {app}",
        f"GRANT UPDATE ({GOAL_TRANSITION}) ON goals TO {app}",
        f"GRANT SELECT ({RELAY_READ}), UPDATE ({RELAY_WRITE}) ON outbox_events TO revenueos_relay",
    ]


def _privileges_of_0002(app: str) -> list[str]:
    return [
        f"REVOKE SELECT ({RELAY_READ}), UPDATE ({RELAY_WRITE}) ON outbox_events FROM revenueos_relay",
        f"REVOKE UPDATE ({GOAL_TRANSITION}) ON goals FROM {app}",
        f"REVOKE INSERT ({ENVELOPE}) ON outbox_events FROM {app}",
        f"GRANT INSERT ON outbox_events TO {app}",
    ]
