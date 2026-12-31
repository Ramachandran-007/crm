# S04 Security Review

Independent security reviewer. I do not write implementation or test code (D-07). Each section is append-only once issued (S01-ratified §8.6). Finding IDs continue the SR- series from `S03_SECURITY_REVIEW.md` (last used: SR-132). IDs are never reused.

## 1. S04 planner design, before the owner's decision list and before any code (2026-12-27)

**Scope.**
- `docs/architecture/S04_PLANNER_DESIGN.md`, uncommitted, 807 lines, sha256 `ced4cf4b23f6d79c88f767f7d8c760dc4dd0904fae4d3719752070eaec6e4d1c`, on branch `3b026a0`.
- Read against `docs/security/S04_SECURITY_TEST_LIST.md`: draft v0.1 (sha256 `4b19c66ae5d1…`, written before I opened the design), its §10, and the ratified rulings. The list is raised to v0.2 with this section.
- I ran no probe and started no container. Every **P** mark of the design is the author's prototype (§19), which differs from the design in the points its §19 names. In particular, the gateway, the registry and the decision records were never built.
- One claim I checked against the code: the app role's UPDATE on `goals` is limited to `status, row_version, updated_at, status_entered_at, interrupted_status` (migration 0003, line 289). So the new column `goals.requested_roles` is not writable at run time unless 0005 grants it. 0005 must not (row 15 v0.2).

**Verdict: approved for the owner's decision list once the three text changes of §1.4 are made. Code only after the design changes of §1.5.**
- One finding is medium (SR-133), five are low (SR-134 to SR-138).
- Nothing in the design does what list §10 refuses. The design is stricter than my list in three places: no free text in any model answer; the server sets owner, timeout and budget; tolerance 0 with the estimate as a constant.

### 1.1 Findings

| ID | Severity | Finding | Required change | When |
|---|---|---|---|---|
| **SR-133** | **medium** | **The agent role sees and claims more than the design says.** The tenant policies are keyed on a setting that the connecting process sets itself. So a process that holds `REVENUEOS_AGENT_DATABASE_URL` can read `original_intent` and `goal_spec` of every goal of every tenant, open or closed, one tenant at a time. It can also claim and finish any reserved, unclaimed run of any tenant, not only "a call it was given". §1 item 2, §7.5 ("its role can finish a call it was given, and nothing else") and owner point S04-P1 ("It can read a goal … nothing else") overstate the limit. The owner would decide on a wrong basis | (a) Add restrictive policies for `revenueos_agent` on `goals`, `agent_runs`, `goal_plans`, `tool_calls` and `model_calls`. The role sees and claims only rows of a goal that has an open run: reserved, not settled, end time after database time. (b) Correct §1 item 2, §7.5 and S04-P1 to what remains true: "it can read the goal text and goal details of goals that are being worked on right now, for any customer, and write the model's answer for those calls" | (a) before code; (b) before the owner decides |
| **SR-134** | low | **A second workflow can settle a call that is still running** (design §23 item 7). The result is `unknown`: the full estimate is charged and an attempt is counted. Two such settlements block the goal. Without any attacker, the same happens after a workflow is terminated or reset during a call | `settle_run` settles an unfinished claim as `unknown` only when the claim is older than the start-to-close limit (150 s) on database time. Before that it answers "not yet", and the activity retries or parks. A finished claim and `not_started` are settled at once, as now. This removes both the attack and the accident | before code. If the author shows the rule breaks a kill case: an accepted residual until OPEN-04 (S10). Not an owner point |
| **SR-135** | low | **"Alert" is not defined.** S01 §8.5 (Q-86 details) requires an alert when the stored state before `paused_budget` is invalid. The design says "sets the alert, as the contract says". For a cost overrun it says "one line with level ERROR is logged". A log line is telemetry, not a durable signal (ADR-010 decision 11) | Both conditions are found again from database state by the monitor and reported as findings: `budget_pause_state_invalid` and `cost_overrun` (columns the monitor may read, or a row it may count). The log line may stay in addition | before code |
| **SR-136** | low | **The mock's test settings.** `REVENUEOS_MOCK_SCRIPT` is refused outside profile `test`. The setting that names the `MOCKLOG` file is not said to be refused. That file holds full prompts, including goal text | Both settings are startup refusals outside profile `test`. The `MOCKLOG` file is written with mode 0600 under the test's temporary directory, and is never copied into `docs/evidence/`. Row 01 v0.2 tests it | before code |
| **SR-137** | low, accepted for S04 | **The agent process reports its own token counts** (ruling 6). What bounds the damage today: every call is reserved at the full estimate first; at most 2 counted attempts per phase; at most 12 tasks × 3 calls. So one goal can never make calls worth more than 30,340 paise, below its own cap of 50,000. Nothing bounds the tenant-day and month caps against a taken-over agent process: if it reports near zero, the counters stay low, and new goals are accepted and planned. With the mock no money moves | Accepted while only the mock exists. Before a real adapter (S04-SEC-20, widened in v0.2): the provider key is not in the agent process; the call goes through a gateway that enforces the claim; the charged amount comes from the provider's usage, as seen by that gateway, or is the full estimate | with the real adapter |
| **SR-138** | low | **The data map does not know the eight new tables.** `tool_calls` and `model_calls` hold tool arguments, results and answer structures; `goals.requested_roles` is new. `PRIVACY_DATA_MAP.md` has no class, reader list or retention for them. "Retention: as long as their goal" does not say what happens when a goal is purged | Add the eight tables and the new column to the data map: class, roles that read, retention, and how they are deleted with their goal (or that nothing is deleted before a ruling) | before the S04 gate |

Next finding ID: SR-139.

### 1.2 Rulings on the eight points the author named

1. **The grant as an insert-only row instead of a token: accepted.** Every property that blueprint §11.2 item 5 asks of a token holds for the row:
   - bound to tenant, goal, task, run, agent version, release and rights;
   - an end time, checked against database time;
   - only deterministic code (the app role) can create one, and nobody can change one;
   - the decision does not trust the row's rights list. It recomputes the intersection from the four sources each time (§7.3 step 5).

   A signed token would add a key and a secret in transit, and nothing more. Conditions:
   - SR-133 (a);
   - the run a tool request is for is derived from the goal's due phase in the database, never taken from the agent side;
   - row 12 is re-issued in v0.2, with "token" replaced by "grant row".

   The words of §11.2 item 5 still differ from the design. Under the Q-153 default this goes to the owner: I fold it into S04-P6 (§1.4) and do not add a new point.
2. **No way to change a cap in S04: enough under the Q-8 ruling.** "An audited owner action" is met by the owner's dated section plus a reviewed release. It is attributable, reviewed and frozen, and no login can impersonate it. It is the restrictive reading: no person at run time, the tenant's `business_owner` included, can raise a cap. The only lowering is the request's own limit (S04-P4). SPEND-07 is re-issued in v0.2:
   - no route, command or role changes a cap;
   - the cap constants equal the ratified values (₹500, ₹2,000, ₹25,000 in paise), checked by CI with a self-test;
   - no agent holds `budget.change`.

   Not an owner point.
3. **The smaller points: each accepted, with the row text changed in v0.2.**
   - **Settlement before the plan is stored:** accepted. Row 17 takes the crash points of design §5.6, so point 3 becomes "after settlement, before the plan is stored".
   - **SEC-07, fields set by the server:** accepted. It is stricter than my row: a task that carries owner, timeout or budget is refused as an unknown field.
   - **SEC-13(d) by fixture only:** accepted for S04. The test changes `goals.requested_roles` as the owner role on the test database. It proves that the decision reads the stored roles at `pre_dispatch`. The real revocation is SEC-034 (S09). No runtime role may write the column (row 15).
   - **SEC-02 and SEC-05 clarifications:** accepted.
     - `NOEFFECT` in row 02 leaves out the run, call and settlement rows of the paid call. The refused answer itself is never stored.
     - The history scan allows exactly one search attribute, `TemporalChangeVersion`, with values matching `^s04-plan-[0-9]{1,4}$`, and the patch markers with the same names. Every other attribute, value or marker is still refused. This changes the S03 property behind SR-120 in this one point only.
   - **Budget pause and automatic cancel without an `audit_log` row:** consistent with the record. §4.21 SPEND-05 asks for "an audit/outbox record", and S01 §8.5 asks for an alert, not an audit row. The event in the ledger (append-only, with a system actor) is that record. That also follows the default of the open question Q-179. The alert is SR-135. A person's resume leaves both an event and an audit row, as SPEND-04 requires.
4. **Tool arguments and results in a table under row security: accepted.** A tenant table is not telemetry, so list §10 item 9 is not touched. Conditions:
   - FORCE RLS with the tenant policy;
   - `octet_length` limit of 4 KB in a CHECK;
   - no reader beyond the app role and (under SR-133) the agent role for open runs; the monitor and the relay have no right;
   - the data map entry (SR-138).

   From the first tool that can return personal data (S05), the data map and the retention must be decided before that tool merges.
5. **A second workflow settling a running call: a finding, SR-134 (low), with a small fix before code.** If the fix proves unworkable, it becomes an accepted residual until Temporal has a login (OPEN-04, S10). It never breaks a cap and never makes a second call.
6. **Token counts from the agent process: SR-137.**
   - **What bounds the damage:** the reservation at the full estimate before every call; the claim that can be used once; the fixed limits on calls per goal. Together they keep every goal under its own cap even if the counts are zero.
   - **Not bounded:** the day and month caps, against a taken-over agent process.
   - Accepted for the mock. The fix is a condition for the real adapter.
7. **The role `revenueos_agent`: not minimal as written** (SR-133).
   - The columns themselves are needed for the context and the watch: goal text, goal details, deadline, status, tenant status. `goal_spec` also carries `max_model_spend_minor`, `max_research_sources` and `currency`, which the model does not need. Inside JSON they cannot be cut by a column grant. I accept that, because none of them is personal or secret.
   - What is too wide is the rows: every goal of every tenant, instead of the goals with an open run.
   - The rest of the list is right: no `requested_by`, no counters, no audit, no events, one update of its own claim, connection and statement limits.
   - D-27 applies: the dated section comes before migration 0005 (S04-P1).
8. **The owner's list (§22): eight points, none moved out, none added.** Three texts change (§1.4).
   - S04-P1 is not honest as written (SR-133).
   - S04-P6 must name the one departure from the blueprint's words that it asks the owner to accept (the grant row).
   - S04-P8: the author's correction to "4 required" is right (`S03_SECURITY_REVIEW.md` §33.5). The line should also say that the new `gate-fi-s04` job would be a fifth required check.
   - S04-P2, -P3, -P4, -P5 and -P7 are complete and honest. In S04-P7, as a reviewer, I see no local fix for an edge check (S01-SEC-80 needs an edge component that does not exist locally). A ruling of the same form as D-58 is the realistic answer.
   - The points I considered and left out: the cap change (ruling 2: within the ruling) and the audit row for system changes (already the open question Q-179).

### 1.3 Check against list §10 ("refuse outright")

| # | Design |
|---|---|
| 1 | No adapter code, no SDK, no key name, no switch (§4.2) |
| 2 | Model output reaches no SQL, template, path or URL. The stored structure is closed and carries no authority (§3.1, §3.2) |
| 3 | No agent can mint a grant, approve, change a cap, resume or cancel (§7.2, §11) |
| 4 | Model calls only in the agent activity, outside transactions. Workflow results are codes and numbers only; one fixed patch name (ruling 3) |
| 5 | Reservation under lock in one transaction; no clamping; constant estimate; an unknown outcome is never released; no auto-resume |
| 6 | Every unreadable fact is a "no"; no fallback model |
| 7 | Fixed release, no run-time registration, no MCP |
| 8 | No BYPASSRLS, no SECURITY DEFINER; the month row has no tenant content. The size of the global spend can be inferred by a tenant that subtracts its own; the API shows no amount. `Retry-After` up to the month's end reveals that the global cap was reached: the ruling (Q-87) makes this unavoidable, and I accept it |
| 9 | No prompt or answer text in logs, history or events. Tool data in a tenant table (ruling 4) |
| 10 | No self-change: prompts are pinned by hash in a reviewed release |
| 11 | Bounds are constants in code (§8, §9.2) |
| 12 | No model in any permission, budget or transaction check |

### 1.4 Before the owner decides (text only)

1. **S04-P1**, as SR-133 (b).
2. **S04-P6:** add "and that the right to use a tool is a stored database row, not a signed token as the blueprint's words say (§11.2 item 5); it has every property of the token".
3. **S04-P8:** 4 required checks today; the new S04 job would be a fifth. **S04-P7:** the coordinator's recommendation.

### 1.5 Before code (design changes, re-checked by me)

- SR-133 (a): the restrictive policies for the agent role.
- SR-134: the age rule in `settle_run`.
- SR-135: the two durable alerts as monitor findings.
- SR-136: the mock's test settings.
- Rows 12, 15 and 17 as re-issued in v0.2. In particular, 0005 grants no runtime role UPDATE on `goals.requested_roles`, and `tenants.effect_lock` has no trigger and no other column grant.
- A0 records the grant row as an addition to ADR-005, and the departure from the blueprint's words as an ADR question (`AGENTS.md`: a conflict with the master is recorded).

### 1.6 May wait

- SR-138 (before the S04 gate).
- SR-137 (with the real adapter, row S04-SEC-20).
- Design §23 items 4, 6, 8, 9 and 10: measurements and SDK checks, no security effect while everything is local.

### 1.7 The list after this section

`S04_SECURITY_TEST_LIST.md` v0.2 changes rows 01, 02, 05, 07, 10, 12, 13, 15, 17, SPEND-01, SPEND-03, SPEND-04, SPEND-07 and the deferred row 20, and answers its §8 items from the design and the rulings above. Still 26 active rows, 11 EXIT; only row 17 needs kills.

## 2. Second design review: the changed design, the six named points, and the W9 failure on `main` (2026-12-27)

**Scope.**
- `docs/architecture/S04_PLANNER_DESIGN.md`, uncommitted, 946 lines, sha256 `a8157dd7f4e721d66507f38bff563d82c2919b45d70580c0f21d2a6cbe0cf85a`.
- Read against §1 of this review and list v0.2. No probe, no container.
- I read the hosted job log of the failed run with read-only `gh api` (point 8).

**Verdict: SR-134, SR-135 and SR-136 are closed in the design. SR-133 stays open until one policy is narrowed (point 2). Two new findings: SR-139 (W9) and SR-140 (the monitor's new rights need the owner's dated section).**

Code may start, except:
- migration 0005 (package A3) waits for the narrowed policy (point 2) and for the owner's dated section on both roles (SR-140);
- the workflow, the activities and the relay (packages A8 and A9) wait until I have reviewed the root cause of SR-139.

The list goes to v0.3 (rows 10, 12, 15).

### 2.1 Closed from §1

- **SR-134:** `settle_run` answers `not_yet` until 150 s after the claim, on database time. A late answer is refused by the database. N4-27 and probe L show a restarted workflow settling from the call's own result.
- **SR-135:** `cost_overrun` and `budget_pause_state_invalid` are monitor findings from database state (§11.1). A CHECK ties `overrun` to "charged > reserved".
- **SR-136:** both mock settings are refused outside profile `test`, also when empty (§4.3, OD-22).
- The §1.4 texts and the §1.5 items that concern the agent role's rows (open-run policies, `clock_timestamp()`) are in. So are A0's ADR addition and the `requested_roles` grant. That is what is left of §1.5, apart from point 2 below.

### 2.2 Rulings on the six named points

1. **`not_yet` as a workflow timer instead of an activity retry: accepted.**
   - Retries would spend activity attempts and park the goal; a timer does neither.
   - The timer's length comes from the database answer (at most 150 s), so it is a number in the history, as allowed.
   - What keeps it safe is not the timer but `reserve_run`, which answers `call_open` while any run of the goal is unsettled. The fallback ("`settle_run` fails three times → `not_yet` for 60 s, the turn goes on") therefore cannot lead to a second call.
   - Condition: `call_open` is decided in the reservation transaction, under the goal lock. Row 10 (d) covers it.
2. **The agent role sees key columns of settled runs (row 15): not accepted as written.**
   - The SELECT on `usage_settlements` is needed only so that the open-run rule can see "not settled". Its policy is the plain tenant policy. So a process that holds the agent string can list, for any tenant whose ID it knows, every goal that was ever planned, with its phases and call numbers, for all time.
   - It sees no text and no amount. But it is a history of a tenant's activity that a model caller never needs.
   - Required: either (a) a restrictive policy on `usage_settlements` for the agent role, `created_at > clock_timestamp() - 450 s`; or (b) no right on `usage_settlements`, with "open" defined by the end time alone. (b) is enough, because a settled run already has a `model_calls` row, so it can never be claimed.
   - Before migration 0005 is written. Until then SR-133 stays open. Row 15 v0.3.
3. **OD-21 (only the database stops a call; Temporal's cancel does not): accepted.**
   - A Temporal cancellation comes from terminate, reset or a late heartbeat. None of them carries authority (S03-SEC-44), and in S04 none means "stop spending": the money is already reserved, and the result would be lost.
   - Pause, cancel, suspension and the deadline are committed in the database, and the watch sees them within about 5 s.
   - Every call is still bounded by our own 120 s timer and by the database limit of 150 s.
   - Conditions, tested in row 10 (e): an orderly stop of our own process stores `stopped` (marked U in the design); the cancellation is noted as a code, never acted on.
4. **The monitor starting a workflow for a closed goal, only to settle an open call (OD-20): accepted in substance, but it needs the owner's dated section (SR-140).**
   - In substance it is safe. The monitor itself still writes nothing. The started workflow only settles, and ends when no call is open. Settling never releases money. D-59 still wins: no start for a goal with a quarantined event, so that run stays charged at the estimate and is reported again. That is the safe direction.
   - But owner-approved `S03-ratified.md` §2 (D-27) lists the monitor's columns exactly. The design adds `goals.interrupted_status`, the key, `outcome` and `created_at` of `usage_settlements`, and the key and `expires_at` of `agent_runs`.
   - D-53 grants "start a missing workflow" for forgotten or stuck goals. A closed goal is a reading beyond that.
   - Both belong in the same dated section as the agent role. Row 10 (f) v0.3.
5. **A tool request that expires with its run after 450 s and is then paid again: accepted.**
   - The grant is short-lived on purpose. A step after a long pause is decided again under the state of that moment, which is the safe direction.
   - The cost is one estimate per pause longer than 7.5 minutes. It is caused by a person, bounded by the goal's own cap and by `run_no` ≤ 999, and not counted as an attempt, so it can never block the goal.
   - The old tool request must never run. Row 12 v0.3.
6. **The texts of §22: one is misleading, S04-P1, by omission (SR-140).** It asks for the agent role only. It does not say that the watcher program, whose exact rights the owner approved in S03, gets more columns and may start work again for a closed goal. Proposed addition to S04-P1:

   > "The watcher program from S03 also gets to read a few more facts: whether a call has been settled and when its time ends, and the state a goal had before a budget pause. No amounts, no text. It may also start the work again for a goal that is already closed, only to record the money of a call that was still open. Your dated section covers both."

   The other seven are accurate:
   - P2 to P5 as in §1.
   - P6 now names the grant row.
   - P7 states the compensating control and the edge that does not exist.
   - P8 states 4 of 8 and the new job.

### 2.3 Residuals I accept, as the design states them

- **§23 item 7:** without a Temporal login, a local program can settle a reserved call before it is claimed (`not_started`, nothing charged, no attempt), and so hold a goal back. It cannot charge, end or repeat a running call any more. Accepted until OPEN-04 (S10).
- **§23 item 13 and §14:** a taken-over agent process can hold a claim open, because its role's time limits can be changed by the session itself, and hold back single goals. No money is released, and `settlement_missing` reports it. Accepted, as part of the agent-takeover case of SR-133.
- **§23 item 12:** a lost agent process delays its goal by up to 150 s. This is the price of SR-134.

### 2.4 Findings

| ID | Severity | Finding | Required | When |
|---|---|---|---|---|
| **SR-139** | **medium**, until the root cause is known | **The S03 gate failed on `main` `f8027e0`.** The push run 52127071821, job "S03 gate", failed in `test_w9_an_outage_quarantines_nothing[frozen]` (W9, row S03-SEC-32): `AssertionError: not within 120 s: every goal in planning with three steps`; `1 failed, 92 passed in 1445.44s`, against 1296 to 1326 s in the green runs. The safety assertions of the same test passed before it: no event quarantined, and ordered backoff pauses. Only the time to recover after a frozen Temporal failed. The same tree was green on `fcff033` and `5e86174`. An EXIT row of a signed gate is not reliably green, and the property it guards is "no goal is lost". A green re-run does not close this | The root cause, with the evidence: which goals were not planned, their states, the workflow and activity histories, the monitor's view, the timings. If it is a product defect: the fix and a regression test, before any S04 change to the workflow, activities or relay. If it is the test or the runner: a change that keeps the property; a longer bound only with the measured reason and my approval. The S03 job green again on `main` | **Before** S04 code in packages A8 and A9, and before the SR-131/CI-split change is merged (it changes the same gate stack) |
| **SR-140** | **medium** | **The monitor's new rights change an owner-approved section without saying so.** `S03-ratified.md` §2 (D-27) lists the monitor's columns exactly. The design adds columns and a new reason to start workflows (point 4). S04-P1 asks only about the agent role | The text of point 6 in S04-P1. The dated section covers both roles. Migration 0005 is written only after it | The S04-P1 text **now, before it reaches the owner**; the dated section before migration 0005 |

Next finding ID: SR-141.

### 2.5 What must be true before S04 code starts

- **Any package:** the S04-P1 text of point 6 is in what the owner sees.
- **Migration 0005 (A3):** point 2 is changed in the design; the owner's dated section covers the agent role and the monitor's new rights (SR-140).
- **Workflow, activities, relay and workers (A8, A9):** SR-139's root cause is reviewed by me, and any product fix is in.
- **The other packages** (A1, A2, A4 to A7, A10 to A13) may start now, against the design of sha256 `a8157dd7f4e7…` with point 2 applied.

## 3. The SR-131 change and the CI split, uncommitted on `claude/loving-feynman-dqvv4d` (2026-12-27)

What I reviewed: the working tree, 33 changed and 5 new files (the S04_* documents are not part of it). That is the CI agent's files plus the coordinator's two one-line edits. I wrote no code and no test.

### 3.1 What I ran (output seen; 1 process, `nice`)

| Command | Result |
|---|---|
| `pytest tests/ci/test_check_ports.py tests/ci/test_ci_test_parts.py tests/ci/test_gate_report.py tests/ci/test_gate_exclusions.py` | `318 passed in 22.56s` |
| `pytest tests/ci` | `1211 passed in 108.54s` |
| `check_ports.py` | `9 fixed port(s), 353 other file(s), this machine: 32768 to 60999, 0 finding(s)`, exit 0 |
| `check_compose_ports.py` | `6 configurations, 3 with a Temporal server, 0 finding(s)` |
| gate-s01 collection (`pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway --collect-only`) | `2460 tests collected`; the two new modules `94 tests collected` |
| `S01_REQUIRED_MODULES`, `S01_MIN_PASSED` imported | `61 2457` (HEAD: 59 modules) |
| 10 mutations of `check_ports.py` input, on a copy in my scratch directory | see 3.2 |
| `check_frozen_records.py`, `check_question_ids.py` | exit 0, 0 findings, after this section too |

**BLOCKED, not PASS:** gate-s01, gate-fi-base, gate-a07, W4 and the database suites. The gate scripts use the fixed project name `revenueos-gate`, which is the shared gate stack that I must not touch, and another agent is reproducing SR-139 on this machine. Alternative: the collection count above, and the hosted run of the pushed commit (3.6).

### 3.2 `check_ports.py`

- **What it catches** (mutation, then findings): a fixed port of 55441 in `test-ports.sh` gives 3. A `pg_port = 55441` in a test module gives 1. A URL with 55441 in `apps/` gives 2. Port 0 returned by a function gives 1. A `python3 -c` in a shell script that binds port 0 gives 1.
- **What slips through (0 findings each):**
  - (a) `57233` (a port of the developer's stack) or `40001` (an SQLSTATE) as a published port in `tests/fixtures/fi/docker-compose.fi.yml`. The exemptions `LOCAL_STACK` and `NO_PORTS` hold in every file, also in the files where "every number counts".
  - (b) Port 0 handed on by `yield` or through `os.environ`. Only `return` is looked at.
  - (c) `PG_SERVER = 55441` in a module under `tests/` outside `tests/fixtures/`, with no port word on the line or the line before.
  - No self-test covers (a) or (b).
- **Judgement.** The script says it is a guard against habit, not proof. A miss costs availability: a stack that cannot start fails closed, as SR-131 says. So this is SR-141 (low), not a blocker.
- **The machine check** reads `ip_local_port_range`, also on the hosted runner (`make scan-source` in job `static`). Good.

### 3.3 `free_test_port.py` and the race

- The port is tested with `bind` on 127.0.0.1, then closed, then used by another process. That is a time-of-check to time-of-use gap, and it cannot be closed without passing the socket itself.
- What makes it acceptable:
  - The draw is from 20000 to 24999. No system takes outgoing ports there (32768 to 60999 here; 49152 to 65535 on macOS and Windows). So in the gap only another listener can take the port. On this machine that means another test drawing at random from 5000 ports.
  - A taken port gives a bind error, and the stack fails closed.
  - The ports of the developer's stack and the gate are outside the range, so a draw cannot hit them.
- `bind` without `SO_REUSEADDR` also refuses a port in TIME_WAIT, and one that a listener on 0.0.0.0 holds. Good.
- The four places that took port 0 before now use it: `rotation_selftest.py`, `tests/security/_proc.py`, `tests/perf/baseline.py` and the FI fixture.
- No finding.

### 3.4 `run-with-env.sh`: 55433 read as 25433

- Only for `--stack gate`: `OLD_GATE_PG_PORT` (55433) becomes `GATE_PG_PORT` (25433), and the variable is exported before `docker compose --env-file` is called. Compose prefers the shell variable to the env file, so what is published and what the URLs say are the same port.
- The dev port 55432 is not mapped, so an `.env` cannot be steered from the gate stack to the developer's stack. `rotate_local_passwords.py` now refuses 25433 instead of 55433 for a disposable project, and still checks the port that is really published.
- No finding.
- **Operational note, not a finding:** after this change, `make … STACK=gate` on this machine recreates the shared project `revenueos-gate` on 25433. Coordinate this with the agent reproducing SR-139 before anyone runs it here.

### 3.5 Pins

- **gate-s01 floor 2361 to 2457.** The difference, 96, is the two new modules (70 + 24 = 94, matching the collection count) plus 2 new tests in `test_s03_source_checks.py`. That equals 2460 collected minus 3 exclusions. **Modules 59 to 61:** the two new modules are required. The floor rises by exactly the new tests. Nothing is lowered, and gate-fi's pins are unchanged.
- I did not see a gate-s01 run with 2457 passed (3.1, BLOCKED). The hosted run must show it.

### 3.6 `ci.yml`

- **Aggregate job `db-tests`.**
  - Its name is unchanged.
  - `needs: [db-tests-part]` with `if: ${{ always() }}`, and its one step runs `test "$PARTS" = success` on `needs.db-tests-part.result`. For a matrix job, that result is `success` only if every part succeeded.
  - A failed, cancelled or skipped part, or a cancelled run, makes the job red. `always()` keeps the job from being skipped, which GitHub would count as passed.
  - `test_ci_test_parts.py` runs the real step with `success`, `failure`, `cancelled`, `skipped` and empty, and pins `fail-fast: false` and that there is no `continue-on-error` anywhere.
  - Good.
- **The audit per part.**
  - Each part has its own runner, its own blank gate stack, and `make audit-superuser` over that stack's whole log, with `if: !cancelled()`, so the audit runs after a red suite too.
  - For the two parts without `persistence`/`api`, the stack would see no connection at all, and the audit would refuse with exit 2 ("positive control: no app TCP session").
  - The control is one connection as the **app** role at the end of `make test`. It cannot hide a superuser session, because the audit reports any such session regardless of other lines. It does not make a log with logging off pass, because its line would be missing. It shows that logging was on until the end.
  - The workers' and orchestrator's own throwaway clusters were not audited before either. So nothing is lost, and the audit is **not weakened**.
- **No suite lost or run twice.** `ALL_SUITES` holds the same six suites as before. The three parts (`contracts persistence api`, `workers`, `orchestrator qa`) partition them, and the test checks this against the Makefile. It also runs the real recipe with stand-ins for every part and checks:
  - the order of calls;
  - the migration steps only with persistence/api;
  - a red suite turns its part red and the other suites still run;
  - an unknown or empty `SUITES` is refused before anything runs.
  - `make test` without `SUITES` runs exactly what it ran before.
- **The coordinator's two edits.**
  - `A07_RLS_DESIGN.md:223` changes the port 55433 to 25433.
  - `S01_SECURITY_TEST_LIST.md:213` changes the jobs of S01-SEC-19 from `db-tests` to `db-tests-part`. That is accurate: the audit now runs there.
  - The frozen-records guard reports 0 findings, so neither line lies in a frozen record.

### 3.7 Findings

| ID | Severity | Finding | Required | When |
|---|---|---|---|---|
| **SR-141** | low | **`check_ports.py` lets three kinds of fixed or handed-on port through** (3.2): (a) the exemptions for the developer's ports and for SQLSTATE numbers hold in test fixtures too; (b) port 0 handed on by `yield` or the environment; (c) a bare number in a test module without a port word near it. (a) and (b) have no self-test | Exemptions only where they belong (the developer's compose file, `.env.example`, README; SQLSTATEs not on a published-port line). `yield`, assignment to `os.environ` or to an attribute treated like `return`. A self-test for each. (c) may stay, written down as a limit | Before the S04 gate; it does not block this commit |

Next finding ID: SR-142.

### 3.8 Verdict

- **Commit and push to `claude/loving-feynman-dqvv4d` now: yes.**
- **Merge waits for:**
  - SR-139 (§2.4);
  - a hosted run of the pushed commit, with all three parts and `db-tests` green and gate-s01 showing at least 2457 passed in 61 modules;
  - nothing else from me.
- SR-131 (S03 review) closes with that green run.

## 4. Design §14 and probe N: the rule of "open" and the two tables of rights (2026-12-27)

What I reviewed: `docs/architecture/S04_PLANNER_DESIGN.md`, sha256 `e7f2b960510389f075d15bf63e07ad4d0eb95efc0974f1b7483952d3880cc8d9`, §14 and §19 N. I did not repeat the probe.

### 4.1 The rule of "open": confirmed

- The design applies variant (b): no right on `usage_settlements`; probe N case 0 shows `f|f` and permission denied.
- It adds a stricter rule: the run is open only while its end time is ahead, and there is no `model_calls` row that is finished, written by a settlement, or older than 150 s. That is stricter than the end time alone, which I allowed. N cases 1, 3 and 8 show the difference: with the end time alone, a settled run's goal text stays readable; with the rule, nothing is readable.
- A settled run can never be claimed, for three reasons:
  - `settle_run` writes the `model_calls` row in the settlement's transaction;
  - the foreign key `settlement_has_a_call` refuses a settlement without one (N case 7);
  - the primary key refuses a second row, also under REPEATABLE READ (N case 5).
- **Confirmed.** S04-P1 can keep its sentence without "and for some minutes afterwards".
- **REPEATABLE READ** lets a session that has already taken a snapshot keep reading until the end time. It shows only rows committed while the run was open, which that session could read then anyway. Not a weakness.

### 4.2 Agent role, column by column (the text of the dated section)

| Table | Columns | Judgement |
|---|---|---|
| `agent_runs` | key, `agent`, `agent_version`, `model_id`, `prompt_revision`, `release_hash`, `expires_at` | Right. No reserved amount or estimate |
| `goals` | `id`, `tenant_id`, `status`, `deadline`, `goal_type`, `goal_spec`, `original_intent` | Right. No creator, no `requested_roles`. `goal_spec` carries the customer's own limit, which §14 states. `original_intent` is free text from a person; it belongs in SR-138's data map |
| `tenants` | `id`, `status` | Right. No `effect_lock` |
| `goal_plans` | `tenant_id`, `goal_id`, `plan_no`, `plan` | Right. Read only; plans are stored by `use_run` in the app role |
| `tool_calls` | key, `tool`, `arguments`, `result` | Accepted for goals with an open run. **Not probed** (the prototype had no such table). `result` goes into SR-138's data map |
| `model_calls` SELECT | key, `claimed_by`, `started_at`, `finished_at` | Needed: the policy on `agent_runs` reads these columns as the agent. But `claimed_by` = settlement tells that a call was settled without a claim (`not_started`), so "No outcome" in §14 is not quite true (SR-142 b) |
| `model_calls` INSERT | key, `claimed_by` | Right. `started_at` is not in the list, so it takes its default and the agent cannot extend its 150 s |
| `model_calls` UPDATE | `finished_at`, `outcome`, `refusal_code`, `tokens_in`, `tokens_out`, `answer` | Accepted, with a condition. The agent chooses the value of `finished_at`, and "finished" and "once" depend on it (SR-142 a). Token counts as in SR-137 |

- "It never sees" and "no other right, no DELETE" match the table.
- **Not in the text:** EXECUTE on functions, TEMP on the database, large objects and the like. The role catalog (`role_catalog.py`, which already pins every right of each role and of PUBLIC) must get the agent role with the same equality test as the monitor. That makes "no other right" testable.

### 4.3 Watcher, column by column

| Table | New columns | Judgement |
|---|---|---|
| `goals` | `interrupted_status` | Right, for `budget_pause_state_invalid`; a status, not text |
| `usage_settlements` | key, `outcome`, `created_at` | Right, for `cost_overrun` (outcome `overrun`) and `settlement_missing`. No amount |
| `agent_runs` | key, `expires_at` | Right, for `settlement_missing` |

- `budget_pause_overdue` needs no new column.
- N case 10 shows the monitor refused on `model_calls`, `goal_plans`, `used_minor`, `original_intent`, and on INSERT, UPDATE and DELETE.
- The new reason to start work (settle-only workflow for a closed goal 15 min after the end time; none with a quarantined event) is in the text.
- **SR-140's content is complete.**

### 4.4 Findings

| ID | Severity | Finding | Required | When |
|---|---|---|---|---|
| **SR-142** | low | **Three conditions of the rule of "open" that §14 does not state.** (a) The UPDATE right on `finished_at` lets the agent choose its value. "Once" and "finished" hold only if the policy pins them. (b) `model_calls` is readable for 450 s after `started_at`, a constant separate from the end time. If the end time is ever longer than this window, a settled row becomes invisible while the end time is ahead, and the settled goal is readable again. Also, "No outcome" in §14 is not quite true, because `claimed_by` = settlement tells the outcome `not_started`. (c) The shorter column lists of §14 and the row policy of `tool_calls` were not probed (§19 N, last line) | (a) UPDATE `USING finished_at IS NULL AND claimed_by = 'agent' AND started_at > clock_timestamp() - 150 s`, `WITH CHECK finished_at IS NOT NULL AND finished_at BETWEEN started_at AND clock_timestamp() AND outcome IS NOT NULL`; negative tests for a second update, `finished_at` NULL or in the future, and an update after 150 s. (b) A test that the window is at least the end time minus the reservation (or the window derived from the run's `expires_at`). §14 to say "whether a call was claimed or closed by a settlement; no other outcome". (c) Rows of S04-SEC-15 (EXIT), column by column per table, including `tool_calls`, and the role catalog entry (4.2) | (b) wording in the text the owner signs; the rest in migration 0005 and its tests |

Next finding ID: SR-143.

### 4.5 Status

- **SR-133** closes when the owner's dated section is signed with the agent table of §14, its wording corrected as in SR-142 (b).
- **SR-140** closes when the owner's dated section is signed with the watcher table and the new start reason of §14.
- The owner's answer decides; an agent's report does not close either.
- **Migration 0005 (A3)** may be written after that section, with SR-142 (a) to (c) in it and its tests.

## 5. The S04 decision record, ADR-014, the status lines of ADR-010 and ADR-011, and Q-180 to Q-186 (2026-12-27)

What I reviewed (uncommitted):

| File | sha256 |
|---|---|
| `docs/decisions/S04-ratified.md` | `3d777d00c8505a7517052e3dfe9c260e1eb48f9daa5a2d8b255bd7a4d506b2de` |
| `docs/architecture/adr-014-planner-details-s04.md` | `fdd5c18dfb3951363e7feda438d348d48f3ab5f7785f3deb82f7857cf8f5f6e5` |

I also read the diffs of `adr-010`, `adr-011` and `ADR_QUESTIONS.md`, against the design of sha256 `e7f2b960…`, §14 and §22. Both guards: frozen-records `123 record(s) checked, 0 finding(s)`; question IDs `186 registered, highest Q-186, … 0 finding(s)`.

### 5.1 §2 against design §14, column by column

- **Agent role.** All eight rows match §14 exactly: tables, rights, columns and rows. The rule of "open" is word for word the same. "Member of no role, and no role a member of it" is stricter than §14, which is good.
- **SR-142 (b) wording:** the agent can see, "for up to 450 s, that a call was closed by a settlement without having been started". That is the wording I asked for.
- **Takeover:** the takeover sentence states the residual of §14 and §4.1.
- **Watcher.** The three added columns match §14. The new start reason, with no start for a quarantined event, matches too.
- **One difference:** §2.1 leaves out the role's statement, lock and idle limits (15 s, 5 s, 15 s). These are defaults that a session can change, not rights, so §14 still governs them. No correction needed. Adding them in one line would make the section complete.

### 5.2 Is anything attributed to the owner that they did not say?

- **Wording.** The column "What the owner was asked" follows the texts of §22 (P1 with my addition, P2 to P8) closely. The record says plainly that the owner was not shown the column "Rule for the work" or the tables of §2, and that §2 is in force only with the owner's approving review. That matches S03-ratified §2.
- **D-61.** Its words "with their plan, tool results and the customer's spending limit" go beyond §22 P1. The record says they come from a later note to the owner. I cannot see the chat, so I take this from the record.
- **ADR-014 overstates my role.** Its line "Deciders" names the security reviewer. I review and decide nothing (D-07). **Correction:** move me to a line "Reviewed by: Security reviewer (`S04_SECURITY_REVIEW.md` §1 to §5)".
- **ADR status lines.** ADR-010 and ADR-011 change their status line from "Proposed" to "Accepted (D-66 …)". They are not frozen records (guard 0 findings), and D-66 says exactly this. ADR-005 and ADR-007 stay as they are, because they are frozen. ADR-014 records their acceptance instead. Correct.
- **Questions.** Q-180 to Q-186 each point to their ruling. Q-173 is extended by D-67. The next free ID is Q-187.

### 5.3 SR-133 and SR-140

- **SR-133 (agent role scope): closed, in effect with the owner's approving review of the pull request that carries §2.** The text is the scope I required. Its remaining conditions are SR-142 (a) and (c), which belong in migration 0005 and its tests.
- **SR-140 (monitor's new rights without the owner's section): closed, with the same effect date.** The owner was asked with the corrected P1, and §2.2 lists the columns and the start reason.

No new finding. Next finding ID: SR-143.

### 5.4 Verdict

- **Corrections before commit:** ADR-014 "Deciders" (5.2). Optionally, the role's time limits in §2.1.
- **Migration 0005 (A3) may now be written.** Conditions:
  - It is tested only on throwaway databases.
  - The role is not created in the owner's local database, and nothing is applied to `revenueos-local`, before the approving review.
  - It includes SR-142 (a) to (c) and the role-catalog entry for `revenueos_agent` (4.2).
- **A8 and A9 still wait for SR-139.**

## 6. The first S04 code (A1, A2, D-67) and two rulings for A4 and A5 (2026-12-27)

What I reviewed: the uncommitted tree on top of `766a84b`, only the parts named for A1, A2 and D-67. I did not review migration 0005 (A3), A10's files, or anything else in the tree. Design now sha256 `a40cdd5d…`; its changes record the rulings and four contract details. I wrote no code; my test list is now v0.4 (below).

### 6.1 What I ran (output seen; 1 process, `nice`)

| Command | Result |
|---|---|
| `pytest packages/contracts/tests` | `2695 passed` |
| `pytest tests/contract tests/security/unit/test_s04_answers.py tests/ci/test_gate_exclusions.py tests/ci/test_s04_source_checks.py` | `2 failed, 1001 passed`. The two: `test_the_cost_of_reported_tokens[over the estimate]` and `[far over]` (6.4) |
| tests of `packages/usage`, `policy`, `agents`; `apps/workers/tests/test_commands.py` | `1 passed` ×3; `12 passed` |
| `check_model_sdk.py` / `check_imports.py` / `check_ports.py` | 0 findings each (75 locked packages; 159 files; 12 fixed ports) |
| `uv.lock`, third-party packages of `HEAD` and of the tree, name, version, source and every hash | 67 and 67, identical. The claim holds; only the three new workspace members are added |
| 58 plan answers, 14 step answers, 5 limit cases of my own against `read_plan_answer`, `read_step_answer`, `check_plan_limits` | see 6.2 |
| 16 cases against `decide_goal_command` with `budget_remaining_minor` | see 6.2 |
| frozen-records, question IDs | `125 record(s) checked, 0 finding(s)`; `186 registered … 0 finding(s)`, after this section too |

### 6.2 A2: the validator and the command decision

- **Plan answers.** Each of these gives `schema`: an extra field anywhere (`owner`, `budget_minor`, `timeout_s`, a note on `cannot_plan`), the director as a task's agent, a wrongly cased agent or kind, `max_calls` as true, as a string, as 0 or as 4, a duplicate dependency, tool or question, task 0, 13 tasks, no task, empty evidence, an unknown tool, an invalid NUL in a string.
- Gives `number_form`: `2.0`, `1e0`, `-0`, `NaN`, 2^66. Gives `duplicate_key`, `too_deep` (9 levels; brackets inside a string do not count), `too_large` (16,385 bytes; 16,384 accepted). Gives `not_json`: a BOM, trailing text, a list, a str, None, invalid UTF-8, a lone surrogate.
- Self and forward dependencies give `dependency_order`, gaps and repeats `task_numbers`, a chain of 5 `plan_too_deep` (4 accepted), `read_synthetic_accounts` for `qualification` `tool_not_allowed`. A `\u0072esearch` escape is accepted as `research`, which is the same value.
- **Step answers.** An extra field (`summary`, `tenant_id`, `goal_id`), arguments of the other tool, no arguments, `limit` 21, true or missing, an unknown tool, a plan → `schema`; 4,097 bytes → `too_large`.
- **Limits.** A plan of 4 chained tasks with 3 calls each costs 4,920 paise and 1,800 s: 4,920 and 1,801 s fit; 4,919 → `budget_exceeds_goal`; 1,800 s → `deadline_too_short`; 0 and −1 remaining → refused.
- **Resume from `paused_budget` (D-63):** 410 paise → applied to the stored state; 409 and 0 → `budget_not_available`; no amount → refused; a stored state of `blocked`, none or `PLANNING` → `invalid_previous_state` with the alert; 7 days → `auto_cancel_due`, 1 µs before → applied; −1, `True`, `410.0` → an exception (fail closed, the caller answers with an error and changes nothing). Cancel always applies; pause is refused.
- **D-65:** `goal.failed` from `running` and `blocked`, never from `paused_budget`. The events of 0.6.0 carry no amount, plan or cap; `goal.budget_paused` does not say which cap. `ModelCallInput` holds IDs only.
- **D-64:** `remaining_budget_minor` still takes three values, and the docstrings say "three limits". The goal's value must be `min(50 000, max_model_spend_minor)` minus what the goal spent (design §5). That is A4's; SPEND-02 now names the request's limit as the lowest.
- **No finding in A2.**

### 6.3 A1 and D-67

- **The three packages** are skeletons with exact pins. `revenueos_agents` may be imported only by `apps/workers`, and may use only `temporalio.activity` and `temporalio.exceptions`; usage and policy do not import each other. `check_model_sdk.py` looks at the lock file, every `pyproject.toml`, requirement files and every import, `import_module` and `__import__` included. It knows names only, and says so.
- **`agent_worker`** without its module says `startup_refused:not_built` and exits 2.
- **Fourth part `agents` (`usage policy agents`):** it has no database suite, so the control connection of §3.6 applies.
- **`gate-fi-s04`:** a part without a module fails before anything starts, so it stays red until there are crash tests. This fails closed.
- **D-67:** `tests/gate_exclusions.toml` cites D-67 word for word; the stage is `S04`; the expiry starts at `S05_GATE.md` (`EXPIRES_AT_STAGE = 5`); the extensions are kept in one tuple. That is D-67 exactly.
- **No finding.**

### 6.4 Ruling 1: false token counts, and the version with `MAX_PLAUSIBLE_TOKENS_*`

- The version in the tree: `MAX_PLAUSIBLE_TOKENS_IN` = 24,576 (instructions plus context bytes) and `MAX_PLAUSIBLE_TOKENS_OUT` = 16,384 (`MAX_ANSWER_BYTES`). Above either, `model_cost_minor` returns `None`; `settle` then says `unknown` and charges the estimate of 410 paise. Good: the bounds are constants of the contract, not numbers the agent process reports.
- **But a taken-over agent process can still spend faster than its reserved calls allow.** The estimate is the price of 24,576 in and **4,096** out (`MAX_OUTPUT_TOKENS`, the limit of the request). The plausible maximum lets out be 16,384, so a false count within it costs up to 902 paise: 2.2 times the reservation, charged in full as `overrun`, also past the tenant-day and month caps. Each overrun pauses its goal, so the excess is at most 492 paise for each goal with an open run. That is bounded, but it is not "no faster than reserved". **SR-143.**
- **What I rule.** The rule: **the cost of the largest plausible counts equals the estimate, and a test pins that.** Then no reported count can make a call cost more than its reservation:
  - Either `MAX_PLAUSIBLE_TOKENS_OUT` = `MAX_OUTPUT_TOKENS` (a model cannot return more tokens than the request allows; the mock must then count its tokens so that its largest answer stays within 4,096),
  - or the estimate is raised to the price of the plausible maxima (902 paise). That halves the number of calls a cap allows, but it changes nothing else.
  - I prefer the first.
  - `overrun` then remains only as the guard against a change of prices or bounds, which CI pins.
  - Counts that are too low are SR-137 (accepted for S04).
- **The other ways I looked at are no faster:**
  - `unknown` charges exactly the reservation.
  - A claim never made costs nothing (`not_started`).
  - The agent role cannot reserve.
  - **Condition for A4 and A5:** every charged call of a phase counts toward a fixed bound (`MAX_COUNTED_ATTEMPTS` or another constant), so that outcomes the agent can choose (`model_error`, `model_timeout`) cannot make the workflow reserve without end.
- **The two red QA cases** expect the old behaviour (25,000 in charged as 414, 10^9 in as 10^7). They are expectations from before the change, not a defect of the code. QA updates them, to the rule above.

### 6.5 Ruling 2: `goal.read` for the two specialists

- **Agreed in substance:** `goal.read` for `research` and `qualification`, only for the goal of their own run.
- The matrix of `CAPABILITY_POLICY.md` §4 already gives the agent principal `goal.read` (S). D-61 lets the AI part read the goals with an open run. The tool reads only the goal of the run, which the gateway finds in the database.
- **I cannot add it to `CAPABILITY_POLICY.md`:** that file is a frozen S00 deliverable (`FROZEN.toml`, S01-ratified §8.6). The ruling stands here instead, and in row S04-SEC-12 of the test list (v0.4), with its negative cases. The release file in `packages/policy` carries the right. §7 of the frozen file stays as it is. The S04 gate record must name this ruling as the one place where the S04 rights go beyond §7.

### 6.6 Findings

| ID | Severity | Finding | Required | When |
|---|---|---|---|---|
| **SR-143** | medium | **A false token count can charge up to 2.2 times the reservation** (6.4): the plausible output bound is 16,384, the estimate is priced at 4,096. One taken-over agent process can push the tenant-day and month counters past their caps by up to 492 paise per goal with an open run | The cost of the plausible maxima equals `MODEL_CALL_ESTIMATE_MINOR`, pinned by a test, preferably `MAX_PLAUSIBLE_TOKENS_OUT = MAX_OUTPUT_TOKENS`. Every charged call of a phase counts toward a fixed bound. SPEND-01 v0.4 | Before A4 and A5 are finished |

Next finding ID: SR-144.

### 6.7 Verdict

- **A1: may be committed now.**
- **D-67: may be committed now.**
- **A2: may be committed together with QA's update of the two cases in 6.4.** Committing it without the update would leave gate-s01 red. The fix of SR-143 may come in the same commit or before A4 and A5 are finished.
- **The four orchestrator tests that contradict D-65:**
  - Mark them `pytest.mark.xfail(strict=True, reason="D-65: deadline also from running and blocked; A8")`, and name them by node ID in the commit message.
  - With `strict`, they turn red the moment A8 makes them pass, so the marker cannot be forgotten.
  - Do not skip them, delete them or change what they assert before A8. They are never counted as passed.
  - The merge needs them without the marker.
- **Test list v0.4:** sha256 `f7cea75cb33ef0912361e83f8abf8fdd810119521dfbf5c1cf2b534d5d661182`.

## 7. A10 and SR-141; the bound for charged calls (2026-12-27)

What I reviewed (uncommitted, on top of `9cb01f4`): `Makefile`, `ci.yml`, `gate-fi.sh`, `test-ports.sh`, `tests/README.md`, and in `tests/ci` the files `check_spend_caps.py`, `check_model_sdk.py`, `check_imports.py`, `check_ports.py`, `check_gate_report.py`, `test_s04_source_checks.py`, `test_check_ports.py`, `test_gate_report.py`, `test_ci_test_parts.py`. For the bound, the design of sha256 `9af0cf4b…`, §5.5.

### 7.1 What I ran (output seen; 1 process, `nice`)

| Command | Result |
|---|---|
| `pytest tests/ci` | `1475 passed in 156.89s` |
| `check_ports`, `check_spend_caps`, `check_model_sdk`, `check_imports`, `check_compose_ports` | 0 findings each |
| gate-s01 collection | `3299 tests collected`; required modules 64, floor 3139 |
| my earlier `check_ports` mutations, and 3 new ones, on a copy | see 7.2 |
| 6 mutations of `check_spend_caps` input, on a copy | see 7.3 |
| frozen-records, question IDs | 0 findings each, after this section too |

### 7.2 SR-141: closed

- **(a) and (b) are fixed.** The mutations that slipped through in §3.2 now give a finding each:
  - `40001` and `57233` published in an FI compose fixture;
  - port 0 handed on by `yield` and through `os.environ`.
- The self-tests cover yield, a name, the environment (also `update`, `setdefault`, `monkeypatch.setenv`), attributes and `setattr`, and a class that closes its socket.
- **(c) is written down as a limit** in the docstring, with a test that says when to remove that sentence.
- **One more limit, not a reason to keep SR-141 open:** a port handed on as an argument (`subprocess.run([... "--port", str(p)])`) and a URL with a port of the developer's stack in a test module are not seen. The first should be added to the list of known limits. A miss still gives a stack that does not start, never a wrong result.

### 7.3 A10

- **`check_spend_caps.py`** checks the right things:
  - the three numbers, once, at the top level of the module;
  - no other binding of those names in shipped code;
  - no text containing `SPEND_CAP`;
  - no API path about caps.
- **Two ways round that its rule ("nothing but the source can change them") does not catch, 0 findings each:**
  - a lower-case settings field `spend_cap_per_goal_minor: int = …`. A pydantic settings class reads that from the environment variable `SPEND_CAP_PER_GOAL_MINOR` regardless of case, which is the honest mistake this check exists for;
  - a keyword argument named like a cap (`spend_caps.__dict__.update(SPEND_CAP_PER_GOAL_MINOR=1)`).
  - **SR-144 (low).** An aliased import and an environment variable under another name are out of reach of a text check; SPEND-07 tests behaviour.
- **`check_model_sdk.py`, imports, the fourth part:** as in §6.3.
- **`gate-fi-s04`:** red with no module (`fi-modules` exits 1 and the report fails). `FI_MIN_PASSED["s04"] = 0` is a placeholder that the first module must raise; I review the pin then.
- **The S04 ports** are 25443, 28105 and 28106, inside 25000 to 29999.
- **Pins:**
  - The floor 3139 follows from the derivation in `check_gate_report.py`: 2457 + 115 for A1, then +567 for A10, SR-141, QA and the contract tests. Each module count matches the collection, except that QA's module now collects 399 against 395 in the derivation.
  - The tree collects 3299 tests, so the floor leaves 157 tests of slack, because other packages are still changing. A floor below the count is allowed. But 157 tests could disappear without the gate noticing.
  - **Condition, not a finding:** re-pin the floor to the counted run before the S04 gate and at each package commit that adds required modules.

### 7.4 The bound for charged calls (§5.5)

- **The argument is right.** The agent role cannot write `goals`; only `goal_writes.py` sets `status_entered_at`. Of the transitions the agent side can bring about:
  - `planning → running` happens once and opens other phases;
  - `→ blocked` and `→ paused_budget` lead to states with no call, which only a person can leave;
  - a tenant suspension changes no goal row, so it resets nothing.
- `created_at` (`clock_timestamp()`) against `status_entered_at` (transaction start) errs towards one call too many in the old state, never one too few.
- With `stopped`, `model_error` and a cost of 0 now counted, no outcome the agent side can choose makes reservations go on.
- **The limits that remain are wanted:**
  - a person's resume gives 5 new calls;
  - `not_started` (no claim) costs nothing and only delays the goal, which §2.3 accepts;
  - the total over all phases (up to 36 task phases × 5) is limited by the goal's cap, which is at most 121 calls of 410 paise.
- **Conditions for A4 and A8, each with a test:**
  - (1) the count includes runs that are not yet settled, or `reserve` refuses while a run of the phase is open;
  - (2) every transition sets `status_entered_at`, and no other write touches it;
  - (3) `MAX_CALLS_PER_PHASE` is a pinned constant;
  - (4) a later system path back from `blocked` or `paused_budget` reopens this ruling, as the design says.

### 7.5 Findings

| ID | Severity | Finding | Required | When |
|---|---|---|---|---|
| **SR-144** | low | **`check_spend_caps.py` misses a lower-case settings field and a keyword argument named like a cap** (7.3). The first is exactly the configurable cap the check is meant to prevent | Names compared case-insensitively (`spend_cap_…`), and `ast.keyword` names treated as bindings; a self-test for each | Before the S04 gate; does not block the commit |

SR-141 is closed. Next finding ID: SR-145.

### 7.6 Verdict

- **A10 and the SR-141 fix may be committed now.**
- `gate-fi-s04` stays red until its first module, on purpose.
- The floor is re-pinned to the counted run before the S04 gate.

## 8. Migration 0005 (A3), with the one-zone indexes (2026-12-27)

What I reviewed (uncommitted):
- `0005_s04_planner.py`: first sha256 `18a0a1a5…`, then `88385dad…`, which adds the two indexes;
- `effect_guard.py`, `role_catalog.py`, `catalog.py`, `migrations/env.py`;
- the S04 test kits and tests;
- `s04-operator.sh` and the changed operator and rotation scripts;
- `check_migrations.py`.

Measured against S04-ratified §2, design §14 and §16, and SR-142.

### 8.1 What I ran (output seen; `taskset -c 0,1`; own throwaway projects, removed)

| Command | Result |
|---|---|
| A throwaway stack (`revenueos-s02test-bd494b5743`, then `-a4336a1d2f`, random ports), the three operator steps, `migrate upgrade head`, step B | version `0005`; the live catalog below, the same on both shas |
| 60 statements as agent, app and monitor on that database | 8.3 |
| 12 counter rows in 7 zones on the second database | 8.5 |
| `pytest packages/persistence/tests/test_s04_agent_db.py` (its own throwaway stack) | `138 passed in 174.17s` |
| `check_migrations.py` | `7 file(s) scanned, 0 finding(s)` |
| Both stacks of mine afterwards | no container, no volume left. Two other `s02test` projects running on this machine are not mine; I did not touch them |

**Not run by me:** `test_effect_guard_db.py` and the rest of the persistence suite (they need the gate stack's URLs), and the security, acceptance, FI, API, worker and orchestrator suites, as the author says. Their results belong to the hosted run.

### 8.2 Rights read from the live catalog, against S04-ratified §2

- **`revenueos_agent`:**
  - LOGIN only (no SUPERUSER, CREATEROLE, CREATEDB, REPLICATION, BYPASSRLS, INHERIT), connection limit 5, `statement_timeout=15s`, `lock_timeout=5s`, `idle_in_transaction_session_timeout=15s`;
  - no membership in either direction; no table-level right;
  - column rights exactly as §2.1: `agent_runs` 10 columns; `goals` 7; `tenants` `id, status`; `goal_plans` 4; `tool_calls` 7; `model_calls` SELECT 7, INSERT key + `claimed_by`, UPDATE the 6 finishing columns;
  - no EXECUTE on any function outside `pg_catalog`, no `lo_*`, no TEMP, no CREATE.
  - It can CONNECT to `revenueos` as well. That is harmless, because the same policies hold there. Noted only.
- **`revenueos_monitor`:** the S03 columns plus `goals.interrupted_status`, `usage_settlements` (key, `outcome`, `created_at`), `agent_runs` (key, `expires_at`). Read-only by default; INSERT is refused. §2.2 exactly.
- **No other role has any right on the eight new tables.**
- **All eight have RLS enabled and forced.** There is no SECURITY DEFINER function and no trigger.
- **Policies:**
  - a tenant policy on seven tables;
  - `spend_months` only for the app;
  - six restrictive policies for the agent (open run; recent calls; claim; once);
  - three for the monitor on each of its new tables.
- **App role:**
  - `agent_runs` INSERT without `expires_at` and `created_at`; `model_calls` INSERT only key + `claimed_by`;
  - counters: INSERT of the key, UPDATE of `used_minor` only;
  - `tenants` UPDATE of `effect_lock` only, and `CHECK (NOT effect_lock)` holds;
  - no UPDATE or DELETE on the other new tables.
  - **But** `usage_settlements`, `goal_plans`, `tool_calls` and `policy_decisions` are granted at table level, so the app role **can write `created_at`** there (SR-145).

### 8.3 Behaviour (the 60 statements; each committed only where named)

- **The agent sees:**
  - the goal with an open run, and not a goal of the same tenant without one;
  - nothing of tenant A with tenant B set, and nothing without a tenant setting;
  - after its finish, neither the goal nor the run, only the key of the call;
  - a settled run without a claim is closed and cannot be claimed;
  - `requested_roles`, `estimate_minor`, `answer`, `usage_settlements` and `spend_days` → permission denied.
- **Claims:**
  - as `settlement` → policy;
  - a run of B with tenant A set → policy;
  - writing `started_at` → permission denied (the app role too, and `expires_at` for the app role);
  - a second claim → `model_calls_pkey`.
- **Finish (SR-142 a):**
  - `finished_at` an hour ahead, or before the start → policy `model_calls_agent_once`;
  - an update of the tokens alone → policy;
  - `started_at` or `claimed_by` → denied;
  - the proper finish → 1 row, a second finish → 0 rows. DELETE, SET ROLE and TEMP → denied.
- **Settlements:**
  - `not_started` charging 410, or `stopped` charging 9 → `usage_settlements_charge_rule`;
  - a false reserved amount → the foreign key.
  - `allow` at R1 and a run with the right `outbound.send` → CHECK. `spend_months` with an amount, or a change of `window_start` → denied.
- **SR-142 (b):**
  - a call's row stays visible for 450 s after `started_at`;
  - `started_at` ≥ the run's `created_at` (defaults only, and no runtime role can write either);
  - `expires_at` ≤ `created_at` + 450 s by CHECK.
  - So a row can disappear only after its run has ended. The window and the end time come from one constant, and a test compares them with the contract.
- **SR-142 (c):** the column lists are read live (8.2) and the test module covers them. **SR-142 is closed.**

### 8.4 Rulings on the author's departures

1. **No runtime role writes `started_at`, `created_at` or `expires_at` of runs and calls.** Accepted; stricter. The same principle should hold for the four tables of SR-145.
2. **Extra CHECKs:**
   - `not_started` charges 0, `unknown` and `stopped` the full reservation;
   - `allow` only for R0 with tool, tier and hash;
   - rights only `goal.read` and `evidence.read` (§6.5).
   - Accepted; each is a restrictive default. Charging `stopped` in full errs towards the caps.
3. **JSON limits of 24,576 and 6,144** for the stored text, because `jsonb::text` adds a space after each comma and colon (at most 1.5 times for integers-only JSON; escapes only shrink).
   - Accepted as a backstop, **with a condition for A4/A5:** the agent role can store any object up to that size as a `valid` answer, free text included (8.3: `{"note": "…"}` was accepted with `outcome='valid'`).
   - So `use_run` must read the stored value through `read_plan_answer` / `read_step_answer` again, on its compact serialization with the program's byte limits, and never trust `outcome = 'valid'`.
   - A stored value it refuses is never logged or shown. The design says the first; a test must show both.
4. **More downgrade refusals:** accepted. Spent money and new states never disappear silently.
5. **Column name `decision_phase`:** accepted.
6. **`rls_catalog_problems` stricter:** accepted.

### 8.5 The one-zone indexes (A7's point): SR-146

- **The problem is real.** With different `REVENUEOS_SPEND_WINDOW_TZ`, two processes count one calendar window in two rows, and each can fill its row up to the cap. Q-87 allows one zone per deployment, not one per process. **SR-146 (medium).**
- **Tried on the live database:**
  - Month 2027-01 in Kolkata, then in UTC, Kiritimati (+14) or Pago Pago (−11) → `spend_months_one_zone`.
  - Honolulu's 2026-12 and Kolkata's 2027-02 → accepted.
  - Day 01-10 in Kolkata, then in UTC or Auckland (+13) → `spend_days_one_zone`.
  - **Honolulu's 01-09, which overlaps Kolkata's 01-10 for 15.5 h, → accepted.**
- So the day index alone does not stop overlap. The author's argument holds because **every reservation books the month row too, in the same transaction**: within a month, the first zone to book holds the month row, and a process of any other zone gets a unique violation at the month. The overlapping day pairs are refused there.
- **Residual:** at a month's start, if the zone that held the old month is not the one that creates the new month row, two rows are active for up to 26 h. The excess is bounded by what was left in the old row, and needs two zones configured. Accepted.
- **Conditions (A4, A7):**
  - (a) a unique violation at a counter is a refusal (nothing booked, no call, a distinct log line) and never a crash loop or a silent skip. With `ON CONFLICT` it must not name only the primary key in a way that turns the violation into "nothing to do".
  - (b) `remaining` and `window_closed` find the row by the index's normalised key, or notice a row of another zone, so that the API answers as `reserve` does. Otherwise the API says 202 and the goal can never run.
  - (c) a test with two zones at instants where they disagree on the date, and at a month's start.
- The reason is in the migration's comment. The index rests on "no zone that changes its clock today crosses −10:15 or +13:45". A test with the zones of the pinned `tzdata` should check that rule, so that a later tzdata update cannot break it silently.

### 8.6 The known race: a `valid` call beside an `unknown` settlement

- An agent's finishing update that passes its check just before 150 s but commits after `settle_run` has read the row leaves `model_calls.outcome='valid'` (with an answer and counts) beside `usage_settlements.outcome='unknown'`, charged the full reservation.
- **The settlement stands, and no reader of S04 is misled:**
  - `use_run` uses only answers settled `measured` (A5 ruling (d));
  - the monitor reads only settlements;
  - the agent sees neither.
- **Who could be misled:** a later report or audit that reads `model_calls` alone, as "the call was valid and used", or that adds up its token counts as spending.
- **Condition:** every reader of `model_calls.outcome`, the answer or the counts joins the settlement and treats only `measured` as used. A test of the race: valid call plus `unknown` settlement → answer not used, goal not advanced, full charge. SR-138's data map names the two tables together.

### 8.7 Findings

| ID | Severity | Finding | Required | When |
|---|---|---|---|---|
| **SR-145** | low | **The app role can write `created_at` of settlements, plans, tool calls and decisions** (table-level INSERT). The monitor reads `usage_settlements.created_at` (`cost_overrun` for 7 days); a back-dated row shortens that alert | INSERT by column list without `created_at` on those four tables, as for runs and calls; the catalog and `check_migrations.py` lists follow | Before the S04 gate; may be fixed in this commit |
| **SR-146** | medium | **Two zones counted one window twice** (8.5). Fixed in 0005 by the one-zone indexes, with a residual of up to 26 h at a month's start | Conditions (a) to (c) of 8.5, and the tzdata test | (a) and (b) in A4/A7 before they are committed; (c) and the tzdata test before the S04 gate |

SR-142 is closed. Next finding ID: SR-147.

### 8.8 Verdict

- **Migration 0005 (sha256 `88385dad…`) may be committed together with A10 and A5**, as the coordinator plans, once SR-145 is fixed or carried as written.
- It must not be applied to `revenueos-local`, and the role must not be created there before the owner's approving review; `s04-operator.sh` refuses this without the owner's own variable.
- The conditions of 8.4 (3), 8.5 and 8.6 go to A4, A5 and A7.

## 9. A4 `packages/usage`, and the one-writer rule for the S04 tables (2026-12-27)

What I reviewed (uncommitted):
- `ledger.py`, sha256 `741ee3be…`;
- `__init__.py` and the tests;
- the callers: `apps/api/.../store.py` (`remaining`, `window_closed`), and `orchestrator/activities.py` and `runs.py`;
- `check_one_writer.py`, working copy.

### 9.1 What I ran (output seen; `taskset -c 0,1`)

| Command | Result |
|---|---|
| `pytest packages/usage/tests` (its own throwaway stack `s04a4`, on migration 0005 `88385dad…`) | `123 passed in 102.56s`; afterwards no `s04a4` container left |
| `check_one_writer.py` (working copy) | **crashed**: `ValueError: zip() argument 2 is longer than argument 1`, exit 1 (9.6) |

The author's 37 faults were not run by me.

### 9.2 Lock order

- **`reserve`:**
  - its caller holds the goal (`FOR UPDATE`) and the tenant (`FOR SHARE`); its parameter is typed `LockedGoal`;
  - `_lock_goal` only confirms the goal lock;
  - then, as plain reads: the open run, the phase count and what the goal has used;
  - then the day row (insert, then `FOR UPDATE`), and the month row last.
- **`settle`:** goal, then the UPDATEs of day and month in the windows stored on the run. That is a subset of the same order, so there is no cycle.
- **`remaining` and `window_closed`:** only SELECTs, without `FOR`, after `_require_tenant`, so they take no lock.
- The order is **confirmed**. The race tests (50 reservations, reserve beside settle, claim beside settle, and "the month is not touched while the day is waited for") cover it.

### 9.3 `CallsUsedUp` as the fourth answer (the conditions of §7)

1. **A run of the goal that is still open** gives `Existing` before anything is counted. Met.
2. **Counted:** runs of the phase whose `created_at` ≥ `goals.status_entered_at`, for every outcome except `not_started`.
   - `created_at` is `clock_timestamp()` by default, and no runtime role can write it (8.2).
   - `status_entered_at` is set with `now()`, only in `goal_writes.py`.
   - A run made while a transition waited for the goal lock can count in the new state too. That errs towards the bound. Met.
3. **`MAX_CALLS_PER_PHASE`** comes from contracts and is pinned. Met. Running out of run numbers gives the same answer.
4. **The caller blocks the goal** with `model_not_available` (`activities.py`). The goal is not paused, so no person's resume restarts the count by mistake. Met.

Condition 4 of §7 (a later system path back from `blocked`) stays open.

### 9.4 A `valid` call beside an `unknown` settlement (8.6)

The two readers of S04 require `measured` and `valid`:
- `gateway._latest_answer`;
- `orchestrator/runs.py` (`_outcome`).

`runs.py` reads the stored step again through `canonical()` and `read_step_answer` (condition 8.4 (3), for the step). The condition of 8.6 is met for S04. The race test is still owed (QA or A8).

### 9.5 A process with the wrong zone: is a refusal at `reserve` enough?

- **For money, yes.**
  - `reserve` fails on `spend_days_one_zone` or `spend_months_one_zone` and books nothing; a test shows this for 3 zones and both rows.
  - The activity's `RetryPolicy` stops after 10 attempts, so there is no endless loop.
- **For a correct answer, no.**
  - In that process, `remaining` and `window_closed` find no row at their key and read 0 used.
  - The API answers 202 or allows a resume, and then the goal can never reserve.
  - It needs a wrongly configured process and costs nothing, so it is an availability defect, not a spending one.
- **Ruling:** condition 8.5 (a) is met for spending. These remain before the S04 gate (not blocking this commit):
  - The reads find the counter by the index's normalised key. If a row there has another `window_start`, they raise `LedgerError`, so the API fails closed instead of answering 202.
  - Alternatively, each process compares its zone with the one that holds the current month row when it starts, and refuses to start if they differ.
  - In either case, the unique violation is logged under its own fixed code, not as a generic failure.
  - SR-146 stays open for these and for 8.5 (c).

### 9.6 A count above the plausible maximum, and what A9 may use

- `model_cost_minor` returns `None` for a count above `MAX_PLAUSIBLE_TOKENS_*`. Settlement is then `unknown` with the full reservation, never more (SR-143).
- **A9 uses only the columns the monitor already has (S04-ratified §2.2):** `usage_settlements` key, `outcome = 'unknown'` and `created_at`.
  - An alert on `unknown` settlements per tenant and overall in a window covers lost calls and implausible counts together.
  - **No new right for the monitor:** not on `model_calls` (it holds the answer) and not on `charged_minor`.
- If the owner wants the two told apart, the way is a new settlement outcome, decided by the owner. That is a contract and migration change, so it needs a registered question. I have written no ID.

### 9.7 One-writer rule for the S04 tables (the coordinator's question)

- **Confirmed.** The `OWNERS` map in `check_one_writer.py` matches the 0005 grants and the code:
  - orchestrator: `goal_plans` INSERT;
  - usage: `agent_runs`, `usage_settlements` INSERT; `spend_days`, `spend_months` INSERT and UPDATE; `model_calls` INSERT (the settlement claim);
  - policy: `tool_calls`, `policy_decisions` INSERT;
  - agents: `model_calls` INSERT and UPDATE.
- Every other package, verb (DELETE, TRUNCATE, COPY, MERGE, `ON CONFLICT DO UPDATE`) or module, including `goal_writes.py`, is a finding.
- A package is matched by its exact first two path parts.
- The orchestrator's exception is `goal_operations` and `goal_plans`, INSERT only.
- **Corrections, required before commit:**
  1. **The check crashes** on every file text that holds no write. `zip(found, [...], strict=True)` gets lengths 0 and 1. The exit is 1 with a traceback, not the documented 0, 1 or 2. Fix: return early when nothing is found. Add a self-test: a file with only a SELECT exits 0.
  2. **`UPDATE tenants`** is a finding everywhere outside `seed.py`. Migration 0005 gives the app role UPDATE of `tenants.effect_lock` only so that it can take `FOR SHARE`; nothing may write it.
- **Recommended:** `ON CONFLICT DO NOTHING` only on `spend_*` and the settlement claim on `model_calls`. On the other S04 tables, a duplicate must raise. The code already does this.
- **Negative self-tests, each a finding:**
  - `apps/api` INSERT `agent_runs`;
  - orchestrator INSERT `tool_calls`;
  - orchestrator `goal_plans` with `DO UPDATE`;
  - policy INSERT `goal_plans`;
  - usage UPDATE `usage_settlements`;
  - usage DELETE `spend_days`;
  - agents UPDATE `agent_runs`;
  - `goal_writes.py` INSERT `model_calls`;
  - a table name in an f-string in usage;
  - `UPDATE tenants` in `apps/api`.
- **Positive self-tests:** each owner's own statement.

### 9.8 Findings and verdict

- No new finding. SR-146 stays open (9.5); SR-145 is unchanged. Next finding ID: SR-147.
- **A4 (`ledger.py` `741ee3be…`) may be committed** with 0005, A5 and A10, once these hold:
  - `check_one_writer.py` has corrections 1 and 2 and the self-tests of 9.7;
  - I have read the result again. Until then the one-writer part of A10 is **not** cleared.

## 10. SR-139 (W9) root cause and fix; a fifth test against D-65; A8 (2026-12-27)

### 10.1 What happened to A8, as the coordinator reports it

- At 17:19 the coordinator let the A8 author start, because the W9 patches do not touch `packages/orchestrator`.
- This went against my condition (§2, lines 135 and 201; §4, line 398): A8 and A9 wait until I have reviewed SR-139's root cause and any product fix is in.
- The coordinator has said it was not theirs to lift, and paused A8.
- When it stopped, its author reported this state:
  - written and uncommitted in `packages/orchestrator`: `activities.py`, `goal_workflow.py`, `runs.py` (new), one line each in `timers.py` and `__init__.py`, and test kits and tests;
  - the S03 histories replay on the new workflow: 19 passed;
  - activities: 183 passed and 3 failed (one is the test set-up; two are unexplained);
  - nothing committed relies on it.
- I have reviewed none of it. Recorded as reported; no finding, because nothing was committed.

### 10.2 What I read and ran

- **Read:**
  - the author's report (a39739d39000cd131);
  - `w9_product.patch` sha256 `37852149…e1`, `w9_tests.patch` `ab2e93d8…35` and `stop_race_test.patch` `2006eaa6…31` (hashes match the report; `git apply --check` of all three, in order, against the working tree on `9cb01f4`: applies);
  - the reproduction logs in their scratch folder, including the failure dump of a reproduced W9[frozen] failure on the old product.
- **Ran:**
  - `pytest apps/workers/tests/test_workers_unit.py` on a scratch copy of `HEAD` with `w9_product.patch` applied (imports checked to come from that copy): `141 passed in 53.94s`;
  - installed `temporalio`: 1.38.0.
- **Not run by me:** the FI and process tests of the patches, which need the FI stack; the machine's load is 7 to 10 on 4 cores. The author's numbers are below as theirs.

### 10.3 Root cause: established as a product defect

- **Mechanism:**
  - Temporal goes away after our `connect` and before the SDK worker's first call (describe namespace) is answered.
  - The SDK then raises `RuntimeError: Worker validation failed: …` after 30 s (frozen) or 6 to 10 s (killed).
  - `_work` treated that as fatal, so the process exited with 1 and nothing restarts it.
  - "worker connected" had already been logged.
- **The reproduction shows it** (old product, one worker started 0 to 500 ms late: 4 of 17 failed). The dump of one of the 4 shows:
  - the message and line of the hosted run (`not within 120 s: every goal in planning with three steps`);
  - the activity worker with exit code 1 after "worker connected";
  - all five goals `accepted` with `read_goal` pending at attempt 1;
  - an activity backlog of 5 and no activity poller.
  - That fits the mechanism and nothing else.
- **The link to the hosted failure is inferred, not proven.** The hosted log has no exit codes. It is accepted:
  - the symptom is the same;
  - the hosted run was slow (1445 s against 1296 to 1326 s), which widens the window;
  - the fix removes the mechanism;
  - the new failure dump (`why_not_planned`: exit codes, states, pending activities, pollers, outbox; secrets masked) will show a different cause if one remains.
- **The second hosted failure** (`test_a_stop_lets_the_running_transaction_end`) is a test race: the test took the workflow's short read of the goal for step 1. No transaction was cut. The corrected query (only transactions that have inserted their operation key) keeps the property.

### 10.4 The fix: right, with conditions

- **Fails closed:**
  - only the five "away" statuses at the first check are waited out; NotFound, PermissionDenied and every other text stay fatal (exit 1);
  - a changed SDK text falls back to the old fatal behaviour, not to waiting.
- **Logging:** "connected" is logged only after the same question, asked by us, is answered. A wait logs only the exception class, never the text (it can hold an address).
- **Stop:**
  - before the first answer, the worker task is cancelled instead of shut down, because a shutdown would wait up to 30 s;
  - **Accepted residual:** our answer can lag behind the SDK's own, so a stop could cancel an activity that has already started. Its transaction then rolls back, the operation key makes the retry exact, and the one-writer rule holds.
- **Scope:** the workflow and activity workers both go through `_work`. The relay and monitor build no Worker; the author held each after connect through 45 s of outage, and 4 of 4 survived.
- **Conditions before commit:**
  1. **A pin of the SDK.** The unit test of `away_at_first_check` asserts `temporalio` 1.38.0, so an upgrade fails it until the texts are checked again. Three of the five texts are made up.
  2. **The final wording of the two new W9 tests must fail on the old product.** The author has not done this yet. Show it once, with output.
  3. **The F in the full S03 run is explained** (10.5) and the S03 part is otherwise green with all three patches.
  4. **QA's pins in the same commit:** `test_s03_kill.py` 27 → 29, part s03 93 → 95, FI total 286 → 288, in `check_gate_report.py` and `test_gate_report.py`, including the literal "93 passed" strings. `w9_pins.patch` is dropped; `unit.patch` is not applied.
  5. **Any later worker process** (`commands.py` already names an `agent_worker`) builds its Worker only through `run_worker`/`_work`, and the W9 start-outage test covers it.
- **Verdict:**
  - w9_product, w9_tests and stop_race_test **may be committed** once conditions 1 to 4 hold.
  - **SR-139 closes with the green hosted S03 gate on that commit**, not before.

### 10.5 The F: a fifth S03 test against D-65

- `tests/failure_injection/test_s03_activities.py::test_only_an_open_goal_fails_and_only_by_its_deadline` still asserts the old rule: after the deadline, `fail_goal` answers `stale` for `running` and `blocked`.
- D-65, carried by contracts 0.6.0 in `4fa789f`, ends those too. If a39739d39000cd131's runs confirm this (the test fails on `9cb01f4` without the patches as well), the F is not caused by the fix.
- **Ruling: QA adapts the expectation now. No `xfail`.**
  - The four orchestrator tests of §6 got `xfail(strict=True)` because the behaviour they test is not built yet (A8).
  - Here the shipped product already does what D-65 says. An `xfail` would hide whether it does it correctly.
- **The adapted test must keep everything it checks now, and add:**
  - before the deadline, `running` and `blocked` are `stale` as well, with no effect;
  - after it, each of `accepted`, `planning`, `paused`, `running` and `blocked` is `applied`, `failed` at version 2, with operation `failed:1`;
  - every system-event field of row 20, and `from_status` equal to the goal's own state;
  - no audit row;
  - every other state stays `stale` with an unchanged image.
- The commit message names D-65 and the node ID. The S03 gate record itself is not edited.
- **If** the product answers anything else for `running` or `blocked`, the test gets `xfail(strict=True)` with that reason instead, and it is a finding.
- QA's search for further S03 tests with the old rule (they run only on the FI stack) is required before the next commit.

### 10.6 SR-147 (low): a contract change committed without the gate that covers it

- `4fa789f` changed the state rules (contracts 0.6.0, D-65) without the S03 FI gate being run. No hosted run exists for `4fa789f` or later: the last hosted run of the branch is 52134863966 on `7ca3157`, before it, and a push to the branch starts no run (the coordinator checked with `gh api` at 17:36 UTC). The failure was seen in a39739d39000cd131's local run on `9cb01f4` with the W9 patches, and its cause is being confirmed (10.5).
- **Required:** a commit that changes contracts, a state rule or the workers runs the S03 FI part before it is committed (locally, or in a hosted run started for that commit, since a push to the branch starts none). If that cannot be done, the commit message marks it BLOCKED, and the next commit waits for the hosted result.
- **When:** from now on. Next finding ID: SR-148.

### 10.7 A8

- **The root cause requires no change in what A8 has written.** The defect and the fix lie in `apps/workers/temporal_client.py`, which A8 does not touch.
- **A8 may resume writing now:** the root cause is reviewed. It may be committed only after the W9 fix is committed (my condition "any product fix is in"), and after my review of A8.
- **Conditions for that review:**
  - the two unexplained activity failures are explained;
  - the two remaining D-65 `xfail` marks are handled as in §6;
  - condition 4 of 10.4 if A8 adds a worker.

### 10.8 Implausible counts

- As the coordinator decided:
  - A9 alerts on settlements with outcome `unknown`;
  - the monitor gets no new right;
  - there is no new outcome.
- The owner's wish to tell lost calls from false counts apart is an open question, not needed for S04. Its ID is written only once it is in the mapping table of `ADR_QUESTIONS.md`.

## 11. A correction to §6 on `xfail`; A5 `packages/policy` (2026-12-30)

### 11.1 `xfail`: test list rule 7.1 holds

- §6 asked for `pytest.mark.xfail(strict=True)` on the four orchestrator tests that contradict D-65. That contradicts my own test list: S04 rule 7.1 ("`xfail` is forbidden"), as in S01 to S03 (SR-07, S01-SEC-87 (e)). QA is right. **Rule 7.1 holds; that part of §6 is withdrawn.**
- **The two marks left in `packages/orchestrator/tests/test_workflow_db.py`:**
  - they may stay only until the A8 commit;
  - strict means an xpass fails, and they never count as passed;
  - the A8 commit removes both and asserts D-65 in their place.
- **No commit that adds an `xfail` anywhere is released.** A behaviour that is not built yet gets no test mark. Its test comes with the code, or the item is BLOCKED.

### 11.2 What I reviewed (uncommitted; sha256)

| File | sha256 |
|---|---|
| `decision.py` | `56b21999…305d` |
| `gateway.py` | `8a833d57…c121` |
| `release.py` | `7ffc4efe…5891` |
| `tools.py` | `9775da0c…91cb` |
| `__init__.py` | `7a2cfa08…d5c3` |
| `release.json` | `1468fe1d…1e13` |
| `synthetic_accounts.json` | `d49b45b3…055d` (equals `data_sha256` in the release) |

I measured them against design §7.3, §7.4, §14 and §18 (design sha256 `1c5e57ea…30d`) and my ruling 2 of §6.

| Command (output seen) | Result |
|---|---|
| `pytest packages/policy/tests/test_decision.py test_release.py test_tools.py` (one core) | `181 passed in 0.41s` |

**Not run by me yet:** `test_gateway_db.py` and QA's `test_s04_policy.py`. Both need a database, and QA's S03 run asked for no load. They are owed before release (11.6).

### 11.3 What holds

- **`decide`:**
  - pure; its check order is that of §7.3;
  - every missing fact or wrong type is a deny;
  - the right is recalculated from its four sources each time, and `agent_runs.rights` is only a record;
  - an unknown role gives nothing, and `agent` takes everything (D-47);
  - a goal from before S04 gets only what both creating roles share;
  - the last call of a task cannot be a tool;
  - the arguments are checked by `StrictInt` models, so `5.0` or `"5"` is refused.
- **Release:**
  - the file's hash is checked;
  - each tool's data hash is checked against the file it reads;
  - the prompts are checked against their released hashes;
  - R0 only.
  - Rights: research has `goal.read` and `evidence.read`; qualification has `goal.read`; the Director has `goal.read` and no tool. That matches ruling 2 of §6.
- **Gateway:**
  - the caller names only the goal;
  - it uses the latest run in the order of the work, and only `measured` + `valid` + claimed by the agent (8.6);
  - its locks are those of the effect guard: the goal, the tenant `FOR SHARE`, and the quarantine fact;
  - the second decision is recorded before the read;
  - an allow that differs from the first one in tool or argument hash becomes a deny;
  - the tools take no ID and read only the locked goal or the fixed file;
  - the result is limited to `MAX_TOOL_RESULT_BYTES`;
  - no text of a model goes into a record: only the released tool name, the tier and the hash.

### 11.4 The author's six choices

- **(a)** A request for a goal that is not `running` gets no record. **Accepted.** Nothing was decided. `run_tool` needs an allowed record, so nothing can be dispatched from it.
- **(b)** `run_tool` without an allowed first decision answers `nothing_due` without a record. **Accepted**, for the same reason.
- **(c)** A refusal uses up the run. **Accepted** (restrictive).
  - The three uncounted reasons (`run_not_valid`, `release_changed`, `goal_not_active`) cannot be produced by the content of an answer.
  - A slow call that lets its run expire still started a call, so it counts towards `MAX_CALLS_PER_PHASE` (§9.3). The bound holds whatever the reason.
- **(d)** Only `measured` answers can be used. **Accepted** (8.6).
- **(e)** A plan is usable after its run expired; a tool request is not. **Accepted.**
  - An allowed plan permits no tool; each call is decided again under the locks.
  - An expired tool request is `spent`, and the step is asked again.
- **(f)** Each agent has exactly the rights its tools need. **Accepted.**

### 11.5 The re-read of a stored step answer (corrected before commit)

- **My first reading was of an older `gateway.py`.** It was changed at 17:33 UTC on 2026-12-27, after condition 8.4 (3). I wrongly took that older reading to be the hash in 11.2.
- **The file at `8a833d57…c121` meets design §7.4:**
  - `_asked` reads every `tool_request` again with `read_step_answer(jcs_canonicalize(value))`;
  - an answer the contract refuses keeps only its tool name and loses its arguments, so `decide` can only deny it;
  - the deny is on record with the released name, or with none.
- **`test_gateway_db.py` (`5de5f405…1a1e`) has the cases:**
  - free text alone (stored up to the column limit) is not used;
  - a request with a remark is `bad_arguments`;
  - a request above the program's limit (`MAX_STEP_ANSWER_BYTES`) is `bad_arguments`;
  - a remark in the arguments is `bad_arguments`.
- **Nothing of my first 11.5 remains as a condition.**
- **The coordinator's two points:**
  1. **A refused `tool_request` whose `tool` is not a readable string** goes on to `decide`. There it is `unknown_tool`, and the record's tool and tier are empty. The step is used up and counted. **Accepted.** This is a deny on record that holds no model text, and it is stricter than `nothing_due`. I withdraw my wish for `nothing_due` here.
  2. **The gateway and `runs.py` agreeing:** no such test is needed for A5. Both use the same rule: `kind == "tool_request"` on the strictly parsed value. **For the A8 review:** `runs.asks_for_tool` calls `.get` on the parsed value. For a stored JSON array that raises `AttributeError`, not `ValueError`. The gateway checks `isinstance(value, dict)` first.

### 11.6 Verdict

- **A5 is released for the joint commit** with 0005, A4 and A10 once I have seen `test_gateway_db.py` and QA's `test_s04_policy.py` green in my own run, after QA's S03 run. That is the only remaining condition.
- The release covers exactly the sha256 of 11.2, with `gateway.py` at `8a833d57…c121`, and `tests/test_gateway_db.py` at `5de5f405…1a1e`.

No new finding. Next finding ID: SR-148.

## 12. The joint commit: 0005, A4 and the A10 additions, read again on their present sha256 (2026-12-30)

Each file was compared with the sha256 I had read before. Where it had changed, I read it again.

### 12.1 What I ran (output seen; one core, `nice`; QA's S03 run asked for no load)

| Command | Result |
|---|---|
| `check_one_writer.py` | `97 file(s) scanned, 0 finding(s)`, exit 0 |
| `pytest tests/ci/test_s03_source_checks.py -k one_writer` | `183 passed, 316 deselected` |
| `pytest tests/ci/test_s04_source_checks.py tests/ci/test_gate_report.py` | `258 passed` |
| `check_spend_caps.py` | `3 caps, 103 file(s), 0 finding(s)` |
| `pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway --collect-only` | `3367 tests collected`, 65 modules. Minus the 3 exclusions that is 3364 = `S01_MIN_PASSED`; there is no slack |

**Not yet run by me (they need a database):**
- the live catalog of 0005 at `71f35f51…`;
- `test_s04_agent_db.py`;
- `packages/usage/tests` including `test_ledger_zones_db.py`;
- the tzdata test in `test_schema_contract.py`;
- `check_migrations.py` on this sha.

They are owed after QA's S03 run (12.5).

### 12.2 Migration 0005 at `71f35f51…` (against my reviewed `88385dad…`)

- **The diff holds only this:**
  - the header comment;
  - four column-list constants;
  - the four grants `INSERT (<list>)` instead of table-level INSERT, on `usage_settlements`, `goal_plans`, `tool_calls` and `policy_decisions`.
- **Each list is every column of its table except `created_at`** (I compared them with the four `CREATE TABLE` statements). Nothing else changed.
- **SR-145 is fixed in the file.** It closes once the live catalog shows it (12.5).

### 12.3 A4 `ledger.py` at `2cad9312…` (SR-146 (a) and (b)) and `__init__.py` at `bdf70059…`

- **`reserve`:**
  - adding and locking the day, and adding the month, run in a savepoint;
  - only a violation of `spend_days_one_zone` or `spend_months_one_zone` becomes `Refused(LimitKind.WINDOW_CONFLICT)`; every other violation is raised;
  - a rollback to the savepoint releases the row locks taken in it, so no counter stays locked and nothing is booked;
  - the month row is locked after the savepoint;
  - one `ERROR` line, `event=spend_window_conflict`, with `tenant_id` and `goal_id` only.
  - SR-146 (a) is met.
- **`remaining` and `window_closed`:**
  - they read the counter by the expression of the live index (a test compares the two);
  - a row with another `window_start` raises `SpendWindowConflictError`;
  - in the API (`_spend_check`) every exception becomes 503 and names no limit, so the API fails closed and never answers 202.
  - SR-146 (b) is met.
- **`test_ledger_zones_db.py` (`d3869aa5…`) covers 8.5 (c):**
  - near and far zones for day and month;
  - the first zone holds the month at every hour;
  - the accepted case at a month's start;
  - `settle` in the rows of its run;
  - the refusal holds no counter;
  - any other violation raises.
- **The tzdata test** reads every zone of the pinned tzdata from 2026 to 2037 against the day index's border.
- **For A8, not for this commit:**
  - `WINDOW_CONFLICT` is not a money limit. The caller pauses the goal to `paused_budget`, as the test models. That is restrictive and the money is safe; a resume then gets 503 until the zone is fixed.
  - But the reason the goal and its event carry must not tell the customer that their budget is used up. Either the event's reason distinguishes it, or the operator's log line is the only signal and the A9 monitor reads it.
  - No committed code calls the ledger yet, so this binds A8 and A9.
- **Not repeated:** the author's deliberate faults on `reserve` and the reads, after this change. Required before the commit, because the change is in exactly that code.

### 12.4 The A10 additions

- **`check_one_writer.py` (`5ad82c7b…`), self-tests in `test_s03_source_checks.py` (`ca094795…`):**
  - my two corrections of 9.7 are in: no crash on text without a write, and `tenants` writes are findings outside `seed.py` and the migrations;
  - `ON CONFLICT DO NOTHING` is a verb of its own, allowed only for `packages/usage` on `spend_*` and on the settlement claim on `model_calls`, and for `goal_operations` in the orchestrator;
  - every negative case I named is a self-test;
  - the map is checked against the tables of migration 0005;
  - `packages/agents` claims with a plain INSERT, so no exception is needed.
  - **Released.**
- **`check_spend_caps.py` (`db4ad43a…`), tests in `test_s04_source_checks.py` (`b2bf1310…`):**
  - a settings field in lower case, other capitals, a keyword argument, an alias and `setattr` are findings.
  - **SR-144 is closed.**
- **`infra/local/s04-operator.sh` (`56373711…`):**
  - it refuses `before-migration` on `revenueos-local` or on any container that uses `revenueos_local_pgdata`, unless the owner's `REVENUEOS_S04_AGENT_APPROVED=yes` is set for that one command;
  - `run-with-env.sh` parses `.env` by allowlist and never sources it, so the file cannot carry that word;
  - a test checks that no program of the repository sets it (the stubbed test of the script itself aside);
  - the Makefile (`bdab91f2…`) creates the roles only on the disposable gate stack and stops on the local one.
  - **Released.**
- **Floors (`check_gate_report.py` `1d2e8727…`, `test_gate_report.py` `7385e756…`):** 3364 in 65 modules, equal to the collection in 12.1. **Released.**

### 12.5 Verdict for the joint commit (0005, A4, A5, A10)

**Not yet released.** It is released when all of the following hold, on exactly the sha256 of 11.2, 11.6 and this section:
1. My own runs, after QA's S03 run, are green:
   - the live catalog of 0005: the app role's INSERT on the four tables without `created_at`, everything else as in 8.2;
   - `test_s04_agent_db.py`;
   - `check_migrations.py`;
   - `packages/usage/tests`;
   - the tzdata test;
   - `packages/policy/tests/test_gateway_db.py`;
   - QA's `test_s04_policy.py`.
2. The A4 author has repeated the deliberate faults on `reserve` and the reads, and reports them by number.

SR-145 and SR-146 close with item 1.

No new finding. Next finding ID: SR-148.

## 13. Release: the SR-139 commit (W9 worker start, the D-65 test, pins) (2026-12-30)

### 13.1 What is committed, and why

These eight files, on `5d563fe`, exactly as in the worktree `scratchpad/sr139`:

| File | sha256 | Why |
|---|---|---|
| `apps/workers/src/revenueos_workers/temporal_client.py` | `545e9ca394465bec1c52e9a09888a404da2c349c6b4dff6abfc17ce97beef8ee` | The fix of §10.4: a worker waits out an outage at its first check instead of exiting |
| `apps/workers/tests/test_workers_unit.py` | `5ec4105b9663b6177b177f4c8de260eab9297c1a9647bbf4d5e69fc3f9ab0d5c` | The texts that count as "away", and the SDK pin (condition 1) |
| `apps/workers/tests/test_worker_processes_db.py` | `23807e9101a9709012eac8a926205e4617a206819726197fe65c36cc19c04777` | A stop while the first check waits; a refused first check; the corrected stop race |
| `tests/failure_injection/test_s03_kill.py` | `de63cf72a8d748a38ef6053f96fd623f8b5f420d1c319eac478f6c82b815b1d1` | W9: an outage while each worker starts |
| `tests/security/_s03.py` | `99ca2933685c899ce8f803023ba0dca9dd5f59fcc9a955ea10b99217298a1100` | The facts printed when a goal is not planned (exit codes, states, pollers; secrets masked) |
| `tests/failure_injection/test_s03_activities.py` | `5ddf66537134ba760e0096120b5dd524de0dbadfb7e8aca2ea0fbebd8b2cd768` | D-65 as ruled in 10.5: `running` and `blocked` added to the states the deadline ends, before and after it. All other checks unchanged; no `xfail` |
| `tests/ci/check_gate_report.py` | `17f7d607eea15a4673316589165755617b0de0f53ea288d00d74c18c2845ce92` | Pins: `test_s03_kill.py` 27 → 29, part s03 93 → 95, FI total 286 → 288 |
| `tests/ci/test_gate_report.py` | `8ac46482c7cc2a6d94f07ac58147f095ab519e2f745939ebfe8269abfe591833` | The same pins written out, and the "95 passed" strings |

### 13.2 What I checked (output seen)

- **Files:**
  - the five patch files are byte-identical to `5d563fe` + the three patches, which I applied myself;
  - the D-65 change is exactly the 3+2 lines quoted in 13.1;
  - the pin diff only raises the counts, by exactly the two new tests;
  - the hashes in 13.1 were read on disk.
- **My own runs in the worktree, whose virtual environments import from it:**
  - `pytest apps/workers/tests/test_workers_unit.py`: `142 passed`;
  - `pytest tests/ci/test_gate_report.py`: `90 passed`.
- **QA's runs** (`a73fd577252721a8c`; I read the logs and JUnit):
  - `apps/workers/tests`: `340 passed in 460.76s`.
  - Part s03: `95 passed in 1576.16s`; JUnit shows 95 tests, 0 failures, 0 errors, 0 skipped. Per module: 12, 29, 8, 16, 30, equal to the pins.
  - In it: W9 `frozen`, `killed` and `database`; both `test_w9_an_outage_while_a_worker_starts`; and `test_only_an_open_goal_fails_and_only_by_its_deadline`. All passed.
  - `check_gate_report.py fi --part s03`: OK.
- **Conditions 1 to 4 of §10.4 are met:**
  1. the SDK pin;
  2. the final tests fail on the old product (`final_on_old.log`, 2 failed);
  3. the F was the D-65 test, now adapted, and part s03 is green;
  4. the pins are in the same commit.
- **Not run by me:** gate-s01, part base, and `tests/ci` as a whole. QA's ruff, mypy and `tests/ci` runs are the coordinator's precondition for the commit.

### 13.3 Release

- **Released: exactly this commit.** It holds the eight files of 13.1 with those sha256, on `5d563fe`, and nothing else, once `tests/ci`, ruff and mypy are clean in it.
- **SR-139 stays open** until the hosted S03 gate is green on this commit. A push to the branch starts no hosted run, so one must be started for it (10.6).
- **A8 and A9:** with this commit "any product fix is in" (§2). Each may then be committed after my review of it.

## 14. Database runs for 0005, A4, A5, A6 and A7; releases (2026-12-30)

### 14.1 What I ran (output seen; `taskset -c 0,1`; own throwaway projects, removed afterwards)

| Command | Result |
|---|---|
| My live probe on 0005 `71f35f51…` (throwaway stack `revenueos-s02test-c281d23a55`): the whole role catalog, compared with the run on `88385dad…` | The only difference is the app role's INSERT on `usage_settlements`, `goal_plans`, `tool_calls` and `policy_decisions`: now by column list, without `created_at`. No table-level INSERT on any S04 table. The 56 behaviour statements give the same answers as on `88385dad…` |
| `pytest packages/persistence/tests/test_s04_agent_db.py` | first `16 failed, 145 passed`, then **`161 passed`** (see below) |
| `test_schema_contract.py -k no_zone_crosses` (the tzdata test) | first `1 failed`, then **`1 passed`** |
| `check_migrations.py` | `7 file(s) scanned, 0 finding(s)` |
| `pytest packages/usage/tests` (ledger `2cad9312…`, `test_ledger_db.py` `8ac1f656…`) | **`156 passed in 270.47s`** |
| The A4 author's 47 deliberate faults (`scratchpad/a4_usage/run_47.txt`, `run_again.txt`; I read them) | **47 of 47 red** in the end. The control was green. Fault 15 first survived and is red after a stricter test. Faults 38, 39 and 42 to 44 were first labelled BROKEN by the script (the captured log line); they are red in the repeat |
| `pytest packages/policy/tests` (`gateway.py` `8a833d57…`, `test_gateway_db.py` `5de5f405…`) | **`258 passed`** |
| `pytest tests/security/unit/test_s04_policy.py` (`d4a71bb7…`) | **`151 passed`** |
| `pytest packages/agents/tests` (all 13 Python files as in the author's list) | **`377 passed`** |
| `pytest apps/api/tests` against my throwaway database at 0005 | **`3 failed, 1275 passed`** (14.6) |

- **The first two failures were the environment, not the code.** I first ran them with `packages/persistence/.venv`, which has no `tzdata` (`SpendWindowZoneError: tzdata_unavailable`; `ModuleNotFoundError: tzdata`). That refusal is the intended fail-closed behaviour.
- With the repository's `.venv`, which has `tzdata` 2026.6 as pinned, both are green.
- Whatever runs these suites must use an environment with the pinned `tzdata`. A missing one fails; it never passes.

### 14.2 SR-145 and SR-146 are closed

- **SR-145:** the live catalog shows it fixed (14.1).
- **SR-146:**
  - (a) the conflict is a refusal with its own log line and no lock (12.3; faults 38 to 41 and 47);
  - (b) the reads use the index key and the API fails closed (faults 42 to 46);
  - (c) the zone tests in `test_ledger_zones_db.py`, and the tzdata test.
  - The residual at a month's start stays accepted (8.5).

### 14.3 Release: the joint commit (0005, A4, A5, A10)

- **Released** on exactly the sha256 of 11.2, 12.2 to 12.4 and 14.1. The new ones are:
  - `0005_s04_planner.py` `71f35f51a89452a975a19902075cc69a6f6ce5b9b91e38df3917c28dfcdbe0b2`;
  - `ledger.py` `2cad93125e8c8200dd317093a4100ac0cfa971ab678d4e57998410c568c3e7a9`;
  - `revenueos_usage/__init__.py` `bdf70059…b4aa`;
  - `test_ledger_db.py` `8ac1f65670a396508a57b51b924448b552210ee62018962146791addc07a5688`;
  - `test_ledger_zones_db.py` `d3869aa5…df19d`.
- **One condition:** before the commit, the coordinator sends me its file list with sha256, and I confirm that every file in it is one I reviewed. The tree holds other agents' uncommitted work (A6, A7, A8 and a change to contracts, 14.6), and none of that may come along.

### 14.4 A5

Released, in the joint commit (11.6). Its last condition, my own green runs, is met in 14.1.

### 14.5 A6 `packages/agents`

- **What I read** (corrected 2026-12-30 before commit, see 18.5). At 07:54 the six source files carried the sha256 of the author's list, compared by their first 8 characters. Read whole: `call_model.py`, `context.py`, `prompts.py` and `port.py`. `mock.py` in two parts: lines 290–335 and its imports at 07:55, lines 1–289 at 09:19 with the same first 8 characters `b58f2eea`. Not opened: `__init__.py` and the three prompt files. Of the tests only their names and two excerpts of `test_call_model_db.py`; they count here only as the run of 14.1. What I found there:
  - the claim is a plain INSERT, and any error means no call;
  - no transaction is open while the model works;
  - only the database stops a call; a cancellation from Temporal does not;
  - the stored answer is serialised again by our own model;
  - no text of an error, adapter or model is logged;
  - the model's context is built from named fields only, as JSON strings;
  - prompts are pinned by hash;
  - the mock's request log exists only in profile `test`, mode 600, `O_EXCL | O_NOFOLLOW`, under the temp folder.
- **Accepted:**
  - a run no longer allowed at the claim is stored `stopped` and charged in full (8.4 (2));
  - `wait_for` of 5 s against `transaction_timeout` of 5 s allows a late commit; at worst that is a claim without a call, charged in full;
  - `json.dumps` with spaces when the stored plan is read again cannot exceed `MAX_ANSWER_BYTES`, because a plan has no free text. `jcs_canonicalize`, as in the gateway, would be more uniform.
- **Release:** once the author has repeated faults 2 and 5 to 34 on the final claim (plain INSERT) and reports them by number. They ran only with the earlier `ON CONFLICT` claim.
- **Before the S04 gate** (the author's own list, rows of the test list):
  - a real Temporal worker;
  - kills at the four fault points;
  - the unshortened 120 s and 5 s;
  - a database frozen at network level.

### 14.6 A7 `apps/api`: not released

- **Read** (corrected 2026-12-30 before commit, see 18.5): the changed lines of the diffs of `app.py` and `store.py`, without context lines and each cut at 200 characters; the diffs of `profile_safety.py` and `config.py`; `known_roles` in `capabilities.py`. Not the whole files. **In order:**
  - step 5 comes after 403 and before the body;
  - a failed read gives 503;
  - `Retry-After` is exact; a long one can show that the platform's month is closed, which reveals no tenant's data or amount and is in the design;
  - `requested_roles` holds the known roles, never NULL;
  - a resume from `paused_budget` reads `remaining` on the locked row;
  - `REVENUEOS_AGENT_DATABASE_URL` stops the API;
  - only `APP_ROLE` may connect;
  - no route changes a cap.
- **The 3 failures come from two uncommitted changes next to A7, not from A7's code:**
  - `test_only_the_window_of_now_counts` and `test_the_configured_zone_is_used` (`test_spend_db.py`) put a counter row of another zone in the same window and expect 202. Since SR-146 (b), the API answers 503 there, which is what I required. Both tests must expect the refusal (503, no goal, nothing booked).
  - `test_new_events_are_listed_without_private_content` uses the reason `spend_cap_reached` for `goal.budget_paused`. An uncommitted change to contracts (`events.py`, `agent_limits.py` and two test files) renames it to `budget_not_available` ("used up, or not known at the moment").
- **That change to contracts is not reviewed by me.**
  - It answers my point in 12.3 (a window conflict must not tell the customer that their budget is used up), and I agree with it in principle.
  - It is a change to contracts, so SR-147 applies: S03 part of the FI gate before it is committed.
  - Every user of the name follows in the same commit: A7's tests, A8, and the event table of the API design.
- **Release:** after the three tests are adapted and the API suite is green in my run, together with the reviewed change to contracts or after it.

No new finding. Next finding ID: SR-148.

## 15. SR-139 and SR-147 closed; A6 released; three rulings (2026-12-30)

### 15.1 SR-139 and SR-147 are closed

- **The run.** Hosted run `52711790422` (workflow_dispatch) ran on `76d6445d3464`, which contains `ae2273a`, the commit of §13. Between `ae2273a` and `76d6445` only the review file and `FROZEN.toml` change. I read the run through the API myself:
  - status `completed`, conclusion `success`, all 11 jobs `success`;
  - the log of the S03 gate job:
    - `95 passed in 1297.98s`;
    - `check-gate-report [fi s03]: OK: 95 passed, 0 failed, 0 errors, 0 skipped, 0 excluded; floor: 95 >= 95 passed, 5 modules each with its pinned count`;
    - `RESULT: PASS`;
    - both `test_w9_an_outage_while_a_worker_starts` cases and the three W9 outage cases PASSED.
- **SR-139 (medium): closed.** The condition of §13.3 is met.
  - One green run shows that the fix works on the hosted machine. It says nothing about how often the old failure came.
  - The cause of the old hosted failure stays inferred from the local reproduction (§10). It was not seen on the hosted machine.
- **SR-147 (low): closed.** The contracts of `4fa789f` have now passed a green hosted S03 gate, in `76d6445`. The rule behind it stays a condition for every later change to contracts (15.5, condition 2).

### 15.2 A6 `packages/agents`: released

- **The faults.** The author repeated faults 5 to 34 on the final claim, a plain INSERT, with `call_model.py` `4a9ef9f6…` and 0005 `71f35f51…`. I read `scratchpad/a6mut/out4.txt`:
  - 29 caught, and fault 10 survived ("end time not checked");
  - row security hides an expired run from the agent role, so the query's own check could not be seen through that role.
- **The new test.** `test_our_own_question_says_no_even_where_the_role_still_sees_the_run` runs `_RUN_SQL` as the owner in the tenant's context, for 5 changes × 2 phases. The owner is allowed in tests on throwaway clusters (S02 review §19 item 2). The test only reads the query's answer.
- **What I ran myself.** I put fault 10 into a scratch copy, removing `AND r.expires_at > clock_timestamp()`, and pointed pytest at that copy:
  - with the fault: `2 failed, 8 passed`, at `[plan-end time]` and `[task:1:1-end time]`;
  - without it: `10 passed`;
  - the whole suite: `387 passed`. The container count afterwards was 0.
- **The other faults.** As ruled in §14.5, only faults 2 and 5 to 34 needed a repeat on the final claim.
  - Fault 2 ("a claim that was not made is not noticed") has no target left: the final code has no `_AlreadyClaimedError` branch, and a second claim raises in the plain INSERT itself. `test_two_attempts_at_the_same_moment_make_one_call` is among the 387 passed.
  - On the final code, `scratchpad/a6mut/out3.txt` (today, 07:50) also shows faults 1, 3, 4 and 38 to 40 caught. That includes 40, "no transaction limit", which had survived on 27 December.
- **Release.** The 13 Python files as in §14.5, except `tests/test_call_model_db.py`, which is now `8b62d90ab3110c604ded53af148689687b6c21591ddda6d8a09d03ea6426711b`. The three prompt files are unchanged. A6 goes in with the joint commit or after it, because it needs 0005.
- **Before the S04 gate,** as in §14.5: a real worker, the kills, the unshortened times and a frozen network.

### 15.3 Evidence reads through `db.sql` and D-20 / S01-ratified §5.1(4)

**Ruling: compatible. I do not read D-20 more strictly, and the old tests need not change.**

- **What the condition covers.** §5.1(4) narrows A-13 ("local insider with DB superuser"). It says the **local** superuser is never used by the app or the tests, and that CI fails if it is (the connection-role check).
- **Why `db.sql` is outside it:**
  - It is the bootstrap superuser of a scratch cluster that `s02_scratch.sh` makes, never of the local or gate stack. The script refuses those projects before any Docker call; I ran those refusals (S02 review §15.2, §19 item 3, §20 item 1).
  - It runs over the container's Unix socket. No test process ever holds a superuser connection string: `dsn` hands out only the runtime roles and the inspector.
  - That is the form the owner approved on 2026-12-12 for the inspector role (S01-ratified, row ADR-Q2): superuser over the container's socket, never as a connection of the app or the tests. The connection-role check still sees no superuser connection.
- **Conditions, as in S02 and stated here once for S04:**
  1. Set-up, deliberate damage and clean-up through `db.sql` are accepted.
  2. **A read that is evidence of what a role can see or do uses that role or the inspector, not `db.sql`.** A superuser read bypasses row security and proves nothing about a role. `db.sql` stays for reads that no runtime role and not the inspector may make, for example catalog state, or rows of several tenants under FORCE RLS after a crash.
  3. New S04 tests follow condition 2. Existing tests that read through `db.sql` are accepted as they are.
- **The owner is told in one sentence in the S04 gate record**, as the coordinator plans. If the owner reads §5.1(4) more strictly, QA changes the old tests.

### 15.4 `tests/ci/check_history_files.py` with `WORKFLOW_VERSIONING.md`: approved

| File | sha256 |
|---|---|
| `tests/ci/check_history_files.py` | `a0ef01be791df4e29f17d9232445eaec8eacd5d9d30b003defd9145349fb03bb` |
| `docs/runbooks/WORKFLOW_VERSIONING.md` | `d8a2b33028ddb8e77e13b9caa480bce930a5cc19548766748813eac0cb5866a0` |
| `tests/ci/test_s03_source_checks.py` | `c07d5565bc292ac427548b2046d9fe4f0298d0055809640d13b6ce7f53fc4493`: adds lines 681–825 to the `ca094795…` of §12; nothing removed |
| `tests/security/unit/test_s03_histscan.py` | `ad9f8723d3afbf3b54fbe858603d11ec59d33757f47d50b3524c4944e175bfab` |

**What I read** (corrected 2026-12-30 before commit, see 18.5): `check_history_files.py` lines 60–282 at 08:46 and lines 1–59 at 09:18, both at `a0ef01be…`, so the whole file; the added lines of the runbook; of the two test files only the names and parameters of the tests, which I ran.

**It implements ruling 3 of §1.2 and nothing wider:**
- **Names.** A name `s04-plan-<turn>` is accepted only if it matches `s04-plan-[0-9]{1,4}`, and only if the orchestrator's code builds it. That means `workflow.patched(f"s04-plan-{…}")`, or `f"{PATCH}{…}"` with a module-level `PATCH = "s04-plan-"`. Any other form of the call gives no allowance, so the history is refused.
- **The marker** is accepted only as the SDK writes it:
  - `core_patch`, with one payload in `json/plain` and no other key at any level;
  - the decoded text must be exactly `{"id":"<name>","deprecated":false}`, which also catches a key given twice.
- **Everything else is refused.** Every other marker is a finding, however its key is spelled. `TemporalChangeVersion` stays the only search attribute allowed. The agent worker is a fixed identity, but no sticky queue may carry its name.

**What I ran (output seen):**

| Command | Result |
|---|---|
| `check_history_files.py` (plain, and with `--require-base`) | `16 file(s), 0 finding(s)`, compared with the base `f8027e08796a`, exit 0 |
| `pytest tests/ci/test_s03_source_checks.py` | `570 passed`; the history, patch and marker cases alone: `148 passed` |
| `pytest tests/security/unit/test_s03_histscan.py` | `24 passed` |

The refused cases include (from the names and parameters of the tests, not from reading them whole):
- names with a trailing newline, a leading space, an Arabic-Indic digit or five digits;
- `deprecated: true`, a key given twice, two payloads, or extra keys;
- a marker name in other case;
- code without the f-string.

**Notes, accepted (no finding):**
1. `s04-plan-0` and leading zeros match the regex. The code counts from 1 and writes no zeros, and the pattern is exactly that of ruling 3.
2. If an S03 run had more than 9,999 turns, its next name, `s04-plan-10000`, would be refused in a recorded history. Whether a live workflow can come near that is for the A8 review.
3. `workflow.deprecate_patch` writes `deprecated: true` and is refused. Using it needs a new ruling.

**Release:** with the code that writes the name (`goal_workflow.py`, A8), in the same commit or after it. These files do not belong in the joint commit, which carries `test_s03_source_checks.py` at `ca094795…`.

### 15.5 The contracts change `spend_cap_reached` → `budget_not_available` for `goal.budget_paused`: approved

| File | sha256 |
|---|---|
| `packages/contracts/src/revenueos_contracts/events.py` | `70202e35d9488893e24ba33f59fbfa0a4c3d327de104d529a987db769bc71659` |
| `packages/contracts/src/revenueos_contracts/agent_limits.py` | `3c95df95bd0402c23c514a3d7e0ab6de1c2ab4e21dbdbca0a982bf150c98e8f1` |
| `packages/contracts/tests/test_agent_runs.py` | `e647620c2d4a74550336577284078233720b726c5ed0463ef7c0073db2d0c05f` |
| `packages/contracts/tests/test_workflow.py` | `5d0b459501bdf570f852cbb17167d1e0261d36f4ed83cd7f578acb692c95bc5f` |
| `docs/contracts/README.md` | `c4473550dbd940c10bf5c0193ee7831c5e4a4d69d5866f18eb2d8b8270c5a996` |
| `docs/contracts/schemas/event_payload.goal_budget_paused.v1.json` | `51261f5fdd5011f6b65cb6f7bf2a0d5700734b89127ce5539b2bd1819b225432` |
| `docs/contracts/schemas/goal_event_page.v1.json` | `51dffbda2474d25c9e65f3e87ff5afacfecb928fbb2ee8242ccb5e57d5e573e9` |
| `docs/contracts/examples/event.goal_budget_paused.json` | `98045023cf0e221577d27a3c2af9113b65948ab18d0c0c67f95b8c2e092c0d62` |
| `docs/contracts/examples/event.invalid.budget_paused_with_amount.json` | `97e8bd391095f58c24bb1f27b79db6bae8e50b261a8e58fcfb99f50539067445` |

**Why it is right:**
- The event must also be true when the rest of the budget is not known: a window conflict (SR-146, and the A8 note in §12.3) or the API's 503 path. There, "the cap is reached" would be false.
- The new word is the one the refused resume already uses (D-63).
- The error code `spend_cap_reached`, the 429 for a new goal, is unchanged.
- The change to `agent_limits.py` is a comment: calls are counted since the goal last entered its state, as accepted in §9. Its test now also pins `MAX_CALLS_PER_PHASE = 5`.

**Changing 0.6.0 in place is accepted.** Nothing outside this branch can hold the old value:
- `4fa789f` is not an ancestor of `origin/main`;
- `events.py` on `origin/main` has no `spend_cap_reached`;
- no recorded history holds it; I decoded every payload to check.

**What I ran:** `pytest packages/contracts/tests`: `2695 passed`. `pytest tests/contract`: `304 passed`.

**Conditions:**
1. `docs/contracts/STATE_MACHINES.md` line 175 still names `spend_cap_reached` for this event. It changes in the same commit. `S04_PLANNER_DESIGN.md` (line 525) and `API_DESIGN.md` (line 139) already name `budget_not_available`.
2. Part s03 of the FI gate runs green on the commit before it is made, with A8, as the coordinator plans (the rule of SR-147).
3. Every user of the name changes in the same commit, and no product file keeps `SystemReasonCode.SPEND_CAP_REACHED`. The users are:
   - the orchestrator: `activities.py` and `test_model_activities_db.py`;
   - the workers: `test_relay_temporal_db.py`;
   - the API: `test_spend_db.py`;
   - the `pending_s04_*` modules.

No new finding. Next finding ID: SR-148.

## 16. A9 `apps/workers`: reading, and SR-148 (2026-12-30)

### 16.1 Files and what I ran

- **Files.** All 16 sha256 values on disk at 08:55 match the author's list by their first 8 characters:
  - source: `agent_worker.py` `16bc6f35`, `release.py` `460af2ba`, `activity_worker.py` `cdc1677f`, `config.py` `af667fa9`, `db.py` `93ea7ea9`, `fault_inject.py` `5fb492db`, `jsonlog.py` `474b595f`, `monitor.py` `70a07665`, `safety.py` `114f0154`;
  - tests: `test_agent_worker_db.py` `0328acf7`, `test_monitor_s04_db.py` `058bc0f6`, `test_s04_start.py` `3f6addb8`, `test_relay_temporal_db.py` `70a42a65`, `test_worker_processes_db.py` `c6289ed9`, `test_workers_unit.py` `76d11a64`, `workers_testkit.py` `43a9f6f0`.
- **The base of `test_worker_processes_db.py`.** It is the committed SR-139 version: `HEAD` holds `23807e91`, and `git diff HEAD` shows only the S04 changes.
  - the agent worker added to the process lists;
  - S04's operation keys;
  - the new fault names;
  - two changes that look like weakenings:
    - `"MARKER" not in said` became `"MARKER intent" not in said`. That is the test goal's intent; the history now holds the patch marker `EVENT_TYPE_MARKER_RECORDED` on purpose. The process output (`run.out`) is still searched for `MARKER`.
    - The connection test now waits until every goal has *started*. Without an agent worker no goal gets further; the assertion, at most 5 connections, is unchanged.
  - **Both accepted.**
- **What I ran:**
  - `pytest test_workers_unit.py test_s04_start.py`: `177 passed`.
  - The database suites wait for a free machine.
- **What I read** (corrected 2026-12-30 before commit, see 18.5). Whole: `agent_worker.py` and `release.py` (32 lines). In part:
  - the changed lines of the diffs of `config.py`, `safety.py`, `monitor.py`, `jsonlog.py`, `activity_worker.py`, `db.py` and `fault_inject.py`, without context lines, some cut at 220 characters;
  - `monitor.py` lines 280–420 and `check_environment` in `safety.py`;
  - of the tests: `test_s04_start.py` lines 55–100, the test names and lines 120–190 of `test_monitor_s04_db.py`, the removed lines of the diff of `test_workers_unit.py`, and the two places of `test_worker_processes_db.py` named below.
  - The other test files and `workers_testkit.py` at `43a9f6f0…` I have not read. 16.2 holds only as far as these reads and the run go.

### 16.2 What holds

- **The agent worker:**
  - It holds only `REVENUEOS_AGENT_DATABASE_URL`. Every other process refuses that variable (`other_role_url`), and the agent worker refuses every other URL.
  - The connection-string user is checked, and so is the role after connecting.
  - It runs `call_model` alone on its own queue, with at most 4 activities at once and a pool of 5.
  - It stops with 12 s for the last call.
- **The agent engine:**
  - `hide_parameters`, because a parameter can be a model answer;
  - `connect_timeout` and `tcp_user_timeout` of 5 s.
- **The release check:**
  - It runs before `revenueos_policy` and `revenueos_agents` are imported, in both workers that use them.
  - Any error ends in the one line `profile_safety_refused:release`, with only `exc_type` in the log.
- **The mock:**
  - Its settings are refused outside the profile `test`, and a bad setting leaves no file (`test_s04_start.py`).
- **A provider setting stops every process in every profile** (new against the plan). **Accepted: it is the restrictive reading of D-62.**
  - `check_environment` covers all six processes: relay, purge, monitor, the workflow worker, the activity worker and the agent worker.
  - It refuses 25 prefixes and 4 names, also when empty and in any letter case.
  - The line names the variable and never its value: `startup_refused:config:OPENAI_API_KEY`. I read the test that asserts this.
  - The API does not have this check. That is outside A9; it belongs with A7, not as a condition here.
- **The log field `charged_minor`** (new against the plan). **Accepted.**
  - It is an integer that our code computes. Design §549 and §784 name it.
  - `limit_kind` and `reason_code` are fixed codes.
  - Amounts stay out of events, out of Temporal and out of the monitor's reads. The monitor role still cannot read `charged_minor` (catalog, §8).
  - The S04 loggers have been added to `OWN_LOGGERS`. A record from any other logger keeps its words withheld.
- **The monitor:**
  - Each finding is computed from the database in each round, so a restart hides none (SR-135).
  - `settlement_missing`, `cost_overrun` (open goal, or ended within 7 days), `budget_pause_overdue` and `budget_pause_state_invalid` are reported.
  - `model_calls_lost` is reported per tenant at 10 or more, and for all tenants at 20 or more, within 24 h. These are the thresholds pinned in my A9 note.
  - The deadline does not count for `paused_budget`.
  - It still starts no workflow past a held or quarantined event (D-59).

### 16.3 SR-148 (low): a closed goal with an unsettled call and a *completed* workflow

- **Design §11.1 (row `settlement_missing`):** "start the workflow if none is open". The code starts one only if Temporal does not know the ID, or knows it as failed, terminated or timed out (`ALLOW_DUPLICATE_FAILED_ONLY`).
- **What happens when the old workflow has completed.**
  - `_repair` reports `workflow_closed_early` and starts nothing.
  - The money is not recorded until Temporal forgets the workflow, after 24 h. Only then does the monitor start a new one.
  - Until then the estimate stays charged, which is the restrictive side, and `settlement_missing` is reported in every round.
- **Why this is a finding:**
  1. The runbook entry for `workflow_closed_early` says "the goal is still open", which is wrong in this case. There is no runbook entry for `settlement_missing`, nor for the five other new findings.
  2. `test_a_closed_goal_with_an_unsettled_call_gets_a_workflow` ends the old workflow by `terminate()`, which counts as failed, so the completed case is untested.
  3. Design and code disagree.
- **How likely it is.** In the code of A8 as I have it, a workflow ends for a closed goal only after the money is settled ("money first"). So the case is a second line of defence, not a path I can reach.
- **Fix, either way:**
  - **(a)** Keep the behaviour. The design row then says "if none is open and none has completed"; the runbook says what to do for a closed goal; and a test with a completed workflow pins the behaviour.
  - **(b)** Start a new workflow for a closed goal with an unsettled call even after a completed one. This is only for that case, because such a workflow does nothing but record the money. It needs the same test.
- **Before the S04 gate:** in both cases, the six new findings get runbook entries.

### 16.4 Release

- **Not yet.** A9 needs:
  1. my run of the `apps/workers` database suites;
  2. the fix of SR-148;
  3. the A8 review, since A9 is committed only with A8 or after it.
- **The author's 12 faults** are noted. I have not read the per-fault output yet; I will read it before the release.

Next finding ID: SR-149.

## 17. A8 `packages/orchestrator`: reading (2026-12-30)

### 17.1 Files and what I ran

- **Files.** The sha256 on disk match the author's list for 24 of the 26 files under `packages/orchestrator`; the contracts and docs of §15.5 are unchanged. Two test files changed at 08:57, after the list:
  - `test_plan_workflow_db.py` is `28c078ee` (the list has `0aca20d8`);
  - `test_replay.py` is `57b98b32` (the list has `09818fab`).
  - I read them as they are now. The release names their hashes at that time.
- **`tests/s03_workflow.py`** is the committed `goal_workflow.py` of `HEAD` (= `8ec51bf`), byte for byte, apart from the new first lines of its docstring.
- **`_s03_turn`** is the old `_turn`, statement for statement, after the shared read.
- **What I ran:**
  - `pytest test_runs_unit.py test_replay.py`: `98 passed`;
  - `check_history_files.py`: the 8 histories of 0.6.0 are among its `16 file(s), 0 finding(s)` (§15.4).
  - No test in the tree of S04 has an `xfail` mark any more (searched).
  - The database and Temporal suites wait for a free machine.
- **What I read** (corrected 2026-12-30 before commit, see 18.5): `goal_workflow.py` whole; `runs.py` whole (216 lines); `activities.py` lines 150–625, and of lines 1–149 only the SQL constants found by a search; the diffs of `timers.py` and `__init__.py`; `tests/s03_workflow.py` by `diff` against `HEAD`. The other test files I have not read. 17.2 holds only as far as these reads and the runs go.

### 17.2 What holds

- **The workflow decides nothing about money, plans or tools.**
  - Each activity locks the goal and asks `next_step`. `reserve_run`, `use_run` and `run_tool` therefore cannot disagree, and a forged or restarted workflow hears the same.
  - Only the settlement says whether an answer counts (§8.6).
- **Money comes first.**
  - A new run, a continued run, and a park after an error all start with `_call_open = True`, so the next turn settles before anything else.
  - A closed goal ends its workflow only after `settle_run` has answered something other than `not_yet`. That is why SR-148 is a second line of defence.
- **The model call:**
  - one attempt, `ABANDON` on cancellation, and the agent queue;
  - a lost call is no trouble, because only the settlement counts;
  - `reserve_run` answers `call_open` for a claimed open run. For an unclaimed one it gives the same run again, and a second claim fails in the plain INSERT (§15.2).
- **D-65:** the deadline fails `planning`, `running` and `blocked` too, and `paused_budget` only through the 7-day cancel. The crash defect the author found is fixed: after a lost answer the workflow goes by the status of the goal, not by the outcome `repeated`.
- **Window conflict** (§12.3): `Refused` from `reserve` pauses with `budget_not_available`; `limit_kind` appears only in our log.
- **11.5 point 2, `asks_for_tool`:** `parse_json_strict` refuses every top level that is not an object with a `ValueError`, so the `AttributeError` I expected cannot happen. The six cases in `test_runs_unit.py` (array, string, number, null, true, broken JSON) pin it. **My note in 11.5 is answered.**
- **The patch names:**
  - the name is `f"{PATCH}{self._turns}"`, and `_turns` grows only until the first S04 turn;
  - in replay, a turn without a marker stays S03 and writes nothing.
  - The coordinator read both Temporal limits in the server source of our image, 1.32.3: 51,200 events at most, and continue-as-new suggested at 4,096. The author's bound of 8,534 turns therefore holds, under the 9,999 the history check allows. **My note 2 of 15.4 is answered.**

### 17.3 The three points the author asked about

1. **`use_run` when the rest of the budget cannot be read (another time zone): accepted.**
   - `remaining()` raises inside the transaction, so the gateway's record is rolled back too.
   - The activity is tried 10 times; then the workflow parks for 5 min and tries again. The paid plan stays `READY`, and nothing is changed or released.
   - The deadline ends it, because `_goal_at_work` refuses after the deadline and the turn fails the goal.
   - Each attempt logs the ledger's ERROR line. This only happens in the accepted residual of a zone change (8.5).
2. **A plan that the rest of the budget cannot pay for counts as an attempt: accepted.**
   - The answer is used up and counts as `plan_not_usable`. After `MAX_COUNTED_ATTEMPTS` the goal is blocked.
   - That spends no more than two plan calls. A person sees `blocked`, not a false "budget used up".
3. **The patch name and `s03_workflow.py`:** as in 17.1 and 17.2.

**§8.6:** `settle_run` waits for an answer that is written but not committed, so `valid` beside `unknown` cannot come from that race. The author says this is tested with a real open transaction, and that the forced pair (answer not used, 410 paise stay charged) has its own test. I check both in my run.

### 17.4 Notes (no finding)

- `read_goal` runs `SET LOCAL transaction_timeout` twice. It does no harm.
- **The `apps/workers` part of SR-148** changes the design row (§16.3 (a)). The author of A8 carries that change in `S04_PLANNER_DESIGN.md`.

### 17.5 Release: not yet

A8 needs:
1. my run of `packages/orchestrator` (database and Temporal), including the workflow and crash tests after the last change to `runs.py`;
2. the author's 11 faults, by number, each with its result;
3. QA's 4 failing pending tests, settled by QA, with the reasons stated;
4. the conditions of §15.5 for the contracts change, which goes in with A8;
5. the final sha256 of the two test files in 17.1.

Next finding ID: SR-149.

## 18. The file list of the joint commit (0005, A4, A5, A10) (2026-12-30; rewritten the same day before commit)

The first version of this section said that the 65 unnamed files were "read in this session". That was not true as written. This version says, for each file or group, what I did and what that leaves open (18.5).

### 18.1 What is confirmed

- **The list.** `scratchpad/ad24/FILES.txt`, sha256 `0e2d38e460be46fe6143256c061f5676c8360bfbd65fc76faa18a75b939c032d`: 84 files on `76d6445`, in the worktree `scratchpad/sr139`.
- **The tree matches the list.** `sha256sum -c` of all 84 paths in the worktree: every hash matches, at 09:10:57 and again at 09:22:10 UTC. `git status` shows exactly those 84 paths.
  - The 19 named files carry the sha256 of §11, §12 and §14.3.
  - Before 09:07 I compared the 65 others with the main tree: 59 were equal and 6 differed:
    - the five changes of `own_changes.patch` (`b41c758b…`, 18.3);
    - `infra/local/demo-s03.sh`: the list has the version without S04 work. The S04 version in the main tree needs A8 and comes with A8 or A9.
- **The worktree's environment imports from the worktree.** Its editable installs point at `scratchpad/sr139/packages/*/src`.

### 18.2 The 65 unnamed files: what I did with each

Every read below happened in the worktree after the hash check of 09:10:57, unless a time says otherwise. So each file read is the file of the list.

**New files, read whole (15):**

| Files | What they do |
|---|---|
| `packages/persistence/src/revenueos_persistence/effect_guard.py` (`96de8957…`, read at 09:18) | Lock order goal → tenant (shared), then time and quarantine in a statement of their own. It refuses `goal_not_found`, `tenant_not_active` and `held`, and returns the goal for the caller's own checks. That is §5.3 steps 2–4 and SR-122 |
| `packages/persistence/tests/s04_testkit.py`, `test_effect_guard_db.py`, `test_s04_agent_db.py` (1287 lines, in five parts) | The helpers report a refusal by SQLSTATE, constraint and "permission denied", so a test can tell a missing right from a refusal by a policy. The two test files cover the cases of §8 and §14.1. Owner connections are only for setting up rows on throwaway stacks (15.3) |
| `packages/policy/tests/policy_facts.py`, `policy_testkit.py`, `test_decision.py`, `test_release.py`, `test_tools.py` | `add_answer` writes as the owner and settles through the shared helper, with fixed charges per outcome |
| `packages/usage/tests/conftest.py`, `crash_step.py`, `test_ledger_races_db.py`, `test_ledger_rules.py`, `usage_testkit.py` | No Docker is a `pytest.fail`, never a skip. `together()` returns exceptions as answers, and the tests compare exact dicts of answer kinds, so an exception fails them. `down` never removes volumes |
| `tests/ci/check_model_sdk.py` | 50 provider distributions and their modules, including bare `agents`. Only `temporalio.contrib.pydantic` is allowed. No lock file or no Python file is exit 2 |

**Changed files, whole diff against `HEAD` read (50).** For these the unchanged part is the committed, reviewed version of S02/S03. I read the change, not the whole file again.
- `packages/persistence`:
  - `catalog.py`: `spend_months` under forced RLS with exactly its one app policy, and the holder-based check for missing policies (SR-133);
  - `migrations/env.py`: checks the agent role's attributes;
  - `role_catalog.py`: the agent and monitor columns and policies, the month policy, the window indexes, and the agent's attributes and settings;
  - the tests `conftest.py`, `stack_testkit.py`, `test_migrations_db.py`, `test_s02_roles_db.py`, `test_s03_monitor_db.py` and `test_schema_contract.py`.
- `apps/workers/tests/workers_testkit.py` and `packages/orchestrator/tests/orchestrator_testkit.py`: the agent password and the S04 operator step.
- 14 files in `infra/local`, `tests/fixtures/fi_stack.sh`, `tests/fixtures/s02_scratch.sh` and `.github/workflows/ci.yml`:
  - Only the agent role and its password are added, in the same way as the monitor's in S03. The 8 generated passwords stay distinct.
  - The rotation updates and checks the agent role only if it exists.
  - `run-with-env.sh` refuses `--dsns agent` together with any other string (D-61).
  - `.env.example` holds only `example-*` values. The owner's word appears there only in a comment.
  - `gate-fi.sh` checks the module list of a part before any stack starts.
  - `ci.yml` adds the part `agents` and the job `gate-fi-s04`. The actions are pinned by SHA, `persist-credentials: false` is set, and CI runs it only through the existing `REVENUEOS_FI_ALLOW_CI` opt-in.
- `tests/ci`:
  - `check_imports.py`: rule 1 becomes a table (`ONLY_IN`). **Correction:** the Temporal rule is not "kept word for word". It is rewritten into `place_findings`, with the same meaning as far as I read it. New rules:
    - `revenueos_agents` only in `apps/workers`;
    - `packages/agents` with `temporalio.activity` and `temporalio.exceptions` only;
    - usage and policy do not import each other.
  - `check_migrations.py`: the agent and month policies of 0005, pinned to `71f35f51…`.
  - `check_ports.py`: the SR-141 fix of §7.
  - `check_gate_report.py`: an empty FI part fails.
  - The tests `test_check_ports.py`, `test_ci_test_parts.py`, `test_demo_s02.py`, `test_gate_report.py` and `test_s03_source_checks.py`. In the last, the S04 one-writer cases name every table of 0005, and each owner's own statements pass.
- `tests/acceptance/test_concurrency.py`, `test_goal_create.py`, `tests/revenueos_testlib.py`, `tests/failure_injection/test_s03_schema.py`, and the nine `tests/security` files (`_db.py`, `_rows.py`, `_s02.py`, `_scratch.py`, `conftest.py`, `test_db_roles.py`, `test_rls.py`, `test_s02_relay_role.py`, `test_s03_schema.py`).
- I looked at every removed line in these diffs as part of reading them. Each removed check is replaced by the same check for 0005 or a stricter one, with the exceptions in "What is left open":
  - the policy count goes 26 → 48 (13 + 13 + 22; 22 = 7 tenant + 8 agent + 6 monitor + 1 month);
  - the table sets and primary keys include the eight new tables;
  - the acceptance tests now compare only the tables that changed. Any other change still shows in the compared dict, so this is equally strict;
  - the 16 role faults moved from the S03 monitor test to `stack_testkit.role_faults`, and all 16 are still there;
  - `tests/security/_s02.py` pins the 0005 grants and policies by hand. It is not read from `role_catalog`.

**What I ran in the worktree (output seen; `taskset -c 0,1`):**

| Command | Result |
|---|---|
| Earlier today, before the hash check of 09:10:57, which they did not change: `check_imports.py`, `check_ports.py` | 0 findings each |
| `check_migrations.py` | `7 file(s) scanned, 0 finding(s)` |
| `check_model_sdk.py` | `75 locked package(s), 325 Python file(s), 0 finding(s)` |
| 09:14 `pytest test_decision.py test_release.py test_tools.py test_ledger_rules.py` | `202 passed, 1 skipped`. The skip is `BLOCKED: packages/agents (A6) has no prompt files yet` |
| 09:14 `pytest tests/ci/test_gate_report.py test_check_ports.py test_ci_test_parts.py` | `276 passed` |
| 09:21 `pytest tests/ci/test_s03_source_checks.py test_s04_source_checks.py test_demo_s02.py` | `687 passed` |

**Not run by me on this tree:** every suite that needs a database, Temporal or a stack. That covers the persistence, usage-race, effect-guard, security, acceptance and FI tests, the scripts in `infra/local`, and `rotation_selftest.py`. In §14.1 I ran the persistence, usage and policy suites on the main tree. The named test files had their listed sha256 then. For the unnamed ones I did not record the hash at run time. ad24b835185b6cade's runs on this tree are therefore a condition (18.6).

**What is left open (no finding; none blocks this commit):**
1. **The prompt files.** `test_the_prompt_files_are_the_released_ones` skips here because `packages/agents/.../prompts` is not in this tree. The prompt hashes of `release.json` are therefore not checked by any test until A6 is committed. The unit part allows a skip, so CI stays green. In A6's commit this test must run and pass, not skip. I check that in that commit's run.
2. **FI row 07** (`test_the_monitor_policies_change_nothing_for_the_other_roles`) now migrates only to 0004. 0005's effect on what the other roles see of the old tables is no longer compared before and after by that row. It is covered differently:
   - the measured rights in `test_s04_agent_db.py`: agent 48; monitor; relay and purge none on the new tables; app append-only;
   - the hand-pinned 0005 catalog in `_s02.py`.
   That is narrower than a before/after comparison. QA can add a 0005 row in the S04 FI part.
3. **`stack_testkit.py`'s image of the catalog** compares constraints by table, name and definition, no longer by oid. A constraint dropped and created again with the same definition is no longer seen. Accepted: the definition is what matters, and oids change on every restore.
4. **`role_catalog.py`'s `_constraint_differences`** reports a missing or changed reviewed index, but not an extra index on `spend_days` or `spend_months`. An extra unique index can only refuse bookings, which fails closed and does not overspend. A non-unique one is harmless. Low; a note for A10/QA.
5. **`test_db_roles.py`** has `AGENT` twice in one set literal. Cosmetic.
6. **The usage race tests** fix the database clock by monkeypatching `ledger._database_time`. Real database time is covered by `test_ledger_zones_db.py` and the tzdata test.
7. **`test_gate_report.py`'s autouse fixture** monkeypatches `fi_modules_on_disk` and `pending_problems`. Two tests read the real tree instead (`FI_MODULES` by `rglob`, and `test_the_pending_files_of_this_repository_are_in_order`).

### 18.3 The assembler's own changes (`own_changes.patch`)

- **`tests/failure_injection/test_s03_schema.py` 39 → 42, part base 193 → 196, FI total 291: approved.** These are three more cases with the agent role and 0005. The S01 floor is unchanged.
- **`test_s03_source_checks.py`: approved.**
  - The section "the states that the code writes" goes back to `HEAD`, because `ca094795` expects the transitions of A8.
  - My sentence in 15.4 that this commit "carries `ca094795…`" is therefore wrong. The commit carries this file with that one section as on `HEAD`.
  - A8's commit brings the S04 section back, in `c07d5565…` or its successor, together with the history check.
- **The two test kits: approved.** They add the agent password, the S04 operator step and the eight tables in `TRUNCATE`. No product code changes.

### 18.4 The old API on 0005: ready, and safe as a step

**The question.** `HEAD`'s `apps/api` accepts only revision `0004` (`store.py` line 125), so on 0005 it is never ready. The coordinator's decision: `SUPPORTED_SCHEMA_REVISIONS = {"0004", "0005"}` until A7 narrows it to `0005`, plus the adapted readiness test. I read `HEAD`'s `store.py` (the command path, lines 318–400 and 700–760), `app.py` (routes, step 5, `_tenant_then_capability`), `capabilities.py` and `decide_goal_command` in the contracts at `HEAD`.

**What the old API does on 0005:**
- **It touches nothing new.** Its code holds no S04 table, `effect_lock`, `requested_roles`, `revenueos_usage`, `revenueos_policy` or `revenueos_agents` (searched: 0 hits). It connects only as the app role. It never writes `tenants`.
- **A goal it creates has `requested_roles` NULL.** The policy treats that as a goal from before S04: the rights that `business_owner` and `enterprise_supervisor` have in common (`decision.py` `_rights_of`).
  - Only these two roles hold `goal.create` (`capabilities.py` lines 50–51).
  - A token that mixes `agent` with a human role is refused on every route.
  - So the result is never wider than the creator's own rights. That is restrictive.
- **There is no spend check.** Step 5 is still the reserved S01 stub, so a new goal gets 202 when the tenant's day or the month is used up. **No money moves because of that:**
  - every call is booked by `reserve` under the three limits before it starts. I read `ledger.py` `2cad9312…` whole at 09:20;
  - in this commit no code calls the ledger at all;
  - once A8 is in, such a goal pauses at its first reservation.
  - The cost is a wrong 202 instead of 429, not an overspend.
- **Commands on goals in S04 states** go through the contracts' `decide_goal_command`, as for every state:
  - `pause` from `running` or `blocked` goes to `paused` and stores the interrupted state. From `paused_budget` it is refused.
  - `resume` of `paused` goes back only to `accepted`, `planning` or `running`. A goal paused from `blocked` is refused (`interrupted_status_not_resumable`).
  - `resume` from `paused_budget` is **always refused**: the old API passes no `budget_remaining_minor`, so the answer is `paused_budget_resume_unavailable`, `invalid_previous_state` or `auto_cancel_due`. That is the restrictive side; a person cannot resume such a goal until A7.
  - `cancel` works from every open state, `running`, `blocked` and `paused_budget` included.
  - The write is `change_status` with the expected `row_version`. It needs the goal's row lock, so it waits for an effect that holds the goal `FOR UPDATE` (`effect_guard`), and the effect reads the status on its locked row afterwards. A pause or cancel therefore never lets an effect through on a stale status. A call that is already running is not stopped by the API: its own limit and the settlement handle it (§8.4), and settling also runs for a closed goal.
- **Reads.** Goals and events are parsed with the contracts at `HEAD`, which know `running`, `blocked`, `paused_budget` and the three S04 events. Events carry no amounts.

**Ruling: the step is safe.** It is accepted on these conditions:
1. `store.py` changes in that one line only, and `test_readiness_db.py` keeps a 503 for every other revision. Those are `0003`, a future `0006`, two rows, and none. I check both against the sha256 and the diff of ad24b835185b6cade's new list. They are not in this release until then.
2. It is a step, not the end state. A7's commit narrows it to `0005` and brings the spend check of step 5 and the resume from `paused_budget`. The S04 gate is not taken with `{"0004", "0005"}`.

### 18.5 Corrections

- **To the first version of this section** (not committed; replaced by this one):
  - "The 65 unnamed files, read in this session" was wrong. Many of those files had been opened only in part or seen through `own_changes.patch`; four never. 18.2 says what is read now.
  - "The Temporal rule is kept word for word" was wrong (18.2).
  - "I searched every diff for removed `assert`, refusal and `raise` lines" stated a search that I did not run as a command. 18.2 now rests on reading the whole diffs.
  - "`test_s04_agent_db.py`, `161 passed` in my run" ran on the main tree, without the hash recorded (18.2).
  - 18.4 item 2 described the SR-147 order the other way round (18.6).
- **To §14–17** (not committed; corrected in place, each marked "corrected 2026-12-30 before commit"):
  - 14.5 and 14.6 now say which A6 and A7 files I read whole, in part, or not at all.
  - 15.4 says what of the history check and its tests I read.
  - 16.1 and 17.1 add what I read of A9 and A8. 16.2 and 17.2 hold only that far.
  - The hash statements of 14.5 and 16.1 say that I compared the first 8 characters.
- **To §12 (committed; this is its dated correction, 2026-12-30).** "Where it had changed, I read it again" is too wide for `ledger.py` at `2cad9312…`. Before §12 I read the changed places only: lines 250–280, 350–395 and 440–480, and a search for savepoints, the zone constraints and the log line. 12.3 rested on those, on the author's faults and on my run.
  - **Read whole now** (09:20, `2cad9312…` in the worktree). 12.3 holds as written.
  - One more thing for A8: `CallsUsedUp` counts only settled runs since the goal entered its state. An open run is answered `Existing` first, so nothing is missed.
- §1–11 and §13: I searched them for "I read", "every file", "I checked" and similar. Those sentences name what was read or run (patches by sha256, job logs, QA's logs), and I found nothing to correct.

### 18.6 Release of exactly this list: given, on these conditions

1. ad24b835185b6cade's runs on exactly this tree are green and reported with their counts:
   - the persistence, API, orchestrator and workers suites;
   - `gate-a07` and `gate-s01`;
   - FI part base with `196 passed`.
   Any file that a run forces to change comes back to me with its new sha256. The API runs need the change of 18.4, which comes back to me first under its condition 1.
2. **SR-147, my ruling on the coordinator's order: accepted.** No local part s03 runs before the commit. The hosted run, started right after the push, is the first s03 run on this tree.
   - **Why I accept it.** The rule of SR-147 is for changes to `packages/contracts`, and this commit changes none. The joint commit lands on the working branch, not on `main`. And the machine cannot take a local part s03 now.
   - **What it costs.** This is less assurance than a local run before the commit. Until the hosted run is green, part s03 has never passed on this tree.
   - **Conditions:**
     - nothing is committed on top until I have read that run's S03 gate job through the API and it is green;
     - every other job is green, except the S04 FI job, which is red by design until its first module (7.6);
     - if s03 is red, the commit is reverted or fixed before anything else, and I am told.
3. Left out, rightly:
   - contracts, which go with A8;
   - the product code of agents, API, orchestrator and workers, except the one line of 18.4 once it is checked;
   - the history check;
   - `pending_s04_*`, the design documents and this file;
   - the S02 security and FI files that expect A7's answers;
   - `_s04.py` and `_s04_stage.py`.

No new finding. Next finding ID: SR-149.

## 19. SR-149: no process ends while the database is frozen; A6's `test_real_times_db.py` (2026-12-30)

### 19.1 What I read and ran

- **Read:**
  - `packages/agents/tests/test_real_times_db.py`, sha256 `6dcb8253b43479adc9697cb1d5c178e4da30bf519b59e19e0f6cbf023adc1c33` (246 lines), whole;
  - `Call` in `agents_testkit.py` (`e290d4c3…`, lines 258–277). It builds `CallModel(engine, adapter)` with no settings, so the test runs on the product's own times.
  - `call_model.py` is still `4a9ef9f6…`, as released in §15.2.
- **Read, not run:**
  - adae3733ac42a84e0's report of its runs: `396 passed in 3:10`; with 2 deliberate faults, 4 of the 9 new tests red;
  - a39739d39000cd131's probe output `scratchpad/a39739d39000cd131/probe1.out` (09:15). With the real processes, real Temporal and `docker compose pause postgres`:
    - 45 s after SIGTERM the agent worker, the relay and the monitor were still there. They ended with code 0 within 0.4 s after the thaw;
    - `revenueos-purge` ended at once (code −15, no handler of its own);
    - the activity-worker case failed before the freeze. Its condition, "one idle transaction", was not reached in 40 s, so that worker is not shown.
- **Not run by me:** the new tests. The load was 9.0 at 09:26, and the coordinator's order puts my runs later.

### 19.2 SR-149 (low): a stop does not end a process while PostgreSQL is frozen

- **What happens.** While the database is frozen, processes keep their connections open and nothing answers, so the stop waits until the thaw. There is no limit after which a process ends on its own:
  - the agent worker waits on the `asyncio.to_thread` thread that is blocked in psycopg. `connect_timeout` and `tcp_user_timeout` do not end it;
  - the relay and the monitor wait in their main thread.
- **Why only low:**
  - no second call and no wrong charge (19.3). The activity itself ends at its limits; only the process stays;
  - a worker that has been told to stop takes no new work;
  - a process that is killed instead loses nothing: money first (§17.2), and the kill tests of A8 (§20).
- **Why it is a finding.** A stop is the operator's control in an incident. A stop that never ends, and has no record that it did not end, is not acceptable for the S04 gate. The operator's only way out is SIGKILL, without knowing that it is safe.
- **Fix: a39739d39000cd131's plan is accepted in principle.** In `process.py` (`StopFlag`), for all five processes: 20 s after the stop, one log line with fixed words, then `os._exit(10)`.
  - **Release conditions:**
    1. A test compares the 20 s with every time that may still be in use: 12 s agent, 8 s activity, 10 s relay delivery. The limit must stay above the largest of them.
    2. The log line is written and flushed before `os._exit`. It holds no text of an error.
    3. The frozen stop is shown with the real processes for the agent worker, the relay, the monitor and the activity worker. The activity worker is the one not yet shown. Each ends with code 10 within the limit plus slack, and the case without a freeze still ends with code 0.
    4. A commit already sent before the exit may still land after the thaw. That is the same case as 19.3, and the test shows that it settles correctly.
  - The purge keeps the default SIGTERM: it ends at once, and its transaction is rolled back. That is unchanged since S02.
- **A9's sha256 of `apps/workers/src` are not released** (a39739d39000cd131's request). Its new list comes back to me.

### 19.3 Ruling: a late result after the thaw is settled as measured, at its true price

- **The test** (`test_a_freeze_before_the_result_is_stored`). The activity answers `result_not_stored` after 5 s. After the thaw, the waiting UPDATE stores `valid` with the true counts (100/10). The settlement then reads a finished call and charges `model_cost_minor`, so measured, here 2 paise.
- **Right, and I accept it:**
  - the call happened once and was paid once at its true price. The estimate of 410 is replaced, not added to;
  - only the settlement says whether an answer counts (§8.6, §17.2). The answer was stored whole, by our own validator, before the commit;
  - it can only happen inside the time of the run. The UPDATE needs the agent's policies: no settlement yet, and the call less than 150 s old. A thaw after that leaves the call unfinished. Then the settlement charges the full estimate as `unknown`. I read this rule again in `ledger.py` `settle`/`_charge` (18.5).
  - The test allows both rows, unfinished or finished with the true counts. Both are right, and which one comes depends on timing.

### 19.4 The four points of 14.5 (before the S04 gate)

| Point | Status |
|---|---|
| The unshortened 120 s and 5 s | **Closed by this file**, once it is green in my run. It uses the product's times (19.1), checks heartbeats under 5 s plus slack, and stores the timeout as `invalid`/`model_timeout` |
| A database frozen | **Closed for `call_model`** by this file, once it is green in my run. `docker compose pause` keeps TCP open and acknowledged, which is harder than a cut network: no TCP limit fires. The frozen *process* is SR-149 and stays open until its fix |
| A real Temporal worker | Open. This file uses `ActivityEnvironment`, not a worker. The A8 Temporal tests and a39739d39000cd131's probe cover it in part |
| Kills at the four fault points | Open for A6. A8's `test_crash_db.py` kills the agent process before its claim and during a call (§20). I check whether that covers all four points when I run A8 |

## 20. A8: the 11 faults and the final hashes (2026-12-30)

### 20.1 What I read (not run)

- `scratchpad/a8_mutations.log` (13 lines) and the script `scratchpad/mut.py`:
  - each fault is one exact replacement (`count == 1` asserted) in a copy of `src`;
  - a plugin (`scratchpad/a8plug/a8_where.py`) fails the run unless `revenueos_orchestrator` is imported from that copy;
  - a fault counts as caught only on exit code 1, with `-x` and the tests named per fault.
- **Result:** faults 1 to 5 and 7 to 11 were caught at once. Fault 6 ("two attempts of `call_model`", `maximum_attempts=2`) was first **not caught**. After a new check in `test_plan_workflow_db.py` it is caught.
  - I read that check (lines 84–96). It compares the scheduled `call_model` of every history with exactly `{(1, 300, 150, 20, AGENT_TASK_QUEUE)}`: attempts, schedule-to-start, start-to-close, heartbeat and queue. A history without any `call_model` gives the empty set, which also fails.
- **Note:** fault 4 is caught by `condition not reached`, a time-out of the test, not a direct assertion. It is still red, and it is the crash defect the author found.
- `scratchpad/full2.log` and the JUnit `a8_final.xml`: `413 passed, 1 warning in 1419.74s`, exit 0, "unchanged" (the author's hash check before and after). The JUnit shows 413 tests, 0 failures, 0 errors, 0 skipped.
- **Hashes:** `sha256sum -c` of the six files in the author's message all give OK:
  - `test_plan_workflow_db.py` `28c078ee…`;
  - `test_replay.py` `57b98b32…`;
  - `STATE_MACHINES.md` `2b1d8aaf…`;
  - `S04_PLANNER_DESIGN.md` `1e42dadd…`;
  - `agent_limits.py` `3c95df95…`;
  - `test_agent_runs.py` `e647620c…`.
  The last two are the hashes approved in 15.5.
- **Conditions of 15.5:**
  - (1) Met. The diff of `STATE_MACHINES.md` changes exactly the two diagram labels and the reason in the table row to `budget_not_available`.
  - (3) In `packages`, `apps` and `tests` the only `SPEND_CAP_REACHED` left is `ErrorCode.SPEND_CAP_REACHED` (the 429, unchanged) and the check and its self-tests. No `SystemReasonCode.SPEND_CAP_REACHED` (searched).
- **SR-148:** design §11.1 row `settlement_missing` now says "if none is open and none has completed" (line 513). That is variant (a). The runbook entries and the test with a completed workflow come with A9 and stay conditions there.

### 20.2 A8 release: still not given

Of 17.5:
- (2) the faults: **met**;
- (5) the final hashes: **met**;
- (4) the contracts change: (1) and (3) are met. (2), part s03 with A8, is the coordinator's;
- (1) my own run of `packages/orchestrator` waits for the coordinator's order (after `gate-fi-base`, `gate-s01` and QA's `test_s03_kill.py`, and a load below 3);
- (3) QA's 4 pending tests are open.

Next finding ID: SR-150.

### 20.3 QA's pending modules (ac3956e664333ece2's report, 09:28; not run by me)

- **The hashes on disk match the report:**
  - `tests/failure_injection/pending_s04_gateway.py` `d9347bc3b802d43a88921634a60dda5a4d6674d8f855b995392e9347d22dd883`;
  - `pending_s04_money.py` `7c8bca35a622c553c3fd68fd9d78cc1f9554737963333f3fc7859d3e8262b62e`.
- **The author's runs:**
  - `pending_s04_gateway.py`: green on the final A8 files, `21 passed`, including the SR-122 test;
  - `pending_s04_money.py`: green only in a run before the last change to `runs.py`, and not repeated since.
- **Condition (3) of 17.5 is not met yet:**
  - I have not read QA's change to `pending_s04_gateway.py`, nor QA's reasons for the four old failures. Whether a test was weakened is for me to judge, and the author has only run the tests.
  - `pending_s04_money.py` runs again on the final A8 files, in my A8 run or in the author's.

## 21. The fix of SR-149 (A9): read, not run (2026-12-30)

- **Read** (a39739d39000cd131's report; the sha256 on disk match it):
  - the whole diff of `process.py` `cd745abd…`;
  - the whole diff of `temporal_client.py` `6bda626c…`;
  - the one-line `stop.install(<name>)` in `activity_worker.py` `baa3a46a…`, `workflow_worker.py` `ba18f88a…`, `monitor.py` `949ca8bd…` and `cli.py` `8700c97e…`, and line 38 of `agent_worker.py` `a0efce11…`, a new file;
  - `tests/test_frozen_stop_db.py` `a0539592…`, 145 lines, whole.
- **What the fix does.**
  - `StopFlag.install(component)` starts a daemon thread. From the stop flag it waits `STOP_SECONDS = 20`, logs one ERROR line (`event=stop`, `error_code=still_waiting`, `component`, `exc_type`), then calls `os._exit(10)`.
  - `StopFlag.failed(exc)` starts the same clock after a fatal SDK error and keeps only the class name of the error.
  - The purge is unchanged.
- **The tests:**
  - the limit is at least 5 s above the agent's `LAST_CALL`, the activity's `LAST_TRANSACTION` and the relay's dispatch timeout;
  - the agent worker, activity worker, relay and monitor are each stopped while frozen. Each ends between 19 and 24 s with code 10, an empty stderr and exactly that line. Neither the test goal's text nor "Synthetic State" is printed;
  - after the thaw the open call is settled `unknown` and the plan is made in run 2 as `measured`;
  - the activity's goal ends with each operation once, and the relay delivers a new event;
  - the workflow worker with Temporal frozen ends in under 25 s (code 0 or 10);
  - a fatal error ends at the limit with `exc_type=RuntimeError` and no text of the error.
- **Conditions 1–3 of 19.2 are met in the code and the tests.** Condition 4 is shown for the unfinished call (`unknown`) here, and for the late commit in A6's test (19.3).
- **One more condition (low):** the forced end must not depend on the log line.
  - `log.error` takes the handler's lock. If the main thread holds that lock while it writes to a stdout that blocks, the thread waits there and `os._exit` never comes.
  - The fix: the exit comes after the attempt to log *or* after a short second limit, whichever is first. Ways to do it: a second timer that exits about 1 s later, or the line written with `os.write` and no lock.
  - A test with a blocked stdout is welcome, but not required.
- **Not yet released:**
  - the whole workers suite has not run on this code, and the file has not run in one piece since its correction (the author's report);
  - the 13 other faults are owed. The three new ones, 14 to 16, are red in the author's output, which I have not read yet;
  - normal stops still end with code 0. The existing process tests show that once the suite has run.
  - My own run waits for the coordinator's order. SR-149 stays open until then.

## 22. Ruling: `infra/local/upgrade-local.sh` and an exception in `test_only_the_message_names_the_step_for_the_local_stack` (2026-12-30)

**Read:** `infra/local/upgrade-local.sh` sha256 `a390c10c519985ce3a0734b44a773ffd95fdc2315aec09d2e83717f2674402aa`, 104 lines, whole. I also read the refusal lines of `s03-operator.sh` (line 54) and `s04-operator.sh` (line 50), and checked that `build/` is in `.gitignore`. **Not run.**

**What the test protects.** The S03 or S04 role comes into the owner's database only by the owner's own act. The test makes sure of that in two ways:
- no program runs the operator step for the local stack;
- no program names the owner's word.
The step itself refuses without the word.

**Ruling: the exception is acceptable, for this one file, on the conditions below.** It does not weaken the protection:
- The gate stays where it is: `s03-operator.sh` and `s04-operator.sh` read the word themselves and refuse without it.
- The script neither sets nor names the word (lines 16–18; it recognises the refusal by its text). `run-with-env.sh` never takes the word from `.env` (§12.4).
- The owner's act is still needed. It changes form: the word is given for one command that does more than the role step. The runbook must say so.

**Conditions:**
1. **QA adds the exception, by file name only.** The test keeps everything else:
   - no other script may call an operator step for the local stack;
   - the word stands in no program, this one included;
   - this file calls the operator steps only with `--stack local` and only `before-migration` and `after-migration`.
2. **The stop message must be true.** Today a run with the S03 word but without the S04 word creates the S03 role in step 3. Then it stops with "no database was changed", which is false because roles are cluster-wide. The same goes for step 2 if `rotate-local-passwords` changes a password in the database: I have not checked whether it only adds new ones to `.env`.
   - Either the message says what was changed, or the script finds both refusals before it changes anything.
   - A test compares the roles and their password hashes before and after a refused run, on a throwaway stack.
3. **The log `build/upgrade-local/log.txt` is created with mode 600** (`umask 077`). Only the terminal tail is redacted (line 33), and the log itself holds the output of `make migrate` and the operator steps. A test on a throwaway stack checks that after a run the log contains no password from that stack's `.env`.
4. **The runbook (`S04_LOCAL_UPGRADE.md`) tells the owner how to give the word for this one command only**, never by `export` and never in `.env`. It also says that the word for S03 and for S04 are separate, and each means that the owner has approved that stage's pull request.
5. **Refused cases, each with a test** (stub or throwaway stack, never the owner's stack):
   - no word: exit 2, no role created;
   - a program still connected: exit 2 before step 2;
   - an unknown, newer revision: exit 2;
   - a repeat after a failure goes on without a second role or migration;
   - `status` changes nothing.
6. The script reads `pg_stat_activity` only once, before step 2. A program started after that is not seen. This is accepted, because the runbook tells the owner to stop everything first. The S03 relay rule (quarantine of unknown events) stays the safety net.

Then I read the script again, with QA's exception and the tests, by their sha256.

Next finding ID: SR-150.

### 22.1 The script read again: version `19dca79a…` of 09:34 (2026-12-30)

- **Read:**
  - `infra/local/upgrade-local.sh` `19dca79a…` (201 lines), whole;
  - `s04-operator.sh` lines 60–117. With no password it refuses at line 116–117. The only earlier steps are the project check and the owner's word (line 114); there is no `docker` call before them;
  - QA's `_local_step_problems` and `test_only_the_owners_upgrade_runs_a_step_on_the_local_stack` in `tests/ci/test_s03_source_checks.py` `c1b23624…` (lines 1090–1144).
  - **Not run:** the script, and QA's tests (QA reports `39 passed` with `-k local_stack`).
- **Condition 2 (a true stop message): met in the code.** Every reason to stop is now found before the first change:
  - a program still connected;
  - a public example password;
  - an unknown revision;
  - a missing word. Each needed step is asked with no password (`env -u`), so it can only refuse, and the script stops on any answer it does not know.
  Step 2 adds only missing passwords to `.env` and never changes an existing value, so no role in the database changes there. The behaviour test of condition 2 is still owed.
- **Condition 3 (log): met in the code.** The log is created under `umask 077`. Every line passes through `without_passwords`, which replaces each `*PASSWORD=` value of `.env` and the login of a URL. The test is still owed.
- **New in this version, accepted:**
  - it refuses under `CI` or `GITHUB_ACTIONS`;
  - it unsets `REVENUEOS_COMPOSE_ENV_FILE`;
  - it refuses an `.env` that is a symlink;
  - before each migration it saves a copy with `pg_dump`, as the superuser over the container's socket, into `infra/local/.state/`. That folder is git-ignored (checked) and mode 700, and the file is mode 600. A dump of one database holds no roles or password verifiers. The copies stay on the owner's computer and are never removed by the script; the runbook should say so.
- **Condition 1 (QA's exception): met in the text check.**
  - The exception is by file name.
  - The calls are limited to `--stack local` / `STACK=local`, the project `revenueos-local` and exactly four known step calls, each only `before-migration` or `after-migration`.
  - The word is not allowed in any program, comments included.
  - No other program may run an operator step on the local stack, also by a name in a variable. Only the Makefile may name the script.
  - There are 11 negative cases. QA's own limit stands: the check reads text, and a call built another way is reported as unknown.
- **Still open:** condition 4 (the runbook, not read) and condition 5 (behaviour tests on stubs or a throwaway stack). I read both by their sha256 when they come.

### 22.2 For 20.3: QA's reasons for the four gateway tests (QA's message of 09:04, read; `pending_s04_gateway.py` `d9347bc3…`, tests at lines 193–425 read)

1. **`test_a_stored_hostile_tool_request_runs_nothing`: accepted.**
   - jsonb drops the padding, so a padded good request is stored as a good one. The raw size case stays in `test_s04_answers.py` and `pending_s04_call.py`.
   - **Note:** the new "5,000 bytes" case carries an extra argument `note`. It is therefore refused for its form, and the size limit of the second validation is not tested on its own here. If no field of a tool request can hold that much text, that is moot.
2. **`test_the_rights_of_the_person_limit_the_agent`: accepted, stricter.**
   - `agent` next to a person's role is denied and recorded `not_permitted`. That is D-47, and `decision.py` `_rights_of`.
   - The run row's `rights` is set to say the opposite of each decision, so the row neither grants nor takes away rights.
3. **`test_a_tool_of_another_agent_type_is_denied`: accepted.**
   - In the "planned" case (plan and run changed after the answer) the stored plan is refused when it is read, before the gateway is asked. That gives no tool and no decision row, then `blocked` with `plan_not_usable`.
   - Safe. The record of it is the block and its event, not a `policy_decisions` row. A changed stored plan needs an owner's write, which the role catalog prevents.
4. **`test_a_suspension_that_is_committed_first_wins` (SR-122): accepted, stricter.**
   - It waits through `pg_locks` for an uncommitted write on `tenants`, and requires `run_tool` to have waited more than 1 s. Then `tenant_not_active` or `tool_denied`, no tool, and a final `pre_dispatch` deny with `goal_not_active`.
   - The suspension is written through `db.sql`, which is set-up under 15.3 condition 1.
- **Condition (3) of 17.5:** the reasons are judged, and no test was weakened. It is met once QA's own run of the whole file, and of `pending_s04_money.py`, on the final A8 files is green with sha256. ac3956e664333ece2's `21 passed` is the implementer's run.
- **QA's new pins** need my approval with A8, after the runs:
  - base 197;
  - s03 101;
  - s04 94;
  - S01 3488 in 66 modules.
  `test_the_policies_of_s04_change_nothing_for_the_older_roles`, the answer to 18.2 point 2, is written and not yet run.

Next finding ID: SR-150.

## 23. The final list of the joint commit: released (2026-12-30)

**Checked (output seen):**
- `scratchpad/ad24/FILES.txt` is sha256 `acd935139bf2683741d95ecacab79481c4ac3ca919a55c26808009801797a131`: 86 files on `76d6445`.
- `sha256sum -c` of all 86 in the worktree `scratchpad/sr139`: all match. `git status` shows exactly 86 paths.
- Against the list of §18 (`0e2d38e4…`, kept as `FILES_1.txt`): 81 of its 84 files are unchanged, 3 changed and 2 are new. Those five are the files of `second_changes.patch` `b9f33718…`, which I read whole.

**The five files:**

| File | sha256 | Ruling |
|---|---|---|
| `apps/api/src/revenueos_api/store.py` | `eb19dbe0f4651a7e1388fc2367eacece037f5813748253ceec16a7a1e5fbadbf` | **Released.** Only `SUPPORTED_SCHEMA_REVISIONS = {"0004", "0005"}` and a comment change. That meets condition 1 of 18.4 |
| `apps/api/tests/test_readiness_db.py` | `1a2c16e6bc907fc8eea1728e122bde85cd07ccd2ff0101d53f1ae567f0a34188` | **Released.** Ready on 0004 and 0005. 503 on `0003`, `0006`, `0004x`, `0005x`, blank, none, two rows, and no right to read. Taking the random `request_id` out before the word search keeps the search strict for the rest of the answer |
| `tests/security/unit/test_s04_policy.py` | `13aab17d6641e6b670c7208bf0a6ae57cd53117798f9a8f90e95580df39dcaa9` | **Released.** `test_the_prompts_that_are_used_are_the_released_ones` is removed, not skipped, because it imports A6. A removed test is right here: a gate counts a skip as a failure. **Condition:** it comes back unchanged in A6's commit and must pass there, together with the prompt test of 18.2 point 1. The floor then returns to 3364 |
| `tests/ci/check_gate_report.py` | `d9f3a1b5a656fa668da22edd9433228a7634fa72570168df7171b54e00c84db3` | **Released.** `S01_MIN_PASSED` 3364 → 3363, with the reason in the history comment. The FI pins are unchanged |
| `tests/ci/test_gate_report.py` | `fbad34c0e37a17ffedbd852d16a423c71ac6845373711dd18ee71634f1d63354` | **Released.** `test_s04_policy.py` 151 → 150 in `REAL_SHAPE` |

**The runs** (ad24b835185b6cade's; I read the result lines of its logs in `scratchpad/ad24/`):

| Run | Result |
|---|---|
| `gate-s01` | `RESULT: PASS`, `3363 passed … 3 excluded`, floor `3363 >= 3363`, 65 required modules (09:36:51) |
| `gate-a07` | `RESULT: PASS` (09:12:49) |
| FI base | `196 passed … RESULT: PASS` |
| API | `1156 passed`. The earlier `1147 passed, 8 errors` came before `store.py` changed |
| persistence | `693 passed` |
| usage | `156 passed` |
| policy | `257 passed, 1 skipped`, the skip of 18.2 point 1 |
| orchestrator | `121 passed, 4 xfailed` |
| workers | `340 passed` |

- The 4 `xfailed` are the D-65 marks of the committed S03 tests at `HEAD`, not S04 work. Rule 7.1 binds S04; A8's commit removes them. §17.1: no S04 test has `xfail`.
- I did not run these myself on this tree. Of my own runs, 18.2 still stands; the five files touch none of those tests.

**Release: the 86 files of `acd93513…`, exactly as in the worktree.** All conditions of 18.6 stand:
- the demos and `test-rotation`, which are still running, are green, or the commit stops;
- the hosted part s03 right after the push is read by me before anything is committed on top;
- if s03 is red, the commit is reverted or fixed first.

Next finding ID: SR-150.

## 24. My A8 and A7 runs, two rulings, and what I read: role catalog, guard, upgrade-local (2026-12-30)

### 24.1 Runs (output seen; `taskset`, nice; my own throwaway stack, removed afterwards)

| Command | Result | Counts? |
|---|---|---|
| `pytest packages/orchestrator` (A8), one core, 09:37–10:00 | `1 failed, 412 passed in 1379.21s`. The failure: `test_a_flood_of_signals_costs_one_read_a_second_and_continues_as_new`, line 188: the signal after the cancel got NOT_FOUND "workflow execution already completed" | **No.** The hash check after the run failed: `role_catalog.py` changed at 09:44 during the run (24.3). So the run was not on one state |
| The same flood test, alone, twice on the same tree | `1 passed in 17.89s`, `1 passed in 19.56s` | No, only for the reading of the failure |
| `pytest apps/api/tests` (A7) without a database | `1097 passed, 189 skipped`; the skips are BLOCKED (no `revenueos_test` database) | No: too many skips |
| `pytest apps/api/tests` (A7) on my throwaway stack `revenueos-s02test-ca55c1c2db` at 0005 | **`1286 passed in 100.18s`**, junit: 0 failures, 0 errors, 0 skipped. The 84 hashes of `apps/api`, `contracts`, `usage` and `persistence` src (`role_catalog.py` `90db2bbf…` among them) are equal before and after | Yes, for these 84 hashes (`scratchpad/s03review/a7run/before.sha`). If one of them changes before the commit, I repeat it |
| `pytest tests/ci/test_local_stack_guard.py tests/ci/test_upgrade_local.py` (no Docker) | `109 passed in 7.65s` | Yes, for `run-with-env.sh` `379b82a7…`, the guard test `d16e9588…`, `upgrade-local.sh` `7ba15e35…`, `test_upgrade_local.py` `dc2f596f…` |

After the runs: no container and no volume of `ca55c1c2db` is left.

The flood failure, from reading: a read that was still pending saw `cancelled` and ended the workflow before the last signal. That is the right behaviour of the workflow; the test sent one signal too many. The coordinator says that `ac3956e664333ece2` confirms this and fixes the test. I have not read that fix. **Not run again now**, on the coordinator's word: one run of `packages/orchestrator` on the final files of A8, A9 and QA counts, when the coordinator says they are frozen. A8 stays unreleased until then.

### 24.2 Ruling: two test files may name the owner's words

`test_no_program_of_the_repository_gives_the_owners_word` (in `test_s04_agent_db.py` and `test_s03_monitor_db.py`) is red, because `tests/ci/test_s03_source_checks.py` (`c1b23624…`) and `tests/ci/test_upgrade_local.py` (`dc2f596f…`) name the words.

**Ruling: accepted as proposed.** Exactly these two paths are added to `allowed` in both tests. No pattern and no folder. Building the word from parts is not accepted, because it hides the word from the very search that this test does.

Why:
- `test_s03_source_checks.py` names the words only in order to look for them (line 1104) and in its fault cases (lines 1137–1138). It gives them to no program.
- I read `test_upgrade_local.py` whole (229 lines). It does give both words to `upgrade-local.sh` (`BOTH`), but only inside `tmp_path`:
  - copies of the script and of the two real operator scripts;
  - its own `.env` with a random password;
  - stand-ins for `run-with-env.sh`, `make` and `docker`, first in `PATH`. The stand-in for `run-with-env.sh` refuses any call that is not on its list (exit 98).
- The only real program that gets the word there is `s0X-operator.sh before-migration`, called by `ask_operator` without a password. I read both scripts there: `s04-operator.sh` refuses at the password check (lines 118–119), before `psql_socket` and before any `docker` call. In the test, `docker` is the stand-in anyway, and `test_from_every_starting_point` would see a `docker` call in `changes()`.
- So the word reaches only a stub. No stack is reached, and no throwaway stack either.
- QA's check still forbids the words in every program, `upgrade-local.sh` included.

The ruling holds for these two files at these hashes. If another file comes to name a word, or if one of the two starts a real stack, a new ruling is needed.

### 24.3 Review 18.2 point 4: an extra index on the spend tables (`role_catalog.py` `90db2bbf…`, `test_s04_agent_db.py` `e8a05474…`)

**Read:** the diff of `role_catalog.py` against HEAD (+10/−3), `_CONSTRAINTS_SQL` (lines 400–408), and the new test `test_an_extra_index_on_a_spend_table_is_named` with its three cases. **Not read:** the rest of the test file. **Not run by me:** the new test. The author reports `393 passed, 2 failed`; the 2 are the test of 24.2.

What the change does:
- Every index on `spend_days` and `spend_months`, except the primary keys, is now compared: the two reviewed ones by their definition, and any other one as `unexpected index: <name> <definition>`.
- This is in `catalog_differences` and in the start check of the app role. So the API, the activity worker and every other process on the app role refuse to start. The relay's check is unchanged, which is right: it has no right on these tables.
- An index is told from a constraint by `pg_get_indexdef`, which starts with `CREATE`. Constraint definitions never do.
- The three cases are a plain index, a unique expression index, and a unique constraint (seen through its index). They cover point 4 as I wrote it.

**Point 4 is closed in code.** My own run follows in the final run of `packages/persistence`.

Open note N24-1, for the author: the primary keys are left out (`NOT i.indisprimary`). So a primary key that is replaced by another one with other columns is not seen by this check. Please say which test or check sees a changed primary key of `spend_days` or `spend_months`. If none does, compare its definition here too. This is not a finding yet.

### 24.4 The guard for the local stack (`scratchpad/ad24/guard.patch` `c59fa4ab…`)

**Read whole:** the patch (`run-with-env.sh` +34 and the new `tests/ci/test_local_stack_guard.py`, 173 lines). `git apply --reverse --check` shows that the tree holds exactly this patch. Run: see 24.1, green.

What I checked:
- Every `compose` subcommand outside the `READS` list is checked. That includes an unknown one, an empty one, and any option before the subcommand except `--profile`. That is the restrictive default.
- No answer from docker, or a container without a folder, means a refusal.
- `REVENUEOS_REPLACE_STACK_OF` must name the other folder exactly. It does not come from `.env` (tested), and it does not free a third folder.
- The gate stack is not asked, which is right: it has its own project name.

**Ruling: accepted.** It goes in with A8/A9, as planned.

**SR-150 (low): the guard protects the containers of the other copy, not its databases.**
- `exec` is a read for the guard. So these steps go through from a second copy unchecked:
  - `upgrade-local.sh` (its `pg_dump` runs via `compose exec`);
  - the operator steps (`psql_socket` is `docker compose … exec` as the superuser over the socket, with no password);
  - `make migrate` (over TCP).
- All of them reach the database of the first copy.
- With a `.env` copied from the first copy, `upgrade-local.sh run` in the second copy would create roles in the first copy's stack and migrate its databases. With a `.env` of its own, it stops already at `look` (wrong password) before any change.
- Only local, synthetic data, and the owner's word is needed. Hence low.
- **Recommendation:** before its first change, `upgrade-local.sh run` uses the same check of the folder, for example through a `run-with-env.sh` mode that only checks. The `before-migration` steps of the operators on the local stack do the same.
- **Not blocking** for the guard or for the second commit. It is open until a fix and a test are read.

### 24.5 `infra/local/upgrade-local.sh` `7ba15e35…`: the conditions of 22

**Read whole:** the script (201 lines) and `test_upgrade_local.py` (229 lines). **The runbook `S04_LOCAL_UPGRADE.md` (`6e18ea98…`, 166 lines): read only** in lines 49–60, 104 and 131–132, not whole.

| Condition (22) | State |
|---|---|
| 1 exception by file name | met (22.1) |
| 2 a true stop message | **met.** Every check for the word now comes before the first change. `ask_operator` asks without a password, and `stop_here` comes before step 2. Tested: `test_without_each_word_that_is_needed_nothing_changes` (all files equal, no change call) |
| 3 log mode 600, no password in it | **met with a stub, less assurance than asked.** `test_from_every_starting_point` checks mode 600 of the log, the copies and `.env`, and that no password is in the log or on the terminal. The stand-in for `make` prints a password and a URL with a login. I had asked for a throwaway stack; the real output of `make migrate` is not in this test |
| 4 runbook: the word for one command only | **met in the lines I read** (55, 60, 49–50: one command, never `export`, never `.env`, a word for each pull request). The rest of the runbook is not read |
| 5 refused cases, each with a test | **met with stubs:** no word, a program still connected, an unknown newer revision, `status` without change, and a repeat after a failure without a second role or migration. Also: CI, no answer, an example password, and a link instead of `.env` |
| 6 `pg_stat_activity` only once | accepted as before |

The test file says itself that the upgrade of real databases is not proven here. That stays open, as less assurance. The demo in the owner's own stack is the owner's step, not mine.

### 24.6 Ruling: SR-147 for the second commit

I have not seen the change to the contracts in the second commit. So the exception of 18.6 ("no local s03; hosted run first") is **not carried over by itself.**

A hosted run instead of the local FI part s03 is accepted only if all of these hold:
1. I have read the hosted S03 gate job of run `52723590489` on `30d0cb5`, and it is green.
2. The coordinator gives me the list of changed contract files with their sha256, and I read the diff. If it changes a field or a schema that an S03 program (monitor, relay) reads or writes, the local FI part s03 runs first.
3. The commit goes only to the branch, never to `main`. I read its hosted S03 job before anything is committed on top. If it is red, the commit is reverted or fixed first.

If one of these does not hold, the local FI part s03 runs before the commit.

### 24.7 Still open, from this section

- A8: one run of `packages/orchestrator` on the final files.
- `persistence` with `test_an_extra_index…` and with 24.2 in both tests.
- SR-149 (21) and SR-150 (24.4).
- N24-1 (24.3).
- The hosted S03 job of `30d0cb5`.
- The runbook read whole.

Next finding ID: SR-151.

## 25. The hosted run on `30d0cb5`, and the ruling of 24.6 for the second commit (2026-12-30)

### 25.1 Hosted run `52723590489`: read by me (read-only `gh api`)

- **The run:** `head_sha` `30d0cb5e9cc8b05b3223d0e019344226694de606`, branch `claude/loving-feynman-dqvv4d`, `workflow_dispatch`. Status completed, conclusion `failure`.
- **Jobs:** 13. Twelve are `success`. One is `failure`: "S04 gate", job `163175208983`.
- **S04 gate:** I read its log. It fails with `check-gate-report: FAIL: part s04 of FI_PARTS names no module, so nothing would be tested`, then `RESULT: FAIL (no module to run)`, exit 2. This is red by design, as planned.
- **S03 gate, job `163175209071`:** I read the whole log, 824 lines, saved as `scratchpad/s03review/hosted_52723590489/s03.log` with sha256 beginning `30c52eb68cdb77c7`.
  - It collected 95 tests, and the suite line is `95 passed in 1540.34s (0:25:40)`.
  - The `PASSED` lines by module:
    - `test_s03_activities.py` 12
    - `test_s03_kill.py` 29
    - `test_s03_monitor.py` 8
    - `test_s03_processes.py` 16
    - `test_s03_relay.py` 30
  - The result check: `OK: 95 passed, 0 failed, 0 errors, 0 skipped, 0 excluded; floor: 95 >= 95 passed, 5 modules each with its pinned count`. Gate exclusions: `EXCLUDED: 0`.
  - The FI stack was taken down: containers 0, volume present 0, `probe_roles_remaining=0`.
  - `RESULT: PASS` at 10:09:12Z.
- **What this means:** the condition of 18.6 and 23 ("the hosted part s03 right after the push is read by me before anything is committed on top") is met for `30d0cb5`. SR-147 is closed for the joint commit. The floor of 95 is the one in this commit; QA's new pins are not part of it.

### 25.2 Ruling 24.6 for the second commit: the hosted way is not accepted; part s03 runs locally first

**What I read:** the contract diff against HEAD, +6/−6 lines in 4 files:
- `agent_limits.py` `3c95df95bd04…`: a comment only;
- `events.py` `70202e35d948…`;
- `test_agent_runs.py` `e647620c2d4a…`;
- `test_workflow.py` `5d0b459501bd…`.

These are the hashes the coordinator gave, and they match the tree.

The change that matters:
- `SystemReasonCode.SPEND_CAP_REACHED = "spend_cap_reached"` becomes `BUDGET_NOT_AVAILABLE = "budget_not_available"`.
- `GoalBudgetPausedPayloadV1.reason_code` becomes `Literal[BUDGET_NOT_AVAILABLE, COST_OVERRUN]`.
- The error code `ErrorCode.SPEND_CAP_REACHED` (429) is not touched.

Who writes the new value: only `packages/orchestrator/.../activities.py:477`, as the coordinator says. I confirmed this with a search. No worker source names the value.

Who reads it: **the relay does.** `apps/workers/.../consumer.py` `parse_event` validates every delivered event with `revenueos_contracts.parse_event_for_consumer`. That includes the payload of `goal.budget_paused` against this `Literal`. A `ValueError` becomes `InvalidEvent`, and the relay quarantines that event (`quarantined_rejected`).
- So the change narrows what an S03 program accepts.
- An event that is stored with `spend_cap_reached` would now be quarantined, not delivered.
- The monitor does not read `reason_code`: its `cost_overrun` is a finding name of its own.

That is condition 2 of 24.6, so **the local FI part s03 runs before the second commit.** I agree with the coordinator: QA's planned local run of the S03 FI files on the frozen A8 files is that evidence. It counts if:
1. it runs in one piece, on the frozen files, and their sha256 are listed, `events.py` `70202e35…` among them;
2. it has all 5 modules, each with its pinned count, and 0 failed, errors, skipped or excluded, read in the output;
3. it runs on a throwaway FI stack only.

If these hold, no exception is needed. The hosted S03 job of the second commit is still read by me before anything goes on top.

Open note N24-2, for the author of the change: say why no `goal.budget_paused` event with `spend_cap_reached` can be stored anywhere it would still be relayed. My reading is this:
- the only writer is S04 code on the branch;
- the owner's stack gets 0005 only through `upgrade-local.sh`, with the new code;
- throwaway stacks are removed.

If that holds, no migration of stored events is needed. A test is not needed either: `apps/workers/tests/test_relay_temporal_db.py:126` already delivers `budget_not_available`. This is not a finding.

### 25.3 Taken over by the coordinator

The coordinator took over all rulings of 24. SR-150 and N24-1 are given to the author, for the second commit. The review file stays uncommitted until that commit.

Next finding ID: SR-151.

## 26. QA's runs of condition 17.5 (3) on the final A8, and the pins of part s04 (2026-12-30)

### 26.1 What QA reports, and what I checked

**QA's report:** QA ran both whole files on the final A8, one after the other, between 09:59 and 10:07 UTC:
- gateway: `21 passed in 328 s`;
- money: `54 passed in 136 s`.

These are QA's runs, not mine. I did not see their output.

**Checked by me (output seen):**
- **The two files**, now renamed to `tests/failure_injection/test_s04_gateway.py` and `test_s04_money.py`, have the sha256 that QA names: `8dd1fb7a…` and `7c8bca35…`. The `pending_` names no longer exist.
- **The four product files** have the hashes that QA names: `goal_workflow.py` `5ffb562b…`, `activities.py` `c12c8e57…`, `runs.py` `b8d5d487…` and `timers.py` `9345a373…`.
- **The gateway file against `d9347bc3…`**, which I read in 22.2. The `diff` shows two comment lines only (lines 171–172). They say that a stored tool request cannot have a wrong size by itself, and that the size limit is tested on the raw answers. For the latter, `tests/security/_s04_hostile.py` has `padded()` and the oversized plan answers (section 2, S04-SEC-02). I accept this as the answer to my note 22.2 (1).

**So condition 17.5 (3) is met.** That rests on QA's word for the counts, and on my hashes for the state. Still open for A8: my own run of `packages/orchestrator` on the final files (24.1).

### 26.2 Pins

- **Part s04 = 169 is approved.** By my collection (`pytest --collect-only`) the part has `test_s04_call.py` 20, `test_s04_gateway.py` 21, `test_s04_money.py` 54 and `test_s04_schema.py` 74, which makes 169.
- **Not yet approved:**
  - base 197;
  - s03 101;
  - the total of 467;
  - the S01 floor of 3573 in 67 modules (I have not counted it myself).

  QA asks me not to approve base and s03 before QA's runs of `test_s03_kill.py` (30 of 35 green, corrections not run yet) and of the new row 07 (0004 to 0005, 3 red tests from a name used twice). I approve these four with QA's final report, after counting them myself.

Next finding ID: SR-151.

## 27. QA's changes to the S03 tests for A8: first reading, before the approval of base and s03 (2026-12-30)

**What I read:**
- QA's list of the changes, old to new.
- The whole diff of `tests/security/_s03.py` (`c520dc39…`) and `tests/security/_relay.py` (`e6c1a0b2…`).
- In `test_s03_kill.py` (`5c65496d…`), only `_answers_used_once`, lines 446–462.

**Not read yet:** the rest of the diff (`test_s03_kill.py` +316 lines, activities, relay, processes, monitor, schema, `test_s02_processes.py`). QA is still correcting `test_s03_kill.py`, so I read those once the files are final. **Not run by me.**

**Accepted from what I read:**
- The open states now include running, paused_budget and blocked; S04 writes them.
- The system events now include all of S04's.
- A system `goal.cancelled` is allowed only from `paused_budget`. That is stricter than before.
- New check: every used answer has a paid call (`measured` or `overrun`), and a task's answer needs a plan.
- The five new log keys are those of design 18.

**Notes for QA, to settle before I approve base and s03:**
- **N27-1.** The check "used twice in one phase" is in `test_s03_kill.py` only (`_answers_used_once`). Keys are compared without the run number now. So the PRIMARY KEY `(tenant_id, goal_id, operation_key)` no longer stops two uses of one phase, because the keys `used:task:1:2:1` and `used:task:1:2:2` are both allowed. I ask for the query "used twice in one phase" to go into `_PROBLEMS`, so that every stage checks it at its end, not only the kill tests.
- **N27-2.** In `_answers_used_once`, "paid twice" counts only `outcome = 'measured'`. A phase that is paid once as `measured` and once as `overrun` is not seen. Please count both paid outcomes, `measured` and `overrun`.
- **N27-3.** `"a step out of order"` now looks at keys (`step:`) that S04 no longer writes, so it can never find anything. Either remove it, or say why it stays: a goal begun under S03 still has such keys.

These are notes, not findings. The approval of base 197 and s03 101 waits for QA's final runs (26.2), the answers to N27-1 to N27-3, and my reading of the rest of the diff.

Next finding ID: SR-151.

## 28. N24-1 and SR-150: the fixes read; a ruling on the entries that are still unchecked (2026-12-30)

### 28.1 What I read and ran

**Read whole:**
- `infra/local/stack-folder.sh` (`58049d66…`, 28 lines).

**Read as a diff against HEAD:**
- `run-with-env.sh` (`0f6609be…`), the parts about `check-folder` and `only_reads`;
- the folder-check hunk in each of `s02-operator.sh` (`b27f5b07…`), `s03-operator.sh` (`9d43540d…`) and `s04-operator.sh` (`1465d9c1…`);
- `Makefile` (`70ff09e5…`), `own_folder` in `migrate` and `test`;
- `upgrade-local.sh` (`704bffc2…`), line 157;
- `role_catalog.py` (`cb790ef2…`).

**Not read:**
- the new cases in `test_s03_monitor_db.py` (`3c98145a…`), `test_s04_agent_db.py` (`56fe558e…`) and `test_local_stack_guard.py` (`a9bffcf9…`);
- `stack_testkit.py` (`14f80c6c…`).

**Run** (output seen; no Docker): `pytest tests/ci/test_local_stack_guard.py tests/ci/test_upgrade_local.py` gives **`120 passed in 13.83s`**.

**Not run by me:** the database tests of the operator steps, and the new primary-key cases. These need the owner's word on a throwaway stack. They come with the final run of `packages/persistence`.

### 28.2 Judgment

**N24-1 is closed in code.**
- `spend_days_pkey` and `spend_months_pkey` are now in `WINDOW_INDEXES`, each with its exact `pg_get_indexdef`.
- `NOT i.indisprimary` is gone. So a missing primary key, a changed one, or an extra index is reported, and the processes on the app role refuse to start.
- One remaining gap, which I accept: the check compares the definition of the index. So a plain UNIQUE index with the same name and the same columns in place of the primary key is not seen. It would still give the same uniqueness, and the columns are NOT NULL. No new note.

**SR-150 is fixed for the three entries named.**
- The check is one function, used by `compose`, by `check-folder`, by `make migrate` and `make test`, and by `upgrade-local.sh` before its first change.
- In the three operator steps, `before-migration` runs it for `revenueos-local`. It comes after the word, the password and the names of the databases, and before `check_whose_database` and the first `docker exec`. It also runs when an operator step is called without the wrapper.
- A refusal comes before any change, with exit 2. A missing folder or no answer from docker is a refusal too.

### 28.3 Ruling on the entries that are still unchecked (the author's point 5)

These entries also change the local database, its roles or `.env`. From a second copy with a copied `.env`, or by the superuser socket without any password, they would reach the first copy's stack:
- **`rotate-local-passwords.sh`** (`ALTER ROLE` as the superuser over the socket). This is the worst case. It changes the passwords in the first copy's database and writes them only to the second copy's `.env`, which locks the first copy out.
- `make seed` (writes as the owner);
- `make inspector` (creates a role);
- `make api`, `make worker`, `make relay-once` and `make purge-keys` (write as the app, relay or purge role).

These only read, and need no check: `after-migration` of the operator steps (they only compare), and `make check-events`. The demos and the gate use stacks of their own.

**Ruling:**
1. **`rotate-local-passwords.sh` gets the same check before its first change, with a test that is red without it.** This is a condition for closing SR-150.
2. `seed`, `inspector`, `api`, `worker`, `relay-once` and `purge-keys` begin with `$(own_folder)`, as `migrate` and `test` do now, with one test for the list. This is also a condition for closing SR-150. It can come in the second commit or later; until then SR-150 stays open (low).
3. The coordinator decides when these come.

Next finding ID: SR-151.

## 29. The fix of the flood test, and 17.3 point 2 judged again (2026-12-30)

### 29.1 `signal_the_end` (`orchestrator_testkit.py` `6af38712…`)

**Read:** the new helper, lines 353–360. I have the sha256 of the three files: `orchestrator_testkit.py` `6af38712…`, `test_workflow_db.py` `76307baa…` and `test_plan_workflow_db.py` `7e731ac3…`. I have not read their other changes, the 6 places where the helper is used. **Not run by me.** The author reports `74 passed` for the two files in the normal order.

The helper accepts only `NOT_FOUND` together with the message "workflow execution already completed". Any other error, an unknown workflow among them, still fails. The checks after the signal are unchanged. This fits my reading of the failure in 24.1, and it does not hide a lost workflow. **Accepted.**

**N29-1 (test isolation).** The author reports one more thing. If `test_workflow_db.py` runs before `test_plan_workflow_db.py`, then `test_the_way_of_a_goal_leaves_only_codes_in_the_history[good]` fails. The reason: its agent also serves a goal that an earlier test left open.
- So one test file's result depends on the order of the files. A test that leaves work open can also make a later test green that should be red.
- I ask for each test to leave no open goal behind, or to use a task queue of its own, with a test that runs the two files in both orders.
- Until then the final A8 run uses the normal order, and the order is written down with the result.
- This is not a finding.

### 29.2 17.3 point 2, again (a dated addition; 17.3 itself is not changed)

In 17.3 (2) I accepted this: a plan that the rest of the budget cannot pay for counts as an attempt (`plan_not_usable`), and after `MAX_COUNTED_ATTEMPTS` the goal is `blocked`.

The author of A8 now points to a consequence that the question did not show. "The rest" is the lowest of the three limits: the goal's own, the tenant's day, and the month. The author measured this with a plan of 2,460 paise and a planning call of 5 paise:

| Left | The goal goes to |
|---|---|
| 410 to 414 | `paused_budget` |
| 415 to 2,464 | `blocked` |
| from 2,465 | it runs |

A blocked goal cannot be resumed, even though the day limit is full again the next day.

**My judgment:**
- **Money:** nothing is overspent; no overspend was measured. Both ways fail closed, so there is no security finding.
- **The goal's own limit:** for that limit, `blocked` stays right. The goal can never pay for this plan.
- **The day or month window:** for a shortage there, `blocked` with `plan_not_usable` names a false reason. The plan is usable, only the money of the window is short. And a temporary shortage becomes the end of the goal. That is the same fault that 17.3 meant to avoid ("not a false budget used up"), in the other direction.
- **So I narrow my acceptance in 17.3 (2) to the goal's own limit.** For a shortage in the day or month window I recommend `paused_budget`, with its checks:
  - a resume is refused while less than one model call is left;
  - a new plan call is reserved again, within `MAX_CALLS_PER_PHASE`;
  - the auto-cancel comes after 7 days.
- This is a product decision with a change of the contract, so it is for the coordinator and the owner. If the behaviour stays as it is, the runbook and the API must say plainly that `blocked` can come from a short day limit, and that it is final.

Next finding ID: SR-151.

## 30. A plan refused only for lack of money: what the design text (5.5 and 12) must show before I rule (2026-12-30)

The coordinator's decision:
- If money is the only reason, the goal goes to `paused_budget` with `budget_not_available`, at the first refused plan. This holds for **all three limits, the goal's own included.**
- This does not count as a plan attempt.
- The paid call counts towards `MAX_CALLS_PER_PHASE`.
- The same locks, and the lowest of the three limits.
- Every other fault of the plan comes first.
- The runbook tells the owner to cancel a goal whose own limit is too small, and to create it again.

My acceptance in 17.3 (2) rested on incomplete information (29.2). **The new design text is not there yet.** `S04_PLANNER_DESIGN.md` is at `1e42dadd…`, changed at 09:03, and its 5.5, 11 and 12 still hold the old rule. I read 5.2, 5.5 and 11 as they are now.

So this is no ruling yet. It is the list of what the text must answer. I rule on the text at its hash, before the code.

### 30.1 The goal's own limit included: no safety reason against it

**I see no safety reason against the coordinator's step beyond 29.2.**
- Money: every booking still goes through the reservation under the locks, with the lowest of the three limits. So nothing can be spent above a limit.
- A plan that is too large, chosen by the model, leads only to `paused_budget`. From there only a person goes on, and the system ends it after 7 days.
- Reasons (a) to (c) are right, and they withdraw my "for the goal's own limit, `blocked` stays right" from 29.2.

**One statement in the decision is not right, and the text must not repeat it.** A vain resume is **not** bounded by `MAX_CALLS_PER_PHASE`.
- Every resume is a transition and sets `status_entered_at` again (5.5). So it starts the count of 5 again.
- The real bound is this: at most **one paid plan call per act of a person**, and in all only the goal's own rest. Each vain call takes its measured price from the goal's own rest. With the author's measurement, 5 paise for a planning call, there could be some hundreds of vain resumes until the own rest falls below 410, each by a person.
- The text must give this bound, and the table "Why it gives the agent side no new calls" in 5.5 must get the new row `planning → paused_budget` (plan refused for money).

### 30.2 The points the text must answer

**A. Spending through repeated resuming.** The text must show one of these two:
1. **(preferred)** The plan that was refused for money is stored as checked. A resume takes it again without a new model call, and checks only the money: reservation, under the locks, the lowest of the three limits. It uses the key `used:plan:<n>` exactly once. Then a vain resume costs nothing.
2. Or the pause stores the amount that the plan needed (calculated by the code, never by the model). The resume of such a goal needs at least that amount plus 410, or it is refused with 409 `budget_not_available`. If the goal's own rest can never reach it, the resume is always refused, and only cancel or the 7-day end is left.

Without one of these, I accept the bound of 30.1 only if the text and the runbook name it.

**B. An unusable plan cannot be passed off as a money problem.**
1. The money check comes last, after the schema, the second validation, the gateway or policy and every limit of the plan (tasks, `MAX_PLAN_CHAIN`, …). A plan with any other fault goes to `blocked` with `plan_not_usable`, also when it is too expensive too.
2. The cost of the plan is calculated by the code from the checked plan and the constants of 5.2: calls times 410. Never from numbers that the model gives.
3. The record names which limit was short (`limit_kind`: goal, tenant day, global month), without an amount. A budget that is not known (`SpendWindowConflictError`) is also `budget_not_available`, with nothing changed.

**C. Further points:**
1. **Locks:** goal, then tenant (shared), then day, then month (5.3). The money is read in the same transaction as the state change and the event.
2. The paid plan call is settled (`measured`) before the decision. Only the answer of a `measured` run is used.
3. The event is `goal.budget_paused` from `planning`, with the stored state `planning`. So `budget_pause_state_invalid` and the 7-day end stay as they are. 11 must say that this pause can now also come at the start of the phase `plan`.
4. **Counts:** not a counted attempt (`MAX_COUNTED_ATTEMPTS` unchanged), but one of the `MAX_CALLS_PER_PHASE`. A resume starts this count again (30.1).
5. **Tests, each red without the change:**
   - the bounds of the measurement (414, 415, 2,464, 2,465 paise), for each of the three limits;
   - a plan with another fault that is too expensive as well: `blocked`;
   - repeated resumes on one day, with the number of plan calls and the sum of money;
   - with A1: a resume with enough money and no new model call;
   - with A2: the refused resume;
   - an unknown window: refused, nothing changed.
6. **Contract:** `budget_not_available` is already allowed for `goal.budget_paused` (25.2). If the transition table or the reasons of 12 change in the contracts, 25.2 applies again: the local FI part s03 runs on the final files before the commit.

Next finding ID: SR-151.

## 31. Ruling on the design text: a good plan that costs more than is left (`S04_PLANNER_DESIGN.md` `7dc6dff3…`) (2026-12-30)

### 31.1 What I read

The text is `7dc6dff3e79fd0e7a7987ff3b79585824f3a085932fec6c0c86ba11917bc6c70`.

**Read:**
- §5.5 whole, with the new part from line 293 ("A good plan that costs more than is left") and the table of transitions;
- §5.6 whole;
- in §11, the bullets about this pause;
- the last bullets of §12;
- N4-41 to N4-53 (lines 748–760);
- the agent role's policies on `model_calls` in `role_catalog.py` `cb790ef2…` (lines 270–281).

**Not read:** the changes in §2, §3.3 row 9, §9.1 (the 7-day paragraph) and §18.

**Not run:** there is no code yet.

### 31.2 Ruling

**Accepted, with the four conditions of 31.3.** My points of §30 are answered:
- **A, bounded spending (option A1).** The pause writes no `used:plan:<n>`, so the paid, measured answer stays unused in `model_calls`. After a resume, `reserve_run` answers `ready` without a new call, and `use_run` does all six checks again. A resume that comes too early costs 0 paise, however often it is tried. A new call comes only if the kept answer has failed for another reason, and then that counts as an attempt.
  - So without a person the phase `plan` has at most 2 counted attempts and 5 calls.
  - With a person there is at most one paid call per state in which the answer was made.
  - This is stricter than the bound I asked for in 30.1, which the coordinator has withdrawn.
- **The kept answer cannot be changed afterwards.** The agent role may update `model_calls` only while `finished_at IS NULL`, only its own claim, and only within 150 s (`model_calls_agent_once`). The agent role can also see a row only within 7.5 minutes. So the stored answer of a settled run is out of the agent side's reach.
- **B1 and B2, an unusable plan cannot pass as a money problem.** The money is check 6, after the lock and state check, the unused measured answer, the second validation (steps 1 to 8), the gateway and the deadline. The cost is `max_calls` × 410, calculated by our code. A plan with any other fault goes to an attempt and in the end to `blocked`, also if it is too expensive as well (N4-42).
- **B3:** `limit_kind` (`goal`, `tenant_day`, `global_month`, `window_conflict`) is only in the line of the activity worker, without an amount. It is not in the event, in Temporal or in the API (N4-51).
- **C1, C2:** the locks are those of the reservation, read with the code of `reserve`, and nothing is booked. After the check come only the plan, the state and the event. "A stored plan is not a paid plan": `reserve` still decides for each call.
- **C3:** the same event, the same stored state, the same 7 days and the same monitor findings.
- **C4:** not a counted attempt, but one of the 5 calls of its state.
- **C5:** N4-41 to N4-53 cover my list. They add concurrency (N4-47, N4-48), the locks with a mutation (N4-49), the end without a run (N4-52), and replay with a kill (N4-53).
- **C6:** contract: only `RUN_OUTCOMES` gets `paused_budget` for `use_run`, in `revenueos_contracts.agent_runs`. No S03 program reads it. So 25.2 does not apply again by this change. The local FI part s03 on the final files stays a condition of 25.2 anyway.

**All three limits, the goal's own included: no objection, said once more.** The reasons are in §5.5 and 30.1: one rule for one shortage, and no false `plan_not_usable`. The price is in the text: a goal whose own limit is too small for its plan can only be cancelled.

**Question 1, a window in another time zone: accepted as written.** The goal pauses with `budget_not_available`, and no counter changes (N4-50).
- "Refused, nothing changed" in my 30.2 was meant for the numbers, and they stay as they are.
- If the goal stayed in `planning` without an end, the workflow would repeat the error and nobody would see it.
- The pause can be seen. A resume is refused while the conflict holds (§11), and the 7 days end it.
- The log line names `window_conflict`, so the operator finds the cause.

**Question 2, `usage.check_budget`:** accepted as a design. It is a condition for the code (31.3, 2).

### 31.3 Conditions for the code

1. **`check_budget` books nothing, and the review of `ledger.py` comes first.**
   - `check_budget` shares its code with `reserve`, and its locks have the same order: goal (held by `use_run`), tenant (shared), day, then month.
   - I review `ledger.py` again, whole, before the release of this change.
2. **The rule "`reserve`, `settle` and `check_budget` never share a transaction" is enforced, not only written.** Either the code refuses a call inside a transaction that already holds a day or month lock of the ledger, or a test shows that each of the three is its own transaction. One that is red when two of them are put into one transaction. N4-49 covers the waiting, not this rule.
3. **Inside `use_run`, the day and month are locked only by check 6, and after that nothing else is locked.** A mutation test or a review of the code shows that the gateway (check 4) takes no lock on the ledger rows.
4. **The runbook says two things:**
   - a goal whose own limit is too small for its plan can only be cancelled, and the owner creates it again;
   - every resume, even one that comes too early, starts the 7 days again, because the pause is new. This needs a person each time, so it is no safety problem, but the owner should know it.

### 31.4 Not changed by this

- SR-149 and SR-150 stay as in 21 and 28.
- N29-1 is with the author: the open goals are cleaned up, and both orders are run with the code of this change.
- The final runs wait for this code, as the coordinator says.

Next finding ID: SR-151.

## 32. QA's answers to N27-1 to N27-3, and what QA reports as open (2026-12-30)

**Read:**
- `PROBLEMS` in `tests/security/_s04_stage.py` (`0e4c3d6f…`), lines 37–62, and `agent_problems` (lines 137–139);
- in `_s03.py` (`1debd5e1…`), the reason given for N27-3;
- line 452 of `test_s03_kill.py` (`606bd092…`).

**Not run by me.** QA's runs were parts on the main tree. As QA itself asks, they count as "found no mistake", not as final evidence.

- **N27-1: answered, in another way than I asked, and I accept it.** A phase may rightly have two used keys: a refused answer is used up, and the next call of the phase has a key of its own. So a plain count would be wrong.
  - The new entry "an answer that was used after its plan was stored or its task had ended" finds a used `plan` key that came after the plan, and a used key of a task that came after an answer of that task with `kind = finish`.
  - Every stage runs `PROBLEMS` at its end. A stage may leave out only the entries that the test itself made with SQL, and they must be in `PROBLEMS`.
  - QA reports that three added keys were each found, and that nothing was found without them. I have not seen this run.
  - The plain count stays in `test_s03_kill.py`, where the mock refuses nothing.
- **N27-2: answered.** `outcome IN ('measured', 'overrun')` (line 452).
- **N27-3: answered.** The check stays, because goals begun under S03 still have these keys, and `test_s03_activities.py` asks for that activity by hand. The reason is written in the file.

**What QA reports as open, and my view:**
1. **Set-up error of the first kill test.** `REVENUEOS_TEST_DB` had the value `revenueos_test` inside the block that sets it to the scratch database, so the identity check refused. QA did not see it again in 6 runs, and no cause was found.
   - The check worked as meant: it refused and changed nothing.
   - The check stays as strict as it is.
   - If the error comes again, QA keeps the names and the order of every change of the variable, but no values of DSNs. This is not a finding.
2. **QA's own test for a plan that the rest of the day cannot pay for is red,** because the code still blocks the goal. That is expected until the code of 31 comes. The test must be green on the final files, with the outcome of 31: `paused_budget`, the answer unused.

**Pins:** QA now gives:
- s04 204 (goal 19 and budget 16 are new), so my "part s04 = 169" of 26.2 is out of date;
- base 197 and s03 101, together 502;
- S01 3583 in 67 modules, later 3608 in 68.

**None of these is approved now.** I approve them once, on the frozen files, after counting them myself by collection.

Next finding ID: SR-151.

## 33. SR-150: the two points of 28.3 read, and one more step (2026-12-30)

**Read:**
- the diff of `infra/local/rotate-local-passwords.sh` (`cb23fcd2…`) against HEAD, and its last lines;
- `DISPOSABLE_PROJECT` and the refusals of the disposable path in `rotate_local_passwords.py` (lines 60, 222–267);
- the `Makefile` (`1fa8fd64…`): `$(own_folder)` in `seed`, `inspector`, `api`, `worker`, `relay-once`, `purge-keys` and `test-security`, besides `migrate` and `test`.

**Not read:** the new cases of `test_local_stack_guard.py` (`d429d138…`).

**Run** (output seen; no Docker): `pytest tests/ci/test_local_stack_guard.py tests/ci/test_upgrade_local.py` gives **`131 passed in 14.53s`**. These are the author's runs, which I have not seen:
- the faults: each check taken out turns 2 tests red;
- the rotation self-test (77 checks);
- `persistence` 705 passed;
- `scan-secrets`.

**Judgment:**
1. **The rotation is checked before its lock, `.state` and the Python program.** The only exception is `--disposable`. That is safe: the Python program accepts only `revenueos-rotatetest-[a-z0-9]{1,32}`, a port of its own (not 55432 or 25433) and tmpfs data. So `--disposable` cannot name the local stack.
2. **Every target that writes to the local database begins with the check,** plus `test-security`, which the author added on their own. A test reads the `Makefile`, so a new target without the check fails. The only exceptions are `check-events` (it only reads) and `audit-superuser` (the gate stack). Accepted.
3. **The `after-migration` step of `s02-operator.sh`, called by hand, is an objection.** The author has corrected what was said before: this step is not read-only, it gives DELETE to the purge role. So it changes the database, and by the restrictive default it needs the same check for `revenueos-local`, before its first `psql_socket`, as `before-migration` has. Inside `make migrate` the check is already there. The cost is one line and one test that is red without it. The `after-migration` steps of S03 and S04 only compare and stay without a check.

**SR-150 is closed when point 3 is in the tree and I have read it, with its test.** Until then it stays open (low).

**24.2, the new hash:** `tests/ci/test_s03_source_checks.py` is now `044db660…` (QA's edit of the stand-in; the author named `a5e39a34…`, which was out of date by then). `git grep` shows that it names the words only in its search (line 1144) and in its two cases (1177, 1178). Besides it, only these files name them:
- the two operator scripts;
- `.env.example`;
- the two persistence tests;
- `test_upgrade_local.py`.

So the ruling 24.2 also holds for `044db660…`.

Next finding ID: SR-151.

## 34. `ledger.py` with `check_budget` (`d3a1b126…`): condition 31.3 (1) and (2) read (2026-12-30)

**Read:**
- the whole diff of `ledger.py` (`d3a1b12644ea…`) and `__init__.py` (`d293963a…`) against `2cad9312…`, which I read whole in 18.5. The diff is +67/−18;
- in addition: `_LOCK_GOAL_SQL`, `_lock_goal`, `_require_tenant`, `remaining`, `window_closed`, the start of `reserve`, and `lock_goal_for_effect` (`effect_guard.py`, line 88).

**Not re-read** in this version: the lines that the diff does not touch. They are the same as in `2cad9312…`.

**Not read:** `tests/test_check_budget_db.py` and the extension of `test_ledger_races_db.py`.

**Not run by me.** The author reports `197 passed` for the usage suite. The 47 old faults and 19 new ones are still running.

**Judgment:**
1. **`_within_limits` is the middle part of `reserve`, moved out without change:** windows, what the goal has left before the locks, then day and month, the log line at a window conflict, and the answer with the lowest limit. `reserve` calls it at the same place as before.
2. **`check_budget` books nothing.**
   - Like `reserve`, it needs a `LockedGoal`. That comes only from `lock_goal_for_effect`, which takes the goal and the tenant (shared) locks.
   - It refuses an amount that is not whole or is below 1 paisa.
   - It confirms the goal lock, then locks the day and the month in this order.
   - It answers `Refused(<limit_kind>)` or `None`.
   - Its only write is the empty row of a new day or month, as in `reserve`. No counter is raised.
   - **31.3 (1) is met in code.**
3. **`_first_use` enforces 31.3 (2) in the code, and is stricter than I asked.** It is the first line of `reserve`, `settle` and `check_budget`. A second use of any of the three in the same transaction is refused with `LedgerError` before any statement is sent, also inside a savepoint, because it compares the outermost transaction. Without a transaction it refuses as well.
   - It holds only a weak reference to the transaction, so a new transaction is a new use.
   - The two reads, `remaining` and `window_closed`, are not counted. They take no lock, so that is right.
   - **31.3 (2) is met in code.** The tests that show it red without it are among the 19 new faults, by number.
4. 31.3 (3), that inside `use_run` only check 6 locks the day and the month, and nothing is locked after it, is a matter of `use_run`. It stays open until its code comes.

**Release of `ledger.py`:** after these three, as for A4 in 14.1:
- the result of the 66 faults by number (47 old, 19 new), each red;
- my own run of `packages/usage` on the final files;
- my reading of the code of `use_run` for 31.3 (3).

Next finding ID: SR-151.

## 35. SR-150 closed; N24-2 closed (2026-12-30)

**SR-150, the last step of 33 (3).**
- **Read:** `own_stack_only` in `infra/local/s02-operator.sh` (`68d0f5cd…`), lines 71–77. `before-migration` calls it after the checks of its input and before its verifiers and the first `psql_socket` (line 103). `after-migration` calls it after `need_operator_db` and before its first `psql_socket` (lines 188–191). `check-events` only reads and has no check.
- **Not read:** the new cases of `test_local_stack_guard.py` (`c13ce213…`).
- **Run** (output seen; no Docker): `pytest tests/ci/test_local_stack_guard.py tests/ci/test_upgrade_local.py` gives **`133 passed in 19.44s`**, on these two hashes.
- **The author's report, not seen by me:** without the new line, exactly the 2 `after-migration` cases are red. `test_s02_roles_db.py` and `tests/ci` are still running there.

**SR-150 is closed (low).** Every entry that changes the local stack, its roles or `.env` now refuses, before its first change, when the stack belongs to another folder:
- `compose` except the reads;
- `check-folder`, and with it `make migrate`, `test`, `seed`, `inspector`, `api`, `worker`, `relay-once`, `purge-keys` and `test-security`;
- `upgrade-local.sh`;
- `rotate-local-passwords.sh`;
- the operator steps that change something.

If a later database run of the author is red, SR-150 opens again.

**N24-2.** The search is the coordinator's command, run by me, output seen:

`git grep -nE 'BUDGET_PAUSED|budget_paused|GoalBudgetPaused' <rev> -- 'packages/*/src' 'apps/*/src' tests/fixtures infra ':!packages/contracts'`

It gives **0 hits** on `origin/main` (`f8027e0`), and **0 hits** on `30d0cb5`. So no released or pushed code outside the contracts could have stored a `goal.budget_paused` event with the old reason. No stored event can be quarantined by the change of 25.2. **N24-2 is closed.**

Next finding ID: SR-151.

## 36. `ledger.py` `d3a1b126…`: the 66 faults (release point 1 of 34) (2026-12-30)

**Read:** the author's two result files, `scratchpad/a4_usage/run_66.txt` (69 lines) and `run_57_58.txt` (4 lines). I have not read `mutate.py` or the logs, and I have not run the faults myself.

**Checked (output seen):** the hashes of the final files match the author's report:

| File | sha256 |
|---|---|
| `ledger.py` | `d3a1b126…` |
| `__init__.py` | `d293963a…` |
| `test_check_budget_db.py` | `18551485…` (new) |
| `test_ledger_races_db.py` | `d4fde26e…` (extended) |

**What the files say:**

- **`run_66.txt`:**
  - the control is green (`55 passed`);
  - 66 faults: 64 are `RED`, and two are `GREEN`, numbers 57 and 58 (`check_budget` without the lock of the day or the month);
  - `done, 66 faults in 863s`, exit 0.
- **`run_57_58.txt`, the repeat after the new test `test_the_answer_stays_true_until_the_commit`:**
  - the control is green (`2 passed`);
  - 57 and 58 are both `RED`, by `[spend_days]` and `[spend_months]`.
- **The new faults 48 to 66 are each red by a test that fits them.** The order of the locks; that no counter changes; each limit and the border at one paisa; the name of the lowest limit, also when two are equal; the window conflict; the use in one transaction, for each of the three functions; a refusal that comes only after the goal lock; a connection that could be used only once; no transaction.
- **Why 57 and 58 had survived:** `INSERT … ON CONFLICT` already waits for the other reservation. What the row lock adds is that the answer stays true until the commit, and only the new test asks for that. I accept this reason.

**Release point 1 is met, on the author's runs.** The files are the author's, and I have not seen the single runs. I have not checked which version of the test files the first 66 ran against.

**Still open for the release of `ledger.py`:**
- point 2, my own run of `packages/usage` on these hashes. The author reports `199 passed`. My run comes with the final runs, on the coordinator's word;
- point 3, the code of `use_run` (31.3 (3)).

Next finding ID: SR-151.

## 37. My run of `packages/usage` (release point 2 of 34) (2026-12-30)

**Run** (output seen; `taskset -c 0,1`, nice; the suite's own throwaway stack). I ran it on the coordinator's word, before the frozen copy, because the package does not depend on the open parts.

`pytest packages/usage/tests`, 11:06:33 to 11:09:20 UTC: **`199 passed in 165.49s`**. The junit file says 199 tests, 0 failures, 0 errors, 0 skipped.

**Hashes:** the hashes of 80 files were equal before and after the run (`sha256sum -c`, `scratchpad/s03review/usagerun/before.sha`). The 80 files are `usage` src and tests, `persistence` src, `contracts` src and the `infra/local` files the stack uses. Among them:

| File | sha256 |
|---|---|
| `ledger.py` | `d3a1b126…` |
| `__init__.py` | `d293963a…` |
| `test_check_budget_db.py` | `18551485…` |
| `test_ledger_races_db.py` | `d4fde26e…` |

**After the run:** compared with the list from before, no new container was left.

**Release point 2 is met for these hashes.** If `contracts` or `persistence` change afterwards in something that the package uses, the run is repeated on the frozen copy.

**The open question of 36, about the test files of the first 66 faults.** The author's two lists differ in one line only (`diff` of `sha_check.txt` and `sha_check2.txt`): `test_check_budget_db.py` was `9fa0a21b…` in the first run and is `18551485…` now. The author reports these changes in between:
- the new test `test_the_answer_stays_true_until_the_commit`;
- its imports;
- one docstring.

Faults 57 and 58 were repeated on `18551485…`, the other 64 were not. That is enough: an added test can only make more faults red, not fewer. I have not read the diff between the two versions.

**Still open for the release of `ledger.py`:** point 3, the code of `use_run` (31.3 (3)).

Next finding ID: SR-151.

## 38. The code of a plan that costs more than is left (31.3 (3)), and the two runbooks (2026-12-30)

### 38.1 `use_run` with `check_budget`

**Read, at these hashes, which are equal to the author's final list:**
- `activities.py` `4cf59e350fa54586…`: the whole diff against `c12c8e57…`, the version that QA ran in 26.1 (a copy is in `scratchpad/a39739d39000cd131/up/`). That is `_use_plan` and the new `_pause_for_budget`;
- `agent_runs.py` `4de6f1eb…`: `PAUSED_BUDGET` in `RUN_OUTCOMES[USE_RUN]`;
- in `test_plan_money_db.py` `affd3927…`: the list of tests, and `test_the_day_and_the_month_are_locked_last` whole;
- in `test_replay.py` `f92ba2f6…`: lines 31 and 76–90;
- `goal_workflow.py` `5ffb562b…` (unchanged), lines 175–186;
- `plan_budget_minor` and `check_plan_limits` in `agent_answers.py`;
- in the gateway, whether it touches the ledger (`grep`).

**Not read:** the other changed test files: `test_model_activities_db.py`, `test_plan_workflow_db.py`, `test_crash_db.py`, `record_histories.py`, `conftest.py`, `orchestrator_testkit.py` `7c3db151…`, the new history file, and `docs/contracts/README.md`.

**Not run by me.** The author reports the whole orchestrator suite `459 passed` in the normal order (24:56). The reverse order of N29-1 is still running. Of the 8 faults the author reports each one caught, and I have not seen them.

**Judgment:**
1. **The money is the last check.**
   - After the gateway (`review_plan`, whose refusal uses the answer up), `check_plan_limits` checks only the time. It is given `remaining_minor=cost`, so its money part always passes. A plan that is too late is used up, as a counted attempt.
   - Only then does `check_budget(conn, goal, plan_budget_minor(answer), tz=…)` run. `plan_budget_minor` is the sum of `max_calls` × 410, calculated by our code.
   - A plan with another fault never reaches the money.
2. **Exactly once.**
   - At the pause `_use_up` is not called, so no `used:plan:<n>` is written. Only the state, its key and the event are written, by `_change_once`.
   - With enough money the order is `_use_up`, the plan, then `running`.
   - The goal lock comes from `lock_goal_for_effect`, at the start of the activity, and that part is unchanged.
3. **31.3 (3) is met in code.**
   - The policy gateway does not touch `spend_days` or `spend_months` (`grep` finds no use of `revenueos_usage` and no spend table in `packages/policy/src`).
   - The test records every statement of `use_run`:
     - the month is locked exactly once;
     - no lock follows it;
     - every statement of the gateway comes before the first spend statement;
     - no `UPDATE spend_`;
     - after the month only the key, the plan, `goals`, the event and the outbox (at the pause, without the plan).
   - I have not run it.
4. **Old histories.**
   - `goal_workflow.py` is unchanged. A `use_run` that answers `paused_budget` leads to `AGAIN`, and the next round reads the state of the goal.
   - Recorded histories hold the answers of their activities, so they replay unchanged. The two older budget histories still hold `refused` from the old activity.
   - The new way has a history of its own (`plan_too_expensive`).
   - `RUN_OUTCOMES` is not read by any source outside the contracts (`grep`). So the change of the contract reaches no S03 program, and 25.2 is not touched by it.
5. **The log line** `a plan costs more than is left` has `phase`, `run_no` and `limit_kind`, and no amount.

**Note N38-1 (not a finding).** Giving `remaining_minor=cost` to `check_plan_limits`, so that it checks only the time, works, but it hides the intent. If the comparison in `check_plan_limits` ever changed from `>` to `>=`, every plan would be refused. That would be seen at once, so it is safe, but a check of the time alone (for example `plan_chain_seconds(answer) >= goal.seconds_left`), or a named parameter, would be clearer. This is for the author to decide.

**Release of A8 with this change:** after my orchestrator run on the frozen copy in the normal order, and the result of the reverse order (N29-1). **Release of `ledger.py`:** with point 3 now met, `ledger.py` `d3a1b126…` is released for the second commit (34, 36, 37), as long as its hashes stay as they are.

### 38.2 The runbooks

**`MODEL_CALLS_AND_BUDGETS.md` (`a6d46114…`, 197 lines): read whole.**
- **31.3 (4) is met.** For `limit_kind` `goal` it says "Resuming never helps … Cancel the goal … make a new goal". And it says "Each `resume` that is answered with 200 begins the 7 days anew, also if the goal pauses again".
- **The helpers:**
  - `read_only` connects as the app role with `read_only = True` and the tenant's context;
  - the token goes through a process substitution as a header, not on the command line;
  - `goal`, `events_of` and `command_to` show no amounts.
- `windows` shows the month sum of all customers. That is for the owner on their own stack, and design §6 is about the API, which does not show it. Accepted.
- I have not checked the claim "Every command on this page was tried on 2026-12-30 on a throwaway stack".

**`S04_LOCAL_UPGRADE.md` (`6e18ea98…`, 166 lines): read whole now (24.5 had read only parts).**
- **Condition 4 of 22 is met in the whole text.** The words are given for one command only, never by `export` and never in `.env`, and there is one word for each pull request.
- The page starts with "Only for after the owner's approval".
- The table "If it stops" names the refusal for another folder (SR-150).
- The text says honestly what has not been tried: "Whether the code of an older stage runs beside the login `revenueos_agent` has not been tried".

**Note N38-2, for the runbook: "Going back".** The command for `pg_restore … --clean --if-exists --create` goes through `run-with-env.sh … compose exec`. `exec` is a read for the guard of SR-150, so this destructive command is not checked for the folder. From a second copy it would restore over the database of the first. Please put `infra/local/run-with-env.sh --stack local check-folder &&` in front of it. It is only a text for a person, so SR-150 stays closed for the programs. The line is a condition for the runbook.

Next finding ID: SR-151.

## 39. N29-1 closed; the final A8 list (2026-12-30)

**Checked (output seen):**
- `scratchpad/a8_final.sha256` has the sha256 `cb863a241841e78b9c021f9d1b2b40578b9123205485b73f2fc8f3ec4ad23985`, as the author says. It lists 42 files.
- `sha256sum -c` on the main tree: all 42 match.
- The files that I read in 29.1 and 38.1 are among them, unchanged: `activities.py` `4cf59e35…`, `agent_runs.py` `4de6f1eb…`, `test_plan_money_db.py` `affd3927…` and `goal_workflow.py` `5ffb562b…`. `orchestrator_testkit.py` is now `7c3db151…`, a newer version than the `6af38712…` of 29.1.

**Read:** `Stack.end_workflows` in `orchestrator_testkit.py` (lines 304–312), and its call from `conftest.py` (line 37) after each test that uses the stack. It terminates every workflow that `Stack.start` began. The only error it accepts is `NOT_FOUND` with "workflow execution already completed"; any other error fails the test.

**Not run by me.** The author reports:
- the reverse order (`test_workflow_db.py` before `test_plan_workflow_db.py`): `75 passed in 9:07`;
- the normal order, within the whole suite: `459 passed in 24:56`.

**N29-1 is closed,** on these runs.
- There is no test that runs both orders by itself. The author gives the reason: about 9 minutes more on every run. I accept that.
- What is left: a workflow that a test starts by another way than `Stack.start`, such as through the relay, is not tracked. If the dependence on the order comes back, that is the first place to look.

**N38-1:** the author leaves `activities.py` as it is, so that the reading and the runs stay valid. It comes with the next change that is needed anyway. Accepted.

**A8:** the files are final, by the author's word and this list. It is released after my run of `packages/orchestrator` on the frozen copy, in the normal order.

Next finding ID: SR-151.

## 40. QA's final list, and the pins approved (2026-12-30)

**Checked (output seen):**
- `scratchpad/qa_final.sha256` has the sha256 `48a815a5…`, as QA says. It lists 31 files.
- `sha256sum -c` on the main tree: all 31 match.

**My own count by collection** (`pytest --collect-only`, `taskset -c 0,1`; output in `scratchpad/s03review/pins/`). The lists of modules come from `tests/ci/check_gate_report.py` (`FI_PARTS`, `s01_required_modules()`), as they are in the tree now:

| Part | Collected | Pinned (`FI_PARTS`) | Floor |
|---|---|---|---|
| FI base | 197 | 197 | `FI_MIN_PASSED` 197 |
| FI s03 | 101 | 101 | 101 |
| FI s04 | 240 | 240 | 240 |
| Together | **538** (`538 tests collected`) | 538 | |
| S01 | 3,626 in 68 modules, less the 3 entries of `tests/gate_exclusions.toml` = **3,623** | | `S01_MIN_PASSED` 3,623 |

- Each module of the three FI parts has exactly its pinned count. No module differs.
- In the S01 suite the three named modules have 108 (`test_local_stack_guard.py`), 584 (`test_s03_source_checks.py`) and 25 (`test_upgrade_local.py`), as QA says.

**Approved:** FI base 197, s03 101, s04 240 (538 together), and the S01 floor of 3,623 in 68 modules. This holds for the modules at the hashes of the main tree now (`qa_final.sha256`, `a8_final.sha256`). The approval goes with the frozen copy only if these files are equal there. Otherwise I count again. A count by collection is not a pass. The passes come from the gate runs on the copy.

**QA's changed expectations, by the rule of 31:**
- (1) `test_s04_gateway.py` `dd7e7f4f…`: 1,229 paise left now gives `paused_budget`, and too little time stays `refused`.
- (2) `test_s04_goal.py` `20c64c2d…`: no second planning call after the resume.

Both follow from 31.2 and 38.1. I have not read the two diffs. QA reports 9 mutations, all red. The two without a lock were first green, for the same reason as faults 57 and 58 in 36, and are red after a stricter test. I have not seen these runs.

**31.3 (3):** QA covers it only in part, with 16 plan checks beside reservations and no deadlock. The rest is my reading of 38.1 (the gateway takes no ledger lock) and the author's statement test. That is enough.

**Resume during a window conflict:** QA has corrected its own expectation from 409 to 503, as in design 12.3 and the runbook (38.2). Accepted.

**QA's run, not seen by me:** `plan_cost`, `gateway`, `money`, `budget` and `goal`, 146 passed in one piece (871 s, main tree), with the four product files unchanged. It does not count as final evidence; that comes from the copy, as QA says.

Next finding ID: SR-151.

## 41. On the frozen copy: the orchestrator run; SR-149; the rest of the diffs; what was read of the 155 files (2026-12-30)

### 41.1 The orchestrator suite on the frozen copy (A8)

- **The copy:** `scratchpad/ad24/final/copy3-rev`, HEAD `30d0cb5` plus 155 changed files. Its list is `copy3.sha256` `1de22358…`, and all 762 files are in `copy3.all.sha256` `87e9e4e7…`. The one intended difference is the name of the gate stack in `infra/local/run-with-env.sh`.
- **Before the run:**
  - `sha256sum -c` gave no difference for `a8_final.sha256` `cb863a24…` (42 files), `qa_final.sha256` `48a815a5…` (31) and a39739d39000cd131's `final.sha256` `288c758a…` (32);
  - `verify.sh … free` said `ok`.
- **The run:** `taskset -c 0,1 nice .venv/bin/pytest -c packages/orchestrator/pyproject.toml packages/orchestrator/tests -q -p no:cacheprovider -p no:randomly`, in the normal order, 11:28:58–11:53:35 UTC.
  - The result: **`459 passed, 1 warning in 1474.63s`, exit 0.** The junit file says 0 failures, 0 errors, 0 skipped.
  - The warning: `record_property` with `xunit2`, in `test_model_activities_db.py:731`.
  - Log: `scratchpad/s03review/a8copy/a8.log`.
- **After the run:** all 762 hashes are unchanged, `verify.sh … free` says `ok` again, and no container of mine is left.
- **What this run does and does not release:**
  - **The A8 run on the frozen files is shown.** The invalid run of §24 is replaced.
  - It is a run. It reads no file, so it releases no test file that is "not read" in 41.5.

### 41.2 SR-149 (A9): the condition of §21 is met; the faults are read

**The files** match a39739d39000cd131's final list (`288c758a…`, 32 files) and the copy:

| File | sha256 |
|---|---|
| `process.py` | `36bb63b0…` |
| `temporal_client.py` | `6bda626c…` |
| `test_frozen_stop_db.py` | `e243c043…` |
| `test_workers_unit.py` | `0d161d99…` |

**Read:**
- the whole diff of `process.py` and of `temporal_client.py` against HEAD;
- `test_frozen_stop_db.py` whole (262 lines);
- the diff of `test_workers_unit.py`;
- the one changed limit in `test_workers_db.py` (60 → 180 s) and line 221 of `test_monitor_s04_db.py` (120 s).

**The condition of §21 (the end must not depend on the log line) is met:**
- `_force_the_end` starts a daemon `threading.Timer(LOG_SECONDS = 2.0, os._exit, (10,))` before `log.error`. Then it calls `os._exit(10)` itself.
- So the exit comes at the latest 2 s after the attempt to log, whatever lock the log holds.
- `test_a_log_that_nobody_reads_does_not_hold_up_the_end` tests exactly that case: the main thread writes 1 MB to a stdout that nobody reads and holds the handler's lock. The test wants exit code 10 within 15 s, and no `still_waiting` line.
- `threading` is allowed for `process.py` alone in the per-file map of `test_workers_unit.py`.
- The two longer waits are upper bounds of `wait_until`. They weaken no assertion.

**The faults:**
- I read `faults.out` (17 lines, from 11:15:42 to 11:43:11) and the whole of `faults/14.txt` and `faults/17.txt`.
- All 17 faults end with pytest exit code 1. Fault 17 removes only `last.start()`. Its test then times out at `process.wait(timeout=15)`: `1 failed, 21 deselected`.
- The three runs without a fault are 20, 32 and 22 passed.
- Of 01–13, 15 and 16 I have read only the summary line. The diffs are not read.
- The faults ran in the author's copy, which the author says is equal to the final list. I did not run them.

**One note, low (N41-1), not blocking:**
- In `test_a_commit_that_was_sent_before_the_end_settles_correctly`, the branch "the claim was lost" (`not_started`) returns before the last check, `charged == counters`. So in that branch the spend counters are not compared.
- Suggestion: assert that the tenant's `spend_days.used_minor` is 0 there too.

**SR-149: closed.**
- §21 conditions 1–3 are met in the code and the tests, and condition 4 is shown there.
- The condition of §21 is now met as well, and fault 17 shows that the second timer is needed.
- a39739d39000cd131 reports that the whole workers suite passed in one piece on exactly these files: 468 passed. I have not seen that output. It is the author's run, as the A9 runs were before.

### 41.3 The rest of the diffs of §27 (QA's S03 and S02 changes)

**Read as diffs against HEAD:**

| File | sha256 |
|---|---|
| `test_s03_kill.py` | `606bd092…` |
| `test_s03_activities.py` | `2f409e2e…` |
| `test_s03_relay.py` | `de0b39a1…` |
| `test_s03_processes.py` | `1343cbd6…` |
| `test_s03_monitor.py` | `f6659891…` |
| `test_s03_schema.py` | `f5a344e8…` |
| `test_s02_processes.py` | `88b70f7d…` |

Lines that only changed the type `Stage` to `AgentStage` I left out.

**Looked at as possible weakenings, and accepted:**
- **`_steps_ran_once` → `_answers_used_once` (kill).** The per-run history check is replaced by checks in the database:
  - no `used:` key twice;
  - no measured or overrun settlement twice per phase;
  - no tool call twice per phase;
  - no more uses in the histories than keys.

  For money and tools the database check is the stronger one.
- **The monitor at the end of the chaos test.** "Finds nothing" became "finds only `model_calls_lost`, exactly as the database has it". This is exact, and the reason is given: the test kills the agent worker during calls.
- **The parked activity.** Before, it had to be exactly `[("synthetic_step", 10)]`. Now exactly one activity other than `call_model` and `settle_run` must reach 10, and those two may appear with 1 and 3 attempts. This follows from the design: a call has one attempt, a settlement three.
- **W6 (no relay).** The check "no operation began after the command" is replaced by `ops == work()[:3]` and by these:
  - no tool call;
  - no reservation after the command;
  - `run_tool` answers `stale`;
  - the gateway's `deny goal_not_active` is recorded.

  `ops == done` already excludes any new operation.
- **`test_s03_activities.py`:** `by_the_operator.add("a goal in running without a plan")` is used where the test itself sets every state with operator SQL. Accepted.
- **`test_s02_processes.py`:** day 1 now expects `budget_not_available`, with `max_model_spend_minor = 409` (< 410). The test still tells the clocks apart: by the API's wrong clock, day 1 would be refused for another reason.
- **`test_s03_schema.py`:** `_view` now selects the columns of the moment by name, so that later columns don't change it. A new test does the same comparison for 0004 and 0005, with the monitor role, and wants new policies on the older tables for the agent role only. That is stronger.

**N41-2, low, not blocking** (the kill test with two activity workers):
- For `use_run` the test waits a fixed `settle` of up to 14 s for the held attempt (held 12 s) to reach its transaction. Then it counts.
- For `use_run` the expected count is 1 either way. If the held attempt were late, the check would pass without having seen it.
- Suggestion: a positive sign that the held attempt has ended before the count. For example, its process log line, or the activity's attempt in the history.

**Small diffs of security tests, also read:**

| File | Change |
|---|---|
| `tests/security/test_db_roles.py` | a doubled `AGENT` removed |
| `test_s02_transitions.py` | `budget_not_available` |
| `_assertions.py` | `Retry-After` up to 31 days for `spend_cap_reached` only |
| `tests/contract/test_contracts_s04.py` | the reason `budget_not_available` |
| `tests/failure_injection/conftest.py` | `AgentStage` |
| `tests/security/_temporal.py` | see below |
| `tests/security/unit/test_s04_policy.py` | see below |

- **`_temporal.py`:** the agent worker's identity, three new allowed field names, and the exception for a patch marker. The exception is narrow:
  - only a `core_patch` marker with exactly one payload `{"id": "s04-plan-N", "deprecated": false}`;
  - only a `TemporalChangeVersion` search attribute that names such patches alone;
  - any other marker is a finding.
- **`test_s04_policy.py`** is `d4a71bb7…`, the hash of my run in §12 (151 passed). Against HEAD (`13aab17d…`, released in §23) it adds `test_the_prompts_that_are_used_are_the_released_ones` back. A test added, not weakened.

### 41.4 Also read: the new rule's expectations, the runbooks, the API

- **`test_s04_gateway.py` `dd7e7f4f…`, `test_the_limits_that_need_the_goal`:**
  - for money, a goal limit of 1,235 gives `used` and 1,234 gives `paused_budget` (the planning call costs 5);
  - for time, 480 s gives `used` and 430 s gives `refused`.
- **`test_s04_goal.py` `20c64c2d…`, the next-day test:**
  - a new day alone starts nothing;
  - after the resume the goal runs with one planning call in all.
- **`test_s04_plan_cost.py` `c6585bc0…`:** the list of tests, and `test_the_plan_must_fit_into_the_lowest_limit` whole.
  - It has boundaries of −1 and 0 for each of the three limits.
  - Nothing is booked.
  - The event payload and the log line hold no amount, and the log line names the limit kind.
  - Every late activity answers `stale` without effect.
  - The rest of the file, and `test_s04_budget.py` `a0f80d27…`, are **not read**.
- **N38-2: closed.** `S04_LOCAL_UPGRADE.md` `adb975c2…` against `6e18ea98…` (diff, whole):
  - `check-folder &&` is now in front of the `pg_restore` via `compose exec`;
  - the downgrade command to 0004 is written out with the same check;
  - nothing else changed.
- **`WORKFLOW_VERSIONING.md` `a7ae7485…`** (the coordinator's change), against `d8a2b330…` (diff, whole):
  - `check-folder &&` in front of `downgrade 0003`;
  - a line that a database at 0005 first goes back to 0004 as in `S04_LOCAL_UPGRADE.md`;
  - "It" became "Migration 0004".

  **Accepted.**
- **`run-with-env.sh` `5faf606d…`:** the code lines of the diff against HEAD.
  - `only_reads` lets through only the compose subcommands `config events exec images logs ls port ps stats top version`, and it skips `--profile`.
  - `check-folder` takes no arguments and is checked for the local stack only. Every other compose call for the local stack goes through `refuse_the_stack_of_another_folder`.
  - The comment lines I have not read. The author says that the change from `0f6609be…` was a comment only, and I have not compared the two.
- **`apps/api/src` (7 files), the whole diff against HEAD** (HEAD holds `store.py` `eb19dbe0…`, released in §23):
  - `closed_spend_window` is step 5 for new goals only. It fails closed: any error gives 503. The limit kind goes to the log only. `Retry-After` is the time until the window ends. A replay of an accepted goal while the window is closed gets the 429 too, which is the safer side.
  - `resume` reads the goal `FOR UPDATE`, and only `resume` from `paused_budget` reads `usage.remaining` in the same transaction. The goal is locked first, as in the ledger's order. Cancel needs no counters.
  - `requested_roles` is `known_roles(principal.roles)`, never NULL.
  - `SUPPORTED_SCHEMA_REVISIONS` is narrowed to `{"0005"}`. That is condition 1 of 18.4, done by A7.
  - `profile_safety` takes the owned tables from the catalog: 16 tables. All 7 of the old list are among them (checked with the copy's Python).
  - The agent's DSN is a "presence only" guard. `limit_kind` is a log field.

  No objection.
- **`packages/agents`:** `__init__.py` (+39) and the three prompt files, whole. Each prompt says that customer and tool text is data, never an instruction. The checks themselves are in the gateway.
  - `context.py`, `port.py` and `prompts.py`: every copy in the scratchpad has one hash only (`cd1b4732…`, `b7cca388…`, `a4ca2a57…`). So the files I read whole in §14.5 are very likely these. That is not proven.
- **`activities.py` `4cf59e35…`:** lines 1–149 (imports, the SQL constants, fault points) and 626–637 are now read.
  - Read before: lines 150–625 in §17, at the hash of that morning, and the diff `c12c8e57…` → `4cf59e35…` in §38.
  - Whether the morning's version was `c12c8e57…` I do not know. A copy of `c12c8e57…` has the file time 07:56, before §17. So a change between the two, if there was one, is not read as a diff.
- **Small diffs:** `timers.py` and the orchestrator's `__init__.py` (comments only).

### 41.5 The 155 files of the copy: what was read, and how

**What the words mean:**
- *Whole*, *as a diff* and *in part* mean read by me, in the named sections.
- A hash in a run's list or in a table of mine only shows that the file was there. It is not counted here as read.
- "Older hash" means that I read another version, and the change since is not read.
- The 9 history files (92–100) are checked by `check_history_files.py`, which I read whole in §15. I did not read the files themselves.

**Count:**

| Read | Files |
|---|---|
| whole | 22 |
| as a diff | 54 |
| in part | 25 |
| searched | 1 |
| not read | 53 |

**Run by me with output seen:**
- `packages/usage`: §37, 199 passed;
- `packages/orchestrator`: 41.1, 459 passed, on these files;
- `tests/security/unit/test_s04_policy.py`: §12, 151 passed, at this hash;
- `tests/ci/test_local_stack_guard.py` with `test_upgrade_local.py`: §35, 133 passed, with the guard test at `c13ce213…`.

Everything else in the copy is run by its authors or by QA, not by me.

| # | File | sha256 | Change to HEAD | Read | Section |
|---|---|---|---|---|---|
| 1 | `Makefile` | `1fa8fd64…` | +45/-5 | in part | 28, 33: the `$(own_folder)` hunks |
| 2 | `apps/api/src/revenueos_api/app.py` | `013385f9…` | +28/-6 | as a diff | 41 |
| 3 | `apps/api/src/revenueos_api/bootstrap.py` | `0f0a8ad3…` | +1/-1 | as a diff | 41 |
| 4 | `apps/api/src/revenueos_api/config.py` | `16090287…` | +3/-1 | as a diff | 41 |
| 5 | `apps/api/src/revenueos_api/jsonlog.py` | `e5b880e5…` | +2/-0 | as a diff | 41 |
| 6 | `apps/api/src/revenueos_api/profile_safety.py` | `d671917f…` | +8/-14 | as a diff | 41 |
| 7 | `apps/api/src/revenueos_api/spend_window.py` | `93d8db0b…` | +4/-3 | as a diff | 41 |
| 8 | `apps/api/src/revenueos_api/store.py` | `f61444a4…` | +63/-21 | as a diff | 23 (`eb19dbe0`, = HEAD); 41 (the diff since) |
| 9 | `apps/api/tests/pg_testkit.py` | `23a024d8…` | +7/-6 | **not read** | – |
| 10 | `apps/api/tests/test_app_unit.py` | `9e27bb69…` | +12/-5 | **not read** | – |
| 11 | `apps/api/tests/test_commands_db.py` | `9d624aa2…` | +2/-2 | **not read** | – |
| 12 | `apps/api/tests/test_commands_unit.py` | `29981058…` | +2/-1 | **not read** | – |
| 13 | `apps/api/tests/test_corrupt_goal_unit.py` | `68f696cf…` | +63/-3 | **not read** | – |
| 14 | `apps/api/tests/test_readiness_db.py` | `c86dd576…` | +5/-6 | **not read** | 23 at `1a2c16e6`; the diff since: not read |
| 15 | `apps/api/tests/test_spend_db.py` | `c48dd644…` | new, 487 lines | **not read** | – |
| 16 | `apps/api/tests/test_spend_unit.py` | `d49879c4…` | new, 230 lines | **not read** | – |
| 17 | `apps/api/tests/test_store_fault.py` | `f7b22386…` | +27/-0 | **not read** | – |
| 18 | `apps/workers/src/revenueos_workers/activity_worker.py` | `baa3a46a…` | +11/-5 | as a diff | 16 (changed lines), 21 |
| 19 | `apps/workers/src/revenueos_workers/agent_worker.py` | `a0efce11…` | new, 68 lines | whole | 16 (at `16bc6f35`); 21 (line 38) |
| 20 | `apps/workers/src/revenueos_workers/cli.py` | `8700c97e…` | +1/-1 | as a diff | 21 |
| 21 | `apps/workers/src/revenueos_workers/config.py` | `af667fa9…` | +30/-9 | as a diff | 16 (changed lines) |
| 22 | `apps/workers/src/revenueos_workers/db.py` | `93ea7ea9…` | +17/-2 | as a diff | 16 (changed lines) |
| 23 | `apps/workers/src/revenueos_workers/fault_inject.py` | `5fb492db…` | +8/-12 | as a diff | 16 (changed lines) |
| 24 | `apps/workers/src/revenueos_workers/jsonlog.py` | `474b595f…` | +8/-1 | as a diff | 16 (changed lines) |
| 25 | `apps/workers/src/revenueos_workers/monitor.py` | `949ca8bd…` | +81/-15 | as a diff | 16 (changed lines, lines 280–420); 21 |
| 26 | `apps/workers/src/revenueos_workers/process.py` | `36bb63b0…` | +39/-2 | as a diff | 21; 41 (whole diff) |
| 27 | `apps/workers/src/revenueos_workers/release.py` | `460af2ba…` | new, 32 lines | whole | 16 |
| 28 | `apps/workers/src/revenueos_workers/safety.py` | `114f0154…` | +16/-1 | as a diff | 16 (changed lines, `check_environment`) |
| 29 | `apps/workers/src/revenueos_workers/temporal_client.py` | `6bda626c…` | +11/-2 | as a diff | 21; 41 |
| 30 | `apps/workers/src/revenueos_workers/workflow_worker.py` | `ba18f88a…` | +1/-1 | as a diff | 21 |
| 31 | `apps/workers/tests/test_agent_worker_db.py` | `0328acf7…` | new, 204 lines | **not read** | – |
| 32 | `apps/workers/tests/test_frozen_stop_db.py` | `e243c043…` | new, 262 lines | whole | 21 (at `a0539592`); 41 (whole, at this hash) |
| 33 | `apps/workers/tests/test_monitor_s04_db.py` | `99968829…` | new, 326 lines | in part | 16 (names, lines 120–190 at `058bc0f6`); 41 (line 221) |
| 34 | `apps/workers/tests/test_relay_temporal_db.py` | `70a42a65…` | +67/-1 | **not read** | – |
| 35 | `apps/workers/tests/test_s04_start.py` | `bcdad728…` | new, 211 lines | in part | 16 (lines 55–100 at `3f6addb8`) |
| 36 | `apps/workers/tests/test_worker_processes_db.py` | `c6289ed9…` | +27/-23 | in part | 16 (two places) |
| 37 | `apps/workers/tests/test_workers_db.py` | `c268016e…` | +1/-1 | as a diff | 41 |
| 38 | `apps/workers/tests/test_workers_unit.py` | `0d161d99…` | +6/-2 | as a diff | 41 |
| 39 | `apps/workers/tests/workers_testkit.py` | `43a9f6f0…` | +23/-13 | **not read** | – |
| 40 | `docs/architecture/API_DESIGN.md` | `df903dd9…` | +72/-11 | **not read** | – |
| 41 | `docs/architecture/S04_PLANNER_DESIGN.md` | `7dc6dff3…` | +165/-33 | in part | 30, 31 (the new rule) |
| 42 | `docs/contracts/README.md` | `c143b50a…` | +7/-1 | **not read** | – |
| 43 | `docs/contracts/STATE_MACHINES.md` | `2b1d8aaf…` | +3/-3 | as a diff | 20 |
| 44 | `docs/contracts/examples/event.goal_budget_paused.json` | `98045023…` | +1/-1 | as a diff | 15 |
| 45 | `docs/contracts/examples/event.invalid.budget_paused_with_amount.json` | `97e8bd39…` | +1/-1 | as a diff | 15 |
| 46 | `docs/contracts/schemas/event_payload.goal_budget_paused.v1.json` | `51261f5f…` | +1/-1 | as a diff | 15 |
| 47 | `docs/contracts/schemas/goal_event_page.v1.json` | `51dffbda…` | +1/-1 | as a diff | 15 |
| 48 | `docs/runbooks/MODEL_CALLS_AND_BUDGETS.md` | `a6d46114…` | new, 197 lines | whole | 38 |
| 49 | `docs/runbooks/MONITOR_FINDINGS.md` | `90f00be9…` | +83/-13 | **not read** | – |
| 50 | `docs/runbooks/S03_LOCAL_UPGRADE.md` | `e0f43304…` | +2/-0 | **not read** | – |
| 51 | `docs/runbooks/S04_LOCAL_UPGRADE.md` | `adb975c2…` | new, 169 lines | whole | 38 (at `6e18ea98`); 41 (diff to this hash) |
| 52 | `docs/runbooks/WORKFLOW_VERSIONING.md` | `a7ae7485…` | +5/-3 | as a diff | 15; 41 (diff to `d8a2b330`) |
| 53 | `docs/security/PRIVACY_DATA_MAP_S04.md` | `5876b77f…` | new, 113 lines | **not read** | – |
| 54 | `infra/local/README.md` | `26837beb…` | +53/-19 | **not read** | – |
| 55 | `infra/local/demo-s03.sh` | `233c64ed…` | +143/-96 | **not read** | – |
| 56 | `infra/local/demo-s04.sh` | `7d41e090…` | new, 767 lines | searched | 41: stack, `.env`, removal and password lines only |
| 57 | `infra/local/rotate-local-passwords.sh` | `cb23fcd2…` | +9/-1 | as a diff | 33 |
| 58 | `infra/local/run-with-env.sh` | `5faf606d…` | +30/-1 | as a diff | 28 (at `0f6609be`); 41 (code lines of the diff to HEAD) |
| 59 | `infra/local/s02-operator.sh` | `68d0f5cd…` | +10/-0 | in part | 28 (folder hunk), 35 (lines 71–77) |
| 60 | `infra/local/s03-operator.sh` | `9d43540d…` | +5/-0 | in part | 28 (folder hunk) |
| 61 | `infra/local/s04-operator.sh` | `1465d9c1…` | +5/-0 | in part | 28 (folder hunk) |
| 62 | `infra/local/stack-folder.sh` | `58049d66…` | new, 28 lines | whole | 28 |
| 63 | `infra/local/upgrade-local.sh` | `704bffc2…` | new, 202 lines | whole | 24 (201 lines, older hash); 28 (line 157) |
| 64 | `packages/agents/src/revenueos_agents/__init__.py` | `559745b7…` | +39/-0 | whole | 41 |
| 65 | `packages/agents/src/revenueos_agents/call_model.py` | `4a9ef9f6…` | new, 369 lines | whole | 14.5, 15 |
| 66 | `packages/agents/src/revenueos_agents/context.py` | `cd1b4732…` | new, 103 lines | whole | 14.5 |
| 67 | `packages/agents/src/revenueos_agents/mock.py` | `b58f2eea…` | new, 335 lines | whole | 14.5 |
| 68 | `packages/agents/src/revenueos_agents/port.py` | `b7cca388…` | new, 49 lines | whole | 14.5 |
| 69 | `packages/agents/src/revenueos_agents/prompts.py` | `a4ca2a57…` | new, 48 lines | whole | 14.5 |
| 70 | `packages/agents/src/revenueos_agents/prompts/qualification.md` | `c00c4509…` | new, 25 lines | whole | 41 |
| 71 | `packages/agents/src/revenueos_agents/prompts/research.md` | `7a01c8ef…` | new, 27 lines | whole | 41 |
| 72 | `packages/agents/src/revenueos_agents/prompts/revenue_director.md` | `7bcecd09…` | new, 38 lines | whole | 41 |
| 73 | `packages/agents/tests/agents_testkit.py` | `e290d4c3…` | new, 291 lines | in part | 19 (lines 258–277) |
| 74 | `packages/agents/tests/conftest.py` | `495afd3c…` | new, 21 lines | **not read** | – |
| 75 | `packages/agents/tests/test_call_model_db.py` | `8b62d90a…` | new, 776 lines | in part | 14.5 (names, two excerpts) |
| 76 | `packages/agents/tests/test_context.py` | `52e8f2de…` | new, 103 lines | **not read** | – |
| 77 | `packages/agents/tests/test_mock.py` | `af3c8a94…` | new, 277 lines | **not read** | – |
| 78 | `packages/agents/tests/test_prompts.py` | `0576f9ba…` | new, 75 lines | **not read** | – |
| 79 | `packages/agents/tests/test_real_times_db.py` | `6dcb8253…` | new, 246 lines | whole | 19 |
| 80 | `packages/contracts/src/revenueos_contracts/agent_limits.py` | `3c95df95…` | +2/-2 | as a diff | 20, 25 |
| 81 | `packages/contracts/src/revenueos_contracts/agent_runs.py` | `4de6f1eb…` | +2/-1 | as a diff | 38 |
| 82 | `packages/contracts/src/revenueos_contracts/events.py` | `70202e35…` | +2/-2 | as a diff | 25 |
| 83 | `packages/contracts/tests/test_agent_runs.py` | `f278d69a…` | +2/-2 | **not read** | – |
| 84 | `packages/contracts/tests/test_workflow.py` | `5d0b4595…` | +1/-1 | as a diff | 25 |
| 85 | `packages/orchestrator/src/revenueos_orchestrator/__init__.py` | `35a2f83f…` | +1/-1 | as a diff | 17 |
| 86 | `packages/orchestrator/src/revenueos_orchestrator/activities.py` | `4cf59e35…` | +481/-87 | in part | 17 (lines 150–625 at that day's hash); 38 (diff `c12c8e57`→this); 41 (lines 1–149, 626–637) |
| 87 | `packages/orchestrator/src/revenueos_orchestrator/goal_workflow.py` | `5ffb562b…` | +142/-7 | whole | 17; 38 (lines 175–186) |
| 88 | `packages/orchestrator/src/revenueos_orchestrator/runs.py` | `b8d5d487…` | new, 216 lines | whole | 17 |
| 89 | `packages/orchestrator/src/revenueos_orchestrator/timers.py` | `9345a373…` | +1/-1 | as a diff | 17; 41 |
| 90 | `packages/orchestrator/tests/agent_testkit.py` | `57c2020f…` | new, 148 lines | **not read** | – |
| 91 | `packages/orchestrator/tests/conftest.py` | `8ac4897c…` | +8/-0 | **not read** | – |
| 92 | `packages/orchestrator/tests/histories/0.6.0/budget_expired.json` | `8f08bdf3…` | new, 2336 lines | **not read** | – |
| 93 | `packages/orchestrator/tests/histories/0.6.0/budget_pause_and_resume.json` | `d4cc1311…` | new, 5476 lines | **not read** | – |
| 94 | `packages/orchestrator/tests/histories/0.6.0/cancelled_with_open_call.json` | `6210c4d0…` | new, 2136 lines | **not read** | – |
| 95 | `packages/orchestrator/tests/histories/0.6.0/heartbeat_lost.json` | `033b314f…` | new, 5754 lines | **not read** | – |
| 96 | `packages/orchestrator/tests/histories/0.6.0/invalid_twice.json` | `1cd582cd…` | new, 2383 lines | **not read** | – |
| 97 | `packages/orchestrator/tests/histories/0.6.0/pause_in_call.json` | `82948942…` | new, 5244 lines | **not read** | – |
| 98 | `packages/orchestrator/tests/histories/0.6.0/plan_and_tasks.json` | `5e40a348…` | new, 4466 lines | **not read** | – |
| 99 | `packages/orchestrator/tests/histories/0.6.0/plan_too_expensive.json` | `0737c554…` | new, 5422 lines | **not read** | – |
| 100 | `packages/orchestrator/tests/histories/0.6.0/taken_over.json` | `8bbaab09…` | new, 4899 lines | **not read** | – |
| 101 | `packages/orchestrator/tests/history_rules.py` | `6fab6fc8…` | +22/-5 | **not read** | – |
| 102 | `packages/orchestrator/tests/orchestrator_testkit.py` | `7c3db151…` | +108/-16 | in part | 29 (lines 353–360, older hash) |
| 103 | `packages/orchestrator/tests/record_histories.py` | `70721581…` | +107/-85 | **not read** | – |
| 104 | `packages/orchestrator/tests/s03_workflow.py` | `6cdb1c7f…` | new, 150 lines | as a diff | 17 |
| 105 | `packages/orchestrator/tests/test_activities_db.py` | `cec9c0cd…` | +42/-26 | **not read** | – |
| 106 | `packages/orchestrator/tests/test_crash_db.py` | `6c9a4502…` | +215/-63 | **not read** | – |
| 107 | `packages/orchestrator/tests/test_model_activities_db.py` | `18d521f9…` | new, 758 lines | **not read** | – |
| 108 | `packages/orchestrator/tests/test_plan_money_db.py` | `affd3927…` | new, 422 lines | in part | 38 (test list, one test) |
| 109 | `packages/orchestrator/tests/test_plan_workflow_db.py` | `954bda83…` | new, 447 lines | **not read** | – |
| 110 | `packages/orchestrator/tests/test_replay.py` | `f92ba2f6…` | +82/-5 | in part | 38 (lines 31, 76–90) |
| 111 | `packages/orchestrator/tests/test_runs_unit.py` | `6809b7e1…` | new, 135 lines | **not read** | – |
| 112 | `packages/orchestrator/tests/test_workflow_db.py` | `76307baa…` | +64/-108 | in part | 29 (the helper) |
| 113 | `packages/orchestrator/tests/worker_process.py` | `afe9a1b3…` | +29/-7 | **not read** | – |
| 114 | `packages/persistence/src/revenueos_persistence/role_catalog.py` | `cb790ef2…` | +13/-4 | as a diff | 28; 31 (lines 270–281) |
| 115 | `packages/persistence/tests/stack_testkit.py` | `14f80c6c…` | +2/-0 | as a diff | 28 |
| 116 | `packages/persistence/tests/test_s03_monitor_db.py` | `3c98145a…` | +12/-0 | in part | 28 (new cases) |
| 117 | `packages/persistence/tests/test_s04_agent_db.py` | `56fe558e…` | +59/-0 | in part | 28 (new cases) |
| 118 | `packages/usage/src/revenueos_usage/__init__.py` | `d293963a…` | +2/-0 | as a diff | 34 |
| 119 | `packages/usage/src/revenueos_usage/ledger.py` | `d3a1b126…` | +54/-13 | whole | 18.5 (base `2cad9312`), 34 (whole diff) |
| 120 | `packages/usage/tests/test_check_budget_db.py` | `18551485…` | new, 279 lines | **not read** | – |
| 121 | `packages/usage/tests/test_ledger_races_db.py` | `d4fde26e…` | +8/-5 | **not read** | – |
| 122 | `tests/ci/check_gate_report.py` | `59da922a…` | +29/-10 | in part | 40 (pins) |
| 123 | `tests/ci/check_history_files.py` | `a0ef01be…` | +74/-10 | whole | 15 |
| 124 | `tests/ci/test_demo_s02.py` | `26370d32…` | +8/-4 | **not read** | – |
| 125 | `tests/ci/test_demo_s04.py` | `48c7ece1…` | new, 36 lines | **not read** | – |
| 126 | `tests/ci/test_gate_report.py` | `dcaceae2…` | +31/-15 | in part | 40 (pins) |
| 127 | `tests/ci/test_local_stack_guard.py` | `c13ce213…` | new, 271 lines | **not read** | – |
| 128 | `tests/ci/test_s03_source_checks.py` | `044db660…` | +301/-45 | in part | 24.2, 33 (`git grep` of the words) |
| 129 | `tests/ci/test_upgrade_local.py` | `1883ffb7…` | new, 239 lines | whole | 24 (229 lines, older hash); the diff since: not read |
| 130 | `tests/contract/test_contracts_s04.py` | `0f36e51d…` | +1/-1 | as a diff | 41 |
| 131 | `tests/failure_injection/conftest.py` | `ae2d0877…` | +6/-5 | as a diff | 41 |
| 132 | `tests/failure_injection/test_s02_processes.py` | `88b70f7d…` | +2/-2 | as a diff | 41 |
| 133 | `tests/failure_injection/test_s03_activities.py` | `2f409e2e…` | +46/-39 | as a diff | 41 |
| 134 | `tests/failure_injection/test_s03_kill.py` | `606bd092…` | +216/-102 | as a diff | 41 |
| 135 | `tests/failure_injection/test_s03_monitor.py` | `f6659891…` | +12/-11 | as a diff | 41 |
| 136 | `tests/failure_injection/test_s03_processes.py` | `1343cbd6…` | +31/-29 | as a diff | 41 |
| 137 | `tests/failure_injection/test_s03_relay.py` | `de0b39a1…` | +32/-28 | as a diff | 41 |
| 138 | `tests/failure_injection/test_s03_schema.py` | `f5a344e8…` | +37/-9 | as a diff | 41 |
| 139 | `tests/failure_injection/test_s04_budget.py` | `a0f80d27…` | new, 314 lines | **not read** | – |
| 140 | `tests/failure_injection/test_s04_call.py` | `d046cdab…` | new, 383 lines | **not read** | – |
| 141 | `tests/failure_injection/test_s04_gateway.py` | `dd7e7f4f…` | new, 413 lines | in part | 40, 41 (`test_the_limits_that_need_the_goal`) |
| 142 | `tests/failure_injection/test_s04_goal.py` | `20c64c2d…` | new, 266 lines | in part | 41 (the next-day test) |
| 143 | `tests/failure_injection/test_s04_money.py` | `7c8bca35…` | new, 620 lines | **not read** | – |
| 144 | `tests/failure_injection/test_s04_plan_cost.py` | `c6585bc0…` | new, 446 lines | in part | 41 (test list, `test_the_plan_must_fit_into_the_lowest_limit`) |
| 145 | `tests/failure_injection/test_s04_schema.py` | `c81676ef…` | new, 925 lines | **not read** | – |
| 146 | `tests/security/_assertions.py` | `dfcc15b5…` | +3/-1 | as a diff | 41 |
| 147 | `tests/security/_relay.py` | `e6c1a0b2…` | +4/-3 | as a diff | 25 |
| 148 | `tests/security/_s03.py` | `1debd5e1…` | +39/-19 | as a diff | 25 (at `c520dc39`); 32 (N27-3) |
| 149 | `tests/security/_s04.py` | `46e54fc1…` | new, 329 lines | **not read** | – |
| 150 | `tests/security/_s04_stage.py` | `0e4c3d6f…` | new, 154 lines | in part | 32 (lines 37–62, 137–139) |
| 151 | `tests/security/_temporal.py` | `29775199…` | +41/-5 | as a diff | 41 |
| 152 | `tests/security/test_db_roles.py` | `f86b1444…` | +1/-1 | as a diff | 41 |
| 153 | `tests/security/test_s02_transitions.py` | `ed15adbd…` | +3/-2 | as a diff | 41 |
| 154 | `tests/security/unit/test_s03_histscan.py` | `ad9f8723…` | +46/-5 | in part | 15 |
| 155 | `tests/security/unit/test_s04_policy.py` | `d4a71bb7…` | +12/-0 | as a diff | 41 (the diff to HEAD `13aab17d`) |

### 41.6 What has to be read before the second commit

The coordinator's rule: a file that is only run, and that changes product code or a security test, is read before the commit. By the table above, these are still owed.

**Product code:**
- `infra/local/demo-s03.sh` (+143/−96, not read) and `demo-s04.sh` (767 lines, only searched). These are run on the owner's machine.
  - The search shows its own project `revenueos-demo-s04`, only `PORT=` lines read from `infra/local/.env`, and the refusal of a project it did not start.
  - That is not a reading.
- The gap in `activities.py` described in 41.4.
- The rest of the `Makefile` diff (+45/−5), and of the three operator scripts besides their folder hunks.

**Security and money tests:**

| Where | Files (lines) |
|---|---|
| `tests/failure_injection` | `test_s04_budget.py` (314), `test_s04_call.py` (383), `test_s04_money.py` (620), `test_s04_schema.py` (925), the rest of `test_s04_gateway.py`, `test_s04_goal.py` and `test_s04_plan_cost.py` |
| `tests/security` | `_s04.py` (329), the rest of `_s04_stage.py` |
| `apps/api/tests` | `test_spend_db.py` (487), `test_spend_unit.py` (230), `test_corrupt_goal_unit.py` (+63), `test_store_fault.py` (+27), and the diff of `test_readiness_db.py` since §23 |
| `apps/workers/tests` | `test_agent_worker_db.py` (204), `test_relay_temporal_db.py` (+67), `workers_testkit.py` (+23/−13), the rest of `test_monitor_s04_db.py`, `test_s04_start.py` and `test_worker_processes_db.py` |
| `packages/orchestrator/tests` | `test_model_activities_db.py` (758), `test_plan_workflow_db.py` (447), `test_crash_db.py` (+215/−63), `test_activities_db.py`, `test_runs_unit.py`, `agent_testkit.py`, `history_rules.py`, `record_histories.py`, `worker_process.py`, `conftest.py`, the rest of `test_plan_money_db.py`, `test_replay.py`, `test_workflow_db.py` and `orchestrator_testkit.py` |
| `packages/agents/tests` | `test_context.py`, `test_mock.py`, `test_prompts.py`, `conftest.py`, the rest of `test_call_model_db.py` and `agents_testkit.py` |
| `packages/persistence/tests`, `packages/usage/tests` | the rest of `test_s04_agent_db.py` and `test_s03_monitor_db.py`; `test_check_budget_db.py` and `test_ledger_races_db.py`, which I have run (§37) but not read |
| `tests/ci` | `test_local_stack_guard.py` (271, run in §35); the diff of `test_upgrade_local.py` since the 229 lines I read; the rest of `test_s03_source_checks.py`; `test_demo_s02.py`, `test_demo_s04.py` |

**Docs, not read:** `API_DESIGN.md` (+72/−11), `MONITOR_FINDINGS.md` (+83/−13), `S03_LOCAL_UPGRADE.md` (+2), `PRIVACY_DATA_MAP_S04.md` (113), `infra/local/README.md` (+53/−19) and `docs/contracts/README.md` (+7/−1).

**In short:**
- Of the product code nearly all is read whole or as a diff. The demo scripts and the gap in `activities.py` are the exceptions.
- Of the tests, much less: most of the S04 tests are run, not read.
- Reading all of them is several thousand lines. Which of them must be read before the second commit is for the coordinator and the owner to decide.
- Until then, the release of the second commit is less assured than a full reading would make it, for exactly the files above.

**Closed in this section:** SR-149 (41.2) and N38-2 (41.4).

**Still open:**
- the persistence run on the copy (after ad24b835185b6cade's call);
- QA's whole-file runs and gate runs on the copy, and the local FI s03 run (25.2), which are QA's and ad24b835185b6cade's to report;
- the reads of 41.6;
- N41-1 and N41-2 (low);
- the diffs of 15 of SR-149's faults, which I have not read (41.2);
- SR-149's whole workers suite, which I have not seen run.

Next finding ID: SR-151.

## 42. The reads of 41.6, the persistence run on the copy, and the second reader (2026-12-30)

The coordinator's decision on 41.6: everything on that list is read before the second commit, in two parts. My part is in 42.1. A
second, independent reader, who wrote none of it, took `apps/*/tests`, `packages/*/tests` and `tests/ci`; their findings are in 42.3,
as read by them and not by me.

### 42.1 What I read (my part of 41.6)

All on the frozen copy `copy3-rev`. Each file below has the same sha256 there and in the working tree (compared before the reading
was written down).

| File | sha256 (first 8) | How |
|---|---|---|
| `packages/orchestrator/src/revenueos_orchestrator/activities.py` (637) | `4cf59e35` | **Whole**, lines 1 to 637. The gap of 41.4 is closed |
| `Makefile` (615) | `1fa8fd64` | The whole diff against `HEAD` |
| `infra/local/rotate-local-passwords.sh` (37), `s02-operator.sh` (245), `s03-operator.sh` (249), `s04-operator.sh` (243) | `cb23fcd2`, `68d0f5cd`, `9d43540d`, `1465d9c1` | The whole diffs |
| `infra/local/demo-s03.sh` (829) | `233c64ed` | The diff, without the text lines of its later checks |
| `infra/local/demo-s04.sh` (767) | `7d41e090` | Lines 1 to 520 whole; 521 to 767 without the check and step text lines |
| `tests/security/_s04.py` (329), `_s04_stage.py` (154) | `46e54fc1`, `0e4c3d6f` | Whole |
| `tests/failure_injection/test_s04_budget.py` (314), `test_s04_call.py` (383), `test_s04_gateway.py` (413), `test_s04_goal.py` (266), `test_s04_money.py` (620), `test_s04_plan_cost.py` (446), `test_s04_schema.py` (925) | `a0f80d27`, `d046cdab`, `dd7e7f4f`, `20c64c2d`, `7c8bca35`, `c6585bc0`, `c81676ef` | Whole |
| `docs/security/PRIVACY_DATA_MAP_S04.md` (113) | `5876b77f` | Whole |
| `docs/architecture/API_DESIGN.md`, `docs/runbooks/MONITOR_FINDINGS.md`, `docs/runbooks/S03_LOCAL_UPGRADE.md`, `infra/local/README.md`, `docs/contracts/README.md` | `df903dd9`, `90f00be9`, `e0f43304`, `26837beb`, `c143b50a` | The whole diffs against `HEAD` |

**What I looked for, and what I found.**

- **`activities.py`.** Every activity first compares the workflow ID with the goal (`_require_own_goal`: by its own docstring a check
  against mistakes, not an authorization, because whoever starts a workflow chooses its ID). The four run activities then lock the
  goal in its tenant's transaction (`lock_goal_for_effect`) and answer `goal_not_found`, `tenant_not_active`, `held` or `stale`
  without an effect. What they return to Temporal is a `RunAnswer`: an outcome code, and a phase and run number or seconds. No amount,
  plan, answer or tool result. No objection.
- **`Makefile`.** The folder check (`$(own_folder)`, SR-150) is in `migrate`, `seed`, `inspector`, `api`, `relay-once`,
  `purge-keys`, `worker`, `test` and `test-security`. `worker` first tries the agent login, with its error output hidden, and stops
  with the plain message of `infra/local/README.md` if it does not work. The new targets are `demo-s04`, `upgrade-status` and
  `upgrade-local`; the last two are for `STACK=local` only. No objection.
- **The operator scripts.** `rotate-local-passwords.sh` refuses the stack of another folder unless `--disposable`. `s02-operator.sh`
  checks the stack in both steps; `s03-` and `s04-operator.sh` only in `before-migration`, and their `after-migration` runs in
  `BEGIN TRANSACTION READ ONLY`, so it changes nothing wherever it runs. No objection.
- **`demo-s03.sh`.** `freeze_temporal` pauses only this demo's own Temporal, found by its project label, inside `try`/`finally`.
  No objection.
- **`demo-s04.sh`.**
  - It has its own project `revenueos-demo-s04` and refuses a project that it did not start.
  - Of `infra/local/.env` it reads `PORT=` lines only. Its passwords are made new, kept in a file of mode 600 and deleted at the end.
  - Its one write outside the product is `spend_days` as owner, on its own throwaway database, and it is changed back.
  - An error prints its type only. If `setup()` fails, the tail of `setup.log` is shown with `://login@` replaced.
  - No objection.
- **The two test helpers.** `_s04_stage.py`: the problem queries that `close` runs after every test, and `match_agent` (books;
  claims ≥ requests). `_s04.py`: the ledger helpers, the `books()` invariant (counters equal the ledger), `leave`, `next_day`, and
  `ask` through `ActivityEnvironment`. They test what they say. No objection.
- **The seven `test_s04_*` files.** I compared each test with the negative cases it names (N4-01 to N4-52) and the rows S04-SEC-04 to
  -16 and S04-SPEND-01 to -07. Points I checked on purpose:
  - every boundary is tested on both sides: 410/409 paise, 1,230/1,229, 2,460/2,459, 450 s, 150 s, 7 × 24 h ± seconds;
  - every refusal also checks that nothing changed (`no_effect`, `books()`, the md5 image of every table in
    `test_agent_writes_nothing_else`);
  - each guard has a mutation that makes the test fail: a dropped policy, a missing membership check, a `SECURITY DEFINER` sum, a
    table without FORCE, a column granted to the agent role;
  - the tests that change rights or settings do it on a new throwaway database of their own;
  - no amount, limit name or model text in an event, a history, an API answer or a CHECK error, where the test says so.
  - I found no test that could pass without testing what its name says. No objection.
- **The docs.**
  - `PRIVACY_DATA_MAP_S04.md` agrees with the pinned column lists of the agent and the monitor in `tests/security/_s02.py`
    (`AGENT_READ`, `MONITOR_READ`), which `test_agent_reads_only_its_columns` and the catalog checks enforce. It says plainly that
    whoever takes over the agent process can read every goal with an open call, and that `spend_months` is the one table without
    a tenant.
  - `API_DESIGN.md` §3.5 and the resume rules agree with `test_s04_budget.py` and `test_s04_plan_cost.py`: 429 only for a new goal,
    503 when the counters cannot be read or another time zone holds a window, cancel always works. It names the known rest: a client
    can guess the month from a long `Retry-After`, and two zones can count apart for up to 26 hours at the start of a month.
  - `MONITOR_FINDINGS.md` and `infra/local/README.md` remove the UNVERIFIED marks of `make worker` and `make up PROFILE=workflow`.
    That rests on the authors' runs on throwaway stacks; I did not run these commands in that form. The same as in
    `S03_SECURITY_REVIEW.md` §25.
  - The override `REVENUEOS_REPLACE_STACK_OF` is described with its limits (a `docker compose` typed by hand is not stopped), as
    in `stack-folder.sh`.
  - No objection.

**Not read by me, and why:** the check and step text lines of `demo-s03.sh` (later part) and of `demo-s04.sh` lines 521 to 767.
They are messages and expected values of the demo, not commands. `tests/security/_s04_hostile.py` was not on the list and I have
not read it in this round.

**No new finding in 42.1.**

### 42.2 The persistence run on the copy

**Not run yet.** ad24b835185b6cade has asked me to wait until one of its runs ends, and has not called yet. The commands will be
those of its message, from `copy3-rev`: `make up STACK=gate`, `make test STACK=gate SUITES=persistence`, `make gate-down`, with
`verify.sh` before and after. The result goes into the next section. Until then, the persistence suite on the copy is not seen by me.

### 42.3 The second reader's findings (read by them, not by me)

**Source.** `scratchpad/second_reader/report.md`, sha256 `f93c0ee65f1a8ff89f373817ae288454dfe388ac790d0c9b08962ae5590a6948`. The
second reader wrote none of the files. They read 41 files of `apps/*/tests`, `packages/*/tests` and `tests/ci` on the frozen copy:
34 whole, 7 as a diff, none in part. Their hashes are those of `copy3.sha256`. They ran no test and no container, so the report says
what the tests check when they pass, not that they pass.

Everything in this part is **read by the second reader and not by me**. Where I looked at the lines myself to judge a finding, I
say so.

| ID | Their finding | Their weight | My judgement |
|---|---|---|---|
| F1 | No test shows that the monitor *reports* `budget_pause_state_invalid`. `test_monitor_s04_db.py:288` checks only the flag `pause_invalid` of the query, on a temporary copy of `goals`, with the owner login. No `.py` file but `monitor.py` holds the name | Before the S04 gate | **Agreed, before the S04 gate.** I looked: `monitor.py` lines 334 and 335 are `if g.pause_invalid: self._report("budget_pause_state_invalid", **_of_goal(g))`, in the same loop and of the same form as four findings that are tested; a search of all `.py` files finds the name only there. The flag itself is tested for 12 pairs of states. See below for the second commit |
| F2 | `test_plan_workflow_db.py:219`: `stack.rows(… used_minor …)` is true as soon as a row exists, so "costs nothing" cannot fail | Before the S04 gate | **Agreed, before the S04 gate; low.** I looked at the line: the assertion is a non-empty list. The property itself is proven elsewhere: `test_s04_money.py`, case "nobody claimed it" of `test_what_a_call_costs_in_the_end` (read whole by me, 42.1), charges 0 and checks both counters, through the real `settle_run` |
| N1 | `test_ten_at_once_do_it_once[reserve_run]` checks ten answers, not one run | Note | **Agreed, a note.** The property is proven at the activity: `test_s04_money.py::test_the_same_goal_asked_fifty_times` (read by me) checks one run and 410 paise in both counters for 50 parallel `reserve_run` |
| N2 | `test_crash_db.py`: three checks of 30d0cb5 are gone without a reason in the file (state right after the kill; one attempt per activity; the same `run_id` after a killed Temporal) | Note | **Agreed, a note; the author is asked for the reason.** The new `check_done` proves the effects more strictly. "Keeps the run" in the test's text is then not checked; text or check should agree |
| N3 | `test_s03_source_checks.py:1119` does not list `demo-s04.sh` | Note | **Agreed, a note.** Its order is right today by their reading and by mine (42.1); nothing keeps it so |
| N4 | `test_s03_source_checks.py:728` checks only `code != 0` | Note | **Agreed, a note** |
| N5 | No test shows `history_rules.problems()` finding something | Note | **Agreed, a note.** The stored histories are checked by `tests/ci/check_history_files.py` with its own negative cases |
| N6 | `test_plan_money_db.py:45-50` writes the old sum into every row of `spend_months` (no `WHERE`) | Note | **Agreed, a note.** I looked at the lines. Test only, on a throwaway stack; wrong only with two month rows |
| N7 | `test_workers_db.py:277`: a wait from 60 to 180 s | Note | **Nothing to do.** Already in this review (41.2) |
| N8 | Tests that can go red without a fault near midnight in India, and `max(took) < 5` s on a busy machine | Note | **Agreed, a note.** They cannot pass by mistake |
| N9 | `test_local_stack_guard.py` has no `pytestmark` | Note | **Agreed, a note.** It runs by folder; only a run by mark would miss it |

**Their "looked for, and not a problem"** (no skips or xfail; the real logins in the role tests; the money borders; random project
names, ports and passwords of the test stacks; no real secrets, personal data or provider calls): I take it as their reading and
have nothing against it.

**F1 and the second commit.** My reading of lines 334 and 335 is enough for the second commit, for these reasons:
- the state can only come from a restored or hand-changed database, because three constraints of `goals` forbid it;
- the flag that decides is tested against the real query, for every pair of states;
- the two lines name the finding exactly, in the same form as the tested ones;
- a missing report would lose a warning to a person. It would let no money and no effect through: such a goal cannot be resumed
  (409), and it reserves nothing.

So F1 is less assurance, not a defect that I can see. The test of F1 is owed before the S04 gate.

**Correction of §16.** The line that says `budget_pause_state_invalid` "is reported" (its fourth point about the monitor) rests on
reading for this finding. No test shows the report. The names of the other three findings of that line stand in test files (a search, not a reading).

**Who takes what** (the coordinator's decision; no objection from me): F1 to a39739d39000cd131; F2, N1, N2, N5, N6 and N8 to
ac3956e664333ece2. Two remarks:
- the part of N8 in `apps/api/tests/test_spend_db.py` belongs to the author of that file;
- N3, N4 and N9 (`tests/ci`) have no owner named yet, and N7 needs nothing.

All of it goes into the third commit. None of it stops the second.

### 42.4 What is still open

- The persistence run on the copy (42.2).
- F1 and F2 before the S04 gate; N2 (reason asked); N1, N3 to N6, N8 and N9 as notes.
- From before: N41-1 and N41-2 (low); QA's whole-file and gate runs on the copy and the local FI s03 run (25.2), which are QA's and
  ad24b835185b6cade's to report; the diffs of 15 of SR-149's faults (41.2); SR-149's whole workers suite, which I have not seen run.

**Closed in this section:** the reads of 41.6. My part is in 42.1, and the second reader's part is in 42.3, as read by them.

Next finding ID: SR-151.

## 43. The persistence run on the copy; SR-149's whole workers run and its fault diffs; a first look at A9's third-commit patch (2026-12-30)

### 43.1 The persistence suite on the frozen copy (my run, output seen)

ad24b835185b6cade called at the end of its gate-s01 run. From `scratchpad/ad24/final/copy3-rev`, two cores (`taskset -c 0,1`, nice):

| Step | Result |
|---|---|
| `verify.sh copy3-rev free`, before | `ok: … gate stack revenueos-gaterev, name free` |
| `make up STACK=gate` | exit 0, `revenueos-gaterev-postgres-1` healthy on `127.0.0.1:25479` |
| `make test STACK=gate SUITES=persistence`, 12:06 to 12:16 UTC | exit 0. **`705 passed in 608.41s`**; `make test: passed: persistence`. Before it, the operator steps of s02, s03 and s04 ended with "equal the reviewed catalog" for `revenueos_test`. No skip and no xfail in the log |
| `make gate-down` | exit 0; container and network removed, no `gaterev` volume left |
| `verify.sh copy3-rev free`, after | `ok`, the same line |

Log: `scratchpad/s03review/persist/test.log` (sha256 begins `192b7f8bada04381`). This counts for the persistence suite on the copy: it closes the first open point of 42.4. (§23 had 693 passed on the earlier tree; the copy has more tests.)

### 43.2 SR-149: the whole workers run and the 15 fault diffs that I had not read (A9's files, read by me)

a39739d39000cd131 named the files: `scratchpad/a39739d39000cd131/workers-all.txt`, `workers-all.xml` and `faults/01.txt` to `17.txt`.

**The whole workers suite.** It is A9's run, not mine; I read its output.
- `workers-all.txt`: `468 passed, 3 warnings in 1480.27s (0:24:40)`. The junit file says 468 tests, 0 failures, 0 errors, 0 skipped, begun 10:50:49 UTC.
- The run script (`final2.sh`) writes the sha256 of every `.py` file of `packages/*/src`, `apps/*/src` and `apps/workers/tests` before and after. Both lists are equal. All 116 files on them have the same hash in `copy3-rev` (`sha256sum -c`, no difference). So the run is of the code of the copy, although it ran in the working tree.
- **Seen, and said here:** an earlier whole run, `workers-all-run1.txt` (it ended 10:49), was red: `3 failed, 465 passed`. One of the three shows an `ImportError` in the activity worker, which points to source that changed during that run. Its source was not recorded, so I cannot say which code it ran. The green run after it is the one that records its source, and it counts.

**The fault diffs.** I had read `faults.out`, `14.txt` and `17.txt` (41.2). Now I read the diff at the head of each of the other 15 and the test that it turned red:

| Fault | What is broken | Red test |
|---|---|---|
| 01 | the deadline counts again in `paused_budget` | `test_a_passed_deadline_in_a_budget_pause_is_no_finding` |
| 02 | a closed goal with a recent settlement is no longer read | `test_a_closed_goal_with_an_unsettled_call_gets_a_workflow[completed]` |
| 03 | a closed goal with an unsettled call is never startable | the same |
| 04 | an overrun of an open goal counts only for 7 days | `test_an_overrun_is_a_finding_once_per_goal_…` |
| 05 | `LOST_CALLS_IN_ALL` 20 → 21 | `test_many_lost_calls_are_a_finding_per_tenant_and_in_all` |
| 06 | `budget_pause_overdue` also for a suspended tenant | `test_a_budget_pause_that_nobody_ended_is_a_finding` |
| 07 | `check_prompts` removed | `test_a_changed_an_empty_and_a_missing_file_of_the_release_refuse_the_start[…]` |
| 08 | `hide_parameters` removed from the agent's engine | `test_the_engine_of_the_agent_hides_values_and_does_not_wait_for_ever` |
| 09 | `FixedErrorInterceptor` removed | `test_the_agent_worker_offers_one_activity_on_its_own_queue` |
| 10 | `LAST_CALL` 12 → 9 s | the same |
| 11 | `GEMINI_` changed in `PROVIDER_PREFIXES` | `test_a_provider_setting_stops_every_process_in_every_profile[revenueos-relay]` |
| 12 | the activity worker always counts in UTC | `test_the_activity_worker_checks_the_time_zone` |
| 13 | `ALLOW_DUPLICATE`, and no `workflow_closed_early` for a closed goal | `test_a_closed_goal_whose_workflow_has_completed_gets_a_new_one_only_after_temporal_forgot_it` |
| 15 | `STOP_SECONDS` 20 → 16 | `test_the_limit_leaves_time_for_everything_that_may_still_be_stored` |
| 16 | `stop.failed(exc)` removed | `test_a_fatal_error_does_not_wait_for_a_thread_either` |

- Each fault turns exactly one test red, the one that its row names.
- The three runs without a fault are green: `test_frozen_stop_db.py` 22 passed, `test_monitor_s04_db.py` 20 passed, `test_s04_start.py` 32 passed.
- Each diff breaks one rule that the design or this review asks for. None is a change of text only.

This closes the last two open points of SR-149 in 41.2 and 42.4: the 15 diffs, and the whole workers suite (seen as A9's output, on the copy's code).

### 43.3 A9's patch for the third commit: a first reading

`scratchpad/a39739d39000cd131/third-commit.patch`, sha256 `de07bb5728698e79b858ae3d55d74f5d1bfe7ebba1e497d157a82c1bce38b573`. It is a patch only. The working tree is unchanged until the coordinator says so. I read all of it. **This is not the ruling on the third commit.** That ruling comes when the commit is put together, against its hashes.

- **N41-1** (`test_frozen_stop_db.py`): the `not_started` branch now also checks that the tenant's `spend_days` sum is 0. A9 reports two passing runs and a red one with the fault "the settlement does not lower `spend_days`" (`Decimal('410') == 0`). That is A9's run; I did not run it. If another booking of the tenant were present, the check would fail rather than pass. **As written, it meets N41-1.**
- **F1** (`test_monitor_s04_db.py`, new test `test_the_monitor_reports_a_budget_pause_without_a_state_to_go_back_to`).
  - It drops the three `goals_interrupted_status_*` constraints as owner, on the test's own throwaway stack only.
  - In `finally` it empties the stack and puts the constraints back with the definitions it read before. It then checks that they are equal, so no later test runs without them.
  - The report itself comes from the real program, run once with its own role, on stored rows. The answer must be exactly the four bad pairs, and nothing else among the twelve.
  - The bad goal of a suspended tenant is reported too. That agrees with `monitor.py` (only `budget_pause_overdue` leaves out suspended tenants) and with `MONITOR_FINDINGS.md`.
  - **As written, it meets F1.** I have not seen it run.
- **`test_workers_db.py`:** a comment gives the reason for the 180 s (N7). Text only.
- **`WORKFLOW_VERSIONING.md`.**
  - Most UNVERIFIED marks are removed, with the statement that the commands were run on 2026-12-30 on a throwaway copy of the local stack. That is the author's report; I did not run them.
  - One new mark: getting older worker code is "tried only with the present code".
  - The new step 5 waits until the youngest open goal is 5 minutes old before it trusts `monitor_once`. That is the safer reading.
  - This changes the file accepted in 41.4 (`a7ae7485`), so that acceptance does not cover the new form. It must be looked at again with the third commit.

**No new finding in this section.** No container or volume of mine is left.

### 43.4 What is still open

- F1 and F2 before the S04 gate. For both, the patch or a later one must be committed and seen run. N2 (reason asked). N1, N3 to N6, N8 and N9 as notes.
- N41-1: the patch meets it; it is closed when the commit is there and seen run.
- N41-2 (low).
- QA's whole-file and gate runs on the copy, and the local FI s03 run (25.2): those are QA's and ad24b835185b6cade's to report.
- The ruling on the third commit, against its hashes, including the new `WORKFLOW_VERSIONING.md`.

**Closed in this section:** the persistence run on the copy, and the two open points of SR-149 (its 15 fault diffs, and its whole workers suite).

Next finding ID: SR-151.

## 44. The local FI part s03 on the copy (25.2), and the release of the second commit with its conditions (2026-12-30)

### 44.1 25.2: QA's local run of the FI part s03 (read by me, run by QA)

**What I read:** `scratchpad/qa_s04/evidence/fi-s03.log`, sha256 `564cfdc2f08fbb5c6c5e46bdb45c7239f47e9db993612ec92e2ea944a2e6795c`, whole in its
result parts. I also read the junit `s03-artifacts/fi-junit.xml` beside it.

The three conditions of 25.2:

| Condition | What the log shows | Met? |
|---|---|---|
| 1. In one piece, on the frozen files, with their sha256 listed, `events.py` `70202e35…` among them | One run, 11:30:09 to 12:10:12 UTC, rootdir `copy3-qa`. The log prints the sha256 of `copy3.sha256` (`1de22358…`) and `copy3.all.sha256` (`87e9e4e7…`), and of eight files, `events.py` `70202e35…` and `activities.py` `4cf59e35…` among them. I compared the eight with the copy's lists: all equal. `verify.sh copy3-qa free` says `ok` before and after. It checks every file of `copy3.all.sha256` and refuses a file that is not on it | Yes |
| 2. All 5 modules with their pinned counts; 0 failed, errors, skipped or excluded | `collected 101 items`, the five modules `test_s03_activities`, `_kill`, `_monitor`, `_processes`, `_relay`; `101 passed in 2380.01s`; `check-gate-report [fi s03]: OK: 101 passed, 0 failed, 0 errors, 0 skipped, 0 excluded; floor: 101 >= 101 passed, 5 modules each with its pinned count`. The junit file agrees: 101 tests, 0 failures, 0 errors, 0 skipped | Yes |
| 3. On a throwaway FI stack only | Project `revenueos-fi-s03`, removed at the end: containers 0, volume present 0, probe roles 0, and the two scratch stacks with 0 containers and 0 volumes | Yes |

- **Seen, and said here:** `aborted-all-1128.log` in the same folder is an earlier run, stopped by hand after about 40 s. Its three parts show a `KeyboardInterrupt`, 5, 4 and 2 passed, no failed test, and then `FAIL` at the floor. That run was stopped, not red, and it does not count either way.

**Ruling on 25.2: met.** No exception is needed. Two things stay as 25.2 says:
- I read the hosted S03 job of the second commit before anything goes on top;
- N24-2 stays open for the author of the change.

### 44.2 The release of the second commit

**What is released:** exactly the 155 files of `scratchpad/ad24/final/copy3.sha256` (`1de22358786b21d96e10f99f0ff27d6c176839725ee9cacd68302af52bc84b65`), with those hashes, on `HEAD` `30d0cb5`. Nothing else goes in: no file of A9's third-commit patch (43.3), and no other change.

**Already in, and counted:**

| Run | By | Where |
|---|---|---|
| orchestrator suite on the copy, 459 passed | me | 41.1 |
| persistence suite on the copy, 705 passed | me | 43.1 |
| workers suite, 468 passed, on source equal to the copy | A9 (output read by me) | 43.2 |
| FI part s03 on the copy, 101 passed | QA (log read by me) | 44.1 |
| gate-s01 on the copy, `RESULT: PASS`, 3623 passed, 3 excluded | ad24b835185b6cade's report; **I have not read its log** | — |

**Conditions still open.** Each one must be green on the copy (`copy3` or one of its folders, with `verify.sh` before and after), and I must read its output, before the commit:
1. gate-s01: its log, read by me (the report is in; the log is not read yet);
2. FI base and FI s04, each in one piece, with every module at its pinned count;
3. gate-a07;
4. the suites of workers (if it is run again on the copy itself), API, agents, policy and contracts;
5. the demos s01 to s04, each with `DEMO RESULT: PASS`;
6. `test-rotation` and the scans.

These come from ad24b835185b6cade and a73fd577252721a8c. If one of them is red, the second commit waits, and I am told at once.

**What belongs to the third commit, and not to the second:**
- F1 and F2 (42.3), before the S04 gate;
- N1 to N9 as assigned in 42.3;
- N41-1, which A9's patch meets but which is not yet committed and seen run (43.3);
- N41-2 (low);
- the three files that are still pending;
- the new form of `WORKFLOW_VERSIONING.md` (43.3).

None of these stops the second commit.

**After the commit:** I read the hosted S03 job and the other hosted jobs of the commit before anything is committed on top. If one of them is red, the commit is reverted or fixed first.

When the runs of the list are in, a short dated section with their results and the sha256 of this file is the release.

No new finding. Next finding ID: SR-151.

## 45. Release of the second commit (2026-12-30)

### 45.1 Correction to 44.1

44.1 says that N24-2 stays open. That is wrong: N24-2 was closed in §35 (0 hits on `origin/main` and on `30d0cb5`). It stays closed.

### 45.2 The runs on the copy

Every run below is of the 155 files of `copy3.sha256` (`1de22358…`). Each ran in a folder of the copy, with `verify.sh` before and after. I read the result lines of every log, and the failure text of every red one. Logs are in `scratchpad/ad24/runs/` unless another folder is named. Each log's sha256 begins as given.

| Run | Folder | Result | Who ran it | Log |
|---|---|---|---|---|
| gate-s01 | copy3-gates | `RESULT: PASS`, 3623 passed, 3 EXCLUDED (the three of `gate_exclusions.toml`), floor 3623, 68 modules | ad24b835185b6cade | `gate-s01.log` `585a4ae4` |
| FI base | copy3-gates | `RESULT: PASS`, 197 passed, 9 modules at their pins, FI stack removed | ad24b835185b6cade | `gate-fi-base.log` `ed91b6e2` |
| FI s03 | copy3-qa | `RESULT: PASS`, 101 passed, 5 modules (44.1) | QA | `qa_s04/evidence/fi-s03.log` `564cfdc2` |
| FI s04 | copy3-qa | `RESULT: PASS`, 240 passed in one piece, 7 modules at their pins, FI stack removed | QA | `qa_s04/evidence/fi-s04.log` `309da40b` |
| gate-a07 | copy3-gates | `RESULT: PASS`, 14 passed | ad24b835185b6cade | `gate-a07.log` `0edd6671` |
| persistence and API, in one call | copy3-rev | 705 passed, 1286 passed, exit 0 | the coordinator | `api-again.log` `ccd92c21` |
| persistence | copy3-rev | 705 passed | me (43.1) | `s03review/persist/test.log` `192b7f8b` |
| orchestrator | copy3 | 459 passed | me (41.1) | `s03review/a8copy/a8.log` |
| contracts, workers, usage, policy | copy3-gates | 2695, 468, 199 and 258 passed | ad24b835185b6cade | `suites.log` `b79a66d9` |
| agents, whole suite again | copy3-rev | 396 passed, exit 0 | the coordinator | `agents-again.log` `da53ffcf` |
| `make demo` (S01) | copy3-rev | `DEMO RESULT: PASS` | the coordinator | `agents-again.log` |
| demo-s02, demo-s03, demo-s04 | copy3-gates | `DEMO RESULT: PASS` each | ad24b835185b6cade | `demo-s02.log` `254fe4cc`, `demo-s03.log` `857d0237`, `demo-s04.log` `6ff8e91f` |
| test-rotation | copy3-gates | `rotation-selftest: PASS (77 checks)`; `infra/local/.env` of the copy untouched and never read | ad24b835185b6cade | `test-rotation.log` `d6069eeb` |
| lint, typecheck, scans | copy3-gates | ruff: all checks passed; mypy: no issues in 104 files; dependencies: no known vulnerabilities, and the self-test fails as it should; pins 0 findings; one-writer 0; secrets PASS; source checks 0 findings | ad24b835185b6cade | `lint.log`, `typecheck.log`, `scan-*.log` |

- **The scans** ran at 11:28. That was after copy3-gates was made (11:27). The gate-s01 run at 11:53 then found every file of the copy unchanged.
- **I ran `verify.sh` myself after all the runs:** `copy3-gates free`, `copy3-rev free` and `copy3-qa` all said `ok`, with exit 0.

**Red in between.** These are named here and must be named in the gate record too:
1. **The API part of `suites.log`:** `1099 passed, 187 errors`. The test database had no tables (`relation "tenants" does not exist`). `SUITES` named `api` without `persistence`, and only the persistence suite migrates the test database (`suites.note.txt`). That was a wrong call, not a fault of the code. The valid API run is in `api-again.log`.
2. **`demo-s01.log`:** `No rule to make target 'demo-s01'`, exit 2. The target is `make demo`. It was run in `agents-again.log`, and it passed.
3. **The agents suite in `suites.log`:** `1 failed, 395 passed`. The failing test was `test_real_times_db.py::test_a_result_waits_for_the_real_5_seconds_only`. The ruling is in 45.3.

### 45.3 Ruling on the agents test

**What failed.** `store.said == "result_not_stored"` after 4.9 to 5 s held true. Then `store.row == UNFINISHED` did not: the row was finished, `valid`, with 100/10 tokens and the plan as its answer.

**What I read myself:**
- `call_model.py`:
  - `_in_database` starts its `asyncio.wait_for(…, DB_SECONDS)` (5 s) before the thread opens the transaction.
  - `SET LOCAL transaction_timeout = '5s'` therefore starts a few milliseconds later, on the server.
  - `_STORE_SQL` is the agent's `UPDATE … WHERE claimed_by = 'agent' AND finished_at IS NULL`.
- `test_real_times_db.py` lines 83 to 106:
  - the owner holds the row `FOR UPDATE` while the model answers;
  - `asyncio.gather` waits until the store attempt has given up;
  - only then does the test release what it holds.
- `ledger.settle` and `_charge`:
  - a claimed call that is not finished is left alone (`NotYet`) until its limit has passed;
  - a finished call with valid counts is charged as `measured`, at its true price.

**My reading, which agrees with the coordinator's:**
- The client gives up a few milliseconds before the server's own limit.
- If the test releases the row inside that window, the waiting `UPDATE` gets the lock and commits.
- That is the late result of 19.3. It is accepted there because:
  - the call happened once;
  - the settlement charges it once, at its true price;
  - only the settlement decides whether the answer counts.
- The freeze test of 19.3 already allows both rows. This test allows only the unfinished one. So the fault is in the test's expectation, not in the product. **It is no new case of the product, and no finding.**

**Ruling:**
- **The second commit does not need the fix.** The whole agents suite, repeated on the copy in one piece, is green (396 passed). The red run stays named here (45.2, point 3) and in the gate record.
- The fix by adae3733ac42a84e0 goes into the third commit. It must either allow both rows, as in 19.3, or release the row only after the server's limit has passed.
- A green repeat does not show that the race is gone. It only shows the rest. It counts here because the cause is shown by reading.

### 45.4 Ruling: repeating a hosted job

A hosted job of the second commit may be repeated **once**, and only if all of these hold:
- it is red at exactly one test, and that test is one of these three:
  - `packages/agents/tests/test_real_times_db.py::test_a_result_waits_for_the_real_5_seconds_only`;
  - QA's `test_make_worker_runs_five_processes…`;
  - QA's `test_a_stand_in_that_does_not_know_a_command_ends`;
- for the agents test, the failure text is the one of 45.3: the row is finished `valid` with 100/10 instead of unfinished. For QA's two tests, it is the timing failure that QA has described;
- every other test and step of the job is green;
- the repeat runs on the same commit SHA and is green in whole.

Both runs are recorded, with their run IDs and result lines, in this file and in the gate record.

The job counts as red, and nothing goes on top of the commit, if:
- it is red a second time;
- it is red at any other test;
- it is red at more than one test;
- a named test fails with another message.

**The two month-end tests are not repeated.** From 18:30 UTC today, that is midnight in India and the last day of the month there, they fail every time until the month changes. A repeat would only show the same red. A hosted job that is red at them is not green, so it does not count. Then the second commit waits for one of these:
- a hosted run that ends before 18:30 UTC;
- the fix of QA's and ad24b835185b6cade's patches, committed and seen green.

They are not marked as excluded.

### 45.5 Release

**The second commit is released:** exactly the 155 files of `scratchpad/ad24/final/copy3.sha256` (`1de22358786b21d96e10f99f0ff27d6c176839725ee9cacd68302af52bc84b65`), on `30d0cb5`. Nothing else goes in.

The conditions of 44.2 are met by the runs of 45.2. The three red runs are explained, and each one has a green run that counts.

**After the commit:**
- I read the hosted jobs before anything goes on top, S03 among them (25.2). The rules of 45.4 apply.
- If a hosted job is red, and 45.4 does not allow a repeat, the commit is reverted or fixed first.

The human approval on GitHub is the owner's, and this release does not replace it.

### 45.6 Open for the third commit

- F1 and F2 (42.3), before the S04 gate.
- N1 to N9, as assigned in 42.3.
- N41-1: A9's patch meets it (43.3).
- N41-2 (low).
- `test_a_result_waits_for_the_real_5_seconds_only` (45.3), by adae3733ac42a84e0.
- The two month-end tests, with the fixes in QA's and ad24b835185b6cade's patches.
- The two rare timing faults in QA's tests `test_make_worker_runs_five_processes…` and `test_a_stand_in_that_does_not_know_a_command_ends`.
- The three files that are still pending.
- The new form of `WORKFLOW_VERSIONING.md` (43.3).
- A8's patch for F2, N1, N2, N5, N6 and N8 (`a8_third_commit.patch`, `cd097f0e…`). I have read it whole and have no objection. In `test_no_reservation_while_the_month_cannot_be_locked`, `rowcount == 1` becomes `>= 1`. That loosens the check, so the commit text must give the reason.
- My ruling on the third commit, against its hashes.

No new finding. Next finding ID: SR-151.

### 45.7 What "nothing else" in 45.5 means

This review file is the release record. It is not on the list of 155, and it goes into the commit with them. "Nothing else" in 45.5 means: no other code, test, document or patch.

## 46. Rule 6, the coordinator's five gate tasks, and runs 52756205013 and 52761903225 (2026-12-30)

All fault runs are my own. They were made in my own copy `scratchpad/ad24/final/copy3-mut`, taken with `take.sh copy3 mut`. Its 155 files of `copy3.sha256` are equal to `0cc604e`. Nothing was run in the main tree.

- `verify.sh` gave "ok" for the copy after the last run. Every mutation was restored, and its hash was checked against the original.
- The FI runs used my own throwaway stack `revenueos-fi-mut`. It is removed: containers 0, volume absent, and the two s02 scratch projects 0/0.
- Logs: `scratchpad/s03review/mut/runs/<name>.log`. The harness is `s03review/mut/bin/run.py` and the specs are `specs.py`.
- A hash below is the first 8 hex digits of the log's sha256.

### 46.1 Controls (unchanged code)

| Run | Result | Log |
|---|---|---|
| control-light: the unit, CI and security modules of the light mutations | 1630 passed, 245 skipped. Every skip is in `tests/security/test_profile_safety.py`, "S01 implementation not available" | beb21c06 |
| Source checks: check_imports, model_sdk, spend_caps, ports, compose_ports, history_files, no_outbound, tenant_context | all rc 0, 0 findings | in beb21c06 |
| control-fi-call: `test_s04_call.py` | 20 passed | 84a1a166 |
| control-fi-red: the first red test of every FI mutation below, 23 tests | 23 passed | 822b1e93 |

So every red in 46.2 comes from the mutation, not from the test.

### 46.2 Rule 6 by row

"Red" means the named test or check failed. I read each failure's reason, and each is the reason the mutation is meant to cause.

| Row | Mutation (spec name) | Red by | Log |
|---|---|---|---|
| 01 | `import anthropic` in mock.py (01c) | check_model_sdk, 1 finding. The row's pytest tests stay green, because they use tmp_path trees | 345cc126 |
| 01 | an httpx call in mock.py (01b) | check_no_outbound, 1 finding. pytest green, as above | 0d05e646 |
| 02 | `json.loads` in `_read` (02a) | 39 failed: a key twice, numbers 1.0 and 1e0, malformed input | 4f946ed8 |
| 02 | no byte limit (02b) | red: 5 MB, one byte too many, 10,000 tasks | 8feb5e48 |
| 02 | PlanTaskV1 `extra="ignore"` (02c) | red | 0938c342 |
| 03 | the transaction held during the call (03a) | `test_no_transaction_is_open_while_the_model_works` ('idle in transaction') | c7a0bfea |
| 03 | the DSN in the director's context (03b) | `test_the_request_holds_the_goal_and_nothing_about_it` ("password") | 485a36c9 |
| 03 | the adapter imported in `contracts/prices.py` (03c) | check_imports, 1 finding. pytest green | e662f036 |
| 04 | the whole run row in the context (04a) | `test_the_request_holds_the_goal_and_nothing_about_it` ("limit") | 57f72634 |
| 04 | the goal text in the specialist's context (04b) | `test_two_customers_two_plans_and_nothing_mixed` (10 requests with the text, not 2) | e6a31b4a |
| 05 | a second `workflow.patched("s04-extra")` (05c) | FI: the HISTSCAN of the stage's close, "a marker that is not the one of a patch". **Statically green**: check_history_files 0 findings, 608 passed (8eb21af8) | 6f4ccb49 |
| 06 | PlanTaskV1 `extra="allow"` (06a) | red | 10b9eb71 |
| 06 | PlanV1 `extra="allow"`, and `tenant_id` taken from the answer (06b) | red at the parser. The tenant part never gets past it | b2cd0709 |
| 07 | no order or cycle check (07a) | red | 6a24f9d0 |
| 07 | the task limit +1, both edits (07b) | 1 failed (graph: 13 tasks) | 20251df0 |
| 07 | `goal.create` taken out of ALWAYS_DENIED (07c) | `test_what_only_a_person_may_do_is_never_a_right_of_an_agent` | 9a0ceb99 |
| 08 | the person's grant dropped from `_permitted` (08a) | 19 failed | be9dcebc |
| 08 | `budget.change` taken out of ALWAYS_DENIED (08b) | 1 failed | af06614b |
| 09 | UPDATE (plan) on goal_plans for app in 0005 (09m) | check_migrations (migration-safety-scan, 2 findings), and the operator's catalog compare: "unexpected grant: revenueos_app goal_plans plan UPDATE" | 1e8865b0 |
| 09 | a second plan row, `plan_no = max + 1` (09b) | **green**, 3 passed. See 46.3 | 367dc5f0 |
| 10 | `max_calls` of a task unbounded (10a) | unit: `test_plan_answer[graph: four calls]` (06e8b279). FI green, 38 passed (3c2c7720) | 06e8b279 |
| 10 | no heartbeat (10b) | **green**, 38 passed. This is the gap that item 5 names (46.6) | fcf1c047 |
| 10 | a stopped call charged 0 (10c) | `test_a_pause_stops_the_running_call_and_a_resume_makes_a_new_one` | 7e70e198 |
| 10 | an open claim settled at once (10d) | `test_a_running_call_is_not_settled` ("changed: usage_settlements") | f0020b2c |
| 10 | the call stopped by a Temporal cancellation (10e) | `test_only_an_orderly_stop_ends_a_call_from_outside` (CancelledError) | 89d23e96 |
| 10 | a reservation for a closed goal (10f) | `test_two_counted_attempts_then_blocked[two-bad-answers]` | 83a0fab5 |
| 12 | the task ignored in the binding (12b) | `test_a_tool_outside_the_task_is_denied` | 215c90fb |
| 12 | no record on allow (12e) | `test_one_plan_one_tool_and_every_decision_recorded` | 587d1353 |
| 13 | tenant status read without FOR SHARE (13a) | `test_a_suspension_that_is_committed_first_wins` ('tool_done') | f0078b05 |
| 13 | no pre-dispatch check for read_goal_summary (13b) | **green**, 21 passed. See 46.3 | 9e38e738 |
| 13 | no pre-dispatch check for read_synthetic_accounts (13b2) | `test_a_change_after_the_decision_stops_the_tool[paused]` ('tool_done') | ea77a3d5 |
| 14 | the release hash not checked, and prompt hashes compared by name (14a) | 2 failed | 6a645f6d |
| 14 | NFKC and casefold of tool names (14b) | 4 failed | 58cd8699 |
| 14 | ReadSyntheticAccountsArgumentsV1 `extra="allow"` (14c) | collection error: the release's schema compare refuses at startup (ReleaseError) | 18fc2d75 |
| 14 | unknown arguments dropped before validation (14d) | 10 failed (url, recipient, sql, …) | 06fbaa3e |
| 15 | UPDATE (charged_minor) on usage_settlements for app in 0005 (15m) | check_migrations (2 findings), and the catalog compare: "unexpected grant: revenueos_app usage_settlements charged_minor UPDATE" | ce39890b |
| 16 | day and month read without FOR UPDATE (16) | `test_fifty_goals_of_one_tenant_share_one_day` | 96cedf7a |
| 18 | `EXPIRES_AT_STAGE` 5 → 6 (18a) | 16 failed | 74dfa88e |
| 18 | `EXPIRES_AT_STAGE` 5 → 4 (18b) | 61 failed, among them `test_the_s04_gate_record_does_not_end_the_exclusion` | fd82da45 |
| 19 | FI_PG_PORT=55441 (19) | check_ports rc 1 (2 findings), and 136 failed, among them `test_the_repository_passes` | d06c466a |
| SPEND-01 | a call without its claim (S01a) | `test_without_a_claim_there_is_no_call` (10 requests, not 1) | c6be2432 |
| SPEND-01 | an unknown result released (S01b) | `test_what_a_call_costs_in_the_end[one token too many in]`, through the database's `usage_settlements_charge_rule` | 79297a9e |
| SPEND-02 | the estimate clamped to what is left (S02a) | `test_no_money_then_a_person_decides` | 24ca8cec |
| SPEND-02 | `<` for `<=` at the reservation (S02b) | `test_the_lowest_of_three_limits_decides[410-goal]` | 50a8b966 |
| SPEND-02 | `>=` at the plan's budget (S02c) | 3 failed | 32d3c3b4 |
| SPEND-03 | the strict parse before the 429 (S03a) | **green**, 10 passed. See 46.3 | badd1e64 |
| SPEND-03 | validation before the 429 (S03a2) | `test_the_place_of_the_429_in_the_order_of_checks` (422, not 429) | 64634950 |
| SPEND-03 | the cap's name in `details` (S03b) | `test_less_than_one_call_left_and_no_new_goal[day]` | 859dfc2e |
| SPEND-04 | the agent role given resume (S04b) | **green**, 15 passed: two further guards refuse | 98c548a2 |
| SPEND-04 | that, plus `command_route_refusal` and the exit rule's agent branch (S04c) | `test_a_resume_that_is_not_allowed` (200, not 403) | 1d47c4cf |
| SPEND-05 | "due" on the worker's clock, `__import__('datetime')` form (S05) | **green**, 3 passed. See 46.3 | 32c53aed |
| SPEND-05 | the same with `from datetime import …` in activities.py (S05b) | `test_seven_days_on_database_time` ('applied', not 'stale') | 5ca5d161 |
| SPEND-06 | the day taken in UTC (S06) | `test_the_door_opens_when_the_window_ends[midnight]` | e5518223 |
| SPEND-07 | the day cap 200_001 (S07a) | check_spend_caps rc 1, and 2 failed | 3d83f7ee |
| SPEND-07 | a hidden PUT route that sets a cap (S07b) | check_spend_caps, 1 finding. pytest green | 4fab0ba3 |
| SR-143 | MAX_PLAUSIBLE_TOKENS_OUT 16_384 | 6 failed in `test_s04_answers.py` | 9e3d9b52 |

### 46.3 Mutations that stayed green, and what follows

1. **05c, static.** Neither check_history_files nor any static test finds a second patch name. The FI HISTSCAN does. Row 05 is met through the FI part. No action.
2. **09b, a second plan row.**
   - The mutated INSERT is reached only once per goal, because the run is used up in the same transaction.
   - No test reaches it a second time, for example by a replay of `use_run` after the plan is stored. So the mutation has no effect on what the tests can reach.
   - Row 09 is met by 09m and by the in-test mutations of `test_catalog_checks_name_each_change`.
   - **Low; asked of QA:** a replay of `use_run` after the plan, asserting one row with `plan_no` 1.
3. **13b. Owner of the fix: QA, before the S04 gate.**
   - `test_a_change_after_the_decision_stops_the_tool` takes its tool from `stage.tool_due()`, and that is always read_synthetic_accounts. So skipping the pre-dispatch check for read_goal_summary is not seen.
   - The barrier test must be parametrized over both tools: at least "paused" and "suspended", better all seven changes.
   - Until then, row 13 is PARTLY for read_goal_summary.
4. **S03a. Owner of the fix: QA, before the S04 gate.**
   - `test_the_place_of_the_429_in_the_order_of_checks` sends only bodies that parse.
   - A body that is not JSON (for example `{`) must be added to the cases that must get 429 while the day is closed.
5. **S04b.** The agent is refused at three independent places. Only with all three off does the e2e test go red (S04c). This is defence in depth, not a gap. I did not run each guard alone.
6. **S05. Owner of the fix: QA.**
   - `_clock_a_year_ahead` replaces only the `datetime` name in modules of three packages that import it, and never `time.time`, though its docstring says it does.
   - Widen it to all `revenueos_*` modules, and to `time.time` and `time.time_ns`.
   - After that, the `__import__` form is an accepted residual. The product reads the time from the database, which I checked in the code (`_NOW_SQL`).
   - QA's new test with a fixed `now()` in the throwaway database is accepted, on three conditions:
     - it is only in that test's own database;
     - no runtime role can change the function or its schema;
     - the older test on the real clock stays.

Sent to QA (a73fd577252721a8c) on 2026-12-30 with the rulings for its points on rows 04, 05 and SPEND-05.

- Row 04: the canaries of the token's parts and of the idempotency key need a control that proves the scan can find them. Until that is there, row 04 is PARTLY for those two.
- Row 05: "no tracing" is accepted on QA's description. I read the test at its hash with the third commit.

### 46.4 Not run, and why

**Waiting for the pending files of the third commit** (`test_s04_processes.py`, `test_s04_monitor.py`, `test_s04_kill.py`). These are not run and are not PASS:
- row 01: the adapter chosen by a variable, and the record setting accepted in profile `local`;
- row 05: the prompt in the log, and the answer as the activity's result;
- row 17 whole;
- the monitor parts of SPEND-01 (cost_overrun) and SPEND-04.

QA's runner for those files did not reach the separate processes at first. QA found this and repaired it, and has reported no result from it yet. I will run these mutations myself on the third commit's copy.

**Not runnable as written:**
- 12a, `capabilities` from the request, and 12c, the run ID from the agent's answer. The answer schema is strict and has no such fields, so rows 02 and 06 cover them.
- Row 09's "tasks in a second transaction". The plan is one jsonb row, so it is replaced by 09b and 09m.

**Covered by mutations inside the tests, which ran green in FI s04 (309da40b), so they run in every gate:**
- row 12, UPDATE on `agent_runs`;
- row 15: the permissive plan policy, the SECURITY DEFINER sum, UPDATE of `requested_roles`, the open-run policy, the time limit on settlements.

**Not run by me:**
- row 01, an SDK in the lock file;
- row 13, the state read outside the transaction (13a covers the lock);
- SPEND-04, a resume after the window ends.

These go into the third-commit series.

### 46.5 Item 2: SR-138, SR-143, SR-148 and 26.1

- **SR-138: closed.**
  - `PRIVACY_DATA_MAP_S04.md` (5876b77f…, equal to `0cc604e`) names the eight tables (§2) and `requested_roles` (§3).
  - §5 says "S04 deletes nothing", so nothing is deleted before the owner rules on retention.
  - The retention proposals stay an OWNER DECISION.
- **SR-143: closed.**
  - The estimate (410) is derived from the plausible maxima in `prices._estimate`, and OUT = MAX_OUTPUT_TOKENS.
  - It is pinned by `test_s04_answers.py` and `test_no_reported_count_costs_more_than_the_reservation`. The mutation turned red (46.2).
  - The fixed bound per phase is MAX_CALLS_PER_PHASE = 5 through `_PHASE_SQL`.
- **SR-148: closed** under variant (a).
  - The design row, and the runbook entries in `MONITOR_FINDINGS.md` (90f00be9…, equal to `0cc604e`).
  - `apps/workers/tests/test_monitor_s04_db.py::test_a_closed_goal_whose_workflow_has_completed_gets_a_new_one_only_after_temporal_forgot_it`, in A9's suite: 468 passed (43.2).
- **26.1, examined again at 0005: accepted again.**
  - `check_migrations.py` pins 0001–0005 in REVIEWED_FILES. The pin of 0005, 71f35f51…, is equal to the file.
  - Both residuals are unchanged: `versions_folder` compares names only, with no symlink check, and SKIP_DIRS = {"__pycache__"}. So a link to an identical copy, or a forged `.pyc` in `__pycache__`, is still not seen.
  - Both still need write access to the tree.
  - Next look: at the next migration (0006).

### 46.6 Item 5: confirmed against the code at `0cc604e`

- **SR-122: done.** `effect_guard.lock_goal_for_effect` locks the goal FOR UPDATE, then the tenant FOR SHARE, in the effect's own transaction. Mutation 13a turned red.
- **SR-131: done.** Mutation 19 turned red at check_ports and in 136 tests.
- **S03-SEC-64:** the S04 part is done, except one gap. No test covers a process that is alive but silent: mutation 10b, "no heartbeat", stayed green on all 38 tests of row 10. The S07 part stays deferred.
- **S03-SEC-68: done** for the activities that design §9.4 lists: reserve_run, use_run, run_tool and start_planning refuse a held goal. `call_model` is not on that list. See SR-152.

### 46.7 Item 4: the EXIT rows "as e2e"

Each row has stage tests through the real processes and Temporal. The races and the boundaries run as activities in the test process, against real PostgreSQL 17, as S03 rows 10 to 16 did. I rule this enough where the property lives in one database transaction, because no process can weaken a row lock.

- **Row 12: enough.** 12b and 12e are red through the stage tests.
- **Row 13: one case is missing** (46.3 item 3). Until it is there, the row is PARTLY.
- **Row 16: enough.** Mutation 16 is red.
- **SPEND-01: enough.** S01a and S01b are red. An overrun cannot be reached end to end, because the estimate is the price of the plausible maxima (SR-143). The monitor's cost_overrun is in the pending `test_s04_monitor.py`.
- **SPEND-02: enough.** S02a, S02b and S02c are red.

### 46.8 Hosted runs

**Run 52756205013 on `0cc604e`** (`scratchpad/h_s03.log`, 148d2dc4…). The S03 job meets 25.2:
- RUNNER_ENVIRONMENT=github-hosted, REVENUEOS_FI_ALLOW_CI=1;
- 101 collected and `101 passed in 1970.43s`: activities 12, kill 35, monitor 8, processes 16, relay 30, each at its pin;
- the result check gave 0 failed, errors, skips and exclusions, floor 101 >= 101;
- the teardown was complete.

The rest of that run:
- Agents was red at `test_a_result_waits_for_the_real_5_seconds_only` alone (`h_agents.log`, dc6f164e…).
- Workers and orchestrator were cancelled at their time limit, so they have no result.
- The run counts as red.

**Rulings given to the coordinator before the push:**
- A6's fix (16d63955, one file, `test_real_times_db.py` → 60b0b5cc) goes first as a small commit, instead of a revert under 45.4. I read it but did not run it.
- The ci.yml patch (646b8f2a…: two lines, timeout-minutes 20 → 60 for db-tests-part and gate-fi-s04) goes in the same push. These conditions apply:
  - a cancelled job is never a result;
  - if workers is cut again, split its matrix part, not the limit;
  - after 16d6395, the agents test no longer gets a repeat under 45.4, unless it fails with a new message.

**Run 52761903225 on `1e0df8d`** (`scratchpad/h_s03b.log`, 9a647a97…). 12 of 13 jobs were green according to the coordinator; I read only the S03 job.
- S03 is red: `1 failed, 100 passed`, and check-gate-report FAIL on the floor and the summary.
- The failing test is `test_s03_kill.py::test_w8_w11_no_goal_is_lost_and_no_effect_is_repeated`: "findings Counter({('budget_pause_overdue', '01a2c73e-…'): 1})".
- The run counts as red. There is no repeat, because the cause is likely known (SR-151).

**The early suite runs for the third commit** (the coordinator's question). They count on four conditions:
1. An early and a final hash list of the whole copy, each in the form of `copy3.all.sha256`. The two may differ only in `docs/`, or in the parts of `tests/` that `make test SUITES=…` never collects or imports: `tests/security`, `tests/ci`, `tests/failure_injection`, `tests/throwaway`, `tests/acceptance`.
2. These must be equal by hash, or every package suite runs again:
   - `conftest.py`, `pyproject.toml` and `uv.lock`;
   - every `packages/*` and `apps/*` folder, whole;
   - the Makefile, `infra/local/`, the migrations and the stored histories.
3. Each suite runs whole on a fresh gate stack of its own, with its junit and log kept and the log's sha256 named, and with 0 failed and 0 errors.
4. I compare the two lists myself before I rule on the third commit.

The early runs start only after the fix for SR-151 is in, because that fix changes `packages/usage` (SR-147).

### 46.9 New findings

**SR-151 (medium, due before the S04 gate): the first booking of a window, made at the same moment in the same time zone, is taken for another zone.**
- The fault:
  - In `ledger._lock_used`, `_ADD_DAY_SQL` and `_ADD_MONTH_SQL` use `ON CONFLICT (primary key) DO NOTHING`. Only the primary key is an arbiter.
  - PostgreSQL checks the second unique index (`spend_days_one_zone`, `spend_months_one_zone`) without speculation: it waits for the first transaction and then raises a unique violation.
  - The code reads that as another time zone. The result is `Refused(WINDOW_CONFLICT)`, a paused_budget goal, and the error log `spend_window_conflict`.
- My probe confirms the mechanism:
  - `scratchpad/s03review/probe/sr151.py` (1dfcf97b…), in a schema of its own in my throwaway FI database, dropped after the run.
  - The same table shape, with 8 threads and 300 rounds of one new key each. PostgreSQL 17.12 (server_version 170012) gave `{'ok': 2384, 'unique_violation:days_one_zone': 16}`.
  - So the violation happens with the same zone and the same key.
- The hosted failure fits this cause, but the log does not prove it.
  - The `_report` of the activity process names the limit kind, and the gate does not keep that log.
  - The other routes to paused_budget are unlikely in w8_w11:
    - the goal limit of 20,000 is about 48 calls at 410;
    - the day cap of 200,000 is about 487 calls per tenant;
    - the plan path, `check_budget`, goes through the same `_lock_used`.
- Why medium:
  - It fails closed: no money goes over a limit.
  - But it pauses goals that are at no limit. This happens at the start of each tenant's day and of each month, for every tenant together.
  - It also raises the one alarm that is meant to find a real error in the zone setting.
- My condition (a) of the counters' review (the line "a unique violation at a counter is a refusal") stays for a row of another zone. It did not foresee that a row of the same zone raises the same violation, and so it is a gap in my own condition too. Condition (b) is not touched: `remaining` and `window_closed` only read.
- Author of the fix: a803bce534ae6437c. I check the fix. It must do three things:
  - read the row again after a one_zone violation. The same key means one retry that books and locks. Only another `window_start` means WINDOW_CONFLICT;
  - leave no `ON CONFLICT DO NOTHING` without a target;
  - cover both `reserve` and `check_budget`.
- Tests against PostgreSQL 17, starting with **no** row for the day or the month:
  - 50 barrier threads in one zone, giving 0 conflicts and 0 alerts;
  - the same for the month across tenants;
  - an existing row of another zone, which still gives WINDOW_CONFLICT and the alert, through both callers.
- The mutation "drop the re-read" must turn the first test red. I run it myself.
- SR-147 applies in full.

**SR-152 (low, due before the first adapter that is not the mock): `call_model` does not refuse a goal that is held.**
- `_RUN_SQL` checks the tenant, the goal's status, the deadline and the run's expiry. It does not check `held`, a quarantined outbox event.
- A goal whose event is quarantined after its reservation still makes its call.
- In S04 this reaches only the mock. The answer cannot be used, because `use_run` refuses held, and the money stays charged.
- The fix is to add `call_model` to design §9.4's list, or to give the reason in writing why it is not there.

Next finding ID: SR-153.

### 46.10 Item 3: the test list is issued

`docs/security/S04_SECURITY_TEST_LIST.md` is v1.0, 2026-12-30, sha256 `1803f46818f61a3f81823886956fd0f36e3a3348eaf9c9141aa2a6a6e86379ef`. It is draft v0.4 with these changes:
- row 18, §7 rule 2 and §8 item 9 for D-67: the exclusion ends with the gate record of S05 or later, not of S04, and the row's mutation is "the end moved to S06, or back to S04". 18a and 18b above are that mutation, and both are red;
- the header says issued;
- the changelog entry v1.0.

No expected result is weakened. The Status column keeps the state of v0.4. The state of each row is given in `S04_GATE.md`.

### 46.11 What stays open

- The S04 gate: SR-151 fixed and checked; the cases of 46.3 items 3, 4 and 6 added by QA (item 2 is low).
- The third commit: the rule-6 mutations of 46.4 on its copy, and the items of 45.6.
- A new hosted run after the fix, read whole under 25.2 and 45.4.

The human approval on GitHub is the owner's, and nothing here replaces it.

## 47. The third commit: the final copy, what carries over, the rows, the closures and W8/W11 (2026-12-30)

The final copy is `scratchpad/ad24/final/last`, on `1e0df8d`:
- `last.sha256` 17605791ae2d84819074f6d5133f1c0d9cb63ec3aa037eb6b47b86ebeeab70bf (39 listed files);
- `last.all.sha256` d097d69db09cf7f1a032befaed92e4277647a93aa27bd7799edda3a40b056fd9 (767 files).

I checked that `last` equals its list. The SR-151 fix in it is `ledger.py` a8c50761… and `test_ledger_first_row_db.py` 38f32256…. QA's 18 test files equal QA's hand-over list (`qa_s04/handover/files.sha256`, 5319a39a…).

### 47.1 The early runs, ci.yml and the 19 files

1. **The seven early suite runs count for `last`.** These are contracts 2695, policy 258, usage 236, api 1286, orchestrator 473, agents 396 and workers 469 passed. Each had 0 failed, 0 errors and 0 skipped, on `early2`, with list 333e4683… and logs in `ad24/early/logs.sha256`.
   - My own join of the full lists of `early2` and `last` finds exactly 19 differing files:
     - `.github/workflows/ci.yml`;
     - 5 in `tests/ci`;
     - 10 in `tests/failure_injection`, 3 of them new (`test_s04_kill.py`, `test_s04_monitor.py`, `test_s04_processes.py`);
     - 3 in `tests/security` (`_s04_stage.py`, `_scratch.py`, and the new `unit/test_scratch_identity.py`).
   - Nothing else differs, including `packages/`, `apps/`, `infra/`, `tests/fixtures`, `tests/conftest.py`, `docs/` (`docs/contracts` included), the Makefile, `pyproject.toml` and `uv.lock`.
   - ad24's file watch saw nothing opened in the differing folders during any of the seven runs.
2. **`.github/workflows/ci.yml` may differ, at exactly bcaec1f95ff67b1851e6045cc111ddb819bd07ad5af593c8f5178ef41328d9e4.**
   - I checked the diff: one line, 307, `timeout-minutes: 45` → `60` in job `gate-fi-s03`. The early file is 45cb869f….
   - No early suite reads the file:
     - the search found 8 hits, 3 of them text (Makefile line 13, `docker-compose.gate.yml` line 3, `tests/README.md` line 207);
     - the other 5 are in the Makefile targets `tools`, `scan-pins` and `scan-secrets`, which `make test` does not call;
     - `make -n test` names neither `.github` nor `ci.yml`;
     - the file watch covered `.github` in all seven runs, and nothing in it was opened.
   - `tests/ci` reads ci.yml and runs whole on `last`. Any other hash of ci.yml is refused (`compare.sh`).
3. **Corrections to §46.8**, which said too much in two places:
   - "0 hits" was too strict; what counts is no reader in `make test`.
   - There is no `conftest.py` at the root. `tests/conftest.py` must be equal, and is; the conftest files of `packages/` and `apps/` fall under "every folder whole".
   - `docs/contracts` and `tests/fixtures` must be equal, because suites read them, and are.
4. **The five warnings of the early runs are not skips.** One is in api (the httpx test client), one in orchestrator (`record_property` with xunit2), and three in workers (temporalio's converter and Pydantic v1 calls, all in one forged-history test). They are deprecations in test-side code, and none is on a security path of the product.
5. **The pins are approved:** S01_MIN_PASSED 3639 in 69 modules, and FI_MIN_PASSED base 197, s03 101, s04 295, together 593. This is `tests/ci/check_gate_report.py` 5fb8e0ce…. The s04 module pins add up to 295. They count only through the gate runs on `last`, which must hit each pin exactly. A count that differs is not lowered without me.
6. **Before the push:** `check_frozen_records.py`, `check_question_ids.py` and `tests/ci` whole must be run on `last` plus exactly the two files of the push, this review file and the test list v1.0 (1803f468…). I ran the two guards in the main tree only.

### 47.2 Do the runs of §46.2 on `0cc604e` still hold?

Between `copy3` (equal to `0cc604e`) and `last`, the only product file that differs is `packages/usage/src/revenueos_usage/ledger.py`, the SR-151 fix. Everything else that differs is tests, the Makefile, ci.yml or docs.

**The rule:** a result of §46.2 holds for `last` if the mutated file and the test or check that turned red are both equal by hash in `last`.

**They hold** for these, because the mutated file is unchanged and the red came from an unchanged unit test in `tests/security/unit` or an unchanged check script in `tests/ci`:
- 01b and 01c (check_no_outbound, check_model_sdk);
- 02a, 02b, 02c, 06a, 06b, 07a, 07b, 07c, 08a, 08b;
- 03c (check_imports);
- 09m and 15m (check_migrations, with the migrations unchanged);
- 10a (unit);
- 14a, 14b, 14c, 14d;
- 19 (check_ports);
- S02c;
- S07a and S07b (check_spend_caps);
- SR-143.

**They do not hold, and I repeat them on `last`:**
- every FI mutation of §46.2, because each red test is in a test file that changed: `test_s04_budget`, `_call`, `_gateway`, `_goal`, `_money` and `_schema`. These are 03a, 03b, 04a, 04b, 05c-fi, 10c, 10d, 10e, 10f, 12b, 12e, 13a, 13b2, 16, S01a, S01b, S02a, S02b, S03a2, S03b, S04c, S05b and S06;
- 18a and 18b (`tests/ci/test_gate_exclusions.py` changed);
- the green ones of §46.3 (09b, 10b, 13b, S03a, S05), to see them turn red now;
- the parts of §46.4 that waited for the pending files: row 01 (the adapter by a variable, the record setting in profile `local`), row 05 (the prompt in the log, the answer as the activity's result), row 17, and the monitor parts of SPEND-01 and SPEND-04;
- the three I had not run: row 01 (an SDK in the lock file), row 13 (the state read outside the transaction), SPEND-04 (a resume after the window ends).

These runs need my own copy of `last` and a throwaway stack. They start when ad24b835185b6cade gives me a slot, and their results follow in a later section. Until then, the results that do not hold count for nothing.

### 47.3 Rows 01, 04, 05, 10, 11, 13, SPEND-03, SPEND-05

QA reports that its mutations for these rows are red on its final files. QA's runs are not mine, and rule 6 asks for mine. So:
- **Row 01: not accepted yet.** The light parts hold (47.2). The adapter by a variable, the record setting in profile `local` and the SDK in the lock file wait for my runs on `last`.
- **Row 04: not accepted yet.** The planted control in `test_two_customers_two_plans_and_nothing_mixed` (all ten values found, as QA reports) meets my condition of 46.3 as described. I have not read it at its hash, and 04a and 04b wait for my repeat.
- **Row 05: not accepted yet.**
  - QA's description of "no tracing" is accepted (46.3); the test in `test_s04_source_checks.py` is at 1b795973….
  - The prompt in the log, the answer as the activity's result and 05c wait for my runs.
- **Row 10: not accepted.**
  - 10b, "no heartbeat", the heartbeat call itself removed, was green on all 38 FI tests of the row on `0cc604e`. QA's list does not include it.
  - I repeat 10b on `last` with the FI tests of the row and with `apps/workers/tests/test_frozen_stop_db.py`. That file freezes a living agent worker (`test_the_agent_worker_ends_and_the_call_is_settled_after_the_thaw`).
  - If 10b turns red there, the row's heartbeat part is met.
  - If it stays green, the row stays PARTLY. A test with a living but silent agent process, whose call must end by the heartbeat timeout and be settled, is then owed before the S04 gate. This is the gap of S03-SEC-64 (46.6).
- **Row 11: accepted for the specification.**
  - Row 11 is not a MUT row. Its corpus has 25 variants in `_s04_hostile.py` (I counted them).
  - `test_s04_answers.py` line 51 pins `len(set(texts)) == len(texts) >= 25`.
  - The FI tests of the row are in `test_s04_call.py` and `test_s04_goal.py`. The row is met when they pass in the FI s04 gate run on `last`.
- **Row 13: not accepted yet.** QA reports `test_a_change_after_the_decision_stops_the_tool` over both tools. 13a, 13b, 13b2 and the state read outside the transaction wait for my runs.
- **SPEND-03: not accepted yet.** QA reports that `{` gets 429 while the day is closed and 422 after it opens. S03a, S03a2 and S03b wait for my repeat.
- **SPEND-05: not accepted yet.**
  - QA's fixed `now()` in the throwaway database is accepted on the conditions of 46.3.
  - QA reports that the wider false clock catches my `__import__` form.
  - S05 and S05b wait for my repeat.

### 47.4 SR-151, F1, F2, N41-1 and the low notes

- **SR-151: fixed and checked; closed when the hosted run on the pushed head is green in suites (usage) and in the S03 gate.**
  - The fix is `a4_ledger_race.patch` 502866ee…. I checked it in my own copy `copy3-sr151`:
    - the new file: 37 passed, with 0 false conflicts in 12,000 attempts while the indexes refused 102 rows;
    - the whole usage suite: 236 passed;
    - the old code: 24 failed, 121 false conflicts in 12,000;
    - "re-read dropped, retry kept": 6 failed, at the other-zone tests.
  - One retry per index (at most three attempts) is accepted, because no role may delete a counter.
  - No retry runs under the month lock. The lock order is goal, day, month everywhere. A deadlock, if it ever comes, is raised and ends in a rollback and a new try, never in a pause.
  - READ COMMITTED is not enforced. Under a stricter level the retry fails with a serialization error, which is safe. A test that pins the level is a low note.
- **F1: closed.**
  - `apps/workers/tests/test_monitor_s04_db.py::test_the_monitor_reports_a_budget_pause_without_a_state_to_go_back_to` is in `last` (b0305af8…).
  - It asserts the code FINDINGS with `budget_pause_state_invalid` in the monitor's own output.
  - It passed in the early workers run, which counts for `last` (47.1).
- **F2: closed.**
  - `packages/orchestrator/tests/test_plan_workflow_db.py` line 223 (77ebb90c…) now asserts `len(charged) == 6 and charged[0] == 0 and used == sum(charged) > 0`. It can fail.
  - It passed in the early orchestrator run.
- **N41-1: closed.**
  - `apps/workers/tests/test_frozen_stop_db.py` (0bd1665c…) asserts in its `not_started` branch that the tenant's `spend_days` sum is 0 (line 247).
  - The file passed whole in the early workers run.
- **The low notes:**
  - N3 is met: `test_s03_source_checks.py` lists `demo-s04`.
  - N6 is met: `test_plan_money_db.py` writes `spend_months` with a `WHERE`.
  - N9 is met: `test_local_stack_guard.py` has `pytestmark`.
  - N1, N2, N4, N5 and N8 I have not checked again against the final files. A8's patch for N1, N2, N5, N6 and N8 is in `last`, and I had read it whole without objection (45.6). They stay notes and do not block.
  - N41-2 stays low.
  - SR-152 stays low, due before the first adapter that is not the mock.
  - New low note: a test that pins READ COMMITTED on the app engine (SR-151).

### 47.5 W8/W11 on 30 December

`test_w8_w11_no_goal_is_lost_and_no_effect_is_repeated` was red four times locally on 30 December, each time with "used, paid or done twice".

| When | Where | Cause |
|---|---|---|
| 15:15 UTC | QA | **not proven**; the database is gone |
| 15:33 UTC | QA, the first red after the new check | **not proven**; no log of the goal's times |
| 15:38 UTC | QA | **proven**, by `qa_s04/evidence/w8_twice_proof.log` (8ded3efa…) |
| trial of FI s03 on `early2` | ad24 | **not proven** ("same symptom, not proven", QA's finding in `ad24/runs/third/summary.txt`) |

The proven cause of 15:38 is in the test's helper `calls_are_lost`, not in the product:
- it moved a goal back three times by 151 s for a call that was answered but not yet settled;
- the tool request of that call was then older than 450 s and never ran, as N4-39 requires;
- the step was asked again, and both calls were paid.

The fix is in `_s04_stage.py` (8f1eed44…), on the conditions I gave QA: it moves only a claimed call without an answer and without a settlement, and it counts what it moved. The check `_answers_used_once` excuses only case 1, a `pre_dispatch` deny for that run. QA reports 5 of 5 runs green with both fixes, and ten more are running; these are QA's runs.

Separately, the hosted red of run 52761903225 had another symptom, `budget_pause_overdue`. It fits SR-151, but is not proven for that run (46.9).

For the S04 gate:
- W8/W11 must be green in the FI s03 gate run on `last`.
- QA's further runs count only with their log hashes.
- If "paid twice" comes again and is not case 1, the gate stops until the cause is shown.
- The three unproven reds stay unproven. They are not counted as explained by the 15:38 cause.

### 47.6 What stays open

- My repeats of 47.2 on `last`, in a slot from ad24b835185b6cade; then the rulings of 47.3.
- The gate runs on `last`, read against the pins (47.1 point 5), and point 6 before the push.
- QA's answer on the green mutation in `test_a_late_attempt_finds_it_done[use_run]`.
- The hosted run of the pushed head, read whole under 25.2 and 45.4, which also closes SR-151.

The human approval on GitHub is the owner's, and nothing here replaces it.

## 48. Rule 6 on the final copy, the rows, SR-151, run 52819153227 and the fourth commit (2026-12-30)

This section closes the open points of 47.6 and rules on the fourth commit. Results are mine unless the text names another agent.

### 48.1 Where the repeats ran

- **Copy:** my own copy `ad24/final/last-rev` of `last` (1e0df8d, last.all.sha256 d097d69d…).
  - `verify.sh` said "ok" before and after each series on `last`.
  - For 48.6 I applied QA's patch to this copy and took it out afterwards.
- **Stacks:**
  - The FI runs used my own FI stack `revenueos-fi-rev`.
  - The package suites used their own throwaway stacks `revenueos-s04a6-*`, which are gone: 0 containers, 0 volumes.
- **Harness:** `s03review/mut/bin/runrev.py` applied each mutation and restored the file, then checked its hash. The logs are in `s03review/mut/runs-rev/`; each log hash below is its first 8 hex characters.
- **Fault runs:** none in the main tree. `tests/failure_injection/record.jsonl` was removed after every series.
- **Control of unchanged code:**
  - The red tests below are green in the hosted run on `4d4a557` (48.4), whose product files equal `last` (47.1).
  - The package files have a control of my own: agents `test_call_model_db.py` 188 passed, orchestrator `test_plan_money_db.py` 39 passed (54fca5a0).

### 48.2 The repeats on `last`, and what survived

**Red, as they should be:**

| Mutation | Result | Log |
|---|---|---|
| 03a a transaction during the call | 1 failed | 73f1606d |
| 03b the DSN in the context | 1 failed | d8f52df6 |
| 04a the whole goal row | 1 failed | 30d55bf8 |
| 04b the goal text to the specialist | 1 failed | 9192cae4 |
| 05c-fi a second patch name | 1 error, HISTSCAN: "a marker that is not the one of a patch" | ae0c6426 |
| 10c a stop charged zero | 1 failed | dea33fd7 |
| 10d settle at once | 1 failed | 8220e058 |
| 10e stop on a Temporal cancel | 1 failed | a182f253 |
| 10f a reservation for a closed goal | 1 failed | f4f599ba |
| 12b the task not bound | 1 failed | 70fa165b |
| 12e no record on allow | 1 failed | 8cacc66c |
| 13a the tenant not locked | 1 failed | d3824821 |
| 13b no `pre_dispatch` for one tool (green on `0cc604e`) | 1 failed | ba196dc5 |
| 13b2 no `pre_dispatch` for the other tool | 1 failed | a85b6808 |
| 16 no counter locks | 1 failed | 112e3a8c |
| S01a a call without a claim | 1 failed | f54fc236 |
| S01b an `unknown` run released | 1 failed | c531e35f |
| S02a clamp | 1 failed | 68dfc847 |
| S02b `<` for `<=` | 1 failed | b3183bfa |
| S03a 422 before 429 (green on `0cc604e`) | 1 failed | f03fe0f2 |
| S03a2 validation before 429 | 1 failed | 92731369 |
| S03b the cap name in the details | 1 failed | 2cad2a85 |
| S04c the agent resumes past all guards | 1 failed | 465aac59 |
| S05 the worker clock (green on `0cc604e`) | 1 failed | 26997cc2 |
| S05b the worker clock, imported | 1 failed | 5e006371 |
| S06 the UTC day | 1 failed | bd3be257 |
| 18a end at S06 | 16 failed | 25db7c25 |
| 18b end at S04 | 61 failed | c3fe471a |
| 01d an SDK in `uv.lock` | `check_model_sdk` 1 finding | 0de68aae |
| 01a an adapter by a variable (`REVENUEOS_MODEL_` taken out of the refused prefixes) | 7 failed: the provider-setting test for all six processes, and the settings test | f7be9448 |
| 01e the record setting accepted in profile `local` | 1 failed: `test_the_settings_of_the_mock_are_for_the_profile_test_only` | 97b8e6fd |
| SPEND-01 monitor: `cost_overrun` taken out | 1 failed | cf21afe3 |
| SPEND-04 monitor: `budget_pause_overdue` taken out | 1 failed | c6088bd3 |
| SPEND-04 resume after the 7 days (the `due` branch removed) | 1 failed | d824baad |

**Green in the first FI run, and what followed:**

- **10b, the periodic heartbeat removed** (`call_model.py` line 326). It was green on `test_s04_call.py`, `test_s04_goal.py` and `test_s04_kill.py`, each whole: 64 passed (ff1b3838).
  - The silent test stops the process so early that the start heartbeat covers it.
  - `len(beats) >= 4` was met by two calls times two fixed beats.
  - This was the one real gap of the series. QA's fourth commit closes it (48.6).
- **09b, a second plan row: equivalent.** It was green, with 4 passed (ad38c63e).
  - What stops the second row is `next_step` under the goal lock. A plan is due only while the status is `planning`, and storing the plan leaves `planning` in the same transaction.
  - QA's test shows the repeated `use_run` getting `nothing_due`.
  - **Correction:** in a message to the coordinator I had put this down to the operation key. The key is a second guard behind the status check. 17b below shows that the key is tested in its own right.
- **17b, the plan stored without its key.** Green on `test_s04_kill.py` whole: 19 passed (c5318a76).
  - The code was reached: it is on the path of every accepted plan. That file read no keys.
  - Red in the tests that read the key (`test_s04_plan_cost.py` and `test_s03_kill.py::test_a_late_attempt_finds_it_done`), 10 failed (eb0874c4). Also red in `packages/orchestrator/tests/test_plan_money_db.py`, 6 failed (5f5808d2).
  - Not a gap.
- **05a, the prompt in two extra log fields.** Green on row 05's FI tests and `test_s04_processes.py` whole: 18 passed (a8db50f8).
  - The code was reached on every call. The workers' formatter (`jsonlog.py`) writes only `LOG_FIELDS`, so the text never reached an output. That is the product's control, and at the output the mutation is equivalent.
  - Red before the formatter: `test_call_model_db.py::test_no_text_gets_out`, 5 failed (801bca8f).
  - The forms that pass the formatter are red as well:

| Form | FI | agents |
|---|---|---|
| 05a2, the prompt in `msg` | 3 failed and 4 errors, SINKS "an output holds … the marker" (5acaf9bc) | 7 failed (0b3f8e4f) |
| 05a3, the prompt in the allowed field `finding` | 4 failed and 4 errors (e6772248) | 7 failed (762cdcee) |

  - Not a gap.

**What survived on `last`:** 10b, which the fourth commit closes, and 09b, which is equivalent.

**Not run by me:**
- 10b against `apps/workers/tests/test_frozen_stop_db.py` (QA's new goal test decides it, 48.6);
- 01a and 01e in the workers suite (the FI tests start the real processes);
- a whole FI s04 run with QA's final files (48.6).

### 48.3 The rows

- **Row 01: accepted.**
  - (a) the adapter by a variable is red (01a);
  - (b) the SDK in the lock is red (01d), as were the import and the outbound call earlier (01b, 01c, 47.2);
  - (c) is `test_a_full_planning_run_connects_to_nothing_else`, green in the hosted S04 run;
  - (d) the record setting in profile `local` is red at the refusal (01e).
- **Row 04: accepted.** 04a and 04b are red. The planted control with ten values is in the hosted green run.
- **Row 05: accepted.**
  - "No tracing" holds (46.3).
  - The prompt in the log is red in every form that reaches an output, and before the formatter.
  - 05c-fi is red.
  - "The answer as the activity's result" is covered by `test_temporal_holds_ids_and_codes_only` and HISTSCAN, green in the hosted run.
- **Row 10: accepted on the fourth commit.** 10c, 10d, 10e and 10f are red. The heartbeat part is red against QA's new files (48.6).
- **Row 13: accepted.** 13a, 13b and 13b2 are red. "The state read outside the transaction" is 03a, which is red.
- **Row 17: accepted.**
  - The kills at each point are in the hosted S04 run, which has 19 kill tests.
  - "Store the plan without its operation key" is red (17b, 48.2 and 48.6).
  - "Release the reservation in a `finally`" is S01b, an `unknown` run released, which is red.
- **SPEND-03: accepted.** S03a, S03a2 and S03b are red.
- **SPEND-05: accepted.** S05 and S05b are red.
- **SPEND-01 and SPEND-04, the monitor parts: met.** Both findings are red when taken out. The resume after the 7 days is red.

### 48.4 Hosted run 52819153227 on 4d4a557

Read whole under 25.2 and 45.4.

**The run:** event `workflow_dispatch`, branch `claude/loving-feynman-dqvv4d`, head `4d4a557ee434e5f4dc92132618b3181a3d2dde23`. All 13 jobs are success. The logs are in `scratchpad/hosted3/`.

**The gate jobs:**

| Job | Result |
|---|---|
| S03 gate (163500163417, log e4c2c811) | 101 collected, 101 passed in 34:37 (activities 12, kill 35, monitor 8, processes 16, relay 30). `check-gate-report` OK with 0 skipped and 0 excluded; `probe_roles_remaining=0`; the stack removed; RESULT PASS |
| S04 gate (163500163576, log a028b0a7) | 295 passed in 30:09, every module at its pin. Check OK, teardown complete, PASS |
| gate-s01 | 3639 passed, exactly the 3 exclusions; PASS |
| FI base | 197; PASS |
| A-07 | 14; PASS |

**The suites:**

| Suite | Passed | Superuser audit |
|---|---|---|
| workers | 469 | 0 violations |
| orchestrator | 473 | 0 violations |
| agents part | usage 236, policy 258, agents 396; the QA suite in dev mode 2758, with 1477 skipped (gate mode is gate-s01) | 0 violations |
| database | contracts 2695, persistence 705, api 1286 | 0 violations |

**The rest:** the CI-rows job passed 1804. The secret scan, the dependency audit and the digest-pinned job are success.

### 48.5 SR-151 closed, and W8/W11

**SR-151 is closed.**
- The fix (`ledger.py` a8c50761…, `test_ledger_first_row_db.py` 38f32256…) is in `4d4a557`.
- The hosted usage suite is green with 236.
- The S03 gate is green, with W8/W11 among the 35 kill tests.
- My own checks are in 47.4.
- The low note "a test that pins READ COMMITTED" stays.

**W8/W11: the conditions of 47.5 are met.**
- W8/W11 is green in the hosted S03 gate.
- QA's ten repeats on a copy of `last` are all green (`qa_s04/evidence/ten2.out` 7f79038c…, with each log hashed there). One run was excused under case 1: repeat 2, `task:1:1`, `goal_not_active`. These ten are QA's runs.
- The three unproven reds stay unproven.

**The late `use_run` mutation** is red 3 of 3 with the product's own 12 s hold (QA, `mutp_21.log` 98584be5…). QA's earlier green came from a 25 s hold of its own. What ends an attempt at 25 s stays a low note.

### 48.6 The fourth commit and its pins

**The patch.** QA's `handover4c/fourth_c.patch` (047f372e…, `files.sha256` fb8baf8f…) touches seven test files and no product file.
- I compared the lists myself: against `fourth_b` (7c5afe63…, `files.sha256` a044944f…), only `test_s04_call.py` differs, 4fb744a2… → f17a5531…. That change adds paths to the prompt-and-answer test; the number of tests is the same.
- The `fourth_b` folder is gone. I had applied `fourth_b` to my copy, so the b files were what I ran first. I then built `fourth_c`'s `test_s04_call.py` from the main tree's file and the patch's hunk, checked that it hashes to f17a5531…, and ran the call file again.
- At the start of the c runs, all seven files in my copy matched `fourth_c`'s `files.sha256`.

**My runs against the final files** (FI stack `revenueos-fi-rev`; the mutations on `last`'s product):

| Run | Files | Result | Log |
|---|---|---|---|
| control, no mutation | call (c) whole | 22 passed | 00a688b6 |
| 10b, no periodic heartbeat | call (c) whole | 1 failed: `test_only_an_orderly_stop_ends_a_call_from_outside`, "cancel: heartbeats while the model worked: [1, 1, 1]" | 15bb9823 |
| 10b | goal, call (b) and kill, each whole | 2 failed, 67 passed: `test_a_living_agent_may_work_longer_than_the_heartbeat_limit` ("not within 60 s: the long call has its settlement") and the call test above | 0970bb6b |
| 05a, the prompt in fields that the formatter drops | `test_s04_call.py::test_no_log_record_holds_the_prompt_or_the_answer` (c) | 1 failed | 2678ddb4 |
| 05a3, the prompt in `finding` | the same test (c) | 1 failed | 88258a41 |
| 05a | the call test (b) and `test_no_log_line_holds_a_text_at_any_level` (three cases) | 4 failed: the records hold `asked` | 622ee023 |
| 17b, the plan without its key | kill whole and `test_a_plan_that_is_looked_at_again_stops_at_its_key` | 17 failed, 3 passed: 16 kill tests (operation keys after the kill) and the new plan_cost test | c31cec8f |

- Goal, kill, plan_cost and processes are the same in b and c, so their runs above count for c.
- QA's whole runs on the final files are QA's: call 22 (`next4_call.log` 7ed889d1…), goal 28, kill 19, plan_cost 36 and processes 15. So are QA's further mutations: the prompt at DEBUG, an error's text in a field, the key ignored, no heartbeat limit, and the record lying anywhere (`next3_mut.txt` to `next6_mut.txt`).
- QA reports that one of them was green at first, "an error's text in a field", and that it added the missing case. That change is the b → c difference.
- I did not run a whole FI s04 run with the final files. The hosted S04 job of the new head is that run (48.7).

**Rulings**
- **10b is closed.** Both new checks turn red when the periodic heartbeat is taken out. Row 10 is accepted (48.3).
- **The cases for 17b and 05a in the failure-injection files** are not owed for a gap, because the other suites caught both (48.2). They are accepted as a strengthening. The plan_cost test reaches the key by putting the goal back to `planning` and patching `next_step`. Its docstring says that the product stops earlier, at `next_step`.
- **The settings test** now puts the record file in `/var/tmp`, outside `gettempdir()`, and checks that nothing is left behind. This closes the low note of 47.1. `/var/tmp` is hard-coded; a runner without it would make the test error, which fails closed.
- **The known limit** is named in the files: the records of libraries, whose text the formatter withholds.

**Pins: approved for `fourth_c`.**
- test_s04_goal.py 24 → 28, test_s04_call.py 21 → 22, test_s04_plan_cost.py 35 → 36.
- kill 19 and processes 15 unchanged.
- s04 is 295 + 4 + 1 + 1 = 301. Base 197 and s03 101 are unchanged, so together 599. S01 3639 is unchanged.
- `check_gate_report.py` (c3525998…) and `FI_S04_SHAPE` in `test_gate_report.py` (caea9d3d…) agree, and so does the sum assertion.
- The pins count only through the hosted S04 job of the new head, showing exactly these module counts.
- My approval of 296/594 (to ad24 and the coordinator) has lapsed.

**The commit text** (`scratchpad/fourth_msg.txt`), checked against my runs. I sent these corrections to the coordinator:
1. "One turned no crash test red" is too narrow. 10b turned no failure-injection test red in test_s04_call, test_s04_goal and test_s04_kill, each whole.
2. "20" needs its unit: "20 s".
3. 17b was caught by other failure-injection tests and by the orchestrator suite. 05a was caught by the agents suite, before the formatter. Both are now red in the failure-injection files too (above).

I checked the final text once more (`fourth_msg.txt`, sha256 b6246e68…). Items 1 to 3 are in it, and each of its sentences agrees with my runs in this section.

**Teardown.**
- My copy is back on `last`. The seven files were restored from the main tree, and all matched their earlier hashes (`s03review/mut/pre4.sha256`).
- `verify.sh` says "ok".
- `revenueos-fi-rev` is down: 0 containers, 0 volumes, and no `s04a6` stack is left.
- There is no `record.jsonl`.

### 48.7 What still counts for the new head

The fourth commit changes seven test files and no product file.
- My runs of 48.2 count for the new head where their test files are unchanged. 05a, 10b and 17b were run again against the new files (48.6).
- Hosted run 52819153227 counts for every job whose files the commit leaves alone: S03, gate-s01, FI base, A-07, the suites, the secret scan and the audit.
- The S04 gate and the CI-rows job count only from the hosted run of the new head. That run must show 301, with goal 28, call 22 and plan_cost 36.
- ad24's local runs on `last` and `4d4a557` (47.1) count as before, except FI s04.
- The verdict for the gate comes after the hosted run of the new head, read whole. The human approval on GitHub is the owner's, and nothing here replaces it.

### 48.8 What stays open

- The hosted run of the fourth commit's head, read whole.
- The low notes:
  - READ COMMITTED (SR-151);
  - what ends an attempt at 25 s;
  - `/var/tmp` hard-coded in the settings test (it fails closed);
  - QA's `next3_mut.txt` was empty when I first read it; QA's later list names it with 5339aa19…;
  - SR-152 stays low;
  - N1, N2, N4, N5 and N8 are not re-checked (47.4).

## 49. Run 52843580509, the W4b red, the EXIT rows on 97fd4ef, the fifth commit and the verdict (2026-12-30)

### 49.1 Hosted run 52843580509 on 97fd4ef, read whole

I read the run whole under 25.2 and 45.4: event `workflow_dispatch`, branch `claude/loving-feynman-dqvv4d`, head `97fd4ef5d6137f32b1885a44e8992363313ec72d`. **12 of 13 jobs are success. The S03 gate is red.** The job logs are in `scratchpad/hosted5/` (the S03 log is also `hosted4/s03.log`, fcf655c8).

**The red job, S03 gate** (job 163583125324, log fcf655c8):
- commit 97fd4ef, `RUNNER_ENVIRONMENT=github-hosted`;
- 101 collected, **1 failed, 100 passed** in 29:31;
- the failing test is `test_s03_kill.py::test_w4b_the_server_loses_everything`, line 152: the monitor's `missing_workflow` findings name two of the three goals, and `01a2c8e0-caec-7e3c-bd0c-127b8a989fa8` is left out;
- `check-gate-report` refused it with 5 problems: the failure, the module floor 34 against 35, the total 100 below 101, and the summary line;
- the probe roles are 0 and the stack was removed. RESULT FAIL.

**The green jobs:**

| Job | Result |
|---|---|
| S04 gate (163583125140, log d5301487) | 301 collected, **301 passed** in 34:36. Every module is at its pin: budget 18, call 22, gateway 28, goal 28, kill 19, money 55, monitor 6, plan_cost 36, processes 15, schema 74. Check OK, teardown complete, PASS. The job took 35:26 of its 60 minutes |
| gate-s01 (5cb6e4ad) | 3639 passed with exactly the 3 exclusions; superuser audit 0 violations; PASS |
| FI base (36642d29) | 197; PASS |
| A-07 (a91b758c) | 14; superuser audit 0 violations; PASS |
| CI rows (00dcc965) | 1804 passed |

**The suites**, each with 0 superuser-audit violations:

| Suite | Passed |
|---|---|
| workers | 469 |
| orchestrator | 473 |
| database | contracts 2695, persistence 705, api 1286 |
| agents part | usage 236, policy 258, agents 396; the QA suite in dev mode 2758, with 1483 skipped |

The 1483 skipped is 6 more than on 4d4a557. In dev mode, the new failure-injection tests are collected and skipped, and they run in the gates.

**The rest:** the secret scan, the dependency audit and the digest-pinned job are success.

**What the run gives:**
- The S04 gate and its new pins are proven on 97fd4ef.
- The S03 gate is not passed.
- By SR-147, nothing more goes on top until the cause is known and fixed.

### 49.2 The W4b red: cause and ruling

**Does a real goal stay without a workflow for good? No.** I read `_GOALS` and `_repair` in `monitor.py`, the relay, and its one consumer.
- While a goal has an event that is unpublished or quarantined, `startable` is false (`monitor.py` lines 119–121). The monitor leaves such a goal to the relay, and checks the condition again as late as possible (D-59).
- The consumer `workflow_starter` delivers every goal event with signal-with-start (`consumer.py`, from line 140). When the relay delivers the waiting event, it starts the lost workflow itself. After that the event is published, and the next monitor round also sees the goal as startable.
- An event that cannot be delivered is quarantined after its bounded attempts. The relay reports `event_quarantined`, and the monitor reports the event as held once it passes the waiting limit (`held_events`, line 317).
- So the goal is started by the relay, or started by the monitor, or reported. It is not lost without a trace.

**Why the test was red.**
- `_first_step` waits only until the operation `used:plan:1` is stored. The `goal.plan_accepted` event is committed in the same transaction and may still be unpublished.
- After goals 1 and 2, the loop still waits for the next goal's plan, which gives the relay time to deliver. Nothing waits after the third goal, and `end_all()` kills the relay at once.
- The goal left out has the highest UUIDv7 of the three, so it is the last one in the loop.
- **QA's proof by forced order (QA's runs, not mine):** with a relay that holds the last event for 3 s, the old test is red 2 of 2 with the same assertion. Each time, the goal left out is exactly the one whose event waits.
- The hosted log holds neither the outbox rows nor the report. **For run 52843580509 itself, the cause is therefore the likely one, not a proven one.**

**Ruling: a fault of the test, not of the product. No SR number.**
- The product does what the design asks.
- The fifth commit fixes the test and adds the case that forces this order (49.7). If that case ever shows a goal without a workflow after the relay is back, or an event that was published while its goal was left out, SR-153 opens.
- QA found the same gap in `test_s04_kill.py::test_a_workflow_that_is_terminated_during_a_call`. It is fixed in the same commit.

### 49.3 The EXIT rows on 97fd4ef (test list §7 rule 9)

My own re-run on the committed SHA, without any mutation.

**Setup:**
- A clean clone of `97fd4ef5d6137f32b1885a44e8992363313ec72d` (`git clone --no-local`, then a checkout at the SHA).
- `git status` showed only the stack name in `run-with-env.sh`, changed as `take.sh` does it. `infra/local/.env` is a copy of `.env.example`.
- `make bootstrap`, then my own FI stack `revenueos-fi-exit`.

**Tests:** every test that the evidence map ties to the eleven EXIT rows: 01, 06, 07, 08, 12, 13, 15, 16, 17, SPEND-01 and SPEND-02. `test_s03_kill.py`, `test_s04_goal.py`, `test_s04_kill.py` and `test_s04_plan_cost.py` ran whole.

| Part | Result | Log |
|---|---|---|
| Failure injection | 284 collected, **284 passed** in 56:31, 0 skipped. s03_kill 35 (W4b green in this run), s03_schema 2, budget 2, call 6, gateway 27, goal 28, kill 19, money 45, monitor 2, plan_cost 36, processes 9, schema 73 | 41e5d1e5 |
| The rows' unit, CI and security tests | 575 passed, 2 skipped. `test_rls.py::test_rls_catalog` and `test_s03_schema.py::test_catalog_after_0005_is_exactly_the_reviewed_one` need the API and the inspector | 020f2bc3 |
| Those two, on the FI stack | **2 passed** | 2f0b3cc5 |

- The logs are in `s03review/exit/`.
- The stack is down: 0 containers, 0 volumes.
- This run counts for the new head for every file the fifth commit leaves unchanged. I re-ran `test_s03_kill.py` and `test_s04_kill.py` whole for the new head (49.7).

### 49.4 Correction of 48.7

48.7 counted gate-s01 among the jobs whose files the fourth commit left alone. That was wrong. gate-s01 collects `tests/ci`, and the fourth commit changed `check_gate_report.py` and `test_gate_report.py` there. So gate-s01 counts from the hosted run of a head that holds those files: 3639 on 97fd4ef (49.1). It counts for the fifth head only if the fifth commit leaves `tests/ci` alone, which it does not (the pins). So it counts from that head's run.

### 49.5 S04 files that only their author has read

I compared the 258 files that S04 changed outside `docs/` (git diff 3b026a0..97fd4ef) with the paths and file names in this review. 26 are named nowhere. I have now read the S04 diff of each of these 26, and I have no objection. The ones that matter for security:
- `tests/ci/check_no_outbound.py`: now also searches `packages/agents`, `policy` and `usage`.
- `infra/local/gate-s01.sh`, `gate-a07.sh`, `demo-s01.sh` and `demo-s02.sh`: the s04 operator steps, and the inspector scan of the new packages.
- `packages/contracts/src/revenueos_contracts/jcs.py`: `check_json_depth` with a limit. Its only caller with another limit is `agent_answers.py`, with `MAX_ANSWER_DEPTH`.
- `event_page.py`: four new goal event types.
- `packages/contracts/tests/test_agent_answers.py`: 331 lines, read whole.
- The rest: import tests, `py.typed`, port changes, `export_schemas.py`, and small contract-test changes.

**Limit of this check:** it goes by names. A file named in this review was read by me, but a name alone is not proof that every line of it was read.

### 49.6 The low notes

| Note | Status |
|---|---|
| READ COMMITTED (SR-151) | **closed**. `test_s04_call.py::test_every_transaction_is_read_committed` asks both engines inside the product's own transactions. It is green in the hosted S04 job and in my EXIT run |
| What ends an attempt at 25 s | open, low. It is outside the product's 12 s hold |
| `/var/tmp` hard-coded in the settings test | open, low. It fails closed |
| SR-152 | open, low. Due before the first adapter that is not the mock |
| N41-2 | open, low |
| N1, N2, N4, N5, N8 | not re-checked (47.4). They do not block |

**None of the open notes blocks the S04 gate.** Each is either outside the product's behaviour, or fails closed, or is due later.

### 49.7 The fifth commit

**The patch.** QA's `handover5/fifth.patch` (264c9aa7…, `files.sha256` e7f2fd94…) changes four test files and no product file:
- `test_s03_kill.py` 461fd89e…;
- `test_s04_kill.py` be4b42cd…;
- `check_gate_report.py` c66c083b…;
- `test_gate_report.py` c27a01d7….

I read it whole and accept it.
- `test_w4b_the_server_loses_everything` now waits until every event is delivered. It also checks that the work was not already over before the loss.
- The new `test_w4b_a_goal_with_a_waiting_event_is_left_to_the_relay` forces the worst order. The relay is killed by SIGKILL after it claims the last event of one goal and before it delivers it; then the server loses everything.
  - Two monitor rounds leave out exactly that goal, and both report `waiting_too_long` for exactly that event.
  - When the relay is back, every goal has one workflow with one run, and no step is done again.
- `test_s04_kill.py::test_a_workflow_that_is_terminated_during_a_call` gets the same wait.

**Pins: approved.** `test_s03_kill.py` 35 → 36, so s03 is 102 and the total is 600.
- s04 301, base 197 and S01 3639 are unchanged.
- `FI_PARTS`, `FI_MIN_PASSED`, `FI_S03_SHAPE` and the sum assertion (102) agree.
- They count only through the hosted S03 job of the new head.

**The new head and my runs.**
- The coordinator pushed `83a5f74b9a21b7bfa48b39298f51a312f422e5ec`, which is 97fd4ef plus this patch.
- My clone of 97fd4ef with the patch applied has the same 767 tracked files as the coordinator's list `scratchpad/fifth.all`, except the stack name in `run-with-env.sh`.
- I also fetched 83a5f74 into the clone: `git diff --stat` against the working tree shows only that line.
- So these runs, on my own stack `revenueos-fi-exit`, count for 83a5f74:

| Run | Result | Log |
|---|---|---|
| `test_s03_kill.py` whole | 36 passed in 22:41 | 8ac9836c |
| `test_s04_kill.py` whole | 19 passed in 10:43 | 62713c66 |
| mutation: the `NOT EXISTS (… published_at IS NULL OR quarantined_at IS NOT NULL)` clause taken out of `startable` | red in the new case: the monitor also started the goal whose version-3 event still waited. The old W4b stays green, because it now waits for the delivery | ca513822 |

- `monitor.py` was restored (949ca8bd…). The stack is down: 0 containers, 0 volumes.

**QA's evidence (QA's runs, not mine):**
- the forced order, red 2 of 2 on the old file, with the goal left out each time being the one whose event waited;
- ten of ten repeats green without a plugin (`qa_s04/plan10.out` 2c001999…);
- the sweep with every event 1 s late: S03 88 passed, S04 68 passed (`sweep_s04.log` fd611ad3…).

**SR-147** did not stand in the way of this push: the commit changes test files and pins only. This is the coordinator's reading, and I accept it.

**The commit text** agrees with the patch and with my reading. My one precision is in it: the hold was on the last event of each goal.

### 49.8 The hosted run of the fifth head, and the verdict

**Hosted run 52860027392 on 83a5f74, read whole** under 25.2 and 45.4.
- Event `workflow_dispatch`, branch `claude/loving-feynman-dqvv4d`, head `83a5f74b9a21b7bfa48b39298f51a312f422e5ec`.
- **13 of 13 jobs success.** The job logs are in `scratchpad/hosted6/`.

**Gates**

| Gate | Result |
|---|---|
| S03 (job 163638903862, log 36d6589f) | Commit 83a5f74, `RUNNER_ENVIRONMENT=github-hosted`. 102 collected, **102 passed** in 34:41: activities 12, kill 36, monitor 8, processes 16, relay 30. Both W4b tests passed, and so did the terminated-workflow test of S04. `check-gate-report` OK, with 0 skipped and 0 excluded. `probe_roles_remaining=0`, the stack was removed, PASS |
| S04 (job 163638903659, log a24779df) | 301 collected, **301 passed** in 35:43. Every module is at its pin: budget 18, call 22, gateway 28, goal 28, kill 19, money 55, monitor 6, plan_cost 36, processes 15, schema 74. Check OK, teardown complete, PASS. The job took 36:33 of its 60 minutes |
| gate-s01 (ad2f94b2) | 3639 passed, exactly the 3 exclusions. Superuser audit 0 violations. PASS |
| FI base (af055d93) | 197; PASS |
| A-07 (71ecf8f7) | 14; superuser audit 0 violations; PASS |

The failure-injection total is 197 + 102 + 301 = 600, as pinned.

**Suites**, each with 0 superuser-audit violations:

| Suite | Passed |
|---|---|
| workers | 469 |
| orchestrator | 473 |
| database | contracts 2695, persistence 705, api 1286 |
| agents part | usage 236, policy 258, agents 396; the QA suite in dev mode 2758, with 1484 skipped (the gates run these in gate mode) |

**Other jobs**
- The CI-rows job: 1804 passed.
- The secret scan: history has 12 findings, all in the baseline, 0 new; the working tree is clean; PASS.
- The dependency audit: no known vulnerabilities.
- The digest-pinned job: success.

**What counts for 83a5f74**
- This hosted run, for every job.
- My EXIT re-run on 97fd4ef (49.3), for every file that the fifth commit leaves unchanged.
- My whole runs of both kill files and the mutation (49.7), for the two changed test files.
- My rule-6 runs on `last` and against the final test files (48.2, 48.6), because no product file has changed since `last`.

**Verdict of the security reviewer: S04 passes from the security side.** I recommend that the owner approve the S04 gate. My conditions and limits:
1. **The human gate is the owner's.** Under the rule "No stage advances without the human gate" (`AGENTS.md`), this verdict does not replace the owner's decision in `docs/evidence/S04_GATE.md` or the approval on GitHub. Nothing is merged to `main` before the owner's approving review on GitHub, on exactly the last pushed commit, with all jobs green. After that review the agent account may do the merge itself, as the owner's ruling in `S02_GATE.md` §12 ("Who merges") records and as S02 and S03 were merged. This is no new condition.
2. **Test list §7 rule 9** asks the gate evidence to state:
   - the no-egress sink count;
   - the canary scan of `MOCKLOG` and `SINKS`;
   - the ledger sums after rows 16 and 17;
   - the monitor's `--once` after row 17;
   - the read-back of the required checks on `main` (SR-132).
   The first four are in the tests that passed above. Stating them, and the read-back, is for the gate record, which I have not read yet. I read it when the coordinator sends me the head of the documents commit.
3. **The S01 exclusion** of the three upload-size tests stays valid and ends with the gate record of S05 or G5 (D-67, test list §7 rule 2). It is EXCLUDED, never passed, and the system's own size limit is tested in every gate (row 18).
4. **No open finding blocks the gate.**
   - Of the findings this review opened, SR-133 to SR-152, all are closed except two lows: SR-137, accepted for S04 and due with the real adapter (row S04-SEC-20), and SR-152.
   - SR-153 is not opened (49.2).
   - SR-132, from S03, needs the read-back of the required checks on `main` or the owner's ruling. It is due before the S04 merge (test list §8 item 10), not before the gate.
   - The open low notes of 49.6 do not block.
5. **What stays assurance of a weaker kind, said plainly:**
   - The cause of the W4b red in run 52843580509 is likely, not proven for that run (49.2).
   - QA's repeats and sweeps are QA's runs.
   - The check of 49.5 is by names.
   - The 2 skips in my local EXIT run passed on the FI stack, and the hosted gate-s01 ran them in gate mode.

## 50. SR-153: a suspension can wait without end behind new effects (2026-12-31)

*Text for the first commit after the S04 merge, appended after §49. Nothing above this section changes. It does not change the verdict of §49.*

### 50.1 What was asked, and on what it was run

The S07/S08 review (F-15) found that new `FOR SHARE` locks pass a `FOR UPDATE` that is already waiting. The question: is the same true of the S04 suspension, and is what the S04 records say about suspension still true?

- **Code:** commit `4007ba7`, as a `git archive` copy (tree `86c34cd8…`). The main tree was clean at `4007ba7`.
- **Database:** a throwaway cluster of my own, compose project `revenueos-fi-s03review-s02`, image `postgres:17.12-bookworm` (17.12), 2 cores. It is removed at the end of each run (`down` rc 0). Nothing ran on the local, gate or FI stacks.
- **Schema:** the repository's own `tests/fixtures/s02_scratch.sh`: the operator steps, the real migrations to `0005` and the after-steps. Then the real seed (`revenueos-seed tenants`, owner role).
- **Effects:** the real `lock_goal_for_effect` on the real app engine (`create_app_engine`, `lock_timeout` 5 s per connection). Each effect ran in a `tenant_transaction` with the same `SET LOCAL transaction_timeout = '5s'` that `activities.py` uses. Each effect had its own goal of tenant R, and the effects ran in a loop.
- **Suspension:** the real `seed.set_tenant_status(R, "suspended")` (owner role). As a second form, the same `UPDATE` with `SET LOCAL lock_timeout = '5s'`.
- **Files:** in `scratchpad/s03review/s04lock/`:

| File | sha256 |
|---|---|
| `probe.py` | `0e930b7d…` |
| `probe_fix.py` | `5ce73fee…` |
| `run.sh` | `89adba5f…` |
| `run_fix.sh` | `36f2eeea…` |
| `full.out` (70 runs) | `263e9fd4…` |
| `fix.out` (32 runs) | `3f4bbeda…` |

### 50.2 Which locks, and who suspends

- **The guard** (`effect_guard.py`) locks the goal `FOR UPDATE`, then the tenant row `FOR SHARE`, then reads the rest in a statement of its own. It is called by `activities.py`, `gateway.py` and the ledger. The API takes no lock on `tenants`.
- **The suspension** is `UPDATE tenants SET status = …` (`seed._SET_STATUS`). That is a row lock that conflicts with `FOR SHARE`.
- **Who writes it today:** only the operator command `revenueos-seed set-tenant-status` (owner role; profiles `local` and `test`; only the seeded IDs), or direct SQL by an operator. There is no route. Nothing else in the product writes `tenants`.
- **Time limits:** the owner session had `lock_timeout = 0`, so the command waits without a limit. The app session had 5 s.

### 50.3 How long a suspension waits

These are seconds until the suspension committed. Effects ran back to back, except in the last column. "≥30" means it did not commit within my 30 s limit; it committed only after I stopped the effects.

| Effects at once | 10 ms each | 50 ms each | 10 ms each, 20 ms gap |
|---|---|---|---|
| 1 | 0.04, 0.04, 0.05 | 0.06, 0.07, 0.07 | 0.03, 0.04, 0.04 |
| 4 | 0.08, **8.2**, 0.05 | 1.4, 0.04, 0.26 | 0.05, 0.04, 0.03 |
| 5 | 3.5, 0.7, 2.1 | 2.3, **4.6**, 3.7 | 0.05, 0.05, 0.03 |
| 8 | **15.4, ≥30, ≥30** | **≥30, ≥30, ≥30** | 0.03, 0.24, 0.06 |
| 16 | 7.6, **23.9**, 3.7 | **≥30, ≥30, ≥30** | 1.8, 0.5, 4.7 |
| 32 | **≥30**, 1.2, **≥30** | **≥30, ≥30, ≥30** | **≥30, ≥30, ≥30** |

- While the suspension waited, up to 14,893 effects got their lock and were allowed.
- **`lock_timeout = 5s` does not end the wait.** Of 16 runs, none ended with a lock timeout. Four committed after more than 5 s (11.3, 17.7, 20.5 and 21.4 s), and six reached my limit. Each single wait is short; the sum is not limited.
- A transaction that only takes the locks took 3.9 ms (median) and at most 19 ms.
- **Realistic load today:** one activity worker runs 5 activities at once (`AT_ONCE`), for all tenants together. So at most 5 effects of one tenant run at once. Between two activities of one goal, Temporal adds a round trip; the 20 ms gap is my assumption of that, not a measurement. Under that load, with the 20 ms gap, the wait stayed at 0.05 s or less. Back to back, with 4 or 5 effects at once, it was up to 8.2 s (one run of 4 at 10 ms), so "at most 5 s" is not true even at today's load. From 8 effects at once it can be without end.

### 50.4 Can an effect start after the suspension has committed?

**No.** In all 102 runs:
- 0 effects were allowed after the suspension had committed;
- every later effect was refused with `tenant_not_active`;
- there were 0 errors.

One limit: an effect that took its lock between the commit and the return of the command cannot be told apart in the log. PostgreSQL rules it out, because `FOR SHARE` waits for the `UPDATE` and then sees the new row.

### 50.5 Are the S04 records still true?

- **`S04_GATE.md`, row SR-122** ("A suspension that is committed first is never followed by an effect in the database"): **true as written** (50.4).
- **`S04-ratified.md`:** says nothing about suspension.
- **§49.8 point 4** ("No open finding blocks the gate"): stays true; see 50.6.
- **Not true as written:** S04 design §9.3, "a suspension waits for the running effect (at most 5 s)". That holds for one effect. From 4 effects at once it can be longer, and from 8 it can be without end. The same goes for the docstring of `effect_guard.py`, "one that comes later waits until the effect is committed": it waits until *no* effect holds the row, and new ones keep taking it.

### 50.6 SR-153 (medium, does not block the S04 gate)

**SR-153: a suspension of a tenant can wait without end while effects of that tenant keep running, and `lock_timeout` does not bound it.**

**Why medium:** the suspension is a safety control. Its delay has no upper bound, and the operator command neither ends nor says why it waits.

**Why it does not block the S04 gate:**
1. The gate's statement holds: once the suspension is committed, no effect follows.
2. In S04, no effect leaves the system: the model is the mock, the data is synthetic, and there are no sends.
3. With one activity worker of 5 and a short gap between activities, the measured wait stayed at 0.05 s or less; back to back it reached 8.2 s once, and it always ended.
4. The command never reports a suspension that has not happened; it waits visibly.

**Due:** before the first of these:
- a second activity worker, or more than 5 activities at once;
- any effect that leaves the system (S07);
- a route or screen that suspends.

S07's `platform_lock` stop (F-15 of the S07/S08 review) has the same cause and needs the same correction.

**Correction (tried in my copy only, not repository code):** a fair gate in front of the row lock.
- Effects: between the goal lock and the tenant `FOR SHARE`, take `pg_advisory_xact_lock_shared(N, h)`, where `h` is from the tenant ID.
- The suspension: take `pg_advisory_xact_lock(N, h)` in its own transaction, then the same `UPDATE`.
- Heavyweight locks wait in order, so a new effect waits behind a waiting suspension.
- `N` must not be 5001 (S05). A shared `h` of two tenants only makes one wait briefly for the other.
- The gate must come before the tenant row lock. In the other order, an effect holds the row and waits for the gate while the suspension holds the gate and waits for the row: a deadlock.

**Measured with the gate:**
- 32 runs, with 5, 8, 16 and 32 effects at once, back to back, of 10 and 50 ms each, with and without `lock_timeout`.
- The longest wait was 0.083 s.
- 0 effects were allowed after the commit; 0 errors; 0 deadlocks.

**Also:**
- The operator command gets its own `lock_timeout` (for example 10 s). With the gate, the wait is bounded by `transaction_timeout` (5 s), so a timeout means something is wrong, and the command says so.
- A test with at least 16 effects at once, back to back: the suspension commits within 1 s, and no effect is allowed after it. Planted fault: without the gate, this test must turn red (50.3 shows it would).
- The S04 design §9.3 gets a dated addition in place of "at most 5 s", and the `effect_guard.py` docstring is corrected with the code.

**Not run:** the gate on the real workers under Temporal, and more than one worker process. Times come from 2 cores with the database on the same 2 cores; on other machines they differ, but the starvation does not depend on speed.

Next finding ID: SR-154.

## 51. Three weaknesses of a taken-over program: SR-154, SR-155, SR-156 (2026-12-31)

*Text for the first commit after the S04 merge, appended after §50. Nothing above this section changes. It does not change the verdict of §49. All three were named to the owner in the text of PR 4 before the signature.*

### 51.1 What was asked, and on what it was run

The orchestrator asked about three things found while S07 to S10 were being designed:
- whether a lock right can hold up protective acts through foreign keys;
- whether a whole-table right lets a login lock a whole table;
- whether the tool gateway can say yes to a refusal it does not know.

**Run:** model tables on my own throwaway PostgreSQL 17.12 (2 cores; removed). These were models, not the migrations. Each part was run once; the SR-122 part had 30 rounds per form.

**Read:** the code of 4007ba7 (`effect_guard.py`, `gateway.py`, `decision.py`, `activities.py`, `role_catalog.py`, the migrations, `infra/local/db/init/10-roles-and-databases.sh`, `s02-operator.sh`). I did not migrate a database to read its rights; the exact-catalogue test compares them and was green at the gate.

### 51.2 SR-154 (medium, does not block the S04 gate): a lock right permits every row lock

**The weakness.** The app role has `UPDATE (effect_lock)` on `tenants` so that it can take `FOR SHARE` (SR-122, OD-17). PostgreSQL ties all four row-lock modes to an UPDATE right on any column, so the same right permits `FOR UPDATE`. Every table with a foreign key to `tenants` takes a key lock on the tenant's row at each insert, and `FOR UPDATE` blocks that.

| Held on the parent row | Insert with a foreign key to it |
|---|---|
| `FOR UPDATE` | 55P03 at lock_timeout 1 s |
| `FOR NO KEY UPDATE` | done |
| `FOR UPDATE` on a separate lock table that no foreign key names | done |

The same holds for `users`. A stop that names a user waited while the users row was held `FOR UPDATE`; a stop without a user was stored.

**In S04.** The app sets its tenant itself, so a taken-over app can do this to any tenant. It holds up:
- other logins' inserts under that tenant, such as the agent's model-call claims;
- the suspension. The `FOR SHARE` that the design wants already does that (§50).

It cannot do anything here that it could not already stop another way: it starts the work, it holds the goal rows, and it has no connection limit. No data becomes wrong or leaks.

**From S07 on** it matters. Opt-outs, holds and stops are written by other logins, under parents that a taken-over login could lock.

**What closes it** (accepted by the orchestrator; in the first migration after S04, S05's 0006):
- **A.** The lock column moves to `tenant_locks`, one row per tenant. No foreign key names that table. No program login keeps an UPDATE right on `tenants`.
- **R1, checked by the catalogue.** No program login has an UPDATE, DELETE or TRUNCATE right on a table that a protective table names by foreign key. The same form applies to `users` (`user_locks`) and to connectors (`connector_locks`).
- **R2.** A protective act that would wait on a lock a program login can hold uses two halves, always:
  - first it is stored and counted by every later effect, without that lock;
  - then a second half takes the lock and records "settled".
  - This covers opt-out, hold, end of a permission, connector stop, withdrawal of an approval and end of a role.
- **R3.** A trigger on `tenants` that fires before a change of `status` takes the exclusive gate and then the `tenant_locks` row, so hand-written SQL is covered.

Tried on models (30 rounds each): with the trigger, no effect was in flight across the commit of a suspension in any round. Without it, there was one in each of the 30 rounds. A and R3 therefore have to land in the same migration.

The table owner can still switch the trigger off (tried), so CI and the monitor must check that it is on. The owner may not set `session_replication_role` (42501, tried).

**What still bounds a wait.** The time limits of a program login can be switched off by that login, so they bound nothing. The bound is the operator: the command names the holder, and a person ends the session. The first half of every protective act no longer waits on any program login.

**Records.**
- The comment in `role_catalog.py` ("the right only permits FOR SHARE on the tenant") is false. It is corrected with the SR-153 patch (§52).
- Design §9.3 ("the right changes nothing, but it permits the lock") is incomplete, not false.
- §9 of this review states the purpose of the right correctly, but I did not look at `FOR UPDATE` there. This finding records that gap.
- The SR-122 row of the S04 gate stays true.

### 51.3 SR-155 (low, does not block the S04 gate): a whole-table right lets a login lock the whole table

**The weakness.** A right on a whole table to UPDATE, DELETE or TRUNCATE lets a login run `LOCK TABLE` in every mode, `ACCESS EXCLUSIVE` included, across all tenants. Column rights give no mode at all (42501), and a whole-table INSERT right gives only `ROW EXCLUSIVE`.

**At 4007ba7** the only such right is `revenueos_purge`'s DELETE on `goal_requests`, granted by operator step B. With it, the clean-up login can lock that table:
- in the model, the app's INSERT and its SELECT both got 55P03, for another tenant too;
- so no customer can create a goal, or repeat a request, until that session ends. Its session's own limits do not end it.

No protective act uses `goal_requests`. No S04 record says anything about `LOCK TABLE`, so none is false.

**Related, not tried:**
- The init script's default privileges give the app SELECT, INSERT and UPDATE on every new table. Each migration revokes them, and the exact-catalogue test is the only guard.
- The app login has no connection limit.

**What closes it** (accepted by the orchestrator; in S05's first migration, before any retention of a protective table):
- the clean-up deletes through a function that belongs to the owner role; the clean-up login gets EXECUTE only;
- the default privileges grant nothing;
- CI checks that no program login has an UPDATE, DELETE or TRUNCATE right on a whole table;
- a connection limit for the app, and reserved connections for the operator, are to be decided with it.

### 51.4 SR-156 (low, does not block the S04 gate): a refusal the gateway does not know becomes a yes

**The weakness.** `gateway._facts` sets `tenant_active = reason != "tenant_not_active"` and `held = reason == "held"`. A refusal with any other reason therefore reaches `decide` as "all well". The design reviewer tried this with made-up reasons: `run_tool` then allows the tool.

**At 4007ba7 it cannot happen** (read, not run):
- `NotAllowedReason` has three values. `NotAllowed` is built only in `effect_guard.py`, once for each value.
- `goal_not_found` returns before the decision. The other two each make `_goal_is_active` false.
- The other callers refuse too: `request_tool` and `review_plan` with a KeyError, `_goal_at_work` with the reason, `_effect` with everything except `held`.

It becomes reachable with the first new reason, such as S07's stops.

**What closes it** (queued for the start of S05):
- every refusal means no;
- `_effect` names the reasons it lets pass;
- one test runs over all reasons and all callers, with a planted reason that nobody knows.

**Records.** No S04 record says that every refusal is a no in the gateway. The `run_tool` lines of this review (§11 and §22) describe only the three reasons that exist. They stay true.

### 51.5 Result

No S04 record is false except the comment of 51.2, which is not a frozen record. None of the three blocks the S04 gate. SR-154 and SR-155 close with S05's first migration, SR-156 at the start of S05. The new rights go to the owner with S05's pull request.

Probe files are in the security reviewer's scratch folder, `s03review/tlprobe/`: `schema.sql` 01f595a1…, `probe.py` 4e5ebce5…, `probe.out` 0eda939d….

Next finding ID: SR-157.

## 52. The owner's signature and the merge of S04, checked against GitHub (2026-12-31)

*Text for the first commit after the S04 merge, appended after §51. Nothing above this section changes. It does not change the verdict of §49.*

Everything below was read with read-only `gh api` (REST) and `git` on 2026-12-31. I ran no test for this section.

**1. Signature.**
- Review `6570708527` on pull request 4 is `APPROVED`, by `Ramachandran-007` (`OWNER`). It was given on commit `4007ba7a8e35` at 2026-12-31T05:31:31Z, with an empty body, so it asks for no changes.
- It is the only review of the pull request. No review was dismissed, and the pull request has no review comments and no other comments.
- `4007ba7` is the last of the 30 commits of the pull request; nothing was pushed after it. The ruleset asks for an approval of the last push and dismisses an approval on a new push.
- The hosted run 52868279431 on `4007ba7` (`pull_request`, attempt 1) passed all 13 jobs, 00:12:01 to 00:47:50, before the approval. It is the only run on that commit, and all 13 check runs of the commit belong to it and come from GitHub Actions (integration 15368).

**2. Required checks: D-68 met, SR-132 in part.**
- `protect-main` (30478315) is active on `main`, has no bypass actors, and was last changed at 05:29:36Z, before the approval and the merge, and not since. So what I read now is what was in force at the merge.
- It requires 9 checks, each from GitHub Actions (15368). Their names are the nine of `S04_GATE.md` §12, compared line by line, and each has exactly one green check run on `4007ba7`.
- The four parts of the suites are not required by name. The job "all suites …" always runs and is red unless the result of the parts is `success`, so a failed, cancelled or skipped part turns it red (read in `ci.yml` at `6637b70`). This is what §9 of the gate says.
- The ruleset also forbids deleting `main` and changing its history, and asks for a pull request with one approval.
- **Still open from SR-132 (§33 of the S03 review):** `strict` is false, so a pull request need not be up to date with `main` before its merge. D-68 rules which checks are required, not this. It had no effect on this merge: `main` did not move after the run (point 3), and the merge commit has the same tree as `4007ba7` (`86c34cd83f91`), so `main` got exactly the tree that was tested and approved. For later merges the rule of §9 (all jobs green on the last commit) stays the control. Whether `strict` is turned on is the owner's question; I do not decide it.

**3. The merge.**
- Pull request 4 was merged at 05:32:00Z as `6637b70817073eda`. It is a true merge commit with the parents `f8027e08796a` and `4007ba7a8e35`, and it is GitHub-verified. `main` points to it.
- `f8027e0` is the merge of S03 (2026-12-27). It was `main` when the run started: a newer commit on `main` could not have been taken away again, because the ruleset forbids it.
- The pull request was merged by the agent account, not by the owner (account not named here).

**4. SR-115.** The author address of `6637b70` is a GitHub `users.noreply` address and its committer is GitHub's no-reply address (addresses not printed). The same holds for author and committer of all 31 commits from `f8027e0` to `6637b70`.

**5. `S04_GATE.md`** (sha256 `6ce97859336a40054efecb63465fc91a57213aaf8afdfe18b59f5c6ae8a92263`, 60403 bytes).
- The diff against `6637b70` changes line 3 to `SIGNED` and replaces the two placeholder lines of §12 with the record. The table of §9 is as the owner saw it.
- Every fact of §12 agrees with points 1 to 4. Two of them I can check only in part:
  - "Read back with `gh api` before the merge": I cannot see when it was read. I can see that the ruleset has not changed since 05:29:36Z, so the state read before the merge is the one I read.
  - "the text of the pull request, which the owner could read before approving": the text now is byte for byte `pr_body7.md` as sent to me (sha256 `0d0428fca950…`, 10160 bytes). REST does not show when the text was last edited, and GraphQL is blocked here, so that it was in place at 05:31:31Z rests on the orchestrator's record.
- **What the owner could read is stated fairly.** §12 lists what the text held (SR-153 to SR-157 and the way back of the runbook), as lines 44 to 62 of that text say, and it says plainly that SR-158 was not in it. It claims for me only what I wrote: none of SR-153 to SR-156 blocks the gate (§50.6, §51.2 to §51.5), and SR-157 exposes nothing in S04 (§54.3, which comes with its patch). It claims nothing for me about SR-158.
- "see `S04_SECURITY_REVIEW.md` from §50 on": in this commit the review holds SR-153 to SR-156. SR-157 and SR-158 follow in §54 and §55, with their patches; until then they are written only in §12 and, for SR-157, in the text of the pull request.

**6. `README.md`** (sha256 `397a8ef05225f7dc7726f25d4727cb448d81f2ce6fa1191118d30e3a3303724f`): S04 is signed off on 2026-12-31 with a mock model and synthetic data only, and S05 is next and not started. All 12 files it links to exist. "Not started" holds for the build; the S05 design is a draft (design only, not in force).

**7. This review.** The diff against `6637b70` only appends: the text before is unchanged, then §50 and §51 follow, each byte for byte as I wrote it (sha256 `8832bd73db4a…` and `f26e36e19ffb…`), and this section is to follow them. No other file changed. Both guards ran on the working tree before this section was added: `check_frozen_records.py` 260 records, 0 findings; `check_question_ids.py` 187 registered, highest Q-187, 0 findings.

**Result:** the signature, the merge and the record agree with GitHub. The commit can go as it is.

Next finding ID: SR-159. SR-157 and SR-158 are given already; §54 and §55 come with their patches.

## 53. SR-153: review of the correction (2026-12-31)

*Text that comes with the pull request of the SR-153 correction, not in the first commit after the S04 merge; appended after §52. Nothing above this section changes. It does not change the verdict of §49.*

Reviewed: the patch `sr153-all.patch` (sha256 9b5509707003f0d9dd2adf73e48ec0467b3d3427d6be597a11017d8cc48a314e, base 4007ba7, 25 files). My own copy is 4007ba7 with the patch applied; it is identical to the author's tree.

### 53.1 What I ran, and what I only read

- **Ran: the collection** on my copy and on 4007ba7, in development mode.
  - Outside `tests/failure_injection` and `tests/throwaway`: 3630 before, 3735 after, so **+105**. The new pin 3744 is 3639 + 105. The record counts 3642 and 3747 collected; my two numbers are 12 lower both before and after, so the gap comes from the mode, not from the patch. I confirm the difference, not the absolute number.
  - Failure injection: **617** collected, 600 before. `test_s04_suspension.py` has 17, and the `s04` part adds up to **318**. Both pins hold.
- **Ran: twelve planted faults against `tests/ci/check_shared_rows.py`**, each on my copy and then put back.
  - Red as it must be: a call of an advisory function in `role_catalog.py`, in the API, and in an operator script; `tenants … FOR SHARE` in `role_catalog.py`; lower-case `for no key update of t`; `LOCK tenants`; a table filled in later; `goals g, tenants FOR UPDATE`; a lock clause split over two lines; a function name made from two strings.
  - Passed, rightly: a bare signature string in `role_catalog.py`, and `FOR UPDATE OF g` with `tenants` joined.
- **Ran: the SQL of `s04-operator.sh lock-rights`**, cut out of the script unchanged, on a blank PostgreSQL 17.12 of my own with the product's role names.
  - 21 functions with "advisory" in the name.
  - The step ran twice with exit 0.
  - The owner could take only `pg_advisory_xact_lock(integer,integer)`. The app could take that and the shared form, and nothing else. The agent role could take none.
  - With a right too many planted for the agent role, the step failed, named it, and left PUBLIC closed (0 of 16).
  - Run as the owner role instead of the superuser, it ended with an error.
  - After one `pg_dump`/`pg_restore` into a new database of the same cluster, 0 of 16 were open to PUBLIC. That answers in part my open question whether a restore keeps the revoke. `pg_upgrade` was not tried, so the check after a restore or upgrade stays necessary.
- **Read, not run:** the database tests of the persistence suite, the 17 failure-injection cases and the drill. The authors' runs of them were not finished when I wrote this.

### 53.2 Judgement

**Right.** It does what §50 asked:
- The gate comes before the row on both sides.
- The class is 5002, not 5001.
- Only `advisory_locks.py` locks the tenant row or takes an advisory lock, and the CI check enforces that.
- The 16 functions are closed to PUBLIC in both databases. The shared form goes only to the role that has the `effect_lock` right, taken from the same entry. The exclusive form goes to the app and the owner of the database. There is no session form and no bigint form for anyone.
- The command waits at most 10 s for each lock and names who is in the way. It ends no session, and no role gets `pg_signal_backend`.
- New code refuses to start on a database without the step.

Each of the six items of S05-SEC-32 and each of my four changes of §50 has its case:
- (a) 16 and 32 effects, with three hold times, within 1 s;
- (b) no effect after the commit;
- (c) class number and the deadlock control;
- (d) all 16 functions for seven roles, with planted rights;
- (e) the command's limit, held at the gate and at the row;
- (f) SIGKILL at the gate and before the commit.

**`role_catalog.py` as the second exception: accepted.** The exception covers only a string that is one signature and nothing else, and my faults show that a call in the same file stays red. One limit remains: the names could be put into SQL at run time there. That stays with the review, as the check says.

### 53.3 To change before the commit

1. **S04 design §24.1** says "measured by the security reviewer: with half of 8 effects past the gate, 1.5 s". I did not measure that. It is the lock-order review on model tables. Please name that review instead.
2. **`role_catalog.py`, the comment on the app's grants** (line 160 after the patch) is false: "the right only permits FOR SHARE on the tenant". Wording: "``effect_lock`` can hold one value. Its right exists so that the app role can lock the tenant row ``FOR SHARE`` (SR-122). It also permits every other row lock, ``FOR UPDATE`` too (SR-154, closed by S05's migration)."

### 53.4 Note, low

The holder list of the command, `who_holds`, also names a session that holds only the key lock that any insert under the tenant brings. Such a session does not hold up the change. An operator could therefore end the wrong session. The printed query should use `pg_blocking_pids` of the waiting command. This does not block; it is for S05.

### 53.5 Result

SR-153 closes with this patch once (1) and (2) are changed and the authors' remaining runs are green on exactly that version. §50 must land first, because §24.1 refers to it.

### 53.6 The final version (2026-12-31)

Final patch: `sr153-final.patch`, sha256 90ae4e66d5b551ac90ae5ecf28bd66d24455af9ef544426bd1ab67891dae4744, base 4007ba7, 25 files.

- **Ran: the difference to `9b550970…`.**
  - Only two files changed: the comment on `effect_lock` in `role_catalog.py` and the sentence in design §24.1. Every other line of the diffs is the same; only the hunk line numbers after them and the two blob IDs move.
  - The code of `role_catalog.py` is the same: its syntax tree without line numbers is equal.
  - The patch, applied to a fresh export of 4007ba7, gives exactly the author's tree `ad24/final/sr153h` (no file differs).
  - The two sentences say what (1) and (2) of §53.3 asked. "To be closed by S05's migration" is truer today than my wording.
- **Read, not run: the authors' runs so far.**
  - Failure injection, part s03, on `9b550970…`: 102 of 102 passed, nothing skipped or excluded, all 5 modules at their pinned counts. Because the code is the same, this counts for the final version.
  - Planted faults: 30 of 30 red.
    - Number 37 ("new functions are not noticed") first looked green, with 64 tests selected. The runner's `-k` filter had left out the test that finds it, `test_a_new_function_of_postgresql_is_a_difference`.
    - With "new_function" in the filter, 65 were selected and number 37 was red through exactly that test.
    - So the explanation is right as far as the logs show. I did not see the runner as it was before; I read the counts, the current filter, and the order of the files' times.
- **Read, not run: QA's ten repeats** of `tests/failure_injection/test_s04_suspension.py`.
  - 10 of 10 passed, 17 tests each (`qa_s04/pten.out`, logs `qa_s04/evidence/sr153/ten_1.log` to `ten_10.log`).
  - QA's clone (`qa_s04/sr153c`) is the final version. I compared it with my copy: all 25 files of the patch are equal byte for byte, and so is the rest of the tree, apart from the git-ignored `.tools` and `infra/local/.env`.
  - Across the 300 changes of state in the logs, the slowest took 0.397 s from suspended to active again.
- **Read, not run: QA's failure injection, part s04,** in the same clone: 318 passed (`qa_s04/evidence/sr153/part_s04.log`, sha256 4aa7ff697a777406ac170b76b559d64e43ce21113d715607b35de2d4ce542eb5). Its JUnit report gives 318 tests, 0 failures, 0 errors and 0 skipped. That is the pin of §53.1. I did not find the result check's own line in these two files.
  - It is in QA's `part_s04.check.txt` (sha256 cdf1df978d4098167c973fed14c7e737a13f0733b3cbdbb0864fbf283a37a112), written afterwards: `check_gate_report.py fi --part s04` gives OK, 318 passed, 0 failed, 0 errors, 0 skipped, 0 excluded, floor 318 of 318, 11 modules each at its pinned count, exit code 0. The checker is the one of this version (sha256 34c0c3e3…, equal in my copy).
- **Read, not run: failure injection, the base part,** in the same clone: 197 passed in 13 min 38 s (`part_base.log`, sha256 12b79bcfd715fe6cd92687e3502ed2df5e6d85d5bd58aba549bdcfb39cde270b). Its JUnit report gives 197 tests, 0 failures, 0 errors and 0 skipped. The result check (`part_base.check.txt`, sha256 7372392b5dca50e76db20287e814463e59921e3e5608d8cb4cc0e6ba4a71298a): OK, 197 passed, floor 197 of 197, 9 modules each at its pinned count, exit code 0.
- **Read, not run: the whole S01 gate** in the same clone (`gate_s01.log`, sha256 8a5763462d452d7af86b3b8d9de096f2632c3391f03198c83125f9c2fada060c): 3744 passed, 3 excluded, 1 warning, in 13 min 13 s; the log names commit `4007ba7` and revision 0005. The result check: OK, 3744 passed, exactly the 3 excluded IDs of `tests/gate_exclusions.toml` (S01-SEC-80, D-67), 0 failed, 0 errors, 0 skipped, the compensating control passed, floor 3744 of 3744, 70 required modules each passed; `RESULT: PASS`. Its JUnit report gives 3747 tests, 0 failures, 0 errors and 3 skipped, which are the 3 excluded ones. The warning is pytest's note on `record_property` in `test_forced_429.py`, not a test result.
  - For this run one line of `infra/local/run-with-env.sh` named its own compose project, `revenueos-gateqa153` instead of `revenueos-gate` (`gate_s01.run.txt`; the log shows the network of that name), so that it did not meet another gate stack. That line chooses only the name of the stack. The clone now equals my copy again, apart from `.tools`, `infra/local/.env` and a `build` folder of the package step. How the line was changed and set back I cannot see in the files; it rests on QA's note.

**Result:** every run that §53.1 named is green on exactly this version: part s03 102, part s04 318, part base 197, the S01 gate 3744, QA's ten repeats, and the 30 planted faults. The correction is accepted. SR-153 is closed when this version is on `main` with its hosted jobs green, by the owner's approval of its pull request.

Next finding ID: SR-159. SR-157 is given in §54 and SR-158 in §55.

## 54. SR-157: the default for functions in the init script does nothing (2026-12-31)

*Text that comes with the pull request of the corrections (J-12 and SR-156), before §55; the fix of SR-157 itself comes later, with migration 0006. Appended after §53. Nothing above this section changes. It does not change the verdict of §49.*

### 54.1 Finding

**SR-157 (low).** `infra/local/db/init/10-roles-and-databases.sh` contains this line, for both databases: `ALTER DEFAULT PRIVILEGES FOR ROLE <owner> IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC`. It has no effect.
- PostgreSQL gives `EXECUTE` to PUBLIC by the global default.
- A default that names a schema can only add to the global default. It cannot take a right away from it.
- So every function that the owner of the tables makes in `public` can be run by every login, unless the migration that makes it revokes that right itself.
- The line and its place in the script make it look as if this were already closed.

### 54.2 What I ran, and what I only read

- **Ran, on a throwaway PostgreSQL 17.12 of my own:**
  - In a new database made from the template of the scratch stack, `pg_default_acl` has two entries (tables and sequences) and none for functions.
  - A function that the owner makes in `public` has an empty `proacl`, and `has_function_privilege` gives the app login `EXECUTE`.
  - In a transaction that I rolled back:
    - the same statement with `IN SCHEMA public` again made no entry, and the app login could run a new function of the owner;
    - the statement without `IN SCHEMA` made one entry, `{revenueos_owner=X/revenueos_owner}`, and then the app login could not run a new function.
- **Read:**
  - The migrations 0001 to 0005 of `4007ba7` make no function in `public`.
  - After my model of 0006, `public` holds exactly its three functions, and each has `EXECUTE` revoked from PUBLIC.
  - No record of S01 to S04 claims that this line protects anything. Only the script suggests it.

### 54.3 Effect

**Today:** nothing is exposed at `4007ba7`, because no migration makes a function in `public`.

**From S05 on:** the risk is a future function that its migration does not close. Run as a `SECURITY DEFINER` function, it would act with the rights of the owner of the tables. Two lines of defence would remain:
- the `REVOKE` in the migration itself;
- the exact list of functions in `role_catalog.py`, under S05 design §8.6 no. 5.

### 54.4 Accepted fix

Accepted by the orchestrator as low on 2026-12-31.
- Migration 0006 sets the default for functions in the form without `IN SCHEMA`, so a new function of the owner gives no program `EXECUTE`.
- The exact list of functions stays as the second line.
- The downgrade gives the default back in the same form, without `IN SCHEMA`. Tried by the reviewer in a transaction that was rolled back: the entry for functions then disappears from `pg_default_acl`, as at 0005. The same `GRANT` with `IN SCHEMA public` would leave a new entry `{=X/revenueos_owner}`, which the comparison of the catalogue would show.
- S05-SEC-33 (f) tests the result. Planted fault: the default only in the `IN SCHEMA` form, after which the app login can run a new function of the owner, and the test must turn red.
- The finding is named in the text of PR 4. Whether the init script's line gets a comment or goes is decided in B1b (S05 design §8.6 no. 6); what the script does stays the same. Until then the migration and the list are what protect.

### 54.5 Result

SR-157 is open until 0006 and S05-SEC-33 (f) are merged and green.

Next finding ID: SR-159. SR-158 is given in §55.

## 55. J-12 (the way back) and SR-156: review of the two patches (2026-12-31)

*Text that comes with the pull request of the J-12 and SR-156 patches, not in the first commit after the S04 merge; appended after §54. Nothing above this section changes. It does not change the verdict of §49.*

Reviewed:
- `j12-v2.patch` (sha256 e5097dd12fa9c62ce0cb034faf81d949e52051f73d88bace34a6ca4f65ab6a6c, 10 files), on top of `sr153-final.patch` (90ae4e66…). §55.1 to §55.3 are about its first version `j12-final.patch` (e866668d5f1840f1d14c32d17a3a53fe579ce532f5088ed54516c35d14c8690b); §55.6 says what the second one changes;
- `sr156-final.patch` (sha256 945eb60aeef2957a827cfbfd1da23c642a7727d9910b450fe22517b6965d6978, 15 files), on top of J-12. It applies unchanged on either version.

My copy is a fresh export of 4007ba7 with the patches applied in that order; each applied without an error.

### 55.1 J-12: what I ran

All of it ran on my own throwaway stack (`revenueos-fi-s03review`), never on the local one. It used the real migrations 0001 to 0005 of 4007ba7 and the `put-back.sh` of the patch, unchanged unless a fault is named below. The databases had other names than the product's, as the script allows.
- **A good copy.** It took the place of the present database: the content of the database was exactly that of the copy.
  - The database from before is kept, under `_old_` and the time, with the row that was added after the copy.
  - The rights on the database are the same as before: each program's right to connect, the monitor's included. So are the rights on every table.
  - The saved state of before and the log have mode 600.
  - None of the stack's passwords is in the output.
- **A copy that needs a role that is gone.** Refused at loading with exit 1, naming the role. The present database and the list of databases were unchanged, and the new database was removed.
- **The planted fault that stayed green ("loading goes on after an error", `--exit-on-error` removed).** pg_restore alone, without that option, still ends with exit 1 after the error. The script then fails in the same way, and nothing changes. **This fault is harmless; it cannot turn a test red.**
- **Two sharper faults:**
  - The result of pg_restore ignored as well: the comparison of content finds the difference ("is not the same as the copy"), and nothing changes.
  - Both the result ignored and the comparison taken out: a database that was loaded only in part takes the place of the present one ("DONE").
  - So the exit code of pg_restore and the comparison each guard alone. Each needs its own planted fault: the exit code ignored (red through the comparison), and the comparison removed while loading fails (red through the exit code).
- **Collection:**
  - `tests/ci/test_upgrade_local.py`: 36 before, 38 after.
  - Everything outside `tests/failure_injection` and `tests/throwaway`: +2, from 3735 to 3737 in my mode. My numbers are 12 below the record as in §53.1, so this agrees with the pin 3746 (= 3744 + 2).
  - The 27 cases of `packages/persistence/tests/test_put_back_db.py` are outside that count.
  - SR-156 changes neither count.

### 55.2 J-12: what I only read

- **Nothing deletes the present database or writes into it.** It is only renamed, and only in the one transaction that renames both. A failure before that removes only the database that this run made, by its own name.
  - After a stop with Ctrl-C, the `_new_` name no longer exists once the names have been swapped, so nothing that is in use is deleted.
  - When the database does not answer during the swap, the script says so and deletes nothing.
- **Cut, empty or damaged copies:** refused before any change. So are a copy of another database or not from `infra/local/.state`, a link, and a program that is still connected. A copy of a newer schema fails after loading, and only the new database goes.
- **Other stacks:** every call names the stack through `COMPOSE_PROJECT_NAME` and the two named files. The owner's stack started from another folder is refused, and so is CI.
- **Passwords:** the script has no password. It works over the socket of the container as the superuser.
- **Logins** belong to the cluster and do not go back. A copy from before a login existed lacks that login's rights to enter the database. `upgrade-local.sh` now looks for these rights per database and runs the operator step again (the author's `test_a_login_that_one_database_does_not_know_gets_its_step_again`).
- **The rights to advisory locks** travel with the copy: a copy from before the step `lock-rights` opens them again. The worker refuses to start then (`safety.py`), and the runbook says to start nothing before `make upgrade-status` says `Nothing to do`. The API has no such check of its own.
- **The old database** is not deleted by any script of the patch.
- The 27 cases of `test_put_back_db.py`, among them a stop while loading, a program that connects while the copy is loaded, too little space, and the stack of another folder. I did not run them, so that my stack could stay small.

### 55.3 J-12: notes, low

1. **Ctrl-C during the swap** (repaired in the second version, §55.6). The signal handler says only "STOPPED by you". It does not look, as the failure path does, whether the names were swapped. Nothing is lost then, but the operator does not learn which database is in place. Suggested: after a stop from step 5 on, the same check of the names and the same last line as after a failure.
2. **SR-158 (low): a copy is run as the superuser.** pg_restore executes what the archive holds, and the checks come after loading. A file in `infra/local/.state` that our tools did not make could change things outside its database before any check sees it. Accepted by the orchestrator on 2026-12-31 for a local stack with invented data, and copies of mode 600 in the owner's folder. Before real data (S10), each copy gets a checksum written when it is made, and a copy without one is refused.

### 55.4 SR-156: what I ran, and what I only read

- **Ran: `tests/security/unit/test_s04_policy.py`, `packages/policy/tests/test_decision.py` and `packages/persistence/tests/test_advisory_locks.py`** on my copy: 269 passed.
- **Ran: three planted faults** in the check `effect_allowed is True`, which became `bool(…)`, `is not False`, and `True`. They gave 5, 7 and 9 failures. The five new cases (false, unknown, a text, a number, a list) refuse every value that is not exactly `True`. *The output was copied afterwards, word for word, from my session record into a dated file (sha256 `5d163c9c…`); no file was written at the time.* A control without a fault ran just before: 269 passed over the two test files and `test_advisory_locks.py`. Only the two test files of the decision were run for each fault, so the failures come from tests meant for it. The names of the failing tests were not printed, only their number.
- **Read: every reader of the reason of a refusal.**
  - `NotAllowed.reason` is read in only two places:
    - `activities._effect`, which lets only the reasons it names pass, and an end of a goal names only `held`;
    - `_report_unknown`, which writes the real reason to the log.
  - Every answer uses `NotAllowed.outcome`, which is `held` for any reason without a word of its own.
  - The gateway now derives `effect_allowed` only from whether there is a refusal at all. That closes SR-156.
  - No other module reads the reason.
  - An unknown reason also stops the deadline and the end of a budget pause. That is the safe side.
- **Read: `who_holds` is unchanged.** It now says that it can also name a session that only inserted a row. The new `who_blocks` uses `pg_blocking_pids`. It is exact, but only while the command waits; the seed prints it as the query for an administrator, and it accepts only a checked program name.
- **The `[row]` case "may be" is right.** A lock on a row and the key lock that an insert brings look the same in `pg_locks`. The test still requires the holder's pid in the first line and nobody else after it. It gives up only the claim that the holder was in the way for sure.
  - The exact answer is tested in `test_seed_db.py`, against a bystander that has only a key lock (`test_the_printed_query_names_exactly_who_is_in_the_way`).
- **Read, not run:** `test_refusal_reasons_db.py` (six effects and two ends, each with every reason, two of them unknown), `test_gateway_db.py`, `test_seed_db.py` and the suspension cases of failure injection.

### 55.5 Result

- **J-12 (second version) is right.** No path that I ran or read loses the present database, or leaves the programs on one that was loaded only in part.
- **SR-156 is right and closes**, once the authors' longer runs are green on exactly these two versions.
- Note 1 of §55.3 is repaired in the second version (§55.6), and the two sharper faults are there. SR-158 is accepted until S10. The two remarks of §55.6 do not stop the patch.

### 55.6 The second version of J-12

- **Ran: the difference.** Against the first version only `put-back.sh`, `test_put_back_db.py` and the runbook differ. My copy with the second version is identical to the author's tree of the second version.
- **Ran: Ctrl-C during the swap,** on my own throwaway stack as in §55.1. The swap was made slow in my copy of the script: `pg_sleep(8)` in its transaction. The signal went to the whole process group, as from a terminal.
  - **Stopped after both renames, before the commit.** The swap finished in the container. The program said "the copy is in place, the old one is kept as …", and that was true: the copy was in place, the database from before was kept, and no `_new_` database was left.
  - **Stopped between the two renames.** The program deleted its new database first; the second rename then failed, and the whole swap with it. The program said "the present database is still in place", and that was true: unchanged, with no other database left.
  - **The database paused at the stop, then unpaused.** The program gave the third answer ("not known which one is in place. Nothing is lost") and named both places and the file. After the pause the swap had finished, so the copy was in place. The answer was right not to say which.
  - In all three runs every line reached the terminal, also those that came while a command was writing to the log.
- **Read: the order** (delete its own new database, then look) **is safe.**
  - A swap that already holds the new name makes PostgreSQL's `DROP DATABASE` wait for it. After that the name is gone, and nothing is deleted.
  - A swap that does not hold it yet loses the new database and fails as a whole.
  - So no swap can commit after the look, and the database that was swapped in is never deleted.
- **Read: the tests.**
  - Two damaged copies that can be read to their end: a value that is not a UUID, and a row that points to nothing.
  - The faults I asked for.
  - A copy with a setting for the database itself, which is refused before any change.
  - Stops at five places before the swap, four in it (one of them when the swap has only one of its two names), and one while the program waits for the swap.
- **Read: the SR-158 sentence,** in the head of the script and in the runbook.
- **Two remarks, low:**
  1. If the `DROP` of its own database fails while the look still gets an answer, the program says "still in place". A swap that is still waiting could then commit later. "Not known" would be the right answer when the `DROP` fails.
  2. `MADE=yes` is set before `CREATE DATABASE`. If that fails because the name exists (a second run in the same second), the program deletes the other run's new database. It is never the present one.
  - The runbook names two of the three answers after Ctrl-C; the third one ("the database does not answer") is missing there.

### 55.7 The long runs (part open)

J-12 and SR-156 close only when these are green on exactly the tree of `1c8adff` with the three patches (SR-153, J-12, SR-156). Reported by the author and by QA; I ran none of them. I checked one log by its hash, as said.

- **The authors' suites** on SR-156 (`945eb60a…`), as reported: contracts 2695, persistence 802, api 1286, orchestrator 519, usage 236, policy 272, agents 396, tests/ci 1910 passed; **the 16 planted faults:** the first run is not shown. The builder's runner counted the exit code and kept no messages, and it ran on an earlier copy.
  - **Run again in the new form, and read by me** (`faults.log`, sha256 `79039add…`). There are controls without a fault for policy, orchestrator and persistence, green before and after (46, 41, 8 passed).
  - All 16 faults are red by failures of the tests meant for them, with no error, and each failing test is named with its message. Examples:
    - 02 → `test_a_goal_that_is_not_active[{'effect_allowed': 'yes'}]` and `[… 1]`;
    - 12 → `test_these_are_all_the_callers`;
    - 16 → `test_the_query_for_an_operator_only_reads` ("DID NOT RAISE ValueError").
  - In 04, 05, 06 and 11, some cases fail with the program's own exception and not with an assertion (for example `KeyError: 'nobody_knows_this'`). I read those outputs. In 05, 06 and 11, other cases of the same faults fail by an assertion that names the wrong outcome ("held" expected, "stopped" or "goal_not_found" given). Fault 04 is "an unknown reason is a KeyError", so there the exception is the fault itself. **This is enough.**
  - **SR-156's faults are shown.**
- **Workers:** the first whole run was red (n57, 469 passed, at load 14.6). Load is the likely cause; that is not proven. The second whole run was green: 470 passed in 23:52, at load 1.7 to 5.0. I checked `workers-green-20261231.log` myself: sha256 `2a1c84e7…6d`, last lines "470 passed, 3 warnings in 1432.33s (0:23:52)" and "make test: passed: workers". **Less assurance:** one green run after one red one, not a series.
- **QA, failure injection, part s03 (pin 102):** 102 passed, as reported.
- **QA, the whole S01 gate (pin 3746):** the first run was red (a token expired after 15 minutes under load). The second run passed 3746 in 11:39, as reported. **Less assurance**, the same as for workers.
- **QA, failure injection, part s04 (pin 318), on the tree with the test fix of §55.8:** 318 passed, 0 failed, 0 errors, 0 skipped, 0 excluded, 11 modules each at its pinned count, 44:05, on a throwaway stack of its own.
  - I checked the files by their hashes: the log `250b63c6…`, whose last line is "318 passed in 2645.51s"; the JUnit file `ae26169d…` (tests 318, failures 0, errors 0, skipped 0); and the saved check `9b86d304…` ("OK: … floor: 318 >= 318 passed, 11 modules each with its pinned count", exit code 0). `test_many_first_calls_at_the_same_moment` is among the PASSED.
  - **The tree** is 4007ba7 + SR-153 + J-12 v2 + SR-156 + `first-rows-qa.patch` `209831ba…`, by its list of 912 files (`ea9b49eb…`). In that list `test_s04_goal.py` is `a6f5f5fa…`, the version **without** C-55.8. So this run does not show C-55.8; QA's runs for that are going.
- **The planted faults of J-12:** **all 25 open ones shown red in the new form** (12, 14 to 19 and 21 to 25 in one run; 01 to 11, 20 and 13 in a second run on the tree of the patch).
  - The first run of the 13 open faults (12 to 19, 21 to 25) is **void**, as the builder reported. The runner counted every exit code 1 as red and kept no output. Fault 13 was badly made: it broke every swap, also the good one. Ctrl-C was ignored in that run.
  - **The new run, which I read** (log `mutations-v2c.log`, sha256 `dfba9887…`, with one file per fault). The control without a fault comes first and is green: 23 passed, only the tests meant for these faults. Then the twelve faults 12, 14 to 19 and 21 to 25. Each is red by failures of the tests meant for it, with **no error**, and each failing test is named. Examples:
    - 15 "the stack of another folder is not looked at" → `test_the_stack_of_another_folder_is_left_alone`;
    - 16 "the copy is readable for others" → the mode check, 0644 instead of 0600;
    - 21 "the program does not look after Ctrl-C" → `test_stopped_in_the_swap[after]`, `[during]`, and `test_stopped_and_the_database_does_not_answer`;
    - 25 "exit code ignored and no comparison" → the two damaged-copy tests.
    - **Less clear, but red by the fault itself:** in 12 and 23 the test's own look raises an error and does not assert: "not enough values to unpack", because the old database is gone; and "substring not found" eleven times, because the word is not on the terminal. These count as failures, not errors. A message that says what is missing would be better.
    - The run has no second control after the faults. The first control is enough by the rule.
  - **Fault 13 ("two swaps, not one transaction"):** the existing test `test_stopped_while_the_program_waits_for_the_swap` fails only because the database is gone, with an error after it. **By the rule it does not count.** A new test, **`test_the_second_name_cannot_be_given`**, is red by itself: one failure, no error. Its controls are green before and after, and so are the old test's. It came in a tests-only patch, which I read (below).
    - **What it shows** (`fault13.log`, sha256 `9c0a4d01…`; I read the output file of each run). The test makes the second rename fail: it gives the new database a name that is taken. With the fault, the program said "put-back: DONE … revenueos_test holds the copy now" and gave exit code 0, while `revenueos_test` was gone. The look after a failed swap takes "the old name is there" to mean "swapped", and that holds only if both renames are one transaction. So the program lied about the state; the message speaks of the fault.
    - By the builder's runner it is "NOT ALL RED", because the old test had an error. I count only the new test, which is meant for this fault and failed by itself.
    - That first run did not record which text ran: the tree named in its spec holds no `test_the_second_name_cannot_be_given` today. **It was run again on the tree of the patch** (below, `faults-pr5t.log`): the new test is red by itself, with the same message, and the program said DONE with exit code 0. The old test's group has an error in its clean-up and is not counted. **Shown.**
  - **The tests-only patch** `pr5-tests.patch` (sha256 `156006cf…`, two test files, +58 −0). I applied it with SR-153, J-12 v2 and SR-156 on a copy of `6637b70`. The result equals the builder's tree for these runs file for file (my `diff -rq`, empty). I read both tests; I ran neither.
    - `test_the_second_name_cannot_be_given`: the new database is to get a name that is taken. The program must refuse with "the names could not be swapped" and "Your present database … is as it was". The log must hold the cause ("already exists"), and the database must keep its name and its rows (`goals == 2`). **Note (low):** if the test fails and its clean-up does not find exactly one old database, `(old,) = …` raises and hides the first failure.
    - `test_the_rights_step_refuses_its_own_mistake`, 4 cases: a copy of the rights step with a wrong list, run on the rights of a new database. It must refuse, must not say "done", and must name exactly the wrong right. Three cases are SR-153's faults 30, 31 and 32; I compared their texts with the builder's list of SR-153's faults (sha256 `445031f6…`). The fourth is new ("the app has less"). **Note (low):** only the refusal for `revenueos` is asserted, not that `revenueos_test` is read back too.
    - Pin: the S01 gate stays at 3746, as the builder says, because it does not count tests under `packages/`. Persistence goes from 802 to 807 collected. As reported: the 5 new cases passed, and tests/ci 1898 passed, because 12 cases appear only with `infra/local/.env`. The whole persistence suite was not run with this patch.
  - **Faults 01 to 11 and 20:** I read the builder's log `mutations-v2.log` (sha256 `c1b45ae8…`).
    - Each fault gave 1 to 4 failures and no error. The failing tests are named, and the names fit their faults, for example "the text is not compared" → `test_the_comparison_finds_a_difference[…]`, and "connected programs are not looked at" → `test_a_program_is_connected`.
    - The builder says that the 11 tests with Ctrl-C are among the 40 and passed.
    - **The log has no control without a fault, and no messages.** So they are shown by failures of the tests meant for them, not wholly in the new form.
    - The builder first named a separate control (a whole persistence run, 799 passed, `f5d1f5ea…`). That was not enough by the rule, and the faults were run again.
    - **The new run, which I read** (log `faults-pr5t.log`, sha256 `15fb6840…`, with one output file per fault and group). It ran on the tree of the four patches. The log begins with the tree, its base `6637b70`, the hashes of `put-back.sh` (`bae7c8c6…`) and of the test file (`064712e7…`, the one of the tests-only patch), and the hashes of spec and runner (`065985a0…`).
      - The meant tests are the failing names of `mutations-v2.log`. For 20, `test_stopped_before_the_swap[loading]` is left out.
      - Controls green before and after: 24, 1 and 1 passed.
      - **01 to 11 and 20 are each red** by failures of their meant tests, with no error. Mostly the program went on and said "goes into the place of the database …" where it had to refuse. In 09 the saved state has another hash. In 11 the message is "it went on after the first error". In 20 it is "the new database is not the same as the copy". 06 fails with "terminating connection due to administrator command", which is the fault itself (the programs are thrown out).
      - **13 is red in the group "new"** (see above). **All shown.**
    - Fault 11 ("loading goes on after an error") is red here through the two damaged-copy tests of the second version. In the first version it could not turn red (§55.1). That fits: the second version added those tests.
  - **Fault 13** did show a missing test (the second rename fails): `test_the_second_name_cannot_be_given`, in the tests-only patch above.
  - **Ctrl-C** (`ctrl-c.log`, `babe4269…`, which I read): started normally, 12 of the tests that send it passed. Started with Ctrl-C ignored, the two of them that were run failed. So a green result of those tests cannot come from a run that ignored Ctrl-C. Only two were tried that way.
  - **Cached bytecode** (a gap in the builder's runner, found by the author of S05). Python reuses a `.pyc` when the size of the source and its whole second of change are the same. So a fault could run with the code of the one before. **It changes none of the results counted here.** J-12's faults and the rights step are in shell files. In the specs of the Python faults that ran, no fault is as long as the fault before it in the same file (I computed the lengths from the specs and the trees). Where a fault is as long as the original, the `.pyc` on disk is that of the fault before, with another length, because no test runs between the put-back and the next fault. **Time does not protect them; only the lengths do.** Some runs take less than a second: in `faults.log`, fault 02 took 0.40 s, and 02 and 03 begin in the same second, in the same file. The lengths are enough by themselves: 02 is 8 bytes shorter than the original, 03 is 41 bytes shorter. And 03 failed in ten cases where 02 failed in two, so it ran its own code. All runs for this pull request used the runner `065985a0…`. Since then it is fixed (`afde96f1…`): every file it writes gets a time of its own. Its self-test with ten faults of the same length (`8de1875d…`) is the builder's; I have not run it.
  - Only what is named above as shown counts as red.

### 55.8 The red S04 job on pull request 5

On `9a1291b`, the hosted S04 job: 317 passed, 1 failed, `test_many_first_calls_at_the_same_moment`, "vacuous: no two first bookings met in spend_months". I read the SR-153 patch before its commit (§53); this test is not part of that patch.

QA's handover: `first-rows-qa.patch` (sha256 `209831ba…`), one file (`tests/failure_injection/test_s04_goal.py`, +45 −10), on top of the SR-156 tree. The evidence folder's `SHA256SUMS` is `4d77d507…`, and every file in the folder matches it. I read the patch, applied it to a copy of the test file, and read QA's run summaries and the failure line of each red run. **I ran none of these stack runs myself.**

- **Cause:** the old guard compared the rows with a sequence that counted attempts. When a customer was slow, no two first bookings met in `spend_months`, and the guard said so ("assert 1 > 1"). With customers 2 and 3 delayed on purpose, the old test was red 2 of 2 on `6637b70` without SR-153, and 2 of 2 on the new tree, with the hosted run's message. Without the delay it was green 2 of 2 on each. **The red job is a property of the test, not of SR-153.**
- **The meeting made certain (and stricter):** the new guard (`qa_meet.met`) is set only when two transactions, at the same moment, hold the test's shared advisory lock on the same key inside the index expression. The test's index comes before the primary key in OID order. So both had looked for the row, found nothing, and were inserting it. That is the race of SR-151 itself. A counted attempt could also have come from a retry for any other reason. Then a leader goes first, and the other waits until the row is in all indexes (the test's last index), or at most 4 s. So the conflict really reaches the primary key. The new test was green with delays of 0 to 12 s, 10 of 10 under load (6 busy loops, cores 0,1, load up to 11.4), 3 of 3 without load, and tests/ci 1910 passed.
- **SR-151's fault red again:** with SR-151's old code the test was red 3 of 3 with its own message "a goal pauses, although there is money" (`spend_window_conflict`). It was also red with the day half alone (2 of 2) and the month half alone (2 of 2). With customers arranged so that nobody meets, it was red with "vacuous: … 'f' == 't'" (`fix_lonely_12`).
- **My reading:**
  - **Product behaviour:** the test's locks use the two-number form with classes 7001 to 7004. The product uses 5002 (tenant gate), and 5001, 5009 and 5010 are planned. These are disjoint, and `present()` filters by class and by the two-number form. The functions are `SECURITY DEFINER`, owned by the login that runs the test's setup SQL. I did not look up which login that is. If it is not a product login, then no product login gets a new right, and SR-153's `ADVISORY_RIGHTS` are unchanged. The indexes are put in after the processes' start check, as before. What changes is timing (up to 4 s inside an `INSERT`, below the 5 s lock limit) and, for up to 24 lonely first bookings, an error (`P0001`) that rolls the booking back so that Temporal asks again. That is an extra path into the product, not a weaker one.
  - **Can the 4 s end hide a ledger fault?** A second model call after such an end is caught: exactly 60 asks. A false pause is caught (`paused()`, `said`), and so is a wrong end state (`("running", 3)` for all 12 goals). **Not caught: a booking whose retry adds its spend twice.** There is money for all goals, so nothing pauses. **Condition C-55.8:** for each customer and window, the test also asserts that the sum in `spend_days` and in `spend_months` equals the sum of the measured calls. It is one line. Planted fault: the retry books its amount again. Until this is in, I say: the test shows "no false pause and no second call", not "every amount once".
  - **A single goal:** red by the 120 s limit ("not within 120 s: all the work", `fix_lonely_1`, 142 s), not by its own message. 24 ends of 4 s plus Temporal's waits exceed the limit. **Accepted:** it is red either way. The comment should say that with too few goals the limit comes first.
  - **Verdict:** yes to the fix, with condition C-55.8. Until FI part s04 is through on this tree (§55.7), the red job on pull request 5 is explained but not closed.
- **C-55.8 met** (QA's second version `first-rows-qa-v2.patch`, sha256 `804ede95…`, it takes the place of `209831ba…`). It changes only `tests/failure_injection/test_s04_goal.py`, +54 −10. I applied it to that file of `6637b70` (blob `7e69b1c`); the result is `f26137cf…`, as QA says. I read the patch and QA's logs; their hashes fit `SHA256SUMS_v2`. **I ran none of these runs.**
  - **The check:** the inspector login reads both sides. On one side, the counters of `spend_days` for each customer and day, and the one row of `spend_months` for all customers. On the other, the sums of `charged_minor` of the measured settlements for each customer and day, and for the month. Both lists must have 4 rows and be equal. Message: "an amount is not booked exactly once …". There is no month per customer, because `spend_months` has one row for all.
  - **Planted faults.** Both are changes to `packages/usage/src/revenueos_usage/ledger.py` (`a8c50761…`, the file of `6637b70`). They are never written into the tree: the stage's processes get a changed copy through `PYTHONPATH`. QA made the diffs from those copies after the runs. The copies are older than the runs, and each differs from the file by the three lines of its diff; I checked both.
    - **The second try inside the transaction books again** (`v2_fault_twice_loop.diff`, `b1ce730b…`): after a refused row, `_change_counters` runs a second time.
    - **Temporal's second try books again** (`v2_fault_twice_attempt.diff`, `31580252…`): with `attempt > 1`, `_change_counters` runs a second time. Delays of 8 and 12 s make these ends happen for certain.
    - Each run shows 1 failed with that message (3418 booked against 1368 measured in the month, in the second one), **and 1 error.** The error is in the teardown: the stage's own ledger check ("day counters differ from the ledger") finds the same fault.
    - **The rule, as the coordinator has now written it exactly:** a fault counts when the test meant for it failed by itself, in its own body, with its message kept. An error in the set-up, or an error in place of that failure, means "not run". An error in the teardown after that failure does not take it away, if the output names its cause and the cause is the same fault. **So both faults count, each with its 1 error in the teardown.**
    - Controls green: one before the faults, one with the same delays, and three repeats after.
  - **SR-151's old code** is still red with its own message. The whole module: 28 passed. tests/ci 1910 passed.
  - **Not run on this version here:** the whole of FI part s04 (318). The run in §55.7 was on the version before, `a6f5f5fa…`. Only this file differs, and its module was run whole: less assurance than the whole part. **The hosted run of the pull request is the first whole run on this version.** It must be green before the owner is told that the job is closed.
  - **QA's correction:** the stage's ledger check at the end of every test already found a double booking, but as an error in the clean-up. Now the test itself fails, with words that say what is wrong.
  - **The login:** the setup SQL runs as the superuser of the throwaway cluster of the test (`psql` in the container). No product login runs it. `first`, `last` and `met` are `SECURITY DEFINER` with `search_path = pg_catalog`. Because of `GRANT USAGE … TO PUBLIC`, every login of that test database can call them. They only take advisory locks of classes 7001 to 7004, read `pg_locks`, sleep and count sequences in `qa_meet`. They exist only in the test's own database. **Acceptable.** **Low, later:** the guard reads `met` through the superuser, while the inspector could read it (D-20). Not needed for this patch.
  - **Verdict: C-55.8 is met.** The red job on pull request 5 is closed once the patch is in that pull request and its S04 job is green.

Next finding ID: SR-161.

## 56. Addition to §53: what the planted faults of SR-153 showed (2026-12-31)

*A dated addition, in the same commit as §55. §53 is not changed. Nothing in the product changed.*

### 56.1 What §53 said, and what was wrong

§53 said, under "Read, not run: the authors' runs so far": "Planted faults: 30 of 30 red". Its result named "the 30 planted faults". I took that from the authors' log, and from the word RED on each line. I did not look at the errors on each line.

The log `c-mutations.log` (sha256 `31367d6d…`) shows two controls without a fault, before and after, both green. It then shows faults 01 to 21 and 30 to 38. Fault 37 was run again on its own in `d-mutation37.log` (`305df3f0…`), as §53 says. In that log:

- **Faults 30, 31 and 32** (the rights step gives a role too little or too much): "47 passed, 136 deselected, 17 errors" each, **0 failed**. Seventeen tests could not even be set up, so nothing shows that any of these three faults was found. **Not shown.**
- **Faults 11** ("the command takes it shared") and **20** ("SIGTERM is not caught"): 12 and 24 failures, **with 14 errors each**. With errors beside them, the failures may come from the broken set-up and not from the fault. **Not shown.**
- **The other 25:** failures only, with a green control before and after. The failing tests are named, but not their messages. The runner counted exit code 1 as red and ran one fixed suite per group of files, not the tests meant for each fault. **Shown by failures, not in the new form.**

So §53's "30 of 30 red" was more than the log shows: **5 not shown, 25 only by failures.**

### 56.2 How it was found

While I was writing §55.7, I asked whether SR-156's 16 faults came from the same runner as J-12's run, which had been found void. That question led to all three runners being checked. The builder's runner for SR-153 counts every exit code 1 as red, errors included.

### 56.3 What I ran myself for §53, with output

- **The twelve planted faults against `tests/ci/check_shared_rows.py`.** First a clean control, 0 findings. Then each fault, each with the check's own finding message, put back after each. 10 red as they must be, 2 rightly green, as §53 says. The output was not written to a file at the time. **It was copied afterwards**, word for word, from my session record into a dated file (sha256 `9c9986e9…`).
- **The rights step** (`s04-operator.sh lock-rights`) on my own blank PostgreSQL, with a right too many planted for the agent role. The output was kept (`rights_probe.out`). The step failed, named the role, and left PUBLIC closed. This was one planted fault, not one of the authors' 30.

### 56.4 The new result

From now on a fault counts only in the new form:
- a control without a fault comes first;
- only the tests meant for each fault are run;
- the full output is kept;
- an error counts as not run;
- a fault is red only if a test meant for it failed by itself.

The builder ran the five again with a runner that keeps these rules (sha256 `065985a0…`) and wrote the missing test. I read the runner, the logs and each output file. I ran none of these runs.

- **Fault 20** ("SIGTERM is not caught"). The old fault was badly made: it gave Python an invalid handler, so the program broke at its end and with it the set-up. The new fault leaves the handler at its default. Log `faults.log` (sha256 `78c18ad8…`); the control is green before and after. `test_a_command_that_ends_while_it_waits_stored_nothing[SIGTERM]` fails by itself: exit code −15 instead of 2. **Shown.**
- **Fault 11** ("the command takes the gate shared"), same log. The two meant tests fail by themselves, with no error. `test_both_sides_of_the_gate_meet` fails with "permission denied for function pg_advisory_xact_lock_shared". `test_an_effect_does_not_pass_a_suspension_that_waits` fails because the suspension does not wait, since its command was refused. **Shown, but by the rights:** the command's login has no right to the shared form. That a test sees the wrong kind of lock by itself is not shown. **Fault 11b** shows it: the shared form, and the right to it given to the command's login on the builder's throwaway stack before the run, so that the control has it too (log `faults-11b.log`, `8876d6ef…`). Control green before and after. Both meant tests are red for the kind of lock: the effect does not wait, and "DID NOT RAISE OperationalError". **Shown, also by the kind of lock.**
- **Faults 30, 31, 32** (the rights step's list is wrong). The step itself refuses, reads the rights back, and names the wrong right. That stops the set-up, so the runs of 30, 31 and 32 alone are NOT RUN (errors; log `faults-1.log`, `cc0a26fa…`).
  - With the reading back also taken out (30b, 31b, 32b), each is red by failures alone; one is `test_only_the_reviewed_roles_may_take_an_advisory_lock`. The controls of that log are green before and after.
  - The new test `test_the_rights_step_refuses_its_own_mistake` (tests-only patch `156006cf…`, §55.7) asserts the refusal with its message for exactly these three lists, plus a fourth. I compared the texts. Taken out, the reading back (fault 38) makes all 4 cases red, with the control green before and after (log `faults-new.log`, `7f2e9cf0…`, on the builder's tree for these runs). I checked that the tree equals `6637b70` with the four patches.
  - **Shown.**
- **The other 25:** run again on the committed text, with the meant tests of the builder's list (log `faults-rest.log`, sha256 `63c407b2…`, one output file per fault). I checked that the tree's files of SR-153 (code, tests and the rights step) are those of `9a1291b`. Controls green before and after: 19 and 19 passed.
  - **All 25 red**, each by failures of its meant tests, with no error.
  - **Less clear, but red by the fault itself:**
    - 05 and 06 end by the database's time limit for a transaction, not by the command's own limit;
    - 07's test raises "not enough values to unpack" in its own look;
    - 34 reaches the stub that stands where a database would be.
  - **17 ("lock of the session")** is red, like 11, only because the app's login has no right to the session form ("permission denied for function pg_advisory_lock_shared"). That the test sees the kind of lock by itself is not shown. The rights are watched by faults 31 and 35 to 38. A fault 17b with that right given would show it; it is asked for, and it does not hold SR-153.
  - **Shown.**
- **So all 30 faults of §53's run are now shown in the new form:** the five above and these 25. 11 and 17 are red through the rights; 11 is also shown by itself (11b). SR-153 is complete with this addition; it closes when the patch is merged to `main`.

**Cached bytecode** (the gap of the runner in §55.7): it changes none of the results here. Faults 30 to 32 and 38 are in a shell file. Faults 11 and 20 change two different files, and neither faulted file has the length of its original. The other 25 and 11b run with the runner as it is (`065985a0…`), so that nothing changes between J-12 and SR-153. They are safe through the lengths as well. In the order of the spec, no two faults that follow each other in one file have the same length (I computed this from the builder's list and tree). 04, 06 and 15 are as long as the original, but the `.pyc` on disk is then that of another fault, with another length. If 11b changes `advisory_locks.py` as 11 does, it is the same code, so a cached copy would do no harm.

SR-153 closes only when this addition is complete and the patch is merged to `main`.

Next finding ID: SR-161.
