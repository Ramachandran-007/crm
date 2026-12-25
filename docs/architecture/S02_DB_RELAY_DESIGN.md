# S02 database and relay design

- **Status:** Design, proposed 2026-12-25. Not product code. Nothing here is built until the security reviewer has approved the role design (D-26).
- **Security review:** `docs/evidence/S02_SECURITY_REVIEW.md` §4 (2026-12-25): role design approved after the listed changes; re-checked in §5: SR-77 and SR-79 are fixed; re-checked in §7: SR-84 (the delivery receipt) is fixed in this text and proven; SR-78 (c) closes when product test N-42 (S02-SEC-06) passes. New conditions SR-85 and SR-86 (review §7.4). Conditions for the implementation tickets are in §9.
- **Owner rulings on this design:** D-48 to D-51 (`docs/decisions/S02-ratified.md` §4, 2026-12-25). What is still open is in §7. The two D-27 sections (§1.6) do not exist yet, and 0003 is not written before they do.
- **Binding input:** `docs/decisions/S02-ratified.md` (D-26 … D-51), `docs/decisions/S01-ratified.md` (D-02, D-05, D-06, D-19, D-20, D-23, §8.2).
- **Companion:** `docs/architecture/S02_COMMAND_CONTRACT.md` ("the contract") owns the command API, state table, payloads, error codes and audit field meanings. Its §12 lists what it needs from here; §2.8 below answers it.
- **Proposals used, not rulings:** `docs/roadmap/README.md` §3 and §4.1, `02_ARCHITECTURE.md` §4.1, `03_SECURITY.md` §4.1, `05_RELIABILITY.md` §4.2 and §4.5, `08_OPTIMISATION.md` §6. Marked *(proposal)* where used.
- **Evidence:** "Proven" means run on a throwaway PostgreSQL 17.12 on 2026-12-25, output in §8. Everything else is marked **UNVERIFIED**.

**Words used.** *Event row*: a row of `outbox_events`. *Claim*: take an event row for a limited time. *Lease*: that time. *Token*: a random value that identifies one claim. *Quarantine*: stop trying to deliver an event and keep the row. *Receipt*: the entry on a published event that names the consumer whose inbox row proves the delivery. *Dispatcher*: the part of the relay process that runs a consumer inside one tenant.

---

## 0. Read this first

| # | Finding | Consequence |
|---|---|---|
| F1 | **D-26 "one policy" is not enough by itself.** The S01 tenant policy applies to every role, and PostgreSQL joins permissive policies with OR. A relay that sets `app.tenant_id` itself gets the tenant policy too. With one relay policy it could see published rows of that tenant and mark them unpublished again (proven, §8.3). | One policy **gives** the cross-tenant access, as ruled. A second, `RESTRICTIVE` policy with the same condition only **takes away**. A third, also `RESTRICTIVE`, stops the relay from releasing a quarantine (SR-79). So there are three policy objects on `outbox_events` for the relay, and only one of them grants anything. Allowed by D-48. |
| F2 | **The relay does not need the event payload.** It needs to know which event of which tenant is next. The dispatcher reads the event itself as `revenueos_app`, in that tenant's context. | The relay's SELECT is limited to 15 columns, without `payload`, `event_type`, `actor_id` or the correlation fields. D-26 holds as worded (proven, §8.2). |
| F3 | **The two roles meet in one process.** The relay process holds the relay string and the app string. | Role separation limits mistakes and SQL faults. It does not contain a taken-over process: the relay role lists tenants, and the app role reads any tenant it names (§1.6). Accepted risk SR-83, for local S02 only (§9.3). |
| F4 | **A data copy in a migration silently copies nothing.** FORCE row-level security binds the owner, so `INSERT … SELECT` sees 0 rows. A new foreign key is then marked valid although every parent row is missing (seen, §8.1). | 0003 needs two temporary owner-only policies for the copy, and a CHECK-based guard, because CHECK validation reads every physical row (§2.7). |
| F5 | **D-37 allows DELETE and nothing else.** That works, and the purge role then cannot even read `expires_at`. | The database decides which rows are expired; the job runs `DELETE FROM goal_requests` without a condition. It cannot work in batches (§5, OQ-4). |
| F6 | **A separate table for command keys would never be purged** (D-37 names `goal_requests` only) and would split the key space of D-01. | Command keys go into `goal_requests` (§2.3). No new idempotency table, against `02_ARCHITECTURE.md` §4.1.5 *(proposal)*. |
| F7 | **No S02 role can find every event that was marked published but never delivered.** The relay role cannot see published rows, and the app role cannot list tenants. | The database **prevents** it instead (SR-84). An event can be marked published only together with a receipt, and a foreign key checks that the consumer's inbox row exists. No role gets a new read right (§2.2, proven §8.8). The relay can still hold an event back; §3.8 says who notices. |

---

## 1. Roles

### 1.1 The roles after S02

| Role | New? | Attributes | Cross-tenant? |
|---|---|---|---|
| `revenueos_owner` | no | unchanged; bound by FORCE | only inside migration 0003, uncommitted (§2.7) |
| `revenueos_app` | no | unchanged | no |
| `revenueos_qa_inspector` | no | unchanged, test only (D-06) | read, test only |
| `revenueos_relay` | **yes** | LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT, CONNECTION LIMIT 5 | `outbox_events`, 15 columns, unpublished rows |
| `revenueos_purge` | **yes** | same, CONNECTION LIMIT 1 | deletes expired `goal_requests` rows |

Both new roles are members of nothing and own nothing. There is no consumer role, no `SECURITY DEFINER` function, no BYPASSRLS, no user-defined trigger and no view.

Role settings, applied by the operator step (values are proposals): relay `statement_timeout` 15 s, `lock_timeout` 5 s, `idle_in_transaction_session_timeout` 15 s; purge 60 s, 5 s, 15 s. A session can change its own settings, so these protect against faults, not against an attacker.

### 1.2 Exact grants

"—" means no privilege. No role except the owner has DELETE, TRUNCATE, REFERENCES or TRIGGER anywhere, apart from the one purge DELETE.

| Table | `revenueos_app` | `revenueos_relay` | `revenueos_purge` |
|---|---|---|---|
| `tenants` | SELECT (unchanged) | — | — |
| `goals` | SELECT, INSERT (unchanged); **UPDATE (`status`, `row_version`, `updated_at`, `status_entered_at`, `interrupted_status`)** | — | — |
| `goal_requests` | SELECT, INSERT (unchanged) | — | **DELETE** |
| `outbox_events` | SELECT (unchanged); INSERT **narrowed to the 14 envelope columns** | **SELECT (R), UPDATE (W)** | — |
| `domain_events` | SELECT, INSERT | — | — |
| `consumer_inbox` | SELECT, INSERT | — | — |
| `audit_log` | **INSERT only** | — | — |
| `alembic_version` | SELECT (unchanged) | — | — |

- **R**, 15 columns: `id`, `tenant_id`, `aggregate_type`, `aggregate_id`, `aggregate_version`, `occurred_at`, and the nine columns of W.
- **W**, 9 columns: `published_at`, `delivered_by`, `attempts`, `claim_token`, `claimed_until`, `next_attempt_at`, `last_error_code`, `quarantined_at`, `quarantine_reason`.

Notes:

1. **The five `goals` columns** are exactly those a transition writes (`docs/roadmap/README.md` §4.1, *proposal*). `tenant_id`, `original_intent`, `goal_spec`, the budget and the deadline stay unchangeable at the privilege level.
2. **The INSERT on `outbox_events` is narrowed** so that the app cannot insert an event that is already published or quarantined, which would hide it from the relay. `store.py` inserts only the envelope columns, so it is not affected. This is a default of this design.
3. **`audit_log` is INSERT only** because nothing in the application reads it in S02. Side effect on S01 tests: §1.7.
4. **Trap:** the owner's default privileges give the app role SELECT, INSERT and UPDATE on every new table. 0003 must revoke them on the three new tables first, as 0001 does. Without the REVOKE the app role has UPDATE (proven, §8.6).

### 1.3 What the relay can read, and what that means

The relay can read, for every tenant, the **unpublished** event rows, and in them: event id, tenant id, aggregate type, aggregate id (the goal id), version, time, and delivery state.

So the relay learns that a tenant exists, how many undelivered events it has, for which goal ids and versions, and when. It cannot learn what happened (`event_type`, `payload`), who did it (`actor_type`, `actor_id`) or the request ids. It cannot read any other table.

The payload is still delivered. The relay passes only `(tenant_id, event_id)` to the dispatcher. The dispatcher opens `tenant_transaction(tenant_id)` as `revenueos_app` and reads the event under the S01 tenant policy. If the pair does not match, it gets no row and the event is rejected (proven, §8.6). This is narrower than `02_ARCHITECTURE.md` §4.1.1 *(proposal)*, which gives the relay SELECT on the whole table.

Residual: a published row stays readable to the relay until the end of the transaction that published it, because its `published_at` equals `now()`.

**What the receipt adds.** By trying to publish, the relay can learn whether an inbox row exists for an event it already knows. That is one bit about metadata it already holds (review §5.2). It still cannot read `consumer_inbox`.

**Residual SR-82 (Low, recorded).** Every role, these included, can see row counts per table across all tenants through `pg_stat_user_tables` and `pg_class.reltuples`, and row estimates through `EXPLAIN`. This is PostgreSQL's default. The reviewer found it in their own run (review §4.2). Revisit before any pilot with more than one real tenant.

### 1.4 Row-level security policies

The S01 policies stay unchanged. The three new tables get ENABLE, FORCE and the same `<table>_tenant_isolation` policy in the D-05 form. New role-bound policies:

```sql
-- The exception of D-26: gives access.
CREATE POLICY outbox_events_relay ON outbox_events FOR ALL TO revenueos_relay
  USING      (published_at IS NULL OR published_at = now())
  WITH CHECK (published_at IS NULL OR published_at = now());
-- Same condition, RESTRICTIVE: gives nothing, closes finding F1.
CREATE POLICY outbox_events_relay_limit ON outbox_events AS RESTRICTIVE FOR ALL TO revenueos_relay
  USING      (published_at IS NULL OR published_at = now())
  WITH CHECK (published_at IS NULL OR published_at = now());

-- RESTRICTIVE: a quarantined row stays visible, but the relay cannot change it (SR-79).
CREATE POLICY outbox_events_relay_no_release ON outbox_events AS RESTRICTIVE FOR UPDATE TO revenueos_relay
  USING (quarantined_at IS NULL) WITH CHECK (true);

-- RESTRICTIVE: no wait and no lease longer than 300 seconds from now (S02-T2, after SR-85).
CREATE POLICY outbox_events_relay_bounded_wait ON outbox_events AS RESTRICTIVE FOR UPDATE TO revenueos_relay
  USING (true) WITH CHECK (next_attempt_at <= now() + interval '300 seconds'
                           AND (claimed_until IS NULL OR claimed_until <= now() + interval '300 seconds'));

CREATE POLICY goal_requests_purge ON goal_requests FOR DELETE TO revenueos_purge
  USING (expires_at <= now());
CREATE POLICY goal_requests_purge_limit ON goal_requests AS RESTRICTIVE FOR DELETE TO revenueos_purge
  USING (expires_at <= now());
```

- **Why `OR published_at = now()`.** PostgreSQL also checks the *new* row of an UPDATE against the read condition. With `published_at IS NULL` alone, the relay could never mark an event published: error 42501 (proven, §8.3). `now()` is fixed for a transaction, so the row stays visible just long enough.
- **What it adds.** The relay cannot set `published_at` to any time except `now()`, and cannot reach a row after it is published.
- **Why `FOR ALL`.** One policy covers SELECT and UPDATE. INSERT and DELETE are stopped by missing grants.
- **Why `no_release` covers UPDATE only.** The claim must still see quarantined rows, to hold back later versions of the same goal. The relay can put a row into quarantine, because the condition looks at the old row. It cannot then release, publish or reset it (proven, §8.8).
- **Why `bounded_wait` (added in S02-T2; optional in SR-85).** The relay cannot park an event with one far `next_attempt_at` or one far `claimed_until`: both give 42501. It must come back at least every 300 seconds, or the event is due again for the next relay. So `backoff_cap` and `lease` can be at most 300 s, and a higher value needs a migration. If the database clock jumps back, an update that keeps a later time is refused until the clock catches up; nothing is lost. The reviewer proposed and proved the `next_attempt_at` part. The `claimed_until` part was added by the implementer and checked by the reviewer (S02_SECURITY_REVIEW §12).
- **Alternative to `outbox_events_relay_limit`:** limit the S01 policy on `outbox_events` to the app and owner roles. Not chosen: it changes a signed S01 control.
- **What the policies cannot stop.** The relay role can reset `attempts` on a waiting row, which causes extra deliveries that the inbox absorbs. It can also **hold back** any waiting event of any tenant, by quarantining it, or by moving `next_attempt_at` again and again, at most 300 seconds each time. It cannot mark an undelivered event published: the receipt stops that (§2.2). The ledger keeps every event. §3.8 says how a held event is noticed.
- **The purge policies answer the open part of Q-74.** D-37 does not rule how the purge role reaches every tenant's rows; its default is "per-tenant runs or one narrow policy, either with security-reviewer approval". This design picks the narrow policy. The security reviewer approved the pair on condition of SR-77 (review §4.1). Per-tenant runs would need the role to read `tenants`, which D-37 does not grant.

**"Documented and audited" (D-26) means here (SR-78):**

1. *Documented:* this section and §1.2 are the full list.
2. *Pinned:* a catalog test (N-16) compares the database with that list: every policy with name, table, role, command, kind and exact text; every table **and column** grant of the three roles; and the role attributes, and the two receipt constraints of §2.2, present and validated (SR-86).
3. *Logged:* every state change by the relay writes one log record (§3.5).
4. *Prevented:* no event becomes published without a receipt (§2.2, N-42).
5. *Reconciled:* a second check over all tenants (§3.8).

### 1.5 How the roles are created

Never by a migration. One new file in the **existing** directory `infra/local` (a new directory under `infra/` invalidates `tests/gate_exclusions.toml`), for example `infra/local/provision-s02-roles.sh`. It follows `tests/fixtures/create_inspector_role.sh`: superuser over the container's Unix socket, passwords through the environment (the server gets SCRAM verifiers only, SR-95), safe to repeat, refuses outside `local` and `test`.

| Step | When | What |
|---|---|---|
| A | before 0003 | Create or correct both roles and their settings; revoke any membership in either direction, whoever granted it, and check that none is left; `GRANT CONNECT ON DATABASE`, `GRANT USAGE ON SCHEMA public`. **Grants nothing on any table.** Fails if the purge role already holds DELETE while its policies are missing, or if one of the two roles has passed a membership on to another role: the message then lists the `REVOKE … GRANTED BY …` statements to run by hand, in order (S02-T16) |
| 0003 | after A | Policies, column grants for relay and app. Fails with `role "revenueos_relay" does not exist` if A was skipped; nothing is changed (proven, §8.1) |
| B | after 0003, **and again after every downgrade and new upgrade** | `GRANT DELETE ON goal_requests TO revenueos_purge` (D-37). **Refuses unless both purge policies exist with the role, command, kind and text of §1.4** (SR-77), and unless the purge role has no special attribute (superuser, BYPASSRLS, REPLICATION, CREATEROLE, CREATEDB), owns nothing, is a member of nothing and has no members (S02-T15, S02-T16). Checks and grant run in one transaction |

Why step B refuses: the S01 tenant policy applies to every role. A purge role with DELETE but without its own two policies deletes **every** key, live or not, of any tenant it names in `app.tenant_id`, and a repeated request would then create a second goal (proven, §8.8).

`env.py` runs `assert_privilege_target_safe` for the app, relay and purge roles before it changes anything. It refuses a role that is missing and every role that the start checks of the API, the relay and the purge command refuse, by the same function (`runtime_role_problems`): the migration role, a superuser, BYPASSRLS, REPLICATION, CREATEROLE, CREATEDB, an owner of a relation, schema or database, **and a member of any role, directly or through others, whatever the INHERIT and SET options** (S02-T15, S02-T16). **It also refuses a role that has a member**, because the member would get the new rights too; the start checks do not look at this. An unreadable fact is a refusal. The refusal names the role and each reason: `target_role_missing`, `target_superuser`, `target_bypassrls`, `target_is_migration_role`, `member_of_migration_role`, `member_of_superuser`, `member_of_bypassrls`, `role_membership`, `replication`, `createrole`, `createdb`, `owns_tenant_table`, `owns_relations`, `owns_schemas`, `owns_databases`, `has_members`. For `has_members` on the app role, which step A does not correct, the operator removes the membership. Nothing in this repository makes a role a member of the three. One case outside it does: since PostgreSQL 16 a role that is created by a CREATEROLE role that is not a superuser gets its creator as a member. A managed database without superuser access would therefore be refused, and needs its own decision. Their names are fixed (`revenueos_relay`, `revenueos_purge`) because 0003 writes them into policy text. `REVENUEOS_RELAY_DB_ROLE` and `REVENUEOS_PURGE_DB_ROLE` may only repeat those names; env.py refuses any other value. The same holds for the app role since S02-T8 (SR-100): `REVENUEOS_APP_DB_ROLE` may only be `revenueos_app`, because the API and the relay start only as that role. Every stack that migrates (dev, test, gate, failure injection, CI, package tests) needs step A first. The inspector script must be run again after 0003.

### 1.6 Connection strings (for the owner to append under D-27)

| Name | Role | May be given to | Limits |
|---|---|---|---|
| `REVENUEOS_RELAY_DATABASE_URL` | `revenueos_relay` | The relay process only | SELECT on 15 columns and UPDATE on 9 columns of `outbox_events`, unpublished rows only; quarantined rows are read-only. No other table. At most 5 connections. |
| `REVENUEOS_PURGE_DATABASE_URL` | `revenueos_purge` | The purge command only | DELETE of expired `goal_requests` rows. No SELECT on any table. 1 connection. |

**Still pending with the owner:** the two dated D-27 sections. They do not exist yet, and 0003 is not written before they do. The three existing strings keep their names and limits. The relay process also gets `REVENUEOS_APP_DATABASE_URL` for the dispatcher. No process gets a string it does not need: the API refuses to start if the relay or purge string is present; the relay refuses if the migration, inspector or purge string is present; the purge command refuses if any other string is present.

Each new process runs its own startup check before any work: `assert_db_role_safe` (both new roles pass today's version, §8.6), the role is the expected one, and the role's grants equal the table in §1.2 exactly, no more and no less. The purge command also refuses to start if either purge policy is missing or has other text (SR-77). It can read `pg_policies` itself (proven, §8.8). The relay also refuses to start if one of the two receipt constraints of §2.2 is missing or not validated (it can read `pg_constraint`, proven), or if it has more or fewer than one subscribed consumer (§2.9).

### 1.7 Existing checks that must change, under review

| Check | Why | Change |
|---|---|---|
| `rls_catalog_problems()` and S01-SEC-01 | Report every policy that is not tenant isolation. The new policies are reported today (seen for five, §8.6). | A pinned list of exactly the six of §1.4: name, table, role, command, kind and condition. Anything else still fails. |
| S01-SEC-04(b), S01-SEC-07(c) | They update the first non-key column. For `goals` that column is not granted, so they would still get 42501 and never reach the policy, against Q-73. | Use a granted column (`status`) for `goals` and require rowcount 0. |
| S01-SEC-02, -03, -07 and the `row_security` probe | They need rows, and SELECT without an error, on every tenant table. `audit_log` gives 42501. | Accept 42501 for `audit_log` only, named explicitly (OQ-3, accepted by the reviewer). Paired with positive tests: cross-tenant INSERT refused, INSERT without a context refused, and the policy in the D-05 form (SR-81). |
| `tests/security/_rows.py` | Needs a row factory per tenant table, and an outbox row now needs its ledger row. | Add factories. |
| `packages/persistence/tests/test_migrations_db.py`: `TENANT_TABLES`, `test_rls_catalog_is_compliant` | Name the four S01 tables only. | Seven tables; the same pinned list of six policies. |
| Same file: `EXPECTED_APP_PRIVS`, `test_app_role_privileges_are_narrow`, `test_0002_is_reversible_and_keeps_rls_and_grants` | They use `has_table_privilege`, which **ignores column grants**. After 0003 the INSERT on `outbox_events` reads false, and the five UPDATE columns of `goals` are not seen at all. | Compare the full table **and column** grants of all three roles with §1.2 (N-16). |
| Same file: `test_upgrade_downgrade_upgrade_cycle` and every other test that migrates | 0003 needs the two roles. | Run step A first. |
| `tests/security/_db.py`: `S01_MINIMUM_TENANT_TABLES` | Names the four S01 tables. | Require the three new ones too. |
| `OUTBOX_RELAY_COLUMNS` in `revenueos_contracts` | Lists two bookkeeping columns. | The nine columns of W. |

These S01 assertions are **widened, never dropped** (SR-81).

---

## 2. Migration 0003

One migration, `0003_s02_events`, after `0002_paused_budget`. 0001 and 0002 are not edited. All changes run in one transaction, so a failure leaves 0002 in place (proven, §8.1). First statement: `SET LOCAL lock_timeout`.

### 2.1 `goals`

| Column | Type | Rule |
|---|---|---|
| `interrupted_status` | text NULL | One of `accepted`, `planning`, `running`, `awaiting_approval`, `blocked`. Set exactly when `status` is `paused`, `paused_budget` or `blocked`. For `paused_budget` only `planning` or `running`. Never `blocked` on a `blocked` goal. |
| `status_entered_at` | timestamptz NULL, default `now()` | NULL is allowed only while `status = 'accepted'` |

Constraints: `goals_interrupted_status_values`, `goals_interrupted_status_presence`, `goals_interrupted_status_origin`, `goals_status_entered_known`. All four reject bad updates by the app role (proven, §8.6).

**Tests with a corrupt stored status.** The contract's NEG-19 and NEG-22 need goals whose stored status is missing or invalid. These constraints make such rows impossible, which is the point. Test the decision in the contract package, and end to end only in a throwaway database where the owner role has dropped the constraints. Do not weaken the constraints for the test.

### 2.2 `outbox_events` (the delivery queue)

New columns:

| Column | Type | Meaning |
|---|---|---|
| `claim_token` | uuid NULL | Token of the current claim, made by the database |
| `claimed_until` | timestamptz NULL | End of the lease |
| `next_attempt_at` | timestamptz NOT NULL, default `now()` | Not claimable before this time |
| `last_error_code` | text NULL | Short lower-case token, never message text |
| `quarantined_at` | timestamptz NULL | When delivery was given up |
| `quarantine_reason` | text NULL | `attempts_exhausted` or `rejected` |
| `delivered_by` | text NULL | The receipt: name of the consumer whose committed inbox row proves the delivery. In S02 always `delivery_probe` |

Constraints: token and lease together or neither; no lease on a published or quarantined row; never both published and quarantined; reason exactly when quarantined; UNIQUE `(tenant_id, aggregate_type, aggregate_id, aggregate_version)`; foreign key `(tenant_id, id)` to `domain_events`, so no event can be delivered that is not in the ledger. New index `outbox_events_relay_idx (occurred_at, id) WHERE published_at IS NULL AND quarantined_at IS NULL`.

**Delivery receipt (SR-84):**

```sql
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_published_needs_receipt
  CHECK ((published_at IS NULL) = (delivered_by IS NULL));
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_receipt_fk
  FOREIGN KEY (tenant_id, delivered_by, id) REFERENCES consumer_inbox (tenant_id, consumer, event_id);
```

- **What it enforces.** Published and receipt go together, and the receipt must point to a **committed** inbox row of the same tenant, consumer and event. No receipt: 23514. An invented one, or an inbox row that is not committed yet: 23503 (proven, §8.8).
- **Tenant in the key.** `tenant_id` and `id` are never NULL and the relay cannot change them. The event and its inbox row must therefore belong to the same tenant. The app role can write an inbox row only in its own tenant context, and `consumer_inbox_event_fk` accepts only events of that tenant.
- **FORCE RLS on `consumer_inbox`.** PostgreSQL runs a foreign key check as the owner of the table and exempts that check from FORCE. So it finds the row for every tenant, whatever context the relay has set. The owner itself still sees 0 rows, and the relay still gets 42501 on SELECT (proven, §8.8).
- **This exemption does not cover adding a constraint.** Validating a new foreign key over existing rows is filtered (F4). It does no harm here: when 0003 adds the receipt key, every `delivered_by` is NULL, and the CHECK, which reads every physical row, guarantees that no published row exists.
- **What it does not prove.** An inbox row proves that a transaction of the app role committed it, not that the consumer did its work. In S02 the inbox row is the whole effect. It also proves one consumer only (§2.9).

The names follow `02_ARCHITECTURE.md` §4.1.5 *(proposal)*, with "quarantine" as the one word, as `docs/roadmap/README.md` §4.1 recommends. There is no `claimed_by`: relay names would have to be proven unique before they could release claims.

### 2.3 `goal_requests` (all idempotency keys)

Only the CHECK on `response_status` changes, from `= 202` to `IN (200, 202)`. A command stores its key here with 200. This keeps one key per tenant for both routes (D-01), the 7-day CHECK, and the purge of D-37. A command key reused for goal creation is refused by the existing unique key (proven, §8.7).

`store.py` must compare principal and fingerprint **before** it parses the stored answer. Today `_stored()` raises on any status other than 202, which would become a 500 (contract NEG-13).

### 2.4 `domain_events` (permanent ledger, D-30)

The 14 envelope columns with the same types and checks as `outbox_events`, and no delivery columns. PRIMARY KEY `id`; UNIQUE `(tenant_id, id)`; UNIQUE `(tenant_id, aggregate_type, aggregate_id, aggregate_version)`, which also serves the paged event read. The app role can add and read, never change or delete.

Every writer of an event inserts the ledger row first, then the outbox row, in the same transaction. The foreign key proves that the ledger row exists, not that both rows have equal content. One write function for both, and a test, must ensure that (§6, N-24).

### 2.5 `consumer_inbox` (insert only)

`tenant_id`, `consumer` (short token), `event_id`, `processed_at` default `now()`, `outcome` (`applied` or `ignored`). PRIMARY KEY `(tenant_id, consumer, event_id)`. Foreign key `(tenant_id, event_id)` to `domain_events`, so an event of another tenant cannot be recorded (proven, §8.2). The table is the target of the receipt key, so its rows must never be deleted; no role can.

### 2.6 `audit_log` (append only, D-32 and D-36)

One column per field of the contract's §6.2; `id` holds `audit_id` and `occurred_at` holds `occurred_at_utc`. The fields that can be `null` there are nullable here.

- `event_id` is set exactly when `outcome` is `applied`; `refusal_reason` and `error_code` exactly when `refused`.
- Foreign key `(tenant_id, event_id)` to `domain_events`; UNIQUE `(tenant_id, event_id)`, so one event has at most one audit row.
- **No foreign key on `goal_id`**: it may name a goal that is not in this tenant.
- `actor_roles` accepts only the five known role names. `refusal_reason` is checked for form only; the fixed list lives in the contract, so a new reason does not need a migration.
- Nothing purges it (D-23).
- **Writes must not use `RETURNING`.** The app role has no SELECT here, so the statement fails with 42501 (M7; found by the reviewer).

### 2.7 Existing rows, order of steps and downgrade

| Existing rows | Treatment |
|---|---|
| `goals` | Not touched. `status_entered_at` stays NULL, which means "entered at `created_at`". S01 writes only `accepted`, so this is exact. If any goal has another status, the CHECK stops the migration. |
| `goal_requests` | Not touched. |
| `outbox_events`, not published | `next_attempt_at` becomes the migration time, `delivered_by` stays NULL. This is every row S01 writes. They are delivered when the relay first runs. |
| `outbox_events`, already published | **The migration stops** (23514, `outbox_events_published_needs_receipt`) and 0002 stays (proven, §8.1). S01 has no relay, so no such row should exist, although the S01 grant would let the app role insert one. No receipt is invented. For local synthetic data: start from a fresh database, or an operator sets `published_at` back to NULL, and the event is delivered. |
| `domain_events` | Filled with a copy of every outbox row. |

The copy, in this order:

```sql
ALTER TABLE outbox_events ADD COLUMN m0003_copied boolean NULL;
CREATE POLICY m0003_backfill ON outbox_events FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true);
CREATE POLICY m0003_backfill ON domain_events FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true);
WITH copied AS (INSERT INTO domain_events (<envelope>) SELECT <envelope> FROM outbox_events RETURNING id)
  UPDATE outbox_events o SET m0003_copied = true FROM copied WHERE copied.id = o.id;
ALTER TABLE outbox_events ADD CONSTRAINT m0003_all_copied CHECK (m0003_copied IS TRUE);  -- reads every physical row
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_in_ledger_fk
  FOREIGN KEY (tenant_id, id) REFERENCES domain_events (tenant_id, id);
ALTER TABLE outbox_events DROP COLUMN m0003_copied;
DROP POLICY m0003_backfill ON outbox_events;
DROP POLICY m0003_backfill ON domain_events;
```

The two policies exist only inside the uncommitted migration transaction and only for the owner role, which owns the tables and could do this at any time. They are not a delivery exception under D-26, and the security reviewer has accepted them (OQ-5). Without them the guard stops the migration (proven, §8.1).

**Expand and contract.** The new foreign key means the S01 API cannot create goals on the 0003 schema: error 23503, nothing stored (proven, §8.6). Migration and API therefore ship in one change (M7). This departs from `05_RELIABILITY.md` §4.5 rule 1 *(proposal)* and is acceptable only while no non-local deployment exists (S01-ratified §8.6, SR-27). The owner accepted this only while everything runs locally (D-51).

**Downgrade** (local and test only, by the existing guard) refuses while there is an audit row, **an inbox row, a quarantined event**, a goal that has left `accepted`, or a stored command key.

- *Inbox row:* the downgrade would drop the only proof of delivery. This guard also covers every published event, because a published event has an inbox row. Without it, the next upgrade would stop at the published rows.
- *Quarantined event:* a downgrade followed by an upgrade would release it, which D-49 forbids.

Each guard was tested alone (proven, §8.7). The guards are CHECK constraints: a `SELECT count(*)` run by the owner would always answer 0. Downgrade followed by upgrade works when none of them exists (proven, §8.7). **It revokes the purge role's DELETE first, then drops the purge policies** (SR-77). The migration owner can do this although a superuser made the grant, and it widens nothing. After a downgrade the purge role can delete nothing in any context, and step B must run again after the next upgrade (proven, §8.8). Consequence of the guards: test suites that run `downgrade base` need a fresh database once a command or relay test has run.

### 2.8 `check_migrations.py`, and the contract's needs

**0003 passes the check as it is today, but that proves little, and the check must be extended.** The scratch 0003 gives 0 findings (§8.1). The check does not look at policies or at SELECT and UPDATE grants. The reviewer's probe migration opened `goals` and `audit_log` to other roles in six ways and also got 0 findings (review §4.2).

Condition SR-80, before code merges:

- Any `CREATE`, `ALTER` or `DROP POLICY` fails unless its name **and text** are on a pinned list: `<table>_tenant_isolation` in the D-05 form, the six policies of §1.4, and `m0003_backfill` in 0003 only, created and dropped in the same file.
- A table-level `GRANT UPDATE` or `GRANT SELECT` to the app, relay or purge role outside §1.2 fails.
- The reviewer's probe migration stays as a self-test and must give 8 findings: the six of review §4.2, plus dropping either receipt constraint outside the 0003 downgrade (SR-86).

For the author of 0003: write each policy as literal SQL. The check reads source text, so it cannot compare a text built from Python variables, as the scratch 0003 does. Comments are scanned too, so the words "to" and "public" must not follow each other anywhere. The purge **GRANT** stays out of the file; the REVOKE in the downgrade belongs in it.

| Contract §12 need | Answer |
|---|---|
| 1 interrupted status incl. `blocked`; set in three states, cleared on every other exit | §2.1. The constraints enforce it for every write |
| 2 one key space, covered by the purge | §2.3 |
| 3 one transaction | All tables are writable by the app role in one tenant transaction. A refusal's audit row needs no other row, so it can be written alone after the rollback. Logging and counting a failed audit write is the API's part (contract §6.1, NEG-39) |
| 4 audit goal id without a foreign key | §2.6 |
| 5 audit row for a suspended tenant | Works; the policy does not look at tenant status (proven, §8.2) |
| 6 ledger holds S01 events | §2.7 |
| 6, cursor (contract §7, D-19, D-31) | The position is `aggregate_version`, which counts per goal. The ledger has no global or cross-tenant sequence |
| 7 no `row_version` change without an event | **Not enforceable by grants.** The app role can update `row_version` alone. Enforced by one code path and a test (N-25, contract NEG-42). |
| 8 payload delivered unchanged (SR-71) | §3.4 step 2. "Unchanged" means equal to the stored `jsonb` value; `jsonb` itself does not keep key order or spacing from the insert (**UNVERIFIED**, N-40) |

### 2.9 Adding a second consumer after S02

The receipt has room for one consumer. With two, `delivered_by` would name one of them and say nothing about the other. So:

- **In S02 the relay refuses to start unless exactly one consumer is subscribed** (N-48, **UNVERIFIED**). A second consumer cannot be added by configuration.
- The stage that adds one needs a migration and a security review first. It must provide **one receipt per subscribed consumer**. *Recommended shape, not designed here:* one delivery row per event and consumer, written with the event, each with its own lease, attempts, quarantine and receipt key; an event is published when all its delivery rows are. A failing consumer then does not make the others receive the event again.
- That migration must also decide where the new consumer starts: with new events only, or with the whole ledger. Events already published carry the receipt of `delivery_probe` only, and no receipt may be invented for the new consumer.
- The set of consumers an event needs must be stored with the event in the database, not known only to the relay. Otherwise the relay could leave one out.

---

## 3. Relay contract

### 3.1 Process and settings

One process, two connections: the relay string for claim, acknowledge, failure and sweep; the app string for the dispatcher. No network connection except PostgreSQL. The relay never sets `app.tenant_id` on the relay connection.

All values are proposals and unmeasured.

| Setting | Value | Rule checked at startup |
|---|---|---|
| `batch` | 5 | 1 … 100, and at most (300 − 10) ÷ (number of consumers × `dispatch_timeout`): at most 29 with one consumer and 10 s (SR-94) |
| `per_tenant` | 3 | 1 … `batch` |
| `dispatch_timeout` | 10 s | `transaction_timeout` of the dispatcher's connection |
| `lease` | 60 s | at least `batch` × number of consumers × `dispatch_timeout` + 10 s; at most 300 s (policy, §1.4) |
| `max_attempts` | 8 | 1 … 100 |
| `backoff_base`, `backoff_cap` | 1 s, 300 s | wait = least(cap, base × 2^(attempts − 1)); cap at most 300 s (policy, §1.4) |
| `REVENUEOS_HELD_EVENT_LIMIT_SECONDS` | 3600 s | at least `max_attempts` × (`lease` + `backoff_cap`) (§3.8) |
| `poll_interval` | 1 s when idle | not used in run-once mode |

### 3.2 Time

Every comparison uses the database's `now()`. The relay's own clock is never read. If the database clock jumps forward, leases end early and duplicates appear, which the inbox absorbs. If it jumps back, delivery is delayed. No event is lost in either case (**UNVERIFIED**, reasoned).

### 3.3 Claim

One statement in its own transaction, READ COMMITTED:

```sql
WITH eligible AS (
  SELECT o.id, row_number() OVER (PARTITION BY o.tenant_id ORDER BY o.occurred_at, o.id) AS rn
    FROM outbox_events o
   WHERE o.published_at IS NULL AND o.quarantined_at IS NULL
     AND o.attempts < :max_attempts AND (o.attempts > 0) = :retry AND o.next_attempt_at <= now()
     AND (o.claimed_until IS NULL OR o.claimed_until <= now())
     AND NOT EXISTS (SELECT 1 FROM outbox_events p            -- an earlier version is not delivered yet
                      WHERE p.tenant_id = o.tenant_id AND p.aggregate_type = o.aggregate_type
                        AND p.aggregate_id = o.aggregate_id
                        AND p.aggregate_version < o.aggregate_version AND p.published_at IS NULL)
), locked AS (
  SELECT o.id FROM outbox_events o JOIN eligible e ON e.id = o.id
   WHERE e.rn <= :per_tenant
     AND o.published_at IS NULL AND o.quarantined_at IS NULL  -- repeated on purpose, see below
     AND o.attempts < :max_attempts AND (o.attempts > 0) = :retry AND o.next_attempt_at <= now()
     AND (o.claimed_until IS NULL OR o.claimed_until <= now())
   ORDER BY o.occurred_at, o.id LIMIT :batch
     FOR UPDATE OF o SKIP LOCKED
)
UPDATE outbox_events o
   SET claim_token = gen_random_uuid(), claimed_until = now() + :lease, attempts = o.attempts + 1
  FROM locked WHERE o.id = locked.id
RETURNING o.id, o.tenant_id, o.aggregate_id, o.aggregate_version, o.attempts, o.claim_token, o.occurred_at;
```

**The conditions in `locked` must be repeated.** After it locks a row, PostgreSQL re-checks only the conditions on the locked table. Without the repetition, two or more claimers took the same event in 140 of 300 rounds; with it, in none (proven, §8.5). The earlier-version test need not be repeated: once it is true it stays true, because versions commit in order and a published event never becomes unpublished.

The claim is committed before anything is delivered, so an event that kills the relay every time still uses up its attempts.

**A retry is claimed alone (changed in S02-T5; needs the reviewer's check).** The claim counts an attempt for every event of the batch, also for those the relay never reached. Before this change, an event that killed the relay every time took the good events of its batch with it: after `max_attempts` crashes the sweep quarantined them all, and nobody may release them (D-49). This happened in the first test run of K9 with the real relay. Now the relay claims in turn: with `:retry` false a batch of events without an attempt, with `:retry` true one single event (`:batch` = 1) that had one. So an event can lose at most one attempt because of other events.

### 3.4 Deliver

For each claimed row, in the order `occurred_at, id`, for each subscribed consumer, one transaction as `revenueos_app` in the tenant of the row:

1. Read the event by `id` from `outbox_events`. No row: reject.
2. Hand the stored envelope and payload to the consumer **unchanged** (SR-71). The payload is read as text (`payload::text`), and the relay and dispatcher never parse, drop, add or rewrite a field. The consumer validates it with the contract's rules (contract §8) and drops unknown payload fields only for itself. It **must count dropped fields in a metric**, without names or values (contract §8 rule 3, M3). Invalid: the consumer rejects the event.
3. `INSERT INTO consumer_inbox … ON CONFLICT DO NOTHING RETURNING event_id`. No row returned: already processed, commit, success.
4. For version N > 1, check that this consumer's inbox has version N − 1 of the aggregate. Missing: reject. This is a second line behind the claim's order rule (**UNVERIFIED**).
5. Apply the effect. Commit.

The order rule of the claim and step 4 come from `docs/roadmap/README.md` §4.1 *(proposal)*. No ruling requires them; the security review (§1.5 point 5) asks that designs say so. This design relies on both.

S02 has one consumer, `delivery_probe`. Its only effect is the inbox row (D-33). It changes no goal and writes no audit row.

### 3.5 Acknowledge, fail, sweep

| Step | Statement | Zero rows means |
|---|---|---|
| **Acknowledge**, only after every consumer has committed | `SET published_at = now(), delivered_by = :consumer, claim_token = NULL, claimed_until = NULL, last_error_code = NULL WHERE id = :id AND claim_token = :token AND claimed_until > now() AND published_at IS NULL` | The lease is lost. Count it, go on. Never retry. |
| **Fail** | Clear the claim, set `last_error_code` and `next_attempt_at = now() + wait`; same WHERE. If `attempts >= max_attempts`: quarantine, `attempts_exhausted`. If rejected (a retry cannot help): quarantine at once, `rejected`. | As above |
| **Sweep**, before each claim | Quarantine unpublished rows with `attempts >= max_attempts` and no live lease, `FOR UPDATE SKIP LOCKED` | Nothing to do |

**If the acknowledgement fails with 23503 or 23514**, the consumer reported success without a committed inbox row. That is a fault, never normal. The relay logs `receipt_missing`, raises an alert, does not repeat the acknowledgement and goes on with the next event. The lease ends and the event is delivered again; if the fault stays, the sweep quarantines it (delivery again proven, §8.8).

The sweep is needed for events whose relay dies every time and so never reaches "fail". The acknowledgement checks the lease as well as the token, so an expired token fails even if nobody has claimed the row since (proven, §8.4). `02_ARCHITECTURE.md` §4.1.6 *(proposal)* checks only the token.

**Log records (SR-78).** Every state change writes one record with the event id, the tenant id and the outcome: `acknowledged`, `failed`, `quarantined_attempts_exhausted`, `quarantined_rejected`, `sweep_quarantined`, `lease_lost` or `receipt_missing`. No payload, no token, no exception text. The sweep uses `RETURNING id, tenant_id` for this. The scratch relay wrote one record per change (proven, §8.8); `lease_lost` was not triggered with logging on.

**Quarantine in S02.** It raises an alert and holds back later versions of the same goal. Other goals and tenants go on (proven, §8.4). The goal's own state is not affected. There is no release: no API and no operator step, because no ruled role can both change the row and write an audit record. The policy `outbox_events_relay_no_release` enforces this for the relay role (D-49, proven, §8.8).

### 3.6 Run-once mode

`--once`: sweep, claim, deliver, repeat until nothing is claimable, then exit. No sleeping, no polling. From `05_RELIABILITY.md` §4.2 *(proposal)*; the exit codes are this design's.

| Exit | Meaning |
|---|---|
| 0 | Every event is published |
| 4 | Some events are leased or waiting for their next attempt; run again later |
| 5 | Nothing is waiting, but some events are quarantined or held behind a quarantined one |
| 6 | A missing receipt, or a finding of the relay's own check in §3.8 (takes precedence over 4 and 5; **UNVERIFIED**, the scratch relay only printed the alert) |
| other | Error, including no database |

A test ends a lease without waiting by setting `claimed_until = now()` with the relay string. At least one test must wait for a real, short lease to end.

### 3.7 What is guaranteed, and what is not

| Guaranteed | By |
|---|---|
| Every committed event is delivered **at least once**, or quarantined with an alert, as long as a relay runs again | Rows are never deleted; leases end; attempts are bounded |
| A **published** event has a committed inbox row for the consumer named in its receipt | `outbox_events_published_needs_receipt` and `outbox_events_receipt_fk`, for every role that is bound by constraints, whatever the relay does |
| Its database effect happens **exactly once** per tenant, consumer and event | Inbox row and effect in one transaction, under a primary key |
| Per goal, version N + 1 is not delivered before every consumer has processed N | Claim condition, acknowledgement after commit |
| No event row is held by two live leases | Row lock, repeated conditions, committed claim |
| One tenant takes at most `per_tenant` places in a batch | Row number per tenant |

| Not guaranteed | Note |
|---|---|
| Delivery if the relay role is misused | It can hold an event back (quarantine, or a wait of at most 300 s, repeated), but not mark it published. The operator check of §3.8 finds it |
| Proof of delivery for more than one consumer | §2.9 |
| Exactly-once **delivery** | Any crash between consumer commit and acknowledgement delivers again |
| Exactly-once effect **outside this database** | The inbox cannot cover an external call. S02 has none; from S03 the effect needs its own idempotent key |
| Any order across goals or tenants | Consumers must not assume one |
| A maximum delay | Up to one lease after a crash, plus the backoff |
| Delivery after quarantine | Including the later versions of that goal |
| Equal shares between tenants | The bound is per batch. With more busy tenants than `batch`, the oldest events go first |

**Suspended tenants.** Events committed before a suspension are still delivered. In S02 this has no effect outside the inbox. Ruled for S02 by D-50; the owner decides again before S03.

**Cost.** With 50 waiting events among about 22,500 rows, the claim uses the new index and took 0.6 ms. With 20,004 waiting it reads the whole backlog and took 31 ms (§8.6; one machine, not a benchmark). The cost grows with the backlog, not with history. Enough for S02; revisit at S10.

### 3.8 Second line: suppressed and held events

The receipt (§2.2) is the first line: the database refuses to mark an event published without its inbox row, for every tenant. This closes the gap of SR-78 (c), in which the relay could not see a tenant whose events were all suppressed. What stays possible is to hold an event back, or to remove the constraints with owner rights.

| Check | Who | When | Finds |
|---|---|---|---|
| Both receipt constraints exist and are validated | The relay, at startup | Every start | Constraints that were removed |
| Published rows without an inbox row, per tenant, with the app string | The relay | At startup and at the end of a run-once run | Nothing while the constraints hold. **It still cannot see a tenant without a waiting event** (proven, §8.8). Kept because SR-78 (c) asks for it |
| The same for all tenants, **plus every quarantined event of any age and every event waiting longer than the limit** | Operator step, superuser over the Unix socket, read only | On demand, and before gate evidence is taken | Suppressed and held events of any tenant |
| The same through the inspector (D-06) | Tests | Every relay test | As above |

A finding is an alert with the event id and tenant id. Nothing is repaired automatically.

**Rules of the operator check and the inspector check (SR-85 item 1).**

1. Every quarantined event is reported, whatever its age. There is no release in S02 (D-49), so it stays a finding.
2. Every waiting event is reported when its `occurred_at` is older than the limit. The limit is **1 hour** (3600 s), in `REVENUEOS_HELD_EVENT_LIMIT_SECONDS`.
3. The limit is at least `max_attempts` × (`lease` + `backoff_cap`). With the values of §3.1 this is 8 × (60 + 300) s = 2880 s, or 48 minutes. So a normal retry is not reported. The relay refuses to start if its settings give more than the limit. The check refuses a limit below 2880 s.
4. The check runs before gate evidence is taken. Its output, with 0 findings, goes into `docs/evidence/S02_GATE.md`. If the check cannot run, that is not a clean result.

Command: `infra/local/s02-operator.sh check-events`. Exit 0 is no finding, 3 is findings, 1 is a failure, 2 is refused. The operator check and `revenueos_persistence.held_events` (for the inspector) use one query file.

**Residual (SR-85 item 3).** A quarantine alert comes from the relay process itself. A relay that has been taken over can quarantine or delay an event and stay silent. Then only the operator check finds it, and only when somebody runs it. This is accepted for local S02 only and **expires before S03**: from S03 a monitor outside the relay process must raise an alert on held events (S02-SEC-62).

---

## 4. Crash table

"Killed" is SIGKILL by the process to itself at a fixed point in the code, honoured only in the test profile (D-12). Each row was run once with a scratch relay (§8.5). The product test must repeat it with the real relay on the throwaway stack (`tests/fixtures/fi_stack.sh`), read through the inspector.

| # | Kill point | State left behind | Recovery | Deliveries / effects | Test |
|---|---|---|---|---|---|
| K1 | Before the claim | Unpublished, no lease, attempts 0 | Next run delivers at once | 1 / 1 | `relay_kill_before_claim` |
| K2 | Claim sent, not committed | Same as K1 | Same as K1 | 1 / 1 | `relay_kill_before_claim_commit` |
| K3 | Claim committed, nothing delivered | Leased, attempts 1, inbox empty | After the lease ends; attempts 2 | 1 / 1 | `relay_kill_after_claim` |
| K4 | Inside the consumer transaction, before commit | As K3: inbox and effect both rolled back | As K3 | 1 / 1 | `consumer_kill_before_commit` |
| K5 | Consumer committed, not acknowledged | Leased, attempts 1, inbox row present | Delivered again; the inbox skips the effect | 2 / 1 | `relay_kill_after_deliver` |
| K6 | Acknowledgement and receipt sent, not committed | As K5; `published_at` and `delivered_by` both still NULL | As K5 | 2 / 1 | `relay_kill_before_ack_commit` |
| K7 | Acknowledgement and receipt committed | Published with receipt, no lease | Nothing to do | 1 / 1 | `relay_kill_after_ack` |
| K8 | PostgreSQL killed while a lease is held | Committed state survives WAL recovery | Runs fail until the database is back, then as K5 | 2 / 1 | `db_kill_during_lease` |
| K9 | Relay dies on this event every time | Attempts rise by 1 per claim, no failure recorded | Sweep quarantines it at the limit; the other events of its first batch lose one attempt and are delivered (§3.3) | 0 / 0, alert | `relay_poison_kill` (sweep proven without real kills, §8.4) |
| K10 | Process hangs longer than the lease | Another relay takes the event over | The late acknowledgement changes 0 rows | up to 2 / 1 | `relay_slow_past_lease` |
| K11 | API dies between goal update and event insert | Nothing: one transaction | Client repeats with the same key | 0 / 0 | contract NEG-38 (**UNVERIFIED**) |
| K12 | Purge dies during the DELETE | Nothing deleted: one transaction | Next run | — | `purge_kill` (**UNVERIFIED**) |
| K13 | Migration 0003 fails half way | 0002 intact | Fix the cause, run again | — | proven, §8.1 |
| K14 | Consumer claims success but its inbox row was never committed (a fault) | Acknowledgement refused with 23503; leased, attempts 1, not published | After the lease ends, delivered again | 1 / 1 after repair | `consumer_no_receipt` (fault proven, §8.8) |

No crash can leave a published event without a receipt: both are written by one statement, and the constraints check it.

Assertions for K1 to K8: every seeded event is published and has a receipt; the inbox has no event that was not seeded; exactly one effect per event; deliveries ≤ attempts. While a lease is live after a kill, a run-once relay exits 4 and changes nothing (seen for K3 to K6).

---

## 5. Purge job

| Topic | Rule |
|---|---|
| What | `DELETE FROM goal_requests`, without a condition, as `revenueos_purge`. The policy limits it to rows with `expires_at <= now()` (database clock), in all tenants. |
| Why no `WHERE` | A condition on `expires_at` needs SELECT, which D-37 does not give. The statement with a WHERE fails with 42501 (proven). |
| 7 days | Fixed in S01: CHECK `expires_at = created_at + interval '7 days'` (D-23). The app role cannot change a stored row. |
| May touch | Expired rows of `goal_requests`: goal creation keys and command keys |
| May not touch | Anything else. All other tables refuse both SELECT and DELETE (proven). It never sets `app.tenant_id`; if it did, unexpired rows would still be safe through the restrictive policy (proven). |
| Output | One line with the number of deleted rows, and no ids. Exit 0, also for 0 rows. |
| Startup check | Role, exact grants, and both policies with their exact text; otherwise it refuses (§1.6, SR-77) |
| How it runs | A command, `revenueos-purge`, started by an operator or a test. Scheduling is not part of S02. |
| Two at once | CONNECTION LIMIT 1 refuses the second (proven) |
| Request with the same key during a purge | Waits for the purge to commit, then counts as new (proven). If it waits longer than `lock_timeout`, 503. |
| Late purge | Keys stay valid until the job runs, so the real window is *at least* 7 days |
| Limit | One statement deletes everything that is due. If it exceeds `statement_timeout`, nothing is deleted and it fails every time. Alert on failure (Q-163: open, default D-37 as it stands). |

---

## 6. Negative cases

Each is run as the named role itself, in a transaction that is rolled back unless the case needs a commit. "42501" is `insufficient_privilege`. P = proven in §8 on the scratch schema; U = UNVERIFIED. None is a product test yet. The security reviewer's `S02-SEC-nn` list (D-41) is separate.

**Roles**

| ID | Do | Expect | |
|---|---|---|---|
| N-01 | Relay: SELECT from each of `goals`, `goal_requests`, `tenants`, `audit_log`, `domain_events`, `consumer_inbox`, `alembic_version`, without and with a tenant context | 42501 each | P |
| N-02 | Relay: SELECT `payload`, `actor_id`, `actor_type`, `event_type`, `event_version`, `correlation_id`, `causation_id`, `trace_id`, `*`, the whole row; filter on `payload`; `RETURNING payload` | 42501 each | P |
| N-03 | Relay: UPDATE each of the 14 envelope columns | 42501 each | P |
| N-04 | Relay: INSERT, DELETE, TRUNCATE, CREATE TABLE, CREATE TEMP TABLE, `SET ROLE` to app or owner | 42501 each | P |
| N-05 | Relay: `SET row_security = off`, then SELECT `id` | 42501, "query would be affected by row-level security policy" | P |
| N-06 | Relay: set `app.tenant_id` to a tenant, then read and un-publish a published row of that tenant | 0 rows; rowcount 0 | P |
| N-07 | Relay: publish with `published_at = now() - interval '1 day'` | 42501 | P |
| N-08 | App in tenant A: update B's goal. App without context: update any goal | rowcount 0, no error; row unchanged | P |
| N-09 | App in tenant A: update each `goals` column outside the five, `tenant_id` first | 42501 | P |
| N-10 | App: UPDATE or DELETE on `outbox_events`, `domain_events`, `consumer_inbox`, `audit_log`, `goal_requests` | 42501 | P |
| N-11 | App: insert an outbox row with `published_at` set | 42501 | P |
| N-12 | App in tenant A: insert an audit row for B; insert an inbox row with B's event | 42501; 23503 | P |
| N-13 | Purge: DELETE and SELECT on every other table; SELECT, UPDATE, INSERT, TRUNCATE, `RETURNING` on `goal_requests` | 42501 each | P |
| N-14 | Purge: set `app.tenant_id` to a tenant that has unexpired rows, then DELETE | Only expired rows are deleted | P |
| N-15 | Drop each restrictive policy in a throwaway database and repeat N-06, N-14 and N-43 | All three now fail: the tests can detect the hole | P |
| N-16 | Compare all policies (name, table, role, command, kind, exact text), all table and column grants of the three roles, and the role attributes and memberships with §1. Then add one column grant; then drop one policy | No difference; then each change is named | scratch P, product test U |
| N-17 | Start the API with the relay or purge string; the relay with the app role in the relay string; any new process with one extra grant | Refuses to start, one line, no value shown | U |

**Schema**

| ID | Do | Expect | |
|---|---|---|---|
| N-18 | 0003 without the roles; 0003 without the copy policies | Fails; database still at 0002 | P |
| N-19 | 0003 on a database with S01 rows of two tenants | Ledger equals outbox row for row; no `m0003` policy is left | P |
| N-20 | Two events with the same goal and version | 23505 | P |
| N-21 | Outbox row without a ledger row | 23503 | P |
| N-22 | `paused` without interrupted status; `cancelled` with one; `paused_budget` with `accepted`; `blocked` with `blocked` | 23514 each | P |
| N-23 | Token without lease; published and quarantined; a sentence as `last_error_code` | 23514 each | P |
| N-24 | Compare every outbox row with its ledger row after a mixed run | All 14 columns equal | U |
| N-25 | For every goal after a mixed run, compare `row_version` with its highest event version | Equal, no gaps | U |
| N-26 | Applied audit row without event; refused audit row without reason | 23514 each | P |

**Relay and purge**

| ID | Do | Expect | |
|---|---|---|---|
| N-27 | Four claimers start together on one event, 200 rounds | Exactly one gets it, every round | P |
| N-28 | N-27 with the repeated conditions removed from the claim | More than one winner in some rounds: the test can detect the fault | P |
| N-29 | Acknowledge with a wrong token, an expired token, an old token after a re-claim, and twice | rowcount 0 each | P |
| N-30 | Record a failure with an old token | rowcount 0 | P |
| N-31 | Versions 1 and 2 unpublished; two claimers | Version 1 once; version 2 only after 1 is acknowledged | P |
| N-32 | Four relays during writes, 60 goals × 9 versions; again with a 20 ms lease | One effect per event, in version order | P |
| N-33 | 12 events of A, then 2 newer of B, `per_tenant` 3 | One batch has 3 of A and 2 of B | P |
| N-34 | An event that always fails | Quarantined at the limit; its later version is held; another tenant's event is delivered | P |
| N-35 | An event of an unknown type; an event whose tenant does not match | Rejected, quarantined at once, no inbox row | a rejecting consumer P; unknown type and mismatch end to end U |
| N-36 | Relay host clock one day wrong | Same result | U |
| N-37 | Settings that break the lease rule of §3.1 | Relay refuses to start | U |
| N-38 | Rows expiring 1 s ago and in 1 s; purge host clock wrong | Only the first is deleted | U (tested with 1 day and more) |
| N-39 | Put marker text in payload and intent; run relay and purge | No marker in any log | U |
| N-40 | Relay an event whose payload has an unknown field, a large integer and a decimal (contract NEG-59) | At the consumer boundary the text equals `payload::text` of the committed row; the dropped field is counted once in the metric (M3) | U |
| N-41 | Purge on a downgraded schema, without a context and in each tenant's context | Deletes 0 rows (42501); startup check and step B refuse; step A refuses if the grant is put back by hand | P |
| N-42 | Relay: publish an event (a) without a receipt; (b) with a receipt but no inbox row, also when it is the tenant's only event; (c) naming an unknown consumer; (d) while the inbox row is not committed; (e) after it is committed, without a context and with another tenant's context | (a) 23514; (b), (c), (d) 23503; (e) rowcount 1 each time | P |
| N-43 | Relay: release, publish, or reset the attempts of a quarantined row, without and with a context | rowcount 0 each; the row stays visible, its later version stays held | P |
| N-44 | Step B before 0003; step B with one purge policy altered | Refused, no grant made | P |
| N-45 | Count log records in a run with success, failure, rejection, sweep and a missing receipt | One record per state change, no payload | scratch P, product test U |
| N-46 | 0003 on a database with one S01 event already marked published | Stops with 23514; database still at 0002; no receipt written | P |
| N-47 | Downgrade with only an inbox row left; with only a quarantined event left | Refused each time; database still at 0003 | P |
| N-48 | Start the relay with no consumer, and with two | Refuses to start | U |
| N-49 | Drop both receipt constraints in a throwaway database; suppress a tenant's only event | The suppression succeeds, the operator check finds it, and adding the CHECK again fails. The relay's startup check refuses | P; startup refusal U |
| N-50 | Consumer reports success without an inbox row | `receipt_missing`; not published; delivered again after the lease | P |
| N-51 | Relay sets `next_attempt_at` or `claimed_until` to infinity, or to more than 300 s from now, on a waiting event | 42501. 300 s is allowed. An event that waits longer than the limit is listed by the operator check | P in S02-T2 (`test_s02_roles_db.py`); the run in §8.8 is from before `bounded_wait` |

---

## 7. Questions and rulings

The question IDs are those of `docs/architecture/ADR_QUESTIONS.md`.

### 7.1 Ruled by the owner, 2026-12-25

| # | Question | Ruling |
|---|---|---|
| OQ-1 | Q-159 | **D-48.** "One policy" means one policy that grants access. More policies are allowed if they only restrict. Here: one that grants and two that restrict for the relay (§1.4) |
| OQ-6 | Q-160 | **D-49.** Nobody may release a quarantined event in S02. The database enforces this for the relay role (§1.4), and the downgrade guard keeps it from happening by a downgrade and upgrade (§2.7) |
| OQ-7 | Q-161 | **D-50.** Events of a suspended tenant are delivered in S02. The owner decides again before S03 |
| OQ-10 | Q-162 | **D-51.** The API and migration 0003 are updated together. Accepted only while everything runs locally |

### 7.2 Answered by the security reviewer

| # | Question | Decision |
|---|---|---|
| OQ-2 | One process holds the relay and the app string (F3) | Accepted for local S02 only, as risk SR-83 (§9.3) |
| OQ-3 | The app role has no SELECT on `audit_log` | Accepted: INSERT only, with the compensating tests of §1.7 |
| OQ-5 | Two owner-only policies inside the uncommitted migration (§2.7) | Accepted, with the CHECK guard and the check that no `m0003` policy is left |
| OQ-11 | SR-78 (c) cannot be complete with the S02 roles | Review §5.2: the partial check is not enough on its own, and no role is widened. The delivery receipt (SR-84) is now in §2.2 and proven in §8.8; the operator and inspector checks stay as the second line. SR-78 (c) stays open until the reviewer has re-checked it and the product test N-42 passes |

### 7.3 Open

| # | Question | Default applied | For |
|---|---|---|---|
| OQ-4 | Q-163: may the purge role get SELECT, so that it can work in batches? | No; D-37 stands | Owner |
| OQ-8 | Q-170: are the values of §3.1 accepted as starting settings? | As written; unmeasured, revisit after the first baseline | Orchestrator |
| OQ-9 | Two new passwords are needed in the owner's `infra/local/.env`, and `run-with-env.sh` and the rotation script must know them | The owner adds them before the first build. Agents do not read or edit that file. The operator step refuses until they exist | Owner |
| — | The two dated D-27 sections for the connection strings of §1.6 | **Not done.** 0003 is not written before they exist | Owner |

---

## 8. Proof

### 8.1 Setting and migration

Container of its own, name `s02db-proof-…`, random loopback port, random passwords, removed afterwards. Image `mirror.gcr.io/library/postgres:17.12-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7`, as in `infra/local/docker-compose.yml`. Owner, app role and databases came from the repository's own `infra/local/db/init`. Migrations 0001 and 0002 and `env.py` were copies of the repository files; 0003, the role scripts and the relay were scratch files. All of §8 was run again with the delivery receipt (SR-84) in place, on two fresh containers: `run_all.sh` for §8.1 to §8.7 and `run_sr.sh` for §8.8, in `/tmp/claude-0/s/832309527989/scratchpad/s02db/` (temporary; it will be deleted). Text in quoted output is unchanged; longer output is shortened where marked `[…]`.

```text
$ alembic upgrade 0002_paused_budget
0002_paused_budget
S01-shaped rows: 3 goals + 3 goal_requests + 3 outbox_events for each of 2 tenants
$ upgrade head with one S01 row that is already published
UPDATE 1
check constraint "outbox_events_published_needs_receipt" of relation "outbox_events" is violated by some row
   now at: 0002_paused_budget
$ upgrade head, relay and purge roles missing
role "revenueos_relay" does not exist
   now at: 0002_paused_budget
$ operator step A (roles_before.sql)
ok
$ operator step B before 0003
ERROR:  step B refused: the two purge policies are missing or differ
 purge_has_delete 
------------------
 f
$ upgrade head without the two backfill policies
check constraint "m0003_all_copied" of relation "outbox_events" is violated by some row
   now at: 0002_paused_budget
$ upgrade head
   now at: 0003_s02_events (head)
$ operator step B (roles_after.sql)
GRANT
 outbox | ledger | differ | leftover_policies | entered_null 
--------+--------+--------+-------------------+--------------
      6 |      6 |      0 |                 0 |            6
$ python3 tests/ci/check_migrations.py --migrations-dir <scratch>/migrations
migration-safety-scan: 5 file(s) scanned, 0 finding(s)
exit 0
```

For the published row, step A was run first and undone afterwards, so that the next case really had no roles.

Finding F4, from the first draft of 0003, which had the foreign key but not the CHECK guard and was run without the policies. The migration *succeeded*:

```text
          conname           | convalidated | children | parents 
----------------------------+--------------+----------+---------
 outbox_events_in_ledger_fk | t            |        6 |       0
```

The first draft was run on an earlier container of the same kind; the block above is from that run.

### 8.2 Roles

`p1_roles.py` logs in as each role over TCP and rolls every write back. 88 probes, all as expected. Extract:

```text
-- relay: what it can see
ok   unpublished events, tenants seen, no context               rows=[(9, 2)]
-- relay: other tables
ok   SELECT count(*) FROM goals                                 42501 permission denied for table goals
ok   SELECT 1 FROM goals (context A)                            42501 permission denied for table goals
ok   SELECT count(*) FROM goal_requests                         42501 permission denied for table goal_requests
ok   SELECT count(*) FROM audit_log                             42501 permission denied for table audit_log
ok   SELECT count(*) FROM domain_events                         42501 permission denied for table domain_events
[…]
ok   SELECT payload FROM outbox_events                          42501 permission denied for table outbox_events
ok   SELECT actor_id FROM outbox_events                         42501 permission denied for table outbox_events
ok   SELECT event_type FROM outbox_events                       42501 permission denied for table outbox_events
ok   filter on payload                                          42501 permission denied for table outbox_events
[…]
ok   UPDATE outbox_events SET tenant_id                         42501 permission denied for table outbox_events
ok   UPDATE outbox_events SET payload                           42501 permission denied for table outbox_events
[…]
ok   row_security=off, SELECT id                                42501 query would be affected by row-level security policy for table "outbox_events"
ok   published row visible, context A set by the relay          rows=[(0,)]
ok   publish with a time other than now()                       42501 new row violates row-level security policy for table "outbox_events"
-- app: goals
ok   transition B's goal in context A                           rowcount=0
ok   transition A's goal, no context                            rowcount=0
ok   transition own goal in context A (positive control)        rowcount=1
ok   UPDATE goals SET tenant_id (context A)                     42501 permission denied for table goals
[…]
ok   INSERT a pre-published event                               42501 permission denied for table outbox_events
ok   INSERT audit row for a suspended tenant, own context       rowcount=1
ok   INSERT audit row for B in context A                        42501 new row violates row-level security policy for table "audit_log"
ok   inbox: B's event id under tenant A                         23503 insert or update on table "consumer_inbox" violates foreign key constraint "consumer_inbox_event_fk"
BAD probes: 0
```

### 8.3 Policy conditions and the purge role

```text
1. relay policy written as 'published_at IS NULL' only
   acknowledge -> 42501 new row violates row-level security policy for table "outbox_events"
2. relay policy as designed, but without the restrictive companion
   acknowledge -> rowcount=1
   published row, no context        -> [(0,)]
   published row, relay sets ctx A  -> [(1,)]
   un-publish it, relay sets ctx A  -> rowcount=1
3. with the restrictive companion
   published row, relay sets ctx A  -> [(0,)]
   un-publish it, relay sets ctx A  -> rowcount=0
4. purge role
   before                                -> (expired, live) A=(2, 6) B=(1, 4)
   DELETE FROM goals                     -> 42501 permission denied for table goals
   […]
   SELECT 1 FROM goal_requests                         -> 42501 permission denied for table goal_requests
   DELETE FROM goal_requests WHERE expires_at <= now() -> 42501 permission denied for table goal_requests
   TRUNCATE goal_requests                              -> 42501 permission denied for table goal_requests
   DELETE, purge sets ctx A (rolled back)  -> rowcount=3
   same WITHOUT the restrictive companion  -> rowcount=9
   DELETE FROM goal_requests (committed)   -> rowcount=3
   after                                 -> (expired, live) A=(0, 6) B=(0, 4)
   second purge connection -> too many connections for role "revenueos_purge"
5. purge holds an uncommitted delete of a key while the API re-uses that key
   waited for the purge: True | then inserted a new record: True
```

The 9 rows are the 3 expired ones plus all 6 unexpired rows of tenant A.

### 8.4 Lease, token, order, bound, quarantine

```text
1. order: v1 and v2 unpublished, claimed versions: [1] | second claimer gets: []
2. wrong token ack: 0 | right token ack: 1 | same ack again: 0
   after the ack, claimed versions: [2]
3. lease expired, nobody re-claimed: ack with the expired token: 0
   re-claimed: attempts 2 | new token differs: True | old token ack: 0 | old token nack: 0 | new token ack: 1
4. 12 events in A, then 2 newer in B; per_tenant=3 batch=10: claimed A = 3  B = 2
5. event e1 always fails, max_attempts=3, no backoff; e2 is a later version of the same goal; eB another tenant
published=1 leased_or_waiting=0 quarantined=1 held=1
   e1 (published, leased, attempts, quarantine): (False, False, 3, 'attempts_exhausted') 
   e2: (False, False, 0, None) 
   eB: (0,) rows still unpublished
6. three claims whose relay died (never nacked), max_attempts=3: claim now returns 0 | sweep: 1 | state: (False, False, 3, 'attempts_exhausted')
7. after a nack with base=30: claimable now: False | wait set by the database (s): 30
8. constraints: token without lease: 23514 outbox_events_lease_pair
   published and quarantined: 23514 outbox_events_one_end_state
   free text as error code: 23514 outbox_events_error_code_form
   second event for the same version: 23505 domain_events_aggregate_version_key
```

Line 3 waited for a real lease of 1 second to end. In line 6 the dead relays were simulated by claims with a lease of 0 seconds, not by killed processes.

### 8.5 Concurrency and crashes

```text
1. overlapping claim transactions: R1 10 R2 10 rows; in both: 0
2. barrier race: 200 rounds, 4 claimers, one claimable event per round
   claimers that got the event, per round: {1: 200}
3. soak, 4 relays at a time, 540 events, lease 60 s
   events: 541 | deliveries: 541 | effects: 541 | events without exactly one effect: 0
   effects out of version order: 0 | any delivery of version N before the effect of N-1: 0 
4. soak, same, lease 20 ms so that leases expire during delivery
   events: 540 | deliveries: 722 | effects: 540 | events without exactly one effect: 0
   effects out of version order: 0 | any delivery of version N before the effect of N-1: 0 
```

In both soaks one process did most of the deliveries (480 of 541, and 491 of 722). The barrier race is the stronger evidence for claims; the soak shows order and single effect under duplicates. The 541st event in soak 3 is most likely one that an earlier probe had left waiting for its next attempt.

The same checks with one part of the claim removed, to show that they can fail:

```text
as designed                                    versions of one goal claimed together: [1]  claimers per event (300 rounds): {1: 300}
conditions not repeated in the locking step    versions of one goal claimed together: [1]  claimers per event (300 rounds): {1: 160, 2: 137, 3: 3}
no FOR UPDATE SKIP LOCKED                      versions of one goal claimed together: [1]  claimers per event (300 rounds): {1: 3, 2: 11, 3: 68, 4: 218}
no earlier-version check                       versions of one goal claimed together: [1, 2]  claimers per event (300 rounds): {1: 300}
```

Kill points, scratch relay in run-once mode (`exit -9` is SIGKILL). Three of seven shown; the other four match §4:

```text
after_claim             exit -9   published=False leased=True  attempts=1 inbox=0 deliveries=0 effects=0
                        restart, lease live -> exit 4: published=False leased=True  attempts=1 inbox=0 deliveries=0 effects=0
                        lease expired       -> exit 0: published=True  leased=False attempts=2 inbox=1 deliveries=1 effects=1
consumer_before_commit  exit -9   published=False leased=True  attempts=1 inbox=0 deliveries=0 effects=0
                        restart, lease live -> exit 4: published=False leased=True  attempts=1 inbox=0 deliveries=0 effects=0
                        lease expired       -> exit 0: published=True  leased=False attempts=2 inbox=1 deliveries=1 effects=1
after_deliver           exit -9   published=False leased=True  attempts=1 inbox=1 deliveries=1 effects=1
                        restart, lease live -> exit 4: published=False leased=True  attempts=1 inbox=1 deliveries=1 effects=1
                        lease expired       -> exit 0: published=True  leased=False attempts=2 inbox=1 deliveries=2 effects=1
K8 PostgreSQL killed with SIGKILL while a lease is held
   before: published=False leased=True  attempts=1 inbox=1 deliveries=1 effects=1
   relay run while the database is down: exit 1
   after restart: published=False leased=True  attempts=1 inbox=1 deliveries=1 effects=1
   relay run: exit 0 published=True  leased=False attempts=2 inbox=1 deliveries=2 effects=1
```

"Lease expired" was set with the relay string here, as in §3.6.

### 8.6 Catalog, constraints, plans, dispatcher

```text
assert_db_role_safe(revenueos_relay): passes; memberships=0 owned_relations=0
assert_db_role_safe(revenueos_purge): passes; memberships=0 owned_relations=0
rls_catalog_problems() of today's code:
   goal_requests.goal_requests_purge: USING is '(expires_at <= now())', expected […]
   outbox_events.outbox_events_relay: USING is '((published_at IS NULL) OR (published_at = now()))', expected […]
   outbox_events.outbox_events_relay_no_release: USING is '(quarantined_at IS NULL)', expected […]
   […]
paused without interrupted_status: 23514 goals_interrupted_status_presence
cancelled with interrupted_status: 23514 goals_interrupted_status_presence
paused_budget with interrupted_status=accepted: 23514 goals_interrupted_status_origin
blocked with interrupted_status=blocked: 23514 goals_interrupted_status_origin
paused with interrupted_status=paused: 23514 goals_interrupted_status_values
cancelled, entry time removed: 23514 goals_status_entered_known
S01 store.py shape (outbox row, no ledger row): 23503 outbox_events_in_ledger_fk
applied audit row without an event: 23514 audit_log_event_iff_applied
refused audit row without a reason: 23514 audit_log_refusal_iff_refused
new owner table without a REVOKE: app has UPDATE = True
```

From a separate script:

```text
dispatcher given A's event id with tenant B: no row, rejected
transaction_timeout=1s, transaction open 1.5 s: TransactionTimeout 25P04
```

Relay connections beyond the limit of 5 are refused (`too many connections for role "revenueos_relay"`). Claim plan, `EXPLAIN (ANALYZE)` as the relay: backlog of 20,004 rows, sequential scans, 31.4 ms; 50 unpublished rows, `Index Scan using outbox_events_relay_idx`, 0.57 ms.

### 8.7 Key space and downgrade

```text
command key re-used for goal creation: 23505 goal_requests_tenant_key_uniq
1. audit row present
check constraint "m0003_down_audit_empty" of relation "audit_log" is violated by some row
   now at: 0003_s02_events (head)
2. inbox rows and published events present
check constraint "m0003_down_inbox_empty" of relation "consumer_inbox" is violated by some row
   now at: 0003_s02_events (head)
   one inbox row left, nothing published
check constraint "m0003_down_inbox_empty" of relation "consumer_inbox" is violated by some row
   now at: 0003_s02_events (head)
3. quarantined events present
check constraint "m0003_down_no_quarantine" of relation "outbox_events" is violated by some row
   now at: 0003_s02_events (head)
4. a goal has moved
check constraint "m0003_down_no_goal_moved" of relation "goals" is violated by some row
   now at: 0003_s02_events (head)
5. a command key record exists
check constraint "goal_requests_response_status_check" of relation "goal_requests" is violated by some row
   now at: 0003_s02_events (head)
6. none of them
   now at: 0002_paused_budget
7. upgrade again
   now at: 0003_s02_events (head)
```

Between the parts, a superuser removed the obstacle just shown, so each guard is tested without the ones before it.

### 8.8 Purge grant, third policy and delivery receipt (SR-77, SR-78, SR-79, SR-84)

**Purge role, step B and downgrade (SR-77, N-41, N-44).** Every DELETE is rolled back.

```text
1. at 0003, step B done
   purge startup check, run as the purge role: 2 of 2 policies -> start
   keys: (expired, live) A=(1, 3) B=(1, 3)
   DELETE FROM goal_requests, no context (rolled back) -> rowcount=2
   DELETE FROM goal_requests, context A  (rolled back) -> rowcount=2
   DELETE FROM goal_requests, context B  (rolled back) -> rowcount=2
2. one purge policy widened by hand, then step B
   ERROR:  step B refused: the two purge policies are missing or differ
   restored, step B: GRANT
3. downgrade
   now at: 0002_paused_budget
   purge startup check, run as the purge role: 0 of 2 policies -> refuse
   keys: (expired, live) A=(1, 3) B=(1, 3)
   DELETE FROM goal_requests, no context (rolled back) -> 42501 permission denied for table goal_requests
   DELETE FROM goal_requests, context A  (rolled back) -> 42501 permission denied for table goal_requests
   DELETE FROM goal_requests, context B  (rolled back) -> 42501 permission denied for table goal_requests
   step B: ERROR:  step B refused: the two purge policies are missing or differ
4. the hole of SR-77, for comparison: the same schema with the grant put back by hand
   purge startup check, run as the purge role: 0 of 2 policies -> refuse
   keys: (expired, live) A=(1, 3) B=(1, 3)
   DELETE FROM goal_requests, no context (rolled back) -> rowcount=0
   DELETE FROM goal_requests, context A  (rolled back) -> rowcount=4
   DELETE FROM goal_requests, context B  (rolled back) -> rowcount=4
   step A check: ERROR:  step A refused: the purge role holds DELETE without its two policies
5. upgrade again, before step B
   now at: 0003_s02_events (head)
   purge startup check, run as the purge role: 2 of 2 policies -> start
   keys: (expired, live) A=(1, 3) B=(1, 3)
   DELETE FROM goal_requests, no context (rolled back) -> 42501 permission denied for table goal_requests
   DELETE FROM goal_requests, context A  (rolled back) -> 42501 permission denied for table goal_requests
   DELETE FROM goal_requests, context B  (rolled back) -> 42501 permission denied for table goal_requests
6. step B: GRANT
   purge startup check, run as the purge role: 2 of 2 policies -> start
   keys: (expired, live) A=(1, 3) B=(1, 3)
   DELETE FROM goal_requests, no context (rolled back) -> rowcount=2
   DELETE FROM goal_requests, context A  (rolled back) -> rowcount=2
   DELETE FROM goal_requests, context B  (rolled back) -> rowcount=2
```

Part 4 deletes 4 rows of the tenant, 3 of them live. That is the fault the downgrade's REVOKE prevents.

**Relay with the third policy and the receipt (N-42, N-43, N-45, N-49, N-50).**

```text
1. six waiting events
   exit 0; published=6 leased_or_waiting=0 quarantined=0 held=0
   log records: {'acknowledged': 6}
   one record: {"change": "acknowledged", "event_id": "ca4a23b9-8ef1-4400-907c-58bf972059d4", "tenant_id": "019b1a00-5eed-7000-8000-00000000000a"}
2. e1 always fails (limit 3, no backoff), e2 is a later version of its goal
   exit 5; published=2 leased_or_waiting=0 quarantined=2 held=1
   log records: {'failed': 2, 'quarantined_rejected': 1, 'acknowledged': 2, 'quarantined_attempts_exhausted': 1}
   e3 was rejected by the consumer. (attempts, quarantine, leased): e1 (3, 'attempts_exhausted', False) e2 (0, None, False) e3 (1, 'rejected', False)
3. e6 claimed 3 times by relays that never came back (lease 0 s)
   exit 5; published=0 leased_or_waiting=0 quarantined=3 held=1
   log records: {'sweep_quarantined': 1}
   e6 (3, 'attempts_exhausted', False)
4. can the relay release a quarantine?
   release e1, no context                     -> rowcount=0
   release e1, relay sets context A           -> rowcount=0
   publish e1 while quarantined               -> rowcount=0
   reset attempts of e1                       -> rowcount=0
   quarantined rows the relay still sees: 3 | claimable now (e2 is held): 0
   the same without outbox_events_relay_no_release:
   release e1, no context                     -> rowcount=1
   release e1, relay sets context A           -> rowcount=1
   publish e1 while quarantined               -> rowcount=1
   reset attempts of e1                       -> rowcount=1
5. delivery receipt (SR-84), as the relay role; every write rolled back unless noted
   publish without a receipt                                          -> 23514 outbox_events_published_needs_receipt
   publish naming delivery_probe, no inbox row                        -> 23503 outbox_events_receipt_fk
   same, relay sets context A                                         -> 23503 outbox_events_receipt_fk
   publish naming a consumer that does not exist                      -> 23503 outbox_events_receipt_fk
   receipt on a row that is not published                             -> 23514 outbox_events_published_needs_receipt
   inbox row written by the consumer, not yet committed               -> 23503 outbox_events_receipt_fk
   the same after the consumer has committed                          -> rowcount=1
   event of B with an inbox row, relay has no context                 -> rowcount=1
   event of B, relay sets context A                                   -> rowcount=1
   event of B, committed                                              -> rowcount=1
   owner without a context sees inbox rows (FORCE): 0 | relay: SELECT -> 42501
   constraints, read by the relay role itself: [('outbox_events_published_needs_receipt', True), ('outbox_events_receipt_fk', True)]
6. a tenant whose only event the relay tries to suppress
   publish it without delivery                                        -> 23514 outbox_events_published_needs_receipt
   publish it with an invented receipt                                -> 23503 outbox_events_receipt_fk
   after a normal relay run: published = True
7. a faulty consumer reports success for e10 but wrote no inbox row
   exit 4; published=0 leased_or_waiting=1 quarantined=3 held=1
   log records: {'receipt_missing (23503)': 1}
   e10 (1, None, True)
   lease expired, consumer repaired
   exit 5; published=1 leased_or_waiting=0 quarantined=3 held=1
   log records: {'acknowledged': 1}
8. what the relay role can still do to hold an event back (rolled back)
   next_attempt_at = infinity                                         -> rowcount=1
   quarantine it as rejected                                          -> rowcount=1
   operator check (published without inbox, quarantined, waiting longer than 0 s): 0, 3, 2
9. the same suppression with both constraints dropped: what the receipt prevents, and who would notice
   tenant D: publish without delivery                                 -> rowcount=1
   relay run with its own check (D has no waiting event)
   exit 5; published=0 leased_or_waiting=0 quarantined=3 held=1
   log records: {}
   operator check: 1, 3, 1
   adding the CHECK again: 23514 outbox_events_published_needs_receipt
```

In part 8 the two waiting events are e2, held behind e1, and the new event. The two changes above it were rolled back, so the check does not show them. In part 9 the operator check finds the suppressed event; the relay's own check does not, because it cannot see tenant D.

**Pinned catalog (N-16), scratch version.**

```text
as migrated, with step B: grants 56, policies 12, roles 3; differences: 0
one extra column grant: grants 57, policies 12, roles 3; differences: 1
   + ('revenueos_relay', 'outbox_events', 'payload', 'SELECT')
one restrictive policy missing: grants 56, policies 11, roles 3; differences: 1
   - ('goal_requests', 'goal_requests_purge_limit', 'RESTRICTIVE', '{revenueos_purge}', 'DELETE', '(expires_at <= now())', None)
```

### 8.9 Not proven

- Anything with product code: `apps/api`, a real relay, a real purge command, startup checks, logs. The proof used scratch SQL and scratch Python.
- The S01 test suites and gates against the 0003 schema. §1.7 comes from reading the tests and from one run of `rls_catalog_problems()`.
- Payload delivery without change (SR-71): the scratch relay did not compare payloads.
- The relay's startup checks on the receipt constraints and the number of consumers, the dropped-field metric (M3), exit code 6, and the extended migration check (SR-80).
- The items marked UNVERIFIED or U above.
- The proof was run by the author of this design. It does not replace the security reviewer's own run.

---

## 9. Conditions from the security review

From `docs/evidence/S02_SECURITY_REVIEW.md` §3.4, §4.4 and §5.2. The implementation tickets must carry them.

### 9.1 Before the first S02 code pull request

| ID | Condition |
|---|---|
| M6 | The product tests for N-16, N-17, N-24, N-25, N-39, N-40, N-41 and N-42 are in the reviewer's `S02-SEC-nn` list (D-41). |

### 9.2 Before S02 code merges

| ID | Condition | Where |
|---|---|---|
| SR-80 | `check_migrations.py` gets the pinned policy list and the grant rule, with the reviewer's probe migration as a self-test that gives 8 findings: the six of review §4.2, plus dropping either receipt constraint outside the 0003 downgrade (SR-86). | §2.8 |
| SR-84 | The delivery receipt is in 0003 and in the acknowledgement; N-42 passes as a product test. The operator and inspector checks stay as the second line. Until then SR-78 (c) stays open. | §2.2, §3.5, §3.8 |
| SR-81 | The S01 assertions are widened, not dropped. The privilege test compares the full table and column grants with §1.2. The `audit_log` exception is paired with positive tests. | §1.7 |
| M7 | Writes to `audit_log` never use `RETURNING`. Migration 0003 and the API ship in one change. | §2.6, §2.7 |
| SR-85 | The operator check and the inspector check report every quarantined event and every event waiting longer than 1 hour. The relay refuses settings that do not fit the limit. The output with 0 findings is in the gate record. | §3.8 |
| M3 | Every consumer counts dropped payload fields in a metric, without names or values. | §3.4 |

### 9.3 Recorded risks

| ID | Risk | Until |
|---|---|---|
| SR-82 (Low, residual) | Row counts across all tenants are visible to every role. | Revisit before any pilot with more than one real tenant (§1.3) |
| SR-84 limit | The receipt proves one consumer. | The stage that adds a second consumer (§2.9) |
| **SR-85 residual (accepted for local S02 only)** | A relay that has been taken over can hold an event back without an alert. Only the operator check finds it (§3.8). | **Expires before S03.** By then a monitor outside the relay process raises an alert on held events (S02-SEC-62) |
| **SR-83 (Medium, accepted by the security reviewer for local S02 only)** | One relay process holds the relay and the app string. Whoever takes it over can read and write every tenant, within the app role's rights. | **Expires at the first non-local deployment.** By then the dispatcher runs as a separate process, or the owner has ruled on a separate design |

---

## 10. Build sketch: relay, dispatcher and purge command (S02-T5)

Added 2026-12-25, before the code. Package `apps/workers`, module `revenueos_workers`. Sections 1 to 5 stay the contract. This section fixes what they left open. An item marked **(added)** is not in sections 1 to 9 and needs the reviewer's check.

### 10.1 Commands

| Command | Strings it must have | Any other `REVENUEOS_…DATABASE_URL` |
|---|---|---|
| `revenueos-relay` (loop) and `revenueos-relay --once` | `REVENUEOS_RELAY_DATABASE_URL`, and `REVENUEOS_APP_DATABASE_URL` for the dispatcher only (S02-ratified §5) | Refuses, also when the value is empty |
| `revenueos-purge` | `REVENUEOS_PURGE_DATABASE_URL` | Refuses, also when the value is empty |

Exit codes. Relay with `--once`: 0, 4, 5, 6 as in §3.6. Relay loop: 0 after SIGTERM or SIGINT. Purge: 0. Both: 1 unexpected error, 2 bad setting or usage, 3 refused by a safety check, 7 no database. A refusal prints exactly one line on stderr, `startup_refused:config:<VAR>`, `profile_safety_refused:<check>` or `startup_refused:db_unavailable`, without a value.

`application_name`: `revenueos-relay`, `revenueos-relay-dispatcher` and `revenueos-purge`, one connection each.

### 10.2 Startup checks, in order

| # | Check | Relay | Purge |
|---|---|---|---|
| 1 | `unknown_profile`: not one of the five profiles; unset means `production` | yes | yes |
| 2 | `non_local_profile`: only `local` and `test`, because SR-83 expires at the first non-local deployment **(added)** | yes | no |
| 3 | `other_role_url`: a string that is not in §10.1 is present | yes | yes |
| 4 | `fault_inject`: a test variable of §10.5 is present outside `test`, or is not supported | yes | yes |
| 5 | Settings of §3.1, the lease rule, and `assert_limit_covers_settings`. The limit may not be set above 3600 s **(added)** | yes | no such settings |
| 6 | `consumers`: exactly one consumer, and it is `delivery_probe` (N-48) | yes | — |
| 7 | `db_role`: the user in each string is the expected role; after connecting, `assert_db_role_safe`, `current_user`, and `role_differences` is empty. For the relay this includes both receipt constraints, for the purge command both policies. The relay checks its app connection in the same way | yes | yes |
| 8 | `different_database`: both strings lead to the same database of the same server **(added)**. Otherwise the dispatcher would find no event, and every event would be quarantined for good | yes | — |

### 10.3 Dispatcher

Order in one transaction of §3.4, with `transaction_timeout` = `dispatch_timeout`: read the event (`payload::text`), let the consumer validate it, insert the inbox row, check the predecessor, apply the effect, commit.

- **The goal must exist in the same tenant (added).** An event whose `aggregate_id` is no goal of its tenant is rejected (S02-SEC-47). There is no foreign key for this.
- **Reject at once** (`rejected`): `event_not_found`, `event_invalid`, `aggregate_not_found`, `predecessor_missing`. **Try again** (`failed`): `dispatch_timeout`, `db_error`, `consumer_error`.
- **No connection for the dispatcher is not a failed attempt (added).** Nothing was tried, so the relay gives the claims back (§10.4) and treats it as an outage. Otherwise a wrong app password would quarantine every event, and nobody may release it (D-49).

### 10.4 Stop and give back

SIGTERM and SIGINT only set a flag. The event in hand is finished: consumer commit and acknowledgement, or a recorded failure. Then the relay gives back each claimed event that it has not started **(added)**: `claim_token` and `claimed_until` to NULL and `attempts - 1`, with the same WHERE as the acknowledgement (token, live lease, unpublished). Outcome `released`. Without this, each restart would cost those events one attempt and one lease time. An event whose delivery has started is never given back. If the process is killed instead, §4 applies.

### 10.5 Test profile only

| Variable | Meaning |
|---|---|
| `REVENUEOS_FAULT_INJECT` | One point. SIGKILL to itself: `relay_kill_before_claim`, `relay_kill_before_claim_commit`, `relay_kill_after_claim`, `consumer_kill_before_commit`, `relay_kill_after_deliver`, `relay_kill_before_ack_commit`, `relay_kill_after_ack`, `relay_poison_kill` (at the start of a delivery), `purge_kill`. Not a kill: `relay_slow_past_lease` (waits until the lease is over, between consumer commit and acknowledgement), `consumer_no_receipt`, `consumer_error` |
| `REVENUEOS_FAULT_EVENT_ID` | Limits a point after the claim to one event, so that one bad event can be tested beside good ones |
| `REVENUEOS_RELAY_TEST_LEASE_MS` | Lease of 10 ms to 300 s that skips the lease rule of §3.1, for tests with a short lease (N-32) |

The module `revenueos_workers.fault_inject` is imported only when the first variable is set in `test`.

### 10.6 Logs (answers S02 test list §8 item 4)

One JSON object per line on stdout. Keys: `ts`, `level`, `logger`, `msg`, `event`, `outcome`, `event_id`, `tenant_id`, `attempts`, `error_code`, `alert`, `check`, `mode`, `profile`, `count`, `total`, `exc_type`, `sqlstate`, `fault_inject`, `batch`, `per_tenant`, `lease_ms`, `max_attempts`. Any other key is dropped. The text of `msg` is a fixed text of this package; the text of another library is replaced. No event type, no goal id, no payload, no token, no exception text.

| `event` | When |
|---|---|
| `delivery` | One per state change. `outcome` as in §3.5, and `released` |
| `metric.event_payload_fields_dropped` | M3: number of dropped fields, no names |
| `reconciliation` | One per finding of §3.8, with `alert`; and one summary with `count` |
| `purge` | One line per run, `count` = deleted rows |
| `startup`, `stop`, `run_once`, `db_unavailable`, `startup_check` | Process records |

### 10.7 Negative cases

| ID | Do | Expect |
|---|---|---|
| N-52 | Relay or purge with a string that is not in §10.1, also empty; relay without one of its two | Exit 3; exit 2 for a missing one; no connection was made |
| N-53 | App string in the relay variable, relay string in the app or purge variable; one extra grant; a purge policy or receipt constraint changed or gone | Exit 3 `db_role`; no event changed, no row deleted |
| N-54 | Lease, attempts, backoff or limit outside §3.1; a test variable outside `test`; profile unset or `staging` | Exit 2 or 3 before connecting |
| N-55 | The two strings lead to different databases | Exit 3; no event changed |
| N-56 | Kill at each point of §10.5, then run again after the lease | The table in §4 |
| N-57 | Four relays on one queue while events are written, with a short lease | One inbox row per event, in version order; deliveries ≤ attempts |
| N-58 | A lease that ends during the work, with and without a second relay | The late acknowledgement changes 0 rows; `lease_lost` |
| N-59 | SIGTERM while a batch is being delivered | Exit 0; the event in hand is published; the others have no lease and their old number of attempts |
| N-60 | The dispatcher cannot connect | Exit 7; attempts unchanged; nothing quarantined |
| N-61 | Marker text in intent, payload field name and payload value; run with success, rejection, failure, sweep and purge | No marker, password or string in any output; every key is in §10.6 |
| N-62 | Event of another tenant's goal; unknown type; `event_version` 2; a decimal number in an unknown field | Rejected and quarantined at once; no inbox row; next tenants go on |
| N-63 | Read the source of the relay part for `payload`, `event_type` and actor columns; imports of the package | None; no network or model library |
| N-64 | Purge: rows that expire 1 s ago and in 1 s; killed before commit; two at once | Only the first is deleted; nothing is deleted; one of the two is refused |
| N-65 | An event that kills the relay every time, claimed together with a good one | Only the bad one is quarantined; the good one is delivered with 2 attempts (§3.3) |

### 10.8 Results with the built relay (2026-12-25)

`apps/workers/tests` on its own throwaway stack (PostgreSQL 17.12, `docker-compose.gate.yml`): 101 tests. They run the real commands as processes. Covered: K1 to K7, K9, K10, K12, K14, N-28 to N-31, N-33 to N-35, N-38, N-40, N-45, N-48, N-49, N-52 to N-65. **Not run here:** K8 (PostgreSQL killed; the data of this stack is in memory, so it needs the failure-injection stack), K11 (API) and K13 (§8.1).

Three changes to the code were tried and the tests found each: without `claimed_until > now()` in the acknowledgement; without the repeated conditions in `locked`, all of them and the lease condition alone; with a duplicate reported as new.

With a 20 ms lease and four relays, single events needed up to 8 attempts, because a delivery takes about as long as the lease. A test with that lease must set `REVENUEOS_RELAY_MAX_ATTEMPTS` higher, for example 50 with `REVENUEOS_RELAY_BACKOFF_CAP_S=1`; otherwise an event can be quarantined correctly and the test fails. Normal settings keep the lease rule of §3.1.
