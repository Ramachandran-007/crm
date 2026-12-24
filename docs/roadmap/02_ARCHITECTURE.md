# Architecture roadmap: S02 design sketch and S03–S12 plan

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- **Author role:** Architecture Agent (blueprint §18.1). Nothing here is code, a migration, a test or a decision. SQL and YAML below are contract sketches for review.

## 1. Scope

**Covers:** (a) the contract-first design sketch for stage S02 "State and events" (blueprint §16.2: typed goal state machine, outbox relay, consumer dedupe, cancel/pause, event audit); (b) the architecture roadmap for S03–S12: new components, interfaces to freeze, ADR work, invariants; (c) the module and repository map; (d) the decisions that are expensive to reverse.

**Rests on:** blueprint §3 (containers, trust boundaries), §5 (ADRs), §9 (data model, envelope, lifecycles, transaction patterns), §10.1 (API), §15 (repository), §16 (stages, gates), §18 (work model); `docs/decisions/S01-ratified.md` (owner rulings); `docs/contracts/STATE_MACHINES.md`.

**Does not cover:** security test lists (the security reviewer writes them, D-07), UX, SRE runbooks, model evaluation, integrations detail, pricing. Sibling files in `docs/roadmap/` own those.

**Precedence.** `AGENTS.md` says the master blueprint wins a conflict and the conflict becomes an ADR question. The header of `S01-ratified.md` says that record wins "until the artifact is amended" and records blueprint conflicts "as explicit overrides". These two rules disagree with each other. This file follows `AGENTS.md`: every place where S01-ratified departs from the blueprint is listed in §4.1.12 as an ADR question to register, and the code keeps the ratified behaviour (it is the more restrictive in every listed case) until the owner rules.

## 2. Current state (read from the repository at `c9d6301`)

| Area | What exists | Where |
|---|---|---|
| Gate | S01 evidence recorded, **awaiting owner signature**; hosted CI has not run | `docs/evidence/S01_GATE.md` status line, §5, §7 |
| Workspace | uv workspace with three members: `packages/contracts` (0.3.2), `packages/persistence` (0.1.0), `apps/api` (0.1.0). No `apps/workers`, `apps/web`, `packages/domain` or any other §15.1 package | `pyproject.toml`, directory listing |
| State machine | `GoalStatus` (10 values incl. `paused_budget`), `GOAL_TRANSITIONS`, `can_transition` (pure, total, 100 pairs tested), `decide_paused_budget_exit` and helpers. It lives in the **contracts** package, not in `packages/domain` as §15.1 draws it | `packages/contracts/src/revenueos_contracts/lifecycle.py` |
| Transitions in code | **None.** The API only inserts `status='accepted'`. There is no command endpoint | `apps/api/src/revenueos_api/store.py`, `app.py` (routes: `POST /v1/goals`, `GET /v1/goals/{id}`, two health routes) |
| Events | `EventEnvelopeV1` with the §9.3 names plus `aggregate_type`; registry holds one event, `goal.created`, `event_version` 1 only; `OUTBOX_COLUMN_MAP` is 1:1 with the table | `packages/contracts/src/revenueos_contracts/events.py` |
| Tables | `tenants`, `goals`, `goal_requests`, `outbox_events`; all ENABLE + FORCE RLS with the NULLIF policy for USING and WITH CHECK | migrations `0001_a07_tenant_tables_rls.py`, `0002_goal_status_paused_budget.py` |
| `goals` columns | `status`, `row_version` (default 1), `updated_at` exist. **No** column stores the interrupted (previous) status or the time a status was entered | migration 0001 |
| `outbox_events` | Envelope columns plus `published_at`, `attempts`. Indexes: `(tenant_id, aggregate_type, aggregate_id)` (not unique) and `(tenant_id, occurred_at, id) WHERE published_at IS NULL`. **No** lease columns, **no** unique key on the aggregate version | migration 0001 |
| DB roles | Superuser (init only), `revenueos_owner` (migrate, seed), `revenueos_app` (API), test-only inspector. App rights: `tenants` SELECT; `goals`, `goal_requests`, `outbox_events` SELECT + INSERT. **No UPDATE or DELETE anywhere.** | `infra/local/db/init/10-roles-and-databases.sh`, migration 0001 `_privileges()`, `docs/architecture/A07_RLS_DESIGN.md` §2 |
| Role guard | `assert_db_role_safe` refuses superuser, BYPASSRLS, any membership, ownership, and the migration role | `packages/persistence/src/revenueos_persistence/roles.py` |
| Tenant context | `tenant_transaction()` is the only way to set `app.tenant_id` (transaction-local, bound parameter) | `packages/persistence/src/revenueos_persistence/tenancy.py` |
| Repositories | The goal SQL lives in `apps/api/src/revenueos_api/store.py`, not in `packages/persistence` | `store.py` |
| Event time | `goal.created` takes `occurred_at_utc` from the **application clock** (`GoalStore._clock`), not from database `now()` | `store.py` `_create_once` |
| Migration CI rule | Any migration containing `CREATE ROLE`, `ALTER ROLE`, `BYPASSRLS`, `SECURITY DEFINER`, `TO PUBLIC`, or `GRANT DELETE/TRUNCATE/ALL` fails CI | `tests/ci/check_migrations.py` |
| Outbound CI rule | Scans only `apps/api/src` for outbound client imports | `tests/ci/check_no_outbound.py` `DEFAULT_TARGETS` |
| ADRs | Eight files, all **Status: Proposed**, repo numbering differs from blueprint §5 (Q-01, D-24) | `docs/architecture/adr-001…008` |
| Open questions already registered for S02 | Q-10 (relay placement), Q-11 and Q-74 (relay role under FORCE RLS), Q-51 (tolerant consumers), Q-52 (§9.5 reading), Q-67 (purge role), Q-73 (UPDATE must exercise the policy path) | `docs/architecture/ADR_QUESTIONS.md` |

## 3. Gaps and risks, ranked

1. **No way to deliver events across tenants.** Every table is FORCE RLS and `tenants` itself is filtered by `id = app.tenant_id`, so the app role cannot even list tenants to iterate over them. A relay needs a defined RLS exception (Q-11, Q-74). Getting this wrong is a cross-tenant leak or a temptation to grant BYPASSRLS.
2. **Resume cannot be implemented as the contract is written.** `STATE_MACHINES.md` rule 5 says the interrupted phase "must be persisted. It must not be inferred", but no column stores it, and the table has no legal resume target for a goal paused while `accepted` or `awaiting_approval` (see §5.1.2).
3. **No uniqueness on `(aggregate, aggregate_version)`.** Nothing in the database stops two events claiming the same version, and the relay has no key to order by.
4. **Repositories sit inside `apps/api`.** S02 needs the same transition code in the API (commands) and in a worker (consumers). Without a shared package the logic gets copied.
5. **Owner ruling fixes "exactly three" role-named DSNs** (S01-ratified §8.2). A relay role needs a fourth. That amends a ratified ruling and needs the owner.
6. **Idempotency purge is not built.** `goal_requests.expires_at` exists, D-01 says retention is "enforced by a purge job", and no purge code exists. The purge needs DELETE, which the migration CI rule forbids granting (Q-67).
7. **ADR debt.** D-24 says blueprint ADR-009 and ADR-014 are written in S01 and 008 and 013 are time-boxed to S02. No such files exist in `docs/architecture/`. All eight existing ADRs are still Proposed, and parts of their text are stale against later rulings (adr-002 and adr-008 name `idempotency_conflict`; adr-006 shows `SET LOCAL` and the non-NULLIF policy; adr-008 says keys never expire).
8. **Outbound import scan will not see new packages** until its target list is extended (`apps/workers`, every new `packages/*`).
9. **No import-boundary check.** adr-002 recommends an import-linter rule; none exists in the repository.
10. **Frozen-record rule vs living contracts.** `docs/contracts/STATE_MACHINES.md` began as an S00 deliverable and was edited through contract 0.3.2. S01-ratified §8.6 freezes "S00 deliverables". Whether S02 may edit contract docs in place is not stated.

## 4. Plan by stage

### 4.1 S02 "State and events": contract-first design sketch

Entry condition: owner signs `S01_GATE.md` §7. Exit gate (blueprint §16.2): outbox crash recovery, invalid transition denied, dedupe under concurrency.

#### 4.1.1 Components and the database role of each

| Component | Process | Connects as | Rights it uses | Notes |
|---|---|---|---|---|
| Command endpoint `POST /v1/goals/{id}/commands` | `apps/api` | `revenueos_app` | new **column-level** UPDATE on `goals` (five columns, below); INSERT on `outbox_events`, idempotency table, `audit_log` | Tenant from the principal only, inside `tenant_transaction` |
| Transition service | library used by API and worker | caller's connection | same | One code path for every status change |
| Outbox relay | `apps/workers`, own process (Q-10 default) | **new role `revenueos_relay`** | SELECT on `outbox_events`; UPDATE on its bookkeeping columns only | Never sets `app.tenant_id`; holds no right on any other table |
| Consumer dispatcher and consumers | `apps/workers` (same process as the relay in S02) | `revenueos_app` | INSERT on `consumer_inbox`, plus what each consumer writes | Runs in `tenant_transaction(envelope.tenant_id)`; the tenant comes from the stored row, which RLS `WITH CHECK` validated at insert |
| Migrations, seed | CLI | `revenueos_owner` | unchanged | Creates no role |

**The app role gains no new class of right.** It gets no cross-tenant visibility, no DELETE, no DDL, no UPDATE on `outbox_events`. Its one new grant is `UPDATE (status, row_version, updated_at, status_entered_at, interrupted_status) ON goals`, which `A07_RLS_DESIGN.md` §2 already reserves for "a reviewed migration" in S02. Columns such as `tenant_id`, `original_intent`, `goal_spec`, `max_model_spend_minor` and `deadline` stay immutable at the privilege level. Per Q-73, this grant must make S01-SEC-04(b)/07(c) return rowcount 0 through the policy instead of 42501.

**A new relay role is needed.** Reasons: (1) the app role cannot see other tenants' rows and must not; (2) per-tenant iteration is impossible because `tenants` is not enumerable under RLS; (3) BYPASSRLS is refused by the startup guard and by the migration CI rule; (4) Q-11's registered default already says "dedicated relay DB role with SELECT/UPDATE on `outbox_events` only". Design:

- `revenueos_relay`: LOGIN, NOSUPERUSER, NOBYPASSRLS, NOINHERIT, no memberships, owns nothing. Created by the infra init script and, for existing volumes, by a recorded operator step (the Q-61 pattern), **never by a migration** (CI rule).
- Migration 0003 adds two policies scoped to that role only, and column-level grants:

```sql
CREATE POLICY outbox_events_relay_read ON outbox_events FOR SELECT TO revenueos_relay USING (true);
CREATE POLICY outbox_events_relay_mark ON outbox_events FOR UPDATE TO revenueos_relay
    USING (published_at IS NULL) WITH CHECK (true);
GRANT SELECT ON outbox_events TO revenueos_relay;
GRANT UPDATE (published_at, attempts, claim_token, claimed_until, next_attempt_at,
              last_error_code, dead_lettered_at) ON outbox_events TO revenueos_relay;
```

- The read policy is `USING (true)` and not `published_at IS NULL` because PostgreSQL also applies SELECT policies to the new row of an UPDATE that reads columns; a narrower read policy would reject the update that sets `published_at`. This is upstream-documented behaviour as the author recalls it; **unverified in this repository**, so the S02 security test list must prove it.
- New DSN `REVENUEOS_RELAY_DATABASE_URL` (role-named, per the §8.2 naming rule). The worker runs a relay variant of `assert_db_role_safe`: not the app role, not the migration role, plus a catalog check that the role has table privileges on `outbox_events` and nothing else. The **API refuses to start if the relay DSN is present in its environment**.
- Exposure: the relay reads every tenant's event rows. Event payloads hold references only (contract rule in `events.py`), so this is ids and types, not intent text or personal data. Every new payload model keeps that rule under a contract test.

#### 4.1.2 State table: every transition, and who may trigger it

Legend: **H** human command (capability `goal.command`); **A** human approval decision (`approval.decide`); **S** system actor, meaning deterministic service or workflow code acting on a verified event; **K** kill switch (system actor caused by an audited human action); **–** denied. The stage in brackets is where that trigger first exists. Allowed cells equal `GOAL_TRANSITIONS` exactly (36 pairs).

| From \ To | accepted | planning | running | awaiting_approval | paused | paused_budget | blocked | completed | failed | cancelled |
|---|---|---|---|---|---|---|---|---|---|---|
| **accepted** | – | S (S03) | – | – | H (S02), K (S07) | – | S (S04) | – | S (S03) | H (S02) |
| **planning** | – | – | S (S04) | – | H, K | S (S04) | S (S04) | – | S (S03) | H |
| **running** | – | – | – | S (S07) | H, K | S (S04) | S (S07) | S (S05/S08) | S (S03) | H |
| **awaiting_approval** | – | – | A (S07) | – | H, K | – | S (S07) | – | S (S07) | H |
| **paused** | – | H resume | H resume | – | – | – | S (S07) | – | S (S03) | H |
| **paused_budget** | – | H audited resume (S04) | H audited resume (S04) | – | – | – | – | – | – | H any time; S only when due (S04) |
| **blocked** | – | S or H clears (S04) | S or H clears (S04) | – | H, K | – | – | – | S (S03) | H |
| **completed / failed / cancelled** | – | – | – | – | – | – | – | – | – | – |

Rules that the matrix cannot show:

- **Agents trigger nothing.** `actor_type = agent` is refused for every pair. Agent output reaches the goal only as a system transition after deterministic validation (blueprint §9.1 "no direct LLM mutation"; `CAPABILITY_POLICY.md` §4 gives the agent D for `goal.command`).
- **Who may send commands** (`CAPABILITY_POLICY.md` §4): pause and cancel: `business_owner`, `enterprise_supervisor`, `security_compliance` (as a safety stop). Resume: `business_owner` for goals with no outbound scope (all S02 goals); `enterprise_supervisor` needs step-up, which `CAPABILITY_POLICY.md` §6 says is unavailable in S01–S08 (every A\* is effectively D), so it is **denied in S02**.
- **Resume goes only to the stored interrupted status.** `paused → planning` is legal only if the goal was `planning` when paused, and so on.
- **`paused_budget` exits** always go through `decide_paused_budget_exit(..., db_now=…)` with `db_now` read from `now()` in the same transaction: cancel only once the 7 × 24 h auto-cancel is due; an invalid stored previous state refuses resume, still allows cancel, and raises `PausedBudgetAlert.INVALID_PREVIOUS_STATE`; a goal is never permanently stuck (S01-ratified §8.4, §8.5). In S02 the state is not reachable through the product; S02 implements the human cancel path and the alert, and **refuses resume** because the budget and approver checks arrive in S04.
- **`completed`** needs a deterministic success predicate, never a model statement (blueprint §9.5).
- **S02 trigger set is closed:** `command_pause`, `command_resume`, `command_cancel`. Every other allowed cell is denied in S02 because no trigger for it is registered; later stages add triggers by contract bump.

The 64 denied pairs: 30 out of the three terminal states; 7 self-transitions of non-terminal states; 6 into `accepted`; 6 into `completed` from anything but `running`; 5 into `awaiting_approval` from anything but `running`; 4 into `paused_budget` from `accepted`, `awaiting_approval`, `paused`, `blocked`; 3 from `paused_budget` to `paused`, `blocked`, `failed`; and `accepted → running`, `awaiting_approval → planning`, `running → planning`.

**Hole in the current table (blueprint is silent).** A goal paused or blocked while `accepted` has no legal way back (`paused → accepted` is not allowed), and a goal paused while `awaiting_approval` can only resume to `running`, which would read as if the approval had been given. Proposed resolution under the open Q-52: add `paused|blocked → accepted` and `paused|blocked → awaiting_approval`, each legal only when it equals the stored interrupted status. Until the owner rules, the restrictive default applies: **resume is refused for goals interrupted in `accepted` or `awaiting_approval`; cancel stays available.**

#### 4.1.3 Transition protocol (one transaction, app role, tenant context set)

1. Read `now()` once; it is the event's `occurred_at_utc`, the new `status_entered_at`, and `db_now` for any `paused_budget` decision.
2. Read the goal row (tenant-scoped). Decide in pure code: `can_transition`, trigger allowed for the actor, interrupted-status rule, `paused_budget` decision.
3. Apply with one guarded statement; never a retry loop:

```sql
UPDATE goals SET status = :to, row_version = row_version + 1, updated_at = now(),
       status_entered_at = now(), interrupted_status = :interrupted
 WHERE tenant_id = :tenant AND id = :goal AND status = :expected_from AND row_version = :expected_version
RETURNING row_version;
```

4. Zero rows: re-read and answer 404 (absent or other tenant, same body), `version_conflict`, or `invalid_transition`. Nothing else is written except the audit row for the denial.
5. One row: insert the outbox event with `aggregate_version` = returned `row_version`, the idempotency record, and commit. No network call, model call or external effect inside the transaction (blueprint §8.1, §9.6).

#### 4.1.4 Command API contract (contract bump proposed as 0.4.0; names are for the domain agent to confirm)

- Request `GoalCommandV1`: `{"command": "pause" | "resume" | "cancel", "expected_row_version": <int>, "reason_code": <closed enum>}`. `extra="forbid"`. No free text, so nothing personal can reach events or logs. `Idempotency-Key` required.
- Response 200 `GoalCommandResultV1`: `{goal_id, command, status, row_version, event_id}`. A replay with the same key and fingerprint returns the stored original, whatever the goal's state is now.
- New `ErrorCode` values (D-03 allows additive codes): `invalid_transition` (409), `version_conflict` (409). Check order extends Q-71: routing → 413 → 415 → 401 → 403 → 429 → 422 parse → 409 idempotency → 422 validation → 404 → 409 `version_conflict` → 409 `invalid_transition`. Tenant status (403) is still checked before any idempotency lookup.
- New events: `goal.paused` (named in blueprint §9.3), `goal.resumed`, `goal.cancelled`, one shared payload `{goal_id, from_status, to_status, trigger, reason_code}`.

#### 4.1.5 Schema changes (one new migration; 0001 and 0002 stay untouched)

- `goals`: add `interrupted_status text NULL` (CHECK: one of `accepted`, `planning`, `running`, `awaiting_approval`; NOT NULL exactly when status is `paused`, `paused_budget` or `blocked`) and `status_entered_at timestamptz NOT NULL DEFAULT now()`. `status_entered_at` serves as the `paused_budget` entry time, so no per-state time column is needed.
- `outbox_events`: add `claim_token uuid NULL`, `claimed_until timestamptz NULL`, `next_attempt_at timestamptz NOT NULL DEFAULT now()`, `last_error_code text NULL` (short token, never message text), `dead_lettered_at timestamptz NULL`; add `UNIQUE (tenant_id, aggregate_type, aggregate_id, aggregate_version)`; add a relay index `(next_attempt_at, occurred_at, id) WHERE published_at IS NULL AND dead_lettered_at IS NULL`.
- New `consumer_inbox (tenant_id, consumer, event_id, processed_at, outcome)`, primary key `(tenant_id, consumer, event_id)`; app role SELECT + INSERT.
- New `audit_log` (append-only: app role SELECT + INSERT; no role has UPDATE or DELETE; never purged, D-23): actor, action, target, outcome, reason token, `source_event_id`, request id, database time; `UNIQUE (tenant_id, source_event_id)` where not null.
- New idempotency table for commands (see the open question on key namespace).
- All new tenant tables: `tenant_id NOT NULL`, composite keys, ENABLE + FORCE RLS, the D-05 policy. `OUTBOX_RELAY_COLUMNS` in the contracts package grows to match, so the existing column-map test keeps holding.

#### 4.1.6 Relay protocol: claim, lease, ack

All time comparisons use database `now()`; the relay host's clock is never read. Isolation READ COMMITTED.

**Claim** (one statement; a batch of heads of line):

```sql
WITH head AS (
  SELECT o.id FROM outbox_events o
   WHERE o.published_at IS NULL AND o.dead_lettered_at IS NULL
     AND o.next_attempt_at <= now()
     AND (o.claimed_until IS NULL OR o.claimed_until <= now())
     AND NOT EXISTS (SELECT 1 FROM outbox_events p
                      WHERE p.tenant_id = o.tenant_id AND p.aggregate_type = o.aggregate_type
                        AND p.aggregate_id = o.aggregate_id
                        AND p.aggregate_version < o.aggregate_version AND p.published_at IS NULL)
   ORDER BY o.occurred_at, o.id LIMIT :batch FOR UPDATE SKIP LOCKED)
UPDATE outbox_events o SET claim_token = :token, claimed_until = now() + :lease, attempts = o.attempts + 1
  FROM head WHERE o.id = head.id RETURNING <envelope columns>, o.attempts;
```

**Deliver:** rebuild `EventEnvelopeV1` from the row (validation failure is a rejection, never a guess) and hand it to the `EventSink` port. In S02 the only sink is the in-process consumer dispatcher (§4.1.7).

**Ack**, only after every subscribed consumer committed: `UPDATE … SET published_at = now(), claim_token = NULL, claimed_until = NULL WHERE id = :id AND claim_token = :token AND published_at IS NULL`. Zero rows means the lease was lost; log it and move on.

**Nack:** clear the claim, set `next_attempt_at = now() + backoff(attempts)` and `last_error_code`. At the attempt cap set `dead_lettered_at = now()` and raise an alert. **Crash:** nothing to clean up; the lease expires and another relay claims the row.

SQL-level invariants the tests must prove:

| # | Invariant | Enforced by |
|---|---|---|
| INV1 | Envelope columns are immutable | no role has UPDATE on them (column grants) |
| INV2 | No runtime role can DELETE or TRUNCATE `outbox_events`, `audit_log`, `consumer_inbox` | no grant; migration CI rule |
| INV3 | One event per aggregate version | the new UNIQUE key |
| INV4 | A row has a lease and a token together or neither; a published row has neither; a row is never both published and dead-lettered | CHECK constraints |
| INV5 | `published_at` is set once and only by the holder of the current token | ack predicate |
| INV6 | An event is not claimable while an earlier version of the same aggregate is unpublished | claim predicate |
| INV7 | The relay role reads and writes `outbox_events` only | grants + startup catalog check |
| INV8 | No event is lost: every committed row is eventually published or dead-lettered with an alert | lease expiry + cap |

#### 4.1.7 Consumer inbox and dedupe

- **Dedupe key: `(tenant_id, consumer, event_id)`.** `event_id` is the envelope id (outbox primary key).
- Handler transaction, as the app role in `tenant_transaction(envelope.tenant_id)`: `INSERT INTO consumer_inbox … ON CONFLICT DO NOTHING RETURNING`; no row returned means already processed, so acknowledge with no effect; otherwise apply the effect and commit both together. A concurrent duplicate blocks on the primary key until the first commits, then skips.
- Business keys back the inbox up (blueprint §9.6): transitions carry expected status and version; `audit_log` has its own unique `source_event_id`.
- A consumer rejects an unregistered `event_type` or unsupported `event_version` (blueprint §9.3). Whether it tolerates unknown additive fields is the open Q-51; default stays strict.
- **First consumer (proposal): `audit_recorder`**, one `audit_log` row per delivered event. S02 does **not** move goals `accepted → planning`: no planner or workflow exists, and D-10 forbids implying that planning started. S03's workflow starter takes that transition.

#### 4.1.8 Ordering and delivery guarantees

| Guarantee | Statement |
|---|---|
| Delivery | At least once. Effect once per `(tenant, consumer, event)`. |
| Per aggregate | Events reach each consumer in `aggregate_version` order: versions commit in order (the row lock on the goal), and INV6 holds later versions until earlier ones are acknowledged. |
| Across aggregates or tenants | No order guaranteed. Consumers must not assume one. |
| Poison event | Blocks only its own aggregate; other goals and tenants keep flowing. |
| Fairness | Global oldest-first in S02. Per-tenant fairness is an S10 concern (blueprint §13.2). |
| After S03 | When the sink signals Temporal, order is guaranteed up to "signal sent"; workflow code still drops stale versions by `aggregate_version`. |

#### 4.1.9 Envelope fields involved

`event_id` (dedupe key); `tenant_id` (consumer's tenant context); `aggregate_type`, `aggregate_id`, `aggregate_version` (ordering and uniqueness; equals `row_version` after the change); `event_type`, `event_version` (registry check); `occurred_at_utc` (database `now()` of the transition; `goal.created` uses the app clock today, see open questions); `correlation_id` (proposal: the goal's first correlation id, carried on every later event for that goal); `causation_id` (the event that caused a system transition; NULL for a human command); `actor_type`, `actor_id` (opaque, never an email); `trace_id` (request id); `payload` (references and enums only). Never published: the relay bookkeeping columns.

#### 4.1.10 Negative cases (the reviewer's list must cover at least these)

| Group | Case → required outcome |
|---|---|
| Transitions | TR1 each of the 64 denied pairs through the service → refused, row unchanged, no event, audit row. TR2 pause a paused goal with a new key → 409 `invalid_transition`. TR3 any command on a terminal goal → 409. TR4 unknown or mis-cased command, extra field, free-text reason → 422. TR5 agent actor on every pair → refused. TR6 a trigger not registered for S02 → refused. TR7 stale `expected_row_version` → 409 `version_conflict`. TR8 resume with a target other than the stored interrupted status → refused. TR9 resume of a goal interrupted in `accepted` or `awaiting_approval` → refused, cancel succeeds. |
| Concurrency | CC1 N identical pauses, same key → one transition, one event, N equal 200s. CC2 N pauses, different keys → one 200, the rest 409, `row_version` +1. CC3 pause races cancel → one winner, versions contiguous. CC4 fault after the goal UPDATE, before the outbox INSERT → both rolled back. CC5 second event with an existing aggregate version → unique violation. CC6 lock timeout → 503, nothing written. |
| Tenancy and privilege | PV1 tenant B commands tenant A's goal → 404 identical to absent, no change. PV2 app UPDATE with no tenant context → 0 rows. PV3 app UPDATE of `original_intent`, `tenant_id`, `deadline`, spend → 42501. PV4 app UPDATE or DELETE on `outbox_events`, `audit_log`, `consumer_inbox` → 42501. PV5 relay SELECT on `goals`, `tenants`, `goal_requests`, `audit_log`; relay UPDATE of `payload` or `tenant_id`; relay INSERT or DELETE → 42501. PV6 worker start with a relay DSN that is the app role, the migration role, a superuser, BYPASSRLS, a member of any role, an owner, or over-privileged → refuses. PV7 API start with the relay DSN in its environment → refuses. PV8 suspended tenant sends a command → 403 before any idempotency lookup. PV9 the new migration passes `check_migrations.py`. |
| Relay | RL1 kill after claim, before delivery → delivered after lease expiry, one effect. RL2 kill after consumer commit, before ack → redelivered, zero extra effect. RL3 kill after ack → not redelivered. RL4 two relays → no row held by both within a lease. RL5 slow delivery past the lease → stale ack changes 0 rows. RL6 database outage mid-batch → resumes, published count equals committed count. RL7 always-failing event → dead-lettered at the cap, alert, later versions of that goal held, other goals flow. RL8 relay host clock skewed by a day → same behaviour. RL9 relay down, events committed, database restarted on persistent storage → all delivered. RL10 unregistered type or version → rejected and dead-lettered. RL11 version 2 is never delivered before version 1. |
| Consumer | CN1 same event delivered N times at once → one inbox row, one effect. CN2 effect fails after the inbox insert → both rolled back. CN3 envelope whose payload points at another tenant's goal → RLS denies, dead-lettered. CN4 consumer for tenant A cannot write tenant B rows. |
| `paused_budget` | PB1 human cancel at any time, including an invalid stored status → allowed, alert raised. PB2 resume in S02 → refused. PB3 system or agent cancel before due → refused; app clock set far ahead changes nothing. PB4 resume once due → refused `auto_cancel_due`. |
| Audit and data | AU1 every denial has an audit row with a reason token. AU2 no intent text in events, audit or logs. AU3 audit rows cannot be changed or removed by any runtime role. |

#### 4.1.11 Evidence the S02 gate should require

Commit SHA; the appended ADR sections and registered question IDs; the reviewer's S02 security test list written before implementation (D-07); executed output for every case above in gate mode (a BLOCKED case fails, SR-06); a kill-based crash run for RL1–RL3 and RL9 on a throwaway PostgreSQL with persistent storage (the §8.5 pattern); role attribute and grant listings for `revenueos_app` and `revenueos_relay`; proof that a clean S01 gate still passes (no regression of A-01, A-03, A-06, A-07); hosted CI run; independent reviewer decision; owner teach-back and signature in `docs/evidence/S02_GATE.md`.

Dependencies on other areas: security (test list, relay-role review), reliability (relay backoff and alert thresholds), observability (outbox age and dead-letter signals), UX (pause/cancel wording and what "paused" discloses).

#### 4.1.12 Where S01-ratified and the blueprint disagree (S02-relevant)

Per `AGENTS.md` the blueprint wins and each line becomes an ADR question to register; the ratified behaviour stays in force meanwhile because it is the stricter one.

| Topic | Blueprint | S01-ratified |
|---|---|---|
| Goal states | §9.2, §9.5: nine states | Ten: adds `paused_budget` (§8) |
| Budget exhaustion | WF-13: "preserve workflow pending state… resume only after authorized budget change"; WF-10 lists exhausted budget as a pause trigger | §8.4, §8.5: separate state, human-only audited resume when budget is available, auto-cancel after 7 × 24 h on database time |
| Idempotency scope | §9.2: key `(tenant_id, principal_id, idempotency_key)` | D-01: `UNIQUE (tenant_id, idempotency_key)` |
| RLS policy form | §9.2: `current_setting(...)::uuid` | D-05: NULLIF form (the blueprint form failed closed-ness, A-07) |
| Tenant status | §9.2: includes `closed` | `active`, `suspended` only (Q-76) |
| Outbox index | §9.2: `(occurred_at, id)` unpublished | tenant-leading index; this file proposes a relay index close to the blueprint's |
| ADR numbering | §5: fourteen ADRs | D-24: repo numbering plus a mapping table |

### 4.2 S03–S12 architecture roadmap

| Stage | New components | Interfaces to freeze before work starts | ADR work |
|---|---|---|---|
| **S03 Durable workflows** | `packages/orchestrator` (`GoalWorkflow`, activities); Temporal worker in `apps/workers`; relay sink that starts or signals workflows; `workflow_starter` consumer (`accepted → planning`); local Temporal dev service with its own store | Transition service API and trigger enum; `EventSink` port; goal event registry; workflow ID scheme from `(tenant_id, goal_id)`; activity rule (tenant context re-verified per activity, no DB session in history, references only in payloads) | Append to adr-003 (IDs, versioning policy, queues) and adr-004 (sink change) |
| **S04 Model gateway and planner** | `packages/agents` (`ModelAgentAdapter` port, mock adapter); `packages/usage` (reservations, ledger, caps, `paused_budget` entry, auto-cancel job); first cut of `packages/policy` (tool authorization); `goal_plans`, `tasks` | Agent run contract (§6.2); plan schema; reserve/reconcile API; PDP `decide(request) → decision` shape; capability token shape | Append to adr-007 and adr-005; write blueprint ADR-014 (due before S04 per Q-01) and ADR-013; role for the cross-tenant auto-cancel job |
| **S05 Research** | `packages/evidence`; `packages/integrations` (research adapter on synthetic or allowlisted sources only, D-13); `industry_packs/`; `evals/`; `organizations`, `evidence_items` | Evidence record (source, captured-at, hash, trust, expiry); adapter protocol (§12.1) read operations; identity-resolution keys; pack manifest v1 | Write blueprint ADR-008 (packs); new ADR for the object store |
| **S06 PWA** | `apps/web`; SSE `GET /v1/goals/{id}/events`; conversations and messages; chat envelope (§10.4); STT adapter (mock) | OpenAPI for goals, commands, events, approvals, conversations; SSE cursor contract; session model (cookie or bearer, which decides CSRF) | Append to adr-001; new ADR for the SSE read path |
| **S07 Outbound sandbox and policy** | Full PDP (consent, suppression); `packages/actions` (intents, dispatches, §9.4 lifecycle); approvals API; sandbox email adapter; kill switches; reconciliation | Action state machine; approval contracts (v1 schemas exist); dispatch protocol and operation-key scheme; PDP input and decision schema; policy bundle format and signing | adr-005 must be Accepted before adapter code; write blueprint ADR-009; settle OPEN-08; second approver named (D-17) |
| **S08 Reply and scheduling** | Webhook ingress; `webhook_inbox` unique on `(tenant_id, provider, external_event_id)`; calendar sandbox adapter; meetings per D-15; reversal events | Webhook inbox contract; out-of-order arbitration rule; opt-out precedence; D-15 meeting record | New ADR: how an unauthenticated webhook resolves its tenant, and under which DB role (the second RLS exception); append to adr-004, adr-006 |
| **S09 Identity and isolation** | OIDC/SSO adapter replacing the synthetic token; step-up; memberships; tenant storage prefixes; retention and purge jobs; audit export; privacy workflow; admin plane (Q-17) | Principal contract (claims → tenant, roles, human identity); step-up assertion; audit export format; retention classes | Append to adr-006; new ADRs: identity and session, audit tamper evidence, admin plane |
| **S10 SRE and cloud** | `infra/terraform`; `packages/observability` complete; backup, restore, load and chaos harness | Topology; config and secret interface; health contract; SLO definitions; expand-contract migration policy | OPEN-04 (append to adr-003); region ADR (D-18); observability backend ADR |
| **S11 Restricted pilot** | No new architecture; audited switches for live channels and real sources | API v1, policy bundle, model and prompt versions all frozen | Append to adr-005 (sandbox-only → controlled live, blueprint ADR-009 reversal trigger) |
| **S12 Release review** | Silo profile decision (OPEN-09); pack guidelines | Everything above, versioned | Every ADR moved from Proposed to Accepted with a named approver, or explicitly superseded |

Gate evidence for every stage: the stage's negative cases executed in gate mode, a clean run of every earlier stage's gate, and the four invariants in §4.4 re-proved.

### 4.3 ADR register

Existing ADRs are S00 deliverables, so they change only by appended, dated sections (frozen-records rule).

| Repo ADR | Subject | Blueprint ADRs covered | Stages that reopen it |
|---|---|---|---|
| adr-001 | Conversational PWA | 001, 007 | S06, S09 |
| adr-002 | Python modular monolith, FastAPI | 002 | S02 (worker process, package rules, stale error code), S10 |
| adr-003 | Temporal | 004 | S03, S10 |
| adr-004 | PostgreSQL + transactional outbox | 003, 006 | **S02** (relay, leases, retention), S03, S08 |
| adr-005 | Policy/tool gateway | 005, 009, 011 | S04, S07, S11 |
| adr-006 | Tenant isolation | 010 | **S02** (first RLS exception; stale policy text), S08, S09, S12 |
| adr-007 | Model port | 012 (folded in) | S04, S05, S11 |
| adr-008 | Idempotency | 006 | **S02** (commands, namespace, D-23 retention, stale text), S07, S08 |

To write: blueprint ADR-008 (packs), 009 (sandbox-only outbound), 013 (human in the loop), 014 (PII-safe observability); and new for S02: background DB roles and RLS exceptions, goal commands and transitions, audit log, repository layout and import rules (blueprint §15.3 requires an ADR for layout changes).

### 4.4 Cross-stage invariants that must never regress

| Invariant | Test that keeps it true, at every gate |
|---|---|
| Tenant isolation under RLS | Every tenant table ENABLE + FORCE with the D-05 policy; no context → 0 rows and failed insert; no runtime role is superuser, BYPASSRLS, owner or member; each RLS exception is one named role with one table |
| Idempotency | Every state-changing POST needs a key; DB uniqueness decides races; every consumer has an inbox key; every external effect has a server-made operation key |
| No model-to-SQL write path | Model output is a typed proposal; only domain services write; agents hold no DB credential; no dynamic SQL |
| Every external effect through the gateway | Outbound client libraries importable only in `packages/integrations`; the import scan covers every package; PDP re-check just before dispatch |
| One writer per state machine | Status columns change only through the transition service, with an event in the same transaction |
| Database time for rules | Due dates, leases and windows use database `now()` |
| Fail closed | Unset environment means production; test-only capabilities refuse to start elsewhere; BLOCKED fails in gate mode |

### 4.5 Module and repository map

| Path | Exists | Holds | Arrives |
|---|---|---|---|
| `packages/contracts` | yes | Versioned Pydantic contracts, events, error codes, lifecycle tables. Keep `lifecycle` here (moving it breaks pinned consumers); record the difference from §15.1 in the layout ADR | S00 |
| `packages/persistence` | yes | Migrations, roles, tenancy, seed; **plus repositories** moved out of `apps/api/store.py`, outbox claim/ack SQL, inbox | S01; repositories S02 |
| `packages/domain` | no | Application services and pure decisions: transition service, command handlers, ports (`GoalRepository`, `OutboxWriter`, `AuditWriter`, `EventSink`, database clock) | S02 |
| `packages/observability` | no | The allow-listed JSON logger now in `apps/api/jsonlog.py`, shared with the worker; later tracing and metrics | S02 minimal, S10 full |
| `apps/api` | yes | Routes, auth, check order; thin over `packages/domain` | S01 |
| `apps/workers` | no | Relay loop, consumer dispatcher, consumers; Temporal workers from S03 | S02 |
| `packages/orchestrator` | no | Deterministic workflows and activities | S03 |
| `packages/agents`, `packages/usage`, `packages/policy` | no | Model port and mock; reservations and ledger; PDP | S04 |
| `packages/evidence`, `packages/integrations`, `industry_packs/`, `evals/` | no | Provenance; provider adapters and webhook verification; packs; datasets | S05 |
| `apps/web` | no | Vue PWA | S06 |
| `packages/actions` | no | Action intents and dispatcher | S07 |
| `packages/audit` | no | Export and tamper evidence, extracted from domain and persistence | S09 |
| `infra/terraform`, `docs/runbooks` | no | Cloud definitions; runbooks | S10 (runbooks from S02 for the relay) |

Dependency rules (to enforce with an import-boundary check in CI):

1. `contracts` imports nothing internal. `observability` imports nothing internal.
2. `domain` imports `contracts` only. No SQLAlchemy, FastAPI, Temporal, model SDK, HTTP client or cloud SDK (blueprint §15.2).
3. `persistence` implements `domain` ports. Migration files import neither `contracts` nor `domain` (frozen-snapshot rule already used in 0001 and 0002).
4. `policy`, `usage`, `evidence`, `audit`, `actions` import `contracts` and `domain`; `actions` may import `policy` ports. `integrations` implements `actions` and `evidence` ports and is the **only** place provider SDKs or HTTP clients may be imported. `agents` is the only place a model SDK may be imported. `orchestrator` and `apps/workers` are the only places `temporalio` may be imported; workflow modules import no persistence.
5. Nothing imports `apps/*`. Only `apps/api` imports FastAPI. `apps/api` never holds the relay DSN and never imports `integrations` or `agents`.
6. One process, one purpose-named DB role per connection pool; no pool is shared across roles.

### 4.6 Decisions that are expensive to reverse, ranked

| # | Decision | Why reversal is costly | Decide by |
|---|---|---|---|
| 1 | How background work crosses tenants: one narrow role and policy per job (relay now; purge, auto-cancel, webhook ingress later) | Every later job copies the pattern; a wrong first choice multiplies the leak surface | Before the S02 migration |
| 2 | Outbox as permanent ledger or as a queue with retention, and the event evolution rule (Q-51) | Audit, SSE and workflows all read it; deleting rows later breaks replay | Before S02 relay code |
| 3 | Per-aggregate version ordering with a unique key, one transition service | Workflows, SSE cursors and consumers assume it | S02 start |
| 4 | State set and resume semantics (Q-52, stored interrupted status) | A state change is a CHECK migration, a contract bump and every consumer | S02 start |
| 5 | Idempotency key namespace across endpoints | Public API behaviour; clients depend on it | Before the command endpoint ships |
| 6 | Workflow identity and what enters workflow history; who may signal | History compatibility makes changes slow; payload content is a privacy matter | Before the first S03 workflow |
| 7 | Package layout and import rules | Cost grows with every package added | S02 start |
| 8 | Audit record canonical form and tamper evidence | Rows are never edited or purged; a hash chain needs a fixed serialization from the first row | Form: before the first S02 audit row. Chain: no later than S09 |
| 9 | PDP interface, policy bundle format and signing | Every tool, approval and kill switch binds to it | First cut before S04; frozen before S07 |
| 10 | Reservation model for spend | Money correctness under concurrency; ledger rows are permanent | Before the first provider call in S04 |
| 11 | Principal contract: opaque principal vs human identity (D-17 compares humans) | Approvals and audit store it forever | Before S06/S07; provider at S09 |
| 12 | Action operation-key scheme | Provider-side dedupe cannot be re-keyed after sends | Before S07 |
| 13 | Temporal hosting, region, silo offering | Data residency and contracts | S10 (OPEN-04), before G5 (D-18), S12 (OPEN-09) |

Already decided and not to reopen: integer paise (D-22), integer-only JSON numbers (§8.2), UUIDv7 without sequences (D-19), RFC 8785 hashing (D-08).

## 5. First tickets (S02; start only after the S01 gate is signed)

Ticket labels are proposals. Before 003–005 start, the security reviewer writes the S02 security test list (D-07) and QA implements it; the implementer never writes its own security tests.

```yaml
issue_id: ROS-S02-001
objective: "Append S02 ADR sections and register the open questions of this file"
preconditions: ["S01_GATE.md §7 signed", "owner answers in section 7 of this file"]
owned_paths: ["docs/architecture/adr-004*", "docs/architecture/adr-006*", "docs/architecture/adr-008*", "docs/architecture/ (new ADR files; repo numbering continues after 008)", "docs/architecture/ADR_QUESTIONS.md"]
interfaces_to_preserve: ["frozen records: append dated sections only", "question IDs assigned only in ADR_QUESTIONS.md"]
constraints: ["design only", "no code", "blueprint wins a conflict; record it as a question"]
negative_tests: ["git diff on each existing ADR shows appended lines only"]
evidence_required: ["commit SHA", "diff output", "owner approval of each ADR section"]
done_when: "owner approves the relay role, the state-table resolution and the layout ADR"
```

```yaml
issue_id: ROS-S02-002
objective: "Contracts 0.4.0: goal commands, transition triggers, three goal events, two error codes, inbox and relay constants"
preconditions: ["ROS-S02-001 approved", "Q-52 ruled or restrictive default confirmed"]
owned_paths: ["packages/contracts/**", "docs/contracts/**"]
interfaces_to_preserve: ["GoalCreateV1", "GoalAcceptedV1", "GoalReadV1", "ErrorV1 existing codes", "revenueos.event.v1 goal.created", "GOAL_TRANSITIONS allowed set unless the owner amends it", "decide_paused_budget_exit signature"]
constraints: ["pure package: stdlib + pydantic", "no free-text field in any event payload", "additive only"]
negative_tests: ["all 64 denied pairs", "agent actor on every pair", "unregistered trigger", "payload with extra field", "unknown event_version rejected", "S01 contract suite unchanged and green"]
evidence_required: ["executed test output", "exported JSON Schemas", "backward-compatibility test output"]
done_when: "independent reviewer passes the contract suite and QA pins 0.4.0"
```

```yaml
issue_id: ROS-S02-003
objective: "Relay role, new migration, repositories in packages/persistence"
preconditions: ["ROS-S02-002 merged to the stage branch", "owner approved the fourth DSN", "S02 security test list issued"]
owned_paths: ["packages/persistence/**", "infra/local/**", "tests/ci/check_migrations.py (review only, no weakening)"]
interfaces_to_preserve: ["migrations 0001 and 0002 byte-identical", "tenant_transaction", "assert_db_role_safe", "three existing DSN names", "A-07 gate"]
constraints: ["no CREATE ROLE, BYPASSRLS, SECURITY DEFINER or GRANT DELETE in any migration", "app role gains only the five-column UPDATE on goals", "synthetic data only"]
negative_tests: ["PV2-PV6, PV9", "INV1-INV7", "downgrade refuses while data would be lost", "A-07 gate still passes"]
evidence_required: ["migrate-from-blank log", "role and grant listings", "gate-a07 output", "commit SHA"]
done_when: "security reviewer (not the implementer) approves roles, policies and grants"
```

```yaml
issue_id: ROS-S02-004
objective: "Transition service in packages/domain and POST /v1/goals/{id}/commands"
preconditions: ["ROS-S02-002", "ROS-S02-003"]
owned_paths: ["packages/domain/**", "apps/api/**"]
interfaces_to_preserve: ["POST /v1/goals", "GET /v1/goals/{id}", "ERROR_CHECK_ORDER prefix", "startup guard sequence"]
constraints: ["one transaction per command", "database now() for every time rule", "no network call in the transaction", "resume from paused_budget refused until S04"]
negative_tests: ["TR1-TR9", "CC1-CC6", "PV1, PV7, PV8", "PB1-PB4", "AU1-AU3"]
evidence_required: ["executed output in gate mode", "SQL showing one event per version", "fault-injection log for CC4"]
done_when: "reviewer reproduces the denial and concurrency cases; S01 gate re-run is clean"
```

```yaml
issue_id: ROS-S02-005
objective: "apps/workers: outbox relay, consumer dispatcher, consumer inbox, audit_recorder consumer"
preconditions: ["ROS-S02-003", "ROS-S02-004"]
owned_paths: ["apps/workers/**", "packages/observability/**", "tests/failure_injection/** (QA)", "tests/ci/check_no_outbound.py (extend targets)"]
interfaces_to_preserve: ["EventEnvelopeV1", "OUTBOX_COLUMN_MAP", "EventSink port", "no outbound client import anywhere"]
constraints: ["relay connects only as revenueos_relay", "consumers only as revenueos_app in tenant_transaction", "ack only after consumer commit", "no external effect of any kind"]
negative_tests: ["RL1-RL11", "CN1-CN4", "PV6"]
evidence_required: ["kill-based crash runs on a throwaway PostgreSQL with persistent storage", "published count equals committed count", "dead-letter and alert log sample"]
done_when: "outbox crash recovery, invalid transition denied and dedupe under concurrency are shown to the owner and S02_GATE.md is signed"
```

## 6. Needs owner authorization

| Item | Stage | Gate | Status today |
|---|---|---|---|
| Sign the S01 gate (precondition for all S02 work) | S01 | H3, G1 | pending |
| Add a fourth role-named DSN and the `revenueos_relay` role (amends S01-ratified §8.2) | S02 | H1 | not authorized |
| Change the allowed-transition set (resume to `accepted` / `awaiting_approval`) | S02 | H1 | not authorized |
| Merge any stage branch to `main` | every stage | stage gate | not authorized |
| Paid model spend through a real model adapter | S04 | H4 | not authorized |
| Real or unreviewed data sources; any real-source ingestion adapter | S05, S11 | G3, G5 (D-13) | not authorized |
| Accounts with external sandbox providers (email, calendar, STT) | S06–S08 | G4, H5 | not authorized; local mocks are |
| Naming a second approver for R3 work | before S07 | H2 (D-17) | not done |
| Real OIDC provider and a staging environment | S09 | H6 | not authorized |
| Any cloud provisioning, Temporal Cloud, region choice | S10 | H6 (D-18, OPEN-04) | not authorized |
| Independent penetration test and audit | S09, S12 | H6, H8 | not authorized |
| Real customer data, real campaign, real messages | S11 | H5, H7, G5 | not authorized |
| Production deployment and release | S12 | H8, G6 | not authorized |

## 7. Open questions for the owner

Existing IDs are cited where the question is already registered; new ones carry a slug only.

| Slug | Question | Recommended default |
|---|---|---|
| `relay-role-fourth-dsn` (Q-11, Q-74) | Approve a dedicated `revenueos_relay` role with its own policy on `outbox_events` and a fourth DSN? | Yes; no BYPASSRLS; API refuses to start if it holds that DSN |
| `resume-target-gap` (Q-52) | What is the resume target for goals interrupted in `accepted` or `awaiting_approval`? | Return to the stored status (four new cells); until ruled, refuse resume and allow cancel |
| `first-s02-consumer` | Does S02 consume `goal.created` into `accepted → planning`, or only record audit? | Audit only; S03 takes the transition when a workflow really starts |
| `precedence-rule` | `AGENTS.md` (blueprint wins) and the S01-ratified header (record wins) disagree. Which holds? | Ratified behaviour stays; each departure is registered as a question; the blueprint is amended by its owner |
| `contract-docs-frozen` | Are files under `docs/contracts/` frozen S00 deliverables or living versioned contracts? | Living, changed only with a contract version bump and a changelog entry |
| `idempotency-namespace` | Is an idempotency key unique per tenant across all endpoints, or per endpoint? | Per tenant across endpoints (strict reading of D-01), in one shared table for new endpoints |
| `outbox-retention` | Is `outbox_events` kept forever as the event ledger? | Yes until S09 retention work; no role gets DELETE |
| `tolerant-consumer` (Q-51) | May consumers ignore unknown additive fields? | No in S02; strict models, version bump for any change |
| `supervisor-resume-without-step-up` | `enterprise_supervisor` resume needs step-up, which does not exist yet | Denied until step-up exists |
| `dead-letter-requeue` | Who may requeue a dead-lettered event, and how? | Nobody in S02; design it with the admin plane (Q-17) |
| `deadline-passed` | What happens to a non-terminal goal when its deadline passes? Blueprint is silent | Nothing automatic in S02; decide with S03 timers |
| `system-cancel` | May a system actor cancel outside the `paused_budget` auto-cancel? | No; system uses `failed` |
| `goal-created-clock` | `goal.created` uses the app clock for `occurred_at_utc`; transitions will use database time | Move `goal.created` to database time in S02 |
| `audit-hash-chain` | Reserve tamper-evidence fields in `audit_log` now? | Fix the canonical row form now; add the chain by S09 |
| `purge-role` (Q-67) | How does the idempotency purge get DELETE when the CI rule forbids that grant in migrations? | A purge role granted by a recorded operator step, DELETE on that one table only |
| `overdue-adrs` | D-24 put blueprint ADR-009 and 014 in S01 and 008, 013 in S02; none exist | Write all four in ROS-S02-001 |
| `worker-holds-two-roles` | In S02 one worker process holds the relay and app DSNs | Accept for S02; split when S03 moves consumers into Temporal workers |

## 8. Sources

Repository paths read (commit `c9d6301`): `AGENTS.md`; `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (§3–§13, §15–§18, §22); `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`; `docs/decisions/S01-ratified.md`; `docs/contracts/STATE_MACHINES.md`, `README.md` (§5, §6), `schemas/` (listing); `docs/architecture/adr-001…008`, `ADR_QUESTIONS.md`, `A07_RLS_DESIGN.md` (§2, §10, §11), `API_DESIGN.md` (§1, §2), `C4.md`, `DEPLOYMENT_PROFILES.md` (search); `docs/security/CAPABILITY_POLICY.md` (§2–§4); `docs/evidence/S01_GATE.md` (status, §5, §7); `packages/contracts/src/revenueos_contracts/{lifecycle,events,errors,__init__}.py`; `packages/persistence/src/revenueos_persistence/{roles,tenancy,dsn,engine,ids}.py` and migrations `0001`, `0002`; `apps/api/src/revenueos_api/{store,capabilities}.py`, `app.py` (route list); `infra/local/db/init/10-roles-and-databases.sh`; `tests/ci/check_migrations.py`, `tests/ci/check_no_outbound.py`; `pyproject.toml`; `Makefile` (targets); `.github/CODEOWNERS`.

Not verified: nothing was executed (no tests, gates or containers were run, by instruction). PostgreSQL behaviours relied on in §4.1.1 and §4.1.6 (`FOR UPDATE SKIP LOCKED`, how policies combine per role, SELECT policies applying to an UPDATE's new row, column-level grants under RLS) are stated from upstream documentation as recalled, not from a run in this repository; the S02 test list must prove each. No web research was done.
