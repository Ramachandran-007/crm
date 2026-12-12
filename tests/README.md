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
| `revenueos_testlib.py` | Shared helpers. **`SCHEMA` is the one place to fix table/column names.** | |
| `conftest.py` | Env loading, skip/gate policy, fixtures | |

## Environment variables

| Variable | Required | Meaning |
|---|---|---|
| `REVENUEOS_API_URL` | yes | Base URL of the S01 API, e.g. `http://127.0.0.1:8000` |
| `REVENUEOS_DATABASE_URL` | yes | libpq DSN of a role that can **read every tenant's rows** (the local migration owner). Used read-only. |
| `REVENUEOS_TOKEN_TENANT_A` / `_B` | yes | Signed synthetic bearer tokens for two principals in two different tenants |
| `REVENUEOS_TOKEN_TENANT_A_NO_CREATE` | optional | Tenant-A principal without `goal.create` (ACC-037, 403) |
| `REVENUEOS_FAULTY_API_URL` | optional | Second API instance started with `REVENUEOS_FAULT_INJECT=after_goal_insert` in test mode, same DB (FI-001/002) |
| `REVENUEOS_FAULT_INJECT_POINT` | optional | Label of the fault point that instance uses (reporting only) |
| `REVENUEOS_RESTART_CMD` | optional | Command that restarts API and PostgreSQL. Split with `shlex`; runs without a shell (FI-010) |
| `REVENUEOS_RESTART_TIMEOUT_S` | optional | Readiness wait after restart (default 180) |
| `REVENUEOS_CONCURRENCY_N` | optional | Parallel requests in ACC-020/021 (default 16) |
| `REVENUEOS_REQUIRE_IMPLEMENTATION` | gate runs | `1` turns every "implementation not available" skip into a hard error |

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

# Gate run, once S01 is up (see the plan, section 7)
REVENUEOS_REQUIRE_IMPLEMENTATION=1 tests/.venv/bin/pytest tests -v -rA \
  --junitxml=tests/artifacts/s01-junit.xml
```

Run the suite **serially**, against a database that nothing else is writing to.
The "no DB write" assertions compare whole-table row counts. Do not use `pytest-xdist`.

## Safety

- All data is synthetic. Markers look like `qa-s01-<uuid>`. Seeds may only use RFC 2606/6761 email domains (ACC-070).
- The tests never write to the database. Every inspection query runs in a `READ ONLY` transaction.
- The tests make no outbound network calls except to the configured local API.
- `REVENUEOS_RESTART_CMD` executes a local command. Only the operator running the gate should set it.
