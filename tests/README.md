# Revenue OS: S01 to S03 acceptance and security tests

Owner: QA workstream. The full plan, traceability and pass/fail rules are in
[`docs/evidence/S01_TEST_PLAN.md`](../docs/evidence/S01_TEST_PLAN.md).

**Status:** the contract and CI tests run against `packages/contracts` v0.3.2 (with the pinned
`tzdata==2026.6`) and the repository. The HTTP, DB and boot tests run against the local S01 API and `revenueos_test`
(see the plan, section 9, for the actual runs). In a developer run, a test whose variables
are unset skips with `S01 implementation not available: unset ...`. In a gate run
(`REVENUEOS_REQUIRE_IMPLEMENTATION=1`) the same test **fails** (SR-06, below).

## Layout

| Path | Kind | Needs |
|---|---|---|
| `contract/` | Unit/contract tests of `revenueos_contracts` (CT-001..CT-038; v0.3.2: `db_now`, `PausedBudgetExitDecision`, never-stuck invariant, New York DST regression, `load_spend_window_zone` from the pinned `tzdata`): JCS, number rule, ErrorV1 (13 codes incl. `method_not_allowed` and its `Allow` header), Q-71 (Q-9) `ERROR_CHECK_ORDER` (route 404 and method 405 first), `paused_budget` / `resume_target` / `auto_cancel_due`, spend caps and IST windows, `retry_after_seconds` | the contracts package installed |
| `acceptance/` | Black-box HTTP (httpx / raw socket) plus read-only PostgreSQL inspection (ACC-xxx). `test_error_precedence.py` = Q-71 (Q-9) §2.5 adjacent pairs (rows 4a/4b/5a/5b on forced instances), N1–N5 and the routing rows R-a…R-d; `test_number_rule.py` = number rule end to end and the all-field-errors rule | running API, DB, synthetic signing key, seeded tenants |
| `failure_injection/` | Forced rollback (FI-001..003: exactly 503 `dependency_unavailable` + `Retry-After`, nothing committed, key not reserved), restart persistence (FI-010), DB outage (SEC-61(b), outage part of SEC-71) | the above plus `REVENUEOS_FAULTY_API_URL` / `REVENUEOS_RESTART_CMD` / `REVENUEOS_PG_STOP_CMD` + `REVENUEOS_PG_START_CMD`. Run as a **separate invocation** on the throwaway stack (`fixtures/fi_stack.sh run -- ...`), never alongside SEC-08 and never on the shared local/gate stacks (S01-ratified §8.5) |
| `throwaway/` | Q-100 (SRQ-3): `revenueos_app` that reaches a SUPERUSER through a 3-hop membership chain is refused (`db_role`, exit 3), and boots once the first link is revoked. The same pair (refused with the fault, boots without it) for BYPASSRLS, a transitive BYPASSRLS membership, membership of the migration role, table ownership, CREATEROLE, CREATEDB and REPLICATION. Runs on the scratch cluster (`fixtures/s02_scratch.sh`), because the API starts only as `revenueos_app` (S02-SEC-19); the probe logins are refused by name | **only** the throwaway stack (`fixtures/fi_stack.sh`); guarded on `REVENUEOS_FI_PROJECT` and its port, BLOCKED anywhere else. The main gate run passes `--ignore=tests/throwaway` |
| `security/` | S01 security rows (D-07), from `docs/security/S01_SECURITY_TEST_LIST.md`. See the table below | per file |
| `ci/` | Static CI checks with negative self-tests: `check_migrations.py` (SEC-21), `check_tenant_context.py` (SEC-22), `check_dsn_hygiene.py` (SEC-23, docs included; SEC-86(d) DSN-name scan), `check_no_outbound.py` (SEC-59), `check_probe_roles.py` (SEC-83), gitleaks baseline lint (SEC-85), SR-06/SR-15 self-tests (BLOCKED and collection-time skips fail in gate mode; printed BLOCKED never passes, even under `-s`), `test_gate_exclusions.py` (Q-98 (SRQ-1) exclusion file: fail-closed validation), `test_fi_stack_refusals.py` (the throwaway stack refuses the shared projects/ports, and every CI run except a GitHub-hosted one with the opt-in and the default project, before calling Docker), `test_p18_ci_profile.py` (SEC-68 P18 CI part: no `ci` profile anywhere; suites run with `--profile test`; `gate-a07.sh` and `gate-s01.sh` run everything through one `--profile test` wrapper; every workflow job that calls pytest directly sets `REVENUEOS_ENV: test`), `check_gate_report.py` + `test_gate_report.py` (result check of `make gate-s01` / `make gate-fi`, below) | repository only |
| `gate_exclusions.toml` | Q-98 (SRQ-1) named exclusion (S01-ratified §8.5; extended to S02 by D-52, to S03 by D-58 and to S04 by D-67): the three exact node ids of S01-SEC-80 / Q-71 (Q-9) N5, each with ruling, compensating control (S01-SEC-79) and expiry. Read only in gate mode, by `revenueos_gate.py` | |
| `perf/baseline.py` | Performance baseline of one or more checkouts on throwaway stacks (S02-T10). Not a test and not part of any gate: it measures and judges nothing | Docker, a worktree with its own `.venv` for each version |
| `revenueos_gate.py` | Loader/validator for `gate_exclusions.toml` (fail closed, see "Gate exclusions" below) | |
| `fixtures/fi_stack.sh` | Throwaway failure-injection stack: own compose project (`revenueos-fi`), own port (25441) and named volume, from the unchanged `infra/local` base file + `fixtures/fi/docker-compose.fi.yml`. `up` (PostgreSQL, migrate, seed, inspector, Q-100 (SRQ-3) probe chain, API on 28101 and faulty API on 28102), `run -- CMD` (gate env + `REVENUEOS_PG_STOP_CMD` / `_START_CMD` / `REVENUEOS_RESTART_CMD` for this project only), `pg-stop`, `pg-start`, `restart`, `status`, `down` (drops the probe roles, never `down -v`, removes only `<project>_pgdata`). Refuses `revenueos-local` / `revenueos-gate`, the dev/gate ports and a non-local/test profile, before calling Docker. **CI:** refused (`CI` or `GITHUB_ACTIONS` set) unless `GITHUB_ACTIONS=true`, `RUNNER_ENVIRONMENT=github-hosted` (ephemeral VM), `REVENUEOS_FI_ALLOW_CI=1` and the project is exactly `revenueos-fi` (S01-ratified §8.6 hosted CI run; the `gate-fi` job). A self-hosted runner is always refused | Docker, root `.venv` |
| `fixtures/qa_gate_env.sh` | Gate wrapper: sources a seed env file, mints the synthetic tokens into the environment only, exports the hook variables (`REVENUEOS_API_URL`, log file, pid, run/seed commands, fault module, pool size 1) and `REVENUEOS_REQUIRE_IMPLEMENTATION=1`, then execs the command. Refuses non-loopback URLs and non-local/test profiles | root `.venv` |
| `fixtures/create_inspector_role.sh` | Provisions the D-06 inspector over the container's Unix socket, outside pytest. Idempotent; re-run after every migration | Docker compose stack, `REVENUEOS_INSPECTOR_PASSWORD` |
| `fixtures/create_probe_roles.sh` | Q-84 (PROBE-01): provisions `probe_mid` (NOLOGIN, member of the inspector) and `probe_member` (LOGIN, member of `probe_mid`, CONNECT on the test DB only) for the Q-65 (ADR-Q6) transitive-membership boot case (20(e)). Modes: `create` (default), `--drop` (drops and verifies `probe_roles_remaining=0`), `--run -- CMD` (create, run CMD, **always** drop and verify; exit = CMD's status, or 1 if teardown fails). With `REVENUEOS_OPERATOR_WINDOWS_FILE` set, each create/drop appends an SR-12 operator window (`probe-create` / `probe-drop`, container clock) for the superuser-use audit (used by `make gate-s01`; not passed on to CMD). Refuses before calling Docker unless `REVENUEOS_ENV` is local/test, the socket path is absolute and the target DB ends in `_test` | as above |
| `revenueos_forced.py` | Forced instances: `api_instance(db, fault)` / `forced_instance(point, db)` start a module-scoped API (test profile, pool size 1) with a forced fault point and, on teardown, wait until the `revenueos-api` backend count is back to the baseline. Used by Q-71 (Q-9) rows 4a/4b/5a/5b and SEC-88 | `REVENUEOS_API_RUN_CMD`, app DSN, signing key |
| `revenueos_testlib.py` | Shared helpers. **`SCHEMA` is the one place to fix table/column names.** DSN variable names and the skip/gate policy (`require_env`, and `report_blocked`: the ONE structured BLOCKED signal, SR-15) | |
| `revenueos_e2e.py` | Token minting for the named principals (P_A1, P_A2, P_A0, P_B1, P_S1, P_R1, unknown tenant), the seed hook, raw-socket HTTP for framing tests, `assert_one_error` | |
| `conftest.py` | Env loading, retired-name refusal, superuser guard, markers (`S01_SEC_01`…`S01_SEC_88`), skip/gate policy (SR-06), fixtures | |

### security/

| File | Rows |
|---|---|
| `test_rls.py` | A-07 GATE, SEC-01..08 |
| `test_db_roles.py` | A-06, SEC-10..13 |
| `test_superuser_guard.py` | SEC-18 (exit 3), retired DSN names (exit 4) |
| `test_profile_safety.py` | SEC-14..17/19/20 boot matrix (P01..P21) and Q-65 (ADR-Q6) (app boots; BYPASSRLS, migration role, superuser name, transitive member 20(e) refuse; 20(f) = Q-100 (SRQ-3) in `throwaway/`), SEC-69, SR-08 `token_config` incl. SEC-81 cross-field, key-fingerprint and NFKC compatibility-form cases, the `spend_window_tz` refusal rows and Asia/Kolkata boot, SEC-86(c) |
| `test_inspector_role.py` | SEC-14 (inspector attributes and scope), SEC-15 (write attempts refused) |
| `test_probe_roles.py` | SEC-82 (Q-84 (PROBE-01) probe roles: names, attributes, scope, refusals, teardown) |
| `test_authn.py` | SEC-24..32, 34, 35 |
| `unit/test_token_clock.py` | SEC-33 clock and lifetime boundaries, calling the real `revenueos_api.tokens.verify_synthetic_token` at the H-SEC-7 boundary (injected clock) |
| `test_tenant_status.py` | SEC-36, 37, 77 (formerly tagged 38; re-based on Q-71 (Q-9)) |
| `test_tenant.py` | A-01, SEC-39..42 |
| `test_idempotency.py` | SEC-43..51 |
| `test_input_limits.py` | SEC-52..55, 79 |
| `test_validation_rules.py` | SEC-56, 57, 63 |
| `test_outbound_disabled.py` | SEC-58 (own API process, proxy sink, socket sampler) |
| `test_errors.py`, `test_injection.py` | SEC-60, 61(d); SEC-62 |
| `test_internal_error.py` | Q-99 (SRQ-2): the `unhandled_exception` hook on a separate test-profile instance gives exactly 500 `internal_error`, ErrorV1, `details: null`, no traceback/SQL/path/canary in body or headers, and the log never carries the exception message |
| `test_routing.py`, `test_health.py` | SEC-64, 78 (405 + `Allow`); SEC-66 |
| `test_authz.py` | SEC-65 |
| `test_fault_hook.py` | SEC-70 |
| `test_logging.py` | SEC-71, 72 (own instances) |
| `test_forced_429.py` | SEC-88 (forced 429 labelled `forced_<code>` in the access log of the forced instance, matched by request id; none on the normal API; replay and GET during a forced 429, points not request-triggerable) |
| `_tokens.py`, `_rows.py`, `_db.py`, `_assertions.py`, `_proc.py` | helpers: tokens (REV-13 tamper fix), per-table row factories, catalog probes, ERR/NOLEAK/SAME_BODY, API subprocess and socket inspection |

### S02 rows (`docs/security/S02_SECURITY_TEST_LIST.md`, markers `S02_SEC_01`...`S02_SEC_62`)

| File | Rows |
|---|---|
| `security/test_s02_relay_role.py` | 01-07, 16 (delivery columns), 51 (300 s bound), as `revenueos_relay` itself |
| `security/test_s02_app_role.py` | 08-10, 16, 17, 18 (the S01 write shape is refused) |
| `security/test_s02_purge.py` | 11, as `revenueos_purge` itself |
| `security/test_s02_boot.py` | 19 and 20 (API part), 55 (route set) |
| `security/test_s02_authz.py` | 21, 22, 23 (agent plus human role, D-47), 25 |
| `security/unit/test_s02_units.py` | 24, unit half of 26 |
| `security/test_s02_idempotency.py` | 26-29 |
| `security/test_s02_transitions.py` | 30-34; states the API cannot reach use fixture goals |
| `security/test_s02_tenant.py` | 36-39 (38 without the relay process) |
| `security/test_s02_audit.py` | 41-44 (forced by test hook where a fault is needed) |
| `acceptance/test_s02_error_precedence.py` | 40 |
| `failure_injection/test_s02_scratch_cluster.py` | 12 (a)-(d), 14, 15, 51 (both checks), mutation half of 01, 04, 05, 06, 11; own empty cluster |
| `failure_injection/test_s02_relay_delivery.py` | 35, 38 and 39 with the relay running, 44 (relay log), 45-48, 50, 52, 54; real relay processes |
| `failure_injection/test_s02_relay_crash.py` | 49: K1-K12 (K8 kills PostgreSQL, K11 kills the API inside a command), four relays at once |
| `failure_injection/test_s02_processes.py` | 12 (e), 13, 19 and 20 (relay and purge), 53, 55 (sockets), S01-SEC-10 and -19 for both processes |
| `security/_s02.py`, `_s02_checks.py`, `_scratch.py`, `_fixture_goals.py` | helpers: the reviewed catalog (PINNED), principals, evidence; checks shared with the mutation run; fixture goals |
| `security/_relay.py`, `failure_injection/conftest.py` | helpers: one scratch database per test with the API, relay and purge processes on it. Every run checks the log keys (design 10.6) and that no output holds a secret |
| `security/_connected_role.py` | SR-101: calls the product's two role checks directly and returns the problem names |
| `fixtures/s02_scratch.sh` | the empty throwaway cluster (project `<REVENUEOS_FI_PROJECT>-s02`), created and removed by each module that uses it: the four `failure_injection/test_s02_*.py` and `throwaway/`. Its name is fixed, so these modules never run at the same time. `pg-kill` and `pg-start` serve K8. No parent project may have an `-s02` segment (SR-104). If `up` dies before it has written the first line of its env file, `down` refuses that state: then remove the directory `build/fi/<project>-s02` by hand |

### S03 rows (`docs/security/S03_SECURITY_TEST_LIST.md`, markers `S03_SEC_01`...`S03_SEC_68`)

They lie in `failure_injection/` and run in `gate-fi`, all but the schema in its part `s03`, because they need the scratch cluster: PostgreSQL and the pinned Temporal dev
server, both on loopback with their own port and volume. The SDK's time-skipping server is never used.

| File | Rows |
|---|---|
| `security/test_s03_schema.py` | 02, and the catalog part of 01 (main gate) |
| `failure_injection/test_s03_schema.py` | 01 (mutations), 03-07 |
| `failure_injection/test_s03_kill.py` | 09, 13, 25-28, 32, 35, 37, 40, 53, 54: W1-W6 and W8-W12, a kill at every point |
| `ci/test_s03_source_checks.py` | 18 (every code path that writes a status), 19, 21, 24, 48, 50, 56: self-tests of the source checks |
| `ci/test_check_migrations_reviewed.py` | 03 (the bytes of the migrations), 55 |
| `ci/test_s03_replay.py` | 24 (that no recorded history changes: `ci/test_s03_source_checks.py`) |
| `failure_injection/test_s03_activities.py` | 09 (mutation), 10-12, 14-18, 20: each activity asked one by one, as anybody who reaches Temporal could |
| `failure_injection/test_s03_relay.py` | 23, 30, 31, 32 (database lost during a delivery; the pause up to 60 s), 33, 34, 36 (late event), 65 |
| `failure_injection/test_s03_monitor.py` | 08, 36 (quarantined goal), 39, 41-43, 67 |
| `failure_injection/test_s03_processes.py` | 22, 29, 44-51 |
| `security/unit/test_s03_histscan.py` | 47, 48: the scan of the histories finds each thing that must not be in one |
| `security/_temporal.py` | helper: the Temporal server seen by the tests, and the scan of every history (names of fields, sizes, identities, markers) |
| `security/_s03.py` | helper `Stage`: one database, the real processes, their logs, and what a finished run may leave in the database |
| `security/_fake_temporal.py` | helper: an endpoint that answers each call as the test wants (a gRPC status, silence, a cut connection, a delay) |

**Tests before their product code** are files `pending_sNN_*.py`. pytest does not collect them, so they count for nothing.
`check_gate_report.py` prints them as NOT RUN, and refuses a gate run once `docs/evidence` has the gate record of their stage.
A file becomes `test_sNN_*.py` when all its tests pass; its count then goes into `FI_PARTS` in review.

A **fixture goal** (`_fixture_goals.py`, approved in `docs/evidence/S02_SECURITY_REVIEW.md` section 13) is written by the app
role in a state that no S02 product path writes. A test on it is "integration on a fixture goal", never evidence that the API
reaches that state.

## Environment variables

DSN variables are **role-named only** (S01-ratified §8). The retired `TEST_`-prefixed DSN
variables have no alias: if one is set, the run stops with a usage error (exit 4).

| Variable | Used by | Meaning |
|---|---|---|
| `REVENUEOS_API_URL` | HTTP tests | Base URL of the S01 API, e.g. `http://127.0.0.1:8000` |
| `REVENUEOS_INSPECTOR_DATABASE_URL` | DB inspection | D-06 inspector `revenueos_qa_inspector` on `revenueos_test` (BYPASSRLS, read-only, never superuser) |
| `REVENUEOS_APP_DATABASE_URL` | DB-level security rows, boot tests | `revenueos_app` on `revenueos_test` |
| `REVENUEOS_RELAY_DATABASE_URL`, `REVENUEOS_PURGE_DATABASE_URL` | S02 role and boot rows | `revenueos_relay` and `revenueos_purge` on `revenueos_test`. The purge role allows one connection at a time |
| `REVENUEOS_S02_SCRATCH_CMD` | `failure_injection/test_s02_*.py`, `throwaway/` | Set by `fixtures/fi_stack.sh run`: `fixtures/s02_scratch.sh`. Creates and removes its own cluster |
| `REVENUEOS_RELAY_RUN_CMD`, `REVENUEOS_PURGE_RUN_CMD` | the three relay and purge modules | Set by `fixtures/fi_stack.sh run`: the commands `revenueos-relay` and `revenueos-purge` of the root environment |
| `REVENUEOS_WORKFLOW_WORKER_RUN_CMD`, `REVENUEOS_ACTIVITY_WORKER_RUN_CMD`, `REVENUEOS_MONITOR_RUN_CMD` | S03 modules | Set by `fixtures/fi_stack.sh run`, as the two above |
| `REVENUEOS_S02_SCRATCH_SLOT` | W10 in the kill tests | Unset, or `w10` for a second scratch cluster beside the first |
| `REVENUEOS_MIGRATION_DATABASE_URL` | boot tests, SR-101 | Passed to the API under test to check it refuses the migration role (Q-65 (ADR-Q6)). The suite opens it in one case only, in `tests/throwaway`, after the project and loopback-port checks (SR-101) |
| `REVENUEOS_TOKEN_TENANT_A` / `_B` / `_A_NO_CREATE` | older ACC tests | Pre-minted synthetic bearer tokens |
| `REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE` | Q-71 (Q-9), number rule, authn, tenant | Synthetic Ed25519 private key (dev only) for minting tokens at runtime |
| `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` | as above | Must equal the API's settings |
| `REVENUEOS_TOKEN_SKEW_SECONDS` | SEC-31 | The API's clock skew (≤ 60) |
| `REVENUEOS_TENANT_A_ID` / `_B_ID` | most API/DB rows | Seeded tenants T_A / T_B |
| `REVENUEOS_TENANT_S_ID` / `_R_ID` | SEC-36..38, Q-71 (Q-9) row 3, N1 | Seeded suspended tenant S, and tenant R used for suspend/replay |
| `REVENUEOS_SEED_CMD` | N1, SEC-37 | Seed command; the tests append `set-tenant-status <id> <active\|suspended>` |
| `REVENUEOS_API_RUN_CMD` | boot and SEC-58 tests | Command that starts the API in the foreground (e.g. `revenueos-api`); split with `shlex`, no shell |
| `REVENUEOS_API_KEY_FILE_VAR` | boot tests | Name of the API's public-key variable (default `REVENUEOS_TOKEN_PUBLIC_KEY_FILE`) |
| `REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE` | boot tests | Public key; derived from the private key when unset |
| `REVENUEOS_API_BOOT_PASSTHROUGH` | boot tests | Comma-separated extra variables passed to the API under test |
| `REVENUEOS_API_KEY_FORMATS` | P10 | Key encodings the API is meant to accept (default: the PEM variants) |
| `REVENUEOS_FAULT_MODULE` | SEC-69 | Module name of the fault hook that must not be imported outside the test profile |
| `REVENUEOS_EDGE_URL` | N5, SEC-53 | Edge proxy URL, for checking that framing is counted at the edge (Q-72 (Q-10)) |
| `REVENUEOS_API_PID` | SEC-53 | API pid for the RSS check (`require_env`: skip in dev, fail in gate) |
| `REVENUEOS_API_LOG_FILE` | SEC-35, SEC-61(b), FI outage | API JSON log, for the server-side reason check (`require_env`) |
| `REVENUEOS_DB_POOL_SIZE` | SEC-08 | Must be `1` for the API under test (H-SEC-5) |
| `REVENUEOS_FAULTY_API_URL`, `REVENUEOS_FAULT_INJECT_POINT` | FI-001/002 | Second API instance with the fault hook armed |
| `REVENUEOS_RESTART_CMD`, `REVENUEOS_RESTART_TIMEOUT_S` | FI-010 | Restart command (`shlex`, no shell) and readiness wait (default 180) |
| `REVENUEOS_PG_STOP_CMD`, `REVENUEOS_PG_START_CMD` | `test_db_outage.py` | Stop/start the **test** PostgreSQL (`shlex`, no shell). Destructive for anything sharing the server: operator only |
| `REVENUEOS_CONCURRENCY_N` | ACC-020/021 | Parallel requests (default 16) |
| `REVENUEOS_REQUIRE_IMPLEMENTATION` | gate runs | `1`: a missing variable (session level) is a usage error (exit 4); every skip (collection-time included), `requires_env` miss and BLOCKED row is a **failure** (SR-06, SR-15), except the named Q-98 (SRQ-1) exclusions, reported EXCLUDED |
| `REVENUEOS_FI_PROJECT`, `REVENUEOS_FI_PG_PORT` | `throwaway/` | Set by `fixtures/fi_stack.sh run`; the Q-100 (SRQ-3) module runs only where they name a `revenueos-fi*` project and its port |
| `REVENUEOS_SPEND_WINDOW_TZ` | tz boot rows | Never set by the suite except in the boot cases (unset = Asia/Kolkata) |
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
- SR-15: BLOCKED is one structured signal, `report_blocked(reason)` (it records the node id and
  fails in gate mode). Every BLOCKED path goes through it (a CI self-test scans for others). A
  skip raised while collecting a module (`pytest.skip(allow_module_level=True)`, `importorskip`)
  is a collection **error** in gate mode, and a session with any skip exits 1. Gate mode refuses
  `-s` / `--capture=no` (exit 4), so printed output is always inspected; a test that prints
  `BLOCKED` and passes fails.
- The only BLOCKED row in S01 is Q-71 (Q-9) N5 (row 80): `BLOCKED: no edge in S01 (S01-SEC-80; named
  exclusion Q-98 (SRQ-1), S01-ratified §8.5)`. It is a **named exclusion** (below), never a pass.
  Q-65 (ADR-Q6) 20(f) (Q-100 (SRQ-3)) is tested in `throwaway/`.

Gate exclusions (Q-98 (SRQ-1), S01-ratified §8.5; extended to S02 by S02-ratified §6, D-52, to S03 by S03-ratified §1, D-58, and to S04 by S04-ratified §1, D-67), `tests/gate_exclusions.toml`:

- Valid for S01 to S04 only (`stage = "S04"`). It ends with the S05 gate record and needs a new owner ruling to go further.
- Lists exact node ids only (the three N5 parametrisations), each with its row, the ruling, the
  compensating control (S01-SEC-79, the API's byte-counted 64 KiB limit) and the expiry (first
  non-local deployment or G5, whichever comes first).
- In gate mode a listed test that reports exactly its listed BLOCKED reason is **EXCLUDED** (letter
  `e`); the summary shows `N excluded` and a section listing each id with ruling, control and expiry.
  It never counts as passed. A listed test that passes ("stale exclusion"), fails for another
  reason, or reports another BLOCKED reason FAILS. Every unlisted BLOCKED test still fails.
- Fail closed (usage error, exit 4): unknown or missing keys, a wildcard, prefix or whitespace in an
  id, a duplicate, a row other than S01-SEC-80, a ruling/control/expiry text without its required
  references, an id that matches no collected test while its module is part of the run (also with
  `-k` / `-m`), a missing module.
- Invalidation, detected from the run context before any test runs: `REVENUEOS_ENV` not exactly
  `local`/`test`; a non-loopback `REVENUEOS_API_URL`, `REVENUEOS_FAULTY_API_URL` or `REVENUEOS_EDGE_URL`;
  a non-loopback, non-socket host in any `*DATABASE_URL`; `REVENUEOS_DEPLOYMENT_TARGET` set. Expiry
  markers: `docs/evidence/G5_GATE.md`, any `docs/evidence/S<NN>_GATE.md` with NN >= 05, or any
  `infra/<dir>` other than `infra/local`. Any of these makes the file INVALID and the run a usage error.
- Developer runs ignore the file (N5 skips as BLOCKED, like any other BLOCKED row).
- Q-71 (Q-9) rows 4a/4b/5a/5b and SEC-88 run on **forced** instances. A forced 429 is labelled
  "forced by test hook (Q-90 (BE-Q1)); not evidence of a rate limiter or of spend-cap enforcement (S04)".
- `xfail` is rejected at collection, and a run-time xfail is a failure (SR-07).

## Commands

### Gate runs: `make gate-s01` and `make gate-fi` (developer and CI run the same targets)

Owner ruling S01-ratified §8.6: a hosted CI run is required, and CI uses **the same gate configuration** as
the local gate (S01-SEC-80 EXCLUDED, not failed, under `gate_exclusions.toml`). The two targets are the
local G1-G4 of `docs/evidence/S01_GATE.md` §1 as one command each. The `.github/workflows/ci.yml` job
`gate-s01` calls the first; the jobs `gate-fi`, `gate-fi-s03` and `gate-fi-s04` call one part of the second each.

```bash
make gate-s01     # infra/local/gate-s01.sh: GATE stack only (project revenueos-gate, tmpfs, 127.0.0.1:25433)
make gate-down    # afterwards: stop the gate stack (gate-s01 leaves it up for inspection)
make gate-fi      # infra/local/gate-fi.sh: the three parts beside each other, each on its own throwaway stack (always torn down)
make gate-fi-base # only S01, S02 and the S03 schema
make gate-fi-s03  # only the real S03 processes: kill tests W1 to W12, outages, monitor
make gate-fi-s04  # only the S04 crash and race tests of the model call
```

`make gate-s01`: fresh gate PostgreSQL -> migrate from blank (owner) -> seed -> inspector (operator step,
SR-12 window) -> API (`revenueos-api`, test profile, pool size 1, `127.0.0.1:28100`) -> the G3 command
(`run-with-env.sh --dsns app,inspector,migration -- create_probe_roles.sh --run -- qa_gate_env.sh ... --
pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA`, JUnit
`build/gate-s01/s01-gate-junit.xml`, log `build/gate-s01/s01-gate-pytest.log`) -> stop the API ->
superuser-use audit (operator windows `inspector`, `probe-create`, `probe-drop`) -> result check. Exit 0
only if all of them pass.

`make gate-fi`, each part: `fi_stack.sh up`, `run -- pytest <its modules> -rA` (JUnit
`build/gate-fi/<part>/fi-junit.xml`), the API logs copied beside it, then `down` (always). `FI_PARTS` in
`ci/check_gate_report.py` says which module belongs to which part, with its exact count. A module that is in
no part fails all of them, and a part without a module fails too. On one machine the parts use the projects
`revenueos-fi`, `revenueos-fi-s03` and `revenueos-fi-s04`. Exit 0 only
if every step, the teardown and the result check pass.

Result check, `ci/check_gate_report.py` (self-tests: `ci/test_gate_report.py`). What pytest emits for an
exclusion: JUnit has no "excluded" outcome, so the root conftest's EXCLUDED test is written as
`<skipped type="pytest.skip" message="EXCLUDED (S01-SEC-80, <ruling>): BLOCKED: <reason>">` (never as a
passed testcase), and the terminal summary reads `N passed, 3 excluded`. The check makes that
unambiguous: in a gate JUnit **every** `<skipped>` must be one of the `gate_exclusions.toml` ids with that
`EXCLUDED (...)` message and its exact BLOCKED reason; the set must equal the file's ids; no failure,
error or other skip; the log summary must be exactly `<passed> passed, 3 excluded` (a `N warnings` part
is ignored) and the log's EXCLUDED section must list exactly those ids and the file's sha256. It prints
the EXCLUDED list (row, ruling, compensating control, expiry, JUnit message) into the log and writes
`build/gate-s01/gate-exclusions-report.txt`. `fi` mode: 0 failed / errors / skipped / excluded, and
every module of the part has exactly its pinned number of passed testcases.

CI context: `revenueos_gate.py` does not treat CI as non-local. A GitHub-hosted run (`CI=true`,
`GITHUB_ACTIONS=true`, `RUNNER_ENVIRONMENT=github-hosted`) with the test profile and loopback targets keeps
the exclusion valid (self-tests in `ci/test_gate_exclusions.py`); every other invalidation rule applies
unchanged.

### Individual commands

Run these from the repository root:

```bash
uv venv tests/.venv
VIRTUAL_ENV=tests/.venv uv pip install -r tests/requirements-test.txt
VIRTUAL_ENV=tests/.venv uv pip install -e packages/contracts      # enables contract/ tests

# Developer run: tests skip when there is no implementation
tests/.venv/bin/pytest tests -q -rs

# A-07 gate (after migrate + tests/fixtures/create_inspector_role.sh; see the plan, section 7.1a)
tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA

# Gate run against the local stack (see the plan, section 7.1). Probe roles exist only for the run
# (Q-84 (PROBE-01)); qa_gate_env.sh mints the tokens and sets REVENUEOS_REQUIRE_IMPLEMENTATION=1.
infra/local/run-with-env.sh --db test --profile test --dsns app,inspector,migration -- \
  tests/fixtures/create_probe_roles.sh --run -- \
  tests/fixtures/qa_gate_env.sh --seed-env infra/local/.state/seed-local-test.env \
    --api-url http://127.0.0.1:8000 --api-log <api log file> --api-pid <api pid> -- \
  tests/.venv/bin/pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA

# Failure injection + Q-100 (SRQ-3): throwaway stack only (own project, port and volume; removed by `down`)
tests/fixtures/fi_stack.sh up
tests/fixtures/fi_stack.sh run -- tests/.venv/bin/pytest tests/failure_injection tests/throwaway -rA
tests/fixtures/fi_stack.sh down
```

Run the suite **serially**, against a database that nothing else is writing to.
The "no DB write" assertions compare whole-table row counts. Do not use `pytest-xdist`.

## Safety

- All data is synthetic. Markers look like `qa-s01-<uuid>` / `sec-s01-<uuid>`. Seeds may only use RFC 2606/6761 email domains (ACC-070).
- The acceptance tests never write to the database. Every inspection query runs in a `READ ONLY` transaction as the inspector.
- Exception (A-06/A-07 DB-level rows only): the security rows connect as `revenueos_app` and *attempt* writes that must be denied; every such attempt runs in a transaction that is rolled back whatever the outcome, and NOWRITE is checked through the inspector.
- S02 exceptions, all as a runtime role within its own grants, all synthetic, only on `revenueos_test`: the RLS module commits one `consumer_inbox` and one `audit_log` row per tenant if there is none; the purge rows commit expired keys; fixture goals are committed; the relay rows commit delivery receipts and publish a few events that have one. Nothing is left quarantined or unpublishable.
- `s02_scratch.sh` runs set-up and mutation SQL as the bootstrap superuser over the container's Unix socket, only in its own cluster and only in databases named `s02_*`. Constraints and policies are dropped there and nowhere else.
- The tests never connect as the local superuser or the owner. One exception for the owner (SR-101, `docs/evidence/S02_SECURITY_REVIEW.md` section 19): on the throwaway stack only, one case calls the product's role check as `revenueos_owner`; it reads the catalog and rolls back. A superuser DSN in any DSN variable, or a connection whose role is not what it must be, ends the run with exit code 3. Superuser-looking strings in test code are assembled at runtime.
- The boot tests pass DSNs to the API under test; the superuser case points at a local counting listener and asserts zero connections.
- The tests make no outbound network calls except to the configured local API and local sinks they open themselves.
- `REVENUEOS_RESTART_CMD`, `REVENUEOS_PG_STOP_CMD`, `REVENUEOS_PG_START_CMD`, `REVENUEOS_API_RUN_CMD` and `REVENUEOS_SEED_CMD` execute local commands. Only the operator running the gate should set them.
- Probe roles (Q-84 (PROBE-01)) use the `probe_` prefix, exist only on `revenueos_test` and only for the duration of a `--run`; `probe_member` reuses the inspector's local placeholder password (never a real secret).
- The Q-100 (SRQ-3) chain (`probe_app` -> `probe_a` -> `probe_b` -> `probe_su`, a NOLOGIN SUPERUSER) exists ONLY on the throwaway `revenueos-fi*` project, is created and dropped (verified 0) by `fi_stack.sh` over the container socket, and is never granted to `revenueos_app` there. On the scratch cluster (`revenueos-fi*-s02`) a chain and single faults ARE given to its own `revenueos_app`; that cluster is removed at the end of the module. Test code logs in as a probe role only to call the product's role check (SR-101); otherwise only the API under test does.
- `fi_stack.sh` never stops or modifies `revenueos-local` / `revenueos-gate`, never runs `compose down -v` (the base file declares the developer volumes), and removes only its own `<project>_pgdata` volume.
