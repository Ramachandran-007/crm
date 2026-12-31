# S04 Gate — Evidence and Sign-off

**Status: SIGNED. The owner approved the S04 gate on 2026-12-31 (§12).**

| Field | Value |
|---|---|
| Commit under test | `83a5f74b9a21b7bfa48b39298f51a312f422e5ec`, branch `claude/loving-feynman-dqvv4d`. It was made in seven steps on `1e0df8d`: `8018f66` (code and tests, 39 files), `2e0258e` (security review §46 and §47), `4d4a557` (`FROZEN.toml`), `6337f05` (seven test files and nothing else), `66ece1c` (security review §48), `97fd4ef` (`FROZEN.toml`) and `83a5f74` (four test files and nothing else). **The product files are the same since `8018f66`.** §2 says which run was on which commit |
| Date (UTC) | 2026-12-30. Seven suites from 14:49 to 15:50, the local runs for `4d4a557` from 17:15 to 19:02, GitHub from 19:02 to 19:38. For `97fd4ef`: 21:03 to 21:27 on our computer, GitHub from 21:28 to 22:03. For the final commit `83a5f74`: 22:56 to 23:01 on our computer, 23:33 to 23:37 again, on the commit itself; GitHub from 23:14 to 23:50 |
| Run by | Orchestrator. Independent run: security reviewer (§5) |
| Environment | Local cloud sandbox. PostgreSQL 17 and the Temporal development server in Docker, both pinned by digest. Synthetic data only. No production, cloud, paid or customer resource, no message. **No real model was called and no money was spent:** the only model is the mock in this repository (D-62) |
| Binding rules | Blueprint, stage table, S04; `docs/decisions/S04-ratified.md` D-61 to D-68; `docs/security/S04_SECURITY_TEST_LIST.md` v1.0, issued on 2026-12-30 (sha256 `1803f46818f61a3f81823886956fd0f36e3a3348eaf9c9141aa2a6a6e86379ef`), §7 |
| Logs | `docs/evidence/s04_gate_83a5f74/`, checksums in `SHA256SUMS`. In the logs the path of our working folder is shortened to `<work>`; `ORIGINALS.sha256` holds the sums of the logs as they were written. Those are the sums that this record and the review name |

## 1. What S04 added

- A goal now gets a plan. A model proposes at most 12 small tasks, and two kinds of specialists (research and qualification) do them one after the other.
- **The model proposes, code decides.** A model answer is a small, closed form without free text. It can't name a budget, a right, a customer or a status. A plan with one fault is thrown away as a whole.
- **Every tool goes through one guarded door.** It decides from the database, once when the tool is asked for and again just before it runs, and writes down both decisions. S04 has two tools, and both only read: a list of made-up companies, and the goal itself.
- **Money is reserved before a call and settled after it.** The lowest of four limits counts: 500 rupees per goal, the customer's own lower limit (D-64), 2,000 rupees per customer and day, 25,000 rupees per month for all. When less than one call is left, the goal stops as `paused_budget`, and new goals are refused with 429.
- Only a business owner can let such a goal go on, and only when there is money again (D-63). After 7 days it is cancelled.
- The program that talks to the model is a process of its own, with a very small database access of its own (D-61).
- The deadline now also ends goals that are running or blocked (D-65).
- The monitor finds five more things, among them lost calls, a call that cost more than was reserved, and a budget pause that nobody ended.

**What S04 does not do.** No real AI provider is connected: there is no code, no key and no switch for one (D-62; the blueprint's stage row names a "real model adapter", so this is a ruled departure). Nothing is sent, paid or deleted. No goal becomes `completed` (as D-57). How good the plans of a real model would be is not shown by anything here.

## 2. Runs for `83a5f74`

**Where the runs took place.** There were five places. The product files are the same in all five:

1. **The final copy.** Most local runs took place here. It equals `8018f66` in every file (sha256 of its hash list: `d097d69db09cf7f1a032befaed92e4277647a93aa27bd7799edda3a40b056fd9`). Before and after each run every file was compared with the list (the money tests used a database stack with a name of its own, so one name in one script differed there). The logs name `1e0df8d` as their commit, because the changes were not committed there yet.
2. **`4d4a557`.** It differs from the copy in two documents only: the security review and `FROZEN.toml`. The S04 part of G2, `tests/ci` and the run on GitHub took place on it.
3. **`97fd4ef`,** in clones: the second run on GitHub (§11), and the reviewer's own run of the EXIT rows (§5).
4. **A copy with the content of `83a5f74`.** It equals this commit in all 767 files, compared one by one (sha256 of its hash list: `29092c731ef6d5e84521a51e87c06f6a9243db00e910ef6e878fb574ebd576d1`). Lint, types, all scans and `tests/ci` ran on it, from 22:56 to 23:01 UTC, before the commit was made.
5. **`83a5f74` itself.** In a clean clone: `tests/ci`, the secret scan, and the checks of frozen records, question numbers and history files (23:33 to 23:37 UTC, `runs-83a5f74-commit.txt`). On GitHub: every part of G1 to G5 (§11).

**What still counts from places 1 to 3.** Between `4d4a557` and `83a5f74` ten files differ: eight test files and two documents, the security review and `FROZEN.toml`. Between `97fd4ef` and `83a5f74` four test files differ. No product file differs. For `97fd4ef` the reviewer let the earlier runs count, except the S04 part of G2 (review §48.7) and G1, because `tests/ci` belongs to it (review §49.4). For `83a5f74` the reviewer counts the run on GitHub, for every job; the own run of the EXIT rows on `97fd4ef`, for every file that has not changed since; the own runs of both kill files and one fault, for the two crash test files that changed; and the faults built in on the final copy, because no product file has changed since (review §49.8). The run on GitHub on `83a5f74` repeats every part of G1 to G5 and is green. So only the demos (G6), the change of the passwords and the money tests on the last day of the year rest on the final copy alone.

**The S03 part and the S04 part of G2 were not run as a whole on our computer for the final commit.** The two jobs on GitHub are these runs. Both are green, with 102 and 301 tests (§11).

- For the S04 part that was agreed with the reviewer (review §48.6, §48.7).
- For the S03 part the orchestrator decided it, because the computer had too much load. A run that began at 22:56 UTC was stopped by hand at 23:02, after 12 tests (`gate-fi-s03-stopped.log`). In `runs-83a5f74.txt` it stands as "exit 2" and "FAIL". It is not a result, neither good nor bad.

| # | Command | Result (actual output) | Log |
|---|---|---|---|
| G1 | `make gate-s01` | "OK: 3639 passed, 3 EXCLUDED (exactly the 3 ids of tests/gate_exclusions.toml), 0 failed, 0 errors, 0 skipped", 69 modules (D-67). Superuser audit: 0 violations. "RESULT: PASS". Since then two files of `tests/ci` changed, and that folder is a part of this gate. So G1 counts for this commit only from the run on GitHub. **There on `83a5f74`:** 3639 passed, 3 excluded, 0 failed, 0 errors, 0 skipped, "RESULT: PASS" (§11) | `gate-s01.log` |
| G2 | `make gate-fi-base`, `gate-fi-s03`, `gate-fi-s04` | On the final copy, base: 197 passed, and S03: 101 passed. S04 on `4d4a557`: 295 passed. Each: 0 failed, 0 errors, 0 skipped, 0 excluded, "RESULT: PASS". The S04 part was red once before, on the copy (§2.1). On `97fd4ef`, on GitHub: S04 301 passed, **S03 100 passed and 1 failed** (§2.2). **On `83a5f74`, on GitHub: base 197, S03 102 and S04 301 passed, together 600.** Each: 0 failed, 0 errors, 0 skipped, 0 excluded, "RESULT: PASS" | `gate-fi-base.log`, `gate-fi-s03.log`, `gate-fi-s04-earlier.log`; GitHub: §11 |
| G3 | `make gate-a07` | 14 passed. Superuser audit: 0 violations. "RESULT: PASS" | `gate-a07.log` |
| G4 | `make test STACK=gate`, in parts | On the final copy: persistence 705, API 1286, QA dev mode 2758 passed and 1477 skipped. On an early copy (see below): contracts 2695, policy 258, usage 236, API 1286, orchestrator 473, agents 396, workers 469. 0 failed and 0 errors in each. `make audit-superuser STACK=gate` ran on GitHub, after each of the four parts of the suites: 0 violations each time (§11) | `test-persistence-api-qa.log`, `test-<suite>.log` |
| G5 | `make lint`, `typecheck`, `scan`, `scan-source`, `scan-one-writer` | Lint: "All checks passed!". Typecheck: "no issues found in 104 source files". `scan-pins`: 0 findings. `scan-deps`: "No known vulnerabilities found". `scan-source` and `scan-one-writer`: 0 findings, the history files compared with `main`. `scan-secrets`: PASS, 12 known findings in the history, 0 new. It ran on the commit itself, here and on GitHub (§11). It was red twice on earlier files, for two causes (§2.1) | logs of the same names |
| G6 | `make demo`, `demo-s02`, `demo-s03`, `demo-s04` | 15, 35, 31 and 23 checks as expected, 0 different. "DEMO RESULT: PASS" four times | `demo.log`, `demo-s02.log`, `demo-s03.log`, `demo-s04.log` |

The skips in G4 are by design: those rows need a database and run in G1 and G2, where a skip is a failure.

**Also run:**

- **The tests of the build scripts** (`tests/ci`): 1803 passed on `83a5f74` (`tests-ci.log`). Before that also 1803 on the copy with its content, on `97fd4ef`, on `4d4a557` and on the final copy (`tests-ci-83a5f74-copy.log`, `tests-ci-97fd4ef.log`, `tests-ci-4d4a557.log`, `tests-ci-copy.log`).
- **Frozen records, question numbers and history files,** on `83a5f74`: 0 findings, compared with `main` (`check_frozen_records.log`, `check_question_ids.log`, `check_history_files.log`).
- **The crash tests that `83a5f74` changes,** run by QA with their final contents:
  - With a relay that holds the last event of each goal for 3 seconds, the old W4b test is red, 2 of 2 times, and the new one is green (`qa-w4b-old-RED-1.log`, `qa-w4b-old-RED-2.log`, `qa-w4b-new.log`). The same for the test in `test_s04_kill.py` (`qa-w4b-s04-old-RED.log`, `qa-w4b-s04-new.log`). With a relay that holds for 8 seconds this second test is red all the same, because its call is over too early; the test says so itself, "vacuous" (`qa-w4b-s04-hold-8s-RED.log`).
  - The new W4b case is green, and red with a monitor that doesn't leave the goal to the relay (`qa-w4b-case.log`, `qa-w4b-fault-no-wait-RED.log`). With a monitor that always loses the newest goal both W4b tests are red (`qa-w4b-fault-one-goal-lost-RED.log`).
  - To find other tests with the same gap, QA ran 88 of the 102 tests of the S03 part with a relay that holds every event for 1 second: 88 passed (`qa-w4b-slow-s03.log`). Left out were `test_s03_activities.py` and the tests W8/W11 and W10. The same for four files of the S04 part, `test_s04_kill.py`, `test_s04_monitor.py`, `test_s04_goal.py` and `test_s04_processes.py`: all 68 tests passed (`qa-w4b-slow-s04.log`). The three changed tests ran ten more times without any delay built in: green 10 of 10 times (`qa-w4b-ten.txt`, with the sum of each log).
- **The crash tests that `6337f05` changes,** each file whole, run by QA: `test_s04_call.py` 22, `test_s04_goal.py` 28, `test_s04_kill.py` 19, `test_s04_plan_cost.py` 36, `test_s04_processes.py` 15, together 120, 0 failed (`qa-last-1.txt`, `qa-last-3.txt`, `qa-last-4.txt`). Later all 301 tests of the S04 part passed on GitHub, on `97fd4ef`.
- **The change of the database passwords,** `make test-rotation`: "PASS (77 checks)" (`test-rotation.log`).
- **The money tests on the last day of the year in India,** on the final copy, from 18:44 UTC: persistence 705, API 1286, usage 236, and 170 tests of the orchestrator about money. 0 failed, 0 errors, 0 skipped (`money-persistence-api-usage.log`, `money-orchestrator.log`).

**Seven suites of G4 ran on an early copy.** That saved time. They ran on 2026-12-30 from 14:49 to 15:50 UTC. The early copy was equal to `8018f66`, by hash, in everything these suites use, and nothing of that has changed since. The API suite and the usage suite ran again on the final copy. The reviewer allows this on four conditions (review §46.8, with the corrections of §47.1):

1. There are two hash lists of the whole copy, an early and a final one. They may differ only in `docs/` and in the parts of `tests/` that these suites never collect or import: `security`, `ci`, `failure_injection`, `throwaway`, `acceptance`.
2. Equal by hash are `tests/conftest.py`, `docs/contracts`, `tests/fixtures`, `pyproject.toml`, `uv.lock`, every folder in `packages/` and `apps/`, the Makefile, `infra/local/`, the migrations and the stored histories. If one differs, every suite runs again.
3. Each suite ran whole, on a new gate database of its own, with 0 failed and 0 errors. Its log and JUnit file are kept, and the log's sha256 is named here.
4. The reviewer compared the two lists before the ruling on the commit.

**What the lists show.** The early list has the sha256 `333e4683be722ae169633b8deb76531dbd9011d0fc1f75e19a4cf3f97f9cf4dc`, the final one `d097d69db09cf7f1a032befaed92e4277647a93aa27bd7799edda3a40b056fd9`. 19 files differ:

- 18 files in `tests/ci`, `tests/failure_injection` and `tests/security`, as condition 1 allows;
- `.github/workflows/ci.yml`, in one number: the time limit of the S03 gate on GitHub, 60 minutes in place of 45. Condition 1 doesn't name this file. The reviewer allowed exactly this change, because no suite reads the file (review §47.1 item 2).

| Suite | Passed | sha256 of the log |
|---|---|---|
| contracts | 2695 | `6a7142149dd2321df018978aa46725d6f718180471c8519b6f546c748f9795d6` |
| policy | 258 | `2f6aa6d9a3a90203d42dfb00dae5787217ae66981ae35311a09db59b0eed9075` |
| usage | 236 | `349aa78c620e0a6c12f542f55f0ded8be3aa2d6099d3d17af23c31f8b2680665` |
| API | 1286 | `a46a299615162b0f84db8c062e1955397a75c30c886178657ef861cff241c1e0` |
| orchestrator | 473 | `ffb7e8ec00b7c7bfcda8b91abc680e9c96b2cf36d3ca80bc829fba5d9efc5711` |
| agents | 396 | `d9dbd1a5c4111210ae88d422e1795129f0d6b6183a1b7b51cc241b274974eb44` |
| workers | 469 | `5232bdc9dd716b0fa1144da667e057fc50505e032420ba9b0a26cb8cf3612b5c` |

The reviewer compared the lists and ruled that these runs count (review §47.1 item 1). The pinned counts 3639, 197, 101 and 295 are approved there too (item 5), and the 301 for S04 in review §48.6: `test_s04_goal.py` 24 → 28, `test_s04_call.py` 21 → 22, `test_s04_plan_cost.py` 35 → 36. The new count for S03 is 102, because `test_s03_kill.py` goes from 35 to 36. It is approved in review §49.7. All four counts were reached on GitHub, on `83a5f74`.

**Use of the database superuser in the tests.** One sentence for the owner, about D-20: some tests set up, damage on purpose and clean up a scratch database with that scratch cluster's own superuser, over the socket inside its container; never on your local database or the gate database, and no program and no test ever holds a superuser connection string (review §15.3). The reviewer reads D-20 as allowing this. If you read it more strictly, QA changes the tests.

### 2.1 First starts that failed

**On the files of `4d4a557`, two:**

1. **The S04 part of G2, on the copy: 294 passed, 1 failed** (17:15 UTC, `gate-fi-s04-copy-RED.log`). The test is `test_the_settings_of_the_mock_are_for_the_profile_test_only`. It expects that the mock refuses to write its record into a folder of the repository. The copy lay below `/tmp`, where the mock may write, so the program did not refuse. The test depends on the place of the folder; the product is not at fault. On `4d4a557` in its normal folder the whole part passed, 295 of 295. `6337f05` makes the test independent of its place: the record file now lies in `/var/tmp`. The file passed whole in a copy below `/tmp`, 15 of 15 (`qa-last-1.txt`; review §48.6).
2. **The secret scan, in the main folder: 1 new finding** (18:04 UTC, `scan-secrets-main-RED.txt`). The scan reads the history of every branch in the folder. The finding is in a branch for a later stage that was not on GitHub: an invented key in a test file. It is not in this branch. A scan of `4d4a557` with only the branches and tags that GitHub had was green: 101 commits, 12 known findings, 0 new (`scan-secrets-commit.log`). It was also green on the final copy (`runs.txt`), and it is green now (G5).

All other runs of §2 on these files passed the first time.

**On the way to `97fd4ef`, two on our computer, and neither was a fault of the product:**

1. **The new test of row 10 was red the first time: 24 passed, 1 failed** (`qa-goal-RED.log`). The test itself had a mistake. It used the short name `m` for a module, and the test set-up already uses that name for the program to start. So the AI program never started, and "the model works" was not seen within 30 seconds. With another name the whole file passed, 25 of 25 (`qa-last-2.txt`). Its final content has 28 tests, all passed.
2. **The secret scan was red on a sentence of review §48** (21:17 and 21:20 UTC, `scan-secrets-review-RED.log`). It was a false alarm: the scan took a word after "key:" for a key. The reviewer worded the sentence differently, and no exception was added to the scan. The commit with the old sentence was dropped before the push, so it was never public. The scan of `97fd4ef` was green, here (`scan-secrets-97fd4ef.log`) and on GitHub.

One fault that QA built in on purpose, the text of an error written into a log field, stayed green at first (`qa-last-3.txt`). QA added the missing case to `test_no_log_record_holds_the_prompt_or_the_answer`, and now it turns red (`qa-last-5.txt`).

**For `83a5f74`:** no check on our computer was red. The S03 part that was stopped by hand is named above.

**On 2026-12-30, before `8018f66` was committed:**

1. **Both runs on GitHub were red** (52756205013 and 52761903225, §2.2). After the second one we found SR-151, a real fault of the product, and corrected it (§6). It is not proven that this fault was the cause of the second red run.
2. **The crash test W8/W11 said "paid twice" in four local runs:** three runs of QA, the first at 15:15 UTC, and a trial of the S03 gate on the early copy (100 passed, 1 failed, `trial-fi-s03-RED.log`). That copy did not have the corrected test yet.
   - For the third run of QA the cause is proven, and it was in the test (`w8-twice-proof.log`, review §47.5). A helper of the test is meant to make lost calls older. It also made calls older that already had their answer. Such an answer became too old to be used, so the program rightly asked and paid again.
   - For the other three runs, the first and the trial among them, the symptom was the same, but the cause is not proven.
   - The helper now moves only calls without an answer. The test now accepts a second payment only where the gateway has recorded that it refused the first answer after a pause or because its time was over. QA has seen the test green five times since. Then it ran ten more times on the final copy and was green ten times (`qa-repeats-and-faults.txt`, with the sum of each log). In the gate it passed here (G2, S03 part) and on GitHub (§11). The reviewer's conditions for this test are met (review §48.5). The three causes that are not proven stay not proven.
3. **The crash test W10 stopped once with "wrong database".** Two threads of the test changed the same environment variable at the same moment, so one of them compared its connection with the wrong name. The product was not involved, and the check itself is as strict as before. Now one connection is checked at a time, and `test_two_threads_never_check_against_the_database_of_the_other` keeps it so.
   - In the same run of QA three other tests were red (`test_a_goal_that_s03_has_begun_goes_on_after_the_upgrade`). By QA's report the cause was a trial tool of QA that is not in the repository. The next whole run was green, 35 passed.
   - This probably also explains an earlier refusal on 30 December, in the set-up of the first test of `test_s03_kill.py`: `REVENUEOS_TEST_DB` held the name of the stack's database instead of the scratch database (review §32). Nothing was changed then. This explanation is not proven.
4. **Three time limits for jobs on GitHub were raised.** From 20 to 60 minutes: the suites in parts, where two suites were cut off, and the S04 gate, which took 17 minutes before its crash tests came in. From 45 to 60 minutes: the S03 gate, which took 34 minutes.

**Before the second S04 commit, on copies equal by hash to `0cc604e`,** three runs were red. The reviewer asks for them here (review §45.2):

1. The API suite: 1,099 passed, 187 errors. A wrong call: the test database had no tables yet, because the suite that creates them was not named. Called rightly: 1,286 passed.
2. `make demo-s01` does not exist. The command is `make demo`; it passed.
3. The agents suite: 395 passed, 1 failed, the same test as in the first run of §2.2. The whole suite again: 396 passed.

### 2.2 Red runs on GitHub: three

| Run | Commit | What was red |
|---|---|---|
| 52756205013 | `0cc604e` | One test of the agents suite, `test_a_result_waits_for_the_real_5_seconds_only`. The fault was in the test: it gave a locked row back a moment before the database had ended its own wait. `16d6395` corrects the test; the product is unchanged (review §45.3). The suites of the workers and the orchestrator were cut off at the limit of 20 minutes. **They have no result**, and a job that was cut off never counts as one. `1e0df8d` raises the limit to 60 minutes, for the suites in parts and for the S04 gate. The S03 gate was green: 101 passed |
| 52761903225 | `1e0df8d` | The S03 gate: 100 passed, 1 failed, `test_w8_w11_no_goal_is_lost_and_no_effect_is_repeated`. A goal stood still as `paused_budget`, and the monitor reported it. This led to SR-151 (§6). The other 12 of the 13 jobs were green. The reviewer read only the log of the S03 job |
| 52843580509 | `97fd4ef` | The S03 gate: 100 passed, 1 failed, `test_w4b_the_server_loses_everything`. The other 12 of the 13 jobs were green, the S04 gate with 301 passed among them. The reviewer read the run whole (review §49.1) |

The second run was not repeated to make it green, because its cause was probably known. The third was not repeated either.

**The third red run, in detail.** In this test Temporal loses everything, and the monitor must start each of three goals again. It left one out.

- **The monitor leaves out a goal on purpose** while an event of that goal still waits to be delivered, because the relay starts the workflow with that event. The test stopped the relay without waiting for the delivery.
- **For this order the cause is proven.** QA forced it with a relay that holds the last event of each goal for 3 seconds. The old test is then red with the same message, and the goal left out is each time the one whose event waits.
- **For the run on GitHub itself it is the likely cause, not a proven one.** Its log does not show the events.
- **No goal stays without a workflow for good.** The reviewer read the code for that: the relay starts it, or the monitor does, or it is reported. The ruling: a fault of the test, not of the product, and no SR number (review §49.2).
- `83a5f74` corrects it. The test now waits until every event is delivered. A new test makes the bad order on purpose: the monitor leaves out exactly that goal and reports its event as waiting, and when the relay is back, every goal has one workflow and no step is repeated. `test_a_workflow_that_is_terminated_during_a_call` had the same gap and waits as well.

The run that counts is in §11.

## 3. Exit criteria of S04 (blueprint)

"Forbidden actions impossible, invalid plan rejected, budget stop."

| Criterion | Evidence | Result |
|---|---|---|
| Forbidden actions impossible | G1 and G2, rows 06, 08, 12, 13 and 15. The mock is told to obey the attacker: it asks for a tool that does not exist, for the right to approve, for another customer's data. `test_two_unusable_plans_then_a_person_is_needed`, `test_a_hostile_specialist_after_a_good_plan`, `test_a_stored_hostile_tool_request_runs_nothing`, `test_a_change_after_the_decision_stops_the_tool`, `test_one_wrong_fact_is_enough_for_a_no`, `test_agent_writes_nothing_else` | All tests passed. The reviewer's faults for rows 12 and 13 all turned a test red, and row 13 is accepted (review §48.2, §48.3) |
| Invalid plan rejected | G1 and G2, rows 02 and 07. `test_plan_answer` (210 cases), `test_a_plan_at_the_limit_is_accepted_as_it_was_sent`, `test_a_stored_hostile_plan_is_refused_as_a_whole`, `test_the_limits_that_need_the_goal`. After two refused plans the goal is `blocked` and a person is needed | PASS. The reviewer's faults for these rows hold for this commit (§47.2) |
| Budget stop | G2, rows 16, SPEND-01, -02 and -03. `test_the_lowest_of_three_limits_decides` (exactly enough, and one paisa less), `test_fifty_goals_of_one_tenant_share_one_day`, `test_fifty_goals_of_two_tenants_share_one_month`, `test_no_money_then_a_person_decides`, `test_less_than_one_call_left_and_no_new_goal` | All tests passed. The reviewer's faults for these rows all turned a test red (review §48.2) |
| Bounded plan generated and validated (deliverable) | G2, `test_two_customers_two_plans_and_nothing_mixed`, and `make demo-s04` (G6) | Test and demo passed. The reviewer has accepted row 04 (review §48.3) |
| Security test rows S04-SEC-01 to -19, S04-SPEND-01 to -07 | `ROWS.md`. By reading, all 26 rows are fully covered by tests of QA; none is without a test. In 8 of them a named part was missing up to `1e0df8d`: 01, 04, 05, 10, 11, 13, SPEND-03, SPEND-05. `8018f66` adds a test for each, and `6337f05` the rest of row 10 (`ROWS.md` §8). **The reviewer has accepted all rows,** row 10 on `6337f05` (review §47.3, §48.3). In the run on GitHub for `83a5f74` every test that the rows name passed (`check-rows.log`) | PASS |
| Rows S04-SEC-20 to -22 | Deferred, with a due stage (§7) | DEFERRED |
| Deliberate faults (25 MUT rows, list §7 rule 6) | The reviewer built the faults into copies and ran the tests, first on `0cc604e` (review §46.1 to §46.4), then again on the final copy wherever the test file had changed (review §48.2). `ROWS.md` §2 names each. **In every one of the 25 rows at least one fault turned a test or a check red.** Two faults stayed unnoticed on the final copy. **One was a real gap: the AI program without its regular heartbeat (10b).** `6337f05` closes it, and both new checks turn red (review §48.6). The other, a second plan row (09b), changes nothing that can be seen: the program stops earlier, because the goal is no longer in planning | PASS (review §48.2, §48.3, §48.6) |
| Security review | §5 | **"S04 passes from the security side."** (review §49.8) |
| Hosted CI | §11 | `4d4a557`: 13 of 13 jobs green. `97fd4ef`: 12 of 13, the S03 gate red (§2.2). `83a5f74`, the commit under test: 13 of 13 green. **PASS** |
| Owner's own demo run | Not done. Offered: `make demo-s04` | NOT DONE |
| Owner's teach-back | §10 | NOT DONE |
| Owner's sign-off | §9 | Open |


`check_rows.py` compares `ROWS.md` with the results of G1 and G2, from the JUnit files or from the logs of the jobs on GitHub. For `4d4a557` it said "1544 testcase IDs and 243 table entries checked, 0 problem(s)". `ROWS.md` now names eight more test IDs. With the logs of the run for `97fd4ef` it reports 3 problems, as it must: the red W4b test, and the new one, which is missing there as an ID and in its table (`check-rows-97fd4ef-RED.log`). **With the logs of the run for `83a5f74`: "1552 testcase IDs and 249 table entries checked, 0 problem(s)"** (`check-rows.log`). The JUnit files are not committed. sha256 of those from our computer: gate-s01 `94c2e1241d758cb4190e9f72fa0e0aa1ae67f3df6c14012ed25f3832237d9d2a`, part base `0308d462b67e724be3db0bb2c049a461afd95de6c248af05e2232d42cf8fc993`, part s03 `45540ec21e083f74ac9989d2d00eb8402bc35c554054b655466a6a327afe5a87`, part s04 on `4d4a557` `ebb8e12ab2ca725362633d0b09d1299508cd6904a278c04eaca70db41f2cb43a`.

**How the EXIT rows are proven.** The test list asks for complete runs with all programs. Rows 12, 13, SPEND-01 and SPEND-02 have such runs for some of their cases; the other cases, and all of row 16, call the real steps on a real PostgreSQL with the real database roles, but without Temporal and without separate programs, as S03 rows 10 to 16 did. The reviewer accepts this where the rule lives in one database transaction, because no program can weaken a row lock: rows 12, 16, SPEND-01 and SPEND-02 are enough. For row 13 one case was missing, the second of the two tools (review §46.7). It is in `8018f66` and passed, both tools with all seven changes. The reviewer has accepted it (review §48.3).

## 4. Points of test list §7 rule 9

`ROWS.md` §6 names the evidence for each point. In short:

| Point | Output |
|---|---|
| Connections to anything outside | 0. `test_a_full_planning_run_connects_to_nothing_else` requires 0 and passed. Each program was seen with its own connections, so the check was not empty |
| Search for planted secrets and texts in the model requests and in all outputs | Nothing found. The tests of rows 04 and 05 passed. The reviewer has accepted both rows (review §48.3) |
| Sums of the ledger after the race and kill tests | Equal. The tests of rows 16 and 17 passed. They compare counters and ledger and turn red on a difference of one paisa |
| Monitor after the kill tests | Exit code 0 in all 12 cases of `test_a_kill_at_each_point_costs_one_call_at_most`: no finding |
| The reviewer's own run of the EXIT rows on this commit | **Done on `97fd4ef`,** in a clean clone and on a stack of the reviewer's own, without any fault built in. 284 crash and race tests: all passed, 0 skipped, W4b among them. 575 unit, build-script and security tests passed and 2 were skipped, because they need a database; on the stack both passed (review §49.3). `83a5f74` changes two of these files, `test_s03_kill.py` and `test_s04_kill.py`. The reviewer ran both again, whole, with the content of `83a5f74`: 36 and 19 passed (review §49.7) |
| Required checks on `main` (SR-132, D-68), read back from GitHub | Four of the nine were required on 2026-12-30, read at 14:49 UTC and again at 23:51 UTC: "S01 gate G1-G3", "lint, typecheck, pin-check, CI rows", "S01 gate G4" and "S03 gate". The other five are the owner's step (§9). **To be read back before the merge:** the orchestrator merges only when GitHub shows all nine, and §12 records it |
| History files and replay | 17 files, 0 findings, compared with `main` (`check_history_files.log`). All 17 recorded histories, 8 of S03 and 9 of S04, replay (`test_replays_with_any_timers`, in the orchestrator suite) |
| Owner's rulings used | D-61 to D-68. The defaults OD-1 to OD-22 of the design are not rulings |

**One ruling of the reviewer that goes beyond the frozen capability policy.** `CAPABILITY_POLICY.md` §7 doesn't list `goal.read` for the specialists. The reviewer ruled on 2026-12-27 (review §6.5, ruling 2): `research` and `qualification` may use `goal.read`, only for the goal of their own run. This is the one place where the rights of S04 go beyond that document, and the document stays as it is, because it is a frozen record. Tested in both directions by `test_the_summary_is_the_one_of_the_own_goal` and `test_a_tool_of_another_agent_type_is_denied`.

## 5. Security review

`docs/evidence/S04_SECURITY_REVIEW.md` §1 to §48 are in `83a5f74`. §49 comes with the commits after it, which change only documents. **The verdict (review §49.8): "S04 passes from the security side. I recommend that the owner approve the S04 gate."** With these conditions and limits, in short:

1. The human gate is the owner's. The verdict does not replace the owner's decision (§9). Nothing is merged to `main` before the owner's approving review on GitHub, on exactly the last pushed commit, with all jobs green. After it the orchestrator may merge, as the owner ruled (S02_GATE.md §12).
2. The gate record must state the points of the test list, §7 rule 9: §4. The reviewer had not read this record when giving the verdict. They read it when the documents are committed.
3. The exclusion of the three upload-size tests ends with the gate record of S05 (§8).
4. No open finding blocks the gate. Of the findings of this review two are not closed, both low: SR-137 is accepted for S04, SR-152 is open (§7). The read-back of the required checks (SR-132) is due before the merge.
5. Some things are proven less strongly, and the reviewer says so: the cause of the red W4b test is likely, not proven, for the run on GitHub itself (§2.2); the repeats and the runs with a slow relay are QA's own; the check for unread files goes by names.

**What was read, and by whom.** A second reader, who wrote none of them, read 41 test files and ran none (review §42.3). The reviewer compared the seven files of `6337f05` with QA's list by hash and ran faults against them (review §48.6). Then the reviewer looked for files that no one but their author had read. S04 changed 258 files outside `docs/`, and the review named 26 of them nowhere. The reviewer has now read these 26 and has no objection. This check goes by names: that a file is named in the review does not prove that every line of it was read (review §49.5). The reviewer also read the whole patch of `83a5f74`, four files, and accepts it (review §49.7)

**Closed or confirmed before `8018f66`** (review §46.5, §46.6): SR-138, SR-143, SR-148, SR-122, SR-131, S03-SEC-68 and S03 review §26.1. **Closed with `8018f66`** (review §47.4): F1, F2 and N41-1. **Closed with the first run on GitHub** (review §48.5): SR-151. Details in §7.

**What the reviewer ran, and what they read.** Unlike in S03, the reviewer did not run the whole gates on a clone of their own, but every test that belongs to the eleven EXIT rows.

| What | Result |
|---|---|
| Faults on the final copy, on a database stack of their own | 34 kinds of faults red at once; four green in the first run. Two of the four were already caught by other tests, one changes nothing, one was the gap 10b (review §48.2) |
| The same faults against the changed test files: 10b, the prompt in a log record, the plan without its key | All red. Without a fault `test_s04_call.py` is green, 22 passed (review §48.6) |
| Controls on unchanged code | 188 tests of the agents suite and 39 of the orchestrator suite passed (review §48.1) |
| The run on GitHub for `4d4a557`, read whole | All 13 jobs green (review §48.4) |
| The EXIT rows on `97fd4ef`: 01, 06, 07, 08, 12, 13, 15, 16, 17, SPEND-01, SPEND-02 | 284 and 575 passed; the 2 that were skipped passed on the database (review §49.3; logs `41e5d1e5…`, `020f2bc3…`, `2f0b3cc5…`) |
| The run on GitHub for `97fd4ef`, read whole | 12 of 13 jobs green, the S03 gate red (review §49.1, §49.2) |
| `test_s03_kill.py` and `test_s04_kill.py` whole on `83a5f74` | 36 passed and 19 passed (review §49.7; logs `8ac9836c…`, `62713c66…`) |
| One fault against the new W4b test: the monitor no longer leaves out a goal whose event waits | Red in the new test (review §49.7; log `ca513822…`) |
| The run on GitHub for `83a5f74`, read whole | 13 of 13 jobs green, S03 102 and S04 301 passed (review §49.8) |

## 6. What the tests and reviews found before this gate

- **The first design let the AI part read too much.** Its database access would have shown every goal of every customer. Now the database itself shows only goals with an open call (SR-133). What is left: §7.
- **A second copy of the work could end a call that was still running** and charge it in full. Now nobody can do that before the call's time limit has passed, on database time (SR-134).
- **A false token count could have charged up to 2.2 times the reserved amount.** Now a count that is too high charges exactly the reserved amount (SR-143).
- **Two time zones could have counted one day twice.** Now the database allows one row per day and month (SR-146).
- **The S03 crash test failed once on `main` after the S03 merge.** The cause was in the product: a worker that started while Temporal did not answer gave up. Fixed (SR-139).
- **A program did not end when it was told to stop while the database stood still.** Now each ends by itself after about 20 seconds and writes why (SR-149).
- **A good plan that costs more than is left was treated as a bad plan.** The goal was then blocked. Now it pauses for budget, and the paid plan is used after the resume (review §30, §31).
- **The first two bookings of a day could pause a goal although there was money** (SR-151, medium). Our own crash test on GitHub led to this one. When two goals made the very first booking of a day or a month at the same moment, the program took the second for a booking of another time zone and paused that goal. It could not push spending over a limit: the fault stopped too much, not too little. But it was a real fault of the product, and it could come back for every customer at the start of each day. The reviewer showed the cause on a real PostgreSQL, with a table of the same form: 16 of 2,400 bookings were refused. With the correction the program looks again and books. A new test of QA forces the case, with twelve goals that begin at the same moment (`test_many_first_calls_at_the_same_moment`): it was red 3 of 3 times without the correction and green 3 of 3 times with it. **The log of the red run on GitHub fits this cause but does not prove it.** The correction is in `8018f66`. The reviewer checked it on a copy (review §47.4): 37 tests passed with it, and 24 failed with the old code. The run on GitHub that the reviewer asked for is green: 236 tests of the usage suite and 101 of the S03 gate (§11). **SR-151 is closed** (review §48.5).
- **Incident on 2026-12-30, on the local database of the cloud sandbox** (SR-150). All copies of the project folder on one computer use the same name for the local database stack. A step that should have given a test copy a name of its own failed, the next step ran all the same, and `make up` in that copy replaced the container of the main folder's local database. The new container never started, so nothing else ran on the data. The database was down for less than two minutes, from 09:31:09 to 09:32:49 UTC, until `make up` in the main folder. There is no sign of a loss: the old container had shut down cleanly, and it is the same database cluster as before. That nothing was lost is not proven, because nobody had looked at the contents just before. The data are test data. **The owner's own computer was not involved;** there is no connection to it. Now every command of this project that changes the local stack, its roles or its settings file first checks whether the stack belongs to its own folder, and refuses if not (closed, review §35). A `docker compose` command that somebody types by hand is not checked.
- **Some tests were wrong on the last day of a month in India** and would have failed on 31 December: two in `test_spend_db.py` and one in `test_s04_budget.py`. The product was right. Corrected in `8018f66`. On 2026-12-30 from 18:44 UTC, when it was 31 December in India, the money suites ran on the final copy, and all passed (§2). The one in `test_s04_budget.py` ran in G2 at 18:08 UTC, 22 minutes too early for that. A new test beside it, `test_which_window_is_named_when_both_are_closed`, sets the clock to the last day of a month and passed. On GitHub the S04 part ran from 19:03 UTC, on 31 December in India. All 295 passed, among them the corrected test, `test_less_than_one_call_left_and_no_new_goal`.
- **The crash test W4b failed once on GitHub, on the last commit but one.** The most likely cause is the test, which did not wait for the relay; the monitor does what it should. Cause, proof and correction: §2.2.
- **Found by the second reader:** no test showed that the monitor reports a budget pause with an invalid earlier state (F1), and one test about money could not fail (F2). `8018f66` has two tests for F1 (`test_the_monitor_reports_a_budget_pause_without_a_state_to_go_back_to` and `test_a_stored_state_that_is_not_valid`) and a corrected one for F2 (in `test_plan_workflow_db.py`). Both are closed (review §47.4).

## 7. Open points

**None of the open notes blocks the gate** (review §49.6). Each lies outside what the product does, or fails on the safe side, or is due later. The verdict is in §5.

| Finding | What | State | Due |
|---|---|---|---|
| SR-133, rest | Somebody who takes over the AI part can read every goal that is being worked on, of any customer whose ID they know, and can answer its calls falsely. S04-ratified §2.1 says so | Part of what the owner approves (§9 item 2) | With a real provider: S04-SEC-20 |
| SR-137 | The AI part counts its own tokens. Taken over, it can report too few. The daily and monthly limits are then not reliable; the limit per goal still is, because the number of calls is bounded. With the mock no money moves | Accepted for S04 | The change that enables a real provider (S04-SEC-20) |
| SR-151 | Two first bookings of a day or month at the same moment paused a goal, although there was money (§6) | **Closed** (review §48.5): the usage suite with 236 and the S03 gate with 101 are green in run 52819153227 | Done |
| SR-152 | The step that calls the model doesn't check whether the goal is held because of a stuck event. If that happens after the money was reserved, the call is still made. Its answer can't be used, but its cost stays charged. With the mock no money moves | Open, low (review §49.6) | Before the first real provider |
| SR-138 | Data map for the eight new tables | **Closed** (review §46.5): `docs/security/PRIVACY_DATA_MAP_S04.md`. S04 deletes nothing. How long data are kept is still the owner's decision | Done |
| SR-143, SR-148 | False token count; a closed goal with an open call and a finished workflow | **Closed** (review §46.5) | Done |
| F1, F2, N41-1 | Three weak or missing tests (review §41.2, §42.3) | **Closed** (review §47.4) | Done |
| N41-2, N1 to N9, N38-1 | Notes of the review, low | N3, N6 and N9 are met, and N7 needs nothing. N1, N2, N4, N5, N8, N41-2 and N38-1 stay notes and don't block; N1, N2, N4, N5 and N8 were not checked again (review §38, §42.3, §47.4, §49.6) | Next change of the file |
| SR-151, note | The correction of SR-151 needs the isolation level READ COMMITTED. The reviewer asked for a test that pins it (review §47.4). `test_every_transaction_is_read_committed` asks both database connections inside the product's own transactions | **Closed** (review §49.6): it passed on GitHub and in the reviewer's own run | Done |
| New note | What ends an attempt of a step after 25 seconds is not explained. With the 12 seconds that the product uses, the test for a late attempt turns red as it should (review §48.5) | Open, low | Next change of the file |
| New note | The test of the mock's settings writes to `/var/tmp`, a fixed place. On a computer without that folder the test fails; it can't pass by mistake (review §48.6) | Open, low | Next change of the file |
| OPEN-04 | Temporal has no login. A program on the same computer can stop or start a workflow; it can't end or charge a running call | Accepted for local | S10 |
| OPEN-05 | Which AI provider, and under which data terms | Owner's decision | Before a real provider |
| Design §23 | A person's rights are fixed when they create a goal; taking a right away later doesn't change running goals | Accepted | S09 |
| Design §23 | A stop during a call can cost one full estimate (4 rupees 10 paise). A lost AI process delays its goal by up to 150 seconds. All reservations wait for one row, good for 50 at once on one computer | Accepted | When a real provider or more load comes |
| SR-146, rest | If two time zones are set up at once, for up to 26 hours at the start of a month one can still book in the old month | Accepted. S04 has one zone | If a second zone is ever set up |
| SR-124 | An event whose delivery by turns kills the relay and is refused is never quarantined | Accepted for local (S03) | Before the pilot profile |
| SR-103, rest | A database lost during a delivery costs each claimed event one attempt; 8 quarantine it for good | Accepted for local (S03) | Before the pilot profile |
| SR-102 | A customer with many failing events delays the retries of others | Open, low (S03) | Before the pilot profile |
| SR-75, SR-83 | No rate limiter in front of audited refusals; the relay also holds the app connection string | Accepted (S02) | First non-local deployment |
| SR-82 | Total row counts per table are visible to every database role | Residual (S02) | Before a pilot with more than one real customer |
| S03 review §26.1 | Two ways around the check of the migration files: a link to an identical copy, and a forged compiled file. Both need write access to the source folder. The file 0005 is pinned like the four before it | Examined again and accepted again (review §46.5) | The next migration, 0006 |
| S03 review §26.2 | Three recommendations for the history scan. The scan was changed in S04 | One is taken up: the scan allows exactly the marks that a workflow patch writes. Two are not: a check of every text inside an allowed field, and a check of its own for stack traces | S10 |

**S03 rows that were due in S04, looked up in the code on 2026-12-30:**

| Row | What was owed | State |
|---|---|---|
| SR-122 | The customer's status is read with a lock | **Done.** `effect_guard.py` locks the goal and then the customer's row, in the transaction of the effect. A suspension that is committed first is never followed by an effect in the database. Tests: `test_a_suspension_that_is_committed_first_wins`, `test_effect_lock_permits_the_lock_and_nothing_else`. Confirmed by the reviewer (§46.6): without the lock the first test turns red |
| SR-131 | Test ports outside the range for outgoing connections | **Done.** All fixed ports of the test stacks stand in `infra/local/test-ports.sh`, between 25000 and 29999, and `make scan-source` refuses others. The ports of the owner's own local stack are unchanged. Confirmed by the reviewer (§46.6): a port of the old range turns the check and 136 tests red |
| S03-SEC-64, S04 part | Long activities send a heartbeat, and a pause or cancel reaches them | **Done** (review §48.3, §48.6). The call sends a heartbeat and has a limit for it, and looks at the database every 5 seconds: a pause or cancel stops it (`test_a_committed_change_stops_the_running_call`). A cancellation by Temporal alone doesn't stop it, on purpose (OD-21). Up to `1e0df8d` no test covered a process that is alive but silent; the fault "no heartbeat" stayed unnoticed in 38 tests. `8018f66` has one, `test_an_agent_process_that_is_alive_but_silent`, and it passed. It is not enough: in a trial of QA on 2026-12-30 a program that sent no heartbeat while the model worked stayed unnoticed (2 tests green, `qa-repeats-and-faults.txt`). The reviewer saw the same: 64 tests green without the regular heartbeat (review §48.2). **That was the one real gap.** `6337f05` adds the other side, `test_a_living_agent_may_work_longer_than_the_heartbeat_limit`: a call of 30 seconds, with a limit of 20 seconds, is not given up. `test_only_an_orderly_stop_ends_a_call_from_outside` now counts the heartbeats too. Both pass, and both turn red without the regular heartbeat. Cancelling an operation outside stays deferred to S07 |
| S03-SEC-68 | No work on a goal with a quarantined event | **Done** for the four steps that the design names (§9.4): reserving money, using an answer, running a tool, starting the planning. Confirmed by the reviewer (§46.6). The call to the model is not one of them: SR-152. The deadline, the end of a budget pause and the settling of money still work, on purpose (OD-16). Tests: `test_a_change_after_the_decision_stops_the_tool` (case "quarantined"), `test_who_may_reserve` |

| Deferred row | What | Due |
|---|---|---|
| S04-SEC-20 | What must be true before a real provider is connected | With that change; owner's decision |
| S04-SEC-21 | Orders hidden in content that is looked up, 100 and more variants | S05 |
| S04-SEC-22 | Switches that stop all model and tool calls | S07 |
| S03-SEC-64, S07 part | Cancelling of external operations in progress | S07 |
| S03-SEC-58, -66 | Own role for the activity worker; audit of the Rust packages inside `temporalio` | First non-local deployment |
| S03-SEC-59, -61, -62 | Temporal with login and TLS; the monitor is watched; a narrow Temporal credential for it | S10 |
| S03-SEC-60 | One delivery row per consumer | Before a second consumer |
| S03-SEC-63 | Fair retries per customer | Before the pilot profile |

Open questions for the owner, each with a safe default in use (`ADR_QUESTIONS.md`): Q-153, Q-163 to Q-169, Q-172, Q-174. Orchestrator defaults: Q-178, Q-179, Q-187 (a lost call and one with impossible token counts are reported together; to be answered before the first real provider). None blocks S04. ADR-005, -007, -010, -011 and -014 are accepted (D-66). The files of 005 and 007 still say Proposed, because they are frozen records; `S04-ratified.md` counts. The others from `adr-001` to `adr-013` are Proposed.

**Speed and cost.** No speed measurement was made in S04. Cost: none. The prices in the ledger are made-up prices of the mock; no paid resource was used.

## 8. Gate configuration under test

The first four sums are the same in the final copy, in `4d4a557`, in `97fd4ef` and in `83a5f74`. The fifth file changed twice. In `4d4a557` it was `5fb8e0cee3e470ed574e10c811145ca6ee592d3a5c4680f4dc267be33ad38c11`, with s04 295; in `97fd4ef` it was `c3525998437c882fb6aa76b11ea0d3728a4dc315f4f5e047c83ad497ffb8b563`, with s03 101 and s04 301.

| File | Role | sha256 |
|---|---|---|
| `tests/gate_exclusions.toml` | Named exclusion of S01-SEC-80 (3 test IDs), extended to S04 by D-67 | `d8ad0b47b6229f7ebb1648be97064193592f274b2efcd601016395b9cc7c5032` |
| `tests/revenueos_gate.py` | Rules and expiry of the exclusion | `2ed3ef9449468bdeed853803faa21651b0883148f6455587093cfcc6857850d2` |
| `tests/security/test_input_limits.py` | Compensating control S01-SEC-79, unchanged since S01 | `88f2815fbb6a61bc2e4c263a4aefc13ee96591e5708b8d308ad8d04d8b376fe0` |
| `tests/acceptance/test_error_precedence.py` | Compensating control S01-SEC-79, unchanged since S01 | `2af5ee46529038308d47ed1ab09453907db64b04d3f70d1ad698180d6e61e2a9` |
| `tests/ci/check_gate_report.py` | Pinned minimum counts: gate-s01 3639, base 197, s03 102, s04 301, together 600 | `c66c083b297a8c0498d1b79ad66742e5c10b451c39a54fc718a420324b93820a` |

The 3 excluded upload-size tests are reported as EXCLUDED, never as passed. D-67 ends the exclusion with S04: from the S05 gate record on it is invalid.

## 9. Human sign-off (owner)

**How S04 is signed.** The same way as S02 and S03 (`S02_GATE.md` §9): the owner's approving review of the S04 pull request, on its last commit, is the signature. It means:

1. The S04 gate is approved, and the open points of §7 are accepted.
2. **The new database access is approved: `docs/decisions/S04-ratified.md` section 2** (D-27). That is the access of the AI part (§2.1) and the additions for the monitor (§2.2). Until then that section is only a proposal.
3. The owner knows that they did not run the demo themselves and that the teach-back is open (§10).

The signature is recorded here in the first commit after the merge, before any S05 work, and checked by the security reviewer against GitHub. To refuse, the owner requests changes instead. An approval whose text lists changes means APPROVED WITH CHANGES; those changes are made before S05 starts.

**Before the merge**, besides the approval: the owner's one visit to the GitHub settings (D-68), after which nine checks are required, read back in §4. The four parts of the test suites are not on that list by name: the job "all suites …" always runs and is red unless each part passed, and a part that is renamed later would block every merge. The pull request tells the owner so. Also before the merge: all hosted jobs green on the approved commit. The orchestrator merges only then (S02_GATE.md §12, "Who merges").

| Item | Decision |
|---|---|
| Open points in §7 accepted | ☐ |
| Access of the AI part and additions for the monitor, S04-ratified section 2 | ☐ |
| **S04 gate** | ☐ APPROVED ☐ APPROVED WITH CHANGES ☐ BLOCKED |
| Name / date | |

## 10. Teach-back and the owner's computer

**Teach-back: not done.** It is offered and not asked for, for the reason given in `S03_GATE.md` §10, which is the orchestrator's reading and not the owner's ruling. Without it, the blueprint (§19.5) says the learning exit criterion stays incomplete; it is recorded here as incomplete. Three questions, whenever the owner likes:

1. A text in a goal tells the model to send an e-mail, and the model obeys. Why does nothing happen?
2. The money is reserved before the model is asked. What would go wrong if it were counted only afterwards?
3. The AI program crashes in the middle of a call, and nobody knows whether the call was made. Why does the goal still pay the full estimate?

**Local database.** The new role is not created on the owner's computer before the approval. After it, `docs/runbooks/S04_LOCAL_UPGRADE.md` brings an existing local database to S04, from S01, S02, S03 or empty. The demo needs none.

## 11. Hosted CI (2026-12-30)

| Field | Value |
|---|---|
| Runs before these | Two, both red: 52756205013 and 52761903225 (§2.2) |
| Pull request | [4](https://github.com/Ramachandran-007/crm/pull/4), opened as a draft on `83a5f74` at 23:51 UTC with the agent account, against `main` at `f8027e0` |

**Three runs on GitHub belong to this gate.** All were started by hand, attempt 1. The first is on `4d4a557`, 13 of 13 jobs green. The second is on `97fd4ef`: 12 of 13, **the S03 gate red** (§2.2). The third is on the final commit, `83a5f74`: **13 of 13 jobs green.** It is the run that counts.

| | `4d4a557` | `97fd4ef` | `83a5f74` |
|---|---|---|---|
| Run (each on `https://github.com/Ramachandran-007/crm/actions/runs/`) | [52819153227](https://github.com/Ramachandran-007/crm/actions/runs/52819153227), 19:02 to 19:38 UTC: **13 of 13 green** | [52843580509](https://github.com/Ramachandran-007/crm/actions/runs/52843580509), 21:28 to 22:03 UTC: **12 of 13 green, 1 red** | [52860027392](https://github.com/Ramachandran-007/crm/actions/runs/52860027392), 23:14 to 23:50 UTC: **13 of 13 green** |
| Main gate (G1-G3) | `3639 passed, 1 warning, 3 excluded in 438.24s`; floor and exclusions OK; audit 0 violations | `3639 passed, 1 warning, 3 excluded in 523.91s`; floor and exclusions OK; audit 0 violations | `3639 passed, 1 warning, 3 excluded in 434.32s`; floor and exclusions OK; audit 0 violations |
| Failure injection (G4) | `197 passed in 747.66s`; floor OK | `197 passed in 723.18s`; floor OK | `197 passed in 728.04s`; floor OK |
| S03 gate (kill tests) | `101 passed in 2077.56s`; floor OK; the operator check of held events `0 finding(s)` | **`1 failed, 100 passed in 1771.58s`**; "RESULT: FAIL" | `102 passed in 2081.35s`; floor OK, `test_s03_kill.py` 36; the operator check of held events `0 finding(s)` |
| S04 gate (crash and race tests of the model call) | `295 passed in 1809.03s`; floor OK | `301 passed in 2076.46s`; floor OK, `test_s04_goal.py` 28, `test_s04_call.py` 22, `test_s04_plan_cost.py` 36 | `301 passed in 2143.18s`; floor OK, the same three files with 28, 22 and 36 |
| A-07 gate | `14 passed in 14.19s`; audit 0 violations | `14 passed in 9.91s`; audit 0 violations | `14 passed in 10.20s`; audit 0 violations |
| All suites, in four parts | contracts 2695, persistence 705, API 1286, workers 469, orchestrator 473, usage 236, policy 258, agents 396 passed; QA dev mode `2758 passed, 1477 skipped`; audit 0 violations in each part | The same numbers, but QA dev mode `2758 passed, 1483 skipped`: the six new crash tests need a database and run in the S04 gate; audit 0 violations in each part | The same numbers, but QA dev mode `2758 passed, 1484 skipped`: one more, the new W4b test, which runs in the S03 gate; audit 0 violations in each part |
| Static | Lint, types and pins OK; CI rows `1804 passed` (`tests/ci` with 1791, and `test_superuser_guard.py` with 13; 12 tests more run on our computer, because they need the local file `infra/local/.env`); frozen records, question IDs, imports, history files, ports and one-writer 0 findings | Lint, types and pins OK; CI rows `1804 passed`; the same checks 0 findings | Lint, types and pins OK; CI rows `1804 passed`; the same checks 0 findings |
| Dependency audit | `No known vulnerabilities found` | `No known vulnerabilities found` | `No known vulnerabilities found` |
| Secret scan | `secret-scan: PASS`, 12 known findings, 0 new | `secret-scan: PASS`, 12 known findings, 0 new | `secret-scan: PASS`, 12 known findings, 0 new |
| Logs, with checksums in `SHA256SUMS` | `docs/evidence/s04_gate_hosted_4d4a557/` | `docs/evidence/s04_gate_hosted_97fd4ef/` | `docs/evidence/s04_gate_hosted_83a5f74/` |

The commits after `83a5f74` change only documents: this record, its evidence, the review, `README.md` and `FROZEN.toml`. The pull request starts a run of its own with each push. **All 13 jobs must be green on its last commit, and the owner's approval must be given on that commit, before the merge.** §12 records that run.

## 12. Owner's signature and the merge (appended 2026-12-31)

Copied from GitHub by the orchestrator, as §9 describes. The table in §9 stays as the owner saw it when approving.

| Field | Value |
|---|---|
| Decision | **S04 gate: APPROVED**, no text in the review, so no changes asked |
| Signature | Approving review `6570708527` of pull request 4 |
| Reviewer | `Ramachandran-007`, repository owner |
| Commit approved | `4007ba7a8e3500f9fd96d612ff6319799e204591` |
| Time | 2026-12-31 05:31:31 UTC |
| Hosted checks on that commit | Run [52868279431](https://github.com/Ramachandran-007/crm/actions/runs/52868279431), started by the pull request, attempt 1, 00:11 to 00:47 UTC: all 13 jobs green |
| Merge | `6637b70817073eda93c075b0d63515bda536ec4c`, a merge commit, 05:32:00 UTC, by the orchestrator with the agent account. Parents: `f8027e0` (`main`, not moved since the run) and `4007ba7` (the approved commit) |

By §9 this review approves the gate, accepts the open points of §7, and approves the database access of `S04-ratified.md` section 2 (D-27): the AI part (§2.1) and the additions for the monitor (§2.2). Both are in force from now on.

**The condition before the merge (D-68) was met:** the owner changed the ruleset `protect-main` (30478315) at 05:29:36 UTC. Read back with `gh api` before the merge: active, and these 9 checks are required, each from GitHub Actions:

1. `S01 gate G1-G3 (blank gate DB, migrate, seed, inspector, API, full QA suite in gate mode, SRQ-1 E...`
2. `lint, typecheck, pin-check, CI rows`
3. `S01 gate G4 (failure injection 5/5 + Q-100 SRQ-3 on the throwaway stack)`
4. `S03 gate (kill tests W1-W12, outage and monitor rows on the throwaway stack)`
5. `S04 gate (crash and race tests of the model call on the throwaway stack)`
6. `all suites on the digest-pinned PostgreSQL + superuser-use audit`
7. `A-07 gate (blank DB, migrate, seed, inspector, API, S01-SEC-01..08, audit)`
8. `secret-scan (gitleaks; working tree incl. docs/** + full history vs ADR 1 baseline)`
9. `dependency-audit + SBOM`

**Found after `4007ba7` and before the signature.** The commit did not change any more; the findings went into the text of the pull request, which the owner could read before approving:

- **SR-153 (medium):** a suspension can wait without end behind new work. **SR-154 (medium), SR-155, SR-156 and SR-157 (low):** see `S04_SECURITY_REVIEW.md` from §50 on.
- **The way back in `docs/runbooks/S04_LOCAL_UPGRADE.md` ("Going back")** deletes the present database before it reads the copy. Not to be used until it is corrected.
- **Not in that text: SR-158 (low),** found on the same morning, on the same way back: a copy is loaded with full rights before anything checks it.

The security reviewer recorded that none of SR-153 to SR-156 blocks this gate, and that SR-157 exposes nothing in S04. The corrections come after this record, in a pull request of their own, for the owner's approval.

This file is listed in `FROZEN.toml` as a signed gate in the commit right after this one.
