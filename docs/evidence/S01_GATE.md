# S01 Gate — Evidence and Sign-off

**Status: EVIDENCE RECORDED — AWAITING HUMAN SIGN-OFF. S01 is NOT passed until the owner signs §7.**
One exit item is **BLOCKED** (GitHub CI has not run; §5) and needs an owner decision.

| Field | Value |
|---|---|
| Commit under test | `98d0a8aa6b67fae7ebc36b2490f5a8ae009b9971`, branch `claude/loving-feynman-dqvv4d`, working tree clean (0 entries) at every run |
| Date (UTC) | 2026-12-12, runs 12:43–12:50 |
| Run by | Orchestrator (not the implementer of any reviewed code); independent reproduction by the Security reviewer in `S01_SECURITY_REVIEW.md` §9 (R1–R13) |
| Environment | Local cloud sandbox; Docker compose PostgreSQL 17.12 (digest-pinned); synthetic data only; no outbound network from the app; no production, cloud, paid or customer resources |
| Binding rules | `docs/decisions/S01-ratified.md` §5.1 and §8.5; kickoff §4 "EXIT S01" |
| Logs | `docs/evidence/s01_gate_98d0a8a/` (checksums in `SHA256SUMS`; the API log is gzipped and contained 0 token, DSN or traceback strings) |

## 1. Runs on `98d0a8a`

| # | Command | Result (actual output) | Log |
|---|---|---|---|
| G1 | `make migrate DB=test && make seed DB=test && make inspector` | exit 0; head `0002_paused_budget`; 4 synthetic tenants; inspector `revenueos_qa_inspector` read-only, BYPASSRLS, not superuser | `prep.log` |
| G2 | API: `REVENUEOS_DB_POOL_SIZE=1 infra/local/run-with-env.sh --db test --profile test --dsns app .venv/bin/revenueos-api` on 127.0.0.1:8000 | `startup checks passed`, `/health/ready` → `{"status":"ready"}`; stopped after G3 | `api8000.log.gz` |
| G3 | Full QA suite, **gate mode**: `run-with-env.sh --db test --profile test --dsns app,inspector,migration -- tests/fixtures/create_probe_roles.sh --run -- tests/fixtures/qa_gate_env.sh … -- tests/.venv/bin/pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA` | **`1119 passed, 3 excluded in 228.73s`**, 0 failed, 0 skipped, 0 errors, EXIT=0; `probe_roles_remaining=0` | `gate-full.log` |
| G4 | Failure injection + SRQ-3 on the **throwaway** stack: `tests/fixtures/fi_stack.sh up` / `run -- tests/.venv/bin/pytest tests/failure_injection tests/throwaway -rA` / `down` | up 0 / run 0 / down 0; **`9 passed in 22.77s`**: FI-001, FI-002, FI-003, DB outage, FI-010 (**5/5**) + 4 Q-100 (SRQ-3) rows; teardown `containers=0, volume … present=0` | `fi-up.log`, `fi-run.log`, `fi-down.log` |
| G5 | `make gate-a07` then `make gate-down` | EXIT=0; **`14 passed in 6.40s`**; `superuser-use-audit: 1409 log line(s) parsed, 320 connection(s) received, 21 revenueos_app TCP session(s), 0 violation(s)`; operator sessions 7 (init 4, inspector 3); `RESULT: PASS`; gate-down 0 | `gate-a07.log`, `gate-down.log` |
| G6 | `make lint; make typecheck; make test; make scan` | EXIT=0. ruff `All checks passed!`; mypy `no issues found in 46 source files`; contracts `1195 passed`; persistence `150 passed`; apps/api `776 passed`; QA dev mode `528 passed, 603 skipped`; `make test: all suites passed`; pin-check `0 finding(s)`; `secret-scan: PASS` (12 baselined history findings, 0 new); pip-audit `No known vulnerabilities found` ×2 | `checks.log` |

Only `revenueos-local-postgres-1` was left running afterwards (never stopped).

## 2. Kickoff "EXIT S01" criteria

| Criterion | Evidence (G3 unless stated) | Result |
|---|---|---|
| Valid POST returns `202` | `tests/acceptance/test_goal_create.py::test_acc001_valid_post_returns_202_goal_accepted`, `::test_acc002_exactly_one_goal_request_and_outbox_row` | PASS |
| Replay does not duplicate | `tests/acceptance/test_idempotency.py::test_acc010_…`, `::test_acc011_…`; `tests/acceptance/test_concurrency.py::test_acc020_concurrent_identical_requests_create_exactly_one_goal` | PASS |
| Conflicting key returns `409` | `tests/acceptance/test_idempotency.py::test_acc012_…` (3 cases), `::test_acc013_…`; `test_concurrency.py::test_acc021_…` | PASS |
| Forced error leaves no half-commit | G4 FI-001, FI-002 (exactly 503 `dependency_unavailable`, 0 rows, key not reserved); DB outage row | PASS |
| Tenant B sees none of tenant A | `tests/acceptance/test_auth_and_tenancy.py::test_acc032_…`, `::test_acc033_…`, `::test_acc034_…`, `::test_acc035_…`; G5 A-07 rows | PASS |
| Restart preserves data | G4 `test_fi010_goal_readable_after_api_and_db_restart` (persistent named volume) | PASS |
| CI passes | GitHub Actions has **not run** on this branch (§5) | **BLOCKED** |
| Reviewer passes | `S01_SECURITY_REVIEW.md` §9: **APPROVE FOR COMMIT**, gate conditions met pending this rerun | PASS |
| Human sign-off | §7 | **PENDING** |

## 3. §5.1 assumptions required e2e for S01 exit

| Assumption | e2e evidence on `98d0a8a` | Result |
|---|---|---|
| **A-01** tenant only from the principal | G3: SEC-08, SEC-27(b), SEC-34, SEC-39..42, Q-71 (Q-9) row 3, ACC-032..035 (`test_auth_and_tenancy.py`, `tests/security/test_tenant.py`) | **VERIFIED e2e** |
| **A-03** outbound disabled | G3: SEC-58, ACC-040 (`test_validation.py::test_acc040_outbound_enabled_true_is_422`, `tests/security/test_outbound_disabled.py`); SEC-59 CI check (`tests/ci/`) | **VERIFIED e2e** (local; GitHub CI layer BLOCKED, §5) |
| **A-06** app role not owner, no BYPASSRLS, no superuser/BYPASSRLS membership, owns no tenant table | G3: SEC-10..13 and the Q-65 (ADR-Q6) boot matrix incl. 20(e) (`tests/security/test_profile_safety.py`); G4: 20(f) / Q-100 (SRQ-3) indirect-superuser chain refused (`tests/throwaway/test_srq3_indirect_superuser.py`) | **VERIFIED e2e** |
| **A-07** RLS fails closed | G5 `make gate-a07`: migrate from blank → seed → inspector → API → 14 rows → superuser audit 0 violations | **VERIFIED e2e** |

## 4. §8.5 added conditions

| Condition | Evidence | Result |
|---|---|---|
| Failure injection 5/5 on a throwaway Postgres with persistent storage | G4 (project `revenueos-fi`, named volume, removed afterwards) | MET |
| SR-15 closed | `S01_SECURITY_REVIEW.md` §9 condition re-check; `tests/ci/test_ci_checks.py::test_sr15_*` passed in G3 | MET |
| SR-19 closed | `docs/security/S01_SECURITY_TEST_LIST.md` v3: 89 IMPLEMENTED, 1 EXCLUDED, 1 RETIRED, 0 TO IMPLEMENT, 0 BLOCKED | MET |
| SR-21 closed | §9 re-check; `tests/security/test_forced_429.py` passed in G3 | MET |
| Q-98 (SRQ-1) named exclusion | G3 summary: `EXCLUDED: 3` = `tests/acceptance/test_error_precedence.py::test_n5_edge_413_is_error_v1[content-length|chunked|chunked-lying-content-length]`, each printed with ruling, compensating control (S01-SEC-79) and expiry (first non-local deployment or G5). Reported as EXCLUDED, not passed. | AS RULED |

## 5. BLOCKED

| Item | Why | Alternative evidence | Needs |
|---|---|---|---|
| GitHub Actions CI on `98d0a8a` | `.github/workflows/ci.yml` triggers only on `pull_request`, push to `main`, or `workflow_dispatch`; none has occurred, so the hosted CI has never run (`gh api …/actions/runs?branch=…` → `total_count 0`). Starting a run uses the account's Actions minutes, which was not approved. | G6 runs the same `make` targets locally (all exit 0). | Owner: approve a manual `workflow_dispatch` run on this branch (or a PR), or accept local G6 as the S01 CI evidence. |

## 6. Open items the owner must settle at sign-off (from `S01_SECURITY_REVIEW.md` §9)

1. **SR-24:** acknowledge the label-only rewrite of frozen records (S01-ratified, S00_REVIEW, earlier review sections) to permanent question IDs.
2. **SR-27:** confirm no non-local deployment exists today (the exclusion's invalidation relies on repo markers and run context); the exclusion file is deleted at the first deployment.
3. **SR-25:** the history-secret scan requires commit `7ac2c2f`, reachable only via branch `claude/wip-stopped-agents-s01`. Keep the branch, tag the commit, or adopt a history-rewrite policy.
4. **SR-22:** `make test-rotation` is local-only (BLOCKED in CI by the reviewed CI guard). Accept, or approve a reviewed relaxation for disposable runs.
5. **ADR 1:** confirm the local `infra/local/.env` passwords are rotated.
6. **ROS-009 / ROS-010:** one-command demo and human teach-back.
7. Open question from the Records pass: whether `OD-` decision labels get permanent IDs (would take Q-102 onward).

## 7. Human sign-off (owner)

| Item | Decision |
|---|---|
| CI evidence (§5) | ☐ hosted CI run approved and green ☐ local G6 accepted for S01 |
| SR-24 acknowledged | ☐ |
| SR-27: no non-local deployment exists | ☐ |
| SR-25 decision | |
| SR-22 decision | |
| Local `.env` rotated | ☐ |
| ROS-009 demo seen / ROS-010 teach-back done | ☐ |
| **S01 gate** | ☐ APPROVED ☐ APPROVED WITH CHANGES ☐ BLOCKED |
| Name / date | |

## 8. Gate configuration under test (appended 2026-12-13)

Appended only; §1–§7 are unchanged. The hosted CI run (§9, to be appended when it completes) must report these exact checksums in `build/gate-s01/gate-exclusions-report.txt` (the `s01-gate-artifacts` artifact) and exactly `1286 passed, 3 excluded`.

| File | Role | sha256 |
|---|---|---|
| `tests/gate_exclusions.toml` | Q-98 (SRQ-1) named exclusion of S01-SEC-80 (3 test IDs) | `7a3c66e9e1e6125071c1130fa390de3c0d99dcd74727825631b7ef2387433208` |
| `tests/security/test_input_limits.py` | Compensating control S01-SEC-79 (`test_limit_counts_bytes_read`) | `88f2815fbb6a61bc2e4c263a4aefc13ee96591e5708b8d308ad8d04d8b376fe0` |
| `tests/acceptance/test_error_precedence.py` | Compensating control S01-SEC-79 (`test_row1b_413_streaming` ×2, `test_row1_413_beats_415`, `test_n2_413_beats_401`) | `2af5ee46529038308d47ed1ab09453907db64b04d3f70d1ad698180d6e61e2a9` |

SR-40 (accepted residual, S01-ratified §8.8): a same-count replacement of a compensating case is not detected by the report check. For this gate it is bounded by the three checksums above, which the §9 record compares with the hosted run's `gate-exclusions-report.txt`, and by the security review (`S01_SECURITY_REVIEW.md` §12–§13). `.github/CODEOWNERS` adds a merge-time control only once `main` requires Code Owner review and the code owner is an account other than the PR author; until then it is advisory.

## 9. Hosted CI run (appended 2026-12-25)

Appended only; §1–§8 are unchanged. **Result: green, all 7 jobs, on the first attempt for this head.** This section supersedes three earlier entries without editing them: the §2 row "CI passes" (BLOCKED), the §5 row (BLOCKED) and the header line that says one exit item is BLOCKED. **S01 is still NOT passed until the owner signs §7.**

### 9.1 What was tested

| Field | Value |
|---|---|
| Run | https://github.com/Ramachandran-007/crm/actions/runs/51728748315 (`pull_request`, attempt 1, 2026-12-25 05:02–05:07Z), draft pull request 1 |
| Head commit | `78668fe7ca605c4bcb0978877f71bf568c63abcc`, branch `claude/loving-feynman-dqvv4d` |
| Commit the runner checked out | `b11983d8f51d21a8839dc9e05e30eddbd0fd2217`, GitHub's trial merge of the head into `main` |
| `main` | `87036fa7ddccbbe7b460395b10d708cb42ae62b3` (the owner's S00 signature commit) |
| SR-51 | The checked-out tree differs from the head tree by one file only: `docs/evidence/S00_GATE.md`, 8 lines added, 0 removed. No test, script or application file reads it (`S01_SECURITY_REVIEW.md` §16.5), so the result is valid for the head commit. |
| Runner | GitHub-hosted `ubuntu-24.04`, `contents: read` token, the workflow references no secrets, synthetic data only |

### 9.2 Results

| Job | Result (actual output) | Log |
|---|---|---|
| S01 gate G1-G3 | **`1286 passed, 1 warning, 3 excluded in 273.11s`**; `check-gate-report [s01]: OK`: 0 failed, 0 errors, 0 skipped; audit 0 violations; `probe_roles_remaining=0` | `gate-g1-g3.log` |
| S01 gate G4 | **`9 passed in 18.47s`** (failure injection 5/5 + 4 Q-100 (SRQ-3) rows); `check-gate-report [fi]: OK` | `gate-g4-failure-injection.log` |
| A-07 gate | **`14 passed in 5.73s`**; audit 0 violations | `gate-a07.log` |
| All suites + superuser-use audit | contracts `1195 passed`; persistence `150 passed`; apps/api `776 passed`; QA dev mode `695 passed, 603 skipped`; audit 0 violations | `db-tests.log` |
| Lint, typecheck, pin-check, CI rows | ruff `All checks passed!`; mypy `no issues found in 46 source files`; pin-check `0 finding(s)`; `405 passed` | `static.log` |
| Secret scan | PASS: 12 baselined history findings, 0 new | `secret-scan.log` |
| Dependency audit + SBOM | `No known vulnerabilities found` (2 audits) | `dependency-audit.log` |

The 3 EXCLUDED cases are S01-SEC-80 under Q-98 (SRQ-1). They are reported as EXCLUDED, not as passed. The 603 dev-mode skips are by design: those rows run in the G1-G3 job in gate mode, where a skip is a failure.

### 9.3 Checksums against §8

The hosted run reports exactly the three §8 values: `tests/gate_exclusions.toml` `7a3c66e9…3208`, `tests/security/test_input_limits.py` `88f2815f…6fe0`, `tests/acceptance/test_error_precedence.py` `2af5ee46…e2a9`. This satisfies SR-44 and bounds SR-40.

**Source, stated exactly:** they were read from the job log, where `check_gate_report.py` prints the same report that it writes to `gate-exclusions-report.txt`. The `s01-gate-artifacts` download itself was **not opened**: this session's network does not allow GitHub's artifact storage. Its digest in the log and in the GitHub API is the same: `sha256:e5a41a3bfaebc935e0cb507ef227a5ec6e7675853dfb04b429b0dbb85b5f0776`. The owner can open it from the run page until 2027-01-24.

### 9.4 Evidence files

`docs/evidence/s01_gate_hosted_78668fe/`: the 7 job logs, `COMMIT`, `run.json`, `artifacts.json` (artifact digests and expiry dates) and `SHA256SUMS`.

### 9.5 Notes for the record

1. **The first hosted run failed** (`51726010700`, head `c078d90`, 4 of 7 jobs). Causes: a CI colour setting that made test output unreadable to the checks, and a `make bootstrap` that did not install two workspace packages into `tests/.venv`. Fixed in `78668fe`; no gate, check, exclusion or test was changed (`S01_SECURITY_REVIEW.md` §16).
2. **SR-55.** The earlier local G1–G3 runs, including §1, used a `tests/.venv` that had been extended by hand. The results stand, but `make bootstrap` alone did not reproduce them until `78668fe`. This hosted run used an environment built only by `make bootstrap`.
3. **SR-54 (open, owner action).** Agent sessions act on GitHub through the owner's account. GitHub records therefore show which credential made a change (tag, `main`, rulesets, pull request), not whether a person or a session did.
4. The commit that adds this section changes documentation and evidence files only, so the head moves after the run recorded here. CI runs again on the new head.

### 9.6 State of the §6 and §7 items

| Item | State |
|---|---|
| CI evidence | Hosted run green (this section) |
| SR-24 | Acknowledged by the owner; option (a) restored in `c9d6301` (S01-ratified §8.6, §8.8) |
| SR-27 | Confirmed by the owner: no non-local deployment (S01-ratified §8.6) |
| SR-25 | Tag `audit/secret-baseline-7ac2c2f` is pushed and protected (S01-ratified §8.10) |
| SR-22 | Ruled: local-only until the first deployment (S01-ratified §8.6) |
| `OD-` labels | Ruled: permanent IDs through the mapping table (S01-ratified §8.6) |
| Local `.env` rotated | **Owner to do** |
| ROS-009 demo on a fresh clone, ROS-010 teach-back | **Owner to do** |
| §7 signature | **Owner to do** |

## 10. Final code head and the owner's demo (appended 2026-12-25)

Appended only; §1–§9 are unchanged. **S01 is still NOT passed until the owner signs §7.**

### 10.1 Hosted CI on the final code head

The §9 run was on `78668fe`. After it, `f84a471` changed the `Makefile` and three scripts in `infra/local/` (§10.2), so CI on `f84a471` is the run that covers the final code and scripts.

| Field | Value |
|---|---|
| Run | https://github.com/Ramachandran-007/crm/actions/runs/51745374907 (`pull_request`, attempt 1, 2026-12-25 07:12–07:18Z): **all 7 jobs green** |
| Head / checked-out merge / `main` | `f84a471b9548bcbdb601e76701d93bf404ad0ae1` / `e0fc0063d682135bd23a33399eaef143d64299ff` / `87036fa7ddccbbe7b460395b10d708cb42ae62b3`; the merge differs from the head only by `docs/evidence/S00_GATE.md` (+8 −0) |
| S01 gate G1-G3 | **`1286 passed, 1 warning, 3 excluded in 305.41s`**; `check-gate-report [s01]: OK`; audit 0 violations; the three checksums equal §8 (read from the job log, as in §9.3) |
| S01 gate G4 / A-07 gate | `9 passed in 18.62s` / `14 passed in 5.75s`, audit 0 violations |
| Other suites | contracts `1195 passed`; persistence `150 passed`; apps/api `776 passed`; QA dev mode `695 passed, 603 skipped`; audit 0 violations; CI rows `405 passed`; pin-check 0 findings; secret scan PASS; no known vulnerabilities |

### 10.2 ROS-009: `make demo` run by the owner

The owner ran it on their own computer (WSL, Ubuntu 22.04, system Python 3.10), in a fresh clone, and pasted the output into the session. The files hold that pasted text, extracted by the orchestrator. Left out: the shell prompt lines and, in run 1, make's own last line (`make: *** [Makefile:223: demo] Error 1`). The security reviewer checked that both files are consistent with the demo at each commit (`S01_SECURITY_REVIEW.md` §19). Who ran them, and on which machine, is the owner's statement; the owner confirms it in §7.

| Run | Commit | Result | File |
|---|---|---|---|
| 1 | `ced003c` | **FAIL.** 15 checks as expected; then the connection-log audit crashed on Python 3.10 (`ImportError: cannot import name 'UTC'`), so the demo failed closed. Fixed in `f84a471`: the audit now runs with the project's Python 3.13 (`S01_SECURITY_REVIEW.md` §18). | `docs/evidence/s01_owner_demo/run1-ced003c-FAIL.txt` |
| 2 | `f84a471` | **PASS.** 15 checks as expected, 0 different; audit ok; `DEMO RESULT: PASS` | `docs/evidence/s01_owner_demo/run2-f84a471-PASS.txt` |

Step 5 (a forced error leaves no half-commit) is not part of the demo. G4 covers it (§10.1).

### 10.3 What is left for §7

| Item | State |
|---|---|
| ROS-009 demo on a fresh clone | Reported by the owner (§10.2); the owner confirms in §7 |
| Local `.env` | `infra/local/.env` in the owner's demo clone was given new random passwords before the first run, with the command the session provided. The session has not seen the values. §6 item 5 (ADR 1) covers **every** local `infra/local/.env` the owner has used, including any earlier working copy. The owner confirms this in §7. |
| ROS-010 teach-back | **Owner to do** |
| §7 signature | **Owner to do** |

## 11. Owner sign-off for §7 (appended 2026-12-25)

- CI evidence: I accept the hosted CI runs in §9 and §10, all jobs green.
- SR-24: acknowledged. SR-27: no non-local deployment exists.
- SR-25: tag audit/secret-baseline-7ac2c2f, pushed and protected. SR-22: local-only until the first deployment.
- Local .env: the only copy on my computer is in my demo clone, and it has new random passwords. The copy in the cloud workspace was not changed. It is throwaway and holds synthetic data only.
- ROS-009: I ran make demo myself on my own computer. The first run failed, the second passed (§10.2).
- ROS-010 teach-back: I answered 4 multiple-choice questions in the session, and all 4 matched the system. In my own words: WRITE-ONE-SENTENCE-HERE
- S01 gate decision: WRITE-YOUR-DECISION-HERE
- Conditions: before any S02 work is merged to main, agent sessions get their own GitHub account without admin rights, and main requires my approval (SR-54, SR-63).
- Signed by: ramachandran-007, repository owner, 2026-12-25
