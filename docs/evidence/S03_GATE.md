# S03 Gate — Evidence and Sign-off

**Status: SIGNED. The owner approved the S03 gate on 2026-12-27 (§12).**

| Field | Value |
|---|---|
| Commit under test | `8e7b0fa2150596494c85ae11b7c3264edd80a25b`, branch `claude/loving-feynman-dqvv4d`, no uncommitted file before and after the runs (`tree.log`) |
| Date (UTC) | 2026-12-27, 12:14 to 13:34 |
| Run by | Orchestrator. Independent run: security reviewer (§5) |
| Environment | Local cloud sandbox. PostgreSQL 17 and the Temporal development server in Docker, both pinned by digest. Synthetic data only. No production, cloud, paid or customer resource, no message, no model call |
| Binding rules | Blueprint, stage table, S03; `docs/decisions/S03-ratified.md` D-53 to D-60; `docs/security/S03_SECURITY_TEST_LIST.md` v1.11 §7 |
| Logs | `docs/evidence/s03_gate_8e7b0fa/`, checksums in `SHA256SUMS` |

## 1. What S03 added

- Work on a goal now starts by itself. Each goal has one durable workflow in Temporal. A crashed program goes on where it stopped.
- PostgreSQL stays the authority. If Temporal loses everything, the workflows are started again and no effect is repeated.
- Every effect has a fixed key, written in the same transaction. A second try finds the key and changes nothing.
- A pause or cancel stops the next step, even if the message to the workflow is lost.
- A goal fails when its deadline passes, also while it is paused (D-56).
- A monitor with read-only access finds forgotten or stuck goals and starts a missing workflow (D-53).

**What S03 does not do.** The steps are synthetic. No goal becomes `completed` (D-57), nothing is sent, and no model is called.

## 2. Runs on `8e7b0fa`

| # | Command | Result (actual output) | Log |
|---|---|---|---|
| G1 | `make gate-s01` | **`2361 passed, 1 warning, 3 excluded in 388.03s`**; 0 failed, 0 errors, 0 skipped; floor 2361 in 59 modules; superuser audit `0 violation(s)`; `RESULT: PASS` | `gate-s01.log` |
| G2 | `make gate-fi` | Part s03: **`93 passed in 1296.23s`**, 5 modules. Part base, second start: **`193 passed in 681.69s`**, 9 modules. 0 failed, 0 errors, 0 skipped, 0 excluded; `RESULT: PASS` for each. The first start of part base failed before any test (§2.1) | `gate-fi.log`, `fi-base-repeat.log` |
| G3 | `make gate-a07` | **`14 passed in 9.65s`**; superuser audit `0 violation(s)`; `RESULT: PASS` | `gate-a07.log` |
| G4 | `make test STACK=gate`, `make audit-superuser STACK=gate` | Second run: contracts `2074 passed`; persistence `484 passed`; API `1155 passed`; workers `322 passed`; orchestrator `125 passed`; QA dev mode `1482 passed, 1168 skipped`; `all suites passed`; audit `0 violation(s)`. The first run failed (§2.1) | `test-2.log`, `audit-superuser-2.log` |
| G5 | `make lint`, `typecheck`, `scan`, `scan-source REQUIRE_BASE=1`, `scan-one-writer` | `All checks passed!`; `no issues found in 82 source files`; pins 0 findings; `secret-scan: PASS` (12 known history findings, 0 new); `No known vulnerabilities found` twice; imports, 8 history files, ports and one-writer 0 findings | logs of the same names |
| G6 | `make demo`, `demo-s02`, `demo-s03` | 15, 35 and 27 checks as expected, 0 different; `DEMO RESULT: PASS` three times. `make demo` needed a second start (§2.1) | `demo-2.log`, `demo-s02.log`, `demo-s03.log` |

The skips in G4 are by design: those rows need a database and run in G1 and G2, where a skip is a failure.

### 2.1 First starts that failed

All on the same commit, with a clean tree. The logs are kept. The reviewer checked each cause (review §30). `fi-base-repeat.log` is the file that `tree.log` and the review call `gate-fi-base-2`: the check of gate record names refuses that name. In `gate-fi.log`, line 114, one value is replaced by `<removed>`: the fingerprint of the synthetic public test key, which the secret scan takes for a key (sha256 of the unchanged log: `59362c21d55ca602475ca682e9606ff6540aa4464dccea57ef19b250026cd018`).

| Run | What happened | Cause | Repeat |
|---|---|---|---|
| `make gate-fi`, part base | No test ran. The helper API could not take port 58102: "address already in use" (`gate-fi.log`) | Probable, not proven: the port lies in the range that Linux uses for outgoing connections, and one held it for a moment (SR-131) | Part base alone: PASS. The reviewer rules that it counts beside part s03; the reviewer's own run has both parts green at once |
| `make demo` | Refused to start (`demo.log`) | The orchestrator's run order: `gate-a07` had left its stack up | PASS |
| `make test STACK=gate` | Persistence `342 passed, 142 errors`; the other suites passed; audit `39 violation(s)` (`test-1-FAILED.txt`, `audit-superuser.log`) | The orchestrator's run order: it used the database that `gate-a07` had left. The migration refused to delete the stored operations, as it must. All 39 audit lines are `gate-a07`'s own operator steps | On a blank database: PASS |

## 3. Exit criteria of S03 (blueprint)

| Criterion | Evidence | Result |
|---|---|---|
| Kill workers mid-operation | G2: activity worker killed at three points of three operations, workflow worker killed (W1, W2, W3) | PASS |
| No lost goal | G2: relay, API, monitor, workers and Temporal killed, also with all Temporal data lost (W4, W4b, W5, W8 to W12). Afterwards the monitor and the operator check find nothing (§4) | PASS |
| Repeated effects blocked | G2: every step of every goal ran exactly once after the kills | PASS |
| Synthetic goal runs through a durable workflow | G2, and `make demo-s03` (G6) | PASS |
| Security test rows S03-SEC-01 to -57, -65 and -67 | `ROWS.md`: 57 covered by tests, all passed. Rows 52 and 57 are proven by job output: `scan.log` here, and the hosted jobs (§11) | PASS |
| Rows S03-SEC-58 to -64, -66 and -68 | Deferred, with a due stage (§7) | DEFERRED |
| Security review | §5 | PASS: nothing blocks the owner's decision |
| Hosted CI | §11 | Appended after the pull request is open |
| Owner's own demo run | Not done. Offered: `make demo-s03` | NOT DONE |
| Owner's teach-back | §10 | NOT DONE |
| Owner's sign-off | §9 | Open |

`check_rows.py` compared `ROWS.md` with the JUnit files of G1 and G2: "773 testcase IDs and 193 table entries checked, 0 problem(s)". The JUnit files are not committed. sha256: gate-s01 `04fd57567c37937c54463ac203a62049e435be761fc95578a5aba4611eb6c494`, part base `21ad2eda369c14a2cf17cac11a2e43eb9b90a069aded2f1ce7a52232c154ebc9`, part s03 `5be74b4a962d4c8bd3bf2278ce0d00f2c3d6b231da8033f0ae24c0b5250c6041`.

## 4. Points of test list §7 rule 9

`ROWS.md` §6 names the evidence for each point. In short:

| Point | Output |
|---|---|
| Monitor after the kill tests | `monitor --once` twice, normal limit and 1 s: exit code 0, 0 findings, 44 goals (`gate-fi.log`) |
| Operator check of held events after the kill tests | `0 finding(s)`, exit code 0 (`gate-fi.log`). This check only sees events held for longer than an hour. That every event was delivered is what the test itself waits for before it |
| History files | 8 files, 0 findings (`scan-source.log`). `main` holds none yet, so there is nothing to compare with on this first pull request |
| Replay | All 8 recorded histories replay with today's workflow code (G1, `tests/ci/test_s03_replay.py`) |
| Old S02 relay on the new database (row 38) | Refused with exit 3, nothing changed; the same relay works on the old schema (`row38-probe.md`, on this commit) |
| Time-skipping test server | Not used: no file names it. Every Temporal server is the pinned image |
| Owner's rulings used | D-53 to D-60. The defaults OD-1 to OD-12 of the design are not rulings |

## 5. Security review

`docs/evidence/S03_SECURITY_REVIEW.md` §1 to §30: all S03 code, tests and scripts in this commit are approved. All 12 deliberate-fault rows turned red as required (§27, §30).

**The reviewer's own run on this commit (§30):** own clone, own passwords and random ports. Only the project names and ports of the stacks differed from the commit.

| Run | Result |
|---|---|
| gate-s01 | 2361 passed, 3 excluded, audit 0 violations |
| gate-a07 | 14 passed, audit 0 violations |
| gate-fi, both parts | 193 and 93 passed |
| Secret scan | PASS |

## 6. What the tests and reviews found before this gate

- **The scan of the workflow histories never opened the contents.** Its earlier green results proved nothing about them. Fixed, with 12 tests; the histories hold nothing private.
- **One relay test failed on a busy machine.** Cause: a lease of 20 ms in the test. The test was replaced; the relay had no fault.
- **The monitor reported a false alert when it was stopped in the middle of a round.** Fixed.
- **The check of the database migrations did not pin every file.** Now all four are pinned, and extra or missing files are found.
- **Several rows had no test, or a test that did not prove the row**, among them 03, 04, 09, 10, 16, 18, 20, 22, 23, 32, 53 and 55 (`ROWS.md` §8). Each was closed before this gate.

## 7. Open points

None blocks the gate. Every other finding from SR-115 to SR-131 is closed.

| Finding | What | State | Due |
|---|---|---|---|
| SR-115 | The merge commit of S02 shows the second account's e-mail address in the public history of `main`. `main` is not rewritten | Residual; owner's setting is open | **Before the merge of S03** |
| SR-127 | `main` does not require the two crash-test jobs, so a red run does not block a merge by itself | Open, low; owner's setting | **Before the merge of S03** |
| SR-131 | The fixed local ports of the test stacks lie in the range for outgoing connections, so a stack sometimes cannot start. It then fails; it never passes falsely | Open, low | The first S04 change |
| SR-122 | The tenant's status is read without a lock. A suspension at the same moment as an effect can be followed by that one effect | Accepted (design §7) | S04, before the first real effect |
| SR-124 | An event whose delivery by turns kills the relay and is refused is never quarantined. At most one kill per 300 s; the monitor reports it after 1 h | Accepted for local | Before the pilot profile |
| SR-103, rest | A database lost during a delivery, or a lost lease, costs each claimed event one attempt; 8 of these quarantine it for good (D-49, D-59) | Accepted for local | Before the pilot profile |
| SR-102 | A tenant with many failing events delays the retries of other tenants | Open, low | Before the pilot profile |
| SR-75 | No rate limiter in front of audited refusals | Accepted (S02) | First non-local deployment |
| SR-83 | The relay process also holds the app connection string | Accepted (S02) | First non-local deployment |
| SR-82 | Total row counts per table are visible to every database role | Residual (S02) | Before a pilot with more than one real tenant |
| Review §26.1 | Two ways around the check of the migration files. Both need write access to the source tree | Accepted | The next migration |
| Review §26.2 | Three recommendations for the history scan | Not findings | When the scan changes; S10 |

| Deferred row | What | Due |
|---|---|---|
| S03-SEC-58 | Activity worker with its own role and string; the relay holds no app string | First non-local deployment |
| S03-SEC-59 | Temporal with login, TLS, its own namespace, one credential per process | S10 |
| S03-SEC-60 | One delivery row per consumer | Before a second consumer |
| S03-SEC-61 | The monitor itself is watched; alerts leave the computer | S10 |
| S03-SEC-62 | The monitor's Temporal credential may only start goal workflows | With S03-SEC-59 |
| S03-SEC-63 | Fair retries per tenant | Before the pilot profile |
| S03-SEC-64 | Heartbeat for long activities; cancelling of external operations in progress | S04; S07 |
| S03-SEC-66 | Audit of the Rust packages inside `temporalio` | First non-local deployment |
| S03-SEC-68 | No work starts on a goal with a quarantined event | S04, before the first real effect |

Open questions for the owner, each with a safe default in use (`ADR_QUESTIONS.md`): Q-153, Q-163 to Q-169, Q-172, Q-174. Orchestrator defaults: Q-178, Q-179. None blocks S03. `adr-001` to `adr-013` still have the status Proposed.

**Speed and cost.** No new speed measurement was made in S03. Cost: none, no paid resource was used.

## 8. Gate configuration under test

| File | Role | sha256 |
|---|---|---|
| `tests/gate_exclusions.toml` | Named exclusion of S01-SEC-80 (3 test IDs), extended to S03 by D-58 | `0bf135fdf308a14d4f9e08cb39e7cd21c064c55ad5d661cb1230d0554971d358` |
| `tests/revenueos_gate.py` | Rules and expiry of the exclusion | `293f0adb9c21aa5fa2bc46b67045d809cc99f9d184f26684fbc1742d1355427c` |
| `tests/security/test_input_limits.py` | Compensating control S01-SEC-79, unchanged since S01 | `88f2815fbb6a61bc2e4c263a4aefc13ee96591e5708b8d308ad8d04d8b376fe0` |
| `tests/acceptance/test_error_precedence.py` | Compensating control S01-SEC-79, unchanged since S01 | `2af5ee46529038308d47ed1ab09453907db64b04d3f70d1ad698180d6e61e2a9` |
| `tests/ci/check_gate_report.py` | Pinned minimum counts (2361, 193 and 93) | `2e395af4e12712bb212f12aef50d705b7cd0a86abf1bec50d07d089e5b7251be` |

The 3 excluded upload-size tests are reported as EXCLUDED, never as passed. D-58 ends the exclusion with S03: from the S04 gate record on it is invalid.

## 9. Human sign-off (owner)

**How S03 is signed.** The same way as S02 (`S02_GATE.md` §9): the owner's approving review of the S03 pull request, on its last commit, is the signature. It means:

1. The S03 gate is approved, and the open points of §7 are accepted.
2. **The new read-only database role of the monitor is approved: `docs/decisions/S03-ratified.md` section 2** (D-27). Until then that section is only a proposal.
3. The owner knows that they did not run the demo themselves and that the teach-back is open (§10).

The signature is recorded here in the first commit after the merge, before any S04 work, and checked by the security reviewer against GitHub. To refuse, the owner requests changes instead. An approval whose text lists changes means APPROVED WITH CHANGES; those changes are made before S04 starts.

**Before the merge**, besides the approval: SR-115 and SR-127 (§7), and all 8 hosted jobs green on the approved commit. The orchestrator merges only then (S02_GATE.md §12, "Who merges").

| Item | Decision |
|---|---|
| Open points in §7 accepted | ☐ |
| Monitor role, S03-ratified section 2 | ☐ |
| **S03 gate** | ☐ APPROVED ☐ APPROVED WITH CHANGES ☐ BLOCKED |
| Name / date | |

## 10. Teach-back and the owner's computer

**Teach-back: not done.** On 2026-12-25 the owner wrote in the session: "take a control and dont ask me for pr, merge, push" (`S02_GATE.md` §12). The orchestrator reads that as a wish to be asked as little as possible, so the teach-back is offered and not asked for. That is the orchestrator's reading, not the owner's ruling. Without it, the blueprint (§19.5) says the learning exit criterion stays incomplete; it is recorded here as incomplete. Three questions, whenever the owner likes:

1. Why does the database decide, and not Temporal?
2. A worker crashes right after it saved its step. Why is the step not done twice?
3. Why may the monitor look at all customers, but see no goal text?

**Local database.** On 2026-12-25 the owner's listing of Docker containers and volumes was empty, on the Docker daemon that their terminal reaches (`S02_GATE.md` §10.1), so there was no local database. If one was made since, `docs/runbooks/S03_LOCAL_UPGRADE.md` brings it to S03 after the approval. The demo needs none.

## 11. Hosted CI (appended 2026-12-27)

| Field | Value |
|---|---|
| Pull request | 3, opened with the agent account |
| Run | https://github.com/Ramachandran-007/crm/actions/runs/52117815865 (`pull_request`, attempt 1, 13:46 to 14:09 UTC): **all 8 jobs green** |
| Commit | `5e86174`, checked out as its merge `c74aa59` into `main` at `219caca` |
| Main gate (G1-G3) | `2361 passed, 1 warning, 3 excluded in 376.33s`; floor and exclusions OK; audit 0 violations |
| Failure injection (G4) | `193 passed in 531.10s`; floor OK |
| S03 gate (kill tests) | `93 passed in 1325.78s`; floor OK; the operator check of held events `0 finding(s)` |
| A-07 gate | `14 passed in 6.30s`; audit 0 violations |
| All suites | contracts 2074, persistence 484, API 1155, workers 322, orchestrator 125 passed; QA dev mode `1482 passed, 1168 skipped`; audit 0 violations |
| Static | lint, types and pins OK; CI rows `1116 passed`; frozen records, question IDs, imports, history files, ports and one-writer 0 findings |
| Row 52 | Lock freshness and pin check in the static job; `No known vulnerabilities found` in the dependency audit |
| Row 57 | `secret-scan: PASS`, no new history finding |
| Logs | `docs/evidence/s03_gate_hosted_5e86174/`, checksums in `SHA256SUMS` |

`5e86174` differs from the commit under test (`8e7b0fa`) only in documents: this record, its evidence, the review, two README files and `FROZEN.toml`. The commits that add this section change documents only, too. The checks run again on them. All 8 jobs must be green on the last commit, and the owner's approval must be given on it, before the merge.

## 12. Owner's signature and the merge (appended 2026-12-27)

Copied from GitHub by the orchestrator, as §9 describes. The table in §9 stays as the owner saw it when approving.

| Field | Value |
|---|---|
| Decision | **S03 gate: APPROVED**, no text in the review, so no changes asked |
| Signature | Approving review `6522009090` of pull request 3 |
| Reviewer | `Ramachandran-007`, repository owner |
| Commit approved | `fcff0337d2b38576e7aa8f0c7953fb8728a3986e` |
| Time | 2026-12-27 15:02:39 UTC |
| Hosted checks on that commit | All 8 jobs green |
| Merge | `f8027e08796a8c26e95210935b1fd3d4a355a07e`, a merge commit, 15:03:04 UTC, by the orchestrator with the agent account. Parents: `219caca` (`main`) and `fcff033` (the approved commit) |

By §9 this review approves the gate, accepts the open points of §7, and approves the monitor role of `S03-ratified.md` section 2 (D-27), which is in force from now on.

**The two conditions before the merge were met:**

- **SR-115:** the owner reported the e-mail setting as done. The test merge commit that GitHub made afterwards, and the merge commit itself, show a no-reply address. The older merge commit `219caca` stays as it is.
- **SR-127:** the owner added both crash-test jobs to the required checks at 14:59 UTC. `protect-main` now requires 4 checks (read back with `gh api`).

Noticed for S04: the hosted job "all suites" took 20 and 26 minutes in the two runs; its limit is 30 minutes.

This file is listed in `FROZEN.toml` as a signed gate in the commit right after this one.
