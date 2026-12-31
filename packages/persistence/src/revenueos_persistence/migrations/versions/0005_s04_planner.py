"""S04: runs, model calls, settlements, spend counters, plans, tool calls, decisions, and the agent role.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27

Design: docs/architecture/S04_PLANNER_DESIGN.md sections 5, 6, 7.3, 9.3, 14 and 16. Rulings: D-61
and section 2 (the rights of both roles, docs/decisions/S04-ratified.md); SR-122, SR-133, SR-142.

* The role revenueos_agent must exist first (operator step infra/local/s04-operator.sh
  before-migration). env.py refuses to migrate if it is missing or differs from the reviewed one.
* Eight new tables. Seven belong to a tenant. spend_months has no tenant: one row per month with one
  number, for the app role only.
* The agent role chooses the tenant setting itself, so the tenant policies are no limit for it. Each
  table it can read has a restrictive policy as well. What "open" means is written once, on
  agent_runs, and asks model_calls; the other tables ask whether there is a run that the role sees.
* Every limit is measured with clock_timestamp(), never now(): a transaction that is kept open would
  stop the clock. 450 s is the end time of a run, 150 s the limit of a call (design section 5.4).
* started_at, created_at and expires_at come from the defaults in every new table. No runtime role may
  write them: the limits of the agent role are calculated from those of runs and calls, and the others
  are evidence.

For authors: every policy below is one literal string, because tests/ci/check_migrations.py
compares its text with a reviewed list. Privileges are at the end of the file. This file is a
frozen snapshot: it imports nothing from the package.
"""

from __future__ import annotations

import re

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

# Section 2 of the decision record. role_catalog.py and check_migrations.py hold the same lists.
AGENT_RUNS = "tenant_id, goal_id, phase, run_no, agent, agent_version, model_id, prompt_revision, release_hash, expires_at"
AGENT_GOALS = "id, tenant_id, status, deadline, goal_type, goal_spec, original_intent"
AGENT_TENANTS = "id, status"
AGENT_PLANS = "tenant_id, goal_id, plan_no, plan"
AGENT_TOOLS = "tenant_id, goal_id, phase, run_no, tool, arguments, result"
AGENT_CLAIMS = "tenant_id, goal_id, phase, run_no, claimed_by, started_at, finished_at"
AGENT_FINISH = "finished_at, outcome, refusal_code, tokens_in, tokens_out, answer"
MONITOR_GOALS_NEW = "interrupted_status"
MONITOR_SETTLEMENTS = "tenant_id, goal_id, phase, run_no, outcome, created_at"
MONITOR_RUNS = "tenant_id, goal_id, phase, run_no, expires_at"

# The app role and the agent role claim a call with these columns only.
CLAIM = "tenant_id, goal_id, phase, run_no, claimed_by"
# Everything of a run except its two times.
RUN = (
    "tenant_id, goal_id, phase, run_no, agent, agent_version, model_id, prompt_revision, release_hash, rights, "
    "estimate_minor, day_start, month_start"
)
# The other four tables that only grow: everything except created_at (SR-145)
SETTLEMENT = "tenant_id, goal_id, phase, run_no, outcome, reserved_minor, charged_minor"
PLAN = "tenant_id, goal_id, plan_no, plan"
TOOL = "tenant_id, goal_id, phase, run_no, tool, arguments, result"
DECISION = (
    "tenant_id, goal_id, phase, run_no, decision_phase, decision, reason, tool, tier, actor_type, actor_id, "
    "on_behalf_of, policy_version, arguments_hash"
)

MAX_SAFE_INTEGER = 9007199254740991  # 2**53 - 1
# The programs measure the bytes they read: 16 KiB for an answer, 4 KiB for tool data. PostgreSQL measures
# its own text of the jsonb value, which has a space after each comma and colon. At worst (a list of
# single digits) that is half as long again, so these limits are the same two, times 1.5.
MAX_ANSWER_TEXT = 24576
MAX_TOOL_TEXT = 6144
OPAQUE_ID_RE = r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$"
VERSION_RE = r"^[a-z0-9][a-z0-9._:@-]{0,127}$"
SHA256_RE = r"^[0-9a-f]{64}$"
PHASE_RE = r"^(plan|task:([1-9]|1[0-2]):[1-3])$"
KEY_RE_0004 = r"^(planning:[1-9][0-9]{0,8}|step:[1-3]|failed:[1-9][0-9]{0,8})$"
KEY_RE = (
    r"^((planning|failed|plan_accepted|blocked|budget_paused|budget_expired):[1-9][0-9]{0,8}|step:[1-3]"
    r"|used:(plan|task:([1-9]|1[0-2]):[1-3]):[1-9][0-9]{0,2})$"
)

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

    # -- agent_runs: the permission for one model call, and the money reserved for it (sections 5.1, 7.2) --
    # expires_at stands before created_at: defaults are calculated in the order of the columns, so the
    # end time is never more than 450 s after created_at.
    x(f"""CREATE TABLE agent_runs (
        tenant_id        uuid        NOT NULL REFERENCES tenants (id),
        goal_id          uuid        NOT NULL,
        phase            text        NOT NULL CONSTRAINT agent_runs_phase_form CHECK (phase ~ '{PHASE_RE}'),
        run_no           integer     NOT NULL CONSTRAINT agent_runs_run_no_range CHECK (run_no BETWEEN 1 AND 999),
        agent            text        NOT NULL CONSTRAINT agent_runs_agent_values CHECK (
                             agent IN ('revenue_director', 'research', 'qualification')),
        agent_version    text        NOT NULL CHECK (agent_version ~ '{VERSION_RE}'),
        model_id         text        NOT NULL CHECK (model_id ~ '{VERSION_RE}'),
        prompt_revision  text        NOT NULL CHECK (prompt_revision ~ '{VERSION_RE}'),
        release_hash     text        NOT NULL CHECK (release_hash ~ '{SHA256_RE}'),
        rights           text[]      NOT NULL CONSTRAINT agent_runs_rights_values CHECK (
                             rights <@ ARRAY['goal.read', 'evidence.read'] AND cardinality(rights) <= 2),
        estimate_minor   bigint      NOT NULL CONSTRAINT agent_runs_estimate_range CHECK (
                             estimate_minor BETWEEN 1 AND {MAX_SAFE_INTEGER}),
        day_start        timestamptz NOT NULL,
        month_start      timestamptz NOT NULL,
        expires_at       timestamptz NOT NULL DEFAULT clock_timestamp() + interval '450 seconds',
        created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant_id, goal_id, phase, run_no),
        CONSTRAINT agent_runs_estimate_key UNIQUE (tenant_id, goal_id, phase, run_no, estimate_minor),
        CONSTRAINT agent_runs_goal_fk FOREIGN KEY (tenant_id, goal_id) REFERENCES goals (tenant_id, id),
        CONSTRAINT agent_runs_director_plans CHECK ((phase = 'plan') = (agent = 'revenue_director')),
        CONSTRAINT agent_runs_windows CHECK (month_start <= day_start),
        CONSTRAINT agent_runs_end_time CHECK (
            expires_at > created_at AND expires_at <= created_at + interval '450 seconds')
    )""")

    # -- model_calls: the claim is the permission to start, and the primary key lets it be used once ---
    # A refused answer leaves its code and never its text. A claim of the settlement stays empty.
    x(f"""CREATE TABLE model_calls (
        tenant_id     uuid        NOT NULL REFERENCES tenants (id),
        goal_id       uuid        NOT NULL,
        phase         text        NOT NULL,
        run_no        integer     NOT NULL,
        claimed_by    text        NOT NULL CONSTRAINT model_calls_claimed_by_values CHECK (
                          claimed_by IN ('agent', 'settlement')),
        started_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
        finished_at   timestamptz NULL,
        outcome       text        NULL CONSTRAINT model_calls_outcome_values CHECK (
                          outcome IN ('valid', 'invalid', 'stopped')),
        refusal_code  text        NULL,
        tokens_in     bigint      NULL CONSTRAINT model_calls_tokens_in_range CHECK (
                          tokens_in BETWEEN 0 AND {MAX_SAFE_INTEGER}),
        tokens_out    bigint      NULL CONSTRAINT model_calls_tokens_out_range CHECK (
                          tokens_out BETWEEN 0 AND {MAX_SAFE_INTEGER}),
        answer        jsonb       NULL CONSTRAINT model_calls_answer_size CHECK (
                          jsonb_typeof(answer) = 'object' AND octet_length(answer::text) <= {MAX_ANSWER_TEXT}),
        PRIMARY KEY (tenant_id, goal_id, phase, run_no),
        CONSTRAINT model_calls_run_fk FOREIGN KEY (tenant_id, goal_id, phase, run_no)
            REFERENCES agent_runs (tenant_id, goal_id, phase, run_no),
        CONSTRAINT model_calls_open_is_empty CHECK (
            (finished_at IS NULL) = (outcome IS NULL)
            AND (finished_at IS NOT NULL OR num_nonnulls(refusal_code, tokens_in, tokens_out, answer) = 0)),
        CONSTRAINT model_calls_settlement_is_empty CHECK (claimed_by = 'agent' OR finished_at IS NULL),
        CONSTRAINT model_calls_time_order CHECK (finished_at >= started_at),
        CONSTRAINT model_calls_answer_only_if_valid CHECK (
            (outcome IS NOT DISTINCT FROM 'valid') = (answer IS NOT NULL)),
        CONSTRAINT model_calls_refusal_code_if_invalid CHECK (
            (outcome IS NOT DISTINCT FROM 'invalid') = (refusal_code IS NOT NULL)),
        CONSTRAINT model_calls_refusal_code_values CHECK (refusal_code IN (
            'too_large', 'too_deep', 'not_json', 'duplicate_key', 'number_form', 'schema', 'task_numbers',
            'dependency_order', 'plan_too_deep', 'tool_not_allowed', 'budget_exceeds_goal', 'deadline_too_short',
            'context_too_large', 'model_error', 'model_timeout'))
    )""")

    # -- usage_settlements: what a run cost in the end (section 5.4) ------------------------------------
    # The row can neither hide nor invent an overrun, and none exists without the row in model_calls:
    # a settled run can therefore never be claimed.
    x(f"""CREATE TABLE usage_settlements (
        tenant_id       uuid        NOT NULL REFERENCES tenants (id),
        goal_id         uuid        NOT NULL,
        phase           text        NOT NULL,
        run_no          integer     NOT NULL,
        outcome         text        NOT NULL CONSTRAINT usage_settlements_outcome_values CHECK (
                            outcome IN ('measured', 'not_started', 'stopped', 'overrun', 'unknown')),
        reserved_minor  bigint      NOT NULL,
        charged_minor   bigint      NOT NULL CONSTRAINT usage_settlements_charged_range CHECK (
                            charged_minor BETWEEN 0 AND {MAX_SAFE_INTEGER}),
        created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant_id, goal_id, phase, run_no),
        CONSTRAINT settlement_of_its_reservation FOREIGN KEY (tenant_id, goal_id, phase, run_no, reserved_minor)
            REFERENCES agent_runs (tenant_id, goal_id, phase, run_no, estimate_minor),
        CONSTRAINT settlement_has_a_call FOREIGN KEY (tenant_id, goal_id, phase, run_no)
            REFERENCES model_calls (tenant_id, goal_id, phase, run_no),
        CONSTRAINT overrun_is_told CHECK ((outcome = 'overrun') = (charged_minor > reserved_minor)),
        CONSTRAINT usage_settlements_charge_rule CHECK (CASE outcome
            WHEN 'not_started' THEN charged_minor = 0
            WHEN 'stopped' THEN charged_minor = reserved_minor
            WHEN 'unknown' THEN charged_minor = reserved_minor
            ELSE true END)
    )""")

    # -- goal_plans, tool_calls, policy_decisions ------------------------------------------------------
    x(f"""CREATE TABLE goal_plans (
        tenant_id   uuid        NOT NULL REFERENCES tenants (id),
        goal_id     uuid        NOT NULL,
        plan_no     integer     NOT NULL CONSTRAINT goal_plans_plan_no_range CHECK (plan_no BETWEEN 1 AND 999),
        plan        jsonb       NOT NULL CONSTRAINT goal_plans_plan_size CHECK (
                        jsonb_typeof(plan) = 'object' AND octet_length(plan::text) <= {MAX_ANSWER_TEXT}),
        created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant_id, goal_id, plan_no),
        CONSTRAINT goal_plans_goal_fk FOREIGN KEY (tenant_id, goal_id) REFERENCES goals (tenant_id, id)
    )""")
    x(f"""CREATE TABLE tool_calls (
        tenant_id   uuid        NOT NULL REFERENCES tenants (id),
        goal_id     uuid        NOT NULL,
        phase       text        NOT NULL CONSTRAINT tool_calls_not_for_a_plan CHECK (phase <> 'plan'),
        run_no      integer     NOT NULL,
        tool        text        NOT NULL CONSTRAINT tool_calls_tool_values CHECK (
                        tool IN ('read_goal_summary', 'read_synthetic_accounts')),
        arguments   jsonb       NOT NULL CONSTRAINT tool_calls_arguments_size CHECK (
                        jsonb_typeof(arguments) = 'object' AND octet_length(arguments::text) <= {MAX_TOOL_TEXT}),
        result      jsonb       NOT NULL CONSTRAINT tool_calls_result_size CHECK (
                        jsonb_typeof(result) = 'object' AND octet_length(result::text) <= {MAX_TOOL_TEXT}),
        created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant_id, goal_id, phase, run_no),
        CONSTRAINT tool_calls_run_fk FOREIGN KEY (tenant_id, goal_id, phase, run_no)
            REFERENCES agent_runs (tenant_id, goal_id, phase, run_no)
    )""")
    # In S04 nothing above tier R0 can be recorded as permitted.
    x(f"""CREATE TABLE policy_decisions (
        tenant_id       uuid        NOT NULL REFERENCES tenants (id),
        goal_id         uuid        NOT NULL,
        phase           text        NOT NULL,
        run_no          integer     NOT NULL,
        decision_phase  text        NOT NULL CONSTRAINT policy_decisions_decision_phase_values CHECK (
                            decision_phase IN ('request', 'pre_dispatch')),
        decision        text        NOT NULL CONSTRAINT policy_decisions_decision_values CHECK (
                            decision IN ('allow', 'deny')),
        reason          text        NULL CONSTRAINT policy_decisions_reason_values CHECK (
                            reason IN ('run_not_valid', 'release_changed', 'goal_not_active', 'unknown_tool',
                                       'tier_not_allowed', 'not_permitted', 'bad_arguments')),
        tool            text        NULL CONSTRAINT policy_decisions_tool_values CHECK (
                            tool IN ('read_goal_summary', 'read_synthetic_accounts')),
        tier            text        NULL CONSTRAINT policy_decisions_tier_values CHECK (
                            tier IN ('R0', 'R1', 'R2', 'R3', 'R4')),
        actor_type      text        NOT NULL DEFAULT 'agent' CONSTRAINT policy_decisions_actor_type_values CHECK (
                            actor_type = 'agent'),
        actor_id        text        NOT NULL CHECK (actor_id ~ '{OPAQUE_ID_RE}'),
        on_behalf_of    text        NOT NULL CHECK (on_behalf_of ~ '{OPAQUE_ID_RE}'),
        policy_version  text        NOT NULL CHECK (policy_version ~ '{VERSION_RE}'),
        arguments_hash  text        NULL CHECK (arguments_hash ~ '{SHA256_RE}'),
        created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant_id, goal_id, phase, run_no, decision_phase),
        CONSTRAINT policy_decisions_run_fk FOREIGN KEY (tenant_id, goal_id, phase, run_no)
            REFERENCES agent_runs (tenant_id, goal_id, phase, run_no),
        CONSTRAINT policy_decisions_deny_has_reason CHECK ((decision = 'deny') = (reason IS NOT NULL)),
        CONSTRAINT policy_decisions_allow_is_r0 CHECK (
            decision = 'deny' OR (num_nulls(tool, tier, arguments_hash) = 0 AND tier = 'R0'))
    )""")

    # -- the two counters (sections 5.1 and 6). spend_months tells nothing about any one tenant ---------
    x(f"""CREATE TABLE spend_days (
        tenant_id     uuid        NOT NULL REFERENCES tenants (id),
        window_start  timestamptz NOT NULL,
        used_minor    bigint      NOT NULL DEFAULT 0 CONSTRAINT spend_days_used_range CHECK (
                          used_minor BETWEEN 0 AND {MAX_SAFE_INTEGER}),
        PRIMARY KEY (tenant_id, window_start)
    )""")
    x(f"""CREATE TABLE spend_months (
        window_start  timestamptz PRIMARY KEY,
        used_minor    bigint      NOT NULL DEFAULT 0 CONSTRAINT spend_months_used_range CHECK (
                          used_minor BETWEEN 0 AND {MAX_SAFE_INTEGER})
    )""")

    # One row per calendar day of a tenant and per calendar month, whatever the zone. Two processes with
    # different zones (REVENUEOS_SPEND_WINDOW_TZ) would otherwise count in two rows and spend the cap twice;
    # now the second one gets a unique violation. The shift moves the start of a local day into the UTC day
    # of the same date, and is then rounded down. Offsets go from -12 to +14 h, so no shift fits all: 13:45 h
    # fits those above -10:15 up to +13:45, and no zone that changes its clock today crosses that border (with
    # 12 h, New Zealand would have two days with one key). 15 days fit every month and every offset, and a
    # reservation books both rows in one transaction, so the month refuses the pairs that the day misses.
    x("""CREATE UNIQUE INDEX spend_days_one_zone ON spend_days (tenant_id,
        date_trunc('day', (window_start AT TIME ZONE 'UTC') + interval '13 hours 45 minutes'))""")
    x("""CREATE UNIQUE INDEX spend_months_one_zone ON spend_months (
        date_trunc('month', (window_start AT TIME ZONE 'UTC') + interval '15 days'))""")

    # -- new columns and the wider operation keys ------------------------------------------------------
    # requested_roles: what the token of the person said when the goal was made (section 7.3). NULL for a
    # goal from before S04.
    x("""ALTER TABLE goals ADD COLUMN requested_roles text[] NULL CONSTRAINT goals_requested_roles_values CHECK (
        requested_roles <@ ARRAY['agent', 'business_owner', 'enterprise_supervisor', 'platform_sre',
                                 'security_compliance'] AND cardinality(requested_roles) <= 5)""")
    # effect_lock can hold one value only. The right to update it changes nothing, but PostgreSQL permits
    # FOR SHARE only to a role that has such a right (section 9.3, SR-122).
    x("""ALTER TABLE tenants ADD COLUMN effect_lock boolean NOT NULL DEFAULT false
        CONSTRAINT tenants_effect_lock_unused CHECK (NOT effect_lock)""")
    x("ALTER TABLE goal_operations DROP CONSTRAINT goal_operations_key_form")
    x(f"ALTER TABLE goal_operations ADD CONSTRAINT goal_operations_key_form CHECK (operation_key ~ '{KEY_RE}')")

    # -- row security: enabled and forced on every new table --------------------------------------------
    x("ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE agent_runs FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE model_calls ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE model_calls FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE usage_settlements ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE usage_settlements FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE goal_plans ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE goal_plans FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE tool_calls ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE tool_calls FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE policy_decisions ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE policy_decisions FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE spend_days ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE spend_days FORCE ROW LEVEL SECURITY")
    x("ALTER TABLE spend_months ENABLE ROW LEVEL SECURITY")
    x("ALTER TABLE spend_months FORCE ROW LEVEL SECURITY")

    x("""CREATE POLICY agent_runs_tenant_isolation ON agent_runs
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("""CREATE POLICY model_calls_tenant_isolation ON model_calls
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("""CREATE POLICY usage_settlements_tenant_isolation ON usage_settlements
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("""CREATE POLICY goal_plans_tenant_isolation ON goal_plans
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("""CREATE POLICY tool_calls_tenant_isolation ON tool_calls
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("""CREATE POLICY policy_decisions_tenant_isolation ON policy_decisions
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    x("""CREATE POLICY spend_days_tenant_isolation ON spend_days
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)""")
    # No tenant, so no tenant policy. Every other role sees nothing, even with a right given by mistake.
    x("CREATE POLICY spend_months_app ON spend_months FOR ALL TO revenueos_app USING (true) WITH CHECK (true)")

    # -- the agent role (SR-133, SR-142). RESTRICTIVE: joined to the tenant policy with AND ---------------
    x("""CREATE POLICY agent_runs_agent_open ON agent_runs AS RESTRICTIVE FOR ALL TO revenueos_agent
        USING (expires_at > clock_timestamp() AND NOT EXISTS (
            SELECT 1 FROM model_calls c
             WHERE c.tenant_id = agent_runs.tenant_id AND c.goal_id = agent_runs.goal_id
               AND c.phase = agent_runs.phase AND c.run_no = agent_runs.run_no
               AND (c.finished_at IS NOT NULL OR c.claimed_by <> 'agent'
                    OR c.started_at <= clock_timestamp() - interval '150 seconds')))""")
    x("""CREATE POLICY goals_agent_open ON goals AS RESTRICTIVE FOR ALL TO revenueos_agent
        USING (EXISTS (SELECT 1 FROM agent_runs r WHERE r.tenant_id = goals.tenant_id AND r.goal_id = goals.id))""")
    x("""CREATE POLICY tenants_agent_open ON tenants AS RESTRICTIVE FOR ALL TO revenueos_agent
        USING (EXISTS (SELECT 1 FROM agent_runs r WHERE r.tenant_id = tenants.id))""")
    x("""CREATE POLICY goal_plans_agent_open ON goal_plans AS RESTRICTIVE FOR ALL TO revenueos_agent
        USING (EXISTS (SELECT 1 FROM agent_runs r
                        WHERE r.tenant_id = goal_plans.tenant_id AND r.goal_id = goal_plans.goal_id))""")
    x("""CREATE POLICY tool_calls_agent_open ON tool_calls AS RESTRICTIVE FOR ALL TO revenueos_agent
        USING (EXISTS (SELECT 1 FROM agent_runs r
                        WHERE r.tenant_id = tool_calls.tenant_id AND r.goal_id = tool_calls.goal_id))""")
    x("""CREATE POLICY model_calls_agent_recent ON model_calls AS RESTRICTIVE FOR SELECT TO revenueos_agent
        USING (started_at > clock_timestamp() - interval '450 seconds')""")
    x("""CREATE POLICY model_calls_agent_claim ON model_calls AS RESTRICTIVE FOR INSERT TO revenueos_agent
        WITH CHECK (claimed_by = 'agent' AND EXISTS (
            SELECT 1 FROM agent_runs r
             WHERE r.tenant_id = model_calls.tenant_id AND r.goal_id = model_calls.goal_id
               AND r.phase = model_calls.phase AND r.run_no = model_calls.run_no
               AND r.expires_at >= clock_timestamp() + interval '150 seconds'))""")
    x("""CREATE POLICY model_calls_agent_once ON model_calls AS RESTRICTIVE FOR UPDATE TO revenueos_agent
        USING (finished_at IS NULL AND claimed_by = 'agent'
               AND started_at > clock_timestamp() - interval '150 seconds')
        WITH CHECK (finished_at IS NOT NULL AND finished_at BETWEEN started_at AND clock_timestamp()
                    AND outcome IS NOT NULL)""")

    # -- the monitor on its two new tables: the same three policies as in 0004 ----------------------------
    x("CREATE POLICY agent_runs_monitor ON agent_runs FOR SELECT TO revenueos_monitor USING (true)")
    x("""CREATE POLICY agent_runs_monitor_limit ON agent_runs AS RESTRICTIVE FOR ALL TO revenueos_monitor
        USING (true) WITH CHECK (false)""")
    x("""CREATE POLICY agent_runs_monitor_no_delete ON agent_runs AS RESTRICTIVE FOR DELETE TO revenueos_monitor
        USING (false)""")
    x("CREATE POLICY usage_settlements_monitor ON usage_settlements FOR SELECT TO revenueos_monitor USING (true)")
    x("""CREATE POLICY usage_settlements_monitor_limit ON usage_settlements AS RESTRICTIVE FOR ALL TO revenueos_monitor
        USING (true) WITH CHECK (false)""")
    x("""CREATE POLICY usage_settlements_monitor_no_delete ON usage_settlements AS RESTRICTIVE
        FOR DELETE TO revenueos_monitor USING (false)""")

    for statement in _privileges(_app_role()):
        x(statement)


def downgrade() -> None:
    x = op.execute
    x("SET LOCAL lock_timeout = '5s'")
    # CHECK validation reads every physical row, so these guards work although RLS hides rows from the
    # owner. The S03 programs know neither the new states nor the new events, and money that was spent
    # must not disappear. (A new operation key is refused below, when the old CHECK comes back.)
    x("ALTER TABLE agent_runs ADD CONSTRAINT m0005_down_no_run CHECK (false)")
    x("ALTER TABLE model_calls ADD CONSTRAINT m0005_down_no_call CHECK (false)")
    x("ALTER TABLE usage_settlements ADD CONSTRAINT m0005_down_no_settlement CHECK (false)")
    x("ALTER TABLE goal_plans ADD CONSTRAINT m0005_down_no_plan CHECK (false)")
    x("ALTER TABLE tool_calls ADD CONSTRAINT m0005_down_no_tool_call CHECK (false)")
    x("ALTER TABLE policy_decisions ADD CONSTRAINT m0005_down_no_decision CHECK (false)")
    x("ALTER TABLE spend_days ADD CONSTRAINT m0005_down_no_day CHECK (false)")
    x("ALTER TABLE spend_months ADD CONSTRAINT m0005_down_no_month CHECK (false)")
    x("""ALTER TABLE goals ADD CONSTRAINT m0005_down_no_new_state
        CHECK (status NOT IN ('running', 'blocked', 'paused_budget')
               AND coalesce(interrupted_status, '') NOT IN ('running', 'blocked'))""")
    x("""ALTER TABLE domain_events ADD CONSTRAINT m0005_down_no_new_event
        CHECK (event_type NOT IN ('goal.plan_accepted', 'goal.blocked', 'goal.budget_paused', 'goal.budget_expired'))""")
    # Two event types of S02 and S03 that can now start from a new state
    x("""ALTER TABLE domain_events ADD CONSTRAINT m0005_down_no_new_origin
        CHECK ((event_type = 'goal.resumed' AND payload ->> 'from_status' = 'paused_budget'
                OR event_type = 'goal.failed' AND payload ->> 'from_status' IN ('running', 'blocked')) IS NOT TRUE)""")
    x("ALTER TABLE goals DROP CONSTRAINT m0005_down_no_new_state")
    x("ALTER TABLE domain_events DROP CONSTRAINT m0005_down_no_new_event, DROP CONSTRAINT m0005_down_no_new_origin")

    # First the privileges, then the policies that limit them (SR-77)
    app = _app_role()
    x(f"REVOKE SELECT ({AGENT_GOALS}) ON goals FROM revenueos_agent")
    x(f"REVOKE SELECT ({AGENT_TENANTS}) ON tenants FROM revenueos_agent")
    x(f"REVOKE SELECT ({MONITOR_GOALS_NEW}) ON goals FROM revenueos_monitor")
    x(f"REVOKE UPDATE (effect_lock) ON tenants FROM {app}")
    x("DROP POLICY goals_agent_open ON goals")
    x("DROP POLICY tenants_agent_open ON tenants")
    # Each new table takes its own privileges and policies with it; first the tables that point to others.
    # A policy of agent_runs asks model_calls, so it goes before that table.
    x(f"REVOKE SELECT ({AGENT_RUNS}) ON agent_runs FROM revenueos_agent")
    x(f"REVOKE SELECT ({AGENT_CLAIMS}), INSERT ({CLAIM}), UPDATE ({AGENT_FINISH}) ON model_calls FROM revenueos_agent")
    x(f"REVOKE SELECT ({AGENT_PLANS}) ON goal_plans FROM revenueos_agent")
    x(f"REVOKE SELECT ({AGENT_TOOLS}) ON tool_calls FROM revenueos_agent")
    x("DROP POLICY agent_runs_agent_open ON agent_runs")
    x("DROP POLICY model_calls_agent_claim ON model_calls")
    x("DROP TABLE usage_settlements")
    x("DROP TABLE policy_decisions")
    x("DROP TABLE tool_calls")
    x("DROP TABLE goal_plans")
    x("DROP TABLE model_calls")
    x("DROP TABLE agent_runs")
    x("DROP TABLE spend_days")
    x("DROP TABLE spend_months")
    x("ALTER TABLE goal_operations DROP CONSTRAINT goal_operations_key_form")
    x(f"ALTER TABLE goal_operations ADD CONSTRAINT goal_operations_key_form CHECK (operation_key ~ '{KEY_RE_0004}')")
    x("ALTER TABLE tenants DROP COLUMN effect_lock")
    x("ALTER TABLE goals DROP COLUMN requested_roles")


# The owner's default privileges give the app role three privileges on every new table, UPDATE among
# them, so they are taken away first.
def _privileges(app: str) -> list[str]:
    return [
        f"REVOKE SELECT, INSERT, UPDATE ON agent_runs, model_calls, usage_settlements, goal_plans, tool_calls, "
        f"policy_decisions, spend_days, spend_months FROM {app}",
        f"GRANT SELECT, INSERT ({RUN}) ON agent_runs TO {app}",
        f"GRANT SELECT, INSERT ({CLAIM}) ON model_calls TO {app}",
        f"GRANT SELECT, INSERT ({SETTLEMENT}) ON usage_settlements TO {app}",
        f"GRANT SELECT, INSERT ({PLAN}) ON goal_plans TO {app}",
        f"GRANT SELECT, INSERT ({TOOL}) ON tool_calls TO {app}",
        f"GRANT SELECT, INSERT ({DECISION}) ON policy_decisions TO {app}",
        f"GRANT SELECT, INSERT (tenant_id, window_start), UPDATE (used_minor) ON spend_days TO {app}",
        f"GRANT SELECT, INSERT (window_start), UPDATE (used_minor) ON spend_months TO {app}",
        f"GRANT UPDATE (effect_lock) ON tenants TO {app}",
        f"GRANT SELECT ({AGENT_RUNS}) ON agent_runs TO revenueos_agent",
        f"GRANT SELECT ({AGENT_GOALS}) ON goals TO revenueos_agent",
        f"GRANT SELECT ({AGENT_TENANTS}) ON tenants TO revenueos_agent",
        f"GRANT SELECT ({AGENT_PLANS}) ON goal_plans TO revenueos_agent",
        f"GRANT SELECT ({AGENT_TOOLS}) ON tool_calls TO revenueos_agent",
        f"GRANT SELECT ({AGENT_CLAIMS}), INSERT ({CLAIM}), UPDATE ({AGENT_FINISH}) ON model_calls TO revenueos_agent",
        f"GRANT SELECT ({MONITOR_GOALS_NEW}) ON goals TO revenueos_monitor",
        f"GRANT SELECT ({MONITOR_SETTLEMENTS}) ON usage_settlements TO revenueos_monitor",
        f"GRANT SELECT ({MONITOR_RUNS}) ON agent_runs TO revenueos_monitor",
    ]
