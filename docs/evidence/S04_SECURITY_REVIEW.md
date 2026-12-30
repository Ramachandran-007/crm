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
