# S01 Security Review (independent reviewer, step 4 of S01-ratified §8.3)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer (not an implementer of any reviewed file; D-07, A-14) |
| Date | 2026-12-12 |
| Scope | All uncommitted changes on branch `claude/loving-feynman-dqvv4d` over HEAD `dbd0d4f7fd60077ed0b278d8218e384c9c563f84` (`git status`: 94 entries; `git diff HEAD`: 56 tracked files, +2360/−1083, plus untracked `apps/api`, `.github/`, `.gitleaks.toml`, root `pyproject.toml`/`uv.lock`/`Makefile`, migration 0002, `infra/local/*` gate tooling, new `tests/**`) |
| Binding sources | `docs/decisions/S01-ratified.md` (all), `docs/contracts/HTTP_ERRORS.md`, `docs/security/S01_SECURITY_TEST_LIST.md`, `docs/architecture/A07_RLS_DESIGN.md`, `docs/architecture/API_DESIGN.md`, `docs/evidence/S01_TEST_PLAN.md`, `AGENTS.md` |
| Method | Every command below was run by the reviewer in this session; summary lines are pasted from real output. Implementer reports were not trusted. Nothing was committed; the only file written in the repository is this one. The superuser was used only through the owner-approved Q-61 (ADR-Q2) operator script (`make inspector`, and inside `make gate-a07`). |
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
| SR-10 | Low | `docs/security/S01_SECURITY_TEST_LIST.md:69,71,317,370` | Reviewer-owned list drift: §3.1 still names the retired `REVENUEOS_TEST_DATABASE_URL` / `…_TEST_MIGRATION_…`. SEC-73 still allowlists `-not-a-secret` instead of `example-*` (owner ruling §8). Q-60 (ADR-Q1) still states the D-04-era default ("unauthenticated oversized → 401"), which Q-71 (Q-9) superseded. | The reviewer amends the list in the next edit (outside this file's scope). | no |
| SR-11 | Info | `tests/acceptance/test_error_precedence.py:335` | N5 (edge 413 is ErrorV1) ERRORs in gate mode: `unset REVENUEOS_EDGE_URL`. No edge proxy exists in S01. Q-72 (Q-10) assigns streaming 413 and the lying-`Content-Length` variant to the edge. | SRE provides the edge before any non-local exposure. Until then N5 is **BLOCKED**, never PASS. | no |
| SR-12 | Info | `infra/local/audit_pg_connections.py:7-11` | S01-SEC-19 allows every `[local]` superuser session (Q-61 (ADR-Q2)), so it cannot tell init and inspector provisioning apart from other Unix-socket superuser use. | Optionally bound the expected `[local]` superuser session count per run. | no |
| SR-13 | Info | `tests/security/test_profile_safety.py:310-324` | The Q-65 (ADR-Q6) transitive-member **boot** case fails in gate mode because the probe roles are not provisioned. The reviewer did not run `create_probe_roles.sh` (owner acknowledgement Q-84 (Q13) pending). The same rule is covered at the integration layer by a throwaway container (`test_role_safety_db.py`: transitive member of superuser / BYPASSRLS refused), inside the persistence suite's 150 passed. | Owner rules on Q-84. | no |
| SR-14 | Info | `apps/api/src/revenueos_api/app.py:356` | The idempotency key is logged as an unsalted 16-hex SHA-256 prefix, so low-entropy client keys could be correlated across logs. This is acceptable for synthetic S01. | Revisit with ADR-014 (PII-safe observability), e.g. keyed HMAC. | no |

**Counts:** High 1, Medium 4, Low 5, Info 4. **Commit-blocking:** SR-01, SR-02, SR-03. All three are test or doc defects. No implementation finding blocks the commit.

### 1.1 Code-review results (no finding)

| Area | Verified (by reading and by black-box probe) |
|---|---|
| Q-71 (Q-9) `ERROR_CHECK_ORDER` | `app.py:338-394` runs 413 (declared-length fast path, then a streaming cap at 65,536+1 in `read_body_capped`), then 415, 401, 403 (tenant status **from the DB on every request**, then capability), 429 (reserved hook), 422 parse + Idempotency-Key, 409 (read-only lookup), 422 validation, then the write. Probes: no-auth text/plain 65,537 B → 413. No-auth text/plain small → 415. Suspended + bad signature → 401. Suspended valid → 403. Reader role + `1.0` body → 403. `1.0` + bad key → 422 `loc=body`. Good body + bad key → 422 `loc=header`. Unit test pins `[413,415,401,403,429,422,409,422]`. |
| 403 before idempotency | Lookup at `app.py:360` comes after `_tenant_then_capability`. The write re-checks status inside the transaction (`store.py:363`). N1 and SEC-37 (suspend, then replay → 403, never the cached 202) PASS e2e. |
| Identical bodies | 401 for unknown tenant / bad signature / missing token: identical apart from `request_id`, and the same `WWW-Authenticate: Bearer realm="revenueos"`. 409 for other principal / other fingerprint: identical bodies and the same header set. |
| Streaming 413 | Raw socket: chunked 73,728 B with no CL → 413 ErrorV1. TE chunked + `Content-Length: 10` → 413 ErrorV1. CL 65,537 → 413. CL 65,536 exact → 422 (passes the size step). `Content-Length: 10` + 70,000 B → the app sees 10 bytes and answers 422 (Q-89 (BE-Q2): edge-owned). |
| Number rule | `jcs.py:167-187`: `parse_float` / `parse_int` hooks receive the **raw token text**; nothing becomes a float first. Probes on `max_model_spend_minor`: `20000.0`, `2E4`, `2e+4`, `-0.0`, `0.0`, `1e400`, `[1, 2.5]` → `json_non_integer_number`. `-0`, `[-0]` → `json_negative_zero`. ±2^53 → `json_integer_out_of_range`. NaN/Infinity → `json_non_finite_number`. `00` → `json_invalid`. 2^53−1 → 202. Row 6b (accepted `20000`, then `20000.0` with the same key) → 422, not a replay. |
| D-09 write path | One `tenant_transaction`: status re-check, `INSERT … ON CONFLICT DO NOTHING RETURNING`, then on conflict a SELECT of the winner and the D-01 comparison; else goal, then (test-only fault point), then outbox; COMMIT with a deferred FK. Retryable SQLSTATEs → 503 + `Retry-After: 2`; anything else → 500. `goal_requests` stores ids/fingerprint/summary only (D-23). Outbox payload has no `intent`. There is no external effect anywhere (`check_no_outbound` PASS, SEC-58 PASS). ACC-020/021 (concurrency) PASS e2e. |
| Logging | Log sample from the e2e run (904 lines, all JSON): 0 matches for `eyJ`, `postgresql://`, `Bearer`, `qa-s01-`, `sec-s01-`, `password`, `not-a-secret`, `intent`, `Traceback`, `SELECT`, `INSERT`. The key set is exactly the allowlist (`jsonlog.LOG_FIELDS`). Exception messages are never logged, only `exc_type` and source locations. |
| `assert_profile_safety` | Reviewer's own boots (exit code / stderr): unset env → `synthetic_key` (3). `Test` and `" test"` → `unknown_profile` (3). production + empty inspector URL → `inspector_url` (3). local + fault → `fault_inject` (3). test + bogus point → `fault_inject` (3). staging + synthetic key as DER, raw 32 B, JWK, PEM-CRLF → `synthetic_key` (3) for each. pilot + private key file → `startup_refused:config:…` (2). staging + `REVENUEOS_MIGRATION_DB_ROLE=revenueos_app` → `db_role` (3). Positive control: staging + fresh key boots. The QA boot matrix covers the BYPASSRLS / migration-role / superuser-name (0 TCP connects) cases: 36 passed / 1 failed (SR-13). `assert_db_role_safe` checks the recursive `pg_auth_members` walk (any depth; NULL fails closed), catalog-wide tenant-table ownership and is/member-of migration role. Integration coverage comes from the throwaway container. |
| Fault hook inert outside test | Imported only in `bootstrap.py:314-321` under `profile == "test" and FAULT_INJECT in env`. Check 3 refuses it in every other profile. `build_fault_hook` re-checks `REVENUEOS_ENV`. SEC-69 (`-X importtime`) PASS. FI-003 / SEC-70 (header cannot trigger it) PASS. |
| Synthetic key | The fingerprint is a hard-coded constant over the raw 32 bytes and equals `.gitleaks.toml`'s pinned value and `secret_scan.sh`'s computed value (`083c1a2c…d679`). The private key is **absent from the built wheel and sdist** (reviewer `uv build`: only the public PEM, `synthetic_key.py`, `token_cli.py`). The token CLI refuses unless local/test. |
| Gitleaks allowlist | Exactly two allowlists: (a) `targetRules=["private-key"]` plus the exact path regex, with the fingerprint enforced by the script; (b) `regexTarget="secret"`, `^example-[A-Za-z0-9._~-]*$`. No `.gitleaksignore`, no `gitleaks:allow` comments. The self-test proves an AWS-shaped key and a password URL are reported and an `example-*` URL is not. |
| Migration 0002 / grants / RLS | 0002 only drops and re-adds `goals_status_check` (10 values) and does not import contracts. Downgrade fails closed while any `paused_budget` row exists. 0001 is unchanged (not in the diff). `test_0002_is_reversible_and_keeps_rls_and_grants` PASS. The gate's SEC-01 catalog row PASS at head 0002. No BYPASSRLS / SECURITY DEFINER in migrations (`check_migrations` PASS). |
| CI hygiene | Every `uses:` is pinned to a 40-hex SHA (`check_pins.py`: 0 findings; self-test 8/8). `actionlint` 1.7.12 exit 0. `permissions: contents: read`, `persist-credentials: false`, `pull_request` (not `_target`). Tools are SHA-256 verified. The CI db-tests job reproduced locally: superuser audit 0 violations. Upstream action SHAs were **not** re-verified against GitHub (network not used): BLOCKED for the reviewer, accepted from the platform note. |
| WIP branch `7ac2c2f` | Compared. The WIP API used the retired D-04 order and a single fault point. The current tree implements Q-71 (Q-9) and contains no WIP-only debug route, alias or DSN. Retired DSN names appear only in refusal logic, a docstring and SR-10 docs. |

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
| 11 | Dedicated DB for e2e: `make migrate DB=test && make seed DB=test && make inspector` (local stack; Q-61 (ADR-Q2) script) | 0 | 4 tenants `created` (A, B active; S suspended; R active); inspector `read-only, BYPASSRLS, no superuser` |
| 12 | API (single instance, app URL only, `REVENUEOS_ENV=test`, pool 1, port 8000): `infra/local/run-with-env.sh --db test --profile test --dsns app env … .venv/bin/revenueos-api` | — | `startup checks passed`, `profile=test`, `pool_size=1`, `fault_inject=null` |
| 13 | Full QA e2e, **gate mode**, failure_injection excluded: `run-with-env.sh --db test --profile test --dsns app,inspector,migration -- <env per TEST_PLAN §7.1: seed ids, fresh dev tokens, SEED_CMD, API_RUN_CMD, BOOT_PASSTHROUGH, FAULT_MODULE, API_URL, DB_POOL_SIZE=1, API_LOG_FILE, API_PID, REQUIRE_IMPLEMENTATION=1> tests/.venv/bin/pytest tests --ignore=tests/failure_injection -v -rA` | 1 | **`3 failed, 456 passed, 4 skipped, 3 errors in 48.33s`**. Failed: SEC-08 (SR-01), Q-65 (ADR-Q6) transitive boot (SR-13, owner Q-84 (Q13)), SEC-18 positive control (SR-03). Errors: N5 ×3 (SR-11, no edge). Skipped: the four Q-71 (Q-9) 429 rows, `BLOCKED: no S01 mechanism to force 429`. |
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
| **Q-73 (A07-Q1)** (UPDATE → 42501 instead of rowcount 0) | **Accepted.** Least privilege wins. With no UPDATE grant, `permission denied` is fail-closed for S01-SEC-04(b) and 07(c), as already accepted for INSERT. Condition: the S02 migration that grants UPDATE must, in the same PR, make 04(b)/07(c) exercise the `WITH CHECK`/`USING` path (rowcount 0 / policy violation). Until then the WITH CHECK-on-UPDATE property is "not exercised", never "PASS". |
| **Q-75 (A07-Q3)** (read-only `current_setting` allowed) | **Accepted.** Reads of `current_setting('app.tenant_id', true)` are allowed in policies and guards. Writes must use only the bound-parameter `set_config('app.tenant_id', :x, true)`. S01-SEC-22 (scan) is still a QA gap; QA implements it with exactly this allowance. |
| **Q-77 (A07-Q5)** (tenant provisioning by owner only) | **Accepted.** Tenants are created only by the owner role (`revenueos-seed` today, under the migration URL, as §8.2 already allows), inside the new tenant's own context. The app role never gets INSERT on `tenants`. A future admin path needs its own reviewed role, never the app role. |
| **Q-81 (A07-Q6)** (`set-tenant-status` limited to 4 seeded ids) | **Accepted** (restrictive). Widening needs a reason and review. |
| **Q-82 (A07-Q7)** (seed writes sample goals?) | **No.** Non-vacuity rows come from accepted API POSTs (as the gate does). No sample-rows option. |
| **Q-90 (BE-Q1)** (test-only 429 forcing hook) | **Approved with conditions.** (1) Honoured only with `REVENUEOS_ENV=test`, refused elsewhere by check 3 (verified). (2) Process configuration only, never request-triggerable (verified for `after_goal_insert`; same code path). (3) The module stays un-imported outside the test profile (SEC-69 PASS). (4) A 429 row exercised through the hook is reported as "forced by test hook". It is never evidence of a limiter or of spend-cap enforcement (S04). (5) The forced instance runs on its own port and is **never** up during S01-SEC-08 (same `application_name`). QA may convert rows 4a/4b/5a/5b to use it. Until they do, those rows stay BLOCKED, never PASS. |
| **Q-89 (BE-Q2 / QA-Q12)** (lying `Content-Length` belongs to the edge; TE+CL) | **Accepted.** With `Content-Length: 10` and a longer body, HTTP/1.1 ends the request after 10 bytes, so the app cannot see the excess. That variant is owned by the edge (Q-72 (Q-10), N5) and stays **BLOCKED** until an edge exists. At the app, row 1b is satisfied by chunked-without-CL and by TE+CL (both reproduced as 413 ErrorV1). For TE+CL the app must answer 413 ErrorV1 as tested. The edge, as request-smuggling defence (RFC 9112 §6.3), may reject **any** request carrying both TE and CL with 400 and close the connection. A test at the edge may accept that 400 for that framing only. |
| **Q-66 (ADR-Q7)** (405 → `not_found`) | **Accepted as the interim S01 behaviour** (Security part of an OWN/SEC question). 405 with `Allow` and an ErrorV1 whose code is `not_found` and whose fixed message leaks nothing (verified). It invents no code (D-03) and clients treat it as a generic 4xx. Condition: `HTTP_ERRORS.md` documents this single status/code exception, and the next contract minor decides between a dedicated code and keeping it. The owner may override. |
| **Q-91 (BE-Q4)** (security list still has D-04 expectations) | **Q-71 (Q-9) governs** (owner §8.2). QA's Q-71 re-basing of S01-SEC-38 and the §2.5 rows is correct. Q-60 (ADR-Q1) is **closed**: an unauthenticated oversized request gets **413**, not 401. The reviewer amends the security list (SR-10). |
| **Q-92 (QA Q11)** (xfail vs BLOCKED for 429 rows) | **The BLOCKED marker is correct. `xfail(strict=True)` is overruled**: §10.4 forbids xfail, and the HTTP_ERRORS §2.5 suggestion yields to it. With Q-90 (BE-Q1) approved, the rows should run against a forced-429 instance. If they are not converted before the S01 gate, they are recorded as BLOCKED (no limiter exists in S01). That does not block S01 exit. |
| **Q-93 (QA Q14)** (SEC-33 clock boundaries) | **QA owns it** (D-07). The backend's `apps/api/tests/test_tokens.py::test_time_boundaries_with_injected_clock` covers the same boundaries, but an implementer test does **not** count as S01-SEC-33 evidence. QA writes `tests/security/unit/test_token_clock.py` against the published H-SEC-7 entry point (`verify_synthetic_token`, `MAX_SKEW_SECONDS`, `MAX_LIFETIME_SECONDS`). Importing a documented hook is not importing implementation internals. Until then SEC-33 is a gap, not a PASS. |
| **Duplicated defence-in-depth role checks** (`profile_safety.py:139-206` on top of `assert_db_role_safe`) | **Keep them** for S01. They are cheap and fail closed, and they add the catalog-derived tenant-table-owner names to the migration-role set. Conditions: they may only add refusals, never relax one, and any divergence from `assert_db_role_safe` is a review item. Consolidating into `revenueos_persistence` in S02 is allowed **only** with a test proving that every refusal case still refuses. |

### 3.1 Owner-only questions (listed, not decided)

| Question | Where | Reviewer's note |
|---|---|---|
| ADR "history secrets" | SR-04 | 12 historical `-not-a-secret` placeholder findings make the full-history scan fail. Options: a fingerprint-exact ignore of those 12, a history rewrite, or accepting a red job. Restrictive interim: no allowlist widening. |
| Q-84 (Q13) probe roles (Q-61 (ADR-Q2) extension) | `tests/fixtures/create_probe_roles.sh`; SR-13 | The reviewer did not run it. The transitive boot case stays failing/BLOCKED in gate mode until the owner acknowledges. |
| Q-85 (Q-11) request budget vs per-goal cap | `docs/contracts/README.md:254` | 2^53−1 is accepted at intake today (reproduced: 202). |
| Q-86 (Q-12) exits from `paused_budget` | `docs/contracts/README.md:255`, `STATE_MACHINES.md` | Applied restrictively in the contract. |
| Q-87 (Q-13) spend-cap windows (time zone, calendar vs rolling) | `docs/contracts/README.md:256` | Needed before S04 enforcement. |
| Q-88 (BE-Q3) `ci` profile name | `API_DESIGN.md` §9 | Refused as `unknown_profile` today (restrictive). Owner decides. |

---

## 4. A-01 / A-03 / A-06 / A-07: e2e status (§5.1(3))

Under §5.1(2)/(3) only e2e counts, and only on the reviewed commit, recorded in `docs/evidence/S01_GATE.md` with human sign-off. The runs below were on the **uncommitted** tree. They are reviewer evidence, not the gate record.

| Assumption | e2e rows run by the reviewer | Result | Status |
|---|---|---|---|
| **A-01** tenant only from the principal | SEC-39..42 (`test_tenant.py`, 11 passed), SEC-27/34 (`test_authn.py`), ACC-032..035, Q-71 (Q-9) baseline, SEC-37/N1, FI-003, reviewer probe (body `tenant_id` → 422; header/query tenant ignored; B cannot read A's goal → 404) | all PASS **except SEC-08**: FAIL (SR-01 test defect; diagnostic with the fix PASS) | **NOT VERIFIED** until SR-01 is fixed and re-run (run 13, run 9) |
| **A-03** outbound disabled | SEC-58 `test_outbound_true_rejected_and_no_egress_e2e` PASS; ACC-040 PASS; SEC-59 `check_no_outbound` PASS (CI layer) | PASS | **e2e evidence obtained** (run 13). Re-run on the commit for the gate record |
| **A-06** app role not owner, no BYPASSRLS | SEC-10 `test_api_runtime_role_observed` PASS (observed `revenueos_app` on `revenueos_test`); SEC-11/12/13 PASS; boot matrix 36 PASS / 1 FAIL (transitive case, owner Q-84 (Q13)); throwaway-container integration incl. transitive membership PASS (run 4) | PASS except the transitive boot case (BLOCKED, owner) | **e2e evidence obtained** for SEC-10..13 (run 13). Transitive boot case BLOCKED |
| **A-07** RLS fails closed | `make gate-a07`: SEC-01..07 PASS (13 rows); SEC-08 FAIL; superuser audit 0 violations | **FAIL** (exit 1) | **NOT VERIFIED**. Blocking (SR-01) |

Other S01 rows of note: Q-71 (Q-9) adjacent pairs and N1–N4 PASS; N5 BLOCKED (no edge); the 429 rows BLOCKED (Q-92 (QA Q11) / Q-90 (BE-Q1)); number rule 41 PASS; FI-001/002/003/010 PASS (run 14); A-13 audit 0 violations (runs 9 and 18); A-04 scanner: tree PASS, history FAIL (SR-04).

---

## 5. What was not reproduced (BLOCKED, with alternative)

| Item | Reason | Alternative used |
|---|---|---|
| Upstream verification of the pinned action SHAs | Reviewer did not contact GitHub | `check_pins.py` (format) and `actionlint`; SHAs accepted from the platform note `.github/workflows/ci.yml:4-5` |
| Q-65 (ADR-Q6) transitive boot case (e2e) | Probe roles need owner acknowledgement (Q-84 (Q13)) | Integration layer: throwaway-container `test_transitive_member_of_*_refused` PASS |
| N5 / lying-CL at the edge | No edge proxy in S01 | App-level streaming 413 verified (chunked, TE+CL, declared CL) |
| Q-71 (Q-9) 429 rows | No limiter in S01; the Q-90 (BE-Q1) hook is not yet used by QA | — (BLOCKED, never PASS) |

---

## 6. Decision

**APPROVE WITH CONDITIONS.**

The implementation (Q-71 (Q-9) order, the D-09 write path, the number rule, `assert_profile_safety`, the inert fault hook, synthetic-key handling, migration 0002, grants and RLS, logging, CI hygiene) was reproduced and reviewed with no commit-blocking defect. The commit may proceed **only after**:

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
| R2 | **Mutation check of the SR-01 guard.** Local `revenueos_test` (migrate, seed, `make inspector` via Q-61 (ADR-Q2); exit 0). Two API instances (8000, 8001), each pool size 1 and each having served one authenticated request. Then SEC-08 alone in gate mode | 1 (expected) | `S01-SEC-08 SETUP ERROR: 2 revenueos-api backends on this database BEFORE the test …`; `1 error`. The second instance is now detected. Before the fix the count was always 0. |
| R3 | Same, after stopping the second instance | 0 | `PASSED tests/security/test_rls.py::test_pool_interleaving_e2e`; `1 passed, 13 deselected in 4.24s` |
| R4 | `tests/security/test_superuser_guard.py tests/ci/test_ci_checks.py`, **gate mode** (`REVENUEOS_REQUIRE_IMPLEMENTATION=1`, all three DSNs set) | 0 | `25 passed in 3.67s`. All 13 guard rows pass, including `test_control_non_superuser_dsn_does_not_exit_3` (failed before the fix) and `test_sr07_imperative_xfail_is_a_failure` |
| R5 | Full QA suite, gate mode, against the live single API (same setup as §2 run 13) | 1 | `1 failed, 459 passed, 4 skipped, 3 errors in 50.55s`. Before the fixes it was 3 failed / 456 passed. The 3 new passes are SEC-08, the SEC-18 control and the SR-07 self-test. Remaining: FAILED `test_q6_transitive_member_of_bypassrls_refused` (probe roles not provisioned; now approved as Q-84 (PROBE-01), see 7.3). ERROR N5 ×3 (no edge, SR-11). SKIPPED 4 × 429 rows (BLOCKED) |
| R6 | `make lint` (ruff over the whole repo, tests included) | 0 | `All checks passed!` |
| R7 | QA suite, dev mode (`tests/.venv/bin/pytest tests -q`) | 0 | `214 passed, 257 skipped in 3.59s` |

Every API process I started is stopped. The gate stack is down. Only the pre-existing `revenueos-local-postgres-1` is running.

### 7.3 Effect of the third owner ruling set (`S01-ratified.md` §8.4, commit `1172b6e`)

That set landed during this re-check. It supersedes some §3 rulings and §1 fixes. None of it reopens a commit-blocking security issue in this tree. It does add items before the S01 gate:

| §8.4 ruling | Effect on this review | Before commit? |
|---|---|---|
| Q-66 (ADR-Q7) owner override: `method_not_allowed` (405) in the current contract bump | Supersedes my interim ruling (§3: `not_found`). The tree still returns `not_found` (verified §1.1). There is no security impact (fixed message, no leak), but the contract and the record now disagree. | Not a security blocker. If this commit is meant to be the final v0.3.0 contract bump, the orchestrator must add the code first or record that a follow-up commit completes the bump. |
| SR-05: FI-001 expects exactly **503 `dependency_unavailable`** | Supersedes my SR-05 fix text ("exactly 500 `internal_error`"). The current implementation returns **500 `internal_error`** for `InjectedFault` (observed). So the fault-injection mapping, or the fault point, must change, together with FI-001. | No. Required before the S01 gate. |
| SR-06: BLOCKED must fail in gate mode | SR-06 is raised to required. The 4 BLOCKED 429 rows (skipped today), N5, and the SEC-35/SEC-53 partial-BLOCKED paths must fail in gate mode, unless they are converted (Q-90 (BE-Q1) hook) or the record says otherwise. | No. Required before the S01 gate. |
| SR-08: refuse synthetic or missing issuer/audience/kid outside local/test; required for S01 exit | SR-08 is raised from Low/no to **required for S01 exit**. | No. Required before the S01 gate. |
| Q-84 (PROBE-01) approved (`probe_` prefix, `revenueos_test` only, teardown, Q-61 (ADR-Q2) step, CI fails on `probe_` in a production migration) | Resolves SR-13. QA must align `create_probe_roles.sh` and its teardown with these constraints and add the CI check. Then the transitive boot row must pass. | No. Required before the S01 gate. |
| Q-83 (ADR 1): baseline of exactly the 12 history findings by fingerprint; owner rotates `infra/local/.env` | Gives SR-04 its path forward. `make scan-secrets` stays FAIL until the fingerprint baseline lands. I must review the baseline (exactly 12; no rule or path wildcards). | No (as in §1) |
| False Content-Length: deferral to the edge accepted only if the app's 64 KiB limit counts bytes actually read | **Met.** `http_checks.py:85-97` `read_body_capped` sums the lengths of the chunks actually received. Reproduced: chunked 73,728 B with no CL gives 413. The declared-CL check is an extra fast path, not the only limit. | — |
| SR-10: regenerate the security test list | It is mine (D-07). In this task I may edit only this file, so it is **pending** and needs a separate assignment. | No |
| Q-85 (Q-11)/Q-86 (Q-12)/Q-87 (Q-13), Q-88 (BE-Q3) (no `ci` profile) | Decided by the owner. No change to the reviewed code is needed for commit. The current `unknown_profile` refusal of `ci` matches Q-88. | No |

### 7.4 Decision for commit

**APPROVE FOR COMMIT** of the current uncommitted tree on branch `claude/loving-feynman-dqvv4d`, not to `main`. Conditions C1–C4 of §6 are met:

- C1: `make gate-a07` exit 0, 14 passed, 0 skipped, 0 errors, audit 0 violations (R1). The guard is shown to be non-vacuous (R2/R3).
- C2: A07 status is accurate.
- C3: the guard passes in gate mode (R4).
- C4: test diffs reviewed (7.1).
- Bonus: SR-07 closed.

This is approval to commit, not an S01 pass. Before the S01 gate, on the committed SHA:

1. Re-run R1, R5 and the failure-injection run (§2 run 14).
2. Close the §8.4 items in 7.3: `method_not_allowed`, FI-001 503 mapping, SR-06 gate-mode failures, SR-08 refusal, Q-84 (PROBE-01) provisioning, history baseline.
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
| Method | I ran every command in §8.3 myself. Summary lines are copied from real output, and logs are in my session scratchpad (not committed). I did not stop `revenueos-local-postgres-1`. The superuser was used only through the Q-61 (ADR-Q2) operator scripts (`make inspector`, `create_probe_roles.sh --run`, inside `make gate-a07`), plus read-only `psql` catalog queries over the container socket (`pg_database.datacl`, `pg_roles` names). Every process I started has been stopped. |
| Numbering | SR-13 and SR-14 already exist in §1, so this round's findings start at **SR-15**. This avoids two findings sharing an ID. |
| Decision | **APPROVE FOR COMMIT** (branch only, never `main`). No finding blocks the commit. Items that must close before the S01 gate are in §8.6. |

### 8.1 Findings (this round)

Severity scale as in §1.

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-15 | Low | `tests/conftest.py:198` (`pytest_runtest_makereport`); no `pytest_collectreport` hook | **SR-06 has two gaps.** (a) A skip raised during **collection** (`pytest.skip(..., allow_module_level=True)`, or an unguarded `pytest.importorskip`) produces a collect report, which the runtest hooks never see. I reproduced it: in a child pytest in gate mode with the repo conftest, `test_mod.py` (module-level `BLOCKED` skip) plus one passing test gave `1 passed, 1 skipped`, **exit 0**. (b) The "passed but printed BLOCKED" rule only works when output is captured. With `-s` the same test gives `1 passed`, exit 0. Today neither gap is hit: both `importorskip` uses (`test_contracts_s01.py:29`, `unit/test_token_clock.py:19`) are gate-guarded, my gate run (§8.3 R13) shows 0 skipped, and §7.1 does not use `-s`. | (a) In gate mode, turn a skipped collect report into a failure, or fail the session in `pytest_sessionfinish` when `skipped > 0`. (b) In gate mode, treat `--capture=no`/`-s` as a usage error (exit 4). Add both cases to `SR06_CASES`. | QA | no (before S01 gate) |
| SR-16 | Low | `packages/contracts/src/revenueos_contracts/lifecycle.py:166-176` | `paused_budget_auto_cancel_due` subtracts the two aware datetimes directly. When both share one non-UTC `tzinfo`, Python subtracts **wall-clock** time, so the "UTC instants" in the docstring are not what is measured. Reproduced with America/New_York across the 2026-11-01 DST change: the true elapsed time is 7 d 0 h 30 m, yet the function returns `False` with that zone and `True` after converting to UTC. No S01 impact: Asia/Kolkata has no DST, instants are stored in UTC, and enforcement starts in S04. | Convert both values with `.astimezone(UTC)` before subtracting, and add a DST test. | Domain | no (before S04) |
| SR-17 | Low (ADR question) | `lifecycle.py:178-214` | `can_exit_paused_budget` lets a **human resume** a goal even when its 7-day auto-cancel is already due. Reproduced: 30 days in `paused_budget`, human resume returns `True`. Q-86 (Q-12) says "auto-cancel after 7 days" but does not say whether a resume is still allowed between the due time and the cancel job. Restrictive default: once auto-cancel is due, allow cancel only. | Apply the restrictive default (`dst is prev and not due`), or record it as ADR question Q-97 (Q-12a) for the owner. | Domain → owner | no (before S04) |
| SR-18 | Info | `apps/api/src/revenueos_api/profile_safety.py:128,143-154` | SR-08 normalisation only strips whitespace and case-folds. A compatibility-form variant of a synthetic identifier (fullwidth `ｒ` + `evenueos-synthetic-issuer`) **boots** in `staging` (§8.3 R17). A zero-width variant is refused by the config parser (exit 2). This is not exploitable: check 4 (D-11 key fingerprint) still holds, and the identifiers are not secrets. | Optional: apply NFKC before comparing, or accept only printable-ASCII identifiers outside local/test. | Backend | no |
| SR-19 | Low | `docs/security/S01_SECURITY_TEST_LIST.md:6,10,356,382,495` | The regenerated list (reviewer-owned, D-07) has three accuracy gaps. (a) The Status column is a snapshot taken at `b4fcd36`. Rows that now exist and ran in R13 (20(e), 22, 33, 43–51, 56–67, 71, 72, 77, 78, 81, 82, 83, 85, 87, 88, P18–P21) are still TO IMPLEMENT, and the binding-sources line still names contract v0.3.0. (b) SEC-73 is marked IMPLEMENTED, but `secret_scan.sh` self-test (a) covers only (i)–(iii). Cases (iv) (a `-not-a-secret` value is reported) and (v) (another key at the synthetic path fails) have no self-test. (iv) is shown in practice by the 12 history findings, and (v) only by step 2's logic. (c) SEC-81 lists cases (1)–(10). The cross-field and fingerprint variants are tested only by `apps/api/tests/test_token_config_guard.py`, an implementer test that does not count (D-07). I covered them black-box this round (R17). The good news: all 86 rows cite a ratified decision, and every DSN/secret literal is an `example-*` placeholder. | Reviewer: update statuses after commit and add the cross-field/fingerprint cases to SEC-81. Platform: add the (iv)/(v) self-tests, or the list marks them TO IMPLEMENT. QA: add the SEC-81 cross-field/fingerprint rows. | Security reviewer; Platform; QA | no (before S01 gate) |
| SR-20 | Info | `packages/contracts/src/revenueos_contracts/errors.py:9,101,114`; `docs/contracts/README.md:266,269`; `docs/architecture/ADR_QUESTIONS.md:19,22` | **ADR question IDs collide.** The contracts register's Q-95 (Q-11a) and Q-96 (Q-14) (routing placement) share numbers with `ADR_QUESTIONS.md` Q-11 (relay role) and Q-14 (`outbound_enabled` 422 vs 403). The owner's Q-85 … Q-87 (Q-11..13) rulings already use the contracts register. "ADR question Q-14" (Q-96) is therefore ambiguous. | Refer to these as "contracts Q-14" (Q-96) / "contracts Q-11a" (Q-95), or allocate IDs from one register. | Domain / orchestrator | no |
| SR-21 | Info | `docs/evidence/S01_TEST_PLAN.md` §6.5 (SEC-33 row); `tests/security/test_forced_429.py:57-59` | (a) The test plan says SEC-33 uses a "QA-side reference verifier; no implementation import". In fact `unit/test_token_clock.py` calls the real `revenueos_api.tokens.verify_synthetic_token` (the H-SEC-7 entry point, which is correct under my Q-93 (QA Q14) ruling). The text is wrong, not the test. (b) `test_forced_label_is_recorded` only asserts that a constant string has a prefix. It is a tautology and proves nothing. The behavioural forced rows are real (R13: 15 `forced` passes). | Correct the text. Drop the tautology or give it a real target (for example, the gate-record writer). | QA | no |
| SR-22 | Info | `infra/local/rotate_local_passwords.py` (no test); `Makefile:119-128` | (a) The rotation tool has no committed automated test. The only evidence is operator runs (Platform's and mine, R20/R21). (b) `make inspector` appends to `operator-windows-<stack>.txt` and never truncates it, whereas `gate-a07.sh` truncates per run. Stale windows lie in the past and cannot cover post-init lines, so this is harmless today. | (a) Add an opt-in disposable-project test, as in R20. (b) Truncate the file on `make up`. | Platform | no |
| SR-23 | Info | `.github/scripts/gitleaks_baseline.py:120-132` | The history filter only *prints* "N baseline entries not seen". A shallow or partial clone would scan fewer commits and still pass, so the history check could pass vacuously. CI uses `fetch-depth: 0`, and my run saw `22 commits scanned` with all 12 fingerprints present. | Warn loudly when entries are not seen, or pin a minimum `commits scanned`. Do not hard-fail: the WIP ref `7ac2c2f` may be absent in CI. | Platform | no |

**Counts:** Low 4 (SR-15, 16, 17, 19), Info 5 (SR-18, 20, 21, 22, 23). **Nothing blocks the commit.**

**Owner action, not a finding:** the real `infra/local/.env` still holds **all four** passwords in the public `-not-a-secret` placeholder form (checked by form and count only; no value was printed). The Q-83 (ADR 1) rotation by the owner is still pending. The tool works (R20). Agents must not run it on the real file.

### 8.2 Verification of the round's claims

| Claim | Verified how | Result |
|---|---|---|
| **Contracts 0.3.1**: `method_not_allowed` 405 + `Allow`; `ERROR_CHECK_ORDER` = route 404 → method 405 → 413 → … | Read `errors.py`. The API unit test pins `[404,405,413,415,401,403,429,422,409,422]`. `ApiError` refuses a 405 with no `Allow`. Probes (R16). | **Met.** Every status now comes from `http_status_for` (the Q-66 (ADR-Q7) interim exception is gone). |
| Q-85 (Q-11) / Q-95 (Q-11a) | R18: `reservation_allowed(0, 0)` → `ValueError`; `(1, 0)` → `False`; `True` as an estimate → `TypeError`; no clamping path exists. | **Met.** |
| Q-86 (Q-12) | R18: agent cancel `False`; system resume `False`; system cancel at 6 d 23:59:59 `False`; resume to the other phase `False`; naive datetimes → `ValueError`. | **Met**, with SR-16 and SR-17. |
| Q-87 (Q-13) | R18: 23:59:59.5 IST → `Retry-After` 1 (rounded up). Month reset on the 1st at IST midnight. `localtime`, padded names, traversal-shaped names and a non-UTC `now` all → `ValueError`. | **Met.** |
| **SR-08** `token_config` | 86 QA SR-08 boot rows pass (R13). My R17 probes: `aud=' REVENUEOS-API '`, `iss=<synthetic kid>` (cross-field), `kid=sha256:<fingerprint>`, `pilot` with kid unset, unset profile with everything unset → all `profile_safety_refused:token_config`, exit 3. `example-*` ×3 in staging boots. Mis-cased `Production` → `unknown_profile`. | **Met** (integration layer, as §5.1 requires for A-02). SR-18 noted. |
| **SR-09** one guard | `bootstrap.build_runtime` calls only `assert_profile_safety(env, verification_key=key, engine=<factory>, db_wait_s=…)`. The factory runs only after checks 1–5 and pre-connect 6. `len(built) != 1` fails closed. `cli` runs checks 1–3 early using the same functions. The boot matrix passes in R13. | **Met.** |
| **SR-05** FI-001 503 | `InjectedFault` subclasses `DependencyUnavailable` and is raised inside `tenant_transaction`, so it rolls back and the API maps it to 503 + `Retry-After`. R14: FI-001/002/003 PASS. The faulty log shows 3 × `status 503`, `error_code dependency_unavailable`, `reason injected_db_fault`. FI-002 proves the key is not reserved (healthy retry → 202, replay → same goal). | **Met.** |
| 405 before any body read | Unit test `test_405_reads_no_body_byte` (`receive` never called). R16 raw socket: `PUT /v1/goals` with `Content-Length: 10000000` and **no body sent** → `405`, `allow: POST` in 1 ms; chunked `POST /v1/goals/{id}` with no chunk → `405`, `allow: GET`; `DELETE /v1/nope` → 404, no `Allow`. **No desync:** when the body holds a complete `GET /health/live` request (CL or chunked framing), only one response (405) comes back; the body is never parsed as a request and the connection is closed. | **Met.** |
| **Q-90 (BE-Q1)** forced 429 | P19/P20 (forced points refused in production, staging and local) and P21 (unknown point) PASS. Forced instances are separate processes on their own ports and are torn down with a wait on the backend count. The main API log has **0** 429s. SEC-08 passes in the same run. Rows and docstrings carry the "forced by test hook (Q-90 (BE-Q1))" label. | **Met.** |
| App 64 KiB cap counts bytes read | `http_checks.py` unchanged since §7.3. SEC-79 `test_limit_counts_bytes_read` PASS (chunked exactly 65,536 → 202; 65,537 in 1-byte chunks → 413). | **Met.** The condition for the owner's false-Content-Length deferral holds. |
| `.gitleaks-baseline.json` + filter + pins | Exactly 12 entries. I classified each from `git show <commit>:<file>` at its line, without printing values: 11 hold a `-not-a-secret` placeholder and 1 holds `not-a-password` in a port-1 negative-test DSN. Count and set SHA-256 (`034b6fe8…8535`) are pinned in `secret_scan.sh` and `.gitleaks.toml`. The `.gitleaks.toml` diff changes comments only, so both allowlists are unchanged. The tree scan (`gitleaks dir`) never sees the baseline. Self-test (b) shows a new commit on the same file, line and rule fails. | **Met.** SR-23 noted. |
| Rotation tool | R20 on a disposable tmpfs project `revenueos-rotatetest-sr` (port 55499), with a 5 ms `/proc/*/cmdline` sampler capturing 67 distinct argv, including the `docker compose … exec -T -e ROT_SU_ROLE …`, in-container `psql` and `git grep -f <patternfile>` lines. **No** old or new password value and **no** `SCRAM-SHA-256$` string appeared in any argv, in the tool's output, or in the container's PostgreSQL log. Run 1 (`--all`): 4/4 rotated, owner/app accept the new value and refuse the old one, superuser verifier stored, `PASS`. Run 2: all "fresh, kept", `PASS` (idempotent). The env file stays mode 600 with no pending file left. R21: seven refusal cases → exit 2. The real `infra/local/.env` SHA-256 prefix and mtime equal Platform's pre-run record. | **Met.** SR-22 noted. |
| **SR-12** | See §8.4. | **Met.** |
| `uv.lock` | `git diff b4fcd36 -- uv.lock` is one line: `revenueos-contracts` 0.3.0 → 0.3.1. `uv lock --check` exit 0. | **Met.** |
| QA tests assert what the rows claim | I read FI-001/002, the forced rows 4a/4b/5a/5b and SEC-88, R-a…R-d, SEC-79, SEC-35/53 (now `require_env`), SEC-58 (`report_blocked`), the Q-84 (PROBE-01) boot case, and `assert_one_error` (checks `Retry-After` and `Allow` presence and absence). An AST scan of every new or modified test found no test without an assertion or helper assertion, no swallowed exception, and no early return before an assertion. Every assertion line removed from the diff was replaced by an equal or stronger one, mostly 0.3.1 renumbering. | **Met**, except SR-15 and SR-21. |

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
| R9 | `make gate-a07`, then `make gate-down` | 0 / 0 | `14 passed in 5.85s`; `superuser-use-audit: 1409 log line(s) parsed, 320 connection(s) received, 21 revenueos_app TCP session(s), 0 violation(s)`; `operator sessions ([local] superuser, Q-61 (ADR-Q2)): 7 (init 4, inspector 3); init marker seen`; `RESULT: PASS`. Gate container and network removed |
| R10 | SR-12 mutation on the R9 log: `--operator-windows` an empty file / a window shifted to 10:00Z / `--operator-app-names other` | 1 | `9 violation(s)` (the inspector's `[local]` lines `outside container init and every documented operator-step window`); app-name mutation exit 1 |
| R11 | `make migrate DB=test && make seed DB=test && make inspector` | 0 | inspector `read-only, BYPASSRLS, no superuser`; window appended to `build/test/operator-windows-local.txt` |
| R12 | Main API: `run-with-env.sh --db test --profile test --dsns app env … REVENUEOS_API_PORT=8000 REVENUEOS_DB_POOL_SIZE=1 .venv/bin/revenueos-api` | — | `startup checks passed`, `profile test`, `pool_size 1`, `fault_inject null` |
| R13 | **Full QA suite, gate mode**: `run-with-env.sh --db test --profile test --dsns app,inspector,migration -- tests/fixtures/create_probe_roles.sh --run -- <scratch wrapper per TEST_PLAN §7.1: seed env, fresh dev tokens, SEED/RUN cmds, BOOT_PASSTHROUGH, FAULT_MODULE, API_URL, POOL_SIZE=1, API_LOG_FILE, API_PID, REQUIRE_IMPLEMENTATION=1> pytest tests --ignore=tests/failure_injection -rA -q` | 1 | **`3 failed, 770 passed in 120.16s (0:02:00)`**, then `probe-role teardown: probe_roles_remaining=0`. 0 skipped. The 3 failures are only `test_n5_edge_413_is_error_v1[content-length / chunked / chunked-lying-content-length]`, each `BLOCKED: no edge in S01 (Q-98 (SRQ-1) pending owner ruling)`. Pass counts include `test_pool_interleaving_e2e`, `test_q6_transitive_member_of_bypassrls_refused`, 86 × `test_sr08_*`, 15 forced rows, R-a…R-d (6), `test_limit_counts_bytes_read`, 25 probe-role rows, 5 × `test_sr06_blocked_fails_in_gate_mode`, 3 × SEC-83, SEC-85, 14 × `test_rls.py`. **Equals QA's R21.** |
| R14 | Faulty instance on 8001 (`REVENUEOS_FAULT_INJECT=after_goal_insert`, test profile), then separately `… REVENUEOS_FAULTY_API_URL=http://127.0.0.1:8001 <wrapper> pytest tests/failure_injection -rA -q` | 1 | **`2 failed, 3 passed in 0.55s`**. FI-001/002/003 PASS. FAILED (SR-06, variables deliberately unset): `test_postgres_stopped_gives_503_without_leak` (`unset REVENUEOS_PG_START_CMD, REVENUEOS_PG_STOP_CMD`) and FI-010 (`unset REVENUEOS_RESTART_CMD`). **Equals QA's R22.** |
| R15 | Main API log hygiene (1340 lines) | — | Every line is JSON. 0 matches for `eyJ`, `postgresql://`, `Bearer`, `password`, `not-a-secret`, `"intent"`, `Traceback`, `SELECT `, `INSERT `, `PRIVATE KEY`. Keys within the allowlist. No 429 on the normal API |
| R16 | Raw-socket routing probes (§8.2) | — | 405 / 404 as listed; no desync |
| R17 | Boot probes (fresh Ed25519 key, `REVENUEOS_ENV` per case, port 8099) | — | staging `example-*` ×3 → BOOTED; staging `aud=revenueos-api-prod` → BOOTED; `' REVENUEOS-API '`, cross-field kid-as-iss, `sha256:<fingerprint>` as kid, pilot kid unset, unset profile → `token_config` exit 3; fullwidth issuer → BOOTED (SR-18); zero-width issuer → `startup_refused:config:REVENUEOS_TOKEN_ISSUER` exit 2; `Production` → `unknown_profile` exit 3; test + synthetic defaults → BOOTED |
| R18 | Contract probes (Q-85/Q-86/Q-87 (Q-11/12/13)) | — | as in §8.2; SR-16, SR-17 |
| R19 | SR-06 probes (child pytest, repo conftest, gate env with `example-*` DSNs at port 1) | — | module-level skip + 1 pass → `1 passed, 1 skipped`, exit 0; print-BLOCKED → `1 failed` (captured) but `1 passed` with `-s` (SR-15) |
| R20 | `infra/local/rotate-local-passwords.sh --all --disposable revenueos-rotatetest-sr --env-file <600 copy, port 55499>`, then without `--all`; argv sampler; then `compose down` (tmpfs) and `shred` of the copies | 0 / 0 | run 1 `PASS` (4 rotated; old refused, new ok); run 2 `PASS` (idempotent); 0 values or verifiers in argv, output or server log |
| R21 | Rotation refusals: `CI=1`, `GITHUB_ACTIONS=true`, `--disposable revenueos-gate`, `--disposable revenueos-local`, `--env-file` without `--disposable`, `--disposable` + real `infra/local/.env`, nonexistent project | 2 (each) | each `refused: …` before any target change; real `.env` mtime unchanged |

**BLOCKED (never PASS), with alternatives:**

| Item | Reason | Alternative |
|---|---|---|
| FI-010 restart persistence; SEC-61(b) / SEC-71 outage | They stop PostgreSQL, and the only persistent stack is the shared `revenueos-local-postgres-1`, which I was told not to stop. The gate stack is tmpfs, so a stop wipes it and it cannot host FI-010. | A disposable **named-volume** project on its own port (like R20, without the gate override), or the TEST_PLAN §7.2 manual procedure. In gate mode both rows correctly **FAIL** (R14). |
| N5 (row 80) | No edge in S01 (Q-98 (SRQ-1)) | App-level streaming 413 is verified (SEC-79, row 1b). |
| Upstream verification of the pinned action SHAs | Not re-verified against GitHub (no network use) | `check_pins.py` format check (R8), as in §5 |

### 8.4 Condition re-check

| Item | Status | Evidence |
|---|---|---|
| **SR-05** | **CLOSED** | FI-001/002 assert exactly 503 `dependency_unavailable` + `Retry-After`, `details: null`, no fault words, nothing committed, key not reserved (R14 PASS). They use `requires_env`, so an unset faulty URL **fails** in gate mode. |
| **SR-06** | **CLOSED** for the cases ruled in §8.4. SR-15 residual. | `blocked` and `requires_env` failures happen before fixtures (self-test `a_marker` proves no fixture runs). Any runtest skip → failure. Print-BLOCKED → failure. SEC-35/53 now `require_env`; SEC-58 uses `report_blocked`. N5 fails in gate mode (R13). Gate run shows 0 skipped. Residual: collection-time skips and `-s` (SR-15). |
| **SR-08** | **CLOSED** (required for S01 exit; integration layer) | `profile_safety` check 5 `token_config`. No synthetic default outside local/test (`config.token_identity`). Defence in depth in `TokenVerifierConfig`. R13 (86 rows) and R17. Q-94 (BE-Q5) ruled in §8.5. |
| **SR-09** | **CLOSED** | One sequence, `assert_profile_safety()`, called once by `build_runtime` (§8.2). |
| **SR-10** | **PARTIAL** → SR-19 | The list was regenerated as v2. All 86 rows cite ratified decisions and use only `example-*` placeholders. Statuses are stale, and the SEC-73 (iv)/(v) and SEC-81 coverage claims need correcting. |
| **SR-12** | **CLOSED** | Every `[local]` superuser session must fall before the init marker or inside a container-clock window recorded by the operator step, with `application_name=psql`. Non-UTC timestamps and a missing marker are violations. Self-test 13/13 (R8). Gate 0 violations, 7 operator sessions labelled (R9). Mutations fail (R10). |
| **Q-83 (ADR 1)** (history secrets) | **CLOSED** (repository part); owner rotation **pending** | Baseline of exactly 12, by fingerprint, all 12 confirmed placeholders. New findings fail (self-test b). Tree scan not affected. No allowlist widened (R6). Rotation tool verified (R20/R21). The real `.env` still holds the four public placeholders (owner action). |
| **Q-84 (PROBE-01)** | **CLOSED** | `probe_mid` / `probe_member` (`^probe_`). `CONNECT` on `revenueos_test` only, and PUBLIC already revoked on `revenueos`/`postgres` by `db/init` (checked `pg_database.datacl`). Created and dropped by the Q-61 (ADR-Q2)-style operator script over the socket. The `--run` EXIT trap always drops them and verifies `probe_roles_remaining=0` (R13). `pg_roles` has no `probe_%` afterwards. SEC-83 CI scan with self-test fixtures, including split tokens, runs in the CI static job. The transitive boot case passes e2e (R13). Info: `probe_member` uses the inspector's password and can `SET ROLE` to the inspector (PG16 default), so it gains nothing beyond the inspector. |

### 8.5 Rulings

| Question | Ruling |
|---|---|
| **Q-94 (BE-Q5)** (a) `example-*` token identifiers accepted outside local/test | **Accepted.** `iss`/`aud`/`kid` are not secrets, and refusing a placeholder-looking value adds no protection: authentication outside local/test rests on D-11 (a non-synthetic key is required; check 4). SR-08 names only missing or synthetic values. Conditions: no default may ever exist outside local/test (verified), and QA positive controls keep generating values at runtime. |
| **Q-94 (BE-Q5)** (b) synthetic audience refused only as an exact (normalised) value | **Accepted.** `revenueos-api` is a generic word. Refusing it as a substring would refuse legitimate audiences such as `revenueos-api-prod` (R17: boots) for no security gain. The exact check is case-, whitespace- and cross-field-normalised (R17). NFKC is optional (SR-18). |
| **Q-96 (Q-14)** (contracts register): routing before 413/415/401 | **No security objection; the owner decides.** The restrictive default is implemented: no body byte is read, no authentication runs, and tenant state is untouched (R16). The route set is public in the contract. The 404 body is identical for every unknown path. |
| **Q-95 (Q-11a)** (zero estimate refused) | **Accepted** (fails closed). |
| **QA O1** (tab in a token identifier → `startup_refused:config:<VAR>`, exit 2, not `token_config`) | **Accepted.** It fails closed, port never bound, and no value is echoed. |
| **Q-97 (Q-12a)** (resume after the auto-cancel is due) | Raised as SR-17 for Domain/owner. Restrictive default: cancel only. |

### 8.6 Decision

**APPROVE FOR COMMIT** of the current uncommitted tree on `claude/loving-feynman-dqvv4d` (not `main`). Nothing in this round blocks the commit. The implementation (contracts 0.3.1, the 405 path, the SR-08 guard, the single SR-09 guard, the SR-05 503 mapping, the forced-429 hook, the 64 KiB byte count, the history baseline, the rotation tool, the SR-12 audit) was reproduced and reviewed. Every QA claim (R21/R22) was reproduced exactly (R13/R14).

This is approval to commit, not an S01 pass. **Before the S01 gate**, on the committed SHA:

1. Re-run R9, R13 and R14 and record them in `docs/evidence/S01_GATE.md` with human sign-off.
2. Run FI-010 and SEC-61(b) on a dedicated named-volume stack (§8.3 BLOCKED). Until then they fail the gate run (SR-06), as they should.
3. Get the owner's ruling on Q-98 (SRQ-1) (N5/edge). Until then N5 fails the gate run.
4. QA: SR-15 (collection-time skip, `-s`) and SR-21. Reviewer, Platform and QA: SR-19 (list statuses, SEC-73 (iv)/(v), SEC-81 cross-field/fingerprint).
5. Owner: rotate the real `infra/local/.env` (Q-83 (ADR 1)), using `make rotate-local-passwords`.

Before S04 (spend enforcement): SR-16 and SR-17 (Domain/owner). Optional: SR-18, SR-20, SR-22, SR-23.

Every process I started is stopped: both API instances, the argv sampler, the gate stack (`make gate-down`) and the disposable `revenueos-rotatetest-sr` project (`compose down`; tmpfs; no volume removed). My scratch copies of the env file were shredded. Only the pre-existing `revenueos-local-postgres-1` is running. The only repository file I changed is this one. Ignored build output (`build/gate-a07/`, `build/test/operator-windows-local.txt`) and `infra/local/.state/rotate-local-passwords.lock` were written by the make targets and the tool. The local `revenueos_test` database was re-migrated and re-seeded by R4/R11, as in earlier reviews.

---

## 9. §8.5 implementation round review (step 4, 2026-12-12, 12:27–12:45Z)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer. I implemented none of the reviewed files (D-07, A-14), and in this round I wrote no implementation or test code. |
| Scope | Everything in `git diff HEAD` over HEAD `97f659c` (§8.5 committed) plus the 13 untracked entries, on `claude/loving-feynman-dqvv4d` (`git status`: 114 entries; `git diff HEAD --shortstat`: 101 files changed, +3537/−1082, which includes my two documents). Main areas: contracts 0.3.2, the API (`unhandled_exception` hook, `spend_window_tz` check, NFKC normalisation), Platform (SR-23 history checks, SEC-73 self-tests (iv)/(v), `make test-rotation`, operator-windows binding), QA (SR-15 hooks, Q-98 (SRQ-1) exclusions, SR-21, the throwaway FI stack, SRQ-2/SRQ-3 tests, tz rows, CT-033…038, SEC-81 additions), and the records pass that rewrote question labels in 95 files. |
| Binding sources | `S01-ratified.md` §5.1 and §8–§8.5, `docs/architecture/ADR_QUESTIONS.md` (question IDs, §8.5 SR-20), `AGENTS.md`, §1–§8 of this file, `docs/security/S01_SECURITY_TEST_LIST.md` **v3** (updated in this round by me for SR-19). |
| Method | I ran every command in §9.3 myself; summary lines are copied from real output, and the logs are in my session scratchpad (not committed). I did not stop `revenueos-local-postgres-1`. The superuser was used only through the Q-61 (ADR-Q2) operator scripts (`make inspector`, `create_probe_roles.sh --run`, `make gate-a07`, `fi_stack.sh up`). Every process and stack I started is stopped (§9.7). The only repository files I changed are this one and the security test list. |
| Numbering | This round's findings start at **SR-24**. |
| Decision | **APPROVE FOR COMMIT** (branch only, never `main`). No finding blocks the commit. See §9.6. |

### 9.1 Findings (this round)

Severity scale as in §1.

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-24 | Low (records) | `docs/decisions/S01-ratified.md` (diff throughout, e.g. :203); `docs/evidence/S00_REVIEW.md:60`; `docs/evidence/S01_SECURITY_REVIEW.md:248,298` | **Agents rewrote frozen records.** The SR-20 records pass changed question labels in the owner's ratified record, in the signed S00 review, and in §1–§8 of this file (written and signed off by me). I read the diffs of `S01-ratified.md`, `HTTP_ERRORS.md`, the security list and the test plan. Every change I saw is a label change of the form `X` → `Q-nn (X)`. I found no change of meaning, no changed ruling and no changed asserted string or identifier. The kept literal labels are intentional and correct (`tests/gate_exclusions.toml` "(Q-9 N5, Q-10 edge 413)", the "SRQ-1" strings that the validator and `tests/ci/test_gate_exclusions.py` assert, the CI job name "ADR 1"). Two side effects: (a) my §8.1 SR-20 row now reads "Q-95 (Q-11a) and Q-96 (Q-14) … share numbers with … Q-11 … and Q-14", which only makes sense with the old labels; (b) the pass's own check reports 2 mapping mismatches, at lines 248 and 298 of this file (`Q-87 (Q-11..13)` written for a range). | The owner acknowledges in `S01_GATE.md` (or `S01-ratified.md` §8.5) that the records pass changed labels only. A frozen record should get an alias note, not an in-place edit. I leave §8 as it stands, and this row records how to read it. | Orchestrator → owner acknowledgement | no |
| SR-25 | Low (owner decision) | `.github/scripts/gitleaks_baseline.py:136,160-171`; `.gitleaks-baseline.json` | **The SR-23 hard-fail makes CI depend on a WIP branch.** Baseline commit `7ac2c2f` can be reached only from `claude/wip-stopped-agents-s01`, which exists locally and on `origin` today. If that branch is deleted, every `secret-scan` run fails ("not reachable from any ref"). The only repair would be an 11-entry baseline, which contradicts the owner's "exactly 12" (§8.4 Q-83 (ADR 1)). The fail-closed behaviour is correct. The dependency is an operational trap. | The owner either (a) keeps the branch, or tags `7ac2c2f` (for example `s01-history-baseline`) so that a ref keeps it reachable, or (b) rules that the baseline may shrink when its commit leaves history, with a recorded reviewer check. (a) is the restrictive option. | Platform → owner | no |
| SR-26 | Info | `tests/security/test_internal_error.py:97-98`; `tests/conftest.py:132`; `tests/throwaway/test_srq3_indirect_superuser.py` (markers 20/68); `tests/security/test_profile_safety.py:566,587`; `docs/evidence/S01_TEST_PLAN.md` §6.5 | **Marker mis-tags.** The SRQ-2 test is tagged `S01_SEC_60` and `S01_SEC_67`, and its control test is untagged. The SRQ-3 tests are tagged 20 and 68, and the tz tests are tagged 68. Under list v3 they are S01-SEC-89, 90 and 91. `MARKERS` covers only `range(1, 89)`. The test plan §6.5 still lists "SEC-36..38 (SEC-38 re-based)", but 38 is RETIRED and the tests carry 77. | Re-tag to 89/90/91, extend `MARKERS` to 92, and fix the §6.5 row. | QA | no |
| SR-27 | Info (O3) | `tests/revenueos_gate.py:191-226` | **Expiry detection of the exclusion is heuristic.** `context_problems` treats a `*DATABASE_URL` with **no** host as local, but libpq then uses `PGHOST`, which may be remote. It also does not read `hostaddr=` (for example `postgresql://localhost/db?hostaddr=<remote>` passes). A remote database reached through a loopback tunnel cannot be detected at all. The other markers (`G5_GATE.md`, `S≥02_GATE.md`, `infra/<non-local>`, `REVENUEOS_DEPLOYMENT_TARGET`, profile local/test only) are sound, and all are self-tested (11 cases). | Accepted as sufficient for S01 (ruling below), on two conditions: the human gate checklist in `S01_GATE.md` confirms that **no non-local deployment exists**, and `tests/gate_exclusions.toml` is deleted at the first non-local deployment. Optional hardening: treat a missing host as non-local unless it is a Unix socket, and read `hostaddr`. | Orchestrator / QA | no |
| SR-28 | Info | `tests/conftest.py:152-157` | In gate mode, `-p no:capture` gives `INTERNALERROR … no option named 'capture'` and exit 3, not the intended usage error (exit 4). It still fails closed: nothing runs. `--capture=sys` with a printed BLOCKED, and a raw `os.write` of BLOCKED to fd 1, both give `1 failed` (my probes). | Optional: catch the missing option and raise `UsageError`. | QA | no |
| SR-29 | Info (O5) | `.github/workflows/ci.yml:70` | The `static` job runs `pytest tests/ci tests/security/test_superuser_guard.py` without `REVENUEOS_ENV=test`. Those tests start no API, so nothing is refused or skipped today, but this contradicts Q-88 (BE-Q3) ("CI runs with `REVENUEOS_ENV=test`") and P18's CI check, as QA reported. | Set `REVENUEOS_ENV: test` on the job, and let `tests/ci/test_p18_ci_profile.py` check workflow jobs that run pytest. | Platform | no |

**Counts:** Low 2 (SR-24, SR-25), Info 4 (SR-26…29). **Nothing blocks the commit.**

### 9.2 Verification of the round's claims

| Claim | Verified how | Result |
|---|---|---|
| **SR-16** UTC comparison | `lifecycle._as_utc` converts both instants before subtracting. My probe used America/New_York across the DST change: true elapsed 7 d 1:30 → due `True`. CT-037f covers the same case. | **Met.** |
| **SR-17** cancel only once due, judged on `db_now` | `paused_budget_auto_cancel_due(entered_at, *, db_now)`; the old `now=` keyword is gone (a call with `now=` raises `TypeError`). Human resume after 30 days → refused with `auto_cancel_due`; at 6 days → allowed. CT-037d/e. | **Met.** |
| **Q-86 (Q-12) "Changed"** invalid previous state | My probes used a previous state of `None`, `RUNNING`, `paused` and `bogus`. In each case resume is refused, human cancel and the system auto-cancel are allowed, and `alert` is set for every actor. An agent is refused (`AGENT_NEVER_EXITS`). CT-037b/c. | **Met.** A goal can never be stuck. |
| `PausedBudgetExitDecision` has no truth value | `bool(decision)` raises `TypeError`; `__post_init__` refuses an `allowed` that contradicts `reason`. `can_exit_paused_budget` is a bool wrapper that drops the alert; its docstring says so and requires S04 code to call `decide_paused_budget_exit`, and no API code uses it. | **Met.** |
| `tzdata==2026.6` pinned | The installed version is 2026.6, and it is hash-pinned in `uv.lock`. The lock diff only adds `tzdata` as a contracts dependency. `uv lock --check` exit 0. With `PYTHONTZPATH` pointed at an empty directory, `Asia/Kolkata` still loads at +05:30 (no host zone files are used). | **Met.** |
| **Q-99 (SRQ-2)** 500 path | `fault_inject.py`: `unhandled_exception` raises `InjectedUnhandledError` carrying synthetic canaries (SQL, `/srv/revenueos/example-secrets/settings.py`, `api_key=example-*`). Gated by check 3 (test profile only). The `RequestContextMiddleware` catch-all returns `ErrorV1` `internal_error` and logs `exc_type` plus a `stack` of the last 6 frames as `basename:lineno:function`. The exception message is never logged. The QA test passed in R10. My log check of the main API shows 0 canaries, 0 `Traceback`. | **Met.** For the `stack` field, see the ruling in §9.5. |
| `spend_window_tz` startup check 6; `db_role` is now 7 | `assert_profile_safety` order: unknown_profile, inspector_url, fault_inject, synthetic_key, token_config, **spend_window_tz**, db_role. Boot probes (test profile, DB at port 1): `Asia/Kolkata`, `Etc/UTC` and `Asia/Calcutta` pass check 6 and then stop at `db_unavailable` (exit 4). Empty, padded, mis-cased, `localtime`, `Factory`, `posix/…`, traversal, absolute path, a POSIX TZ string and `"Asia/Kolkata\n"` → `profile_safety_refused:spend_window_tz` (exit 3); the value is not echoed. `production` + synthetic key + bad zone → `synthetic_key` first (order holds). `Asia`, `Asia/__init__`, `tzdata`, `zones` → `unknown_zone`. | **Met.** |
| **Q-101 (SRQ-4) / SR-18** NFKC + casefold + trim | `_norm` = NFKC(casefold(NFKC(v))).strip(). Staging probes with a fresh key: fullwidth synthetic issuer and a long-s (ſ) variant → `token_config` exit 3 (SR-18 closed). NBSP-padded and zero-width variants → config refusal exit 2. `prod-issuer` → passes, then `db_unavailable`. | **Met.** |
| **SR-23** history completeness | Preflight (shallow, promisor, grafts, replace refs, a baseline commit missing or unreachable) and filter (commit count outside 1..reachable, an unseen entry), with inherited `GIT_*` variables cleared. R5: real clone `4 ref(s), 24 reachable commit(s); 4 distinct baseline commit(s), all reachable`. Self-tests (c)–(f) `ok`. | **Met**, with SR-25. |
| **SEC-73** self-tests (iv), (v) | R5: self-test (a) reports the runtime-built `-not-a-secret` value; self-test (v): pinned key exit 0, a fresh Ed25519 key exit 1, a non-key file exit 1. Both run in a throwaway directory. | **Met.** |
| **SR-22** `make test-rotation` | R9: disposable tmpfs project, `PASS (60 checks)`, cleanup removed the project, and `infra/local/.env` was untouched (the tool's check and my own inode/mtime/size check agree). The tool exits 2 BLOCKED under `CI`/`GITHUB_ACTIONS` and is not wired into `ci.yml`. `opwin_bind` binds the operator-windows file to the container ID, and the audit ignores windows recorded for another container. | **Met locally.** CI coverage is an owner decision (§9.4). |
| **SR-15** | Code: `pytest_collectreport` turns a collection-time skip into a failure in gate mode; `-s`/`--capture=no` is a usage error (exit 4); BLOCKED is a structured signal (`report_blocked`); a `sessionfinish` backstop fails any run that counts a skip. Self-tests `test_sr15_*` passed in R10. My probes are in SR-28. | **Met.** |
| **Q-98 (SRQ-1)** named exclusion | `tests/gate_exclusions.toml` holds exactly the 3 N5 IDs. `RULED_EXCLUSIONS` is hard-coded to S01-SEC-80 and `test_n5_edge_413_is_error_v1`. Matching uses exact IDs. Collection is matched before deselection. The outcome must equal the exact recorded BLOCKED reason; a pass, any other reason or a failure fails the run. The file is invalid outside local/test or once an expiry marker exists. Self-tests (`tests/ci/test_gate_exclusions.py`): 42 cases passed in R10. R10 shows `EXCLUDED: 3`, `1119 passed, 3 excluded`. The FI run (R12) reports `EXCLUDED: 0`. | **Met.** See SR-27 and the O3 ruling. |
| **SR-21** | (a) Test plan §6.5 now says SEC-33 calls the real `verify_synthetic_token(token, *, now, config)` (read; matches the code). (b) `test_forced_429_is_labelled_forced_in_the_access_log` finds each forced 429 in the forced instance's access log by `x-request-id` with reason `forced_<code>`, and checks that the normal API log has none. It passed in R10. My R11: 0 × 429 on the normal API. | **Met.** |
| FI stack 5/5 | `tests/fixtures/fi_stack.sh` refuses `revenueos-local`, `revenueos-gate` and the reserved ports, uses its own named volume, removes only that volume and never runs `down -v`. R12: FI-001, FI-002, FI-003, DB outage, FI-010 restart persistence → **5/5 passed**, plus 4 SRQ-3 tests. `down`: containers 0, volume removed, `probe_roles_remaining=0`. The shared volumes were unchanged. | **Met** (§8.5 gate condition). |
| **Q-100 (SRQ-3)** | Chain `probe_app → probe_a → probe_b → probe_su` (NOLOGIN SUPERUSER, throwaway cluster only). Non-vacuity proven. `probe_app` → exactly one `db_role` refusal, exit 3, port never accepted. The control `probe_app_ctl` (chain broken before the superuser) is still refused. `probe_app_free` boots. The test refuses to run outside `revenueos-fi*`. R12: 4 passed. | **Met.** For the stricter rule, see the O2 ruling in §9.5. |
| tz boot rows, CT-033…038, SEC-81 additions | Read: `test_tz_unloadable_spend_window_zone_refused` (12 values × 3 profiles), `test_tz_asia_kolkata_boots`; CT-033/033b, CT-037…037f, CT-038/038b; `test_sr08_token_config_{cross_field,key_fingerprint,compatibility_form,audience_superstring,control_chars}_*`. R10: 36 + 4 tz, 48 + 12 + 9 + 1 SR-08 additions passed. Contracts suite `1195 passed` (R4). | **Met.** |
| Records pass (95 files) | I read the diffs of the four named documents and the kept-occurrence list (`verify_final.txt`). | Label-only; see SR-24. |

### 9.3 Reviewer runs (real summary lines)

| # | Command | Exit | Summary |
|---|---|---|---|
| R1 | `make lint` | 0 | `ruff 0.17.7` / `All checks passed!` |
| R2 | `make typecheck` | 0 | `mypy 2.4.1 (compiled: yes)` / `Success: no issues found in 46 source files` |
| R3 | `uv lock --check` | 0 | `Resolved 66 packages in 1ms` |
| R4 | `make test` (local stack; the persistence suite resets `revenueos_test`, as expected) | 0 | contracts `1195 passed`; persistence `150 passed in 23.75s`; apps/api `776 passed, 1 warning in 6.46s`; QA dev mode `528 passed, 603 skipped in 25.23s`; `make test: all suites passed` |
| R5 | `make scan-secrets` | 0 | `307 tracked + untracked-not-ignored file(s), docs/** included`, `no leaks found`; `history preflight: full clone (not shallow, not partial, no grafts or replace refs); 4 ref(s), 24 reachable commit(s); 4 distinct baseline commit(s), all reachable`; `24 commits scanned`, `leaks found: 12`, `12 baselined (by fingerprint), 0 new; 0 baseline entries not seen`; self-tests (a), (v), (b), (c), (d), (e), (f) `ok`; `secret-scan: PASS` |
| R7 | `make scan-deps` | 0 | `No known vulnerabilities found` (×2); `dependency-audit self-test: ok (12 jinja2 advisory line(s) reported)` |
| R8 | `make scan-pins` | 0 | `pin-check self-test: ok (expected 8 findings, got 8)`; `pin-check: 7 file(s) scanned, 0 finding(s)`; `superuser-use-audit self-test: 13/13 ok` |
| R9 | `make test-rotation` | 0 | disposable `revenueos-rotatetest-stcadabffc`; `rotation-selftest: PASS (60 checks)`; `cleanup: project … removed`; `infra/local/.env: untouched` |
| R10 | `make migrate DB=test && make seed DB=test && make inspector`; API on 127.0.0.1:8000 (`run-with-env.sh --db test --profile test --dsns app`); then **full QA suite in gate mode**: `run-with-env.sh --db test --profile test --dsns app,inspector,migration -- tests/fixtures/create_probe_roles.sh --run -- tests/fixtures/qa_gate_env.sh --seed-env … --api-url http://127.0.0.1:8000 --api-log <log> --api-pid <pid> -- tests/.venv/bin/pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA -q` | 0 | startup `startup checks passed`, profile `test`, `spend_window_tz` `Asia/Kolkata`. **`1119 passed, 3 excluded in 228.43s (0:03:48)`**; `EXCLUDED: 3` = `test_n5_edge_413_is_error_v1[content-length]`, `[chunked]`, `[chunked-lying-content-length]`; 0 failed, 0 errors, 0 skipped; `probe-role teardown: probe_roles_remaining=0` |
| R11 | Main API log hygiene (1344 lines) | — | every line is JSON; 0 matches for `eyJ`, `postgresql://`, `Bearer`, `password`, `Traceback`, `SELECT`, `example-srq2`. Statuses: 200, 202, 401, 403, 404, 405, 409, 413, 415, 422, and one 503 (`reason lock_timeout`, SEC-49). **No 429 and no 500** on the normal API |
| R12 | `tests/fixtures/fi_stack.sh up`; `… run -- tests/.venv/bin/pytest tests/failure_injection tests/throwaway -rA`; `… down` | 0 / 0 / 0 | up: throwaway `revenueos-fi` (API and faulty API on loopback ports); run: **`9 passed in 21.49s`** (FI-001, FI-002, FI-003, DB outage → 503 without leak, FI-010 restart persistence, 4 × SRQ-3), `EXCLUDED: 0`; down: `probe_roles_remaining=0`, `containers=0, volume revenueos-fi_pgdata present=0` |
| R13 | `make gate-a07`, then `make gate-down` | 0 / 0 | `14 passed in 6.23s`; `superuser-use-audit: 1409 log line(s) parsed, 320 connection(s) received, 21 revenueos_app TCP session(s), 0 violation(s)`; `operator sessions … 7 (init 4, inspector 3); init marker seen`; `RESULT: PASS`. Gate container and network removed |
| R14 | Boot probes (`spend_window_tz`, NFKC) and contract probes | — | as in §9.2 |
| R15 | SR-15 child-pytest probes in gate mode | — | `-p no:capture` → INTERNALERROR, exit 3 (SR-28); `--capture=sys` + printed BLOCKED → `1 failed`; raw `os.write` of BLOCKED to fd 1 → `1 failed` |

After every run: `docker ps` shows only `revenueos-local-postgres-1`. The volumes are unchanged (`revenueos_gate_pgdata`, `revenueos_local_pgdata`, `revenueos_local_temporal`). No API process is left.

**Not reproduced (BLOCKED, never PASS), with alternative:** the upstream verification of the pinned action SHAs (no network use; the format check is in R8, as in §5). The CI runner itself (`make test-rotation` exits BLOCKED there by design): the alternative is R9 locally.

### 9.4 Condition re-check

| Item | Status | Evidence |
|---|---|---|
| **SR-15** (collection skip, `-s`) | **CLOSED** | §9.2; R10; R15 (SR-28 is cosmetic) |
| **SR-16** | **CLOSED** | `_as_utc`; CT-037f; my DST probe |
| **SR-17** | **CLOSED** (§8.5 ruling implemented) | `db_now`; CT-037d/e; my probes |
| **SR-18** | **CLOSED** | NFKC probes (§9.2) |
| **SR-19** | **CLOSED** by list v3 (this round, reviewer-owned) | statuses re-verified against the code; SEC-73 (4) wording; SEC-81 (11)–(14); new rows 89–92; header contract 0.3.2 |
| **SR-20** | **CLOSED** (§8.5 renumber) | `ADR_QUESTIONS.md` is the only register (Q-33…Q-101, alias table, next free Q-102); SR-24 records the side effects |
| **SR-21** | **CLOSED** | (a) test plan text corrected; (b) access-log label check, R10 |
| **SR-22** | (a) **CLOSED** locally (R9); (b) **CLOSED** (`opwin_bind`). CI coverage: **owner decision**: the tool refuses to run in CI by design, so CI can only report BLOCKED. I recommend accepting local-only evidence, recorded per gate. | R9 |
| **SR-23** | **CLOSED**, with SR-25 (owner decision) | R5: preflight and self-tests (c)–(f) |
| §8.5 **Q-98 (SRQ-1)** exclusion | **Implemented as ruled** | exact IDs, EXCLUDED never passed, SEC-79 compensating control (passed in R10), expiry markers, every other BLOCKED still fails (`test_unlisted_blocked_still_fails`, R10) |
| §8.5 **SR-17** | **Implemented** | above |
| §8.5 **Q-96 (Q-14)** routing first, no body byte read | **Implemented** (verified in §8.2; unchanged); documented in `HTTP_ERRORS.md` | API unit test `test_405_reads_no_body_byte`; R10 routing rows |
| §8.5 **Q-95 (Q-11a)** zero estimate refused | **Implemented** (§8.2, R18 of §8.3; unchanged) | contracts suite R4 |
| §8.5 **Q-86 (Q-12) details** | **Implemented** | §9.2 |
| §8.5 **Q-99 (SRQ-2)** | **Implemented** | `test_internal_error.py`, R10 |
| §8.5 **Q-100 (SRQ-3)** | **Implemented** | R12 |
| §8.5 **Q-101 (SRQ-4)** | **Implemented** | §9.2 |
| §8.5 **tzdata** | **Implemented** | pin + check 6 + tz rows + CT-038 |
| §8.5 **SR-20** | **Implemented** | see SR-20 above |
| §8.5 gate condition: FI **5/5** on a throwaway Postgres with persistent storage | **Met** in R12 (named volume `revenueos-fi_pgdata`, never the local or gate stacks) | R12 |
| §8.5 gate condition: SR-15, SR-19, SR-21 closed | **Met** | above |
| §8.5 local `.env` | **Owner action pending** (the owner is rotating). Not checked in this round. The tool is verified (R9). | — |
| §5.1(1) A-07 gate | **Met** in R13 (`RESULT: PASS`) | R13 |
| §5.1(3) A-01/A-03/A-06/A-07 e2e | **Met** in R10/R13 (SEC-08, 10–13, 39–42, 58 and the boot matrix pass; 90 in R12) | R10, R12, R13 |
| §5.1(4) superuser use | **Met** (0 violations, R13) | R13 |
| §5.1 CI scanner (A-04) | **Met** (R5) | R5 |

### 9.5 Rulings

| Question | Ruling |
|---|---|
| Q-99 (SRQ-2): is the server-side `stack` log field acceptable? | **Accepted.** It holds at most 6 frames of `basename:lineno:function`. It never includes the exception message, directories, locals or arguments, and it never reaches a response. It is diagnostic data for operators; Q-99 forbids tracebacks, SQL and paths in the **response**. Condition: no exception message, `repr()` or `str()` of an exception may ever be added to a log record (the SRQ-2 test enforces this for the canaries). |
| O2: the API refuses **any** role membership of the APP role, which is stricter than "member of a superuser or BYPASSRLS" | **Accepted** as the restrictive default (AGENTS.md). The ruling says "startup must refuse". A stricter refusal meets it and removes the transitive-path analysis from the trust base. One `db_role` stderr line with no reason code is acceptable. |
| O3: is the invalidation of the Q-98 (SRQ-1) exclusion strong enough? | **Accepted for S01**, with the SR-27 conditions: the human gate checklist confirms that no non-local deployment exists, and the exclusion file is deleted at the first non-local deployment. The file only works under local/test, for 3 exact IDs with one exact reason, so its blast radius is one N5 property, and that property is compensated by SEC-79. |
| `probe_su` on the throwaway stack | **Accepted.** While the throwaway stack is up, `probe_app` can `SET ROLE` to a superuser. The stack is loopback-only, uses throwaway credentials, refuses the shared project names, and is torn down with `probe_roles_remaining=0` and its volume removed (R12). |
| `FORCED_LABEL` text changed by the records pass | **No effect.** It is recorded as a junit property and never asserted. The behavioural label check is SR-21(b). |

### 9.6 Decision

**APPROVE FOR COMMIT** of the current uncommitted tree on `claude/loving-feynman-dqvv4d` (not `main`). No finding blocks the commit. Contracts 0.3.2, the SRQ-2 500 path, the `spend_window_tz` check, the NFKC normalisation, SR-23, the SEC-73 self-tests, `make test-rotation`, the SR-15 hooks, the Q-98 (SRQ-1) exclusion and the throwaway FI stack were all reproduced or read and probed. QA's gate result was reproduced exactly: `1119 passed, 3 excluded` (R10) and FI `9 passed` (R12).

**S01 gate conditions (§5.1 + §8.5): MET on the working tree, pending two things.** First, a rerun on the **committed SHA**: R10, R12 and R13, recorded in `docs/evidence/S01_GATE.md`. Second, **human sign-off**, which must include the owner's acknowledgement of SR-24, the SR-27 checklist line ("no non-local deployment exists"), the owner's decisions on SR-25 and on CI coverage for SR-22, and the owner's confirmation that the local `.env` rotation is done. This is not an S01 pass: no stage advances without `S01_GATE.md` and the human gate (AGENTS.md).

Before the gate (should, not must): QA re-tags 89/90/91 and fixes the §6.5 row (SR-26); Platform sets `REVENUEOS_ENV=test` on the `static` job (SR-29). Optional: SR-27 hardening, SR-28.

### 9.7 Cleanup

I stopped the API I started on :8000 (`no api process`, port free). `make gate-down` removed the gate container and network. `fi_stack.sh down` removed the `revenueos-fi` containers, network and volume, and dropped the probe roles. The disposable rotation project removed itself (R9). Only the pre-existing `revenueos-local-postgres-1` is running, and the Docker volumes are as before. The local `revenueos_test` database was reset and re-migrated by `make test`, R10 and the make targets, as in earlier rounds. Ignored build output under `build/` was written by the make targets and the stack scripts. Nothing was committed.

---

## 10. SR-24 condition check (2026-12-12)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer. I did not write the SR-20 rewrite, its script (`rewrite_qids.py`) or its logs, and I treated them as claims only. |
| Condition | `S01-ratified.md` §8.6, SR-24 row: the rewrite of frozen records is acknowledged once, **on condition that the security reviewer's diff shows only question-ID tokens changed**. |
| Scope | `git diff 97f659c 98d0a8a` (the rewrite commit and its parent), restricted to frozen records as §8.6 defines them. Later commits `c658388` and `d283e6e` change no frozen line: `S01-ratified.md` gains only the appended §8.6 (+14/−0). |
| Alias source | `docs/architecture/ADR_QUESTIONS.md` at `98d0a8a`: the alias table, its scope rules, "Labels used for more than one question", and special cases S1–S7. |
| Method | A checker I wrote, in my session scratchpad, not committed: `sr24/check_sr24.py`, with negative tests in `sr24/test_check_sr24.py` and the run log in `sr24/sr24_run.log`. Lines are paired with `difflib`; any inserted or deleted line, or any replace block of unequal size, is non-token. Each new line is turned into a pattern for the old line: `Q-nn (X)` → `X`, an inserted suffix ` (Q-nn)` → nothing, and a bare `Q-nn` → one bare old label that maps to `Q-nn` in that file, or `Q-nn` itself. Everything else must match byte for byte (`re.fullmatch`). Then every inserted ID is checked against the scope rule for that file and that line (S00 vs S01 `ADR-Qn`, kept `Q-10`…`Q-14`, the REV-20 range S1, and the SR-20 row S2). A register qualifier dropped together with a label (e.g. `contracts Q-4` → bare `Q-52`) counts as **non-token**. |
| Checker self-test | 18/18 cases pass (`failures: 0`). Positive cases: the wrap form, a bare second mention, a bold wrap, the S4 suffix form, a wrapped qualifier, and S00 scope. Negative cases, all detected: wrong ID for scope (both directions), a wrong bare ID, reworded text, punctuation changed outside the wrapper, a changed label, moved text, a dropped qualifier, a label merged into an existing parenthesis, appended prose, an ID inserted in the REV-20 range, and a kept `Q-11` rewritten in `S00_REVIEW.md`. |

### 10.1 Frozen-record classification (files changed by `97f659c..98d0a8a`)

| File | Class | Reason |
|---|---|---|
| `docs/decisions/S01-ratified.md` (all of §1–§8.5; §8.6 did not exist yet) | **Frozen** | Ratified decision record; it grows only by appended dated sections. |
| `docs/evidence/S00_REVIEW.md` | **Frozen** | Issued S00 review and gate evidence. |
| `docs/evidence/S01_SECURITY_REVIEW.md` §1–§8 (old lines 1–349) | **Frozen** | Issued review sections. §9 (new lines 350–476) was written in this round and is excluded. The diff is 65 changed lines in 1–349 plus a pure insertion at 350–476. |
| `docs/product/UX_CONTRACT.md` | **Frozen** | S00 deliverable (`22b4557`), not edited since. |
| `docs/security/THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md` | **Frozen** | S00 security deliverables (`2e36c93`), not edited since. |
| `docs/architecture/DEPLOYMENT_PROFILES.md` | **Frozen** (restrictive default) | S00 platform deliverable (`33ed92e`). It was amended once in S01 (`b4fcd36`), but it is still an S00 deliverable under `docs/architecture`. |
| `docs/evidence/S01_TEST_PLAN.md` | Not frozen (**classification question for the owner**) | Created in S00 (`8503dbe`), but it is QA's living S01 plan and run log, amended in every S01 round (`acbfb6a`, `b4fcd36`, `3304707`, `98d0a8a`). It is not a decision, a gate or an issued review. If the owner rules it frozen, see §10.4. |
| `docs/contracts/*` (README, HTTP_ERRORS, STATE_MACHINES, schemas) | Not frozen | Versioned contracts (v0.3.2 in this round), amended under the decision record (§6, §8.x). They are not a ratified record or gate. |
| `docs/architecture/A07_RLS_DESIGN.md`, `API_DESIGN.md` | Not frozen | S01 design documents (`b817182`, `b4fcd36`), not S00 deliverables. |
| `docs/architecture/ADR_QUESTIONS.md` | Not frozen | The register that §8.5 and §8.6 designate to change. |
| `docs/security/S01_SECURITY_TEST_LIST.md` | Not frozen | Living S01 security test list (v3 in this round). |

These frozen records were **unchanged** in `97f659c..98d0a8a` (`git diff --name-only` is empty for them): `C4.md`, `adr-001`…`adr-008`, `MIGRATION_FROM_V1_1.md`, `PRODUCT_CHARTER.md`, `GLOSSARY.md`, `wireframes/*`, `CAPABILITY_POLICY.md`, `S00_GATE.md`, `S00_EXECUTION_PLAN.md`. For every changed frozen file, the line count, the final newline and the absence of CR are the same before and after.

### 10.2 Per-file result (frozen records)

| File | Lines changed | Proven token-only | Non-token | Net `Q-nn` tokens inserted | Mapping mismatches |
|---|---|---|---|---|---|
| `docs/decisions/S01-ratified.md` | 28 | 26 | **2** (:223, :224) | 33 | 0 |
| `docs/evidence/S00_REVIEW.md` | 21 | 20 | **1** (:60) | 37 | 0 |
| `docs/evidence/S01_SECURITY_REVIEW.md` §1–§8 | 65 | 65 | 0 | 97 | 0 |
| `docs/product/UX_CONTRACT.md` | 16 | 16 | 0 | 16 | 0 |
| `docs/security/THREAT_MODEL.md` | 12 | 12 | 0 | 14 | 0 |
| `docs/security/ADVERSARIAL_TESTS.md` | 5 | 5 | 0 | 5 | 0 |
| `docs/security/PRIVACY_DATA_MAP.md` | 1 | 1 | 0 | 1 | 0 |
| `docs/architecture/DEPLOYMENT_PROFILES.md` | 6 | 6 | 0 | 6 | 0 |
| **Total** | **154** | **151** | **3** | **209** | **0** |

The line totals match `git diff --numstat`: 56, 42, 2×65 + 127 inserted, 32, 24, 10, 2 and 12.

### 10.3 Non-token lines (old `97f659c` vs new `98d0a8a`)

| # | File:line | Old | New | What changed beyond ID tokens | Minimal restoration (token-only form) |
|---|---|---|---|---|---|
| N-1 | `docs/decisions/S01-ratified.md:223` (§8.5) | `\| **Q-14 (contracts label): routing first** \|` | `\| **Q-96 (Q-14, contracts label): routing first** \|` | The owner's own parenthesis `(contracts label)` was dissolved. The label was moved inside it and a comma was added. This changes punctuation outside the ID wrapper in an owner ruling. The ID itself is correct (contracts `Q-14` → Q-96). | `\| **Q-96 (Q-14) (contracts label): routing first** \|`, or revert to the old line. The checker proves the first form token-only. |
| N-2 | `docs/decisions/S01-ratified.md:224` (§8.5) | `\| **Q-11a (contracts label): zero estimate** \|` | `\| **Q-95 (Q-11a, contracts label): zero estimate** \|` | Same as N-1. The ID is correct (`Q-11a` → Q-95). | `\| **Q-95 (Q-11a) (contracts label): zero estimate** \|`, or revert. Proven token-only. |
| N-3 | `docs/evidence/S00_REVIEW.md:60` (REV-20, signed S00 review) | ``… ADR-PLAT-01..04, OPEN-01..12. UX `OD-1` collides …`` | ``… ADR-PLAT-01..04, OPEN-01..12 (permanent IDs: `ADR_QUESTIONS.md`). UX `OD-1` collides …`` | Prose was appended to a signed review finding. No ID token is involved. Special case S1 in `ADR_QUESTIONS.md` calls this "optional", but an agent-written alias table cannot widen the owner's token-only condition. | Delete the text ``(permanent IDs: `ADR_QUESTIONS.md`)`` and the space before it, so the line reads `… ADR-PLAT-01..04, OPEN-01..12. UX …` again, which is byte-identical to `97f659c`. |

No other non-token change exists in any frozen record. There are no reworded sentences, no moved text, no changed labels and no added or removed lines. The 3 lines above are all of it.

### 10.4 Mapping check and notes

- **All inserted IDs in the frozen records map correctly** under the file's scope rule: 0 mismatches. That includes the S00 meaning of `ADR-Q1`…`ADR-Q9` in the four S00 security files (e.g. `ADR-Q1` → Q-02, `ADR-Q4` → Q-46, `ADR-Q8` → Q-49) and the S01 meaning elsewhere (`ADR-Q2` → Q-61, `ADR-Q6` → Q-65 in `S01-ratified.md` and `DEPLOYMENT_PROFILES.md`). Inside the wrappers, the IDs in N-1 and N-2 are also correct.
- The kept labels are respected. `Q-10`, `Q-11` and `Q-13` in `S00_REVIEW.md` stay as they are, and no ID was inserted in the REV-20 range (S1).
- **SR-24(b) is resolved as a false positive** of the rewrite agent's own check. `Q-85 … Q-87 (Q-11..13)` (:248) and `(Q-85/Q-86/Q-87 (Q-11/12/13))` (:298) map each element correctly (S2 and S3). The agent's `verify_final.txt` compared only the last ID of the range.
- In the SR-20 row (:248), the hand annotation `"ADR question Q-14" (Q-96)` agrees with the sources that row cites. In `errors.py:9,101,114` at `3304707`, "ADR question Q-14" is the contracts routing question, which is Q-96. The finding still reads as intended, because it calls the old phrase ambiguous.
- SR-24's statement "every change I saw is of the form `X` → `Q-nn (X)`" was based on reading, not on a mechanical check. That check now finds N-1…N-3, so the statement was incomplete.
- Non-frozen files, for information only, since their diffs mix in this round's legitimate content work: `S01_TEST_PLAN.md` has 92 changed lines, 28 proven token-only and 19 non-token blocks (QA status, runs R25–R32, the §7.1 run script, the Q-93 (Q14) resolution). If the owner rules this file frozen, those blocks are content edits, not ID rewrites, and need their own ruling. `A07_RLS_DESIGN.md`: 17/17 token-only. The contracts, `API_DESIGN.md` and the security list carry v0.3.2 and §8.5 content changes. The checker does not encode `Q9`'s two meanings in `S01_TEST_PLAN.md` (one `Q-79 (Q9)` is unresolved there), and this affects no frozen file.

### 10.5 Verdict

**CONDITION NOT MET.** In the frozen records, 151 of 154 changed lines are proven ID-token-only, and every inserted ID maps correctly. **Three lines changed more than ID tokens:** N-1 and N-2 (`S01-ratified.md:223,224`, the parentheses of the owner's §8.5 ruling were restructured) and N-3 (`S00_REVIEW.md:60`, prose appended to the signed review).

The restorations are the ones in §10.3: two token-only re-wraps and one deletion. Since §8.6 now says frozen records are never edited, **I did not apply them, and no one should until the owner chooses one of two options**. (a) Authorise those three restorations as the single remaining edit under SR-24; I will re-run the checker on the result. (b) Accept N-1…N-3 explicitly in an appended dated section of `S01-ratified.md`. Until then the SR-24 acknowledgement in §8.6 does not take effect, and the human gate (`S01_GATE.md` §7) should not count it as satisfied. This does not affect any security property or test result. All three lines are presentation-only, and no ruling's meaning changed.

---

## 11. CI-parity round review (step 4, pre-commit, 2026-12-12, 17:51–18:07Z)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer. I implemented none of the reviewed files (D-07, A-14). In this round I wrote no implementation or test code. The only repository change I made is this appended section. |
| Scope | The uncommitted tree over HEAD `d283e6e` on `claude/loving-feynman-dqvv4d`. Modified: `.github/workflows/ci.yml`, `Makefile`, `docs/architecture/ADR_QUESTIONS.md`, `docs/evidence/S01_TEST_PLAN.md`, `tests/README.md`, `tests/ci/test_fi_stack_refusals.py`, `tests/ci/test_gate_exclusions.py`, `tests/ci/test_p18_ci_profile.py`, `tests/fixtures/create_probe_roles.sh`, `tests/fixtures/fi_stack.sh`. Untracked: `infra/local/gate-s01.sh`, `infra/local/gate-fi.sh`, `tests/ci/check_gate_report.py`, `tests/ci/test_gate_report.py`. `docs/evidence/S01_SECURITY_REVIEW.md` §10 (mine, uncommitted) is outside the scope and was left as is. |
| Binding sources | `AGENTS.md` (frozen-records rule), `S01-ratified.md` §5.1, §8.4–§8.6, `S01_GATE.md` (G1–G6 on `98d0a8a`), §9 and §10 of this file. |
| Method | I ran every command in §11.3 myself. Summary lines are copied from real output, and the logs are in my session scratchpad (not committed). I did not stop `revenueos-local-postgres-1`. I did not start `dockerd`, because the daemon was already running. Every stack and process I started is stopped (§11.7). |
| Numbering | This round's findings start at **SR-30**. |
| Decision | **APPROVE FOR COMMIT** (branch only, never `main`). No finding blocks the commit. SR-30 and SR-31 are conditions on the **S01 gate record** (§11.6), not on this commit. |

### 11.1 Findings (this round)

Severity scale as in §1.

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-30 | Low | `tests/ci/check_gate_report.py:113-170` (`check_s01`; the only floor is `res.passed == 0` at :152) | **The s01 result check has no completeness floor, so the compensating control is not bound to the run that uses the exclusion.** The check proves that nothing is failed, errored or skipped beyond the three EXCLUDED ids. It does not prove that any given test ran. Probe P9 (§11.3) removed all 14 testcases of the S01-SEC-79 compensating control (`tests/security/test_input_limits.py`, `test_row1b_413_streaming`, `test_row1_413_beats_415`, `test_n2_413_beats_401`) from a copy of the real JUnit and set the log count to match (`1234 passed, 3 excluded`). The checker returned **exit 0, `OK`**. A module dropped by a future `collect_ignore`, `--ignore` or rename would go through the same way. In the real runs the SEC-79 rows passed (`test_limit_counts_bytes_read` 1, `test_row1b_413_streaming` 2, `test_row1_413_beats_415` 1, `test_n2_413_beats_401` 1 `PASSED` lines). `fi` mode already has `--require-module`. | In s01 mode, require that every test named in each entry's `compensating_control` is present and passed (parse the `tests/…py::name` references; a bare `::name` belongs to the preceding module). Also add `--require-module` for each `tests/` subdirectory in the run, or a recorded minimum passed count per gate. Negative self-tests go in `test_gate_report.py`. | QA | no (gate-record condition, §11.6) |
| SR-31 | Low (evidence binding) | `.github/workflows/ci.yml:28-33` (`pull_request` trigger); `infra/local/gate-s01.sh:73` (`commit:` line) | **The hosted run must be bound to the reviewed commit.** (a) On `pull_request`, GitHub tests the merge ref `refs/pull/N/merge`, so the `commit:` line will print the merge SHA, not the branch commit. (b) `git ls-remote --heads origin` today lists only `claude/loving-feynman-dqvv4d` and `claude/wip-stopped-agents-s01`. There is **no `main`** to open the §8.6 draft PR against. (c) The run link can only be added in a later commit (X+1) than the commit it tests (X). | The owner creates `main` at an **ancestor** of the reviewed commit (for example the signed S00 commit), so the merge tree equals the head tree. No agent creates or merges into `main`. The appended `S01_GATE.md` section records the run URL, the PR **head SHA** (it must equal the commit reviewed here), the merge SHA from the `commit:` line, and the per-job results. Commit X+1 must change only appended lines in `S01_GATE.md`. I check that diff before the owner signs. | Orchestrator → owner | no (gate-record condition, §11.6) |
| SR-32 | Info (ruling) | `tests/fixtures/fi_stack.sh:84-89`; `.github/workflows/ci.yml:222-246` | **The CI allowance reads environment variables that the workflow author controls.** Any `run:` step can export `RUNNER_ENVIRONMENT=github-hosted`, and an author can also simply edit the script, so this is an accident guard and not a security boundary. That is acceptable, and the residual risk is bounded (ruling in §11.5). | No code change. Any future change of `runs-on` for `gate-fi` or `gate-s01` (self-hosted, a custom label or a larger-runner group), and any change to the four-condition check, needs security review. | Platform (review rule) | no |
| SR-33 | Info | `tests/fixtures/create_probe_roles.sh:78-97,156,164,180`; `infra/local/gate-s01.sh:72,109,133,148-151`; `infra/local/audit_pg_connections.py:127,167` | **SR-12 windows are not widened (verified), with two notes.** Each probe window runs from a container-clock read immediately before the single `compose exec` of the create or drop step to a read immediately after it. The test run (CMD) lies between the two windows and is not covered. The variable is unset before CMD. My CI-context run: `probe-create` 17:53:35.529–.795Z, then the 4-minute suite, then `probe-drop` 17:57:46.902–47.252Z. The only widening is the pre-existing ±1000 ms audit slack. (a) The audit labels a session by the **first** window within that slack. The inspector and probe-create windows are about 0.8 s apart, so the per-label counts depend on timing: the CI-context run shows `inspector 5, probe-drop 2`, the local run shows `inspector 3, probe-create 2, probe-drop 2`, and both total 11. Per-label counts are therefore not evidence; only the total and `0 violation(s)` are. (b) `gate-s01.sh` does not check, before step 8, that the windows file holds exactly the three expected lines. The path is predictable and writable by the user that runs the tests. | Optional hardening. Before the audit, assert exactly three lines (`inspector`, `probe-create`, `probe-drop`), each under a short maximum duration. Label a session by the window that contains it before applying the slack. | Platform / QA | no |
| SR-34 | Info (records) | `docs/evidence/S01_TEST_PLAN.md:375` (R39), :370 (R34) | R39 gives `tests/ci` as `363 passed`. My run gives `366 passed` (366 collected), and 366 + 13 (`test_superuser_guard.py`) = 379, which matches R39's own static-job count. R34's per-label operator-session breakdown depends on timing (SR-33(a)). | Correct the count in a new appended row (R41 or later) rather than editing R39, as long as the test plan's frozen status is undecided (§10.1). | QA | no |

**Counts:** Low 2 (SR-30, SR-31), Info 3 (SR-32…SR-34). **Nothing blocks the commit.**

### 11.2 Verification of the round's claims

| # | Claim | Verified how | Result |
|---|---|---|---|
| 1 | `make gate-s01`: local G1–G3 on the gate stack (port 55433, tmpfs); API on `127.0.0.1:58000`; gate-mode suite with JUnit; `check_gate_report.py` fails unless exactly the 3 toml ids are skipped with an `EXCLUDED …` message and nothing else is skipped, failed or errored | Read `gate-s01.sh` (steps 0–9; `compose down` without `-v` first; `RUN` = `run-with-env.sh --stack gate --db test --profile test`; port checked as numeric and free; API stopped from the EXIT trap). Ran it twice (R2, R3). Tampering probes P1–P9 (R4). | **Met**, with SR-30. P1–P8 all fail as they should. |
| 2 | `make gate-fi`: G4 through `fi_stack.sh` | Read `gate-fi.sh`. Teardown runs only if `up` passed its refusals (`started()`). `down` never uses `-v`. Only the API logs are copied, never the stack's credential file. Ran it locally (R5) and in the GitHub-hosted context (R6). Artifacts contain 0 matches for `eyJ`, `postgresql://`, `Bearer ` or `password`. | **Met.** |
| 3 | `fi_stack.sh` CI guard: `GITHUB_ACTIONS=true` + `RUNNER_ENVIRONMENT=github-hosted` + `REVENUEOS_FI_ALLOW_CI=1` + project exactly `revenueos-fi` | Read `fi_stack.sh:84-89`. A run counts as CI when `CI` **or** `GITHUB_ACTIONS` is non-empty, which is stricter than the old `CI == true`. The other refusals (shared projects and ports, profile local/test) still come first or apply as well. Real-Docker refusal probes (R7): 10/10 refused with exit 2, the container list was identical before and after, and no `build/fi/` state was created. `tests/ci/test_fi_stack_refusals.py` covers the same cases with a fake `docker`. | **Met. Acceptable**, residual risk bounded (SR-32, §11.5). |
| 4 | `create_probe_roles.sh` records the operator windows when `REVENUEOS_OPERATOR_WINDOWS_FILE` is set, and SR-12 is not widened | Read the code: the windows cover the create and drop steps only, and the variable is unset before CMD. Windows recorded in R2 (see SR-33). The audit gave `0 violation(s)` in R2 and R3. | **Met** (SR-33 notes). |
| 5 | `ci.yml`: new jobs `gate-s01` and `gate-fi`; `static` sets `REVENUEOS_ENV=test`, name unchanged; SHA pins, `contents: read`, no secrets, opt-in scoped to one step | Diff read. Job ids and names compared with `HEAD`: the only change is +2 jobs, and `static` is still `lint, typecheck, pin-check, CI rows`. The diff has no `-` line. The action SHAs are the same three as at `HEAD` (checkout `3d3c42e…`, setup-uv `36300ba…`, upload-artifact `cf430e0…`). Workflow-level `permissions: contents: read`; `persist-credentials: false`; no `secrets.` reference. `REVENUEOS_FI_ALLOW_CI: "1"` is set only in the env of the `make gate-fi` step (:244-246). The `gate-down` step runs on `always()`. Artifacts are synthetic logs only. actionlint exit 0 (R1). The static-job command with the CI variables: `379 passed` (R1). | **Met.** |
| 6 | `tests/revenueos_gate.py` unchanged. New CI-context tests. A GitHub-hosted loopback run keeps the exclusion valid, and the exclusion cannot hide another failure | `git status` shows `revenueos_gate.py`, `conftest.py` and `gate_exclusions.toml` unmodified. No gate-path file branches on `CI`, `GITHUB_ACTIONS` or `RUNNER_ENVIRONMENT` (grep of `conftest.py`, `qa_gate_env.sh`, `run-with-env.sh`, `create_probe_roles.sh`, `revenueos_testlib.py`; `gate-s01.sh` only prints them). R2 with the CI variables exported: `EXCLUDED: 3`, no `INVALID`, `RESULT: PASS`. Abuse: `RULED_EXCLUSIONS` limits entries to `test_n5_edge_413_is_error_v1[...]`, and the conftest requires the exact BLOCKED reason. The checker fails a relabelled pass (P1), a 4th skip carrying a forged EXCLUDED message (P2), a summary without "excluded" (P3), a 4th id in the log (P4), exclusions recorded as failures (P5), an extra skipped part (P6), another BLOCKED reason (P7) and a duplicate id (P8). | **Met.** The exclusion cannot hide a failure, error or skip. It also does not prove completeness (SR-30). |
| 7 | `ADR_QUESTIONS.md`: append-only `OD-` section, Q-102…Q-123, two charter labels mapped to Q-27 and Q-30; no frozen document edited | `git diff --numstat`: `114 0`, a single hunk after line 304. `git grep` at `HEAD` finds no prior use of Q-102…Q-123 as an ID, only the "next free Q-102" mentions. The Q-27 and Q-30 rows at `HEAD` already name `OD-06` and `OD-14`, so those aliases are well founded. I spot-checked the charter `OD-01`…`OD-09` and UX `OD-1`…`OD-10` line numbers against the files. The section supersedes the old notes by appending; the rows above it are untouched. The modified files include no frozen record (`S01-ratified.md`, `S00_*`, `S01_GATE.md`, `docs/evidence/s01_gate_98d0a8a/`, S00 deliverables), and §1–§10 of this file are unchanged. | **Met.** |
| 8 | `S01_TEST_PLAN.md` append-only (R34–R40, §12). `tests/README.md` 3 changed lines | Test plan: `32 0`. Rows R34–R40 are inserted after R33 inside the §9 run table, and §12 is appended at the end. No existing line changed. README: `47 3`. The 3 changed lines are the `ci/`, `fixtures/fi_stack.sh` and `fixtures/create_probe_roles.sh` rows. Each keeps its old text and adds the new behaviour, and each matches the code and my probes. The rest is a new "Gate runs" subsection. | **Met** (SR-34 for one count). |

### 11.3 Reviewer runs (real summary lines)

| # | Command | Exit | Summary |
|---|---|---|---|
| R1 | `make lint`; `make scan-pins`; `make scan-secrets`; `.tools/bin/actionlint` (1.7.12); `tests/.venv/bin/pytest tests/ci -q`; static-job command `REVENUEOS_ENV=test CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted tests/.venv/bin/pytest tests/ci tests/security/test_superuser_guard.py -rA` | 0 / 0 / 0 / 0 / 0 / 0 | `All checks passed!`; `pin-check self-test: ok (expected 8 findings, got 8)`, `pin-check: 9 file(s) scanned, 0 finding(s)`, `superuser-use-audit self-test: 13/13 ok`; `27 commits scanned`, `12 baselined (by fingerprint), 0 new`, `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`; actionlint no output; **`366 passed in 20.40s`**; **`379 passed in 22.48s`**, 0 SKIPPED/FAILED/ERROR lines |
| R2 | `export CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted; make gate-s01`, then `make gate-down` | 0 / 0 | `commit: d283e6e…` (+ uncommitted tree); `context: CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted`; `EXCLUDED: 3` (the three N5 ids); **`1248 passed, 1 warning, 3 excluded in 250.34s`**; `probe_roles_remaining=0`; `superuser-use-audit: 14196 log line(s) parsed, 3529 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`; `check-gate-report [s01]: OK: 1248 passed, 3 EXCLUDED (exactly the 3 ids of tests/gate_exclusions.toml), 0 failed, 0 errors, 0 skipped`; exclusion file `sha256=7a3c66e9e1e6125071c1130fa390de3c0d99dcd74727825631b7ef2387433208`; `RESULT: PASS` (261 s). Artifacts: 0 × `eyJ` / `postgresql://` / `Bearer ` / `password` in the pytest log, the JUnit, `api.log` and `postgres.log` |
| R3 | `make gate-s01` without CI variables, then `make gate-down` | 0 / 0 | **`1248 passed, 1 warning, 3 excluded in 230.89s`**; `0 violation(s)`; operator sessions `11 (init 4, inspector 3, probe-create 2, probe-drop 2)`; `check-gate-report [s01]: OK …`; `RESULT: PASS` (242 s) |
| R4 | Tampered copies of the R2 JUnit and log → `check_gate_report.py s01` | see below | P0 untampered: exit 0. **P1** one EXCLUDED relabelled passed: exit 1 (`is recorded as PASSED`). **P2** a 4th skip with a forged `EXCLUDED (S01-SEC-80, …)` message on `test_input_limits.py::test_body_limit_boundary`: exit 1 (`skipped=4`, `is not a named exclusion`). **P3** log summary `1251 passed`: exit 1. **P4** log `EXCLUDED: 4` with a 4th id: exit 1. **P5** the 3 exclusions recorded as `<failure>`: exit 1 (`failures=3`). **P6** summary with `1 skipped`: exit 1. **P7** another BLOCKED reason: exit 1. **P8** an exclusion id duplicated as passed: exit 1 (`appears 2 time(s)`). **P9** the 14 SEC-79 testcases removed, counts consistent: **exit 0, `OK: 1234 passed`** → SR-30 |
| R5 | `make gate-fi` (no CI variables) | 0 | `EXCLUDED: 0`; **`9 passed in 21.95s`**; `check-gate-report [fi]: OK: 9 passed, 0 failed, 0 errors, 0 skipped, 0 excluded; every module under tests/failure_injection, tests/throwaway passed`; `probe_roles_remaining=0`; `containers=0, volume revenueos-fi_pgdata present=0`; `RESULT: PASS` (37 s) |
| R6 | Same with `CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted REVENUEOS_FI_ALLOW_CI=1` | 0 | **`9 passed in 21.26s`**; `check-gate-report [fi]: OK`; `containers=0, volume revenueos-fi_pgdata present=0`; `RESULT: PASS`. The `pg-stop`, `pg-start` and `restart` sub-invocations ran under the allowance |
| R7 | Refusal probes, real Docker, `tests/fixtures/fi_stack.sh up` | 2 (each) | self-hosted + opt-in; self-hosted with `GITHUB_ACTIONS` only; `RUNNER_ENVIRONMENT` unset; `CI=true` only + opt-in; `CI=false` + opt-in → `refusing in CI: only an ephemeral GitHub-hosted runner is allowed (…)`. github-hosted without the opt-in → `refusing in CI without REVENUEOS_FI_ALLOW_CI=1`. github-hosted + opt-in + `REVENUEOS_FI_PROJECT=revenueos-fi-x` → `project must be exactly revenueos-fi`; `=revenueos-gate` → `refusing project 'revenueos-gate' (shared stack)`; `REVENUEOS_ENV=production` → `REVENUEOS_ENV must be local or test`. `make gate-fi` with `RUNNER_ENVIRONMENT=self-hosted`: `gate-fi: FAIL: fi_stack.sh up exited 2`, `RESULT: FAIL`, make exit 2. Containers before and after: `revenueos-local-postgres-1` only; no `build/fi/` state |

The 1 warning in R2 and R3 is pytest's notice that `record_property` (used in `test_forced_429.py`) is incompatible with `xunit2`. The forced-label property is therefore absent from the JUnit. It has no effect: that property is never asserted, and the behavioural check is SR-21(b) (§9.5), which passed.

### 11.4 Would a green hosted run satisfy §8.6 "same gate configuration"?

**Yes, once SR-31 is satisfied** (the run is bound to the committed SHA through its PR head SHA). The `gate-s01` job runs the same target a developer runs. That target uses the same exclusion file, which the job log identifies by sha256 and the result check verifies. It uses the same gate mode (`qa_gate_env.sh` exports `REVENUEOS_REQUIRE_IMPLEMENTATION=1`), the same pytest selection as G3 (`pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA`; the added flags `-p no:cacheprovider` and the `--junitxml` options do not change the selection), the same `test` profile, and an unchanged `revenueos_gate.py`/`conftest.py` with no CI-dependent branch. S01-SEC-80 is reported EXCLUDED, not failed, and any other outcome fails the job. The only differences are infrastructure, all on loopback: the dedicated tmpfs gate stack and API port 58000, where G3 used the dev stack's test database and port 8000. The test count will be 1248, not G3's 1119, because of the 129 `tests/ci` tests added since `98d0a8a`. G4 runs in `gate-fi`, G5 in the existing `a07-gate` job, and the G6 checks in `static`, `secret-scan`, `dependency-audit` and `db-tests`. The record should cite **all** jobs green. `make test-rotation` stays local-only by ruling (SR-22). `secret-scan` stays green only while `7ac2c2f` is reachable from a ref on `origin`. So the `audit/secret-baseline-7ac2c2f` tag must be pushed before the WIP branch is deleted (SR-25). Today `git ls-remote` shows no tags on `origin`.

### 11.5 Rulings

| Question | Ruling |
|---|---|
| Is the `fi_stack.sh` CI guard change acceptable, and is the residual risk (env vars controlled by the workflow author) adequately bounded? | **Accepted.** It is a strict narrowing of the old rule. Before, any CI system and any `revenueos-fi*` project passed with the opt-in. Now four conditions must all hold, and the detection covers `GITHUB_ACTIONS` as well as `CI`. The residual risk is bounded by controls that do not depend on those variables: `runs-on: ubuntu-24.04` on both jobs, a `pull_request` trigger (not `pull_request_target`), workflow-level `contents: read`, no secrets, the opt-in scoped to one step, a fixed project and ports, and security review of workflow changes (D-07, SR-32). The blast radius on a misused persistent runner is a loopback-only throwaway cluster with throwaway credentials and a `probe_su` NOLOGIN superuser. That cluster is torn down with its volume, and its probe roles are dropped and verified to be 0 (R5, R6). The rotation tool's CI refusal (SR-22) is untouched. A developer shell with `CI` set to any value is now refused locally; that is restrictive and acceptable. |
| Is `S01_GATE.md` a frozen record now, before the owner signs §7? | **I agree with the conclusion (append a new dated section) but only partly with the reason.** As a *gate* it is not yet frozen, because the rule freezes *signed* gates and §7 is unsigned. But §1 (runs G1–G6 with their recorded output) and the findings it states in §2–§6 are **evidence logs**, and §8.6 and `AGENTS.md` freeze evidence logs whether or not they are signed. Its logs under `docs/evidence/s01_gate_98d0a8a/` are frozen on any reading. Freezing does not depend only on the signature. There is also a practical reason: the owner signs §7 *after* CI is green. If agents edited §1–§6 in the meantime, the owner would sign a document that differs from the one reviewed, with no visible trail. The safest restrictive default (AGENTS.md) therefore applies. Add a new dated section after §7 ("Hosted CI run") with the run URL, the PR head and merge SHAs (SR-31), the result of every job, the artifact names, and the exclusion sha256. That section states that it supersedes the §2 "CI passes" row, the §5 BLOCKED row and the §6 item 7 note (now Q-102…Q-123), without editing them. §7 is left for the owner alone. After that signature, the whole file is frozen. |

### 11.6 Decision

**APPROVE FOR COMMIT** of the current uncommitted tree on `claude/loving-feynman-dqvv4d` (not `main`). No finding blocks the commit. The round strictly improves CI coverage. CI now runs the same gate targets as the local gate, the exclusion is proven EXCLUDED and not failed in a GitHub-hosted context, and the FI guard is narrower than before.

**Conditions on the S01 gate record (not on this commit):**
1. **SR-30.** QA should bind the compensating control and add a completeness floor before the commit that the hosted run is recorded against, so that a single run serves as evidence. If the owner does not want to wait, the appended `S01_GATE.md` section must show from the JUnit artifact that the SEC-79 rows passed.
2. **SR-31.** The owner creates `main` at an ancestor of the reviewed commit and opens the draft PR. The appended section records the run URL, the head SHA (equal to the reviewed commit) and the merge SHA. The commit that adds the link changes only appended lines. I check that diff before §7 is signed.
3. **SR-25.** The baseline tag is pushed to `origin` before `claude/wip-stopped-agents-s01` is deleted.

The §10 SR-24 verdict (CONDITION NOT MET, owner option (a) or (b)) is unchanged by this round. This is not an S01 pass: no stage advances without `S01_GATE.md` §7 (AGENTS.md).

### 11.7 Cleanup

After R2 and R3, `make gate-down` removed `revenueos-gate-postgres-1` and its network. `fi_stack.sh down`, run inside `make gate-fi`, removed the `revenueos-fi` containers, network and volume and dropped the probe roles, in both R5 and R6. The R7 refusals created nothing. Afterwards `docker ps` shows only `revenueos-local-postgres-1`. The volumes are as before (`revenueos_gate_pgdata`, `revenueos_local_pgdata`, `revenueos_local_temporal`). No `revenueos-api` process is running and port 58000 is free. The tracked tree is unchanged apart from this section. Git-ignored output was written to `build/gate-s01/`, `build/gate-fi/` and `infra/local/.state/`. Nothing was committed.

## 12. SR-30 / SR-34 fix review (step 4, pre-commit, 2026-12-12, 18:20–18:30Z)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer. I implemented none of the reviewed changes (D-07, A-14) and wrote no implementation or test code in this round. The only repository change I made is this appended section. |
| Scope | The uncommitted tree over HEAD `b3a77b9` on `claude/loving-feynman-dqvv4d`: `tests/ci/check_gate_report.py` (+184/−1), `tests/ci/test_gate_report.py` (+245/−20), `docs/evidence/S01_TEST_PLAN.md` (+29/−0: rows R41–R44 and §13). |
| Binding sources | `AGENTS.md` (frozen-records rule), `S01-ratified.md` §8.5 (Q-98 (SRQ-1) exclusion and its compensating control S01-SEC-79) and §8.6 (hosted CI run, same gate configuration), and §11 of this file (SR-30, SR-34). |
| Method | I ran every command in §12.3 myself. Summary lines are copied from real output, and logs and probe inputs are in my session scratchpad (not committed). The tampering probes ran against **copies** of the JUnit and log of my own `make gate-s01` run (R3), using the real checker. Where noted, they also ran against a scratch copy of the checker that differs only in `S01_MIN_PASSED = 1273` and in an absolute `REPO` path (`diff` shows those 2 lines only). That copy is a probe instrument; no repository file was changed. I did not stop `revenueos-local-postgres-1`. Everything I started is stopped (§12.7). |
| Numbering | This round's findings start at **SR-35**. |
| Decision | **APPROVE WITH CONDITIONS** (§12.6): two code changes (C1, C2) and one record correction (C3) by QA before the commit that the hosted CI run is recorded against, then my re-check (C4). Branch only, never `main`. |

### 12.1 Findings (this round)

Severity scale as in §1.

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-35 | Low | `tests/ci/check_gate_report.py:126` (`S01_MIN_PASSED = 1248`); `:82-84` (derivation comment) | **The count floor sits 25 testcases below the tree under review, so it does not bind this commit.** My `make gate-s01` on this tree gives **`1273 passed, 3 excluded`** (R3), the same as QA's R43. With the floor at 1248, the real checker returned **exit 0 `OK`** on copies of that run with: one parametrisation of a compensating test removed (P10, `1272 passed`); `test_input_limits.py` reduced to its one named case (P14, 9 SEC-79 testcases gone, `1264 passed`); 25 testcases removed from `test_contracts_s01.py` (P15, `1248 passed`); and the 12 `infra-env-port-*` cases absent (P17, `1261 passed`). With the floor at 1273, all four return **exit 1** with `floor: N passed < S01_MIN_PASSED 1273`. P17 also shows that the claim in the comment at `:84` and in test plan §13 ("a run without them fails closed") is **false at 1248 for this tree**: 1276 − 12 − 3 = 1261 ≥ 1248. That claim was true at `b3a77b9` (1236 < 1248) and becomes true again at 1273. QA was right not to certify its own number. The restrictive default is that the floor equals the reviewed count of the commit under test, and I have now reproduced that count. | Set `S01_MIN_PASSED` to the reviewed count of the commit under test (ruling §12.5(1); exact value in C1). | QA | yes, before the CI-recorded commit (C1) |
| SR-36 | Low | `tests/ci/check_gate_report.py:153-180` (`parse_node_refs`, `_ref_matches`), `:304-331` (`_check_compensating`) | **The compensating-control binding has no expected testcase set.** (a) **Parametrisation gap (QA's known gap, confirmed).** P10 removed `test_row1b_413_streaming[chunked-lying-content-length-10]` alone. The checker reported `compensating control verified: 4 named test(s), 4 testcase(s) PASSED` and returned exit 0. That case is the specific compensating evidence for the excluded row `test_n5_edge_413_is_error_v1[chunked-lying-content-length]`: the API's byte count, not the declared length, decides a chunked request with a lying Content-Length. It is the one that matters most. (b) **Partly unparseable control text is dropped silently.** P13 rewrote the field (still accepted by `parse_exclusions`) so that the second reference lacks the `tests/` prefix (`test_error_precedence.py::test_row1b_413_streaming`), then removed both row1b cases. The checker verified `1 named test(s)` and returned exit 0. Both need a change in a reviewed file (the test module or `gate_exclusions.toml`, whose sha256 is in the log), and the SR-35 floor catches each **only while the suite is exactly at the reviewed count**. Neither is detected by the binding itself. | Pin the expected compensating testcases in the floor block (C2). | QA | yes, before the CI-recorded commit (C2) |
| SR-37 | Info | `tests/ci/check_gate_report.py:271-275` (counting loop) | **Duplicate testcase entries count as additional passes.** P16 removed 9 SEC-79 testcases and appended 9 copies of `test_limit_counts_bytes_read`: exit 0 at both floors (`1273 passed`). This needs a tampered artifact, and pytest de-duplicates collected node IDs, so an honest run cannot produce it. Anyone who can tamper with the JUnit can also tamper with the checker in the same job, so this is outside the threat model. | Optional hardening: fail when a non-excluded node ID appears more than once (the exclusion ids already have this check). | QA | no |
| SR-38 | Info | `tests/ci/check_gate_report.py:138-150` (`s01_required_modules`) | Discovery globs `test_*.py`. pytest also collects `*_test.py` by default (no `python_files` is configured). Today there are **0** such files under `tests/`. A future `*_test.py` module that was ignored would not be required. Removing reviewed tests is still caught by the count floor. | Optional: also glob `*_test.py`, or set `python_files = test_*.py` in pytest config so the two agree. | QA | no |
| SR-39 | Info (records) | `docs/evidence/S01_TEST_PLAN.md` R41–R44, §13 | **SR-34 closed.** R41 records `tests/ci` = **366** at `b3a77b9` as a new row; R39 is not edited. The claims in R42–R44 match my runs: `tests/ci` 391 = 366 + 25; `test_gate_report.py` 52 in the gate JUnit; R43 `1273 passed, 3 excluded` and audit `14187 / 3521 / 54 / 0 violation(s)`, identical in my R3; R44 P9 `exit 1, 13 problem(s)`, identical in my R4. One inaccuracy: §13 and the comment at `check_gate_report.py:84` say a run without the `.env` port keys "would fail closed". That is false at floor 1248 (SR-35/P17). | Correct the text as part of C1/C3. | QA | with C1 |

**Counts:** Low 2 (SR-35, SR-36; both conditions on the CI-recorded commit), Info 3 (SR-37…SR-39).

### 12.2 Verification of QA's claims

| # | Claim | Verified how | Result |
|---|---|---|---|
| 1 | The s01 check parses each exclusion's `compensating_control` node IDs (including `::name`) and requires every case of each to be present and PASSED | Code read (`NODE_REF_RE`, `parse_node_refs`, `_ref_matches`, `_check_compensating`). Real run: 4 refs resolved, `test_row1b_413_streaming (2 testcase(s))`. P9: all 4 refs MISSING × 3 entries. P12 (field names `test_n5_edge_413_is_error_v1[chunked]`) and P12b (shorthand `::test_n5_edge_413_is_error_v1` after a valid module) both give exit 1, `names an EXCLUDED test; an exclusion cannot compensate for itself`, for each of the 3 entries. | **Met** for present-and-passed. Not met for "every case": the expected case set is not known (SR-36(a)), and unparseable references are ignored (SR-36(b)). |
| 2 | Floor: 38 pinned modules each ≥ 1 pass, plus discovery of new `test_*.py`, plus `S01_MIN_PASSED = 1248` | Code read. `s01_required_modules()` gives 38 = the pinned 38 in both the working tree and a fresh clone (no extra discovered). P11 (classname of `tests/security/test_injection.py` renamed to `test_injection_v2` in the JUnit, counts unchanged): exit 1, `required module tests/security/test_injection.py has no PASSED testcase`. The value 1248 is below this tree's count (SR-35). | **Met** as described. The value is ruled in §12.5(1). |
| 3 | Self-tests 27 → 52, including P9, which now FAILs | `pytest tests/ci -q`: 391 passed. Real JUnit: `tests.ci.test_gate_report` 52 testcases. P9 replayed on my own artifacts: exit 1, 13 problems (14 at floor 1273). | **Met.** |
| 4 | `make gate-s01` → `1273 passed, 3 excluded`; all 4 compensating tests (5 testcases) verified PASSED | R3, reproduced exactly. | **Met.** |
| 5 | Known gap: one parametrised case can disappear unnoticed | P10: exit 0 at 1248. | **Confirmed.** Ruled in §12.5(2): fix required. |
| 6 | A clean clone without `infra/local/.env` collects 12 fewer tests and fails the floor | Fresh `git clone` of `b3a77b9` with this round's diff applied: `--collect-only` of the gate selection gives **1264** without `.env`; after `cp infra/local/.env.example infra/local/.env` (what every CI job does), **1276**, the same as this working tree. The two port keys in `.env` and `.env.example` are identical. | "12 fewer" **met**. "Fails the floor" **not met** at 1248 (P17). It is met at 1273. A CI checkout collects the same 1276 as the local run, so a floor of 1273 is reproducible in hosted CI. |
| 7 | SR-34: R41 records `tests/ci` = 366 | Row read; matches my §11.3 R1 (`366 passed`). | **Met.** SR-34 closed. |
| 8 | Test plan is append-only; no frozen file is touched | `git diff --numstat`: `29 0` test plan, `184 1` checker, `245 20` self-tests. The test plan diff has **0** removed lines: R41–R44 are inserted after R40 in the §9 table, and §13 is appended at the end. `git diff --stat HEAD` on `docs/decisions/`, `S01_GATE.md`, `docs/evidence/s01_gate_98d0a8a/`, `tests/gate_exclusions.toml`, `tests/conftest.py`, `tests/revenueos_gate.py`, `infra/local/gate-s01.sh` and `AGENTS.md` is empty. The exclusion file sha256 is still `7a3c66e9…7433208`. | **Met.** |

### 12.3 Reviewer runs (real summary lines)

| # | Command | Exit | Summary |
|---|---|---|---|
| R1 | `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` (18:21Z) | 0 | **`391 passed in 22.11s`** |
| R2 | `make lint`; `make scan-secrets` | 0 / 0 | `All checks passed!`; `gitleaks: 28 commits scanned`, `history: 12 finding(s): 12 baselined (by fingerprint), 0 new`, `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)` |
| R3 | `make gate-s01` (no CI variables), then `make gate-down` | 0 / 0 | `commit: b3a77b98fbf0…` (+ uncommitted tree); **`1273 passed, 1 warning, 3 excluded in 212.69s`**; `probe_roles_remaining=0`; `superuser-use-audit: 14187 log line(s) parsed, 3521 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`; `floor (SR-30): passed 1273 >= S01_MIN_PASSED 1248; 38 required module(s)`; 4 × `compensating test verified PASSED` (1, 2, 1, 1 testcases); `check-gate-report [s01]: OK: 1273 passed, 3 EXCLUDED …; compensating control verified: 4 named test(s), 5 testcase(s) PASSED`; exclusion file `sha256=7a3c66e9e1e6125071c1130fa390de3c0d99dcd74727825631b7ef2387433208`; `RESULT: PASS`; real time 3m43s. JUnit: 1276 testcases in 38 modules, `tests/ci` 391 |
| R4 | Tampered copies of the R3 JUnit and log → `check_gate_report.py s01` (real checker = **1248**; scratch copy = **1273**). Summary line and `tests=` adjusted to stay consistent in every probe | see right | **P0** untampered: 0 / 0. **P9** 14 SEC-79 testcases removed (`1259 passed`): **1 / 1** (13 / 14 problems). **P10** only `test_row1b_413_streaming[chunked-lying-content-length-10]` removed (`1272`): **0** / 1 → SR-36(a), SR-35. **P11** required module renamed in the JUnit: **1** (`required module tests/security/test_injection.py has no PASSED testcase`). **P12** field names `test_n5_edge_413_is_error_v1[chunked]` (log sha256 updated to the tampered toml): **1** (`names an EXCLUDED test`, × 3). **P12b** `::test_n5_edge_413_is_error_v1` shorthand: **1** (× 3). **P13** second reference without `tests/` prefix, both row1b cases removed (`1271`): **0** (`1 named test(s)`) → SR-36(b). **P14** `test_input_limits.py` reduced to its named case (`1264`): **0** / 1. **P15** 25 contract testcases removed (`1248`): **0** / 1. **P16** 9 removed, padded with 9 duplicates (`1273`): **0 / 0** → SR-37. **P17** 12 `infra-env-port-*` cases removed (`1261`): **0** / 1 → SR-35 |
| R5 | Fresh clone (`git clone` of the repo at `b3a77b9` + `git apply` of this round's diff, in the scratchpad): `pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway --collect-only -q`, without, then with, `infra/local/.env` copied from `.env.example`; the same in the working tree | 0 | clone without `.env`: **`1264 tests collected`**; with `.env.example`: **`1276 tests collected`**; working tree: **`1276 tests collected`**. `s01_required_modules()` = 38 in both trees. `find tests -name '*_test.py'` (excluding `.venv`): 0 |

### 12.4 Is 1273 the deterministic, CI-reproducible count?

Yes, for this tree. The gate selection collects 1276 in the working tree and in a fresh clone that has `.env.example` copied, which is what the `gate-s01` CI job does (`ci.yml:141,173,202,237`). The only environment-dependent parametrisation found is the 12 `infra-env-port-*` cases (QA's measurement, confirmed in R5), and the CI copy of `.env.example` has the same two port keys as the local `.env`. Gate mode allows no skip, and the 3 exclusions are the only non-passes, so passed = 1276 − 3 = 1273. Any other number in a clean hosted run means the tree differs from the one reviewed.

### 12.5 Rulings

| # | Question | Ruling |
|---|---|---|
| 1 | **The floor value** | **The floor is the reviewed count of the commit under test, with no margin.** I reproduced **1273** on this tree (R3, matching QA's R43). If C2 adds *k* new self-testcases to `test_gate_report.py`, the reviewed count becomes **1273 + k**. QA sets `S01_MIN_PASSED` to that exact number. The floor's own self-test must hold: `sum(REAL_SHAPE.values()) == S01_MIN_PASSED`, with `REAL_SHAPE["tests/ci/test_gate_report.py"]` = 52 + k. I confirm the number by reproducing `make gate-s01` on the final tree (C4). Raising or lowering the floor later remains a reviewed change, as the comment block already says. |
| 2 | **The parametrised-case gap** | **Not accepted. A fix is required before the CI-recorded commit (C2).** The missing case can be exactly the compensating case for the `[chunked-lying-content-length]` exclusion (SR-36(a)). The floor catches it only by coincidence, while the suite sits exactly at the reviewed count. Once the suite grows in S02, it would not. The fix is small and deterministic. The binding is the specific evidence that §8.5 makes a condition of the exclusion, so it must not rely on a global counter. The same fix closes SR-36(b). |

### 12.6 Decision

**APPROVE WITH CONDITIONS.** The SR-30 fix is correct in design and closes P9 (the probe now fails). Binding to the run, refusing self-compensation, the required-module rule and discovery all work against the real artifacts (P9, P11, P12, P12b). Nothing in the round weakens an earlier control. The gate file, conftest, `revenueos_gate.py` and `gate-s01.sh` are unchanged, and no frozen record is touched. QA must apply the following before the commit that the hosted CI run is recorded against. The orchestrator may choose to make that this commit; if so, apply them before committing.

- **C1 (SR-35).** In `tests/ci/check_gate_report.py`, set `S01_MIN_PASSED = 1273 + k`, where *k* is the number of testcases added by C2 (1273 if none). Rewrite the derivation comment to cite **this** reviewed run (`S01_SECURITY_REVIEW.md` §12.3 R3, `1273 passed` on `b3a77b9` + this diff, and C4 for the final number). Correct its "fails closed" sentence: with the floor at the reviewed count, a run missing the 12 `.env`-port cases fails. In `tests/ci/test_gate_report.py`, update `REAL_SHAPE` so that its sum equals the new floor. Keep the at-floor-passes and floor-minus-one-fails test.
- **C2 (SR-36).** In the same floor block, add a pinned map of the compensating testcases, for example `S01_COMPENSATING_CASES = {"tests/security/test_input_limits.py::test_limit_counts_bytes_read": 1, "tests/acceptance/test_error_precedence.py::test_row1b_413_streaming": 2, "…::test_row1_413_beats_415": 1, "…::test_n2_413_beats_401": 1}`. In `_check_compensating`: (a) the set of refs parsed from all entries must **equal** the map's keys; fail and name any extra or missing ref. (b) For each ref, the number of matching testcases must **equal** the pinned count; fail and name the ref with the expected and found counts. Changing the map is a reviewed change. Do **not** edit `tests/gate_exclusions.toml` (its sha256 must stay `7a3c66e9…7433208`). Add negative self-tests: one parametrisation removed with the count padded back (P10 shape); a field whose second reference is unparseable (P13 shape); an extra parametrisation (3 found, 2 expected). Each must fail and name the ref.
- **C3 (SR-39).** In `S01_TEST_PLAN.md`, correct the "would fail closed … with the count named" sentence of §13 to the C1 floor, and record C1/C2 and their runs as new rows (R45+). §13 and R41–R44 are uncommitted in this round and not yet a record, so correcting them before the commit is not a frozen-record edit. After the commit, they may only be appended to.
- **C4 (reviewer re-check).** Before the commit, I re-run `pytest tests/ci`, `make lint`, `make gate-s01` (passed must **equal** `S01_MIN_PASSED`), P10 and P13 (both must now exit 1), and `git diff --numstat`. I record the result as an appended §12.8, or a new section.

Optional (not conditions): SR-37 (fail on duplicate non-excluded node IDs) and SR-38 (`*_test.py` discovery or a `python_files` setting).

Unchanged from §11.6: SR-31 (owner creates `main` at an ancestor, and the run is bound to the PR head SHA) and SR-25 (baseline tag pushed before the WIP branch is deleted) remain conditions on the S01 gate record. The §10 SR-24 verdict is unchanged. This is not an S01 pass. No stage advances without `S01_GATE.md` §7 (AGENTS.md).

### 12.7 Cleanup

After R3, `make gate-down` (exit 0) removed `revenueos-gate-postgres-1` and `revenueos-gate_default`. Afterwards `docker ps` shows only `revenueos-local-postgres-1`. The volumes are as before (`revenueos_gate_pgdata`, `revenueos_local_pgdata`, `revenueos_local_temporal`). No `revenueos-api` process is running and port 58000 is free. The fresh clone, the probe inputs and the scratch checker copy are in my session scratchpad, outside the repository. `git status --short` shows the three files under review plus this section. Git-ignored output was written to `build/gate-s01/` and `infra/local/.state/`. Nothing was committed.

### 12.8 C4 re-check (2026-12-12, 18:36–18:45Z)

**Scope.** The uncommitted tree over HEAD `b3a77b9` after QA applied C1–C3, plus the optional SR-37 and SR-38. `git diff --numstat`: `tests/ci/check_gate_report.py` `224 1`, `tests/ci/test_gate_report.py` `331 20`, `docs/evidence/S01_TEST_PLAN.md` `42 0`, and this file `76 0` before this subsection. §12.1–§12.7 above are unchanged: the file's mtime is still that of my last §12 write, and the diff adds lines only. As before, I wrote no implementation or test code.

**Correction to my probe record (disclosed, not an edit of §12.3).** QA is right that the first pass of my harness `probes.py` had two flaws. (a) The P11 rename prefix lacked `.py`, so nothing was renamed and the result was a vacuous exit 0. (b) The P12, P12b and P13 control texts lacked "64 KiB", so `parse_exclusions` refused the file (exit 2) before the check ran. I found both during that round and fixed them in `probes_redo.py`, which **I** wrote at 18:25Z in my scratchpad, before §12 was written; QA did not write it. The P11, P12, P12b and P13 results in §12.3 R4 come from that corrected re-run. QA's own replay (`…/scratchpad/sr35probe/probes1.txt` with the flawed harness, `probes.txt` with the corrected one) shows the same split. For C4, all probes ran from a single harness that includes both corrections (`probes_c4.py`).

| # | Command | Exit | Result |
|---|---|---|---|
| C4-1 | `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` | 0 | **`404 passed in 19.75s`** (391 + 13) |
| C4-2 | `make lint`; `make scan-secrets` | 0 / 0 | `All checks passed!`; `gitleaks: 28 commits scanned`, `12 baselined (by fingerprint), 0 new`, `secret-scan: PASS` |
| C4-3 | `make gate-s01`, then `make gate-down` | 0 / 0 | `commit: b3a77b98…` (+ uncommitted tree); **`1286 passed, 1 warning, 3 excluded in 230.26s`**; `probe_roles_remaining=0`; `superuser-use-audit: 14191 log line(s) parsed, 3525 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`; `floor (SR-30): passed 1286 >= S01_MIN_PASSED 1286`; 4 × `compensating test verified PASSED` (1, 2, 1, 1); `check-gate-report [s01]: OK: 1286 passed, 3 EXCLUDED …; compensating control verified: 4 named test(s), 5 testcase(s) PASSED; floor: 1286 >= 1286 passed, 38 required modules each passed`; exclusion `sha256=7a3c66e9…7433208` (unchanged); `RESULT: PASS`; real 4m01s. JUnit: 1289 testcases, 38 modules, `tests/ci` 404, `test_gate_report.py` 65. **Passed = `S01_MIN_PASSED` exactly.** |
| C4-4 | Fresh clone of `b3a77b9` + this diff, `.env` copied from `.env.example` (as in CI): gate selection `--collect-only`; the same in the working tree | 0 | **1289** collected in both. 1289 − 3 = 1286, so the floor is reproducible in hosted CI |
| C4-5 | Probes on copies of the C4-3 JUnit and log, real checker (floor 1286), corrected harness | see right | **P0** untampered: 0. **P9**: 1 (6 problems). **P10** one row1b parametrisation removed: **1** (`test_row1b_413_streaming has 1 testcase(s) in the JUnit, expected exactly 2`, plus floor). **P11** module renamed: 1. **P12** / **P12b** control names an excluded test: 1 (not in the pinned map, pinned references missing, `names an EXCLUDED test`). **P13** partly unparseable text, row1b removed: **1** (`pinned reference …::test_row1b_413_streaming is not named by the compensating_control text`, …). **P14** / **P15** / **P17**: 1 (floor). **P16** duplicate padding: **1** (`appears 10 times, expected once`). New **P18** extra row1b parametrisation: **1** (`has 3 testcase(s) … expected exactly 2`). New **P19** one row1b parametrisation renamed, count unchanged: **0** (see SR-40) |
| C4-6 | Append-only and frozen check | — | `git diff -U0 HEAD -- docs/evidence/S01_TEST_PLAN.md`: **0** removed lines (2 hunks, both additions). Against my §12 baseline (the SR-30 diff), rows R41–R44 are unchanged; R45–R47 are added; §13's floor bullet and its "Residual" paragraph are rewritten. That text is uncommitted and was never issued, so rewriting it is allowed by C3, and it now states the floor 1286, the pinned map, SR-37 and SR-38 correctly. `git diff --stat HEAD` on `docs/decisions/`, `S01_GATE.md`, `docs/evidence/s01_gate_98d0a8a/`, `tests/gate_exclusions.toml`, `tests/conftest.py`, `tests/revenueos_gate.py`, `infra/local/gate-s01.sh`, `.github/` and `AGENTS.md`: empty |

**Code review of the round.**
- **C1** is met: `S01_MIN_PASSED = 1286`. The comment derives it from §12.3 R3 plus 13 self-tests, and corrects the "fails closed" statement. `REAL_SHAPE` sums to the floor (self-test `test_real_shape_is_the_reviewed_run_and_the_floor_is_defined_once` passes).
- **C2** is met: `S01_COMPENSATING_CASES` = {`test_limit_counts_bytes_read`: 1, `test_row1b_413_streaming`: 2, `test_row1_413_beats_415`: 1, `test_n2_413_beats_401`: 1}. For every entry, the parsed references must equal the map's keys in both directions, and the testcase count must match exactly, all PASSED. A parse error no longer skips the entry: it becomes "every pinned reference missing". `gate_exclusions.toml` is not edited. The self-tests cover the P10 shape, the P13 shape, an extra parametrisation, duplicates, and 9 text-versus-map mismatches.
- **C3** is met (C4-6).
- **SR-37** is done: duplicate non-excluded node IDs fail.
- **SR-38** is done: discovery also globs `*_test.py`.

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-40 | Info (residual, accepted) | `tests/ci/check_gate_report.py` `_check_compensating` | P19: if a compensating parametrisation's **id** is replaced by another id with the same count, the binding passes. The pinned map holds counts, not ids. This needs an edit of `tests/acceptance/test_error_precedence.py`, which is a reviewed change (D-07), and the replacement still has to pass the API's byte-counted 413 path. Pinning the parametrisation ids as well would close it, but every rename would then be a two-file change; I do not require it. | None required. Optionally pin ids when the map is next changed. | QA (optional) | no |
| SR-35, SR-36 | — | — | **Closed** by C1 and C2 (C4-3, C4-5: P10, P13, P14, P15, P17 and P18 now fail). SR-37 and SR-38 are **closed**. SR-39 is **closed** by C3. | — | — | — |

**Verdict: APPROVE FOR COMMIT** of the current uncommitted tree on `claude/loving-feynman-dqvv4d` (not `main`). C1–C4 are met, and no finding blocks the commit. The floor equals the reviewed count of this tree, 1286, which I reproduced locally and confirmed for a CI-equivalent clean checkout (C4-4). The compensating control is bound to the run per testcase. If this commit is the one the hosted CI run is recorded against, a green `gate-s01` job must report exactly `1286 passed, 3 excluded`. Any change to the tree before that run is a new review. Unchanged: SR-31 and SR-25 remain conditions on the S01 gate record (§11.6), and the §10 SR-24 verdict stands. This is not an S01 pass: no stage advances without `S01_GATE.md` §7 (AGENTS.md).

**Cleanup.** `make gate-down` (exit 0) removed `revenueos-gate-postgres-1` and its network. `docker ps` shows only `revenueos-local-postgres-1`. No `revenueos-api` process is running, and port 58000 is free. The second fresh clone was deleted. Probe inputs and outputs are in my session scratchpad. Nothing was committed.

## 13. SR-24 option (a) + SR-40 combined change: pre-commit re-check (2026-12-13, 06:45–06:55Z)

| Field | Value |
|---|---|
| Reviewer | Independent Security Reviewer. The orchestrator made every change reviewed here; I implemented none of it (D-07). The only repository change I made is this appended section. |
| Scope | The uncommitted tree over HEAD `a9174c9` on `claude/loving-feynman-dqvv4d`. `git diff --numstat a9174c9`: `docs/decisions/S01-ratified.md` `67 28`, `docs/evidence/S00_REVIEW.md` `21 21`, `docs/evidence/S01_GATE.md` `12 0`, `tests/ci/check_gate_report.py` `12 0`. Untracked: `.github/CODEOWNERS` (14 lines). |
| Binding sources | `AGENTS.md` (frozen-records rule); `S01-ratified.md` §8.6 (SR-24 acknowledgement on a token-only condition) and §8.8 (owner rulings of 2026-12-13, as recorded by the orchestrator); §10 (N-1…N-3, option (a)), §11.4–§11.5 and §12.8 (SR-40) of this file. |
| Environment note | The host had rebooted (uptime 8 min) and `dockerd` was not running. I started it to run the gate. `revenueos-local-postgres-1` came back up with it (restart policy `unless-stopped`). I have **left `dockerd` running**, because stopping it would stop `revenueos-local-postgres-1`, which I must never stop. Everything else I started is stopped (§13.6). |
| Numbering | This round's findings start at **SR-41**. |
| Decision | **APPROVE WITH CONDITIONS**: one text correction in the uncommitted `S01_GATE.md` §8 (C1, §13.5). Branch only, never `main`. |

### 13.1 SR-24 option (a)

| # | Check | How | Result |
|---|---|---|---|
| 1 | `git diff 97f659c -- docs/decisions/S01-ratified.md` shows only added lines | `git diff --numstat 97f659c`: **`53 0`**, one hunk `@@ -230,3 +230,56 @@`. The first 232 lines (all of §1–§8.5) are **byte-identical** to `97f659c` (`cmp` of that file prefix). §8.6 is identical to `a9174c9`. The file still ends with one newline and has no CR. | **Met.** The owner's criterion holds literally. |
| 2 | N-1, N-2 (`:223`, `:224`) restored | Both lines are back to their `97f659c` bytes, as part of the full §1–§8.5 restore. | **Met.** |
| 3 | §8.7 rows match the `ADR_QUESTIONS.md` alias table in this file's scope | `ADR_QUESTIONS.md` is unchanged against `a9174c9`. Its alias table is unchanged since `98d0a8a`: `114 0`, 0 removed lines, only the `OD-` section appended. For each of the 20 rows I read the alias row that applies to `S01-ratified.md`. That file is not one of the four S00 security files and not one of the "keep" files (`C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md`). Result: `Q-8` Q-70, `Q-9` Q-71, `Q-10` Q-72, `Q-11` Q-85, `Q-11a` Q-95, `Q-12` Q-86, `Q-13` Q-87, `Q-14` Q-96, `ADR-Q2` Q-61, `ADR-Q6` Q-65, `ADR-Q7` Q-66, `A07-Q5` Q-77, `ADR 1` Q-83, `PROBE-01` and `Q13` Q-84, `BE-Q2` and `QA-Q12` Q-89, `BE-Q3` Q-88, `SRQ-1`…`SRQ-4` Q-98…Q-101. **20/20 match.** They also equal the IDs the reverted `98d0a8a` text had wrapped in-line (word-diff of `97f659c..98d0a8a`: 28 token changes, 0 conflicts with §8.7). The scope note (`Q-8`…`Q-14`/`Q-11a` here ≠ S00 `Q-08`…`Q-14`) is correct; the alias table puts S00 `Q-10`…`Q-14` in "keep" files only. | **Met.** |
| 4 | No label in §1–§8.5 is missing from §8.7 | Every question-like literal in the restored lines 1–232 (regex over `Q-n`, `Q-na`, `XX-Qn`, `ADR n`, `PROBE-n`, `SRQ-n`, `OD-n`, `OPEN-n`, quoted forms). **22 distinct labels**: `"Q13"`, `A07-Q5`, `ADR 1`, `ADR-Q2`, `ADR-Q6`, `ADR-Q7`, `BE-Q2`, `BE-Q3`, `PROBE-01`, `Q-8`, `Q-9`, `Q-10`, `Q-11`, `Q-11a`, `Q-12` (incl. "Q-12 details"), `Q-13`, `Q-14`, `QA-Q12`, `SRQ-1`…`SRQ-4`. Every one has a §8.7 row; no `OD-` or `OPEN-` label occurs. | **Met.** |
| 5 | `S00_REVIEW.md` restored | `cmp` against `97f659c:` and `0dea291:` gives identical results for both. `git diff --numstat 97f659c` is empty. N-3 is gone. Its labels resolve through the alias table's S00-scope rows: my §10 checker found **0 mapping mismatches** for all 37 IDs the rewrite had inserted there, against an alias table that has not changed since. | **Met.** |
| 6 | No code or test reads the restored files | `grep` over `*.py`, `*.sh`, `*.toml`, `*.yml` and `Makefile` finds only comments citing section numbers. No tool parses either file. | No functional effect. |

**Ruling: is reverting the token-only lines beyond the three consistent with the owner's ruling?** **Yes.**
- **`S01-ratified.md`.** §8.8 contains two requirements: "restore the three lines exactly" **and** "`git diff <freeze commit>` must show only appended lines". The second can only hold if the 26 token-only lines are restored too, because a re-wrapped line shows as `-`/`+`. The full restore is therefore the only way to satisfy the whole ruling, and §8.7 keeps the IDs as appended data, as §8.6 and §8.8 require.
- **`S00_REVIEW.md`.** "The restored file" in §8.8 could be read as covering only `S01-ratified.md`. On that reading, restoring only N-3 would also have been compliant: the other 20 lines were within the §8.6 acknowledgement once the condition is met. Restoring the whole file to the bytes the owner signed is the stricter outcome under AGENTS.md ("apply the safest restrictive default"). It loses no information, because the alias table resolves every label. It also makes the signed S00 review verifiable with a single `cmp`. I accept it. **For the owner's attention when signing §7:** this goes beyond the literal "three lines", and the commit message should say so.

**Ruling: the other 6 frozen files keep their acknowledged token-only edits.** **Acceptable.** They are `S01_SECURITY_REVIEW.md` §1–§8, `UX_CONTRACT.md`, `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md` and `DEPLOYMENT_PROFILES.md`. The five non-review files are byte-identical to `98d0a8a`, and `S01_SECURITY_REVIEW.md` has 0 removed lines against `98d0a8a` (only §9–§13 appended). My §10.2 proved their `98d0a8a` diffs 100% ID-token-only (105 of 105 lines), with 0 mapping mismatches. With N-1…N-3 removed, **no non-token change remains in any frozen record**. The SR-24 condition of §8.6 is met, so the one-time acknowledgement now takes effect for those six files. The §10.5 verdict CONDITION NOT MET is superseded: **SR-24 is closed** under option (a). The result is uneven: two files carry raw labels plus a mapping (or the alias table), and six carry in-line IDs. That is cosmetic, and every label resolves either way.

### 13.2 SR-40

| # | Check | How | Result |
|---|---|---|---|
| 1 | `compensating_file_checksums()` | Code read. It parses refs from every exclusion's `compensating_control`, takes the de-duplicated module paths, and hashes the files under the repository root (`Path(__file__).parents[2]`). It writes `compensating file: <path> sha256=…` right after the exclusion file line. It is called only from `report_text`, so only after a clean result. A missing file raises an uncaught `OSError`, which gives a non-zero exit (fail-closed). No pytest test was added. | **Met.** |
| 2 | Gate count unchanged | `make gate-s01` (R3): **`1286 passed, 3 excluded`**, equal to `S01_MIN_PASSED`. | **Met.** |
| 3 | Report checksums = `S01_GATE.md` §8 = the files | `build/gate-s01/gate-exclusions-report.txt` lines 2–4, `sha256sum` of the working tree, and `git show a9174c9:<file> \| sha256sum` all agree: `tests/gate_exclusions.toml` `7a3c66e9…7433208`, `tests/security/test_input_limits.py` `88f2815f…8b376fe0`, `tests/acceptance/test_error_precedence.py` `2af5ee46…6e61e2a9`. All three files are unchanged against HEAD. There is no `.gitattributes` and the files are LF, so a GitHub-hosted Linux checkout produces the same bytes. | **Met.** |
| 4 | `S01_GATE.md` §8 only adds lines against HEAD | `git diff a9174c9`: `12 0`, one hunk after the §7 signature table, 0 removed lines. §1–§7 are untouched, and §7 is left to the owner (as ruled in §11.5). | **Met**, except for the wording of its last sentence (SR-41 → C1). |
| 5 | `.github/CODEOWNERS` | Read: 6 path rules, all owned by `@ramachandran-007`. Handles are case-insensitive and match the remote owner `Ramachandran-007`. The paths are rooted and valid (`/tests/security/` covers the directory recursively). The header says it takes effect only with "Require review from Code Owners". | Accepted as a placeholder, with SR-42 and SR-43. |

### 13.3 Findings (this round)

| ID | Severity | Path:line | Finding | Fix | Fix owner | Blocks commit? |
|---|---|---|---|---|---|---|
| SR-41 | Low (records) | `docs/evidence/S01_GATE.md` §8, last paragraph | **The gate record overstates CODEOWNERS.** It says the checksums "and `.github/CODEOWNERS` … bound it". Today CODEOWNERS bounds nothing. It acts only when `main` requires Code Owner review (not yet configured), and GitHub never counts a PR author's approval of their own PR (SR-42). The owner signs §7 on the basis of this record, so it must not claim a control that is not in force. | C1 (§13.5): reword that sentence. The text is uncommitted and not yet a record. | Orchestrator | **yes** (one sentence) |
| SR-42 | Low (forward control) | `.github/CODEOWNERS` (all rules) | **The sole code owner is the account that will open the PR.** The owner opens the draft PR (§8.6), so the PR author is `@ramachandran-007`, and GitHub never counts the author's own approval. With "Require review from Code Owners" enabled, a PR that touches these paths has no eligible approver. The S01 PR touches all of them. It is then unmergeable without an admin bypass or a second collaborator with write access. This does not affect CI: Code Owner review is not a status check, and the draft PR's jobs run regardless. It is also not an independent review. The D-07 review is evidenced in this file, not by a GitHub approval. | The owner chooses one: (a) leave "Require review from Code Owners" **off** until a separate reviewer account exists, so CODEOWNERS only requests reviews; or (b) turn it on and record any admin bypass of the S01 merge in the gate record, citing this file as the review. Replace the handle when a reviewer account is named. | Owner | no |
| SR-43 | Info | `.github/CODEOWNERS` | **Coverage stops at the checker.** These files can bypass or redefine the gate without touching any CODEOWNERS path: `.github/workflows/ci.yml` (the `gate-s01` command, `runs-on`; SR-32 already requires security review for these), `infra/local/gate-s01.sh` (it runs step 9), `tests/conftest.py` (it applies the exclusions in gate mode), `tests/fixtures/` (`qa_gate_env.sh`, `create_probe_roles.sh`, `fi_stack.sh`), and the secret-scan baseline (`.github/scripts/`, `.gitleaks.toml`; Q-83 (ADR 1)). | When CODEOWNERS becomes effective (SR-42), add at least `/.github/workflows/`, `/.github/scripts/`, `/.gitleaks.toml`, `/infra/local/gate-s01.sh`, `/infra/local/gate-fi.sh`, `/tests/conftest.py` and `/tests/fixtures/`. | Orchestrator / owner | no |
| SR-44 | Info | `tests/ci/check_gate_report.py` `compensating_file_checksums` | The checksums are **reported, not compared**. A same-count replacement inside a compensating file (SR-40/P19) changes its sha256, but `check_gate_report.py` still exits 0. Detection depends on someone comparing the hosted report with `S01_GATE.md` §8. This is as ruled in §8.8 ("recorded … next to the exclusion checksum"). | The §9 append (hosted run) must state the comparison explicitly: three equal values, or the gate does not pass. | Orchestrator (§9) | no |

**Counts:** Low 2 (SR-41 blocks until C1; SR-42 owner choice), Info 2 (SR-43, SR-44). **Closed this round:** SR-24 (§13.1), SR-40 (as ruled, with SR-41…SR-44).

### 13.4 Reviewer runs (real summary lines)

| # | Command | Exit | Summary |
|---|---|---|---|
| R1 | `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` (06:46Z) | 0 | **`404 passed in 20.56s`** |
| R2 | `make lint`; `.tools/bin/actionlint` (1.7.12); `make scan-secrets` | 0 / 0 / 0 | `All checks passed!`; actionlint printed nothing; `gitleaks: 29 commits scanned`, `history: 12 finding(s): 12 baselined (by fingerprint), 0 new`, `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)` |
| R3 | `make gate-s01`, then `make gate-down` | 0 / 0 | `commit: a9174c959a0e…` (+ uncommitted tree); **`1286 passed, 1 warning, 3 excluded in 217.55s`**; `probe_roles_remaining=0`; `superuser-use-audit: 14190 log line(s) parsed, 3523 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`; `check-gate-report [s01]: OK: 1286 passed, 3 EXCLUDED …; compensating control verified: 4 named test(s), 5 testcase(s) PASSED; floor: 1286 >= 1286 passed, 38 required modules each passed`; report lines: `file: tests/gate_exclusions.toml sha256=7a3c66e9…7433208`, `compensating file: tests/acceptance/test_error_precedence.py sha256=2af5ee46…6e61e2a9`, `compensating file: tests/security/test_input_limits.py sha256=88f2815f…8b376fe0`, **equal to `S01_GATE.md` §8**; `RESULT: PASS`; real 3m51s |
| R4 | `git diff --numstat a9174c9` (+ untracked) | — | `67 28` S01-ratified, `21 21` S00_REVIEW, `12 0` S01_GATE, `12 0` check_gate_report.py, `.github/CODEOWNERS` 14 new. Against `97f659c`: S01-ratified `53 0`, S00_REVIEW no diff. Frozen files with no diff against HEAD: `ADR_QUESTIONS.md` (not frozen, unchanged), `ci.yml`, the gate files, `gate_exclusions.toml` and both compensating files |

### 13.5 CI: draft PRs and the required status checks

- **Draft PRs are not skipped.** `on: pull_request:` has no `types:` (the defaults `opened`, `synchronize` and `reopened` include draft PRs) and no `paths` filter. No job has a job-level `if:`. The only `if:` expressions are step-level `${{ always() }}` / `${{ !cancelled() }}`, and nothing references `draft`. `ci.yml` is unchanged against HEAD, and actionlint passes.
- **Exact status-check names.** These are the job `name:` values, which become the check-run names on GitHub. The UI shows them prefixed with the workflow name `ci /`, but the check name is the job name alone.
  - **gate-s01 (required by §8.8):** `S01 gate G1-G3 (blank gate DB, migrate, seed, inspector, API, full QA suite in gate mode, SRQ-1 EXCLUDED, audit)`
  - Recommended as required as well, since the gate record cites all jobs green (§11.4):
    - `S01 gate G4 (failure injection 5/5 + Q-100 SRQ-3 on the throwaway stack)`
    - `A-07 gate (blank DB, migrate, seed, inspector, API, S01-SEC-01..08, audit)`
    - `lint, typecheck, pin-check, CI rows`
    - `secret-scan (gitleaks; working tree incl. docs/** + full history vs ADR 1 baseline)`
    - `dependency-audit + SBOM`
    - `all suites on the digest-pinned PostgreSQL + superuser-use audit`
  - Classic branch protection offers only check names that have reported on the repository recently. If they are not yet selectable before the first PR, the owner can type them into a ruleset's required-checks list, or add them right after the draft PR's first run. Renaming a job later makes its required check wait forever, which fails closed.
- **SR-31 note.** The S00-signed commit `3cf2665` is an ancestor of HEAD, so a `main` created there gives a merge ref whose tree equals the PR head tree, as SR-31 requires.

**C1 (blocks the commit; the orchestrator applies it, and I check it by diff only).** In `docs/evidence/S01_GATE.md` §8, replace the last paragraph with text equivalent to:

> SR-40 (accepted residual, S01-ratified §8.8): a same-count replacement of a compensating case is not detected by the report check. For this gate it is bounded by the three checksums above, which the §9 record compares with the hosted run's `gate-exclusions-report.txt`, and by the security review (`S01_SECURITY_REVIEW.md` §12–§13). `.github/CODEOWNERS` adds a merge-time control only once `main` requires Code Owner review and the code owner is an account other than the PR author; until then it is advisory.

Optionally, in the same edit, move "exactly" out of the code span (``exactly `1286 passed, 3 excluded` ``). The acceptance check: `git diff a9174c9 -- docs/evidence/S01_GATE.md` still shows 0 removed lines, the three checksums are unchanged, and no other file changes. No gate re-run is needed, because the edit changes no test, gate input or checker code.

### 13.6 Decision and cleanup

**APPROVE WITH CONDITIONS.** Once C1 is applied and confirmed by diff, the tree is approved for commit (branch only, never `main`), with no further gate run. On SR-24 option (a): `S01-ratified.md` is append-only against its freeze commit, §8.7 maps all 22 labels to the alias table's IDs, `S00_REVIEW.md` equals its signed bytes, and SR-24 is closed. On SR-40: the report records the three checksums, they match the files and `S01_GATE.md` §8, the gate count is still exactly 1286, and nothing in the change weakens an earlier control. The owner should note SR-42 (Code Owner review and self-authored PRs) before configuring branch protection. SR-25 (tag) and SR-31 (`main` at an ancestor, run bound to the PR head SHA) remain owner actions. This is not an S01 pass: no stage advances without `S01_GATE.md` §7 (AGENTS.md).

**Cleanup.**
- `make gate-down` (exit 0) removed `revenueos-gate-postgres-1` and its network.
- `docker ps` shows only `revenueos-local-postgres-1`, which came back up when the daemon started.
- No `revenueos-api` process is running and port 58000 is free.
- `dockerd`, which I started (pid 5559), is **left running** on purpose (environment note above).
- The report copy and logs are in my session scratchpad.
- `git status --short` shows the five reviewed paths plus this section. Nothing was committed.

**13.7 C1 check (2026-12-13, 06:56Z): C1 accepted; APPROVE FOR COMMIT.**
- `S01_GATE.md` §8 ends with the C1 paragraph verbatim and now reads "exactly `1286 passed, 3 excluded`".
- Against `a9174c9` the diff is still `12 0`, with 0 removed lines.
- The three sha256 values are unchanged and still match the files (`7a3c66e9…`, `88f2815f…`, `2af5ee46…`).
- No other file changed since §13: the numstat is identical, and the mtimes of the other four paths predate §13.
- `pytest tests/ci` gives `404 passed in 20.93s`; `make lint` gives `All checks passed!`.
- Branch only, never `main`. SR-42 (owner's choice), SR-25 and SR-31 remain owner actions.

## 14. ROS-009 demo, ADR-009 / ADR-010 and Q-124..Q-137: pre-commit re-check (2026-12-24, 17:59–18:15Z)

Reviewer: independent Security Reviewer, not the implementer of any reviewed file (D-07). Base: HEAD `c9d6301`, uncommitted working tree.
In scope: `infra/local/demo-s01.sh`, `infra/local/demo_s01.py`, `Makefile` (`demo`), `infra/local/README.md` ("Demo"),
`docs/architecture/adr-009-sandbox-only-outbound.md`, `docs/architecture/adr-010-pii-safe-observability.md`, the appended
section of `docs/architecture/ADR_QUESTIONS.md`. Out of scope and not reviewed: untracked `docs/roadmap/`.
dockerd (pid 23636, started 17:46:33Z by the orchestrator) and `revenueos-local-postgres-1` (started 17:46:39Z, 0 restarts) were not started or stopped by me.

### 14.1 Scope and frozen records
- `git status --short`: M `Makefile`, M `docs/architecture/ADR_QUESTIONS.md`, M `infra/local/README.md`; untracked: the two ADRs, `infra/local/demo-s01.sh`, `infra/local/demo_s01.py`, `docs/roadmap/` (13 files).
- `git diff --numstat c9d6301`: `10 1 Makefile`, `25 0 docs/architecture/ADR_QUESTIONS.md`, `39 0 infra/local/README.md`.
- `git diff --stat c9d6301 -- tests apps packages .github docs/evidence docs/decisions docs/specs README.md AGENTS.md uv.lock`: empty (before this section).
- The three files of `S01_GATE.md` §8 still hash to §8 (`7a3c66e9…7433208`, `88f2815f…8b376fe0`, `2af5ee46…6e61e2a9`), from the file and from the gate report.
- `ADR_QUESTIONS.md`: 0 removed lines; one hunk at the end of the file (`@@ -416,3 +416,28 @@`). `git grep` at `c9d6301` finds no use of Q-124..Q-137 anywhere; the earlier "next free Q-124" note is left as written.
- No frozen record was edited.

### 14.2 Demo safety (all observed in my own runs; outputs in my session scratchpad)
| Check | Result |
|---|---|
| Target | `run-with-env.sh --stack gate` only (project `revenueos-gate`, gate port refused if equal to the dev port); API URL must start `http://127.0.0.1:` / `http://localhost:` (`demo_s01.py`); API bound to 127.0.0.1 |
| Local stack, volumes | Never named; teardown is `compose down --remove-orphans` on the gate project, no `-v`; gate data is tmpfs. `revenueos-local-postgres-1` was up through every run, StartedAt unchanged |
| PASS path `make demo` (18:00:35Z) | exit 0, 11.5 s, 15/15 checks as expected; audit `84 log line(s) parsed, 18 connection(s) received, 2 revenueos_app TCP session(s), 0 violation(s)`; `DEMO RESULT: PASS`; afterwards only local-postgres exists |
| S01-SEC-19 | `audit_pg_connections.py --app-user revenueos_app --operator-windows … --operator-app-names psql` runs after every completed demo; 7 operator sessions (init 4, inspector 3), all inside recorded windows |
| Q-61 | Inspector role created by `tests/fixtures/create_inspector_role.sh` over the container socket, window written to `operator-windows.txt`, same as the gate's operator step; the demo reads rows with the inspector DSN only |
| Secrets | In stdout, `build/demo-s01/*` and `infra/local/.state/demo-s01-seed.env` (mode 600): 0 hits for `eyJ`, `postgresql://`, `Bearer `, `password` (case-insensitive) and the values of all 4 `*_PASSWORD` keys of `.env`. Both directories are git-ignored (`.gitignore:10-11`) |
| Forced FAIL `REVENUEOS_DEMO_SELFTEST_FAIL=1` | 4.2 expects `HTTP 200, code "not_found"` → FAIL; `14 as expected, 1 different`; `DEMO RESULT: FAIL`; script exit 1 (make exit 2). The knob can only turn a pass into a fail: a 200 GoalReadV1 has no `code`, so the expected string can never equal any real answer |
| SIGTERM (after migrate), SIGINT (after API start) | exit 1, `FAIL (interrupted before the end)`, API stopped, gate stack removed, port 58000 free |
| `make demo KEEP=1` | exit 0, PASS; gate PostgreSQL left on `127.0.0.1:55433` only; no API process; `make gate-down` exit 0 |
| Gate stack exists / 55433 busy / 58000 busy | exit 2 before anything starts, one-line reason, nothing created or removed |
| Expected values | 404 `not_found` for cross-tenant equals the missing-id answer (4.3), 409 `idempotency_key_conflict`, 202 replay with same ids: match `HTTP_ERRORS.md:26,28` and the acceptance tests (status and `code`; see SR-47) |

### 14.3 ADR checks
- Status is **Proposed** in both (`adr-009:3`, `adr-010:3`). Numbering: repo files are sequential (001–010); each states its blueprint ID (repo 009 = blueprint ADR-009; repo 010 = blueprint ADR-014) and says no `adr-014-*.md` is to be created (`adr-010:7`). This matches Q-01, Q-113 and D-24 (`S01-ratified.md:55`: "write only … blueprint 009 … 014").
- ADR-009 rules 1–7: every named file, function and test exists (14 test functions found by `def` name). Spot-checked: `StrictBool` + `const: False` + `_outbound_disabled` (`goals.py:112-131,194-199`); `validate_goal` called in `post_goal` (`app.py:376`); `CHECK (outbound_enabled = false)` (migration `0001`, line 85); `ROLE_CAPABILITIES` with `"agent": frozenset()` (`capabilities.py:19-25`); S01-SEC-58 samples `/proc` every 200 ms with a proxy sink (`test_outbound_disabled.py:8-11,81-96`). Gap 2 is accurate: `check_no_outbound.py` scans `apps/api/src` plus `apps/api/pyproject.toml` and printed `19 file(s) scanned, 0 finding(s)`; root `uv.lock` has `httpx` (553), `requests` (1348), `urllib3` (1685).
- ADR-010 rules 1–10: every named test exists; `LOG_FIELDS` has 27 names; `ensure_ascii=True`, `msg[:2000]`, `default=str` (`jsonlog.py:67,74`); `access_log=False` (`cli.py:91`); `req-` + uuid4 hex (`app.py:168`); SHA-256 prefix (`app.py:360`); `key_fingerprint_16` (`bootstrap.py:102`); the four message literals (gap 1) are the only first-party log calls; subject pattern `[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}` (`tokens.py:70`, gap 7). Gaps 4 and 5 are true: no test references `LOG_FIELDS`/`JsonFormatter`, and no test sends a client `x-request-id` or `traceparent`. Nothing is claimed that the code does not do; the "no direct test" cells are stated as such.
- Gap 9 (FastAPI telemetry): verified, ruled in SR-45.
- Q-124..Q-137: each of Q-124..Q-135 appears in its ADR's "Open questions" with the same question and default (wording differences in SR-46); Q-136/Q-137 match the demo's behaviour (refuses an existing stack; API-only restart). "Next free ID: Q-138" is correct.

### 14.4 Findings (this round)
| ID | Severity | Location | Finding | Required action |
|---|---|---|---|---|
| SR-45 | Low (S02 condition, not S01-blocking) | `apps/api/src/revenueos_api/app.py:241` (`FastAPI(` without `telemetry=`); `uv.lock:504-515,988`; `infra/local/run-with-env.sh:125` (scrub does not cover `OTEL_*` / `FASTAPI_OTEL_*`) | FastAPI 0.168.0 native telemetry is on by default (tracing, metrics, logs incl. exception messages, operation spans; spans carry raw `url.path`; parent context taken from client `traceparent`, `_asgi.py:314,319`). **Nothing is exported in S01:** only `opentelemetry-api` 1.46.1 is locked/installed (no `opentelemetry.sdk`, no `opentelemetry.exporter`; only the default no-op provider entry points). Probe: plain FastAPI app with `FASTAPI_OTEL_AUTO_CONFIGURE=true` and `OTEL_EXPORTER_OTLP_ENDPOINT` = a local sink, one request raising an exception with a canary → startup continues with one WARNING ("Automatic OpenTelemetry export requires fastapi[opentelemetry]…", no request data), provider stays `ProxyTracerProvider`, **0 connections** to the sink, canary in 0 output lines. No `OTEL_`/`FASTAPI_OTEL` string in the repo outside `.venv` and `uv.lock`, none in `Makefile`, `.github`, `infra/`; 0 such variables in the reviewer shell. Turning export on needs an SDK/exporter dependency change (a reviewed `uv.lock` diff) plus env vars, which the caller's shell could pass through. | S01: none (ADR-010 gap 9 and Q-133 record it correctly). S02 gate condition, before any dependency that brings `opentelemetry-sdk` or an exporter: switch native telemetry off explicitly in `create_app`, have the startup guard refuse `FASTAPI_OTEL_AUTO_CONFIGURE` and `OTEL_*` exporter/provider variables, and test both (Q-133 default "yes"). |
| SR-46 | Info | `ADR_QUESTIONS.md` rows Q-125, Q-127, Q-128, Q-130 vs `adr-009:112,114,115`, `adr-010:119` | Rows paraphrase the ADR text (e.g. Q-127 "Must … stay" vs "Should … remain"; Q-130 row adds `API_DESIGN.md`, absent from the ADR). Same question and same default in each case. | None required. If exact wording is wanted, align before commit (both are uncommitted). |
| SR-47 | Info | `infra/local/demo_s01.py:254,264-268` | The demo compares status and `code` only, not the full ErrorV1 schema or byte-equal bodies. The demo is not gate evidence; the acceptance tests remain the evidence. | None. |
| SR-48 | Info | `infra/local/demo-s01.sh:148,161` | bash runs the INT/TERM trap only after the foreground child returns (e.g. `compose up --wait`, up to 180 s). Teardown still runs; observed. | None. |
| SR-49 | Info | `adr-010:8`; `ADR_QUESTIONS.md` appended section, last paragraph | Both cite `docs/roadmap/`, which is not in the S01 commit; ADR_QUESTIONS names the branch (`claude/roadmap-s02-plus`), ADR-010 does not. | Optional: name the branch in `adr-010:8` too. |
| SR-50 | Info | D-24 (`S01-ratified.md:55`) | D-24 asks for "a mapping table to blueprint §5"; no single table exists; the mapping is in each ADR header and Q-01. Not a security issue. | Orchestrator/owner. |

Other notes: `gate-s01.sh` still discards an existing gate stack (pre-existing behaviour, now registered as Q-136). The untracked `docs/roadmap/` files were inside the working-tree secret scan (341 tracked + untracked-not-ignored files, docs included) and it was clean, so their presence does not change the result; the committed tree will be a subset.

### 14.5 Root `README.md` status line
`README.md:8` ("Current stage: **S00 complete — awaiting owner sign-off**") is stale. It was created in the S00 bootstrap commit `64eaceb` and last changed in the S00 gate commit `0dea291`. `S00_REVIEW.md` §5 does not list it by name among the S00 deliverables, so the rule is ambiguous for this file; under "safest restrictive default" I read it the same way as the orchestrator: **do not edit it** in this commit. A correction needs an owner ruling that the root README is a living document (a new question ID, assigned by the orchestrator from Q-138), or the current stage can be stated in an appended record such as `S01_GATE.md`. Severity: Info (misleading status, no security effect).

### 14.6 Reviewer runs (real summary lines; sequential, never concurrent with the demo)
- `make gate-s01` (foreground, 18:05–18:10Z): make exit 0; `1286 passed, 1 warning, 3 excluded in 287.28s`; `check-gate-report [s01]: OK: 1286 passed, 3 EXCLUDED (exactly the 3 ids of tests/gate_exclusions.toml), 0 failed, 0 errors, 0 skipped; compensating control verified: 4 named test(s), 5 testcase(s) PASSED; floor: 1286 >= 1286 passed, 38 required modules each passed`; `superuser-use-audit: 14203 log line(s) parsed, 3536 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`; `probe_roles_remaining=0`; commit `c9d6301…`; the three sha256 values equal §8.
- `make gate-down`: exit 0.
- `tests/.venv/bin/pytest tests/ci -q`: `404 passed in 28.31s`.
- `make lint`: `All checks passed!` (exit 0). `.tools/bin/actionlint`: exit 0, no output.
- `make scan-pins`: exit 0; `superuser-use-audit self-test: 13/13 ok`.
- `make scan-secrets`: exit 0; `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`; 30 commits scanned.

### 14.7 Verdict and cleanup
**APPROVE FOR COMMIT** for the seven in-scope paths as they stand (this section included). No condition blocks S01. SR-45 is an S02 gate condition (Q-133); SR-46…SR-50 are informational. Branch only, never `main`; this is not an S01 pass (`S01_GATE.md` §7, AGENTS.md). Owner actions from §13 (SR-25, SR-31, SR-42) are unchanged.

Cleanup at 18:13Z: `docker ps -a` shows only `revenueos-local-postgres-1` (Up, healthy, StartedAt 17:46:39Z, 0 restarts); no `revenueos-api`/uvicorn process; ports 55433 and 58000 free (127.0.0.1 bind test); dockerd pid 23636 untouched. Nothing was committed; the only file I changed is this one (append).

## 15. Root README made living (Q-138, §8.9): pre-commit re-check by diff (2026-12-24, 18:15–18:20Z)

Base: HEAD `b225beb` (the §14-approved tree). Uncommitted: `README.md` `5 2`, `docs/architecture/ADR_QUESTIONS.md` `11 0`, `docs/decisions/S01-ratified.md` `12 0`.

- **Append-only.** Both records: 0 removed lines, one hunk each at the end of the file (`@@ -443 +443,12 @@`, `@@ -285 +285,13 @@`). `README.md` is the only file with removed lines (2). Q-138 is new; the next-free note (Q-139) is correct and the earlier note is left as written.
- **Untouched since `b225beb`:** `tests/`, `apps/`, `packages/`, `.github/`, `infra/`, `docs/evidence/` (empty `git diff --stat`). The three §8 files still hash to `7a3c66e9…`, `88f2815f…`, `2af5ee46…`. `docs/roadmap/` is no longer in the working tree.
- **README text.**
  - True: S01 built and security-reviewed (§1–§14). Gate awaiting hosted CI and the owner (`S01_GATE.md:3,40,65,81`). Synthetic data only. Later stages not implemented. Not production-certified.
  - True: the demo command matches `infra/local/README.md:74`.
  - True: branch `claude/roadmap-s02-plus` exists on origin at `ed6cbd1`, and `docs/roadmap/README.md` exists in that commit.
  - No secret and no personal data.
  - Two wording points (SR-52, SR-53).
- **§8.9.**
  - Roadmap row and README row: they match the owner's words as relayed ("Make README living") and the branch on origin.
  - The two 2026-12-13 rows (`main`, tag): **I have no transcript and cannot confirm them.** What I can check is consistent with them: origin has no `main` and no `audit/*` tag, `claude/wip-stopped-agents-s01` is at `7ac2c2f`, and `3cf2665` and `7ac2c2f` exist.
  - Neither row contradicts a recorded ruling. The `main` row refines §8.8 ("`main` points at the S00-signed commit"); see SR-51.
- **Runs:** `pytest tests/ci -q` gives `404 passed in 29.11s`. `make lint` gives `All checks passed!`. `make scan-secrets` exits 0 with `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)` (328 files). No gate run was needed: no code, test or infra changed.

| ID | Severity | Location | Finding | Action |
|---|---|---|---|---|
| SR-51 | Low (owner action, not this commit) | `S01-ratified.md` §8.9 `main` row; my §13.5 SR-31 note | §13.5 assumed `main` at `3cf2665`, an ancestor of HEAD, so the PR merge-ref tree equals the PR head tree. A new owner commit on top of `3cf2665` is not an ancestor of HEAD. The merge-ref tree then equals the head tree only if that commit changes nothing that is not already in HEAD. | Before relying on the hosted CI run as S01 gate evidence, choose one of two routes. (a) Merge or rebase the S01 branch onto the new `main`, then re-run the gate on the new head. (b) The owner confirms that the signed commit's diff against `3cf2665` is already contained in HEAD. |
| SR-52 | Low (accuracy) | `README.md` "Try it" line | "nothing leaves the machine" overclaims: `make bootstrap` downloads packages (`uv sync`), and the first `make demo` pulls the PostgreSQL image. No data leaves the machine. | C1: say "no data leaves the machine; bootstrap and the first run download packages and the PostgreSQL image" (or equivalent). |
| SR-53 | Low (safety of the instruction) | `README.md` "Try it" line | The one-line `cp infra/local/.env.example infra/local/.env && …` overwrites an existing `.env`. That replaces the local secrets, and the existing local volume no longer matches the new passwords. `infra/local/README.md:51,74` marks it "once". | C2: mark the copy "first time only", or use `cp -n`. |

**Verdict: APPROVE WITH CONDITIONS.** The two records are approved as they are. `README.md` is approved once C1 and C2 are applied (README text only). Confirmation can be by diff and needs no re-run. SR-51 is an owner action before the hosted CI run counts as gate evidence. Branch only, never `main`. This is not an S01 pass (`S01_GATE.md` §7). Nothing was committed; the only file I changed is this one (append).

**15.1 C1/C2 check (2026-12-24, 18:21Z): C1 and C2 accepted; APPROVE FOR COMMIT.** `README.md` line 9 now says "no data leaves the machine" and that bootstrap and the first run download packages and the PostgreSQL image (C1). It marks the `.env` copy "First time only" with an overwrite warning, separate from `make bootstrap && make demo` (C2; this wording is preferred to `cp -n`, which can break the `&&` chain on a second run). Numstat is unchanged apart from these edits (`README.md 5 2`, `ADR_QUESTIONS.md 11 0`, `S01-ratified.md 12 0`), and `tests/`, `apps/`, `packages/`, `.github/` and `infra/` are untouched since `b225beb`. Info: `docs/roadmap/` is now listed in `.git/info/exclude`, so the working-tree secret scan (`git ls-files --others --exclude-standard`) no longer covers those 13 files. They are not in this commit, and the §14 scan covered them clean. SR-51 remains an owner action. Branch only, never `main`.

## 16. Hosted-CI fix after PR 1's first run: pre-commit re-check (2026-12-25, 04:49–05:05Z)

Base: HEAD `c078d90` (= PR 1 head). Uncommitted: `.github/workflows/ci.yml` `3 1`, `Makefile` `4 1`, `docs/decisions/S01-ratified.md` `12 0`. Before this section, `git diff --stat c078d90 -- tests apps packages infra docs/evidence docs/contracts` was empty, and the three §8 files still hash to `7a3c66e9…`, `88f2815f…`, `2af5ee46…`. Failing run: `51726010700` (merge ref `61de1e4` = `87036fa` + `c078d90`). I downloaded the four failing job logs myself with `gh api …/actions/jobs/<id>/logs`. The db-tests log was missing from the orchestrator's copy.

### 16.1 Causes, checked independently
- **A: colour.**
  - pytest 9.2.0 `should_do_markup` (`_pytest/_io/terminalwriter.py:36-47`) checks `PY_COLORS` first, then `NO_COLOR`. After those, any non-empty `FORCE_COLOR`, `"0"` included, turns colour on. The CI env had `FORCE_COLOR: 0`, and the gate-fi log carries 152 ANSI sequences.
  - Effect on gate-fi: `check-gate-report: FAIL: log: no pytest summary line found` after `9 passed`.
  - Effect on static and db-tests: `19 failed`, with the same 19 ids in both jobs. My raw-log extraction gives 21 lines; the extra 2 are captured output of inner pytest runs (`E   FAILED …`), not test ids.
  - Local reproduction in `/home/user/crm` with `FORCE_COLOR=0` and no `PY_COLORS`: `19 failed, 398 passed`, the same 19 ids. With `PY_COLORS=0` and no `FORCE_COLOR`: `417 passed`. With both set: `417 passed`.
  - The checks failed closed: an unreadable summary or 0 passed is a FAIL. Cause A never produced a false PASS.
- **B: QA venv.**
  - Gate job log lines 585–670: `ModuleNotFoundError: No module named 'revenueos_api'` while collecting `tests/security/unit/test_token_clock.py`. That file hard-imports in gate mode (SR-06), and `check-gate-report` then reports FAIL: collection error, `0 passed`, compensating tests MISSING, floor `0 < 1286`. The control worked as designed.
  - None of the 5 committed versions of the `bootstrap` target installs `apps/api` or `packages/persistence` into `tests/.venv`. Checked: `b4fcd36`, `3304707`, `98d0a8a`, `b3a77b9`, `b225beb`.
  - The local `tests/.venv` holds editable installs of `revenueos_api` and `revenueos_persistence` dated 2026-12-12 10:27:34Z. That is after `b4fcd36` (10:11Z) and before `test_token_clock.py` was added (`3304707`, 11:12Z). They were installed by hand.
- **The fix.**
  - `PY_COLORS: "0"` replaces `FORCE_COLOR`. No other file sets either variable.
  - `bootstrap` installs `-e packages/contracts -e packages/persistence -e apps/api` with the same `-c lock-constraints.txt`.
  - No gate, check, audit, exclusion, floor or test changed.

### 16.2 What B means for the earlier local evidence
The earlier local G1–G3 results are still valid; only their reproducibility claim was wrong.
- The editable installs point at the working tree, so the tests exercised the code under review.
- The QA venv's 33 third-party packages are **identical** (`uv pip freeze` diff empty) to those of a venv built by the patched `make bootstrap` in a fresh clone.
- What was false is the implied statement that `make bootstrap` produces the environment the gate passed in.
- My own reviewer runs in §12–§14 used the same hand-extended venv, so the same applies to them.
- Dev-mode counts agree with this account. First hosted run: `19 failed, 660 passed, 604 skipped`. Orchestrator's fresh run after the patch: `695 passed, 603 skipped`. The difference is the 19 colour failures plus the 16 `test_token_clock` cases that now run instead of skipping as one module (660+19+16 = 695; 604−1 = 603).

### 16.3 Black-box and least privilege (D-20, SR-06)
- **Imports.** Only `tests/security/unit/test_token_clock.py` imports an implementation package. It is declared H-SEC-7 (function boundary, QA's own key and signer).
- **API under test.** Every script and fixture starts the API under test, migrations, seed and token tool by absolute root `.venv/bin/…` path. These are `qa_gate_env.sh:51,62,65`, `fi_stack.sh:151,237,267-269`, `gate-s01.sh:59,96`, `gate-a07.sh:61-160` and `demo-s01.sh:70-163`. The new `tests/.venv/bin/revenueos-*` scripts are never on the path used.
- **Database access.** DB privileges come only from the DSNs that `run-with-env.sh` / `qa_gate_env.sh` hand out. Importing `revenueos_persistence` gives code, not credentials.
- **Conclusion.** Neither assumption is broken. The black-box rule now rests on review alone (SR-56).

### 16.4 §8.10 against GitHub (REST, `gh api`)
- **Visibility.** `visibility=public`. The ruling itself ("Keep crm public", owner chat 2026-12-25 01:50Z) **cannot be verified by me**.
  - The 12 baselined history findings are therefore world-readable: placeholder values in `infra/local/.env.example` (9), `S01_TEST_PLAN.md`, `create_inspector_role.sh` and `test_migrations_db.py` (1 each).
  - ADR 1's condition "the owner rotates the local `infra/local/.env`" now matters. I did not read `.env` to check it.
- **Tag.** `refs/tags/audit/secret-baseline-7ac2c2f` is tag object `0fa4d04` → commit `7ac2c2f`, tagger date 01:51:02Z, unsigned. §8.10 does not claim it is signed. Who pushed it: see SR-54.
- **`main`.** It is at `87036fa`, the default branch, with parent `3cf2665`, `verification.verified=true` (committer `web-flow`). Compared with `3cf2665`, the only change is `docs/evidence/S00_GATE.md +8 -0` (§6 owner signature). Accurate.
- **Rulesets.** Both are active with 0 bypass actors.
  - `protect-main` (`refs/heads/main`): deletion, non_fast_forward, pull_request with 0 approvals and Code Owner review off, and the required check `S01 gate G1-G3 (…)`. The context string equals `ci.yml:190`. `strict=false`.
  - `protect-audit-tags` (`refs/tags/audit/*`): deletion, non_fast_forward, update.
  - Accurate.
- **PR 1.** Opened 04:39:50Z by the owner's account. `convert_to_draft` at 04:49:45Z. Now draft=true, head `c078d90`, base `main`/`87036fa`, mergeable. This matches the row, and the row now records the deviation from the §8.6 "draft PR" wording.
- **Append-only.** One hunk at the end of the file, 0 removed lines, "Nothing above this section is changed".

### 16.5 SR-51 for `main` = `87036fa`
- `main` is not an ancestor of HEAD. The merge ref `61de1e4` (parents `87036fa`, `c078d90`) differs from the head tree **only** by `docs/evidence/S00_GATE.md +8 -0`.
- No file under `tests/`, `infra/`, `.github/`, `apps/`, `packages/src` or the `Makefile` reads `S00_GATE.md` (grep empty). The secret-scan job on the merge ref covers the 8 lines and was green.
- So a green gate on the merge ref is valid evidence for the head SHA. **SR-51 is closed on this basis**, as a condition on the record only: the `S01_GATE.md` append must list the head SHA, the merge SHA and this one-file delta.

### 16.6 Reviewer runs (real summary lines)
| Run | Where | Result |
|---|---|---|
| `make bootstrap` (patched) | my own fresh clone of `c078d90` plus the two patched files (byte-identical to the working tree, `cmp`), `.env` from `.env.example` | exit 0. `tests/.venv` has `revenueos-api`, `-contracts`, `-persistence` as editables |
| `make gate-s01` (`PY_COLORS=0`, no `FORCE_COLOR`, as in CI) | same clone, 04:53–04:58Z | exit 0. `1286 passed, 1 warning, 3 excluded in 282.94s`. `check-gate-report [s01]: OK: 1286 passed, 3 EXCLUDED …, 0 failed, 0 errors, 0 skipped; compensating control verified: 4 named test(s), 5 testcase(s) PASSED; floor: 1286 >= 1286 passed, 38 required modules each passed`. `superuser-use-audit: 14202 log line(s) parsed, 3536 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`. `probe_roles_remaining=0`. The three sha256 values equal §8. 16 `test_token_clock` PASSED. 0 ANSI sequences in the log |
| `make gate-down`, then `make gate-fi` | same clone | exit 0 / exit 0. `9 passed in 23.21s`. `check-gate-report [fi]: OK: 9 passed, 0 failed, 0 errors, 0 skipped, 0 excluded`. `probe_roles_remaining=0` |
| `pytest tests/ci tests/security/test_superuser_guard.py` | `/home/user/crm` | `FORCE_COLOR=0`: `19 failed, 398 passed`. `PY_COLORS=0`: `417 passed`. Both set: `417 passed` |
| `make scan-secrets` | `/home/user/crm` | exit 0. `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`. 328 files, 34 commits |
| `make lint` / `actionlint` / `uv lock --check` | `/home/user/crm` | `All checks passed!` / exit 0 / `Resolved 66 packages` |
Not run by me: `make test STACK=gate`, `audit-superuser`, `gate-a07` (the orchestrator reports exit 0; I did not re-run them), `typecheck`, `scan-pins`.

### 16.7 Findings
| ID | Severity | Location | Finding | Action |
|---|---|---|---|---|
| SR-54 | **Medium** (owner action; not caused by this diff; does not block it) | GitHub: `gh api user` → the owner's handle; `gh api repos/…/crm` → `admin=true, maintain=true, push=true` | **The sessions' GitHub credential is the owner's account, with admin rights.** Two consequences. (1) Attribution: every agent action is recorded as the owner's. The `convert_to_draft` event, done by the orchestrator on instruction, shows the owner as actor, and commits made through the API are also `web-flow`-Verified. So "done by the owner" in §8.10 (the tag push, `main`) cannot be confirmed from GitHub data. I can confirm only that the owner's credential did it. (2) Controls: `protect-main` needs 0 approvals, so once G1-G3 is green, the session's credential could mark PR 1 ready and merge it. As admin it could also edit or delete either ruleset, and the git proxy's 403 does not apply to the REST API. "No merge to `main`" is enforced by `AGENTS.md` only. | Owner: give agent sessions their own machine account or GitHub App with the Write role (not Admin). Then require 1 approving review on `protect-main`; the owner's approval counts because the agent account is the author. Until then, record in `S01_GATE.md` that GitHub-side actions are attributable only to the credential. |
| SR-55 | Low (evidence record) | `S01_GATE.md` (append) | Local G1–G3 evidence ran in a QA venv extended by hand (§16.2). The results stand; the reproducibility statement did not. | Orchestrator: one appended sentence in the gate record, citing §16.2 and this round's bootstrap-built reproduction. |
| SR-56 | Low (forward control, S02) | `tests/` | `revenueos_api` / `revenueos_persistence` are now importable in every QA run, and no check limits which QA modules import them. Today only `test_token_clock.py` does. | S02: a `tests/ci` static check allowlisting the importers (one file today). |
| SR-57 | Info | `tests/ci/test_fi_stack_refusals.py:112` | `_local_env_ports()` reads `infra/local/.env`, so CI runs 12 fewer refusal cases than a local run (386+19 vs 417). The difference is environment-dependent; nothing is hidden. | None. |

### 16.8 Verdict and cleanup
**APPROVE FOR COMMIT** of the three files as they stand (this section included). The fix restores the CI-equals-local property without weakening any gate. I reproduced both causes. With the patch, a venv built only by `make bootstrap` passes `gate-s01` (exactly 1286 / 3, 0 violations, checksums equal §8) and `gate-fi`. SR-51 is closed as a record condition (§16.5). SR-54 is an owner action to take before relying on GitHub-side controls. SR-55 is a record sentence; SR-56 and SR-57 are later or informational. Branch only, never `main`. This is not an S01 pass: the hosted run must be green on the new head, and `S01_GATE.md` §7 must be signed.

Cleanup (05:00Z): `docker ps -a` shows only `revenueos-local-postgres-1`. It is Up and healthy, with StartedAt 04:42:38Z, before this round, and 0 restarts; I did not touch it. The gate and fi stacks I started are removed, the `revenueos-fi` volume is gone, ports 55433 and 58000 are free (bind test), and no `revenueos-api` process runs. I did not read or change `infra/local/.env`. My clone and logs are in my session scratchpad. Nothing was committed or pushed; the only file I changed in `/home/user/crm` is this one (append).

## 17. Hosted-CI evidence (`S01_GATE.md` §9, logs, README): pre-commit re-check (2026-12-25, 05:09–05:15Z)

Base: HEAD `78668fe`. Uncommitted: `docs/evidence/S01_GATE.md` `60 0` (one hunk, `@@ -101,0 +102,60 @@`), `README.md` `1 1`, and the untracked `docs/evidence/s01_gate_hosted_78668fe/` (11 files). No code, test, CI or infra file changed, so I ran no gate. I made no change on GitHub and only read from it.

### 17.1 §9 against GitHub and my own download of the logs
- **Run `51728748315`.**
  - `pull_request` event, attempt 1, head `78668fe7ca60…`, conclusion `success`, 05:02:18–05:07:34Z, PR `[1]`. PR 1 is draft=true, base `87036fa`.
  - `main` = `87036fa7ddcc…`.
  - The G1-G3 log prints `commit: b11983d8f51d…`. GitHub gives `b11983d` the parents `87036fa`, `78668fe`. Compared with `78668fe` the only change is `docs/evidence/S00_GATE.md +8 -0`, so the SR-51 statement in §9.1 holds.
  - `COMMIT` and `run.json` match the API.
- **The 7 logs.**
  - I downloaded every job log with `gh api …/actions/jobs/<id>/logs`. All 7 are **byte-identical** to the committed files (sha256), and each file name matches its job.
  - `sha256sum -c SHA256SUMS`: 9 × OK. `artifacts.json` equals the API values (5 artifacts, digests, expiry dates).
- **Every §9.2 value is in the log:**
  - G1-G3: `1286 passed, 1 warning, 3 excluded in 273.11s`; `check-gate-report [s01]: OK …`; audit `14201 … 0 violation(s)`; `probe_roles_remaining=0`; `RESULT: PASS`.
  - G4: `9 passed in 18.47s`, made of failure_injection 3+1+1 = 5 and throwaway SRQ-3 4; `check-gate-report [fi]: OK`.
  - A-07: `14 passed in 5.73s`; audit 0 violations.
  - db-tests: `1195 passed`, `150 passed`, `776 passed, 1 warning`, `695 passed, 603 skipped`, `make test: all suites passed`; audit 0 violations.
  - static: `All checks passed!`; `Success: no issues found in 46 source files`; `pin-check: 10 file(s) scanned, 0 finding(s)` (the `8 finding(s)` line is the self-test); `405 passed`.
  - secret-scan: `12 baselined …, 0 new`, PASS.
  - dependency-audit: `No known vulnerabilities found` × 2.
  - All 7 jobs ran on `ubuntu-24.04`, and the GITHUB_TOKEN permissions in each were `Contents: read, Metadata: read`.
- **SR-44.** The log has the three values in full, each equal to §8:
  - `7a3c66e9e1e6…87433208`
  - `88f2815fbb6a…8b376fe0`
  - `2af5ee465290…6e61e2a9`

  §9.3 states the comparison explicitly, so SR-44's condition is met.
- **SR-51, SR-54, SR-55 as recorded in §9.**
  - SR-51 (§9.1): correct.
  - SR-55 (§9.5.2): correct. The §1 runs on 2026-12-12 12:43–12:50Z postdate the hand install (10:27Z).
  - SR-54 (§9.5.3): correct as worded there; it is the attribution half only (see 17.4).
- **§9.6 against S01-ratified.** Every row matches §8.6 / §8.8 / §8.10: SR-24 acknowledged once and option (a); SR-27; the SR-25 tag created by the owner and protected; SR-22 local-only; `OD-` labels via the mapping table; owner actions (`.env`, demo, teach-back, §7 after CI is green).

### 17.2 Artifact not opened: does the log satisfy §8?
**Yes. The owner does not need to open the artifact for §8.**
- In `check_gate_report.py:478-482`, one string `text = report_text(...)` is printed and then passed to `args.report.write_text(text)` in the same process. A failed write raises, the exit code is non-zero, and `gate-s01.sh:156` (`|| rc=1`) turns the result into FAIL. The log shows `RESULT: PASS`.
- `gate-s01.sh:156` passes `--report "$ART/gate-exclusions-report.txt"`, which is `build/gate-s01/`.
- The checked-out `check_gate_report.py` is the head's, because the merge delta is one doc file.
- The upload step found 6 files and printed digest `e5a41a3b…f0776`, equal to the API digest.

The log therefore carries the file's checksum lines by construction. Opening the zip before 2027-01-24 is an optional extra confirmation, not a condition.

### 17.3 Is anything in the logs unfit for permanent public storage?
**No.** Checked on all 7 logs:
- Credential patterns: 0 hits each for `gh?_`/`github_pat_` tokens, `eyJ` JWTs, `Bearer` tokens, private-key headers, URL passwords, AWS/Slack/OpenAI/Google key shapes.
- Masking: the 20 `***` occurrences are GitHub's masking (`token: ***`, `AUTHORIZATION: basic ***`); there are 0 unmasked basic-auth headers.
- The only "password" lines are the 12 baseline listings: file, rule, line and commit, no values.
- Personal data: 0 e-mail addresses, 0 private IP addresses, 0 occurrences of the owner's commit-author name; only the public handle appears.
- The working-tree secret scan, which includes the 11 new files, gives `secret-scan: PASS …` (339 files, 35 commits), exit 0.

### 17.4 Correction to SR-54 (§16.7), with the evidence I have
In §16.7, "the git proxy's 403 does not apply to the REST API" is **too broad**, and I withdraw it.
- The agent proxy filters GitHub API calls by path. In this round, read-only `GET`s on `actions/secrets`, `actions/variables` and `environments` were refused with HTTP 403 ("not permitted through this proxy").
- The orchestrator reports that creating a tag ref through REST was refused with "Write access to this GitHub API path is not permitted through this proxy".
- `convert_to_draft` was allowed.
- Merge and ruleset writes are untested, on purpose; I did not test them.

Corrected statement:
- The session's credential is the owner's account with `admin=true`. What a session can do with it is limited by proxy path rules. Those rules are outside the repository, are not evidenced controls, and I have not mapped them.
- `protect-main` alone (0 approvals) would not stop a merge by that credential.
- The attribution half of SR-54 stands unchanged.

SR-54 stays **Medium, owner action**, with the same remedy: a separate agent account or App with the Write role, plus 1 required approval.

### 17.5 Append-only and "not passed"
- `S01_GATE.md`: 0 removed lines; §1–§8 unchanged. §9 says "**S01 is still NOT passed until the owner signs §7**", and §7 stays unticked.
- `README.md` now says "hosted CI green, gate awaiting the owner's sign-off". That is true for `78668fe` and does not claim a pass.

### 17.6 Findings and runs
| ID | Severity | Location | Finding | Action |
|---|---|---|---|---|
| SR-58 | Info (record) | `S01_GATE.md` §9.1 "no repository secrets" | I can confirm that `ci.yml` references no `secrets.*` (the one hit is a comment, line 11) and that every job's token is read-only. I cannot list the repository's secrets (proxy 403). As a statement about the run it is true: no secret was exposed to it. | None. Optionally write "the workflow references no secrets". |
| SR-59 | Info | `README.md:8`; §9.5.4 | The evidence commit moves the head. CI runs again, and `protect-main` evaluates the newest head. | If that run is not green, append to §9 and correct the README. |

Runs:
- My log downloads and checks above.
- `make scan-secrets`: exit 0, PASS.
- `pytest tests/ci -q`: `404 passed in 26.81s`.
- `make lint`: `All checks passed!`

Not run by me this round: any gate (no code changed), `scan-pins`.

At 05:12Z `docker ps` could not reach the Docker daemon. I did not start or stop dockerd in this round and ran no container.

**Verdict: APPROVE FOR COMMIT** of `S01_GATE.md` §9, `README.md` and the 11 evidence files as they stand. SR-44 is met. SR-51 is closed as recorded. SR-54 is corrected (17.4) and remains an owner action. Branch only, never `main`. This is not an S01 pass: `S01_GATE.md` §7 must be signed. Nothing was committed or pushed; the only file I changed is this one (append).

## 18. Audit interpreter fix (owner's demo on Python 3.10) and §8.11: pre-commit re-check (2026-12-25, 06:56–07:12Z)

Base: HEAD `ced003c`. Uncommitted:
- `Makefile` `4 2`
- `infra/local/demo-s01.sh` `1 1`, `gate-s01.sh` `1 1`, `gate-a07.sh` `2 2`
- `infra/local/README.md` `4 0`
- `docs/decisions/S01-ratified.md` `8 0`

`git diff --stat ced003c -- tests apps packages .github docs/evidence docs/specs` is empty (before this section). My runs used my own fresh clone of `ced003c`, with `infra/local/.env` copied from `.env.example`, and with `/tmp/…/scratchpad/shim310` (Python 3.10.20) first on `PATH` and no `FORCE_COLOR`. The patched files are byte-identical to the working tree (`cmp`).

### 18.1 The audit is not weakened (item 1)
- **Diff scope.** Each change replaces only the interpreter: `python3 -I` becomes `.venv/bin/python -I` (scripts) or `$(VENV)/python -I` (Makefile). Script path, arguments (`--app-user revenueos_app --operator-windows "$OPWIN" --operator-app-names psql`; Makefile: the log, `--operator-app-names psql`, `opwin_args`), window files and exit handling (`|| rc=1`, `if …; then ok else FAIL`) are unchanged. `-I` is kept. The audit imports only the stdlib.
- **Missing `.venv`.**
  - `demo-s01.sh:70` refuses at the prerequisite check (exit 2).
  - `scan-pins` and `audit-superuser` now start with `$(need_venv)` (exit 2).
  - In `gate-s01.sh:150` and `gate-a07.sh:199`, a missing interpreter exits 127, so `rc=1` and RESULT FAIL.
  - Gate checkers already ran with `tests/.venv/bin/python` (`gate-s01.sh:155`, `gate-fi.sh:86`).
- **Reproduced.** Unpatched `make demo` under 3.10: `Checks: 15 as expected`, then `ImportError: cannot import name 'UTC' from 'datetime'`, `DEMO RESULT: FAIL`, make exit 2, cleanup complete. This is the owner's result, and it failed closed. `python3.10 -I audit_pg_connections.py --self-test` gives the same ImportError, exit 1.
- **Your `audit-superuser` result.** Your reading of the 21 violations is confirmed by the code. `Makefile:49` uses `build/test/operator-windows-gate.txt`, and only when its first line names this container. `gate-s01.sh:44` writes `build/gate-s01/operator-windows.txt`. On a gate-s01 stack the target therefore sees no window, counts the probe and inspector sessions as violations, and fails closed. This is no defect.

### 18.2 The remaining `python3` calls (item 2)
**No false PASS on an older Python.**
- **Security-relevant users.** These are `check_pins.py` (S01-SEC-75), `gitleaks_baseline.py` and the `secret_scan.sh` heredocs (S01-SEC-73). The scripts use `set -euo pipefail`, and the heredoc verdicts must start with `ok`.
- **Same results on 3.10.** With `python3` = 3.10.20, `make scan-pins` (exit 0, output identical to 3.13) and `make scan-secrets` (exit 0; self-tests (a) (v) (b) (c) (d) (e) ok; `secret-scan: PASS …`) give the same results as on 3.13.
- **Crashing `python3`.** With a `python3` that crashes (a shim that prints a traceback and exits 1), `make scan-pins` exits 2 and `make scan-secrets` exits 2 with `secret-scan: FAIL: the history check could not establish …`.
- **Other one-liners.** Port and readiness probes, the ready-body echo, the SBOM format assert and random-value generators are preconditions or self-test inputs. A failure refuses or makes the self-test fail.
- **One soft spot (Info, not tested).** In `tests/fixtures/fi_stack.sh:244-256`, `$(pw)` runs inside a heredoc, where `set -e` does not catch a failure. A broken `python3` would write empty passwords into the throwaway env file. PostgreSQL init should then refuse the empty superuser password, so the stack would not come up. Optional hardening: generate the values into variables before the heredoc.

### 18.3 §8.11 against GitHub (item 3)
- **Append-only.** One hunk at the end (`@@ -309,0 +310,8 @@`), 0 removed lines.
- **Ruleset `30478315` (`protect-main`).**
  - Active, 0 bypass actors, `updated_at` 2026-12-25T05:58:59Z.
  - The required context is 100 characters, `integration_id` 15368, and ends `SRQ-1 E...`.
  - On `ced003c`, the 7 check runs all have conclusion success and app `github-actions`/15368. The G1-G3 check run's name is exactly that 100-character string.
  - The `ci.yml:190` job name is 112 characters.
- **What I can and cannot confirm.** The facts in §8.11 are confirmed. "It failed closed: no merge was possible" matches how GitHub treats a required context that never reports, but the earlier state cannot be observed now: the ruleset history API returned 403 to this session. Who made the 05:58Z change is attributable only to the credential (SR-54).
- **Correction to my §16.4 (SR-62).** I compared the ruleset context with `ci.yml:190` and called it "Accurate". That was wrong about its effect: GitHub reports at most 100 characters, so the 112-character context could never be satisfied. It failed closed rather than open.
- **Merge state now.** With the corrected rule, PR 1 reads `mergeable_state=clean`; only the draft state blocks a merge. This makes SR-54 (0 approvals; the session credential is admin) concrete.

### 18.4 README claims (item 4)
- **"`python3` (any version from 3.10)".** Only 3.10.20 (you and me) and 3.13 were run. A minimum is fine; "any version" is broader than the evidence.
- **"Compose v2 (2.24.4 or newer)".** Untested. It comes from when the `!override` tag used in `docker-compose.gate.yml:39,41` appeared. Compose here is v5.7.1; the CI logs do not print a Compose version.
- **"the scripts use that one, not the system Python, for the project's tools".** This is inaccurate. Only the connection-log audit and the A-07 preload moved to `.venv`. `check_pins.py`, `gitleaks_baseline.py`, the `secret_scan.sh` heredocs and the shell one-liners still use the system `python3`.

### 18.5 Runs (real summary lines)
| Run (my clone, 3.10 first on PATH, sequential on the gate stack) | Result |
|---|---|
| `make demo`, unpatched `ced003c` | 15 as expected, then the ImportError above; `DEMO RESULT: FAIL`; make exit 2 |
| `make demo`, patched | exit 0; `Checks: 15 as expected, 0 different`; `[ok] no superuser database session over the network`; `DEMO RESULT: PASS`; gate stack removed |
| CI sequence: `make up STACK=gate`, `make test STACK=gate`, `make audit-superuser STACK=gate` | 0 / 0 / 0. `1195 passed`, `150 passed`, `776 passed, 1 warning`, `695 passed, 603 skipped`, `make test: all suites passed`. `superuser-use-audit: 1326 log line(s) parsed, 329 connection(s) received, 47 revenueos_app TCP session(s), 0 violation(s)`; operator sessions 4 (init 4). The stale windows file of the earlier stack was ignored (fail closed, as designed) |
| `make gate-a07` | exit 0; `14 passed in 7.47s`; audit `0 violation(s)`; `RESULT: PASS` |
| `make gate-s01` | exit 0; `commit: ced003ca3ca4…`; `1286 passed, 1 warning, 3 excluded in 258.96s`; `check-gate-report [s01]: OK …`; audit `14197 … 54 revenueos_app TCP session(s), 0 violation(s)`; `probe_roles_remaining=0`; the three sha256 values equal §8 |
| `make gate-down` after each | exit 0 |
| `make scan-pins` / `make scan-secrets` under 3.13, 3.10 and a crashing `python3` (main repo) | 0 / 0 / **2**, and 0 / 0 / **2** (18.2) |
| `pytest tests/ci -q` / `make lint` (main repo) | `404 passed in 24.55s` / `All checks passed!` |

Not run by me: `make gate-fi` (`fi_stack.sh` and the `gate-fi` target are unchanged; you report exit 0, 9 passed under 3.10) and `actionlint` (`ci.yml` is unchanged).

### 18.6 Findings
| ID | Severity | Location | Finding | Action |
|---|---|---|---|---|
| SR-60 | Low (accuracy) | `infra/local/README.md`, new prerequisites note | The version claims are broader than the evidence (18.4, bullets 1–2). | **C1:** say "`python3` 3.10 or newer (tested with 3.10.20 and 3.13)", and "Compose 2.24.4 or newer (needed for the `!override` tag; not tested on older versions)", or equivalent. |
| SR-61 | Low (accuracy) | same note, last sentence | It overclaims which scripts use the project's Python (18.4, bullet 3). | **C2:** say that the connection-log audit and the A-07 preload run with the project's Python 3.13, and that the other helper scripts use the system `python3`. |
| SR-62 | Info (record correction) | my §16.4 "Rulesets" bullet | I compared the context with `ci.yml`, not with the reported check name. §8.11 records the correction. | None beyond this note. |
| SR-63 | Low (forward control; owner) | `protect-main` required check; `.github/CODEOWNERS` | Any GitHub Actions check run with this name satisfies the rule. A PR can change `.github/workflows/ci.yml`, which CODEOWNERS does not list, and Code Owner review is off (SR-42). The check therefore proves "the PR's own workflow reported a green job of this name". What ties it to the reviewed gate is the reviewer's `ci.yml` diff check at each head and the §8 checksums in the log. | When Code Owner review becomes usable (SR-42/SR-54 remedy), add `/.github/workflows/` to CODEOWNERS. Until then, keep the per-head `ci.yml` diff check in each review. |

### 18.7 Verdict and cleanup
**APPROVE WITH CONDITIONS.** The script and Makefile changes and §8.11 are approved as they stand. They fix the owner's failure without weakening the audit, and with 3.10 as the system Python the demo, the CI db-tests sequence, `gate-a07` and `gate-s01` all pass. C1 and C2 are README wording only, and I can confirm them by diff with no re-run. SR-54 (Medium, owner) is now concrete (18.3). Branch only, never `main`. This is not an S01 pass: `S01_GATE.md` §7 must be signed.

Cleanup (07:10Z):
- `docker ps -a` shows only `revenueos-local-postgres-1` (StartedAt 06:54:54Z, before my runs, 0 restarts; untouched).
- No gate or fi stack or volume is left, ports 55433 and 58000 are free (bind test), and no `revenueos-api` process is running.
- I did not touch `/home/user/crm/infra/local/.env`.
- Nothing was committed or pushed, and nothing was changed on GitHub. The only file I changed in `/home/user/crm` is this one (append).

**18.1 C1/C2 check (2026-12-25, 07:12Z): C1 and C2 accepted; APPROVE FOR COMMIT.**
- `infra/local/README.md` (`5 0`) now reads:
  - "Compose 2.24.4 or newer (needed for `!override`; not tested on older versions)" (C1).
  - "`python3` 3.10 or newer (tested with 3.10.20 and 3.13)" (C1).
  - That the API, migrations, tests, connection-log audit and A-07 preload run with the project's Python 3.13, while the pin check, the secret scan and small helper commands use the system `python3` (C2).
- Info: the tests run in `tests/.venv`, a separate venv created with the same Python 3.13 (`Makefile:94`, `uv venv --python $(PYTHON_VERSION)`), not in `.venv` itself. The version statement is correct, and no change is needed.
- `Makefile`, `demo-s01.sh`, `gate-s01.sh` and `gate-a07.sh` are byte-identical to the files I tested in §18.5 (`cmp`). `S01-ratified.md` is still `8 0`, and nothing under `tests/`, `apps/`, `packages/`, `.github/` or `docs/specs` changed since `ced003c`.
- No re-run was needed.
- SR-54 (Medium) and SR-63 (Low) remain owner actions.
- Branch only, never `main`; this is not an S01 pass.

## 19. `S01_GATE.md` §10 and the owner's demo files: pre-commit re-check (2026-12-25, 07:18–07:22Z)

Base: HEAD `f84a471`. Uncommitted: `docs/evidence/S01_GATE.md` `36 0` (one hunk at the end, `@@ -161,0 +162,36 @@`) and the untracked `docs/evidence/s01_owner_demo/` (3 files; `sha256sum -c SHA256SUMS`: 2 × OK). `git diff --stat f84a471 -- tests apps packages .github infra Makefile README.md docs/decisions docs/specs` is empty.

### 19.1 §10.1 against GitHub and my own log download
- **Run `51745374907`.** `pull_request`, attempt 1, head `f84a471b9548…`, `success`, 07:12:05–07:18:02Z, PR `[1]`. All 7 jobs `success`.
- **Merge ref.** The G1-G3 log prints `commit: e0fc0063d682…`. `e0fc006` has parents `87036fa` and `f84a471`. Compared with `f84a471`, the only change is `docs/evidence/S00_GATE.md +8 -0`. `main` is `87036fa`.
- **Scripts.** `f84a471`'s `Makefile`, `demo-s01.sh`, `gate-s01.sh` and `gate-a07.sh` are byte-identical to the files I ran in §18.5.
- **Every value is in the logs I downloaded:**
  - G1-G3: `1286 passed, 1 warning, 3 excluded in 305.41s`; `check-gate-report [s01]: OK …`; audit `14210 … 0 violation(s)`; `probe_roles_remaining=0`; `RESULT: PASS`. The three checksums in full equal §8 (`7a3c66e9…87433208`, `88f2815f…8b376fe0`, `2af5ee46…6e61e2a9`).
  - G4: `9 passed in 18.62s`, `check-gate-report [fi]: OK`.
  - A-07: `14 passed in 5.75s`, audit 0 violations.
  - db-tests: `1195 passed`, `150 passed`, `776 passed, 1 warning`, `695 passed, 603 skipped`, `make test: all suites passed`, audit 0 violations.
  - static: `All checks passed!`, mypy 46 files no issues, `pin-check: 10 file(s) scanned, 0 finding(s)`, `405 passed`.
  - Secret scan: PASS.
  - Dependency audit: `No known vulnerabilities found` × 2.
  - The gate ran on CPython 3.13.14.
- §10.1 is correct.

### 19.2 The owner's demo files (§10.2)
**The text is consistent with the demo at those commits.**
- **Normalised diff.** I replaced UUIDs, timestamps, the fingerprint prefix and the two absolute paths with placeholders, then compared each file with my own §18.5 run of the same scripts under Python 3.10.
  - `run2-f84a471-PASS.txt` is **identical** to my patched run.
  - `run1-ced003c-FAIL.txt` is identical to my unpatched run except for one line: my output ends with make's own `make: *** [Makefile:223: demo] Error 1`, which the file does not contain.
- **Traceback.** It cites `audit_pg_connections.py` line 51, which matches the file. It names `/usr/lib/python3.10/datetime.py`, Ubuntu's system Python 3.10.
- **Timestamps.** The UUIDv7 time prefixes decode to 06:20:23.629Z (run 1) and 07:17:31.116Z (run 2), which match each run's `created_at`. Run 1 falls between the `ced003c` (05:14Z) and `f84a471` (07:11:58Z) commit times. Run 2 is after the `f84a471` push (CI started 07:12:05Z).
- **Tenant.** Tenant A `019b1a00-5eed-7000-8000-00000000000a` is the fixed synthetic id from `packages/persistence/src/revenueos_persistence/seed.py:63`.
- **Limit.** This shows consistency only. The repository cannot show *who* ran the demo, on which machine, or that the clone was fresh. The files are text the owner pasted, extracted by the orchestrator, and anyone running the same commit gets the same text. §10 does not say this, and §10.3 records "Done by the owner" as a fact (C1).

### 19.3 `.env` wording (§10.3)
- The row correctly leaves the confirmation to the owner. That the session did not see the values is the orchestrator's statement; I cannot check it.
- Two gaps:
  - The row does not name *which* `.env` was rotated.
  - It implies that rotating the demo clone's `.env` settles §6 item 5 / ADR 1 ("the owner rotates the local `infra/local/.env`"). That item concerns every working copy used for a local stack, and those copies include the session checkout at `/home/user/crm/infra/local/.env`. That file was not touched by this change, and I have not read it.
- This is condition C2.

### 19.4 Public suitability (item 4) and "not passed" (item 5)
- **Content.** Both files are plain ASCII with no CR characters. Credential patterns (`gh?_`, `eyJ`, `Bearer`, private key, URL password, `password`/`secret`/`token`): 0 hits.
- **What is in them.**
  - IPs: only `127.0.0.1`.
  - `@`: once, in `b2b_technology_services@0.1.0`.
  - Paths: only `/home/user/revenue-os-demo/…`, a generic path.
  - Identifiers: synthetic tenant and principal ids, and run timestamps.
  - Nothing that should not be public.
- **Secret scan.** `make scan-secrets` with the new files gives `secret-scan: PASS …` (342 files, 37 commits), exit 0.
- **Not passed.** §10 is append-only (0 removed lines) and says "S01 is still NOT passed until the owner signs §7". Nothing reads as a pass, except that "Done by the owner" pre-fills an attestation that §7 asks the owner to make (C1).

### 19.5 Verdict
**APPROVE WITH CONDITIONS** (wording in `S01_GATE.md` §10 only; I can confirm by diff with no re-run):
- **C1:**
  - In §10.2, add one sentence: the files are the owner's pasted terminal text, extracted by the orchestrator; their consistency with the demo at each commit was checked (`S01_SECURITY_REVIEW.md` §19.2); who ran them and on which machine is the owner's statement, confirmed in §7.
  - Also name what was left out (the shell prompt lines and, in run 1, make's own `Error 1` line, if the paste had it).
  - In §10.3, change "Done by the owner (§10.2)" to "Reported by the owner (§10.2); the owner confirms in §7".
- **C2:** in the §10.3 `.env` row:
  - Name the file: the `.env` of the owner's demo clone.
  - Add that §6 item 5 / ADR 1 covers every local `infra/local/.env` the owner has used, including any earlier working copy, and that the owner confirms this in §7.

No finding beyond C1/C2. SR-54 (Medium) and SR-63 (Low) remain owner actions. Runs this round: my log downloads and checks, the normalised diffs, `make scan-secrets` (PASS). No gate was run, because no code, test, CI or infra file changed. Nothing was committed or pushed, and nothing was changed on GitHub. The only file I changed is this one (append).

**19.1 C1/C2 check (2026-12-25, 07:22Z): C1 and C2 accepted; APPROVE FOR COMMIT.**
- **C1, §10.2.** It now says three things: the files are the owner's pasted text, extracted by the orchestrator; prompt lines were left out, and so was make's `Error 1` line in run 1, which the orchestrator states the paste contained; the reviewer checked consistency (§19). It adds that who ran the demo and where is the owner's statement, confirmed in §7. The opening sentence still describes the run in the owner's terms, but the added sentence qualifies it, which is enough.
- **C1, §10.3.** The demo row now reads "Reported by the owner (§10.2); the owner confirms in §7".
- **C2.** The `.env` row now names `infra/local/.env` in the owner's demo clone. It also says §6 item 5 (ADR 1) covers every local `infra/local/.env` the owner has used, including any earlier working copy.
- **Scope.** `S01_GATE.md` is still one hunk at the end with 0 removed lines. The two demo files and `SHA256SUMS` are unchanged (`sha256sum -c`: 2 × OK; same sums as in §19). Nothing outside `docs/evidence` changed since `f84a471`.
- **Status.** No re-run was needed. SR-54 (Medium) and SR-63 (Low) remain owner actions. Branch only, never `main`; this is not an S01 pass.
