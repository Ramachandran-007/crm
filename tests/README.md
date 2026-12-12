# Revenue OS: S01 acceptance tests

Owner: QA workstream (S00). The full plan, traceability and pass/fail rules are in
[`docs/evidence/S01_TEST_PLAN.md`](../docs/evidence/S01_TEST_PLAN.md).

**Status:** these tests were written before the S01 implementation existed. They have
not run against an implementation. The only runs so far were: (a) skips with no
implementation present, (b) the contract tests against the in-progress
`packages/contracts`, (c) a throwaway self-check stub kept outside the repo, used
only to debug the test code.

## Layout

| Path | Kind | Needs |
|---|---|---|
| `contract/` | Unit/contract tests of `revenueos_contracts` (CT-xxx) | the contracts package installed |
| `acceptance/` | Black-box HTTP (httpx) plus read-only PostgreSQL inspection (psycopg) (ACC-xxx) | running API, DB, two synthetic tokens |
| `failure_injection/` | Forced-rollback (FI-001..003) and restart persistence (FI-010) | the above plus `REVENUEOS_FAULTY_API_URL` / `REVENUEOS_RESTART_CMD` |
| `security/` | S01 security rows (D-07), from `docs/security/S01_SECURITY_TEST_LIST.md`. `test_rls.py` = A-07 GATE (S01-SEC-01…08); `test_superuser_guard.py` = S01-SEC-18; `_tokens.py` = synthetic token helper with the REV-13 tamper fix; `_rows.py` = **the one place to adjust per-table row factories**; `_db.py` = catalog discovery and probes | migrated `revenueos_test`, inspector + app DSNs, seeded tenants (API for S01-SEC-08) |
| `ci/` | Static CI checks with negative self-tests: `check_migrations.py` (S01-SEC-21), `check_dsn_hygiene.py` (S01-SEC-23) | repository only |
| `fixtures/create_inspector_role.sh` | Provisions the D-06 inspector over the container's Unix socket, outside pytest. Idempotent; re-run after every migration | Docker compose stack, `REVENUEOS_INSPECTOR_PASSWORD` |
| `revenueos_testlib.py` | Shared helpers. **`SCHEMA` is the one place to fix table/column names.** | |
| `conftest.py` | Env loading, skip/gate policy, fixtures | |

## Environment variables

| Variable | Required | Meaning |
|---|---|---|
| `REVENUEOS_API_URL` | yes | Base URL of the S01 API, e.g. `http://127.0.0.1:8000` |
| `REVENUEOS_INSPECTOR_DATABASE_URL` | yes | D-06 inspector `revenueos_qa_inspector` on `revenueos_test` (BYPASSRLS, read-only, never superuser). Renamed from `REVENUEOS_DATABASE_URL` (REV-04 collision with the app DSN). |
| `REVENUEOS_TOKEN_TENANT_A` / `_B` | yes | Signed synthetic bearer tokens for two principals in two different tenants |
| `REVENUEOS_TOKEN_TENANT_A_NO_CREATE` | optional | Tenant-A principal without `goal.create` (ACC-037, 403) |
| `REVENUEOS_FAULTY_API_URL` | optional | Second API instance started with `REVENUEOS_FAULT_INJECT=after_goal_insert` in test mode, same DB (FI-001/002) |
| `REVENUEOS_FAULT_INJECT_POINT` | optional | Label of the fault point that instance uses (reporting only) |
| `REVENUEOS_RESTART_CMD` | optional | Command that restarts API and PostgreSQL. Split with `shlex`; runs without a shell (FI-010) |
| `REVENUEOS_RESTART_TIMEOUT_S` | optional | Readiness wait after restart (default 180) |
| `REVENUEOS_CONCURRENCY_N` | optional | Parallel requests in ACC-020/021 (default 16) |
| `REVENUEOS_REQUIRE_IMPLEMENTATION` | gate runs | `1` turns every "implementation not available" skip into a hard error |
| `REVENUEOS_APP_DATABASE_URL` or `REVENUEOS_TEST_DATABASE_URL` | DB-level security rows | `revenueos_app` on `revenueos_test`; equal if both set |
| `REVENUEOS_TENANT_A_ID` / `_B_ID` | A-07 rows | Seeded synthetic tenants T_A / T_B (written by the seed command). Unset → A-07 rows ERROR (non-vacuity) |
| `REVENUEOS_DB_POOL_SIZE` | S01-SEC-08 | Must be `1` for the API under test (H-SEC-5) |
| `REVENUEOS_FORBIDDEN_DB_USERS` | optional | DB users that end the run with exit 3 (default `revenueos_local_superuser,postgres`) |
| `REVENUEOS_OBSERVED_APP_ROLE` | optional | App role observed by S01-SEC-10; defaults to `revenueos_app` |

If any of the four required variables is unset, every implementation test is
**skipped** with the reason `S01 implementation not available: unset ...`. `xfail`
is rejected at collection, so a test can never pass by being expected to fail.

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

# Gate run, once S01 is up (see the plan, section 7)
REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests -v -rA \
  --junitxml=tests/artifacts/s01-junit.xml
```

Run the suite **serially**, against a database that nothing else is writing to.
The "no DB write" assertions compare whole-table row counts. Do not use `pytest-xdist`.

## Safety

- All data is synthetic. Markers look like `qa-s01-<uuid>`. Seeds may only use RFC 2606/6761 email domains (ACC-070).
- The acceptance tests never write to the database. Every inspection query runs in a `READ ONLY` transaction as the inspector.
- Exception (A-06/A-07 DB-level rows only): the security rows connect as `revenueos_app` and *attempt* writes that must be denied; every such attempt runs in a transaction that is rolled back whatever the outcome, and NOWRITE is checked through the inspector.
- The tests never connect as the local superuser or the owner. A superuser DSN in the environment, or a connection whose role is not what it must be, ends the run with exit code 3.
- The tests make no outbound network calls except to the configured local API.
- `REVENUEOS_RESTART_CMD` executes a local command. Only the operator running the gate should set it.
