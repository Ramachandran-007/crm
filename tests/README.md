# Revenue OS: S01 acceptance and security tests

Owner: QA workstream. The full plan, traceability and pass/fail rules are in
[`docs/evidence/S01_TEST_PLAN.md`](../docs/evidence/S01_TEST_PLAN.md).

**Status:** the contract and CI tests run against `packages/contracts` v0.3.1 and the
repository. The HTTP, DB and boot tests run against the local S01 API and `revenueos_test`
(see the plan, section 9, for the actual runs). In a developer run, a test whose variables
are unset skips with `S01 implementation not available: unset ...`. In a gate run
(`REVENUEOS_REQUIRE_IMPLEMENTATION=1`) the same test **fails** (SR-06, below).

## Layout

| Path | Kind | Needs |
|---|---|---|
| `contract/` | Unit/contract tests of `revenueos_contracts` (CT-001..CT-036): JCS, number rule, ErrorV1 (13 codes incl. `method_not_allowed` and its `Allow` header), Q-9 `ERROR_CHECK_ORDER` (route 404 and method 405 first), `paused_budget` / `resume_target` / `auto_cancel_due`, spend caps and IST windows, `retry_after_seconds` | the contracts package installed |
| `acceptance/` | Black-box HTTP (httpx / raw socket) plus read-only PostgreSQL inspection (ACC-xxx). `test_error_precedence.py` = Q-9 §2.5 adjacent pairs (rows 4a/4b/5a/5b on forced instances), N1–N5 and the routing rows R-a…R-d; `test_number_rule.py` = number rule end to end and the all-field-errors rule | running API, DB, synthetic signing key, seeded tenants |
| `failure_injection/` | Forced rollback (FI-001..003: exactly 503 `dependency_unavailable` + `Retry-After`, nothing committed, key not reserved), restart persistence (FI-010), DB outage (SEC-61(b), outage part of SEC-71) | the above plus `REVENUEOS_FAULTY_API_URL` / `REVENUEOS_RESTART_CMD` / `REVENUEOS_PG_STOP_CMD` + `REVENUEOS_PG_START_CMD`. Run as a **separate invocation** (never alongside SEC-08) |
| `security/` | S01 security rows (D-07), from `docs/security/S01_SECURITY_TEST_LIST.md`. See the table below | per file |
| `ci/` | Static CI checks with negative self-tests: `check_migrations.py` (SEC-21), `check_tenant_context.py` (SEC-22), `check_dsn_hygiene.py` (SEC-23, docs included; SEC-86(d) DSN-name scan), `check_no_outbound.py` (SEC-59), `check_probe_roles.py` (SEC-83), gitleaks baseline lint (SEC-85), SR-06 self-tests (BLOCKED fails in gate mode) | repository only |
| `fixtures/create_inspector_role.sh` | Provisions the D-06 inspector over the container's Unix socket, outside pytest. Idempotent; re-run after every migration | Docker compose stack, `REVENUEOS_INSPECTOR_PASSWORD` |
| `fixtures/create_probe_roles.sh` | PROBE-01: provisions `probe_mid` (NOLOGIN, member of the inspector) and `probe_member` (LOGIN, member of `probe_mid`, CONNECT on the test DB only) for the ADR-Q6 transitive-membership boot case (20(e)). Modes: `create` (default), `--drop` (drops and verifies `probe_roles_remaining=0`), `--run -- CMD` (create, run CMD, **always** drop and verify; exit = CMD's status, or 1 if teardown fails). Refuses before calling Docker unless `REVENUEOS_ENV` is local/test, the socket path is absolute and the target DB ends in `_test` | as above |
| `revenueos_forced.py` | Forced instances: `api_instance(db, fault)` / `forced_instance(point, db)` start a module-scoped API (test profile, pool size 1) with a forced fault point and, on teardown, wait until the `revenueos-api` backend count is back to the baseline. Used by Q-9 rows 4a/4b/5a/5b and SEC-88 | `REVENUEOS_API_RUN_CMD`, app DSN, signing key |
| `revenueos_testlib.py` | Shared helpers. **`SCHEMA` is the one place to fix table/column names.** DSN variable names and the skip/gate policy (`require_env`, `report_blocked`) | |
| `revenueos_e2e.py` | Token minting for the named principals (P_A1, P_A2, P_A0, P_B1, P_S1, P_R1, unknown tenant), the seed hook, raw-socket HTTP for framing tests, `assert_one_error` | |
| `conftest.py` | Env loading, retired-name refusal, superuser guard, markers (`S01_SEC_01`…`S01_SEC_88`), skip/gate policy (SR-06), fixtures | |

### security/

| File | Rows |
|---|---|
| `test_rls.py` | A-07 GATE, SEC-01..08 |
| `test_db_roles.py` | A-06, SEC-10..13 |
| `test_superuser_guard.py` | SEC-18 (exit 3), retired DSN names (exit 4) |
| `test_profile_safety.py` | SEC-14..17/19/20 boot matrix (P01..P21) and ADR-Q6 (app boots; BYPASSRLS, migration role, superuser name, transitive member 20(e) refuse; 20(f) BLOCKED SRQ-3, no test), SEC-69, SR-08 `token_config`, SEC-86(c) |
| `test_inspector_role.py` | SEC-14 (inspector attributes and scope), SEC-15 (write attempts refused) |
| `test_probe_roles.py` | SEC-82 (PROBE-01 probe roles: names, attributes, scope, refusals, teardown) |
| `test_authn.py` | SEC-24..32, 34, 35 |
| `unit/test_token_clock.py` | SEC-33 clock and lifetime boundaries, against a QA-side reference verifier (no implementation import) |
| `test_tenant_status.py` | SEC-36, 37, 77 (formerly tagged 38; re-based on Q-9) |
| `test_tenant.py` | A-01, SEC-39..42 |
| `test_idempotency.py` | SEC-43..51 |
| `test_input_limits.py` | SEC-52..55, 79 |
| `test_validation_rules.py` | SEC-56, 57, 63 |
| `test_outbound_disabled.py` | SEC-58 (own API process, proxy sink, socket sampler) |
| `test_errors.py`, `test_injection.py` | SEC-60, 61(d); SEC-62 |
| `test_routing.py`, `test_health.py` | SEC-64, 78 (405 + `Allow`); SEC-66 |
| `test_authz.py` | SEC-65 |
| `test_fault_hook.py` | SEC-70 |
| `test_logging.py` | SEC-71, 72 (own instances) |
| `test_forced_429.py` | SEC-88 (forced 429 labelling, replay and GET during a forced 429, points not request-triggerable) |
| `_tokens.py`, `_rows.py`, `_db.py`, `_assertions.py`, `_proc.py` | helpers: tokens (REV-13 tamper fix), per-table row factories, catalog probes, ERR/NOLEAK/SAME_BODY, API subprocess and socket inspection |

## Environment variables

DSN variables are **role-named only** (S01-ratified §8). The retired `TEST_`-prefixed DSN
variables have no alias: if one is set, the run stops with a usage error (exit 4).

| Variable | Used by | Meaning |
|---|---|---|
| `REVENUEOS_API_URL` | HTTP tests | Base URL of the S01 API, e.g. `http://127.0.0.1:8000` |
| `REVENUEOS_INSPECTOR_DATABASE_URL` | DB inspection | D-06 inspector `revenueos_qa_inspector` on `revenueos_test` (BYPASSRLS, read-only, never superuser) |
| `REVENUEOS_APP_DATABASE_URL` | DB-level security rows, boot tests | `revenueos_app` on `revenueos_test` |
| `REVENUEOS_MIGRATION_DATABASE_URL` | boot tests only | Passed to the API under test to check it refuses the migration role (ADR-Q6). The suite never opens it itself |
| `REVENUEOS_TOKEN_TENANT_A` / `_B` / `_A_NO_CREATE` | older ACC tests | Pre-minted synthetic bearer tokens |
| `REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE` | Q-9, number rule, authn, tenant | Synthetic Ed25519 private key (dev only) for minting tokens at runtime |
| `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` | as above | Must equal the API's settings |
| `REVENUEOS_TOKEN_SKEW_SECONDS` | SEC-31 | The API's clock skew (≤ 60) |
| `REVENUEOS_TENANT_A_ID` / `_B_ID` | most API/DB rows | Seeded tenants T_A / T_B |
| `REVENUEOS_TENANT_S_ID` / `_R_ID` | SEC-36..38, Q-9 row 3, N1 | Seeded suspended tenant S, and tenant R used for suspend/replay |
| `REVENUEOS_SEED_CMD` | N1, SEC-37 | Seed command; the tests append `set-tenant-status <id> <active\|suspended>` |
| `REVENUEOS_API_RUN_CMD` | boot and SEC-58 tests | Command that starts the API in the foreground (e.g. `revenueos-api`); split with `shlex`, no shell |
| `REVENUEOS_API_KEY_FILE_VAR` | boot tests | Name of the API's public-key variable (default `REVENUEOS_TOKEN_PUBLIC_KEY_FILE`) |
| `REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE` | boot tests | Public key; derived from the private key when unset |
| `REVENUEOS_API_BOOT_PASSTHROUGH` | boot tests | Comma-separated extra variables passed to the API under test |
| `REVENUEOS_API_KEY_FORMATS` | P10 | Key encodings the API is meant to accept (default: the PEM variants) |
| `REVENUEOS_FAULT_MODULE` | SEC-69 | Module name of the fault hook that must not be imported outside the test profile |
| `REVENUEOS_EDGE_URL` | N5, SEC-53 | Edge proxy URL, for checking that framing is counted at the edge (Q-10) |
| `REVENUEOS_API_PID` | SEC-53 | API pid for the RSS check (`require_env`: skip in dev, fail in gate) |
| `REVENUEOS_API_LOG_FILE` | SEC-35, SEC-61(b), FI outage | API JSON log, for the server-side reason check (`require_env`) |
| `REVENUEOS_DB_POOL_SIZE` | SEC-08 | Must be `1` for the API under test (H-SEC-5) |
| `REVENUEOS_FAULTY_API_URL`, `REVENUEOS_FAULT_INJECT_POINT` | FI-001/002 | Second API instance with the fault hook armed |
| `REVENUEOS_RESTART_CMD`, `REVENUEOS_RESTART_TIMEOUT_S` | FI-010 | Restart command (`shlex`, no shell) and readiness wait (default 180) |
| `REVENUEOS_PG_STOP_CMD`, `REVENUEOS_PG_START_CMD` | `test_db_outage.py` | Stop/start the **test** PostgreSQL (`shlex`, no shell). Destructive for anything sharing the server: operator only |
| `REVENUEOS_CONCURRENCY_N` | ACC-020/021 | Parallel requests (default 16) |
| `REVENUEOS_REQUIRE_IMPLEMENTATION` | gate runs | `1`: a missing variable (session level) is a usage error (exit 4); every skip, `requires_env` miss and BLOCKED row is a **failure** (SR-06) |
| `REVENUEOS_FORBIDDEN_DB_USERS` | optional | DB users that end the run with exit 3 (default `revenueos_local_superuser,postgres`) |
| `REVENUEOS_OBSERVED_APP_ROLE` | SEC-10 | App role observed; defaults to `revenueos_app` |

Skip/gate policy (SR-06):

- **Developer run:** a test whose variables are unset is **skipped** with the reason
  `S01 implementation not available: unset ...`; a BLOCKED row (`blocked` marker or
  `report_blocked(reason)`) skips with `BLOCKED: <reason>`.
- **Gate run** (`REVENUEOS_REQUIRE_IMPLEMENTATION=1`): every one of those is a **failure**,
  reported in the call phase, and fixtures of a blocked or `requires_env` test are not set
  up. A run-time `pytest.skip()`, a fixture skip, and a test that passes but prints
  `BLOCKED` are failures too. A gate run can therefore never go green by skipping.
- The only BLOCKED row in S01 today is Q-9 N5 (row 80): `BLOCKED: no edge in S01 (SRQ-1
  pending owner ruling)`. ADR-Q6 20(f) is BLOCKED (SRQ-3) and has **no** test.
- Q-9 rows 4a/4b/5a/5b and SEC-88 run on **forced** instances. A forced 429 is labelled
  "forced by test hook (BE-Q1); not evidence of a rate limiter or of spend-cap enforcement (S04)".
- `xfail` is rejected at collection, and a run-time xfail is a failure (SR-07).

## Commands

Run these from the repository root:

```bash
uv venv tests/.venv
VIRTUAL_ENV=tests/.venv uv pip install -r tests/requirements-test.txt
VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts      # enables contract/ tests

# Developer run: tests skip when there is no implementation
tests/.venv/bin/pytest tests -q -rs

# A-07 gate (after migrate + tests/fixtures/create_inspector_role.sh; see the plan, section 7.1a)
tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA

# Gate run (see the plan, section 7). Probe roles exist only for the run (PROBE-01).
tests/fixtures/create_probe_roles.sh --run -- \
  env REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests --ignore=tests/failure_injection -v -rA \
  --junitxml=tests/artifacts/s01-junit.xml

# Failure injection: separate invocation, with the faulty instance up on another port
REVENUEOS_REQUIRE_IMPLEMENTATION=1 REVENUEOS_FAULTY_API_URL=http://127.0.0.1:8001 \
  tests/.venv/bin/pytest tests/failure_injection -v -rA
```

Run the suite **serially**, against a database that nothing else is writing to.
The "no DB write" assertions compare whole-table row counts. Do not use `pytest-xdist`.

## Safety

- All data is synthetic. Markers look like `qa-s01-<uuid>` / `sec-s01-<uuid>`. Seeds may only use RFC 2606/6761 email domains (ACC-070).
- The acceptance tests never write to the database. Every inspection query runs in a `READ ONLY` transaction as the inspector.
- Exception (A-06/A-07 DB-level rows only): the security rows connect as `revenueos_app` and *attempt* writes that must be denied; every such attempt runs in a transaction that is rolled back whatever the outcome, and NOWRITE is checked through the inspector.
- The tests never connect as the local superuser or the owner. A superuser DSN in any DSN variable, or a connection whose role is not what it must be, ends the run with exit code 3. Superuser-looking strings in test code are assembled at runtime.
- The boot tests pass DSNs to the API under test; the superuser case points at a local counting listener and asserts zero connections.
- The tests make no outbound network calls except to the configured local API and local sinks they open themselves.
- `REVENUEOS_RESTART_CMD`, `REVENUEOS_PG_STOP_CMD`, `REVENUEOS_PG_START_CMD`, `REVENUEOS_API_RUN_CMD` and `REVENUEOS_SEED_CMD` execute local commands. Only the operator running the gate should set them.
- Probe roles (PROBE-01) use the `probe_` prefix, exist only on `revenueos_test` and only for the duration of a `--run`; `probe_member` reuses the inspector's local placeholder password (never a real secret).
