# S02 Gate — Evidence and Sign-off

**Status: SIGNED. The owner approved the S02 gate on 2026-12-25 (§13).**

| Field | Value |
|---|---|
| Commit under test | `0dd963257351cfbe94922418587c34e61cadc891`, branch `claude/loving-feynman-dqvv4d`, no uncommitted file before and after the runs (the orchestrator's `git status`, not logged); the gate-s01 and gate-fi logs print this commit |
| Date (UTC) | 2026-12-25, runs 15:58 to 16:22 |
| Run by | Orchestrator. Independent run: security reviewer (§5) |
| Environment | Local cloud sandbox, PostgreSQL 17.12 in Docker (digest-pinned), synthetic data only. No production, cloud, paid or customer resource |
| Binding rules | Blueprint, stage table, S02; `docs/decisions/S02-ratified.md` D-26 to D-52; `docs/security/S02_SECURITY_TEST_LIST.md` §7 |
| Logs | `docs/evidence/s02_gate_0dd9632/`, checksums in `SHA256SUMS` |

## 1. What S02 added

- Commands to pause, resume and cancel a goal, with a fixed table of allowed steps.
- A permanent event history per goal, and a page to read it.
- One audit record for each command, also for a refused one.
- A relay that delivers each event to a first consumer. It can deliver twice, and the consumer counts once.
- A command that deletes expired idempotency keys, under its own database role.

**Resume (D-45).** In S02 no real goal can be resumed: the product has no step that starts work on a goal. Resume success is tested with synthetic fixture goals only.

## 2. Runs on `0dd9632`

| # | Command | Result (actual output) | Log |
|---|---|---|---|
| G1 | `make gate-s01` | **`1758 passed, 1 warning, 3 excluded in 396.90s`**; 0 failed, 0 errors, 0 skipped; floor 1758 in 52 modules; superuser audit `0 violation(s)`; `RESULT: PASS` | `gate-s01.log` |
| G2 | `make gate-fi` | **`153 passed in 495.47s`**; 0 failed, 0 errors, 0 skipped, 0 excluded; floor 153, 8 modules each with its pinned count; `RESULT: PASS` | `gate-fi.log` |
| G3 | `make gate-a07` | **`14 passed in 12.55s`**; superuser audit `0 violation(s)`; `RESULT: PASS` | `gate-a07.log` |
| G4 | `make test STACK=gate` | contracts `1826 passed`; persistence `354 passed`; API `1134 passed`; workers `101 passed`; QA dev mode `884 passed, 1030 skipped`; `all suites passed` | `test.log` |
| G5 | `make scan`, `make lint`, `make typecheck` | pins 0 findings; `secret-scan: PASS` (12 known history findings, 0 new); `No known vulnerabilities found` twice; `All checks passed!`; `no issues found in 68 source files` | `scan.log`, `lint.log`, `typecheck.log` |
| G6 | `make demo-s02` | 33 checks as expected, 0 different; operator check for stuck events `0 finding(s), exit code 0`; superuser audit ok; `DEMO RESULT: PASS` | `demo-s02.log` |

The 1030 skips in G4 are by design: those rows need a database and run in G1 and G2, where a skip is a failure.

### 2.1 The owner's own demo runs

On the owner's computer (Ubuntu 22.04 in WSL), 2026-12-25, after `git pull` to `0dd9632` and `make bootstrap`. The output is what the owner pasted; the shell prompt lines are left out. Who ran it, and on which machine, is the owner's statement; the owner confirms it in §9. Files: `docs/evidence/s02_owner_demo/`.

| Run | Result | File |
|---|---|---|
| 1 and 2 | **Not started:** "docker daemon not reachable". Docker was running, but the terminal had no permission to use it (the owner's account; the output does not say so). Both attempts gave the same two lines | `run1-0dd9632-NOT-STARTED.txt` |
| 3 | **PASS.** 33 checks as expected, 0 different; stuck events 0; superuser audit ok; `DEMO RESULT: PASS` | `run3-0dd9632-PASS.txt` |

## 3. Exit criteria of S02 (blueprint)

| Criterion | Evidence | Result |
|---|---|---|
| Outbox crash recovery | G2: relay, PostgreSQL and API killed at fixed points; no event lost, none counted twice (`test_s02_relay_crash.py`) | PASS |
| Invalid transition denied | G1: every cell of the state table, 30 of 30 (`test_s02_transitions.py`) | PASS |
| Dedupe under concurrency | G2: one event handed over 8 times at the same moment has one effect; one winner per claim. G1: identical and competing requests at the same moment | PASS |
| Security test rows S02-SEC-01 to -57 | `ROWS.md`: 56 covered by tests, all passed; row 57 is proven by the secret scan (G5) | PASS |
| Rows S02-SEC-58 to -62 | Deferred, with a due stage (§7) | DEFERRED |
| Security review | §5 | PASS: nothing blocks the owner's decision |
| Hosted CI | §12 | PASS: all 7 jobs |
| Owner's demo | §2.1 | PASS (owner's computer) |
| Owner's teach-back | §10 | Done |
| Owner's sign-off | §13 | APPROVED |

`check_rows.py` compared the 502 test IDs of `ROWS.md` with the JUnit files of G1 and G2: every one exists and passed. The JUnit files are not committed: `build/gate-s01/s01-gate-junit.xml` sha256 `71b2a54652b06fd36a49779d602093c875abe69377c3270198a94975314d1c5e`, `build/gate-fi/fi-junit.xml` sha256 `65399d12c39d545558b52524658da69453993cea10005ceb7ec9f3c6eed9594a`.

## 4. What the tests found before this gate

The first version of `ROWS.md` showed 13 rows covered only in part. The tests written to close them found a real fault, and the review of the fix found more of the same kind:

- **The migration, two operator steps and the inspector script did not fully refuse or remove role memberships** (SR-109 to SR-113). A database role that had been made a member of the owner role was accepted. The API, the relay and the purge command refuse such a role when they start, so this was a missing second layer. Fixed, and tested for every way found.
- Earlier reviews by the reviewer and by the orchestrator had missed it.

## 5. Security review

`docs/evidence/S02_SECURITY_REVIEW.md` §1 to §28: all S02 code, tests and scripts in this commit are approved.

**The reviewer's own run on this commit (§29):** own git worktree, own passwords and random ports. Two lines differed from the commit: the project names of the two stacks.

| Run | Result |
|---|---|
| gate-s01 | 1758 passed, 3 excluded, audit 0 violations |
| gate-a07 | 14 passed, audit 0 violations |
| gate-fi | 153 passed |
| Secret scan | PASS |

The reviewer also compared the three gate logs of §2 with their claims: they match, and the pinned minimum counts are the reviewed ones.

## 6. Hosted CI

GitHub Actions runs for a pull request or a push to `main`. The run on the S02 pull request is in §12.

## 7. Open points

Findings of S02 that are still open or accepted (reviewer's list, review §29). None blocks the gate. Every other finding from SR-64 to SR-114 is closed.

| Finding | What | State | Due |
|---|---|---|---|
| SR-75 | No rate limiter in front of audited refusals (row 59) | Accepted | First non-local deployment |
| SR-83 | Relay and dispatcher are one process that holds both connection strings (row 58) | Accepted | First non-local deployment |
| SR-82 | Total row counts per table are visible to every database role (row 61) | Residual | Before a pilot with more than one real tenant |
| SR-84 | One receipt per event, not one per consumer (row 62) | Deferred | Before S03 |
| SR-85, item 2 | No monitor for held events outside the relay (row 62) | Deferred | Before S03 |
| SR-102 | A tenant with many failing events delays the retries of other tenants (first attempts are not affected) | Open, low | Before the pilot profile |
| SR-103 | After an outage the relay claims again on every poll, without a pause | Open, low | Before the pilot profile |
| SR-108 | Two ways around the name check for gate records, and a few harmless names refused | Open, low | Before S03 |
| SR-114 | If the demo's outer process is killed with `kill -9`, the inner one goes on and leaves its stack behind | Open, low | Before the demo is used again after this gate |

Also found by the owner's first try of the demo: when the terminal has no permission to use Docker, the demo says "docker daemon not reachable", which is misleading. To be fixed with SR-114.

| Deferred row | What | Due |
|---|---|---|
| S02-SEC-58 | Relay and dispatcher as separate processes, each with its own connection string | First non-local deployment |
| S02-SEC-59 | Rate limiter in front of audited refusals | First non-local deployment |
| S02-SEC-60 | Database changes in two steps (expand, then contract), so the old API keeps working during a migration | First non-local deployment |
| S02-SEC-61 | Visibility of row counts, judged again | Before a pilot with more than one real tenant |
| S02-SEC-62 | Delivery for suspended tenants, a receipt per consumer, and an outside monitor for held events | Before S03 |

Open questions for the owner, each with a safe default in use (`ADR_QUESTIONS.md`): Q-153, Q-163 to Q-169, Q-172, Q-174. None blocks S02. `adr-009` to `adr-012` still wait for the owner's acceptance.

**Speed.** First measurements are in `docs/evidence/s02_baseline/BASELINE.md`, taken on `3270c89`. There is no pass mark.

## 8. Gate configuration under test

| File | Role | sha256 |
|---|---|---|
| `tests/gate_exclusions.toml` | Named exclusion of S01-SEC-80 (3 test IDs), extended to S02 by D-52 | `5d213513ce0d69a3a2720c2e25ff4efa18b79c8ec39ced99920eef57f1444dd7` |
| `tests/revenueos_gate.py` | Rules and expiry of the exclusion | `bd476a9f3996f6a92cce49d661bd4eee04feebb1d9c01ef324c443f7df3b61e5` |
| `tests/security/test_input_limits.py` | Compensating control S01-SEC-79, unchanged since S01 | `88f2815fbb6a61bc2e4c263a4aefc13ee96591e5708b8d308ad8d04d8b376fe0` |
| `tests/acceptance/test_error_precedence.py` | Compensating control S01-SEC-79, unchanged since S01 | `2af5ee46529038308d47ed1ab09453907db64b04d3f70d1ad698180d6e61e2a9` |
| `tests/ci/check_gate_report.py` | Pinned minimum counts (1758 and 153) | `f1da3d6fe3d3d6d2c983319c1edd16a00e333d96665ebb6a3e445d846e664225` |

The 3 excluded tests are reported as EXCLUDED, never as passed. The exclusion ends with S02.

## 9. Human sign-off (owner)

**Before any S02 work is merged to `main`** (the owner's condition from S01, SR-54 and SR-63): agent sessions use their own GitHub account without admin rights, and `main` requires the owner's approval. State: the settings are in place since 2026-12-25 (§11). **Met:** the owner reported that GitHub Actions cannot create or approve pull requests, and the second account opened pull request 2.

**How S02 is signed.** The owner's approving review of pull request 2, on its last commit, is the signature. It approves the S02 gate and accepts the open points of §7, and it confirms that the owner ran the demo (§2.1) and gave the teach-back (§10). The signature (review ID, reviewer, commit, time) is recorded here in the first commit after the merge, before any S03 work, and checked by the security reviewer against GitHub. That commit lists this file in FROZEN.toml as a signed gate. It reaches `main` with the next pull request, which the owner approves. To refuse, the owner requests changes instead. An approval whose text lists changes means APPROVED WITH CHANGES; those changes are made before S03 starts.

| Item | Decision |
|---|---|
| S02 demo seen (`make demo-s02`, own computer) | ☐ |
| Teach-back done | ☐ |
| Local database updated for S02 (step A, migration, step B), or none exists (§10.1) | ☐ |
| Hosted CI on the S02 pull request | ☐ |
| Open points in §7 accepted | ☐ |
| **S02 gate** | ☐ APPROVED ☐ APPROVED WITH CHANGES ☐ BLOCKED |
| Name / date | |

## 10. Teach-back (appended 2026-12-25)

The orchestrator asked three questions about the owner's demo output in the session. The answers are the owner's, copied word for word.

1. **Step 2: why is it right for now that a paused goal cannot be resumed?** "Resuming isn't supported yet in this stage (S02), so refusing it keeps the state machine safe and prevents unexpected behavior until the resume feature is properly built and tested."
2. **Step 5: why is "not found" better than "not allowed"?** "Returning "not allowed" would tell Tenant B that Tenant A's goal actually exists. Returning "not found" hides whether the record exists at all, keeping each tenant's data completely isolated."
3. **Step 8: why was an event that was sent twice counted once?** "The consumer handles deliveries idempotently by tracking the event ID, so when the same event arrives a second time after the relay restarts, it recognizes it as already processed and doesn't count it again."

Orchestrator's note: answers 2 and 3 match the system. Answer 1 is right about the refusal. One detail: the resume command itself is built, and tested on synthetic fixture goals (§1). It is refused because nothing starts work on a goal before S03, so there is no work to go back to.

This section does not sign anything. §9 stays blank until the owner decides.

### 10.1 Local database on the owner's computer

On 2026-12-25 the owner listed all Docker containers and volumes on their computer and pasted the output into the session: both lists were empty (on the Docker daemon that terminal reaches). So there is no local database to update for S02. A new one is set up with step A, `make migrate`, step B and the inspector script, in that order: `infra/local/README.md`, "S02 roles: operator steps".

## 11. Merge condition: accounts and the rule for `main` (appended 2026-12-25)

The owner changed the settings on GitHub. The orchestrator read them back with `gh api`, read-only.

| Part of the condition | Read back | UTC |
|---|---|---|
| Agent sessions use their own GitHub account without admin rights | This session now uses the second account. Rights on the repository: read, triage and write (push); not maintain, not admin | 16:59 |
| `main` requires the owner's approval | `protect-main` is active: 1 approval, review from code owners, stale approvals dismissed on a new push, approval of the last push, no bypass actor (read with the owner's account; for the second account `current_user_can_bypass` is never). The two required checks are unchanged | 16:56 |

- **Not checked:** whether GitHub Actions may create and approve pull requests. This session cannot read that setting. The owner later reported in the session that it is off and that the default workflow permission is read-only.
- **Code owners:** `main` still has the shorter list from S01; the line for every file arrives with the S02 merge. For the S02 pull request this is harmless if the second account opens it, because an author cannot approve their own pull request (review §31).
- Whether the session can merge or change the rule was not tried.

## 12. Hosted CI and the merge (appended 2026-12-25)

| Field | Value |
|---|---|
| Run | https://github.com/Ramachandran-007/crm/actions/runs/51819086649 (`pull_request`, attempt 1, 17:05 to 17:12 UTC): **all 7 jobs green** |
| Commit | `4d62b9b`, checked out as its merge `12e2e38` into `main` at `4b242b7` |
| Main gate (G1-G3) | `1758 passed, 1 warning, 3 excluded in 301.50s`; floor and exclusions OK; audit 0 violations |
| Failure injection (G4) | `153 passed in 389.99s`; floor OK |
| A-07 gate | `14 passed in 4.68s`; audit 0 violations |
| All suites | contracts 1826, persistence 354, API 1134, workers 101 passed; QA dev mode `884 passed, 1030 skipped`; audit 0 violations |
| Static | lint, types and pins OK; CI rows `542 passed`; frozen records and question IDs 0 findings |
| Scans | Secret scan PASS; no known vulnerabilities |
| Logs | `docs/evidence/s02_gate_hosted_4d62b9b/`, checksums in `SHA256SUMS` |

The commit that adds this section changes documents only. The checks run again on it. All 7 jobs must be green on it, and the owner's approval must be given on it, before the merge.

**Who merges.** On 2026-12-25 the owner wrote in the session: "take a control and dont ask me for pr, merge, push". From then on the orchestrator pushes, opens pull requests and merges without asking first. The orchestrator merges only what the owner has approved on GitHub, with green checks, and signs nothing for the owner. This covers pull requests, pushes and merges only. Everything else that AGENTS.md does not authorize stays as it is: no deployment, cloud resources, real messages or paid model spend.

## 13. Owner's signature and the merge (appended 2026-12-25)

Copied from GitHub by the orchestrator, as §9 describes. The table in §9 stays as the owner saw it when approving.

| Field | Value |
|---|---|
| Decision | **S02 gate: APPROVED**, no text in the review, so no changes asked |
| Signature | Approving review `6509372947` of pull request 2 |
| Reviewer | `Ramachandran-007`, repository owner |
| Commit approved | `889e44ff9a32b04aea64ae98c3c558dc80171daa` |
| Time | 2026-12-25 17:26:37 UTC |
| Hosted checks on that commit | All 7 jobs green |
| Merge | `219cacafb1f334264b6a504aa381de4fbae88ca0`, a merge commit, 17:26:57 UTC, by the orchestrator with the agent account. Parents: `4b242b7` (`main`) and `889e44f` (the approved commit) |

By §9 this review approves the gate, accepts the open points of §7, and confirms the demo (§2.1) and the teach-back (§10). There was no local database to update (§10.1).

This file is listed in `FROZEN.toml` as a signed gate in the commit right after this one, because the list takes its values from committed content.
