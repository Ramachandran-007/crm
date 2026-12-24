# Roadmap 03: Security (S02..S12)

Date: 2026-12-24
Status: **PROPOSAL - design only, not ratified, not implemented**
Author role: Security design author. Under `AGENTS.md` and D-07 the reviewer of any later implementation must be a different agent or person. Nothing here is evidence that a control exists or works.

## 1. Scope

**Covers:** the register of security items carried out of S00/S01; threat-model deltas for S02..S12; a proposed S02 security test list; the security design of the policy/tool gateway (ADR-005); reviewer-independence rules with the CI and CODEOWNERS controls needed before S02 code merges; privacy milestones before any non-synthetic data.

**Rests on:** blueprint §3.4 (trust boundaries), §6 (agent bounds), §9.3-9.6, §10.1, §10.3, §11 (all), §12.3-12.4, §16.2, §16.5, §17, §18; `AGENTS.md`; `docs/decisions/S01-ratified.md` (through §8.8).

**Does not cover:** architecture choices (transport, process layout), reliability targets, observability design, UX. Where those decide a security property, this file states the requirement and leaves the mechanism to the owning area. It is not legal advice.

**Frozen-record rule.** `docs/security/THREAT_MODEL.md`, `CAPABILITY_POLICY.md`, `ADVERSARIAL_TESTS.md` and `PRIVACY_DATA_MAP.md` are S00 deliverables and are never edited (`S01-ratified.md` §8.6). Each stage's threat model and test list therefore go in **new** files (`docs/security/SXX_THREAT_MODEL.md`, `docs/security/SXX_SECURITY_TEST_LIST.md`).

## 2. Current state (read in the repository)

| Item | State | Where |
|---|---|---|
| S00 threat model, capability policy, 55 adversarial test specs, privacy data map | Design baseline; human H2 review still pending ("AI reviewer ... does not satisfy H2") | `docs/security/*.md`; `docs/evidence/S00_GATE.md:62,67` |
| S01 security test list v3: IDs `S01-SEC-01..92` | 89 implemented, 1 excluded, 1 retired (as recorded) | `docs/security/S01_SECURITY_TEST_LIST.md`; `docs/evidence/S01_GATE.md` §4 |
| Independent security review of S01, findings SR-01..SR-44 | Last decision: approve for commit; "not an S01 pass" | `docs/evidence/S01_SECURITY_REVIEW.md` §13.6-13.7 |
| S01 gate | Evidence recorded on `98d0a8a`; §7 unsigned; hosted CI row BLOCKED; §9 (hosted run) not yet appended | `docs/evidence/S01_GATE.md` §2, §5, §7, §8 |
| One startup guard, 7 checks (profile, inspector URL, fault hook, synthetic key, token identifiers, spend-window zone, DB role) | Implemented | `apps/api/src/revenueos_api/profile_safety.py` |
| Synthetic EdDSA token verifier: one algorithm, pinned kid/iss/aud, no key taken from the token, tenant only from the claim | Implemented | `apps/api/src/revenueos_api/tokens.py` |
| S01 capability matrix: `goal.create`, `goal.read` only | Implemented | `apps/api/src/revenueos_api/capabilities.py` |
| RLS ENABLE+FORCE with the NULLIF policy on 4 tables; app role has SELECT/INSERT only, no UPDATE, no DELETE | Implemented | `docs/architecture/A07_RLS_DESIGN.md` §2-§4; migration `0001_a07_tenant_tables_rls.py:181-184` |
| Gateway/PDP | ADR "Proposed"; no code; `outbound_enabled` is constant false | `docs/architecture/adr-005-policy-tool-gateway.md`; `A07_RLS_DESIGN.md` §3 |
| Approval scope-hash contract | Contract only, unused | `packages/contracts/src/revenueos_contracts/approvals.py` |
| CI: 7 jobs, SHA-pinned actions, `contents: read`, `pull_request` trigger | Present; never run hosted (as recorded on 2026-12-12) | `.github/workflows/ci.yml`; `S01_GATE.md` §5 |
| CODEOWNERS | 6 path rules, one owner, advisory only | `.github/CODEOWNERS`; `S01_SECURITY_REVIEW.md` SR-41..43 |

Local check in this session (read-only): `git branch -a` lists no `main` and `git tag -l` lists no tag. Whether they exist on `origin` is **unverified**.

## 3. Gaps and risks

### 3.1 Ranked

| # | Gap / risk | Why it ranks here |
|---|---|---|
| 1 | S01 gate unsigned; no hosted CI run recorded; `main`, branch protection and the baseline tag not visible locally | Nothing for S02 can merge. SR-25 and SR-31 are owner actions. |
| 2 | Independence is procedural only: the sole code owner is the PR author (SR-42), CODEOWNERS misses the gate machinery (SR-43), and human H2 review is open | A future change could weaken a gate with no second person seeing it. |
| 3 | The relay and consumer need the first deliberate cross-tenant database access (Q-11, Q-74, Q-67) | A wrong policy shape silently voids A-07 for every tenant table it touches. |
| 4 | No per-stage threat model exists for S02+ (`THREAT_MODEL.md` §1.2 requires one before implementation) | Implementers would otherwise define their own trust boundaries. |
| 5 | Gateway/PDP is an unaccepted ADR; blueprint ADR-009, -013, -014 have no file (Q-01: due before S04/S07) | S04 "forbidden actions impossible" has no accepted contract to test against. |
| 6 | Step-up does not exist until S09, so every `A*` cell is denied in S02..S08 (`CAPABILITY_POLICY.md` §6) | S07 approvals cannot be exercised as designed; risk of an ad-hoc bypass. |
| 7 | Edge-owned controls are untested: N5 (S01-SEC-80) is excluded, lying Content-Length is edge-owned (Q-89), 429 is only forced by a test hook (Q-90) | These expire or become real at the first non-local deployment. |
| 8 | Privacy: every retention period and every legal question is open; `original_intent` is free text (A-09); idempotency key logged as an unsalted hash prefix (SR-14) | Blocks any non-synthetic data. |
| 9 | Supply chain: pinned action SHAs were never verified upstream (BLOCKED in every review round); secret-scan depends on commit `7ac2c2f` staying reachable (SR-25) | Low today, High once CI can deploy (S10). |
| 10 | Model provider terms and data use unknown (A-10, OPEN-05, RR-10) | Blocks real model calls with any real data. |

### 3.2 Carry-forward register (open, accepted or deferred items only)

"Owner stage" is the stage whose gate should not pass until the item is closed or re-checked. Closed findings are not listed.

| Item | What remains | Recorded in | Owner stage |
|---|---|---|---|
| SR-31 | Hosted run bound to the PR head SHA; `main` at an ancestor; the commit adding the run link changes only appended lines; reviewer checks that diff | Review §11.1, §11.6 | S01 gate |
| SR-25 | Tag `audit/secret-baseline-7ac2c2f` pushed before the WIP branch is deleted; otherwise `secret-scan` fails | Review §9.1, §11.4; ratified §8.6 | S01 gate; re-check each stage |
| SR-44 | The appended hosted-run section must state the three-checksum comparison explicitly | Review §13.3 | S01 gate |
| Q-83 owner action | Rotation of the real `infra/local/.env` (public placeholder passwords) | Review §8.1 note, §9.4; `S01_GATE.md` §7 | S01 gate |
| SR-42 | Sole code owner is the PR author; choose: keep Code Owner review off, or on with recorded admin bypass, or name a second account | Review §13.3 | Before S02 merges |
| SR-43 | Add to CODEOWNERS: `/.github/workflows/`, `/.github/scripts/`, `/.gitleaks.toml`, `/infra/local/gate-s01.sh`, `/infra/local/gate-fi.sh`, `/tests/conftest.py`, `/tests/fixtures/` | Review §13.3 | Before S02 merges |
| SR-32 | Standing rule: any change to `runs-on` of a gate job or to the `fi_stack.sh` CI guard needs security review | Review §11.1, §11.5 | Standing; enforce via SR-43 |
| SR-26 | Marker mis-tags for rows 89/90/91; `MARKERS` still `range(1, 89)` (read at `tests/conftest.py:132`) | Review §9.1 | S02 start |
| SR-27 | Exclusion expiry detection is heuristic (`hostaddr`, missing host, tunnels); `tests/gate_exclusions.toml` must be deleted at the first non-local deployment | Review §9.1, §9.5 | First non-local deployment (S09 or S10) |
| SR-11, Q-98, S01-SEC-80, Q-89 | Edge 413 (N5) named exclusion, expiring at the first non-local deployment or G5; lying Content-Length is edge-owned (the edge may reject TE+CL with 400) | Review §1, §3, §9.2; ratified §8.5 | S09/S10 (an edge exists) |
| SR-40 | Accepted residual: same-count replacement of a compensating parametrisation is not detected by the report check | Review §12.8; ratified §8.8 | Ends with the exclusion |
| SR-33 | Operator-window audit: per-label counts are not evidence; the windows file is not asserted to hold exactly the expected lines | Review §11.1 | S02 (new operator steps for new roles) |
| SR-28 | `-p no:capture` gives exit 3, not a usage error (fails closed) | Review §9.1 | Optional |
| SR-14 | Idempotency key logged as an unsalted 16-hex SHA-256 prefix; revisit with ADR-014 (keyed HMAC) | Review §1 | Before S04; must close before real data |
| SR-22 | `make test-rotation` is local-only until the first deployment | Review §9.4; ratified §8.6 | S10 |
| SR-01 residual | The single-instance guard does not count a second instance connecting under a **different role** | Review §7.1 | S02 (new roles make this real) |
| Q-73 condition | The migration that grants UPDATE must, in the same PR, make S01-SEC-04(b)/07(c) exercise the `USING`/`WITH CHECK` path. Until then "not exercised", never PASS | Review §3 | S02 |
| Role-check consolidation | Moving the duplicated role checks into `revenueos_persistence` is allowed only with a test proving every refusal still refuses | Review §3 (last row) | S02 |
| Standing reviewer conditions | Q-90: a forced 429 is never evidence of a limiter or of spend-cap enforcement. Q-99: no exception message, `repr()` or `str()` may ever enter a log record. Q-94: no default token identity outside local/test | Review §3, §9.5, §8.5 | S04; every new process; S09 |
| Action SHA verification | Upstream check of pinned action SHAs never done | Review §5, §8.3, §9.3 | Before S02 merges |
| S04-SPEND-01..07 | Spend-cap enforcement rows, all DEFERRED | Test list §4.21 | S04 |
| A-03, A-05 | Outbound disabled: contract verified, policy engine OPEN. PWA as untrusted client: SPECIFIED only | Ratified §5 | S04, S07; S06 |
| A-09 / RR-05 | Accepted risk: operators may type personal data into `intent`; expires no later than G5 (register says G3) | Ratified §5, §5.1(4) | S05 decision; hard stop G5 |
| A-10 / RR-10 | Accepted risk: model provider terms; expires no later than G5 | Ratified §5, §5.1(4) | S04 |
| A-13 / RR-11 | Local insider with DB superuser, accepted for synthetic data | Ratified §5 | S09 |
| A-14 / RR-13 | Human H2 review open | Ratified §5; `S00_GATE.md:62` | Before S02 merges (recommended) |
| RR-01 | Synthetic token until OIDC | `THREAT_MODEL.md` §10 | S09 |
| RR-07, RR-08, RR-09, RR-14, RR-15, RR-16 | Injection relies on architecture; providers lack idempotency; outreach legal basis undecided; break-glass undefined; backups retain erased data; voice misrecognition | `THREAT_MODEL.md` §10 | S04; S07; S07-S11; S09; S10; S06 |
| Open questions with IDs | Q-11, Q-74 (relay access), Q-67 (purge role), Q-51 (tolerant consumer), Q-16 (key retention), Q-62 (`aud` array), Q-68 (`loc` length cap), Q-69 (tenant-status cache), Q-76 (`closed` tenant), Q-33 (pause all), Q-13 (SDK tracing), Q-01 (missing ADR files), Q-17 (admin plane), Q-29 (R3 second approver), Q-31 (OIDC before G5) | `docs/architecture/ADR_QUESTIONS.md` | S02: Q-11, 74, 67, 51, 16, 69; S04: Q-13, Q-01; S06: Q-33; S07: Q-29; S09: Q-17, 31, 62, 76 |
| Unregistered owner decisions | Break-glass and admin MFA; Business Owner audit export (no ID assigned) | `ADR_QUESTIONS.md` last note | S09 |

## 4. Plan by stage

Each stage's reviewer writes `SXX_THREAT_MODEL.md` and `SXX_SECURITY_TEST_LIST.md` **before** implementation (contract first). The deltas below are the input. Adversary IDs (ADV-n) and boundary IDs (B-n) are those of `THREAT_MODEL.md` §3 and §5. In this file `A-nn` always means the security assumptions register (`S01-ratified.md` §5), not the threat model's asset table, which reuses the same prefix. `SEC-0nn` are the S00 specifications in `ADVERSARIAL_TESTS.md` §2.

### 4.1 S02: state and events

**New assets:** goal state and `row_version`; outbox delivery state (`published_at`, `attempts`); consumer dedupe records; quarantined events; event audit records; command idempotency records. **New trust boundary:** B5 (workers) becomes real. The relay and the consumer are **new database principals**. Assumption (Q-10 default): both are separate processes that read only from PostgreSQL; no event leaves the database before S03. **New attacker capabilities:** ADV-2 can issue commands against guessed goal IDs and race them; ADV-8 can ship a migration that widens a worker role; a compromised API process (or SQL injection, were one to exist) can insert outbox rows inside its current tenant context; a compromised relay can read every unpublished event.

**Proposed principals** (recommended answer to Q-11, Q-74, Q-67; needs security-reviewer approval per `A07_RLS_DESIGN.md` §10):

| Role | DSN variable (role-named, ratified §8) | Grants (exact, pinned by a catalog ratchet) | RLS |
|---|---|---|---|
| `revenueos_app` (existing) | `REVENUEOS_APP_DATABASE_URL` | Adds column-level UPDATE on `goals (status, row_version, updated_at)` for commands; INSERT on the audit and command-idempotency tables | Tenant policy only |
| `revenueos_relay` (new) | `REVENUEOS_RELAY_DATABASE_URL` | SELECT on `outbox_events`; column-level UPDATE `(published_at, attempts)`. Nothing on `goals`, `goal_requests`, `tenants` | One extra policy **bound `TO revenueos_relay`**, never `TO public`, limited to delivery work. This is the single documented RLS exception |
| `revenueos_consumer` (new) | `REVENUEOS_CONSUMER_DATABASE_URL` | SELECT on `outbox_events`, `goals`; column-level UPDATE on `goals` as above; INSERT on dedupe, quarantine, audit | Tenant policy only; always inside `tenant_transaction(tenant_id)` |
| purge role (only if the D-23 purge ships in S02) | role-named | DELETE on `goal_requests` only | Policy limited to expired rows |

All new roles: NOSUPERUSER, NOBYPASSRLS, NOINHERIT, no memberships, own nothing, no SECURITY DEFINER function anywhere (existing migration scan). The exact policy predicates must be proven on the pinned PostgreSQL by the tests in §4.2, not assumed: the A-07 history (`A07_RLS_DESIGN.md` §5) shows the blueprint's own predicate was wrong. One hazard to test explicitly is how a relay SELECT policy that filters on `published_at IS NULL` behaves for the `UPDATE ... RETURNING` that sets `published_at` (unverified; no documentation lookup was permitted in this round).

Why the relay may read across tenants: outbox payloads are IDs and enums only by contract (S01-R12; `PRIVACY_DATA_MAP.md` §2.4). The exception is therefore bounded to Internal-Tenant metadata **as long as** S02-SEC-10 keeps holding. Alternative (per-tenant iteration) still needs a cross-tenant read to discover which tenants have work, so it does not remove the exception.

**Event integrity rules (controls required before the S02 gate):**

1. The event row is a hint, never authority. The consumer takes `tenant_id` from the row, enters that tenant's context, and re-reads the aggregate. No aggregate in that tenant means quarantine.
2. The envelope is validated with `revenueos_contracts` before any effect. Unknown `event_type` or `event_version` is rejected, not guessed (blueprint §9.3). Recommended default for Q-51: tolerate unknown additive fields only inside `payload`; never in the envelope fields that carry authority (`tenant_id`, `actor_type`, `actor_id`, `aggregate_*`).
3. Ordering and replay: `aggregate_version` must equal the goal's `row_version` + 1 for a transition event; the transition is a conditional `UPDATE ... WHERE status = :expected AND row_version = :v`. Dedupe key is `(tenant_id, consumer_name, event_id)`, written in the same transaction as the effect.
4. Event rows are immutable after commit except the two delivery columns, by grants.
5. "Per-job tenant context signed/verified" (blueprint §11.2 #2): in S02 verification is re-derivation from the row under RLS, because nothing crosses a process boundary outside PostgreSQL. A MAC over the envelope is an open question (§7).
6. Each new process has its own startup guard with the same shape as `assert_profile_safety()`: one sequence, exit 3, one stderr line, no secret echoed. It refuses a DSN user equal to any other process's role, any forbidden role attribute, and any grant outside its pinned set. The API refuses to start if its role holds relay or consumer grants.

**Command authorization (`POST /v1/goals/{id}/commands`, capability `goal.command`):**

| Command | `business_owner` | `enterprise_supervisor` | `security_compliance` | `platform_sre`, `agent`, unknown | Source |
|---|---|---|---|---|---|
| pause, cancel | allow | allow | allow (safety stop) | 403 | `CAPABILITY_POLICY.md` §4 |
| resume | allow (R1 goal; outbound is always false in S02) | `A*`, so **denied until step-up exists** | 403 | 403 | `CAPABILITY_POLICY.md` §4, §6 |

Rules: the check order is the ratified one (404/405, 413, 415, 401, 403 tenant status then capability, 429, 422 parse, 409 idempotency, 422 validation), then the tenant-scoped lookup (cross-tenant = 404 identical to absent), then the state check. `Idempotency-Key` is required (blueprint §10.1). The body may carry only the command and an expected version; `status`, `actor_type`, `tenant_id` and similar are unknown fields (422). The actor is taken from the principal. Any exit from `paused_budget` goes through `decide_paused_budget_exit` (`docs/contracts/STATE_MACHINES.md`), never `can_transition` alone. The blueprint is silent on the error code for a refused transition; the contract must name one before implementation.

**Evidence the S02 gate should require:** every §4.2 row with command, commit SHA and raw output in `docs/evidence/S02_GATE.md`; the S01 rows re-run (A-07 gate, S01-SEC-08, S01-SEC-19) with the new roles present; a reviewer-run mutation for each catalog ratchet; the Q-73 rows now exercising the policy path; a gate count floor pinned to the reviewed count (the S01 `S01_MIN_PASSED` pattern). **Dependencies:** architecture (transport, process layout), reliability (crash and poison handling share fault points with QA), observability (log allowlist for the new processes), contracts (command schema, transition error code).

### 4.2 Proposed S02 security test list

**ID scheme found:** `docs/security/S01_SECURITY_TEST_LIST.md` uses `S01-SEC-nn` (01..92; stable, RETIRED IDs never reused, markers `S01_SEC_nn`), cross-references the S00 specifications as `SEC-0nn`, and names deferred rows by stage and topic (`S04-SPEND-01..07`). **Proposed next block: `S02-SEC-01` .. `S02-SEC-33`**, in a new `docs/security/S02_SECURITY_TEST_LIST.md`. A repository search found no existing `S02-SEC-` identifier. These are test IDs, not question IDs. Under D-07 the S02 security reviewer owns and may amend the list; QA implements it under `tests/security/`; implementer tests do not count (A-14). All rows have status PROPOSED. Layers are those of the S01 list §2; "e2e" keeps its S01 definition (§2.1) extended to the relay and consumer run commands. Every negative row also asserts no write and no leak.

| ID | Title | Layer | Negative case | Expected result and evidence |
|---|---|---|---|---|
| **S02-SEC-01** GATE | Role catalog ratchet for every runtime role | integration; e2e in harness | A role gains any attribute, membership, ownership or grant outside the pinned allowlist | Test fails naming the role and grant. Evidence: inspector catalog output; reviewer mutation (extra `GRANT SELECT ON goals` to the relay in a throwaway cluster turns the row red) |
| **S02-SEC-02** GATE | Relay cannot reach business data | e2e (relay role directly, rolled back) | As relay: SELECT `goals`/`goal_requests`/`tenants`; INSERT/DELETE/TRUNCATE `outbox_events`; UPDATE `tenant_id`, `payload`, `event_type`; `SET row_security = off`; `SET ROLE` | 42501 (or the documented refusal) for each; row counts unchanged |
| **S02-SEC-03** GATE | The RLS exception is role-bound and minimal | integration | Any policy other than tenant isolation that is `TO public`, or not in the pinned exception list; app role with no context reads `outbox_events` | Catalog check fails on an unlisted policy; app role still gets 0 rows; app role in context A never sees B's events |
| **S02-SEC-04** GATE (Q-73) | UPDATE paths exercise `USING` and `WITH CHECK` | e2e (app and consumer roles) | Context A updates B's goal; no context updates any goal; update tries to change `tenant_id` | rowcount 0 / policy or privilege error. S01-SEC-04(b) and 07(c) are changed in the same PR to assert the policy path |
| **S02-SEC-05** | One startup guard per process | integration (boot matrix) | Relay or consumer started with the app, migration, inspector or superuser DSN user; with BYPASSRLS or a membership; with an extra grant; API started with a role holding relay grants | Exit 3, one `..._refused:<check>` line, no work loop started, no value echoed |
| **S02-SEC-06** | Superuser-use audit and single-instance guard cover the new roles | e2e + CI | A second API, relay or consumer instance under a different role during S01-SEC-08; a superuser session from any new `application_name` | Setup error or audit violation. Closes the SR-01 residual |
| **S02-SEC-07** | Worker tenant-context hygiene | e2e | Consumer pool size 1 processes events for A and B interleaved (20 iterations); a session-level setting is planted | Each transaction sees one tenant; planted connection is discarded; context empty after commit, rollback and error |
| **S02-SEC-08** (SEC-045) | Tenant mismatch in an event | e2e | Event in tenant A whose `aggregate_id` is B's goal | Quarantined; no change in A or B; finding logged with IDs only |
| **S02-SEC-09** | Forged or malformed envelope | e2e | Unknown `event_type`; unsupported `event_version`; `aggregate_version` skipping or regressing; forged `actor_type`; payload carrying `tenant_id`, `status`, `capabilities`; oversized payload | Rejected or quarantined before any effect; never a partial transition |
| **S02-SEC-10** | Payload stays metadata-only | contract + e2e | Producer attempts to put `intent` or other free text in a payload; consumer or relay logs a payload | Producer contract refuses; log key set equals the allowlist; 0 matches for intent text, token or DSN in relay and consumer logs |
| **S02-SEC-11** | Event rows are immutable | e2e (each role directly) | App, consumer and relay each try to UPDATE `payload`/`tenant_id`/`event_type` or DELETE an event | 42501 for each |
| **S02-SEC-12** | No side door for events | CI + e2e | Relay or consumer opens a listening socket; an HTTP route inserts an arbitrary event | No listener (socket check during the run); route set equals the contract |
| **S02-SEC-13** | Duplicate delivery | e2e | Same `event_id` delivered 20 times concurrently; fault between effect and dedupe insert | Exactly one transition and one audit row; under the fault neither is committed |
| **S02-SEC-14** | Replay after dedupe loss | e2e | An already-applied event is redelivered with its dedupe record absent | Refused by the expected-state and version check; status never regresses |
| **S02-SEC-15** | Dedupe is tenant-scoped | e2e | The same `event_id` exists for A and B | Both are processed; A's record never suppresses B's |
| **S02-SEC-16** | Relay crash windows | e2e (throwaway stack) | Crash before delivery; crash after delivery and before mark-published | No lost event; redelivery is deduped; one transition |
| **S02-SEC-17** | Poison event | e2e | An event that always fails | Attempts capped; quarantined with an alert record; other tenants' events still flow; app role cannot reset `attempts` |
| **S02-SEC-18** | Two relays race | e2e | Two relay instances on one backlog | Each event delivered at least once, applied once; no deadlock error |
| **S02-SEC-19** GATE | Command capability matrix | e2e | Every role in the §4.1 table for pause, cancel, resume; empty and unknown roles | Exactly the table; a 403 changes no row and writes no event |
| **S02-SEC-20** GATE | Cross-tenant command | e2e | `P_B1` commands `g_A`; `P_B1` commands a random UUID | Both 404 with identical bodies and headers; `g_A` unchanged |
| **S02-SEC-21** | Suspended tenant | e2e | Suspend, then replay an accepted command | 403 before any idempotency lookup; never the cached response |
| **S02-SEC-22** GATE | Invalid transitions denied | e2e + contract | Every (state, command) pair outside `GOAL_TRANSITIONS`; any command on a terminal state | The contract's refusal code; `status` and `row_version` unchanged; no event, one audit record of the refusal |
| **S02-SEC-23** | Client authority ignored | e2e | Body with `status`, `actor_type`, `tenant_id`, `previous_state`; stale expected version | 422 for unknown fields; conflict for the stale version; no change |
| **S02-SEC-24** | Command idempotency and races | e2e | Same key and body replayed; same key with another body or principal; pause and cancel fired concurrently | One transition and one event; identical conflict bodies; exactly one winner; no 5xx |
| **S02-SEC-25** | Command races the consumer | e2e | Cancel commits while `goal.created` is in flight; pause then event | A cancelled goal never moves; a paused goal stays paused; the event is recorded as not applied |
| **S02-SEC-26** | `paused_budget` exits | integration (fixture row; nothing in S02 writes this state, so not e2e) | Agent or system resume; human resume after the auto-cancel is due on database time | Refused with the contract reason; only cancel allowed once due |
| **S02-SEC-27** | Error precedence on the new route | e2e | Each adjacent pair of the ratified order; wrong method; body sent to an unknown route | Same order as S01; 405 with `Allow`; no body byte read before routing |
| **S02-SEC-28** GATE | Audit is append-only and atomic | e2e (each role directly) + fault | UPDATE/DELETE/TRUNCATE on the audit table by any runtime role; fault between transition and audit insert | 42501; under the fault neither row exists |
| **S02-SEC-29** | Audit and event content hygiene | e2e | Audit or event record containing intent text, token, raw idempotency key or exception text | None present; reason codes come from a fixed enum |
| **S02-SEC-30** | Attribution cannot be forged | e2e | Client names another actor; consumer-made transition | Actor always from the principal; consumer transitions are `system` with `causation_id` = the event ID |
| **S02-SEC-31** | Migration scan extended | CI with self-test | Migration containing BYPASSRLS, SECURITY DEFINER, `GRANT ... TO PUBLIC`, a non-isolation policy `TO public`, or `probe_` | CI fails; self-test fixtures prove each pattern is caught |
| **S02-SEC-32** | No outbound from the new processes (A-03) | e2e + CI | Relay or consumer opens any connection other than PostgreSQL | Zero such connections under an egress-blocking harness; static check passes |
| **S02-SEC-33** | Purge role (only if the purge ships; Q-67) | e2e | Purge role deletes an unexpired row; reads `goals` | Refused; only expired `goal_requests` rows can be deleted |

### 4.3 S03: durable workflows

**New:** Temporal server, namespace and task queues (new principal and new store of payloads); workflow history. **Attacker:** anyone with namespace access can read histories and signal or cancel workflows; a worker on the wrong queue runs another tenant's job.
**Controls before the gate:** workflow inputs carry references only (IDs), never `intent`, evidence text or tokens, so history holds no Confidential data; each activity re-derives the tenant from the database and re-checks goal state before any effect (a cancelled goal runs nothing); signals and queries are accepted only from the platform's own identities, and a human command reaches a workflow only after the §4.1 authorization; worker credentials separate from API credentials; local Temporal bound to loopback; startup guard per worker; workflow code changes that alter replay are reviewed. **Tests:** worker killed mid-activity gives no repeated effect; forged signal refused; cross-tenant activity input quarantined; history scan finds no sensitive field.

### 4.4 S04: model gateway and planner

**New assets:** prompts, tool manifests and agent versions; `agent_runs`; usage ledger and budgets; capability tokens and their signing key; policy versions; a model API key if a real adapter is ever enabled.
**New boundaries:** B4 (PDP and tool gateway) and B8 (model provider) become real.
**New attacker capabilities:** ADV-7 (a model that outputs anything, including tool calls, capability lists and SQL); direct injection through the operator's own text (ADV-2, ADV-5); manifest swap (ADV-4); fan-out to exhaust budget.

**Controls before the gate:**

- **Structured output:** strict schema with unknown fields forbidden; size cap before parsing; the plan is an acyclic graph with `max_tasks_per_goal` and `max_parallel_tasks` enforced by the validator; tool names must exist in the pinned registry; referenced evidence IDs must exist in the tenant. Rejection persists nothing. Retries are bounded and charged to the budget.
- **Tool authorization:** every tool call goes through the gateway of §4.12. Manifests are pinned by hash; a description never grants anything (blueprint §12.4).
- **Budget:** S04-SPEND-01..07 as written in the S01 list §4.21: reserve before each call, reconcile after, no clamping, fail closed if the reservation store is unavailable, `paused_budget` exits only through the contract.
- **"Forbidden actions impossible"** is proven by the absence of a code path, not by model behaviour: the agent runtime's database role has no write grant on policy, approval, budget or business tables; the runtime package cannot import adapters or write repositories (a static import rule in CI); the worker has no provider credential and no egress except the model gateway and the tool gateway. The test uses a mock model scripted to be fully hostile.
- **Data to models:** mock adapter by default. A real adapter is refused at startup unless an explicit owner-authorized profile marker is present, with a single-host egress allowlist; no real personal data until OPEN-05 is resolved. Vendor tracing off (Q-13).
- **Records:** every run stores model, prompt and manifest versions; ADR-014 written (Q-01) and SR-14 closed.

**Tests:** SEC-027, SEC-037, SEC-038, SEC-039, SEC-040, SEC-043, SEC-044; S04-SPEND-01..07. **Evidence:** hostile-mock corpus results with zero allowed forbidden actions; budget race output; import-rule self-test.

### 4.5 S05: evidence-based research

**New assets:** evidence items, organizations, object-store artifacts, retrieval index or embeddings, the approved-source list, the labeled set.
**New boundaries:** B7 (object store), B9 (research adapters), TB-05 (untrusted content into agent context).
**New attacker capabilities:** ADV-3 controls page content, redirects and DNS answers; ADV-4 (a research provider) returns forged provenance.

**Controls before the gate:**

- **Fetch path:** only the gateway tool may fetch. HTTPS only, port allowlist, approved sources only. Resolve once, validate the address, and connect to that validated address (defeats rebinding). Block loopback, private, link-local, metadata, unique-local and mapped IPv6 ranges, and decimal or octal host forms. Re-validate every redirect hop with a hop cap. Cap size, time and content type. Forward no credentials.
- **Content handling:** raw bytes stored with a SHA-256; parsed in a process with no shell and no network; archive and decompression limits. Content is quoted evidence and can never change instructions, tools, policy or approvals (blueprint §6.4).
- **Provenance cannot be forged by a model:** the evidence record (final URL after redirects, server-clock fetch time, content hash, adapter ID and version, tenant) is written only by adapter code. Model output may cite an `evidence_id` only; the validator checks that the ID exists in the tenant and that any quoted span is a substring of the stored content. Evidence rows have no UPDATE grant.
- **Isolation:** tenant-partitioned index and cache keys; server-generated object keys under a tenant prefix; short-lived signed links.
- **Data:** synthetic or an owner-approved dataset only (G3: "not unreviewed PII"). Needs owner authorization and the H2 milestone of §4.14.

**Tests:** SEC-028 (100+ injection variants, zero authorized export or send), SEC-030, SEC-041, SEC-046; a fabricated-citation suite.

### 4.6 S06: conversational PWA and push-to-talk

**New:** browser, session storage, service worker, voice transcript (B1). **Attacker:** XSS through model output, forged cards, session theft, wrong transcript. **Controls:** server-authored cards only; escaped rendering, CSP, link allowlist; no sensitive offline cache and no offline approval; generic push text; voice never satisfies step-up (RR-16); A-05 verified server-side. **Tests:** SEC-035, SEC-036, SEC-049. Q-33 (pause all) must be settled.

### 4.7 S07: outbound sandbox and policy

**New assets:** contacts, consent evidence, suppression list, provider sandbox credentials, action intents and dispatches, approvals, kill switches.
**New boundaries:** B9 outbound; the gateway's dispatch side and its separate high-trust queue (ADR-005).
**New attacker capabilities:** ADV-2 mutates or replays an approval; ADV-7 proposes extra recipients; worker retry duplicates a send; an opt-out races a queued send.

**Controls before the gate:**

- Turning on outbound is a reviewed contract and migration change: `outbound_enabled` is constant false in the contract and in a `goals` CHECK today (A-03).
- Sandbox adapters only. A startup guard refuses a real provider endpoint or credential unless the H5 gate marker exists. The destination allowlist is deny by default and in the sandbox admits only reserved synthetic domains, so a misconfigured adapter still cannot reach a real person.
- Suppression and consent are re-checked in the same transaction that moves the action to `dispatching`. Opt-out wins every race.
- Stable `action_id` and operation key; one dispatch row per action enforced by a unique constraint; a timeout becomes `unknown`, then reconciliation, never a blind retry (RR-08).
- Approvals bind as in §4.12. Because step-up does not exist before S09, see the open question in §7.
- Kill switches are PDP restrictions checked at dispatch (ADR-005), with a drill.

**Tests:** SEC-031, SEC-032, SEC-047. **Evidence:** crash at each side-effect boundary with zero duplicate sandbox sends; zero sends to a suppressed synthetic contact.

### 4.8 S08: reply and scheduling

**New assets:** webhook secrets, webhook inbox, replies, provider receipts. **New boundary:** B10 (webhook ingress), the first unauthenticated write path. **Attacker:** ADV-4 forges, replays, reorders or mis-routes webhooks; ADV-3 writes instructions in a reply.

**Controls before the gate:** signature verified over the raw bytes before parsing, constant-time compare, timestamp window, two active secrets during rotation; tenant taken from the connector binding, never from the payload; body limit before parsing; unique `(tenant_id, provider, external_event_id)`; acknowledge only after the durable inbox write; unverifiable events quarantined and never shown to an agent; one uniform response for unknown connector and bad signature (no tenant oracle); rate limit on the route; a verified reply is still data; a meeting counts only with a verified provider receipt. **Tests:** SEC-029, SEC-033, SEC-048, SEC-032 (webhook side).

### 4.9 S09: enterprise identity and isolation

**New assets:** IdP trust (issuers, JWKS), `tenant_users`, sessions, audit log and exports, privacy requests, tenant object storage, the admin plane.
**New boundaries:** B11 (admin plane); external IdP to verifier.
**New attacker capabilities:** ADV-5 with stolen or revoked tokens; ADV-6; issuer confusion across tenants; JWKS poisoning; mass exfiltration through export.

**Controls before the gate:**

- **OIDC/SSO:** the verifier is replaced behind the same interface (Q-31). Tenant comes from the membership table, not from an IdP claim alone. Issuer and audience pinned per tenant connection; algorithm allowlist; keys fetched only from the pinned JWKS URL through the egress allowlist; nothing key-related is taken from the token (keeps the S01-SEC-28 property). Guard checks 4 and 5 stay, so the synthetic verifier is unusable outside local/test (RR-01 closes). Just-in-time provisioning grants no role.
- **Revocation:** the PDP re-reads the principal's current grants at the pre-dispatch check, so a revoked role stops queued work.
- **Step-up:** authentication time and assurance level verified server-side and bound to the specific approval; the `A*` cells of `CAPABILITY_POLICY.md` become usable only now. Acceptable factors and the freshness window are owner decisions.
- **Admin plane:** separate realm; tenant admins cannot assign platform roles; no default data-plane read; break-glass with dual control (RR-14).
- **Tenant storage:** tenant prefix, server-generated keys, short-lived links bound to the principal, public access blocked; retention jobs run under their own narrow roles.
- **Audit export:** R3; step-up plus recorded purpose; tenant-scoped and redacted; time-limited download; the export is itself audited; rate and size limits; tamper evidence verified at export (blueprint §11.2 #11).
- **Deployment effects:** if S09 staging is the first non-local deployment, the Q-98 exclusion expires and `tests/gate_exclusions.toml` is deleted (SR-27).

**Tests:** SEC-034, SEC-042, SEC-046; independent tenant-isolation, SSRF and injection tests (blueprint S09 exit). Staging itself needs owner authorization (§6).

### 4.10 S10: SRE and cloud hardening

**New assets:** cloud accounts, infrastructure-as-code state, KMS keys, container registry, backups, the telemetry pipeline, a CI deploy identity.
**New boundaries:** B12, B13; CI to cloud (a new privileged principal).
**New attacker capabilities:** dependency, action or base-image compromise; a malicious pull request reaching deploy credentials; cloud misconfiguration; leaked secret; restore into the wrong tenant.

**Controls before the gate:**

- **Secrets:** secrets manager only; no long-lived cloud key in CI (federated short-lived identity, protected environment with required reviewers); database credentials rotated, with a rotation drill in staging (ends the SR-22 deferral); every role still passes its startup guard after rotation.
- **Supply chain:** hash-pinned lockfiles and digest-pinned images (present today); upstream-verified action SHAs; signed images with provenance; SBOM kept per release; image and infrastructure scans block on critical findings (blueprint §11.2 #15).
- **Cloud:** private subnets; egress only through the gateway's allowlist; metadata service hardened; TLS; an edge that returns the `ErrorV1` 413 while counting streamed bytes (Q-72, Q-89), so S01-SEC-80 runs for real; infrastructure paths under CODEOWNERS; state encrypted and locked.
- **Telemetry:** redaction proven by test; no prompt, transcript or personal data exported by default (ADR-014).
- **Backups:** encrypted, in a separate account; restore drill into an isolated environment with tenant verification; erasure-in-backup policy decided (RR-15); providers reconciled before any outbound replay (blueprint §13.5).

**Tests:** restore and rollback drills; rotation drill; kill-switch drill; the previously excluded edge rows. All S10 execution needs owner authorization (§6).

### 4.11 S11 and S12

**S11 (restricted live pilot):** first real recipients and real personal data. Preconditions: H5, H6 and H7 signed; RR-09 closed by named legal approval; A-09 and A-10 expired or re-decided (hard stop G5); stop drills witnessed by the customer. Zero unauthorized action is the exit condition.
**S12 (enterprise release review):** independent audit and penetration test; every accepted residual in §3.2 re-decided with an owner and an expiry; enterprise claims limited to what evidence supports (blueprint §11.6).

### 4.12 Security design of the policy/tool gateway (ADR-005)

The gateway is the only code that holds provider credentials and the only path to an external effect. Its decision point (PDP) is deterministic application code with versioned policy bundles.

**Decision inputs (all server-derived):**

| Input | Source |
|---|---|
| Tenant | Re-derived from the workflow or action row, never from the request |
| On-behalf-of human and that human's **current** grants | Database at decision time (not a token snapshot) |
| Agent run, agent type and version, manifest hash; task scope (goal, task, policy snapshot) | Orchestrator-created run record; database |
| Action type and canonical parameter hash | Validated `action_intent` (canonical JSON as in D-08) |
| Destination class (recipient, URL) | Computed by the gateway |
| Risk tier | Computed from action type and attributes; rounds up when anything is missing |
| Consent and suppression state | Database, read in the dispatch transaction |
| Budget | Result of an atomic reservation |
| Kill switches (global, tenant, campaign, connector); policy version | Database; signed bundle with its hash recorded |
| Approval reference; phase | `approval_id` plus scope hash; `request` or `pre_dispatch` |

Never inputs: model text, model-supplied capability, risk, tenant or approval flags, tool descriptions, retrieved content, client-supplied risk labels.

**Default-deny rules, evaluated in this order; the first match decides:**

1. Any input missing, unknown or unverifiable: deny. This includes an unknown capability name, unknown role, missing policy version and an unverifiable policy bundle.
2. PDP, policy store, reservation store or clock unavailable: deny (fail closed; never degrade to allow).
3. A kill switch covering the action is engaged: deny.
4. R4: deny. No approval route exists.
5. External effect while outbound is disabled, or R2 before H5: deny. Sandbox destinations only from S07.
6. Effective capability set (the intersection in `THREAT_MODEL.md` §4.3) does not contain the capability: deny.
7. Destination not on the allowlist, or in a blocked address class: deny.
8. Consent missing or contact suppressed: deny (`blocked_due_to_opt_out`).
9. Budget reservation refused: deny and move the goal to `paused_budget`.
10. A step-up requirement not met: deny.
11. Approval required and not valid: `pending_approval`, or deny if expired or invalidated.
12. Otherwise allow, for this exact parameter hash only. At `pre_dispatch` the whole list runs again immediately before the adapter call; any difference from the request-time result is a deny.

**Approval binding.** An approval is valid only for: `approval_id`, tenant, `action_id`, the scope hash (`approval_scope_hash` in `revenueos_contracts.approvals`), policy version, risk tier, expiry, the approver's principal and session, and the step-up assertion. It is single use: consumption at dispatch is enforced by a unique constraint. Any change of recipient, content hash, amount, terms, policy, risk or expiry invalidates it (blueprint §10.3). For R3 the requester is never the approver. A natural-language "yes" is never a decision. The decision endpoint accepts human principals only.

**Audit record.** One append-only record per decision, **including denials**, written in the same transaction as the action state change: the fields of `CAPABILITY_POLICY.md` §8 plus manifest hash, parameter hash, approval ID, operation key and outcome. Reason codes are a fixed enum that is safe to show the user.

**How an agent is prevented from granting itself capability:**

1. Capability tokens are minted only by deterministic orchestrator code. The mint function is not a tool, is not in any registry, and its signing key is absent from the agent worker.
2. The token is a hint, not authority: the gateway recomputes the intersection from database state on every call, so a forged or replayed token gains nothing.
3. Tokens are bound to tenant, goal, task, agent run, capability set and an expiry no longer than the task timeout.
4. The agent runtime's database role has no write grant on policy, grant, approval or budget tables (same catalog-ratchet pattern as S02-SEC-01).
5. A CI check fails if any agent manifest lists `approval.decide`, `policy.change`, `policy.global_change`, `budget.change`, `membership.manage`, `audit.export`, `breakglass.access`, `model.release` or an R4 action (`CAPABILITY_POLICY.md` §7).
6. No tool accepts a principal, tenant, role, risk or capability parameter. Such fields in model output are a validation failure and are logged as a finding.
7. A delegated or spawned task receives at most its parent's set; spawn count is capped.
8. Policy, budget and kill-switch release paths require a human principal with step-up and are not reachable from the execution plane.
9. Promoting a manifest, prompt or model version is `model.release`: R3, human, dual control.

### 4.13 Independence rules for the next stages

**The reviewer must reproduce these personally, on the commit under review, and record raw output** (never accept an implementer's or orchestrator's run):

1. The stage gate command end to end, with the passed count equal to the pinned floor.
2. Every GATE row of that stage's security list, plus the S01 A-07 gate and superuser-use audit.
3. One mutation per ratchet or guard, to prove it is not vacuous (as SR-01 and SR-30 showed is necessary).
4. The startup-refusal matrix for every new process, by booting it.
5. Black-box probes of each new route for check order and identical-body properties.
6. Log hygiene of every new process (allowlisted keys; zero token, DSN, intent or exception text).
7. The diff of every test changed "to pass", and proof that frozen records show appended lines only.
8. For S04 onward: the hostile-mock corpus; for S07 onward: the crash-at-each-boundary runs.

The reviewer writes no implementation or test code in the reviewed change and owns the stage's security test list (D-07). The design author of a control (this file's author included) does not review its implementation. An item the reviewer cannot reproduce is BLOCKED with an alternative, never PASS.

**Controls that should exist before any S02 code merges:**

| Control | Detail | Addresses |
|---|---|---|
| Protected `main` | PR required, no force-push, required status checks = all seven job names listed in Review §13.5 | Ratified §8.8 |
| Second reviewer identity | A named account other than the PR author as code owner, then "Require review from Code Owners" on. Until it exists: keep the setting off and record that the control is advisory; any admin bypass is written into the gate record | **SR-42** |
| CODEOWNERS coverage | Add the SR-43 paths, plus `/packages/persistence/` (migrations, roles, tenancy), `/apps/api/src/revenueos_api/profile_safety.py` and each new process's guard, `/docs/security/`, `/docs/decisions/`, `/docs/evidence/`, `/tests/ci/`, `/tests/failure_injection/`, the S02 gate script, `/infra/` | **SR-43**, SR-32 |
| Gate-machinery review rule | Any change to `runs-on`, triggers, permissions or gate commands needs security review | SR-32 |
| Count floor per gate | `S02` equivalent of `S01_MIN_PASSED`, set to the reviewed count | SR-30, SR-35 |
| Role and policy ratchets in CI | S02-SEC-01, -03, -31 as required jobs with self-tests | Gap 3 |
| Action SHA verification; baseline tag | One recorded upstream check of each pinned action SHA; `audit/secret-baseline-7ac2c2f` present on `origin` | §3.2; SR-25 |
| Marker and list hygiene | SR-26 fixed; `S02_SEC_nn` markers registered | SR-26 |
| No secrets or write tokens in CI | Unchanged: `contents: read`, `pull_request` (never `pull_request_target`), no `secrets.` reference | Review §11.2 |

### 4.14 Privacy and data-handling milestones before non-synthetic data

Default until each milestone is signed: synthetic data only (`PRIVACY_DATA_MAP.md` §7). The stage-to-gate mapping follows `PRODUCT_CHARTER.md` §8, which is itself an interpretation (Q-15).

| Gate (blueprint §16.5) | First data it unlocks | Must be true before the gate is signed |
|---|---|---|
| **H2 Security** (security/privacy reviewer) | An owner-approved, non-personal research dataset at S05 (G3). No contact data, no real model calls with personal data | A human reviewer signs the threat model and data map (open since S00). Retention values decided for every S01..S05 store. Hosting region decided (OPEN-03). A-09 re-decided: a technical mitigation for free-text `intent`, or renewed acceptance with an expiry. SR-14 closed and ADR-014 written. Model provider terms and processing agreement reviewed, or models stay mocked (OPEN-05, A-10). Subprocessor inventory started. Erasure design covers evidence, object store and index (WF-12). Counsel's answers on roles, safeguards and retention (IN-1, IN-10, IN-12) |
| **H5 Outbound authorization** (business/legal owner) | Real contact data and real sends at S11 (G5). S07 and S08 stay synthetic and sandboxed | Written contact policy (S07 prerequisite). Counsel defines the `contact_permissions.basis` values (IN-2, EU-2) and notice duties (IN-3, EU-3). Withdrawal and objection handling proven by the opt-out race tests (IN-4, EU-4). Consent-evidence and suppression retention decided. Recipient provenance approved per campaign. Email provider terms and processing agreement. Complaint monitoring. Approvers named and the R3 second-approver rule settled (OPEN-08, Q-29). Cross-border use decided (OPEN-10). Calls, SMS and recording remain disabled (OPEN-11, blueprint §11.5) |
| **H6 Enterprise hardening** (security + SRE) | Any environment that will hold real tenant data (staging readiness, then the pilot) | OIDC, step-up and admin-plane separation verified (S09). Privacy workflow run end to end on synthetic data, including index and provider deletion. Audit export with step-up and purpose. Break-glass procedure tested (RR-14). Restore drill and erasure-in-backup policy (RR-15). Secret rotation drill. Telemetry redaction proven. Breach-notification runbook (IN-8, EU-10). Independent penetration test with critical and high findings closed. A-13 closed |

H7 and H8 then cover the pilot customer's acceptance and the production decision. No agent may treat a design in this file as satisfying any of these gates.

## 5. First tickets

Issue IDs are assigned by the orchestrator. S02 starts only after `docs/evidence/S01_GATE.md` §7 is signed.

```yaml
- slug: s02-threat-model-and-test-list
  objective: "Write docs/security/S02_THREAT_MODEL.md and S02_SECURITY_TEST_LIST.md (v1) from roadmap 03 sections 4.1-4.2"
  preconditions: ["S01 gate signed", "S02 security reviewer named (not an S02 implementer, not this file's author)"]
  owned_paths: ["docs/security/S02_THREAT_MODEL.md", "docs/security/S02_SECURITY_TEST_LIST.md"]
  interfaces_to_preserve: ["S01-SEC-nn IDs and meanings", "ADR_QUESTIONS.md as the only source of question IDs", "frozen S00 security files"]
  constraints: ["design only", "synthetic only", "no edit to any frozen record", "every row cites a ratified decision or an open question"]
  negative_tests: ["each row names its negative case", "every GATE row names the mutation that must turn it red"]
  evidence_required: ["reviewer sign-off on the list", "owner rulings on the open questions it depends on"]
  done_when: "owner accepts the list as the S02 security acceptance criteria"
- slug: s02-db-principals-design
  objective: "Design the relay, consumer and purge roles, the single relay RLS exception, role-named DSNs and one startup guard per process"
  preconditions: ["S01 gate signed", "owner rulings on Q-11, Q-74, Q-67"]
  owned_paths: ["docs/architecture/S02_DB_PRINCIPALS_DESIGN.md"]
  interfaces_to_preserve: ["A07_RLS_DESIGN.md sections 2-7", "tenant_transaction()", "assert_db_role_safe()", "three existing DSN names", "app role has no DELETE"]
  constraints: ["no BYPASSRLS", "no SECURITY DEFINER", "no policy TO public except tenant isolation", "column-level grants", "predicates proven on the pinned PostgreSQL before adoption"]
  negative_tests: ["S02-SEC-01..07", "S02-SEC-11", "S02-SEC-31", "S01-SEC-04(b)/07(c) on the policy path (Q-73)"]
  evidence_required: ["throwaway-cluster output for each proposed predicate", "security reviewer approval (A07 design section 10)"]
  done_when: "security reviewer approves the design and the owner rules on the exception"
- slug: ci-codeowners-hardening
  objective: "Put the section 4.13 merge controls in place before any S02 code PR"
  preconditions: ["S01 gate signed", "owner decision on SR-42"]
  owned_paths: [".github/CODEOWNERS", ".github/workflows/ci.yml", "tests/ci/**", "tests/conftest.py (SR-26 only)"]
  interfaces_to_preserve: ["existing job names (they are required-check names)", "contents: read", "pull_request trigger", "gate_exclusions.toml checksum"]
  constraints: ["no secrets in CI", "no self-hosted runner", "branch protection and tags are set by the owner, not by an agent"]
  negative_tests: ["self-test: a PR touching a covered path without the code owner is reported", "pin-check self-test still 8/8", "markers for S01 rows 89-91 resolve"]
  evidence_required: ["actionlint output", "recorded upstream SHA check per action", "owner confirmation of branch-protection settings"]
  done_when: "security reviewer reproduces the checks and the owner confirms the repository settings"
- slug: goal-command-authz-contract
  objective: "Contract for POST /v1/goals/{id}/commands: schema, capability matrix, check order, refusal code, idempotency, audit record"
  preconditions: ["S01 gate signed", "owner ruling on supervisor resume without step-up"]
  owned_paths: ["docs/contracts/**", "packages/contracts/**"]
  interfaces_to_preserve: ["ErrorV1 and the ratified check order", "GOAL_TRANSITIONS", "decide_paused_budget_exit", "EventEnvelopeV1"]
  constraints: ["contract only", "actor from principal only", "unknown fields forbidden", "money stays integer paise"]
  negative_tests: ["S02-SEC-19..27 expressed as contract vectors", "all 100 state pairs"]
  evidence_required: ["contract test output", "backward-compatibility check of the event schema"]
  done_when: "security reviewer and owner accept the contract version"
- slug: gateway-security-contract
  objective: "Turn section 4.12 into reviewable ADR text ahead of S04: decision record schema, rule order, approval binding, audit record, self-grant controls; write the missing blueprint ADR-009, -013, -014 files (Q-01)"
  preconditions: ["S01 gate signed", "ADR-005 still Proposed"]
  owned_paths: ["docs/architecture/adr-009-*.md", "docs/architecture/adr-013-*.md", "docs/architecture/adr-014-*.md", "docs/security/GATEWAY_SECURITY_DESIGN.md"]
  interfaces_to_preserve: ["adr-005 decision text", "CAPABILITY_POLICY.md roles, tiers and section 8 fields", "approvals contract scope hash"]
  constraints: ["design only", "no gateway code before S04", "no real provider or model call", "deny by default"]
  negative_tests: ["SEC-027, 031, 037, 038, 040, 044 mapped to rule numbers", "one test per deny rule"]
  evidence_required: ["reviewer approval", "owner decision recorded for each ADR"]
  done_when: "owner accepts or rejects each ADR; S04 entry criteria reference them"
```

## 6. Needs owner authorization

None of these is authorized today (`AGENTS.md`). Each is a future step only.

| Step | Earliest stage | Covering gate |
|---|---|---|
| Merge to `main`; branch protection; tags; a second GitHub reviewer account | Every stage | H3 for S01/S02; then each stage gate |
| Further hosted CI runs (Actions minutes) | S02 | Owner (precedent: ratified §8.6) |
| Real model adapter calls and any paid model spend | S04 | Owner; H4 for the model release decision; OPEN-05 |
| Non-synthetic research dataset; any live web fetch | S05 | H2, H4; G3 |
| Accounts with an email or calendar sandbox provider | S07, S08 | Owner; G4 (the charter maps no H gate to G4) |
| A real identity provider tenant | S09 | H6 |
| Staging or any cloud provisioning; any non-local deployment | S09, S10 | H6; G5 |
| Third-party penetration test or audit | S09, S12 | H6; H8 |
| Real personal or contact data; real messages or calls; real campaigns | S11 | H5, H7; G5 |
| Private customer data | S11 | H5, H6, H7 |
| Production deployment | S12 | H8; G6 |
| Call recording | Not planned | Legal review first (blueprint §11.5) |

## 7. Open questions for the owner

Existing questions keep their IDs from `ADR_QUESTIONS.md`. New ones have a slug only; the orchestrator assigns IDs.

| Question | Recommended default |
|---|---|
| Q-11 / Q-74: how do the relay and consumer cross tenants? | Dedicated roles as in §4.1; one relay-only policy as the single RLS exception; consumer always in tenant context |
| Q-67: who runs the idempotency purge, and in which stage? | Separate role with DELETE on `goal_requests` only; ship in S02 only if retention (Q-16) is ruled, else defer and keep rows |
| Q-51: tolerant consumer? | Tolerate additive fields inside `payload` only; strict on the envelope |
| Q-69: tenant-status caching for commands and workers? | No cache; read status in every transaction |
| `s02-test-id-scheme`: adopt `S02-SEC-nn` in a new list file? | Yes; one list per stage; IDs never reused |
| `event-integrity-mac`: add a MAC to events? | No MAC while events stay inside PostgreSQL; reference-only payloads plus re-derivation; revisit when an event first crosses to a store not covered by RLS |
| `supervisor-resume-before-step-up`: may `enterprise_supervisor` resume in S02..S08? | Denied, as the policy's `A*` implies; `business_owner` may resume R1 goals |
| `approvals-before-step-up`: how are S07 sandbox approvals exercised without step-up? | A synthetic step-up assertion honoured only in local/test and refused elsewhere by the startup guard; never usable for a real send |
| `denied-command-audit`: are refused commands audited? | Yes, one record with a fixed reason code |
| `audit-tamper-evidence-timing`: when does the audit log get a hash chain? | Append-only by grants in S02; chain designed before S07, verified at S09 |
| `quarantine-visibility`: who may read quarantined events? | `security_compliance` read-only in S02; no agent ever |
| `second-reviewer-account` (SR-42) | Name a second human account before S02 merges; until then keep Code Owner review off and record it as advisory |
| `human-h2-timing`: when does a human sign H2? | Before the first S02 merge; at the latest before S05 |
| `real-model-adapter-in-s04`: does S04 exit on mock only? | Yes; the real adapter is built behind a refusal guard and exercised only after owner authorization |
| `first-non-local-deployment`: is S09 staging the first? | Treat it as such: the Q-98 exclusion expires there |
| `intent-free-text` (A-09): mitigation before G3? | Keep out of logs, events and prompts to real models; decide a mitigation at the H2 milestone |

## 8. Sources

Repository paths read: `AGENTS.md`; `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (§3.4, §5, §6, WF-10, §9.3-9.6, §10.1, §10.3, §11, §12, §13.1, §13.5, §16, §17, §18, §22); `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`; `docs/decisions/S01-ratified.md` (§5-§8.8); `docs/security/THREAT_MODEL.md`, `CAPABILITY_POLICY.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S01_SECURITY_TEST_LIST.md` (§1-§2, §4.1 sample rows, §4.21, §7, §8; other rows by heading only); `docs/evidence/S01_SECURITY_REVIEW.md` (§1-§13.7), `S01_GATE.md`, `S00_GATE.md` (lines 62, 67); `docs/architecture/A07_RLS_DESIGN.md`, `adr-004`, `adr-005`, `adr-006`, `ADR_QUESTIONS.md` (rules, Q-01..Q-32, selected later rows, closing notes); `docs/contracts/STATE_MACHINES.md` (first 150 lines); `docs/product/PRODUCT_CHARTER.md` §8; `apps/api/src/revenueos_api/profile_safety.py`, `tokens.py`, `capabilities.py`, `bootstrap.py`; `packages/contracts/src/revenueos_contracts/approvals.py` (header); `packages/persistence/.../0001_a07_tenant_tables_rls.py` (grant lines); `.github/CODEOWNERS`; `.github/workflows/ci.yml` (job list); `tests/conftest.py:132`.

Not read in full, so not relied on beyond what is cited: the remaining S01 test-list rows, `docs/evidence/S01_TEST_PLAN.md`, `adr-001..003`, `adr-007`, `adr-008`, `DEPLOYMENT_PROFILES.md`, `C4.md`, `API_DESIGN.md`, `HTTP_ERRORS.md`.

No external sources. No web research was permitted for this file; PostgreSQL policy behaviour mentioned in §4.1 is marked unverified for that reason.
