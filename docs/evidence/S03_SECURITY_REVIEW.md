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

## 7. T7b, the S03 source checks, compose, `make worker` and CI (2026-12-26)

Reviewed: the uncommitted diffs of `infra/local/docker-compose.yml`, `docker-compose.gate.yml`, `gate-a07.sh`,
`Makefile` and `.github/workflows/ci.yml`, and the new `tests/ci/check_compose_ports.py`, `check_history_files.py`,
`check_imports.py`, `check_one_writer.py` and `test_s03_source_checks.py`. Implementer: the CI guards agent. I changed
no code.

**What I ran:**

| Check | Result |
|---|---|
| The three source checks on the tree | `import-check: 115 file(s), 0 workflow module(s), 0 finding(s)`; `history-files: compared with the base 219cacafb1f3 … 0 file(s), 0 finding(s)`; `compose-ports: 6 configurations, 3 with a Temporal server, 0 finding(s)` |
| `test_s03_source_checks.py` | `137 passed` (137 collected) |
| `docker compose config`, `.env.example`, each profile | Every published port is on 127.0.0.1. `workflow`: 7233 only, with `--headless`. `workflow-ui`: 7233 and 8233. The gate stack: Temporal on its own port with `tmpfs`, no named volume, and no `temporal-ui` service. `temporal-ui` keeps the hardening (`no-new-privileges`) |
| `check_one_writer.py` on the tree | Today it finds only `apps/api/src/revenueos_api/store.py` lines 328 and 343, and the missing `goal_writes.py` |

**Probes, in scratch trees:**

- `check_one_writer.py` misses `sa.update(...)` or `sqlalchemy.insert(...)` through a module name, `Table.update()`,
  `table("goals").delete()`, ORM writes, `" ".join(["UPDATE", "goals", …])`, and a database function called by name.
- It finds `%`, `.format`, quoted names, a schema prefix, a CTE, lower case with a tab, and `exec_driver_sql`.
- `check_imports.py` sees no workflow in a module that does `import temporalio` and uses `@temporalio.workflow.defn`,
  so that module's `sqlalchemy` and `socket` pass. A second module that only does `from temporalio import workflow` then
  satisfies the exit-2 rule.
- It also lets `asyncio.open_connection`, `asyncio.create_subprocess_exec`, `asyncio.to_thread`, `run_in_executor` and
  `datetime.datetime.now()` through in workflow code.

**Answers:**

1. **The `if` switch is not sound.** If T3 names the module differently, the `if` stays false, and the step is skipped
   for good without anyone being told. Until then every new writer in the orchestrator, from T1, T2 or T4, is unchecked.
   Exact change:
   - Run the step always now, as `make scan-one-writer BEFORE_T3=1`.
   - `--before-t3` tolerates findings in `apps/api/src/revenueos_api/store.py` only, and only a missing `goal_writes.py`.
     Every other finding fails.
   - With `--before-t3`, the check exits 2 if `goal_writes.py` exists.
   - The self-test fails if `BEFORE_T3` is still in `ci.yml` while `goal_writes.py` exists.
   - A module that T3 names differently is then itself a finding, so the rename is noticed.
2. **Exit 2 alone is not enough,** because of the bare import shown above. Exact change:
   - Refuse a bare `import temporalio` (and `from temporalio import *`) in both members, so that every use names its
     submodule.
   - Count classes decorated with `defn` from `temporalio.workflow`. Each must be in a workflow module.
   - In workflow code, refuse the asyncio attributes `open_connection`, `open_unix_connection`, `start_server`,
     `start_unix_server`, `create_subprocess_exec`, `create_subprocess_shell` and `to_thread`, any `.run_in_executor`,
     `.create_connection` and `.create_server`, and `datetime.now`, `utcnow`, `today`, `date.today` and `time.time`.
   - The sandbox (rule 3) is a second line, not the only one.
3. **More in a real history must not become public.** Exact change, both in `check_history_files.py`, each with a
   self-test:
   - (a) Refuse a URL with `user:password@` in any value, raw or decoded: failure messages repeat connection errors.
   - (b) Refuse a non-empty `memo`, `searchAttributes` or `header` (SR-120: we set none; a header can carry context from
     outside).

   Recommended, not blocking: decoded payloads must be JSON that holds none of the free-text fields (`original_intent`,
   `goal_spec`, `payload`). Accepted residuals: event times, a home path under a name the pattern does not know (for
   example `/srv/<name>`), and synthetic IDs.
4. **Compose: nothing is published beyond loopback.** Sharing a volume and a port between `temporal` and `temporal-ui`
   does no harm: the second container cannot bind the port, so it does not start, and SQLite is never opened twice. The
   UI variant shows all local workflow data to a page that uses DNS rebinding (SR-118). That is opt-in, local only, and
   refused for the gate stack: accepted.
5. **`ci.yml`: accepted.** No change to `permissions`, no new `uses:`, no secret, job names unchanged (the required
   check "lint, typecheck, pin-check, CI rows" is untouched). `make temporal-check` runs on a throwaway project with a
   random port and removes it. The new step needs the full history, and this job already uses `fetch-depth: 0`.
6. **SQL whose verb is put together at run time: accepted as a limit,** if the static forms the check misses are added:
   - `<sqlalchemy module or alias>.insert`, `.update`, `.delete` and `.merge`;
   - `.insert()`, `.update()` and `.delete()` called without arguments;
   - any import of `sqlalchemy.orm` in non-test source of `apps/` and `packages/`;
   - `CALL` and `SELECT <function>(` of a function created by a migration.

   None of these forms is used today. What stays: SQL built at run time, and the database grants of the app role, which
   still allow such writes. Code review and catalog row S03-SEC-01 cover the rest.
7. **`REVENUEOS_TEMPORAL_ADDRESS`: confirmed**, on three conditions:
   - It is `host:port`, never a URL.
   - Every process that reads it refuses anything but `127.0.0.1:<port>` in `local` and `test` (OD-9; not `localhost`,
     which `/etc/hosts` can point elsewhere). `find_temporal` already checks this for `make worker`.
   - It is in each process's `check_environment` list.

**Commit:** not yet. Changes 1, 2, 3 (a) and (b), and 6 are needed first; each comes with self-tests. QA proposes the
floor after them. 1797 + 137 = 1934 holds only for the present file, and I approve the floor separately.

Next finding ID: SR-126.

## 8. T1, contract 0.5.0 (2026-12-26)

Reviewed: the uncommitted changes in `packages/contracts` (source, tests, schema export), `docs/contracts`,
`tests/contract`, the one line in `uv.lock` (0.4.0 -> 0.5.0), and the contract pins of api, workers, persistence and
orchestrator, which are all `==0.5.0`. Implementer: the contracts agent. I changed no code.

**What I ran:**

| Check | Result |
|---|---|
| `packages/contracts/tests` | `2072 passed` |
| `tests/contract` | `276 passed` (2072 + 276 = 2348, as reported) |
| `decide_goal_command("resume")` on a paused goal, for each stored interrupted status | `accepted` -> applied, to `accepted`; `planning` and `running` -> applied, to the same status; `awaiting_approval` and `blocked` -> refused, `interrupted_status_not_resumable`; none stored -> refused, `invalid_previous_state` with an alert. The target is the stored status: the request has no field for it |
| Workflow ID | Built `goal/<tenant>/<goal>` in lower case. Refused: upper case, a trailing newline, an extra part, a prefix, `Goal/`, one UUID only, braces, hex without dashes, a leading space, one dash missing. The error never repeats the value. Build, then parse, gives the same `GoalRef` |
| `GoalRef`, `GoalTransitionInput`, `SyntheticStepInput`, `Snapshot`, `GoalWorkflowState` | Closed (`extra=forbid`), frozen, and only UUIDs, states, bounded integers and a boolean. An extra field, a float and a boolean as a number are refused. No free text |
| `NOT_THIS_GOAL` | A constant error type, not a value of `SnapshotOutcome` |
| `goal.failed` and `goal.planning_started` | Refused with `actor_type` `human`, and refused without `causation_id`. **Accepted with any `actor_id`** |
| `goal.paused` and `goal.resumed` with `actor_type` `system` | **Accepted** |

**Findings, each a small change before the commit:**

1. **Every point asked is met:**
   - resume goes only to the stored interrupted status (D-55), and `awaiting_approval` stays refused;
   - both system events need `system` and a causation;
   - the workflow ID is built and parsed in one place and strictly;
   - there is no free text;
   - `NOT_THIS_GOAL` is an error type, not an outcome.
2. **Required: the system actor only for system events.** A person's event (`goal.created`, `.paused`, `.resumed`,
   `.cancelled`) with `actor_type` `system` must be refused. OD-5 says the system never pauses, resumes or cancels, and
   no code writes such an event today. In `EventEnvelopeV1`: `actor_type is SYSTEM` if and only if
   `event_type in SYSTEM_EVENT_TYPES`. Add a contract test per event type.
3. **Required: the actor of a system event is fixed.** For `SYSTEM_EVENT_TYPES`, `actor_id` must equal
   `GOAL_WORKFLOW_ACTOR_ID` (`goal-workflow`), as S03-SEC-20 expects. Add a contract test.
4. **Recommended, not blocking:** a resume to `accepted` carries only `reason_code` `operator_request`, not
   `review_completed`.
5. **`seconds_left` rounded up:** the contract states it but cannot enforce it, because the activity computes it.
   Row S03-SEC-17 now checks it at the boundary (test list v1.4).

**The S02 rows that D-55 changes:** re-issued in `S03_SECURITY_TEST_LIST.md` v1.4 §5.1, with the same IDs, so that QA can
change the tests in the T1 commit:

| Row | Tests |
|---|---|
| S02-SEC-30 | The table cell, and the counts 13 / 2 / 15 of 30 |
| S02-SEC-31 | `test_resume_after_pausing_an_accepted_goal` |
| S02-SEC-44 | `test_no_free_text_and_bounded_records` |
| S02-SEC-40 | NEG-36 and line 64 of `test_s02_error_precedence.py`: both move to a goal on which resume is still refused, so that they still test two checks at once |

The S02 list is not changed.

**Commit:** after changes 2 and 3, with their tests, and QA's changes to the four S02 rows, all in one commit. The floor
changes with it and needs my approval with a gate-s01 result.

Next finding ID: SR-126.

## 9. D-58 in the gate rule, and the monitor string in the DSN allow list (2026-12-26)

Reviewed by QA's request. I changed no code.

**Item 1, D-58: closed.** It is done as §5.5 asks.

- The four files match the coordinator's hashes: `tests/revenueos_gate.py` `293f0adb9c21`, `tests/gate_exclusions.toml`
  `0bf135fdf308`, `tests/ci/test_gate_exclusions.py` `45f3fb61de62`, `tests/README.md` `877d7c7c6ef6`.
- The diff moves everything together:
  - `EXPIRES_AT_STAGE = 4` and `LAST_STAGE = "S03"`;
  - the ruling check demands both D-52 in `S02-ratified.md` and D-58 in `S03-ratified.md`;
  - the toml `stage` is `S03`, and the four rulings cite D-58;
  - the messages and comments name S04.

  `EXPIRES_AT_G` (G5) is unchanged, and no frozen record is touched.
- What I ran:
  - `test_gate_exclusions.py` with `test_gate_report.py`: `207 passed`;
  - `context_problems` on the tree: no problem.
- Name probes: accepted `S03_GATE.md`, `s03_gate_abc/gate-s01.log`, `gate-s03.log`, `S003_GATE.md` and `gate-g4.log`;
  refused `S04_GATE.md`, `s4_gate.md`, `gate-s04.log`, `s04_gate_x`, `S10_GATE.md` and `G5_GATE.md`.
- A stray `S03_GATE.md` no longer turns the gate red. I want nothing more for that: no stage advances without the owner's
  signed gate record (AGENTS.md), and that record is checked and frozen only after the owner's signature, as for S02.

**The floor in between: not 1797.**
- The floor is the reviewed passed count, with no margin (S01 review §12.5(1), condition C1). With 1797, 19 testcases
  could disappear unnoticed.
- So item 1 goes in on its own only with `S01_MIN_PASSED` = 1797 + 19 = 1816, and `REAL_SHAPE` in `test_gate_report.py`
  with `test_gate_exclusions.py` at 134 (sum 1816).
- That is after a gate-s01 run on that tree shows `1816 passed, 3 excluded` and `check-gate-report [s01]: OK`. I approve
  1816 on that result.

**Item 2, the allow list: confirmed.** `tests/ci/test_ci_checks.py` adds exactly one line to `ROLE_DSN_NAMES`,
`"REVENUEOS_MONITOR_DATABASE_URL"`, ruled in `S03-ratified.md` §2 (D-53). `DSN_CONTEXT_OK` and the rest of the test are
unchanged, and `-k sec86d`: `2 passed`. It adds no testcase, so the floor does not change for it.

Next finding ID: SR-126.

## 10. T2: migration 0004, the monitor role, `goal_operations` and the operator step (2026-12-26)

Reviewed: the uncommitted `0004_s03_operations.py`, `env.py`, `role_catalog.py` and their tests,
`infra/local/s03-operator.sh`, `run-with-env.sh`, `.env.example` and the rotation files, `tests/ci/check_migrations.py`,
the new `adr-013-workflow-details-s03.md`, and the design changes. `goal_writes.py` is T3's and was not reviewed here.
Implementer: the persistence agent. I changed no code.

**My own probes.** I ran them on a throwaway stack of my own: the repository's compose file and gate override, the pinned
PostgreSQL image, project `s03rv-t2-…`, a random loopback port and random passwords. The steps were the two operator
steps, then a migration to `0004`, then step B, then the inspector. The stack was removed afterwards (`down` rc 0).

| What | Result |
|---|---|
| Role `revenueos_monitor` | LOGIN only; no superuser, `INHERIT`, `CREATEROLE`, `CREATEDB`, `REPLICATION` or `BYPASSRLS`; connection limit 2; no expiry; 0 memberships either way |
| Its grants | No table privilege. Exactly 18 column SELECTs, the same words as S03-ratified §2: `outbox_events` 7, `consumer_inbox` 3, `goals` 6, `tenants` 2 |
| Its policies | Per table one permissive `FOR SELECT TO revenueos_monitor USING (true)`, plus two restrictive policies (`FOR ALL USING (true) WITH CHECK (false)`, `FOR DELETE USING (false)`) |
| As the monitor | It sees the rows of both tenants. 42501 for: `original_intent`, `SELECT *`, `payload`, `event_type`, `row_version`, `legal_name`, `audit_log`, `goal_operations`, `domain_events`, `goal_requests`, `alembic_version`. UPDATE and DELETE give 25006 while read-only, and 42501 after `SET transaction_read_only = off`, as does TRUNCATE. CREATE TEMP, TABLE and FUNCTION, `SET ROLE revenueos_app` and `pg_read_file`: 42501. A third connection: refused. Database `postgres`: refused |
| **As the monitor: `lo_create(0)`** | **Allowed** after `SET transaction_read_only = off` (SR-126 below) |
| `goal_operations` | RLS enabled and forced. App role: SELECT and INSERT only. In its own tenant the insert is accepted. A row of another tenant: 42501. Its own tenant with another tenant's goal: 23503, the same as a goal that does not exist, so it reveals nothing. A bad key and a key with a trailing newline: 23514. No tenant set: 42501. UPDATE, DELETE and TRUNCATE: 42501. Tenant B sees 0 of A's rows |
| Database and schema rights | The monitor has CONNECT on `revenueos` and `revenueos_test` only, and USAGE on `public`. `PUBLIC` has no CONNECT or TEMP on those databases |

**Also run:**
- `tests/test_s03_monitor_db.py`: `50 passed in 92.44s`.
- `check_migrations.py`: `6 file(s) scanned, 0 finding(s)`.
- shellcheck 0.12.0 (`shellcheck-py` from PyPI, in my scratch venv): `s03-operator.sh` has 0 notes at any level;
  `run-with-env.sh` and `rotate-local-passwords.sh` have no warnings (`-S warning`).

**Answers:**

1. **The catalog matches S03-ratified §2 word for word.** That is the 18 columns, the attributes, the memberships and
   one SELECT policy per table. `NOINHERIT` is the absence of an attribute, not an extra one.
2. **The three deviations are accepted:**
   - The second restrictive policy for DELETE closes a real gap, because DELETE is checked against USING only.
   - The downgrade guard for `goal.resumed` to `accepted` stops an S02 program from meeting an event it does not know.
   - The fixed role settings are conveniences, as the design says. A session can change them, and the boundary stays the
     missing grants and the policies.
3. **`goal_operations`: accepted,** as in the table above.
4. **The operator step: the T7b instruction is not enough.** Anyone who runs the script by hand, or through
   `run-with-env.sh --stack local --dsns s03-operator`, creates the role on the owner's stack. That is before the owner's
   review, which S03 review §5.2 and the record's §2 require.
   - Exact change in `s03-operator.sh`: `before-migration` refuses (exit 2) if `COMPOSE_PROJECT_NAME` is
     `revenueos-local`, unless `REVENUEOS_S03_MONITOR_APPROVED=yes` is set. The owner sets that after the review.
   - No make target, script or test sets that variable. A test proves the refusal and that nothing changed.
   - Migration 0004 already fails closed on that stack without the role, so the owner's database stays at 0003.
5. **shellcheck: clean,** as above.

**SR-126 (low, new): every login role can write large objects.**
- The functions `lo_create`, `lo_creat` and `lo_from_bytea` are executable by `PUBLIC` by default. So the monitor, with
  read-only switched off, wrote a large object: about the "writes nothing" of S03-SEC-06 and D-53. The app, relay and
  purge roles can do the same; this goes back to S01.
- Large objects sit outside RLS and outside every grant of ours, and nothing of ours uses them.
- Exact change in `s03-operator.sh before-migration`: as the superuser, in both databases,
  `REVOKE EXECUTE ON FUNCTION lo_create(oid), lo_creat(integer), lo_from_bytea(oid, bytea) FROM PUBLIC`.
- `after-migration` and the role catalog check that `PUBLIC` holds none of the three.
- Row S03-SEC-06 is widened in the test list (v1.5).

**What must change in T2 itself:** item 4 and SR-126, each with its test. Nothing else. The commit goes together with the
stack scripts, as planned. Its floor is approved with the gate-s01 result.

**T1, changes 2 and 3 of §8: confirmed.**
- With `actor_type` `system`, `goal.created`, `.paused`, `.resumed` and `.cancelled` are refused; the examples as they
  are pass.
- `goal.failed` and `goal.planning_started` are refused with another `actor_id` or with `human`.
- Tests: `packages/contracts/tests` `2072 passed`, `tests/contract` `281 passed`.
- I accept that change 4 stays out, for the reason given: a payload rule alone would turn a valid request into a 500.

Next finding ID: SR-127.

## 11. T2, the two changes of §10: closed (2026-12-26)

**Item 4, the owner's stack: closed.**
- With a stub `docker` that only logs, `COMPOSE_PROJECT_NAME=revenueos-local` is refused with rc 2 before any docker call
  (0 calls). The message tells the owner the one command to run after the review.
- `REVENUEOS_S03_MONITOR_APPROVED=YES` (not `yes`) is refused too.
- The variable is named, outside `docs/`, only in `s03-operator.sh` and its test, and in a comment of `.env.example`. That
  comment says it is never set in that file; `run-with-env.sh` does not read it from an env file.
- The check of the container's label and of the `revenueos_local_pgdata` mount covers the same database under another
  project name. I tested that path only through the implementer's tests: I do not touch `revenueos-local-postgres-1` or
  its volume.

**SR-126: closed.**
- On a new throwaway stack of mine (`s03rv-t2-…`, removed, rc 0), after the operator step and a migration to `0004`,
  `lo_create`, `lo_creat` and `lo_from_bytea` give 42501 for the monitor (read-only switched off), app, relay, purge and
  owner roles.
- Their ACL holds only the bootstrap superuser.
- Accepted residual, as the implementer says: a recreated database needs the step again; after-migration and the
  workers' role check report it.

**Also run:**
- `tests/test_s03_monitor_db.py`: `80 passed in 97.11s`.
- shellcheck 0.12.0 on `s03-operator.sh`: rc 0.

T2 may be committed with the stack scripts, as planned. Its floor is approved with the gate-s01 result.

Next finding ID: SR-127.

## 12. QA's two questions on rows 05 … 07 (2026-12-26)

**1. Rows 05 … 07 in `tests/failure_injection` (gate-fi): agreed.**
- The reason holds: D-53 (S03-ratified §2) gives the monitor string to no process that holds another string, and the
  gate-s01 process holds the app string.
- The rows stay GATE only if `test_s03_schema.py` is in `FI_MODULE_CASES` with a pinned count, with zero skipped (§7
  rule of the list).
- **SR-127 (low; owner action).** `gate-fi` runs on every pull request (`on: pull_request`, no path filter). But
  `protect-main` does not require it. Read-only `gh api` shows two required checks only: the S01 gate G1-G3 and `lint,
  typecheck, pin-check, CI rows`. So a red G4 does not block a merge, and the list's GATE rule ("blocks merging") is not
  met for any gate-fi row. This was already true for S01 G4.
  - **Fix:** the owner adds `S01 gate G4 (failure injection 5/5 + Q-100 SRQ-3 on the throwaway stack)` as a required
    check in `protect-main`.
  - **Until then:** the S03 gate record must cite a green gate-fi run of the gated commit.
- List v1.6: the §4.2 target is now `tests/failure_injection/test_s03_schema.py`.

**2. Row 06, 25006 before 42501: agreed.**
- This matches my probe of §10: 25006 while the session is read-only, and 42501 after the default is switched off.
- The boundary is the grants; the read-only default is only an extra layer. So the row requires 42501 with the default
  off. With the default on, it accepts 25006 or 42501, and any other answer, or a success, fails.
- List v1.6: row 06 says so.

Next finding ID: SR-128.

## 13. T7b round 2 and the stack scripts (2026-12-26)

Reviewed: the uncommitted `tests/ci/check_one_writer.py`, `check_imports.py`, `check_history_files.py`,
`check_no_outbound.py`, `test_s03_source_checks.py` (sha256 `d527b9099265…`), `Makefile`, `ci.yml`,
`infra/local/s03-operator.sh`, `gate-a07.sh`, `gate-s01.sh`, `demo-s01.sh` and `demo-s02.sh` (sha256 `66ff97b4d2f7…`).
I changed no code.

**What I ran:**

| Check | Result |
|---|---|
| `test_s03_source_checks.py` | `360 passed in 33.43s` |
| The checks on the tree | `import-check: 121 file(s), 0 workflow module(s), 0 workflow class(es), 0 finding(s)`; `history-files: 0 file(s), 0 finding(s)`; `compose-ports: 6 configurations, 3 with a Temporal server, 0 finding(s)`; `no-outbound-adapters: 80 file(s) scanned, 0 finding(s)`; `one-writer: 71 file(s) scanned, 0 finding(s)` (scratch copy of `apps/` and `packages/`) |
| `check_one_writer.py --before-t3` with `goal_writes.py` present | rc 2, names `BEFORE_T3=1` |
| shellcheck 0.12.0 on the five scripts | `s03-operator.sh`, `gate-a07.sh`, `gate-s01.sh`: clean. `demo-s02.sh`: the same 11 notes as at HEAD. `demo-s01.sh`: 2 more SC2086 of the existing intended `$RUN` kind |

**The changes of §7:**
- **1 (`BEFORE_T3`): closed.** `ci.yml` runs `make scan-one-writer` in the strict form, because `goal_writes.py` exists.
- **2 (imports): closed.** Probes in a scratch orchestrator:
  - refused: bare `import temporalio`, `import temporalio.workflow as wf` with `socket`, `from temporalio.workflow import
    defn` with `socket`, `D.now()` through an alias, `datetime.datetime.now` without a call, `builtins`,
    `asyncio.subprocess`;
  - a module that uses `temporalio.workflow` but has no workflow class: rc 2.
  - Accepted, as before: `getattr` with a name built at run time, and loop methods that need a socket the module cannot
    import. The sandbox is the second line.
- **3 (a), (b) (histories): closed.** Probes:
  - refused: a `user:password@` URL, raw and inside a base64 JSON payload; a non-empty `memo`, `Header` (other case) and
    `searchAttributes`.
  - Recommended, not blocking: also refuse `password=` in the key-value form of a connection string. It passes today.
- **6 (one writer): closed, with SR-128 below.** Refused in my probes: a plain string `UPDATE goals`, and
  `expression.update(…)` through `sqlalchemy.sql`.
- **7 (`REVENUEOS_TEMPORAL_ADDRESS`): closed.**
  - `config.temporal_address` takes only `127.0.0.1:<1..65535>`, as a full match.
  - `check_environment` calls it for the process that needs it.
- **`check_no_outbound.py`: accepted.** Its targets are now every member's `src` (`apps/api`, `apps/workers`,
  `packages/contracts`, `packages/orchestrator`, `packages/persistence`); that is all five that exist.

**SR-128 (low; T7b, before the joint commit): three static forms that `check_one_writer.py` still lets through.**
- A bytes literal, `b"UPDATE goals …"` or `b"INSERT INTO domain_events …"`: 0 findings. psycopg runs bytes as SQL.
- The statement classes: `from sqlalchemy.sql.dml import Update` and then `Update(t)`: 0 findings. Only the lower-case
  builders are known.
- `SKIP` matches a directory called `tests` at any depth: `apps/api/src/revenueos_api/tests/w.py` with `UPDATE goals` is
  not scanned, though it is shipped code.

Exact change, each with a self-test:
- read bytes constants as text;
- treat `Insert`, `Update` and `Delete` imported from any `sqlalchemy` module like the builders;
- skip `tests` only as the member's own top folder (`apps/<m>/tests`, `packages/<m>/tests`).

**Where a target could create the monitor role on the owner's stack: I found no such path.**
- `CREATE ROLE revenueos_monitor` is written only in `s03-operator.sh`. The rotation self-test creates it in its own
  disposable `revenueos-rotatetest-st…` project with the gate override (tmpfs). The rotation tool only updates the role
  if it exists.
- `make migrate` and `make test` with `STACK=local` first run `monitor_role_there`. That is a read through the app
  string. Without the role it stops with rc 2, before any operator step, and names the command. `s03-operator` runs
  from make only with `STACK=gate`.
- `gate-a07.sh`, `gate-s01.sh` and `demo-s01.sh` use `run-with-env.sh --stack gate`, which always sets project
  `revenueos-gate` and the gate override. `demo-s02.sh`, `stack_testkit.py`, `s02_scratch.sh` and `fi_stack.sh` use
  their own projects with the gate or FI override.
- Even then, `s03-operator.sh before-migration` refuses without the owner's `=yes` in two cases (§11): the project
  `revenueos-local`, or a container that carries that label or mounts `revenueos_local_pgdata`. That covers the base
  compose file under any other project name.
- Recommended, not blocking: `after-migration` changes nothing. Running it on the local stack too, once the role
  exists, would give the owner the catalog comparison.

**`demo-s02.sh`, the Temporal port: accepted.** I put `stack_is_ours` against a stub `docker` (it only answers `ps`
and `inspect`):
- ours: two containers on the note's two ports; only the Temporal container left over.
- not ours: a note without the Temporal port while a second container exists; a Temporal port that differs; another
  working folder; two port bindings on one container; a container with no binding; `0.0.0.0`; a malformed fourth field;
  an empty project.
- `remove_stack` asks for both ports to be free afterwards.
- The gate override gives `temporal` tmpfs and no volume, and drops `temporal-ui`. A `down` by project name removes no
  volume.
- QA's cases for the second container are to cover the same list.

**Floor:**
- `tests/failure_injection/test_s03_schema.py` (36 cases) is not yet in `FI_MODULE_CASES`. Today gate-fi would refuse
  the module ("no other module is in the run").
- It must be added with 36, and `FI_MIN_PASSED` raised to 153 + 36 = 189 if nothing else changes. I approve both numbers
  with the gate-fi result of the joint tree, as I do the gate-s01 floor.

**Commit:** with SR-128, in the joint series.

Next finding ID: SR-129.

## 14. T3, the one writer and readiness (2026-12-26)

Reviewed: `packages/persistence/src/revenueos_persistence/goal_writes.py`, the diff of `apps/api/src/revenueos_api/store.py`,
`config.py` and `profile_safety.py`, `envelope_row` and `system_event_allowed_from` in
`packages/contracts/src/revenueos_contracts/events.py`, `apps/api/tests/test_readiness_db.py` and
`packages/persistence/tests/test_goal_writes_db.py`. Implementer: T3. I changed no code.

**What I ran,** on a throwaway stack of mine (`s03rv-t3-ff45ce0c`; both operator steps, migrated to `0004`, removed
with rc 0):

| Check | Result |
|---|---|
| `packages/persistence/tests/test_goal_writes_db.py` | `16 passed in 5.62s` |
| `apps/api/tests/test_readiness_db.py` + `test_commands_db.py` | `114 passed in 67.99s` |
| `system_event_allowed_from` | `goal.planning_started`: `accepted` only. `goal.failed`: `accepted`, `planning`, `paused` (D-56). `goal.paused`, `goal.cancelled` and an unknown type: `ValueError` |

**Findings: none. Accepted:**
- **`change_status`** sets exactly the five columns of the app's column grant. It changes nothing on a wrong status or
  version, or a goal of another tenant (RLS), and returns `False`, never a retry.
- **`write_event`** refuses a row with other columns before any write, and writes the ledger and the outbox from the
  same values.
- **The decision stays with the caller,** from `GOAL_TRANSITIONS`. `system_event_allowed_from` reads the `from_status`
  Literal of the payload model, so a changed annotation gives `False`: it fails closed.
- **Readiness** reads `alembic_version` (the app's existing SELECT) and accepts only `0004`.
  - Older, newer, similar, blank, none, two rows, or no right to read: 503 `dependency_unavailable` with `retry-after`.
  - Neither a revision nor the word schema is in the body; the reason goes to the log only.
- **The API refuses the monitor string** by presence, in every profile, next to the relay and purge strings (D-53 §2).
- **`envelope_row`** has moved to contracts, and the API's copy is gone.

**QA's question, 13 → 26 policies in `test_catalog_visibility_is_what_was_recorded`: accepted.**
- PostgreSQL lets every role read `pg_policies`, `pg_class`, `pg_attribute` and the ACL lists. What is new is a
  description of the schema, and it is the same for app, relay and purge. It holds no row of data, and `pg_stats` is
  still 0 rows.
- The 13 new names are the ones my §10 catalog probe saw, and S03-SEC-01 pins them. This stays the residual recorded
  for S02-SEC-07 (SR-82).

**Not shown by me:**
- The S02 command and transition rows (`tests/security/test_s02_transitions.py`, `test_s02_app_role.py`) need the gate
  harness (API, tokens, tenants). I did not run them, and I do not touch the shared gate stack. My condition stays: they
  are green in the joint gate-s01 run.
- QA's one failure in its own stack (probe role names) must pass there too.

**The commit plan** (T1, T2, T3, T5, T7b, D-58 and QA's rows, as one series after gate-s01, gate-a07 and gate-fi on the
joint tree): **no objection.** On three conditions:
- every commit of the series is in the one PR that those runs gate;
- SR-128 and the `FI_MODULE_CASES` entry are in it;
- the floors are the counts of that run, which I approve then.

Next finding ID: SR-129.

## 15. SR-128 and T5, the relay with Temporal (2026-12-26)

Reviewed:
- `tests/ci/check_one_writer.py` (sha256 `84e6c6e1630f…`) and `test_s03_source_checks.py` (`2a442ebf898e…`);
- in `apps/workers/src/revenueos_workers`: `consumer.py`, `dispatcher.py`, `relay.py`, `queue.py`, `config.py`,
  `safety.py`, `cli.py`, `jsonlog.py` and `temporal_client.py`, with their tests;
- `packages/orchestrator/src/revenueos_orchestrator/failures.py` (T4), which `temporal_client.py` uses.

I changed no code.

**What I ran:**

| Check | Result |
|---|---|
| `test_s03_source_checks.py` | `398 passed in 22.17s` |
| `check_one_writer.py` on a scratch copy of `apps/` and `packages/` | `78 file(s) scanned, 0 finding(s)` |
| The whole `apps/workers` suite, on my own stack (the kit's stack renamed `s03rv-t5-…` by a scratch pytest plugin; removed by the fixture, no `s03rv` container left) | `306 passed in 430.95s`. This is more than T5's 221: the T6 tests are in the same folder |
| `check_environment(…, RELAY)` | `REVENUEOS_FAULT_INJECT` with `local` refused (`fault_inject`). Refused with `test`: a purge point, and an event ID without a point. Each `TEST_*` variable refused outside `test`. Refused: an unset profile, `staging`, `Test`, a monitor string. `localhost:7233` and `http://127.0.0.1:7233` refused |

**SR-128: closed.** Refused in my probes:
- bytes, also joined as `b"UPDATE " b"goals"` or inside `bytearray(…)`, and `b"… %s" % t`;
- `Update(…)`, `Merge` and `I = Insert` from `sqlalchemy.sql.dml` or `sqlalchemy`; `d.Delete(…)` through a module alias;
- `src/…/tests/w.py` and `packages/orchestrator/src/…/tests/w.py`.

`apps/api/tests/` and `packages/orchestrator/tests/` are still skipped, as they should be.

**The eight points:**

1. **SR-116 and SR-124: met.**
   - A refusal (`Refused`) is never quarantined. `_REFUSE_SQL` sets `attempts = LEAST(attempts, 4)`, and the wait is 1, 2,
     4 s and then 300 s (`refusal_wait`; 300 s is the S02 policy bound).
   - Other events of the batch go on. A retry is claimed alone. Only the later events of the same goal wait, for the
     order.
   - `MIN_MAX_ATTEMPTS = 8` is enforced at the start. Four claims that never end after a refusal still reach 8, and the
     sweep quarantines them.
   - The suite covers all of this: the real signal limit (N3-24), 20 refusals and then four kills (N3-26), and refusals
     and kills in turn (S03-SEC-65 (c)).
   - Residual, accepted for local S03: a 4 s timeout counts as "away" for every tenant (UNAVAILABLE group, §1.12 (a)).
     A local Temporal that is slow for one workflow only would pause all of them for 1 … 60 s. Nothing is lost or
     counted.
2. **UNKNOWN with "transport error": acceptable, and it fails safe.**
   - If the SDK changes its text, a dropped connection becomes a per-event refusal. That costs at most one attempt per
     claim, with no quarantine and a 300 s cap, and the next claim pauses the batch normally once UNAVAILABLE comes.
   - The wrong way round, an "away" that is really a refusal, would hold every tenant. So matching the exact text, and
     nothing wider, is the right choice.
   - The text is pinned against the real SDK: the `drop` case of `test_sec33_an_outage_gives_the_whole_batch_back` makes
     the real relay and SDK see a cut connection, and expects `released`. An SDK upgrade that changes the text turns it
     red (and it goes through the 7-day rule and review).
   - A server could send UNKNOWN "transport error" itself. It is the trusted local server. Accepted.
3. **SR-121 and SR-84: met.**
   - `_PREDECESSOR_SQL` joins `domain_events` with `consumer_inbox` and `consumer = ANY([workflow_starter,
     delivery_probe])`, with no reference to the outbox.
   - `check_consumers` accepts exactly `["workflow_starter"]`. N3-16 shows rc 3 for a second, the retired and an unknown
     consumer.
4. **SR-103: closed for Temporal; for the database it needs a test, not a change.**
   - `run_forever` pauses 1, 2, 4 … 60 s after each try without a delivery, for both services. `test_w9` shows it for
     Temporal.
   - A database lost during delivery still costs each event of the claimed batch (at most 5) one attempt, because the
     give-back itself needs the database. That is the S02 behaviour, bounded at one attempt per outage per claimed
     event. Eight such outages, each hitting the same event while it is claimed, are needed for a quarantine.
   - Accepted as a residual. Row 32 said "`attempts` unchanged" for the database too, which is not what the code does.
     **List v1.7** splits the database case: before a claim, no attempt is lost; during a delivery, at most one per
     claimed event per outage; no quarantine either way.
   - **QA's test for the database case is needed before the S03 gate** (row 32 is EXIT). It need not hold up the joint
     run.
5. **SR-83: nothing new beyond the accepted widening (S03-SEC-58).**
   - The relay holds the relay string, the app string and a Temporal client without a credential. With that client it
     could start any workflow in `default`; that is deferred row S03-SEC-59.
   - Logs carry fixed codes (`temporal_<status>`, `temporal_timeout`, `temporal_not_connected`) and type names, never
     the RPC message.
   - `jsonlog` withholds the text of every library logger, and the Temporal core logger is off.
   - The start check adds the address format, and the role and catalog checks are unchanged. The relay connects to
     Temporal at the first event, so a Temporal that is away does not stop the start.
6. **The `test_n63` allow list: accepted.**
   - `temporalio` and `asyncio` appear only in `consumer.py`, `temporal_client.py` (plus `revenueos_orchestrator` for
     `DATA_CONVERTER`) and the T6 modules. `contextlib` is standard library without I/O.
   - No `socket`, `http`, `urllib` or `ssl` anywhere. The CI rule is still `check_no_outbound.py` over all five members.
7. **`--once` and the fault points: met.** `--once` exits 8 when Temporal is away (`test_once_says_that_temporal_is_away`,
   in the run above). Fault points are refused outside `test`, see the table.
8. **Row 38: no permanent test needed.**
   - The lasting rule is the current relay's start check (`role_differences` against `role_catalog.py`), which its own
     tests keep.
   - An old relay against a new schema is a one-time fact. The probe, with its command and output, goes into the S03
     evidence log. List v1.7 says so.

**`failures.py`: accepted.**
- `FixedFailureConverter` clears `cause`, `stack_trace`, `encoded_attributes` and application `details`. Every message
  outside the three fixed codes becomes `error_text_removed`, so it fails closed.
- The interceptor raises a fresh `ApplicationError` outside the handler (`from None`), with a fixed code and a type name.
- Recommended, not blocking: also clear `canceled_failure_info.details` and `timeout_failure_info.last_heartbeat_details`.
  Our code sets neither today, and the history-file check would catch text in them.

**Verdict:**
- The joint gate run may start.
- Before the commit: nothing more in T5, T4 or T7b. QA's database case of row 32 is due before the S03 gate.

Next finding ID: SR-129.

## 16. T6, the monitor and the two workers; runbook questions (2026-12-26)

Reviewed, in `apps/workers/src/revenueos_workers`: `monitor.py` (sha256 `c70e1d738ea1…`), `workflow_worker.py`
(`f270a5f16a6f…`), `activity_worker.py` (`753a4e242abb…`) and `temporal_client.py` (`e8f0fee03124…`), with their tests.
I changed no code.

**What I ran:**
- The whole `apps/workers` suite on my own stack, as in §15: `306 passed in 430.95s`. It holds the T6 tests.
- The describe response of the pinned SDK carries `pending_workflow_task` with `state`, `scheduled_time`,
  `original_scheduled_time`, `started_time` and `attempt`. This is used by SR-129 below.

**The five T6 points:**

1. **The window between `_still_startable` and the start: harmless for S03; residual, accepted.**
   - At that read, every event of the goal is published and none is quarantined. A quarantine in the window needs a new
     event, written and rejected at its first claim, within milliseconds. Rejection means an invalid event, a missing
     goal or a missing predecessor, which is itself a fault.
   - If it happens anyway: the workflow moves the goal to `planning` and its synthetic steps run, with no external
     effect in S03. Its new events wait behind the quarantined one, and the next round reports that event.
   - Before S04, an activity that starts real work must check this itself. New deferred row S03-SEC-68.
2. **Exit codes 0, 4 and 1, with 1 winning over findings: accepted.** `check()` returns 1 whenever a part could not
   be checked, after reporting what it did find. List v1.8 corrects row 39 (4, not 3; 3 is a refusal to start).
3. **A workflow that stands still: one more finding is needed (SR-129).** Together with runbook point 1:
   - `accepted_too_long` (1 h) catches a goal whose workflow never ran its first activity. Examples: no worker, a start
     with a delay, a bad version before `start_planning`.
   - Nothing catches a goal already in `planning` whose workflow task keeps failing (a wrong code version, design §10
     item 5: status `RUNNING`), or whose worker is gone. In S03 such a goal looks the same as a healthy one until its
     deadline (+15 min), which can be far away. The monitor then answers 0, which is a "clean" that is not true.
4. **Foreign IDs: accepted.**
   - An ID that does not parse is logged only as `_NOT_PLAIN.sub("?", id)[:120]`. A parsed ID is logged as tenant and
     goal UUIDs.
   - No path logs the raw ID or any Temporal text: only codes and type names, through the `jsonlog` allow list.
5. **The activity worker: accepted.**
   - It holds the app string only, with an engine of `pool_size = 5` and `max_overflow = 0`.
   - At most 5 activities run at once, on a thread pool of 5. There are four activity functions (`read_goal`,
     `start_planning`, `synthetic_step`, `fail_goal`).
   - It has `FixedErrorInterceptor` and the client's `DATA_CONVERTER`. It checks its role at the start.
   - On a stop it waits 8 s, which is longer than the 5 s transaction limit, so work is cut off only after its
     transaction has ended.
   - The workflow worker holds no string, and has the default sandbox and the same converter.

**SR-129 (low; T6, before the S03 gate, not before the joint run): `workflow_task_failing` and `workflow_not_running`.**
The smallest rule. It needs no database right and reads `describe` only:
- For each open `GoalWorkflow` on `goal_control` whose goal is not terminal, describe it once per round.
- `workflow_task_failing`: `pending_workflow_task.attempt >= 3`.
- `workflow_not_running`: `pending_workflow_task.state` is SCHEDULED, and `scheduled_time` (or `original_scheduled_time`)
  is older than the missing-workflow limit (300 s).
- Each is a finding (exit 4) with tenant and goal ID only. A describe that fails is "could not check" (1), as today.
- A count of synthetic steps is not needed: it would need `goal_operations`, and the two rules cover both causes.
- Row S03-SEC-67 (v1.8) is its test.

**The runbook points:**

1. Answered by SR-129.
2. **OD-12, no patch branch and no history file is removed in S03: no objection.** It is the restrictive reading. All
   histories keep replaying, and the only cost is old branches in the code. The question goes to S10.
3. **`TemporalChangeVersion`: agreed, if the rule stays exact.**
   - Only that one key may be non-empty in `searchAttributes` and in the upsert events.
   - Its values must be a list of names, each matching `^[a-z][a-z0-9_]{0,63}$`. If the SDK adds a version suffix,
     pin that form exactly.
   - Each name must appear as a literal in a `workflow.patched("…")` of the workflow code.
   - `memo` and `header` stay empty. A self-test for each refusal.
4. **The `.env` copy: the note is enough for that copy,** because it was unread, never left the sandbox and was
   deleted. Two more things:
   - Copy the tree with an explicit include list (`tar … apps packages`), never with excludes. My copies in §13 to §15
     took only `apps/` and `packages/`.
   - I listed the files named `.env` under `/tmp/claude-0` by name and compared them with `.env.example` only (none of
     them was printed or read). Four equal their example. Two differ, mode 644, from 2026-12-25 and not written in this
     review: `scratchpad/ownertest/revenue-os-demo/infra/local/.env` and `scratchpad/pulltest/infra/local/.env`. The
     coordinator, who alone may touch `infra/local/.env`, should check whether either holds the sandbox's real values,
     and delete them if they are not needed.

**Verdict for T6:**
- T6 may go into the joint run as it is.
- Before the S03 gate: SR-129 with row 67.

Next finding ID: SR-130.

## 17. QA's S02 rows under S03, and the floors (2026-12-26)

Reviewed: the uncommitted diffs of `tests/security`, `tests/failure_injection`, `tests/acceptance` and `tests/fixtures`
(24 files, +419 / −237). I read every removed `assert` and `expect` line. I changed no code and ran no gate.

**1. Is every S02 guarantee still proven? Yes, each in its S03 form.**
- **S02-SEC-49, dedupe under concurrency.** The S02 effect was a database row. Now it is the Temporal call, outside the
  transaction, so all 8 copies make it.
  - What must stay single does stay single, and the test asserts all of it: exactly 1 inbox row, 1 workflow run whose
    set of told versions is `{1}`, and 7 "already processed".
  - All copies meet at a barrier after the call, so each has seen "not processed".
  - If the first copy fails after its call, exactly one other gets the receipt.
  - Without the inbox key: 8 receipts but still 1 run. The run's uniqueness is now Temporal's workflow-ID rule, which is
    shown here.
  - That a repeated signal repeats no effect on the goal is S03-SEC-53 ("every key one row, every transition one
    event"). Accepted.
- **The limit rows at 8 instead of 3: accepted.** The start check refuses fewer than 8 (`MIN_MAX_ATTEMPTS`, SR-116).
  The S02 property is unchanged: quarantine by the sweep at the limit, the later version held, other tenants delivered,
  and nobody releases it (D-49). The poison case now counts to 8.
- **The egress row (S02-SEC-55): accepted.** The relay may connect only to the PostgreSQL port and its own Temporal
  port, the purge only to PostgreSQL, both over loopback. Each allowed connection must be seen, so the sampler is not
  blind. No listener, no UDP, and the proxy sink counts 0.
- **The other removed asserts are replaced, not dropped.**
  - Grants are checked at `0003` against `S02_GRANTS`, and at head with `pinned_problems`.
  - The downgrade guard is still asserted by its message, now from `HEAD`, with nothing left behind.
  - The runtime roles now include `MONITOR`.
  - The policy count is now 26 (§14).
  - The S02 transition and audit counts follow D-55, as re-issued in list §5.1.
  - The new crash point `relay_kill_after_signal` expects "Temporal knows, nothing in the database".
  - `delivered_exactly_once` now also requires one run per goal, told every version. `told=False` is used only where a
    test acknowledges by hand.
- No row was removed.

**2. Floors: I approve them from the joint run, not before.**
- gate-s01: 1797 + 398 + 12 + 2 + 19 + 12 + 6 + 2 + 1 = **2249**, in 56 modules, before the `TemporalChangeVersion`
  cases.
- gate-fi: 153 + 36 + 1 = **190**, in 9 modules. Here `test_s03_schema.py` has 36, and `test_s02_relay_crash.py` goes
  from 16 to 17.
- Condition: the joint run's own output shows these counts, with 0 skipped and only the 3 reviewed exclusions.
  `S01_MIN_PASSED`, `FI_MIN_PASSED` and `FI_MODULE_CASES` then hold exactly those counts, with no margin, and the final
  gate-s01 count includes the `TemporalChangeVersion` cases.

**3. The two `.env` files of §16: closed.** QA says they were its own S01 demo rehearsals, held random test values not
shared with the workspace's file, and are deleted.

Next finding ID: SR-130.

## 18. The failing `lease-20ms` case, and lost leases in the product (2026-12-26)

Read:
- `tests/failure_injection/test_s02_relay_crash.py::test_four_relays_during_writes` as it is in the tree;
- QA's draft, `/tmp/claude-0/s/832309527989/scratchpad/qa/relay_crash_draft.py`, lines 219 … 264;
- `queue.py` (claim, `_on_my_claim`, sweep) as in §15.

I ran neither version.

**1. QA's `lost-leases` case: accepted. It proves at least what N-32 proved, and more.**
- **What N-32 proved:** four relays at once, while writes go on, give one effect per event, in version order, with no
  more deliveries than attempts and nothing quarantined. The 20 ms variant added takeovers in the middle of a delivery.
  It got them from timing, so on a busy machine it also produced quarantines that are correct product behaviour (below),
  and that is why it failed.
- **The draft keeps all of that:**
  - `normal-lease` is unchanged in what it does.
  - `lost-leases` ends every live lease in its own database, up to 40 times, while the four relays work. These are the
    takeovers mid-delivery, at random points, but no longer dependent on the machine's speed: each end costs an event at
    most one attempt, and the limit is 50.
  - One effect per event and the order are still asserted (`delivered_exactly_once`, now also one run per goal told
    every version), and so is "nothing quarantined".
- **It adds exact accounting where N-32 had "at most":**
  - `acknowledged` = the number of events, and `lease_lost` = the number of leases ended;
  - one recorded end per attempt (`sum(outcomes) == sum(attempts)`);
  - `max(attempts) <= 1 + ended`;
  - at least 20 lost leases, so the case is not empty;
  - and it stops at the first quarantine, so it cannot hide behind waiting.
- What it no longer covers: a lease that runs out by the clock alone. The condition is the same (`claimed_until <=
  now()` for the next claim, `claimed_until > now()` for the holder's last update), so nothing is lost.
- The ID changes from `lease-20ms` to `lost-leases`, and the module count stays 17 (gate-fi 190). QA may put it in the
  tree.

**2. The product with real settings: I agree there is no fault, and no change in S03. Note it in the design.**
- **The limits.** The lease is 60 s. The start check requires lease ≥ batch × timeout + 10 s (5 × 10 + 10). Leases
  shorter than that exist only under `REVENUEOS_RELAY_TEST_LEASE_MS`, which is refused outside `test` (§15).
- **One stall costs one attempt.** A relay that stops or sleeps for minutes loses its lease. Another relay takes the
  event over, and finishes it within its own lease. The sleeper's last update then finds `lease_lost` and changes
  nothing.
- **When a quarantine happens.** It needs 8 stalls of more than 60 s, each one while that one event is claimed. A
  machine that sleeps stalls every relay at once, so after it wakes, one new claim delivers the event.
- **Counting is right.** From the database, a lost lease cannot be told apart from a relay killed by a poison event:
  both are a claim without a recorded end. Not counting it would remove the crash protection of SR-116 and S02-SEC-49.
- **A backoff would not help.** Attempts are spent at the claim, and the ended lease already is a 60 s wait.
- **The consequence is the real cost.** Under D-49 and D-59 such a quarantine is never released: the goal can only be
  paused or cancelled, and the alert says `event_quarantined` with `attempts_exhausted`.
- **The design note should say:**
  - "A lost lease counts as an attempt, as a crash does; 8 stalls longer than the lease, each while one event is
    claimed, quarantine it for good (D-49, D-59). Accepted for local S03."
  - "To be looked at again with SR-102 and SR-103 before the pilot profile, for example a quarantine reason that tells
    lost leases apart from failures."
- **No new finding.** This is the residual of §15 point 4 (one attempt per outage per claimed event), with a stall in
  place of a lost database.

Next finding ID: SR-130.

## 19. SR-129 in the monitor, the patch rule, demo-s03, the monitor runbook, and the lost-leases change (2026-12-26)

Reviewed: `monitor.py` d59f174e6465, `test_monitor_db.py` 135a18bad2c6, `check_history_files.py` 61d9d3ad8c67,
`test_s03_source_checks.py` c6cd07149f20, `infra/local/demo-s03.sh` 634559268228 with its Makefile target,
`docs/runbooks/MONITOR_FINDINGS.md` 8f8c3e3c1b13, and the `lost-leases` case in `tests/failure_injection/test_s02_relay_crash.py`.

**1. Monitor: SR-129 is met.**
- `_look` reports `workflow_task_failing` at `pending_workflow_task.attempt >= 3`. It reports `workflow_not_running`
  when the task is SCHEDULED and older than `missing_workflow` (300 s). This is the §16 rule. `elif` gives one finding.
- It is called only for listed workflows of open goals, with `_problem` None, and inside `_each`. A failed describe
  is `check_failed`, not a clean round (the PERMISSION_DENIED and UNAVAILABLE cases).
- The goal ID in event findings comes from `outbox_events.aggregate_id`. It is read in the same REPEATABLE READ, READ
  ONLY snapshot as `held_events`. That column is in ratified `MONITOR_OUTBOX` (D-53), so **no new right**. Temporal is
  read with describe only.
- **The surviving mutant.** I did not see the author's list of four. There are two candidates that no test can kill,
  and both claims hold:
  - Dropping the `HasField("pending_workflow_task")` guard is equivalent. Probe: an absent field reads as attempt 0,
    state UNSPECIFIED, time 1970-01-01, and neither condition is true.
  - Changing `>` to `>=` at 300 s differs only at exactly 300.000 s. It does no harm.
  - Every other single change in `_look` is killed by the six limit cases plus the two e2e cases:
    - `>= 3` → `> 3`;
    - dropping the state test;
    - `elif` → `if`;
    - reporting for an ended goal.
- No finding.

**2. Patch rule: it is my §16 rule, exactly.**
- `searchAttributes` may hold only `{"indexedFields": {"TemporalChangeVersion": …}}` at any depth, which includes
  upsert events. Nothing else may be beside it.
- The metadata must be exactly KeywordList with json/plain.
- The value must be a non-empty JSON list of names. Each name must match `^[a-z][a-z0-9_]{0,63}$` and appear as a
  literal `workflow.patched("…")` in the source (AST; comments and other objects do not count).
- Memo and header stay empty.
- Run by me: 439 passed in 42.92 s. `check_history_files.py` on the tree: 8 files, 0 findings.
- **S10 note accepted.** After `deprecate_patch` the name is gone from the code, so old histories fail this check. At
  S10 they must be re-recorded, or the names moved to a reviewed list. Loosening the rule is not an option.

**3. demo-s03: accepted. I reviewed it and did not run it.**
- I did not run it because its project name `revenueos-demo-s03` is fixed, and I may start only `s03rv` containers.
  The 24 `demo_s03` cases run in the joint gate-s01.
- **The guard is the demo-s02 frame (§13), unchanged.** The diff against demo-s02 shows only these changes:
  - names;
  - the monitor string;
  - the three program names;
  - `setpriv --pdeathsig KILL`;
  - the `migration` string for step 5.
  `stack_is_ours`, the reserved ports, the flock and the outer, body and guard processes are the same.
  `s03-operator.sh` refuses `revenueos-local` and the `revenueos_local_pgdata` mount.
- **Output.**
  - A failed setup step prints its last 20 setup.log lines with `://user:pw@` replaced by `(login)`.
  - Program logs go only to `build/demo-s03/*.log`. The Python part prints counts, statuses and exception type names
    only.
  - The audit tail prints role names, as in S02.
  - I found no path that prints a password or a connection string.
- **Clean-up.**
  - It always runs.
  - `stack.env` (mode 600) is deleted.
  - Old logs and env files are removed at the start.
  - The four programs end with their parent (pdeathsig) and are stopped in a `finally`.
- **The deadline change touches only its own database.**
  - The owner string is built from this run's `$pg_port` and this run's generated owner password. It cannot log in
    anywhere else.
  - It is given only to the Python part, never to the four programs: `environment()` passes `MIGRATION_DB_ROLE`, a
    role name, not the URL.
  - It changes one row, `WHERE id = goal 5`, inside `tenant_transaction(TENANT)`, with `rowcount == 1` checked.
- Nit: the header's line 3 says "Same frame as demo-s03.sh". It should say demo-s02.sh.

**4. Runbook: accepted, with one change (SR-130, §20).**
- The exit codes, the finding IDs and D-59 ("nobody may release") are consistent with the code.
- The monitor string is the only one `monitor_once` gets.
- **Change.** `workflow_task_failing` says "Do not terminate it". That is right for a code change, and wrong for a
  workflow started from outside with an input that cannot be decoded (§20 point 6). Add: "If no worker code was
  changed: terminate it (`--reason workflow_task_failing`). The monitor starts the right one. If it comes back, a
  foreign program starts it: as `foreign_workflow`."
- Wording: the history shows only the error type, not the reason text (`failures.py`). "say why the task failed"
  should say "name the type of error".

**5. `lost-leases`, the in-tree version: accepted.**
- All thefts now run in one session: a DO loop with COMMIT per round, at most 40 rounds or 60 s.
- A lease now ends one minute in the past, not at `now()`. This makes the accounting exact. An acknowledgement that
  started before the theft re-checks `claimed_until > now()` against its own earlier start. With `now()`, it could
  still succeed after the theft. With a minute in the past, it cannot.
- The assertions and limits are unchanged from §18: ≤ 40 rounds against limit 50, ≥ 20 leases, and exact counts.
- "6 of 6, 54–60 lost, at most 3 attempts" is the author's report. I approve gate-fi 190 only from the joint run.

No new finding in §19.

## 20. T4, the goal workflow and its activities (2026-12-26)

Reviewed: `packages/orchestrator`:
- `goal_workflow.py`, `activities.py`, `failures.py`, `timers.py`;
- the tests, `record_histories.py`, `history_rules.py`;
- `histories/0.5.0` (8 files).

**Run by me** on my own throwaway stack (project `s03rv-t4-…`, own volume; nothing left after it):
- the whole package suite: **125 passed in 300.23 s**;
- a probe of outside inputs (scratch `s03review/t4/probe.py`).

**1. Other outside inputs that could stop a workflow for good.** The only dangerous kind is one that keeps the
workflow **open** and stuck. A closed or terminated workflow is restarted by the monitor.

| Input | Result (probe or test) |
|---|---|
| Unknown signal name, also with an undecodable payload | Buffered or dropped by the SDK; the workflow went on (probe, test) |
| `goal_changed` with any arguments, or with an undecodable payload | Accepted, or dropped by the SDK (test) |
| Query with extra arguments | Answered, read-only (probe) |
| Unknown query | `WorkflowQueryFailedError`; only the query fails (probe) |
| Update | Refused, because there is no handler; nothing in history (probe; `test_one_signal_one_query_and_no_update`) |
| Many signals | One read per second, then continue-as-new (test) |
| Reset, cancel, terminate | Repeat nothing; the monitor restarts (tests) |
| **Start input that cannot be decoded** (wrong shape, unknown encoding, no argument, two arguments) | **Open and stuck.** RUNNING, the workflow task fails, attempt 3 after 12 s, no row in `goal_operations` (probe) |

- The last row is point 6.
- The bound on continue-as-new: a new run reads at once (`_read_at = now − gap`). That is at most one extra read per
  continue-as-new, which comes after more than 50 events.

**2. Yes. The interceptor keeps `non_retryable` of our own `ApplicationError`.**
- `_fixed` copies it.
- The unit case `ApplicationError(…, non_retryable=True)` gives `activity_failed` and final. `not_this_goal` stays
  final, and a plain error stays retryable.
- The converter forces `non_retryable` only for the SDK's decoding error.
- Clearing `canceled_failure_info.details` and `timeout_failure_info.last_heartbeat_details` is what §15 recommended.
  Accepted.

**3. Accepted.** The allowed states are read from the event payloads:
- planning_started from `accepted` only;
- failed from `accepted`, `planning`, `paused` (D-56; my probe in §14).

The workflow only watches a later-stage state, and `fail_goal` checks again under the lock on database time. This is
the restrictive default.

**4. Accepted.**
- The 1 s gap comes before every read, also after parking.
- Continue-as-new may add one read (point 1).

**5. Accepted.**
- An empty `trace_id` for system events is allowed by the contract (`trace_id: OpaqueId | None`).
- The audit chain is kept: `correlation_id` and `causation_id` come from the event of the row version that was read,
  under the lock.
- Note it in the design, as proposed.

**6. Point 6 is covered by `workflow_task_failing`, as an alert, but it needs a test and a runbook line: SR-130.**

**SR-130 (low; T6, the runbook and QA; before the S03 gate, not before the first commit): a `GoalWorkflow` started
from outside with an input that cannot be decoded.**
- **Cause.** Temporal has no login. Anybody who reaches it can start `GoalWorkflow` on `goal_control` under a real
  goal's ID with a bad input. The type and the queue are right, so it is not `foreign_workflow`. The SDK fails the
  workflow task ("Failed decoding arguments" is a RuntimeError, not a workflow failure), so the run stays open and
  the monitor does not start the right one. The goal stands still.
- **Why it is low.** There is no effect: no activity runs, and PostgreSQL is untouched (probe). On a local stack the
  same caller could also terminate or cancel the workflow. The SR-129 rule already reports it once attempt ≥ 3 (probe:
  attempt 3 after 12 s).
- **Required:**
  - (a) A monitor test: a real worker and this forged start give `workflow_task_failing` with tenant and goal ID, and
    no operation. This is test list row 67 case (d), v1.9.
  - (b) The runbook line of §19 point 4: terminate when no code was changed.
- **Not required:** a failing start handler that ends the run. A workflow that fails on a bad input would be
  restarted by the monitor, but the same text would also end real runs after a bad deploy. That is the case
  `workflow_task_failing` exists for.

**7. The histories hold nothing that must not be public.**
- I checked all 8 files.
- Identities are only `revenueos-workflow-worker`, `revenueos-activity-worker` and `revenueos-relay`.
- Sticky queues are `revenueos-workflow-worker-<32 hex>`, which is random.
- `buildId` is the SDK's code hash.
- I found:
  - no host name (the recording machine's name included);
  - no `@`;
  - no path;
  - no IP address;
  - no stack trace.
- Failure texts are only `activity_failed`.
- The decoded payloads are numbers, `GoalRef`/`Snapshot` fields and synthetic UUIDs.
- The checker agrees: 0 findings. `record_histories.py` opens with `"x"`, so it never overwrites.

**Verdict on the first S03 commit: yes, after a green joint run. Nothing in T4 must change first.**
- **The joint run must show:**
  - gate-s01 at least 2314 passed in 57 modules (1797 + 477 + 40: the sums check);
  - gate-fi at least 190 in 9 modules;
  - green S02 command and transition rows;
  - the frozen-records and question-ids guards with 0 findings.
- **I approve the floors from that output only.**
- **Due before the S03 gate, not before the commit:**
  - SR-129 is met (§19);
  - SR-130 (a) and (b);
  - the runbook wording and the demo-s03 header nit (§19).

Next finding ID: SR-131.

## 21. Addendum to §19 point 3: the new hashes of demo-s03 and demo-s02 (2026-12-26)

- **New hashes.** `infra/local/demo-s03.sh` is now f36aaf4fe932 (§19 names 634559268228), and `demo-s02.sh` is
  89a7323436a5 (§13 reviewed 66ff97b4d2f7). The implementer says the only change is the one line in `setup()` that
  passes the last setup.log lines through `sed -E 's#://[^/@[:space:]]+@#://(login)@#g'`.
- **The text I reviewed in §19 already had this line** (demo-s03 line 166, quoted in §19). So my hash check came
  before the change, and my reading came after it. §19 stands for f36aaf4fe932.
- **demo-s02.** I have no copy of 66ff97b4d2f7, so I cannot diff the "only change" claim myself. What I checked:
  line 163 is the same as in demo-s03, and the S03 frame differences are those listed in §19.
- **The line works.** I ran it on three inputs:
  - `ssh://somebody@h:22/p` gives `ssh://(login)@h:22/p`;
  - `http://somebody:pw@h/` gives `http://(login)@h/`;
  - `https://h/a@b` is left unchanged, which is correct.
  It does not cover a key-value connection string (`password=…`). That is acceptable, because the demo's passwords
  are generated for the run and deleted.
- **demo-s01.sh line 60** still prints its setup.log tail without the sed. I recommend the same line there. It is
  low, and not a condition of any commit.

No new finding. Next finding ID: SR-131.

## 22. The joint run, the floors and the first S03 commit series (2026-12-26)

The frozen copy is commit 42f1165, tree 290ad483d812. I read the logs in `scratchpad/mk/j2-*.log` myself.

**The logs I read:**
- gate-s01: "OK: 2314 passed, 3 EXCLUDED (exactly the 3 ids of tests/gate_exclusions.toml), 0 failed, 0 errors,
  0 skipped …; floor: 2314 >= 2314 passed, 57 required modules each passed". No FAILED or ERROR line.
  - S02 transition rows: `test_s02_transitions.py` 75 passed.
  - S02 tenant rows: `test_s02_tenant.py` 2 passed.
  - Probe roles: `test_probe_roles.py` all passed.
  - DB roles: `test_db_roles.py` all passed.
- gate-fi: "190 passed in 813.01s"; "OK: 190 passed, 0 failed, 0 errors, 0 skipped, 0 excluded …; 9 modules each
  with its pinned count".
- gate-a07: "RESULT: PASS".
- demo-s02 and demo-s03: "DEMO RESULT: PASS".
- Static checks: lint "All checks passed!"; mypy "no issues found in 82 source files"; scan-source and scan-pins
  clean.
- scan-secrets: `j2-scan-secrets.log` stopped with "gitleaks not found". **I ran it again myself** on the frozen copy
  with the pinned `.tools/bin/gitleaks`: rc 0, "secret-scan: PASS (working tree clean; history: no finding outside
  the 12 baselined fingerprints)". The output is in `scratchpad/s03review/joint-secrets.log`.

**The reviewed files are what the copy holds.** The copy has these at the hashes I reviewed:
- `monitor.py` d59f174e6465 and `test_monitor_db.py` 135a18bad2c6;
- `check_history_files.py` and `test_s03_source_checks.py`;
- `demo-s02.sh` 89a7323436a5 and `demo-s03.sh` f36aaf4fe932;
- the runbook 8f8c3e3c1b13;
- `test_s02_relay_crash.py`;
- `goal_workflow.py`, `activities.py` and `failures.py`.

The working tree now holds newer `monitor.py`, `test_monitor_db.py`, `demo-s03.sh` and runbook versions. They are
not part of this commit and not reviewed.

**Floors: gate-s01 2314 (57 modules) and gate-fi 190 (9 modules) are approved.** I approve them from this output.

**The first S03 commit series is approved.** It must be exactly:
- tree 290ad483d812 of 42f1165;
- plus this review file, `docs/security/S03_SECURITY_TEST_LIST.md` v1.9, and the two design notes (§18 lost leases,
  §20 point 5 trace_id).

Nothing else may be added. These stay open for the S03 gate:
- SR-130 (a) and (b);
- the wording points of §19 point 4;
- the demo-s03 header nit.

The S03 human gate is still needed. `j2-dbtests.log` was still running when I read it; I did not use it.

## 23. SR-130, the stop of a round, the runbook, the demos and the design rows (2026-12-26)

Reviewed against HEAD 2c8f747 (`git diff`):
- `monitor.py` d74e18053005, `test_monitor_db.py` 920d7a401843;
- `MONITOR_FINDINGS.md` c1507c8a7a90;
- `demo-s01.sh` 706948094cd2, `demo-s03.sh` 0681781bb933;
- the design diff (§8: two rows; §9: one row and one paragraph).

**1. Monitor: SR-130 (a) is met, and the stop fix is right.**
- **The new test.** It starts four forged starts under real goal IDs with the real worker: a wrong shape, an unknown
  encoding, no argument and two arguments. It shows:
  - `workflow_task_failing` for each, with the tenant;
  - after the operator ends them, `missing_workflow` with `started`;
  - the right workflows get as far as `read_goal`;
  - `goals` is unchanged, and `goal_operations` and `domain_events` are empty.
- **The stop.** `StopAsked` is raised only at the start of `_each`, before the next piece of work. A failure earlier in
  the round has by then already gone through `_failed`, which logs ERROR `check_failed` and clears `_complete`. A
  Temporal or database failure that means "away" leaves the round as a `CannotCheck` before any stop is seen. Nothing
  is hidden. `check_stopped` is INFO and returns 1, so it is never a clean round.
- **My probe** (my own scratch copy of the tests, `s03rv` stack) puts a PERMISSION_DENIED on the first workflow and the
  stop before the second. The log was `[('ERROR', 'check_failed'), ('INFO', 'check_stopped')]` and the result 1. I
  recommend adding this case to the suite. It is not a condition.
- Run by me: the SR-129, SR-130 and stop cases, 9 passed in 36.32 s. I did not run the whole workers suite again; 321
  passed is the author's report. No `s03rv` container is left.

**2. Runbook: SR-130 (b) is met.**
- The branch is right: if the code was changed, do not terminate; if it was not, terminate, then `monitor_once` twice,
  and `foreign_workflow` if the workflow comes back.
- The wording fix of §19 is in: the history names the type of error, not the reason.
- The step "run monitor_once twice" stays UNVERIFIED until the author's run. The SR-130 test shows the same sequence
  with `--once`.
- Nit: "Means" still says "its code has failed". With a forged input it is the input that cannot be read.

**3. The demos: accepted.**
- demo-s01 has the same scrub line as the other two, and `bash -n` passes.
- demo-s03's header now says demo-s02.sh.

**4. Design: accepted.**
- The §8 rows say what the code does: attempt ≥ 3, and more than 5 min not taken; both alert only.
- The §9 row and paragraph say what §20 found.

No new finding. I recommend the stop-after-failure case. SR-129 and SR-130 are closed for the S03 gate. Next finding
ID: SR-131.

## 24. Addendum to §23: the runbook 6457ec66ea46 and test_monitor_db.py 4e12ffff27d8 (2026-12-26)

`monitor.py` is unchanged (d74e18053005).

**Test: accepted.**
- `test_a_failure_before_the_stop_is_still_an_alert` is my probe of §23, made permanent and stricter:
  - only the first workflow is looked at;
  - the log is exactly ERROR `check_failed` with `temporal_permission_denied`, then INFO `check_stopped`;
  - the result is 1.
- Run by me on an `s03rv` stack, with the stop case of §23: 2 passed. No container is left.

**Runbook: accepted.**
- "Means" now names both causes: our code fails, or the input cannot be read. That closes the §23 nit.
- `invalid_input` fits `failures.py`: the SDK's "Failed decoding arguments" becomes `invalid_input`. The runbook does
  not claim the converse. A forged start may show another type of error, and the "no worker code was changed" branch
  still covers it.
- The note that the monitor of `make worker` may be faster is right. Either way, the line with `started` is reported
  once.
- The UNVERIFIED marks in §2 and §3 (`foreign_workflow` step 4) are removed on the strength of the author's run on a
  throwaway copy of the local stack. That is the author's report. I did not repeat it.
- The other UNVERIFIED marks (`make worker`, `make up PROFILE=workflow`) stay, which is correct.

No new finding. Next finding ID: SR-131.

## 25. The local upgrade runbook and the README (2026-12-26)

Reviewed: `docs/runbooks/S03_LOCAL_UPGRADE.md` d5a4c30cea1f (new) and `infra/local/README.md` a799dcacf50b (diff
against 2c8f747).

**It keeps S03-ratified §2 and §5.2.**
- **Owner's approval first.** The page begins with "Only for after the owner's approval of the S03 pull request …
  do nothing on this page". Step 1 stops if `s03-operator.sh` is not on `main`.
- **The owner gives the word, in one place only.** `REVENUEOS_S03_MONITOR_APPROVED=yes` is typed by the owner in front
  of that one command (step 5).
  - `s03-operator.sh` reads it only from the environment.
  - `run-with-env.sh` parses `.env` against `ALLOWED_KEYS`, and that list does not hold the word. So a line in `.env`
    has no effect, as the page says.
  - Apart from the page, the word appears only in `s03-operator.sh` itself (comment, refusal text, check). No target,
    test or other script sets it. The README now only links the page, so the test's allow list could stay unchanged.
  - The page marks the step UNVERIFIED with the word: no agent has run it on the owner's stack.
- **The password stays in the owner's `.env`.**
  - Step 4 (`make rotate-local-passwords`) writes it there and never prints it.
  - Step 5 passes it to the container only as a SCRAM verifier, through the environment.
  - The page ends with "never send it to anyone".
- **The role is what §2 says.** Step 5 creates the role, and steps 7 and 8 compare both databases with the reviewed
  catalog.

**Every step is safe to repeat or to stop at.**
- **Step 5.** It first checks both databases read-only. It then makes the role change in one transaction, and the
  schema grant once per database, each in its own transaction.
  - A second run finds the role, checks it attribute by attribute, and sets the same password again.
  - After step 6, the read-only check allows the monitor's SELECT column grants (`goal_operations` exists by then). So
    step 5 may also be repeated after the migration.
  - A stop between the transactions is healed by repeating the step, as its own error message says.
- **Step 4.** Without `ALL=1` it changes only missing or stale passwords. It is the S02 tool that has been reviewed.
- **Steps 6 and 8.** The migration and step B are idempotent. Before step 5 the Makefile stops with "nothing was
  changed" (§13).
- **Steps 7 and 8 (the check).** They only read.
- **Step 9.** It only starts programs. The ERROR lines with `missing_workflow` / `started` it shows are the expected
  repair after S02 (§16).
- **Between steps.** A stop leaves S02 working. Between 5 and 6, the role has no table right. Between 6 and 8, the test
  database is still at 0003.
- **The "If a step refuses" table.** It stops the owner, with no workaround, on a changed role, a refused migration or
  a catalog difference.

**README: accepted.** The S03 steps move to the page.
- The UNVERIFIED marks on `make up PROFILE=workflow`, `make worker` and `workflow-ui` are removed because the author
  ran them on a throwaway copy. That is the author's report; I did not run them.

No new finding. Next finding ID: SR-131.

## 26. Row S03-SEC-03 and QA's gate-fi changes (2026-12-26)

### 26.1 Part 1: the migration pins (`pins.patch`)

**What I reviewed.** The patch at `scratchpad/ad24_pins/pins.patch`. I applied it in my own export of 2c8f747, with
the working-tree versions of the two files. The results are `check_migrations.py` c75abeada123 and
`test_check_migrations_reviewed.py` 66a8252c14a1, the stated hashes. The four migrations in the export equal
`REVIEWED_FILES`.

**The fault is real.** The old check pinned only 0001 (as a loop exception), 0003 and 0004, and each only when that
very path was scanned. A changed 0002, any other file in `versions/`, or a missing reviewed file gave no finding.
- I ran the 15 new cases against the old check: 12 failed. Only the changed 0003, the changed 0004 and `__pycache__`
  passed, which is as stated.
- So row 03 was not met. Earlier green results of row 03 prove nothing about 0002 or about the contents of the folder.

**The fix: accepted.**
- `REVIEWED_FILES` pins all four by sha256. A file in `versions/` whose name is pinned but whose bytes differ is a
  finding (`NNNN IS NOT THE REVIEWED FILE`).
- `versions_folder()` compares the folder with the list. Any other entry is a finding: a hidden file, a `.pyc`, a
  folder, a link, a copy of 0002 under another name, or a harmless new migration. A missing pinned file is a finding.
  Only `__pycache__` is skipped.
- Alembic loads only `script_location/versions` (`cli.py`, with no `version_locations`). So the folder check covers
  everything that can run as a migration.
- The folder check runs whenever the scan includes the repository's migrations, and the default run does. A run on a
  test folder skips it.
- Run by me:
  - `check_migrations.py` on the export: 6 files, 0 findings, rc 0;
  - the whole test file: 55 passed in 3.27 s;
  - probes: a hidden `.x` is a finding, and a new `0005_x.py` is a finding.

**Not findings (residuals).**
- A pinned name replaced by a link to an identical copy elsewhere passes. Its bytes are the reviewed ones, and any
  later change of the target is a sha256 finding.
- A forged `.pyc` in `versions/__pycache__` with a matching source header could run other code. `__pycache__/` is
  git-ignored, so this needs local write access to the tree, which is outside the threat model of a text check.

**Test list v1.10.** Row 03 now says exactly this: the folder holds exactly 0001 … 0004 by sha256, and a changed, an
additional or a missing file is a finding.

The patch may be applied after QA's run. Part 2 follows when QA reports.

### 26.2 Part 2: the split of gate-fi, the row 47 scan, the floors, and the row table (2026-12-26)

Reviewed at the stated hashes (all 17 checked):
- `ci.yml` 78e811e1028d, `Makefile` a7d98f842067, `gate-fi.sh` 952f432858b1, `tests/README.md` 0d80c8c1e3ff;
- `check_gate_report.py` e0a4591e6c90, `test_gate_report.py` 6edc5636fad3, `test_s03_replay.py` 07ec18580fc8,
  `test_s03_source_checks.py` b594380eb676;
- the five `test_s03_*.py` of `failure_injection`;
- `_fake_temporal.py` ae06160cceb3, `_s03.py` 7f460166982d, `_temporal.py` ddfcf2dae23a;
- `unit/test_s03_histscan.py` db017d425797.

Run by me:
- `test_s03_histscan.py`, `test_gate_report.py`, `test_s03_replay.py` and `test_check_migrations_reviewed.py`:
  159 passed;
- the checker on QA's two JUnit files gave `[fi base] OK: 190 passed … 9 modules` and `[fi s03] OK: 93 passed … 5
  modules`.

**1. The split: accepted, with one condition.**
- **A module in neither part** fails both parts. `fi_modules_on_disk()` covers `tests/failure_injection` and
  `tests/throwaway`, and there is a test for it.
- **A module run in the wrong part** fails ("not in part …").
- **A missing part:**
  - `--part` is required for `fi` and `fi-modules`, and must be one of the parts;
  - `test_fi_each_part_has_one_hosted_job_and_one_target` pins one job and one target per part;
  - `all` passes only if both pass (stub test, three cases);
  - `all` is refused in CI.
- **Condition (low, before the S03 gate): a module in both parts is not refused.**
  - I put `test_s03_schema.py` into both: `fi_modules_on_disk` and `_check_fi_floor` say nothing.
  - Only the pinned shape in `test_gate_report.py` would show it, and a review would have to notice that.
  - Fix: in `_check_fi_floor`, `sum(m in p for p in FI_PARTS.values()) != 1` instead of `not any(...)`, plus one test.
- **The hosted job.** The old job keeps its name, "S01 gate G4 (failure injection 5/5 + Q-100 SRQ-3 on the throwaway
  stack)". Only its `run` changes to `make gate-fi-base`.
  - The new job `gate-fi-s03` has the same pins: checkout 3d3c42e5…, setup-uv 36300bab…, upload-artifact
    cf430e03….
  - It has the same `persist-credentials: false`, the same `REVENUEOS_FI_ALLOW_CI` opt-in and the same runner.
  - It has no job-level `permissions`, so it gets the workflow's `contents: read`.
  - Its artifact name `s03-fi-artifacts` is distinct.
  - For the owner: the ruleset `protect-main` does not list the new job. Making it a required check is a GitHub
    setting, and not mine to change.
- **The script.** Locally, `all` runs `revenueos-fi` and `revenueos-fi-s03` on different ports, and each tears down
  only its own stack. Nit: `rm -f "$ART"/*.log "$ART"/*.xml` appears twice.

**2. The row 47 scan (`_temporal.py` HISTSCAN): it now does what row 47 says.**
- **It opens every field.** `_items` no longer depends on `__iter__`, so repeated fields and maps are walked at any
  depth. That includes failure causes, headers and the payloads of a result.
- **Field names.** Every JSON key at any depth must be in `ALLOWED_FIELDS`.
- **Sizes.** A payload over 1024 bytes is a finding.
- **Texts in payloads.** A top-level string must be a code, and a payload that is not JSON is a finding.
- **Memo and search attributes.** Each is a finding when it is set.
- **Failure messages.** At every depth, a message must be a code.
- **Identities.** Only the fixed list, plus the server's own two, named by event type.
- **The marker.** It is searched in the text of each event and in every decoded payload.
- The 12 unit cases each put one forbidden thing into a recorded history, and each is found.
- **Not findings, recommended:**
  - (a) A string value inside an allowed field (`{"goal_id": "<a sentence>"}`) passes unless it holds the marker.
    `_is_code` could be applied to every string value.
  - (b) `Failure.stack_trace` is not checked by itself. `failures.py` clears it, and the marker check would find a
    marked one.
  - (c) The scan refuses every search attribute. When a `workflow.patched` exists (S10), it must allow exactly the
    rule of §16, as `check_history_files.py` does.
- **Earlier runs.** As stated, earlier green runs of rows 47 and 48 prove nothing about payloads. Only runs after the
  fix count.

**3. Fixed waits: no race is hidden by them.**
- `settle()` is documented as "only to give something that must NOT happen the time to happen".
- I read six of its 24 uses: kill 86, 286 to 302 and 130; processes 54 and 218; activities 168. Each is one of two
  kinds:
  - a negative window longer than the timer it covers (14 s for start-to-close 10 s plus a retry; in W9, 20 s and
    45 s, against the 8 s and 40 s that eight counted attempts would take with the test's 1 s waits);
  - a guard that fails loudly when the setup was too fast, such as "this computer was too slow" or "the steps were
    over before the kill".
- Positive outcomes are waited for with `until(…)` and a limit.
- `_fake_temporal.py`:
  - `shutdown(SHUT_RDWR)` before `close` keeps a pending `accept` from taking one more connection;
  - the late answer ignores a closed socket.
  Both are correct.

**4. Floors: the arithmetic is right. I approve them only from your coming run.**
- gate-s01 2360 in 59 modules: 2314 + 3 (replay) + 10 (`test_gate_report.py` 79 → 89) + 12 (histscan) + 4 (row 55)
  + 2 (row 18, source checks 439 → 441) + 15 (row 03) = 2360. `test_check_migrations_reviewed.py` 36 → 55 is the 4
  plus the 15.
- gate-fi base 190 (9 modules) and s03 93 (12 + 27 + 8 + 16 + 30, 5 modules). They match QA's JUnit as checked above.

**5. `ROWS.md`, read critically.**
- **Rows marked FULL that need a note (both notes are already in `ROWS.md`):**
  - **14**: "within the test profile's read period" is not timed. The test waits up to 60 s and 30 s. I call it FULL
    except for the time bound, a small gap. It is liveness, not a safety property.
  - **49**: the row said "the log keys equal the allowlist", and the test checks a subset. The subset is the security
    property (`_relay.py` `Run`: `set(r) <= LOG_KEYS` for every record of every process), so I corrected the row
    (v1.11) instead of asking for a test of equality.
- **Acceptable as written:**
  - **13**: the late attempt's `repeated` answer is discarded by Temporal. A trigger that counts committed tries
    proves the same thing.
  - **43**: table images plus the read-only role (row 06) stand in for the connection log.
  - **50**: reading the published ports from Docker is at least as strong as a request.
- **The PARTLY rows:**
  - **03** becomes FULL with the pins patch (§26.1) once it runs in gate-s01.
  - **04**: the test asserts for each membership fault that both the migration and the operator step refuse. So
    dropping either membership check turns it red, and no new test is needed. My mutation run in §27 shows it.
  - **38** stays open until the probe is recorded in the evidence log.

The first S03 gate is still due: the full gate-s01 run, the runs on the commit, and my MUT runs (§27). Next finding
ID: SR-131.

## 27. The reviewer's mutation runs (2026-12-26)

**Setup**
- I ran these in my own copy of the working tree (the files of QA's last hashes, among them `test_s03_schema.py`
  a310cb52169c, `s02_scratch.sh` f532938423c5 and `check_gate_report.py` 924699f45b65).
- The copy had its own two venvs, whose editable paths point at the copy. Without them the processes would have run
  the tree's unmutated code.
- The runs were on my throwaway stack `s03rv-fi-mut` (project prefix changed in the copy only). The stack is torn
  down: 0 containers, 0 volumes.
- No file of the tree was changed.

**Method**
- Each mutation is applied with an exact match count.
- The tests run through `fi_stack.sh run -- pytest`.
- The files are restored and checked by hash. All were restored, and the copy matches again.
- Each row's tests first passed unmutated: 01 (1), 04 (12 with 05), 05 (1), 09 (9), 10 (1), 17 (1), 23 (7), 30 (4),
  31 (1), 41 (2) and 65 (1).
- Logs are in `scratchpad/s03review/mutlogs/`.

| Row | Mutation | Red, with the reason |
|---|---|---|
| 01 | on the stack's database: `GRANT UPDATE ON goal_operations TO revenueos_app` | `test_catalog_after_0004_is_exactly_the_reviewed_one`: "unexpected grant: ('revenueos_app', 'goal_operations', '*', 'UPDATE')" |
| 01 | `GRANT SELECT (original_intent) ON goals TO revenueos_monitor` | the same test: "unexpected grant: ('revenueos_monitor', 'goals', 'original_intent', 'SELECT')" |
| 01 | a permissive SELECT policy for the monitor on `audit_log` | the same test: "unexpected policy: ('audit_log', 'qa_mut', 'PERMISSIVE', …)". Each was undone, and the test is green again |
| 04 | membership checks dropped in `roles.py` (2), `role_catalog.py` (1) and `s03-operator.sh` (1) | `test_an_unsafe_monitor_role_is_refused`: 4 of 12 cases (member-of-a-role, member-of-the-owner, has-a-member, admin-held-by-a-third-role) |
| 04 | only the migration's two layers | 3 cases (member-of-the-owner is still refused by `member_of_migration_role`) |
| 04 | only the operator step | the same 4 cases |
| 05 | `original_intent` added to `MONITOR_GOALS` (0004) and to the catalog | `test_monitor_reads_only_its_columns_of_every_tenant`: "goals.original_intent: … rowcount=3, expected 42501" |
| 09 | no `ON CONFLICT DO NOTHING` and no `REPEATED` | `test_w1_w3…[start_planning-after_commit]`: the goal never reaches planning (the retry fails on the key) |
| 09 | only the `REPEATED` answer dropped | `test_w1_w3…` after_commit for start_planning, synthetic_step and fail_goal: `stale`/`applied` instead of `repeated` |
| 10 | a refusal caught inside the transaction, so its key commits | `test_a_refused_operation_leaves_no_key`: the table image changed |
| 17 | `GoalFailedPayloadV1.from_status` without PAUSED | `test_only_an_open_goal_fails_and_only_by_its_deadline`: the paused goal stays `paused` |
| 23, 33 | INVALID_ARGUMENT added to `UNAVAILABLE_STATUSES` | `test_a_refusal_delays_one_event[INVALID_ARGUMENT]` and `test_a_flooded_workflow_harms_only_itself`: the relay reports `temporal_unavailable` and stops |
| 30 | `WORKFLOW_STARTER_CONSUMER not in list(names)` | `test_exactly_the_live_consumer[two]` and `[live-and-retired]`: the relay starts instead of refusing |
| 31 | `AND (i.consumer = ANY(:accepted) OR true)` | `test_only_the_live_and_the_retired_consumer_count_for_the_version_before`: the relay starts |
| 41 | `_is_foreign` returns False | `test_a_foreign_workflow_under_a_goals_id[type]` and `[queue]`: the monitor ends with 0 |
| 65 | `refuse()` returns `self.fail(claim, code)` | `test_twenty_refusals_do_not_quarantine_and_four_crashes_do`: 20 refusals never happen (quarantined at the limit) |

**Verdict**
- All 12 rows: each mutation turns its named test red, for the stated reason.
- **Row 04 has no missing test.** Dropping either side alone already turns the existing test red. QA's new
  `test_without_the_membership_check_an_unsafe_monitor_role_is_accepted` agrees with this run, which was made on the
  product itself and not through the fixture's copies. Row 04 is FULL.
- **Row 09, observed:** with only `REPEATED` dropped, the transitions are still not applied twice, because the
  version guard of `_transition` holds. The test is red on the answer, and that is enough.

**Floors**
- Approved from the run outputs: gate-fi base 193 in 9 modules (JUnit 08:51) and s03 93 in 5 modules (JUnit 08:33).
  I re-ran the checker on both: OK.
- The s03 run is older than the change to `s02_scratch.sh` at 08:40. That change only adds a subcommand and an
  optional argument with the old default, so I accept it. The joint run confirms it.
- **gate-s01 2360 in 59 modules: not approved yet.** QA has only counted it, not run it. I approve it from the
  coordinator's gate run.

**Still open, not blocking:**
- the §26.2 condition (a module in both parts is not refused);
- recommendations (a) to (c) of §26.2;
- §26.1 residuals.

Next finding ID: SR-131.

## 28. Joint run 3 and the second commit (2026-12-26)

**What I checked myself**
- The frozen copy is at commit 7bbad83, tree b4005f5839e1.
- I compared it file by file with the working tree. The only difference is this review file (§26.2 to §28, appended
  after the freeze). The test list v1.11 is in the tree.
- `j3-s01.log`: "2360 passed, 3 excluded"; `check-gate-report [s01]: OK … floor: 2360 >= 2360 passed, 59 required
  modules`.
- `j3-fi.log`: `[fi base] OK: 193`, `[fi s03] OK: 93`, "RESULT: PASS (both parts)".
- `j3-scan-secrets.log`: "secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined
  fingerprints)".
- I did not re-run the other logs. They are the coordinator's, as reported: a07, the demos, `make test`, the audit,
  lint, typecheck and the scans.

**Floors and the commit**
- **The gate-s01 floor of 2360 in 59 modules is approved**, from this run. gate-fi base 193 and s03 93 are confirmed on
  the same tree.
- **The second commit is approved as exactly tree b4005f5839e1 plus this review file**, with this section as its
  last.

**Still open**
- The both-parts condition of §26.2 stays open. It is due before the S03 gate, after the pause.
- The recommendations of §26.2 (a) to (c) and the residuals of §26.1 also stay open.

Next finding ID: SR-131.

## 29. The both-parts fix, floor 2361, the printed outputs of W8 to W11, and 261975e (2026-12-27)

**1. Commit 261975e (the draft folder): confirmed.**
- `docs/security/s03_rows_draft/` holds 8 files, and each one carries the line "DRAFT — not evidence of a gate".
- The scripts end in `.txt`.
- It contains no local paths and no credential patterns.
- It has no entry in `FROZEN.toml`, and no gate record cites it.
- `ROW38.md` describes the 08:35 run. The 08:02 output is kept apart as `probe38_first_run`.
- I also confirmed two other commits:
  - 63ada48: tree b4005f5839e1 plus this file at b244f6ae892d;
  - 0c2036e: only the pinned prefix in `FROZEN.toml`.

**2. The §26.2 condition: closed.**
- Files: `check_gate_report.py` 2e395af4e127 and `test_gate_report.py` 2531aeae693d.
- `_check_fi_floor` now refuses every module on disk that is not in exactly one part, with a separate message for "in
  no part" and "in more than one part".
- The new test `test_fi_a_module_in_both_parts_fails` adds a base module to part s03 through `monkeypatch.setitem`,
  which is undone after the test.
- My runs:
  - `test_gate_report.py`: 90 passed.
  - In a copy of the tree with the old rule (`== 0`) put back, the new test is the only red one. The no-part tests stay
    green.
- The arithmetic holds: `test_gate_report.py` goes from 89 to 90 testcases, and gate-s01 from 2360 to 2361.

**3. Floor gate-s01: 2361 in 59 modules approved.** The approval rests on the coordinator's run `mk/k1-s01.log`:
- the run is on commit 261975e plus the two files above;
- "2361 passed, 1 warning, 3 excluded";
- the audit gives 10096 connections and 0 violations;
- `check-gate-report [s01]: OK … floor: 2361 >= 2361 passed, 59 required modules each passed`;
- RESULT: PASS (12:12:46Z).

`test_s03_kill.py` is not in gate-s01, so its change below leaves this run valid.

**4. `test_s03_kill.py` 74362b35aaea (was b3d33ddb4be9): accepted.**
- **The change:** at the end of `test_w8_w11_no_goal_is_lost_and_no_effect_is_repeated`, the test now prints the exit
  code and stdout of both `monitor --once` runs and of `s02-operator.sh check-events` (list §7 rule 9). With `-rA`,
  the output goes into the gate log.
- **Unchanged:** the assertions and the testcase count are the same. `once(…, rc=CLEAN)` still asserts the exit code,
  and so does the assertion on check-events.
- **No secret can be printed:**
  - The monitor output is a `Run`. It is refused if it holds any password of the stage, a `postgresql://` or
    `postgres://` string, a bearer token or the marker. The monitor's own password is in `stage.secrets`.
  - The operator's stdout and stderr go through the same check before the print, and only stdout is printed.
  - The operator holds only the relay and purge passwords, which the stage knows. It reaches PostgreSQL by the Unix
    socket inside the container, so no superuser password is in its environment.
  - Its output is fixed text: counts, plus event, tenant and age per held event. That is synthetic IDs only.
- **Not run by me;** QA reports 1 passed in 134 s. It runs on the commit under test.

**5. The commit for the S03 gate is approved** as exactly HEAD 261975e plus these three files plus this review file,
with this section as its last.

**Still open for the S03 gate:**
- my own independent run on that commit: gate-s01, gate-a07, gate-fi (both parts) and the secret scan;
- the gate record, with the open points I drafted (SR-115, SR-127 and the accepted residuals).

Next finding ID: SR-131.

## 30. Independent gate run on `8e7b0fa`, the two missing mutations, the coordinator's first runs, and SR-131 (2026-12-27)

**1. The commits under test.**
- 2bba128 is 261975e plus exactly the four approved files: `check_gate_report.py` 2e395af4e127,
  `test_gate_report.py` 2531aeae693d, `test_s03_kill.py` 74362b35aaea and this file at 879e3b74cc02.
- 8e7b0fa changes only the `FROZEN.toml` prefix of this file: commit 2bba128, 141698 bytes, sha256 879e3b74….
- Tree of 8e7b0fa: 1fe5076b2fc7.

**2. My own run: all PASS.**
- **Set-up.**
  - I made my own clone of 8e7b0fa2150596494c85ae11b7c3264edd80a25b and ran `make bootstrap` there, offline (`UV_OFFLINE=1`).
  - It had its own `infra/local/.env`, with fresh random passwords (`token_hex(24)`) and free random ports, mode 600, shredded after the run.
  - The pinned gitleaks 8.30.1 binary was copied from the main checkout; the hashes are equal.
- **Changes in the clone, nothing else.**
  - `run-with-env.sh`: the gate project is `revenueos-gate-s03rv`, and the local project is `revenueos-local-s03rv`, so no step could reach the owner's stack.
  - `gate-fi.sh`, set after gate-s01 had run its own test of that script:
    - the projects are `revenueos-fi-s03rv` and `revenueos-fi-s03rv-k`;
    - part s03 got free random ports in place of 55442/58103/58104, and part base got them through the environment.
  - Afterwards `gate-fi.sh` was restored by `git checkout`.
- **Order:** gate-s01, gate-down, gate-a07, gate-down, gate-fi (both parts, side by side), scan-secrets, then the mutations.

  | Gate | Result |
  |---|---|
  | gate-s01 | PASS. Commit 8e7b0fa: 2361 passed, 3 EXCLUDED, 0 failed, 0 errors, 0 skipped. Compensating control: 4 tests, 5 testcases. Floor 2361 ≥ 2361 in 59 modules. Audit: 10110 connections, 0 violations |
  | gate-a07 | PASS: 14 passed. Audit: 605 connections, 0 violations |
  | gate-fi base | PASS: 193 passed, floor 193 ≥ 193 with 9 pinned modules |
  | gate-fi s03 | PASS: 93 passed, floor 93 ≥ 93 with 5 pinned modules. "RESULT: PASS (both parts)" |
  | `make scan-secrets` | PASS (working tree clean; history: no finding outside the 12 baselined fingerprints) |

- **Clean-up.** Both of my gate stacks, both FI stacks and the mutation stack are down: 0 containers and 0 volumes with `s03rv` in the name. The clone is removed.

**3. The EXIT rows, re-run by me on the committed SHA (list §7 rule 9).**
- The 27 EXIT rows are 01, 02, 05, 06, 07, 09, 10, 11, 13, 18, 23, 25, 26, 30, 32, 33, 35, 37, 39, 41, 44, 47, 51, 53, 54, 65 and 67.
- Their tests ran inside my three runs above.
- The draft check `docs/security/s03_rows_draft/check_rows.py.txt` ran against my three JUnit files: "771 testcase IDs and 191 table entries checked, 0 problem(s)".
  - So every testcase the row table names for a row is in my run, once, and passed.
  - The row table is still a draft. No EXIT row is among the rows that are not FULL (03, 04, 38, 52, 57).
- **The other points of rule 9, from my run:**
  - **Monitor after the kill tests.** At the end of `test_w8_w11…`, `monitor --once` ran twice, with the default limits and with a 1 s limit. Both ended with exit code 0 and logged `"count":0,"total":44`.
  - **Held events.** `s02-operator.sh check-events` gave "0 finding(s) in database s02_t27 (limit 3600 s, all tenants)".
    - Note: that check refuses a limit under 2880 s, so it cannot see events from a test that lasted minutes.
    - The evidence that nothing is held is the test's own `stage.delivered()` wait before it: every event is published.
    - The operator check is the second, coarser look. It is not a finding.
  - **History files.** The history-file self-tests of `test_s03_source_checks.py` passed: 77 cases named `test_histor…`.
  - **Replay.** `test_s03_replay.py` replayed all history files: 3 passed.
  - **Time-skipping server.** It was not used. No `WorkflowEnvironment` and no `start_time_skipping` occurs in `apps/`, `packages/` or `tests/`, and the S03 tests use the pinned dev server.

**4. The two mutations missing from §27: done, and both red.**
- I ran them in my clone on project `revenueos-fi-s03rv-m`.
- Unmutated first: the catalog test, and both row 17 tests, passed.

| Row | Mutation | Red, with the reason |
|---|---|---|
| 01 | `DROP POLICY goals_monitor_limit ON goals` (the restrictive policy that makes the monitor SELECT-only) | `test_catalog_after_0004_is_exactly_the_reviewed_one`: "missing policy: ('goals', 'goals_monitor_limit', 'RESTRICTIVE', 'revenueos_monitor', 'ALL', 'true', 'false')" |
| 01 | `DROP POLICY goals_monitor_no_delete ON goals` | the same test: "missing policy: ('goals', 'goals_monitor_no_delete', 'RESTRICTIVE', …, 'DELETE', 'false', None)". Each policy was created again, and the test is green again |
| 17 | `seconds_left` on the worker's clock: `now()` in the query replaced by a parameter that holds the worker's own `datetime.now(utc)`, in both the read and the locked read | `test_the_worker_hosts_clock_decides_nothing` (workers one day ahead): "not within 60 s: every goal in planning with three steps", because the goal due in an hour was taken as overdue. `test_only_an_open_goal_fails…` stays green, because it does not shift the clock |

- `activities.py` was restored and checked by hash.
- With §27, every mutation that the list names in a MUT row has been run by me and turns its row red (rule 6).

**5. The coordinator's first runs on 8e7b0fa, and the repeats.**
- **(a) gate-fi.** The first run (`gate_out/gate-fi.log`) ended with rc 2.
  - Part s03 passed: 93, checker OK.
  - Part base ran no test. At 12:21:35 the faulty API could not bind 127.0.0.1:58102 ("address already in use"), so `fi_stack.sh up` exited 2 before pytest.
  - **Ruling:** the repeat of part base alone (`gate_out/gate-fi-base-2.log`) counts beside the s03 result of the first run. The two parts are separate by design: separate stacks, separate hosted jobs, and a separate check with its own pinned floor. The first base run ran no testcase, so nothing failed and nothing is being hidden. The conditions, all met:
    - same commit 8e7b0fa;
    - a clean tree;
    - the whole part through `make gate-fi-base`, with checker OK: "193 passed … 9 modules", RESULT: PASS at 13:16:20Z;
    - the first log kept in the evidence, and the record saying so.
  - My own run (§30.2) has both parts green in one run.
- **(b) `make demo`.** It refused at first because gate-a07 had left the gate stack up. `gate_out/demo-2.log`: "DEMO RESULT: PASS".
- **(c) `make test STACK=gate`.** The first run ended with rc 2. The coordinator's reading is confirmed:
  - All persistence errors are `m0004_down_no_operation` on `goal_operations`: the downgrade correctly refuses a database that has operation rows, which the database gate-a07 had left up does.
  - All 39 audit lines (`gate_out/audit-superuser.log`) lie between 12:43:24.496 and 12:43:30.131. That is gate-a07's steps 3 to 6, its own operator steps, which gate-a07's own audit counted with 0 violations. They are outside the windows of `make test`.
  - So both are a fault of the run order, not of the commit. The repeat on a blank database (`gate_out/test-2.log`): "make test: all suites passed". The suites gave contracts 2074, persistence 484, api 1155, workers 322 and orchestrator 125 passed; the QA suite in dev mode gave 1482 passed and 1168 skipped. The audit (`audit-superuser-2.log`) gave 2026 connections and 0 violations.

**6. SR-131 (low, new): the fixed local ports lie in the range of outgoing ports.**
- **What.** Several fixed default ports lie inside Linux's range for outgoing connections (`ip_local_port_range` 32768 to 60999 on this machine):
  - FI: 55441/58101/58102 and 55442/58103/58104;
  - gate: 55433 and 58000;
  - Temporal: 57233.
- **Effect.** Any outgoing connection can take one of these ports for a while, and the stack then cannot start. It fails closed: `server_start_failed`, the gate FAILs, and a gate never PASSes falsely. So the effect is on availability and repeat runs, not on security.
- **Same risk on my stack.** Its ports were chosen by binding port 0, from the same range. It saw no bind error. A bind error there would have been the same thing and would have been repeated.
- **Fix (as proposed):** move the defaults below 32768, or reserve them (`net.ipv4.ip_local_reserved_ports`; this machine reserves 48270 to 48279 only). This applies to the hosted runner too.
- **Due:** in the first S04 change. A fix now would only change the test stack and would force a new commit under test.

**7. Verdict for the S03 gate (the security reviewer's part).**
- My independent run on 8e7b0fa is green: gate-s01, gate-a07, gate-fi with both parts, and the secret scan.
- Every named mutation of the MUT rows is red. The EXIT rows are re-run.
- The coordinator's runs, with the repeats of 5 (a) to (c), match their claims.
- Open points for the gate record, as I sent them, plus SR-131:
  - SR-115 and SR-127 (owner actions);
  - the residuals SR-122, SR-124, the rest of SR-103, SR-102, SR-75, SR-83 and SR-82;
  - the §26.1 and §26.2 notes;
  - the 9 deferred rows;
  - row 38 (until the record holds its probe), and rows 52 and 57 (the record names the hosted runs).
- None of them blocks the gate.

Next finding ID: SR-132.

## 31. The S03 gate record and the commit set (2026-12-27)

**1. `docs/evidence/S03_GATE.md`, sha256 `13cbe71461251709c7f6d5fe009b06aba005c3e5f81e3eed3c41c248ab4524f0`, 175 lines.** I read it in full against the logs and against my checks in §30.
- My three wordings are in, word for word: §6 "Several rows had no test, or a test that did not prove the row", with the 12 rows and `ROWS.md` §8; §10 the owner's quote from `S02_GATE.md` §12, marked as the orchestrator's reading and not the owner's ruling; §10 "on the Docker daemon that their terminal reaches". "Three tests were too weak" is gone.
- I kept no byte copy of the earlier version, so I did not diff it. Instead I checked the whole text again. The numbers, hashes and file names agree with the logs and with what I checked before: G1 to G6, §2.1 (including `59362c21d55c…`), the `check_rows` line, the three JUnit hashes, the §8 hashes, the §7 open points (they include SR-131) and the §9 conditions.
- Row 38: the record now holds its probe (`row38-probe.md`, on 8e7b0fa, listed in `SHA256SUMS`). That closes the condition I put on row 38 in §30 point 7. Rows 52 and 57 still wait for the hosted runs (§11).

**2. `docs/evidence/s03_gate_8e7b0fa/`:** 24 files. `sha256sum -c SHA256SUMS` passes for all 23 entries (every file except `SHA256SUMS` itself). The logs equal the originals except for the two differences the record names in §2.1: the renamed `fi-base-repeat.log`, and line 114 of `gate-fi.log`.

**3. READMEs:** `README.md` `f6d1d7575420…` and `docs/security/s03_rows_draft/README.md` `ab27444923d6…`. Both match the versions I checked before.

**4. Commit set: approved.** It is `S03_GATE.md`, the evidence folder, the two READMEs and this file, followed by the FROZEN prefix commit. This file grows by appending only; the frozen-records guard and the question-ID guard both report 0 findings. This approval does not cover the later §11 appendix (the hosted runs). I review that when I am sent its content.

Next finding ID: SR-132.

## 32. Hosted run 52117815865 on `5e86174`, section 11 of the gate record, and the last two commits (2026-12-27)

**1. The run, read-only through `gh api`:** run 52117815865 of workflow `ci`, `pull_request` for pull request 3, attempt 1. head `5e86174d2ccb`, `completed`/`success`, 13:46:47 to 14:09:38 UTC. All 8 jobs are `success` on `5e86174`. The checkout is the merge `c74aa59` of `5e86174` into `219cacafb1f3` (`HEAD is now at c74aa59`, G1-G3 log line 134).

**2. `docs/evidence/s03_gate_hosted_5e86174/`:** 11 files. `sha256sum -c SHA256SUMS` passes for all 11 entries, and `SHA256SUMS` itself is `842353a80728…`.
- I downloaded the 8 job logs myself. Each is byte-identical to the evidence file and to the orchestrator's raw download (my raw files hold no CR).
- `run.json` matches the run. `artifacts.json` equals the run's artifact list (6 artifacts with their digests). `COMMIT` is `5e86174d2ccb469b32d18f2ed1c9bae252dd3ce5`.
- The folder holds no e-mail address and does not hold the login of the pull request's author. Its only key-related lines are test names. `make scan-secrets` on the tree with this folder: `secret-scan: PASS`.

**3. Section 11 of `S03_GATE.md`** (sha256 `c04b59b07e7c…`). The first 175 lines are unchanged: their sha256 is still `13cbe7146125…`, and the diff adds 19 lines only. Every figure is in the logs:
- `2361 passed, 1 warning, 3 excluded in 376.33s`, with `check-gate-report [s01]: OK`, floor 2361 in 59 modules, and 0 violations;
- `193 passed in 531.10s` and `93 passed in 1325.78s`, each with its floor and pinned module counts;
- `check-events: 0 finding(s)` in the S03 job;
- `14 passed in 6.30s`, 0 violations;
- the six suite counts, `all suites passed`, and audit `0 violation(s)`;
- `1116 passed` and the 0-finding static checks (frozen records, question IDs, imports, history files, ports, one-writer);
- row 52: `uv lock --check`, `pin-check: … 0 finding(s)`, and `No known vulnerabilities found` (twice);
- row 57: `secret-scan: PASS`, 12 baselined history findings, 0 new.

The sentence about the documents is true: `git diff 8e7b0fa 5e86174` changes only `README.md`, `S03_GATE.md`, the review, `FROZEN.toml`, the draft README and `s03_gate_8e7b0fa/`. Rows 52 and 57 are now proven by job output. This closes the last condition of §30 point 7. The security exit criteria of S03 are met on the security side.

**4. The last two commits: approved in advance, as described.**
- (1) Section 11, the hosted folder and this file.
- (2) `FROZEN.toml` only:
  - the prefix of this review up to the end of this section;
  - `docs/evidence/s03_gate_8e7b0fa/` and `docs/evidence/s03_gate_hosted_5e86174/` as closed directories, with their files, in the same form as the S02 folders;
  - the values taken from commit (1).

  Conditions: commit (2) changes no other file, and `check_frozen_records.py` reports 0 findings on it.
- This review needs no further commit before the owner's approval. Before the merge, the conditions of `S03_GATE.md` §9 still apply: all 8 jobs green on the last commit, SR-115 checked on the next test merge commit, and SR-127.

Next finding ID: SR-132.

## 33. The owner's signature, the merge, SR-115 and SR-127, and what is due for S04 (2026-12-27)

**1. Signature: verified against GitHub (read-only `gh api`).**
- Review `6522009090` on pull request 3 is `APPROVED`, by `Ramachandran-007` (`OWNER`). It was given on commit `fcff0337d2b3` at 2026-12-27T15:02:39Z, with an empty body, so it is APPROVED and asks for no changes.
- The hosted run 52121096215 on `fcff033` (`pull_request`, attempt 1) passed all 8 jobs, 14:14:07 to 14:39:53, before the approval.
- `fcff033` is exactly the commit (2) that §32.4 approved in advance. Compared with `4dd17a0` it changes only `FROZEN.toml`. Its values match `4dd17a0`: the review is `d6a40f40f9dc…` with 156140 bytes, and the two closed directories hold 24 and 12 records, one per file. `4dd17a0` itself changes only `S03_GATE.md` (`c04b59b07e7c…`), the hosted folder and this review (`d6a40f40f9dc…`).

**2. The merge:**
- Pull request 3 was merged at 15:03:04Z as `f8027e08796a`. It is a true merge commit: its parents are `219cacafb1f3` and `fcff0337d2b3`, it is GitHub-verified (`valid`), and its tree equals that of `fcff033`. `main` now points to it.
- Its author address is a GitHub `users.noreply` address and its committer is GitHub's no-reply address (addresses not printed). Every other commit added to `main` uses the Anthropic no-reply address.
- The hosted run of the push to `main` was still running when I checked. Its result is recorded with the S04 work.

**3. `S03_GATE.md`** (sha256 `4ebc2b28421c06e0dbaa20d12ee887a8f7b84656eaaf6eb24884af7b25f64cbe`).
- The diff against `fcff033` changes line 3 to `SIGNED` and appends §12 (25 lines). Nothing else changed.
- §12 agrees with GitHub, with one limit: the "test merge commit" of SR-115 can no longer be read, because GitHub removed `refs/pull/3/merge` after the merge. I verified the address on the merge commit itself, which is what goes into `main`.

**`README.md`** (`3900319b685b…`): S03 is signed off on 2026-12-27, S04 has not started, and the links are right.

**4. SR-115: closed as far as it can be.**
- New merge commits on `main` carry no-reply addresses (point 2).
- The address in the older merge commit `219caca` stays in the public history (it is not a no-reply address). That is a residual: `main` is not rewritten, as the owner ruled.

**5. SR-127: closed.**
- `protect-main` is active, has no bypass actors, and was updated at 14:59:27Z. It requires 4 checks from GitHub Actions (integration 15368): G1-G3, static, G4 (failure injection) and the S03 gate. Both crash-test jobs are now among them.
- **SR-132 (low, new, owner's setting):**
  - The other four jobs are still not required: secret-scan, dependency audit, all suites and A-07. Rows 52 and 57 rest on the first two.
  - `strict` is false, so a pull request need not be up to date with `main` before its merge.
  - Compensating control: the merge rule of `S03_GATE.md` §9 (all 8 jobs green on the last commit) is applied by the orchestrator, and was applied for this merge.
  - Due: before the merge of S04 (require all 8 jobs, or record the owner's ruling).

**6. Owner conditions of the SR-54/SR-63 kind: none.** The approval has no text. The signature also puts into force the monitor role of `S03-ratified.md` section 2 (D-27).

**7. Due before S04 work, or in the first S04 change:**
- **SR-131:** move the fixed stack ports below 32768, or reserve them. In the first S04 change.
- **The "all suites" job** took 26 of its 30 minutes on `fcff033` (20 on `5e86174`). A timeout reads red, never green. Raise the limit or split the job in the first S04 change, before it starts to block merges.
- **D-58:** the exclusion of S01-SEC-80 (3 upload-size tests) ends with S03. The S04 gate record must not use it: fix the 3 tests or get a new owner ruling.
- **S03-SEC-64:** heartbeat for long activities. Due in S04 (the cancelling of external operations in progress is due in S07).
- **S03-SEC-68:** no work starts on a goal with a quarantined event. Due in S04, before the first real effect.
- **SR-122:** the tenant's status is read without a lock. Due in S04, before the first real effect.
- **SR-132:** before the merge of S04.
- **The three scan recommendations of §26.2:** not findings. Due when the history scan changes, at the latest in S10.
- **Not security items, but still open:** the owner's teach-back and own demo run (§10). The learning exit criterion stays incomplete until they are done.
- **Later, unchanged:** SR-124, the rest of SR-103, SR-102 and S03-SEC-63 before the pilot profile; SR-75, SR-83, S03-SEC-58 and -66 at the first non-local deployment; SR-82; S03-SEC-59, -61 and -62 in S10; S03-SEC-60 before a second consumer.

**8. The two commits after this section: approved in advance, as described.**
- (1) `S03_GATE.md` (`4ebc2b28421c…`), `README.md` (`3900319b685b…`) and this file.
- (2) `FROZEN.toml` only:
  - `S03_GATE.md` as a signed gate, frozen, in the same form as `S02_GATE.md`, with its commit and sha256 taken from commit (1);
  - the prefix of this review up to the end of this section, with the values from commit (1).

  Conditions: commit (2) changes no other file, and `check_frozen_records.py` reports 0 findings on it.
- This review needs no further commit before S04 work starts.

Next finding ID: SR-133.
