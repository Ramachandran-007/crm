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
