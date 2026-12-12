# A-07: RLS fail-closed. Design and hand-off

| Field | Value |
|---|---|
| Issue | A-07 (S01 first implementation slice; `docs/decisions/S01-ratified.md` §5.1(1), §7) |
| Owner / implementer | Persistence/Backend agent |
| Code | `packages/persistence/` (package `revenueos_persistence`, migrations `0001_a07` and `0002_paused_budget`, commands `revenueos-migrate` and `revenueos-seed`); gate harness `make gate-a07` (`infra/local/gate-a07.sh`) |
| Binding sources | S01-ratified D-01, D-02, D-05, D-06, D-19, D-22, D-23, §1.1, §5.1, §8 (Q-61 (ADR-Q2), Q-65 (ADR-Q6), DB URL naming, secret scan scope, Q-70 (Q-8)), §8.2 (three role-named URLs, APP ≠ migration role); `docs/security/S01_SECURITY_TEST_LIST.md` §2.1, §3, §4.1–4.5; blueprint §9.2, §15; `infra/local/*` |
| Security tests | Written by QA in `tests/security/` (D-07). The implementer's own tests in `packages/persistence/tests/` cover migration mechanics only and do **not** count towards S01-SEC-xx. |
| Status | Implemented. The implementer's earlier 14/14 run was superseded: the security review (SR-01) found it predated a SEC-08 edit, and the gate then failed 13/1. After the SR-01 fix, the orchestrator ran `make gate-a07` on 2026-12-12 at 10:06Z on the **uncommitted, security-reviewed** tree: exit 0; `tests/security/test_rls.py -m a07_gate` in gate mode **14 passed / 0 skipped / 0 failed** in 6.05s, including S01-SEC-08 over HTTP against the API started by its console script; superuser-use audit: 1409 log lines, 320 connections, 21 `revenueos_app` TCP sessions, **0 violations**. This is not an S01 pass until a re-run on the committed SHA and the human gate record in `docs/evidence/S01_GATE.md`. |

---

## 1. Contract first: what must hold

| # | Property | Enforced by |
|---|---|---|
| P1 | With no tenant context, every tenant table returns **0 rows without error** | `NULLIF(...)::uuid` gives NULL; `key = NULL` is never true |
| P2 | With no tenant context, **every INSERT fails** (42501) | `WITH CHECK` with the same predicate, or no INSERT grant |
| P3 | With context T, only T's rows are visible, and rows can only be written with `tenant_id = T` | `USING` + `WITH CHECK` |
| P4 | Context never survives its transaction, on a raw or pooled connection | `set_config(..., true)` only (transaction-local) |
| P5 | The owner is bound too | `FORCE ROW LEVEL SECURITY` |
| P6 | The runtime role cannot bypass or alter RLS | not owner, NOBYPASSRLS, NOSUPERUSER, no DDL, no DELETE/TRUNCATE, no memberships |
| P7 | A row can only reference rows of its own tenant | composite FK `(tenant_id, goal_id) → goals(tenant_id, id)` |
| P8 | Migrations never run as a superuser or BYPASSRLS role, or a member of one | `env.py` + `roles.assert_migration_role_safe` |
| P9 | The runtime role is not the migration role and cannot become it | `roles.assert_db_role_safe(conn, *, migration_role)` (§7) |

**Negative cases designed before implementation** (each is exercised by a test or the demo in §9):
no context → SELECT 0 / INSERT 42501; empty string `''` → 0 rows; unknown tenant UUID → 0 rows;
malformed value → 22P02 error, no rows; context A + INSERT `tenant_id=B` → 42501; same connection after
COMMIT / ROLLBACK / error → fail-closed again; session-level `set_config(..., false)` leak → refused by the
helper and discarded by the pool; owner without context → 0 rows and INSERT 42501; app role UPDATE /
DELETE / TRUNCATE → 42501; `SET row_security = off` → 42501 "query would be affected by row-level security
policy"; migrate with a forbidden DSN user → refused before connecting; migrate as the runtime role →
refused; downgrade outside `local`/`test` → refused; goal_request referencing another tenant's goal → 23503.

## 2. Role model

| Role | Attributes | Used by | Rights on S01 tables |
|---|---|---|---|
| `revenueos_local_superuser` | superuser (container init only) | never by app, migrations or tests (A-13) | — |
| `revenueos_owner` | NOSUPERUSER NOBYPASSRLS NOCREATEROLE NOCREATEDB | `revenueos-migrate` and `revenueos-seed` only (`REVENUEOS_MIGRATION_DATABASE_URL`) | owner; **bound by FORCE RLS**, so it must set tenant context to read or write rows |
| `revenueos_app` | NOSUPERUSER NOBYPASSRLS NOINHERIT, no memberships, owns nothing | API / workers (`REVENUEOS_APP_DATABASE_URL`) | `tenants`: SELECT. `goals`, `goal_requests`, `outbox_events`: SELECT, INSERT. `alembic_version`: SELECT. Nothing else. |
| `revenueos_qa_inspector` | BYPASSRLS, read-only | QA fixtures only (D-06; `REVENUEOS_INSPECTOR_DATABASE_URL`); **never** created by a migration | SELECT |

**Database URLs (S01-ratified §8.2).** Exactly three, named by role: `REVENUEOS_APP_DATABASE_URL`,
`REVENUEOS_MIGRATION_DATABASE_URL`, `REVENUEOS_INSPECTOR_DATABASE_URL`. The environment selects the value (which
database, which port); there are no `TEST_` variants. `infra/local/run-with-env.sh --db dev|test --dsns …` derives
them from `infra/local/.env` and gives each command only the URLs it needs.

Infra default privileges grant the app SELECT/INSERT/UPDATE on every new owner table. Migration 0001 revokes
those and re-grants explicitly, so the effective privilege set is reviewable in one place.
**S01 has no UPDATE path** (goal transitions and the outbox relay are S02; S01_TEST_PLAN lists the relay as
out of scope), so no UPDATE is granted. Granting UPDATE later is a reviewed migration.

## 3. Schema (names QA needs)

All primary keys are `uuid`, generated by the application (`revenueos_persistence.new_id()`, UUIDv7). There are no sequences.

| Table | Tenant key | Columns |
|---|---|---|
| `tenants` | `id` | `id`, `legal_name` (1–200), `region` (2–64), `status` ∈ {`active`,`suspended`}, `created_at`, `updated_at` |
| `goals` | `tenant_id` | `id`, `tenant_id`→tenants, `status` (default `accepted`, CHECK `goals_status_check` = contracts v0.3.0 `GoalStatus`, **10 values** incl. `paused_budget` since migration 0002; 0001 had 9), `goal_type` ∈ {`research_accounts`}, `industry_pack` = `b2b_technology_services@0.1.0`, `requested_by` (OpaqueId), `original_intent` (1–2000), `goal_spec` jsonb object, `outbound_enabled` boolean default false CHECK false, `max_model_spend_minor` bigint 0…2^53−1, `currency` CHECK `'INR'`, `deadline`, `policy_version` (1–128), `row_version` ≥1 default 1, `created_at`, `updated_at`. UNIQUE `(tenant_id, id)`. |
| `goal_requests` | `tenant_id` | `id`, `tenant_id`→tenants, `idempotency_key` `^[A-Za-z0-9_-]{8,128}$`, `principal_id` (OpaqueId), `request_fingerprint` `^[0-9a-f]{64}$`, `goal_id`, `response_status` CHECK = 202, `response_summary` jsonb object ≤4096 bytes (never the request body), `created_at`, `expires_at` default `now()+7 days`, CHECK `expires_at = created_at + 7 days` (D-23). UNIQUE `(tenant_id, idempotency_key)`, UNIQUE `(tenant_id, id)`. FK `(tenant_id, goal_id) → goals(tenant_id, id)` **DEFERRABLE INITIALLY DEFERRED** so D-09's order (goal_requests `ON CONFLICT DO NOTHING` first, goal second) works in one transaction. |
| `outbox_events` | `tenant_id` | exactly `revenueos_contracts.events.OUTBOX_COLUMNS`: `id`, `tenant_id`, `event_type`, `event_version` 1–1000, `aggregate_type`, `aggregate_id`, `aggregate_version` ≥1, `occurred_at`, `correlation_id`, `causation_id` (≠ id), `actor_type` ∈ {human, agent, system}, `actor_id` (OpaqueId), `trace_id` (OpaqueId or NULL), `payload` jsonb object, `published_at`, `attempts` ≥0. UNIQUE `(tenant_id, id)`. |
| `alembic_version` | — | the only `NON_TENANT_TABLES` entry |

Indexes (all tenant-leading): `goals (tenant_id, created_at, id)`, `goals (tenant_id, status)`,
`goal_requests (tenant_id, goal_id)`, `goal_requests (tenant_id, expires_at)`,
`outbox_events (tenant_id, aggregate_type, aggregate_id)`,
`outbox_events (tenant_id, occurred_at, id) WHERE published_at IS NULL`.

**Migration 0002 (`0002_paused_budget`, Q-70 (Q-8)).** Replaces only `goals_status_check` (drop + add) so it lists the 10
contract values. No table, policy, owner or grant changes; `test_0002_is_reversible_and_keeps_rls_and_grants` checks
that the RLS catalog, owners and app grants are identical before and after. Downgrade restores the 0001 nine-value
CHECK and **fails closed** (whole transaction rolled back) while any `paused_budget` row exists.

Frozen values in the migrations (`GOAL_STATUSES`, `S01_GOAL_TYPES`, `S01_INDUSTRY_PACK`, `ACTOR_TYPES`,
OpaqueId and idempotency-key patterns, 2^53−1, 7 days) are asserted equal to `packages/contracts` by
`packages/persistence/tests/test_schema_contract.py` (head = 0002 for `GOAL_STATUSES`). Migrations never import the
contracts package, so each stays a fixed snapshot.

## 4. Policy SQL

For each of `tenants` (key `id`), `goals`, `goal_requests`, `outbox_events` (key `tenant_id`):

```sql
ALTER TABLE <t> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <t> FORCE ROW LEVEL SECURITY;
CREATE POLICY <t>_tenant_isolation ON <t>
  USING      (<key> = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (<key> = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
```

There is one permissive policy per table, for every command (`cmd = ALL`) and every role (`roles = {public}`, so FORCE binds the owner too).
PostgreSQL stores it (`pg_policies.qual` and `with_check`) as:
`(<key> = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)`.

There is no BYPASSRLS anywhere, no SECURITY DEFINER function, no view, no materialized view, and no trigger.

## 5. Why `NULLIF`

`current_setting('app.tenant_id', true)` returns NULL only if the setting has **never** been defined in the
session. Once any transaction in the session has called `set_config('app.tenant_id', x, true)`, the
placeholder exists, and after that transaction ends it reads back as `''`, not NULL. This is the S00
pitfall in `infra/local/README.md`. The blueprint §9.2 form `current_setting(...)::uuid` then raises
`22P02 invalid input syntax for type uuid` on a reused pooled connection. That is a crash, not a
predictable empty result, and it makes "missing context" behave differently on fresh and reused
connections. `NULLIF(x, '')` maps both NULL and `''` to NULL. `key = NULL` is never true, so reads return 0
rows and `WITH CHECK` rejects every write. Fresh and reused connections behave the same. A malformed
non-empty value still raises 22P02, which is also closed: no row is returned.

## 6. Tenant context and connection pools

* `tenant_transaction(engine_or_conn, tenant_id)` (`revenueos_persistence.tenancy`) is the only sanctioned
  way to set context. It opens a **new** transaction. As its first statements it reads the current value and
  refuses if a session-level value has leaked in. It then runs
  `SELECT set_config('app.tenant_id', :tenant_id, true)` with a bound parameter and checks the returned value.
  `tenant_id` must be a `uuid.UUID` instance and not the nil UUID. The caller derives it only from the
  authenticated principal (A-01). The helper refuses a connection that is already in a transaction.
* `is_local = true` means COMMIT, ROLLBACK and an aborted transaction all end the context. The physical
  connection goes back to the pool with no tenant. The next transaction on it is fail-closed by §5.
* `create_app_engine(dsn, application_name=..., pool_size=..., lock_timeout_ms=5000)` adds a pool
  **checkout** guard. A connection that carries a non-empty `app.tenant_id` (a session-level SET from
  forbidden code) raises `DisconnectionError`, so the pool discards it and opens a fresh one. It also sets
  `application_name` (H-SEC-3) and `lock_timeout` (H-SEC-6, D-09). By default it runs
  `assert_db_role_safe` before returning.
* `SET app.tenant_id`, `SET LOCAL` with string formatting, and `set_config(..., false)` are forbidden
  (S01-SEC-22). Package source writes the setting only through the bound-parameter `set_config(..., true)`
  above. `test_schema_contract.py` pre-checks this for the package.

## 7. Startup check: `assert_db_role_safe(conn, *, migration_role)` (Q-65 (ADR-Q6), §8.2)

**Interface the API's `assert_profile_safety()` must call** (once, before binding its port):

```python
from revenueos_persistence import UnsafeDatabaseRoleError, assert_db_role_safe, resolve_migration_role

with engine.connect() as conn:                      # engine built from REVENUEOS_APP_DATABASE_URL
    assert_db_role_safe(conn, migration_role=resolve_migration_role())
# on UnsafeDatabaseRoleError: print exactly `profile_safety_refused:db_role` to stderr, exit non-zero
```

* `migration_role` is **required and keyword-only** (calling without it is a `TypeError`); it must be a safe
  identifier (`^[a-z_][a-z0-9_]{0,62}$`) or the call refuses with `migration_role_invalid`.
* `resolve_migration_role(environ=None)` resolves the name **without connecting**: `REVENUEOS_MIGRATION_DB_ROLE`
  (a role name, not a secret; recommended, so the API never holds the migration password), else the user part
  of `REVENUEOS_MIGRATION_DATABASE_URL` (parsed only), else `revenueos_owner`. Both set and different →
  `migration_role_conflict`. `infra/local/run-with-env.sh` always exports `REVENUEOS_MIGRATION_DB_ROLE`.
* `create_app_engine(dsn, …, migration_role=None)` runs the same check by default (resolving the name as above).

It reads `pg_roles`, `pg_auth_members` (recursive walk upwards, any depth, whatever the INHERIT/SET options),
`pg_class`, `pg_attribute`, `pg_namespace` and `pg_database` for `current_user`, and raises
`UnsafeDatabaseRoleError` (`.check == "db_role"`, `.role`, `.problems`) on any of:

| Problem token | Rule | Source |
|---|---|---|
| `superuser`, `bypassrls` | the role itself | Q-65 (ADR-Q6) |
| `member_of_superuser`, `member_of_bypassrls` | member, directly or transitively, of any superuser / BYPASSRLS role | Q-65 (ADR-Q6) |
| `owns_tenant_table` | owns any tenant table, discovered from the catalog (any non-system schema; a `tenant_id` column, or `tenants`) | Q-65 (ADR-Q6) |
| `is_migration_role`, `member_of_migration_role` | `current_user` is the migration role, or is a member of it | §8.2 |
| `set_role_in_effect`, `createrole`, `createdb`, `replication`, `role_membership` (any), `owns_relations`, `owns_schemas`, `owns_databases` | stricter role-model rules (P6) | this design |

Unknown or NULL facts fail closed. With the owner URL it refuses with `is_migration_role`, `owns_tenant_table`,
`owns_*`; with the inspector URL with `bypassrls`.

`assert_migration_role_safe(conn)` (migrate, seed) refuses `superuser`, `bypassrls`, `member_of_superuser`,
`member_of_bypassrls` and `set_role_in_effect`; the owner legitimately owns tables.

**Tests.** Pure evaluators: `packages/persistence/tests/test_unit.py`. Real catalogs:
`test_role_safety_db.py` starts a **throwaway** PostgreSQL container (same digest-pinned image, tmpfs, random
loopback port, random password, `docker run --rm`) whose first-init hook creates the probe roles; the tests log
in only as non-superuser roles, and superuser roles (NOLOGIN) are evaluated by name with
`fetch_role_facts(conn, role=…)`. Nothing is created in the developer or gate database and the Q-61 (ADR-Q2) step is
not used. `test_migrations_db.py` covers the app and owner roles of the compose database.

## 8. Hooks for QA (S01-SEC-01…08)

| Hook / need | Provided |
|---|---|
| H-SEC-2 `REVENUEOS_MIGRATE_CMD` | `infra/local/run-with-env.sh --stack gate --db test --profile test --dsns migration .venv/bin/revenueos-migrate upgrade head` (the wrapper sets `REVENUEOS_MIGRATION_DATABASE_URL` to the owner on `revenueos_test`; `--stack local` for the dev stack). Exit 0 on success. On refusal it exits 2 and prints one stderr line `migrate_refused:<dsn_missing\|dsn_user\|db_role\|profile> …`, with no password. `application_name=revenueos-migrate`. |
| From blank | `revenueos-migrate downgrade base` (needs `REVENUEOS_ENV` = `local` or `test`), then `upgrade head`. |
| H-SEC-2 `REVENUEOS_SEED_CMD` | `infra/local/run-with-env.sh --stack gate --db test --profile test --dsns migration .venv/bin/revenueos-seed [--env-file infra/local/.state/gate-seed.env]`. See §8.1. |
| H-SEC-4 | `… revenueos-seed set-tenant-status <tenant_id> <active\|suspended>`. Only the four seeded IDs are accepted. The change is committed before exit, so the next request sees it. |
| H-SEC-3 `application_name` | `create_app_engine(..., application_name="revenueos-api")`. The API must pass it. |
| H-SEC-5 pool size | `create_app_engine(..., pool_size=N)`. The API maps `REVENUEOS_DB_POOL_SIZE`. |
| H-SEC-6 lock timeout | `create_app_engine(..., lock_timeout_ms=N)`. The API maps `REVENUEOS_DB_LOCK_TIMEOUT_MS`. |
| S01-SEC-01 catalog | Policies are as in §4. `rls_catalog_problems(conn)` implements the same check for startup use. |
| S01-SEC-04/07 factories | Columns are in §3. `tenants` and every UPDATE return **42501 permission denied** for the app role (no grant). See Q-73 (A07-Q1). |
| S01-SEC-21 scan | `tests/ci/check_migrations.py` scans `packages/persistence/**/migrations/` and passes (§9). |
| S01-SEC-22 scan | The package contains **read-only** occurrences `current_setting('app.tenant_id', true)` in the migration policy text, `tenancy.py` and `engine.py`. The scan must allow these (Q-75 (A07-Q3)). |

### 8.1 Seed command (`revenueos-seed`)

* **Profile guard.** `REVENUEOS_ENV` must be `local` or `test`. An unset value means production and is refused (D-12).
* **Connection.** It connects only with `REVENUEOS_MIGRATION_DATABASE_URL` (the owner DSN), with `application_name=revenueos-seed`. The checks match the migrator:
  * the DSN user is checked before connecting, so the superuser is never used;
  * `assert_migration_role_safe` must pass: no superuser, no BYPASSRLS, no SET ROLE;
  * the connected role must **own** `tenants`, so the app role is refused with `db_role`;
  * the schema must be migrated, otherwise it refuses with `not_migrated`.
* **Tenants.** It creates or converges four fixed synthetic tenants. Each write runs in `tenant_transaction(engine, <that tenant's id>)`, because FORCE RLS binds the owner.

  | Env var | Fixed UUIDv7 | Status | Purpose |
  |---|---|---|---|
  | `REVENUEOS_TENANT_A_ID` | `019b1a00-5eed-7000-8000-00000000000a` | active | T_A |
  | `REVENUEOS_TENANT_B_ID` | `019b1a00-5eed-7000-8000-00000000000b` | active | T_B |
  | `REVENUEOS_TENANT_S_ID` | `019b1a00-5eed-7000-8000-00000000000c` | suspended | T_S (S01-SEC-36) |
  | `REVENUEOS_TENANT_R_ID` | `019b1a00-5eed-7000-8000-00000000000d` | active | T_R (S01-SEC-37 replay) |

* **Idempotent.** It uses `INSERT … ON CONFLICT (id) DO UPDATE … WHERE IS DISTINCT FROM`. A re-run leaves rows that already match untouched (`unchanged`), and restores the defined name, region and status of any row that drifted (`converged`). For example, a T_R left suspended by a failed teardown goes back to active.
* **Output contract.**
  * **stdout** carries only `KEY=VALUE` lines, so `set -a; . <(revenueos-seed); set +a` or a dotenv loader works.
  * **stderr** carries one `seed: tenant <X> <id> <status> <created|converged|unchanged>` line per tenant.
  * `--env-file PATH` also writes the same lines, after one `#` comment line, atomically with mode 0600. The recommended path is `packages/persistence/.state/seed.env`, which `packages/persistence/.gitignore` ignores.
  * `revenueos-seed ids` prints the four `…_ID` lines without connecting.
  * `set-tenant-status` prints `REVENUEOS_TENANT_<X>_STATUS=<status>`.
* **Refusal.** It exits 2 and prints one stderr line `seed_refused:<profile|dsn_missing|dsn_user|db_role|not_migrated|bad_tenant_id|unknown_tenant|bad_status> …`, with nothing on stdout and no password.
* **Scope.** The seed creates **tenants only**. It does not write goals, goal_requests or outbox_events. S01-SEC-02 non-vacuity also needs rows in those tables for T_A and T_B, which come from accepted API POSTs (the list's precondition).

### 8.2 Required run order for a gate run (`make gate-a07`)

`make gate-a07` (`infra/local/gate-a07.sh`) runs exactly this order on a **dedicated, ephemeral** database:
compose project `revenueos-gate`, PGDATA on tmpfs (`infra/local/docker-compose.gate.yml`), port 55433,
connection logging on. It runs `down` first, so every run starts from a blank cluster; it never touches the
developer volume and never needs `down -v`.

1. **Fresh cluster**, then S01-SEC-16 (1)(2) role checks (as the app role).
2. **Migrate from blank.** `revenueos-migrate downgrade base`, then `upgrade head` (migration URL only). Role checks again.
3. **Seed.** `revenueos-seed --env-file infra/local/.state/gate-seed.env` (migration URL only).
4. **Provision the inspector.** `tests/fixtures/create_inspector_role.sh` (Q-61 (ADR-Q2) operator step: superuser over the
   container Unix socket, after the last migration). S01-SEC-16 (3)(4).
5. **API** (if runnable): synthetic tokens (`revenueos-dev-token env`), start `revenueos-api` (console script,
   H-SEC-1) with **only** the app URL and `REVENUEOS_DB_POOL_SIZE=1`, one accepted POST per tenant (non-vacuity rows).
6. **QA rows** `tests/security/test_rls.py -m a07_gate` (app + inspector URLs; gate mode when the API runs).
7. **S01-SEC-19** superuser-use audit of the gate connection log.

Exit 0 = PASS (e2e complete). Exit 3 = **not e2e-complete** (API not runnable: steps 1–4, the DB-layer rows and the
audit ran and are reported, never as a pass). Exit 1 = FAIL. Logs: `build/gate-a07/`.

**The persistence package's own test suite recreates the tables** of the database it is pointed at. `make test`
points it at `revenueos_test` of the chosen stack; the gate always starts from a blank cluster, so the two never mix.

## 9. Exact commands

```bash
# from the repository root
cp -n infra/local/.env.example infra/local/.env      # once; git-ignored; example-* placeholders
make bootstrap                                       # root .venv from uv.lock + tests/.venv
make up                                              # dev PostgreSQL (127.0.0.1:55432)
make migrate DB=test                                 # owner, migration URL only
make test                                            # contracts, persistence (+ throwaway role DB), api, QA (dev mode)
make seed DB=test                                    # synthetic tenants -> infra/local/.state/seed-local-test.env
make gate-a07                                        # the A-07 gate (dedicated ephemeral DB)

# S01-SEC-37 hook on the gate DB (H-SEC-4)
infra/local/run-with-env.sh --stack gate --db test --profile test --dsns migration \
  .venv/bin/revenueos-seed set-tenant-status "$REVENUEOS_TENANT_R_ID" suspended

# QA scanners
python3 tests/ci/check_migrations.py
python3 tests/ci/check_dsn_hygiene.py

# manual check as revenueos_app over TCP inside the container (never the superuser)
infra/local/run-with-env.sh --dsns app bash -c 'pw="${REVENUEOS_APP_DATABASE_URL#postgresql://*:}"; \
  PGPASSWORD="${pw%%@*}" docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env \
  exec -T -e PGPASSWORD postgres psql -h 127.0.0.1 -U revenueos_app -d revenueos_test -X'
```

## 10. ADR questions (restrictive default applied)

| # | Question | Default applied |
|---|---|---|
| Q-73 (A07-Q1) | S01-SEC-04(b) and S01-SEC-07(c) expect `rowcount = 0` for UPDATE. S01 grants **no** UPDATE (no S01 update path), so they get 42501 `permission denied`. | Keep least privilege. Ask the Security Reviewer to accept 42501 as fail-closed for (b)/(c), as the list already does for INSERT (04a) and 07(b). |
| Q-74 (A07-Q2) | Outbox relay (S02) and idempotency purge (D-23, Q-67 (ADR-Q8)) work across tenants, but every table is FORCE-RLS. | Nothing granted. S02 decides between iterating `tenant_transaction` per tenant and dedicated roles with their own narrowly scoped policies. Either needs Security Reviewer approval. |
| Q-75 (A07-Q3) | The S01-SEC-22 wording says *every* occurrence of `app.tenant_id` in application source must be `set_config(..., :bind, true)`. Policies and guards need read-only `current_setting('app.tenant_id', true)`. | Reads are allowed. Writes only use the bound-parameter `set_config(..., true)`. |
| Q-76 (A07-Q4) | Blueprint §9.2 has tenant status `closed`. D-04 and the work order name only `active`/`suspended`. | CHECK allows only `active`, `suspended`. Adding `closed` is a constraint change with defined API behaviour. |
| Q-77 (A07-Q5) | Tenant provisioning. The app has no INSERT on `tenants`. | Tenants are created only by the owner (`revenueos-seed` now, and a future admin path) inside the new tenant's own context. |
| Q-81 (A07-Q6) | H-SEC-4 says `set-tenant-status <tenant_id>` with any ID. | Only the four seeded synthetic IDs are accepted (`unknown_tenant` otherwise). Widening this needs a reason. |
| Q-82 (A07-Q7) | Should the seed also write sample goals so that S01-SEC-02…07 can run at the integration layer before the API exists? | No. The list says the rows come from the seed **plus accepted API POSTs**. A sample-rows option would be an orchestrator or Security Reviewer decision. |

## 11. Known gaps and risks

* **No e2e evidence yet.** The A-07 gate harness (`make gate-a07`) provisions everything in the §8.2 order;
  it needs the API (S01-SEC-02 non-vacuity rows and S01-SEC-08) to be e2e-complete. Until the API is runnable
  it exits 3 (not e2e-complete) and reports the DB-layer outcome only.
* `goals.original_intent` stores operator free text (A-09, accepted risk until G5). It is never put in
  outbox payloads (contract).
* UUIDv7 is generated by the application and not checked in the DB. IDs must never be client-supplied.
  Global PK uniqueness would otherwise become a cross-tenant existence oracle (23505).
* `updated_at` is maintained by the application, because there are no triggers or functions by design.
* Downgrade of 0002 refuses while a `paused_budget` goal exists (fail closed).
* Downgrade of 0001 drops the four tables (with their policies and grants). The narrowed
  `alembic_version` privilege (app: SELECT only) stays, which is harmless.
* Foreign-key checks bypass RLS (PostgreSQL RI semantics). This is intended. The composite FKs are what stop
  cross-tenant references.
