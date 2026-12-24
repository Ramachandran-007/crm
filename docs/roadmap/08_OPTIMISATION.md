# 08 Optimisation: performance, cost and efficiency

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- **Measurements in this document: none.** No service was started, no test suite or benchmark was run. Every statement about speed is "from reading the code, not measured". Counts of statements and indexes are read from source files and are to be confirmed by the first baseline run (§5.2).

## 1. Scope

This area covers how fast and how cheaply the system does its work, and how fast the team gets feedback:

- request and database efficiency (statements, transactions, indexes, pooling, RLS cost);
- database scaling for the event, outbox, idempotency and audit tables;
- model cost engineering for S04/S05, designed against the mock adapter;
- gate and CI running time;
- front-end performance budgets for S06.

It rests on blueprint §9 (data model), §13.2-13.3 (scalability, SLO proposals), §14 (evaluation and cost), §17.2 ("Performance: load profile, measured p50/p95/p99, capacity headroom") and §17.4 (gate evidence has a "Cost and performance measurements" line).

It does not cover: availability and recovery (reliability area), metric and trace plumbing (observability area), security review of any role or policy change (security area), or the UX behaviour itself (UX area). Where a proposal here needs one of those, it is listed as a dependency.

The rule for this whole area: **measure first, then change.** Nothing in the S01 request path changes before the S01 gate is signed, and nothing changes after it without a baseline that shows the cost.

## 2. Current state (S00/S01)

### 2.1 What exists

| Item | Where | Note |
|---|---|---|
| Request path | `apps/api/src/revenueos_api/app.py`, `store.py` | Sync SQLAlchemy calls run in Starlette's thread pool (`run_in_threadpool`). One uvicorn process (`cli.py`, no worker count). |
| Tenant transaction | `packages/persistence/src/revenueos_persistence/tenancy.py` | `set_config('app.tenant_id', :id, true)`: transaction-local. Reads the prior value first and refuses a leaked one. |
| Engine and pool | `packages/persistence/src/revenueos_persistence/engine.py` | psycopg 3, `pool_size` default 5 (`REVENUEOS_DB_POOL_SIZE`), `max_overflow=0`, `pool_pre_ping=True`, `lock_timeout` 5000 ms passed as a startup option, checkout listener that discards a connection with a leaked tenant. No `pool_timeout` is set, so SQLAlchemy's default applies. No `statement_timeout` or idle-in-transaction timeout found in `apps/api`, `packages/persistence` or `infra/local/db/init`. |
| Schema and indexes | `migrations/versions/0001_a07_tenant_tables_rls.py`, `0002_goal_status_paused_budget.py` | Four tables, all FORCE RLS, all indexes tenant-leading (also stated in `docs/architecture/A07_RLS_DESIGN.md` §3). |
| Access log | `app.py` `RequestContextMiddleware` | One JSON record per request with `duration_ms`. This is the only timing signal today. |
| SLO proposals | blueprint §13.3 | Goal acceptance p95 ≤ 800 ms under an agreed reference load; chat first acknowledgment ≤ 2 s p95. Proposals, not achieved. |
| Load testing | none | `docs/evidence/S01_TEST_PLAN.md` line 33 puts load/SLO out of scope for S01. Blueprint §4 names "k6 or Locust"; neither is installed. |
| Gate and CI | `Makefile`, `infra/local/gate-*.sh`, `.github/workflows/ci.yml`, `tests/ci/check_gate_report.py` | Seven CI jobs. The S01 gate requires `passed >= S01_MIN_PASSED` (1286) and exactly the named exclusions. |
| Spend caps | `docs/decisions/S01-ratified.md` §8 (Q-70), §8.4 (Q-85, Q-86, Q-87) | Hard caps ₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global, in integer paise; reserve before each provider call, reconcile after. Enforcement is S04. |

### 2.2 Hot paths, read from the code (not measured)

**Fixed cost of one `tenant_transaction(engine, ...)` on a reused pooled connection: 8 round trips before any work.** Sources: `engine.py`, `tenancy.py`, SQLAlchemy 2.1.10 `pool/base.py` (pre-ping runs before the checkout event), psycopg 3.3.10 `_connection_base.py` (`BEGIN` is sent as its own command).

| # | Statement | Issued by |
|---|---|---|
| 1-2 | `BEGIN`, `SELECT 1` | `pool_pre_ping` (skipped on a brand-new connection) |
| 3-4 | `SELECT current_setting('app.tenant_id', true)`, `ROLLBACK` | checkout listener `_no_leaked_tenant` |
| 5-7 | `BEGIN`, `SELECT current_setting(...)`, `SELECT set_config(...)` | `tenancy._apply` |
| 8 | `COMMIT` | end of the context manager |

**Per request** (work statements in brackets; total = 8 x transactions + work):

| Request | Transactions | Work statements | Round trips |
|---|---|---|---|
| `POST /v1/goals`, new goal | 3 (status; idempotency lookup; write) | 6 [tenant status; lookup; tenant status again, insert `goal_requests`, insert `goals`, insert `outbox_events`] | 30 |
| `POST`, replay or conflict found at step 7 | 2 | 2 | 18 |
| `POST`, loser of a same-key race | 3 | 5 | 29 |
| `POST`, 422 at step 8 (validation) | 2 | 2 | 18 |
| `POST` or `GET`, 403 / unknown tenant / 422 at step 6 | 1 | 1 | 9 |
| `GET /v1/goals/{id}`, hit or miss | 2 (status; read) | 2 | 18 |
| 413, 415, 401 from the token itself | 0 | 0 | 0 |
| `GET /health/ready` | 0 tenant transactions | `SELECT 1` | 7 |

Other points, all from reading the code:

- **Connection handling.** A request never holds more than one pooled connection and returns it between steps, so a request cannot deadlock on the pool. With the default pool of 5 and no overflow, a sixth concurrent database step waits for a connection; after SQLAlchemy's pool timeout it becomes 503 `db_pool_timeout` (`store.classify_db_error`). There is no pool-wait metric.
- **Transaction scope.** The write transaction contains only database statements (ADR-004 item 3). A same-key race blocks on the winner's uncommitted row, bounded by `lock_timeout`.
- **Work on the event loop.** Token verification (Ed25519), strict JSON parsing, JCS canonicalisation plus SHA-256 (`request_fingerprint`) and Pydantic validation run on the event loop thread. Input is capped at 64 KiB, so each is bounded.
- **Queries and indexes.** All three reads are point lookups on unique indexes: `tenants (id)`, `goal_requests (tenant_id, idempotency_key)`, `goals (tenant_id, id)`. No plan has been captured.
- **Write volume per accepted goal.** 3 heap rows and 13 index entries (goals 4, goal_requests 5, outbox_events 4 including the partial "unpublished" index), three foreign-key checks against `tenants`, one deferred foreign-key check at commit, one commit flush.
- **Indexes no S01 query reads yet:** `goals_tenant_created_idx`, `goals_tenant_status_idx`, `goal_requests_tenant_goal_idx`, `goal_requests_tenant_expires_idx`, `outbox_events_tenant_aggregate_idx`, `outbox_events_tenant_unpublished_idx`. They are there for S02 readers; check their use at S02 before keeping all of them.
- **Prepared statements.** psycopg prepares a statement on the server after 5 executions, but it clears its counters whenever it sends `ROLLBACK` (`_connection_base.py` `_rollback_gen`), and the checkout listener sends one on every checkout. So the current path most likely never uses server-side prepared statements. That costs a parse and plan per statement, and it happens to be safe behind a transaction pooler. It is an accident, not a decision.

**Likely cost, not measured.** On a loopback database the round trips are cheap and the fixed overhead probably hides in the noise. On a networked database the floor is roughly `round trips x network round-trip time`, so 30 round trips matter. Whether that is a problem against the 800 ms proposal is unknown until measured.

## 3. Gaps and risks, ranked

| # | Gap or risk | Why it matters |
|---|---|---|
| 1 | No baseline and no load model. | Blueprint §13.3 requires a load model before any performance claim. Any optimisation today would be a guess. |
| 2 | S02 fixes table shapes that are hard to change later: ledger versus queue, key shape versus partitioning, relay claim and its index, purge. The cross-tenant access questions are open (Q-74, Q-67). | A wrong shape means a table rewrite under load later. |
| 3 | The connection path assumes a direct session. Behind a transaction pooler: `lock_timeout` passed as a startup option can be dropped silently (D-09 would then not hold); the checkout leak check runs on a different server connection from the transaction it protects; prepared statements are off only by accident. | Silent loss of a ratified control at S10. Cheap to design for in S02. |
| 4 | Pool: 5 connections, no overflow, default pool timeout, no pool-wait metric, no statement or idle-in-transaction timeout. | Under a burst, tail latency is queueing time, then a late 503. |
| 5 | 18 to 30 round trips per request. | Multiplies network latency once the database is not on loopback. |
| 6 | Every index is tenant-leading and PostgreSQL is pinned at 17.12. Cross-tenant maintenance (relay "oldest unpublished", purge "expired") cannot range-scan these indexes. | Per-tenant iteration costs one transaction per tenant per poll even when idle. |
| 7 | Update churn: marking an outbox row published and changing `goals.status` both touch indexed columns, so each update writes new index entries and leaves dead rows. | Vacuum load grows with event volume. General PostgreSQL behaviour, unverified here. |
| 8 | Model cost: no usage ledger, reservation, price table or rounding rule yet. The global monthly cap is one counter that every model call must update. | Money correctness and a single contention point. |
| 9 | CI: six jobs each run `make bootstrap` with `enable-cache: false`; the gate suite is serial by rule; each stage will add a gate job. | Feedback time grows per stage. The obvious shortcuts weaken gates (§8.3). |
| 10 | The UX contract defines behaviour but no numeric budgets. | S06 has nothing to test performance against. |
| 11 | `tests/gate_exclusions.toml` becomes invalid when any directory other than `infra/local` exists under `infra/`, or when `docs/evidence/S02_GATE.md` exists. | A perf stack placed under `infra/` would fail the S01 gate job. Place it under `tests/fixtures/` (§5.1). |

## 4. Rules for this area

1. Hard gates use deterministic quantities only: statements per request, transactions per request, plan shape, bundle size, tokens per task. Timings are advisory until a baseline exists on a named machine, and never gate on a shared CI runner.
2. A budget lives in a reviewed file and is changed only in review, the same way `S01_MIN_PASSED` is.
3. Plans are captured as the **app role inside a tenant transaction**. A plan captured as the owner or the inspector (BYPASSRLS) is not evidence.
4. No optimisation may cache or skip an authoritative check: tenant status (never cached, Q-69), capability, consent, suppression, budget (blueprint §13.2: "real-time permission checks always use authoritative state").
5. Synthetic data only. Sizing comes from an owner-approved load model, not from customer data.

## 5. Measurement plan (before any optimisation)

### 5.1 What to build

| Layer | What | Gate role |
|---|---|---|
| A. Statement budget | In-process test that counts statements issued per store call (SQLAlchemy cursor event) and asserts the table in §2.2. Plus a server-side count from a statement log on the perf stack, to confirm driver-level round trips. | Hard gate from S02 |
| B. Plan shape | `EXPLAIN (FORMAT JSON)` of every hot query on a sized dataset, as the app role with tenant context. Assert: index scan on a tenant-leading index, no sequential scan on a table above a row threshold, estimated rows within a factor of actual. | Hard gate from S02 |
| C. Load | Closed-loop micro-benchmarks in S02 with a small Python driver (`httpx` is already pinned in `tests/requirements-test.txt`). Open-loop arrival-rate tests with k6 from S10 (blueprint §13.3 names k6). k6 is a new binary: pin and SHA-256 verify it the way `.github/scripts/install_tool.sh` does for gitleaks. | Advisory until S10 |
| D. Perf stack | Own compose project (`revenueos-perf`), own port, **named volume, not tmpfs** (the gate stack's tmpfs has no real commit cost), same digest-pinned image. Modelled on `tests/fixtures/fi_stack.sh`, placed under `tests/fixtures/perf/`, with the same refusals (never the dev or gate project or port, local/test profile only, never `down -v`). | Prerequisite |

### 5.2 First baseline run

- **When:** first S02 ticket, after the S01 gate is signed. **Commit:** the signed S01 commit, unchanged.
- **Stack:** perf stack on the workstation used for the S01 gate. A hosted CI run is a second, noisier reference only.
- **Configuration:** API through its console script, test profile, pool size 1 and 5.
- **Record with the numbers:** commit, dataset tier and hash, CPU, memory, storage type, Docker and PostgreSQL versions, non-default PostgreSQL settings, repetition count.
- **Meaning:** a relative baseline for regression checks. It is not an SLO certification (blueprint §13.3: do not size production from a single-user demo).

### 5.3 Datasets (synthetic, deterministic seed; sizes are proposals until the owner sets a load model)

| Tier | Used from | Content |
|---|---|---|
| T0 | S02 | The four seeded tenants (`revenueos-seed`), near-empty tables. |
| T1 | S02 | 50 tenants with skew (one tenant holds half the rows); 100,000 goals and idempotency records; 300,000 events. |
| T2 | S05, S07 | T1 plus 100,000 organizations, 500,000 contacts, 1,000,000 evidence items, 10,000,000 events. |
| T3 | S10 | Derived from the owner-approved load model (needs owner authorization: staging). |

### 5.4 Scenarios and metrics

Scenarios: new goal; replay; conflict; read own goal; read missing or foreign goal (must have the same statement count and plan as a hit, ADR-006 item 6); 16 concurrent requests with one key; mixed read/write across skewed tenants; concurrency above pool size; early rejections (413, 415, 401, 422). From S02: relay drain of a backlog, concurrent transitions on one goal, purge during traffic.

Metrics: p50/p95/p99 from the client and from the access log `duration_ms`; throughput at fixed concurrency; share of 503 by reason; statements, round trips and transactions per request; WAL bytes and index entries per accepted goal; pool wait (needs a new metric, observability area); lock waits; dead rows after N publish cycles; connections in use.

### 5.5 Regression budget a gate should enforce

| Check | Type | Proposed rule |
|---|---|---|
| Statements and transactions per request | Hard | Equal to the budget file. Any increase needs a reviewed budget change with a reason. |
| Requests rejected before step 3 | Hard | Zero database statements. |
| Plan shape at T1 | Hard | As layer B. |
| Latency p95, throughput | Advisory | Median of 5 runs on the baseline machine; report a change above 20% (threshold is an owner decision). Becomes hard at S10 against the agreed SLO load. |
| Gate evidence | Required | `docs/evidence/SXX_GATE.md` "Cost and performance measurements" filled from the report, with commands and machine. "Not measured" is a valid entry; an invented number is not. |

## 6. Database scaling design

### 6.1 Decide in S02, because it is hard to change later

| Decision | Recommended default | Reason |
|---|---|---|
| Role of `outbox_events` | A transient queue. A separate append-only `domain_events` ledger (blueprint §9.1 lists both) holds history. Outbox rows are deleted after publish plus a grace period. | Keeps the hot queue small and avoids update churn. Note: S01 tests and `GoalAcceptedV1.event_id` read the outbox row, so the ledger must keep the same `event_id`. |
| Relay cursor | State-based only: `published_at IS NULL`. Never a timestamp or id high-water mark. | `occurred_at` comes from the application clock (`store.py` passes `self._clock()`), and commit order differs from it. A high-water mark skips late commits. |
| Ordering contract | No global order. Consumers order by `aggregate_version` per aggregate and detect gaps. | D-19 forbids global sequences. A global order would force a single relay forever. |
| Ledger key and stream index | `UNIQUE (tenant_id, aggregate_type, aggregate_id, aggregate_version)`. | Serves the S06 stream (`GET/SSE /v1/goals/{id}/events`, cursor = `aggregate_version`) and enforces one event per version. The existing outbox index lacks the version column. |
| Partitioning of append-only tables | None in S02, but choose keys so it stays possible: keep `(tenant_id, id)` and UUIDv7 ids, so range partitioning **by id** can be added. Do not partition by `occurred_at`. | A partitioned table's unique keys must contain the partition key. Partitioning by `occurred_at` would break uniqueness of `(tenant_id, id)`; an id range keeps it. General PostgreSQL rule, to be proven on T2 before use. |
| `goal_requests` | Never time-partitioned. Purge by batched `DELETE`. | `UNIQUE (tenant_id, idempotency_key)` cannot span time partitions. `store.py` already handles a purged winner (`_WinnerVanished`). |
| Consumer dedupe table | `(consumer, event_id)` primary key; retention longer than the longest redelivery horizon. | Dedupe must be enforced by a unique key, so the same partitioning limit applies. |
| Transition write | One compare-and-set statement: `UPDATE goals SET status, row_version = row_version + 1 WHERE tenant_id, id, row_version = :expected, status = :from`, plus the event insert, in one transaction. | One round trip; zero rows updated is the "invalid transition or lost race" signal. |
| Pooler-compatible coding rules | No session state. No session-level advisory locks (use transaction-level locks or `FOR UPDATE SKIP LOCKED`). Timeouts set per transaction or per role, never only as startup options. No reliance on server-side prepared statements. `LISTEN` only on a dedicated direct connection. | Free now; a retrofit at S10 touches every query path. |

### 6.2 Cross-tenant maintenance (relay and purge)

Every table is FORCE RLS and nothing is granted for cross-tenant work (Q-74, Q-67 open). Cost shapes of the options:

| Option | Access | Cost per poll | Index needed |
|---|---|---|---|
| A. Iterate every tenant with `tenant_transaction` | Existing policy, no new role | One transaction (8 round trips) per tenant, even when idle | Existing tenant-leading partial index |
| B. Tenant discovery, then per-tenant transactions | A narrow function that returns only the ids of tenants with unpublished rows; row access stays under the existing policy | One call plus one transaction per tenant that has work | Existing index plus a small non-tenant-leading partial index for discovery |
| C. Dedicated relay role with its own policy | SELECT and UPDATE of two columns on `outbox_events` across tenants | Proportional to backlog; batches with `FOR UPDATE SKIP LOCKED` | `(occurred_at, id) WHERE published_at IS NULL` (the blueprint §9.2 index) |

Recommended default: **B**, because row access stays inside the reviewed RLS policy and cost follows work, not tenant count. Start with polling and backoff; `LISTEN/NOTIFY` is a later optimisation. Each batch takes a bounded number of rows per tenant so one busy tenant cannot starve the rest. The choice needs Security Reviewer approval and is the architecture and security areas' decision; this area supplies the cost comparison on T1.

### 6.3 RLS cost and index-friendly policies

- The policy is `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`. The app also passes `tenant_id = :tenant_id` in every query (ADR-006 item 3), so index choice comes from the explicit predicate and the policy is a second equality on the same column. Expected to be cheap; to be confirmed by plans.
- Two risks to check with `EXPLAIN` at T1, both general PostgreSQL behaviour and unverified here: (1) two equalities on one column can make the planner underestimate rows, which matters once joins exist; (2) predicates that are not leak-proof (pattern matching, JSONB containment, full-text) are evaluated after the policy and may be unable to use their own index.
- Rules that follow: hot-path filters use equality or range on typed columns (uuid, timestamptz, integer, text equality); a JSONB field that needs filtering is promoted to a typed column (blueprint §13.2: avoid unbounded JSONB queries); every new index is tenant-leading unless it serves a reviewed cross-tenant job; any search feature (S05) ships with a plan captured under RLS.
- Do not change the policy expression for speed without plan evidence. It is part of the A-07 gate and would need a new migration and security review.
- Candidate, only if measured: a partial status index that covers non-terminal statuses only, since terminal goals accumulate.

### 6.4 Connection pooling with per-request tenant settings

The design is already transaction-scoped, which is the property a transaction pooler needs. Pitfalls to design out and test:

| Pitfall | Today | Required before a pooler is introduced |
|---|---|---|
| Session-level `SET` leaks to another client | Forbidden; `tenancy._apply` reads the prior value inside the transaction and refuses | Keep the in-transaction check; it is the one that still works behind a pooler |
| Checkout leak check | Separate implicit transaction at checkout | Behind a pooler it inspects a different server connection; do not count it as a control there |
| `lock_timeout` as a startup option | `engine.py` `connect_args["options"]` | Set it per transaction or as a role default, and assert the effective value inside a tenant transaction at startup |
| Prepared statements | Off by accident (§2.2) | Make it explicit in the engine factory and test it |
| Pre-ping and listener overhead | 4 round trips per checkout | Re-evaluate; behind a pooler they add cost without value |
| Connection budget | 5 per API process | Table: API replicas x pool + workers x pool + relay + migration + inspector ≤ server limit minus reserve. Per-role connection limits. |
| Managed proxy session pinning | Not applicable locally | Unverified for any managed proxy; test at S10 (needs owner authorization: cloud) |

Negative tests: two tenants interleaved through one server connection never see each other's rows (extends S01-SEC-08 to the pooled topology); a blocked same-key request times out at the configured lock timeout through the pooler; a session-level `SET` attempt is detected.

### 6.5 Retention and archival

| Table | Rule in force | Mechanism proposed |
|---|---|---|
| `goal_requests` | 7 days (D-23); `expires_at` column and index exist; no purge job yet | Batched delete by a dedicated role (Q-67). The lookup does not filter on `expires_at`, so a late purge extends the replay window; see open question. |
| `outbox_events` | None defined (ADR-004 consequence: "needs retention/cleanup policy (S02)") | Delete after publish plus grace, in batches. |
| `domain_events`, `audit_log` | Audit is never purged until legal sets a value before G5 (D-23) | No deletion. Plan id-range partitions so old ranges can later move to cheaper storage with a hash manifest. Archival to object storage is S09/S10 work. |
| Model response cache, evidence | Expiry per evidence item (blueprint §14.3) | TTL column and batched delete; privacy erasure deletes by subject reference (§7.2). |

## 7. Model cost engineering (S04/S05), designed against the mock adapter

No paid model spend is authorized. Everything below is built and tested with `MockModelAdapter` (ADR-007), which must return a deterministic usage record.

### 7.1 Contracts to design

| Contract | Content |
|---|---|
| Usage record | Blueprint §14.3 fields, plus `attempt_no`, `cache_hit`, `price_table_version`, `reserved_minor`, `charged_minor`. Reservation, charge and reconciliation adjustment are separate rows. |
| Price table | Versioned. Rates as integers (paise per million tokens). Cost rounds **up** to whole paise. Currency conversion is a pinned value in the table, changed only by an audited owner action. The blueprint is silent on rates, rounding and conversion. |
| Model policy (`model_policy_id`, blueprint §6.2) | Per task type: adapter, tier alias (not a vendor model name; OPEN-05 is unresolved), `max_input_tokens`, `max_output_tokens`, attempts, tool-call limit, cache policy, escalation rule. A policy is a versioned release (blueprint ADR-012). |
| Reservation | Worst case = input bound x input rate + `max_output_tokens` x output rate. Acquired in a fixed order (goal, tenant-day, global-month) with one conditional update per counter; refused if any would exceed its cap (no clamping, Q-85). Unused part released at reconcile. An ambiguous provider timeout stays charged at worst case until reconciled. |

### 7.2 Design rules

- **Routing by task.** No model for permission, consent, suppression, budget, state transitions or dedupe (blueprint §14.3). Small tier for intent classification, extraction to a typed schema and card summaries. Large tier for planning ambiguous goals, qualification rationale and research synthesis. Opt-out detection is recall-first: a deterministic rule or the model flagging is enough to suppress. Escalation from small to large happens at most once, only on schema failure or a declared low-confidence result, and is charged to the same budget.
- **Caching and tenant isolation.** Exact-match only. The key is a SHA-256 over the canonical JSON of tenant id, task type, model policy id, prompt revision, tool manifest version, pack version, normalised input, and evidence ids with their content hashes. The cache is a tenant table under RLS in PostgreSQL. No cross-tenant entries, including for inputs that look public. Only schema-valid outputs are stored. TTL is at most the earliest expiry of the evidence used. Entries carry evidence references so a privacy erasure can delete them. A cache hit returns a proposal only: the policy decision, consent and suppression checks always run again on current state. Drafted outbound messages are not cached.
- **Prompt and context size.** The context builder fills a per-task token budget with ranked evidence, records which evidence ids were included, and puts static instructions first and variable content last. If mandatory context does not fit, the task becomes `blocked` with a reason; nothing is truncated silently. Token counts use a conservative deterministic estimator with the mock adapter; it is calibrated against real provider usage only after spend is authorized.
- **Batch versus interactive.** Interactive calls (operator waiting) and background calls (research, qualification, drafting) run on separate queues with per-tenant concurrency limits (blueprint §13.2). Provider batch endpoints are cheaper only in exchange for slower stop: a submitted batch may be charged after a pause. Default for S04/S05: no provider batch mode.
- **Budget interplay.** `max_output_tokens` sets the reservation size, so tight output limits reduce false "cap reached" refusals under parallel tasks. A cache hit records a zero-cost usage row and consumes no reservation. Each retry reserves again. The global monthly counter is a single row every call updates: measure contention with the mock adapter before building anything more complex.

### 7.3 Evaluation gates that stop a cheaper configuration from lowering quality

- A model policy change is a release candidate. It is compared with the released policy on the fixed evaluation sets of blueprint §14.1, with repeated trials and recorded variance (§14.2).
- Non-inferiority rule: for each metric, the candidate's lower confidence bound must be at least the released value minus a margin. The margin is **zero** for safety rows (tool security, opt-out, intent leading to a sensitive action, forbidden plan steps) and owner-set for quality rows. Cost per researched and per qualified account is reported next to quality, never alone.
- Built against the mock adapter: dataset hashing, report format, gate logic, and a deliberately degraded mock policy that **must fail** the gate (a self-test, like the dependency-audit self-test in `Makefile` `scan-deps`).
- Real-model evaluation needs owner authorization (paid spend, gate H4).

### 7.4 Negative cases for S04/S05

Tenant B with tenant A's exact input gets a cache miss. An entry whose evidence expired is a miss. An erasure removes dependent cache rows. A prompt revision change is a miss. N concurrent reservations at the cap boundary never reserve more than the cap. A refused reservation moves the goal to `paused_budget` and makes no provider call. A cache hit under a suspended tenant is never reached (tenant status first). A policy that passes on cost but fails a safety row is rejected. Escalation never happens twice for one task.

## 8. Developer and CI efficiency

### 8.1 Where the time goes, judging from the scripts (not measured)

- `make bootstrap` runs in six of seven CI jobs, each with `enable-cache: false`, so every job downloads and installs the full locked set and builds the QA virtual environment.
- Four jobs pull and start the PostgreSQL image (`db-tests`, `a07-gate`, `gate-s01`, `gate-fi`).
- `gate-s01` runs the whole QA suite serially in one pytest process. Many rows start their own API process (boot matrix, forced instances), which is likely the largest share.
- `gate-fi` stops and starts PostgreSQL (compose `stop_grace_period: 30s`) and restarts the API.
- `secret-scan` clones full history and scans all of it; this grows with the repository.
- Timing evidence already exists without changing any gate: each gate script prints a UTC timestamp per step, and the JUnit files carry a `time` attribute per test case. The first efficiency task is to read those from real runs, not to change anything.

### 8.2 Safe ways to shorten feedback

| Measure | Condition |
|---|---|
| A `test-fast` target for the inner loop: contracts, `tests/contract`, `tests/ci` (no Docker) | Labelled "not gate evidence"; never called by a gate script. Owned by the platform agent. |
| Timing report from existing JUnit and step timestamps | Read-only; no gate change. |
| Dependency cache for the `static` job only | Only after the owner or security reviewer confirms why caching is off. Gate jobs stay cold, because a gate run also proves a clean bootstrap (blueprint §16.3 day 12). |
| Start the image pull in parallel with bootstrap | Same pinned digest; no behaviour change. |
| New suites (S02 onward) written to be isolation-safe: one tenant per test, assertions scoped to that tenant | Allows later parallel runs on separate databases. Does not apply to the existing suite. |
| Advisory perf job on `workflow_dispatch` or a schedule | Never on the required pull-request path. |
| One gate job per stage, all parallel | Keeps wall time near the slowest job. |

### 8.3 Forbidden shortcuts (each would weaken a gate)

- Skipping, deselecting, `xfail` or automatic retry of tests in a gate run (SR-06; a retry hides the races the concurrency rows exist to catch).
- Lowering `S01_MIN_PASSED` or editing required modules outside review (SR-30, SR-35).
- A shallow or partial clone for the secret scan (SR-23: the baseline is keyed on history).
- Path filters that skip gate jobs for "docs-only" changes: docs are scanned for secrets and DSNs, and files under `docs/evidence/` are expiry markers for the exclusion file.
- `pytest-xdist` on the QA suite (`tests/README.md`: "no DB write" checks compare whole-table counts).
- Reusing a non-blank database for a gate, a pool size other than 1 for the interleaving row, or running failure injection on a shared stack.
- Reusing a virtual environment or build output between gate jobs, `continue-on-error`, `-s` in gate mode, or widening `tests/gate_exclusions.toml`.

## 9. Front-end performance budgets for S06 (proposals, nothing built or measured)

| Budget | Proposed value | Enforced by |
|---|---|---|
| Initial JavaScript, compressed | ≤ 150 KB; voice capture and rarely used views loaded on demand | Build-size check (deterministic, hard gate) |
| Initial CSS, compressed | ≤ 30 KB; no render-blocking third-party fonts | Build-size check |
| Largest contentful paint, mid-range Android profile, throttled | ≤ 2.5 s | Lab run, advisory until baselined |
| Interaction to next paint (send, approve, pause) | ≤ 200 ms | Lab run, advisory |
| Layout shift while streaming | ≤ 0.1 | Lab run, advisory |
| First status acknowledgment after send | ≤ 2 s p95 (blueprint §13.3) | Client and API correlated timing |
| Stream rendering | At most one DOM update per animation frame; no main-thread task above 50 ms while streaming; screen reader announces once per completed message (UX contract §11) | Trace check |
| Streams per tab | One multiplexed event stream per tab, not one per goal | Design review |
| Reconnect | Exponential backoff with jitter; backfill from the last cursor; no duplicate cards (UX contract §7) | Playwright scenario SC-5 |
| Offline shell | Cached shell only, no business data (UX contract §12) | Existing UX test |

Server-side budget for streaming: **an open stream holds no pooled database connection between events.** With a pool of 5, one transaction per client per tick would exhaust the pool at a handful of open tabs. Events are read once per process and fanned out in memory. How often a long-lived stream re-reads tenant status is a security decision (open question). The three lab thresholds are widely used web-vitals values quoted from memory, unverified in this round.

## 10. Plan by stage

| Stage | Contracts and interfaces to design | Negative cases and failure paths | Evidence the gate should require | Depends on |
|---|---|---|---|---|
| S02 | Statement-budget file; perf stack; dataset tiers T0/T1; data-layer decisions of §6.1; relay claim and purge cost comparison (§6.2); pooler-compatible coding rules | Missing or foreign read has the same statement count as a hit; relay misses no late-committed row; purge during a replay; concurrent transitions give exactly one winner; statement count regression is caught (self-test with a deliberately added statement) | First baseline report; plans under RLS at T1; relay drain and purge numbers; budget file reviewed | Architecture and security (Q-74, Q-67), reliability (relay crash tests), observability (pool-wait metric) |
| S03 | Worker pool sizing and connection budget table; per-activity statement budgets; payloads carry references, not rows (ADR-003) | Worker restart does not exceed the connection budget; activity retry does not repeat statements beyond budget | Connection count under worker kill tests; statement budgets for activities | Reliability |
| S04 | Usage record, price table, model policy, reservation (§7.1); token estimator for the mock | §7.4 reservation and escalation rows | Concurrent reservation test at the cap; cost report per synthetic goal from the mock | Security (tool authorization), domain (Q-85 residual) |
| S05 | Cache contract (§7.2); context builder budget; non-inferiority gate (§7.3); T2 dataset; search plans under RLS | §7.4 cache rows; degraded mock policy fails the gate | Evaluation report with cost next to quality; plans at T2 | AI quality, privacy (erasure of cache rows) |
| S06 | Budgets of §9; stream endpoint cursor = `aggregate_version`; zero-connection streaming rule | Reconnect storm does not exhaust the pool; slow client does not block others | Build-size check; lab traces on the device matrix; pool usage with N open streams | UX, observability |
| S07, S08 | Suppression and consent lookups as indexed point reads in the dispatch path; webhook inbox dedupe key and retention | Opt-out wins under load (blueprint §8.3 race) with the lookup inside the dispatch transaction; duplicate webhook storm | Plans for suppression lookup at T2; statement budgets for dispatch | Security, integrations |
| S09 | Retention jobs and archival manifest; audit export as a bounded, paged job | Export of a large tenant does not hold long transactions or starve the pool | Batched purge and export measurements | Privacy, security |
| S10 | Load model; k6 open-loop tests; pooler or proxy tests of §6.4; SLO baseline (needs owner authorization) | Failover and pool exhaustion under load; lock timeout through the pooler | Measured p50/p95/p99 and headroom at the agreed load (blueprint §17.2) | SRE, reliability |
| S11, S12 | Unit economics report from the usage ledger (blueprint §14.3 KPIs); capacity statement | Cost alert fires before a cap is hit | Verified cost per outcome from receipts, not model narration | Owner, customer |

## 11. Ranked list

**Worth doing in S02**

1. Perf stack and first baseline on the signed S01 commit (§5.2).
2. Statement-budget and plan-shape gates (§5.1 A, B).
3. The data-layer decisions of §6.1, before the first S02 migration.
4. Cost comparison of relay and purge options on T1 for the Q-74 and Q-67 decisions.
5. Pooler-compatible coding rules, including moving `lock_timeout` off startup options (reviewed change).
6. Timing report from existing gate artifacts; `test-fast` inner-loop target.

**Defer until measured or until the stage needs it**

- Merging the three POST transactions into one (30 to about 14 round trips). It touches security-reviewed code; do it only if the baseline shows database round trips dominate.
- Folding pre-ping and the leak check into one round trip.
- Partitioning, archival, partial status index, dropping unused indexes.
- An async database driver, more uvicorn workers, read replicas.
- Budget leasing for the global cap; provider batch mode; k6.
- CI dependency caching.

**Do not do**

- Cache tenant status, capabilities, consent, suppression or budget state.
- Weaken or bypass RLS, or change the policy expression, for speed.
- Use the inspector or owner role for application reads or for plan evidence.
- Add a cross-tenant or similarity-based model cache.
- Use a model where a deterministic check is specified.
- Raise the pool size to hide slow queries or long transactions.
- Any shortcut in §8.3.
- Quote a performance number without the run that produced it.

## 12. First tickets

Issue ids are placeholders; the orchestrator assigns real ones.

```yaml
issue_id: TBD-OPT-01
objective: "Build the perf stack and record the first baseline on the signed S01 commit"
preconditions: ["S01 gate signed (docs/evidence/S01_GATE.md §7)", "this proposal ratified"]
owned_paths: ["tests/fixtures/perf/**", "tests/perf/**"]
interfaces_to_preserve: ["POST /v1/goals", "GET /v1/goals/{goal_id}", "infra/local/** unchanged", "tests/gate_exclusions.toml rules"]
constraints: ["synthetic only", "own compose project and port, named volume", "nothing under infra/ outside infra/local", "never down -v", "no change to apps/** or packages/**"]
negative_tests: ["stack refuses the dev and gate projects and ports", "stack refuses a non-local/test profile", "report generation fails if machine or commit fields are missing"]
evidence_required: ["executed commands and output", "baseline report with commit, dataset hash, machine, settings", "server-side statement counts per scenario"]
done_when: "QA reproduces the report on the same machine and the owner accepts it as the S02 baseline"
```

```yaml
issue_id: TBD-OPT-02
objective: "Statement-budget and plan-shape checks for the S01 request path"
preconditions: ["TBD-OPT-01 done"]
owned_paths: ["tests/perf/**"]
interfaces_to_preserve: ["GoalStore public methods", "tenant_transaction", "S01 gate result check"]
constraints: ["plans captured as the app role inside a tenant transaction", "budget file changed only in review", "not added to the S01 gate run"]
negative_tests: ["a deliberately added statement fails the budget (self-test)", "a plan captured as inspector is rejected", "missing and foreign reads equal a hit in statement count"]
evidence_required: ["budget file", "captured plans at T0 and T1", "self-test output"]
done_when: "independent reviewer confirms the counts in §2.2 or records the corrected ones"
```

```yaml
issue_id: TBD-OPT-03
objective: "Deterministic synthetic dataset generator, tiers T0 and T1"
preconditions: ["S01 gate signed"]
owned_paths: ["tests/perf/datasets/**"]
interfaces_to_preserve: ["revenueos-seed output and tenant ids", "migrations 0001, 0002"]
constraints: ["synthetic values only", "writes as the owner role on the perf stack only", "fixed seed, dataset hash printed"]
negative_tests: ["refuses the dev, gate and FI databases", "two runs with one seed give one hash", "generated rows satisfy every CHECK constraint"]
evidence_required: ["row counts per table and tenant", "dataset hash", "command output"]
done_when: "TBD-OPT-02 runs its plan checks on T1"
```

```yaml
issue_id: TBD-OPT-04
objective: "Decision input for the S02 data layer: ledger versus queue, keys, relay claim, purge, pooler rules"
preconditions: ["S01 gate signed", "TBD-OPT-01 and TBD-OPT-03 done"]
owned_paths: ["docs/architecture/** (new ADR draft only, by the architecture agent)"]
interfaces_to_preserve: ["revenueos.event.v1", "OUTBOX_COLUMN_MAP", "D-19 key rules", "A-07 policies"]
constraints: ["design and measurements only", "no role or policy is created", "Security Reviewer approves any cross-tenant access"]
negative_tests: ["relay design shows no skipped late commit", "purge design shows replay behaviour at the 7-day edge", "each option has a failure path for a crashed relay"]
evidence_required: ["cost of options A, B, C on T1", "plans", "list of rejected options with reasons"]
done_when: "owner rules on Q-74 and Q-67 with the comparison in hand"
```

```yaml
issue_id: TBD-OPT-05
objective: "Cost-engineering contracts for S04 against the mock adapter"
preconditions: ["S03 gate signed", "agent security contracts reviewed (blueprint §16.2 S04)"]
owned_paths: ["packages/contracts/** (usage, price table, model policy schemas)", "evals/** (gate logic and self-test)"]
interfaces_to_preserve: ["spend cap contracts (contracts 0.3.x)", "ModelAgentAdapter port", "money rule: integer paise"]
constraints: ["mock adapter only", "no provider key, no paid call", "rounding up, no clamping"]
negative_tests: ["concurrent reservations never exceed a cap", "degraded mock policy fails the non-inferiority gate", "tenant B gets a cache miss on tenant A's input"]
evidence_required: ["contract tests output", "self-test output", "cost report for a synthetic goal"]
done_when: "independent reviewer and owner accept the contracts at the S04 gate"
```

## 13. Needs owner authorization

| Item | Why it is not authorized today | Gate |
|---|---|---|
| Starting the perf stack and running the first baseline | This round is design only; S02 starts after the S01 signature | H3 (S01 gate) |
| Any change to the S01 request path or engine (transactions, timeouts, pooling) | Security-reviewed code at `c9d6301`; needs re-review by a reviewer who is not the implementer | S02 gate |
| New cross-tenant role, function or policy for relay or purge | Nothing is granted (Q-74, Q-67) | H2 |
| k6 or any new tool binary or dependency | Supply-chain pin and checksum review | S10 gate |
| Enabling dependency caches in CI | Currently off in every job | Owner or security ruling |
| Real-model evaluation and any provider call | Paid model spend | H4 |
| Staging load tests, managed pooler or proxy tests, SLO certification | Cloud provisioning | H6 |
| Sizing from customer data | Private customer data | H7, and only de-identified |
| Production performance claims or SLAs | Production deployment | H8 |

## 14. Open questions for the owner

| Question | Recommended default |
|---|---|
| Is `outbox_events` a transient queue or the permanent event record? | Transient queue; a separate append-only ledger keeps history under the same `event_id`. |
| Which key shape must stay partitionable? | Keep `(tenant_id, id)` with UUIDv7; allow only id-range partitioning later; no partitioning in S02. |
| Relay and purge access model (input to Q-74, Q-67) | Option B of §6.2; nothing granted until security review. |
| Is the idempotency replay window "exactly 7 days" or "at least 7 days"? | At least 7 days; purge may lag. |
| What is the reference load (tenants, goals per day, concurrent operators, events per goal)? | Use tiers T1/T2 as placeholders until the owner states one. |
| Latency regression threshold and when it becomes a hard gate | 20% on the baseline machine, advisory until S10. |
| Who may change a statement budget? | QA-owned file, changed only in review. |
| Load tool | Python driver in S02; k6 at S10. |
| Why is the uv cache disabled in CI, and may the `static` job use one? | Keep it off for all gate jobs; decide for `static` after the timing report. |
| Rate unit, rounding and currency conversion for model prices | Integer paise per million tokens, round up, pinned conversion in a versioned price table. |
| May static prompt prefixes use provider-side caching shared across tenants? | No, until OPEN-05 (provider terms) is resolved. |
| Provider batch mode versus stop responsiveness | No batch mode in S04/S05. |
| How often does an open event stream re-read tenant status? | On connect, on every backfill, and at least once a minute; security decides. |
| Keep the foreign key to `tenants` on high-volume append-only tables? | Keep it; revisit only with contention evidence at T2. |

## 15. Sources

Repository paths read (commit `c9d6301`):

- `AGENTS.md`; `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §1.3-1.4, §4-6, §9, §10.1, §13, §14, §16-18, §22
- `docs/decisions/S01-ratified.md` (D-01, D-19, D-21, D-23, §8, §8.4, §8.5); `docs/architecture/ADR_QUESTIONS.md` (Q-16, Q-67, Q-70, Q-74, Q-85, Q-86)
- `docs/architecture/adr-004`, `adr-006`, `adr-007`, `adr-008`; `A07_RLS_DESIGN.md` §3, §4, §6, §10; `API_DESIGN.md`; `DEPLOYMENT_PROFILES.md`
- `docs/product/UX_CONTRACT.md` §5, §7, §10-12; `docs/evidence/S01_TEST_PLAN.md`
- `apps/api/src/revenueos_api/app.py`, `store.py`, `bootstrap.py`, `cli.py`, `config.py`, `spend_window.py`
- `packages/persistence/src/revenueos_persistence/tenancy.py`, `engine.py`, `dsn.py`, `ids.py`, `seed.py`, `migrations/versions/0001_a07_tenant_tables_rls.py`, `0002_goal_status_paused_budget.py`
- `Makefile`; `.github/workflows/ci.yml`; `infra/local/gate-s01.sh`, `gate-fi.sh`, `gate-a07.sh`, `docker-compose.yml`, `docker-compose.gate.yml`
- `tests/README.md`, `tests/gate_exclusions.toml`, `tests/requirements-test.txt`, `tests/ci/check_gate_report.py`
- Installed library source, for driver behaviour only: `.venv/.../sqlalchemy/pool/base.py`, `sqlalchemy/engine/default.py`, `psycopg/_connection_base.py`, `psycopg/_preparing.py`

Not used: earlier run logs under `build/` and `tests/artifacts/` exist and contain pytest wall times, but the machine and conditions are not recorded, so no number from them is quoted here.

External sources: none (web research was not allowed for this area). Statements marked "general PostgreSQL behaviour" and the three web-vitals thresholds come from memory and are unverified.
