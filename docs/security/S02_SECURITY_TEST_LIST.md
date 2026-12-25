# Revenue OS: S02 Security Test List (acceptance criteria), v1

| Field | Value |
|---|---|
| Document | `docs/security/S02_SECURITY_TEST_LIST.md` |
| Version | **v1**, written 2026-12-25, before any S02 product code (D-07, D-41; conditions M5 of `docs/evidence/S02_SECURITY_REVIEW.md` §3.4 and M6 of §4.4). |
| Author | Security Reviewer (D-07). The author writes and later verifies this list and writes **no** implementation or test code. |
| Implementer of these tests | QA agent, under `tests/security/` (and `tests/ci/`, `tests/acceptance/`, `tests/failure_injection/` where a row says so). The S02 feature implementer must not write or change these tests. A row implemented only by an implementer's own test (`apps/*/tests/**`, `packages/*/tests/**`) does **not** count as evidence for it (A-14, as in S01). |
| Status of this document | **Specification.** No row has a test yet. The Status column says whether a test exists, not whether it passes. No row may be reported PASS without the command, commit SHA and raw output in `docs/evidence/S02_GATE.md`. |
| Binding sources | `docs/decisions/S02-ratified.md` (D-26 … D-51) and `docs/decisions/S01-ratified.md` (D-01 … D-25, §8). Findings SR-71 … SR-86 and conditions M1 … M7 in `docs/evidence/S02_SECURITY_REVIEW.md` §3 to §7. Designs: `docs/architecture/S02_COMMAND_CONTRACT.md` ("contract", cases NEG-nn; sha256 `99c252a8…`) and `docs/architecture/S02_DB_RELAY_DESIGN.md` ("DB design", cases N-nn; sha256 `7fab4d72…`). Proposals used as a starting point, not rulings: `docs/roadmap/03_SECURITY.md` §4.1 and §4.2 (mapping in §6.3). |
| Precedence | The ratified records win over the designs, and the designs over the roadmap proposals. Where a row rests on text that does not exist yet, it is marked **DEPENDS** and names that text (§8). |
| Not changed | `docs/security/S01_SECURITY_TEST_LIST.md` is not edited. The S01 rows that S02 must widen are listed in §5 of this file. Their S01 IDs keep their meaning. |

---

## 1. How to use this list

### 1.1 Reading a row

Each row has:
- **ID** (`S02-SEC-nn`, D-41) with markers;
- **what must fail or hold**;
- **level** (§2);
- **setup**;
- **expected result**;
- **proves** (the finding, ruling or condition);
- **status**.

Shared terms (`UNCHANGED`, `AUDIT1`, `B401` …) are defined once in §3. Every negative HTTP row also asserts S01 `NOWRITE` and `NOLEAK`, unless it says otherwise; `NOWRITE` allows the audit record the row names. Every database-role row runs in a transaction that is rolled back, unless the row needs a commit.

**Markers.**
- **GATE**: required for the S02 gate. It also blocks merging any PR that touches the area in its group heading (§7 rule 4).
- **EXIT**: GATE, and the row must be e2e.
- **MUT**: the reviewer runs a mutation in a throwaway database, and the mutation must turn the row red (§7 rule 6).

**Status values.**

| Status | Meaning |
|---|---|
| **TO IMPLEMENT** | QA writes the test. |
| **DEPENDS** (text) | The expected result rests on text that does not exist yet. QA writes the test only after that text exists and this list is re-issued (same ID, §7 rule 3). |
| **BLOCKED** (reason) | Cannot run for the stated reason. Never PASS. In gate mode a BLOCKED test fails (S01 SR-06, unchanged). |
| **DEFERRED** (stage or event) | Not an S02 row. Listed so the obligation is not lost. |

### 1.2 Where S02 rulings change S01 rules

| S01 rule | S02 rule used here |
|---|---|
| D-01: the fingerprint is method + route + body hash | **D-44**: for routes with path parameters, the fingerprint also covers the goal id, under the three rules of SR-72. The `POST /v1/goals` vectors are unchanged. |
| Q-71 order: 413 → 415 → 401 → 403 → 429 → 422 parse → 409 → 422 validation | **D-43**: on the command route only, a second 403 (step 6a) comes after the 422 parse and before the idempotency lookup. The S01 routes are unchanged. |
| The S01 role union: `[business_owner, agent]` may create and read goals | **D-47**: a token with `agent` and a human role is refused on every route. The contract (§3.1) refuses it at step 3, with the 401 of a bad signature and no audit record (design choices, accepted in review §7). |
| "Exactly three" role-named database URLs (S01-ratified §8.2) | **D-27**: new strings are allowed. The owner names each in a dated section **before** migration 0003. |
| The app role's DELETE allowlist is empty (Q-67) | Still empty. **D-37**: a separate purge role holds the only DELETE, on `goal_requests`, granted by an operator step. |
| A-07: only tenant-isolation policies exist | **D-26, D-48**: one relay policy grants access, and the other relay policies only restrict. The purge pair rests on D-37 and the reviewer's approval. All are pinned exactly (S02-SEC-01). |

---

## 2. Verification layers

The layers of `S01_SECURITY_TEST_LIST.md` §2 apply unchanged: **unit**, **contract**, **integration**, **e2e** and **CI**, with the S01 §2.1 definition of e2e. S02 extends e2e as follows:

1. **New processes.** The relay and the purge run as separate OS processes, started by their documented run commands. The purge command is `revenueos-purge` (DB design §5); the relay has a run-once mode (DB design §3.6). In-process calls are not e2e.
2. **Roles observed.** For each new process, the database role is taken from `pg_stat_activity`, as S01-SEC-10 does for the API.
3. **Database-role rows.** Rows that exercise the relay or purge role directly connect with that role's URL (the D-27 names, §3.1). The A-06 and A-07 rows connect with the app URL in the same way. Test code still never opens the migration URL (S01-SEC-18).
4. **Operator steps.** Step A and step B (DB design §1.5) run the way the operator runs them: as superuser over the container's Unix socket, outside the test process, in the order A → migrate → B. A test may call the script, but never connects as the superuser itself.
5. **Destructive rows** (downgrade, dropped policies or constraints, crashes, a stopped database) run only on a throwaway stack, never on the shared local or gate stack (S01 §7 rule 5).

---

## 3. Shared definitions

### 3.1 Roles and connections

| Name | Role | URL variable | Used by |
|---|---|---|---|
| App, Inspector, Owner | as S01 §3.1 | as S01 §3.1 | unchanged |
| Relay | `revenueos_relay` | `REVENUEOS_RELAY_DATABASE_URL` (**DEPENDS**: the owner's D-27 section) | the relay process; the relay rows of §4.1 |
| Purge | `revenueos_purge` | `REVENUEOS_PURGE_DATABASE_URL` (**DEPENDS**: the owner's D-27 section) | the purge command; the purge rows of §4.3 |

Passwords for the two new roles come from the environment. Throwaway and gate stacks generate them for each run. They are never written to the repository (S01-SEC-73).

### 3.2 Synthetic fixtures

- Tenants `T_A`, `T_B`, `T_S` (suspended), `T_R` and `T_X`, as in S01 §3.2.
- From contract §10:
  - goal `g1`: an `accepted` goal of `T_A` at version 1;
  - principals `OWN`, `SUP` and `SEC`: tenant A, one role each (`business_owner`, `enterprise_supervisor`, `security_compliance`);
  - principal `OWN_B`: tenant B, `business_owner`;
  - token `MIX`: tenant A, same `sub` as `OWN`, roles `[business_owner, agent]`;
  - body `E1`: a pause of `g1` at version 1.
- **Fixture goals** in `planning`, `running`, `awaiting_approval`, `blocked`, `paused` (with each interrupted status) and `paused_budget`. Nothing in S02 writes these states (D-33, D-45).
  - **DEPENDS** (mechanism): how fixture rows are written is not designed yet.
  - The mechanism must not let test code open the migration URL, and the reviewer must approve it before its first use (§8 item 3).
- A fresh `Idempotency-Key` and a fresh marker `M` = `sec-s02-<uuid4hex>` for each test.

### 3.3 Shared assertions

| Name | Meaning |
|---|---|
| **UNCHANGED(g)** | Through the inspector: the goal row of `g` is byte-equal before and after. There is no new `domain_events`, `outbox_events` or `goal_requests` row for `g` or for the key. |
| **AUDIT1(t, reason)** | Exactly one new `audit_log` row, in tenant `t`, with that reason from the fixed list (contract §6.3). No new row in any other tenant. |
| **NOAUDIT** | No new `audit_log` row in any tenant. |
| **B401** | `SAME_BODY` (S01 §3.3) with the 401 of a bad signature on the same route. |
| **ONE_EVENT(g, v)** | Exactly one new event for `g`, at `aggregate_version = v`, in both `domain_events` and `outbox_events`, with equal envelope columns. |
| **PINNED** | The catalog equals the reviewed list exactly. The list is DB design §1.2, §1.4 and §2.2: every policy (name, table, role, command, permissive or restrictive, exact `USING` and `WITH CHECK` text); every table **and column** grant of the app, relay and purge roles, read from `information_schema`, never from `has_table_privilege` alone (SR-81); the two receipt constraints, present and validated (SR-86); and the role attributes, memberships and owned objects. |

---

## 4. Test list

### 4.1 Relay role (D-26, D-48, D-49, SR-84). **GATE: blocks every PR that adds or changes migration 0003, a role, a policy, a receipt constraint or the relay.** Target `tests/security/test_s02_relay_role.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-01** EXIT MUT | The catalog is exactly the reviewed one | integration; e2e in the harness | Migrated from blank, steps A and B run; inspector. Mutations, on a throwaway database: one extra column grant to the relay; `GRANT SELECT ON goals` to the relay; one purge policy dropped; the text of one policy changed; an extra permissive `USING (true)` policy; `outbox_events_receipt_fk` dropped | PINNED holds (relay SELECT on 15 columns and UPDATE on 9). Each mutation fails the test, and the failure names the role, table, column, policy or constraint | D-26 "documented and audited"; D-48; SR-78 (a); SR-81; SR-86; N-16 | TO IMPLEMENT |
| **S02-SEC-02** EXIT | The relay cannot read business data | integration; e2e in the harness | Relay URL; rows of `T_A`, `T_B` and `T_S` in every table; no context, and `app.tenant_id` = `T_A` | SELECT on `goals`, `goal_requests`, `tenants`, `audit_log`, `domain_events`, `consumer_inbox` and `alembic_version`: 42501. SELECT of `payload`, `event_type`, `event_version`, `actor_type`, `actor_id`, `correlation_id`, `causation_id`, `trace_id` or `*`; a `WHERE` on `payload`; `UPDATE … RETURNING payload`: 42501. `SET row_security = off` and then SELECT: 42501 | D-26; N-01, N-02, N-05 | TO IMPLEMENT |
| **S02-SEC-03** EXIT | The relay writes only its 9 delivery columns, and cannot escalate | integration; e2e in the harness | As in 02 | UPDATE of any column outside the 9 (`tenant_id`, `id`, `aggregate_id`, `occurred_at`, `payload`, `event_type` …): 42501. INSERT, DELETE and TRUNCATE on `outbox_events`: 42501. CREATE TABLE, TEMP TABLE and FUNCTION: 42501. `SET ROLE` to app, owner or purge, and `SET SESSION AUTHORIZATION`: 42501. Row counts are unchanged | D-26; N-03, N-04 | TO IMPLEMENT |
| **S02-SEC-04** EXIT MUT | The relay reaches unpublished rows only, and cannot backdate | integration; e2e in the harness | One committed, published row of `T_A`; relay with no context and with context `T_A`. Mutation: drop `outbox_events_relay_limit` | Published row: 0 rows visible in both cases; un-publishing it gives rowcount 0. Publishing with `now() - 1 day` or `now() + 1 day`: 42501. Under the mutation, the context case fails (finding F1) | D-26; D-48; N-06, N-07, N-15 | TO IMPLEMENT |
| **S02-SEC-05** EXIT MUT | Nobody releases a quarantined event | integration; e2e in the harness | One quarantined row and its later version; relay with no context and with context; app role in context. Mutation: drop `outbox_events_relay_no_release` | Relay: release, publish, reset `attempts` and change `quarantine_reason` each give rowcount 0; the row stays visible, and the claim keeps holding its later version. Controls on a waiting row (publish with receipt, fail with backoff): rowcount 1. App role UPDATE: 42501. Under the mutation, release succeeds, and the test detects it | **D-49**; SR-79; N-43 | TO IMPLEMENT |
| **S02-SEC-06** EXIT MUT | The relay cannot mark an event published without a committed inbox row of the same tenant | integration; e2e in the harness | One waiting event `eA` of `T_A`, one `eB` of `T_B`; relay with no context, with context `T_A` and with context `T_B`. Mutation: drop both receipt constraints | Publish without a receipt: 23514. A receipt on a row that stays unpublished: 23514. A receipt naming `delivery_probe` with no inbox row, an unknown consumer, or a wrongly cased name: 23503. With the inbox row inserted but not committed: 23503. With only `T_B`'s inbox row for `eB`: 23503. App role in context `T_B` inserting an inbox row for `eA`: 23503. After the app role commits the inbox row for `eA` in `T_A`: rowcount 1. The relay's SELECT on `consumer_inbox`: still 42501; the 23503 detail shows no key values. Under the mutation the suppression succeeds, and the relay's startup check refuses (N-49) | **SR-84**; SR-78 (c); D-26; N-42, N-49 | TO IMPLEMENT |
| **S02-SEC-07** | The leftover catalog visibility is exactly what was recorded | integration | Relay and purge URLs | Visible: per-table row estimates (`pg_stat_user_tables`, `reltuples`, `EXPLAIN`) and `pg_policies`. Not visible: `pg_stats` rows of tenant tables (0 rows) and other roles' query text in `pg_stat_activity`. A CHECK violation gives no `Failing row` detail. A user predicate cannot raise an error before the RLS qualifiers run | SR-82 (records the residual, so that any change is noticed) | TO IMPLEMENT |

### 4.2 App role after 0003 (D-30, D-32, M7, Q-73). **GATE** (same scope as §4.1). Target `tests/security/test_s02_app_role.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-08** EXIT | Goal UPDATE goes through the policy, and only on the five columns | integration; e2e in the harness | App URL; context `T_A`; no context | `UPDATE goals SET status = status` on a `T_B` goal in context `T_A`, and on any goal with no context: rowcount 0, no error (the policy path, Q-73). UPDATE of `tenant_id`, `original_intent`, `goal_spec`, the budget, `deadline`, `industry_pack` or `created_at`: 42501. Moving a goal to `T_B`: 42501 | Q-73; DB design §1.2 note 1; N-08, N-09 | TO IMPLEMENT |
| **S02-SEC-09** EXIT | Ledger, queue, inbox, keys and audit are append-only for the app | integration; e2e in the harness | App URL, context `T_A` | UPDATE, DELETE and TRUNCATE on `outbox_events`, `domain_events`, `consumer_inbox`, `audit_log` and `goal_requests`: 42501. INSERT of an outbox row with `published_at`, `quarantined_at` or `delivered_by` set: 42501. SELECT on `audit_log`: 42501 | D-30; D-32; OQ-3; N-10, N-11 | TO IMPLEMENT |
| **S02-SEC-10** EXIT | Audit and inbox rows cannot cross tenants | integration; e2e in the harness | App URL | Audit INSERT for `T_B` in context `T_A`, and with no context: 42501. Audit INSERT in a suspended tenant's own context: 1 row. `INSERT … RETURNING` on `audit_log`: 42501, so the API must not use it. Inbox INSERT naming `T_B`'s event in context `T_A`: 23503 | D-32; M7; SR-81 (the positive tests for the `audit_log` exception); N-12 | TO IMPLEMENT |

### 4.3 Purge role and operator steps (D-37, SR-77). **GATE: blocks every PR that touches the purge, step A, step B or the 0003 downgrade.** Target `tests/security/test_s02_purge.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-11** EXIT MUT | The purge deletes expired keys only, and reads nothing | integration; e2e in the harness | Expired and live keys of `T_A` and `T_B`, expired by construction and never by changing a host clock. Purge URL, with no context and with context `T_A`. Mutation: drop `goal_requests_purge_limit` | `DELETE FROM goal_requests` removes only the expired keys, in both cases. With a `WHERE`, with `RETURNING`, or `SELECT 1`: 42501. DELETE on any other table, and UPDATE or TRUNCATE on `goal_requests`: 42501. A second connection is refused. Under the mutation, context `T_A` also deletes live keys, and the test detects it | D-37; Q-74 (purge part, approved in review §4.1); N-13, N-14, N-15 | TO IMPLEMENT |
| **S02-SEC-12** EXIT | No order of steps leaves the purge role able to delete live keys | integration (throwaway stack) | (a) Downgrade 0003. (b) Step B before 0003. (c) Step B with one purge policy altered. (d) Step A after the grant was put back by hand. (e) The purge command started with a policy missing or altered | (a) The purge role has no DELETE; the purge deletes 0 rows (42501), with and without a context; no role-bound policy is left. (b), (c) Refused, and no grant is made. (d) Refused. (e) Refuses to start, with one line and no value shown | **SR-77**; N-41, N-44 | TO IMPLEMENT |
| **S02-SEC-13** | A purge never breaks a live key | e2e | API and `revenueos-purge` run commands. Key K1 expired by construction, key K2 live, both from accepted requests | After a purge run, a repeat with K2 replays (202 or 200) and creates no second goal. A repeat with K1 is evaluated as new; for a command, it gets `version_conflict`. The purge prints one line with a count and no ids | D-01; D-23; D-37; contract §1.3 rule 5 | TO IMPLEMENT |

### 4.4 Migration, schema guards and startup (D-27, D-30, D-49, D-51). Targets as named

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-14** GATE | Migration 0003 fails closed and leaves nothing behind | integration (throwaway stack) | Blank database; then S01 rows of two tenants; then one S01 row that is already published | Without step A: fails, still at 0002. Without the copy policies: fails, still at 0002. With one published S01 row: stops with 23514 and invents no receipt. With step A: ledger equals outbox row for row, and no `m0003` policy or column is left | D-30; OQ-5; SR-84; N-18, N-19, N-46 | TO IMPLEMENT |
| **S02-SEC-15** GATE | The downgrade refuses whenever it would lose a record or release a quarantine | integration (throwaway stack) | One case at a time: an audit row; an inbox row only; a quarantined event only; a goal that left `accepted`; a stored command key. Then none of them | Each case is refused, and the database stays at 0003. With none: back to 0002, with the purge DELETE revoked, no relay column grant, no role-bound policy and no `delivered_by`. Upgrading again and running step B works | D-49 (no release through downgrade and upgrade); D-32; SR-77; N-47 | TO IMPLEMENT |
| **S02-SEC-16** GATE | The schema refuses inconsistent rows | integration | As the app role in context where the app has the grant; otherwise on a throwaway database | Outbox row without a ledger row: 23503. Two events with the same goal and version: 23505. `paused` without an interrupted status, `cancelled` with one, `blocked` with `blocked`: 23514. A lease without a token, a row both published and quarantined, a sentence as `last_error_code`: 23514. An applied audit row without an event, a refused audit row without a reason: 23514. `goal_requests.response_status` outside {200, 202}: 23514 | D-30; D-32; M1 (status CHECK); N-20 … N-23, N-26 | TO IMPLEMENT |
| **S02-SEC-17** GATE | Every state change has its event, and no global sequence exists | e2e | A random mix of commands over several goals of `T_A` and `T_B` | For every goal, `row_version` equals its highest event version, and the versions run 1 … n without gaps. Each outbox row equals its ledger row in every envelope column. `public` has 0 sequences | Review §3.6 point 7; D-19; N-24, N-25; NEG-42 | TO IMPLEMENT |
| **S02-SEC-18** | The S01 API fails closed on schema 0003 | integration | The 0.3.2 API's write shape on 0003 | 23503, and nothing is stored | **D-51** (accepted only while everything is local) | TO IMPLEMENT |
| **S02-SEC-19** EXIT | Each process starts only with its own role, its own string and a sound schema | integration (boot matrix) | API with the relay or purge string present; relay with the migration, inspector or purge string; relay with the app role in its own string; purge with any other string; each new process with one extra grant or a forbidden attribute (BYPASSRLS, a membership, ownership); relay with a receipt constraint missing or not validated; relay with zero or two subscribed consumers; relay with settings that break the lease rule | Each refuses: exit 3, one stderr line naming the check, no value echoed, no work started. `env.py` runs `assert_privilege_target_safe` for the relay and purge role names | D-27; SR-84; DB design §1.5, §1.6, §2.9; N-17, N-37, N-48, N-49 | **DEPENDS** (the owner's D-27 section) |
| **S02-SEC-20** | Exactly the ruled set of database URL names | CI + integration | Repository scan and boot matrix | The three S01 names, plus exactly the names in the owner's D-27 section; no aliases; each process reads only its own | D-27; widens S01-SEC-86 | **DEPENDS** (the owner's D-27 section) |

### 4.5 Command authorization (D-35, D-43, D-47). **GATE: blocks every PR that touches authentication, capabilities or the command route.** Target `tests/security/test_s02_authz.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-21** EXIT | The command capability matrix, exactly | e2e | Single-role tenant A tokens (each role of contract §3, `[]`, `["superadmin"]`); each command; on `g1` and on an unknown id | Exactly contract §3. Pause and cancel are allowed for `business_owner`, `enterprise_supervisor` and `security_compliance`; resume for `business_owner` only; everything else is 403 `forbidden`. The 403 bodies are identical for existing and unknown goals; UNCHANGED; the refusal reason is audited in tenant A | D-35; D-36; NEG-25, NEG-26 | TO IMPLEMENT |
| **S02-SEC-22** EXIT | The second permission check sits after the parse and before the key lookup | e2e | `SUP`; `OWN`, then the same `sub` as `SUP` | `SUP` resume with version `1.0`: 422 `body_invalid` (the parse comes first). `SUP` resume with another principal's key: 403 (before the 409). `SUP` sends `{"command":"resume"}` only: 403 (before the 422 validation). A body with two `command` members (`pause`, then `resume`): 422 `body_invalid`, and 6a is never reached. `OWN` resumes a fixture goal (200); the same `sub` replays as `SUP`: 403, never the stored 200. `SUP` resumes a `running` goal, an unknown goal and a `T_B` goal: three 403s, identical except `request_id`, each `step_up_unavailable` and audited in tenant A | **D-43**; D-35; NEG-29, NEG-31 … NEG-33, NEG-51, NEG-52 | TO IMPLEMENT |
| **S02-SEC-23** EXIT | A token with `agent` and a human role is refused on every route | e2e | `MIX`; `agent` with each human role (`business_owner`, `enterprise_supervisor`, `security_compliance`, `platform_sre`), with all four, in both orders, repeated, and with an unknown role added. Routes: `POST /v1/goals`, `GET /v1/goals/{id}`, the command route and the event read, on own, `T_B` and unknown ids. Then `OWN`'s stored key and body | B401 every time; never a stored 202 or 200; NOWRITE; NOAUDIT; `auth_reason = agent_with_human_role` in the access log only, with no tenant, principal or role name. Controls: `[agent]` and `[agent, superadmin]` get 403; `[business_owner, enterprise_supervisor]` is unaffected, except that resume stays 403. Order: 405, 413 and 415 still come first, and the token is not read for them | **D-47** (changes S01); SR-76; NEG-53, NEG-60 … NEG-66 | TO IMPLEMENT |
| **S02-SEC-24** | Every role is classified as human or agent | unit (QA's test of the documented constant) | A test copy of `ROLE_CAPABILITIES` with one unclassified role | The classification test fails and names the role | D-47; NEG-67 | TO IMPLEMENT |
| **S02-SEC-25** EXIT | A suspended tenant cannot command or replay | e2e | An applied command in `T_R`; suspend `T_R`; replay it; send a new command; read events | 403 before any idempotency lookup, never the stored 200; AUDIT1(`T_R`, `tenant_not_active`); the audit write succeeds for the suspended tenant | The D-04 property, kept by D-43; NEG-28 | TO IMPLEMENT |

### 4.6 Command idempotency (D-01, D-44, SR-72, M1). **GATE** (same scope as §4.5). Target `tests/security/test_s02_idempotency.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-26** EXIT | A key is bound to one goal | e2e + unit | E1 on `g1`; then E1's key and body on another goal of `T_A`; then E1's key and body with the path id in upper case | Second goal: 409 `idempotency_key_conflict`, never `g1`'s 200; the second goal is UNCHANGED. Upper case: a replay, the same 200, one event. Unit: both spellings give the contract §1.3 vector; a missing, extra or misnamed `path` key raises `ValueError`; every S01 golden vector is unchanged | **D-44**; SR-72 rules 1 and 3; NEG-10, NEG-56 | TO IMPLEMENT |
| **S02-SEC-27** | A non-UUID path never reaches the fingerprint | e2e | Path `not-a-uuid` with an unused key; then with a used key | 422, then 409; the audit `goal_id` is null in both | SR-72 rule 2; NEG-07 | TO IMPLEMENT |
| **S02-SEC-28** EXIT | One key space for both routes, compared before any stored body is parsed | e2e | A key stored by a command, sent to `POST /v1/goals`; and the reverse | 409 both ways, never 500; no audit record for the `POST /v1/goals` case | **M1**; contract §1.3 rule 1; NEG-13 | TO IMPLEMENT |
| **S02-SEC-29** | Replay, conflict and refusal rules | e2e | (1) E1 twice. (2) E1, a cancel with a new key, then E1 again. (3) The same key with another body, and with another principal. (4) A stale-version refusal, then the same key with the right version. (5) The same key value in `T_A` and `T_B`. (6) 20 concurrent identical requests | (1) Equal 200s and ONE_EVENT. (2) The stored `paused` answer, while the goal stays `cancelled`. (3) Two 409 bodies, identical except `request_id`. (4) 409, then 200: a refusal reserves nothing. (5) Two independent 200s. (6) 20 equal 200s, one event, one audit record | D-01; D-09; NEG-08, NEG-09, NEG-11, NEG-12, NEG-14, NEG-55 | TO IMPLEMENT |

### 4.7 States and versions (D-28, D-33, D-34, D-45, D-46). **GATE** (same scope as §4.5). Target `tests/security/test_s02_transitions.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-30** EXIT | The 30-cell state table, with the version check first | e2e (real states) + integration (fixture states) | Each status × each command, with a current, a one-too-low and a one-too-high version | Exactly contract §2.1. Refused cells: 409 `invalid_transition`, UNCHANGED, the §6.3 reason. Stale versions: 409 `version_conflict` in every cell, including the two *no change* cells and the closed goals. *No change* cells: 200, `event_id` null, version unchanged, one audit record. Resume of `running`: refused (D-46, the owner's words). Resume of `planning`: refused (D-46, design default) | D-34; **D-46**; NEG-15, NEG-16, NEG-36 | TO IMPLEMENT (fixture part **DEPENDS** on the mechanism, §3.2) |
| **S02-SEC-31** GATE | Resume follows the stored interrupted status only | e2e (`g1`) + integration (fixture goals) | Pause `g1`, then resume. Fixture goals paused from `awaiting_approval`, `blocked`, `planning` and `running`. A pause of a paused goal, then a resume. A stored status that is missing, `failed`, `cancelled` or `Planning` (contract package or throwaway database) | `g1`: 409 `interrupted_status_not_resumable`, then cancel gives 200. `awaiting_approval` and `blocked`: refused. `planning` and `running`: 200, back to that state. A double pause keeps the first stored status. Corrupt values: 409 `invalid_previous_state` with an alert, and the status stays `paused`; cancel gives 200 with an alert | D-28; **D-45** (resume success on fixture goals only); Q-164 default; NEG-17 … NEG-20 | **DEPENDS** (fixture mechanism, §3.2) |
| **S02-SEC-32** | `paused_budget` exits use database time | integration (fixture rows) | Pause; resume at 1 and at 7 days; resume and cancel with a corrupt stored status; cancel at 1 and at 8 days; the API host clock moved | Pause and resume: 409 with the contract reasons. Cancel: 200, with an alert in the corrupt case. Moving the host clock changes nothing | S01-ratified §8.5; NEG-21, NEG-22 | **DEPENDS** (fixture mechanism) |
| **S02-SEC-33** | Concurrent commands have one winner | e2e | 20 concurrent pauses with different keys at version 1; a pause and a cancel at the same time | One 200, the rest `version_conflict`; version 2; one event; no 5xx | D-34; contract §2.3 rule 8; NEG-23, NEG-24 | TO IMPLEMENT |
| **S02-SEC-34** | Client authority is ignored | e2e | The body plus `tenant_id`, `status`, `actor_type`, `previous_state` or `note`; `command` = `Pause`, `stop`, `1` or `null`; bad versions; a bad `reason_code` | 422; the field's name and value appear in no response, audit record or log; the `actor_type` of every applied command is `human` | D-34 (`reason_code` list); NEG-01 … NEG-05 | TO IMPLEMENT |
| **S02-SEC-35** | No goal changes state by itself | e2e | Run the relay until it is empty, over goals of every reachable status | Every goal row is unchanged; the consumer writes inbox rows only | **D-33** | TO IMPLEMENT |

### 4.8 Tenant isolation on the new routes (A-01, D-19, D-31). **GATE, EXIT.** Target `tests/security/test_s02_tenant.py`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-36** EXIT | A cross-tenant command looks like an unknown goal | e2e | `OWN_B` commands `g1`; `OWN_B` commands a random UUID | Identical 404s (status, code, message, headers, `details`); `g1` UNCHANGED; AUDIT1(`T_B`, `goal_not_found`) each time, nothing in `T_A` | A-01; contract §4.3; NEG-27 | TO IMPLEMENT |
| **S02-SEC-37** EXIT | The event read and its cursor leak nothing across goals or tenants | e2e + test-only decode | `OWN_B` reads `g1`'s events. Goal 1's cursor sent for goal 2, for a `T_B` goal and for an unknown goal. A forged cursor for position 999. Decoded cursors of a `T_A` goal and a `T_B` goal at the same position | `OWN_B`: the 404 of an unknown goal. The three mismatch cases: the same 422. Forged cursor: 422 on the caller's own goal; for a `T_B` goal, the 404 of an unknown goal. Each cursor holds only the format version, the goal id and the per-goal position, and the two differ only in the goal id. No item carries a tenant id, principal id, correlation id or request id | D-19; D-31; NEG-45 … NEG-47, NEG-50, NEG-54 | TO IMPLEMENT |
| **S02-SEC-38** EXIT | Interleaved tenants on the new routes never see each other | **e2e** | The S01-SEC-08 set-up (pool size 1, one API instance), with commands and event reads of `T_A` and `T_B` interleaved, and the relay running | Each response holds only its own tenant's data. Widens S01-SEC-08 | A-07; A-01 | TO IMPLEMENT |
| **S02-SEC-39** | Event read inputs and paging | e2e | `limit` = `0`, `101`, `-1`, `+5`, `05`, `1.0`, empty or repeated; an unknown parameter; bad cursors (empty, 129 characters, `=`, random text, one character changed); paging with `limit=1` while commands commit; the relay stopped | 422, and the value is not repeated. No event is missed or repeated. With the relay stopped, the event is still readable | D-31; NEG-43, NEG-44, NEG-48, NEG-49 | TO IMPLEMENT |

### 4.9 Error precedence on the new routes (Q-71, D-43, M2). Target `tests/acceptance/test_error_precedence.py` (extended)

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-40** GATE | The command order is the ratified order plus four inserted steps | contract + e2e | `COMMAND_CHECK_ORDER` and `ERROR_CHECK_ORDER`; one request per adjacent pair (NEG-31 … NEG-36); a wrong method on both new routes | The contract test derives `COMMAND_CHECK_ORDER` from `ERROR_CHECK_ORDER`, with only 6a, 9, 10 and 11 inserted. For each pair, the first check wins and the answer has one code. `GET …/commands`: 405 with `Allow: POST`; `POST …/events`: 405 with `Allow: GET`; no body byte is read. The three S01 tests that pin the code set are widened to both constants, not weakened | **M2**; D-43; NEG-31 … NEG-37 | TO IMPLEMENT |

### 4.10 Audit records (D-32, D-36, SR-75). **GATE: blocks every PR that writes or changes audit records.** Targets `tests/security/test_s02_audit.py` and `tests/failure_injection/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-41** EXIT | Goal change, events, key and audit commit together or not at all | e2e (throwaway stack, fault hook) | A fault after the goal update, after the event insert, and after the audit insert (before commit) | 503 `dependency_unavailable` with `Retry-After` each time. Goal, both events, key and audit are all absent. A retry with the same key gives 200 | **D-32**; S01 SR-05 pattern; NEG-38 | TO IMPLEMENT |
| **S02-SEC-42** EXIT | A refusal is audited in its own transaction, or the caller gets 503 | e2e (fault hook) | A fault in the audit write of a refused command | 503, not the 409; UNCHANGED; the failure is counted in a metric, without request content | D-36; contract §6.1 and §12 item 3; NEG-39 | TO IMPLEMENT |
| **S02-SEC-43** | Which refusals are audited | e2e | On the command route: 404 route, 405, 413, 415, and 401 (no token, bad signature, unknown tenant, `MIX`). Then one 429, forced by the test-profile hook (S01-SEC-88 pattern) | NOAUDIT for the first group; exactly one `rate_limited` record for the 429 | D-36; D-47; contract §6.4; SR-75; NEG-30, NEG-57 | TO IMPLEMENT |
| **S02-SEC-44** | Audit and event records stay small and carry no free text | e2e | Marker `M` in the token, the key, an unknown field and the goal's intent. Bodies near 64 KiB with long unknown fields, a long `reason_code` and a long `command`. Applied and refused commands | No `M` in any event, audit record or log. Every audit record is within one fixed size limit, whatever the request size. Values that failed validation are stored as `null`. Reasons come from the fixed list | D-34; D-36; contract §6.2; NEG-40, NEG-58 | TO IMPLEMENT |

### 4.11 Relay delivery and event integrity (D-29, D-33, D-49, D-50, SR-71, SR-78, SR-84, SR-85, M3). **GATE: blocks every PR that touches the relay, the dispatcher or a consumer.** Targets `tests/security/test_s02_relay.py`; the crash rows in `tests/failure_injection/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-45** EXIT | The relay delivers the committed event unchanged | e2e | A committed fixture event whose payload has an unknown field, a large integer and a decimal string | At the consumer boundary, the payload text equals `payload::text` of the committed row. The unknown field is dropped only inside the consumer, and counted once in a metric without names or values | **SR-71**; **M3**; D-29; NEG-59, N-40 | TO IMPLEMENT |
| **S02-SEC-46** GATE | Consumers accept unknown fields in the payload only | contract + e2e | Rows T1 … T8 of contract §8 | As the table. T1 and T2 are accepted with the field dropped; T2 uses the envelope's tenant, and no row of the other tenant is read or written. T3 … T8 are rejected | **D-29**; NEG-41 | TO IMPLEMENT |
| **S02-SEC-47** GATE | The dispatcher reads the event again under the tenant policy | e2e | A `(tenant_id, event_id)` pair that does not match; an event of an unknown type; an event whose tenant does not match its goal | Rejected and quarantined at once, with an alert; no inbox row; no change in either tenant | D-26 (the relay passes ids only); N-35; roadmap S02-SEC-08 | TO IMPLEMENT |
| **S02-SEC-48** GATE MUT | Claim, lease and acknowledgement are exact | integration + e2e | Four claimers over 200 rounds. Acknowledge with a wrong token, an expired one and a superseded one, and twice. A failure recorded with an old token. Versions 1 and 2 waiting. 12 events of A, then 2 of B, with `per_tenant` 3. An event that always fails. A consumer that reports success without an inbox row. Mutation: remove the repeated conditions from the claim | One winner in every round. Rowcount 0 for every bad token. Version 2 only after version 1. One batch with 3 of A and 2 of B. The always-failing event is quarantined at the limit, its later version is held, and other tenants are still delivered. The false success gives `receipt_missing`: not published, delivered again after the lease. Under the mutation, some round has more than one winner, and the test detects it | DB design §3.3 … §3.5; SR-84; N-27 … N-34, N-50 | TO IMPLEMENT |
| **S02-SEC-49** GATE | Crashes lose no event and duplicate no effect | e2e (throwaway stack) | Kill points K1 … K14 of DB design §4, with the relay in run-once mode; four relays during writes, with a 20 ms lease | Every event is published with a receipt. The inbox holds no event that was not seeded. One effect per event, in version order. Deliveries ≤ attempts. A run-once relay facing a live lease exits 4 and changes nothing | DB design §4; N-32; roadmap S02-SEC-13, -16, -18 | TO IMPLEMENT |
| **S02-SEC-50** GATE | Every relay state change is logged, and the reconciliation still runs | e2e | Relay state changes: acknowledge, fail, quarantine, sweep, missing receipt | One log record per state change, with the event id, the tenant id and the outcome, and no payload. The reconciliation runs at startup and at the end of run-once mode, and alerts on any published row without an inbox row | **SR-78 (b), (c)**; N-45 | TO IMPLEMENT |
| **S02-SEC-51** GATE | A held-back event is found by a check outside the relay | e2e + operator check | The relay (its role, directly) sets `next_attempt_at` to `infinity`, to `now() + 100 years`, and quarantines a waiting event; then the operator check and the inspector check run | Both checks list each held event with its event id and tenant id: every quarantined event, and every event that has waited longer than the set limit. The limit is a set value, derived from DB design §3.1 (§7.4 of the review). If the schema bound of review §7.4 is adopted: the two far-future values give 42501, and a wait up to `backoff_cap` gives rowcount 1 | **SR-85**; N-51 | **DEPENDS** (the limit value and the bound decision, in the DB design) |
| **S02-SEC-52** | Events of a suspended tenant are delivered, and change nothing | e2e | Waiting events of `T_S` | Delivered, with one inbox row each; no goal, audit or other change | **D-50** (S02 only; decided again before S03) | TO IMPLEMENT |
| **S02-SEC-53** | Time comes from the database | integration | The relay host's clock one day wrong; the purge host's clock wrong; rows expiring 1 s ago and in 1 s | The same results as with a correct clock; only the expired row is purged | DB design §3.2, §5; N-36, N-38 | TO IMPLEMENT |

### 4.12 Logs, egress and side doors (A-03, A-04, A-09). Targets `tests/security/test_s02_logging.py` and `tests/security/test_outbound_disabled.py` (extended)

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-54** | Relay and purge logs carry no payload, intent, token or DSN | e2e | Marker `M` in payloads and intents; relay and purge runs with success, failure, rejection and sweep | No `M`, token, DSN or password in any log of the API, relay or purge. The log keys equal the allowlist | A-09; S01-SEC-71 widened; N-39 | **DEPENDS** (the relay's log key allowlist, §8 item 4) |
| **S02-SEC-55** EXIT | The new processes make no outbound connection and open no listener | e2e + CI | Relay and purge runs under the S01 egress check; a socket check during the run; a route-set check | Only PostgreSQL connections; no listening socket. The API's route set equals contract 0.4.0: four routes plus health | A-03; S01-SEC-58 widened; roadmap S02-SEC-12, -32 | TO IMPLEMENT |

### 4.13 CI (SR-80, SR-86). Targets in `tests/ci/`

| ID | What must fail or hold | Level | Setup | Expected result | Proves | Status |
|---|---|---|---|---|---|---|
| **S02-SEC-56** GATE | The migration scan catches widening | CI with self-test | The probe migration of review §4.2, never applied: `CREATE POLICY … USING (true)` on `goals`; a permissive `USING (true)` policy on `audit_log` for the relay; a table-wide `GRANT UPDATE ON goals` to the app; `GRANT SELECT ON audit_log` to the relay; `ALTER POLICY goals_tenant_isolation … USING (true)`; `DROP POLICY goal_requests_purge_limit`. Added for SR-86: `DROP CONSTRAINT outbox_events_receipt_fk` and `DROP CONSTRAINT outbox_events_published_needs_receipt` | 8 findings, and 0 on the 0003 tree. The policy allowlist is `<table>_tenant_isolation` in the D-05 form, the policies of DB design §1.4, and `m0003_backfill` in 0003 only. Dropping a receipt constraint is allowed only in the 0003 downgrade. The existing catches (`NO FORCE`, `GRANT DELETE`, `BYPASSRLS`, `SECURITY DEFINER`, `probe_`) are unchanged | **SR-80**; **SR-86**; S01-SEC-21 and S01-SEC-83 widened; roadmap S02-SEC-31 | TO IMPLEMENT |
| **S02-SEC-57** | No connection string or password of the new roles is in the repository | CI | Secret scan (S01-SEC-73, -85, -92) over the tree and the history | PASS with the S01 allowlists only. DSN examples are `example-*` placeholders | A-04; S01-SEC-23 and -73 widened | TO IMPLEMENT |

### 4.14 Deferred (not S02 rows)

| ID | Obligation | Due |
|---|---|---|
| **S02-SEC-58** | The relay and the dispatcher run as separate processes with separate strings; a test proves that the relay process holds no app string (SR-83) | **DEFERRED** (first non-local deployment) |
| **S02-SEC-59** | A rate limiter sits in front of the audited refusals, and how a 429 is audited is ruled (SR-75, Q-165) | **DEFERRED** (first non-local deployment) |
| **S02-SEC-60** | Expand-then-contract for changes like 0003: the old API keeps working during a migration (D-51) | **DEFERRED** (first non-local deployment) |
| **S02-SEC-61** | The per-table row-count visibility (SR-82) is judged again | **DEFERRED** (before a pilot with more than one real tenant) |
| **S02-SEC-62** | Delivery of a suspended tenant's events is ruled again (D-50). One delivery receipt per subscribed consumer (the SR-84 limit, DB design §2.9). Held-back events alerted by a monitor outside the relay process (SR-85) | **DEFERRED** (before S03) |

---

## 5. S01 rows that S02 must widen (never dropped)

The S01 rows keep their IDs and their meaning (S01 §7 rule 7). Each change below **adds** tables, roles, routes or cases; none removes an assertion. A change that weakens an assertion is a contract change (S01 §7 rule 3).

| S01 row or test | Why it must change | Widening |
|---|---|---|
| **S01-SEC-01** (catalog ratchet) and `rls_catalog_problems()` | Today they report the five role-bound policies as unknown | Accept exactly the PINNED list of S02-SEC-01; anything else still fails |
| **S01-SEC-02, -03, -07** and the `row_security` probe | `audit_log` gives 42501 on SELECT for the app role | Accept 42501 for `audit_log` only, named explicitly, paired with S02-SEC-10 (SR-81, OQ-3) |
| **S01-SEC-04(b), -07(c)** | They update the first non-key column, which for `goals` is not granted, so they never reach the policy | Use `status` for `goals` and require rowcount 0 (S02-SEC-08, Q-73) |
| **S01-SEC-02** factories, `tests/security/_rows.py`, and `S01_MINIMUM_TENANT_TABLES` in `tests/security/_db.py` | They name the four S01 tables | Seven tables, with a factory for each; an outbox row comes with its ledger row |
| **S01-SEC-08** | New routes and the relay process | Add S02-SEC-38's interleaving. The single-instance guard also counts relay and purge backends by `application_name` |
| **S01-SEC-10** | New processes | The same observation for the relay and purge roles (§2 item 2) |
| **S01-SEC-11, -12, -13** | `has_table_privilege` ignores column grants, and there are two new roles | Compare the full table and column grant set of all three roles (PINNED). The app role's DELETE allowlist stays empty. The attribute, membership, ownership and escalation checks also run for the relay and purge roles |
| **S01-SEC-16, -21** | New roles and policies in migrations | No migration creates a role; S02-SEC-56's rules are added |
| **S01-SEC-19** | New `application_name`s | The superuser-session audit also covers the relay and purge runs |
| **S01-SEC-20**, `assert_profile_safety()` | The API must refuse the new strings and roles | S02-SEC-19's API cases are added |
| **S01-SEC-35** (identical 401) | D-47 adds a cause | The `MIX` 401 is identical to it (S02-SEC-23) |
| **S01-SEC-37** (suspended replay) | New route | S02-SEC-25 |
| **S01-SEC-42, -43, -46** (idempotency) | Shared key space; new fingerprint member | Every S01 assertion is kept. S02-SEC-26 … -29 are added, and the S01 golden vectors are asserted unchanged |
| **S01-SEC-65** (capability matrix) | Stays single-role, including `agent` alone = 403 | Unchanged. Add the two-human-roles control, S02-SEC-21 and S02-SEC-23 |
| **S01-SEC-71, -58** (logs, outbound) | New processes | S02-SEC-54, -55 |
| **S01-SEC-76, -77** (Q-71 order) | A new order constant | The S01 order tests are unchanged; S02-SEC-40 is added; the three code-set tests are widened to both constants (M2) |
| **S01-SEC-86** (three URL names) | D-27 amends "exactly three" | Exactly the ruled set (S02-SEC-20) |
| `packages/persistence/tests/test_migrations_db.py`: `TENANT_TABLES`, `test_rls_catalog_is_compliant`, `EXPECTED_APP_PRIVS`, `test_app_role_privileges_are_narrow`, `test_0002_is_reversible_and_keeps_rls_and_grants`, `test_upgrade_downgrade_upgrade_cycle` | Four tables; table-level privileges only; 0003 needs step A | Seven tables; PINNED; step A before every test that migrates. These are implementer tests, listed only for completeness (A-14) |
| `test_request_fingerprint_binds_method_route_and_body` (S01) | SR-72 rule 1 makes the function stricter | Widened: every S01 call still gives the S01 vector, and a `path` member on a template without parameters raises (contract §9) |

---

## 6. Coverage

### 6.1 Findings and conditions

| Item | Rows |
|---|---|
| SR-71 | 45 |
| SR-72 | 26, 27 |
| SR-73 (a) … (i) | (a) 22; (b) 22; (c) 23, 37; (d) 37; (e) 29; (f) 26; (g) 43; (h) 44; (i) 45 |
| SR-74 | none (ADR text) |
| SR-75 | 43; deferred 59 |
| SR-76 | 23 (ruled by D-47) |
| SR-77 | 12, 15 |
| SR-78 (a), (b), (c) | (a) 01; (b) 50; (c) 06, 50 |
| SR-79 | 05 |
| SR-80 | 56 |
| SR-81 | 01, 10; §5 |
| SR-82 | 07; deferred 61 |
| SR-83 | deferred 58 |
| SR-84 | 06, 14, 19, 48; deferred 62 (one receipt per consumer) |
| SR-85 | 51; deferred 62 |
| SR-86 | 01, 56 |
| M1 | 28, 16 |
| M2 | 40 |
| M3 | 45 |
| M5 | this list |
| M6: N-16, -17, -24, -25, -39, -40, -41, -42 | 01, 19, 17, 17, 54, 45, 12, 06 |
| M7 | 10 |

### 6.2 Rulings

| Ruling | Rows |
|---|---|
| D-26 | 01 … 06, 47 |
| D-27 | 19, 20 |
| D-28 | 30, 31 |
| D-29 | 45, 46 |
| D-30 | 09, 14, 16, 17 |
| D-31 | 37, 39 |
| D-32 | 09, 10, 15, 41 |
| D-33 | 35 |
| D-34 | 30, 33, 34, 44 |
| D-35 | 21, 22 |
| D-36 | 21, 42, 43, 44 |
| D-37 | 11, 12, 13 |
| D-38 … D-40, D-42 | process rulings; no test row |
| D-41 | this list |
| D-43 | 22, 40 |
| D-44 | 26 |
| D-45 | 31; §7 rule 8 |
| D-46 | 30 |
| D-47 | 23, 24 |
| D-48 | 01, 04 |
| D-49 | 05, 15 |
| D-50 | 52; deferred 62 |
| D-51 | 18; deferred 60 |

### 6.3 Roadmap proposals (`03_SECURITY.md` §4.2), used as a starting point

| Proposed row | Here |
|---|---|
| 01, 03 | 01 |
| 02 | 02, 03 |
| 04 | 08 |
| 05 | 19 |
| 06 | §5 (S01-SEC-08, -19) |
| 07 | 38. No consumer role or worker pool exists in S02: D-26 rules out a separate consumer role |
| 08, 09 | 46, 47 |
| 10 | 44, 54 |
| 11 | 03, 09 |
| 12, 32 | 55 |
| 13, 16, 18 | 49 |
| 14, 15 | Not taken as written: no consumer changes goals in S02 (D-33). Inbox dedupe is keyed by `(tenant_id, consumer, event_id)` and is covered by 49 and 16 |
| 17 | 48 |
| 19 | 21 |
| 20 | 36 |
| 21 | 25 |
| 22 | 30 |
| 23 | 34 |
| 24 | 29, 33 |
| 25 | Not taken: no consumer changes goals (D-33); replaced by 35 |
| 26 | 32 |
| 27 | 40 |
| 28 | 09, 41 |
| 29 | 44 |
| 30 | 34 (the actor comes from the principal). The consumer part does not apply (D-33) |
| 31 | 56 |
| 33 | 11, 12, 13 |

---

## 7. Pass, fail, gate and ID rules

1. A row is PASS only with its command, commit SHA and raw output in `docs/evidence/S02_GATE.md`. A skip, a missing hook or an unavailable tool is BLOCKED, never PASS. `xfail` is forbidden.
2. In gate mode (`REVENUEOS_REQUIRE_IMPLEMENTATION=1`), a BLOCKED test fails (S01 SR-06). S02 has no exclusion, and the S01 exclusion (Q-98, S01-SEC-80) is not extended.
3. A **DEPENDS** row is not implemented against text that does not exist. When that text exists, the reviewer issues the row again, with the same ID, before QA writes the test.
4. **GATE scope.** A PR that touches the area named in a GATE group heading does not merge until that group's GATE rows pass in CI on that PR. The S01 A-07 gate (S01-SEC-01 and -03 … -08) keeps running on every such PR, with the §5 widenings.
5. Weakening an expected result is a contract change. It needs a ruling and the reviewer's approval (S01 §7 rule 3).
6. **MUT** rows: before S02 exit, the reviewer runs each mutation on a throwaway database and records that the row turns red.
7. **IDs are stable** (D-41). A changed property gets a new ID; the old ID is RETIRED and never reused. Tightening, added cases and renamed variables keep the ID, and the changelog records them.
8. **The gate evidence also states:**
   - that resume success was tested on fixture goals only (D-45);
   - the gate's floor on the passed-test count, pinned to the reviewed count (the S01 `S01_MIN_PASSED` pattern);
   - the output of the operator check of SR-85, with 0 findings;
   - the reviewer's own re-run of the EXIT rows on the committed SHA.
9. No S02 test sends a message, calls a model, uses non-synthetic data or provisions anything (`AGENTS.md`).

---

## 8. Open items this list depends on

| # | Item | Rows | Who |
|---|---|---|---|
| 1 | The owner's D-27 section naming the relay and purge strings (text proposed in review §7.5) | §3.1, 19, 20 | Owner |
| 2 | The waiting-time limit of the operator check, and whether the schema bound is adopted (review §7.4, SR-85) | 51 | DB designer; reviewer re-check |
| 3 | How fixture goals in states S02 cannot reach are written, without test code opening the migration URL | 30, 31, 32, 45 | QA proposes; reviewer approves |
| 4 | The relay's documented run command and its log key allowlist | §2, 49, 54 | DB designer |

---

## Changelog

### v1 (2026-12-25)

- First issue. Rows S02-SEC-01 … S02-SEC-62: 57 S02 rows and 5 deferred.
- Written from:
  - D-26 … D-51;
  - SR-71 … SR-86 and M1 … M7;
  - the contract's NEG-01 … NEG-67 (sha256 `99c252a8…`);
  - the DB design's N-01 … N-51 (sha256 `7fab4d72…`).
- The roadmap's proposed S02-SEC-01 … -33 were the starting point (§6.3). Their numbers are not kept: this list numbers its own rows, and no `S02-SEC` ID was in use before.

### v1.1 (2026-12-25): corrections and re-issue of the DEPENDS rows (reviewer)

This section changes the rows below. Their IDs stay the same, and no other row changes (§7 rule 3). The text above is left as written.

1. **S02-SEC-19, expected result: corrected.**
   - "Exit 3" holds for every case except "relay with settings that break the lease rule".
   - That case is a configuration error, so it exits **2** with the single line `startup_refused:config:<VAR>`, before connecting. This follows the design (N-54) and the CLI.
   - The list was wrong; the tests follow the design and are right (S02_SECURITY_REVIEW §21.3 point 7).
   - Everything else in the row is unchanged: one stderr line, no value echoed, no work started.
2. **Rows that depended on text that now exists.** These rows are re-issued, and each is now **TO IMPLEMENT**. QA has implemented all of them; they ran in the reviewed gates.

| Row | It depended on | That text now exists in |
|---|---|---|
| S02-SEC-19, -20 | The owner's D-27 section (§8 item 1) | `docs/decisions/S02-ratified.md` §5, "New connection strings (D-27)" |
| S02-SEC-30 (fixture part), -31, -32, -45 | The fixture mechanism (§3.2, §8 item 3) | S02_SECURITY_REVIEW §13: `fixture_goal`, only on `revenueos_test` |
| S02-SEC-51 | The waiting-time limit and the bound decision (§8 item 2) | DB design §3.8: 3600 s (`HELD_EVENT_LIMIT_SECONDS`), and the schema bound `outbox_events_relay_bounded_wait` |
| S02-SEC-54 | The relay's run command and its log key allowlist (§8 item 4) | DB design §10; `revenueos_workers.jsonlog.LOG_KEYS` |

3. **§8 is closed.** All four of its open items are settled as shown above.
