# S01 Test Plan: Transactional Goal Intake

| Field | Value |
|---|---|
| Stage | Written in S00 (tests come before implementation). Executes in S01. |
| Owner | QA workstream (owns `tests/**` and this file) |
| Sources | Blueprint v2 §8.1, §9.2–9.3, §9.6, §10.1–10.2, §16.3, §17.1–17.4, §19.3–19.5; kickoff §4 (ROS-001..010, EXIT S01); `docs/evidence/S00_EXECUTION_PLAN.md` shared conventions |
| Repository revision when written | `2e36c93` (tests not yet committed) |
| Status (4) | 2026-12-12, HEAD `97f659c` (QA changes uncommitted), contracts **v0.3.2**: the full suite in **gate mode** against the local S01 API (§9 R32, final): `1119 passed, 3 excluded`, exit 0, 0 failed, 0 skipped. The 3 EXCLUDED are the Q-98 (SRQ-1) named exclusion of S01-SEC-80 / Q-71 (Q-9) N5 (`tests/gate_exclusions.toml`, S01-ratified §8.5), reported as EXCLUDED, never as passed. Failure injection **5/5 passed** in gate mode on the throwaway stack `revenueos-fi` (R27), together with the Q-100 (SRQ-3) boot rows (4/4); the stack was removed afterwards (probe roles 0, containers 0, volume removed). `make gate-a07` → `RESULT: PASS` (R31). Developer run `528 passed, 603 skipped` (R33). This is still not the S01 gate: §10 rule 1 (reviewer reproduction, human sign-off) applies. |
| Status (3, superseded) | 2026-12-12, HEAD `b4fcd36` (QA changes uncommitted): the full suite has run in **gate mode** against the local S01 API on `revenueos_test` (§9 R21): `3 failed, 770 passed`, the 3 failures being Q-71 (Q-9) N5 (row 80, BLOCKED Q-98 (SRQ-1)). Failure injection ran as a separate invocation (R22): FI-001..003 pass; FI-010 and the DB-outage row fail in gate mode because the destructive restart/stop commands were not provided (shared local PostgreSQL). `make gate-a07` → `RESULT: PASS` (R24). This is still not the S01 gate: §10 rule 1 (reviewer reproduction, human sign-off) applies. |
| Status (2, superseded) | **No HTTP test has run against an S01 API yet.** The Q-65 (ADR-Q6) / profile-safety boot matrix has run against the real `revenueos-api` process (§9 R16, integration layer). The S01 migration `0001_a07` exists (persistence package) and the A-07 DB-level rows have run against it (§9 R9–R13) at the **integration** layer only; the API and the seed command do not exist, so nothing here is e2e evidence (S01_SECURITY_TEST_LIST §2.1). Section 9 lists every run so far. |
| Amended (4) | 2026-12-12 for S01-ratified §8.5 (fourth ruling set) and contracts **v0.3.2**: **SR-15** (BLOCKED is one structured signal, `report_blocked`; collection-time skips fail in gate mode; gate mode refuses `-s`; printed BLOCKED never passes), **Q-98 (SRQ-1)** named exclusion of S01-SEC-80 (EXCLUDED, fail closed, §7.1), **Q-99 (SRQ-2)** e2e (`unhandled_exception` → clean 500), **Q-100 (SRQ-3)** (indirect superuser membership, throwaway stack only), failure injection on a **throwaway PostgreSQL** (`tests/fixtures/fi_stack.sh`), `spend_window_tz` boot rows, SEC-81 cross-field / fingerprint / compatibility-form cases, SR-21 (SEC-33 description fixed; the forced-label tautology replaced by an access-log assertion), CT-033/033b on `db_now` and CT-037..038. |
| Amended (3) | 2026-12-12 for the S01 follow-up round: contracts **v0.3.1** (13 codes: `method_not_allowed` 405 with `Allow`; Q-71 (Q-9) starts with route 404 and method 405), **SR-06** (BLOCKED, `requires_env` misses and skips **fail** in gate mode), **SR-05** (FI-001/002 exactly 503 `dependency_unavailable` + `Retry-After`), **Q-84 (PROBE-01)** (`probe_` roles, test DB only, dropped in teardown), forced-429 rows (4a/4b/5a/5b, SEC-88), 405 rows (61(c)→78, 64, 66, 78, R-a…R-d), SR-08 `token_config`, `@sec(38)` re-tagged 77, and the previously unimplemented rows listed in §6.5. |
| Amended (2) | 2026-12-12 for contracts **v0.3.0** and S01-ratified §8 / §8.2 / §8.3: role-named DSNs only (retired names refused), Q-71 (Q-9) error order (replaces D-04) with the HTTP_ERRORS §2.5 adjacent-pair tests, the number rule, `spend_cap_reached` (12 codes), `paused_budget`, Q-72 (Q-10) streaming 413, Q-65 (ADR-Q6) boot matrix, and the S01 security rows the backend hooks now allow (§6.5). |
| Amended | 2026-12-12 for contracts v0.2.0 and the ratified decisions (`docs/decisions/S01-ratified.md`): D-01/D-03 code rename, D-02 envelope, D-06 inspector, D-09 202-only, D-10 `next`, REV-13 tamper fix; `tests/security/` (D-07) and `tests/ci/` added. |

---

## 1. Scope

**In scope (S01 only):**
- `POST /v1/goals` and `GET /v1/goals/{id}`
- the synthetic tenant principal
- the four S01 tables: `tenants`, `goals`, `goal_requests`, `outbox_events`
- the `goal.created` outbox event
- idempotency and concurrency
- structured errors (401/403/404/409/422)
- liveness and readiness endpoints
- atomic rollback
- restart persistence
- synthetic seed data

**Out of scope for S01 (blueprint §16.3 non-goals):** outbox relay and Temporal, agents and LLMs, voice, real providers, UI, load/SLO, cloud. The plan does not cover these, and they must not be inferred from these tests.

## 2. Strategy by layer

| Layer | Location | Tool | What it proves | Needs |
|---|---|---|---|---|
| Unit / contract | `tests/contract/` (CT-xxx) | pytest + `revenueos_contracts` | Schemas reject `tenant_id`, unknown fields and `outbound_enabled=true`. The canonical hash ignores key order and whitespace and is type-sensitive. Idempotency-key grammar. Error codes. Envelope registry. | contracts package only |
| Contract over HTTP | `tests/acceptance/test_validation.py`, `test_goal_create.py` | httpx | The API enforces the same contracts on the wire: 202 body shape, ErrorV1 shape `{code,message,request_id,details}`, no internal leakage. | running API |
| Integration against **real PostgreSQL** | all of `tests/acceptance/` | httpx + psycopg (read-only) | Row-level evidence for every claim: exactly 1 `goals`, 1 `goal_requests` and 1 `outbox_events` row per accepted goal, and zero rows for rejected requests. Rows are found by a unique synthetic marker and by whole-table row-count deltas. | API + DB + 2 tokens |
| Concurrency | `tests/acceptance/test_concurrency.py` | 16 threads released by a `threading.Barrier`, one connection each | Database uniqueness, not check-then-insert: N identical requests produce one goal, one request row and one event. N different bodies under one key produce one winner, and every other request gets 409. | same |
| Security, DB level (A-07 GATE) | `tests/security/test_rls.py` (S01-SEC-01…07) | psycopg as `revenueos_app` + D-06 inspector | RLS fails closed on every catalog-discovered tenant table: catalog ratchet, no context → 0 rows / INSERT 42501, connection and pool reuse, bad context values, WITH CHECK across tenants. Non-vacuity fixture (S01-SEC-02) fails, never skips. | migrated `revenueos_test`, inspector, seeded T_A/T_B rows |
| Security, HTTP (A-07 GATE) | `tests/security/test_rls.py::test_pool_interleaving_e2e` (S01-SEC-08) | httpx + inspector | Interleaved tenants over a pool of one DB connection never see each other's data. Skips with reason until the API exists. | API with `REVENUEOS_DB_POOL_SIZE=1` |
| CI static checks | `tests/ci/` (S01-SEC-21, S01-SEC-23) and `tests/security/test_superuser_guard.py` (S01-SEC-18) | scripts + pytest | No BYPASSRLS / RLS or role weakening in any migration; no superuser DSN in the repository; a superuser DSN in the environment ends the run with exit code 3 before any connection. Each has a negative self-test. | repository only |
| Security (negative) | `test_auth_and_tenancy.py` and `@security` cases | httpx + psycopg | 401 on missing, garbage, tampered or wrong-scheme credentials, with **no DB write**. Cross-tenant GET returns 404, indistinguishable from a random id. Client-supplied tenant headers are ignored. Client-supplied `tenant_id`, capabilities, risk, status or ids are rejected with 422. Optional 403. | same |
| Failure injection | `tests/failure_injection/test_atomic_rollback.py` | API started with a fault hook | A forced exception between the goal insert and the outbox insert answers exactly **503 `dependency_unavailable` with `Retry-After`** (SR-05), persists nothing, does not reserve the key (a later healthy request gets 202 and its replay the same goal), and leaks nothing about the fault. The hook cannot be triggered by a request header. | `REVENUEOS_FAULTY_API_URL` |
| Restart persistence | `tests/failure_injection/test_restart_persistence.py` | `REVENUEOS_RESTART_CMD` | After restarting API and PostgreSQL, the goal reads back the same, rows are unchanged, replay still dedupes, and isolation still holds. | `REVENUEOS_RESTART_CMD`, or the manual procedure in §7.2 |

Independence rules (blueprint §18.1 QA role):
- The suite imports **no implementation code**. The API is a black box over HTTP.
- The database is only *read*: every query runs in a `READ ONLY` transaction.
- Contract tests are written against the agreed names, not copied from `packages/contracts/tests`.

## 3. Hooks and conventions the implementation must provide

| # | Requirement | Used by |
|---|---|---|
| H1 | `REVENUEOS_FAULT_INJECT=after_goal_insert` makes `POST /v1/goals` raise **inside** the DB transaction after the `goals` insert (and after `goal_requests`, if that is written first) and **before** the `outbox_events` insert. The response is 5xx with an ErrorV1-shaped body. The variable is honoured **only** in test mode (for example `REVENUEOS_ENV=test`), and the process **refuses to start** if it is set in any other mode. It is never controllable per request. | FI-001..003 |
| H2 | A second API process can run with H1 against the same database as the normal API. | FI-001/002 |
| H3 | `/health/live` (no auth) and `/health/ready` (200 when PostgreSQL is reachable). | ACC-060/061, FI-010 |
| H4 | Seed creates ≥2 synthetic tenants and signed synthetic tokens for one principal in each, plus optionally a tenant-A principal without `goal.create`. Tokens are delivered by environment variable, never committed. | all |
| H5 | A local-only **read-only inspection DB role** (see §4). | all DB assertions |
| H6 | `GoalAcceptedV1` replay returns the *original* `goal_id` and `event_id` with status 202. The response `event_id` identifies the committed outbox event (the test checks that it appears in the outbox row). | ACC-002, ACC-010 |

## 4. Environment

| Item | Value |
|---|---|
| OS / Python | Linux, CPython ≥3.12. Written and run on 3.13.18. |
| Package tool | uv 0.11.32. Venv at `tests/.venv`, which is gitignored. |
| Test dependencies | `tests/requirements-test.txt`, all exact pins: pytest 9.2.0, httpx 0.29.0, psycopg[binary] 3.3.10, cryptography 51.0.1 (token helper, S01_SECURITY_TEST_LIST §3.4), psycopg-pool 3.3.4 (S01-SEC-05), plus their transitive dependencies |
| Contracts | `uv pip install -e packages/contracts` (**v0.3.1**; pydantic 2.14.4 pinned by that package) |
| Database | PostgreSQL from `infra/local/docker-compose.yml` (platform workstream). Must be a real PostgreSQL, never SQLite or a mock. |
| Inspection role (D-06) | `REVENUEOS_INSPECTOR_DATABASE_URL`. Role `revenueos_qa_inspector`: `LOGIN NOSUPERUSER BYPASSRLS NOINHERIT`, `default_transaction_read_only=on`, CONNECT only on `revenueos_test`, SELECT only. Created by the test fixture `tests/fixtures/create_inspector_role.sh` (never by a migration), run once by the operator **outside** the test process via `docker compose … exec -T postgres psql` over the container's Unix socket (Q-61 (ADR-Q2) default; needs owner acknowledgement). Idempotent; re-run after every migration (`GRANT SELECT ON ALL TABLES` covers existing tables only). Every inspector connection is identity-checked: superuser → exit 3; not BYPASSRLS or not read-only → exit 3. |
| App role (DB-level security rows) | `REVENUEOS_APP_DATABASE_URL` **only** (S01-ratified §8.2: DSN variables are named by role). The retired `TEST_`-prefixed DSN names have no alias: if one is set, the run stops with a usage error (exit 4) before any test. Every app connection is identity-checked: `(revenueos_app, revenueos_app, rolsuper=f, rolbypassrls=f, revenueos_test)`, otherwise exit 3. `REVENUEOS_OBSERVED_APP_ROLE` overrides the expected name. |
| Migration DSN | `REVENUEOS_MIGRATION_DATABASE_URL` is read **only** by the Q-65 (ADR-Q6) boot cases, which hand it to the API under test to prove that the API refuses it. Test code never opens it. |
| E2E / boot / hook variables | Token minting: `REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE`, `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` (+ `_SKEW_SECONDS` for SEC-31). Tenants: `REVENUEOS_TENANT_{A,B,S,R}_ID`. Hooks: `REVENUEOS_SEED_CMD` (`set-tenant-status`), `REVENUEOS_API_RUN_CMD`, `REVENUEOS_FAULT_MODULE`, `REVENUEOS_EDGE_URL`, `REVENUEOS_API_PID`, `REVENUEOS_API_LOG_FILE`, plus the boot-test knobs `REVENUEOS_API_KEY_FILE_VAR`, `REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE`, `REVENUEOS_API_BOOT_PASSTHROUGH`, `REVENUEOS_API_KEY_FORMATS`. Full table: `tests/README.md`. Each test declares what it needs (`requires_env` marker or `require_env()`); missing → skip with `S01 implementation not available: unset ...` in a developer run, a **failure** in gate mode (SR-06). |
| Seeded tenants | `REVENUEOS_TENANT_A_ID`, `REVENUEOS_TENANT_B_ID`: written by `REVENUEOS_SEED_CMD` (not provided yet). Unset → the A-07 rows ERROR via the non-vacuity fixture (never skip, never pass). |
| Superuser guard (A-13) | At session start, every env var ending in `DATABASE_URL` (app, migration, inspector, and any retired name) is parsed; a user in `REVENUEOS_FORBIDDEN_DB_USERS` (default `revenueos_local_superuser,postgres`) → `pytest.exit(returncode=3)` before any connection. Test code also refuses to open the owner (`revenueos_owner`) DSN; only the migrate/seed subprocesses may. |
| Execution | Run serially against a database that nothing else writes to. "No write" checks compare whole-table counts. No pytest-xdist. |
| Network | Only the local API URL(s) and local PostgreSQL. No outbound internet. |

## 5. Synthetic data

- Each test creates its own goal. The intent contains a marker `qa-s01-<uuid4hex>`, so rows can be found without knowing column names (`row_to_json(r)::text LIKE '%marker%'`).
- Request body: the blueprint §10.2 example with `outbound_enabled:false`, and `deadline = now + 30 days` at +05:30, so it stays inside a future, bounded horizon. The body is built once per test and replayed byte-for-byte.
- Idempotency keys: random, `qa-` prefix, from `[A-Za-z0-9_-]`, 40 characters by default. ACC-051 also uses exactly 8 and 128.
- Tenants and tokens come from the S01 seed. ACC-070 checks that every email-like value in `tenants` / `tenant_users` uses a reserved domain (RFC 2606/6761: `example.com/org/net`, `.test`, `.example`, `.invalid`, `.localhost`).
- No real names, companies, emails or customer data. Test data is never written to the database directly.

## 6. Traceability

### 6.1 Kickoff §4 EXIT S01 criteria

| Exit criterion | Test IDs | Kind |
|---|---|---|
| Valid POST returns `202` | ACC-001, ACC-002, ACC-004, ACC-051 | automated |
| Replay does not duplicate | ACC-010, ACC-011, ACC-013, ACC-020 | automated |
| Conflicting key returns `409` | ACC-012 (×3), ACC-013, ACC-021 | automated |
| Forced error leaves no half-commit | FI-001, FI-002, FI-003 | automated (needs H1/H2) |
| Tenant B sees none of tenant A | ACC-005, ACC-014, ACC-032, ACC-033, ACC-034, FI-010 (post-restart) | automated |
| Restart preserves data | FI-010 | automated if `REVENUEOS_RESTART_CMD` is set, otherwise the manual procedure in §7.2 |
| CI passes | gate command (§7.1) run in CI with `REVENUEOS_REQUIRE_IMPLEMENTATION=1` | CI log artifact |
| Reviewer sign-off | §8 evidence pack reviewed by the independent reviewer | human |
| Human sign-off | `docs/evidence/S01_GATE.md` | human |

### 6.2 Blueprint §19.4 pull-request acceptance table

| §19.4 scenario | Expected evidence | Test IDs |
|---|---|---|
| New goal | Exactly one row in `goals` and in `outbox_events` | ACC-001, ACC-002, ACC-003 |
| Retry same request | Same goal, no extra event | ACC-010, ACC-011 |
| Same key, changed body | Conflict, no mutation | ACC-012, ACC-013 |
| Two concurrent clients, same key | One logical accepted goal, no race-based duplicate | ACC-020, ACC-021 |
| Failure after inserting goal but before event | Transaction rolls back both | FI-001, FI-002 (FI-003 guards the hook) |
| Restart container and API | Same accepted goal remains readable | FI-010 |
| Cross-tenant query | No row or metadata disclosed | ACC-032, ACC-033, ACC-034, ACC-014 |
| Unauthorized API request | No DB write | ACC-030 (×6), ACC-031, ACC-037 (403, optional token) |
| Seed records | Synthetic identities only | ACC-070 (automated, partial), plus reviewer reading of seed files |
| CI on clean machine | Exact successful command log and artifacts | **manual/CI**: §7.1 run on a clean runner; junit XML and log attached to the gate |

### 6.3 Blueprint §19.3 work order and §16.3 days

| Item | Test IDs |
|---|---|
| §19.3.2 arbitrary `tenant_id` header not trusted | ACC-034 (×4 header spellings), ACC-035 (×3), CT-004 |
| §19.3.4 canonical body hash, uniqueness, one transaction, `goal.created` | CT-010..014, ACC-011, ACC-020, FI-001, ACC-002 |
| §19.3.5 GET with tenant resource authorization | ACC-004, ACC-031, ACC-032 |
| §19.3.6 structured errors, liveness and readiness | `assert_error_v1` in every negative test, CT-017/018, ACC-060..062 |
| §19.3.7 DB tests (repeat, altered, concurrent, rollback, tenant, restart) | ACC-010, ACC-012, ACC-020, FI-001, ACC-032, FI-010 |
| §16.3 day 9: invalid inputs, budget bounds, no client scope trust | ACC-040, ACC-041 (×22), ACC-042 (×6), ACC-043, ACC-036 (×6), ACC-050 (×8) |
| §16.3 day 11: safe logs | partial: error bodies are checked for leakage (`LEAK_MARKERS`, token echo). **Log inspection is manual** (§8). |

### 6.4 Test ID catalogue

| ID | Assertion (all negative cases also assert *no DB write*) |
|---|---|
| ACC-001 | 202. `goal_id` and `event_id` are UUIDs, `status=accepted`, `outbound_enabled=false`, exactly the D-10 keys, `next == {"action":"poll","href":"/v1/goals/<goal_id>"}`. |
| ACC-002 | Table deltas are exactly +1/+1/+1. The goal row has `status=accepted`. `goal_requests` holds the key, hash, `goal_id` and the same tenant. The outbox row has `event_type=goal.created`, the same tenant, and contains the response `event_id`. |
| ACC-003 | The outbox row does not contain the bearer token or the word "Bearer". |
| ACC-004 | Owner GET returns 200 with the same id and `status=accepted`. |
| ACC-005 | Tokens A and B map to different tenants. |
| ACC-010 | Same key and body: 202, same `goal_id`/`event_id`, snapshot unchanged. |
| ACC-011 | Same key, keys reordered and re-indented: replay, not 409. |
| ACC-012 | Same key with a changed top-level, nested-number or nested-string field: 409 `idempotency_key_conflict` (D-03), snapshot unchanged. |
| ACC-013 | After a 409, the original body still replays to the original goal. |
| ACC-014 | Tenant B reusing A's key and body gets an independent goal in tenant B. A's rows are untouched. |
| ACC-020 | 16 parallel identical requests: **202 only** (D-09), one `goal_id` and one `event_id`, exactly one goal, request row and event. |
| ACC-021 | 16 parallel requests with distinct bodies under one key: exactly one 202, the rest 409 `idempotency_key_conflict` with identical bodies apart from `request_id` (D-01). |
| ACC-030 | Missing header, `Bearer` with no token, garbage, Basic, tampered token, or token without scheme: 401 `unauthenticated`, token never echoed. The tamper is the deterministic REV-13 fix (`tests/security/_tokens.py::tamper_signature`: strict canonical decode, XOR signature byte 32 with 0x01, self-check that the bytes changed). |
| ACC-031 | Anonymous GET: 401, no goal data. |
| ACC-032 | Tenant B GET of A's goal: 404 `not_found`. Code, message, details and keys equal a random-id 404 (UUIDs normalised). No ETag/Last-Modified/Location. The body does not contain A's marker or tenant id. |
| ACC-033 | B's replay of A's key never returns A's goal id. |
| ACC-034 | A tenant header naming B is ignored: the goal belongs to A and B gets 404. Rejecting with 400/422 and no write is also accepted. The header cannot widen reads. |
| ACC-035 | `tenant_id` at top level, in `execution` or in `target`: 422. |
| ACC-036 | `capabilities`, `risk_tier`, `principal_id`, `status`, `goal_id` or `policy_version` in the body: 422. |
| ACC-037 | Principal without `goal.create`: 403 `forbidden`. Optional token; skips with a reason if it is absent. |
| ACC-040 | `outbound_enabled=true`: 422. |
| ACC-041 | 22 invalid values (unknown `goal_type` string → `unsupported_goal_type`, D-14; all others `validation_failed`): intent missing, empty, whitespace, non-string, 100k characters or containing a bidi override; goal_type missing or unknown; target not an object; negative success/spend/sources; float spend; absurd sources; bad currency; non-date, past or naive deadline; non-bool outbound; unknown top-level or nested field; unversioned pack. All give 422, and the error body is under 10 kB (no echo). |
| ACC-042 | Malformed JSON, array, null, string, empty or truncated body: 422. |
| ACC-043 | `Content-Type: text/plain`: 415 `unsupported_media_type` (D-03). |
| ACC-050 | Missing key, or a key that is 7 or 129 characters or contains a space, punctuation, slash, unicode or a tab: 422. |
| ACC-051 | Keys of exactly 8 and 128 characters: 202. |
| ACC-060..062 | Liveness needs no auth, readiness returns 200, neither leaks a DSN or credentials, errors carry `request_id`. |
| ACC-070 | Seed emails use reserved domains only, and there are ≥2 tenants. |
| FI-001 | Faulty instance returns 5xx with ErrorV1 keys and no leak. Table counts are unchanged and no marker or key rows remain. |
| FI-002 | After a rolled-back attempt, the same key on the healthy API gives 202 with exactly one goal, request row and event. |
| FI-003 | The fault header is ignored by the healthy API. |
| FI-010 | Create, restart API and DB, wait for ready, then: GET returns the same goal and status, goal and request rows are unchanged, there is still one outbox event, replay dedupes, and B gets 404. |
| CT-001..026 | Contract surface exported. The §10.2 example validates. `tenant_id` and unknown or authority fields are rejected. Outbound is rejected. Invalid values are rejected. Errors do not echo input; `safe_validation_details` carries only `loc/msg/type` (CT-008b, REV-08). Hash ignores order and whitespace, is sensitive to changes and types, and is stable. Key grammar holds. `ErrorCode` is **exactly** the D-03 set with its HTTP statuses, and `idempotency_conflict` is rejected (CT-017/017b/017c). ErrorV1 shape forbids extras. GoalAccepted is the D-10 shape; free-text or foreign `next` rejected (CT-019/019b). GoalRead has no `tenant_id`. Envelope uses the flat §9.3 names and rejects the pre-D-02 names (CT-021/021b/021c); every CT-022/023 case first validates the base envelope and then asserts the **specific** rejection reason (no vacuous pass). `OUTBOX_COLUMN_MAP` is 1:1 with the envelope (CT-024, D-02). S01 allowlist (CT-025, D-14). Integer-paise money (CT-026, D-22). |
| CT-014/014b, 017..017e (v0.3.0) | CT-014: `"1.5"` (string) is hash-distinct from `1`; CT-014b: floats (1.5, 5.0, 0.0, -0.0, 1e2, 2.0**53) are **rejected** by `canonical_request_hash` / `request_fingerprint`, also nested (number rule). CT-017: `ErrorCode` is exactly the **12** v1 codes, including `spend_cap_reached` → 429; CT-017d: Retry-After codes = {rate_limited, spend_cap_reached, dependency_unavailable}; CT-017e: a spend-cap ErrorV1 validates. |
| CT-027..027e | Number rule in `parse_json_strict`: 17 tokens × 3 positions → `json_non_integer_number` / `json_negative_zero` / `json_integer_out_of_range`, `validation_failed`, safe details `[{"loc":["body"],…}]`, no echo; ±(2^53−1) accepted; `5` vs `5.0` cannot collide (the float is rejected; `allow_fractional=True` exists only for conformance vectors); the docs `number_*.json` examples are rejected. |
| CT-028/028b | `ERROR_CHECK_ORDER` imports, has exactly the Q-71 (Q-9) steps 413 → 415 → 401 → 403 → 429 → 422 parse → 409 → 422 validation, and lists every code except `not_found` / `internal_error` / `dependency_unavailable`. |
| CT-029, CT-030 | `paused_budget` entered only from planning/running, left only to planning/running/cancelled. Spend caps 50 000 / 200 000 / 2 500 000 paise, INR. |
| CT-031/031b | Validation lists **all** field errors in `details`; an unknown `goal_type` string yields `unsupported_goal_type` (and still lists the other errors). |
| CT-033/033b, CT-037..037f (v0.3.2) | `paused_budget_auto_cancel_due(entered_at, *, db_now)` / `can_exit_paused_budget(..., entered_at=, db_now=)`: `db_now` is keyword-only and required (positional or the removed `now=` → `TypeError`). `decide_paused_budget_exit` returns `PausedBudgetExitDecision(allowed, reason, alert)` with no truth value (`bool()` raises); never stuck (from every state some exit is allowed); invalid or None previous state → resume refused, human cancel allowed, system cancel only once due with `alert=INVALID_PREVIOUS_STATE`; human resume refused once due; New York DST autumn/spring regression (7 × 24 h measured in UTC, never wall-clock arithmetic on a shared tzinfo). |
| CT-038/038b (v0.3.2) | `load_spend_window_zone()` loads Asia/Kolkata (default) from the pinned `tzdata==2026.6`, also with the host zone search path (`zoneinfo.reset_tzpath`) pointed at an empty directory; 15 refusal values raise `SpendWindowZoneError` with a `.reason` and do not echo the value. |
| Q-71 rows 1..7 (Q9-row1..7), N1..N5 | `tests/acceptance/test_error_precedence.py`: one test per HTTP_ERRORS §2.5 adjacent pair; each asserts the earlier code wins and the response carries exactly one ErrorV1 (`assert_one_error`). Row 1b sends >64 KiB chunked with no Content-Length and with a lying `Content-Length: 10` → 413 both times (Q-72 (Q-10)). Rows 4 and 5 (429) are marked **BLOCKED: no S01 mechanism to force 429** (skip, never xfail, never PASS). N1: suspended tenant R cannot replay a cached 202 (`set-tenant-status`, then restored and replayed → 202 with the original ids). N2: 413 before 401. N3/N4: all field errors; `unsupported_goal_type` wins. N5: edge 413 is ErrorV1 (`REVENUEOS_EDGE_URL`). Baseline: unknown tenant ≡ bad signature (SAME_BODY). |
| NUM-e2e | `tests/acceptance/test_number_rule.py`: `1.0`, `1e2`, `-0`, 2^53 etc. in three fields → 422 with exactly one error of the rule's reason at loc `body`, no echo, NOWRITE; the rule runs before the idempotency lookup (the key is not burnt); 0 and 2^53−1 round-trip exactly; decimal strings fail at validation; a multi-error body lists every error. |
| S01-SEC-01…08 | A-07 GATE, `tests/security/test_rls.py`; see `docs/security/S01_SECURITY_TEST_LIST.md` §4.1. Extra QA rows: `test_row_factories_cover_every_tenant_table` (every tenant table has a factory valid against the live catalog) and `test_insert_denial_is_rls_not_a_broken_factory` (positive control: the same row is accepted under the right context, rolled back). |
| S01-SEC-18 | `tests/conftest.py` session guard + `revenueos_testlib.checked_connect` + `tests/security/test_superuser_guard.py` (subprocess self-test: exit 3, zero TCP connections to a listening socket). |
| S01-SEC-21, 23 | `tests/ci/check_migrations.py`, `tests/ci/check_dsn_hygiene.py`, wrapped by `tests/ci/test_ci_checks.py` with negative self-tests (`tests/security/fixtures/bad_migrations/`, one file per pattern; DSN fixtures built at runtime). |

### 6.5 S01 security rows implemented (D-07) and the §5.1(3) e2e exit mapping

| Rows | File | Layer | Needs |
|---|---|---|---|
| SEC-01..08 (A-07 GATE) | `tests/security/test_rls.py` | integration (01..07), e2e (08) | migrated DB, inspector, seed; API for 08 |
| SEC-10..13 (A-06) | `tests/security/test_db_roles.py` | e2e (10: role observed in `pg_stat_activity` for `application_name=revenueos-api`), integration (11..13) | inspector, app DSN, seed; API for 10 |
| SEC-14..17, 19, 20 + Q-65 (ADR-Q6) | `tests/security/test_profile_safety.py` (P01..P17; app role boots; BYPASSRLS, migration role (with and without `REVENUEOS_MIGRATION_DB_ROLE`), superuser name (0 connects to a counting listener) and transitive member refuse with exactly one `profile_safety_refused:<check>` line) | integration (real process) | `REVENUEOS_API_RUN_CMD`, app DSN, signing key; probe roles for the transitive case |
| Q-65 (ADR-Q6) 20(f) / Q-100 (SRQ-3) | `tests/throwaway/test_srq3_indirect_superuser.py`: catalog non-vacuity (`probe_app` → `probe_a` → `probe_b` → `probe_su`, superuser only at hop 3; nothing granted to/from `revenueos_app`); APP URL as `probe_app` → exactly one `db_role` line, exit 3, port never accepted; chain broken before the superuser (`probe_app_ctl`) still refused (the API refuses ANY membership, `role_membership`); same login with no membership (`probe_app_free`) boots | integration (real process) | **throwaway stack only** (`tests/fixtures/fi_stack.sh`; guarded on `REVENUEOS_FI_PROJECT` + its port, BLOCKED elsewhere) |
| `spend_window_tz` (§8.5 tzdata ruling) | `test_profile_safety.py::test_tz_unloadable_spend_window_zone_refused` (12 values: unknown, `localtime` and `LOCALTIME`, empty, `posixrules`, `Factory`, absolute path, padded, mis-cased, `posix/` tree, traversal, POSIX TZ string; × test/local/production → exactly one `spend_window_tz` refusal, exit non-zero, port never accepted), `::test_tz_asia_kolkata_boots` (explicit and unset × test/production) | integration | run cmd |
| SEC-81 (SR-08 / SR-19 QA part) | `test_profile_safety.py::test_sr08_token_config_cross_field_refused` (each synthetic identity value in another field, exact and padded/cased, 4 profiles), `::test_sr08_token_config_key_fingerprint_refused` (synthetic key fingerprint as iss/aud/kid: hex, upper, `sha256:` prefix, padded; random 64-hex boots), `::test_sr08_token_config_compatibility_form_refused` (NFKC fullwidth forms), `::test_sr08_token_config_audience_superstring_boots` | integration | run cmd |
| Q-99 (SRQ-2) | `tests/security/test_internal_error.py` (`unhandled_exception` hook on a separate test-profile instance: exactly 500 `internal_error`, ErrorV1 keys only, `details: null`, JSON; no canary, traceback, SQL, path or exception class in body or headers; NOWRITE; the log never carries the exception message, exactly one access record per request id with 500/`internal_error`; routing and health unaffected) | e2e | run cmd, app DSN, signing key, inspector, tenant A |
| Row 80 (Q-71 (Q-9) N5) / Q-98 (SRQ-1) | `tests/acceptance/test_error_precedence.py::test_n5_edge_413_is_error_v1[…]` ×3, **named exclusion** in `tests/gate_exclusions.toml` (validated by `tests/revenueos_gate.py`, self-tests `tests/ci/test_gate_exclusions.py`) | n/a: EXCLUDED, never passed | compensating control SEC-79 |
| Failure injection (§8.5) | `tests/failure_injection/*` on the throwaway stack; refusals of the stack script self-tested by `tests/ci/test_fi_stack_refusals.py` | e2e (destructive, throwaway only) | `tests/fixtures/fi_stack.sh up` / `run` / `down` |
| SEC-18 | `tests/security/test_superuser_guard.py` (+ retired-name refusal, exit 4) | CI | repository |
| SEC-21, 23, 59 | `tests/ci/` | CI | repository |
| SEC-24..32, 34, 35 | `tests/security/test_authn.py` | e2e | API, signing key, A/B tenants; SEC-31 `REVENUEOS_TOKEN_SKEW_SECONDS`; SEC-35 log part `REVENUEOS_API_LOG_FILE` |
| SEC-36..38 | `tests/security/test_tenant_status.py` (SEC-38 re-based on Q-71 (Q-9)) | e2e | API, tenant S (and R + seed for 37) |
| SEC-39..42 (A-01) | `tests/security/test_tenant.py` | e2e | API, A/B tenants, inspector |
| SEC-52..55 | `tests/security/test_input_limits.py` | e2e | API (RSS part: `REVENUEOS_API_PID`) |
| SEC-58 (A-03) | `tests/security/test_outbound_disabled.py` (own API process, proxies → local sink, socket sampler) | e2e | run cmd, app DSN, signing key, A/B, inspector |
| SEC-69, 70 | `test_profile_safety.py::…fault_module…`, `tests/security/test_fault_hook.py` | integration / e2e | `REVENUEOS_FAULT_MODULE`; API |
| Q-71 (Q-9), number rule | `tests/acceptance/test_error_precedence.py`, `test_number_rule.py` | e2e | API, signing key, tenants (S, R, seed for N1) |
| Q-71 (Q-9) rows 4a/4b/5a/5b | `test_error_precedence.py` (`test_row4_403_beats_429_forced`, `test_row5_429_beats_422_parse_forced`) on **forced** instances (`tests/revenueos_forced.py`) | e2e | run cmd, app DSN, signing key, tenants A/S |
| Routing R-a…R-d | `test_error_precedence.py` (unknown path 404 for any method; 405 beats 413/415/401; 404 beats 413; PUT 405 beats 401/403) | e2e | API |
| SEC-14, 15 | `tests/security/test_inspector_role.py` | integration | inspector DSN |
| SEC-22 | `tests/ci/check_tenant_context.py` (+ bad/good fixtures) | CI | repository |
| SEC-33 | `tests/security/unit/test_token_clock.py`: calls the **real** `revenueos_api.tokens.verify_synthetic_token(token, *, now, config)` at the H-SEC-7 function boundary with an injected clock, a fresh runtime Ed25519 key and QA's own signer (SR-21 corrects the earlier "reference verifier" description) | unit | `revenueos_api` importable (hard import in gate mode) |
| SEC-43..51 | `tests/security/test_idempotency.py` (SEC-49: an uncommitted app-role `goal_requests` row makes the API answer 503 within the lock timeout) | e2e | API, app DSN, inspector |
| SEC-56, 57, 63 | `tests/security/test_validation_rules.py` | e2e | API |
| SEC-60, 61(d), 62 | `tests/security/test_errors.py`, `test_injection.py` | e2e | API |
| SEC-61(b), outage part of 71 | `tests/failure_injection/test_db_outage.py` | e2e (destructive) | `REVENUEOS_PG_STOP_CMD`, `REVENUEOS_PG_START_CMD`, `REVENUEOS_API_LOG_FILE` |
| SEC-61(c)→78, 64, 66, 78 | `tests/security/test_routing.py`, `test_health.py` (405 + `Allow`, `details: null`) | e2e | API |
| SEC-65 | `tests/security/test_authz.py` | e2e | API |
| SEC-67 | FI-001/002 (also tagged) | e2e | faulty instance |
| SEC-71, 72 | `tests/security/test_logging.py` (own instances, one with `after_goal_insert`) | e2e | run cmd, app DSN |
| SEC-77 (was tagged 38) | `tests/security/test_tenant_status.py` | e2e | API, tenant S |
| SEC-79 | `test_input_limits.py::test_limit_counts_bytes_read` | e2e | API |
| SEC-82 | `tests/security/test_probe_roles.py` + `tests/fixtures/create_probe_roles.sh` (Q-84 (PROBE-01)) | integration | inspector, probe roles via `--run` |
| SEC-83 | `tests/ci/check_probe_roles.py` (+ fixtures `probe_migrations/`) | CI | repository |
| SEC-85 | `tests/ci/test_ci_checks.py` baseline lint (12 entries, unique fingerprints `commit:file:rule:line`, no `Secret`/`Match`) | CI (static only) | repository |
| SEC-86(c), 86(d) | `test_profile_safety.py::test_retired_dsn_names_ignored_by_api_only_test_url`; `scan_dsn_names` in `tests/ci/` | integration / CI | run cmd; repository |
| SEC-88 | `tests/security/test_forced_429.py` (SR-21: the `forced_label` tautology is gone; `test_forced_429_is_labelled_forced_in_the_access_log` finds each forced 429 in the forced instance's access log by `x-request-id` with `reason == forced_<code>`, and checks the normal API log has no 429 and no `forced_` reason) | e2e | run cmd, app DSN, signing key, `REVENUEOS_API_LOG_FILE` |
| SEC-68 P18 (CI part) | `tests/ci/test_p18_ci_profile.py` (no `ci` profile in workflows/Makefile/infra, with detector self-test; every Makefile suite/API line on the test DB passes `--profile test`; `gate-a07.sh` runs only through its `--profile test` prefix; the wrapper refuses `ci`, `production`, `staging`, empty, `Test`). Gap reported: the workflow's `static` job runs `pytest tests/ci …` without `REVENUEOS_ENV=test` (§11 O5) | CI | repository |
| SR-06 | `tests/ci/test_ci_checks.py::test_sr06_*` (child pytest runs: marker, run-time skip, print-and-return, `requires_env`, fixture skip, caught BLOCKED) | CI | repository |
| SR-15 | `tests/ci/test_ci_checks.py::test_sr15_*` (module-level `pytest.skip`, `importorskip` and module-level `report_blocked` → collection error in gate mode, skip in dev mode; `-s` / `--capture=no` → usage error 4 in gate mode, printed BLOCKED → skip in dev mode; every BLOCKED path goes through `report_blocked`) | CI | repository |
| SR-08 | `test_profile_safety.py::test_sr08_*` (`token_config` refusal for absent/empty/whitespace/synthetic iss/aud/kid outside local/test) | integration | run cmd |

**Forced 429 labelling:** every 429 in rows 4a/4b/5a/5b and SEC-88 is **forced by test hook (Q-90 (BE-Q1)); not evidence of a rate limiter or of spend-cap enforcement (S04)**.

**Not implemented or not runnable here:** SEC-09 (other owner); row 80 / N5 is a named **EXCLUSION** (Q-98 (SRQ-1)), not a pass; SEC-85 covers only the static baseline lint (gitleaks is not installed in this session; the scan itself is Platform's CI job). SEC-61(b), the outage part of SEC-71, FI-010 and Q-100 (SRQ-3) run only on the throwaway stack (R27), never on the shared local PostgreSQL.

| Assumption (§5.1(3): **e2e** required) | e2e tests | Status today |
|---|---|---|
| A-01 tenant only from the principal | SEC-08, SEC-27(b), SEC-34, SEC-39..42, Q-71 (Q-9) row 3 / baseline, ACC-032..035 | PASS in R29 (local API, gate mode); SEC-08 also in R31 |
| A-03 outbound disabled | SEC-58, SEC-59 (CI), ACC-040 | SEC-59 PASS (CI layer); SEC-58 PASS in R29 (local, gate mode) |
| A-06 app role not owner, no BYPASSRLS | SEC-10 (e2e), SEC-11..13, Q-65 (ADR-Q6) boot matrix | PASS in R29 (SEC-10..13 and the boot matrix incl. 20(e)); 20(f) / Q-100 (SRQ-3) PASS on the throwaway stack (R27) |
| A-07 RLS fails closed | SEC-01..08 via `make gate-a07` | `RESULT: PASS`, 14 passed (R31, QA run; the orchestrator's own run is still required) |

## 7. Commands that will be used once the implementation exists

These are the exact commands. `make` targets do not exist yet (blueprint §15.4 calls them an implementation contract). Once ROS-009 creates `make test`, it must call the same pytest invocation.

### 7.1 Automated gate run

```bash
git rev-parse HEAD                                   # record SHA
uv --version; python --version; docker compose version
make bootstrap                                       # root .venv (api, persistence, contracts) + tests/.venv
make gate-a07                                        # A-07: fresh tmpfs DB, migrate from blank, seed, inspector, API, rows, audit
                                                     # exit 0 PASS, 1 FAIL, 3 NOT E2E-COMPLETE
# Full suite against the local stack (DB=test). Each command receives only the DSNs it needs
# (infra/local/run-with-env.sh --dsns); the QA suite never receives the owner/migration URL except
# for the Q-65 (ADR-Q6) boot cases, which hand it to the API under test and never open it themselves.
make up && make migrate DB=test && make seed DB=test && make inspector
# probe roles (Q-84 (PROBE-01)) exist only for the run: wrap the pytest command with
#   tests/fixtures/create_probe_roles.sh --run -- <command>   (always dropped; probe_roles_remaining=0 checked)
# the API under test (test profile, pool size 1), its JSON log to a file:
infra/local/run-with-env.sh --db test --profile test --dsns app env REVENUEOS_API_HOST=127.0.0.1 \
  REVENUEOS_API_PORT=8000 REVENUEOS_DB_POOL_SIZE=1 .venv/bin/revenueos-api > "$API_LOG" &
# tests/fixtures/qa_gate_env.sh sources the seed env (tenant ids A/B/S/R), mints the synthetic tokens into
# the environment only (revenueos-dev-token env), exports REVENUEOS_API_URL / _LOG_FILE / _PID, the run and
# seed commands, the fault module, REVENUEOS_DB_POOL_SIZE=1 and REVENUEOS_REQUIRE_IMPLEMENTATION=1.
infra/local/run-with-env.sh --db test --profile test --dsns app,inspector,migration -- \
  tests/fixtures/create_probe_roles.sh --run -- \
  tests/fixtures/qa_gate_env.sh --seed-env infra/local/.state/seed-local-test.env \
    --api-url http://127.0.0.1:8000 --api-log "$API_LOG" --api-pid "$API_PID" -- \
  tests/.venv/bin/pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA \
  --junitxml=tests/artifacts/s01-junit.xml 2>&1 | tee tests/artifacts/s01-pytest.log
kill "$API_PID"

# Failure injection (5/5) + Q-100 (SRQ-3): ONLY on the throwaway stack (S01-ratified §8.5). Own compose project
# revenueos-fi, port 55441, named volume revenueos-fi_pgdata; API 58101, faulty API 58102 (after_goal_insert).
# REVENUEOS_PG_STOP_CMD / _START_CMD / REVENUEOS_RESTART_CMD target this project only.
tests/fixtures/fi_stack.sh up
tests/fixtures/fi_stack.sh run -- tests/.venv/bin/pytest tests/failure_injection tests/throwaway -rA
tests/fixtures/fi_stack.sh down        # APIs stopped, probe roles dropped (0), containers 0, volume removed
```

`REVENUEOS_REQUIRE_IMPLEMENTATION=1` makes missing session-level variables or a missing contracts package a usage error (exit 4). Under **SR-06**, every test-level skip in gate mode is a **failure**: a `requires_env` miss, a `blocked` marker or `report_blocked()`, a run-time or fixture skip, and a test that passes but prints `BLOCKED`. Blocked and `requires_env` tests fail before their fixtures are set up. **SR-15:** BLOCKED is one structured signal (`report_blocked`, which records the node id); a skip raised while collecting a module is a collection error; a session with any skip exits 1; gate mode refuses `-s` / `--capture=no` (exit 4), so a test that only prints `BLOCKED` cannot pass. The only BLOCKED rows are N5 ×3 (row 80), and they are the **Q-98 (SRQ-1) named exclusion** (`tests/gate_exclusions.toml`): reported `EXCLUDED` with an EXCLUDED count and list (ruling, compensating control SEC-79, expiry) in the summary, never counted as passed. The exclusion file fails closed (usage error): exact ids only (no wildcard or prefix), each must match a collected test when its module is in the run, the expected BLOCKED reason must match, a listed test that passes is a "stale exclusion" FAIL, and the file is INVALID when `REVENUEOS_ENV` is not `local`/`test`, a target URL or DSN host is not loopback/socket, `REVENUEOS_DEPLOYMENT_TARGET` is set, or an expiry marker exists (`docs/evidence/G5_GATE.md`, `docs/evidence/S<NN>_GATE.md` with NN ≥ 02, any `infra/<dir>` other than `local`). Run `tests/failure_injection` and `tests/throwaway` only on the throwaway stack (never alongside SEC-08). Setting a retired `TEST_`-prefixed DSN variable is a usage error (exit 4). A gate run can therefore never go green by skipping.

### 7.1a A-07 gate (blocks every tenant-data PR, S01-ratified §5.1(1))

```bash
# after migrate + inspector provisioning (+ seed + API for S01-SEC-08), with the env above:
REVENUEOS_REQUIRE_IMPLEMENTATION=1 REVENUEOS_DB_POOL_SIZE=1 \
  tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA \
  --junitxml=tests/artifacts/a07-junit.xml 2>&1 | tee tests/artifacts/a07-pytest.log
# equivalent selection by row id:  tests/.venv/bin/pytest tests/security -k SEC_0 -rA
tests/.venv/bin/pytest tests/ci tests/security/test_superuser_guard.py -rA   # S01-SEC-18/21/23 CI checks
```

**S01-SEC-08 must run with exactly one API instance on the database: never alongside the faulty API (`REVENUEOS_FAULTY_API_URL`, FI-001/002).** Every instance connects with `application_name=revenueos-api`, so a second one is indistinguishable in `pg_stat_activity`. The setup fixture `sec08_single_api_instance` reports an **ERROR** (setup), not a FAIL of the row, if the faulty URL answers or more than one `revenueos-api` backend exists before the test; run the FI-xxx tests in a separate invocation. During the row, the concurrent backend count is sampled every iteration and must stay at 1.

PASS for A-07 requires 0 failed, 0 errors and **0 skipped** in that run (S01-SEC-08 included), run against a database migrated from blank, with rows created by the seed and the API (§2.1 of the security list). Anything else is BLOCKED.

### 7.2 Manual restart procedure (only if `REVENUEOS_RESTART_CMD` cannot be used)

1. Create a goal as tenant A. Record `goal_id`, the key and the body.
2. Run the SQL in §8 and save the output.
3. `docker compose ... stop api postgres`, then `docker compose ... up -d postgres api`, then wait for `curl -fsS $REVENUEOS_API_URL/health/ready`.
4. GET the goal as A (expect 200, same status). GET as B (expect 404). Replay the POST (expect 202, same `goal_id`).
5. Run the §8 SQL again. The output must be identical, except `published_at`/`attempts` if a relay exists.
6. Paste the commands and raw output into `S01_GATE.md`. **Do not mark PASS without the raw output.**

## 8. Evidence to capture for `S01_GATE.md` (blueprint §17.4)

- Commit SHA, `uv`/Python/PostgreSQL/Docker versions, the `pip freeze` of `tests/.venv`.
- Full pytest log and junit XML. The summary line must show 0 failed, 0 errors, 0 skipped, and `3 excluded` with the "gate exclusions (Q-98 (SRQ-1)…)" section listing exactly the three N5 ids (no other EXCLUDED id is acceptable).
- The throwaway failure-injection run (5/5 + Q-100 (SRQ-3)) and its `fi_stack.sh down` output (probe roles 0, containers 0, volume removed).
- Migration from a blank database (ROS-004 output).
- SQL row evidence after ACC-002, ACC-010, ACC-020 and FI-001, using the inspection role:
  ```sql
  SELECT count(*) FROM goals;  SELECT count(*) FROM goal_requests;  SELECT count(*) FROM outbox_events;
  SELECT tenant_id, idempotency_key, request_hash, goal_id FROM goal_requests WHERE idempotency_key = :key;
  SELECT id, tenant_id, aggregate_id, event_type FROM outbox_events WHERE aggregate_id = :goal_id;
  SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'goal_requests'::regclass;
  SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname IN ('goals','goal_requests','outbox_events');
  ```
- A sample of API logs from the run, checked by the reviewer for tokens, request bodies and intents (§16.3 day 11). This is manual.
- Independent reviewer's reproduction of the run, with their own output.

## 9. Runs so far (actual output)

All runs were on 2026-12-12, from the repository root, on Linux with Python 3.13.18, at repository HEAD `2e36c93`, with no `REVENUEOS_*` variables set unless stated.

| # | Command | Actual summary line | Meaning |
|---|---|---|---|
| R1 | `tests/.venv/bin/pytest tests -q` (contracts **not** installed) | `86 skipped in 0.09s` | Every test skips with "S01 implementation not available ...". The contract module skips as one unit. |
| R2 | `VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts`, then `tests/.venv/bin/pytest tests -q` | `64 passed, 85 skipped in 0.16s` | The 64 CT-xxx contract tests pass against the **in-progress** `packages/contracts` (v0.1.0, uncommitted, still being changed by the domain workstream). The 85 implementation tests skip. |
| R3 | Fresh scratch venv with only `requirements-test.txt` installed, then `pytest tests -q` | `86 skipped in 0.04s` | Clean install works. |
| R4 | `REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests -q` | `ERROR: REVENUEOS_REQUIRE_IMPLEMENTATION=1 but required env vars are unset: ...`, exit code 4 | Gate mode refuses to skip. |
| R5 | Harness self-check: suite run against a **throwaway stub API**, written by QA and kept in the session scratchpad outside the repo (stdlib HTTP server + local PostgreSQL 16.15) | `148 passed, 1 skipped` (ACC-037 skipped because no 403 token was provided) | This only shows that the **test code** runs and that its assertions are coherent. The stub is not S01, was not reviewed, and is not evidence for any S01 exit criterion. |
| R6 | Mutation check against the same stub with deliberate bugs | tenant-filter removed: ACC-032 and ACC-034 (×4) **failed**. Goal committed before outbox: FI-001 and FI-002 **failed** (`half-commit detected`). | The tests detect the two most important defect classes. A check-then-insert race was **not** mutation-tested. |
| R7 | RLS guard query against scratch PostgreSQL | superuser: `[]`. Plain role with RLS enabled on `goals`: `['goals']` | The `db` fixture fails on an RLS-blind inspection role. |
| R8 | 2026-12-12, contracts **v0.2.0** reinstalled (`VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts`), then `tests/.venv/bin/pytest tests -q` (no `REVENUEOS_*` set) | `122 passed, 99 skipped in 1.50s` (contract: `98 passed in 0.12s`; acceptance + failure_injection: `85 skipped`; ci + security: `24 passed, 14 skipped`) | The amended contract suite passes against v0.2.0. Before the fix: `3 failed, 61 passed` (CT-017, CT-019, CT-021), and CT-022/023 passed **vacuously** because the old `_envelope()` was invalid for every reason. |
| R9 | `REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests -q` (nothing set) | `ERROR: REVENUEOS_REQUIRE_IMPLEMENTATION=1 but required env vars are unset: REVENUEOS_API_URL, REVENUEOS_INSPECTOR_DATABASE_URL, REVENUEOS_TOKEN_TENANT_A, REVENUEOS_TOKEN_TENANT_B, REVENUEOS_APP_DATABASE_URL\|REVENUEOS_TEST_DATABASE_URL`, exit 4 | Gate mode refuses to skip, including the DB-level rows. |
| R10 | A-07 rows against the **shared compose** `revenueos_test` at revision `0001_a07` (the persistence migration, committed in `b817182`; the QA changes are uncommitted); `revenueos-migrate upgrade head` (no-op, not from blank); inspector provisioned by the fixture; tenant ids = the two synthetic tenants the persistence suite had inserted; `tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA` | `13 passed, 1 skipped in 1.00s` (S01-SEC-08 skipped: no API) | **Integration only, not e2e**: not migrated from blank by this run, rows not created by the seed or the API, no API. S01-SEC-07(b) denial mode was `permission denied` on every table (the app role has no UPDATE grant), so the UPDATE path of WITH CHECK is not exercised. |
| R11 | Mutation check on a **throwaway** `postgres:17.12-bookworm` container (own anonymous volume, `127.0.0.1:55499`, repo init script, `revenueos-migrate upgrade head`, synthetic rows inserted as the owner under each tenant's own context); removed afterwards | baseline `13 passed, 1 skipped`; M1 pre-D-05 policy on `goals`: 5 failed; M2 extra `USING (true)` SELECT policy: 9 failed; M3 `DISABLE` RLS: 10 failed; M4 `NO FORCE`: 1 failed (catalog); M5 `WITH CHECK (true)` INSERT policy: 9 failed; M6 `ALTER ROLE … SET app.tenant_id`: 5 failed; M7 unknown table: 1 failed; M8 SECURITY DEFINER + matview: 1 failed; T_B rows removed from `outbox_events`: non-vacuity → 11 ERROR; restored: `13 passed, 1 skipped` | The A-07 rows detect each of these defects. |
| R12 | Role guard against the shared DB: inspector DSN = owner; inspector DSN = app; `checked_connect(inspector DSN, kind="app")` | exit 3 (`test code must never open the owner DSN`); exit 3 (`inspector role lacks BYPASSRLS … read_only='off'`); `ConnectionRoleError: app role has rolbypassrls=true` | A-13 / D-06 guards fire. |
| R13 | Re-run after the persistence suite's own downgrade/upgrade cycle had emptied `revenueos_test` | `2 passed, 1 skipped, 11 errors` (non-vacuity: every tenant table 0 rows for T_A and T_B) | Current state of the shared DB: **A-07 gate not met** until the seed command (and the API) create rows. Also: a downgrade drops the inspector's grants, so the fixture must be re-run after any migration. |

| R14 | 2026-12-12, contracts **v0.3.0** installed (`VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts`), **before** the QA amendments: `tests/.venv/bin/pytest tests -q` | `2 failed, 120 passed, 99 skipped` (CT-014: `1.5` float now rejected by the hash; CT-017: the new 12th code `spend_cap_reached`) | Expected contract drift; fixed in the tests (CT-014 uses `"1.5"`, CT-014b asserts the float is rejected; CT-017 asserts the 12 codes). |
| R15 | Same, after the QA amendments, HEAD `dbd0d4f` (QA changes uncommitted), no `REVENUEOS_*` set: `tests/.venv/bin/pytest tests -q` | `213 passed, 255 skipped in 3.54s` (contract `180 passed`; ci `11 passed`; acceptance `145 skipped`; security `22 passed, 106 skipped`; failure_injection `4 skipped`) | Contract and CI layers pass; every API/DB/boot test skips with `S01 implementation not available: unset …`; the Q-71 (Q-9) 429 rows skip with `BLOCKED: no S01 mechanism to force 429`. |
| R15g | `REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests -q`; and a retired `TEST_`-prefixed DSN variable set | `ERROR: REVENUEOS_REQUIRE_IMPLEMENTATION=1 but required env vars are unset: …`, exit 4; `ERROR: retired DSN variable(s) set: …`, exit 4 | Gate mode refuses to skip; no alias for the retired names. |
| R16 | Q-65 (ADR-Q6) / profile-safety boot matrix against the real `revenueos-api` console script and the **local** stack's `revenueos_test` (no API left running; each case starts and kills its own process): `infra/local/run-with-env.sh --db test --profile test --dsns app,inspector,migration -- <scratch wrapper exporting the non-secret token settings, REVENUEOS_API_RUN_CMD=.venv/bin/revenueos-api, REVENUEOS_API_BOOT_PASSTHROUGH=REVENUEOS_MIGRATION_DB_ROLE, REVENUEOS_FAULT_MODULE=revenueos_api.fault_inject> tests/.venv/bin/pytest tests/security/test_profile_safety.py -q -rs` | `36 passed, 1 skipped in 15.83s` (skip: `probe role revenueos_qa_probe_member not provisioned`) | **Integration** (real process, real DB). App role boots; BYPASSRLS, migration role (with and without the role-name variable) and the superuser-named DSN (0 connects) are refused with one `profile_safety_refused:db_role` line; P01..P17 and SEC-69 pass. The transitive-member case is not run (probe roles need owner acknowledgement, Q-61 (ADR-Q2) extension). |
| R17 | `infra/local/run-with-env.sh --db test --profile test --dsns app,inspector -- … tests/.venv/bin/pytest tests/security/test_db_roles.py -q -rs` | `2 passed, 1 skipped, 1 error in 0.25s` | SEC-11/12 PASS (integration). SEC-10 skipped (no API). SEC-13 ERROR by design: the non-vacuity precondition needs seeded tenants, and the local `revenueos_test` was not seeded in this session (QA does not seed or migrate the shared DB). |

| R18 | Backend's run of the QA suites against its live API (reported by the backend, **not reproduced by QA**): `263 passed, 6 failed, 8 skipped`. QA checked each failure itself: (1) ACC-002 used guessed `goal_requests` columns → **test** (migration 0001 has `request_fingerprint`, `response_status`, `response_summary`; `SCHEMA` fixed, ACC-002 now checks a 64-hex fingerprint, status 202 and the summary's `goal_id`); (2) ACC-041 `intent-100k-chars` exceeded 64 KiB, so Q-71 (Q-9) answers 413 → **test** (now `intent-2001-chars` and `intent-60k-chars` → 422 below the limit, plus ACC-041b 100k → 413); (3) SEC-24 `"Bearer "` → **test** (reproduced: httpx/h11 `LocalProtocolError: Illegal header value b'Bearer '`; now sent over a raw socket against a raw-socket baseline); (4) SEC-34 → **test** (`mint()` got `tenant_id` twice; the bad claim value is now its first argument); (5) SEC-40 → **test** (by D-23 the marker is only in `goals`; request and outbox rows are now joined by `goal_id` / `aggregate_id`); (6) SEC-08 counted 2 backends because the faulty API shared the DB → **run setup** (now a setup ERROR with a clear message; §7.1a). Then `tests/.venv/bin/pytest tests -q` (no API) | `213 passed, 257 skipped in 3.13s` | No implementation bug among the six; the five test-side fixes have not yet been re-run against the live API. |

| R19 | Security-review fixes. SR-01: as the inspector (no `pg_read_all_stats`), an app-role session shows `usename`/`application_name`/`datname` but `backend_type` = NULL (checked on local `revenueos_test`), so SEC-08 now counts by `application_name` + `usename` + `datname`; module functions against the local DB: `base 0`, `with 1 probe 1`, `with 2 probes (simulated 2nd instance) 2`, `after close 0`. The setup fixture self-checks with a probe session; the row fails if the API backend is never observed. SR-03: child env strips `REVENUEOS_REQUIRE_IMPLEMENTATION` and `PYTEST_*` (before: child exit 4 in gate mode; after: `test_superuser_guard.py` in gate mode `13 passed in 2.53s`). SR-07: any run-time xfail outcome becomes a FAILURE (self-test `test_sr07_imperative_xfail_is_a_failure`). Then `tests/.venv/bin/pytest tests -q` | `214 passed, 257 skipped in 3.78s` | SEC-08 itself still needs the API (gate run by the orchestrator). |

| R20 | 2026-12-12, HEAD `b4fcd36` (QA changes uncommitted), contracts **v0.3.1**: `VIRTUAL_ENV=tests/.venv uv pip install -r tests/requirements-test.txt && VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts`, then `tests/.venv/bin/pytest tests/contract tests/ci -q` | `230 passed in 4.37s` | Contract layer at v0.3.1 (13 codes, Q-71 (Q-9) routing first, CT-032..036) and CI layer (SR-06 self-tests, SEC-22/83/85/86(d)) pass. Before the amendments, v0.3.1 failed CT-017, CT-028, CT-028b (expected drift). |
| R21 | Full suite in **gate mode** against the local S01 API (`revenueos-api`, test profile, pool size 1, `127.0.0.1:8000`) and local `revenueos_test`: `infra/local/run-with-env.sh --db test --profile test --dsns app,inspector,migration -- tests/fixtures/create_probe_roles.sh --run -- <scratch wrapper: seed env, synthetic dev tokens, run/seed cmds, fault module, API URL, log file, pid> env REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests --ignore=tests/failure_injection -rA -q` | `3 failed, 770 passed in 124.72s (0:02:04)`; then `probe-role teardown: probe_roles_remaining=0`; exit 1 | The only failures are `test_n5_edge_413_is_error_v1[content-length / chunked / chunked-lying-content-length]`, each `BLOCKED: no edge in S01 (Q-98 (SRQ-1) pending owner ruling)` (SR-06). 0 skipped. Includes SEC-08 (pool interleaving), forced rows 4a/4b/5a/5b and SEC-88, 405 rows, Q-65 (ADR-Q6) 20(e), probe-role rows. Local integration/e2e only; not a gate on a blank DB. |
| R22 | Failure injection, **separate invocation**: faulty instance on `127.0.0.1:8001` (`REVENUEOS_FAULT_INJECT=after_goal_insert`, test profile), same wrapper, `env REVENUEOS_REQUIRE_IMPLEMENTATION=1 REVENUEOS_FAULTY_API_URL=http://127.0.0.1:8001 tests/.venv/bin/pytest tests/failure_injection -rA -q`; faulty instance stopped afterwards | `2 failed, 3 passed in 0.49s` | FI-001/002/003 PASS (exactly 503 `dependency_unavailable` + `Retry-After`, nothing committed, key not reserved). FAILED by SR-06 because the variables were deliberately not set: `test_postgres_stopped_gives_503_without_leak` (`unset REVENUEOS_PG_START_CMD, REVENUEOS_PG_STOP_CMD`) and FI-010 (`unset REVENUEOS_RESTART_CMD`). Stopping the shared local PostgreSQL would disrupt the other workstreams; **BLOCKED** until run on a dedicated stack, or by the §7.2 manual procedure. |
| R23 | Developer run, no `REVENUEOS_*` set: `tests/.venv/bin/pytest tests -q -rs` | `291 passed, 487 skipped in 7.57s`, exit 0 | 778 tests in total (= R21 773 + R22 5). Every API/DB/boot test skips with `S01 implementation not available: unset …`. |
| R24 | `make gate-a07` (fresh tmpfs gate stack, migrate from blank, seed, inspector, API on 58000, A-07 rows, SEC-19 audit), then `make gate-down` | `14 passed in 5.71s`; `superuser-use-audit: … 0 violation(s)`; `RESULT: PASS`; exit 0. `gate-down`: container and network removed, exit 0 | A-07 rows including SEC-08 pass e2e on a blank-migrated DB in a QA run. The orchestrator's run and the human gate are still required. |
| R25 | 2026-12-12, HEAD `97f659c` (QA changes uncommitted). Contracts **v0.3.2**: `VIRTUAL_ENV=tests/.venv uv pip install tzdata==2026.6` + editable `packages/contracts`; `tests/.venv/bin/pytest tests/contract -q` before and after rewriting CT-033/033b for `db_now` and adding CT-037..038 | before: `2 failed, 197 passed` (CT-033, CT-033b: `TypeError` on the removed `now=`); after: `230 passed in 0.41s` | Expected drift from the v0.3.2 breaking change; no contract defect found. |
| R26 | SR-15 / Q-98 (SRQ-1) self-tests: `tests/.venv/bin/pytest tests/ci/test_ci_checks.py -k "sr06 or sr15"`; `tests/.venv/bin/pytest tests/ci/test_gate_exclusions.py` | `22 passed, 21 deselected`; `42 passed in 10.25s` | Child pytest runs reproduce both reviewer cases (module-level skip / `importorskip` in gate mode → collection error; printed BLOCKED under `-s` → usage error 4) and the exclusion file's fail-closed cases (3 EXCLUDED rc 0; unlisted BLOCKED fails; stale pass, other reason, real failure fail; 15 invalid-file mutations and 11 non-local/expiry contexts → rc 4 `INVALID`; `-k` cannot hide a bad entry). |
| R27 | Throwaway stack: `tests/fixtures/fi_stack.sh up` (project `revenueos-fi`, 127.0.0.1:55441, volume `revenueos-fi_pgdata`; migrate, seed, inspector, Q-100 (SRQ-3) probe chain, API :58101, faulty API :58102), then `tests/fixtures/fi_stack.sh run -- tests/.venv/bin/pytest tests/failure_injection tests/throwaway -rA -q`, then `fi_stack.sh down` | first run: `1 failed, 7 passed in 20.46s` (FI 5/5 passed; the Q-100 control `probe_app_ctl` was refused `db_role`, see §11 O2; control redesigned: `probe_app_free` added). `down`: `probe_roles_remaining=0`, `containers=0, volume revenueos-fi_pgdata present=0`. Second `up` + run: **`9 passed in 20.84s`**, exit 0: FI-001, FI-002, FI-003, `test_postgres_stopped_gives_503_without_leak`, FI-010, and Q-100 ×4. `down` again: probe roles 0, containers 0, volume removed | **Failure injection 5/5 in gate mode** on a throwaway PostgreSQL with persistent storage (PG stop/start and API+PG restart on that project only). `docker volume ls` before and after: only `revenueos_gate_pgdata`, `revenueos_local_pgdata`, `revenueos_local_temporal`; `revenueos-local-postgres-1` never touched. |
| R28 | `tests/.venv/bin/pytest tests/ci/test_fi_stack_refusals.py -q` | `143 passed in 0.80s` | 23 refusal cases × 6 commands exit 2 with no Docker call (fake `docker` on PATH); valid configurations reach Docker; static guard: no `down -v`, only `"$VOLUME"` removed. |
| R29 | Full suite in **gate mode** against the local S01 API (`revenueos-api`, test profile, pool 1, `127.0.0.1:8000`, log to a scratch file) after `make migrate DB=test` (`0002_paused_budget (head)`), `make seed DB=test`, `make inspector`: `infra/local/run-with-env.sh --db test --profile test --dsns app,inspector,migration -- tests/fixtures/create_probe_roles.sh --run -- tests/fixtures/qa_gate_env.sh --seed-env infra/local/.state/seed-local-test.env --api-url http://127.0.0.1:8000 --api-log <log> --api-pid <pid> -- tests/.venv/bin/pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA -q`; API stopped afterwards | **`1110 passed, 3 excluded in 205.95s (0:03:25)`**, exit 0; `probe-role teardown: probe_roles_remaining=0` | 0 failed, 0 skipped. Summary section `EXCLUDED: 3` lists the three N5 ids with ruling (S01-ratified §8.5 Q-98 (SRQ-1)), compensating control (S01-SEC-79) and expiry. Includes Q-99 (SRQ-2), the access-log forced-label test, SEC-81 additions (48 cross-field, 12 fingerprint, 9 compatibility-form, superstring boot), tz rows (36 refusals, 4 boots). Local integration/e2e only. |
| R30 | Developer run, no `REVENUEOS_*` set: `tests/.venv/bin/pytest tests -q -rs` | `519 passed, 603 skipped in 22.27s`, exit 0 | 1122 tests = R29 1113 + FI 5 + throwaway 4. Every skip is `S01 implementation not available: unset …`. |
| R31 | `make gate-a07`, then `make gate-down` | `14 passed in 5.63s`; `superuser-use-audit: 1410 log line(s) parsed, 320 connection(s) received, 21 revenueos_app TCP session(s), 0 violation(s)`; `RESULT: PASS`; exit 0. `gate-down`: container and network removed, exit 0 | QA run; the orchestrator's run and the human gate are still required. |
| R32 | Final gate-mode run, same command as R29 (fresh API on `127.0.0.1:8000`, stopped afterwards), after adding `tests/ci/test_p18_ci_profile.py` (P18 CI part, 9 tests) and the `S01_SEC_80` marker on N5 | **`1119 passed, 3 excluded in 229.88s (0:03:49)`**, exit 0; `probe-role teardown: probe_roles_remaining=0`; `EXCLUDED: 3` (the three N5 ids) | 0 failed, 0 errors, 0 skipped. Before it: `ruff check tests` → `All checks passed!`; `tests/.venv/bin/pytest tests/contract tests/ci -q` → `467 passed in 18.92s`. |
| R33 | Developer run, no `REVENUEOS_*` set: `tests/.venv/bin/pytest tests -q -rs` | `528 passed, 603 skipped in 24.80s`, exit 0 | 1131 tests = R32 1122 + FI 5 + throwaway 4; every skip is `S01 implementation not available: unset …` (0 others). |
| R34 | 2026-12-12, HEAD `d283e6e` + uncommitted CI-parity changes (§12). `make gate-s01` (`infra/local/gate-s01.sh`: GATE stack `revenueos-gate`, tmpfs, `127.0.0.1:55433`; migrate from blank, seed, inspector, API `127.0.0.1:58000` test profile pool 1, the G3 command with `--junitxml`, stop API, superuser-use audit, result check), then `make gate-down` | **`1248 passed, 1 warning, 3 excluded in 247.73s (0:04:07)`**; `probe_roles_remaining=0`; `superuser-use-audit: 14195 log line(s) parsed, 3529 connection(s) received, 54 revenueos_app TCP session(s), 0 violation(s)`, operator sessions 11 (init 4, inspector 3, probe-create 2, probe-drop 2); `check-gate-report [s01]: OK: 1248 passed, 3 EXCLUDED (exactly the 3 ids of tests/gate_exclusions.toml), 0 failed, 0 errors, 0 skipped`; `RESULT: PASS`, exit 0 (4m20.9s). `gate-down` exit 0 | Same G1-G3 as `S01_GATE.md` §1, now on the dedicated gate stack and as one target CI also runs. 1248 = R32's 1119 + 129 new CI-check tests (FI refusals +93, CI-context exclusion rows +6, `test_gate_report.py` +27, P18 +3). The 1 warning is new because `--junitxml` is now set: `test_forced_429.py` uses `record_property`, which pytest flags as incompatible with `xunit2` (not a failure; the property is just absent from the JUnit). JUnit: `errors="0" failures="0" skipped="3" tests="1251"`; the three N5 ids are `<skipped type="pytest.skip" message="EXCLUDED (S01-SEC-80, …): BLOCKED: no edge in S01 (…)">`. |
| R35 | `make gate-fi` (`infra/local/gate-fi.sh`: `fi_stack.sh up` / `run -- pytest tests/failure_injection tests/throwaway -rA --junitxml` / `down`, always torn down) | **`9 passed in 21.11s`** (FI-001, FI-002, FI-003, DB outage, FI-010 = 5/5, plus 4 Q-100 (SRQ-3) rows); `EXCLUDED: 0` (the 3 entries inactive: module not in the run); `check-gate-report [fi]: OK: 9 passed, 0 failed, 0 errors, 0 skipped, 0 excluded`; `probe_roles_remaining=0`; `down: revenueos-fi removed (containers=0, volume revenueos-fi_pgdata present=0)`; `RESULT: PASS`, exit 0 (35.8s) | Same G4 as `S01_GATE.md` §1, as one target. |
| R36 | CI simulation for the exclusion check: `export CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted; make gate-s01`, then `make gate-down` | `context: CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted`; **`1248 passed, 1 warning, 3 excluded in 242.97s (0:04:02)`**; `EXCLUDED: 3`; no `INVALID`; audit `0 violation(s)`; `check-gate-report [s01]: OK …`; `RESULT: PASS`, exit 0. `gate-down` exit 0 | The exclusion file stays valid in a GitHub-hosted context (test profile, loopback), and S01-SEC-80 is EXCLUDED, not failed (S01-ratified §8.6). |
| R37 | Same CI variables plus `REVENUEOS_FI_ALLOW_CI=1`: `make gate-fi` | `9 passed in 22.36s`; `check-gate-report [fi]: OK`; `probe_roles_remaining=0`; `containers=0, volume revenueos-fi_pgdata present=0`; `RESULT: PASS`, exit 0 | The narrowed CI allowance of `fi_stack.sh` lets the GitHub-hosted job run, including the `pg-stop` / `pg-start` / `restart` sub-invocations from the FI tests. |
| R38 | Refusal demo: `CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=self-hosted REVENUEOS_FI_ALLOW_CI=1 tests/fixtures/fi_stack.sh status`; same with `RUNNER_ENVIRONMENT` empty; `github-hosted` with `--project revenueos-fi-x`; `github-hosted` without the opt-in; and `make gate-fi` with `RUNNER_ENVIRONMENT=self-hosted` | `fi_stack: refusing in CI: only an ephemeral GitHub-hosted runner is allowed (… RUNNER_ENVIRONMENT='self-hosted')` exit 2; same for `''` exit 2; `refusing in CI: project must be exactly revenueos-fi (got 'revenueos-fi-x')` exit 2; `refusing in CI without REVENUEOS_FI_ALLOW_CI=1` exit 2; `make gate-fi`: `gate-fi: FAIL: fi_stack.sh up exited 2`, `RESULT: FAIL`, make exit 2, no `revenueos-fi` container created, no teardown attempted | A self-hosted runner is always refused. |
| R39 | `tests/.venv/bin/pytest tests/ci/test_fi_stack_refusals.py -q`; `tests/.venv/bin/pytest tests/ci -q`; the `static` job command with `REVENUEOS_ENV=test CI=true GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted`: `tests/.venv/bin/pytest tests/ci tests/security/test_superuser_guard.py -rA` | `236 passed in 1.57s` (38 refusal cases × 6 commands + 6 positive controls + 2); `363 passed in 22.26s`; `379 passed in 28.91s` | |
| R40 | `make lint`; `make scan-pins`; `make scan-secrets`; `.tools/bin/actionlint` (1.7.12) | `All checks passed!`; `pin-check: 9 file(s) scanned, 0 finding(s)`, superuser-audit self-test `13/13 ok`; `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`; actionlint exit 0, no output | All exit 0. |

## 10. Pass/fail rules

1. **PASS** for S01 requires the §7.1 gate run on the S01 commit with exit code 0: 0 failed, 0 errors, 0 skipped, EXCLUDED only the Q-98 (SRQ-1) named exclusions (never counted as passed), plus failure injection 5/5 on the throwaway stack, plus the §8 evidence attached, plus reviewer reproduction, plus human sign-off. Anything less is **FAIL** or **BLOCKED**, never PASS.
2. Any 5xx in a non-fault test fails the run, including 5xx during the concurrency race.
3. A skipped test is not a pass. A test changed in order to pass requires reviewer approval in the PR. Weakening an assertion is a contract change and needs an ADR or the orchestrator's decision.
4. `xfail` is forbidden. Collection aborts if it is used.
5. If a tool is unavailable (Docker, PostgreSQL, restart command), the affected rows are marked **BLOCKED** with the alternative used, for example the §7.2 manual procedure.
6. Schema-name differences are fixed only in `tests/revenueos_testlib.py::SCHEMA`. Behavioural differences go to the orchestrator.

## 11. Open items, assumptions and risks

| # | Item | Proposed resolution / owner |
|---|---|---|
| Q-02 (Q1) | **Resolved by D-01** (UNIQUE `(tenant_id, key)`, principal stored, identical 409). Original text: Idempotency scope: the conventions say unique `(tenant_id, key)`, but blueprint §9.2 DDL says `(tenant_id, principal_id, key)`. The tests assume tenant scope (ACC-014). A same-tenant, different-principal case is not tested. | Orchestrator / ADR. Add a second tenant-A principal token if principal scope is chosen. |
| Q-50 (Q2) | **Resolved by D-02** (flat §9.3 names; CT-021b/c, CT-024). Original text: Event envelope field names: blueprint §9.3 uses flat `aggregate_id`/`actor_type`/`occurred_at_utc`, but `packages/contracts` uses nested `aggregate{}`/`actor{}`/`occurred_at`. CT-021..023 follow the package (one helper `_envelope`). | Domain/architecture ADR. |
| Q-56 (Q3) | **Resolved by D-06**: fixture `tests/fixtures/create_inspector_role.sh` (Q-61 (ADR-Q2) default, owner acknowledgement pending). Original text: No inspection role exists yet. The platform roles (owner, app) are `NOBYPASSRLS`. | Platform + security: add a local/test-only `BYPASSRLS` SELECT-only role (H5). |
| Q-19 (Q4) | 404 vs 403 for cross-tenant: the conventions fix 404, and the tests enforce 404 indistinguishable from a missing id. | Fixed by the conventions. |
| Q-57 (Q5) | **Resolved by D-09**: 202 only (ACC-020 tightened). Original text: Concurrent identical requests may be answered 202 (replay) or 409 (in-flight). The tests allow both, but require exactly one DB goal and no 5xx. | Orchestrator may tighten to 202-only. |
| Q-58 (Q6) | Column guesses: `goals.status`, `goal_requests.response`. Identifiers are taken from blueprint §9.2 and the conventions. | Adjust `SCHEMA` once ROS-004 lands. |
| Q-59 (Q7) | `GoalReadV1` field: the tests accept `goal_id` or `id`. | Contracts say `goal_id`. Can be tightened. |
| R1 | Whole-table count deltas are sensitive to other writers, for example a future outbox relay that inserts rows. | Run the gate on a dedicated database. Marker and key queries back up the counts. |
| R2 | The fault hook is a production-safety risk if test mode leaks. | H1 requires refusal to start outside test mode. The security reviewer must verify this in code. |
| Q-78 (Q8) | **Resolved by S01-ratified §8.2**: role-named DSNs only (`REVENUEOS_APP_DATABASE_URL`, `REVENUEOS_MIGRATION_DATABASE_URL`, `REVENUEOS_INSPECTOR_DATABASE_URL`); the retired names are refused (exit 4). Original text: App DSN variable name: the work order says `REVENUEOS_APP_DATABASE_URL`; the security list and `.env.example` say `REVENUEOS_TEST_DATABASE_URL`. Both accepted; equal if both set. | Orchestrator: pick one. |
| Q-79 (Q9) | **Resolved by S01-ratified §8 (secret scan scope)**: no `docs/**` exclusion; only `example-*` password placeholders are allowed (self-test `test_sec23_docs_are_scanned_and_example_placeholders_allowed`). Original text: S01-SEC-23 scans the whole repository except `docs/**`: the specification itself quotes a superuser DSN (the S01-SEC-18 self-test command), so a literal whole-repo scan can never pass. | Security reviewer: confirm the `docs/**` exclusion. |
| Q-80 (Q10) | Shared `revenueos_test`: the persistence package's own DB tests downgrade/upgrade it, which drops the inspector's grants and the rows the A-07 rows need. | Run the A-07 gate on a dedicated, freshly migrated DB in CI; never concurrently with the persistence suite. |
| G1 | Partly addressed by `tests/security/` (A-07 rows, S01-SEC-18/21/23). Now also covered: see §6.5. Still not covered: see §6.5 "Not implemented or not runnable here". Original text: Not covered here: SQL-injection probes, RLS bypass with the app role, connection-pool tenant leakage, token expiry/issuer/audience (blueprint §17.3), log scrubbing (manual only), performance. | The security workstream's adversarial suite, and S09 hardening. |
| Q-92 (Q11) | **Resolved by Q-90 (BE-Q1) forced instances**: rows 4a/4b/5a/5b and SEC-88 run on forced instances, labelled as forced (not evidence of a limiter or of S04 caps). Original text: **ADR question.** HTTP_ERRORS §2.5 suggests `xfail(strict=True)` for the 429 rows, but this plan forbids xfail (§10.4). The rows use the `blocked` marker (skip `BLOCKED: no S01 mechanism to force 429`). A test-only 429 hook would let them run. | Orchestrator / backend: provide a test-profile rate/spend hook, or accept BLOCKED for S01. |
| Q-89 (Q12) | **ADR question.** Row 1b with `Transfer-Encoding: chunked` **and** a lying `Content-Length` asserts 413 ErrorV1 (the contract). RFC 9112 §6.3 lets a server answer 400 or close the connection for TE+CL. | Architecture: confirm 413, or allow 400 for that framing only. |
| Q-84 (Q13) | **Resolved by Q-84 (PROBE-01)**: roles renamed `probe_mid` / `probe_member`, created on `revenueos_test` only and dropped in teardown (`--run`), CI row 83. Original text: `tests/fixtures/create_probe_roles.sh` creates two local/test-only roles (`probe_mid` NOLOGIN, `probe_member` LOGIN) for the Q-65 (ADR-Q6) transitive-membership boot case. No role with a path to the superuser is created; the superuser-attribute and member-of-superuser branches of Q-65 stay backend unit-test responsibilities. | Owner acknowledgement before the probe roles are provisioned. |
| Q-93 (Q14) | **Resolved (SR-21 correction).** SEC-33 is covered by `tests/security/unit/test_token_clock.py`, which calls the **real** `revenueos_api.tokens.verify_synthetic_token` at the H-SEC-7 function boundary (injected clock, fresh runtime key, QA's own signer); the earlier text "against a reference verifier" was wrong. Plus the e2e SEC-31 boundaries. | None. |
| O1 | Observation (not a failure): a tab inside `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` is refused by the config parser (`startup_refused:config:<VAR>`, exit 2) before the `token_config` check. Fails closed; the refusal line differs from the other SR-08 cases. | Backend: confirm this is the intended refusal path. |
| O2 | Q-100 (SRQ-3) observation: the API refuses ANY role membership of the runtime role (`role_membership`), not only a path to a superuser/BYPASSRLS role, and stderr carries only the check name (`profile_safety_refused:db_role`). A black-box test therefore cannot tell `member_of_superuser` from `role_membership`: a chain broken before the superuser is still refused. The positive control that boots is the same login with no membership. | Backend / reviewer: accept, or expose a non-secret reason code (e.g. in the startup log) so Q-100 can assert the exact reason. |
| O3 | Q-98 (SRQ-1) exclusion expiry is detected only from repository markers and the run context (§7.1). A non-local deployment that leaves none of those markers would not invalidate the file by itself. | Records/orchestrator: create `docs/evidence/G5_GATE.md` or set `REVENUEOS_DEPLOYMENT_TARGET` in any deployment pipeline; delete the file at the first non-local deployment. |
| O5 | P18 CI part: the `static` job in `.github/workflows/ci.yml` runs `tests/.venv/bin/pytest tests/ci tests/security/test_superuser_guard.py` without `REVENUEOS_ENV=test` (no workflow sets it). Nothing selects `ci`, so nothing is refused, but the row text says every job that starts the QA suite sets `test`. | Platform (owns `ci.yml`): add `REVENUEOS_ENV: test` to that job's env; QA then extends `test_p18_ci_profile.py` to require it. |
| O4 | `fi_stack.sh` reuses the platform's `infra/local/docker-compose.yml` unchanged with a `-p` project and an `!override` file. A base-file change to the volume or port layout must be mirrored in `tests/fixtures/fi/docker-compose.fi.yml`. | QA; `tests/ci/test_fi_stack_refusals.py` guards the refusals and the no-`down -v` rule. |
| R3 | Raw-socket oversize tests (Q-71 (Q-9) row 1/1b, SEC-53): a server that resets the connection after sending 413 can lose the response (flake). The helper tolerates write errors and reads what arrived. | Watch in the gate run; report a reset as an implementation finding (the contract requires the 413 body). |

## 12. CI parity for the S01 gate (owner ruling S01-ratified §8.6; added 2026-12-12)

**Ruling.** A hosted CI run is required for S01, and CI must use **the same gate configuration** as the local gate: S01-SEC-80 is reported **EXCLUDED, not failed**, under the Q-98 (SRQ-1) exclusion file.

**Gap closed.** Before this change CI ran `make test` (QA suite in **dev** mode, N5 skipped) and `make gate-a07`; it never ran the full gate-mode suite against a live API (local G3) or failure injection (local G4), so the exclusion file was never exercised in CI.

**Targets (developer and CI run the same ones).**

| Target | Script | Local equivalent | CI job (`.github/workflows/ci.yml`) |
|---|---|---|---|
| `make gate-s01` | `infra/local/gate-s01.sh` | G1-G3 (§7.1, `S01_GATE.md` §1), on the GATE stack | `gate-s01`: "S01 gate G1-G3 (blank gate DB, migrate, seed, inspector, API, full QA suite in gate mode, SRQ-1 EXCLUDED, audit)", then `make gate-down`; artifact `s01-gate-artifacts` = `build/gate-s01/` |
| `make gate-fi` | `infra/local/gate-fi.sh` | G4 (`fi_stack.sh up` / `run` / `down`) | `gate-fi`: "S01 gate G4 (failure injection 5/5 + Q-100 SRQ-3 on the throwaway stack)", step env `REVENUEOS_FI_ALLOW_CI: "1"`; artifact `s01-fi-artifacts` = `build/gate-fi/` |

Both jobs: actions pinned by the existing SHAs, `permissions: contents: read` (workflow level), no secrets, `cp infra/local/.env.example infra/local/.env`, `make bootstrap`, then the target; job env `REVENUEOS_ENV: test`. The existing job names are unchanged (`static` keeps "lint, typecheck, pin-check, CI rows"); SR-29 / O5: the `static` job now sets `REVENUEOS_ENV: test`, and `tests/ci/test_p18_ci_profile.py::test_p18_workflow_jobs_that_call_pytest_set_profile_test` requires it for every job that calls pytest directly.

**`make gate-s01` steps.** Fresh gate PostgreSQL (`compose down` first; tmpfs; never `revenueos-local`) → migrate from blank (`downgrade base`, `upgrade head`, `current`; migration URL only) → seed (`infra/local/.state/gate-s01-seed.env`, tenant ids only) → inspector (SR-12 window from the container clock) → API (`revenueos-api`, test profile, app URL only, `REVENUEOS_DB_POOL_SIZE=1`, `127.0.0.1:58000`; refuses to start if the port is taken) → `run-with-env.sh --dsns app,inspector,migration -- env REVENUEOS_OPERATOR_WINDOWS_FILE=… create_probe_roles.sh --run -- qa_gate_env.sh … -- pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA -p no:cacheprovider -o junit_suite_name=revenueos-s01-gate --junitxml=build/gate-s01/s01-gate-junit.xml` → stop the API → superuser-use audit with the operator windows `inspector`, `probe-create`, `probe-drop` (the probe fixture now records its own create/drop windows when `REVENUEOS_OPERATOR_WINDOWS_FILE` is set, so the windows do not cover the test run) → result check. The gate stack is left up; `make gate-down` stops it.

**Result check** (`tests/ci/check_gate_report.py`, self-tests `tests/ci/test_gate_report.py`). What pytest emits: JUnit has no "excluded" outcome; the root conftest writes an EXCLUDED test as `<skipped type="pytest.skip" message="EXCLUDED (S01-SEC-80, <ruling>): BLOCKED: <reason>">`, never as a passed testcase, and the terminal summary shows `N passed, 3 excluded`. The conftest's `gate_excluded` user property does **not** reach the JUnit (pytest takes testcase properties from the teardown report). The check therefore makes the artifact unambiguous by rule: in a gate JUnit every `<skipped>` must be one of the `tests/gate_exclusions.toml` ids with that `EXCLUDED (<row>, …)` message and its exact BLOCKED reason; the set equals the file's ids; 0 failures, 0 errors, no other skip, > 0 passed; the log's final summary is exactly `<passed> passed, 3 excluded` (a `N warning(s)` part is ignored), with the same counts as the JUnit; the log's EXCLUDED section lists exactly those ids and the file's sha256. It prints the EXCLUDED list (row, ruling, compensating control, expiry, JUnit message) into the job log and writes `build/gate-s01/gate-exclusions-report.txt`. `fi` mode: 0 failed / errors / skipped / excluded, and every module under `tests/failure_injection` and `tests/throwaway` has a passing testcase.

**Exclusion validity in CI.** `tests/revenueos_gate.py` is unchanged: its invalidation rules do not look at `CI` / `GITHUB_ACTIONS` / `RUNNER_ENVIRONMENT`, so a GitHub-hosted run with the test profile and loopback targets keeps the file valid (R36). New self-tests in `tests/ci/test_gate_exclusions.py`: `test_github_hosted_ci_run_on_loopback_is_a_local_run`, `test_excluded_reported_excluded_in_github_hosted_ci` (child gate run with the CI variables: `3 excluded`, exit 0), and `test_github_hosted_ci_does_not_relax_the_invalidation` (profile unset, remote API URL, remote DSN, deployment marker still invalidate the file in CI).

**Guard change for the security reviewer: `tests/fixtures/fi_stack.sh` CI allowance.** Before: `CI=true` was refused unless `REVENUEOS_FI_ALLOW_CI=1`; with the opt-in, any CI system, any runner and any `revenueos-fi*` project was accepted. Now a run counts as CI when `CI` **or** `GITHUB_ACTIONS` is non-empty, and in CI the script proceeds only if **all** hold: `GITHUB_ACTIONS=true`, `RUNNER_ENVIRONMENT=github-hosted` (ephemeral VM; self-hosted or unset is refused), `REVENUEOS_FI_ALLOW_CI=1`, and project exactly `revenueos-fi`. Unchanged: the shared project names and ports are refused, the profile must be local/test, `down` never uses `-v` and removes only `revenueos-fi_pgdata`. Side effect: a developer shell with `CI` or `GITHUB_ACTIONS` set (any value, e.g. `CI=1`) is now refused locally. Residual risk: the runner type is read from environment variables, which a workflow author controls; the real control is `runs-on: ubuntu-24.04` in `ci.yml` and review of workflow changes. The rotation tool's CI refusal (`infra/local/rotate_local_passwords.py`, `rotation_selftest.py`; SR-22) is **not** changed. Self-tests: `tests/ci/test_fi_stack_refusals.py` (15 new refusal cases × 6 commands; positive controls for the GitHub-hosted opt-in with the default project).

**Not yet evidence.** R34-R40 are local runs in this session. The hosted CI run (the draft PR from `claude/loving-feynman-dqvv4d` to `main`) has not happened yet; its link goes into `S01_GATE.md` through the owner's process, not by editing the frozen §1.
