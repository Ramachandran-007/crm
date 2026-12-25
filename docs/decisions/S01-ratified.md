# S01 Ratified Decision Record (D-01 … D-25)

- **Source:** owner review of `docs/evidence/S00_GATE.md` and `docs/evidence/S00_REVIEW.md`, 2026-12-12 (via session chat).
- **Status:** D-01…D-25 **RATIFIED** (D-15 signed off 2026-12-12; D-20 ratified with conditions in §5.1; D-23 audit retention value deferred to legal before G5).
- **Binding for:** every agent working on S01. Where this record and an earlier artifact disagree, this record wins until the artifact is amended. Conflicts with the master blueprint are recorded here as explicit overrides.

---

## 1. Technical decisions (D-01 … D-12)

| ID | Ratified rule (amendments included) |
|---|---|
| **D-01** Idempotency | UNIQUE `(tenant_id, idempotency_key)`. Each record stores `principal_id` and a **request fingerprint** = method + route + SHA-256 of the canonical body (D-08). A different principal **or** a different fingerprint gets one **identical** 409 body, code `idempotency_key_conflict`, so the response cannot be used to test whether a key exists. Retention follows **D-23 (7 days)**, which supersedes the 24 h first proposed, and is enforced by a purge job. |
| **D-02** Envelope names | Blueprint §9.3 field names become canonical **now**, before any S01 migration. `packages/contracts` `EventEnvelopeV1` is amended to match. One contract test asserts that the outbox columns map 1:1 to the envelope fields. |
| **D-03** Error codes | `ErrorV1.code` set: `unauthenticated` 401, `forbidden` 403, `not_found` 404, `idempotency_key_conflict` 409 (renames `idempotency_conflict`), `payload_too_large` 413, `unsupported_media_type` 415, `validation_failed` 422, `unsupported_goal_type` 422 (D-14), `rate_limited` 429, `internal_error` 500, `dependency_unavailable` 503. 429 and 503 carry `Retry-After`. Contract rule: clients treat an unknown `code` as a generic failure for its HTTP status, so adding codes does not require v2. |
| **D-04** Tenant status | Unknown tenant and bad signature return the **same** 401 body; the reason is logged server-side only. A suspended tenant gets 403. Check order: **authn → tenant status → capability → body limit/parse → validation → idempotency lookup → resource**, so a suspended tenant can never replay a cached 202. |
| **D-05** RLS | The tenant is set only with `set_config('app.tenant_id', $1, true)` (transaction-local). Policies use `NULLIF(current_setting('app.tenant_id', true), '')::uuid` with **both** `USING` and `WITH CHECK`; ENABLE + FORCE RLS on every tenant table. The app role is not the table owner and has no BYPASSRLS. Required test: with no setting, reads return 0 rows and inserts fail. |
| **D-06** Inspector role | Created by **test fixtures only**, never by the migration set. SELECT-only, `default_transaction_read_only=on`, `BYPASSRLS`, scoped to `revenueos_test`. Env var `REVENUEOS_INSPECTOR_DATABASE_URL`. A CI check fails if any migration contains `BYPASSRLS`. |
| **D-07** Security tests | The security reviewer writes the S01 security **test list** (acceptance criteria) **before** S01 implementation starts; the QA agent implements it in `tests/security/`; the reviewer verifies. The feature implementer never writes its own security tests. |
| **D-08** Canonical JSON | **RFC 8785 (JCS)**. Duplicate keys, lone surrogates, NaN/±Inf → 422 before hashing. No Unicode normalization. Max nesting depth **32**; max body size per D-21, giving 413. Money: see §4. |
| **D-09** Concurrent requests | Goal creation is one DB transaction with no external side effect before commit: `INSERT … ON CONFLICT DO NOTHING` on `goal_requests`, then SELECT, so losers wait and return the winner's 202. `lock_timeout` is set (proposed 5 s); on timeout the response is 503 `dependency_unavailable` with `Retry-After`. All identical concurrent requests return 202 with one goal_id. |
| **D-10** 202 body | `{"goal_id", "status": "accepted", "event_id", "outbound_enabled": false, "next": {"action": "poll", "href": "/v1/goals/{id}"}}`. No free-text `next`. |
| **D-11** Synthetic token | EdDSA only; `none` and all HS* rejected. `iss`, `aud`, `kid` pinned; `exp`, `iat`, `nbf` required; lifetime ≤ 15 min; skew ≤ 60 s. At startup, **outside local/test the process refuses to boot if the loaded verification key's fingerprint equals the committed test key**, whatever the profile says. |
| **D-12** Fault injection | Fail closed: an unset `REVENUEOS_ENV` is treated as `production`. The hook is honoured only when `REVENUEOS_ENV=test`, and the process refuses to start if `REVENUEOS_FAULT_INJECT` is set in any other mode. Python has no build-time exclusion, so the runtime guard stays, plus a test that the hook module is not imported outside test. |

### 1.1 Structural rule: one startup guard
D-06, D-11 and D-12 share one rule: **a test-only capability fails closed outside local/test.** Implement a single `assert_profile_safety()` called before the app accepts traffic. It checks:
1. the inspector URL is absent outside local/test;
2. the synthetic key fingerprint is not loaded outside local/test;
3. `REVENUEOS_FAULT_INJECT` is unset outside test;
4. an unset `REVENUEOS_ENV` means production.

One test suite (`tests/security/test_profile_safety.py`) boots the process under each profile and asserts each refusal.

### 1.2 Priority if time is short
**D-05 → D-01 → D-08 → D-11** (cross-tenant leak, duplicate records, silent money rounding, forged identity).

---

## 2. Owner decisions (D-13 … D-25)

| ID | Ratified rule |
|---|---|
| **D-13** Pilot | B2B technology services, synthetic only until G5. Enforced technically: data sources come from an allowlist, and **no ingestion adapter for real sources exists until G5**. |
| **D-14** S01 scope | Only `goal_type = research_accounts`; anything else → 422 `unsupported_goal_type`. Pack pinned to exactly `b2b_technology_services@0.1.0`, no ranges. |
| **D-15** Qualified meeting | ⚠ **Amended definition below (§3); owner signature pending.** Does not change S01 code. |
| **D-16** Channels | Deny-by-default in the policy engine, not a config flag. No channel adapters in S01. Enabling a channel is an audited owner action. India DPDP + TRAI/DLT review is required before any channel goes live. |
| **D-17** Approvers | `requester ≠ approver_1 ≠ approver_2`, compared by **human identity**, not principal. R3 stays blocked while only one named approver exists. Name a second approver before any R3 work is planned ahead of G5. |
| **D-18** Hosting | Decide before G5. Until then design for an **India region** and build nothing region-specific. |
| **D-19** Pooled | Keep silo cheap: `tenant_id` on every table, no global cross-tenant sequences (UUIDv7 IDs), no cross-tenant joins outside the inspector role. |
| **D-20** Security assumptions | ⚠ **Not rubber-stamped.** Ratified only once every assumption in the register (§5) has an owner, a validating control/test and a status. Unvalidated assumptions are logged risks with an expiry. |
| **D-21** Body limit | 64 KiB default, enforced at the edge **before JSON parsing** (413 `payload_too_large`). Per-route limits allowed later. |
| **D-22** Currency | ISO 4217 `currency` column next to every amount, `CHECK (currency = 'INR')` for now. Adding a currency later is a constraint change only. **Money rule (owner, 2026-12-12):** amounts are always integer paise, `0 ≤ n ≤ 2^53−1`; any non-integer or larger value → 422. Rates, unit prices and tax percentages are always **decimal strings** in separately named fields. No field may accept both forms. |
| **D-23** Retention | Idempotency records: **7 days**, storing only fingerprint + response summary, never the request body. Conversations: **30-day placeholder**; purge job built and tested in S01 or S02; legal sets the real value before G5. Audit logs: separate retention class. ⚠ Audit retention value is set by legal before G5; until then audit records are never purged. |
| **D-24** ADRs | Repo numbering plus a mapping table to blueprint §5. In S01, write only the missing ADRs that S01 code depends on (blueprint 009 sandbox-only outbound, 014 PII-safe observability). Time-box 008 (packs) and 013 (HITL) to S02. |
| **D-25** v1.1 | Superseded by v2. **No v1.1 files exist in this repository**, so there is nothing to archive. If they are ever added, they go to `/archive` with a superseded banner, excluded from agent context, plus a carried-over/dropped list. `MIGRATION_FROM_V1_1.md` changes from BLOCKED to CLOSED (superseded). |

---

## 3. D-15: amended definition of a verified qualified meeting (pending owner signature)

A meeting counts as **one verified qualified meeting** when all of the following hold:

1. **Booking receipt:** the calendar provider returned a `provider_event_id`, recorded by the gateway as an external receipt.
2. **Confirmation at start time:** at the meeting's scheduled start, a provider read or signed webhook shows the event still exists and is not cancelled.
3. **Right attendee:** at the start-time check, at least one non-declined attendee is **external** and belongs to the qualified account:
   - their domain is not the tenant's domain, not the vendor's domain, and not a free-mail domain (unless that free-mail contact is verified against the account); and
   - their domain matches a verified domain of the qualified account.
4. **Prior qualification:** the account was qualified with evidence before booking. An immutable `evidence_snapshot_id` is frozen at booking time.
5. **Authorized path:** every outbound action that led to the booking was policy-authorized (receipt chain present).
6. **Counted once:** the dedupe key is `(tenant_id, provider, provider_event_id)`; a reschedule is the same meeting. Cancelling after the meeting was counted writes a **reversal event**; nothing is deleted.
7. In sandbox stages the metric is labelled *simulated*. Attendance is a separate metric.

**Data model reservations (no S01 code):** `provider`, `provider_event_id`, `evidence_snapshot_id`, `confirmed_at_start_at`, reversal events.

Owner: ☒ ratified (signed off 2026-12-12).

---

## 4. Resolutions made by the orchestrator (flag if you disagree)

| Topic | Conflict | Resolution |
|---|---|---|
| Money under JCS (D-08 vs D-22) | D-08 says monetary fields are decimal strings; D-22 allows integer paise. | **Superseded by the owner money rule in D-22.** |
| Idempotency retention (D-01 vs D-23) | 24 h vs 7 days. | 7 days (D-23 states it supersedes). |
| Error code name | Existing contract `idempotency_conflict` vs D-01 `idempotency_key_conflict`. | Rename to `idempotency_key_conflict` in the contract amendment. |
| D-14 code vs `validation_failed` | New 422 code. | Added `unsupported_goal_type` to the D-03 set. |

---

## 5. D-20: security assumptions register (for owner ratification)

Status values: **VERIFIED** (executed evidence exists), **SPECIFIED** (control/test designed, not run), **OPEN** (no control yet), **ACCEPTED-RISK** (logged risk with expiry).

| ID | Assumption | Owner | Validating control / test | Status | Expiry / due |
|---|---|---|---|---|---|
| A-01 | tenant_id comes only from the authenticated principal | Backend; verified by Security reviewer | Contract rejects `tenant_id` (contract tests); SEC-007/008, ACC tenant tests | Contract level **VERIFIED** (337 + 64 tests run); API **SPECIFIED** | S01 exit |
| A-02 | The synthetic token cannot be used outside local/test | Platform SRE + Backend | D-11 fingerprint guard, `assert_profile_safety()`, SEC-001…006/050 | **SPECIFIED** | S01 exit |
| A-03 | Outbound is disabled | Owner + Backend | `outbound_enabled` const false in contract (contract tests); no adapters exist (D-16) | **VERIFIED** at contract level; policy engine **OPEN** (S04/S07) | S04 |
| A-04 | No secrets or real PII in repo, logs, prompts | Platform SRE | Regex scan by reviewer (run); gitleaks/trufflehog in CI (ROS-009) | Partial: regex **VERIFIED**; scanner **BLOCKED** (not installed) | S01 exit |
| A-05 | The PWA is an untrusted client | Frontend + Security | UX contract §9 rules; server-side authz tests (S01 API tests) | **SPECIFIED** | S06 |
| A-06 | App DB role is not owner and has no BYPASSRLS | Platform SRE | Observed in local compose (role attributes printed); SEC-021 automated | Local **VERIFIED**; automated test **SPECIFIED** | S01 exit |
| A-07 | RLS fails closed with missing tenant context | Backend + Security | D-05 NULLIF policy + 0-rows/insert-fails test | **OPEN**: the bug in the blueprint form was reproduced; fix not implemented | S01 exit |
| A-08 | One canonical hash implementation | Domain | Shared canonicalizer + golden vectors; JCS migration (D-08) | **SPECIFIED** (current hash verified, JCS not yet) | S01 start (ROS-002) |
| A-09 | Operators won't type real personal data into `intent` | Owner | Not technically enforceable; intent kept out of logs/outbox (contract verified) | **ACCEPTED-RISK** (RR-05) | G3 |
| A-10 | Model provider terms are acceptable | Security + Legal | Mock adapter only; no real data to models | **ACCEPTED-RISK** (RR-10) | S04 |
| A-11 | Dependencies are not compromised | Platform SRE | Pinned lockfiles, pip-audit/OSV, SBOM in CI (ROS-001/009) | **OPEN** | S01 exit |
| A-12 | Container images are authentic | Platform SRE | Digest pinning (ROS-001) | **OPEN** (tags pinned, digests not) | S01 exit |
| A-13 | Local insider with DB superuser is acceptable | Owner | Synthetic data only (D-13) | **ACCEPTED-RISK** (RR-11) | S09 |
| A-14 | Reviews are independent of implementers | Owner | AGENTS.md rule; reviewer recorded in gate evidence; D-07 | Process **SPECIFIED**; human H2 review **OPEN** | S01 exit |
| A-15 | Fault-injection hook is inert outside test | Backend + Security | D-12 + `assert_profile_safety()` test | **SPECIFIED** | S01 exit |

Owner: ☒ ratified with conditions (2026-12-12), see §5.1.

### 5.1 Conditions of ratification (binding)

1. **A-07 first.** A-07 (RLS fail-closed) is built immediately after the contract amendments and before any tenant-data story. **No tenant-data PR merges until the A-07 test passes** (no tenant set → 0 rows on every tenant table; insert fails).
2. **Verification layer.** Each assumption carries a verification layer: `contract` / `unit` / `integration` / `e2e`. **Only `e2e` counts as VERIFIED.** The statuses above that say VERIFIED at contract or local level are therefore *not* verified under this rule.
3. **S01 exit** requires A-01, A-03, A-06 and A-07 verified **e2e**, each with an evidence link in `docs/evidence/S01_GATE.md`.
4. **Accepted-risk expiry.** A-09 (PII in goal text) and A-10 (provider terms) expire **no later than G5**. A-13 is narrowed: the local superuser is **never** used by the app or the tests; **CI fails if it is** (connection-role check).

| ID | Highest verification layer reached today | Required for S01 exit |
|---|---|---|
| A-01 | contract | **e2e** |
| A-02 | none | integration (startup guard) |
| A-03 | contract | **e2e** |
| A-04 | none (manual regex scan) | CI scanner |
| A-05 | none | — (S06) |
| A-06 | integration (manual, local) | **e2e** |
| A-07 | none | **e2e** |
| A-08 | unit | unit (golden vectors) |
| A-11, A-12 | none | CI |
| A-13 | — | CI superuser-use check |
| A-14 | process | human H2 review |
| A-15 | none | integration |

---

## 6. Pre-S01 contract amendments triggered by this record

These amend existing S00 artifacts. They're done as the first part of ROS-002, before any API or migration code:

1. `ErrorCode`: D-03 set, with the rename to `idempotency_key_conflict`.
2. `EventEnvelopeV1`: blueprint §9.3 field names (D-02), plus the outbox column map test.
3. `canonical_request_hash`: JCS; reject duplicate keys, lone surrogates, depth > 32 (D-08); new golden vectors.
4. `GoalAcceptedV1.next`: structured object (D-10).
5. `GoalCreateV1`: `goal_type` limited to `research_accounts` with 422 `unsupported_goal_type`; pack pinned (D-14); currency `INR` only (D-22); money fields integer paise `0…2^53−1`, non-integer or larger → 422; any rate/price/percentage field is a decimal string with its own name (D-22 money rule).
6. Fix REV-08: 422 responses never include `input` from `errors()`.
7. Fix REV-09: lone surrogate gives 422, not 500 (covered by item 3).
8. QA suite: concurrency expects 202 only (D-09); inspector env var (D-06); 409 code rename; tamper test fix (REV-13).
9. Security reviewer writes the `tests/security/` test list (D-07).

---

## 7. S01 execution order (owner, 2026-12-12)

**Contract amendments (§6) → A-07 → ROS-001 … ROS-010.**

---

## 8. Later owner rulings

| Date | ID | Ruling |
|---|---|---|
| 2026-12-12 | ADR-Q2 (security test list §8) | **Approved.** The test-only inspector role (D-06) is created once by an operator step: `tests/fixtures/create_inspector_role.sh`, run as the PostgreSQL superuser over the container's Unix socket, outside the app and test processes, after the last migration. The app and tests still never connect as the superuser (§5.1(4)), and CI keeps enforcing that. |
| 2026-12-12 | ADR-Q6 | **Accepted permanently, all environments.** `assert_profile_safety()` refuses startup if the app's DB role: is superuser; has BYPASSRLS; is a **member (directly or transitively, via `pg_auth_members`)** of any superuser or BYPASSRLS role; or **owns any tenant table**. |
| 2026-12-12 | DB URL naming | **`REVENUEOS_APP_DATABASE_URL`.** Variables are named by **role**, never by environment; no `TEST_` variants. Same rule for every DSN variable: `REVENUEOS_APP_DATABASE_URL`, `REVENUEOS_MIGRATION_DATABASE_URL`, `REVENUEOS_INSPECTOR_DATABASE_URL`. The environment selects the *value* (e.g. which database), not the name. `REVENUEOS_TEST_DATABASE_URL` and `REVENUEOS_TEST_MIGRATION_DATABASE_URL` are retired. |
| 2026-12-12 | Secret scan scope | **No `docs/**` exclusion; scan everything.** Allowlist only (a) the committed synthetic test key, by **path + fingerprint**, and (b) placeholders explicitly marked `example-*`. Docs that quote DSNs or keys must use `example-*` placeholders. |
| 2026-12-12 | Q-8 Spend caps | **Hard caps, fail closed:** ₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global (all integer paise under the D-22 money rule). The cost is **reserved before each provider call and reconciled after**. On breach: the goal goes to `paused_budget`; new goals get **429 `spend_cap_reached`** with `Retry-After`. Changing a cap is an audited owner action. Enforcement ships with the first provider call (S04); S01 adds the contract surface (error code, goal status). |
| 2026-12-12 | Q-9 Error precedence | **First failing check wins; one code per response.** Order: **413 → 415 → 401 → 403 → 429 → 422 (parse/canonical) → 409 (idempotency) → 422 (validation, all field errors in `details[]`)**. Documented in `ErrorV1` / `HTTP_ERRORS.md`; a test for each adjacent pair. **Supersedes the D-04 order** (body size and content type now come before authn). It still keeps the D-04 property: tenant status (403) is checked before any idempotency lookup. |
| 2026-12-12 | Q-10 Edge 413 | **Yes.** The edge returns the `ErrorV1` shape and counts bytes **as they stream**, not from `Content-Length`. The app keeps its own 64 KiB check. |

### 8.1 Consequences the orchestrator flagged for these rulings

1. **Q-9 vs the D-08 hashing assumption** (resolved by the number rule in §8.2).
2. **Q-9 and unauthenticated callers.** 413 and 415 are now returned before authentication, so an unauthenticated caller can learn the size and content-type limits. Both are public anyway, so this is accepted.
3. **Q-8 contract additions:** `ErrorCode.SPEND_CAP_REACHED` (429, needs `Retry-After`) and `GoalStatus.PAUSED_BUDGET`, plus its transitions. These are contract v0.3.0 changes and need a migration update to the `goals.status` CHECK.
4. **DB URL rename** touches `infra/local/.env.example`, `packages/persistence`, `tests/`, and the stopped ROS-001 and API work (see §8.2 for the corrected rule).
5. **Secret scan:** `docs/security/S01_SECURITY_TEST_LIST.md` and any other doc quoting a superuser DSN must switch to `example-*` placeholders.

### 8.2 Owner rulings, 2026-12-12 (second set)

| ID | Ruling |
|---|---|
| **Number rule (contract-wide)** | JSON numbers are **integers only**, within **±(2^53−1)**. Every fractional value is a **decimal string**. `-0` is rejected. Any number token with `.`, `e` or `E` is rejected. All of this is enforced at parse time (`parse_json_strict`) with the **422 parse/canonical** code, before any idempotency lookup. |
| **D-04 amended by Q-9** | D-04's check order is **replaced** by the Q-9 order: 413 → 415 → 401 → 403 → 429 → 422 (parse/canonical) → 409 → 422 (validation). The rule from D-04 that still holds: tenant status (403) is always checked before any idempotency lookup, so a suspended tenant can never replay a cached 202. |
| **DSN naming (corrects §8)** | The migration URL is **not** retired. There are exactly three role-named URLs: `REVENUEOS_APP_DATABASE_URL` (runtime app role), `REVENUEOS_MIGRATION_DATABASE_URL` (the table-owning role, used **only** by the migrate command, and by seed under A07-Q5), and `REVENUEOS_INSPECTOR_DATABASE_URL` (test-only read role). Retired: `REVENUEOS_TEST_DATABASE_URL`, `REVENUEOS_TEST_MIGRATION_DATABASE_URL`. `assert_profile_safety()` also refuses to start if the APP URL resolves to the migration role. |
| **Stopped agents' work** | Saved unreviewed on branch `claude/wip-stopped-agents-s01` (commit `7ac2c2f`) for reference. Fresh agents may reuse it only where it matches this record. If it conflicts in more than trivial ways, **rebuild from this record rather than patching**. |

### 8.3 Execution sequence (owner, supersedes §7 from this point)

0. ✅ Save the stopped work on a WIP branch.
1. **Domain:** contracts **v0.3.0**: number rule, `spend_cap_reached` (429), `paused_budget`, Q-9 order in `ErrorV1` / `HTTP_ERRORS.md`, D-04 amendment.
2. **Platform:** roles, the three role-named URLs, RLS / migration update for `paused_budget`, the startup check (ADR-Q6 + membership/ownership + APP≠migration role), `example-*` doc placeholders, full-repo secret scan, then **immediately run the A-07 e2e gate**.
3. **Backend** works in parallel with (2) but **merges only after A-07 passes**. **QA** updates tests against v0.3.0 (Q-9 adjacent-pair tests, number rule, renamed URLs).
4. **Security reviewer** re-checks everything before commit.

### 8.4 Owner rulings, 2026-12-12 (third set)

| ID | Ruling |
|---|---|
| **ADR 1: history secrets** | **Baseline file; no history squash** (this protects the signed S00 commit). The baseline lists exactly the **12** known history findings **by fingerprint**. Any new finding still fails the scan. The owner rotates the local `infra/local/.env`. |
| **PROBE-01: probe roles** (was QA "Q13"; renumbered because Q-13 is spend windows) | **Approved.** Probe roles exist only as **test fixtures on `revenueos_test`**, are named with the **`probe_` prefix**, are **dropped in teardown**, and are created by the ADR-Q2 operator step. **CI fails if `probe_` appears in any production migration.** |
| **Q-11: budget above cap** | **No clamping.** If a call's estimate exceeds the remaining budget, the reservation is **refused** and the goal goes to `paused_budget`. The remaining budget is the **lowest** of goal, tenant-day and global-month remaining. |
| **Q-12: leaving `paused_budget`** | **Explicit only.** Either an **audited resume** by an authorised approver, when budget is available, back to the **previous state**; or **cancel**. **No auto-resume.** **Auto-cancel after 7 days** in `paused_budget`. |
| **Q-13: cap windows** | **Calendar windows in `Asia/Kolkata`** (reset at IST midnight and on the 1st of the month), **stored in UTC**. `Retry-After` = seconds until the window resets. The time zone is configured **per deployment**. |
| **BE-Q3: CI profile** | **No `ci` profile**; CI runs with `REVENUEOS_ENV=test`. |
| **SR-08: token config** | **Startup refusal outside local/test** when the issuer, audience or kid is missing or equals the synthetic values. **Required for S01 exit.** |
| **ADR-Q7: 405 (owner override)** | Add **`method_not_allowed`** (405) to `ErrorCode`, returned with an `Allow` header, in the current contract bump. This replaces the interim `not_found`. |
| **False Content-Length (BE-Q2 / QA-Q12)** | Deferring the case to the edge is accepted **only if the app's own 64 KiB limit counts the bytes actually read**, not the `Content-Length` value. |
| **SR-06** | A test that reports BLOCKED **must fail in gate mode** (`REVENUEOS_REQUIRE_IMPLEMENTATION=1`). |
| **SR-05** | FI-001 expects **exactly 503 `dependency_unavailable`**. |
| **SR-10** | **Regenerate** `docs/security/S01_SECURITY_TEST_LIST.md` from this record (security reviewer owns it, D-07). |

### 8.5 Owner rulings, 2026-12-12 (fourth set)

Question labels below are the ones in use when the owner ruled. Under the SR-20 ruling they are **aliases**; the permanent ID of each is assigned in `docs/architecture/ADR_QUESTIONS.md` (see its "Later questions" register).

| Label | Ruling |
|---|---|
| **SRQ-1: edge 413 (S01-SEC-80 / N5)** | **Named exclusion for S01 only.** The exact test ID(s) are listed in a gate configuration file and reported as **EXCLUDED, never as passed**. Compensating control: the API's own byte-counted 64 KiB limit and its tests (S01-SEC-79). The exclusion **expires at the first non-local deployment or at G5, whichever comes first**. **Every other BLOCKED check still fails in gate mode** (SR-06 unchanged). |
| **SR-17: resume after auto-cancel is due** | **Cancel only** once the 7-day auto-cancel is due. "Due" is judged on **database time**, never the caller's clock. |
| **Q-14 (contracts label): routing first** | **Accepted.** 404 / 405 come before every other check; the app reads **no body byte** before routing. |
| **Q-11a (contracts label): zero estimate** | **Accepted.** An estimate of 0 is refused. |
| **Q-12 details** | **Accepted:** 7 × 24 h measured in UTC; agents can never cancel. **Changed:** if the stored previous state is invalid, **resume is refused but cancel is still allowed** (human cancel, or the 7-day auto-cancel), and the condition **raises an alert**. A goal can **never be permanently stuck** in `paused_budget`. |
| **SRQ-2: 500 path** | Add **one e2e test**: the test-only fault hook forces an unhandled exception; the response is an `ErrorV1` body (`internal_error`) with **no traceback, SQL or file paths**. |
| **SRQ-3: indirect superuser membership** | Add the test using probe roles: **`probe_a → probe_b → superuser`**. Startup **must refuse**. (PROBE-01 rules apply: `probe_` prefix, test database only, dropped in teardown, created by the operator step.) |
| **SRQ-4: synthetic-value variants** | **Accepted.** Values are **trimmed and case-folded** before comparison. |
| **tzdata** | **Pin `tzdata` now**, and **refuse startup** if the configured spend-window zone (default `Asia/Kolkata`) cannot be loaded. |
| **SR-20: question IDs** | **Renumber.** `docs/architecture/ADR_QUESTIONS.md` is the **only** place that assigns question IDs. **IDs are never reused.** |
| **S01 gate conditions (added)** | Failure injection must be **5/5**, with the restart tests run on a **throwaway Postgres** with persistent storage (never the shared local or gate stacks). **SR-15, SR-19 and SR-21 must be closed.** These are in addition to §5.1. |
| **Local `.env`** | The owner is rotating the local passwords. |

### 8.6 Owner rulings, 2026-12-12 (fifth set)

Appended only; earlier sections of this record are frozen (see the frozen-records rule below).

| Item | Ruling |
|---|---|
| **CI evidence** | **A hosted CI run is required** for S01. The owner opens a draft PR from `claude/loving-feynman-dqvv4d` to `main`, which triggers CI. **CI must use the same gate configuration** as the local gate: S01-SEC-80 is reported **EXCLUDED, not failed**, under the Q-98 (SRQ-1) exclusion file. The CI run link goes into `docs/evidence/S01_GATE.md`. |
| **SR-24: rewrite of frozen records** | **Acknowledged once**, on condition that the security reviewer's diff shows **only question-ID tokens** changed. **From now on frozen records are never edited**; new IDs are added to a mapping table in `docs/architecture/ADR_QUESTIONS.md` instead. Frozen records: signed or ratified decisions and gates, review sections already issued, evidence logs, and S00 deliverables. A decision record grows only by appending dated sections. |
| **SR-27** | **Confirmed: no non-local deployment exists.** |
| **SR-25: history-secret baseline commit** | Commit `7ac2c2f` is tagged **`audit/secret-baseline-7ac2c2f`** and the tag is protected. **The owner creates the tag.** The WIP branch `claude/wip-stopped-agents-s01` may be deleted afterwards. |
| **SR-22** | `make test-rotation` stays **local-only until the first deployment**. |
| **`OD-` labels** | Get **permanent IDs under the SR-20 rule**, added through the mapping table only (frozen documents are not edited). |
| **Owner actions** | The owner rotates the local `.env`, runs the ROS-009 demo on a fresh clone, does the ROS-010 teach-back, and signs `S01_GATE.md` §7 **after CI is green**. |

### 8.7 Question-ID mapping for this record (appended 2026-12-13)

Owner ruling SR-24 option (a), 2026-12-13: §1–§8.5 of this record are restored byte-for-byte to their frozen text (commit `97f659c`). Their question labels are resolved through this table instead of in-line IDs. Permanent IDs are assigned only in `docs/architecture/ADR_QUESTIONS.md` (SR-20 rule, §8.5); this table copies them for this file.

**Scope note:** in §1–§8.5 the labels `Q-8` … `Q-14` and `Q-11a` are the owner/contracts register labels. They are **not** the S00 IDs `Q-08` … `Q-14` in `ADR_QUESTIONS.md`.

| Label as written in §1–§8.5 | Permanent ID |
|---|---|
| `Q-8` (spend caps) | Q-70 |
| `Q-9` (error precedence) | Q-71 |
| `Q-10` (edge 413) | Q-72 |
| `Q-11` (budget above cap) | Q-85 |
| `Q-11a` (contracts label: zero estimate) | Q-95 |
| `Q-12` (leaving `paused_budget`; "Q-12 details" in §8.5) | Q-86 |
| `Q-13` (cap windows) | Q-87 |
| `Q-14` (contracts label: routing first) | Q-96 |
| `ADR-Q2` (inspector provisioning) | Q-61 |
| `ADR-Q6` (app-role startup refusal) | Q-65 |
| `ADR-Q7` (405 owner override) | Q-66 |
| `A07-Q5` (seed uses the migration URL) | Q-77 |
| `ADR 1` (history secrets) | Q-83 |
| `PROBE-01`, QA `"Q13"` (probe roles) | Q-84 |
| `BE-Q2`, `QA-Q12` (false Content-Length) | Q-89 |
| `BE-Q3` (CI profile) | Q-88 |
| `SRQ-1` (edge 413 named exclusion) | Q-98 |
| `SRQ-2` (500 path) | Q-99 |
| `SRQ-3` (indirect superuser membership) | Q-100 |
| `SRQ-4` (synthetic-value variants) | Q-101 |

### 8.8 Owner rulings, 2026-12-13 (sixth set)

| Item | Ruling |
|---|---|
| **`main`** | `main` points at the **S00-signed commit**. The owner protects `main` (PR required, `gate-s01` required, no force-push) before opening the draft PR, then tags `7ac2c2f` and creates `main`. |
| **SR-24** | **Option (a):** the three non-token lines are restored exactly, and question IDs for the restored record go in an appended, dated mapping section (§8.7). `git diff <freeze commit>` on the restored file must show only appended lines. |
| **`S01_TEST_PLAN.md`** | **Append-only until the owner signs `S01_GATE.md` §7; frozen after.** |
| **SR-40** | **Accepted.** The compensating test file's checksum is recorded in the gate record next to the exclusion checksum. `CODEOWNERS` for `tests/security/` requires the security reviewer. |
| **Sequence** | The SR-24 and SR-40 changes go in one commit, re-checked by the security reviewer; the owner opens the draft PR on that head. |

### 8.9 Owner rulings, 2026-12-13 to 2026-12-24 (seventh set)

Appended 2026-12-24. Nothing above this section is changed.

| Item | Ruling |
|---|---|
| **`main`** (clarifies §8.8; ruled 2026-12-13 after §8.8 was written) | `main` is **not** `3cf2665` itself. It is the owner's own signed (Verified) S00 commit, made in the GitHub web editor on top of `3cf2665`. The owner creates `main`, makes it the default branch, protects `main` and `audit/*`, and opens the draft PR. |
| **Tag `audit/secret-baseline-7ac2c2f`** (SR-25; ruled 2026-12-13) | The owner authorized the agent to create and push the annotated tag at `7ac2c2f`, and nothing else. The push was refused twice (HTTP 403: the session can push only to its working branches), so no tag was pushed by the agent; the owner pushes it. `claude/wip-stopped-agents-s01` stays until the hosted CI run is green. |
| **Roadmap proposals** (ruled 2026-12-24) | The design proposals for S02 to S12 go on a separate branch, `claude/roadmap-s02-plus`, not on the S01 branch. They are proposals: not ratified, and no stage advances by them. |
| **Root `README.md`** (Q-138; ruled 2026-12-24) | `README.md` is a **living document**, not a frozen S00 deliverable. It may be corrected to show the current stage. The records it links to stay frozen or append-only. |


### 8.10 Owner ruling and owner actions, 2026-12-25 (eighth set)

Appended 2026-12-25. Nothing above this section is changed.

| Item | Ruling or action |
|---|---|
| **Repository visibility** (ruled 2026-12-25) | The GitHub repository stays **public**. Everything pushed to it, on any branch, is world-readable. |
| **Tag `audit/secret-baseline-7ac2c2f`** (completes the §8.9 row) | Pushed by the owner: annotated tag object `0fa4d04`, pointing at `7ac2c2f`. |
| **`main`** (completes the §8.9 row) | Created by the owner at `87036fa`, a Verified commit on top of `3cf2665` that only appends §6 (8 lines) to `docs/evidence/S00_GATE.md`. It is the default branch. |
| **Protection** (carries out §8.6 and §8.8) | The owner created two active rulesets with no bypass. `protect-main`: pull request required, the S01 gate G1-G3 check required, no force-push, no deletion. `protect-audit-tags` (`audit/*`): no update, no force-push, no deletion. |
| **Hosted CI** (carries out §8.6) | The owner opened pull request 1 from the S01 branch to `main` on 2026-12-25. It was opened as a normal pull request and switched to a draft the same day, on the owner's instruction. |

### 8.11 Correction to §8.10: the required check on `main` (appended 2026-12-25)

Appended 2026-12-25. Nothing above this section is changed.

| Item | Correction |
|---|---|
| **`protect-main` required check** (§8.10, "Protection" row) | GitHub cuts check names at 100 characters. The name first entered in the ruleset was the full 112-character job name from `ci.yml`, which GitHub never reports, so the rule waited for a check that could not arrive. It failed closed: no merge was possible. The owner replaced it on 2026-12-25 (05:58Z) with the name GitHub reports, `S01 gate G1-G3 (blank gate DB, migrate, seed, inspector, API, full QA suite in gate mode, SRQ-1 E...`, bound to GitHub Actions. If the `gate-s01` job is ever renamed in `ci.yml`, this ruleset must be updated with it. |
