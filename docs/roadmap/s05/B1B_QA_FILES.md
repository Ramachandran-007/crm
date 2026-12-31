# B1b: test files that change with it

For QA (QA), in the same pull request as B1b, B2 and B3. Belongs to `S05_RESEARCH_DESIGN.md` v0.4.7, §8.6 and §19.1. Written 2026-12-31 by the author of the design; fourth version: the rows "New test" in 1.3 follow v0.4.7.

**Base:** text search and reading in the builder's tree `sr153h/tests` (S04 with SR-153). the tree `j12a` was only compared by file list. Nothing was run. Line numbers are from `sr153h` and will move, so search again on the real base. **B1b covers the first part of 0006 only;** what B3 adds to the tables and lists comes on top.

**Terms:** "old step B" = `s02-operator.sh after-migration`. "New step" = `s05-operator.sh clean-up-right`. "Set the tenant" = `app.tenant_id` set to this tenant in the same session. SEC-33 and SEC-34 are the rows of `S05_SECURITY_TEST_LIST.md`; where this file and that list differ, the list counts.

## 1. Files of QA

### 1.1 Helpers and fixtures (first: the other files depend on them)

| File | What changes | Case |
|---|---|---|
| `tests/fixtures/s02_scratch.sh` | New command for the new step, beside `step-b` (304). `step-b` stays: it is still needed at 0003 to 0005 | N5-79, 80 |
| same, `WITHOUT_GATE` (142), `KILLED` (159) | Both look for `pg_advisory` in the command's own SQL. The trigger takes the queue lock inside the database, where they do not see it. See `test_s04_suspension.py` in 1.3 | N5-73 |
| same, `unchecked-membership` (268) | Counts changed lines of `role_catalog.py`. Check the count after B1b's change there | none, must stay green |
| `tests/fixtures/fi_stack.sh` (320) | New step instead of old step B, before the S03 and S04 comparisons; a function for it beside `s04_operator`; text of lines 14 and 315 | N5-80 |
| `tests/security/_scratch.py` | `S05 = "0006"` (use the real revision ID), `HEAD = S05`. `make_head` (196): new step instead of `step-b`. `make_s02` (204): keeps `step-b` | N5-79, 80 |
| same, `insert` (104) | For `tenants`, set the tenant first. This also covers `tenants()`, `suspended_tenant()` and `_s03.py:197`. Without it every test that adds a tenant at 0006 fails | N5-74 |
| same, new helper | Change a tenant's state with the tenant set. Used by the places in 1.3 | N5-74 |
| same, `s02_objects` (161) | Also name `tenant_locks` and the three new functions (clean-up and the two behind the triggers), so that a downgrade that leaves them is seen | N5-79 |
| `tests/security/_s02.py` | `PINNED_GRANTS` (97): without `(PURGE, goal_requests, DELETE)` and `(APP, tenants, effect_lock, UPDATE)`; with the app login's rights on `tenant_locks`. **`S02_GRANTS` and `S03_GRANTS` stay,** they describe older schemas | N5-72, 76, 77 |
| same, policies (113, 148, 170) | At 0006 the two clean-up policies name `revenueos_owner`. New tenant policy of `tenant_locks`. The lists for S02 and S03 stay | N5-76, 79 |
| same, `pinned_problems` (261) | New: functions in `public` with owner, `SECURITY DEFINER`, `search_path`, who may execute, who may pass it on. A function that is not in the list is a difference. Today it reads none | N5-80, 81, SEC-33 (b) |
| `tests/security/_s02_checks.py` (92) | `purge_reaches_expired_rows_only`: call the function and compare the number it returns, no direct `DELETE` | N5-76 |
| `tests/security/_db.py` | `APP_UPDATE_COLUMN` (39): `tenant_locks` instead of `tenants`. `S01_MINIMUM_TENANT_TABLES` (29): add `tenant_locks` | N5-72 |
| `tests/security/_rows.py` (187, 206) | Factory and parents for `tenant_locks`; a missing factory is an error there | N5-72 |
| `tests/revenueos_testlib.py` (64, 68) | `tenant_locks` in the table map and in `WRITE_TABLES`: a rejected request must leave no row there | none, keeps the old promise |

### 1.2 `tests/security`

| File | What changes | Case |
|---|---|---|
| `test_s02_purge.py` | Direct `DELETE` without `WHERE` is 42501 now; add it, and `LOCK TABLE` in every mode, to the refused statements (75). Expired keys go only through the function, also while tenant A is set. Case `row_security = off` (91): both ways, and look at what the function really answers | N5-76 |
| `test_db_roles.py` (225) | Nobody has `DELETE`, `TRUNCATE`, `TRIGGER` or `REFERENCES` any more: the set is empty. Add who may execute the three functions | N5-76, 77 |
| `test_rls.py` (212) | The list of permitted `SECURITY DEFINER` functions is empty today. It gets exactly the three of B1b, by name | N5-75 |
| `test_rls.py` (83, 328) | Text on `tenants`; tables without `INSERT` for the app login: `tenants` and `tenant_locks` | N5-72 |
| `test_s02_relay_role.py` | `OTHER_TABLES` (28): add `tenant_locks`. Number of policies (267), today 48: take it from the reviewed list | N5-72, 79 |
| `test_s03_schema.py` (45) | Name and text say 0005 | N5-80 |
| **New test** | Row locks of every login on `tenants` and `tenant_locks`, and the three inserts within 1 s meanwhile | N5-72, SEC-33 (a) |

### 1.3 `tests/failure_injection`

| File | What changes | Case |
|---|---|---|
| `test_s02_relay_delivery.py` 68; `test_s03_activities.py` 80, 148, 158, 174; `test_s03_monitor.py` 102; `test_s03_processes.py` 80; `test_s04_call.py` 398; `test_s04_gateway.py` 374; `test_s04_money.py` 239 | A superuser changes a tenant's state by SQL. Refused from 0006 on unless the tenant is set: use the new helper. In `test_s03_monitor.py` it is one of several statements in one call | N5-74 |
| `test_s04_gateway.py` 399 | Same, inside its own transaction. Its check "the suspension has started" (403) sees the lock on `tenants`, which comes **before** the queue lock is held. Wait until the queue lock is granted | N5-73, 74 |
| `test_s02_scratch_cluster.py` 165 (clean downgrade) | At 0002 the function must be gone too. "Upgrade and step B work again" becomes the new step | N5-79, 80 |
| same, 195 and 213 (step B refuses) | **Would stay green for the wrong reason:** at 0006 old step B refuses always. Test the changed policies on `s02` (0003). Add: old step B at 0006 and new step at 0005 refuse and give nothing | N5-80 |
| same, 329 (policies removed) | With the `WHERE` in the function a missing limit is not visible through it. Test with a direct `DELETE` as the owner | N5-76 |
| `test_s02_processes.py` 197 to 206 | The policies are put back `TO revenueos_owner`. New faults: `EXECUTE` missing; `DELETE` given back | N5-76, 80 |
| same, 326 | Waits for a query `DELETE FROM goal_requests%`. The session's query is now the call of the function | N5-76 |
| `test_s03_schema.py` 33, 145, 148, 366, 388 | `tenant_locks` in `TABLES`, and in the sets of tables that an older schema does not have | N5-72, 79 |
| same, 136 (clean downgrade) | A downgrade does not give `DELETE` back, only old step B does. Run `step-b` before comparing with `S02_GRANTS` | N5-79 |
| same, 381 (older roles) | `old <= live_policies` is no longer true: the two clean-up policies change their role. Name exactly these two | N5-79 |
| `test_s04_schema.py` 38 to 40 | `tenant_locks` in `TABLES` | N5-72 |
| same, 206 to 230 (`_hidden_ways`) | Expects no function and no trigger. Now exactly three functions and two triggers | N5-75, 78 |
| same, 171 (changes are named) | Add: `GRANT EXECUTE` on the clean-up function to another login. Both comparisons must name it | N5-80 |
| same, 662 (`effect_lock`) | The lock is on `tenant_locks` now. On `tenants` every column and every row lock is refused. The suspension in it needs the tenant set | N5-72, 74 |
| same, 835 (up and down) | Line 845 reads `effect_lock` from `tenants`. Run `step-b` before comparing with `S03_GRANTS` | N5-79 |
| `test_s04_suspension.py` 216 to 226 | Count locks on `tenant_locks` as well. A command is at its `UPDATE` before the trigger has the queue lock | N5-73 |
| same, 270 (control "command") | **No longer shows what it says:** without its own queue lock the command still gets it from the trigger. Switch the trigger off as well; then the command does not wait at all, so the control must look for an effect that is open across the commit | N5-73, planted fault |
| same, 370 (`held = row`) | The effect now holds a row of `tenant_locks`. The message must still name it; see 3, point 2 | N5-73 |
| **New test** | 30 rounds each: command, SQL by hand, seed, with 5 effects running, and the planted faults. Also the command and SQL by hand at the same moment, with a barrier between the command's queue lock and its `UPDATE`, in four runs: before and after `deadlock_timeout`, with and without a running effect. Exactly one ends with 40P01, and its transaction has stored nothing. The command then says `seed_refused:collision` | N5-73, SEC-34 (a), (f) |
| **New test** | An effect holds the queue lock and inserts an event and an audit row. SQL by hand locks the tenant with `SELECT … FOR UPDATE`, then changes its state: both orders, both timings. Exactly one ends with 40P01, perhaps the effect, and has stored nothing. Counter-check with a plain `UPDATE`, the command and the seed: the effect always stores. Planted faults: a unique index that contains `status`; `FOR UPDATE` on `tenants` in the command or the seed | N5-73, SEC-34 (g) |
| **New test** (here or in the persistence tests; the reviewer's list decides) | The same catalogue on three databases, and the faults of the functions. A new function of the owner without a `REVOKE` of its own can be run by no program login and not by PUBLIC | N5-81, SEC-33 (b), (f) |

### 1.4 `tests/ci`

| File | What changes | Case |
|---|---|---|
| `test_s03_source_checks.py` 1065, 1130 to 1152 | `IN_ORDER`: the new step in place of old step B, before S03 and S04. The patterns know only `s02` to `s04` and `before-` or `after-migration` | N5-80 |
| same, 1155 to 1190 | `OWNERS_STEPS`, the list of words (`…CLEANUP_APPROVED`) and the operator scripts that are left out: add S05. New planted fault: a second program calls the new step | N5-80 |
| same, 265 | Cases for writing to `tenant_locks`. `UPDATE tenants` stays red | none, keeps the old rule |
| `test_upgrade_local.py` | The stand-ins give 0005 and know no new step (45 to 60). Newest is 0006, the unknown one becomes 0007 (162). New word, new step after both migrations, missing right counts as "not done", run broken off, old copy put back | N5-80 |
| `test_ci_test_parts.py` 99, 138 | `AFTER` is three calls of `after-migration`; the first becomes `clean-up-right`. `0005 (head)` | N5-80 |
| `test_local_stack_guard.py` 44, 243 | Old step B stays in the test, its text changes. The same check for the new step belongs to the persistence tests (owner's word) | N5-80 |
| `test_demo_s02.py` 30 | `s05-operator.sh` in `NEEDED` | N5-80 |
| `check_gate_report.py`, `test_gate_report.py` | Exact numbers of tests per file. Only after a real run, and the security reviewer reads them | gate |
| `tests/README.md` | Lines on the clean-up (67, 288) | none |

**Searched, no change found:** `tests/acceptance`, `tests/contract`, `tests/perf`, `tests/throwaway`, `create_inspector_role.sh`, `create_probe_roles.sh`, `qa_gate_env.sh`. `test_s02_relay_crash.py`, `test_s03_kill.py` and `test_tenant_status.py` use the real programs only.

## 2. Test files of others that change too (not QA)

| File | What changes |
|---|---|
| `tests/ci/{check_migrations,test_check_migrations_reviewed,check_shared_rows,test_shared_rows}.py` | B1b, as in §19.1 |
| `tests/ci/check_one_writer.py` (12, 212) | B1b, before B1's rule for the nine tables: text on `effect_lock`, rule for `tenant_locks` |
| `packages/persistence/tests/`: `stack_testkit`, `test_s02_roles_db`, `test_s03_monitor_db`, `test_s04_agent_db`, `test_migrations_db`, `test_effect_guard_db`, `test_seed_db`, `test_schema_contract` | B1b: old step B, `purge_granted`, `effect_lock`, `FOR SHARE` on `tenants`, revision |
| `apps/workers/tests/{workers_testkit,test_workers_db}.py` | B1b: list of stages (70), direct `DELETE` (603), policy (548) |
| `apps/api/tests/test_readiness_db.py` (28, 45, 46, 61, 69) | B1b: 0005 becomes 0006, the unknown revision becomes 0007. Goes with `SUPPORTED_SCHEMA_REVISIONS` in `store.py` |
| `packages/persistence/tests/test_goal_writes_db.py` (52) | B1b: deletes a tenant; delete its row in `tenant_locks` too |
| The other tests in `apps/api` and `packages/{agents,orchestrator,policy,usage}` | Nothing expected. I have now read all their state changes and new tenants, also in `agents`: each runs as the owner with the tenant set. If one turns red because of 0006, B1b changes it and names the file |

**Emptying tables:** `TRUNCATE tenants CASCADE` does not reach `tenant_locks`, because no foreign key connects them. The next insert of the same tenant then fails on a duplicate key. B1b adds `tenant_locks` in `workers_testkit.py:73` and `test_effect_guard_db.py:34`.

## 3. Found while searching, now decided and in the design (v0.4.5): for B1b, not for QA

1. **The app login's `SELECT` on `alembic_version` comes only from the default rights.** Migration 0001 takes `INSERT` and `UPDATE` away and never grants `SELECT` (line 182). §8.6 no. 6 says the script for a new database no longer sets the default. Then a new database lacks this right, and the comparison of the catalogue is red. **Decided:** that script stays as it is, 0006 alone takes the default away, and 0006 gives this `SELECT` by name (§8.6 no. 6, N5-81).
2. `who_holds` in `advisory_locks.py` looks for row locks on `tenants`. It must look at `tenant_locks` too, or a command that gives up names nobody (§8.6 no. 2).
3. `ADVISORY_RIGHTS` in `role_catalog.py` (427) derives the right to the shared queue lock from the grant on `tenants.effect_lock`. That grant goes; it follows `tenant_locks` (§8.6 no. 2).
4. The command and the seed keep taking the queue lock themselves, before their `UPDATE` (§8.6 no. 3). The tests in 1.3 rest on it.
