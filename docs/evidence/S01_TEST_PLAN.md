# S01 Test Plan: Transactional Goal Intake

| Field | Value |
|---|---|
| Stage | Written in S00 (tests come before implementation). Executes in S01. |
| Owner | QA workstream (owns `tests/**` and this file) |
| Sources | Blueprint v2 §8.1, §9.2–9.3, §9.6, §10.1–10.2, §16.3, §17.1–17.4, §19.3–19.5; kickoff §4 (ROS-001..010, EXIT S01); `docs/evidence/S00_EXECUTION_PLAN.md` shared conventions |
| Repository revision when written | `2e36c93` (tests not yet committed) |
| Status | **No test has run against an S01 implementation yet.** The S01 API, migrations and seed data do not exist. Section 9 lists every run so far. None of them is evidence that S01 works. |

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
| Security (negative) | `test_auth_and_tenancy.py` and `@security` cases | httpx + psycopg | 401 on missing, garbage, tampered or wrong-scheme credentials, with **no DB write**. Cross-tenant GET returns 404, indistinguishable from a random id. Client-supplied tenant headers are ignored. Client-supplied `tenant_id`, capabilities, risk, status or ids are rejected with 422. Optional 403. | same |
| Failure injection | `tests/failure_injection/test_atomic_rollback.py` | API started with a fault hook | A forced exception between the goal insert and the outbox insert persists nothing, and the key can be reused afterwards. The hook cannot be triggered by a request header. | `REVENUEOS_FAULTY_API_URL` |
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
| Test dependencies | `tests/requirements-test.txt`, all exact pins: pytest 9.2.0, httpx 0.29.0, psycopg[binary] 3.3.10, plus their transitive dependencies |
| Contracts | `uv pip install -e packages/contracts` (pydantic 2.14.4 pinned by that package) |
| Database | PostgreSQL from `infra/local/docker-compose.yml` (platform workstream). Must be a real PostgreSQL, never SQLite or a mock. |
| Inspection role | `REVENUEOS_DATABASE_URL` must use a role that sees **all tenants' rows**. The platform compose says tests must not use the superuser, and the owner role is `NOBYPASSRLS` under `FORCE ROW LEVEL SECURITY`. So the S01 implementation must provide a local/test-profile-only role (proposed name `revenueos_qa_inspector`) with `LOGIN NOSUPERUSER BYPASSRLS`, `SELECT` only on S01 tables, and no DDL/DML. The `db` fixture **fails** (it does not skip) if the role is subject to RLS on any S01 table. Otherwise "no write" checks could be blind to rows hidden by RLS. This is an open item for platform/security (§10). |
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
| ACC-001 | 202. `goal_id` and `event_id` are UUIDs, `status=accepted`, `outbound_enabled=false`. |
| ACC-002 | Table deltas are exactly +1/+1/+1. The goal row has `status=accepted`. `goal_requests` holds the key, hash, `goal_id` and the same tenant. The outbox row has `event_type=goal.created`, the same tenant, and contains the response `event_id`. |
| ACC-003 | The outbox row does not contain the bearer token or the word "Bearer". |
| ACC-004 | Owner GET returns 200 with the same id and `status=accepted`. |
| ACC-005 | Tokens A and B map to different tenants. |
| ACC-010 | Same key and body: 202, same `goal_id`/`event_id`, snapshot unchanged. |
| ACC-011 | Same key, keys reordered and re-indented: replay, not 409. |
| ACC-012 | Same key with a changed top-level, nested-number or nested-string field: 409 `idempotency_conflict`, snapshot unchanged. |
| ACC-013 | After a 409, the original body still replays to the original goal. |
| ACC-014 | Tenant B reusing A's key and body gets an independent goal in tenant B. A's rows are untouched. |
| ACC-020 | 16 parallel identical requests: only 202/409, one `goal_id`, exactly one goal, request row and event. |
| ACC-021 | 16 parallel requests with distinct bodies under one key: exactly one 202, the rest 409. |
| ACC-030 | Missing header, `Bearer` with no token, garbage, Basic, tampered token, or token without scheme: 401 `unauthenticated`, token never echoed. |
| ACC-031 | Anonymous GET: 401, no goal data. |
| ACC-032 | Tenant B GET of A's goal: 404 `not_found`. Code, message, details and keys equal a random-id 404 (UUIDs normalised). No ETag/Last-Modified/Location. The body does not contain A's marker or tenant id. |
| ACC-033 | B's replay of A's key never returns A's goal id. |
| ACC-034 | A tenant header naming B is ignored: the goal belongs to A and B gets 404. Rejecting with 400/422 and no write is also accepted. The header cannot widen reads. |
| ACC-035 | `tenant_id` at top level, in `execution` or in `target`: 422. |
| ACC-036 | `capabilities`, `risk_tier`, `principal_id`, `status`, `goal_id` or `policy_version` in the body: 422. |
| ACC-037 | Principal without `goal.create`: 403 `forbidden`. Optional token; skips with a reason if it is absent. |
| ACC-040 | `outbound_enabled=true`: 422. |
| ACC-041 | 22 invalid values: intent missing, empty, whitespace, non-string, 100k characters or containing a bidi override; goal_type missing or unknown; target not an object; negative success/spend/sources; float spend; absurd sources; bad currency; non-date, past or naive deadline; non-bool outbound; unknown top-level or nested field; unversioned pack. All give 422, and the error body is under 10 kB (no echo). |
| ACC-042 | Malformed JSON, array, null, string, empty or truncated body: 422. |
| ACC-043 | `Content-Type: text/plain`: 415 or 422 with ErrorV1. |
| ACC-050 | Missing key, or a key that is 7 or 129 characters or contains a space, punctuation, slash, unicode or a tab: 422. |
| ACC-051 | Keys of exactly 8 and 128 characters: 202. |
| ACC-060..062 | Liveness needs no auth, readiness returns 200, neither leaks a DSN or credentials, errors carry `request_id`. |
| ACC-070 | Seed emails use reserved domains only, and there are ≥2 tenants. |
| FI-001 | Faulty instance returns 5xx with ErrorV1 keys and no leak. Table counts are unchanged and no marker or key rows remain. |
| FI-002 | After a rolled-back attempt, the same key on the healthy API gives 202 with exactly one goal, request row and event. |
| FI-003 | The fault header is ignored by the healthy API. |
| FI-010 | Create, restart API and DB, wait for ready, then: GET returns the same goal and status, goal and request rows are unchanged, there is still one outbox event, replay dedupes, and B gets 404. |
| CT-001..023 | Contract surface exported. The §10.2 example validates. `tenant_id` and unknown or authority fields are rejected. Outbound is rejected. Invalid values are rejected. Errors do not echo input. Hash ignores order and whitespace, is sensitive to changes and types, and is stable. Key grammar holds. ErrorCode values. ErrorV1 shape forbids extras. GoalAccepted example validates. GoalRead has no `tenant_id`. Envelope requires a tenant, rejects unregistered types and extra fields, and rejects a free-text intent in the `goal.created` payload. |

## 7. Commands that will be used once the implementation exists

These are the exact commands. `make` targets do not exist yet (blueprint §15.4 calls them an implementation contract). Once ROS-009 creates `make test`, it must call the same pytest invocation.

### 7.1 Automated gate run

```bash
git rev-parse HEAD                                   # record SHA
uv --version; python --version; docker compose version
docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env up -d postgres
# S01 implementation steps (owned by backend/platform; names per ROS-001/004/009):
#   apply migrations from blank DB; seed synthetic tenants; mint synthetic tokens; start API (+ faulty API with H1)
uv venv tests/.venv
VIRTUAL_ENV=tests/.venv uv pip install -r tests/requirements-test.txt
VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts
export REVENUEOS_API_URL=http://127.0.0.1:8000
export REVENUEOS_FAULTY_API_URL=http://127.0.0.1:8001
export REVENUEOS_DATABASE_URL='postgresql://revenueos_qa_inspector:<local>@127.0.0.1:55432/<s01 db>'
export REVENUEOS_TOKEN_TENANT_A=... REVENUEOS_TOKEN_TENANT_B=... REVENUEOS_TOKEN_TENANT_A_NO_CREATE=...
export REVENUEOS_RESTART_CMD='docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env restart postgres api'
REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests -v -rA \
  --junitxml=tests/artifacts/s01-junit.xml 2>&1 | tee tests/artifacts/s01-pytest.log
```

`REVENUEOS_REQUIRE_IMPLEMENTATION=1` makes missing environment variables or a missing contracts package a **hard error** (exit 4) instead of a skip. A gate run can therefore never go green by skipping.

### 7.2 Manual restart procedure (only if `REVENUEOS_RESTART_CMD` cannot be used)

1. Create a goal as tenant A. Record `goal_id`, the key and the body.
2. Run the SQL in §8 and save the output.
3. `docker compose ... stop api postgres`, then `docker compose ... up -d postgres api`, then wait for `curl -fsS $REVENUEOS_API_URL/health/ready`.
4. GET the goal as A (expect 200, same status). GET as B (expect 404). Replay the POST (expect 202, same `goal_id`).
5. Run the §8 SQL again. The output must be identical, except `published_at`/`attempts` if a relay exists.
6. Paste the commands and raw output into `S01_GATE.md`. **Do not mark PASS without the raw output.**

## 8. Evidence to capture for `S01_GATE.md` (blueprint §17.4)

- Commit SHA, `uv`/Python/PostgreSQL/Docker versions, the `pip freeze` of `tests/.venv`.
- Full pytest log and junit XML. The summary line must show 0 failed, 0 errors and, in gate mode, no "implementation not available" skips. The only acceptable skip is ACC-037, and only if the 403 token is explicitly deferred by the owner.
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

## 9. Runs so far (actual output; none against an implementation)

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

## 10. Pass/fail rules

1. **PASS** for S01 requires the §7.1 gate run on the S01 commit with exit code 0: 0 failed, 0 errors, 0 implementation skips (ACC-037 only by recorded owner deferral), plus the §8 evidence attached, plus reviewer reproduction, plus human sign-off. Anything less is **FAIL** or **BLOCKED**, never PASS.
2. Any 5xx in a non-fault test fails the run, including 5xx during the concurrency race.
3. A skipped test is not a pass. A test changed in order to pass requires reviewer approval in the PR. Weakening an assertion is a contract change and needs an ADR or the orchestrator's decision.
4. `xfail` is forbidden. Collection aborts if it is used.
5. If a tool is unavailable (Docker, PostgreSQL, restart command), the affected rows are marked **BLOCKED** with the alternative used, for example the §7.2 manual procedure.
6. Schema-name differences are fixed only in `tests/revenueos_testlib.py::SCHEMA`. Behavioural differences go to the orchestrator.

## 11. Open items, assumptions and risks

| # | Item | Proposed resolution / owner |
|---|---|---|
| Q1 | Idempotency scope: the conventions say unique `(tenant_id, key)`, but blueprint §9.2 DDL says `(tenant_id, principal_id, key)`. The tests assume tenant scope (ACC-014). A same-tenant, different-principal case is not tested. | Orchestrator / ADR. Add a second tenant-A principal token if principal scope is chosen. |
| Q2 | Event envelope field names: blueprint §9.3 uses flat `aggregate_id`/`actor_type`/`occurred_at_utc`, but `packages/contracts` uses nested `aggregate{}`/`actor{}`/`occurred_at`. CT-021..023 follow the package (one helper `_envelope`). | Domain/architecture ADR. |
| Q3 | No inspection role exists yet. The platform roles (owner, app) are `NOBYPASSRLS`. | Platform + security: add a local/test-only `BYPASSRLS` SELECT-only role (H5). |
| Q4 | 404 vs 403 for cross-tenant: the conventions fix 404, and the tests enforce 404 indistinguishable from a missing id. | Fixed by the conventions. |
| Q5 | Concurrent identical requests may be answered 202 (replay) or 409 (in-flight). The tests allow both, but require exactly one DB goal and no 5xx. | Orchestrator may tighten to 202-only. |
| Q6 | Column guesses: `goals.status`, `goal_requests.response`. Identifiers are taken from blueprint §9.2 and the conventions. | Adjust `SCHEMA` once ROS-004 lands. |
| Q7 | `GoalReadV1` field: the tests accept `goal_id` or `id`. | Contracts say `goal_id`. Can be tightened. |
| R1 | Whole-table count deltas are sensitive to other writers, for example a future outbox relay that inserts rows. | Run the gate on a dedicated database. Marker and key queries back up the counts. |
| R2 | The fault hook is a production-safety risk if test mode leaks. | H1 requires refusal to start outside test mode. The security reviewer must verify this in code. |
| G1 | Not covered here: SQL-injection probes, RLS bypass with the app role, connection-pool tenant leakage, token expiry/issuer/audience (blueprint §17.3), log scrubbing (manual only), performance. | The security workstream's adversarial suite, and S09 hardening. |
