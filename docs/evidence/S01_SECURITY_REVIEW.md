# S01 Security Review (independent reviewer, step 4 of S01-ratified §8.3)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer (not an implementer of any reviewed file; D-07, A-14) |
| Date | 2026-12-12 |
| Scope | All uncommitted changes on branch `claude/loving-feynman-dqvv4d` over HEAD `dbd0d4f7fd60077ed0b278d8218e384c9c563f84` (`git status`: 94 entries; `git diff HEAD`: 56 tracked files, +2360/−1083, plus untracked `apps/api`, `.github/`, `.gitleaks.toml`, root `pyproject.toml`/`uv.lock`/`Makefile`, migration 0002, `infra/local/*` gate tooling, new `tests/**`) |
| Binding sources | `docs/decisions/S01-ratified.md` (all), `docs/contracts/HTTP_ERRORS.md`, `docs/security/S01_SECURITY_TEST_LIST.md`, `docs/architecture/A07_RLS_DESIGN.md`, `docs/architecture/API_DESIGN.md`, `docs/evidence/S01_TEST_PLAN.md`, `AGENTS.md` |
| Method | Every command below was run by the reviewer in this session; summary lines are pasted from real output. Implementer reports were not trusted. Nothing was committed; the only file written in the repository is this one. The superuser was used only through the owner-approved ADR-Q2 operator script (`make inspector`, and inside `make gate-a07`). |
| Decision | **APPROVE WITH CONDITIONS.** See §6. The implementation (apps/api, persistence, contracts v0.3.0, migration 0002, infra) has no commit-blocking finding. Three test/doc defects (SR-01, SR-02, SR-03) block the commit until fixed and the A-07 gate is re-run to exit 0. |

---

## 1. Findings

Severity scale: High (a gate or security property is not actually demonstrated) / Medium / Low / Info.

| ID | Severity | Path:line | Finding | Fix | Blocks commit? |
|---|---|---|---|---|---|
| SR-01 | **High** | `tests/security/test_rls.py:456-459` (also the guard at `:482`) | **The A-07 gate fails on the tree to be committed.** `make gate-a07` exits 1: 13 passed, **1 failed** (S01-SEC-08 `test_pool_interleaving_e2e`, "observed per iteration [0, 0, … 0]"). Root cause is the **test**, not the API: the new `API_BACKENDS_SQL` filters `backend_type = 'client backend'`, but for another role's session `pg_stat_activity.backend_type` is NULL unless the viewer has `pg_read_all_stats`, which the D-06 inspector does not have. Reproduced: as the inspector, the `revenueos_app` row shows `('revenueos_app', 'revenueos-api', None, None)`; `pg_has_role(current_user,'pg_read_all_stats','MEMBER')` = false. So the count is **always 0**, the row always fails, and the setup guard `sec08_single_api_instance` (`n > 1`) can **never fire** (a vacuous guard). The implementer's "14 passed" run (`tests/artifacts/a07-pytest.log`, 08:32) predates this test edit (`test_rls.py` modified 09:46). | Drop the `backend_type` predicate (keep `application_name = 'revenueos-api' AND datname = current_database()`), or add `usename = 'revenueos_app'`. Do **not** grant `pg_read_all_stats` to the inspector. Then re-run `make gate-a07` (must exit 0). Diagnostic: with only that predicate removed (patched copy in the reviewer's scratchpad, not in the repo), SEC-08 against the live API with pool size 1: `1 passed in 4.92s`. This is not gate evidence. | **yes** |
| SR-02 | Medium | `docs/architecture/A07_RLS_DESIGN.md:9` | The Status field says `make gate-a07` gave "14 passed / 0 skipped / 0 failed" on the uncommitted tree. That is no longer true for this tree (SR-01). Committing it would record a stale PASS claim (AGENTS.md: never claim a pass without actual output for what is committed). | After SR-01, re-run and paste the new summary, or change the status to "not yet passed on the reviewed tree". | **yes** |
| SR-03 | Medium | `tests/security/test_superuser_guard.py:27-30` | `_clean_env` strips `*DATABASE_URL` but passes `REVENUEOS_REQUIRE_IMPLEMENTATION=1` to the child pytest. In gate mode the **positive control** of the S01-SEC-18 guard (`test_control_non_superuser_dsn_does_not_exit_3`) therefore fails with exit 4 (`required env vars are unset: REVENUEOS_INSPECTOR_DATABASE_URL`). It passes in dev mode and in the CI static job. The negative cases (exit 3, zero TCP connections) pass. | Also drop `REVENUEOS_REQUIRE_IMPLEMENTATION` (and any `REVENUEOS_*` hook variable) in `_clean_env`. | **yes** (security row red in the gate run) |
| SR-04 | Medium | `.github/scripts/secret_scan.sh:78-79`; history commits `33ed92e`, `b817182`, `acbfb6a`, `7ac2c2f` | `make scan-secrets` **fails on history**: working tree clean (`no leaks found`, 258 files, docs/** included), self-test OK, but `gitleaks git --log-opts=--all`: `20 commits scanned … leaks found: 12`. All 12 are `local-…-not-a-secret` placeholders (old convention) in `.env.example`, a test DSN, the inspector fixture comment and the test plan. They are not real secrets, but the CI `secret-scan` job will be red. The git-ignored local `infra/local/.env` reuses the same historical superuser/owner/app placeholder values, so those local passwords are public. | Owner decision (ADR "history secrets", §5 owner-only). Restrictive interim: do **not** widen `.gitleaks.toml`; keep the job failing until the owner picks a narrow fingerprint-level ignore of exactly these 12 findings, or a history rewrite. Operators should rotate the local passwords in `infra/local/.env` to fresh values. | no (owner decision; blocks CI-green and A-04) |
| SR-05 | Medium | `tests/failure_injection/test_atomic_rollback.py:47-52,58`; `tests/failure_injection/test_restart_persistence.py:50-51`; `tests/revenueos_testlib.py:181-184` | FI-001/002 (`REVENUEOS_FAULTY_API_URL`) and FI-010 (`REVENUEOS_RESTART_CMD`) use plain `pytest.skip` when unset, **also in gate mode**. `make test GATE=1` does not enforce 0 skips, so a gate log could show 0 failed with these rows silently skipped. FI-001 accepts any 5xx, while S01-SEC-61(a) requires `500 internal_error`. | Use `require_env(...)` (fails in gate mode). In FI-001, assert `assert_one_error(resp, 500, "internal_error")`. This run observed exactly 500 `internal_error` (faulty-instance log: `exc_type=InjectedFault`, `error_code=internal_error`). | no |
| SR-06 | Low | `tests/security/test_authn.py:459-461`; `tests/security/test_input_limits.py:129-132` | Partial-BLOCKED passes: the S01-SEC-35 server-log-reason check and the S01-SEC-53 RSS check print `BLOCKED` and the test still **passes** when `REVENUEOS_API_LOG_FILE` / `REVENUEOS_API_PID` are unset. In this review both were set and both checks were asserted (no `BLOCKED` line in the log). | In gate mode, fail when the variable is unset. | no |
| SR-07 | Low | `tests/conftest.py:121-123` | The xfail ban only inspects the `xfail` **marker**. An imperative `pytest.xfail()` would slip through. There are none today (grep). | Add a `pytest_runtest_logreport` hook that fails on `report.wasxfail`. | no |
| SR-08 | Low | `apps/api/src/revenueos_api/config.py:158-161` | Outside local/test, `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` silently default to the synthetic identifiers. Reproduced: `REVENUEOS_ENV=staging` + a fresh Ed25519 key + no issuer/audience/kid → boots. This is not exploitable (the key check holds), but it is not fail-closed configuration. | Outside local/test, require explicit values (`ConfigError`). Fix before any non-local profile exists. | no |
| SR-09 | Low | `apps/api/src/revenueos_api/bootstrap.py:277-311` vs `profile_safety.py:209-225` | §1.1 asks for **one** `assert_profile_safety()`. `build_runtime` calls the five component checks itself (same order, verified), while `assert_profile_safety()` is the function the unit tests exercise. The two sequences can drift apart. | Have `build_runtime` call `assert_profile_safety()`, or add a test that asserts the two orders are the same. | no |
| SR-10 | Low | `docs/security/S01_SECURITY_TEST_LIST.md:69,71,317,370` | Reviewer-owned list drift: §3.1 still names the retired `REVENUEOS_TEST_DATABASE_URL` / `…_TEST_MIGRATION_…`. SEC-73 still allowlists `-not-a-secret` instead of `example-*` (owner ruling §8). ADR-Q1 still states the D-04-era default ("unauthenticated oversized → 401"), which Q-9 superseded. | The reviewer amends the list in the next edit (outside this file's scope). | no |
| SR-11 | Info | `tests/acceptance/test_error_precedence.py:335` | N5 (edge 413 is ErrorV1) ERRORs in gate mode: `unset REVENUEOS_EDGE_URL`. No edge proxy exists in S01. Q-10 assigns streaming 413 and the lying-`Content-Length` variant to the edge. | SRE provides the edge before any non-local exposure. Until then N5 is **BLOCKED**, never PASS. | no |
| SR-12 | Info | `infra/local/audit_pg_connections.py:7-11` | S01-SEC-19 allows every `[local]` superuser session (ADR-Q2), so it cannot tell init and inspector provisioning apart from other Unix-socket superuser use. | Optionally bound the expected `[local]` superuser session count per run. | no |
| SR-13 | Info | `tests/security/test_profile_safety.py:310-324` | The ADR-Q6 transitive-member **boot** case fails in gate mode because the probe roles are not provisioned. The reviewer did not run `create_probe_roles.sh` (owner acknowledgement Q13 pending). The same rule is covered at the integration layer by a throwaway container (`test_role_safety_db.py`: transitive member of superuser / BYPASSRLS refused), inside the persistence suite's 150 passed. | Owner rules on Q13. | no |
| SR-14 | Info | `apps/api/src/revenueos_api/app.py:356` | The idempotency key is logged as an unsalted 16-hex SHA-256 prefix, so low-entropy client keys could be correlated across logs. This is acceptable for synthetic S01. | Revisit with ADR-014 (PII-safe observability), e.g. keyed HMAC. | no |

**Counts:** High 1, Medium 4, Low 5, Info 4. **Commit-blocking:** SR-01, SR-02, SR-03. All three are test or doc defects. No implementation finding blocks the commit.

### 1.1 Code-review results (no finding)

| Area | Verified (by reading and by black-box probe) |
|---|---|
| Q-9 `ERROR_CHECK_ORDER` | `app.py:338-394` runs 413 (declared-length fast path, then a streaming cap at 65,536+1 in `read_body_capped`), then 415, 401, 403 (tenant status **from the DB on every request**, then capability), 429 (reserved hook), 422 parse + Idempotency-Key, 409 (read-only lookup), 422 validation, then the write. Probes: no-auth text/plain 65,537 B → 413. No-auth text/plain small → 415. Suspended + bad signature → 401. Suspended valid → 403. Reader role + `1.0` body → 403. `1.0` + bad key → 422 `loc=body`. Good body + bad key → 422 `loc=header`. Unit test pins `[413,415,401,403,429,422,409,422]`. |
| 403 before idempotency | Lookup at `app.py:360` comes after `_tenant_then_capability`. The write re-checks status inside the transaction (`store.py:363`). N1 and SEC-37 (suspend, then replay → 403, never the cached 202) PASS e2e. |
| Identical bodies | 401 for unknown tenant / bad signature / missing token: identical apart from `request_id`, and the same `WWW-Authenticate: Bearer realm="revenueos"`. 409 for other principal / other fingerprint: identical bodies and the same header set. |
| Streaming 413 | Raw socket: chunked 73,728 B with no CL → 413 ErrorV1. TE chunked + `Content-Length: 10` → 413 ErrorV1. CL 65,537 → 413. CL 65,536 exact → 422 (passes the size step). `Content-Length: 10` + 70,000 B → the app sees 10 bytes and answers 422 (BE-Q2: edge-owned). |
| Number rule | `jcs.py:167-187`: `parse_float` / `parse_int` hooks receive the **raw token text**; nothing becomes a float first. Probes on `max_model_spend_minor`: `20000.0`, `2E4`, `2e+4`, `-0.0`, `0.0`, `1e400`, `[1, 2.5]` → `json_non_integer_number`. `-0`, `[-0]` → `json_negative_zero`. ±2^53 → `json_integer_out_of_range`. NaN/Infinity → `json_non_finite_number`. `00` → `json_invalid`. 2^53−1 → 202. Row 6b (accepted `20000`, then `20000.0` with the same key) → 422, not a replay. |
| D-09 write path | One `tenant_transaction`: status re-check, `INSERT … ON CONFLICT DO NOTHING RETURNING`, then on conflict a SELECT of the winner and the D-01 comparison; else goal, then (test-only fault point), then outbox; COMMIT with a deferred FK. Retryable SQLSTATEs → 503 + `Retry-After: 2`; anything else → 500. `goal_requests` stores ids/fingerprint/summary only (D-23). Outbox payload has no `intent`. There is no external effect anywhere (`check_no_outbound` PASS, SEC-58 PASS). ACC-020/021 (concurrency) PASS e2e. |
| Logging | Log sample from the e2e run (904 lines, all JSON): 0 matches for `eyJ`, `postgresql://`, `Bearer`, `qa-s01-`, `sec-s01-`, `password`, `not-a-secret`, `intent`, `Traceback`, `SELECT`, `INSERT`. The key set is exactly the allowlist (`jsonlog.LOG_FIELDS`). Exception messages are never logged, only `exc_type` and source locations. |
| `assert_profile_safety` | Reviewer's own boots (exit code / stderr): unset env → `synthetic_key` (3). `Test` and `" test"` → `unknown_profile` (3). production + empty inspector URL → `inspector_url` (3). local + fault → `fault_inject` (3). test + bogus point → `fault_inject` (3). staging + synthetic key as DER, raw 32 B, JWK, PEM-CRLF → `synthetic_key` (3) for each. pilot + private key file → `startup_refused:config:…` (2). staging + `REVENUEOS_MIGRATION_DB_ROLE=revenueos_app` → `db_role` (3). Positive control: staging + fresh key boots. The QA boot matrix covers the BYPASSRLS / migration-role / superuser-name (0 TCP connects) cases: 36 passed / 1 failed (SR-13). `assert_db_role_safe` checks the recursive `pg_auth_members` walk (any depth; NULL fails closed), catalog-wide tenant-table ownership and is/member-of migration role. Integration coverage comes from the throwaway container. |
| Fault hook inert outside test | Imported only in `bootstrap.py:314-321` under `profile == "test" and FAULT_INJECT in env`. Check 3 refuses it in every other profile. `build_fault_hook` re-checks `REVENUEOS_ENV`. SEC-69 (`-X importtime`) PASS. FI-003 / SEC-70 (header cannot trigger it) PASS. |
| Synthetic key | The fingerprint is a hard-coded constant over the raw 32 bytes and equals `.gitleaks.toml`'s pinned value and `secret_scan.sh`'s computed value (`083c1a2c…d679`). The private key is **absent from the built wheel and sdist** (reviewer `uv build`: only the public PEM, `synthetic_key.py`, `token_cli.py`). The token CLI refuses unless local/test. |
| Gitleaks allowlist | Exactly two allowlists: (a) `targetRules=["private-key"]` plus the exact path regex, with the fingerprint enforced by the script; (b) `regexTarget="secret"`, `^example-[A-Za-z0-9._~-]*$`. No `.gitleaksignore`, no `gitleaks:allow` comments. The self-test proves an AWS-shaped key and a password URL are reported and an `example-*` URL is not. |
| Migration 0002 / grants / RLS | 0002 only drops and re-adds `goals_status_check` (10 values) and does not import contracts. Downgrade fails closed while any `paused_budget` row exists. 0001 is unchanged (not in the diff). `test_0002_is_reversible_and_keeps_rls_and_grants` PASS. The gate's SEC-01 catalog row PASS at head 0002. No BYPASSRLS / SECURITY DEFINER in migrations (`check_migrations` PASS). |
| CI hygiene | Every `uses:` is pinned to a 40-hex SHA (`check_pins.py`: 0 findings; self-test 8/8). `actionlint` 1.7.12 exit 0. `permissions: contents: read`, `persist-credentials: false`, `pull_request` (not `_target`). Tools are SHA-256 verified. The CI db-tests job reproduced locally: superuser audit 0 violations. Upstream action SHAs were **not** re-verified against GitHub (network not used): BLOCKED for the reviewer, accepted from the platform note. |
| WIP branch `7ac2c2f` | Compared. The WIP API used the retired D-04 order and a single fault point. The current tree implements Q-9 and contains no WIP-only debug route, alias or DSN. Retired DSN names appear only in refusal logic, a docstring and SR-10 docs. |

---

## 2. Reproduction log (reviewer's own runs; real summary lines)

Environment: Linux, uv 0.11.32, Python 3.13, Docker Compose v2, PostgreSQL from the digest-pinned compose image, gitleaks 8.30.1 (`.tools/bin`), actionlint 1.7.12. Logs are in the reviewer's session scratchpad (not committed).

| # | Command | Exit | Summary line(s) |
|---|---|---|---|
| 1 | `make bootstrap` | 0 | `bootstrap: Python done. JS (pnpm) dependencies: not applicable until S06.` |
| 2 | `make lint` | 0 | `ruff 0.17.7` / `All checks passed!` |
| 3 | `make typecheck` | 0 | `mypy 2.4.1` / `Success: no issues found in 45 source files` |
| 4 | `make test` (local stack; persistence resets `revenueos_test`, as expected) | 0 | contracts `932 passed in 1.05s`; persistence `150 passed in 22.09s`; apps/api `147 passed, 1 warning in 1.12s` (Starlette TestClient/httpx deprecation); QA dev mode `213 passed, 257 skipped in 3.67s`; `make test: all suites passed` |
| 5 | `make scan-secrets` | **2 (FAIL)** | tree: `no leaks found` (258 files, docs/** included); history: `20 commits scanned` / `leaks found: 12`; self-test `ok`; `secret-scan: FAIL (working tree exit 0, history exit 1)` → SR-04 |
| 6 | `make scan-deps` | 0 | `uv lock --check` OK; `No known vulnerabilities found` (hash-pinned lock); `No known vulnerabilities found` (QA requirements); `dependency-audit self-test: ok (12 jinja2 advisory line(s) reported)` |
| 7 | `make scan-pins` | 0 | `pin-check self-test: ok (expected 8 findings, got 8)`; `pin-check: 6 file(s) scanned, 0 finding(s)`; `superuser-use-audit self-test: 6/6 ok` |
| 8 | `.tools/bin/actionlint` | 0 | (no findings) |
| 9 | `make gate-a07` (no faulty API instance) | **2 (script exit 1, FAIL)** | SEC-16 (1)-(4) all as expected; preload A/B → 202; `1 failed, 13 passed in 4.47s` (FAILED `test_pool_interleaving_e2e`, observed backends `[0 × 20]`); `superuser-use-audit: 916 log line(s) parsed, 196 connection(s) received, 20 revenueos_app TCP session(s), 0 violation(s)`; `RESULT: FAIL` → SR-01 |
| 10 | `make gate-down` | 0 | gate container and network removed |
| 11 | Dedicated DB for e2e: `make migrate DB=test && make seed DB=test && make inspector` (local stack; ADR-Q2 script) | 0 | 4 tenants `created` (A, B active; S suspended; R active); inspector `read-only, BYPASSRLS, no superuser` |
| 12 | API (single instance, app URL only, `REVENUEOS_ENV=test`, pool 1, port 8000): `infra/local/run-with-env.sh --db test --profile test --dsns app env … .venv/bin/revenueos-api` | — | `startup checks passed`, `profile=test`, `pool_size=1`, `fault_inject=null` |
| 13 | Full QA e2e, **gate mode**, failure_injection excluded: `run-with-env.sh --db test --profile test --dsns app,inspector,migration -- <env per TEST_PLAN §7.1: seed ids, fresh dev tokens, SEED_CMD, API_RUN_CMD, BOOT_PASSTHROUGH, FAULT_MODULE, API_URL, DB_POOL_SIZE=1, API_LOG_FILE, API_PID, REQUIRE_IMPLEMENTATION=1> tests/.venv/bin/pytest tests --ignore=tests/failure_injection -v -rA` | 1 | **`3 failed, 456 passed, 4 skipped, 3 errors in 48.33s`**. Failed: SEC-08 (SR-01), ADR-Q6 transitive boot (SR-13, owner Q13), SEC-18 positive control (SR-03). Errors: N5 ×3 (SR-11, no edge). Skipped: the four Q-9 429 rows, `BLOCKED: no S01 mechanism to force 429`. |
| 14 | Faulty instance (port 8001, `REVENUEOS_FAULT_INJECT=after_goal_insert`, test profile), then **separately** `… REVENUEOS_FAULTY_API_URL=http://127.0.0.1:8001 REVENUEOS_RESTART_CMD=<reviewer script: restart compose postgres + API> … pytest tests/failure_injection -v -rA` | 0 | **`4 passed in 8.17s`** (FI-001, FI-002, FI-003, FI-010). Faulty log: `status 500`, `error_code internal_error`, `exc_type InjectedFault`. |
| 15 | SEC-08 diagnostic: patched **copy** (scratchpad) with the `backend_type` predicate removed, same live API | 0 | `1 passed in 4.92s` (supports the SR-01 root cause; **not** gate evidence) |
| 16 | Reviewer black-box probes (raw socket + httpx; §1.1) | — | all as listed in §1.1 |
| 17 | Reviewer profile-safety boots (13 cases; §1.1) | — | all as listed in §1.1 |
| 18 | CI db-tests job reproduced: `make up STACK=gate && make test STACK=gate && make audit-superuser STACK=gate && make gate-down` | 0 | `932 passed`; `150 passed`; `147 passed`; `213 passed, 257 skipped`; `superuser-use-audit: 1318 log line(s) parsed, 321 connection(s) received, 47 revenueos_app TCP session(s), 0 violation(s)` |
| 19 | `uv build --package revenueos-api --wheel --sdist` (output to scratchpad) | 0 | no `*PRIVATE*` file in the wheel or sdist |
| 20 | Pass counts per file in run 13 | — | test_number_rule 41, test_validation 42, test_error_precedence 16, test_tenant_status 16, test_tenant 11, test_authn 13, test_input_limits 9, test_db_roles 4, test_outbound_disabled 1, test_fault_hook 1, test_profile_safety 36, test_rls 13, test_concurrency 2 |

The working tree was unchanged by the review (`git status`: still 94 entries; no new untracked files outside git-ignored build output). Every API process started for the review was stopped.

---

## 3. Rulings on pending reviewer questions

Each ruling applies the restrictive default where the record is ambiguous. Owner-only questions are listed in §3.1 and are not decided here.

| Question | Ruling |
|---|---|
| **A07-Q1** (UPDATE → 42501 instead of rowcount 0) | **Accepted.** Least privilege wins. With no UPDATE grant, `permission denied` is fail-closed for S01-SEC-04(b) and 07(c), as already accepted for INSERT. Condition: the S02 migration that grants UPDATE must, in the same PR, make 04(b)/07(c) exercise the `WITH CHECK`/`USING` path (rowcount 0 / policy violation). Until then the WITH CHECK-on-UPDATE property is "not exercised", never "PASS". |
| **A07-Q3** (read-only `current_setting` allowed) | **Accepted.** Reads of `current_setting('app.tenant_id', true)` are allowed in policies and guards. Writes must use only the bound-parameter `set_config('app.tenant_id', :x, true)`. S01-SEC-22 (scan) is still a QA gap; QA implements it with exactly this allowance. |
| **A07-Q5** (tenant provisioning by owner only) | **Accepted.** Tenants are created only by the owner role (`revenueos-seed` today, under the migration URL, as §8.2 already allows), inside the new tenant's own context. The app role never gets INSERT on `tenants`. A future admin path needs its own reviewed role, never the app role. |
| **A07-Q6** (`set-tenant-status` limited to 4 seeded ids) | **Accepted** (restrictive). Widening needs a reason and review. |
| **A07-Q7** (seed writes sample goals?) | **No.** Non-vacuity rows come from accepted API POSTs (as the gate does). No sample-rows option. |
| **BE-Q1** (test-only 429 forcing hook) | **Approved with conditions.** (1) Honoured only with `REVENUEOS_ENV=test`, refused elsewhere by check 3 (verified). (2) Process configuration only, never request-triggerable (verified for `after_goal_insert`; same code path). (3) The module stays un-imported outside the test profile (SEC-69 PASS). (4) A 429 row exercised through the hook is reported as "forced by test hook". It is never evidence of a limiter or of spend-cap enforcement (S04). (5) The forced instance runs on its own port and is **never** up during S01-SEC-08 (same `application_name`). QA may convert rows 4a/4b/5a/5b to use it. Until they do, those rows stay BLOCKED, never PASS. |
| **BE-Q2 / QA-Q12** (lying `Content-Length` belongs to the edge; TE+CL) | **Accepted.** With `Content-Length: 10` and a longer body, HTTP/1.1 ends the request after 10 bytes, so the app cannot see the excess. That variant is owned by the edge (Q-10, N5) and stays **BLOCKED** until an edge exists. At the app, row 1b is satisfied by chunked-without-CL and by TE+CL (both reproduced as 413 ErrorV1). For TE+CL the app must answer 413 ErrorV1 as tested. The edge, as request-smuggling defence (RFC 9112 §6.3), may reject **any** request carrying both TE and CL with 400 and close the connection. A test at the edge may accept that 400 for that framing only. |
| **ADR-Q7** (405 → `not_found`) | **Accepted as the interim S01 behaviour** (Security part of an OWN/SEC question). 405 with `Allow` and an ErrorV1 whose code is `not_found` and whose fixed message leaks nothing (verified). It invents no code (D-03) and clients treat it as a generic 4xx. Condition: `HTTP_ERRORS.md` documents this single status/code exception, and the next contract minor decides between a dedicated code and keeping it. The owner may override. |
| **BE-Q4** (security list still has D-04 expectations) | **Q-9 governs** (owner §8.2). QA's Q-9 re-basing of S01-SEC-38 and the §2.5 rows is correct. ADR-Q1 is **closed**: an unauthenticated oversized request gets **413**, not 401. The reviewer amends the security list (SR-10). |
| **QA Q11** (xfail vs BLOCKED for 429 rows) | **The BLOCKED marker is correct. `xfail(strict=True)` is overruled**: §10.4 forbids xfail, and the HTTP_ERRORS §2.5 suggestion yields to it. With BE-Q1 approved, the rows should run against a forced-429 instance. If they are not converted before the S01 gate, they are recorded as BLOCKED (no limiter exists in S01). That does not block S01 exit. |
| **QA Q14** (SEC-33 clock boundaries) | **QA owns it** (D-07). The backend's `apps/api/tests/test_tokens.py::test_time_boundaries_with_injected_clock` covers the same boundaries, but an implementer test does **not** count as S01-SEC-33 evidence. QA writes `tests/security/unit/test_token_clock.py` against the published H-SEC-7 entry point (`verify_synthetic_token`, `MAX_SKEW_SECONDS`, `MAX_LIFETIME_SECONDS`). Importing a documented hook is not importing implementation internals. Until then SEC-33 is a gap, not a PASS. |
| **Duplicated defence-in-depth role checks** (`profile_safety.py:139-206` on top of `assert_db_role_safe`) | **Keep them** for S01. They are cheap and fail closed, and they add the catalog-derived tenant-table-owner names to the migration-role set. Conditions: they may only add refusals, never relax one, and any divergence from `assert_db_role_safe` is a review item. Consolidating into `revenueos_persistence` in S02 is allowed **only** with a test proving that every refusal case still refuses. |

### 3.1 Owner-only questions (listed, not decided)

| Question | Where | Reviewer's note |
|---|---|---|
| ADR "history secrets" | SR-04 | 12 historical `-not-a-secret` placeholder findings make the full-history scan fail. Options: a fingerprint-exact ignore of those 12, a history rewrite, or accepting a red job. Restrictive interim: no allowlist widening. |
| Q13 probe roles (ADR-Q2 extension) | `tests/fixtures/create_probe_roles.sh`; SR-13 | The reviewer did not run it. The transitive boot case stays failing/BLOCKED in gate mode until the owner acknowledges. |
| Q-11 request budget vs per-goal cap | `docs/contracts/README.md:254` | 2^53−1 is accepted at intake today (reproduced: 202). |
| Q-12 exits from `paused_budget` | `docs/contracts/README.md:255`, `STATE_MACHINES.md` | Applied restrictively in the contract. |
| Q-13 spend-cap windows (time zone, calendar vs rolling) | `docs/contracts/README.md:256` | Needed before S04 enforcement. |
| BE-Q3 `ci` profile name | `API_DESIGN.md` §9 | Refused as `unknown_profile` today (restrictive). Owner decides. |

---

## 4. A-01 / A-03 / A-06 / A-07: e2e status (§5.1(3))

Under §5.1(2)/(3) only e2e counts, and only on the reviewed commit, recorded in `docs/evidence/S01_GATE.md` with human sign-off. The runs below were on the **uncommitted** tree. They are reviewer evidence, not the gate record.

| Assumption | e2e rows run by the reviewer | Result | Status |
|---|---|---|---|
| **A-01** tenant only from the principal | SEC-39..42 (`test_tenant.py`, 11 passed), SEC-27/34 (`test_authn.py`), ACC-032..035, Q-9 baseline, SEC-37/N1, FI-003, reviewer probe (body `tenant_id` → 422; header/query tenant ignored; B cannot read A's goal → 404) | all PASS **except SEC-08**: FAIL (SR-01 test defect; diagnostic with the fix PASS) | **NOT VERIFIED** until SR-01 is fixed and re-run (run 13, run 9) |
| **A-03** outbound disabled | SEC-58 `test_outbound_true_rejected_and_no_egress_e2e` PASS; ACC-040 PASS; SEC-59 `check_no_outbound` PASS (CI layer) | PASS | **e2e evidence obtained** (run 13). Re-run on the commit for the gate record |
| **A-06** app role not owner, no BYPASSRLS | SEC-10 `test_api_runtime_role_observed` PASS (observed `revenueos_app` on `revenueos_test`); SEC-11/12/13 PASS; boot matrix 36 PASS / 1 FAIL (transitive case, owner Q13); throwaway-container integration incl. transitive membership PASS (run 4) | PASS except the transitive boot case (BLOCKED, owner) | **e2e evidence obtained** for SEC-10..13 (run 13). Transitive boot case BLOCKED |
| **A-07** RLS fails closed | `make gate-a07`: SEC-01..07 PASS (13 rows); SEC-08 FAIL; superuser audit 0 violations | **FAIL** (exit 1) | **NOT VERIFIED**. Blocking (SR-01) |

Other S01 rows of note: Q-9 adjacent pairs and N1–N4 PASS; N5 BLOCKED (no edge); the 429 rows BLOCKED (QA Q11 / BE-Q1); number rule 41 PASS; FI-001/002/003/010 PASS (run 14); A-13 audit 0 violations (runs 9 and 18); A-04 scanner: tree PASS, history FAIL (SR-04).

---

## 5. What was not reproduced (BLOCKED, with alternative)

| Item | Reason | Alternative used |
|---|---|---|
| Upstream verification of the pinned action SHAs | Reviewer did not contact GitHub | `check_pins.py` (format) and `actionlint`; SHAs accepted from the platform note `.github/workflows/ci.yml:4-5` |
| ADR-Q6 transitive boot case (e2e) | Probe roles need owner acknowledgement (Q13) | Integration layer: throwaway-container `test_transitive_member_of_*_refused` PASS |
| N5 / lying-CL at the edge | No edge proxy in S01 | App-level streaming 413 verified (chunked, TE+CL, declared CL) |
| Q-9 429 rows | No limiter in S01; the BE-Q1 hook is not yet used by QA | — (BLOCKED, never PASS) |

---

## 6. Decision

**APPROVE WITH CONDITIONS.**

The implementation (Q-9 order, the D-09 write path, the number rule, `assert_profile_safety`, the inert fault hook, synthetic-key handling, migration 0002, grants and RLS, logging, CI hygiene) was reproduced and reviewed with no commit-blocking defect. The commit may proceed **only after**:

1. **C1 (SR-01):** fix `API_BACKENDS_SQL` in `tests/security/test_rls.py` (no `backend_type` predicate; no extra inspector privilege), then re-run `make gate-a07` without any faulty instance: **exit 0, 14 passed, 0 skipped, 0 errors, audit 0 violations**.
2. **C2 (SR-02):** update the `A07_RLS_DESIGN.md` Status with the C1 output (or mark it not yet passed).
3. **C3 (SR-03):** strip `REVENUEOS_REQUIRE_IMPLEMENTATION` in `_clean_env`, and re-run `tests/security/test_superuser_guard.py` in gate mode: all pass.
4. The reviewer re-checks the C1/C3 test diffs (a test changed to pass needs reviewer approval, TEST_PLAN §10.3). Those diffs are expected to be one or two lines each.

Before the S01 gate (not before commit): SR-04 (owner ruling on history findings, so CI `secret-scan` can go green), SR-05, SR-06, SR-10. Then re-run the full e2e suite on the committed SHA (runs 9, 13, 14 above), with the outcomes recorded in `docs/evidence/S01_GATE.md`: A-01 and A-07 must then show PASS; N5, the 429 rows and the transitive boot case are recorded as BLOCKED with their owners.

---

## 7. Condition re-check (2026-12-12, 10:07–10:12Z)

Scope: condition 4 of §6. I reviewed the QA fixes for SR-01, SR-03 and SR-07, then re-ran the gate and the suites myself. I did not rely on the orchestrator's run. HEAD is now `1172b6e` (the third owner ruling set; it changes only `docs/decisions/S01-ratified.md`). The uncommitted tree is otherwise the reviewed tree plus the files below. Files changed since §1–§6 (checked by mtime): `tests/security/test_rls.py`, `tests/security/test_superuser_guard.py`, `tests/conftest.py`, `tests/ci/test_ci_checks.py`, `docs/architecture/A07_RLS_DESIGN.md`, `docs/evidence/S01_TEST_PLAN.md`. No implementation file changed.

### 7.1 Diff review

| Finding | Change | Verdict |
|---|---|---|
| SR-01 | `test_rls.py`: `API_BACKENDS_SQL` now counts `application_name = %s AND usename = %s AND datname = current_database()` with bound parameters. No `backend_type` predicate and no new inspector privilege. The setup fixture opens a probe app-role session named `revenueos-api` through `checked_connect` (identity-checked, never superuser). It fails SETUP unless the inspector's count rises by exactly 1 and drops back after close. The row now also asserts `max(seen_backends) >= 1` (non-vacuity) and `== 1`. | **Closed.** The guard is no longer vacuous. Proven by mutation below. Info only: a second instance connecting under a *different* role would not be counted. Every role other than the app role is refused by the API's boot checks or is outside S01. |
| SR-02 | `A07_RLS_DESIGN.md:10` records the superseded 14/14, the 13/1 failure, and the orchestrator's 10:06Z run. It says this is not an S01 pass until the committed SHA is re-run. | **Closed.** My own run (below) matches its numbers. |
| SR-03 | `_clean_env` now drops `REVENUEOS_REQUIRE_IMPLEMENTATION`, `REVENUEOS_FORBIDDEN_DB_USERS`, every `*DATABASE_URL` and every `PYTEST_*`. | **Closed.** Stripping gate mode in the *child* does not weaken the negative cases: exit 3 fires at session start before any gate-mode logic, and they still pass. |
| SR-07 | `conftest.py`: a `pytest_runtest_makereport` hookwrapper turns any `wasxfail` outcome (imperative `pytest.xfail()` or late marker; xfailed or xpassed; any phase) into a failure with a fixed reason. The collection-time marker ban stays. `test_ci_checks.py::test_sr07_imperative_xfail_is_a_failure` runs both cases in a child pytest. | **Closed.** No deprecation warning in any run. |

### 7.2 Reviewer re-runs (real summary lines; logs in my session scratchpad)

| # | Command | Exit | Summary |
|---|---|---|---|
| R1 | `make gate-a07` (fresh tmpfs gate cluster, steps 0–12, no faulty instance) | 0 | `14 passed in 5.23s` (incl. `PASSED …::test_pool_interleaving_e2e`); `superuser-use-audit: 1410 log line(s) parsed, 320 connection(s) received, 21 revenueos_app TCP session(s), 0 violation(s)`; `RESULT: PASS`. `make gate-down` exit 0 |
| R2 | **Mutation check of the SR-01 guard.** Local `revenueos_test` (migrate, seed, `make inspector` via ADR-Q2; exit 0). Two API instances (8000, 8001), each pool size 1 and each having served one authenticated request. Then SEC-08 alone in gate mode | 1 (expected) | `S01-SEC-08 SETUP ERROR: 2 revenueos-api backends on this database BEFORE the test …`; `1 error`. The second instance is now detected. Before the fix the count was always 0. |
| R3 | Same, after stopping the second instance | 0 | `PASSED tests/security/test_rls.py::test_pool_interleaving_e2e`; `1 passed, 13 deselected in 4.24s` |
| R4 | `tests/security/test_superuser_guard.py tests/ci/test_ci_checks.py`, **gate mode** (`REVENUEOS_REQUIRE_IMPLEMENTATION=1`, all three DSNs set) | 0 | `25 passed in 3.67s`. All 13 guard rows pass, including `test_control_non_superuser_dsn_does_not_exit_3` (failed before the fix) and `test_sr07_imperative_xfail_is_a_failure` |
| R5 | Full QA suite, gate mode, against the live single API (same setup as §2 run 13) | 1 | `1 failed, 459 passed, 4 skipped, 3 errors in 50.55s`. Before the fixes it was 3 failed / 456 passed. The 3 new passes are SEC-08, the SEC-18 control and the SR-07 self-test. Remaining: FAILED `test_q6_transitive_member_of_bypassrls_refused` (probe roles not provisioned; now approved as PROBE-01, see 7.3). ERROR N5 ×3 (no edge, SR-11). SKIPPED 4 × 429 rows (BLOCKED) |
| R6 | `make lint` (ruff over the whole repo, tests included) | 0 | `All checks passed!` |
| R7 | QA suite, dev mode (`tests/.venv/bin/pytest tests -q`) | 0 | `214 passed, 257 skipped in 3.59s` |

Every API process I started is stopped. The gate stack is down. Only the pre-existing `revenueos-local-postgres-1` is running.

### 7.3 Effect of the third owner ruling set (`S01-ratified.md` §8.4, commit `1172b6e`)

That set landed during this re-check. It supersedes some §3 rulings and §1 fixes. None of it reopens a commit-blocking security issue in this tree. It does add items before the S01 gate:

| §8.4 ruling | Effect on this review | Before commit? |
|---|---|---|
| ADR-Q7 owner override: `method_not_allowed` (405) in the current contract bump | Supersedes my interim ruling (§3: `not_found`). The tree still returns `not_found` (verified §1.1). There is no security impact (fixed message, no leak), but the contract and the record now disagree. | Not a security blocker. If this commit is meant to be the final v0.3.0 contract bump, the orchestrator must add the code first or record that a follow-up commit completes the bump. |
| SR-05: FI-001 expects exactly **503 `dependency_unavailable`** | Supersedes my SR-05 fix text ("exactly 500 `internal_error`"). The current implementation returns **500 `internal_error`** for `InjectedFault` (observed). So the fault-injection mapping, or the fault point, must change, together with FI-001. | No. Required before the S01 gate. |
| SR-06: BLOCKED must fail in gate mode | SR-06 is raised to required. The 4 BLOCKED 429 rows (skipped today), N5, and the SEC-35/SEC-53 partial-BLOCKED paths must fail in gate mode, unless they are converted (BE-Q1 hook) or the record says otherwise. | No. Required before the S01 gate. |
| SR-08: refuse synthetic or missing issuer/audience/kid outside local/test; required for S01 exit | SR-08 is raised from Low/no to **required for S01 exit**. | No. Required before the S01 gate. |
| PROBE-01 approved (`probe_` prefix, `revenueos_test` only, teardown, ADR-Q2 step, CI fails on `probe_` in a production migration) | Resolves SR-13. QA must align `create_probe_roles.sh` and its teardown with these constraints and add the CI check. Then the transitive boot row must pass. | No. Required before the S01 gate. |
| ADR 1: baseline of exactly the 12 history findings by fingerprint; owner rotates `infra/local/.env` | Gives SR-04 its path forward. `make scan-secrets` stays FAIL until the fingerprint baseline lands. I must review the baseline (exactly 12; no rule or path wildcards). | No (as in §1) |
| False Content-Length: deferral to the edge accepted only if the app's 64 KiB limit counts bytes actually read | **Met.** `http_checks.py:85-97` `read_body_capped` sums the lengths of the chunks actually received. Reproduced: chunked 73,728 B with no CL gives 413. The declared-CL check is an extra fast path, not the only limit. | — |
| SR-10: regenerate the security test list | It is mine (D-07). In this task I may edit only this file, so it is **pending** and needs a separate assignment. | No |
| Q-11/Q-12/Q-13, BE-Q3 (no `ci` profile) | Decided by the owner. No change to the reviewed code is needed for commit. The current `unknown_profile` refusal of `ci` matches BE-Q3. | No |

### 7.4 Decision for commit

**APPROVE FOR COMMIT** of the current uncommitted tree on branch `claude/loving-feynman-dqvv4d`, not to `main`. Conditions C1–C4 of §6 are met:

- C1: `make gate-a07` exit 0, 14 passed, 0 skipped, 0 errors, audit 0 violations (R1). The guard is shown to be non-vacuous (R2/R3).
- C2: A07 status is accurate.
- C3: the guard passes in gate mode (R4).
- C4: test diffs reviewed (7.1).
- Bonus: SR-07 closed.

This is approval to commit, not an S01 pass. Before the S01 gate, on the committed SHA:

1. Re-run R1, R5 and the failure-injection run (§2 run 14).
2. Close the §8.4 items in 7.3: `method_not_allowed`, FI-001 503 mapping, SR-06 gate-mode failures, SR-08 refusal, PROBE-01 provisioning, history baseline.
3. Regenerate the security test list (SR-10).
4. Record everything in `docs/evidence/S01_GATE.md` with human sign-off.

At this point A-07 has e2e evidence on the uncommitted tree (R1), and so does A-01's last missing row, SEC-08 (R1/R3). Both still need the re-run on the committed SHA.

---

## 8. Follow-up round review (step 4, 2026-12-12, 10:55–11:10Z)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer. I did not implement any reviewed file (D-07, A-14). In this round I wrote no implementation or test code. |
| Scope | Every uncommitted change on `claude/loving-feynman-dqvv4d` over HEAD `b4fcd36` (`git status`: 89 entries; `git diff b4fcd36`: 62 tracked files, +3293/−771; plus untracked `.gitleaks-baseline.json`, `.github/scripts/gitleaks_baseline.py`, `infra/local/rotate*`, `tests/ci/check_{probe_roles,tenant_context}.py`, `tests/revenueos_forced.py`, 11 new `tests/security/test_*.py`, `tests/security/unit/`, `tests/failure_injection/test_db_outage.py`, new fixtures, `apps/api/tests/test_{store_fault,token_config_guard}.py`, `packages/contracts/tests/test_spend_caps.py`, `docs/contracts/examples/error.method_not_allowed.json`). |
| Binding sources | `S01-ratified.md` (§1.1, §5.1, §8, §8.2, §8.4), `AGENTS.md`, §1–§7 of this file, `docs/security/S01_SECURITY_TEST_LIST.md` v2. |
| Method | I ran every command in §8.3 myself. Summary lines are copied from real output, and logs are in my session scratchpad (not committed). I did not stop `revenueos-local-postgres-1`. The superuser was used only through the ADR-Q2 operator scripts (`make inspector`, `create_probe_roles.sh --run`, inside `make gate-a07`), plus read-only `psql` catalog queries over the container socket (`pg_database.datacl`, `pg_roles` names). Every process I started has been stopped. |
| Numbering | SR-13 and SR-14 already exist in §1, so this round's findings start at **SR-15**. This avoids two findings sharing an ID. |
| Decision | **APPROVE FOR COMMIT** (branch only, never `main`). No finding blocks the commit. Items that must close before the S01 gate are in §8.6. |

### 8.1 Findings (this round)

Severity scale as in §1.

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-15 | Low | `tests/conftest.py:198` (`pytest_runtest_makereport`); no `pytest_collectreport` hook | **SR-06 has two gaps.** (a) A skip raised during **collection** (`pytest.skip(..., allow_module_level=True)`, or an unguarded `pytest.importorskip`) produces a collect report, which the runtest hooks never see. I reproduced it: in a child pytest in gate mode with the repo conftest, `test_mod.py` (module-level `BLOCKED` skip) plus one passing test gave `1 passed, 1 skipped`, **exit 0**. (b) The "passed but printed BLOCKED" rule only works when output is captured. With `-s` the same test gives `1 passed`, exit 0. Today neither gap is hit: both `importorskip` uses (`test_contracts_s01.py:29`, `unit/test_token_clock.py:19`) are gate-guarded, my gate run (§8.3 R13) shows 0 skipped, and §7.1 does not use `-s`. | (a) In gate mode, turn a skipped collect report into a failure, or fail the session in `pytest_sessionfinish` when `skipped > 0`. (b) In gate mode, treat `--capture=no`/`-s` as a usage error (exit 4). Add both cases to `SR06_CASES`. | QA | no (before S01 gate) |
| SR-16 | Low | `packages/contracts/src/revenueos_contracts/lifecycle.py:166-176` | `paused_budget_auto_cancel_due` subtracts the two aware datetimes directly. When both share one non-UTC `tzinfo`, Python subtracts **wall-clock** time, so the "UTC instants" in the docstring are not what is measured. Reproduced with America/New_York across the 2026-11-01 DST change: the true elapsed time is 7 d 0 h 30 m, yet the function returns `False` with that zone and `True` after converting to UTC. No S01 impact: Asia/Kolkata has no DST, instants are stored in UTC, and enforcement starts in S04. | Convert both values with `.astimezone(UTC)` before subtracting, and add a DST test. | Domain | no (before S04) |
| SR-17 | Low (ADR question) | `lifecycle.py:178-214` | `can_exit_paused_budget` lets a **human resume** a goal even when its 7-day auto-cancel is already due. Reproduced: 30 days in `paused_budget`, human resume returns `True`. Q-12 says "auto-cancel after 7 days" but does not say whether a resume is still allowed between the due time and the cancel job. Restrictive default: once auto-cancel is due, allow cancel only. | Apply the restrictive default (`dst is prev and not due`), or record it as ADR question Q-12a for the owner. | Domain → owner | no (before S04) |
| SR-18 | Info | `apps/api/src/revenueos_api/profile_safety.py:128,143-154` | SR-08 normalisation only strips whitespace and case-folds. A compatibility-form variant of a synthetic identifier (fullwidth `ｒ` + `evenueos-synthetic-issuer`) **boots** in `staging` (§8.3 R17). A zero-width variant is refused by the config parser (exit 2). This is not exploitable: check 4 (D-11 key fingerprint) still holds, and the identifiers are not secrets. | Optional: apply NFKC before comparing, or accept only printable-ASCII identifiers outside local/test. | Backend | no |
| SR-19 | Low | `docs/security/S01_SECURITY_TEST_LIST.md:6,10,356,382,495` | The regenerated list (reviewer-owned, D-07) has three accuracy gaps. (a) The Status column is a snapshot taken at `b4fcd36`. Rows that now exist and ran in R13 (20(e), 22, 33, 43–51, 56–67, 71, 72, 77, 78, 81, 82, 83, 85, 87, 88, P18–P21) are still TO IMPLEMENT, and the binding-sources line still names contract v0.3.0. (b) SEC-73 is marked IMPLEMENTED, but `secret_scan.sh` self-test (a) covers only (i)–(iii). Cases (iv) (a `-not-a-secret` value is reported) and (v) (another key at the synthetic path fails) have no self-test. (iv) is shown in practice by the 12 history findings, and (v) only by step 2's logic. (c) SEC-81 lists cases (1)–(10). The cross-field and fingerprint variants are tested only by `apps/api/tests/test_token_config_guard.py`, an implementer test that does not count (D-07). I covered them black-box this round (R17). The good news: all 86 rows cite a ratified decision, and every DSN/secret literal is an `example-*` placeholder. | Reviewer: update statuses after commit and add the cross-field/fingerprint cases to SEC-81. Platform: add the (iv)/(v) self-tests, or the list marks them TO IMPLEMENT. QA: add the SEC-81 cross-field/fingerprint rows. | Security reviewer; Platform; QA | no (before S01 gate) |
| SR-20 | Info | `packages/contracts/src/revenueos_contracts/errors.py:9,101,114`; `docs/contracts/README.md:266,269`; `docs/architecture/ADR_QUESTIONS.md:19,22` | **ADR question IDs collide.** The contracts register's Q-11a and Q-14 (routing placement) share numbers with `ADR_QUESTIONS.md` Q-11 (relay role) and Q-14 (`outbound_enabled` 422 vs 403). The owner's Q-11..13 rulings already use the contracts register. "ADR question Q-14" is therefore ambiguous. | Refer to these as "contracts Q-14" / "contracts Q-11a", or allocate IDs from one register. | Domain / orchestrator | no |
| SR-21 | Info | `docs/evidence/S01_TEST_PLAN.md` §6.5 (SEC-33 row); `tests/security/test_forced_429.py:57-59` | (a) The test plan says SEC-33 uses a "QA-side reference verifier; no implementation import". In fact `unit/test_token_clock.py` calls the real `revenueos_api.tokens.verify_synthetic_token` (the H-SEC-7 entry point, which is correct under my QA Q14 ruling). The text is wrong, not the test. (b) `test_forced_label_is_recorded` only asserts that a constant string has a prefix. It is a tautology and proves nothing. The behavioural forced rows are real (R13: 15 `forced` passes). | Correct the text. Drop the tautology or give it a real target (for example, the gate-record writer). | QA | no |
| SR-22 | Info | `infra/local/rotate_local_passwords.py` (no test); `Makefile:119-128` | (a) The rotation tool has no committed automated test. The only evidence is operator runs (Platform's and mine, R20/R21). (b) `make inspector` appends to `operator-windows-<stack>.txt` and never truncates it, whereas `gate-a07.sh` truncates per run. Stale windows lie in the past and cannot cover post-init lines, so this is harmless today. | (a) Add an opt-in disposable-project test, as in R20. (b) Truncate the file on `make up`. | Platform | no |
| SR-23 | Info | `.github/scripts/gitleaks_baseline.py:120-132` | The history filter only *prints* "N baseline entries not seen". A shallow or partial clone would scan fewer commits and still pass, so the history check could pass vacuously. CI uses `fetch-depth: 0`, and my run saw `22 commits scanned` with all 12 fingerprints present. | Warn loudly when entries are not seen, or pin a minimum `commits scanned`. Do not hard-fail: the WIP ref `7ac2c2f` may be absent in CI. | Platform | no |

**Counts:** Low 4 (SR-15, 16, 17, 19), Info 5 (SR-18, 20, 21, 22, 23). **Nothing blocks the commit.**

**Owner action, not a finding:** the real `infra/local/.env` still holds **all four** passwords in the public `-not-a-secret` placeholder form (checked by form and count only; no value was printed). The ADR 1 rotation by the owner is still pending. The tool works (R20). Agents must not run it on the real file.

### 8.2 Verification of the round's claims

| Claim | Verified how | Result |
|---|---|---|
| **Contracts 0.3.1**: `method_not_allowed` 405 + `Allow`; `ERROR_CHECK_ORDER` = route 404 → method 405 → 413 → … | Read `errors.py`. The API unit test pins `[404,405,413,415,401,403,429,422,409,422]`. `ApiError` refuses a 405 with no `Allow`. Probes (R16). | **Met.** Every status now comes from `http_status_for` (the ADR-Q7 interim exception is gone). |
| Q-11 / Q-11a | R18: `reservation_allowed(0, 0)` → `ValueError`; `(1, 0)` → `False`; `True` as an estimate → `TypeError`; no clamping path exists. | **Met.** |
| Q-12 | R18: agent cancel `False`; system resume `False`; system cancel at 6 d 23:59:59 `False`; resume to the other phase `False`; naive datetimes → `ValueError`. | **Met**, with SR-16 and SR-17. |
| Q-13 | R18: 23:59:59.5 IST → `Retry-After` 1 (rounded up). Month reset on the 1st at IST midnight. `localtime`, padded names, traversal-shaped names and a non-UTC `now` all → `ValueError`. | **Met.** |
| **SR-08** `token_config` | 86 QA SR-08 boot rows pass (R13). My R17 probes: `aud=' REVENUEOS-API '`, `iss=<synthetic kid>` (cross-field), `kid=sha256:<fingerprint>`, `pilot` with kid unset, unset profile with everything unset → all `profile_safety_refused:token_config`, exit 3. `example-*` ×3 in staging boots. Mis-cased `Production` → `unknown_profile`. | **Met** (integration layer, as §5.1 requires for A-02). SR-18 noted. |
| **SR-09** one guard | `bootstrap.build_runtime` calls only `assert_profile_safety(env, verification_key=key, engine=<factory>, db_wait_s=…)`. The factory runs only after checks 1–5 and pre-connect 6. `len(built) != 1` fails closed. `cli` runs checks 1–3 early using the same functions. The boot matrix passes in R13. | **Met.** |
| **SR-05** FI-001 503 | `InjectedFault` subclasses `DependencyUnavailable` and is raised inside `tenant_transaction`, so it rolls back and the API maps it to 503 + `Retry-After`. R14: FI-001/002/003 PASS. The faulty log shows 3 × `status 503`, `error_code dependency_unavailable`, `reason injected_db_fault`. FI-002 proves the key is not reserved (healthy retry → 202, replay → same goal). | **Met.** |
| 405 before any body read | Unit test `test_405_reads_no_body_byte` (`receive` never called). R16 raw socket: `PUT /v1/goals` with `Content-Length: 10000000` and **no body sent** → `405`, `allow: POST` in 1 ms; chunked `POST /v1/goals/{id}` with no chunk → `405`, `allow: GET`; `DELETE /v1/nope` → 404, no `Allow`. **No desync:** when the body holds a complete `GET /health/live` request (CL or chunked framing), only one response (405) comes back; the body is never parsed as a request and the connection is closed. | **Met.** |
| **BE-Q1** forced 429 | P19/P20 (forced points refused in production, staging and local) and P21 (unknown point) PASS. Forced instances are separate processes on their own ports and are torn down with a wait on the backend count. The main API log has **0** 429s. SEC-08 passes in the same run. Rows and docstrings carry the "forced by test hook (BE-Q1)" label. | **Met.** |
| App 64 KiB cap counts bytes read | `http_checks.py` unchanged since §7.3. SEC-79 `test_limit_counts_bytes_read` PASS (chunked exactly 65,536 → 202; 65,537 in 1-byte chunks → 413). | **Met.** The condition for the owner's false-Content-Length deferral holds. |
| `.gitleaks-baseline.json` + filter + pins | Exactly 12 entries. I classified each from `git show <commit>:<file>` at its line, without printing values: 11 hold a `-not-a-secret` placeholder and 1 holds `not-a-password` in a port-1 negative-test DSN. Count and set SHA-256 (`034b6fe8…8535`) are pinned in `secret_scan.sh` and `.gitleaks.toml`. The `.gitleaks.toml` diff changes comments only, so both allowlists are unchanged. The tree scan (`gitleaks dir`) never sees the baseline. Self-test (b) shows a new commit on the same file, line and rule fails. | **Met.** SR-23 noted. |
| Rotation tool | R20 on a disposable tmpfs project `revenueos-rotatetest-sr` (port 55499), with a 5 ms `/proc/*/cmdline` sampler capturing 67 distinct argv, including the `docker compose … exec -T -e ROT_SU_ROLE …`, in-container `psql` and `git grep -f <patternfile>` lines. **No** old or new password value and **no** `SCRAM-SHA-256$` string appeared in any argv, in the tool's output, or in the container's PostgreSQL log. Run 1 (`--all`): 4/4 rotated, owner/app accept the new value and refuse the old one, superuser verifier stored, `PASS`. Run 2: all "fresh, kept", `PASS` (idempotent). The env file stays mode 600 with no pending file left. R21: seven refusal cases → exit 2. The real `infra/local/.env` SHA-256 prefix and mtime equal Platform's pre-run record. | **Met.** SR-22 noted. |
| **SR-12** | See §8.4. | **Met.** |
| `uv.lock` | `git diff b4fcd36 -- uv.lock` is one line: `revenueos-contracts` 0.3.0 → 0.3.1. `uv lock --check` exit 0. | **Met.** |
| QA tests assert what the rows claim | I read FI-001/002, the forced rows 4a/4b/5a/5b and SEC-88, R-a…R-d, SEC-79, SEC-35/53 (now `require_env`), SEC-58 (`report_blocked`), the PROBE-01 boot case, and `assert_one_error` (checks `Retry-After` and `Allow` presence and absence). An AST scan of every new or modified test found no test without an assertion or helper assertion, no swallowed exception, and no early return before an assertion. Every assertion line removed from the diff was replaced by an equal or stronger one, mostly 0.3.1 renumbering. | **Met**, except SR-15 and SR-21. |

### 8.3 Reviewer runs (real summary lines)

| # | Command | Exit | Summary |
|---|---|---|---|
| R1 | `make lint` | 0 | `ruff 0.17.7` / `All checks passed!` |
| R2 | `make typecheck` | 0 | `mypy 2.4.1` / `Success: no issues found in 45 source files` |
| R3 | `uv lock --check` | 0 | `Resolved 66 packages in 1ms` |
| R4 | `make test` (local stack; the persistence suite resets `revenueos_test`, as expected) | 0 | contracts `1110 passed in 1.26s`; persistence `150 passed in 20.85s`; apps/api `494 passed, 1 warning in 2.68s`; QA dev mode `291 passed, 487 skipped in 6.82s`; `make test: all suites passed` |
| R5 | `packages/contracts/.venv/bin/pytest -q packages/contracts`; `apps/api/.venv/bin/python -m pytest apps/api/tests -q` | 0 / 0 | `1110 passed in 1.21s`; `494 passed, 1 warning in 2.75s` |
| R6 | `make scan-secrets` | 0 | tree: `294 tracked + untracked-not-ignored file(s), docs/** included`, clean; history: `history baseline: 12 entries, fingerprint-set sha256 034b6fe8…8535`, `22 commits scanned`, `leaks found: 12`, `12 baselined (by fingerprint), 0 new; 0 baseline entries not seen`; both self-tests `ok`; `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)` |
| R7 | `make scan-deps` | 0 | `No known vulnerabilities found` (×2); `dependency-audit self-test: ok (12 jinja2 advisory line(s) reported)` |
| R8 | `make scan-pins` | 0 | `pin-check self-test: ok (expected 8 findings, got 8)`; `pin-check: 7 file(s) scanned, 0 finding(s)`; `superuser-use-audit self-test: 13/13 ok` |
| R9 | `make gate-a07`, then `make gate-down` | 0 / 0 | `14 passed in 5.85s`; `superuser-use-audit: 1409 log line(s) parsed, 320 connection(s) received, 21 revenueos_app TCP session(s), 0 violation(s)`; `operator sessions ([local] superuser, ADR-Q2): 7 (init 4, inspector 3); init marker seen`; `RESULT: PASS`. Gate container and network removed |
| R10 | SR-12 mutation on the R9 log: `--operator-windows` an empty file / a window shifted to 10:00Z / `--operator-app-names other` | 1 | `9 violation(s)` (the inspector's `[local]` lines `outside container init and every documented operator-step window`); app-name mutation exit 1 |
| R11 | `make migrate DB=test && make seed DB=test && make inspector` | 0 | inspector `read-only, BYPASSRLS, no superuser`; window appended to `build/test/operator-windows-local.txt` |
| R12 | Main API: `run-with-env.sh --db test --profile test --dsns app env … REVENUEOS_API_PORT=8000 REVENUEOS_DB_POOL_SIZE=1 .venv/bin/revenueos-api` | — | `startup checks passed`, `profile test`, `pool_size 1`, `fault_inject null` |
| R13 | **Full QA suite, gate mode**: `run-with-env.sh --db test --profile test --dsns app,inspector,migration -- tests/fixtures/create_probe_roles.sh --run -- <scratch wrapper per TEST_PLAN §7.1: seed env, fresh dev tokens, SEED/RUN cmds, BOOT_PASSTHROUGH, FAULT_MODULE, API_URL, POOL_SIZE=1, API_LOG_FILE, API_PID, REQUIRE_IMPLEMENTATION=1> pytest tests --ignore=tests/failure_injection -rA -q` | 1 | **`3 failed, 770 passed in 120.16s (0:02:00)`**, then `probe-role teardown: probe_roles_remaining=0`. 0 skipped. The 3 failures are only `test_n5_edge_413_is_error_v1[content-length / chunked / chunked-lying-content-length]`, each `BLOCKED: no edge in S01 (SRQ-1 pending owner ruling)`. Pass counts include `test_pool_interleaving_e2e`, `test_q6_transitive_member_of_bypassrls_refused`, 86 × `test_sr08_*`, 15 forced rows, R-a…R-d (6), `test_limit_counts_bytes_read`, 25 probe-role rows, 5 × `test_sr06_blocked_fails_in_gate_mode`, 3 × SEC-83, SEC-85, 14 × `test_rls.py`. **Equals QA's R21.** |
| R14 | Faulty instance on 8001 (`REVENUEOS_FAULT_INJECT=after_goal_insert`, test profile), then separately `… REVENUEOS_FAULTY_API_URL=http://127.0.0.1:8001 <wrapper> pytest tests/failure_injection -rA -q` | 1 | **`2 failed, 3 passed in 0.55s`**. FI-001/002/003 PASS. FAILED (SR-06, variables deliberately unset): `test_postgres_stopped_gives_503_without_leak` (`unset REVENUEOS_PG_START_CMD, REVENUEOS_PG_STOP_CMD`) and FI-010 (`unset REVENUEOS_RESTART_CMD`). **Equals QA's R22.** |
| R15 | Main API log hygiene (1340 lines) | — | Every line is JSON. 0 matches for `eyJ`, `postgresql://`, `Bearer`, `password`, `not-a-secret`, `"intent"`, `Traceback`, `SELECT `, `INSERT `, `PRIVATE KEY`. Keys within the allowlist. No 429 on the normal API |
| R16 | Raw-socket routing probes (§8.2) | — | 405 / 404 as listed; no desync |
| R17 | Boot probes (fresh Ed25519 key, `REVENUEOS_ENV` per case, port 8099) | — | staging `example-*` ×3 → BOOTED; staging `aud=revenueos-api-prod` → BOOTED; `' REVENUEOS-API '`, cross-field kid-as-iss, `sha256:<fingerprint>` as kid, pilot kid unset, unset profile → `token_config` exit 3; fullwidth issuer → BOOTED (SR-18); zero-width issuer → `startup_refused:config:REVENUEOS_TOKEN_ISSUER` exit 2; `Production` → `unknown_profile` exit 3; test + synthetic defaults → BOOTED |
| R18 | Contract probes (Q-11/12/13) | — | as in §8.2; SR-16, SR-17 |
| R19 | SR-06 probes (child pytest, repo conftest, gate env with `example-*` DSNs at port 1) | — | module-level skip + 1 pass → `1 passed, 1 skipped`, exit 0; print-BLOCKED → `1 failed` (captured) but `1 passed` with `-s` (SR-15) |
| R20 | `infra/local/rotate-local-passwords.sh --all --disposable revenueos-rotatetest-sr --env-file <600 copy, port 55499>`, then without `--all`; argv sampler; then `compose down` (tmpfs) and `shred` of the copies | 0 / 0 | run 1 `PASS` (4 rotated; old refused, new ok); run 2 `PASS` (idempotent); 0 values or verifiers in argv, output or server log |
| R21 | Rotation refusals: `CI=1`, `GITHUB_ACTIONS=true`, `--disposable revenueos-gate`, `--disposable revenueos-local`, `--env-file` without `--disposable`, `--disposable` + real `infra/local/.env`, nonexistent project | 2 (each) | each `refused: …` before any target change; real `.env` mtime unchanged |

**BLOCKED (never PASS), with alternatives:**

| Item | Reason | Alternative |
|---|---|---|
| FI-010 restart persistence; SEC-61(b) / SEC-71 outage | They stop PostgreSQL, and the only persistent stack is the shared `revenueos-local-postgres-1`, which I was told not to stop. The gate stack is tmpfs, so a stop wipes it and it cannot host FI-010. | A disposable **named-volume** project on its own port (like R20, without the gate override), or the TEST_PLAN §7.2 manual procedure. In gate mode both rows correctly **FAIL** (R14). |
| N5 (row 80) | No edge in S01 (SRQ-1) | App-level streaming 413 is verified (SEC-79, row 1b). |
| Upstream verification of the pinned action SHAs | Not re-verified against GitHub (no network use) | `check_pins.py` format check (R8), as in §5 |

### 8.4 Condition re-check

| Item | Status | Evidence |
|---|---|---|
| **SR-05** | **CLOSED** | FI-001/002 assert exactly 503 `dependency_unavailable` + `Retry-After`, `details: null`, no fault words, nothing committed, key not reserved (R14 PASS). They use `requires_env`, so an unset faulty URL **fails** in gate mode. |
| **SR-06** | **CLOSED** for the cases ruled in §8.4. SR-15 residual. | `blocked` and `requires_env` failures happen before fixtures (self-test `a_marker` proves no fixture runs). Any runtest skip → failure. Print-BLOCKED → failure. SEC-35/53 now `require_env`; SEC-58 uses `report_blocked`. N5 fails in gate mode (R13). Gate run shows 0 skipped. Residual: collection-time skips and `-s` (SR-15). |
| **SR-08** | **CLOSED** (required for S01 exit; integration layer) | `profile_safety` check 5 `token_config`. No synthetic default outside local/test (`config.token_identity`). Defence in depth in `TokenVerifierConfig`. R13 (86 rows) and R17. BE-Q5 ruled in §8.5. |
| **SR-09** | **CLOSED** | One sequence, `assert_profile_safety()`, called once by `build_runtime` (§8.2). |
| **SR-10** | **PARTIAL** → SR-19 | The list was regenerated as v2. All 86 rows cite ratified decisions and use only `example-*` placeholders. Statuses are stale, and the SEC-73 (iv)/(v) and SEC-81 coverage claims need correcting. |
| **SR-12** | **CLOSED** | Every `[local]` superuser session must fall before the init marker or inside a container-clock window recorded by the operator step, with `application_name=psql`. Non-UTC timestamps and a missing marker are violations. Self-test 13/13 (R8). Gate 0 violations, 7 operator sessions labelled (R9). Mutations fail (R10). |
| **ADR 1** (history secrets) | **CLOSED** (repository part); owner rotation **pending** | Baseline of exactly 12, by fingerprint, all 12 confirmed placeholders. New findings fail (self-test b). Tree scan not affected. No allowlist widened (R6). Rotation tool verified (R20/R21). The real `.env` still holds the four public placeholders (owner action). |
| **PROBE-01** | **CLOSED** | `probe_mid` / `probe_member` (`^probe_`). `CONNECT` on `revenueos_test` only, and PUBLIC already revoked on `revenueos`/`postgres` by `db/init` (checked `pg_database.datacl`). Created and dropped by the ADR-Q2-style operator script over the socket. The `--run` EXIT trap always drops them and verifies `probe_roles_remaining=0` (R13). `pg_roles` has no `probe_%` afterwards. SEC-83 CI scan with self-test fixtures, including split tokens, runs in the CI static job. The transitive boot case passes e2e (R13). Info: `probe_member` uses the inspector's password and can `SET ROLE` to the inspector (PG16 default), so it gains nothing beyond the inspector. |

### 8.5 Rulings

| Question | Ruling |
|---|---|
| **BE-Q5** (a) `example-*` token identifiers accepted outside local/test | **Accepted.** `iss`/`aud`/`kid` are not secrets, and refusing a placeholder-looking value adds no protection: authentication outside local/test rests on D-11 (a non-synthetic key is required; check 4). SR-08 names only missing or synthetic values. Conditions: no default may ever exist outside local/test (verified), and QA positive controls keep generating values at runtime. |
| **BE-Q5** (b) synthetic audience refused only as an exact (normalised) value | **Accepted.** `revenueos-api` is a generic word. Refusing it as a substring would refuse legitimate audiences such as `revenueos-api-prod` (R17: boots) for no security gain. The exact check is case-, whitespace- and cross-field-normalised (R17). NFKC is optional (SR-18). |
| **Q-14** (contracts register): routing before 413/415/401 | **No security objection; the owner decides.** The restrictive default is implemented: no body byte is read, no authentication runs, and tenant state is untouched (R16). The route set is public in the contract. The 404 body is identical for every unknown path. |
| **Q-11a** (zero estimate refused) | **Accepted** (fails closed). |
| **QA O1** (tab in a token identifier → `startup_refused:config:<VAR>`, exit 2, not `token_config`) | **Accepted.** It fails closed, port never bound, and no value is echoed. |
| **Q-12a** (resume after the auto-cancel is due) | Raised as SR-17 for Domain/owner. Restrictive default: cancel only. |

### 8.6 Decision

**APPROVE FOR COMMIT** of the current uncommitted tree on `claude/loving-feynman-dqvv4d` (not `main`). Nothing in this round blocks the commit. The implementation (contracts 0.3.1, the 405 path, the SR-08 guard, the single SR-09 guard, the SR-05 503 mapping, the forced-429 hook, the 64 KiB byte count, the history baseline, the rotation tool, the SR-12 audit) was reproduced and reviewed. Every QA claim (R21/R22) was reproduced exactly (R13/R14).

This is approval to commit, not an S01 pass. **Before the S01 gate**, on the committed SHA:

1. Re-run R9, R13 and R14 and record them in `docs/evidence/S01_GATE.md` with human sign-off.
2. Run FI-010 and SEC-61(b) on a dedicated named-volume stack (§8.3 BLOCKED). Until then they fail the gate run (SR-06), as they should.
3. Get the owner's ruling on SRQ-1 (N5/edge). Until then N5 fails the gate run.
4. QA: SR-15 (collection-time skip, `-s`) and SR-21. Reviewer, Platform and QA: SR-19 (list statuses, SEC-73 (iv)/(v), SEC-81 cross-field/fingerprint).
5. Owner: rotate the real `infra/local/.env` (ADR 1), using `make rotate-local-passwords`.

Before S04 (spend enforcement): SR-16 and SR-17 (Domain/owner). Optional: SR-18, SR-20, SR-22, SR-23.

Every process I started is stopped: both API instances, the argv sampler, the gate stack (`make gate-down`) and the disposable `revenueos-rotatetest-sr` project (`compose down`; tmpfs; no volume removed). My scratch copies of the env file were shredded. Only the pre-existing `revenueos-local-postgres-1` is running. The only repository file I changed is this one. Ignored build output (`build/gate-a07/`, `build/test/operator-windows-local.txt`) and `infra/local/.state/rotate-local-passwords.lock` were written by the make targets and the tool. The local `revenueos_test` database was re-migrated and re-seeded by R4/R11, as in earlier reviews.
