# Revenue OS roadmap proposals: summary for the owner

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- **Written against:** commit `c9d6301` (the twelve files in this folder are untracked additions on top of it)

## 1. What this folder is and is not

This folder holds twelve design proposals, one per specialist area, written in parallel by separate agents. This file is a summary of all twelve, written so that you can make the decisions without reading 5,365 lines. Nothing here is a decision, a ruling or a record of work done: no code, migration or test was written, and no stage is advanced by this folder. Work on stage S02 starts only after you sign `docs/evidence/S01_GATE.md` §7, and each later stage starts only after its own human gate.

**How to read the references.** "02 §4.1.6" means file `02_ARCHITECTURE.md`, section 4.1.6. "Verified" means I ran a read-only command in the repository and saw the result; everything else is a report of what a file says. Paragraphs and cells that begin "My recommendation" are mine, not the files'.

**Terms used below.**

- *Stage* (S00 to S12): a step of the build plan in blueprint §16.2. *Gate*: the signed record that lets a stage end (`docs/evidence/SXX_GATE.md`). G0 to G7 are release gates and H0 to H8 are human sign-offs in the blueprint.
- *Outbox*: the table `outbox_events`. When a goal changes, a row describing the change (an *event*) is written to it in the same database transaction, so the change and its event cannot be separated.
- *Relay*: a background program, proposed for S02, that takes unpublished outbox rows and hands them to *consumers* (programs that react to events).
- *Dedupe* or *inbox*: a table in which a consumer records each event it has handled, so that an event delivered twice has its effect only once.
- *Lease*: a time-limited claim a relay puts on a row. If the relay crashes, the claim expires and another relay can take the row.
- *Quarantine* (some files say *dead-letter*): setting aside an event that keeps failing, so it stops blocking the others.
- *Row-level security*: the PostgreSQL feature that hides every tenant's rows from every other tenant. A *role* is a database account with fixed permissions. A *connection string* is the address and account a program uses to reach the database; the repository names them with variables ending in `_DATABASE_URL`.
- *Idempotency*: sending the same request twice gives the same result and no second effect.
- *Decision record*: a short file recording one architecture decision (the repository calls these ADR files, `docs/architecture/adr-NNN-*.md`).
- *Policy/tool gateway*: the single checkpoint every outside effect must pass (decision record adr-005).
- *Server-sent events*: a way for the server to push a live stream of updates to a browser. *OpenAPI document*: a machine-readable description of the API.
- *Paise*: one hundredth of a rupee; all money is stored as whole paise.

## 2. Index of the twelve files

| File | Lines | What it decides or proposes |
|---|---|---|
| `01_RESEARCH.md` | 397 | Compares the blueprint with current products and standards, lists India compliance topics for a lawyer, and designs the S05 research method on synthetic data only (source classes, claim and evidence contracts, the 200-profile test set). |
| `02_ARCHITECTURE.md` | 446 | The contract-first design for S02: command endpoint, goal state table, relay with a lease, consumer inbox, one new migration, negative cases; plus a one-row-per-stage plan for S03 to S12 and five S02 tickets. |
| `03_SECURITY.md` | 468 | Database roles and permissions for S02, a 33-row S02 security test list, threat changes for S03 to S12, the security design of the policy/tool gateway, and process controls to add before any S02 code merges. |
| `04_INTEGRATIONS.md` | 475 | One adapter contract for every outside provider, inbound webhook handling, fake providers and their failure modes, a 19-item checklist before the first real call. In S02 it asks only for contract types, no provider code. |
| `05_RELIABILITY.md` | 399 | What S01 does and does not prove about failures, six relay kill tests for S02, migration safety rules, service targets, restore and rollback drills, and a rule that no state may be permanently stuck. |
| `06_REALTIME_USAGE.md` | 426 | The live event stream (a paged read in S02, server-sent events at S06), what "pause immediately" means and how to prove it, and the usage ledger that enforces the spend caps (S04). |
| `07_OBSERVABILITY.md` | 449 | Which records are durable truth and which are best-effort telemetry, how one request is traced through events, a field registry that makes unsafe log fields impossible, and the S02 metrics, alerts and runbooks. |
| `08_OPTIMISATION.md` | 444 | A measure-first rule (it contains no measurements), a local performance stack and baseline, the S02 data-shape decisions that are costly to change later, model cost rules for S04, and CI shortcuts that are forbidden. |
| `09_NEXT_GEN.md` | 424 | Fourteen newer agent capabilities, each marked plan, keep-the-door-open or decline, and six small design "seams" so the declined ones stay possible later. |
| `10_AGENT_MADE.md` | 486 | How agents should deliver S02 onward: owned paths, commit trailers naming implementer and reviewer, automatic protection of frozen records, the gate as a checked file; plus a provenance record for agent output inside the product. |
| `11_SEO_GEO_AEO.md` | 450 | A future public website and how search engines and AI assistants would read it. Its main rule is honesty: a claims register tying every public statement to evidence. Nothing is published before gate H6. |
| `12_AX_UX.md` | 501 | The operator's conversation screens state by state, what an approval card must always show, accessibility, and how the same API should serve software agents (recovery table per error code, a committed OpenAPI document). |

## 3. Combined plan for stage S02 "State and events"

The blueprint (§16.2, verified at line 1221) defines S02 as: typed goal state machine, outbox relay, consumer dedupe, cancel and pause, event audit. Its exit tests are: outbox crash recovery, invalid transition denied, dedupe under concurrency. Section 4 lists where the files disagree about the items below; this section states the common shape.

### 3.1 Components

| Component | What it does | Source |
|---|---|---|
| Command endpoint `POST /v1/goals/{id}/commands` | Accepts `pause`, `resume`, `cancel` with the goal version the caller last saw. Agents may trigger nothing. | 02 §4.1.1, §4.1.4; 03 §4.1 (who may send which command); 06 §4.6; 12 §7 |
| Transition service | One library function that changes a goal's state: one transaction, database clock, a guarded update that succeeds only if state and version are still what the caller expected, and the event written in the same transaction. | 02 §4.1.3; 06 §8 (`goal-commands-pause-barrier`); 08 §6.1 |
| Outbox relay | A separate process in a new `apps/workers` package. Claims unpublished events with a lease, delivers them, marks them published. | 02 §4.1.1, §4.1.6; 05 §4.2; register default for Q-10 |
| Consumer dispatcher and inbox | Runs each consumer in the event's tenant context and records the event id in the same transaction as the consumer's effect. | 02 §4.1.7; 03 §4.1 (event integrity rules 1 to 6); 05 §4.2 |
| First consumer | 02 proposes only an `audit_recorder`. | 02 §4.1.7 |
| Audit log | New append-only table recording every transition and every refused command. | 02 §4.1.5; 03 §4.2 (S02-SEC-28); 07 §4.1 |
| Paged event read `GET /v1/goals/{id}/events` | Lets a client fetch a goal's events after a cursor. Only 06 places it in S02; it is the base of the S06 live stream. | 06 §4.1 to §4.3 |
| Telemetry package | `packages/observability`: a registry of allowed log fields and metric names; no hosted service. | 07 §4.4, §8 (step L0); 02 §4.5 |
| Idempotency purge job | Deletes idempotency records older than 7 days (ruling D-23). | 02 §3; 05 §7; 10 §10; 03 §7 (conditional) |
| Performance baseline | A separate local stack that records statement counts and timings before S02 changes the request path. | 08 §5 |
| Contract-only additions | Types with no behaviour: integration contract (04 §5.7), two reserved research event names (01 §9), delegation field and open goal-type vocabulary (09 §7 seam A), presentation tables and static OpenAPI file (12 §8), crawler headers on the API (11 §10). | as cited |

### 3.2 Database changes and roles

All files that touch the schema assume one new migration; migrations 0001 and 0002 stay untouched (02 §4.1.5). Three tickets claim that migration (02 `ROS-S02-003`, 06 `goal-event-log-seq-and-paged-read`, 10 `ROS-S02-state-machine`), so it needs one owner.

| Change | Source |
|---|---|
| `goals`: new columns `interrupted_status` (the state to return to on resume) and `status_entered_at` | 02 §4.1.5. `docs/contracts/STATE_MACHINES.md` rule 5 (verified) already requires the previous phase to be stored, not inferred. |
| `outbox_events`: lease, retry and quarantine columns; a unique key on (tenant, aggregate type, aggregate id, aggregate version); an index the relay can use | 02 §4.1.5; 05 §4.2 (different column names, see section 4); 08 §6.1 |
| New `consumer_inbox`, `audit_log`, and a command idempotency table | 02 §4.1.5 |
| Optional: a per-goal counter and `seq` column (06 §4.3); a separate permanent `domain_events` table (06 §10; 08 §6.1) | see section 4 |
| Application role `revenueos_app`: first UPDATE permission, limited to named columns of `goals` | 02 §4.1.1 (five columns); 03 §4.1 (three columns). Q-73 (verified topic) requires the granting migration to make the S01 tests exercise the row-level-security path. |
| New role `revenueos_relay` with its own connection string, created by an operator step and never by a migration | 02 §4.1.1; 03 §4.1; 05 §4.2; 10 §10. 08 §6.2 recommends a different approach. |
| New role `revenueos_consumer` | 03 §4.1 only |
| Purge role with DELETE on `goal_requests` only | 03 §4.1; 02 §7; 05 §7; 10 §10. Q-67 (verified topic) asks exactly this. |
| Statement and idle-in-transaction timeouts for the app role; migration rules (expand then contract, lock and statement timeouts, upgrade-with-data test) | 05 §4.5, §7 |

### 3.3 Contracts to freeze before any code

1. The state table and the closed set of S02 triggers, including where a goal paused in `accepted` or `awaiting_approval` resumes to (02 §4.1.2).
2. Command request and result shapes and the new error code or codes (02 §4.1.4; 03 §4.1; 06 §10; 12 §8 third ticket).
3. Event types `goal.paused`, `goal.resumed`, `goal.cancelled` with payloads that hold only identifiers and fixed values (02 §4.1.4; 03 §4.1 rule 1; 06 §4.2).
4. The envelope rules: whether consumers tolerate unknown fields (Q-51) and where delegation is recorded (09 §7; 10 §8.2; 07 §4.2).
5. The relay delivery contract: claim, lease, acknowledgement, retry limit, quarantine (02 §4.1.6; 05 §5 `relay-failure-contract`).
6. The database roles design, reviewed by security before the migration is written (03 §5 `s02-db-principals-design`).
7. How correlation and causation identifiers travel from request to event to consumer (07 §10 `ROS-S02-OBS-C`; 02 §4.1.9).
8. The telemetry contract and log schema `revenueos.log.v1` (07 §10 `ROS-S02-OBS-A`, `-B`).
9. The event read contract and its cursor (06 §4.2 `stream-event-contract`).
10. The security test list, written by the security reviewer before implementation as ruling D-07 requires (03 §4.2; 02 §4.1.10; 10 §10).
11. The overdue decision records (02 §5 `ROS-S02-001`; see section 6).

### 3.4 Test and failure-injection plan

| Blueprint exit test | Proposed evidence | Source |
|---|---|---|
| Outbox crash recovery | Six kill cases K1 to K6: the relay kills itself at fixed points (before claim commit, after claim, after delivery before acknowledgement, and so on); afterwards every event is delivered at least once and has its effect exactly once. Run only on the throwaway stack through `tests/fixtures/fi_stack.sh`, in the existing `gate-fi` job, with a run-once mode for determinism. | 05 §4.2; 02 §4.1.10 (cases RL1 to RL11) |
| Invalid transition denied | Every one of the 100 state pairs tried; the 64 forbidden pairs refused with no row changed. Agents and unauthorised roles refused. | 02 §4.1.10 (TR, PV cases); 03 §4.2 (S02-SEC-19, -22) |
| Dedupe under concurrency | Same event delivered 20 times and to two relays at once; one effect. Dedupe is per tenant. | 02 §4.1.10 (CN cases); 03 §4.2 (S02-SEC-13, -15, -18) |

Further tests proposed: a pause-barrier harness showing no effect passes its gate after a pause commits (06 §4.6; 200 iterations is a proposal); concurrency cases CC1 to CC6 and budget-pause cases PB1 to PB4 (02 §4.1.10); migration scan extensions and an upgrade-with-data test (05 §4.5); statement-count and query-plan checks as deterministic gates, never wall-clock time (08 §4, §5.5); telemetry tests T1 to T15 (07 §9); a scripted client that recovers from each error code using only the published table (12 §6.5, §8 fourth ticket). None of these tests exists yet.

### 3.5 Security test list

03 §4.2 proposes 33 rows, `S02-SEC-01` to `S02-SEC-33`, in a new file `docs/security/S02_SECURITY_TEST_LIST.md`. Eight are marked as gate rows: 01 (role catalogue cannot grow unnoticed), 02 (relay role cannot read business data), 03 (the row-level-security exception is bound to the relay role), 04 (S01 UPDATE tests now exercise the policy path, Q-73), 19 (who may send which command), 20 (cross-tenant command refused), 22 (invalid transitions refused), 28 (audit is append-only and written with the transition). The other rows cover startup guards, tenant-context hygiene, forged or mismatched events, duplicate and replayed delivery, relay crash windows, poison events, two relays, suspended tenants, command races, `paused_budget` exits, error precedence, log content, the extended migration scan, the no-outbound scan and the purge role. 02 §4.1.10 lists the negative cases the list must at least cover. 03 and 10 each propose a ticket to write this list (`s02-threat-model-and-test-list`, `ROS-S02-security-test-list`); they are the same work.

### 3.6 Observability minimum

07 §6 proposes for S02: the age of the oldest unpublished event (alert at 60 seconds, also 05 §4.4), time of the relay's last success, count of events over the retry limit, duplicate deliveries seen by consumers, denied invalid transitions, and goals stuck in a state. Alert rules are written as pure functions tested locally (07 §8 step L0); no hosted monitoring is involved. Durable records (audit, events) are written in the database transaction; telemetry is best-effort and nothing durable is derived from it (07 §4.1). Runbooks: 07 §6 proposes `OUTBOX_RELAY_STUCK.md`, `DUPLICATE_PROCESSING.md`, `STUCK_OR_CORRUPT_GOAL.md`, `WORKER_OUTAGE.md`; 05 §4.8 proposes `STUCK_QUEUE.md` for the same situation as the first. `docs/runbooks/` does not exist (verified).

### 3.7 Process controls to add first

- From 03 §4.13: a protected `main` branch; a second reviewer identity; code-owner rules covering the new paths; a rule that changes to gate machinery get their own review; a minimum test count per gate; role and policy lists that CI refuses to see grow silently; marker hygiene in `tests/conftest.py`. 03 wants these before any S02 code merges.
- From 10 §5 and §6: one writer per path with a CI check; commit trailers naming ticket, implementer, test author and reviewer; an evidence wrapper so no claim exists without captured output; a machine-readable list of frozen records with a CI check; a check that question IDs come only from `ADR_QUESTIONS.md`; the gate record generated from a checked file.
- From 08 §5.2: take the performance baseline on the signed S01 commit before S02 changes the request path.
- A fact that affects the S02 gate itself (10 §4 risk AM-R4; 08 §3 gap 11; verified in `tests/revenueos_gate.py`): the S01 exclusion file `tests/gate_exclusions.toml` becomes invalid as soon as `docs/evidence/S02_GATE.md` exists. See section 4 and section 5.

### 3.8 Proposed ticket order (my merge of the twelve ticket lists)

Slugs are kept as their authors wrote them, with the file in brackets. The grouping, the order and the "same work" notes are my recommendation. 09 and 12 gave their tickets no slug, so I name them by position. No ticket starts before the S01 gate is signed.

| Wave | Tickets | Depends on | Notes |
|---|---|---|---|
| A. Owner | Sign S01 gate; rule on the S02-blocking rows of section 5 | - | Nothing below starts first. |
| B. Process, no product code | `ROS-S02-records-guard` (10), `ROS-S02-evidence-roles` (10), `ci-codeowners-hardening` (03), then `ROS-S02-gate-as-code` (10); `TBD-OPT-01` (08) in parallel | Wave A | Three of these edit `.github/` or `tests/ci/`; 10 §10 makes `ROS-S02-gate-as-code` the only editor of `ci.yml` and `Makefile`, so `ci-codeowners-hardening` and 05's `migration-safety` must hand their CI lines to it. `TBD-OPT-01` also lists "this proposal ratified" as a precondition. |
| C. Decision records and designs | `ROS-S02-001` (02); `s02-db-principals-design` (03); `relay-failure-contract` (05); `ROS-S02-OBS-A` (07) | Wave A | `ROS-S02-001`, `gateway-security-contract` (03) and `ROS-S02-OBS-A` each propose to write the decision record for blueprint ADR-014; 02 and 03 both claim ADR-009 and ADR-013. Give each record one author. Other agents are drafting two of them now (section 6). |
| D. Contracts | `ROS-S02-002` (02), which is the same work as `ROS-S02-contracts` (10) | Wave C | Should absorb `goal-command-authz-contract` (03), the third ticket of 12 §8 (goal commands and read model design), the first ticket of 09 §9 (consumer tolerance and `on_behalf_of`), `ROS-S02-OBS-C` (07) and `stream-event-contract` (06), because all of them edit `packages/contracts/**` or `docs/contracts/**`. |
| E. Security test list | `s02-threat-model-and-test-list` (03), same work as `ROS-S02-security-test-list` (10); `migration-safety` (05) | Wave D and `s02-db-principals-design` | Written by the security reviewer, not the implementer (D-07). |
| F. State machine | `ROS-S02-003` and `ROS-S02-004` (02), together the same work as `ROS-S02-state-machine` (10); `goal-commands-pause-barrier` (06) supplies its tests; `ROS-S02-OBS-B` (07) | Waves D, E; owner ruling on connection strings | One migration owner. 02 moves the repositories out of `apps/api/store.py` here, which is why the 08 baseline must come first. |
| G. Relay and consumers | `ROS-S02-005` (02), same work as `ROS-S02-relay-dedupe-audit` (10); then `relay-crash-suite` (05), `ROS-S02-OBS-D` (07) | Wave F, `relay-failure-contract` | 10's ticket also owns `packages/orchestrator/**`, which 02 §4.5 says does not exist until S03; drop that path. Includes the purge job if you rule it into S02. |
| H. Optional S02 scope | `goal-event-log-seq-and-paged-read` (06); `stuck-state-sweeper` (05); `PUB-api-crawler-headers` (11); second ticket of 12 §8 (static OpenAPI file) | Wave F and the matching decision in section 5 | Each depends on a decision that is still open. |
| I. Gate | `ROS-S02-qa-gate` (10); owner signs `S02_GATE.md` §7 | All of the above | Needs the edge exclusion question settled first (section 4). |
| Side work, contract or document only | `INT-A`, `INT-B`, `INT-C` (04); second ticket of 09 §9 (open goal-type vocabulary); first, fourth and fifth tickets of 12 §8; `PUB-claims-register`, `PUB-separation-contract`, `PUB-openapi-export` (11); `ROS-S02-OBS-E` (07); `TBD-OPT-02`, `-03`, `-04` (08); `research-outreach-compliance-in` (01) | S01 gate, and your agreement that work outside the blueprint's S02 row may be scheduled in S02 | None is needed for the S02 gate. 04 and 09 state that agreement as a precondition themselves. |
| Later stages | `research-runtime-recheck` (01), `workflow-kill-harness` (05), `INT-D` (04), third and fourth tickets of 09 §9: after the S03 gate or at S03. `usage-ledger-contract` (06), `TBD-OPT-05` (08), `gateway-security-contract` (03), `research-evidence-claim-contract` (01), fifth ticket of 09 §9: S04. `research-labelled-set`, `research-synthetic-adapter` (01): S05. `voice-transcription-contract` (06): S06. | Their own gates | Not S02 work. |

## 4. Conflicts and overlaps

### 4.1 Conflicts that affect S02

| Question | Positions | What actually differs | My recommendation |
|---|---|---|---|
| **How does the relay see all tenants' events, and with which roles?** | 02 §4.1.1: one new role `revenueos_relay` with one row-level-security exception on `outbox_events`; consumers run as the existing app role inside the event's tenant. 03 §4.1: a relay role *and* a separate `revenueos_consumer` role, plus a purge role. 08 §6.2: option B, no relay policy at all; a "narrow function" lists tenants that have work and the relay then works tenant by tenant under the existing policy. 05 §4.2 and 10 §10 assume a relay role. | Whether a cross-tenant exception exists (02, 03) or is avoided (08), and whether there are one, two or three new roles. 08 does not show how its function would see across tenants; as far as I can tell it would need a `SECURITY DEFINER` function or its own exception, and 03 §4.1 forbids such functions and the migration scan refuses them (verified in `tests/ci/check_migrations.py`). | Take the registered default of Q-11 (verified: "dedicated relay DB role with SELECT/UPDATE on `outbox_events` only, documented RLS policy"), which is 02's shape. No consumer role in S02, because 02's S02 consumer has no powers the app role lacks. Build nothing until the security reviewer has written `s02-db-principals-design` and shown on the pinned PostgreSQL that the relay role cannot read business columns (02 marks that behaviour "unverified in this repository"). |
| **A fourth connection string against the ratified rule of exactly three** | `S01-ratified.md` §8.2 (verified, line 187): "There are exactly three role-named URLs". 02 §3 and §7 say the relay string amends that ruling and ask you. 03 §4.1 adds up to three new strings without raising it; its ticket promises to keep "three existing DSN names". 10 §10 promises to preserve "three role-named DSNs" in one ticket and gives the relay its own role in the next. 08's option B needs no new string. | 02 treats it as an owner decision; 03 and 10 do not notice the collision. | You append a dated section to the decision record naming each added string and stating that the three existing ones keep their names and limits. This blocks the migration ticket. |
| **Lease columns, acknowledgement and crash recovery** | 02 §4.1.5 to §4.1.6: `claim_token`, `claimed_until`, `next_attempt_at`, `dead_lettered_at`; acknowledgement by random token; recovery only by lease expiry. 05 §4.2: `claimed_by`, `claim_expires_at`, `quarantined_at`, `quarantine_reason`; a fixed relay instance name that releases its own claims at startup; a run-once mode. 03 §4.1: the relay may update only `published_at` and `attempts`, which leaves no column to hold a lease. | Column names, how a claim is released, and whether the relay's permissions allow a lease at all. All three agree the claim must be committed and timed by the database clock. | Settle it once in 05's `relay-failure-contract` before the migration. Use 02's token acknowledgement (a relay that wakes after its lease expired cannot acknowledge someone else's claim) and 05's run-once mode for tests. Do not release claims by instance name unless names are proven unique. The relay's column permissions then follow the contract, and 03's list is widened to match. Use one word, "quarantine". |
| **Which `goals` columns may the application update?** | 02 §4.1.1: five (`status`, `row_version`, `updated_at`, `status_entered_at`, `interrupted_status`). 03 §4.1: three (the first three). | 03 wrote its list without 02's two new columns. | The permission covers exactly the columns the transition writes and no others; the security list (S02-SEC-01) freezes it. If the two new columns are accepted, that is five. |
| **Is the outbox a permanent log or a queue that is emptied?** | 02 §7: keep outbox rows forever until S09, no DELETE permission. 08 §6.1: the outbox is a transient queue, rows deleted after publication plus a grace period, with a separate permanent `domain_events` table. 06 §10: add `domain_events` as the table clients read; the outbox may be pruned. 07 §4.1: mentions a later `domain_events`. | One table or two, and whether S02 deletes anything. Blueprint §9.1 (verified, lines 615 to 616) lists both: `domain_events` as "canonical business event ledger", `outbox_events` as "commit-to-delivery bridge". | Create the two-table shape in the S02 migration because the blueprint names it and adding it later means copying history, but delete nothing from the outbox in S02 (no DELETE permission exists and the migration scan refuses one). This adds one insert per transition, so it should be in the 08 baseline comparison. |
| **Event order, and what the read cursor is** | 02 §4.1.6, §4.1.8: the relay never delivers version N+1 of an aggregate before N. 05 §7: the relay promises no order; consumers sort by version and park gaps. 08 §6.1: consumers order; the client cursor is `aggregate_version`. 06 §4.3: a new per-goal counter `seq`, increased as the last write before commit, is the cursor; it rejects timestamps and global sequences (ruling D-19, verified, forbids global cross-tenant sequences). | Who enforces order (relay or consumer) and whether the cursor is the goal's version or a new counter. In S02 the goal is the only aggregate, so the two cursors give the same numbers; they diverge at S03 when tasks or approvals produce events under a goal. | Relay enforces per-aggregate order and consumers still reject a gap (both, as defence in depth). Publish the S02 cursor as an opaque string (12 §10 recommends one opaque cursor convention) so the server can move from version to `seq` without a contract change, and decide the counter before S03. |
| **Is the event's version the goal's version, or one more?** | 02 §4.1.3: the event's `aggregate_version` equals the `row_version` returned by the update. 03 §4.1 rule 3: it must equal the goal's `row_version + 1`. | Probably the same rule seen before and after the update, but the two sentences cannot both go into a contract. | The contracts ticket states one sentence with a worked example. |
| **Where is the audit row written?** | 02 §4.1.7: by the `audit_recorder` consumer after delivery (refusals are audited in the request transaction). 07 §4.1 rule 1 and 03 S02-SEC-28 (a gate row): in the same transaction as the state change. | With 02, a committed transition has no audit row until the relay delivers; with 07 and 03 it can never lack one. | Same transaction. Keep a first consumer to prove delivery and dedupe, but do not call what it writes the audit log. |
| **Does anything in S02 move a goal automatically?** | 02 §4.1.2, §4.1.7: no; the trigger set is the three commands, and `accepted` to `planning` arrives in S03. 06 §4.2 lists `goal.planning_started`, `goal.blocked`, `goal.failed` as S02 event types. 03 §4.1 gives its consumer role UPDATE on goals. 05 §4.7 and §7: a goal reaches `failed` at its deadline and shows `blocked` when an event is quarantined (`stuck-state-sweeper`). | Whether S02 has system-triggered transitions. | No automatic transitions in S02. The blueprint row does not ask for them and each needs an actor and permissions that do not exist yet. Report overdue or stuck goals through the 07 metric; reserve the three event names; decide deadline behaviour with S03 timers. |
| **Pausing a goal that is already paused** | 02 §4.1.10 case TR2: 409 error. 06 §4.6: success, current state returned, no new event. | Error or quiet success. | Quiet success for a request that asks for the state the goal is already in, with an audit row. Pause is the safety control; it should never look as if it failed. A stale version number still gets the version error. |
| **New error codes and the command body** | 02 §4.1.4: two codes, `invalid_transition` and `version_conflict`, and a body with `reason_code`. 06 §10: one code `state_conflict`. 12 §10: one new 409 code. 03 §4.1: body carries only the command and the expected version. | One code or two; whether a reason travels in the request. | Two codes, because the caller's next step differs (re-read and retry, or stop); 12's recovery table depends on that difference. `reason_code` only as a fixed list of values, never free text, confirmed by the security reviewer. |
| **Do consumers accept unknown event fields (Q-51, verified topic)?** | 02 §4.1.7: no, strict. 03 §4.1 rule 2: unknown fields accepted inside `payload` only. 09 §7 seam A: consumers accept unknown *envelope* fields; producers stay strict. | Where tolerance applies. Blueprint §9.3 (verified, line 710): "Consumers ignore unknown additive fields and reject incompatible event versions". | 03's position: it honours the blueprint sentence and keeps the envelope closed, which ruling D-02 ties one-to-one to the outbox columns (verified). |
| **Where is "acting on behalf of" recorded?** | 09 §7: a new optional envelope field `on_behalf_of`, designed in S02. 10 §8.2: in the payload, because D-02 fixes the envelope's field names. 07 §4.2: no envelope change in S02. | Envelope or payload, and when. | No envelope change in S02; no agent actor exists before S04. Reserve the name and decide before the S04 contracts freeze. A new envelope field also means a new outbox column and an appended amendment to D-02. |
| **Scope of `correlation_id`** | 02 §4.1.9: the goal's first correlation id is copied onto every later event of that goal. 07 §4.2: a new id for each outside stimulus (each command). | Per goal or per request. | Per stimulus (07). The goal id already links a goal's events; a per-goal correlation id adds nothing and hides which command caused which event. |
| **Quarantine: limit, release, visibility, effect on the goal** | 02 §7: limit unstated, nobody may requeue in S02 (the admin plane, Q-17, is not built). 05 §4.7: 8 attempts or immediately on a non-retryable fault; audited human requeue or discard; goal shown `blocked`. 03 §4.1, §7: a separate quarantine table readable by the `security_compliance` role. 07 §6: over-limit events raise a ticket-level alert. 12 §5.4: for an outbox event whose tenant does not match, the operator sees nothing; admin alert only. | The number, whether a release path exists in S02, who can see it, and whether goals change state. | Fix the limit in the delivery contract as a setting (8 is an unmeasured proposal). In S02: alert plus a runbook step for the operator at the database, no API to requeue, no goal state change, nothing in the operator screens. Revisit with the admin plane. |
| **Inbox shape and key** | 02 §4.1.5, §4.1.7: insert-only, key (tenant, consumer, event id). 05 §4.2: adds `delivery_count`, which needs UPDATE. 08 §6.1 and 05: key (consumer, event id) without tenant. 03 rule 4: key with tenant. | Whether the consumer needs UPDATE, and whether the key starts with the tenant. | Insert-only with the tenant in the key. Count duplicates in the 07 metric instead of a column. |
| **Fairness and backpressure** | 02 §4.1.8: oldest first across all tenants in S02; fairness at S10. 05 §4.7 and 08 §6.2: rotate between tenants; bounded rows per tenant per batch. 05 §4.7: goal intake returns 429 when the oldest pending event is older than 5 minutes. | Whether one busy tenant can delay the others, and whether a relay backlog may refuse new goals. 05 §4.2 itself asserts that intake must not depend on the relay. | Oldest first with 08's per-tenant bound per batch. No intake 429 in S02: it changes S01 behaviour and the ratified error order (Q-71). |
| **When does the S01 edge exclusion expire?** | 03 §3.2, §4.9, §7: at the first non-local deployment, expected at S09 or S10. 10 §4 (AM-R4) and 08 §3 (gap 11): the file is invalid the moment `S02_GATE.md` exists. | 03 contradicts the repository. Verified: `tests/revenueos_gate.py` rule 5 invalidates the file when "any `docs/evidence/S<NN>_GATE.md` with NN >= 02 exists", and the file's own header says not to edit the rules to keep it alive. | Treat 10 as correct. Either a local edge that returns the 413 response is built during S02 (10 §13 default) or you rule a new named exclusion and the gate machinery is changed under review. Decide early; it blocks the S02 gate record, not the start. |
| **Purge job timing** | 05 §7, 10 §10, 02 §7: build in S02. 03 §7: only if retention (Q-16) is ruled, else defer. 08 §14: retention should read "at least 7 days", not exactly. | Whether the retention value is settled. Verified: ruling D-01 says retention is 7 days "enforced by a purge job", and D-23 says "purge job built and tested in S01 or S02". The register text of Q-16 still says "Policy at S02". | The value is ruled; S01 did not build the job, so D-23 makes it S02 work. The DELETE permission cannot come from a migration (the scan refuses it), so it is an operator step like the inspector role (Q-61). |
| **OpenAPI document timing** | 12 §8: generate and commit a static file in S02; the runtime endpoint stays off. 11 §10 `PUB-openapi-export`: a design note only in S02; no public reference until there is an audience. 02 §4.2: OpenAPI is frozen at S06. | An internal committed file versus publication; the two are compatible if kept apart. Verified: the app sets `openapi_url=None` and no OpenAPI file is tracked. | Commit the static file in S02 after the command contract is frozen, with a test that it matches the app; keep the runtime endpoint off; publish nothing. |
| **Second reviewer identity** | 03 §7: name a second human account before any S02 merge. 10 §13: commit trailers from S02; separate account before S07; human reviewer before G5. | How soon. Verified: all 29 commits have one author name. | Trailers and the role log from the first S02 ticket. A second account before S02 merges if you can arrange it; otherwise record the gap as an accepted risk that expires before S07. |
| **Audit hash-chain timing** | 02 §7: fix the record form now, chain by S09. 03 §7: chain designed before S07, verified at S09. 07 §12: mechanism decided at S02 design, verified at S09. | When the design is due. | Fix the canonical record form in S02 (all three agree), design the chain before S07 when sandbox effects begin, verify at S09. |

### 4.2 Conflicts that affect later stages

| Question | Positions | My recommendation |
|---|---|---|
| **A goal paused for budget while earlier calls are still running** (S04) | `STATE_MACHINES.md` rule 4 (verified): `paused_budget` must have no in-flight provider call, "the reservation is refused before the call, so no call starts". 12 §5.4 displays "No provider call is in flight". 06 §3, §5.4, §10: calls reserved earlier in parallel may still be running; allow, disclose, and amend rule 4 by an appended section. 04 §5.2: a receipt query may still run, paid from an allowance reserved with the dispatch. | 06's observation is logically right: the rule's reason covers new calls, not calls already started. Nothing calls a model before S04, so decide at S04 design: amend rule 4 by appended section to "no new call starts; earlier calls may finish and are shown", and change 12's wording to match. Until then 12's sentence must not be shown unless enforced. |
| **Data for S05 research** | 01 §5, §13 and 04: synthetic only; ruling D-13 (verified: "no ingestion adapter for real sources exists until G5") overrides blueprint G3. 03 §4.5 and 10: synthetic or an owner-approved dataset at G3 (blueprint line 1205, verified: "read-only with approved dataset"). | Synthetic only, the restrictive reading, stated by you in an appended section so the override is explicit. |
| **External agent access** | 04 §5.6 and 12 §6.4: internal use only through S09; revisit at S09. 09 §12: first use at G7. | Decide at S09 design; expose nothing before G7 authorization. |
| **Live stream re-check of tenant status and stream count** (S06) | 06 §4.5: re-check every 5 seconds, one stream per goal, at most 5 per principal. 08 §9: at least once a minute ("security decides"), one multiplexed stream per tab. | Security decides at S06; the stricter 5 seconds until measured. Both numbers are unmeasured. |
| **How the idempotency key of an outside action is derived** (S03/S04) | 04 §5.2: hash of action id, contract, operation, tenant. 06 §5.6: from agent run, task and step. 05 §4.3: workflow id plus activity id. | One definition, in the gateway contract, used by all three; 04's is the most complete. |
| **Price representation and unknown outcomes** (S04) | 08 §7: whole paise per million tokens. 06 §5 and 04 §5.2: decimal strings in a price book for non-whole rates. 06 §5.3: an unknown outcome is settled at the assumed maximum after 15 minutes. 04 and 08: the hold stays until reconciled. All agree on rounding up to a whole paisa, minimum 1. | Decide in `usage-ledger-contract`. Keep the hold until reconciliation, with an alarm on age. |
| **Inbound webhooks that fail verification** (S08) | 04 §5.3: for a request that fails the signature check, keep bounded metadata and a hash of the body, not the body (the raw bytes are stored only for events that pass). 05 §4.1: for a malformed or unverifiable event, "raw bytes kept for verification". | 04. Raw unauthenticated bytes can carry personal or hostile content. |
| **Log retention** (S10) | 01 §5: a reported CERT-In direction asks for 180 days of logs (search summary, unverified). 07 §12: 30 days of traces, 13 months of metrics. `PRIVACY_DATA_MAP.md` (verified): 30 to 90 days, owner decision. | Hold; ask a lawyer before S10 (01's default). |
| **Status of ruling D-15 (verified meeting definition)** | 01 §2: "Ratified". 09 §2 and 12 §5.5: "pending owner signature". | The record says both (verified): its header and line 76 say signed off 2026-12-12; the D-15 row and the §3 heading still say pending. 01 matches the header. The record is frozen; an appended line could state which wording holds. |

### 4.3 Overlaps and other frictions

- Ownership of `packages/contracts/**` and `docs/contracts/**` is claimed by tickets in 02, 03, 04, 06, 07, 09, 10 and 12; of `.github/` and `tests/ci/` by 02, 03, 05 and 10. Section 3.8 proposes one owner per wave.
- 08 §4 asks that nothing in the S01 request path change before a baseline exists; 02's `ROS-S02-003` moves the repositories. Order solves it (baseline first).
- 11's `PUB-api-crawler-headers` adds a `/robots.txt` route to the API in S02. This changes the ratified "any other path is 404" behaviour, which 11 itself lists as needing your ruling.
- Runbook names overlap (05 `STUCK_QUEUE.md`, 07 `OUTBOX_RELAY_STUCK.md`).
- 02 §1 notes that `AGENTS.md` says the blueprint wins a conflict, while the ratified record's header (verified) says the record wins over earlier documents "until the artifact is amended" and records blueprint conflicts as explicit overrides. 02 asks you to state the precedence in one sentence.

### 4.4 Where files agree independently

- The relay claim is a committed lease timed by the database clock, using `FOR UPDATE SKIP LOCKED` so two relays never take the same row (02, 05, 08).
- Delivery is at-least-once; the effect is made exactly-once by an inbox row written in the same transaction as the effect (02, 03, 05).
- A transition is one guarded update plus its event in one transaction (02, 03, 06, 08, 10), with a unique key on the aggregate version (02, 08).
- Agents never trigger a goal transition and never take a goal out of `paused_budget` (02, 03, 06, 12).
- A supervisor may not resume a goal until step-up authentication exists at S09 (02, 03); before S09, step-up exists only as a synthetic assertion in local and test profiles (03, 12).
- Event payloads carry identifiers and fixed values only, never text or personal data (01, 02, 03, 06, 07).
- Every rule about time uses the database clock (02, 05, 06); `goal.created` uses the application clock today (02, 08; verified in `store.py` line 420).
- No role bypasses row-level security and no migration creates roles or privileged functions (02, 03, 10).
- Tenant status and other authoritative checks are never cached (03, 08); live streams hold no pooled database connection while idle (06, 08).
- Money rounds up to a whole paisa, minimum 1 (04, 06, 08); budget is reserved in the order goal, tenant-day, platform-month (06, 08).
- A new error code is needed for commands (02, 03, 06, 12).
- The oldest-unpublished-event alert is set at 60 seconds (05, 07), a proposal in both.
- Models stay mocked until you authorise spending (all files).
- The security reviewer writes the test list before implementation (02, 03, 06, 10); crash tests run only on a throwaway stack (02, 05).
- The decision records for blueprint ADR-009 and ADR-014 are missing (02, 03, 07, 10), and the purge job is not built (02, 05, 10).
- Two external reports appear in both 01 and 09, both from search summaries only: the Temporal and OpenAI Agents SDK integration reached general availability, and the Model Context Protocol has a 2026-07-28 revision.

## 5. Decisions for the owner

Existing question IDs are cited only where a file used them, and I checked each against `docs/architecture/ADR_QUESTIONS.md`. All cited IDs are about the topic claimed, with two notes: Q-52 is about how to read the blueprint's transition list, so 02's "resume target" gap is related to it but is a new sub-question; and Q-16 ("policy at S02") has in substance been answered by rulings D-01 and D-23 (7 days). New questions carry no ID; the orchestrator assigns them. "Blocks S02 start" is my judgement of whether the first S02 design or contract ticket can be written without the answer.

| Question in plain words | Recommended default (the files', unless marked mine) | Asked by | Answer by | Blocks S02 start |
|---|---|---|---|---|
| Will you sign the S01 gate (after the hosted CI run, the demo and the teach-back)? | Prerequisite, not a default | all | before S02 | Yes |
| How may the relay read every tenant's unpublished events? (Q-11, Q-74) | One relay role, one documented exception, security-reviewed (mine: section 4.1) | 02 §7, 03 §7, 08 §14, 05 §7 | S02 design | Yes |
| May new database connection strings be added to the ratified "exactly three"? | Yes, by appended section naming each | 02 §7 | S02 design | Yes |
| Where does a goal paused in `accepted` or `awaiting_approval` resume to? (related to Q-52) | Refuse resume, allow cancel, until the two extra transitions are ruled | 02 §4.1.2, §7 | S02 contracts | Yes |
| Do consumers accept unknown event fields? (Q-51) | Inside the payload only (mine; files differ) | 02, 03, 09 | S02 contracts | Yes |
| Is the outbox permanent, or a queue beside a permanent `domain_events` table? | Two tables, nothing deleted in S02 (mine; files differ) | 02 §7, 06 §10, 08 §14 | S02 design | Yes |
| What is the event read cursor: goal version or a new per-goal counter? | Opaque cursor in S02; counter decided before S03 (mine) | 06 §10, 08 §14, 05 §7 | S02 contracts | Yes |
| Is the audit row written with the transition or by a consumer? | With the transition (mine; 03 and 07 against 02) | 02, 03, 07 | S02 design | Yes |
| What does the first S02 consumer do, and does anything move goals automatically in S02? | Delivery proof only; no automatic transitions | 02 §7, 05 §7 | S02 design | Yes |
| One new error code or two; is pausing a paused goal an error? | Two codes; quiet success (mine) | 02, 06 §10, 12 §10 | S02 contracts | Yes |
| May a supervisor resume a goal before step-up exists? | No | 02 §7, 03 §7 | S02 contracts | Yes |
| Are refused commands audited? | Yes, one record with a fixed reason | 03 §7 | S02 contracts | Yes |
| Is the purge job built in S02, and which role runs it? (Q-67) | Yes; a role with DELETE on `goal_requests` only, granted by an operator step | 02, 03, 05, 08, 10 | S02 design | Yes |
| Which document wins when the blueprint and a ratified ruling disagree? | One sentence from you; 02 proposes the ratified record until the blueprint is amended | 02 §7 | before S02 | Yes |
| Which decision records are written now, and by whom? | All four overdue ones in the first S02 ticket (02); two are being drafted now | 02 §7, 03, 07, 10 §13 | before S02 | Yes |
| Which records are frozen, where do tickets live, and who assigns ticket IDs? | List in `docs/process/FROZEN.toml`; tickets under `docs/process/`; orchestrator assigns | 10 §13 | first process ticket | Yes |
| Are the S02 security tests numbered `S02-SEC-nn` in a new list file? | Yes; one list per stage, IDs never reused | 03 §7 | before the list is written | Yes |
| May contract-only work from other areas (integrations, next-generation seams, public-site, presentation tables) be scheduled inside S02? | Mine: yes for documents and types only, after the core contracts ticket, never on the gate's critical path | 04 §6, 09 §9, 11 §10, 12 §8 | S02 planning | Yes (for scope) |
| When must a second reviewer account exist, and when does a human sign H2? | 03: before S02 merges. 10: trailers now, account before S07 | 03 §7, 10 §13 | before first S02 merge | No (blocks merging) |
| What happens to the edge-413 exclusion when the S02 gate record is created? | Let it expire; build a local edge in S02 (10) | 10 §13, 03 §7 | before S02 gate | No (blocks the S02 gate) |
| Is the hosted CI run required at every stage gate? | Yes | 10 §13 | S02 gate | No |
| Quarantine: retry limit, who may release, who may see? (admin plane is Q-17) | 8 attempts as a setting; no release API in S02; admin alert only (mine, section 4.1) | 02, 03, 05, 12 | S02 delivery contract | No |
| Does `correlation_id` identify the goal or the single request? | The request (07) | 02, 07 §12 | S02 contracts | No |
| Should `goal.created` move to the database clock? | Yes | 02 §7 | S02 | No |
| Set statement and idle-in-transaction timeouts for the app role? | Yes from S02; values after the first baseline | 05 §7 | S02 | No |
| What load should the system be measured against? Who may change the statement budget? | You state expected goals per minute; until then report without pass or fail | 05 §7, 08 §14 | S02 baseline | No |
| What happens when a goal's deadline passes? May the system cancel? | Nothing automatic in S02; the system never cancels (02). 05 proposes `failed` | 02 §7, 05 §7 | S03 | No |
| Is one idempotency key space shared by all endpoints of a tenant? | Yes | 02 §7 | S02 contracts | No |
| Commit a static OpenAPI file in S02? Add `/robots.txt` and a no-index header to the API? | Yes to both; runtime OpenAPI endpoint stays off | 12 §10, 11 §12 | S02 | No |
| Are recovery hints sent in error responses or only documented? | Documented table only until S04 | 12 §10 | S02 | No |
| Trace id form, inbound trace headers, tenant as a metric label | Derived from request id; ignore inbound headers; no tenant label | 07 §12 | S02 | No |
| When is the audit hash chain designed? | Form fixed in S02, chain before S07, verified S09 | 02, 03, 07 | S02 for the form | No |
| Record the alternative to the workflow runtime in a new decision record? | Yes, at S03 | 01 §13 | S03 | No |
| Local dump-and-restore rehearsal? | Yes, at S03 | 05 §7 | S03 | No |
| Does S04 pass its gate on the mock model only? (model provider is Q-111) | Yes; real adapter stays behind a refusal guard | 03 §7 | S04 | No |
| Where is delegation recorded, and when does the goal-type vocabulary open? | Decide before S04 contracts (mine); 09: design in S02, switch at S04 | 09 §12, 10 | S04 | No |
| May a budget-paused goal have earlier calls still running? | Allow, disclose, amend rule 4 by appended section (06) | 06 §10, 12 §10 | S04 | No |
| Is the platform-wide monthly cap shared by all tenants? (caps are Q-70) | Add a per-tenant monthly cap before any shared use | 06 §10 | S04 | No |
| Price unit, rounding, hold lifetime for unknown outcomes; provider-side caching or batch mode | Whole paise, round up; hold until reconciled; no caching, no batch | 06 §10, 08 §14, 04 §8 | S04 | No |
| Are prompts stored? Is vendor tracing allowed? (Q-13) | Not stored; vendor tracing off | 07 §12, 10 §13 | S04 | No |
| Which protocol revision is pinned, and may agent-framework plug-ins be used? | Pin at use; none until the gateway is proven | 01 §13, 09 §12 | S04 | No |
| What is a "decisive claim", and what rule passes the S05 precision gate? | 01's definition; point estimate at least 85% and lower bound at least 75% | 01 §13 | S05 | No |
| Does ruling D-13 fully override the blueprint's "approved dataset" at G3? Any person data in S05? | Yes; none | 01 §13, 03, 10 | S05 | No |
| Who holds the blind test set, and who labels it? | Someone who is not the builder; independence rule in 01 §8 | 01 §13 | S05 | No |
| How are approvals exercised before step-up exists? | Synthetic step-up assertion in local and test only | 03 §7, 12 §10 | S06 | No |
| Approval card fields, plan visibility, budget-pause wording, usability thresholds | As 12 §5.3 proposes | 12 §10 | S06 | No |
| One stream per goal or per conversation (Q-36); a "pause all" command (Q-33); list convention (related to Q-34); replay limit | Goal-level read in S02, conversation stream at S06; 1,000 events or 30 days | 06 §10, 12 §10 | S06 | No |
| Voice limits and languages (Q-117, Q-118, Q-119), browser support (Q-114 to Q-116), web push (Q-122) | Register defaults stand | 06, 12 | S06 | No |
| Lawful basis for contacting people in India; unsubscribe at any volume; disclosure that a message is AI-written | Recorded consent only; yes; decide with a lawyer | 01 §13, 10 §13 | S07, with H5 | No |
| Opt-out scope and who may remove a suppression | Whole tenant; humans only, highest risk tier | 04 §8 | S07 | No |
| Webhook route shape, failure response, body limit, database role for inbound | As 04 §5.3; 64 KiB | 04 §8 | S08 (route shape before `INT-B`) | No |
| External agent access and delegated principals | None before S09; decision at S09; nothing exposed before G7 | 04 §8, 09 §12, 12 §10 | S09 | No |
| Is S09 staging the first non-local deployment? Which provider sandboxes before H5? | Treat it as such; sandboxes at S10 staging | 03 §7, 04 §8 | S09 | No |
| Log retention, service targets, alert routing, who drills runbooks; Temporal hosting (Q-112) | Hold for a lawyer on retention; other numbers after measurement | 01, 05, 07 | S10 | No |
| Is the pilot assumed to start after the reported May 2027 data-protection dates? Log retention of 180 days? | Assume after; ask a lawyer | 01 §13 | G5 | No |
| Product name, legal entity, domain; is the repository public; earliest publication; AI training crawlers; who reviews public claims | Not before H6; disallow training crawlers until decided | 11 §12 | before any publication | No |
| Standing goals, grant lifetimes, private models, outcome pricing, a register of declined capabilities | As 09 §12; decline register yes | 09 §12 | S09 to G7 | No |

## 6. Leftovers from S01 that the files found

Each item was checked with a read-only command. "At `c9d6301`" means I inspected that commit with `git show` or `git ls-tree`.

| Item | Reported by | Result of my check |
|---|---|---|
| `make demo` target | 10 §2, §13 | **Reported missing at commit `c9d6301`; confirmed** (no "demo" in that commit's `Makefile`, although `DEPLOYMENT_PROFILES.md` line 159 lists it for S01 and `S01_GATE.md` lines 74 and 87 require the owner to see the demo). Another agent has since added an uncommitted `demo:` target and two untracked scripts in `infra/local/`; I did not review or run them. |
| Decision records for blueprint ADR-009 (sandbox-only outbound) and ADR-014 (privacy-safe observability) | 02 §3, 03, 07 §3, 10 §2 | **Reported missing at commit `c9d6301`; confirmed** (only `adr-001` to `adr-008` exist there; ruling D-24, verified, required both in S01). Untracked files `adr-009-sandbox-only-outbound.md` and `adr-010-pii-safe-observability.md` have since appeared in the working tree; I did not review them. D-24 also time-boxes blueprint ADR-008 (packs) and ADR-013 (human approval for risk) to S02; neither exists. |
| Idempotency purge job | 02 §3, 05 §2, 10 §2 | Confirmed not built: the only match for "purge" in `apps`, `packages`, `tests`, `infra` at `c9d6301` is a comment at `apps/api/src/revenueos_api/store.py` line 119. D-23 (verified) allows S01 or S02, so it is now due in S02. |
| Stale stage line in `README.md` | 11 §2 | Confirmed: line 8 reads "Current stage: **S00 complete — awaiting owner sign-off**", while `S01_GATE.md` line 3 reads "EVIDENCE RECORDED — AWAITING HUMAN SIGN-OFF". |
| All eight decision records still "Proposed"; stale text in them | 02 §3 | Confirmed: each `adr-00N` file has "Status: Proposed". `adr-008` still names the error `idempotency_conflict` and says keys never expire, both superseded by D-01 and D-23. |
| Question register rule 1 says "next free: Q-102" | 10 §3 (AM-L7) | Confirmed, and the register's last line explains it: rule 1 is left as written and superseded by a dated note there that gives the current next free ID. |
| No-outbound scan covers only `apps/api/src` | 02 §3 | Confirmed: `DEFAULT_TARGETS = ("apps/api/src",)` in `tests/ci/check_no_outbound.py`. A new `apps/workers` would not be scanned until this is extended. |
| No statement or idle-in-transaction timeout | 05 §2 | Confirmed: the only mention in `apps`, `packages`, `infra` is an error-code comment. |
| Test marker range ends at 88 | 03 §3.2 (SR-26) | Confirmed: `range(1, 89)` at `tests/conftest.py` line 132. |
| Example and code disagree on a message | 12 §4 | Confirmed: `docs/contracts/examples/error.not_found.json` says "Goal not found."; `errors.py` line 32 says "Resource not found.". |
| No OpenAPI document | 11 §2, 12 §4 | Confirmed: `app.py` lines 242 to 244 set the three URLs to `None`; no tracked file has "openapi" in its name. |
| `goal.created` uses the application clock | 02 §4.1.9, 08 | Confirmed: `occurred_at_utc=self._clock()` at `store.py` line 420. |
| S01 exclusion file expires at the S02 gate record | 10 §4, 08 §3 | Confirmed in `tests/revenueos_gate.py` (rule 5 of its header). This contradicts 03's assumption (section 4.1). |
| No `main` branch and no tags locally | 03 §2 | Confirmed locally (`git branch -a` shows two `claude/...` branches; `git tag -l` is empty). So the baseline tag SR-25 expects is not present locally. Whether they exist on the remote: **not confirmed**. |
| One author on all commits | 10 §2 | Confirmed: 29 commits, one author name. |
| Six CI check scripts, none for frozen records, question IDs, owned paths or commit roles | 10 §2 | Confirmed: six `check_*.py` files in `tests/ci/`. |
| No `docs/runbooks/`, no `apps/workers`, no `packages/domain` or `packages/observability` | 02, 05 §4.8, 07 | Confirmed: `apps/api`, `packages/contracts`, `packages/persistence` only. |
| Counts quoted by the files | several | Confirmed: 13 error codes; 27 names in `LOG_FIELDS`; 7 CI jobs; 6 code-owner rules. Not checked: the "36 of 100" transition count, the round-trip counts in 08 §2.2, the 1,286 test floor. |
| Is the remote repository public? | 11 §2 | **Not confirmed** (no read-only local command can show it). |
| Has the hosted CI run for S01 happened? | 03, 10 | **Not confirmed**; the gate record says it is awaited. |

## 7. Later stages in brief

| Stage (blueprint name) | Main proposals | Main open risk | Files |
|---|---|---|---|
| S03 Durable workflows | Temporal workers; eight worker-kill tests W1 to W8; `accepted` to `planning` becomes automatic; a new decision record re-checking the runtime choice; model port and tool manifest specifications; local dump-and-restore rehearsal. | The runtime facts rest on search summaries; three files define the action key differently. | 05 §4.3, §4.6; 02 §4.2; 01 §9; 09 §9; 03 §4.3; 04 §6 |
| S04 Model gateway and planner | Mock model only; usage ledger with reserve and settle; price table and cost rules; gateway decision point with twelve default-deny rules; provenance record for agent output; agent telemetry and an "explain this action" read model; tool registry manifest. | The cap race and the budget-pause rule (section 4.2); the platform-wide cap is shared across tenants; real model spend is not authorised. | 06 §5; 08 §7; 03 §4.4, §4.12; 10 §8; 07 §5; 12 §6.3; 09 §7 |
| S05 Evidence-based research | Synthetic corpus only; source classes A to I; claim and evidence contracts with six invariants; definition of a decisive claim; composition of the 200-profile set. | 01 §5 shows by arithmetic that 200 profiles cannot demonstrate 85% precision with confidence; the D-13 against G3 question; an evaluation that grades itself. | 01 §7, §8; 03 §4.5 |
| S06 Conversational PWA and push-to-talk | Server-sent event stream on the S02 cursor; card types and nine items always visible before approval; accessibility matrix; usability rounds; front-end size budgets; separation of the signed-in app from any public site; voice contract. | Approvals appear three stages before step-up authentication; Q-33 to Q-40 and Q-114 to Q-123 are open; every number is unmeasured. | 06 §4; 12 §5; 08 §9; 11 §5.2 |
| S07 Outbound sandbox and policy | One adapter contract; fake providers with failure modes F1 to F17; write-ahead dispatch records; approval bound to the exact action; sender and telecom rules collected for a lawyer. | India legal statements are unreviewed; the lawful basis for contact; a distinct second approver (Q-29). | 04 §5.2, §5.4; 03 §4.7, §4.12; 01 §6 |
| S08 Reply and scheduling | Signed webhooks with a replay window; inbox states; opt-out always wins; unknown senders quarantined; meeting verification per D-15. | Finding the tenant of an inbound webhook needs another cross-tenant database exception; out-of-order events. | 04 §5.3; 03 §4.8; 05 §4.1 |
| S09 Enterprise identity and isolation | Real sign-on and step-up; admin plane; audit chain verification; delegated principals; possibly the first staging deployment. | Many deferred controls land together (step-up, admin, quarantine release, audit export); cloud use needs authorization. | 03 §4.9; 12 §6.4; 04 §5.6 |
| S10 SRE and cloud hardening | Backups and point-in-time restore; restore and rollback drills with a reconciliation hold; service targets; hosted telemetry; connection pooler, partitioning, per-tenant fairness. | Every target is a proposal; log retention law; cloud provisioning and paid services need authorization (Q-112). | 05 §4.4, §4.6; 07 §8; 08 §6; 03 §4.10 |
| S11 Restricted live pilot and S12 Enterprise release review | Privacy milestones before any real data; public site only after H6, H7, H8 and G7; external protocols and industry packs at G7; owner workload per stage. | Irreversible exposure (09 §10); public claims running ahead of evidence (11 §7); legal sign-offs. | 03 §4.11, §4.14; 09 §6, §10; 11 §5.1, §7; 10 §7 |

## 8. What is not verified

**(a) PostgreSQL or other technical behaviour that must be proven on the pinned stack**

- That the relay's update works with a read policy of `USING (true)` and that the role still cannot read business columns (02 §4.1.1, marked unverified there).
- That the single-statement claim with `SKIP LOCKED` and the "no earlier unpublished version" condition never delivers out of order under concurrency (02 §4.1.6).
- That reading the goal `FOR SHARE` inside each effect gate cannot starve a pause (06 §4.6, marked unverified there).
- That a per-goal counter row does not become a bottleneck (06 §4.3).
- That a column-limited UPDATE permission interacts with row-level security as Q-73 expects.
- That self-kill at the fault points gives deterministic crash tests (05 §4.2).
- The statement counts per request and the claim that server-side prepared statements are never used (08 §2.2: read from code, not measured); the behaviour of `lock_timeout` behind a connection pooler (08 §6.4).
- OpenTelemetry attribute names (07, marked unverified there).

**(b) External facts that rest on search summaries or memory**

- All of 01: every primary host refused the fetch, so product descriptions, standards and dates come from search-result summaries.
- 09 §3: protocol versions, the reported Model Context Protocol revision, the agent-to-agent protocol version, the reported general availability of the Temporal integration.
- 11: one source was fetched; the rest are search summaries or recalled, including the low value of `llms.txt` and crawler behaviour.
- 04 (provider behaviour, "general knowledge"), 12 (accessibility and interface standards from general knowledge), 08 §9 (web performance thresholds from memory).

**(c) Legal or regulatory statements that need a qualified reviewer**

- That India's data-protection law offers no "legitimate interests" ground, and its reported dates in May 2027 (01 §5, §13).
- Telecom regulator amendments of September and November 2026; the incident-response direction's 6-hour reporting and 180-day log retention (01 §5, §6).
- Mailbox-provider sender rules; the allowed bases for contact; whether sole proprietors count as persons (01 §6, §13).
- Whether outbound messages must disclose AI authorship (10 §13); erasure of provenance records (10 §13); jurisdictions for public claims (11 §12); the provider's data-use terms (Q-111).
- 01 states that it is not legal advice. No file had a lawyer's input.

**(d) Proposed numbers with no measurement behind them**

- Relay: 8 attempts before quarantine; alert at 60 seconds; intake refusal at 5 minutes; publish delay 5 seconds at the 99th percentile; unknown outcomes resolved in 24 hours (05, 07).
- Timeouts: lock 2 seconds and statement 30 seconds in migrations (05 §4.5).
- Streams: page limit 200; replay limit 1,000 events or 30 days; status re-check every 5 seconds or once a minute; 5 streams per principal; heartbeat 20 seconds (06, 08).
- Metering: hold lifetime 15 minutes; webhook replay window 300 seconds; body limit 64 KiB (06, 04).
- Telemetry: 30 days of traces and 13 months of metrics; cardinality budgets of 200 and 5,000 (07).
- Performance: regression threshold 20%; dataset sizes; front-end size budgets (08).
- Research: the 85% and 75% thresholds and the make-up of the 200-profile set (01 §8).
- Tests: 200 pause-barrier iterations; 20 duplicate deliveries (06, 03).
- 08 states plainly that it contains no measurements. No file shows the output of a command that ran a test, a benchmark or a build.

## 9. What is not authorized

From `AGENTS.md` and the "needs owner authorization" tables of the twelve files. None of the following may be planned as work to do now; each is a future step that needs your authorization at the named gate.

- Production deployment, and merging to `main`.
- Any cloud provisioning, hosted staging, hosted telemetry or paid monitoring (S09, S10; gates H6, G5, G6).
- Paid model use of any kind, including evaluation runs; real provider accounts or sandboxes that need an account (gates H4, H5).
- Real campaigns, real messages or calls, real calendar bookings (gates H5, G5).
- Any private customer data or real personal data, including a "real but approved" research dataset (ruling D-13 until G5; gate H2 and the privacy milestones in 03 §4.14 come first).
- A real-source ingestion adapter before G5 (D-13).
- Publishing anything: a website, an API reference, a public repository change (11: not before H6, with H7, H8 and G7 for later steps).
- Exposing any interface to external agents or protocols (G7).
- Editing frozen records: anything under `docs/decisions`, `docs/evidence`, `docs/specs`, and the S00 deliverables. Changes are made only by appended dated sections, and only by you.
- Advancing a stage without the signed gate record; a security reviewer who is also the implementer; any path by which a model writes to the database directly; any outside effect that does not pass the policy/tool gateway.
