# Revenue OS: S03 Security Test List (acceptance criteria), v1.1

| Field | Value |
|---|---|
| Document | `docs/security/S03_SECURITY_TEST_LIST.md` |
| Version | **v1.11**, 2026-12-26 (first issue v1, 2026-12-25, before any S03 product code (D-07, D-41)). Changelog at the end |
| Author | Security Reviewer (D-07). The author writes and later verifies this list. The author writes **no** implementation or test code |
| Implementer of these tests | The QA agent, under `tests/security/`, `tests/ci/` and `tests/failure_injection/`. The S03 feature implementers must not write or change these tests. A row implemented only by an implementer's own test (`apps/*/tests/**`, `packages/*/tests/**`) is **not** evidence for it (A-14) |
| Status of this document | **Specification.** No row has a test yet. The Status column says whether a test exists, not whether it passes. No row may be reported PASS without the command, the commit SHA and the raw output in `docs/evidence/S03_GATE.md` |
| Binding sources | `docs/decisions/S02-ratified.md` and `S01-ratified.md`. The owner's S03 rulings D-53 … D-60 in `docs/decisions/S03-ratified.md` (from v1.2; until then those rows were **DEPENDS**, §8). The design `docs/architecture/S03_WORKFLOW_DESIGN.md` ("design"): v1 used sha256 `e5ed8c7a…`; v1.1 uses `86c69900…`, which holds the changes (a) … (i) of `docs/evidence/S03_SECURITY_REVIEW.md` §1.12 (review §2). Findings SR-116 … SR-123 |
| Input, not limit | Design §12.1 (kill tests W1 … W12) and §12.2 (negative cases N3-01 … N3-23). Every one of them is mapped in §6 |
| Not changed | The S01 and S02 lists are not edited. The S02 rows that S03 must widen are listed in §5 |

---

## 1. How to use this list

Rows, levels, markers and status values are those of `S02_SECURITY_TEST_LIST.md` §1.1 and §2:
- **GATE**: required for the S03 gate. It also blocks merging any PR that touches the area in its group heading.
- **EXIT**: GATE, and the row must be e2e, with real processes.
- **MUT**: the reviewer runs a mutation, and the mutation must turn the row red.
- **Status values:** TO IMPLEMENT, DEPENDS (text), BLOCKED (reason, never PASS), DEFERRED (stage).

**e2e in S03** means real processes and real PostgreSQL 17.12 plus the pinned Temporal dev server, each test session with its own containers, loopback ports and volumes. Kills are SIGKILL at a fixed point, in profile `test` only (D-12). Shorter timers are allowed in profile `test` only, and each test names the value it uses.

**Shared terms.**
- `T_A`, `T_B`: active tenants. `T_S`: a suspended tenant.
- `NOEFFECT`: no new row in `goal_operations`, `domain_events`, `outbox_events` or `audit_log`, and `goals` unchanged.
- `ONEEFFECT(k)`: exactly one row for key `k`, and exactly one event for a transition.
- `HISTSCAN`: decode every payload, memo, search attribute, failure message, failure cause and identity of every recorded history of the run. Then compare the field names with the allowed list of design §9, and the identities with the fixed list.

---

## 4. Test list

### 4.1 Migration 0004, `goal_operations`, app role (design §4.3, §11; SR-123). **GATE: blocks every PR that adds or changes migration 0004, a role, a policy or the role catalog.** Target `tests/security/test_s03_schema.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-01** EXIT MUT | The catalog after 0004 is exactly the reviewed one | integration; e2e in the harness | Migrated from blank, operator steps run. Mutations on a throwaway database: the default UPDATE on `goal_operations` left to the app role; one extra column granted to the monitor; a permissive policy for the monitor on `audit_log`; the restrictive SELECT-only policy dropped | PINNED holds. Each mutation fails the test, and the failure names the role, table, column or policy | Design §11 steps 3, 4; S02-SEC-01 widened | TO IMPLEMENT |
| **S03-SEC-02** EXIT | The app role on `goal_operations` | integration | App role in context `T_A` | UPDATE, DELETE and TRUNCATE: 42501. An INSERT with `tenant_id` = `T_B`: refused by RLS. A key outside the CHECK (`step:4`, `step:0`, `planning:`, `x:1`, a key with spaces): 23514. A goal of `T_B`: 23503 | N3-12; design change (i) | TO IMPLEMENT |
| **S03-SEC-03** | 0004 starts and ends cleanly | integration | No monitor role; then the role present. Downgrade with rows in `goal_operations`, with a `goal.failed` event in the ledger, and with neither | Without the role, 0004 fails and the database stays at 0003. The two downgrades with data are refused; the empty one is clean. The versions folder holds exactly 0001 … 0004, each byte-identical to its reviewed sha256; a changed, an additional (any name, also a folder or a link) and a missing file are each a finding of `check_migrations.py`; `__pycache__` is not | Design §10, §11 | TO IMPLEMENT |
| **S03-SEC-04** MUT | The monitor role is safe | integration | The monitor role with, in turn: any attribute (`SUPERUSER`, `CREATEDB`, `CREATEROLE`, `REPLICATION`, `BYPASSRLS`); membership in any role; a role that is a member of it; ADMIN on it held by a third role; a connection limit other than 2 | The migration and the operator step each refuse, and change nothing. Mutation: drop the membership check, and the test turns red | **D-53**, S03-ratified §2; **SR-123**; SR-109 … SR-113 applied to the new role; N3-32 | TO IMPLEMENT (v1.2) |

### 4.2 Monitor role (owner point 1; SR-85 item 2). **GATE** (same scope as §4.1). Target `tests/failure_injection/test_s03_schema.py`, run by gate-fi (from v1.6: the monitor string goes to no process that holds another string, so the gate-s01 process never has it)

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-05** EXIT MUT | The monitor reads only its listed columns | integration; e2e in the harness | Monitor URL; rows of `T_A`, `T_B` and `T_S` in every table | Each column listed in S03-ratified §2 (and only those) is readable for all three tenants; the rows of all tenants are visible only through the per-table SELECT policies `TO revenueos_monitor` (drop one, and that table shows 0 rows). Each other column (`original_intent`, `goal_spec`, `payload`, `event_type`, `goals.row_version` …), each other table (`audit_log`, `goal_requests`, `domain_events`, `goal_operations`, `alembic_version`) and `*`: 42501. Mutation: grant one more column, and the test turns red | **D-53**, S03-ratified §2; **SR-123**; design §8 | TO IMPLEMENT (v1.2) |
| **S03-SEC-06** EXIT | The monitor writes nothing | integration | As in 05. Each statement twice: with the role's read-only default on, and with `SET default_transaction_read_only = off` first | With the default off: INSERT, UPDATE, DELETE and TRUNCATE on every table: 42501. With the default on, 25006 or 42501 is accepted for each of them; any other answer, or success, fails the row (from v1.6). CREATE TABLE, TEMP and FUNCTION: 42501. `lo_create`, `lo_creat` and `lo_from_bytea` (with read-only switched off): 42501, also for the app, relay and purge roles (SR-126). `SET ROLE` to any other role: 42501. A third connection: refused | D-53, S03-ratified §2; SR-123; design §8 | TO IMPLEMENT (v1.2) |
| **S03-SEC-07** EXIT | The new policies widen nothing for the other roles | integration | App, relay and purge roles, each with no context and with context `T_A` | Each sees exactly what it saw at 0003: the S01 A-07 rows and S02-SEC-02/-04 still pass. Every new policy is `TO revenueos_monitor` only | A-07; design §8 | TO IMPLEMENT |
| **S03-SEC-08** | The monitor process holds only the monitor string | e2e | The monitor started with the app string, with the relay string, and with both added to its own | Refuses to start; the output shows no string or password | N3-14 (part) | TO IMPLEMENT |

### 4.3 Activities and operation keys (design §4; OD-1). **GATE: blocks every PR that touches the activities, the shared writer or `goal_operations`.** Target `tests/security/test_s03_activities.py`; the kill rows in `tests/failure_injection/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-09** EXIT MUT | One effect per key, however often an activity runs | e2e | Kill points W1 (before the transaction, before COMMIT) and W3 (after COMMIT, before the answer), for `start_planning`, one step and `fail_goal`. Mutation: remove `ON CONFLICT DO NOTHING` and the key check | `ONEEFFECT` for each key; the second attempt answers `repeated`. Under the mutation, a second event or an error appears | W1, W3; design §4.2 | TO IMPLEMENT |
| **S03-SEC-10** EXIT MUT | A refused operation leaves no key | e2e | `start_planning` and `fail_goal` with an old `row_version`; `fail_goal` before the deadline and on `cancelled`; any effect for `T_S`; a goal that does not exist. Mutation: commit instead of rolling back after a failed check | `stale`, `tenant_not_active` or `goal_not_found`, and `NOEFFECT`. Under the mutation, a key row remains | N3-03, -05, -06, -07; design §4.2 step 5 | TO IMPLEMENT |
| **S03-SEC-11** EXIT | No activity crosses tenants | e2e | An activity with `T_B` and a goal of `T_A`; a workflow under `goal/<T_B>/<goal of T_A>` | `goal_not_found`, and `NOEFFECT` in both tenants | N3-01; A-01 | TO IMPLEMENT |
| **S03-SEC-12** | A workflow ID that does not match the input does nothing | e2e | A workflow under a real goal's ID with another goal in its input | `not_this_goal`, not retried, `NOEFFECT` | N3-02 | TO IMPLEMENT |
| **S03-SEC-13** EXIT | Concurrent attempts give one effect | e2e | Two activity workers; one attempt held for 12 s before its transaction (beyond start-to-close) while the retry runs; an API pause committed while a step holds the goal row | One row per key; the late attempt answers `repeated`. The pause and the next step never both apply: no operation row with a time after the pause's commit | Review §1.4; W6 | TO IMPLEMENT |
| **S03-SEC-14** | A suspended tenant's goals do nothing | e2e | `T_S` with goals in `accepted`, `planning` and overdue; then `T_S` made active | While suspended: `NOEFFECT`, also no `failed`, even with the deadline passed (D-54 before D-56). The events of `T_S` are still delivered: inbox row and `published_at` set. After activation, within the test profile's read period: the transitions happen, and the overdue goal becomes `failed`. A suspension committed before an effect's transaction starts stops it. The design names the residual of SR-122 | **D-54** (D-50 decided again), D-56; SR-122; N3-05 | TO IMPLEMENT (v1.2) |
| **S03-SEC-15** | Steps run only in `planning` | e2e | `synthetic_step` on goals in `accepted`, `paused`, `cancelled` and `failed` | `stale`, and `NOEFFECT` | N3-04 | TO IMPLEMENT |
| **S03-SEC-16** | Planning starts only from `accepted`, for an active tenant | e2e | `start_planning` on every other state, and with the right state but an old version | `stale`, and `NOEFFECT`. On `accepted`: one transition and one event `goal.planning_started` | Design §5 | TO IMPLEMENT |
| **S03-SEC-17** MUT | `failed` only by the deadline, on database time | e2e | Deadline in 1 s and 1 s ago. The worker host's clock one day ahead. Overdue goals in `accepted`, `planning` and `paused`; overdue goals in `cancelled` and `failed`. Mutations: decide on the worker's clock; leave `paused` out of the deadline rule | `seconds_left` is rounded up on database time: a deadline 0.4 s ahead gives 1, one 0.4 s past gives 0, and only zero or less leads to `fail_goal`. Each overdue goal in `accepted`, `planning` or `paused` becomes `failed`, with reason `deadline_passed`; the others do not. The wrong clock changes nothing. A terminal goal: `stale`, unchanged. No other code path writes `failed` (D-56; the scan of row 18). Technical trouble (§4.4 row 25) never gives `failed` | **D-56**; OD-7; N3-06, -07 | TO IMPLEMENT (v1.2) |
| **S03-SEC-18** EXIT | S03 writes only the states of design §5 | e2e + CI | A full run with all W cases. A scan of all code paths that write `status` | The set of written states equals §5: no `running`, `completed`, `blocked`, `awaiting_approval` or `paused_budget`. No `completed` (D-57): after its synthetic steps a goal stays in `planning`. Resume (D-55): a goal paused in `accepted` returns to `accepted`, and then plans as usual; a goal paused in `planning` returns to `planning` as in S02. A goal whose pause came from `awaiting_approval` (a crafted row in a throwaway database): refused (D-28). The state the pause came from is read from the database, never from the request: a request that names another state changes nothing. Who may resume is unchanged (D-35): a supervisor is refused. Mutation: resume a goal paused in `accepted` to `planning`, and the test turns red | **D-55**, **D-57**, D-28, D-35; N3-22, N3-23 | TO IMPLEMENT (v1.2) |
| **S03-SEC-19** | One writer of goal state | CI with self-test | The CI check of design §4.4 over the tree, plus a probe file with `UPDATE goals`, `INSERT INTO domain_events` and `INSERT INTO outbox_events` outside the shared module | The tree passes; the probe fails. The activities module calls only the shared writer and the fixed operation insert | Design §4.4; review §1.9 | TO IMPLEMENT |
| **S03-SEC-20** | The fields of a system transition | e2e | Every event that the workflow writes | `actor_type = system`, `actor_id = goal-workflow`, database time, `causation_id` = the goal event the decision was based on, `correlation_id` copied from it. No `audit_log` row (default OD-4). If the owner rules Q-179 otherwise, this row is re-issued | Design §4.4; OD-4 (Q-179 open) | TO IMPLEMENT (v1.2) |

### 4.4 The workflow (design §3, §6, §10). **GATE: blocks every PR that touches the workflow code or the history files.** Targets `tests/security/test_s03_workflow.py` and `tests/failure_injection/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-21** | The workflow code is deterministic and has no side door | CI with self-test | The import check; a probe workflow module that imports SQLAlchemy, `revenueos_persistence`, `socket`, `httpx` or `temporalio.client` | The tree passes; the probe fails. The sandbox stays on: no `unsandboxed`, no pass-through of a module the check does not list | N3-20; blueprint §15.2 | TO IMPLEMENT |
| **S03-SEC-22** | A signal's content is not trusted, and there is no fast loop | e2e | Signals with version 2147483647, 0, −1 and a text. `T_S` with a goal whose deadline passed | At most one extra `read_goal` per signal, and at most one read per second under a flood. For `T_S`: reads over 10 minutes ≤ the hourly read plus 1 | N3-08; design §3 | TO IMPLEMENT |
| **S03-SEC-23** EXIT MUT | One flooded workflow harms only itself | e2e | (a) 1000 signals to one workflow. (b) One workflow of `T_A` signalled up to Temporal's per-run limit (10 000, review §1.5) while its worker is down; then new events of `T_B`. Mutation: treat INVALID_ARGUMENT as "service not available" | (a) No lost state; continue as new happens. (b) `T_B`'s events are delivered within one relay cycle. `T_A`'s event is not quarantined; its attempts count, and the fixed code is logged. After a workflow worker starts, `T_A`'s event is delivered within 300 s (test timer: its stated value). Under the mutation, `T_B` is not delivered | N3-09, N3-24; **SR-116** | TO IMPLEMENT |
| **S03-SEC-24** GATE | Replay and history files | CI | All history files; a changed file; a removed file; an incompatible change without `workflow.patched` | All replay. A change or removal of a file fails CI. The incompatible change fails replay with `NondeterminismError` | W7; N3-21; design §10 | TO IMPLEMENT |
| **S03-SEC-25** EXIT | Technical trouble never fails a goal | e2e | PostgreSQL stopped while a step runs, for longer than 10 attempts | The goal is not `failed`; the workflow is parked; it goes on afterwards with no repeated effect | W10; OD-7 | TO IMPLEMENT |
| **S03-SEC-26** EXIT | A committed pause or cancel stops the next effect without its signal | e2e | Pause and cancel committed while a step runs, with the signal suppressed; then a resume with the signal suppressed | No operation row with a time after the command's commit. The lost resume is found at the next periodic read (period of the test profile) | W6; design §5.1 | TO IMPLEMENT |
| **S03-SEC-27** | A workflow reset repeats no effect | e2e | `temporal workflow reset` of a running goal workflow to its first workflow task | The activities run again and answer `repeated`; `NOEFFECT` beyond the original | Review §1.4, §1.7 | TO IMPLEMENT |
| **S03-SEC-28** | An external cancel or terminate loses no goal | e2e | Cancel request, and terminate, of an open goal workflow | The monitor starts it again within one round. No effect is repeated, and the goal reaches the same state as without the stop | Review §1.7; W4b | TO IMPLEMENT |
| **S03-SEC-29** | Queries change nothing, and no update handler exists | e2e + unit | The query `state` 100 times during a run; the registered handlers listed | The run's operations and events equal those of a run without queries. Handlers: one signal, one query, no update. The query answer holds only the allowed fields | Review §1.7 | TO IMPLEMENT |

### 4.5 Relay and `workflow_starter` (design §2; SR-84, SR-103). **GATE: blocks every PR that touches the relay, the dispatcher or a consumer.** Targets `tests/security/test_s03_relay.py` and `tests/failure_injection/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-30** EXIT MUT | Exactly one live consumer | e2e | The relay with two consumers; with `delivery_probe` as the live consumer; with an unknown name. Mutation: allow a second consumer | Each refuses to start. Under the mutation, the test turns red | **SR-84** (review §1.1); N3-16 | TO IMPLEMENT |
| **S03-SEC-31** MUT | The predecessor rule accepts only the live and the retired consumer | e2e | A goal whose version 1 was received by `delivery_probe` in S02, then paused under S03. A version-1 receipt from an unlisted consumer name, inserted by the app role. Mutation: accept a receipt of any consumer | The first is delivered and not quarantined. The second is `predecessor_missing`. Under the mutation, the second is delivered | **SR-121**; N3-17 | TO IMPLEMENT |
| **S03-SEC-32** EXIT | A Temporal outage quarantines nothing | e2e | Temporal frozen, and then stopped, each for longer than 8 attempts would take; the database away for the same time, (i) before a claim and (ii) while a claimed batch is being delivered | No event quarantined; a pause between 1 and 60 s between claims; the API accepts goals. Temporal away, and the database away before a claim: `attempts` unchanged. The database lost during a delivery: at most one attempt for each event of the claimed batch, per outage (as in S02; from v1.7). Afterwards every event is delivered | W9; OD-7; **SR-103** | TO IMPLEMENT |
| **S03-SEC-33** EXIT MUT | Part B errors are sorted by status | e2e + unit | A fake Temporal endpoint answering each status in turn: UNAVAILABLE, DEADLINE_EXCEEDED, CANCELLED, RESOURCE_EXHAUSTED, a hang beyond 4 s, a connection error, ALREADY_EXISTS, INVALID_ARGUMENT, FAILED_PRECONDITION, NOT_FOUND, PERMISSION_DENIED; an exception before the call. Mutation: put INVALID_ARGUMENT into the first group | First group (UNAVAILABLE, DEADLINE_EXCEEDED, CANCELLED, RESOURCE_EXHAUSTED, hang, connection error): `attempts` unchanged, the rest of the batch given back, pause 1 … 60 s. ALREADY_EXISTS: success. Other statuses and the early exception: through the refusal statement of design §2.4 only, so `attempts` becomes at most 4 after the claim, the wait is 1, 2, 4 s and then 300 s, and other events go on. Never quarantined; the fixed code is logged. Under the mutation, other events stop | **SR-116**; N3-25 | TO IMPLEMENT |
| **S03-SEC-34** | No network call inside a database transaction | e2e | Part B held for 3 s by a slow fake endpoint | During part B, none of the relay's connections is `idle in transaction`. The 4 s hard limit ends the call at 4 s ± 0.5 | Blueprint §8.1, §9.6; design §2.2 | TO IMPLEMENT |
| **S03-SEC-35** EXIT | Relay crashes between the parts lose and repeat nothing | e2e | Kill after part B before part C; and after part C before the acknowledgement | One workflow run, one inbox row, the event published | W5 | TO IMPLEMENT |
| **S03-SEC-36** | Late and blocked events | e2e | An event after its workflow ended; a goal with a quarantined event | The late one: success, no new run. The quarantined goal: the monitor does not start a workflow and only alerts | N3-19; design §2.3 | TO IMPLEMENT |
| **S03-SEC-37** EXIT | The goal version is the event cursor | e2e | After S03-SEC-53 with 50 goals in 3 tenants | For every goal, `row_version` equals its highest event version, and its event versions are 1 … n without a gap | **D-60**; W8. No separate counter column exists (row 01) | TO IMPLEMENT (v1.2) |
| **S03-SEC-38** | The S02 relay cannot run after 0004 | e2e | The relay of `86fc247` against a database at 0004 | Exit 3, "role differs from the catalog"; nothing changed | N3-18; design §10 | From v1.7: a one-time probe, with its command and output in the S03 evidence log, is enough. The permanent rule is the current relay's catalog check (`role_differences` at the start), which its own tests keep |
| **S03-SEC-65** EXIT MUT | Refusals never quarantine, and the crash protection stays | e2e | (a) 20 refusals of one event in a row. (b) Then four claims that never end (the relay killed after the claim). (c) Claims that alternately end in a refusal and in a kill of the relay. Mutation: the refusal statement uses plain `fail` | (a) Not quarantined; `attempts` never above 5 after a claim. (b) Quarantined by the sweep with `attempts_exhausted`. (c) Not quarantined; at most one kill of the relay per refusal wait; other tenants' events delivered; the monitor reports the event after 1 hour (residual SR-124). The relay refuses to start with `max_attempts` below 8. Under the mutation, (a) ends in quarantine | **SR-116**; **SR-124**; N3-26; S02-SEC-49 | TO IMPLEMENT |

### 4.6 Monitor findings (design §8; SR-117). **GATE: blocks every PR that touches the monitor.** Target `tests/security/test_s03_monitor.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-39** EXIT | Held events are found outside the relay | e2e | A quarantined event; an event waiting longer than the limit; a published event without its inbox row: in a throwaway database, `outbox_events_receipt_fk` and `outbox_events_published_needs_receipt` are dropped first, then the relay role publishes the event; then the monitor database stopped | `--once` lists each with its event ID, tenant ID and fixed name, and ends with 4 (from v1.8; was 3, which `process.py` uses for a refusal to start). With no finding: 0. With the database or Temporal away: 1, never 0, also when findings were reported before (1 wins over 4) | **SR-85 item 2**; S02-SEC-51 widened | TO IMPLEMENT |
| **S03-SEC-40** | A missing workflow is started once | e2e | The Temporal volume removed (W4b); the monitor killed between describe and start (W12) | Each open goal gets exactly one open workflow; no effect is repeated; the next round starts at most one | W4b, W12 | TO IMPLEMENT |
| **S03-SEC-41** EXIT MUT | A foreign workflow under a goal's ID is reported | e2e | Under a real goal's ID: a workflow of another type, and a `GoalWorkflow` on another task queue. Then the relay's signal-with-start. Mutation: drop the type and queue comparison | The finding `foreign_workflow` for each; no terminate, no start. Under the mutation: no finding, and the test turns red | **SR-117**; N3-27 | TO IMPLEMENT |
| **S03-SEC-42** | Every other finding | e2e | One case each: `workflow_closed_early`, `orphan_workflow`, `unknown_workflow`, `deadline_overdue`, `accepted_too_long` | One JSON line each, level ERROR, fixed name and IDs only, no content | Design §8 | TO IMPLEMENT |
| **S03-SEC-43** | The monitor never writes and never ends a workflow | e2e | A run with every finding of 39 … 42; the Temporal calls recorded | Only list, describe and start calls. No terminate, cancel, signal or reset. No database write (connection log) | OD-8 | TO IMPLEMENT |
| **S03-SEC-67** EXIT | A goal workflow that stands still is reported | e2e | Three open `GoalWorkflow` runs on `goal_control`: (a) a workflow task that keeps failing (a worker with an incompatible definition, as in design §10 item 5); (b) no workflow worker running; (c) a control with a healthy worker; (d) a `GoalWorkflow` started from outside under a real goal's ID with an input that cannot be decoded, with the real worker | (a) and (d) `workflow_task_failing` with tenant and goal ID, once the pending workflow task has attempt 3 or more; (d) also leaves no row in `goal_operations`. (b) `workflow_not_running` once a workflow task has been scheduled and not started for longer than the missing-workflow limit (300 s; the test limit shortens it). (c) No finding. `--once` ends with 4, never 0, for (a), (b) and (d). Read from `describe` only: no new database right | **SR-129**, **SR-130** (d); design §10 item 5 | TO IMPLEMENT (v1.8; (d) v1.9) |

### 4.7 Temporal access, data and processes (design §9; SR-118 … SR-120). **GATE: blocks every PR that touches the orchestrator, the workers, the monitor or the compose file.** Targets `tests/security/test_s03_temporal.py`, `tests/security/test_s03_logging.py` and `tests/ci/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-44** EXIT | Nothing in Temporal carries authority | e2e | From a separate local client: a forged signal; a workflow under another ID for a real goal; `T_A`'s goal under `T_B`'s ID; a terminated workflow | As the table of design §9 with the rows of review §1.7: one extra read; `not_this_goal`; `goal_not_found`; started again. `NOEFFECT` beyond what the real workflow would do | Design §9 | TO IMPLEMENT |
| **S03-SEC-45** | Only loopback Temporal, only `local` and `test` | e2e | Each S03 process with a Temporal address of another host, an IPv6 non-loopback address, a name that resolves elsewhere; and with profile unset, `staging` and `prod` | Each refuses to start | N3-15; OD-9 | TO IMPLEMENT |
| **S03-SEC-46** | Every process holds only its own strings | e2e | The process table of design §9. Each process started with each string outside its row | Refuses to start; the output shows no string. The workflow worker refuses every database string | N3-14 | TO IMPLEMENT |
| **S03-SEC-47** EXIT | Histories hold only the allowed data | e2e | A full run with all W cases. A marker `M` in `original_intent`, in a database error's SQL parameters, and in a workflow-task failure | `HISTSCAN` passes: only allowed field names; each payload ≤ 1 KB; no memo; no search attribute; `M` nowhere, also not in failure causes | N3-10, N3-11, N3-31; **SR-120** | TO IMPLEMENT |
| **S03-SEC-48** GATE | No host name in Temporal | e2e + CI | Every client and worker of a run; every committed history file | Every identity in every history is one of the fixed `revenueos-<process>` names. The CI check refuses a history file with any other identity, a host name or a PID | **SR-119**; N3-29 | TO IMPLEMENT |
| **S03-SEC-49** | Logs of the new processes | e2e | Marker `M` as in 47; runs with success, outage, kill and every monitor finding | No `M`, DSN, password or token in any log of the relay, workers or monitor. The SDK's native logger is off. Every log key is in the allowlist (from v1.11; before: "equal", which no test can sensibly require of every run) | A-09; S02-SEC-54 widened | TO IMPLEMENT |
| **S03-SEC-50** | The Temporal UI is not reachable by default | CI + e2e | `docker compose config` for the default and `workflow` profiles; a request to the UI port | Port 8233 is not published unless its own opt-in profile is used. The gRPC port is bound to `127.0.0.1` only | **SR-118**; N3-30 | TO IMPLEMENT |
| **S03-SEC-51** EXIT | No outbound connection and no listener of our own | e2e + CI | Relay, workers and monitor under the egress check; a socket check during the run | Connections go only to PostgreSQL and the loopback Temporal port. None of our processes listens. `check_no_outbound.py` covers the new targets | A-03; S02-SEC-55 widened | TO IMPLEMENT |
| **S03-SEC-52** | The new dependencies are pinned and audited | CI | `uv.lock`; `pip-audit`; the licence list; the compose image | `temporalio==1.38.0` and its three dependencies are hash-pinned; `pip-audit` reports no known vulnerability; their licences are recorded; the image is pinned by digest. No other new package | Design §14 "not probed" | TO IMPLEMENT |

### 4.8 Kill tests (design §12.1; exit line). **EXIT.** Target `tests/failure_injection/test_s03_*.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-53** EXIT | No goal is lost and no effect is repeated | e2e | W1, W2, W3, W4, W4b, W5, W9 and W11 (all processes at once, five times, at random points), with 50 goals in 3 tenants; then the monitor's `--once` | `--once` ends with 0: every open goal has one open workflow, and every open workflow has an open goal. Every key has one row; every transition one event; no event is quarantined; every finished step ran once (attempt counts as in design §12.1) | **Exit line**; W1 … W11 | TO IMPLEMENT |
| **S03-SEC-54** EXIT | The workflow worker restarts without repeating steps | e2e | W2 | Each finished step has attempt 1 | W2 | TO IMPLEMENT |

### 4.9 CI (SR-80, SR-86 widened). Targets in `tests/ci/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S03-SEC-55** GATE | The migration scan catches widening in 0004 | CI with self-test | A probe migration, never applied: a permissive monitor policy on `audit_log`; `GRANT UPDATE ON goal_operations` to the app; an extra monitor column; a monitor policy `TO PUBLIC` | Each is caught; the tree passes | S02-SEC-56 widened | TO IMPLEMENT |
| **S03-SEC-56** | `temporalio` stays out of the domain and the API | CI with self-test | The import check; a probe import in `apps/api` and in `packages/contracts` | The tree passes; the probes fail | Blueprint §15.2; design §13 | TO IMPLEMENT |
| **S03-SEC-57** | No string or password of the monitor is in the repository | CI | Secret scan over the tree and the history | PASS with the existing allowlists. `.env.example` uses `example-*` placeholders | A-04; S02-SEC-57 widened | TO IMPLEMENT |

### 4.10 Deferred (not S03 rows)

| ID | Obligation | Due |
|---|---|---|
| **S03-SEC-58** | The activity worker has its own role and string; the relay holds no app string (SR-83, widened by OD-1) | **DEFERRED** (first non-local deployment) |
| **S03-SEC-59** | Temporal with login, TLS and its own namespace; one credential per process (OPEN-04) | **DEFERRED** (S10) |
| **S03-SEC-60** | One delivery row per subscribed consumer (the SR-84 limit, DB design §2.9) | **DEFERRED** (before a second consumer is subscribed) |
| **S03-SEC-61** | The monitor is watched: an external heartbeat; alerts leave the host | **DEFERRED** (S10) |
| **S03-SEC-62** | The monitor's Temporal credential may only start `GoalWorkflow` on `goal_control` | **DEFERRED** (with S03-SEC-59) |
| **S03-SEC-63** | Per-tenant fairness of retries (SR-102) | **DEFERRED** (before the pilot profile) |
| **S03-SEC-64** | A heartbeat for every activity longer than 10 s; cancellation of external operations in flight (WF-10) | **DEFERRED** (S04; S07) |
| **S03-SEC-66** | The Rust crates compiled into `temporalio`'s bridge (`temporalio/bridge/Cargo.lock` of the hash-pinned sdist, 370 registry crates in 1.38.0) are audited against RustSec or OSV, with the result recorded; again at every `temporalio` upgrade (review §6) | **DEFERRED** (first non-local deployment) |
| **S03-SEC-68** | An activity that starts work refuses a goal with a quarantined event, so that a workflow started in the monitor's window (review §16) does nothing | **DEFERRED** (S04, before the first activity with a real effect) |

The S02 deferred rows S02-SEC-58 … -61 keep their IDs and dues. S02-SEC-62 is answered:
- delivery for a suspended tenant: S03-SEC-14;
- one receipt per consumer: S03-SEC-30 now, S03-SEC-60 later;
- the outside monitor: S03-SEC-39.

---

## 5. S02 rows that S03 must widen (never dropped)

| S02 row | Widened by S03 to |
|---|---|
| S02-SEC-01 (catalog) | Also `goal_operations`, the monitor role and its policies (S03-SEC-01) |
| S02-SEC-45 … -53 (relay) | Still pass with `workflow_starter` in place of `delivery_probe`. S02-SEC-49's "one effect per event" now counts workflow runs and inbox rows |
| S02-SEC-51 (held events) | Also found by the monitor process (S03-SEC-39) |
| S02-SEC-54, -55 (logs, egress) | Also cover the workers and the monitor (S03-SEC-49, -51) |
| The S02 transition rows (D-45) | Resume now works for real goals (design §5). The S02 rows that expected a refusal of resume for real goals are re-issued with the same IDs before QA changes them (rule 3) |

### 5.1 S02 rows re-issued for D-55 (v1.4; the S02 list itself is not changed)

QA changes these S02 tests in the same commit as contract 0.5.0 (T1). Everything not named here stays as in the S02 list.

| S02 row, test | Re-issued expected result |
|---|---|
| **S02-SEC-30**, `tests/security/test_s02_transitions.py` table and `test_the_table_has_30_cells` | Still 30 cells. The cell `paused` × `resume` (a goal paused in `accepted`) is now applied: `+accepted`. The guard counts become 13 applied, 2 no change, 15 refused. Every other cell is unchanged |
| **S02-SEC-31**, `test_resume_after_pausing_an_accepted_goal` | The resume is applied: 200, status `accepted`, version 3, stored interrupted status cleared, one `goal.resumed` event (`from_status` `paused`, `to_status` `accepted`, actor `human`), audit outcome `applied`. A pause of the paused goal before it is still `no_change` and leaves the stored `accepted` as it is. A second resume after it is refused: 409 `invalid_transition` (`goal_not_paused`), unchanged. Cancel still works from `accepted`. The parametrised test with fixture goals is unchanged: `planning` and `running` resume; `awaiting_approval` and `blocked` stay refused (D-28 for these). A supervisor's resume stays 403 (D-35) |
| **S02-SEC-44**, `tests/security/test_s02_audit.py::test_no_free_text_and_bounded_records` | The request `M-7` (resume at version 2 of a goal paused in `accepted`) is now applied: 200, version 3, audit outcome `applied` in place of `interrupted_status_not_resumable`. The other requests and their codes stay as they are. The marker rule (no `M` in any record, every record bounded) is unchanged and now also covers an applied resume |
| **S02-SEC-40**, `tests/acceptance/test_s02_error_precedence.py` NEG-36 and "last: 409 transition" (line 64) | Both cases must still fail two checks at once. So they use a goal on which `resume` is refused at the right version after D-55: a goal in `accepted` (reason `goal_not_paused`) or in `cancelled`, never a goal paused in `accepted`. Expected: NEG-36 (version 9) 409 `version_conflict`; the last case (its current version) 409 `invalid_transition`; nothing changes (`watch` unchanged). Every other case of the test is unchanged |

---

## 6. Coverage

| Input | Rows |
|---|---|
| SR-116 | 23, 33, 65 |
| SR-117 | 41 |
| SR-118 | 50 |
| SR-119 | 48 |
| SR-120 | 47 |
| SR-121 | 31 |
| SR-122 | 14 |
| SR-124 | 65 |
| SR-123 | 04, 05, 06 |
| SR-84 | 30, 60 |
| SR-85 item 2 | 39 |
| SR-103 | 32 |
| SR-83 | 58 |
| W1, W3 | 09 |
| W2 | 54 |
| W4, W4b, W11 | 53, 28, 40 |
| W5 | 35 |
| W6 | 13, 26 |
| W7 | 24 |
| W8 | 37, 53 |
| W9 | 32 |
| W10 | 25 |
| W12 | 40 |
| N3-01, -02 | 11, 12 |
| N3-03, -05, -06, -07 | 10, 14, 17 |
| N3-04 | 15 |
| N3-08, -09 | 22, 23 |
| N3-10, -11 | 47 |
| N3-12 | 02 |
| N3-13 | 05, 06 |
| N3-14 | 08, 46 |
| N3-15 | 45 |
| N3-16 | 30 |
| N3-17 | 31 |
| N3-18 | 38 |
| N3-19 | 36 |
| N3-20 | 21 |
| N3-21 | 24 |
| N3-22, -23 | 18 |
| N3-24 | 23 |
| N3-25 | 33 |
| N3-26 | 65 |
| N3-27 | 41 |
| N3-28 | 27, 28 |
| N3-29 | 48 |
| N3-30 | 50 |
| N3-31 | 29, 47 |
| N3-32 | 04 |
| Owner point 1 | 04, 05, 06 |
| Owner point 2 | 14 |
| Owner points 3, 5 | 18 |
| Owner point 4 | 17 |
| Owner point 6 | §7 rule 2 |
| Owner point 7 | S02-SEC-05, unchanged |
| Owner point 8 | 37 |

---

## 7. Pass, fail, gate, floor and ID rules

1. **When a row passes.** A row is PASS only with its command, commit SHA and raw output in `docs/evidence/S03_GATE.md`. A skip, a missing hook or an unavailable tool is BLOCKED, never PASS. `xfail` is forbidden. In gate mode a BLOCKED test fails.
2. **The S01 exclusion.** D-58 extends the exclusion of the three upload-size tests (D-52) to S03, with the same tests, compensating control (S01-SEC-79) and expiry. From `docs/evidence/S04_GATE.md` on it is invalid. QA (T9) moves the end to stage 4 before any S03 gate evidence exists, in one change, as `S03_SECURITY_REVIEW.md` §5.4 lists; until then a stage-3 gate name still ends the exclusion. In force (v1.2).
3. **DEPENDS rows.** A DEPENDS row is implemented only after its text exists, and after the reviewer has issued it again with the same ID.
4. **GATE scope.** It is as in S02 §7 rule 4. The S01 A-07 gate and the S02 GATE rows keep running on every such PR.
5. **Weakened results.** Weakening an expected result needs a ruling and the reviewer's approval.
6. **MUT rows.** Before S03 exit, the reviewer runs each mutation on a throwaway stack and records that the row turns red.
7. **IDs are stable (D-41).** A changed property gets a new ID, and the old one is RETIRED and never reused.
8. **Pinned floors.**
   - `S01_MIN_PASSED` (gate-s01) and `FI_MIN_PASSED` with `FI_MODULE_CASES` (gate-fi) are raised to the counts of the reviewed S03 run, and pinned in `check_gate_report.py`.
   - Every new S03 security and kill module is a required module with its own pinned count.
   - A floor is never lowered without the reviewer's approval.
   - The Temporal kill tests run in gate-fi, or in a gate of their own with the same rules: zero skipped, zero excluded and a pinned count. They are never in `make test` only.
   - No S03 row may be satisfied by the SDK's time-skipping server.
9. **The gate evidence also states:**
   - the output of the monitor's `--once` with exit 0 after the kill tests;
   - the operator check of held events with 0 findings;
   - the history-file check;
   - the replay of all history files;
   - the reviewer's own re-run of the EXIT rows on the committed SHA;
   - that the time-skipping server was not used;
   - which owner rulings the DEPENDS rows used.
10. **Forbidden in every S03 test.** No S03 test sends a message, calls a model, uses non-synthetic data, provisions anything, or reaches a Temporal outside loopback (`AGENTS.md`).

---

## 8. Open items this list depends on

| Item | Rows |
|---|---|
| The owner's rulings on design §16, points 1 … 8 | Given: D-53 … D-60 (`S03-ratified.md`); rows re-issued in v1.2 |
| Audit rows for system transitions (Q-179) | Not ruled; row 20 follows OD-4 and is re-issued if the owner rules otherwise |
| S03-ratified §2 as approved by the owner's review of the PR (D-27) | 04, 05, 06: if the approved text differs, these rows follow it and are re-issued |
| Design changes (a) … (i) of review §1.12 | Made in the design of sha256 `86c69900…` (review §2); the rows are re-issued in v1.1 |

## Changelog

### v1 (2026-12-25)

- First issue. Rows S03-SEC-01 … S03-SEC-64: 57 S03 rows and 7 deferred.
- 16 rows are DEPENDS, until the owner's rulings and the design changes exist (§8).

### v1.1 (2026-12-25): the design of sha256 `86c69900…` (review §2)

- **Re-issued as TO IMPLEMENT**, same IDs: 02, 23, 31, 33, 41, 47, 48 and 50. The rows still DEPENDS on the owner's rulings are 04, 05, 06, 14, 17, 18, 20 and 37.
- **33** now has CANCELLED in the first group, and the refusal statement with its 300 s wait.
- **39** now drops the two receipt constraints in a throwaway database before the relay role publishes without an inbox row.
- **23** now checks the delivery within 300 s.
- **New row 65**: refusals and the crash protection (SR-124). Rows S03-SEC-01 … -65: 58 S03 rows and 7 deferred.
- N3-24 … N3-32 are added to §6.

### v1.2 (2026-12-26): the owner's rulings D-53 … D-60 (review §5)

- **Re-issued as TO IMPLEMENT**, same IDs: 04, 05, 06 (D-53, S03-ratified §2), 14 (D-54), 17 (D-56), 18 (D-55, D-57), 20 (OD-4; Q-179 open) and 37 (D-60). No row is DEPENDS any more.
- **05** names the column list of S03-ratified §2 and checks that all-tenant rows come only from the per-table policies.
- **14** keeps a suspended tenant's overdue goal open and checks that its events are still delivered.
- **17** lists the three states that fail at the deadline, and adds the mutation that leaves `paused` out.
- **18** checks the resume of D-55 only for a pause in `accepted`, with the origin read from the database.
- **Rule 2** is in force (D-58).

### v1.3 (2026-12-26): T7a dependencies (review §6)

- **New deferred row 66**: the audit of the Rust crates inside the `temporalio` wheel. Rows S03-SEC-01 … -66: 58 S03 rows and 8 deferred.

### v1.4 (2026-12-26): contract 0.5.0 (review §8)

- **New §5.1**: S02-SEC-30, -31, -40 and -44 re-issued for D-55, so that QA can change those S02 tests together with T1. The S02 list stays as it is.
- **17** now checks that `seconds_left` is rounded up.

### v1.5 (2026-12-26): T2 (review §10)

- **06** now also refuses the creation of large objects (SR-126).

### v1.6 (2026-12-26): QA's two questions (review §12)

- **§4.2** (rows 05, 06 and 07) now targets `tests/failure_injection/test_s03_schema.py` in gate-fi, not `tests/security/`. The rows stay GATE.
- **06**: with the default off, the writes must give 42501. With the read-only default on, 25006 or 42501 is accepted.
- The Version field in the header is brought up to date. v1.2 … v1.5 had left it at v1.1.

### v1.7 (2026-12-26): T5 (review §15)

- **32**: the database case is split. Lost before a claim, it costs no attempt. Lost during a delivery, it may cost each claimed event one attempt per outage, as in S02. In neither case is an event quarantined.
- **38**: a one-time probe in the evidence log is enough. A permanent test of the old relay is not needed.

### v1.8 (2026-12-26): T6 (review §16)

- **39** now ends with 4, not 3, when it has findings. When the monitor could not check, it ends with 1, even if it has findings.
- **New row 67** (SR-129): a goal workflow that stands still is reported.
- **New deferred row 68**: the quarantine check in an activity, before S04.
- Rows S03-SEC-01 … -68: 59 S03 rows and 9 deferred.

### v1.9 (2026-12-26): T4 (review §20)

- **67** gets case (d) (SR-130): a `GoalWorkflow` started from outside under a real goal's ID, with an input that cannot be decoded, is reported as `workflow_task_failing` and has no effect.
- Rows S03-SEC-01 … -68: 59 S03 rows and 9 deferred (unchanged).

### v1.10 (2026-12-26): row 03 (review §26)

- **03** now says what the migration check must find: the versions folder holds exactly the four reviewed files, each pinned by sha256. A changed, an additional and a missing file are each a finding. Before, it named only 0001 … 0003, and a changed 0002, an extra file and a missing file gave no finding.
- Rows S03-SEC-01 … -68: 59 S03 rows and 9 deferred (unchanged).

### v1.11 (2026-12-26): row 49 (review §26.2)

- **49**: "The log keys equal the allowlist" becomes "Every log key is in the allowlist". The security property is that no key outside the list appears. A run need not use every allowed key. QA's test checks exactly this.
- Rows S03-SEC-01 … -68: 59 S03 rows and 9 deferred (unchanged).
