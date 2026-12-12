# API design: S01 goal intake (`apps/api`, package `revenueos_api`)

Status: **implemented, unreviewed** (Backend Agent, S01 step 3 of `docs/decisions/S01-ratified.md`
§8.3; tickets ROS-002, ROS-003, ROS-005, ROS-006, ROS-007). It must not merge before the A-07 gate
passes and the Security Reviewer (never the implementer) has reviewed it.

Binding sources: `docs/decisions/S01-ratified.md` (D-01, D-05, D-08 to D-12, §1.1, D-14, D-21 to
D-23, §5.1, §8 table, §8.2), `docs/contracts/HTTP_ERRORS.md` (§2 order, §2.2 walk-through, §2.5
adjacent pairs), `packages/contracts` v0.3.0, `packages/persistence` and
`docs/architecture/A07_RLS_DESIGN.md`, `docs/security/S01_SECURITY_TEST_LIST.md` (§2.1, §3.5).

## 1. Scope

| Route | Purpose |
|---|---|
| `POST /v1/goals` | Accept a `GoalCreateV1` and answer `202 GoalAcceptedV1`. One transaction writes `goal_requests`, `goals` and `outbox_events`. |
| `GET /v1/goals/{goal_id}` | `200 GoalReadV1`, scoped to the caller's tenant. |
| `GET /health/live` | `{"status":"live"}`. The process is up; no DB access. |
| `GET /health/ready` | `{"status":"ready"}` after one `SELECT 1` on the pool; `503 dependency_unavailable` + `Retry-After` otherwise. |

Anything else returns 404 `not_found` as an ErrorV1. A known path with another method returns 405
with an `Allow` header and an ErrorV1 body whose code is `not_found`; see ADR-Q7 in §9.
`/docs`, `/redoc` and `/openapi.json` are disabled, and trailing-slash redirects are off.

S01 has no external effect of any kind. The outbox row is the only record of the event, and no
relay exists yet. Any future external effect goes through the policy/tool gateway (AGENTS.md).

## 2. Module map (framework-free core, thin HTTP edge)

| Module | Responsibility | Imports FastAPI? |
|---|---|---|
| `cli.py` | `revenueos-api` console script (H-SEC-1). Takes no arguments. Refuses with one stderr line and an exit code. | no |
| `bootstrap.py` | `build_runtime(env)`: config → startup guard → engine → verifier → store. Runs before the port is bound. | no |
| `profile_safety.py` | `assert_profile_safety()` (§1.1 + ADR-Q6 + §8.2), five checks in a fixed order. | no |
| `config.py` | `Settings.from_env`. The API reads exactly one DSN, `REVENUEOS_APP_DATABASE_URL`. | no |
| `keys.py` | Ed25519 public-key loader (PEM LF/CRLF, DER, JWK without `d`, raw 32 bytes). Fingerprint = sha256 of the raw public key. | no |
| `tokens.py` | `verify_synthetic_token(token, *, now)` (H-SEC-7) and `principal_from_authorization`. | no |
| `capabilities.py` | CAPABILITY_POLICY §4.1 role → capability matrix. | no |
| `http_checks.py` | Pure step functions for 413, 415, 422-parse, Idempotency-Key, 422-validation and path id. | no |
| `store.py` | `GoalStore`: tenant status, read-only idempotency lookup, D-09 transaction, goal read. | no |
| `errors.py` | `ApiError`, ErrorV1 bodies, `Retry-After` / `WWW-Authenticate` headers. | no |
| `jsonlog.py` | JSON lines logging with an allow-listed field set (H-SEC-9). | no |
| `app.py` | FastAPI routes and middleware. Runs the steps in `ERROR_CHECK_ORDER`. | yes |
| `fault_inject.py` | TEST-ONLY fault hook (H-SEC-8). Imported only when `REVENUEOS_ENV=test` and `REVENUEOS_FAULT_INJECT` is set. | no |
| `dev/` | Committed synthetic TEST-ONLY Ed25519 key pair and the `revenueos-dev-token` CLI (local/test only). The private key is excluded from the wheel and sdist. | no |

## 3. `POST /v1/goals`: check order (Q-9, `revenueos_contracts.ERROR_CHECK_ORDER`)

The first failing step answers, with exactly one code per response. HTTP_ERRORS.md §2.2 is the
walk-through and §2.5 is the adjacent-pair matrix.

| # | Step | Status / code | Implementation |
|---|---|---|---|
| 1 | body_size | 413 `payload_too_large` | Bytes are counted **while streaming**, and reading stops at 65,537 bytes (`DEFAULT_MAX_BODY_BYTES` = 64 KiB, D-21). A declared `Content-Length` above the limit is a fast path, never the only check; chunked bodies are counted the same way. No DB access, no auth. |
| 2 | content_type | 415 `unsupported_media_type` | Exactly one `Content-Type`, equal to `application/json` with at most `charset=utf-8`. Any `Content-Encoding` other than `identity` is refused. |
| 3 | authn | 401 `unauthenticated` + `WWW-Authenticate: Bearer realm="revenueos"` | Exactly one `Authorization: Bearer <jws>` header. EdDSA only, pinned `kid`/`iss`/`aud`, strict header `{alg,typ,kid}`, signature checked before claims are parsed. Skew ≤ 60 s, lifetime ≤ 900 s (D-11). An **unknown tenant** (tenant status lookup returns no row) gets the same 401 body and headers as a bad signature; the reason (`auth_reason`) goes only to the log. |
| 4 | tenant_status_and_capability | 403 `forbidden` | The tenant status is read from the DB **on every request**, with no cache (H-SEC-4, ADR-Q10). Anything other than `active` → 403. Then `goal.create` (`business_owner`, `enterprise_supervisor`). This runs before any idempotency lookup, so a suspended tenant can never replay a cached 202 (the D-04 property, S01-SEC-37). |
| 5 | rate_and_spend | 429 `rate_limited` / `spend_cap_reached` + `Retry-After` | Reserved. S01 has no limiter and no spend enforcement (Q-8 ships in S04). In the test profile only, the fault points `rate_limited` / `spend_cap_reached` force this step (§7); this needs Security Reviewer approval (§9, BE-Q1). |
| 6 | parse_canonical | 422 `validation_failed` | `parse_json_strict`: UTF-8, no BOM, no duplicate keys, an object at the top level. Number rule (§8.2): integers only, within ±(2^53−1); `.`, `e`, `E` and `-0` are refused. Then `Idempotency-Key`: exactly one header, contract syntax. |
| 7 | idempotency | 409 `idempotency_key_conflict` | Read-only `SELECT` on `(tenant_id, idempotency_key)`, with nothing written. Same principal **and** same fingerprint → the stored 202 is returned byte-for-byte. A different principal **or** a different fingerprint → one identical 409 (D-01). Fingerprint = `request_fingerprint("POST", "/v1/goals", body)` over the JCS form (RFC 8785). |
| 8 | validation | 422 `validation_failed` / `unsupported_goal_type` | `GoalCreateV1` plus `check_deadline_window`. All errors are reported through `safe_validation_details` (values never echoed), and the code comes from `error_code_for_validation`. `outbound_enabled: true` → 422. |
| 9 | write | 202 / 409 / 503 | The D-09 transaction (§4). |

`GET /v1/goals/{id}`: 401 → 403 (tenant status, then `goal.read`: also `security_compliance`) →
429 (reserved) → 422 (malformed id, value not echoed) → 404 (absent **or** another tenant's goal,
same body) → 200.

Every response carries `x-request-id` (`req-` + 32 hex, equal to `ErrorV1.request_id`),
`cache-control: no-store` and `x-content-type-options: nosniff`, and no `server` header.
An unhandled exception becomes `500 internal_error` with `details: null`. Only the exception class
and stack location are logged, never the message, which could contain SQL parameters.

## 4. Transaction (D-09, ROS-006/007)

Everything runs inside `revenueos_persistence.tenant_transaction(engine, principal.tenant_id)`,
which sets transaction-local `app.tenant_id` (D-05, FORCE RLS). The tenant id comes only from the
verified token (A-01); body, header and query values are ignored or rejected.

```
-- connection option: -c lock_timeout=REVENUEOS_DB_LOCK_TIMEOUT_MS (create_app_engine)
BEGIN; set_config('app.tenant_id', …, true)
  SELECT status FROM tenants WHERE id = :tenant            -- re-check (suspension between 4 and 9)
  INSERT INTO goal_requests (…) VALUES (…)
    ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id
  if no row:  SELECT winner → same principal+fingerprint ? winner's 202 : 409   (race loser)
  else:       INSERT INTO goals (…)                          -- goal_spec without intent
              [test only: fault point after_goal_insert → rollback → 500]
              INSERT INTO outbox_events (…)                  -- goal.created EventEnvelopeV1
COMMIT                                                       -- deferred FK goal_requests→goals
```

* `goal_requests` stores `principal_id`, `request_fingerprint`, `response_status` (202) and
  `response_summary` (the `GoalAcceptedV1` ids). It never stores the request body.
  `expires_at = created_at + 7 days` comes from the column defaults and the CHECK (D-23).
* The outbox payload is `GoalCreatedPayloadV1`, without `intent` or target details. The envelope
  has `actor_type=human` and `trace_id = request_id`.
* `policy_version` is the constant `policy@0.0.0-s01` (Q-24).
* The concurrent same-key race: the loser blocks on the winner's uncommitted row. After COMMIT it
  sees the winner and returns the winner's 202, or 409. If the winner's row is not visible after a
  conflict (only possible with a purge), it retries twice and then returns 503.
* DB failures map to 503 `dependency_unavailable` + `Retry-After: 2`:
  * `55P03` lock_timeout;
  * `57014` statement cancel;
  * `40001` / `40P01` serialization or deadlock;
  * `57P0x` admin shutdown;
  * `53300` too many connections;
  * `08xxx` connection errors;
  * pool timeout and disconnects.
  No other DB error maps to 503; it becomes a 500. No external effect happens before COMMIT
  (there is none at all in S01).

## 5. Startup guard: `assert_profile_safety()` (§1.1, ADR-Q5, ADR-Q6, §8.2)

The guard runs before the port is bound. The first failing check is reported as one stderr line,
`profile_safety_refused:<check>`, and the process exits 3. The line never contains a DSN,
password or key material.

| # | Check | Refuses when | Profiles |
|---|---|---|---|
| 1 | `unknown_profile` | `REVENUEOS_ENV` is not exactly `local`, `test`, `staging`, `pilot` or `production`. Unset or empty means `production`. Case and whitespace are not normalised. | all |
| 2 | `inspector_url` | `REVENUEOS_INSPECTOR_DATABASE_URL` is present (even empty). Only its presence is checked; the API never connects with it. | outside local/test |
| 3 | `fault_inject` | `REVENUEOS_FAULT_INJECT` is present (even empty) and the profile is not `test`; or, in `test`, it names an unsupported point. | all |
| 4 | `synthetic_key` | The loaded verification key's fingerprint equals the committed synthetic key, whatever the file encoding. | outside local/test |
| 5 | `db_role` | See the two parts below. | **all** |

Check 5 has two parts:

* **Pre-connect:** the app DSN has no user, names a forbidden user (superuser), or names the same
  user as `REVENUEOS_MIGRATION_DATABASE_URL`, `REVENUEOS_INSPECTOR_DATABASE_URL` or
  `REVENUEOS_MIGRATION_DB_ROLE`. The other DSNs are only parsed for the comparison, never
  connected.
* **Connected:** the role fails `revenueos_persistence.assert_db_role_safe(conn, migration_role=…)`
  (superuser, BYPASSRLS, memberships, ownership, migration role …). As defence in depth, the API
  also refuses when the role is a tenant-table owner, or a **transitive** member of any superuser
  or BYPASSRLS role.

Platform interface (A07_RLS_DESIGN §7): `assert_db_role_check` calls
`assert_db_role_safe(conn, migration_role=resolve_migration_role(env))` directly; no adapter.
Every `UnsafeDatabaseRoleError` (from either call) becomes `profile_safety_refused:db_role`.
Bootstrap builds the engine with `check_role=False` and runs this check itself, so it can wait
`REVENUEOS_DB_STARTUP_WAIT_S` for PostgreSQL and add the defence-in-depth checks.

Other refusals:
* `startup_refused:config:<VAR>`, exit 2 (bad or missing setting, or arguments given);
* `startup_refused:db_unavailable`, exit 4 (PostgreSQL not reachable within
  `REVENUEOS_DB_STARTUP_WAIT_S`);
* `server_start_failed`, exit 5 (uvicorn could not bind after the checks passed). uvicorn's own
  code for that case, 3, is remapped so it cannot be confused with a guard refusal.

## 6. Environment variables

| Variable | Default | Notes |
|---|---|---|
| `REVENUEOS_ENV` | unset ⇒ `production` | `local` \| `test` \| `staging` \| `pilot` \| `production`. Any other value is refused. |
| `REVENUEOS_APP_DATABASE_URL` | required | `postgresql://example-app-user:example-password@127.0.0.1:55432/example_db`. The **only** DSN the API connects with. |
| `REVENUEOS_MIGRATION_DATABASE_URL` | unset | Never connected. If set, only its user is compared (check 5). |
| `REVENUEOS_INSPECTOR_DATABASE_URL` | unset | Never connected. Presence outside local/test → refusal. Its user is compared (check 5). |
| `REVENUEOS_MIGRATION_DB_ROLE` | unset | Name of the migration role (not a secret). Compared in check 5. |
| `REVENUEOS_API_HOST` / `REVENUEOS_API_PORT` | `127.0.0.1` / `8000` | H-SEC-1. |
| `REVENUEOS_DB_POOL_SIZE` | `5` (1..100) | `max_overflow=0`. H-SEC-5 (the A-07 gate sets 1). |
| `REVENUEOS_DB_LOCK_TIMEOUT_MS` | `5000` | H-SEC-6, D-09. |
| `REVENUEOS_DB_STARTUP_WAIT_S` | `30` | Wait for PostgreSQL at boot. |
| `REVENUEOS_TOKEN_PUBLIC_KEY_FILE` | committed synthetic public key | Verification key file (`REVENUEOS_API_KEY_FILE_VAR`). Outside local/test it must not be the synthetic key. |
| `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` | synthetic values in `dev/synthetic_key.py` | Pinned. |
| `REVENUEOS_TOKEN_SKEW_SECONDS` | `30` (max 60) | D-11. |
| `REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS` | `900` (max 900) | D-11. |
| `REVENUEOS_LOG_LEVEL` | `INFO` | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR`. |
| `REVENUEOS_FAULT_INJECT` | unset | Test profile only: `after_goal_insert` \| `rate_limited` \| `spend_cap_reached`. |

## 7. Hooks for QA and Security (S01_SECURITY_TEST_LIST §3.5)

| Hook | Provided as |
|---|---|
| H-SEC-1 | `REVENUEOS_API_RUN_CMD` = the `revenueos-api` console script (e.g. `/abs/path/.venv/bin/revenueos-api`). It honours `REVENUEOS_API_PORT` and refuses before binding with exactly one `profile_safety_refused:<check>` stderr line (exit 3). |
| H-SEC-2 | Platform: `revenueos-migrate upgrade head`, `revenueos-seed --env-file …` (not in `apps/api`). |
| H-SEC-3 | `application_name=revenueos-api` on every connection (`create_app_engine`). |
| H-SEC-4 | Platform: `revenueos-seed set-tenant-status <id> <active\|suspended>`. The API reads the status on every request, with no cache. |
| H-SEC-5 | `REVENUEOS_DB_POOL_SIZE`. |
| H-SEC-6 | `REVENUEOS_DB_LOCK_TIMEOUT_MS`. |
| H-SEC-7 | `revenueos_api.tokens.verify_synthetic_token(token: str, *, now: int)`, `MAX_SKEW_SECONDS` (60), `MAX_LIFETIME_SECONDS` (900). |
| H-SEC-8 | `REVENUEOS_FAULT_MODULE = revenueos_api.fault_inject`. |
| H-SEC-9 | One JSON object per line on stdout, each with `request_id`. A 401 carries `auth_reason`, a 403 carries `deny_reason`, a 503 carries `db_reason`. The `Idempotency-Key` appears only as a 16-hex sha256 prefix. Intent, bodies, tokens, `Authorization` values, DSNs and exception messages are never logged. |
| H-SEC-10 | Platform (`docker-compose.gate.yml`). |
| Test 429 | `REVENUEOS_FAULT_INJECT=rate_limited` or `spend_cap_reached` (test profile) forces step 5 on every request that reaches it. Pending Security Reviewer approval (BE-Q1). |

## 8. Run commands

```bash
# One-time: workspace environment (root uv.lock; apps/api is a workspace member)
make bootstrap                       # or: uv sync --locked --all-packages --extra dev

# Unit tests (in-process; NOT e2e evidence)
apps/api/.venv/bin/pytest -q apps/api/tests      # or: make test

# Dev database: migrate + seed (Platform commands), then the API as the app role only
make up && make migrate && make seed
make api                             # == infra/local/run-with-env.sh --db dev --dsns app .venv/bin/revenueos-api

# Gate database (ephemeral, tmpfs) and the A-07 rows with the API (pool size 1)
make gate-a07

# Synthetic tokens for QA (local/test only; TEST-ONLY key)
REVENUEOS_ENV=test .venv/bin/revenueos-dev-token env --seed-env-file infra/local/.state/gate-seed.env
REVENUEOS_ENV=test .venv/bin/revenueos-dev-token mint --tenant A --roles business_owner --ttl 600
```

A second, faulty instance for FI-001/002 and S01-SEC-61/71 runs on its own port, on the same DB:
`REVENUEOS_FAULT_INJECT=after_goal_insert` in the test profile. Do not run it while S01-SEC-08
(pool interleaving) runs: that row counts every backend named `revenueos-api`.

## 9. Open questions (record, do not invent)

| ID | Question | Restrictive default applied | Decider |
|---|---|---|---|
| ADR-Q7 (security list) | 405 has no `ErrorV1.code` in D-03. | 405 + `Allow` + ErrorV1 `not_found`, with no leak. | OWN / SEC |
| BE-Q1 | Test-only forcing of step 5 (`rate_limited` / `spend_cap_reached` fault points) so that HTTP_ERRORS §2.5 rows 4a/4b/5a/5b are exercised instead of BLOCKED. | Available only with `REVENUEOS_ENV=test`. It is refused in every other profile by check 3, and the module is not imported. | SEC |
| BE-Q2 | §2.5 row 1b variant (`Content-Length: 10` with a longer body) cannot reach the app as 413: HTTP/1.1 framing ends the request after 10 bytes. | The app counts the bytes it is given. Edge-proxy enforcement (Q-10, `REVENUEOS_EDGE_URL`) owns that variant. | SRE / QA |
| BE-Q3 | A CI profile name (`ci`) is not in the known profile set. | Refused as `unknown_profile`; CI uses `test`. | OWN |
| BE-Q4 | S01-SEC-38 and some §2.5 expectations in the security list still describe the retired D-04 order (e.g. no token + oversized body → 401). | Q-9 is implemented: 413 first, and a 409 is answered before validation. | QA / SEC |
