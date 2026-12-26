# S03 Security Review

Independent security reviewer. I do not write implementation or test code (D-07). Each section is append-only once issued (S01-ratified §8.6). Finding IDs continue the SR- series from `S02_SECURITY_REVIEW.md` (last used: SR-115); IDs are never reused.

## 1. S03 workflow design, before the owner's decision list and before any code (2026-12-25)

**Scope.** `docs/architecture/S03_WORKFLOW_DESIGN.md`, uncommitted, 567 lines, sha256 `e5ed8c7a1f6078cc5d34240e1462900f86a111166a2ce6c910b08aad0f5e5e61`, on `main` `86fc247`.

**Verdict: approved with the exact changes in §1.12.**
- Two of the changes are medium: SR-116 and SR-117. No code may be written against §2.4 or §8 until they are made.
- The owner list may go out once the three text changes of §1.11 are made.

**My probes.** Environment:
- `temporalio` 1.38.0 (MIT) in a scratch venv;
- my own dev server (`mirror.gcr.io/temporalio/temporal:1.10.2`, the pinned digest), on random loopback ports.

The container was removed afterwards, and no volume was left. The scripts are in my scratch folder and not in the repository. Raw output:

```
default identity contains host name: True | form: pid@host
signal-with-start onto squatted ID: accepted; open type: ForeignType queue: nowhere status: RUNNING
signal 10001 refused: status=INVALID_ARGUMENT msg='exceeded workflow execution limit for signal events' after 30.2s
signal-with-start after the limit: refused status=INVALID_ARGUMENT
run status after flood: RUNNING history length: 10002
UI API, Host 127.0.0.1:<port>        -> 200, list of executions with goal/<uuid>/<uuid> IDs
UI API, Host attacker.example:<port> -> 200, the same list
UI POST terminate, foreign Origin    -> 400 {"message":"missing csrf token in request header"}
```

I read the database claims against the code at `86fc247`:
- the dispatcher's SQL and the claim query in `queue.py`;
- `role_catalog.py`;
- `held_events.sql`;
- the deadline window in the contracts package;
- the compose file.

### 1.1 SR-84 and SR-85 item 2 (point 1)

- **SR-84: enough for S03, with two conditions.**
  - While exactly one consumer is subscribed, one receipt per event is one receipt per consumer.
  - **Condition 1.** The start check (`check_consumers`) must refuse a second consumer, and it must refuse `delivery_probe` as a live consumer (N3-16).
  - **Condition 2.** The predecessor rule must name the retired consumer explicitly. See SR-121.
  - The per-consumer delivery rows of DB design §2.9 stay a deferred row, due "before a second consumer is subscribed" (S03-SEC-60).
  - The design's proposed question "is one consumer enough" is mine to answer, and this is the answer. It does not belong on the owner list (§1.11).
- **SR-85 item 2: enough for local S03, once SR-117 is added.**
  - The monitor is its own process, with its own read-only string, and it reuses `held_events.sql`.
  - Its columns cover that query exactly: `id`, `tenant_id`, `published_at`, `delivered_by`, `occurred_at` and `quarantined_at`, and the three inbox columns.
  - "Could not check" is never reported as clean.
  - The residual is correctly written: nobody watches the monitor, and its alerts are log lines. Accepted for local; the external heartbeat is due with S10.

### 1.2 The predecessor rule, §2.5 (point 2)

- **Who reads `published_at`, and does that need a new right?** Part A runs as the app role under the event's tenant. The app role already holds table-wide SELECT on `outbox_events` (`role_catalog.py`, line 105), so no new right is needed.
- **Can it be tricked?** Only the relay role writes `published_at`. `outbox_events_receipt_fk` makes a published row prove an inbox row of `delivered_by`. The relay process holds the app string too, so it could insert an inbox row and publish without a delivery. That is the trust of S02 (SR-83), not a new hole.
- **The rule is redundant with the claim.** The claim in `queue.py` already takes an event only when every earlier version of its aggregate is published.
- **SR-121 (low).** "The previous event is published" accepts a receipt of *any* consumer. With a second consumer that is exactly the SR-84 fault. The rule also depends on outbox rows never being deleted: inbox rows are permanent, outbox rows have no such rule.
  - **Fix:** keep the existing `_PREDECESSOR_SQL` (`domain_events` joined with `consumer_inbox`), with `i.consumer = ANY(:accepted)`. `:accepted` is the live consumer plus the fixed list of retired consumers (`delivery_probe`).
  - This needs no new right, does not depend on the outbox, and keeps its meaning when a second consumer appears.

### 1.3 The monitor role (point 3)

- **Columns.** The list is minimal, apart from `goals.row_version`: no finding uses it, and W8 checks it from the test, not the monitor. **Drop it.**
- **Role safety.** Add to the role the refusals that SR-109 to SR-113 added for the relay and purge roles: no attribute, member of no role, no role a member of it, checked by the migration and by the operator step.
  - The cross-tenant SELECT policies are `TO revenueos_monitor` only.
  - Each table gets one restrictive policy that limits the role to SELECT.
  - `default_transaction_read_only` is not a boundary, because a session can turn it off. The boundary is that the role has no write grant. See SR-123.
- **Starting from the monitor: acceptable for local S03.**
  - The local server has no login, so the monitor's right to start adds nothing that any local process does not already have.
  - A start is only a hint: the workflow reads under the tenant, and the keys block repeats.
  - A split, where the monitor only reports and something else starts, would put the start into the relay process, which already holds two strings. That is worse.
  - For a non-local Temporal with login (OPEN-04), the monitor's credential must be limited to starting `GoalWorkflow` on `goal_control`. Recorded in S03-SEC-62.

### 1.4 The order key, checks, roll back in §4.2 (point 4)

**No interleaving I found gives a second effect, or a key without its effect.**
- **The key and the effect are serialized.** Both are in one transaction under `FOR UPDATE` of the goal row. A refused check rolls back, and so do zero rows from the conditional UPDATE and a failed COMMIT, so no key survives without its effect. For a step, the key row *is* the effect.
- **The cases checked:**
  - **A timed-out attempt that is still running**, including one that starts its transaction after its 10 s. It waits for the lock, then finds the key and answers `repeated`.
  - **Two activity workers** behave the same way.
  - **An API pause or cancel** commits either before the lock (the check refuses) or after the commit (the next effect refuses).
  - **A monitor start beside a relay start.** Temporal keeps one open run per ID.
  - **A workflow reset by a local process.** The activities run again and meet their keys. A new kill test is added (S03-SEC-27).
- **One residual (SR-122, low).** The tenant's status is read without a lock. A suspension that commits while an effect's transaction runs can therefore be followed by that one effect.
  - Locking the tenant row needs an UPDATE right on `tenants`, which the app role should not get.
  - **Change:** write this residual into §7 of the design. A test proves that a suspension committed *before* the transaction starts stops the effect.

### 1.5 "Every error of part B gives the claim back without counting" (point 5)

**SR-116 (medium).** As written, this hides a permanent fault and lets one goal stop delivery for every tenant. My probe shows a Temporal refusal that belongs to one workflow:
- after 10 000 signals in one run, every further signal is refused with `INVALID_ARGUMENT` "exceeded workflow execution limit for signal events", and so is signal-with-start;
- a local process reached that in 30 s;
- a tenant can reach it with commands while the workflow worker is down, because a run cannot continue as new without its worker.

Under §2.4 the relay then gives the claim back, stops the batch and pauses. The same oldest event is claimed first again, every time, so delivery stops for all tenants. Nothing is counted, and the cause is visible only after an hour, as `waiting_too_long` of the events behind it. The one-hour alert is not enough for this case, because it does not say why.

**Fix:** sort the errors of part B by gRPC status. The exact text is in §1.12 (a).

### 1.6 `fail_goal` (point 6)

**I found no way to fail a goal early.**
- The deadline is `timestamptz`, and the contract demands 5 minutes to 366 days ahead at creation.
- No command changes the deadline.
- `fail_goal` decides on `now()` in the database, under the row lock.
- An early timer gives `stale`.
- **For a suspended tenant**, the tenant check in step 5 stops it. The residual is SR-122.
- **Goals overdue before S03** are the owner's own synthetic goals, so failing them in their first run is what point 4 asks.
- **One dependency.** If the owner answers point 4 with "not while paused", then `paused` leaves the allowed set of step 5. The test (S03-SEC-17) takes its set from the ruling.

### 1.7 Temporal without a login (point 7)

The design's table holds, but it is not complete. Rows to add:

| Attack | Result now | Required |
|---|---|---|
| A workflow of **another type or task queue** under a real goal's ID (probe: the relay's signal-with-start is accepted) | The relay records success and the goal stands still. For the monitor an open workflow exists, so there is **no finding**, and a goal in `planning` raises no alert at all | **SR-117 (medium):** the monitor compares the type and task queue of every open workflow whose ID is a goal ID. A mismatch is the finding `foreign_workflow`: alert only, never terminate |
| Signal flood up to the per-run limit (probe) | With §2.4 as written, all delivery stops | SR-116 |
| External cancel request | The workflow ends as CANCELED. `ALLOW_DUPLICATE_FAILED_ONLY` lets the monitor start it again | Row in the table and a test (S03-SEC-28) |
| Workflow reset | Activities run again and meet their keys | Row and test (S03-SEC-27) |
| Reading histories, listing and queries | Any local process sees the tenant IDs, goal IDs and states of all tenants: the same data as the monitor, no content. The query must not change state, and no update handler may be registered | Row; test (S03-SEC-29) |
| The **web UI on its published loopback port** answers its API for any `Host` header (probe). A web page can therefore use DNS rebinding to read all workflow lists and histories. Writes need a CSRF token, and whether a rebinding page can get one is UNVERIFIED | Cross-tenant IDs are readable from a browser | **SR-118 (low):** do not publish 8233 by default. Use a separate opt-in profile for the UI |
| Task-queue flood with forged workflows | Load on the activity worker and the database, which delays every tenant. No integrity effect, and forged IDs end at `goal_not_found` without an alert | Accepted for local. Bounded worker concurrency and pool size are stated in the design |

### 1.8 Data in Temporal (point 8)

- **The list in §9 is right.** Tenant and goal IDs in the history are accepted locally.
- **Worker identity: confirmed, not U (SR-119, low, privacy).**
  - The SDK default is `pid@hostname`, and it is written into the history events.
  - The §10 history files are committed to a public repository. They would carry the recording machine's host name, for example the owner's computer.
  - **Change:** every `Client` and `Worker` gets a fixed identity, `revenueos-<process>`. The history-file check refuses any other identity and any host name.
- **The error interceptor (SR-120, low).**
  - The replacement error must be raised `from None`. The failure converter encodes the whole cause chain, and each cause carries its own message.
  - N3-10 must look at causes.
  - Workflow-task failures come from the workflow worker, not the activity worker. They carry only workflow-code messages; the test covers them as well.
- **Memo and search attributes (part of SR-120).** The design says nothing about them.
  - **Rule:** no start call sets a memo or search attributes.
  - The history scan (N3-11) checks that both are empty.

### 1.9 The activity worker with the full app role, OD-1 (point 9)

**Acceptable for local S03**, as D-26 was for the dispatcher. Two conditions:
- **The input is untrusted.** Temporal has no login, so the tenant and goal of an activity come from whoever started the workflow. The check of the workflow ID against the input (step 1) is a sanity check, not an authorization. The authority comes only from the database checks of step 5. This holds because every activity can only do what the real workflow would do at that state: plan an accepted goal of an active tenant, fail an overdue one, write a step key.
- **The code is bounded.** The CI check of §4.4, one writer of goal state, also covers the activities module. It may call only the shared writer and the fixed operation insert.

Due with SR-83, before the first non-local deployment. That is the existing deferred row, widened (S03-SEC-58).

### 1.10 Other points

- **Default privileges** (§11 step 3): right. The role catalog check also catches any default grant to the relay, purge or monitor role on `goal_operations`.
- **The CHECK on `operation_key`** allows `step:1` to `step:999999999`. Tighten it to `step:[1-3]` for S03.
- **The rollback rule** "never run the S02 relay after 0004": right, and enforced by the catalog check (P).
- **No outbound effect, no model, no generated SQL** (§4.1): right.
- **The question-ID guard reads only tracked files.** The six proposed question IDs in §16 must be registered before the design is committed, or the guard fails. My files use none of them.

### 1.11 The owner list, §16 (point 10)

Every point is the owner's. I support every recommendation. Three texts must change before the list goes out:

| # | Judgment |
|---|---|
| 1 | The owner's (D-27). Supported. **Change:** add "The monitor may also start a missing workflow; it never ends one and never writes" |
| 2 | Supported (restrictive) |
| 3 | Security-neutral. Either answer is safe |
| 4 | Supported |
| 5 | Supported: it reports no success that did not happen |
| 6 | Supported. **Change:** add "The end date moves from the S03 gate record to the S04 gate record (`EXPIRES_AT_STAGE` in `tests/revenueos_gate.py`)". Today the file `S03_GATE.md` itself would end the exclusion |
| 7 | Supported. **Change:** add "A quarantined event of a goal also holds all its later events, so that goal can then not even be cancelled. With the fix of SR-116, Temporal trouble can no longer cause this" |
| 8 | Supported. It rests on the invariant "every change of `row_version` writes exactly one event", which a test checks (S03-SEC-37) |

- **Remove from the owner list:** the proposed question on SR-84. It is answered in §1.1.
- **The other proposals** (monitor role, deadline, final state, the worker's own role, audit rows for system transitions) are rightly the owner's. I support OD-4: a permanent ledger event with a system actor is enough in S03.
- **No point is missing for the owner.** SR-116 to SR-123 are technical.

### 1.12 Exact changes to the design

- **(a) SR-116, §2.4.** Replace the first two bullets with:
  - "Part B sorts its errors by gRPC status. UNAVAILABLE, DEADLINE_EXCEEDED, the hard limit of 4 s, a connection error, and RESOURCE_EXHAUSTED: the workflow service is not available. The relay gives the claim back without counting, stops the batch and pauses 1 … 60 s. WorkflowAlreadyStarted: success."
  - "Every other status (for example INVALID_ARGUMENT 'exceeded workflow execution limit for signal events', FAILED_PRECONDITION, NOT_FOUND, PERMISSION_DENIED), and any error raised before the call, is a fault of this one workflow. The relay counts the attempt and backs off this event only, as in S02, up to 1 hour between attempts. The batch goes on with other events. Such an event is **never quarantined**. The relay logs the status as a fixed code; the monitor reports the event after 1 hour."
  - "Quarantine stays for part A only: event invalid, aggregate not found, predecessor missing."
- **(b) SR-117, §8.** Add the finding row: "`foreign_workflow` | open workflow with a goal ID whose type is not `GoalWorkflow` or whose task queue is not `goal_control` | Alert only". Add the attack rows of §1.7 to §9.
- **(c) SR-118, §9 and compose.** "The UI port is not published by default; a separate profile publishes it for a person who asks."
- **(d) SR-119, §9.** Replace the sentence marked **U** about the process name with: "Every client and worker sets `identity` to `revenueos-<process>`; the default `pid@hostname` (P) is never used. The history-file check refuses other identities."
- **(e) SR-120, §6 and §9.** "The interceptor raises its fixed error `from None`. No start call sets a memo or search attributes; the history scan checks both."
- **(f) SR-121, §2.5.** Replace "the predecessor check asks instead whether the previous event is published" with "the predecessor check accepts an inbox row of the live consumer or of a retired consumer (`delivery_probe`), from a fixed list".
- **(g) SR-122, §7.** Add the row: "Tenant suspension during an effect | The tenant status is read without a lock: a suspension that commits while an effect's transaction runs can be followed by that one effect | Residual, accepted for S03".
- **(h) SR-123, §8 and §11.** Drop `goals.row_version` from the monitor's columns. Add "no attribute, member of no role, no role a member of it; checked by the migration and the operator step (SR-109 … SR-113)". Add "`default_transaction_read_only` is a convenience; the boundary is the missing write grants".
- **(i) §11 step 2.** Use the CHECK `^(planning:[1-9][0-9]{0,8}|step:[1-3]|failed:[1-9][0-9]{0,8})$`.

**Findings of this section.**

| ID | Severity | Short | State |
|---|---|---|---|
| SR-116 | Medium | Any part-B error stops all delivery without counting | Open. Fix by design change (a); due before T5 code |
| SR-117 | Medium | A squatted goal workflow ID stalls the goal unseen | Open. Fix by design change (b); due before T6 code |
| SR-118 | Low | The UI API answers any Host header (DNS rebinding) | Open. Change (c); before S03 gate |
| SR-119 | Low, privacy | The default worker identity puts the host name into histories and committed history files | Open. Change (d); before the first history file |
| SR-120 | Low | The cause chain in failures; memo and search attributes not ruled | Open. Change (e); before S03 gate |
| SR-121 | Low | The predecessor rule accepts any consumer and depends on the outbox | Open. Change (f); before T5 code |
| SR-122 | Low | The tenant status is read without a lock | Residual. Change (g) records it |
| SR-123 | Low | The monitor role's safety rules; one column too many | Open. Change (h); before migration 0004 |

Next finding ID: SR-124.

## 2. Re-check of the S03 design against changes (a) to (i), and the author's four differences (2026-12-25)

**Scope.** `docs/architecture/S03_WORKFLOW_DESIGN.md`, uncommitted, 709 lines, sha256 `86c6990042294ce0e30a984c2fa3e326012d6db0b8cf0e4816111b9b26b6085f`. I read the S02 code again at `86fc247` (`queue.py`, the API's `store.py`). The owner has answered none of the eight points; nothing here treats one as decided.

**Verdict: approved with one exact change (§2.4, work-package ownership).** Changes (a) to (i) are all in the text. I accept all four differences. SR-116 … SR-123 are closed as design findings; their tests are in the test list, v1.1. New: SR-124 (low, residual).

### 2.1 Changes (a) to (i)

| Change | Where | Result |
|---|---|---|
| (a) SR-116 | §2.4 | In, with the differences of §2.2 |
| (b) SR-117 | §8, §9, N3-27 | In, with operator steps |
| (c) SR-118 | §9, T7b | In. Two services with the same host port: the second should fail (U); the test is S03-SEC-50 |
| (d) SR-119 | §9, T6, N3-29 | In |
| (e) SR-120 | §2.1, §6, §9, N3-31 | In: `from None`, no memo, no search attributes |
| (f) SR-121 | §2.5 | In: `i.consumer = ANY(:accepted)` |
| (g) SR-122 | §7 | In, as a residual |
| (h) SR-123 | §8, §11, N3-32 | In: membership rules, `goals.row_version` dropped, the read-only setting called a convenience |
| (i) CHECK | §11 | In, verbatim |

The owner list: points 1 and 6 carry my texts, the SR-84 question is gone, and point 7 is corrected (§2.2 item 4).

### 2.2 The author's four differences

1. **At most 300 s, with `attempts = LEAST(attempts, 4)`: accepted.**
   - The S02 policy `outbox_events_relay_bounded_wait` allows 300 s at most. Keeping that policy is better than widening it.
   - Lowering `attempts` is not a new right: `give_back` already does `attempts - 1`.
   - **The crash protection holds for an event that kills the relay every time.** The kill happens before the refusal statement can run, so `attempts` climbs by one per claim. At 8 the claim stops taking it, and the sweep quarantines it.
     - The refusal resets to 4 at most, so after a refusal four claims that never end still reach 8. This is the author's probe, and S03-SEC-65 (b) tests it.
     - A refusal at `attempts` 7 (claim to 8) comes back to 4, so earlier kills are forgiven by a refusal.
   - **SR-124 (low, residual):** an event whose delivery *alternately* kills the relay and is refused is never quarantined.
     - The cost is bounded: at most one relay kill per refusal wait (300 s), with retries claimed one at a time. Other events go on, and the monitor reports the event after 1 hour.
     - A refusal needs a live call to Temporal that answers, so this needs a broken or hostile local Temporal. Accepted for local S03. The test is S03-SEC-65 (c).
2. **CANCELLED in the "not available" group: accepted.** gRPC CANCELLED is the caller's own cancel or the server's context ending; my design probe and the author's both saw it from a frozen server (`RPCError 1` at 4.0 s). It is not a per-workflow refusal. S03-SEC-33 is updated.
3. **The S02 sweep keeps quarantining: accepted.** My text "part A only" was wrong. The sweep is the crash protection of item 1, and a refusal cannot reach it.
4. **Owner point 7: the author is right, and my sentence was wrong.** `store.py` has no reference to quarantine. The cancel UPDATE is guarded by `tenant_id`, `id`, `status` and `row_version` only (lines 328 to 332), so a cancel commits. Only the delivery of its event is held behind the quarantined one.
   - The corrected point 7 is right: "The goal can still be paused or cancelled, but if its first event is held, no work ever starts on it."
   - In S03 a cancelled goal whose event is held still ends its workflow at the next periodic read.

### 2.3 Test list

`docs/security/S03_SECURITY_TEST_LIST.md` is now v1.1. Changes:
- Rows 02, 23, 31, 33, 41, 47, 48 and 50 are re-issued as TO IMPLEMENT.
- Row 33 has CANCELLED in the first group and the refusal statement.
- Row 39 drops the two receipt constraints in a throwaway database first; the relay role cannot otherwise publish without an inbox row.
- New row 65 covers SR-124 and the crash protection.
- Rows 04, 05, 06, 14, 17, 18, 20 and 37 stay DEPENDS on the owner's answers.

### 2.4 Work packages, §13: one exact change

The gate's own guards would be owned by an implementer.
- T7b owns `tests/ci/check_*.py` except `check_migrations.py`. That includes:
  - `check_gate_report.py`: the pinned floors, `FI_MODULE_CASES` and the exclusion check;
  - `check_frozen_records.py` and `check_question_ids.py`: the record guards.
- At the same time T9 is said to own "the floors". In S02 these files were QA's, and every change was reviewed.
- **Replace** in T7b's "Owns" cell: "`tests/ci/check_*.py` except `check_migrations.py`" with "`tests/ci/check_*.py` except `check_migrations.py`, `check_gate_report.py`, `check_frozen_records.py` and `check_question_ids.py`".
- **Add** to T9's "Owns" cell: "`tests/ci/check_gate_report.py`, `tests/ci/check_frozen_records.py`, `tests/ci/check_question_ids.py`; the pinned counts change only after the security reviewer has approved the S03 run".

The rest of §13 is right for security:
- QA owns the security tests, the kill tests, `tests/fixtures` (inspector script), `tests/revenueos_gate.py` and the exclusion file.
- I own `docs/security` and this file.
- No implementer owns a test row.

### 2.5 May T7a, T1 and T3 start once the owner has answered?

**Yes**, after the change of §2.4 and after T0 has done three things:
- recorded the answers as dated sections;
- registered the proposed question IDs, without which the design cannot be committed;
- committed the design.

Conditions per package:
- **T7a:** S03-SEC-52 must pass on its pull request: hash pins, `pip-audit` and the licences of the four new packages.
- **T3:** it moves the API's guarded UPDATE, so the S02 GATE rows of §4.5 to §4.8 of the S02 list must stay green on its pull request.
- **T2's migration** still waits for owner point 1.

Next finding ID: SR-125.

## 3. Fixes for SR-108 and SR-114, the floor 1758 -> 1794, and when the S03 design set may be committed (2026-12-25)

Reviewed: the uncommitted diffs of `tests/revenueos_gate.py`, `tests/ci/test_gate_exclusions.py`,
`tests/ci/check_gate_report.py`, `tests/ci/test_gate_report.py`, `infra/local/demo-s02.sh`, `infra/local/README.md`
and the new `tests/ci/test_demo_s02.py`, on top of `86fc247`. Implementer: the CI guards agent. I changed no code.

### 3.1 SR-108 (gate records at every level): CLOSED

What I ran (a scratch copy under `tempfile`, never the real `docs/evidence`), calling `_gate_record_problem` directly:

- Refused, as they must be: `sub/S03_GATE.md`, `x/y/z/s3gate`, `S03_GATE.md.bak`, `.S03_GATE.md`, `S03_GATE.md ` (space),
  `S03_GATE.md<TAB>`, `S003_GATE.md`, `S03._GATE.md`, `S03__-__GATE.md`, `Gate_S03.md`, `gate-S03`, `gate_s03`,
  `gate_s03.md`, `g05_gate`, `G5-GATE`, `gate-s03.log`, `gate-fi-s03.log`, `gate-g5.log`, `gate-fi-g5.log`,
  `fi_gate_s03.log`, `fi-gate-s03.txt`, `gate-s3x.log`, `s03_gate_0abc1234`, `gate.log`, `gates`, `GATE`.
- A symbolic link to a folder outside, inside `docs/evidence`: refused ("is a symbolic link: what is behind it is not
  checked"). Non-ASCII names are refused before any matching, so the NFKC/casefold tricks of SR-108 no longer apply.
- Accepted, as claimed: `gate-fi.log`, `gate_logs`, `fi_gate_s02.log`, `gate-s01.log`, `gate-a07.log`,
  `gate-g1-g3.log`, `gate-g4-failure-injection.log`, `gate-exclusions-report.txt`, `s02_gate_0dd9632/gate-s01.log`.
  The real tree: `context_problems` gives no problem.
- Third way around: none found that produces a valid gate record. Names that spell the stage out or disguise the word
  (`gate-stagethree.txt`, `S03_G4TE.md`, `S03-SIGNOFF.md`) are accepted, and a record outside `docs/evidence` is not
  scanned. That is a residual of any name check, accepted: the human gate is the one fixed name
  `docs/evidence/S03_GATE.md` (AGENTS.md), which is refused at any depth and in any spelling the rule knows.
- Harmless names that S03 may need and that are now refused (fail closed, accepted): `gate.log`, `gates`, and a
  numbered rerun such as `gate-fi-2.log` (a word must start with a letter; use `gate-fi-run2.log`). Refused BY DESIGN:
  any S03 gate folder such as `s03_gate_<sha>/`. When S03 gate evidence appears, the S01/S02 exclusion ends (D-52,
  `EXPIRES_AT_STAGE` = 3) unless the owner's ruling on point 6 moves it; T9 must plan for that, not rename around it.

### 3.2 SR-114 (kill -9, and the next start): CLOSED. The new Docker message: one new finding, SR-125

Real runs of `infra/local/demo-s02.sh` from `/home/user/crm`, one at a time, project `revenueos-demo-s02`:

1. kill -9 of the outer process during `up --wait`: the guard printed "the demo's main process was killed; cleaning
   up in its place", "Clean-up: ... removed" and `DEMO RESULT: FAIL (killed before the end)`. After 20 s: 0 containers
   and 0 networks of the project, no process of the run, `stack.env` and `started` gone, volume count unchanged (4).
2. kill -9 of the outer process AND the guard, after the demo's API was up: the body ended (pdeathsig) and no process of
   its group was left; the container, `stack.env` and the note stayed, as expected.
3. Next start with the port in the note changed by one: refused, rc 2, "nothing proves that this copy of the repository
   started it, so it is left alone"; the container still ran. Without the note: the same refusal.
4. Next start with the right note: "An earlier demo from this folder was cut off. Removing what it left: project
   revenueos-demo-s02, 127.0.0.1:60247.", then the whole demo: `DEMO RESULT: PASS`, rc 0, 17 s. Afterwards 0
   containers, 0 networks, 4 volumes (unchanged).

"Provably its own" holds. Every container of the project must carry `working_dir` = this folder's `infra/local` and
exactly one binding, `127.0.0.1:<port in the note>`; the port is random per run and `pick_port` never hands out the
local, gate or fi ports. Even with a forged proof the removal is `down` by project name without `-v`.

Does `docker compose -p <name> down --remove-orphans` without compose files behave as claimed? Yes. Tested on my own
throwaway project `s03rv-demo`, with a victim container, network and volume of another project:

- from a folder with no compose file;
- from a child folder of a hostile `compose.yaml` that names the victims by `container_name` and `name:`;
- with `COMPOSE_FILE` set to that hostile file;
- with a parent file that needs an unset variable (rc 0).

In all four cases only the containers and network of `s03rv-demo` were removed. Its named volume and every victim
stayed. Everything I created was removed afterwards. So it cannot remove `revenueos-local-postgres-1`, which is in
project `revenueos-local`, nor any volume, `revenueos_local_pgdata` included.

**SR-125 (low, secret in terminal output; new behaviour of this fix).** `docker_unusable` replaces only whole forms of a
setting's value: the value, the value without its scheme, `host:port` and the host. The `user:password` part is never
replaced by itself. Proof: I fed the function made-up settings and an error that repeats them. The output still showed
`http://carol:topsecret@(http_proxy)` (the value had a trailing `/` that the message did not), `bob:pa%40ss`, the
decoded `pa@ss` and the bare `Sekr3t`. This repository is public, and people paste terminal output.
Exact change before the commit:

- (a) For each listed setting whose value has `user:password@`, also replace the user info, the password, and their
  percent-decoded forms. Strip a trailing `/` from the value too.
- (b) Then scrub generically:
  `said="$(sed -E 's#([A-Za-z][A-Za-z0-9+.-]*://)[^/@[:space:]]*@#\1(credentials)@#g' <<<"$said")"`.
- (c) Add one testcase to `tests/ci/test_demo_s02.py` with exactly the strings above: no made-up secret appears in the
  output.

Residual, accepted: the message can still show a path under the home folder or a proxy's IP address, which are not
secrets. After a kill -9 of both processes, `stack.env` (throwaway passwords of a loopback-only stack) stays until the
next start removes it.

### 3.3 The floor: 1794 APPROVED for this tree; the SR-125 change needs one more look

- My run of the three changed modules: `197 passed`. Collected: `test_gate_exclusions.py` 115, `test_demo_s02.py` 9,
  `test_gate_report.py` 73. That matches 88 + 27 and the new 9: 1758 + 36 = 1794.
- The coordinator's gate-s01 log (`/tmp/claude-0/s/832309527989/scratchpad/mk/gate-s01-sr108.log`, read by me):
  `1794 passed, 1 warning, 3 excluded`. `check-gate-report [s01]: OK ... floor: 1794 >= 1794 passed, 53 required
  modules each passed`. Both new modules' testcases are listed as PASSED.
- After change (c) the floor becomes 1794 + the testcases added to `test_demo_s02.py`, and nothing else may change.
  I approve that number only after reading the diff and a new gate-s01 result.
- I did not run gate-s01, gate-a07 or gate-fi, and did not touch the gate stacks.

### 3.4 May the S03 design set be committed before the owner's answers?

- Not now. `docs/architecture/S03_WORKFLOW_DESIGN.md` names five proposed question IDs above Q-174 (five mentions), and the registry ends at Q-174.
  Once it is tracked, the question-ID guard fails. My review and test list contain no unregistered ID.
- The plan is accepted: one commit for these fixes (after SR-125), and the design set later.
- The design set may go in before the rulings only if T0 first registers those five IDs in the mapping table of
  `ADR_QUESTIONS.md` as open questions. Registering a question decides nothing.
- Either way: the eight owner points stay undecided, and no T7a, T1 or T3 work starts before §2's conditions are met.
- Until then the three files exist only in this working tree. Keep a copy outside it.

Next finding ID: SR-126.

## 4. SR-125 as fixed, the setup.log lines, and the floor 1794 -> 1797 (2026-12-25)

Reviewed: the uncommitted diffs of `infra/local/demo-s02.sh`, `infra/local/README.md`, `tests/ci/check_gate_report.py`,
`tests/ci/test_gate_report.py` and the untracked `tests/ci/test_demo_s02.py`, on top of `4f95f39`. I changed no code.

### 4.1 SR-125: CLOSED. I agree with the simpler option and with reversing my S02 request

- `docker_unusable` now prints no Docker text. It only uses Docker's error to tell the two cases apart (no permission,
  or not reachable). It says what to do, and to run `docker info` and check its output before sharing it.
- This is stronger than my changes (a) and (b) of §3.2, because nothing has to be recognised to be hidden.
- It reverses my S02 request (`S02_SECURITY_REVIEW.md` §30, item 2, "the fix must print Docker's own error"). That request was
  made so that a permission problem is not reported as an unreachable daemon. That aim is still met by the case test.
  I withdraw the request for printing Docker's text; this section records that, and the issued S02 section stays as it is.
- What I ran:
  - The current module: `tests/ci/test_demo_s02.py` and `tests/ci/test_gate_report.py`, `85 passed` (12 + 73).
  - The previous redaction, restored into a scratch copy of the script (`docker_unusable` as I tested it in §3.2) and
    run against the same module: `6 failed, 6 passed`. The three SR-125 cases are among the 6 failures:
    `value-ends-in-slash`, `encoded-and-decoded`, `bare-password`. The other three failures are the changed wording of
    the message. So the new testcases catch the SR-125 leak.
- The test file holds no address with a password: its made-up settings are put together at run time.

### 4.2 The last 20 lines of setup.log after a failed setup step

Can a login get out that way?

- **A password: no path found.**
  - Registry credentials are never part of an image reference, and compose does not print them. They stay in
    `config.json` or in the credentials store.
  - The HTTP client in Docker and compose (Go's `net/http`) strips the password from a URL in its error texts.
  - A proxy that refuses a connection is named by its address only.
  - `stack.env` holds the demo's own throwaway passwords. Compose names missing variables, never their values.
  - The operator steps pass SCRAM verifiers, not passwords, as psql variables. The stack and its passwords exist only
    during the run, on 127.0.0.1.
- **A login name: yes, in one case.** If the daemon goes away during the run, compose prints
  "Cannot connect to the Docker daemon at <DOCKER_HOST>", and `ssh://user@host` there shows a user name.
  - This is a residual, not a secret, and low. I did not reproduce it, because stopping the daemon is not allowed to me.
  - Smallest exact change, recommended and not blocking: line 157 of `demo-s02.sh` becomes
    `tail -n 20 "$ART/setup.log" | sed -E 's#://[^/@[:space:]]+@#://(login)@#g' >&2`
- `audit.log`, whose last lines are also printed, comes from our own audit script and holds role, database and address
  only.

### 4.3 The floor 1797: APPROVED, on one condition

- The diff changes only the SR-125 count: `S01_MIN_PASSED` = 1797, `REAL_SHAPE["tests/ci/test_demo_s02.py"]` = 12
  (9 until SR-125), and 53 modules. The comments give the steps 1758 -> 1794 -> 1797.
- I collected 12 testcases in `test_demo_s02.py`.
- The condition: the coordinator's gate-s01 on this tree shows `1797 passed, 3 excluded`, 0 failed, and
  `check-gate-report [s01]: OK` with 53 modules. I have not seen that result yet.
- I did not run `make demo-s02`, gate-s01, gate-a07 or gate-fi for this section.

### 4.4 May the seven code files be committed?

- Yes, once gate-s01 passes with 1797 as in §4.3, with SR-108, SR-114 and SR-125 closed: `tests/revenueos_gate.py`,
  `tests/ci/test_gate_exclusions.py`, `tests/ci/check_gate_report.py`, `tests/ci/test_gate_report.py`,
  `tests/ci/test_demo_s02.py`, `infra/local/demo-s02.sh` and `infra/local/README.md`.
- The change in §4.2 may come in the same commit or later. If it comes later, no new testcase is needed for it.

Next finding ID: SR-126.

## 5. The S03 decision record D-53 … D-60, the register status, the DEPENDS rows, and D-58 in the gate rule (2026-12-26)

Read:
- the uncommitted `docs/decisions/S03-ratified.md` (new);
- the appended paragraph of `docs/architecture/ADR_QUESTIONS.md`;
- against the owner's list and answer as the coordinator gave them verbatim ("Do you accept all eight recommendations
  for S03?", answer "Use all eight"), design §8 and §16, and `S02-ratified.md` D-27, D-28, D-35, D-49, D-50, D-52.

I changed none of these.

### 5.1 §1, the rulings: no line claims more than the owner accepted

- The column "What the owner was asked, and accepted" is the owner's list word for word, for all eight points.
- The record says plainly that the "Rule for the work" column was written by the orchestrator and not shown to the
  owner. That is honest and enough. It also says that the defaults OD-1 … OD-11 are not rulings.
- Each rule is the same as, or narrower than, the accepted text:
  - D-54 also keeps D-50's delivery.
  - D-55 is limited to a pause in `accepted`.
  - D-56 puts D-54 first.
  - D-58 ends at `S04_GATE.md`.
  - D-59 keeps D-49.
  - D-60 has no counter.
- **One change, before the commit:** D-53's rule must also say "It never starts a workflow for a goal with a quarantined
  event (D-59)." Design §8 says so, and without it the record allows the monitor to walk around a quarantine.
- **Two notes for the work, not changes:**
  - D-55: "paused in `accepted`" must be read from the database, never from the request (row 18).
  - Design N3-23 still says "refused as in S02". The author updates it to D-55.

### 5.2 §2, the D-27 section: two changes before the commit; then migration 0004 may be written

The substance is the owner's: point 1 accepted read-only access to IDs, states and times of all customers, without
content. The section narrows that to fixed columns, no writes and 2 connections. Two things are still short of D-27.

**(a) The limits do not yet say how "all tenants" is reached.**
- Add to the Limits cell: "Role `revenueos_monitor`: LOGIN and no other attribute (no `BYPASSRLS`, `SUPERUSER`,
  `CREATEROLE`, `CREATEDB`, `REPLICATION`), member of no role, and no role a member of it. Rows of all tenants are
  visible only through one SELECT policy per listed table, `TO revenueos_monitor`."
- Add to "May be given to": "never to a process that holds another string."
- These are design §8. Without them, a migration with `BYPASSRLS` would match the record.

**(b) The form.**
- D-27 asks that the owner append the section. The owner's words of 2026-12-25 were about the pull request, merge and
  push, not about this. "Asked … not to be given such steps" reads more into them than they say.
- Replace that sentence with: "The owner asked on 2026-12-25 not to be asked for pull requests, merges and pushes. The
  orchestrator reads that as covering this section as well. That is the orchestrator's reading, not a ruling. This
  section is in force only with the owner's approving review of the pull request that carries it; until then it is a
  proposal."
- I accept the approving review as the owner's act, as I did for the S02 signature (S02 review §33). Conditions:
  - The PR description lists §2 by name as a D-27 item for the owner to approve.
  - The record is committed before migration 0004, in an earlier commit on the branch.
  - Stale approvals stay dismissed, so that the owner's review covers the final §2.
  - If the owner changes §2 in the review, 0004 and rows 04 to 06 follow the changed text.

**After (a) and (b): yes, migration 0004 may be written now.**
- Writing it and testing it in throwaway databases is local work and is allowed.
- The monitor role is not created in the owner's local database before the review. Its password goes into the owner's
  own `infra/local/.env`, by the owner, as for S02 (OQ-9). No agent touches that file.

### 5.3 The register paragraph (`ADR_QUESTIONS.md`)

- It matches the record: Q-175, Q-161, Q-140 (pause in `accepted` only), Q-176, Q-177, Q-173 for S03, Q-160 for S03,
  and Q-142.
- It is appended, and it changes no row.
- One missing item: Q-172 was reopened by the design (OD-6) and is not ruled. Add "Q-172 stays as orchestrator default
  OD-6" next to Q-178 and Q-179.

### 5.4 The DEPENDS rows: re-issued in `S03_SECURITY_TEST_LIST.md` v1.2

All eight rows are now TO IMPLEMENT, with the same IDs:

| Row | Now based on |
|---|---|
| 04, 05, 06 | D-53 and §2 as approved |
| 14 | D-54 before D-56 |
| 17 | D-56: `accepted`, `planning` and `paused`, with a mutation that leaves `paused` out |
| 18 | D-55 for a pause in `accepted` only, origin read from the database, D-28 for the rest, D-35; D-57 |
| 20 | OD-4, Q-179 open |
| 37 | D-60 |

Rule 2 is in force (D-58). No row is DEPENDS any more.

### 5.5 D-58 in the gate rule: traps for T9

Moving `EXPIRES_AT_STAGE` to 4 alone is a trap. `LAST_STAGE = "S02"`, `stage = "S02"` in `tests/gate_exclusions.toml`,
and the ruling check for D-52 would still pass. The S03 gate would then report an exclusion that says "S02 only". The
change must be done as one change:

1. In `tests/revenueos_gate.py`:
   - `EXPIRES_AT_STAGE = 4` and `LAST_STAGE = "S03"`;
   - the ruling check also demands `S03-ratified.md` and `D-58` (D-52 stays);
   - the message becomes "for S01 to S03 only (D-58)".
2. In `tests/gate_exclusions.toml`:
   - `stage = "S03"`;
   - each `ruling` cites D-58;
   - the header comment names `S04_GATE.md` as the stage marker.
3. `EXPIRES_AT_G` stays at G5. The "first non-local deployment or G5" expiry does not change.
4. In `tests/ci/test_gate_exclusions.py`, every stage-3 refusal case becomes an accepted case:
   - for example `S03_GATE.md`, `s3_gate.md`, `gate_s03.log`, `fi_gate_s03.log`, `s03_owner/S03_GATE.md`;
   - each one gets a stage-4 twin that is refused, so that the number of refusal cases does not drop.

   `stage = "S03"` becomes valid; `S02` and `S04` are refused.
5. The order:
   - after `S03-ratified.md` is committed;
   - before any S03 gate evidence or `s03_gate_*` folder exists (until then such a name ends the exclusion and the gate
     fails, which is safe);
   - never later than the S03 gate.
6. The floor changes with the testcase count. It needs my approval with a gate-s01 result.
7. Frozen records that name the S03 end are not edited: `S02_GATE.md`, the S02 hosted logs, `S02-ratified` §6 and
   D-52.

### 5.6 Commit, and the checks

- **The record may be committed after the changes of 5.1 (D-53 rule), 5.2 (a) and (b), and 5.3.** Each is one sentence
  or one cell. I do not need to see it again if the text is as given here.
- My test list v1.2 may go in the same commit.
- Record guards on the present tree (they scan tracked files):
  - `frozen-records: 84 record(s) checked, 0 finding(s)`;
  - `question-ids: 179 registered, highest Q-179, 479 other file(s) scanned, 0 finding(s)`.
- A grep of the untracked `S03-ratified.md` and of my two files finds no question ID above Q-179.

Next finding ID: SR-126.

## 6. T7a, the new dependencies and the command entry points (2026-12-26)

Reviewed: the uncommitted diffs of `uv.lock`, `pyproject.toml`, `apps/workers/pyproject.toml`, `Makefile` and
`tests/ci/check_no_outbound.py`, and the new `packages/orchestrator/` (3 files),
`apps/workers/src/revenueos_workers/commands.py` and `apps/workers/tests/test_commands.py`. Implementer: the CI guards
agent. I changed no code.

**What I ran:**

| Check | Result |
|---|---|
| `make scan-deps` | `uv lock --check` passed; `pip-audit --strict --require-hashes` over the hash-pinned export: `No known vulnerabilities found`; the same over the QA requirements; self-test `ok (12 jinja2 advisory line(s) reported)` |
| The export | `temporalio==1.38.0`, `nexus-rpc==1.6.0`, `protobuf==7.37.1`, `types-protobuf==7.37.0.20261223`, each with sha256 hashes. The lock adds no other package (`typing-extensions` was already there) |
| Licences, from the installed METADATA | MIT, MIT, BSD-3-Clause, Apache-2.0: as recorded in `packages/orchestrator/pyproject.toml` |
| Files installed by the four | No `.pth` in any of them. Compiled files: `temporalio/bridge/temporal_sdk_bridge.abi3.so` and one in `protobuf`. `types-protobuf`: only `.pyi` files and `py.typed` |
| Tests and checks | `test_commands.py` 9 passed; ruff `All checks passed!`; mypy over the Makefile's sources: `Success: no issues found in 70 source files`; `check_no_outbound.py` 40 files, 0 findings |
| Import, then `sys.modules` | Importing `revenueos_orchestrator` and `revenueos_workers.commands` loads no `temporalio` or `grpc` module |
| `.venv/bin/revenueos-monitor` | `startup_refused:not_built:revenueos-monitor (this command does not exist yet)`, rc 2 |

**1. S03-SEC-52, the Rust code inside `temporalio`: accepted for local S03, with one concrete obligation later**

- `pip-audit` judges `temporalio` by its version only, so the crates compiled into the bridge are not covered.
- I verified the pinned sdist against its hash in `uv.lock`. Its `temporalio/bridge/Cargo.lock` lists 370 crates from the
  crates.io registry, so an audit is possible.
- My query to OSV was refused by this session's network (`api.osv.dev`, 403), and `cargo-audit` is not installed. So the
  crate audit is **BLOCKED** here, not passed.
- In S03 the bridge talks only to the loopback Temporal (OD-9), so I accept the gap for now.
- It becomes the deferred row **S03-SEC-66** (test list v1.3): audit that `Cargo.lock` against RustSec or OSV and record
  the result before the first non-local deployment, and again at every `temporalio` upgrade.

**2. `types-protobuf` 7.37.0.20261223, uploaded three days ago: accepted.**
- It installs only type stubs: no `.py`, `.pth` or compiled file, so nothing of it runs.
- It is hash-pinned, and `temporalio` requires it.
- The rule from now on: a package that is new or changed in `uv.lock` must have been on PyPI for at least 7 days when it
  is locked, unless it installs no code that runs (no `.py`, `.pth` or compiled file) and the reviewer accepts it by name.
- The other three meet the 7 days: `protobuf` 2026-12-18, `temporalio` 2026-12-09, `nexus-rpc` 2026-11-23.

**3. `check_no_outbound.py`: correct as widened. It never was a check of "every network path".**
- It refuses a fixed list of client libraries:
  - as imports in the non-test source of `apps/api`, `apps/workers` and now `packages/orchestrator`;
  - as distributions in the lock files of `apps/*` and `packages/*`.
- A probe confirms it: `urllib.request` in `apps/workers` is refused, rc 1. In `packages/orchestrator`, `socket`, `ssl`,
  `grpc` and `temporalio.client` are not refused, as before.
- It does not scan the source of `packages/contracts` and `packages/persistence`. I ran it on both: 35 files, 0 findings.
  Adding both to `DEFAULT_TARGETS` is recommended, not blocking.
- Keeping `temporalio`, and gRPC with it, out of the API and the domain is **S03-SEC-56**. It must be in place before the
  first module that imports `temporalio` is committed. No module does today.

**4. `commands.py`: accepted.**
- It imports only `sys` at load time, and each worker module only when its command runs.
- A missing module prints one line with the command name and exits 2.
- A library missing inside a built module is raised again, with a stack trace that shows paths and a module name but no
  values. That is an installation fault and should be loud.

**Commit:** yes, these files may be committed as they are.

Next finding ID: SR-126.
