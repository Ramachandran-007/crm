# S00 Independent Review — security, architecture and QA

| Field | Value |
|---|---|
| Reviewer role | Independent S00 reviewer (workstream R). I did not write any reviewed artifact. |
| Repository / branch | `/home/user/crm`, `claude/loving-feynman-dqvv4d` |
| Commit reviewed | `8503dbeb9cfba6c6b2bcd9137bd52612b98d5181` (working tree clean apart from this file) |
| Date | 2026-12-12 |
| Spec precedence | Blueprint v2 > kickoff (AGENTS.md). Shared conventions: `docs/evidence/S00_EXECUTION_PLAN.md` |
| Scope | `docs/product/**`, `docs/architecture/**`, `docs/contracts/**`, `packages/contracts/**`, `docs/security/**`, `tests/**`, `docs/evidence/S01_TEST_PLAN.md`, `infra/local/**` |
| Not in scope | Enterprise readiness. Nothing in S00 is implemented. This review covers whether the **S00 artifacts are ready for the human gate**. It does not cover whether the system is secure. |

---

## 1. Reviewer decision

**Decision: PASS (conditional). The S00 artifacts are ready to go to the human gate. S01 is NOT ready to start.**

Reasons:

1. **Every S00 deliverable exists** (§5): charter, glossary, 8 ADRs + ADR question register, C4/trust zones, contracts package + 9 generated schemas + examples + state machine, threat model + capability policy + privacy data map + 55 adversarial cases (32 for S01), S01 test plan + executable acceptance/failure-injection/contract tests, UX contract + wireframes + device matrix, local compose + deployment profiles. The artifacts are honest. Each one says "design only / not implemented", and nothing claims enterprise readiness.
2. **Trust boundaries are named.** Blueprint TB-01…TB-10 map to C4 zones and to threat-model boundaries B1–B13, each with a STRIDE analysis.
3. **Test contracts are written and I reproduced them.** 337 contract unit tests pass. 64 QA contract tests pass. 85 implementation tests skip correctly without an implementation. Gate mode turns those skips into hard errors.
4. **No finding is Critical, and no ambiguity permits a launch.** Every conflict found was resolved in the restrictive direction (outbound disabled, 404 cross-tenant, tenant only from the principal, deny by default).
5. **It is conditional** because the workstreams contradict each other on 7 points that S01 code depends on (REV-01…REV-07: idempotency scope, event envelope shape, error-code set, unknown-tenant status, RLS policy form, QA inspection role, ownership of S01 security tests). Two artifacts also contain statements that are factually wrong:
   - ADR_QUESTIONS Q-08 says `EventEnvelopeV1` follows blueprint §9.3. It does not.
   - THREAT_MODEL B6 and ADR-006 say a missing tenant context gives NULL and therefore zero rows. On a reused connection it raises an error instead. I reproduced this.

   The gate pack must carry the consolidated decision list (§3), and items **D-01…D-07 must be decided before ROS-002/ROS-004 code starts**. If the orchestrator presents the gate without §3, treat this decision as FAIL.

Severity counts (22 findings): **Critical 0 · High 7 · Medium 8 · Low 5 · Info 2**. 7 findings block S01 (6 block its start, 1 blocks its exit gate).

---

## 2. Findings

Severity is the impact if the issue is carried unchanged into S01. "Blocks S01" = must be resolved before S01 implementation starts (or before the S01 exit gate, where stated).

| ID | Sev | Artifact : path | Finding | Recommendation | Blocks S01? |
|---|---|---|---|---|---|
| REV-01 | High | `docs/architecture/adr-008-idempotency-semantics.md`, `ADR_QUESTIONS.md` Q-02, `docs/contracts/README.md` §2.3 + Q-02 (Q-1), `docs/security/THREAT_MODEL.md` Q-02 (ADR-Q1) / `ADVERSARIAL_TESTS.md` SEC-053, `docs/evidence/S01_TEST_PLAN.md` Q-02 (Q1) | **Idempotency scope conflict.** Blueprint §9.2 PK and §10.2 are `(tenant, principal, key)`. The convention is `(tenant_id, key)`. Architecture and Security both propose "principal mismatch → 409, no disclosure". The contracts README does not mention principal at all. QA does not test it (ACC-014 is cross-tenant only), and no second tenant-A principal token is specified. If implemented naively, two users in one tenant could receive each other's `goal_id` on replay. | Ratify `UNIQUE (tenant_id, idempotency_key)`. Store `principal_id`. Same tenant + same key + different principal → `409 idempotency_conflict` regardless of hash. Record this as an owner-approved deviation from blueprint DDL. QA adds `REVENUEOS_TOKEN_TENANT_A2` and a SEC-053 acceptance test. | **Yes** (migration PK, ROS-004/007) |
| REV-02 | High | `packages/contracts/src/revenueos_contracts/events.py`, `docs/contracts/schemas/event_envelope.v1.json`, `ADR_QUESTIONS.md` Q-08 | **Event envelope deviates from blueprint §9.3**, which AGENTS.md says wins. The contract uses `aggregate{type,id}`, `actor{type,id}`, `occurred_at`, and adds `schema_version`. The blueprint uses flat `aggregate_id`, `aggregate_version`, `actor_type`/`actor_id`, `occurred_at_utc`. `aggregate_version` is missing. Architecture Q-08 says the envelope "follows blueprint §9.3 as frozen in EventEnvelopeV1", which is **false**. The mapping between the envelope and the `outbox_events` columns (`id` vs `event_id`, whether `payload` holds the whole envelope or the inner payload, `aggregate_type`, `event_version`, `occurred_at`) is undefined, and ROS-005 writes these rows. | Orchestrator chooses: (a) conform to §9.3 flat names, plus `aggregate_type` and `aggregate_version` (my recommendation: lowest friction with the blueprint and the DDL), or (b) ratify the nested shape through an ADR. Correct Q-08. Add an "envelope ↔ outbox_events column map" to `docs/contracts/README.md`. | **Yes** (ROS-002/005) |
| REV-03 | High | `docs/architecture/adr-006-tenant-isolation-profile.md` §4, `docs/security/THREAT_MODEL.md` B6 row "Missing tenant context" and S01-R11; blueprint §9.2 sample | **The RLS policy as specified fails on pooled connections.** Once a session has run `set_config('app.tenant_id', …, true)`, `current_setting('app.tenant_id', true)` returns `''` in later transactions, and `''::uuid` raises `invalid input syntax for type uuid` instead of returning zero rows. **I reproduced this** on `postgres:17.12-bookworm` (§4, R6). With `NULLIF(…,'')::uuid` the same sequence returns `0` rows. Only `infra/local/README.md` "Known gaps" mentions this. The ADR and the threat model state the wrong behaviour. | Make `USING/WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)` the binding form in ADR-006 and S01-R11. Add a negative test: reused connection with no context → 0 rows and no error (extend SEC-022). Apply ENABLE+FORCE RLS on all three tenant tables (Q-09). | **Yes** (ROS-004 acceptance) |
| REV-04 | High | `tests/conftest.py` `db` fixture, `tests/revenueos_testlib.py` `Db.rls_blind_tables`, `S01_TEST_PLAN.md` §4 / H5 / Q-56 (Q3) vs `infra/local/db/init/10-roles-and-databases.sh`, `infra/local/.env.example` | **The QA inspection role does not exist, and it conflicts with the platform role model.** The QA `db` fixture fails unless the DSN role is superuser or `BYPASSRLS`. Platform provides only `revenueos_owner` (NOBYPASSRLS) and `revenueos_app`. I reproduced that the owner sees **0 rows** under FORCE RLS (§4, R6), so no compliant role can run the acceptance suite. The variable names also collide: QA's `REVENUEOS_DATABASE_URL` means "all-tenant inspector", while `.env.example` sets `REVENUEOS_DATABASE_URL` to the **app** role. The QA fixture fails closed, which is correct, but the gate run cannot execute. Security docs require "no BYPASSRLS" without recording an exception. | Platform adds `revenueos_qa_inspector` (LOGIN NOSUPERUSER **BYPASSRLS**, `default_transaction_read_only=on`, CONNECT **only** to `revenueos_test`, SELECT-only granted by migration) to the init script. This needs a new volume, because init runs once. Security records it as the single documented BYPASSRLS exception, local/CI only. SEC-021 asserts that the API's runtime role ≠ the inspector and is NOBYPASSRLS. QA renames its variable to e.g. `REVENUEOS_INSPECT_DATABASE_URL`. | **Yes** (ROS-001/008) |
| REV-05 | High | `packages/contracts/src/revenueos_contracts/errors.py`, `docs/contracts/HTTP_ERRORS.md`, `ADR_QUESTIONS.md` Q-05/Q-06, Q-46 (THREAT_MODEL ADR-Q4) / SEC-014, `tests/failure_injection/test_atomic_rollback.py` FI-001, `tests/acceptance/test_validation.py` ACC-043 | **The error-code set does not cover required behaviour.** `ErrorCode` has 5 codes (401/403/404/409/422). Yet: FI-001 **requires** a 5xx ErrorV1 body, and no valid code exists for one. ACC-043 accepts 415. SEC-014 wants 413 `payload_too_large`. Blueprint §10.2 lists 429 and 503, and readiness with the DB down needs 503. The proposed names differ: Architecture Q-06 says `unavailable`, HTTP_ERRORS says `dependency_unavailable`. HTTP_ERRORS also forbids the API from inventing codes. Taken together, the implementer cannot satisfy both the contract and the tests. | Before ROS-002, add as a MINOR change: `internal_error` (500), `dependency_unavailable` (503), `payload_too_large` (413), `unsupported_media_type` (415), and reserve `rate_limited` (429). Choose one name per status. QA asserts `code` on the 5xx/413/415 paths. | **Yes** (ROS-002/006) |
| REV-06 | High | `ADR_QUESTIONS.md` Q-07 + `docs/contracts/HTTP_ERRORS.md` (401 for unknown tenant) vs `THREAT_MODEL.md` §4.2 rule 3, Q-49 (ADR-Q8) and `ADVERSARIAL_TESTS.md` SEC-051 (403 for unknown **or** suspended tenant) | **Status for a valid token with an unknown or suspended tenant contradicts itself across workstreams.** QA has no test for either case, although kickoff ROS-003 is "deny unknown tenant context". | Decide on one rule. My recommendation: unknown tenant or principal → `401` (no existence signal); known but `suspended`/`closed` tenant → `403` (with the owner deciding on suspended reads, Q-49). Add acceptance tests. Fix whichever document loses. | **Yes** (ROS-003) |
| REV-07 | High | `docs/security/ADVERSARIAL_TESTS.md` (32 S01 cases → `tests/security/*.py`), `S01_TEST_PLAN.md` G1, `tests/**` | **The S01 security negative tests have no owner and no files.** `tests/security/` does not exist, and QA owns `tests/**`. QA G1 explicitly leaves out: forged/expired/`alg=none`/wrong iss/aud tokens (SEC-001..006), RLS bypass with the app role (SEC-021), connection-pool tenant bleed (SEC-022), unknown/suspended tenant (SEC-051), oversized/deep body (SEC-014), duplicate keys and Unicode (SEC-016/017), and log scrubbing. Blueprint §17.3/§19.3 and the S01 exit criteria need these. | The orchestrator assigns ownership: either QA implements the S01 SEC cases, or Security gets `tests/security/**`. Add them to the S01 gate command and to the S01_TEST_PLAN traceability. | **Yes, for the S01 exit gate** (not for S01 start) |
| REV-08 | Medium | `packages/contracts/src/revenueos_contracts/_base.py` (`hide_input_in_errors`), `docs/contracts/README.md` invariant 6, `tests/acceptance/test_validation.py` ACC-041 | **Validation errors can still echo input.** `hide_input_in_errors=True` only affects `str(exc)`. **Reproduced:** `exc.errors()` and `exc.json()` still contain the rejected `tenant_id` canary. FastAPI's default 422 handler serializes `errors()`, `input` included. README invariant 6 overstates the protection. The unit tests check only `str(exc)`. The QA acceptance check is only "body < 10 kB", so a small echoed secret would pass. | Contracts should ship a helper (e.g. `validation_details(exc)` → `errors(include_input=False, include_url=False, include_context=False)`), and the API must use only that helper. QA should add canary assertions: the rejected `tenant_id` value and an `intent` canary must not appear in the 422 body. Correct invariant 6. | No (fix in ROS-002/006) |
| REV-09 | Medium | `_base.py` `SafeText`/`ShortText`, `hashing.py` | **A lone surrogate leads to a 5xx.** **Reproduced:** a body whose `intent` contains the JSON escape `\ud800` parses, passes `GoalCreateV1`, and then `canonical_request_hash` raises `UnicodeEncodeError`. SEC-016 requires `422` and "never 5xx". | Reject `[\ud800-\udfff]` in the text validators. Add a test vector. The API maps any hashing error to 422. | No (fix in ROS-002) |
| REV-10 | Medium | `hashing.py`, `docs/contracts/README.md` §2.4 vs Q-03 (THREAT_MODEL ADR-Q2) / SEC-017, `ADR_QUESTIONS.md` Q-03 | **The canonicalization specs diverge.** Security proposes RFC 8785 JCS, duplicate JSON keys → 422, and method + route template in the hash. Contracts implement `json.dumps(sort_keys, separators, ensure_ascii=False)` over the body only, after `json.loads`, where the last duplicate key wins. For valid S01 bodies (ASCII keys, StrictInt, no floats) the two forms produce the same output. Duplicate-key handling does differ, so `{"intent":"A","intent":"B"}` replays as `{"intent":"B"}`. | Keep the frozen v1 algorithm, document it as "not JCS", and drop the method/route proposal for v1. Reject duplicate keys at the API (`object_pairs_hook`) → 422. Security updates Q-03 (ADR-Q2). | No |
| REV-11 | Medium | `tests/acceptance/test_concurrency.py` ACC-020, `S01_TEST_PLAN.md` Q-57 (Q5) vs ADR-008 §4, `HTTP_ERRORS.md` | **The concurrency outcome is weaker in the tests than in the contract.** ADR-008 and HTTP_ERRORS say that concurrent identical requests that lose the race get the original 202. ACC-020 accepts 409. | Tighten ACC-020 to 202-only, or ratify a documented "in-flight" 409, which would need its own code. | No (decide before ROS-007) |
| REV-12 | Medium | `goals.py` (`GoalType` has 3 values; `industry_pack` is any `pack@semver`) vs PRODUCT_CHARTER OD-10, `ADR_QUESTIONS.md` Q-12 | **The S01 allowlist is not enforced anywhere.** The charter and Q-12 accept only `research_accounts` and `b2b_technology_services@0.1.0`. The contract accepts `qualify_prospects` and `arrange_meetings` (the latter is meeting-oriented), as well as any pack id and version. No QA test covers this. | After the owner rules on OD-10, add an S01 allowlist at the API (or a contract S01 subset) and acceptance tests for `arrange_meetings` and an unknown pack → 422. | No (owner decision at gate) |
| REV-13 | Medium | `tests/acceptance/test_auth_and_tenancy.py` `_tamper` (ACC-030 "tampered-token-a") | **The token-tamper test is non-deterministic.** It changes only the last base64url character. For a 64-byte (Ed25519) signature, the last character carries 2 significant bits. **Reproduced:** replacing any of `B`…`P` with `A` decodes to identical bytes under Python's lenient decoder. So about 25% of tokens are not tampered at all, and a correct implementation would fail ACC-030 spuriously. | Tamper a byte in the middle of the signature, or edit a claim in the payload segment without re-signing (that also covers SEC-002). | No (fix before the S01 gate run) |
| REV-14 | Medium | `S01_TEST_PLAN.md` H1, `tests/failure_injection/test_atomic_rollback.py` | **The fault-injection hook is guarded only on paper.** FI-003 checks only that a request header does not trigger it. Nothing tests that the process refuses to start with `REVENUEOS_FAULT_INJECT` outside test mode, and "test mode" is not pinned (`.env.example` uses `REVENUEOS_ENV=local`). | Require `REVENUEOS_ENV == "test"` (exact allowlist) and add an automated startup-refusal test. The S01 security reviewer inspects the code path, and the hook must not be reachable in any non-test image. | No |
| REV-15 | Medium | `goals.py` `GoalAcceptedV1.next`, `docs/contracts/examples/goal_accepted.json`, `ADR_QUESTIONS.md` Q-25 | **The 202 response claims work that S01 does not do.** The contract requires a non-empty `next`, and the example says "Planning with approved research tools". S01 does no planning, which conflicts with blueprint §0.1 (verified outcomes, not assertions). Q-25 asks for this to be ratified before S01 code. | Use a fixed server text such as "Goal recorded. Planning is not enabled in this release." Update the example. | No |
| REV-16 | Low | `tests/acceptance/test_auth_and_tenancy.py` ACC-034 (accepts 400/422), ACC-032/Q-59 (Q7) (accepts `id` or `goal_id`) | **QA is more lenient than the contracts.** Q-04 says a tenant header is *ignored*, and 400 is not in `ErrorCode`. `GoalReadV1` uses `goal_id`. | Tighten both assertions once REV-05 has settled the error-code set. | No |
| REV-17 | Low | `ADR_QUESTIONS.md` Q-26 (currency enum `INR` only) vs `currency.py` (155 active ISO codes, incl. `USD`), Q-55 (contracts Q-7) | **The currency default contradicts itself.** | Decide. The restrictive default is INR-only at the API for the pilot tenant, with the contract staying ISO-wide. | No |
| REV-18 | Low | `packages/contracts/src/revenueos_contracts/approvals.py` | **The approval contract overstates its binding (post-S01).** The docstring says that changing policy, risk or expiry changes `scope_hash`, but the hash covers only `recipient_ids`, `channel` and `message_hashes`. Amount and terms are absent. No `requested_by`/`on_behalf_of` field exists, so the server cannot enforce "requester ≠ approver" (OPEN-08) from this contract. | Before S07, bind `policy_version`, `risk_tier`, `expires_at` and the action content hash into the approval hash. Add requester/on-behalf-of. Correct the docstring now. | No |
| REV-19 | Low | `ADR_QUESTIONS.md` Q-05, THREAT_MODEL B2/B3 rows, `UX_CONTRACT.md` §5.7 ("trace ID from Problem Details") | **Error vocabulary drifts.** The blueprint says RFC 9457 Problem Details + trace ID. The contract uses `ErrorV1{code,message,request_id,details}` with `application/json`. The UX and security docs refer to "Problem Details" and "trace_id". | Ratify ErrorV1 for v1. Rename "trace ID" to `request_id` in UX/security, or add `trace_id`. | No |
| REV-20 | Low | All workstreams | **Decision IDs are scattered and collide.** IDs in use: Q-01..32 (architecture), Q-1..7 (contracts), ADR-Q1..9 (security), Q1..7/H1..6/G1 (QA), OD-01..14 (charter), OD-1..10/G-1..7 (UX), ADR-PLAT-01..04, OPEN-01..12 (permanent IDs: `ADR_QUESTIONS.md`). UX `OD-1` collides with charter `OD-01`. | Use the consolidated register in §3 as the single list in `S00_GATE.md`. Prefix the UX IDs (e.g. `UX-OD-1`). | No |
| REV-21 | Info | `docs/evidence/S00_GATE.md` (absent); `MIGRATION_FROM_V1_1.md` (BLOCKED); blueprint ADR-008/009/013/014 have no files (Q-01); MinIO tag not pull-verified (`infra/local/README.md`) | **Expected gaps for S00, recorded honestly.** S00_GATE.md is the orchestrator's next artifact. | Carry them in the gate pack as BLOCKED/deferred with their owners. | No |
| REV-22 | Info | Whole scope | **Positive verifications** (see §4): no secrets found by pattern scan; `.env.example` values are obviously dummy (`local-only-*-not-a-secret`), and only `.env.example` is tracked; ports are bound to 127.0.0.1; the init script's role attributes are as documented; the app role cannot run DDL or DELETE and cannot insert without tenant context; nothing describes a model-to-SQL write path (ADR-005 §1); `approval.decide` is denied to every agent (CAPABILITY_POLICY §5); client `tenant_id` and authority fields are rejected (`extra="forbid"`); `outbound_enabled:true` → 422; the schema drift gate detects a modified schema (exit 1). | None | No |

### Security checklist (task item 3)

| Question | Result |
|---|---|
| Model-to-SQL writes permitted anywhere? | **No.** ADR-005 §1, THREAT_MODEL B8, CAPABILITY_POLICY forbid it. No implementation code exists yet. |
| Client-supplied tenant/capabilities trusted? | **No.** `extra="forbid"` on every contract. THREAT_MODEL §4.2. ACC-035/036 cover body fields, and ACC-034 covers headers (with leniency, REV-16). |
| Self-approval by agents? | **No.** `approval.decide` is never in an agent manifest. Human self-approval for R3 is denied until a second approver is named (Q-29/OD-02). The contract cannot yet express requester ≠ approver (REV-18, post-S01). |
| Secrets in repo? | **None found** (regex scan for AWS/GitHub/Slack/OpenAI-style keys, private-key headers, JWTs, password/api_key literals over all 100 tracked files). Only obviously-fake local placeholders. `.env` is gitignored. I did not run gitleaks or trufflehog: they are not installed, so a dedicated secret scanner is **BLOCKED** and the alternative used was the regex grep. |
| Fault hook leaking outside test mode? | Not implemented. The spec requires refusal to start outside test mode, but there is no automated test of that (REV-14). |
| Validation errors echoing input? | **Possible.** See REV-08: the contract's protection is partial. |
| BYPASSRLS roles? | None exist today (verified). QA requires one for inspection (REV-04). It must be the single fenced exception. |
| `.env.example` obviously dummy? | **Yes.** |

---

## 3. Consolidated decisions required (deduplicated)

**Before S01 code (orchestrator, with owner ratification where marked):**

| D-ID | Decision | Restrictive default proposed | Sources (deduplicated) | Decider |
|---|---|---|---|---|
| D-01 | Idempotency scope and different-principal reuse | `UNIQUE(tenant_id,key)` + stored `principal_id`; principal mismatch → 409 | ADR_QUESTIONS Q-02; ADR-008 §2/§8; Q-02 (contracts README Q-1); Q-02 (SEC ADR-Q1), SEC-053; Q-02 (QA Q1); REV-01 | ORC + OWN |
| D-02 | Event envelope field names (blueprint §9.3 flat vs contract nested) and envelope ↔ `outbox_events` column map | Conform to §9.3 (+ `aggregate_type`, `aggregate_version`) | Q-08 (needs correcting); Q-50 (contracts Q-2), Q-51 (Q-3); Q-50 (QA Q2); REV-02 | ORC / DOM |
| D-03 | Error-code set and names for 413/415/429/500/503; ErrorV1 vs RFC 9457 | Add `internal_error`, `dependency_unavailable`, `payload_too_large`, `unsupported_media_type`, reserve `rate_limited`; keep ErrorV1 | Q-05, Q-06; Q-53 (contracts Q-5); HTTP_ERRORS "Reserved"; Q-46 (SEC ADR-Q4), SEC-014; QA ACC-043, FI-001; REV-05, REV-19 | ORC (+ OWN for 413 vs 422) |
| D-04 | Valid token with unknown vs suspended/closed tenant: 401 or 403; suspended-tenant reads | Unknown → 401; suspended/closed → 403 (reads too until the owner decides) | Q-07; HTTP_ERRORS 401 row; SEC §4.2(3), Q-49 (ADR-Q8), SEC-051; REV-06 | SEC + ORC; OWN for reads |
| D-05 | RLS policy form and coverage | `NULLIF(current_setting('app.tenant_id', true),'')::uuid`; ENABLE+FORCE on `goals`, `goal_requests`, `outbox_events` | Q-09; infra README "Known gaps"; S01-R11; ADR-006 §4; REV-03 | SEC + DOM |
| D-06 | Test-only all-tenant inspection DB role (BYPASSRLS exception) and its env var name | `revenueos_qa_inspector`, test DB only, read-only; `REVENUEOS_INSPECT_DATABASE_URL` | QA H5, Q-56 (Q3); S01_TEST_PLAN §4; platform role model; REV-04 | SRE + SEC + ORC |
| D-07 | Ownership of the S01 security test cases (SEC-001..026, 050–055) | QA implements them under `tests/security/` (or Security is granted that path) | ADVERSARIAL_TESTS; QA G1; REV-07 | ORC |
| D-08 | Canonical JSON details: JCS vs frozen `json.dumps`; duplicate keys; surrogates; method/route in hash | Frozen v1 `json.dumps` form; duplicate keys → 422; surrogates → 422; body only | Q-03; Q-03 (SEC ADR-Q2), Q-45 (ADR-Q3), SEC-016/017; RR-04; REV-09, REV-10 | DOM + SEC |
| D-09 | Concurrent identical request: 202 only, or 202/409 | 202 only | ADR-008 §4; Q-57 (QA Q5); REV-11 | ORC |
| D-10 | `next` text in the 202 response | Fixed "planning not enabled" text | Q-25; REV-15 | ORC / DOM |
| D-11 | Synthetic token: algorithm, claims, lifetime, skew, startup guard | One asymmetric alg; `iss/aud/sub/tenant_id/roles/exp/iat`; ≤15 min; ≤60 s skew; refused outside local/test | Q-21, Q-31; Q-47 (SEC ADR-Q6), Q-48 (ADR-Q7), S01-R2 | SEC (OWN ratify) |
| D-12 | Fault-injection hook gating | `REVENUEOS_ENV == "test"` only; startup refusal tested | QA H1, R2; REV-14 | SEC + QA |

**Owner gate questions (kickoff §3; human only):**

| D-ID | Decision | Default | Sources |
|---|---|---|---|
| D-13 | First B2B pilot vertical; synthetic-data-only status | Synthetic B2B technology services until G5 | OD-01, OPEN-01, Q-12 |
| D-14 | S01 accepted `goal_type` / `industry_pack` | `research_accounts` + `b2b_technology_services@0.1.0` only | OD-10, Q-12, REV-12 |
| D-15 | Definition of a verified qualified meeting | Charter §6.1 proposal; nothing counted until confirmed | OD-06, Q-27 |
| D-16 | Contact channels disabled by default; excluded actions | Disabled; list as written | OD-09, OD-03, OPEN-02, ADR-009 |
| D-17 | Policy-approving roles; R3 second approver; owner-as-supervisor self-approval | R3 denied until a distinct approver is named | OD-02, OPEN-08, Q-29, SEC "R3 two approvers" |
| D-18 | Hosting/data region (may defer); `tenants.region` value | `local` only | OD-05, OPEN-03, Q-23 |
| D-19 | Release status and SaaS vs silo positioning | `experimental`; pooled design only | OD-07, OPEN-09 |
| D-20 | Security assumptions | As written in charter §9 / THREAT_MODEL | OD-08 |
| D-21 | Body-size limit value | 64 KiB proposal | SEC §11, Q-46 (ADR-Q4) |
| D-22 | S01 currency set | INR only at API | Q-26, Q-55 (contracts Q-7), REV-17 |
| D-23 | Retention: conversations (OPEN-07); idempotency keys | Minimize; S01 keys never expire | OD-04, Q-16, Q-16 (SEC ADR-Q9) |
| D-24 | ADR numbering vs blueprint §5; missing blueprint ADR-008/009/013/014 | Accept with cross-refs; write before S04/S07 | OD-13, Q-01 |
| D-25 | v1.1 source documents: supply or declare superseded | v2 sole source; migration BLOCKED | OD-14, Q-30 |

**Deferred (record only; not S01-blocking):** goal state-machine interpretation (Q-52 (contracts Q-4), S02); deadline horizon (Q-54 (contracts Q-6)); relay placement and cross-tenant relay role (Q-10, Q-11, S02); model provider terms (OD-11/OPEN-05); Temporal hosting (OD-12/OPEN-04, Q-41 (ADR-PLAT-01)); MinIO/S3 emulator (Q-42 (ADR-PLAT-02)); pilot account (Q-43 (ADR-PLAT-03)); digest pinning (Q-44 (ADR-PLAT-04), ROS-001); stage mapping G/S/H (Q-15); admin plane timing and workspace split (Q-17, Q-28); break-glass and admin MFA (SEC OD); Business Owner audit export (SEC OD); vendor tracing off (Q-13); UX OD-1..10 and Q-38 (G-6) browser token storage (S06).

---

## 4. Reproduction log (actual output)

Environment: Linux, Python 3.13.18, pydantic 2.14.4, pytest 9.2.0, uv 0.11.32, Docker 29.9.3, Docker Compose v5.7.1. HEAD `8503dbeb9cfba6c6b2bcd9137bd52612b98d5181`.

**R1. Contract package unit tests** (existing venv `packages/contracts/.venv`)

```
$ cd packages/contracts && .venv/bin/pytest -q
........................................................................ [ 21%]
........................................................................ [ 42%]
........................................................................ [ 64%]
........................................................................ [ 85%]
.................................................                        [100%]
337 passed in 0.59s
```

**R2. Schema drift gate**

```
$ .venv/bin/python scripts/export_schemas.py --check
schemas up to date (9 files)
exit=0
# negative check (reviewer): copied schemas to scratch, changed goal_create maxLength 2000 -> 9999
$ .venv/bin/python scripts/export_schemas.py --check --out <scratch copy>
schema drift: goal_create.v1.json
exit=1
```

**R3. QA suite (from repo root, no REVENUEOS_* vars)**

```
$ tests/.venv/bin/pytest tests -q
ssssssss…(72)                                                            [ 48%]
sssssssss...............................................................  [ 96%]
.ssss                                                                    [100%]
64 passed, 85 skipped in 0.12s
exit=0
```

Collection: 149 tests (test_auth_and_tenancy 23, test_concurrency 2, test_goal_create 5, test_health_and_seed 4, test_idempotency 7, test_validation 40, contract 64, atomic_rollback 3, restart 1). Every skip reason reads `S01 implementation not available: unset REVENUEOS_API_URL, REVENUEOS_DATABASE_URL, REVENUEOS_TOKEN_TENANT_A, REVENUEOS_TOKEN_TENANT_B`. The 64 passes are CT-xxx contract tests against the installed `revenueos_contracts` (editable install from `packages/contracts/src`). **None of these passes is evidence for any S01 behaviour.**

**R4. Compose config**

```
$ docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env.example config -q
exit=0
$ docker compose … --profile workflow --profile storage config -q
exit=0
```

The rendered config shows `postgres:17.12-bookworm`, the port published as `host_ip: 127.0.0.1 … 55432`, `no-new-privileges:true`, and the init dir mounted read-only.

**R5. Contract probes** (reviewer script in the session scratchpad, run with `packages/contracts/.venv/bin/python`)

```
str(e) contains secret: False
errors() contains secret: True                 <- REV-08
errors(include_input=False) contains secret: False
json() contains: True                          <- REV-08
surrogate intent accepted by model
hash raised UnicodeEncodeError                 <- REV-09
string false rejected
ZWSP-only intent accepted                      (Low, not filed separately: U+200B-only intent passes "not blank")
```

Tamper probe (REV-13): `86 chars equal-decoding to A-variant: ['B', … 'P']`.

**R6. Role model and RLS** (throwaway container `s00review-pg`, `postgres:17.12-bookworm`, repo init script mounted read-only, no published port, own anonymous volume; container and volume removed afterwards; the named `revenueos_local_*` volumes were not touched)

```
revenueos local init: roles 'revenueos_owner' (owner) and 'revenueos_app' (app); databases 'revenueos', 'revenueos_test'.
rolname|super|bypassrls|inherit|createrole|createdb
revenueos_app|f|f|f|f|f
revenueos_owner|f|f|t|f|f
-- as owner: tables goals (blueprint policy) and goals2 (NULLIF policy), ENABLE+FORCE RLS, 2 tenants x 1 row
owner_sees_under_FORCE: 0                       <- REV-04 (owner is RLS-blind)
-- as revenueos_app:
1_fresh_session_no_context: 0
in_tx_A (set_config(...,true)): 1
2_after_reuse_blueprint_policy: ERROR:  invalid input syntax for type uuid: ""   <- REV-03
3_after_reuse_NULLIF_policy: 0
4_app_tries_ddl_and_delete: ERROR: permission denied for schema public / ERROR: permission denied for table goals2
5_app_insert_without_context: ERROR: new row violates row-level security policy for table "goals2"
```

**R7. Secret scan.** A regex grep over the 100 tracked files (excluding `docs/specs`) for AWS/GitHub/Slack/OpenAI-style keys, private-key headers, JWT-shaped strings and `password=`/`api_key=` literals found no matches. Only the `local-only-*-not-a-secret` placeholders and synthetic test strings (`sk-SYNTHETIC-SECRET-DO-NOT-ECHO`) exist. No `.venv`, `__pycache__` or `.env` is tracked. gitleaks/trufflehog: **BLOCKED** (not installed). The regex scan was used instead.

**Not run / BLOCKED:** any S01 API test (no implementation exists, as expected); `docker compose up` of the repo's own stack (I deliberately did not start it, to avoid touching the developer's named volumes; R6 covered the init script with an isolated container instead); Temporal/MinIO health (out of S01 scope; the MinIO tag is documented as unverified).

---

## 5. S00 exit criteria check (kickoff §3; blueprint §16.2 S00, §19.2)

| Criterion | Status | Evidence / gap |
|---|---|---|
| Product charter, glossary, ADRs (UX, backend, workflow, DB, gateway, tenant + model port, idempotency) with diagram and non-goals | Met | `PRODUCT_CHARTER.md` §7 non-goals; `C4.md`; adr-001…008. Blueprint ADR-008/009/013/014 have no files (Q-01, D-24). |
| Domain: goal schema, event envelope, state machines, approval schema, industry pack schema, synthetic fixtures | Met, with a conflict | 9 schemas, 19 examples, STATE_MACHINES.md. The envelope deviates from §9.3 (REV-02). The §19.2 path `schemas/goal.v1.json` differs (Q-18, accepted). |
| Threat model: trust boundaries, data inventory, privilege matrix, ≥20 adversarial tests | Met | B1–B13 ↔ TB-01..10; PRIVACY_DATA_MAP; CAPABILITY_POLICY §4; 55 SEC cases (32 for S01). The S01 cases are not yet code, and nobody owns them (REV-07). |
| QA: S01 acceptance plan before implementation, incl. concurrent idempotency and real-PostgreSQL rollback | Met, with conflicts | S01_TEST_PLAN + 85 implementation tests + 64 contract tests. They cannot run until REV-04 is resolved. REV-11 and REV-13 also apply. |
| Frontend: mobile-first text wireframe and Windows/Android matrix; no realtime audio | Met | UX_CONTRACT, wireframes (360 / 1366), device matrix. Voice is off by default. |
| SRE: bootstrap plan, secrets-free local env, no AWS | Met | infra/local + DEPLOYMENT_PROFILES. I verified the config and the init roles. |
| Trust boundaries named | Met | C4 §1, THREAT_MODEL §5–6 |
| Test contracts written | Met | §4 R1–R3 |
| Every high-risk ambiguity has an ADR question or explicit BLOCKED status | **Mostly** | Recorded in each workstream's docs, but scattered. Not centralized: the RLS empty-string issue (infra README only), the inspector role (QA only), the 401/403 unknown-tenant contradiction (each doc decided separately), and Q-08 marked resolved when it is not. All of these are consolidated in §3. |
| No unresolved launch-permitting ambiguity | Met | Every default is restrictive (outbound disabled, deny by default, 404 cross-tenant). |
| Owner sign-off (`S00_GATE.md`) | **Pending** | Not yet created. It is the orchestrator's next step, and the human must sign it. |
| No customer data, side effects or cloud spend | Met | Synthetic only. Ports are loopback. No cloud configuration. |

---

## 6. Conditions attached to the PASS

1. `S00_GATE.md` includes §3 of this review (or an equivalent single decision register) and lists the REV-High findings.
2. Before S01 code is merged: D-01…D-07 are decided. ADR_QUESTIONS Q-08 is corrected. ADR-006 and THREAT_MODEL B6/S01-R11 are updated to the `NULLIF` policy.
3. S01 cannot pass its exit gate without the S01 security cases (REV-07) and a runnable inspection role (REV-04).
4. Nothing in this review supports any claim of enterprise or production readiness.
