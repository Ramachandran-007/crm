# Roadmap 05: Reliability (S02 to S12)

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- **Author role:** reliability design agent (fan-out round). No code, test, migration or CI file was changed. No container or gate was run; every "proven" statement below cites the repository record it was read from.

## 1. Scope

**Covers:** what must keep holding when a process, database, worker, provider or client fails: atomic commit, at-least-once delivery with exactly-once business effect, crash recovery, stuck-state prevention, load shedding, backup and restore, rollback, migration safety, service-level indicators, and the runbooks.

**Rests on:** blueprint §8 (failure paths), §9.4 to §9.6 (lifecycles, transaction patterns), §12.3 (webhooks), §13 (topology, SLOs, recovery), §17 (exit criteria), §21 (runbooks); `adr-003` (Temporal), `adr-004` (outbox); `DEPLOYMENT_PROFILES.md`; `S01-ratified.md` (D-09, D-12, D-23, §8.5).

**Does not cover:** dashboards and alert routing (observability file), threat controls (security file), provider adapter contracts (integrations file), cost tuning. Where they meet reliability, this file states the invariant and leaves the mechanism to the owning area.

## 2. Current state: what S01 proves and what it does not

Evidence is the recorded run on commit `98d0a8a` in `docs/evidence/S01_GATE.md` §1 (rows G3 and G4). The gate is not signed: the hosted CI run is BLOCKED (§5) and the owner signature (§7) is pending.

| Proven in S01 | How | Where |
|---|---|---|
| Goal, idempotency record and outbox event commit together or not at all | Test-only fault raised inside the transaction after the `goals` insert and before the outbox insert; exactly 503 `dependency_unavailable`; table counts unchanged (FI-001) | `tests/failure_injection/test_atomic_rollback.py`; hook `apps/api/src/revenueos_api/fault_inject.py`; call site `store.py` (`_create_once`) |
| A rolled-back attempt does not reserve the idempotency key | Same key twice on the faulty instance gives 503 twice, then 202 with one goal, one request row, one event on the healthy instance (FI-002) | same file |
| The fault hook cannot be triggered by a request and is refused outside the test profile | FI-003; D-12 startup guard | same file; `tests/security/test_fault_hook.py`, `test_profile_safety.py` |
| PostgreSQL stopped gives 503 with `Retry-After`, readiness 503, nothing written, no DSN in logs | PostgreSQL container stopped and started around one request | `tests/failure_injection/test_db_outage.py` |
| An accepted goal survives a restart of API and PostgreSQL | Rows unchanged, still one outbox event, replay returns the same goal, tenant B still gets 404 (FI-010) | `tests/failure_injection/test_restart_persistence.py` |
| Concurrent identical requests create one goal; lock waits are bounded | ACC-020/021; `lock_timeout` 5000 ms per connection maps to 503 (D-09) | `tests/acceptance/test_concurrency.py`; `packages/persistence/.../engine.py` |
| Destructive tests cannot touch the developer or gate database | Own compose project, port, named volume and throwaway credentials; refusals before any Docker call; volume removed by exact name, never `down -v` | `tests/fixtures/fi_stack.sh`, `tests/fixtures/fi/docker-compose.fi.yml`, `infra/local/gate-fi.sh`, `tests/ci/test_fi_stack_refusals.py` |

**Not proven by S01** (each is a gap a later stage must close):

1. **Crash durability.** FI-010 uses a graceful stop (`compose stop`, SIGTERM to the API). `infra/local/docker-compose.yml` says so: "exercises a clean stop, not a crash". No test sends SIGKILL to PostgreSQL or the API mid-transaction.
2. **Lost commit acknowledgement.** One fault point exists inside the transaction (`after_goal_insert`). No test covers "COMMIT succeeded, the client saw an error". The idempotency design should make the retry return the same goal; that is untested.
3. **Delivery.** Outbox rows are written and never published. `published_at` and `attempts` exist (`0001_a07_tenant_tables_rls.py`) and nothing writes them. There is no relay, no consumer, no claim, lease or quarantine column, and the app role has no UPDATE on `outbox_events`.
4. **Retention jobs.** D-01 and D-23 require purge jobs (idempotency 7 days, conversations 30-day placeholder). No purge code was found under `apps/`, `packages/` or `tests/` (only a comment in `store.py`). An unpurged table is a slow reliability problem; the purge role is an open question (Q-67, Q-74).
5. **Timeouts other than lock waits.** Only `lock_timeout` is set. No `statement_timeout` or `idle_in_transaction_session_timeout` was found.
6. **Upgrade with data.** Migrations are tested from a blank database (`gate-s01.sh` step 2). No test upgrades a database that holds rows, or runs the previous application version against a new schema. `0002_goal_status_paused_budget.py` drops and re-adds a CHECK constraint in one step, which is fine on an empty table and is not an online-safe pattern.
7. **Performance.** No latency or load measurement exists; the gate runs with pool size 1. No load tool is in the repository.
8. **Backup and restore.** None in the local profile (`DEPLOYMENT_PROFILES.md` §5), by design.
9. **More than one API instance, network partition, disk full, database failover.** Not tested.

## 3. Gaps and risks, ranked

| # | Risk | Why it ranks here | Closed by |
|---|---|---|---|
| 1 | Relay loses or double-applies an event on crash | First cross-process hand-off; every later stage builds on it | S02 crash-recovery suite (§4.2) |
| 2 | A state with no exit (claimed event, `dispatching` action, leaked spend reservation, `requires_human` nobody sees) | Silent; the owner ruled "never permanently stuck" for `paused_budget` only | Stuck-state rule and sweeper (§4.7), from S02 |
| 3 | Duplicate external effect after a worker crash | Not reversible (blueprint §8.2, §9.6) | S03 kill tests (§4.3), S07 unknown-send tests |
| 4 | Restore replays outbound, or leaves Temporal ahead of the database | Blueprint §13.5 warns of it; no design exists | Restore drill with reconciliation hold (§4.6), S10 |
| 5 | A migration locks a hot table or breaks rollback | Rules exist only as words in ADR-004 and §13.5 | Migration rules and lint (§4.5), from S02 |
| 6 | Poison event halts the relay for every tenant | One bad payload, global effect | Quarantine and per-tenant fairness (§4.7), S02 |
| 7 | SLOs asserted without measurement | Blueprint §13.3 forbids it | SLI plan (§4.4) |
| 8 | Runbooks written late and never drilled by a second party | §21: not valid until someone else runs it | Runbook map (§4.8) |

## 4. Plan by stage

### 4.1 Failure-mode table for components added in S02 to S10

Each row: failure, how it is detected, what the system does without a human, the data-safety invariant, and the test that proves it. Tests named here are designs, not existing files.

| Component (stage) | Failure mode | Detection signal | Automatic response | Invariant that must hold | Proving test |
|---|---|---|---|---|---|
| Outbox relay (S02) | Process killed at any point | Oldest unpublished event age; relay heartbeat row | Claim lease expires on database time; another poll re-claims | Every committed event is delivered at least once; none is invented | K1 to K4 (§4.2) |
| | Sink slow or down | Publish timeout; backlog depth | Backoff with jitter; stop claiming; outbox is the buffer | No event dropped; no unbounded memory queue | Sink-down test: backlog grows, drains after recovery, order per aggregate kept |
| | Poison event | `attempts` reaches the limit; consumer returns "rejected" | Quarantine the row; continue with other events | Quarantined rows are kept, never deleted; other tenants unaffected | Poison test with two tenants |
| | Two relays run at once | Duplicate claim attempts | `FOR UPDATE SKIP LOCKED` gives disjoint claims | No event is in two live claims | Two-relay concurrency test |
| Consumers (S02) | Duplicate delivery | Inbox unique-key conflict counter | Acknowledge without re-applying | One business effect per `(consumer, event_id)` | K3; concurrent duplicate delivery test |
| | Crash between effect and acknowledgement | Redelivery | Effect and inbox row are one transaction | Effect and dedupe record commit together | K5 |
| | Out-of-order or gap in `aggregate_version` | Version check fails | Park the event; retry after the missing one; alert on age | A transition is applied only from the expected state and `row_version` | Reordered-delivery test |
| | Unknown `event_version` | Schema check | Reject, quarantine (blueprint §9.3: never guess) | No partial interpretation | Incompatible-version test |
| Temporal workers (S03) | Worker killed mid-activity | Activity heartbeat or start-to-close timeout | Activity retried on another worker | No lost goal; effect applied once by stable operation key | W1, W3 (§4.3) |
| | Worker killed mid-workflow task | Workflow task timeout | Deterministic replay | Same decisions after replay | W2, W7 |
| | Temporal service down | Start/signal errors; readiness | Relay backs off; API still accepts goals | Accepted goals stay durable in PostgreSQL | W4 |
| | Incompatible workflow code deployed | Replay test fails in CI | Deployment blocked | Open executions keep replaying | W7 |
| Model gateway (S04) | Provider timeout, 429, 5xx | Error rate; breaker state | Bounded retry, then circuit breaker; goal waits | No call without a prior spend reservation; no cap breach under races (WF-13) | Mock provider fault matrix; concurrent reservation race |
| | Crash after reserving spend | Reservation older than its bound | Sweeper releases or reconciles the reservation | Reserved total never drifts above actual plus live reservations | Kill-after-reserve test |
| | Invalid model output | Schema validation | Reject, bounded retry, then task `blocked` | Model text never changes state by itself | Invalid-plan tests (S04 gate) |
| Adapters via tool gateway (S07) | Ambiguous timeout on dispatch | Action enters `unknown` | Reconcile by operation key; never blind-retry (§8.2) | At most one provider acceptance per `action_id` | Timeout-then-provider-accepted test on the mock |
| | Crash between "attempt persisted" and provider call | Action left in `dispatching` past its bound | Sweeper moves it to `unknown`, then reconcile | No action stays in `dispatching` | Kill-in-dispatch test |
| | Policy or suppression store unreachable | Dependency error at dispatch | Deny the dispatch (fail closed) | No send without a current policy and suppression check | Dependency-down dispatch test |
| Webhook inbox (S08) | Duplicate or reordered provider event | Unique `(tenant_id, provider, external_event_id)` | Acknowledge duplicate; arbitrate by version or event time | One inbox row per provider event; opt-out wins (§8.3) | Duplicate and reorder tests; opt-out race |
| | Database down while receiving | Insert fails | Return a non-success status so the provider retries | Success is returned only after durable persistence (§12.3) | Database-down webhook test |
| | Malformed or unverifiable event | Signature or schema failure | Quarantine and alert; never passed to an agent | Raw bytes kept for verification | Forged and malformed tests |
| PWA sessions (S06) | Connection lost; app suspended | Stream closes; cursor gap | Reconnect with last-seen cursor; server backfills (§10.5) | State is server-side; the client never holds execution state | Airplane-mode and resume tests (§17.3 devices) |
| | Message sent twice after reconnect | Idempotency key replay | Same 202 as the first send | One goal per key (already proven in S01) | Offline-send replay test |
| | Approval attempted offline | No authenticated round trip | Refused; never queued for later | An approval is valid only when the server recorded it | Offline-approval test |

### 4.2 S02: outbox crash-recovery test design

**Assumptions (to be confirmed by the architecture ticket; the blueprint and ADR-004 do not fix them):**
- The relay is its own process (default of Q-10) with a role-named DSN `REVENUEOS_RELAY_DATABASE_URL` and a narrow role (default of Q-11; cross-tenant access under FORCE RLS is Q-74).
- Delivery goes through a `Publisher` port. In S02 the sink is a local dispatcher that calls each registered consumer in the consumer's own transaction on its own connection, so "published but not acknowledged" is a real window. In S03 the sink becomes "start workflow with a deterministic ID" (ADR-003).
- Claim is a short committed transaction that sets a lease and increments `attempts`; acknowledgement is a second short transaction that sets `published_at`. This is recommended over holding a row lock across the publish because only a committed claim counts the attempts of an event that crashes the relay every time (see poison rule, §4.7).

**Proposed outbox delivery states** (new nullable columns by an expand-only migration: `claimed_by`, `claim_expires_at`, `quarantined_at`, `quarantine_reason`, `last_error_code`):

| State | Predicate | Leaves by |
|---|---|---|
| pending | `published_at IS NULL`, no live claim, not quarantined | claim |
| claimed | `claim_expires_at > now()` (database time) | acknowledgement, or lease expiry back to pending |
| published | `published_at IS NOT NULL` | terminal; retention purge later |
| quarantined | `quarantined_at IS NOT NULL` | audited human requeue (back to pending, attempts reset) or audited discard mark; the row is never deleted |

**Kill points.** The relay gains test-only fault points under the existing D-12 mechanism (`REVENUEOS_FAULT_INJECT`, honoured only with `REVENUEOS_ENV=test`, refused at startup otherwise, added to `SUPPORTED_FAULT_POINTS`). At the point, the process sends itself SIGKILL, so no cleanup code runs. Expected exit status 137.

| Case | Fault point | State right after the kill | After restart and drain | Deliveries to the consumer | Business effects |
|---|---|---|---|---|---|
| K1 | `relay_kill_before_claim` | pending; `attempts = 0` | published; `attempts = 1` | 1 | 1 |
| K2 | `relay_kill_after_claim` (claim committed, nothing sent) | claimed; `attempts = 1`; inbox empty | published; `attempts = 2` | 1 | 1 |
| K3 | `relay_kill_after_publish` (consumer committed, no acknowledgement) | claimed; `attempts = 1`; inbox row exists, effect applied | published; `attempts = 2`; inbox `delivery_count = 2` | 2 | 1 |
| K4a | `relay_kill_before_ack_commit` (acknowledgement statement sent, not committed) | as K3 | as K3 | 2 | 1 |
| K4b | `relay_kill_after_ack_commit` (commit returned, process dies before its next step) | published; `attempts = 1` | unchanged; drain exits 0 with nothing to do | 1 | 1 |
| K4c | Test terminates the relay's database backend while the relay is paused at the acknowledgement point | published or claimed (both legal) | published | 1 or 2 | 1 |
| K5 | `consumer_kill_after_effect` (inside the consumer transaction, before its commit) | claimed; no inbox row; no effect | published; inbox `delivery_count = 1` | 1 committed | 1 |
| K6 | PostgreSQL of the throwaway stack killed (SIGKILL) while the relay is mid-batch | recovery after start | all seeded events published | at most `attempts` each | 1 each |

**Assertions common to every case** (read through the inspector role, as the S01 tests do):
1. No loss: every seeded `event_id` ends with `published_at` set.
2. No invention: the consumer inbox holds only seeded `event_id` values.
3. One effect: exactly one effect row per `(consumer, event_id)`; where the consumer drives a goal transition, `row_version` advanced exactly once.
4. Bounded duplicates: `delivery_count <= attempts <= 1 + number of kills in the case`, and globally `attempts <= max_attempts`. With one kill per case that is at most 2 deliveries.
5. Lease safety: for consecutive claims of one event, the later claim time is not before the earlier `claim_expires_at`, unless the same relay instance released its own claim at startup. Both values are database time.
6. The API still answers 202 and 200 during the outage of the relay (intake does not depend on the relay).

**How the test stays deterministic:**
- Kill points are code locations, not timers. No `sleep` decides an outcome.
- The relay has a `--once` drain mode: process until nothing is pending or claimable, then exit 0. The test runs it as a subprocess and asserts on exit status (137 after a kill, 0 after a drain). No background relay runs during these cases.
- One seeded event per case, batch size 1, one relay instance, a unique marker per case (the S01 `new_marker()` convention), so counts are exact.
- Restart recovery uses a fixed relay instance ID: at startup a relay releases its own unexpired claims, so K2 to K4 need no wait. One extra case uses a different instance ID and a short lease (configured for the test) to prove the expiry path; it waits on a condition with a deadline and asserts with database timestamps (assertion 5), not wall-clock durations.
- K4c has two legal outcomes; the assertions are written to be outcome-independent and the observed outcome is logged.
- A randomized soak (external `kill -9` at random times, seed printed) may run as a non-gating job. It is not gate evidence because it is not repeatable.

**How it runs without touching the owner's local database:**
- Only through `tests/fixtures/fi_stack.sh run -- pytest ...` on the throwaway project. That script already refuses the `revenueos-local` and `revenueos-gate` projects, the developer and gate ports, any project name outside `^revenueos-fi(-[a-z0-9]+)*$`, and removes only its own volume by exact name.
- The stack fixture supplies the relay DSN (throwaway password in the mode-600 state file) and a `REVENUEOS_RELAY_CMD`, following the existing `REVENUEOS_RESTART_CMD` convention: split with `shlex`, run without a shell.
- Tests carry `requires_env("REVENUEOS_RELAY_CMD")`: skipped in developer mode, FAIL in gate mode (SR-06). Before any kill, the test asserts that `REVENUEOS_FI_PROJECT` is set and the DSN port is not a reserved port.
- Hosted CI accepts only the project name `revenueos-fi`, so the relay cases run in the same `gate-fi` job after the S01 cases, not on a second project. The S01 rule "never run a faulty instance alongside S01-SEC-08" still applies.
- K6 kills only the container of that project (`docker compose -p revenueos-fi kill postgres`) through a new stack subcommand; the base compose file stays unchanged.

### 4.3 S03: durable-workflow kill tests

Local Temporal is the dev server in the `workflow` compose profile (single process, SQLite; `infra/local/README.md` states it does not represent production). The throwaway override must give Temporal its own port and its own named volume, because the base file mounts `revenueos_local_temporal`. SDK option names below are **unverified** and must be checked against the pinned SDK documentation in the S03 ticket.

Activities under test call a mock effect ledger (one table, unique on the operation key) instead of any provider. Fault points follow the D-12 mechanism.

| Case | Injection | Expected result | Assertions |
|---|---|---|---|
| W1 | SIGKILL the worker while an activity is paused at a fault point, before its effect | A new worker retries the activity after the timeout; workflow completes | Goal reaches the expected state; ledger has 1 effect; history shows 2 activity attempts |
| W2 | SIGKILL the worker between two activities (during a workflow task) | Replay on a new worker continues from history | No activity that already completed runs again (ledger attempts unchanged for it) |
| W3 | SIGKILL after the activity committed its effect, before it reported completion | Activity runs again; the ledger's unique key refuses the second effect | 1 effect, 2 attempts; the operation key is derived from workflow ID and activity ID, never from the attempt number |
| W4 | Stop and start the throwaway Temporal server with its volume | Open workflow resumes | Same workflow ID, same run continues; goal not lost |
| W5 | Relay killed after "start workflow" was accepted, before acknowledgement (K3 with the real sink) | Second start with the same ID is treated as success | Exactly one workflow execution per `(tenant_id, goal_id)`, also after the first run has closed |
| W6 | Pause or cancel signal while an activity is in flight (§17.3) | Signal is recorded; no new effect starts after it; the in-flight one is reconciled and disclosed | Ledger shows no effect with a start time after the signal's commit time |
| W7 | Replay recorded histories from the previous release against new workflow code | Replay succeeds or CI fails | Runs in CI on every change to workflow code |
| W8 | Delete nothing; run the reconciliation sweep | Every non-terminal goal has an open workflow, and every open workflow has a goal | Sweep reports 0 orphans after W1 to W6 |

"No lost goal" is assertion W8 plus the K-suite. "Repeated effects blocked" is W3, W5 and W6. Every activity must declare a start-to-close timeout and a bounded retry policy; an activity with unlimited retries and a non-idempotent effect is a review blocker.

### 4.4 SLIs, SLOs and error budgets before production

Targets marked "blueprint" are the starting proposals of §13.3; they are not achieved claims. Targets marked "proposal" are new in this file.

| SLI | Target | Source | Measurable where |
|---|---|---|---|
| Accepted-goal persistence under injected faults | 100% of cases | blueprint | **Local now** (`make gate-fi`) |
| Cross-tenant leaks in the automated suite | 0 | blueprint | **Local now** (A-07 gate, tenant tests) |
| Duplicate business effects per event or action | 0 | implied by §9.6 and the §17.2 blocker | Local from S02 (K-suite), S03 (W-suite), S07 |
| Events lost by the relay | 0 | implied by §9.6 | Local from S02 |
| Outbox publish delay (commit to `published_at`), p99 | 5 s under the local reference load | proposal | Local from S02 |
| Age of oldest unpublished, non-quarantined event | alert at 60 s | proposal | Local from S02; staging |
| Entities past their state time bound (§4.7) | 0 after one sweeper interval | proposal | Local from S02 |
| Workflow recovery after injected restarts | all cases resume | blueprint | Local from S03 |
| Goal acceptance API p95 | 800 ms under an agreed reference load | blueprint | Local baseline from S02 once a load model exists; certified only on staging (S10) |
| Chat first status acknowledgement p95 | 2 s | blueprint | Local from S06; staging |
| Queued sends after a committed suppression | 0 | blueprint | Local from S07/S08 (race tests) |
| `unknown` actions resolved or escalated to a human | 100% within 24 h | proposal (blueprint gives no window) | Sandbox from S07 |
| Restore: RPO / RTO | staging 24 h / 8 h; first enterprise tier 15 min / 4 h | `DEPLOYMENT_PROFILES.md` §5; blueprint | **Staging only** (S10 drill) |
| Rollback duration | none yet; measure, then set | blueprint silent | **Staging only** (S10 drill) |
| Authenticated text request availability | 99.9% per month after the pilot baseline | blueprint | **Real traffic only** (S11 onward). Staging probes prove the measurement, not the target |

**Error budgets.**
- Correctness indicators (persistence, isolation, duplicates, lost events, suppression, unauthorized actions) have a budget of zero. Before production, one violation fails the stage gate. In production it is an incident with a change freeze.
- Availability at 99.9% allows 43.2 minutes of failed service in a 30-day month (arithmetic, not a measurement). It applies only after the pilot baseline exists.
- Proposal for budget policy: when half of a latency or availability budget is spent inside its window, only reliability work merges until the window resets. The window and burn-rate alerts belong to the observability plan.
- Gate-test budget (proposal): a destructive test that passes only on rerun counts as failed. Flaky recovery tests are defects in the test or the system.

The blueprint requires a load model (concurrent goals, tasks per minute, database size, provider quotas) before performance is certified (§13.3). None exists; see open questions.

### 4.5 Migration safety rules, in force from S02

1. **Expand, then contract.** A release may add (tables, nullable columns, indexes, new constraint values). Removing or tightening happens in a later release, after the previous application version is no longer a rollback target.
2. **Reversible until contract.** Every expand migration has a tested downgrade (ADR-004 item 7). A contract migration is declared irreversible in its docstring and needs a backup taken before it and a recorded sign-off.
3. **Lock-time limits.** The migration session sets `lock_timeout` and `statement_timeout` (proposal: 2 s and 30 s) and retries with backoff. Forbidden on tables that hold data: index creation without `CONCURRENTLY`, adding a validated constraint in one step (use `NOT VALID`, then `VALIDATE CONSTRAINT`), column type rewrites, renames in place, adding a column with a volatile default.
4. **Backfills are not migrations.** They run as batched, resumable, tenant-scoped jobs outside the migration transaction.
5. **Applied migrations are never edited** (already stated in `STATE_MACHINES.md`).
6. **Two compatibility tests per migration:** upgrade a database that holds seeded synthetic rows (not only blank), and run the previous release's API test subset against the new schema.
7. **Static lint.** Extend `tests/ci/check_migrations.py` (today it checks RLS and role weakening only) with the forbidden patterns of rule 3. A scan of zero files must still fail.
8. **Tenant safety is unchanged:** every new tenant table has ENABLE and FORCE RLS and narrowed privileges, checked by the A-07 gate.
9. **Open executions:** from S03, a migration that changes a column read by an activity ships with a W7 replay run (§17.3 "migration during long workflow").

### 4.6 S10: backup, PITR, restore drill, rollback drill

All of this needs a staging account and is not authorized today (§6). Design only.

**Backup and PITR.** RDS automated backups with point-in-time recovery; retention as proposed in `DEPLOYMENT_PROFILES.md` §5; object storage versioning; configuration and policy bundle versions stored with the release so they can be restored to the same point (§13.5). Temporal history recovery depends on OPEN-04.

**Restore drill (isolated, timed).**
1. Before the drill, a writer inserts a heartbeat row every few seconds (sequence number plus database time) and a fixed marker set with known hashes exists.
2. Choose a target time T. Record the declare time.
3. Restore to a new instance in an isolated network with no route to providers. Start it in **reconciliation hold**: global kill switch engaged, relay not started, outbound worker queue not started.
4. Verify integrity: migration head equals the release's expected head; marker hashes match; the A-07 checks pass on the restored instance (FORCE RLS, role attributes); last heartbeat is not later than T.
5. Measure: achieved RPO = T minus the last heartbeat time; achieved RTO = time from declare to "reads served and step 4 passed".
6. Reconcile before release: list actions that were `authorized`, `dispatching` or `unknown` at T and query the sandbox provider by operation key for the window after T; list workflows that exist with no goal, and goals with no workflow (the W8 sweep); list outbox events unpublished at T. Nothing outbound is replayed until this list is empty or each item is assigned to a human.
7. Release the hold with a named human decision. Evidence goes to the stage gate file.

**Rollback drill.** Deploy release N+1 with an expand migration; run synthetic traffic; roll the image back to N while the schema stays expanded; verify N passes its smoke suite on the expanded schema, workflows started on N+1 still replay (W7), and no event is lost across the switch (K-suite assertions 1 to 3 on the traffic set). Measure the duration. A contract migration is never part of a rollback drill; its recovery path is restore.

**Local rehearsal (proposal, S03):** a `pg_dump` and restore of the throwaway stack into a second throwaway project, to exercise steps 4 and 6 early. It proves the reconciliation procedure, not PITR.

### 4.7 Degradation, backpressure, quarantine and the stuck-state rule

**What the system refuses first.** Under overload or dependency failure, refuse from the top of this list down; the last items are never shed.

| Order | Refused or delayed | How |
|---|---|---|
| 1 | Any external effect whose policy, suppression, budget or provider status cannot be confirmed | Denied at the gateway (fail closed); action stays `authorized` or moves to `unknown` |
| 2 | Exports, analytics, bulk reads | 429 `rate_limited` with `Retry-After` |
| 3 | Research and other read-only agent work | Worker queue paused; goals wait, they do not fail |
| 4 | Paid model calls | Reservation refused; goal waits or enters `paused_budget` under the existing ruling |
| 5 | New goal intake | 429 `rate_limited`, or 503 `dependency_unavailable` when PostgreSQL is unavailable (both exist in the contract) |
| Never shed | Authentication; pause, cancel and kill-switch commands; webhook persistence (it carries opt-outs); suppression checks; approval decisions; status reads needed to act on the above | Reserved capacity: own connection budget and worker queue |

**Backpressure between relay and consumers.** The relay pulls; nothing pushes into it. The outbox table is the only buffer. Batch size and in-flight claims are bounded. On publish timeout or a "busy" result the relay backs off with jitter up to a cap and claims nothing new. Claims are taken per tenant in rotation with a per-tenant share, so one tenant's backlog cannot starve the others (§13.2). When the oldest pending event exceeds a high-water age (proposal: 5 minutes), intake returns 429 for new goals; stop and cancel commands still pass. Workers scale on backlog age, not on request count (§13.2).

**Poison-message quarantine.**
- An event is quarantined when `attempts` reaches the limit (proposal: 8), or at once when a consumer returns a non-retryable rejection (unknown `event_version`, schema failure).
- The row stays; nothing is deleted. `quarantine_reason` holds an error class, never payload text.
- Later events of the same aggregate are parked by the consumer's version check, so the affected goal is surfaced as `blocked` with a disclosed reason (see open questions); other aggregates and tenants continue.
- Leaving quarantine is an audited human command: requeue or mark discarded. An alert fires on entry and repeats while the row ages.
- The same rule applies to the webhook inbox (§12.3) and to workflow activities that exhaust their retries.

**"Never permanently stuck", applied to every state machine.** The owner's ruling for `paused_budget` (`S01-ratified.md` §8.5) generalizes to this rule: every non-terminal state has a named mover, a time bound judged on database time, a timeout transition to a state a human can see, a human cancel that always works where a human may act, and a sweeper that reports violators. A property test over all states (as `packages/contracts` already does for `paused_budget`) is required for each machine.

| Machine and state | Mover | Time bound and timeout transition (values are proposals unless ruled) |
|---|---|---|
| Goal `accepted` | relay and consumer | Sweeper alerts when older than the publish-delay alert; human cancel always allowed |
| Goal `planning`, `running` | workflow | `goals.deadline` (already NOT NULL); at deadline move to `failed` with reason |
| Goal `awaiting_approval` | approver | Approval expiry moves to `blocked` (already in the transition table) |
| Goal `paused`, `blocked` | human | Reminder alerts; at `goals.deadline` move to `failed`; cancel always allowed |
| Goal `paused_budget` | human or system | Ruled: auto-cancel after 7 × 24 h; cancel always allowed |
| Outbox `claimed` | relay | Lease expiry returns it to pending |
| Outbox `quarantined` | human | Aging alert; requeue or discard |
| Action `dispatching` | gateway | Short bound, then sweeper moves to `unknown` |
| Action `unknown` | reconciler | Bounded reconcile attempts, then `requires_human` (§8.2) |
| Action `requires_human` | human | Terminal in §9.4 but open work: aging alert and escalation; the goal shows `blocked` |
| Spend reservation `reserved` | activity | Bound on reservation age; sweeper reconciles or releases |
| Approval request `pending` | approver | Expiry (window is an owner decision at S07) |
| Webhook inbox `received` | consumer | Same lease and quarantine rules as the outbox |
| Idempotency record | purge job | Deleted after 7 days (D-23); job lag is an SLI |

### 4.8 Runbooks (blueprint §21) by stage

"Drill" means run or tabletop-tested by someone other than the author (§21). The directory `docs/runbooks/` does not exist yet.

| Runbook | Written in | First drill | Re-drilled |
|---|---|---|---|
| `PAUSE_KILL_SWITCH.md` | S02 (pause, cancel); extended S07 (dispatcher block) | S02 local | S07 sandbox, S10 staging, S11 stop drills |
| `WORKFLOW_VERSIONING.md` | S03 | S03 (W7) | S10 rollback drill |
| `COST_RUNAWAY.md` | S04 (caps ship with the first provider call) | S04 with the mock provider | S10 |
| `MODEL_REGRESSION.md` | S04 | S05 (evaluation thresholds) | S11 |
| `VOICE_FAILURE.md` | S06 | S06 device matrix | S11 |
| `UNKNOWN_SEND.md` | S07 | S07 sandbox | S10, S11 |
| `WEBHOOK_OUTAGE.md` | S08 | S08 mock provider | S10 |
| `TENANT_ISOLATION_INCIDENT.md` | S09 | S09 tabletop | S10 |
| `DATA_RIGHTS.md` | S09 | S09 tabletop | before S11 |
| `SECRET_COMPROMISE.md` | S09 (local rotation tool exists: `make rotate-local-passwords`) | S10 rotation drill | S11 |
| `ENTERPRISE_ONBOARDING.md` | S09 draft | S12 | per customer |
| `DEPLOY.md` | S10 | S10 staging | S11 |
| `BACKUP_RESTORE.md` | S10 (local rehearsal notes from S03) | S10 restore drill (H6) | quarterly from pilot (`DEPLOYMENT_PROFILES.md` §5) |

Blueprint gap: §13.5 lists exercises for "stuck queue", "provider outage" and "quota exhaustion", and §21 names no runbook for the first two. Proposed additions: `STUCK_QUEUE.md` (S02: relay backlog, quarantine, sweeper findings) and `PROVIDER_OUTAGE.md` (S07: circuit breaker, reconciliation, WF-14).

### 4.9 Gate evidence per stage (reliability part)

| Stage | Contracts to design first | Gate evidence | Depends on |
|---|---|---|---|
| S02 | Outbox delivery states; relay and consumer fault points; consumer inbox; sweeper report; migration rules | K1 to K6 pass in gate mode on the throwaway stack; two-relay, poison and reorder tests; migration lint and upgrade-with-data test; `STUCK_QUEUE.md` and `PAUSE_KILL_SWITCH.md` drilled | Architecture (relay design, Q-10), security (relay role, Q-11, Q-74) |
| S03 | Activity operation-key rule; timeout and retry policy table; workflow ID policy | W1 to W8 pass; replay test in CI; `WORKFLOW_VERSIONING.md` drilled | S02 gate; architecture |
| S04 | Reservation lifecycle with expiry; provider fault matrix | Reservation race and kill-after-reserve tests; breaker test; `COST_RUNAWAY.md` drilled | Security, optimisation |
| S06 | Reconnect and backfill contract | Device resume tests; offline approval refused | UX |
| S07 | Action state time bounds; reconcile schedule | Timeout-then-accepted, kill-in-dispatch, dependency-down tests; `UNKNOWN_SEND.md` drilled | Integrations, security |
| S08 | Inbox states; arbitration rule | Duplicate, reorder, database-down and opt-out race tests; `WEBHOOK_OUTAGE.md` drilled | Integrations |
| S09 | none new | Isolation incident and data-rights tabletops | Security |
| S10 | Restore and rollback drill procedures; load model | Timed restore with reconciliation; timed rollback; measured SLO baseline; chaos cases of §17.3 infrastructure list | Observability; owner authorization |
| S11, S12 | On-call and incident process | Stop drills in the pilot; availability measured against the budget | Owner, customer |

## 5. First tickets

Issue IDs are left for the orchestrator. All tickets: synthetic data only, no network send, no production secrets, fault points test-profile only (D-12).

```yaml
- issue_id: TBD (relay-failure-contract)
  objective: "Write the S02 relay and consumer failure contract: outbox delivery states, claim and lease rule, fault-point list, K1..K6 expected-state table"
  preconditions: ["S01 gate signed", "architecture decision on relay placement (Q-10) and sink port"]
  owned_paths: ["docs/contracts/OUTBOX_DELIVERY.md"]
  interfaces_to_preserve: ["revenueos.event.v1", "outbox_events columns of 0001_a07", "POST /v1/goals"]
  constraints: ["contract only, no code", "expand-only schema proposal", "database time for every bound"]
  negative_tests: ["claim by two relays", "acknowledge without claim", "requeue without audit", "delete of a quarantined row"]
  evidence_required: ["reviewed contract", "state table checked for a timeout exit on every non-terminal state"]
  done_when: "architecture and security reviewers approve and the owner accepts the open defaults"

- issue_id: TBD (relay-crash-suite)
  objective: "Implement K1..K6, two-relay, poison and reorder tests on the throwaway stack"
  preconditions: ["relay-failure-contract approved", "S02 relay and one consumer exist"]
  owned_paths: ["tests/failure_injection/relay/**", "tests/fixtures/fi_stack.sh", "tests/fixtures/fi/**", "infra/local/gate-fi.sh"]
  interfaces_to_preserve: ["fi_stack.sh refusals and tests/ci/test_fi_stack_refusals.py", "S01 FI-001..FI-010 unchanged"]
  constraints: ["only via fi_stack.sh run", "no sleep-based outcome", "never the local or gate project", "the implementer of the relay does not write these tests (D-07 pattern)"]
  negative_tests: ["fault point set outside test profile refuses startup", "missing REVENUEOS_RELAY_CMD fails in gate mode", "reserved port refused"]
  evidence_required: ["make gate-fi output with every case named", "teardown line containers=0 volume present=0", "commit SHA"]
  done_when: "independent reviewer reproduces the run and the owner signs the S02 gate"

- issue_id: TBD (migration-safety)
  objective: "Extend the migration CI check with lock-safety lint and add upgrade-with-data and previous-version compatibility tests"
  preconditions: ["S01 gate signed", "rules of roadmap 05 §4.5 accepted or amended"]
  owned_paths: ["tests/ci/check_migrations.py", "tests/security/fixtures/bad_migrations/**", "packages/persistence/tests/**"]
  interfaces_to_preserve: ["existing S01-SEC-21 findings and exit codes", "migrations 0001 and 0002 unedited"]
  constraints: ["no change to applied migrations", "zero files scanned must fail"]
  negative_tests: ["non-concurrent index on a populated table", "validated constraint added in one step", "column rename", "downgrade missing"]
  evidence_required: ["lint self-test output on bad fixtures", "upgrade test output on seeded rows"]
  done_when: "security reviewer confirms no RLS check was weakened and CI runs the new job"

- issue_id: TBD (stuck-state-sweeper)
  objective: "Define time bounds per state, a read-only sweeper report, property tests that no state lacks an exit, and draft STUCK_QUEUE.md"
  preconditions: ["relay-failure-contract approved", "owner decision on the stuck-state defaults"]
  owned_paths: ["packages/contracts/src/revenueos_contracts/lifecycle.py", "packages/contracts/tests/**", "docs/runbooks/STUCK_QUEUE.md"]
  interfaces_to_preserve: ["GOAL_TRANSITIONS table", "decide_paused_budget_exit behaviour"]
  constraints: ["sweeper reports and alerts; it changes state only through typed transitions", "agents never cancel"]
  negative_tests: ["state with no timeout exit fails the property test", "bound judged on caller clock rejected", "sweeper cannot move a goal to completed"]
  evidence_required: ["property test output over all states", "runbook tabletop record by a non-author"]
  done_when: "reviewer passes and the runbook drill is recorded in the S02 gate file"

- issue_id: TBD (workflow-kill-harness)
  objective: "Design and build the S03 kill-test harness: throwaway Temporal, mock effect ledger, W1..W8"
  preconditions: ["S02 gate signed", "Temporal SDK version pinned and option names verified against its documentation"]
  owned_paths: ["tests/failure_injection/workflow/**", "tests/fixtures/fi/**"]
  interfaces_to_preserve: ["workflow ID derived from (tenant_id, goal_id)", "K-suite passes unchanged"]
  constraints: ["own Temporal port and volume; never revenueos_local_temporal", "mock ledger only, no provider"]
  negative_tests: ["operation key that includes the attempt number is detected by W3", "second workflow for one goal is refused", "effect after a committed pause"]
  evidence_required: ["W1..W8 output", "replay test in CI", "teardown proof"]
  done_when: "independent reviewer and owner sign the S03 gate"
```

## 6. Needs owner authorization

| Item | Why it is not authorized today | Gate |
|---|---|---|
| Hosted CI runs (they use account minutes) | Flagged in `S01_GATE.md` §5 | H3 |
| Starting S02 work | S01 gate unsigned | H3 |
| Staging cloud account, RDS, PITR, restore and rollback drills, load and chaos tests | Cloud provisioning | H6 (S10) |
| Temporal Cloud or a hosted cluster (OPEN-04) | Cloud provisioning, cost | H6 |
| Provider sandbox accounts for S07 and S08 | External accounts, terms review | H5 (for anything beyond sandbox); owner approval for sandbox sign-up |
| Paid model calls in fault tests | Paid spend; provider terms open (OPEN-05) | H4 |
| Naming an on-call person and offering any SLA | Blueprint §13.4: on-call before SLAs | H8 |
| Pilot stop drills with real recipients | Real actions | H5, H7 |
| Production deployment and any availability claim | Not authorized | H8, G6 |

## 7. Open questions for the owner

| Question | Recommended default |
|---|---|
| Relay claim: committed lease with attempt count, or row lock held across the publish? | Committed lease; it is the only one that can count and quarantine an event that crashes the relay |
| Is delivery ordered per aggregate? The blueprint is silent for the outbox | No ordering promise from the relay; consumers arbitrate by `aggregate_version` and park gaps |
| Maximum attempts before quarantine | 8, with backoff; revisit after the first measurements |
| May infrastructure faults (quarantined event, `requires_human` action) show a goal as `blocked`, or is a separate reason field needed? | Use `blocked` with a machine-readable reason; no new state |
| At `goals.deadline`, do `paused` and `blocked` goals move to `failed` or `cancelled`? | `failed` with reason `deadline_passed`; cancel stays a human act |
| High-water mark at which intake returns 429 | Oldest pending event older than 5 minutes; stop and cancel exempt |
| Who counts as "someone other than the author" for runbook drills while there is one human? | Before S10: a different agent role runs it and the owner witnesses. From S10: a second human |
| Reference load model for the 800 ms target | Owner states expected concurrent goals and tasks per minute for the pilot; until then report measurements without a pass or fail |
| Window for resolving `unknown` sends | 24 h to resolution or human escalation |
| Statement and idle-in-transaction timeouts for the app role | Set both from S02; values chosen after the first local latency baseline |
| Which stage builds the D-23 purge jobs, and under which role (Q-67, Q-74)? | S02, with a dedicated narrow role, reviewed by security |
| Local dump-and-restore rehearsal in S03 | Yes; it tests reconciliation early at no cloud cost |

## 8. Sources

Repository paths read (commit `c9d6301` checked out; gate evidence refers to `98d0a8a`):

- `AGENTS.md`
- `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §4, §6.2, §6.3, §7 (WF-10, WF-13, WF-14), §8, §9.3 to §9.6, §10.5, §12, §13, §16, §17, §18.3, §21, §22
- `docs/decisions/S01-ratified.md` (all sections)
- `docs/architecture/adr-003-durable-workflow-temporal.md`, `adr-004-postgresql-transactional-outbox.md`, `DEPLOYMENT_PROFILES.md`, `ADR_QUESTIONS.md` (Q-10, Q-11, Q-51, Q-67, Q-74), `API_DESIGN.md` (health, DB failure mapping, fault points), `C4.md` and `A07_RLS_DESIGN.md` (relay references)
- `docs/contracts/STATE_MACHINES.md`
- `docs/evidence/S01_GATE.md`, `docs/evidence/S01_TEST_PLAN.md` (failure-injection rows and run records)
- `tests/failure_injection/*.py`, `tests/fixtures/fi_stack.sh`, `tests/fixtures/fi/docker-compose.fi.yml`, `tests/ci/check_migrations.py`, `tests/ci/test_fi_stack_refusals.py`
- `infra/local/docker-compose.yml`, `docker-compose.gate.yml`, `gate-fi.sh`, `gate-s01.sh`, `README.md` (known gaps)
- `apps/api/src/revenueos_api/fault_inject.py`, `store.py`, `config.py` (`SUPPORTED_FAULT_POINTS`)
- `packages/persistence/src/revenueos_persistence/engine.py`, `migrations/versions/0001_a07_tenant_tables_rls.py`, `0002_goal_status_paused_budget.py`
- `.github/workflows/ci.yml` (job list), `Makefile` (target list)

External sources: none (web research was not permitted for this area). Temporal SDK behaviour in §4.3 is unverified and must be checked against the pinned SDK documentation.
