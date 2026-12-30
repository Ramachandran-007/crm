# ADR Questions: the question-ID register

## Rules (owner ruling SR-20, `docs/decisions/S01-ratified.md` §8.5)

1. **This file alone assigns question IDs.** No other document, register, test, code comment or agent report may mint a question label. A new question gets the next free ID here first (next free: **Q-102**), and only then is it cited elsewhere.
2. **IDs are never reused and never renumbered again.** An ID stays bound to its question for good. A question that turns out to be a duplicate or is withdrawn keeps its ID and is marked "duplicate of Q-nn" or "withdrawn"; its number is not given to anything else.
3. **Other documents refer to a question by its ID** (`Q-nn`). They may add the old alias in parentheses for history, for example `Q-70 (Q-8)` or `Q-84 (PROBE-01)`. They must not use an old alias on its own.
4. **Finding, decision, assumption and test labels are not questions** and are out of scope for this register: `SR-xx` (security review findings), `D-xx` (ratified decisions), `A-xx` (security assumptions), `S01-SEC-xx` (security test rows), and the other families listed in "Label families that are not question IDs" below. A finding or decision may *point to* a question ID; it never becomes one.
5. One question, one ID: if two labels name the same question they share one ID and both are listed as aliases. One label, one question: if a label was used for two different questions, each question has its own ID and the alias table says which file means which.

---

## S00 questions Q-01 … Q-32 (unchanged)

Status: **Open.** Each entry names the conflict, the restrictive default currently applied (AGENTS.md: "apply the safest restrictive default"), and who decides. "Blueprint" = `REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`; "Convention" = shared S00 conventions issued by the orchestrator. On blueprint-vs-kickoff conflict the blueprint wins (AGENTS.md). Where the orchestrator's convention differs from the blueprint, the convention is applied for S01 and the divergence is recorded here for owner ratification.

Decider codes: OWN = owner, ORC = orchestrator, SEC = security agent, DOM = domain agent, QA = quality agent, AI = AI agent engineer, SRE = platform agent.

| ID | Conflict / ambiguity | Sources | Restrictive default applied | Decider |
|---|---|---|---|---|
| Q-01 | ADR numbering in this repo (adr-001 PWA … adr-008 idempotency) differs from blueprint §5 table (ADR-001 agent-native … ADR-014 observability). Blueprint ADR-008 (one vertical + packs), ADR-009 (sandbox-only outbound), ADR-013 (HITL for risk), ADR-014 (PII-safe observability) have no dedicated file; 009/011 are folded into repo ADR-005, 012 into ADR-007. | Blueprint §5; S00 task assignment | Each repo ADR states the blueprint IDs it implements. Missing blueprint ADRs remain un-accepted and must be written before S04 (014), S07 (009, 013), and first second pack (008). | OWN (OD-13) |
| Q-02 | Idempotency scope: blueprint DDL PK `(tenant_id, principal_id, idempotency_key)` and §10.2 "(tenant, principal, key)"; convention says unique per `(tenant_id, idempotency_key)`. Convention leaves undefined what happens when a different principal in the same tenant reuses a key with the same body (would return another user's goal_id). | Blueprint §9.2, §10.2; Convention | Convention applied (tenant scope). Proposed extension: principal mismatch → 409 `idempotency_conflict`, no disclosure, no mutation. Not yet ratified. | ORC, OWN |
| Q-03 | Canonical JSON details unspecified: number formatting (1 vs 1.0, exponent), Unicode normalization, whether hash is over raw parsed body or validated model with defaults filled, treatment of `null` vs absent. | Blueprint §10.2 "canonical body"; Convention | Hash over parsed client JSON before defaults; no Unicode normalization (byte-exact strings); numbers as parsed by the JSON library (to be pinned with test vectors). Differences ⇒ different hash ⇒ 409 (safe direction). | DOM, QA |
| Q-04 | Body containing `tenant_id` (or header `X-Tenant-Id`): reject or ignore? | Blueprint §19.3 "not trusted"; Convention | Body: unknown field ⇒ 422 (`extra=forbid`). Header: ignored, never read; test asserts it has no effect. | DOM, SEC |
| Q-05 | Error body format: blueprint says RFC 9457-style Problem Details with trace ID; convention says `ErrorV1{code,message,request_id,details}`. | Blueprint §10.2; Convention | `ErrorV1` for S01 (convention). Content-Type `application/json`. `request_id` serves as trace correlator. Mapping to RFC 9457 deferred. | ORC, OWN |
| Q-06 | Blueprint lists 429 (quota) and 503 (dependency unavailable); convention lists only 401/403/404/409/422. | Blueprint §10.2 | S01: DB unavailable ⇒ 503 with `ErrorV1` code `unavailable` is **proposed**, not in convention; until ratified, tests must at least assert no 2xx and no partial write. 429 out of S01 scope. | ORC, QA |
| Q-07 | Valid signature but unknown tenant / no membership / suspended tenant: 401 or 403? Blueprint: "deny if missing or ambiguous". | Blueprint §11.2(2); kickoff ROS-003 | 401 `unauthenticated` for unverifiable token or unknown tenant/principal; 403 `forbidden` only for known principal lacking capability (e.g. `goal.create`). No fallback tenant. | SEC |
| Q-08 | Timestamp naming: `outbox_events.occurred_at` (DDL) vs envelope `occurred_at_utc`; `goals.requested_by` vs `goal_requests.principal_id`. | Blueprint §9.2, §9.3 | Envelope field names follow blueprint §9.3 as frozen in `EventEnvelopeV1`; DB column names may differ but mapping must be explicit and tested. | DOM |
| Q-09 | Blueprint DDL enables RLS only on `goals`, but §9.1 requires tenant scoping on all business tables. | Blueprint §9.1–9.2 | RLS ENABLE+FORCE on `goals`, `goal_requests`, `outbox_events`. `tenants` access restricted by role, no app-role write. | SEC, DOM |
| Q-10 | Outbox relay placement (separate process vs worker) and when it is introduced; §8.1 shows relay → Temporal, but S01 excludes Temporal. | Blueprint §8.1, §16.3 | S01 writes outbox rows only; no relay. Relay arrives in S02 as its own process. | SRE, ORC |
| Q-11 | Relay must read unpublished events across tenants; conflicts with "app role never bypasses RLS". | Blueprint §9.2 note, §11.6 | Dedicated relay DB role with SELECT/UPDATE on `outbox_events` only, documented RLS policy for that role, audited. No such role in S01. | SEC |
| Q-12 | First pack is `b2b_technology_services`, yet the blueprint's example goal is a "manufacturing-services campaign" targeting `electronics_manufacturing`. Also which `goal_type` and `industry_pack` values S01 accepts. | Blueprint §0.1, §2.2, §10.2 | Interpretation: tenant sells tech services to manufacturers. S01 accepts only `industry_pack = "b2b_technology_services@0.1.0"` and `goal_type = "research_accounts"`; others ⇒ 422. | OWN (OD-01, OD-10), DOM |
| Q-13 | OpenAI Agents SDK tracing may export data to the vendor by default; blueprint §11.2(10) forbids exporting prompts/PII to telemetry vendors without contract. | Blueprint §4, §11.2 | Vendor tracing disabled by default; local OTel only. | AI, SEC |
| Q-14 | `execution.outbound_enabled: true` in S01: 422 (validation) vs 403 (policy). | Convention; blueprint §10.2 | 422 `validation_failed` per convention; no row written. | ORC (ratified by convention) |
| Q-15 | Mapping of G0–G7 stages to S00–S12 sprints and H0–H8 gates is not stated explicitly. | Blueprint §16.1, §16.2, §16.5 | Interpretation table in PRODUCT_CHARTER §8; no stage is entered without the stricter of the candidate gates. | OWN |
| Q-16 | Idempotency key retention/expiry undefined. | Blueprint §10.2 | S01: keys never expire (no reuse window). Policy at S02. | ORC |
| Q-17 | Admin plane: required by §1.1 and TB-08 but no sprint builds it explicitly (S09 implies). | Blueprint §1.1, §3.4, §16.2 | No admin functionality exposed in operator API; tenant seeding only via local scripts in S01. | OWN, SRE |
| Q-18 | File names differ: `docs/product/charter.md` (§16.3) vs `PRODUCT_CHARTER.md` (§19.2, kickoff); `S01_gate.md` (§16.3) vs `S01_GATE.md` (§17.4, AGENTS.md); `product_scope_approval.md` (§16.5 H0) vs `S00_GATE.md` (kickoff). Domain schemas `schemas/goal.v1.json` (§19.2) vs `packages/contracts` (§15.1, convention). | Blueprint §16.3, §16.5, §17.4, §19.2 | Use upper-case `PRODUCT_CHARTER.md`, `SXX_GATE.md`, contracts in `packages/contracts`. H0 approval recorded inside `S00_GATE.md`. | ORC |
| Q-19 | Cross-tenant response: §19.3 allows "404/403 by consistent policy". | Blueprint §19.3, §10.2; Convention | 404 `not_found`, identical to absent resource. | Resolved by convention |
| Q-20 | Replay response: §10.2 allows "original response" or "current state if documented". | Blueprint §10.2; Convention | Original 202 body. | Resolved by convention |
| Q-21 | Signed synthetic test token: algorithm, issuer/audience, claims, key handling unspecified. | Kickoff ROS-003; blueprint §15.4 | Proposed: asymmetric signature (e.g. Ed25519/RS256) with local test keypair generated at setup, never committed; claims `sub`, `tenant_id`, `roles`, `iss`, `aud`, `exp`; reject `alg=none`, expired, wrong iss/aud. Not a substitute for OIDC/MFA. | SEC |
| Q-22 | Missing/malformed `Idempotency-Key`: blueprint silent on status; convention has no 400. | Blueprint §10.1; Convention | 422 `validation_failed`, no write. | ORC |
| Q-23 | `tenants.region` NOT NULL but hosting region undecided (OPEN-03). | Blueprint §9.2, §22 | Synthetic tenants use region `local`; any real region value requires OD-05. | OWN |
| Q-24 | `goals.policy_version NOT NULL` but no policy engine exists in S01. | Blueprint §9.2 | Static constant (e.g. `policy@0.0.0-s01`) recorded on every goal; must never be interpreted as a granted policy. | DOM, SEC |
| Q-25 | 202 example body says `"next": "Planning with approved research tools"`, but no planning occurs in S01. Misleading status text conflicts with §0.1 "verified outcomes rather than assertions". | Blueprint §10.2 | S01 response must not claim planning has started; omit `next` or state planning is not enabled. | DOM, ORC |
| Q-26 | Budget/deadline validation bounds unspecified (`max_model_spend_minor`, `max_research_sources`, past deadline, currency set). | Blueprint §10.2 | Positive integers with explicit upper caps; currency enum `INR` only; deadline must be in the future and timezone-aware; else 422. | DOM, QA |
| Q-27 | "Verified qualified meeting" is used as a success metric but never defined. | Blueprint §0.1, §14.3, WF-08 | Proposed definition in PRODUCT_CHARTER §6.1 (external calendar receipt required); not counted until owner confirms. | OWN (OD-06) |
| Q-28 | "Exactly one ordinary human workspace" vs Supervisor/Security roles that need step-up, audit export and policy changes. | Blueprint §0.2, §1.1, §1.2 | Operator workspace for R0–R3 approvals with step-up; policy/global restrictions and audit export only via admin plane. | OWN |
| Q-29 | Owner and Supervisor may be the same person in a small pilot; §22 OPEN-08 forbids self-approval for R3. | Blueprint §11.3, §22 | R3 actions denied until a distinct second approver is named. | OWN (OD-02) |
| Q-30 | v1.1 source documents referenced but absent from repository. | Blueprint header, §19.1 | v2 sole source; `MIGRATION_FROM_V1_1.md` BLOCKED. | OWN (OD-14) |
| Q-31 | §8.1 shows "Verify OIDC principal" in the S01 transaction path, while S01 uses a synthetic token. | Blueprint §8.1, §15.4, kickoff | Synthetic token in S01; OIDC required before G5 pilot. Verification interface designed so OIDC replaces it without changing tenant derivation. | SEC |
| Q-32 | Kickoff deliverable for the architecture worktree lists only charter + ADRs; blueprint §19.2 also asks for "a diagram"; C4/migration/glossary paths assigned by orchestrator. | Kickoff §2; blueprint §19.2, §16.2 S00 (glossary) | All produced; no conflict in content. | — |

## Items requiring owner ratification before S01 code

Q-01, Q-02, Q-05, Q-06, Q-12, Q-21 (security agent proposal), Q-25.

---

## Later questions (S01), permanent IDs

Every question label that was used in the repository after Q-01 … Q-32 were assigned (commit `a2e8fb7`), up to the S01 follow-up round (HEAD `3304707` plus the working tree of 2026-12-12), has a permanent ID below. This includes the S00 workstream registers that were never merged into this file (UX, platform, security, contracts, QA), because their labels collide with these IDs.

**How the IDs were assigned.**

- **Order:** chronological by the commit in which the label first appears (`git log -S`, oldest first). When several labels first appear in the same commit, they follow the order of their defining register row (file path, then line) in that commit.
- **Same question:** a later label that asks *the same question, with the same scope,* as an existing ID becomes an alias of that ID (see "Later labels that name an existing question"). A label that asks only part of an existing question, or overlaps it, gets its own ID and a "Related" note. This keeps every recorded ruling attached to exactly the question it answered.
- **Status:** "Resolved §x" cites the owner ruling in `docs/decisions/S01-ratified.md` (§1 = D-01…D-12, §2 = D-13…D-25, §8 / §8.1 / §8.2 / §8.4 / §8.5 = later owner rulings). "Resolved by default (who)" means a non-owner ruling or an applied restrictive default that no owner ruling has overridden. "Open" means no ruling is recorded. §8.5 is cited from the working tree; it is not yet committed at `3304707`.
- **Owner** uses the decider codes above, plus BE = backend agent, FE = frontend agent, "A-07 impl." = the A-07 persistence implementer. "raised X / decides Y" is used when the two differ.

| ID | Former label(s) and where (full file list in the alias table) | First seen | Question | Status / ruling | Owner |
|---|---|---|---|---|---|
| Q-33 | `G-1` (UX gap) — `docs/product/UX_CONTRACT.md` §6, §10, §15.2 | `22b4557` | Is there a deterministic, tenant- or principal-wide "pause all" command? Blueprint §10.1 has none. | Open (S06). Interim: one `pause` command per goal, disclosed as non-atomic. Must be resolved before S06 sign-off. | DOM + BE + SEC |
| Q-34 | `G-2` (UX gap) — `UX_CONTRACT.md` §10, §15.2 | `22b4557` | Which endpoint serves conversation history (none in §10.1)? | Open (S06). Proposal `GET /v1/conversations/{id}/messages?cursor=`. | DOM + BE |
| Q-35 | `G-3` (UX "ADR question") — `UX_CONTRACT.md` §10, §15.2 | `22b4557` | How is a server-proposed goal confirmed: a `POST /v1/goals` echo of the spec, or a conversation action with a server-held proposal ID? | Open (S06). Preference: server-held proposal ID. | ORC (architecture) + DOM |
| Q-36 | `G-4` (UX gap) — `UX_CONTRACT.md` §10, §15.2 | `22b4557` | Should there be a conversation-level event stream instead of one SSE stream per goal? | Open (S06). Proposal `GET /v1/conversations/{id}/events`. | DOM + BE |
| Q-37 | `G-5` (UX gap) — `UX_CONTRACT.md` §5.4, §10, §15.2 | `22b4557` | How does the client read approval-card details and the offered decision variants (`GET /v1/approvals/{id}`, `viewer_can_decide`)? | Open (S06). Proposal: extend the §10.3 shape. | DOM + SEC |
| Q-38 | `G-6` (UX gap) — `UX_CONTRACT.md` §9.2, §15.2; `docs/evidence/S00_REVIEW.md` §3 | `22b4557` | Browser token storage (BFF `HttpOnly` cookie vs in-memory OIDC PKCE) and CSRF protection. | Open, deferred to S06 (`S00_REVIEW.md` §3). Proposal: BFF cookie + CSRF token. | ORC (architecture) + SEC |
| Q-39 | `G-7` (UX gap) — `UX_CONTRACT.md` §15.2 | `22b4557` | What is the envelope `kind` enum for each card type? | Open (S06). | DOM |
| Q-40 | `G-8` (UX gap) — `UX_CONTRACT.md` §15.2 | `22b4557` | What is the source of truth for status-label copy and i18n keys? | Open (S06). Proposal: keys in UX §5.9. | FE + DOM |
| Q-41 | `ADR-PLAT-01` — `docs/architecture/DEPLOYMENT_PROFILES.md` §7; `S00_REVIEW.md` §3 | `33ed92e` | Which PostgreSQL major/minor runs in production (RDS-supported)? | Open (S10). 17.12 locally. | SRE |
| Q-42 | `ADR-PLAT-02` — `DEPLOYMENT_PROFILES.md` §2, §7; `S00_REVIEW.md` §3 | `33ed92e` | Which local S3 emulator, if any (MinIO licensing and distribution vs an alternative vs none)? | Open (before the first object-storage ticket). MinIO was removed in ROS-001; the `storage` profile is unused. | SRE + legal |
| Q-43 | `ADR-PLAT-03` — `DEPLOYMENT_PROFILES.md` §7; `S00_REVIEW.md` §3 | `33ed92e` | Does the pilot run in a separate cloud account, or in the production account with an isolated tenant? | Open (S10/S11). Default: separate account. | SRE + SEC |
| Q-44 | `ADR-PLAT-04` — `DEPLOYMENT_PROFILES.md` §7; `S00_REVIEW.md` §3 | `33ed92e` | Digest pinning and an automated image/action update bot. | Pinning part done in ROS-001 (digests and action SHAs pinned). Update bot: open (S01). | SRE |
| Q-45 | `ADR-Q3` in the **S00 security register** — `docs/security/THREAT_MODEL.md` (B3 table, §9); `S00_REVIEW.md` | `2e36c93` | Should text fields be Unicode-normalized for storage? | Partly resolved: no normalization in S01 (D-08, §1; `S00_REVIEW.md` §3 maps it to D-08). Normalization for display/search: open, later stage. Not the same question as Q-62 (S01 `ADR-Q3`). | SEC |
| Q-46 | `ADR-Q4` in the **S00 security register** — `THREAT_MODEL.md` §9; `ADVERSARIAL_TESTS.md` SEC-014; `S00_REVIEW.md` | `2e36c93` | Oversized body: `413 payload_too_large` or `422`? | Resolved: 413 (D-03, §1), 64 KiB at the edge before parsing (D-21, §2). Not the same question as Q-63 (S01 `ADR-Q4`). | SEC; OWN ratified |
| Q-47 | `ADR-Q6` in the **S00 security register** — `THREAT_MODEL.md` §9; `S00_REVIEW.md` | `2e36c93` | Which signing algorithm does the synthetic token use? | Resolved: EdDSA only (D-11, §1). Related: Q-21 (covers the whole token profile). Not the same question as Q-65 (S01 `ADR-Q6`). | SEC; OWN ratified |
| Q-48 | `ADR-Q7` in the **S00 security register** — `THREAT_MODEL.md` §9; `S00_REVIEW.md` | `2e36c93` | What are the synthetic token's maximum lifetime and clock skew? | Resolved: lifetime ≤ 15 min, skew ≤ 60 s (D-11, §1). Related: Q-21. Not the same question as Q-66 (S01 `ADR-Q7`). | SEC; OWN ratified |
| Q-49 | `ADR-Q8` in the **S00 security register** — `THREAT_MODEL.md` §9; `ADVERSARIAL_TESTS.md` SEC-051; `S00_REVIEW.md` | `2e36c93` | How are `suspended` / `closed` tenants treated, reads included? | Resolved: suspended tenant gets 403 (D-04, §1; check order later replaced by Q-71). `closed` status: see Q-76. Related: Q-07. Not the same question as Q-67 (S01 `ADR-Q8`). | SEC; OWN ratified |
| Q-50 | contracts `Q-2` — `docs/contracts/README.md` §6; QA `Q2` — `docs/evidence/S01_TEST_PLAN.md` §11; both cited in `S00_REVIEW.md` | `7fd6dea` | Event-envelope field names: blueprint §9.3 flat names or the package's nested shape? | Resolved: blueprint §9.3 names (D-02, §1). Related: Q-08 (envelope vs DB column naming). | DOM |
| Q-51 | contracts `Q-3` — `docs/contracts/README.md` §6; `S00_REVIEW.md` | `7fd6dea` | Should a tolerant consumer model accept unknown additive event fields (S02 relay) while producers stay `extra="forbid"`? | Open (S02). | DOM |
| Q-52 | contracts `Q-4` — `docs/contracts/README.md` §6; `docs/contracts/STATE_MACHINES.md` ("ADR question Q-4"); `S00_REVIEW.md` | `7fd6dea` | How is blueprint §9.5's goal-transition list interpreted (for example `completed` only from `running`)? | Open (deferred to S02, `S00_REVIEW.md` §3). | DOM |
| Q-53 | contracts `Q-5` — `docs/contracts/README.md` §6; `S00_REVIEW.md` | `7fd6dea` | Which error codes beyond the five S00 codes (429, 500, 503 …)? | Resolved: D-03 set (§1), extended by Q-70 (§8, `spend_cap_reached`) and Q-66 (§8.4, `method_not_allowed`): 13 codes. Related: Q-05, Q-06. | DOM |
| Q-54 | contracts `Q-6` — `docs/contracts/README.md` §6; `S00_REVIEW.md` | `7fd6dea` | What is the allowed deadline horizon? | Open. Default: absolute `[2025-01-01, 2100-01-01)`; API helper ≥ now + 5 min, ≤ now + 366 days. Related: Q-26. | DOM |
| Q-55 | contracts `Q-7` — `docs/contracts/README.md` §6; `S00_REVIEW.md` | `7fd6dea` | Which currencies does the contract accept (ISO-wide or INR only)? | Resolved: INR only (D-22, §2). Related: Q-26. Not the `Q-7` in `tests/contract/test_contracts_s01.py`, which means Q-66. | DOM |
| Q-56 | QA `Q3` — `S01_TEST_PLAN.md` §11; `S00_REVIEW.md` | `8503dbe` | Which DB role lets the tests inspect every tenant's rows (no such role existed)? | Resolved: test-only inspector role (D-06, §1); how it is provisioned is Q-61. | QA; SRE + SEC |
| Q-57 | QA `Q5` — `S01_TEST_PLAN.md` §11; `S00_REVIEW.md`; `S01_SECURITY_TEST_LIST.md` §1.2 | `8503dbe` | Concurrent identical requests: 202 only, or 202 / 409? | Resolved: 202 only (D-09, §1). | QA; ORC |
| Q-58 | QA `Q6` — `S01_TEST_PLAN.md` §11 | `8503dbe` | Which table/column names may the tests assume (`goals.status`, `goal_requests.response`)? | Open: no ruling recorded (source: adjust `SCHEMA` once ROS-004 lands). | QA |
| Q-59 | QA `Q7` — `S01_TEST_PLAN.md` §11; `S00_REVIEW.md` | `8503dbe` | `GoalReadV1` identifier: may the tests accept `id` as well as `goal_id`? | Open: contracts say `goal_id`; tightening not recorded. | QA |
| Q-60 | `ADR-Q1` in the **S01 security list register** — `docs/security/S01_SECURITY_TEST_LIST.md` §8; `S01_SECURITY_REVIEW.md` | `a64a349` | Does an unauthenticated oversized request get 401 (D-04 order) or 413 (D-21 edge limit)? | Resolved: 413 before 401 (§8 Q-9 row, §8.2; reviewer's BE-Q4 ruling). Related: Q-72. | SEC; OWN |
| Q-61 | `ADR-Q2` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §8; `S01-ratified.md` §8; many files (alias table) | `a64a349` | How is the test-only inspector role created, given that only a superuser can grant BYPASSRLS and the tests must never use the superuser? | Resolved §8 (ADR-Q2 row): one operator step over the Unix socket, outside app and test processes. Extended to probe roles by Q-84 (§8.4). | SEC; OWN |
| Q-62 | `ADR-Q3` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §4.6, §8; `tokens.py`; `test_authn.py` | `a64a349` | Is an `aud` array that contains the pinned audience accepted? | Open. Default: rejected; `aud` must be a string equal to the pinned value. | SEC |
| Q-63 | `ADR-Q4` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §4.11, §8; `test_validation_rules.py` | `a64a349` | Non-string or missing `goal_type`: `unsupported_goal_type` or `validation_failed`? | Open. Default: strings → `unsupported_goal_type`; non-strings or missing → `validation_failed`. | SEC + DOM |
| Q-64 | `ADR-Q5` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §4.16, §8; `API_DESIGN.md` §5; `config.py`; `profile_safety.py`; `test_profile_safety.py` | `a64a349` | What does startup do with an unknown `REVENUEOS_ENV` value? | Open. Default: refuse (`unknown_profile`); consistent with Q-88 (§8.4). | SEC |
| Q-65 | `ADR-Q6` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §4.16, §8; `S01-ratified.md` §8; many files (alias table) | `a64a349` | Must startup refuse an unsafe app DB role (superuser, BYPASSRLS, member of either, owner of a tenant table)? | Resolved §8 (ADR-Q6 row): accepted permanently, all environments; extended by §8.2 (APP URL ≠ migration role). Indirect-superuser test: Q-100. | SEC; OWN |
| Q-66 | `ADR-Q7` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §8; `S01-ratified.md` §8.4; `API_DESIGN.md` §9; contracts; `Q-7` in `tests/contract/test_contracts_s01.py` | `a64a349` | Which `ErrorV1` code does a 405 carry? | Resolved §8.4 (ADR-Q7 row, owner override): `method_not_allowed` + `Allow`. Supersedes the reviewer's interim `not_found` (`S01_SECURITY_REVIEW.md` §3). | SEC; OWN |
| Q-67 | `ADR-Q8` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §4.2, §8; `A07_RLS_DESIGN.md` §10 | `a64a349` | Which role runs the D-23 idempotency purge job, which needs DELETE on `goal_requests` that the app role does not have? | Open. Default: a separate role with DELETE on that one table; the app role's DELETE allowlist stays empty. Related: Q-74. | SEC |
| Q-68 | `ADR-Q9` in the **S01 security list register** — `S01_SECURITY_TEST_LIST.md` §8; `test_tenant.py` | `a64a349` | Pydantic `loc` reflects attacker-chosen key names in 422 bodies: redact or cap? | Open, partly addressed: invented keys become `"*"` (`HTTP_ERRORS.md` §4). A length cap for `loc` entries is still proposed. | SEC |
| Q-69 | `ADR-Q10` — `S01_SECURITY_TEST_LIST.md` §8; `API_DESIGN.md` §3; `store.py`; `test_error_precedence.py` | `a64a349` | May tenant status be cached? | Open. Default: no cache; the next request after a suspension gets 403. | SEC |
| Q-70 | `Q-8` (contracts register, owner ruling) — `docs/contracts/README.md` §6; `S01-ratified.md` §8; many files (alias table) | `4755284` | What model-spend ceiling applies, and how is it enforced? | Resolved §8 (Q-8 row): hard caps, fail closed: ₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global; reserve before, reconcile after; `paused_budget`; 429 `spend_cap_reached`. Contract additions §8.1(3). Enforcement S04. | DOM; OWN |
| Q-71 | `Q-9` (contracts register, owner ruling); `Q9-row1..7` in `S01_TEST_PLAN.md` — many files (alias table) | `4755284` | When several checks fail, which error wins? (First raised as "`unsupported_goal_type` precedence"; the owner ruled the general order under the same label.) | Resolved §8 (Q-9 row) and §8.2 (D-04 amended): first failing check wins: 413 → 415 → 401 → 403 → 429 → 422 parse → 409 → 422 validation. Routing steps in front: Q-96. | DOM; OWN |
| Q-72 | `Q-10` (contracts register, owner ruling) outside the S00 files — many files (alias table) | `4755284` | May the edge return 413 before authentication, and how does it count bytes? | Resolved §8 (Q-10 row): yes, `ErrorV1` shape, counted while streaming; the app keeps its own 64 KiB check. Edge test exclusion: Q-98. Not the same question as Q-10 (relay placement). | DOM + SEC; OWN |
| Q-73 | `A07-Q1` — `docs/architecture/A07_RLS_DESIGN.md` §10; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md` | `b817182` | With no UPDATE grant, S01-SEC-04(b)/07(c) get 42501 instead of rowcount 0: is that acceptable as fail-closed? | Resolved by default (security reviewer, `S01_SECURITY_REVIEW.md` §3): accepted; the S02 migration that grants UPDATE must make those rows exercise the policy path. | A-07 impl. / SEC |
| Q-74 | `A07-Q2` — `A07_RLS_DESIGN.md` §10 | `b817182` | How do cross-tenant jobs (S02 outbox relay, D-23 purge) work when every table is FORCE RLS? | Open (S02). Nothing granted; per-tenant iteration or dedicated narrowly scoped roles, either with security-reviewer approval. Related: Q-11, Q-67. | A-07 impl. / SEC |
| Q-75 | `A07-Q3` — `A07_RLS_DESIGN.md` §8, §10; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md`; `tests/ci/check_tenant_context.py` | `b817182` | S01-SEC-22 says every `app.tenant_id` occurrence must be `set_config(…, :bind, true)`: may policies and guards read `current_setting('app.tenant_id', true)`? | Resolved by default (security reviewer, §3): reads allowed; writes only through the bound-parameter `set_config(…, true)`. | A-07 impl. / SEC |
| Q-76 | `A07-Q4` — `A07_RLS_DESIGN.md` §10 | `b817182` | Should tenant status include blueprint §9.2's `closed` (D-04 names only `active` / `suspended`)? | Open. Default: CHECK allows only `active`, `suspended`; adding `closed` is a constraint change with defined API behaviour. Related: Q-49. | A-07 impl. / ORC (decider not named in the source) |
| Q-77 | `A07-Q5` — `A07_RLS_DESIGN.md` §10; `S01-ratified.md` §8.2; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md` | `b817182` | Who provisions tenants, given that the app role has no INSERT on `tenants`? | Resolved by default (security reviewer, §3): the owner role only (`revenueos-seed`, migration URL, as §8.2 allows), inside the new tenant's context. | A-07 impl. / SEC |
| Q-78 | QA `Q8` — `S01_TEST_PLAN.md` §11 | `acbfb6a` | What is the app DSN variable name (`REVENUEOS_APP_DATABASE_URL` vs `REVENUEOS_TEST_DATABASE_URL`)? | Resolved §8 (DB URL naming) as corrected by §8.2: three role-named URLs; `TEST_` names retired. | QA; ORC → OWN |
| Q-79 | QA `Q9` (the `\| Q9 \|` register row only) — `S01_TEST_PLAN.md` §11 | `acbfb6a` | May the secret scan exclude `docs/**` because the spec quotes a superuser DSN? | Resolved §8 (secret scan scope): no exclusion; docs use `example-*` placeholders. | QA; SEC → OWN |
| Q-80 | QA `Q10` — `S01_TEST_PLAN.md` §11 | `acbfb6a` | The persistence suite downgrades and upgrades the shared `revenueos_test`, dropping the inspector's grants and the A-07 rows: run the A-07 gate on a dedicated DB? | Open: no ruling recorded. | QA + SRE |
| Q-81 | `A07-Q6` — `A07_RLS_DESIGN.md` §10; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md` | `ac4e64d` | May `set-tenant-status` accept any tenant ID? | Resolved by default (security reviewer, §3): only the four seeded synthetic IDs; widening needs a reason and review. | A-07 impl. / SEC |
| Q-82 | `A07-Q7` — `A07_RLS_DESIGN.md` §10; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md` | `ac4e64d` | Should the seed write sample goals so the A-07 rows can run before the API exists? | Resolved by default (security reviewer, §3): no; non-vacuity rows come from accepted API POSTs. | A-07 impl. / SEC |
| Q-83 | `ADR 1` — `S01-ratified.md` §8.4; `S01_SECURITY_REVIEW.md`; `S01_SECURITY_TEST_LIST.md`; `.github/`, `Makefile`, `.gitleaks.toml`, `infra/local/` (alias table) | `1172b6e` | Secrets found in git history: fingerprint baseline or history squash? | Resolved §8.4 (ADR 1 row): baseline of exactly the 12 known findings by fingerprint, no squash; any new finding fails; the owner rotates `infra/local/.env` (rotation still pending per `S01_SECURITY_REVIEW.md` §8.4). | SEC + SRE; OWN |
| Q-84 | `PROBE-01`; QA `Q13` (also written `QA "Q13"`, `owner Q13`) — `S01-ratified.md` §8.4; `S01_TEST_PLAN.md`; `S01_SECURITY_REVIEW.md`; `S01_SECURITY_TEST_LIST.md` §4.17; tests (alias table) | `1172b6e` | May QA create probe roles for the transitive-membership boot case, and under which limits? | Resolved §8.4 (PROBE-01 row): `probe_` prefix, test database only, dropped in teardown, created by the Q-61 operator step; CI fails on `probe_` in a production migration. Extended by Q-100 (§8.5). | QA; OWN |
| Q-85 | `Q-11` (contracts register, owner ruling) outside the S00 files — many files (alias table) | `1172b6e` | When a call's estimate exceeds the remaining budget, clamp or refuse? (Raised as "request budget vs per-goal cap".) | Resolved §8.4 (Q-11 row): no clamping; remaining = lowest of goal, tenant-day, global-month; refused → `paused_budget`. Residual, open: whether the request's `max_model_spend_minor` becomes a fourth input to the minimum (S04, contracts README). Not the same question as Q-11 (relay role). | DOM; OWN |
| Q-86 | `Q-12` (contracts register, owner ruling, incl. "Q-12 details") outside the S00 files — many files (alias table) | `1172b6e` | How does a goal leave `paused_budget`? | Resolved §8.4 (Q-12 row): explicit only (audited resume to the previous state, or cancel), no auto-resume, auto-cancel after 7 days; details §8.5 ("Q-12 details" row: 7 × 24 h UTC, agents never cancel, invalid previous state → resume refused, cancel allowed, alert). Not the same question as Q-12 (first pack and goal types). | DOM; OWN |
| Q-87 | `Q-13` (contracts register, owner ruling) outside the S00 files — many files (alias table) | `1172b6e` | Spend-cap windows: which time zone, calendar or rolling? | Resolved §8.4 (Q-13 row): calendar windows in `Asia/Kolkata`, stored in UTC, `Retry-After` = seconds to reset, zone set per deployment. Follow-up §8.5 (tzdata row, unlabelled): pin `tzdata`, refuse startup if the zone cannot be loaded. Not the same question as Q-13 (SDK tracing). | DOM; OWN |
| Q-88 | `BE-Q3` — `S01-ratified.md` §8.4; `API_DESIGN.md` §9; `S01_SECURITY_REVIEW.md`; `S01_SECURITY_TEST_LIST.md` | `1172b6e` | Is there a `ci` profile? | Resolved §8.4 (BE-Q3 row): no; CI runs with `REVENUEOS_ENV=test`; `ci` is refused as `unknown_profile`. | BE; OWN |
| Q-89 | `BE-Q2`; `QA-Q12`; QA `Q12` — `S01-ratified.md` §8.4; `API_DESIGN.md` §9; `S01_SECURITY_REVIEW.md` §3; `S01_TEST_PLAN.md` §11; `S01_SECURITY_TEST_LIST.md` | `1172b6e` | Lying `Content-Length` (declared length smaller than the body, or `Transfer-Encoding` + `Content-Length`): must the app answer 413, or is the case edge-owned, and may the edge answer 400? | Resolved §8.4 ("False Content-Length (BE-Q2 / QA-Q12)" row): deferring to the edge is accepted only if the app's 64 KiB limit counts bytes actually read. Reviewer (§3): the app answers 413 for TE + CL; the edge may reject TE + CL with 400. `S01_TEST_PLAN.md` still lists `Q12` as open (stale). | BE + QA; OWN |
| Q-90 | `BE-Q1` — `API_DESIGN.md` §3, §7.1, §9; `S01_SECURITY_REVIEW.md` §3; `S01_TEST_PLAN.md`; `S01_SECURITY_TEST_LIST.md` §4.18; tests (alias table) | `b4fcd36` | May a test-only hook force 429 so the 429 precedence rows can run? | Resolved by default (security reviewer, `S01_SECURITY_REVIEW.md` §3): approved with five conditions (test profile only, process config only, module not imported elsewhere, labelled "forced", own port). | BE / SEC |
| Q-91 | `BE-Q4` — `API_DESIGN.md` §9; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md` | `b4fcd36` | The security list still describes the retired D-04 order: which order governs? | Resolved by default (security reviewer, §3): Q-71 governs; the list was regenerated (§8.4 SR-10). | BE / SEC |
| Q-92 | QA `Q11` (also `QA Q11`) — `S01_TEST_PLAN.md` §11; `S01_SECURITY_REVIEW.md` §3 | `b4fcd36` | 429 rows: `xfail(strict=True)` or the BLOCKED marker? | Resolved by default (security reviewer, §3): BLOCKED; xfail overruled. The rows now run on forced instances (Q-90). | QA / SEC |
| Q-93 | QA `Q14` (also `QA Q14`) — `S01_TEST_PLAN.md` §11; `S01_SECURITY_REVIEW.md` §3; `S01_SECURITY_TEST_LIST.md`; `tests/security/unit/test_token_clock.py` | `b4fcd36` | Who writes the S01-SEC-33 clock-boundary test, given that QA imports no implementation code? | Resolved by default (security reviewer, §3): QA owns it, against the H-SEC-7 entry point; the backend's own test does not count. | QA / SEC |
| Q-94 | `BE-Q5` — `API_DESIGN.md` §9; `S01_SECURITY_REVIEW.md` §8.4, §8.5 | `3304707` | SR-08 strictness: refuse `example-*` token identifiers outside local/test? Refuse the synthetic audience as a substring? | Resolved by default (security reviewer, `S01_SECURITY_REVIEW.md` §8.5): (a) `example-*` accepted; (b) exact normalised match only. Decider listed as SEC / OWN; no owner confirmation recorded. | BE; SEC / OWN |
| Q-95 | `Q-11a` (also `contracts Q-11a`, "ADR question Q-11a") — `docs/contracts/README.md` §6; `S01-ratified.md` §8.5; `spend_caps.py`; tests | `3304707` | May a zero-cost estimate be reserved? | Resolved §8.5 (Q-11a row): no; an estimate of 0 is refused. | DOM; OWN |
| Q-96 | `Q-14` (contracts register; also `contracts Q-14`, "ADR question Q-14") outside `adr-005` — `docs/contracts/README.md` §6; `HTTP_ERRORS.md` §2.6; `API_DESIGN.md`; `errors.py`; `S01-ratified.md` §8.5 | `3304707` | Where do routing checks (404 / 405) sit relative to 413 / 415 / 401? | Resolved §8.5 (Q-14 row): routing first; the app reads no body byte before routing. Not the same question as Q-14 (`outbound_enabled` 422 vs 403). | DOM; OWN |
| Q-97 | `Q-12a` ("ADR question Q-12a"); ruled by the owner under finding label SR-17 — `S01_SECURITY_REVIEW.md` §8.1, §8.5; `STATE_MACHINES.md` | `3304707` | Once the 7-day auto-cancel is due, may a human still resume a `paused_budget` goal? | Resolved §8.5 (SR-17 row): cancel only; "due" is judged on database time. (SR-17 remains a finding label; it is not an alias.) | DOM; OWN |
| Q-98 | `SRQ-1` — `S01_SECURITY_TEST_LIST.md` §8; `S01-ratified.md` §8.5; tests and gate files (alias table) | `3304707` | With no edge in S01, may the gate exclude the edge-413 test (S01-SEC-80 / N5), or must an edge exist first? | Resolved §8.5 (SRQ-1 row): named S01-only exclusion, reported EXCLUDED, never passed; compensating control S01-SEC-79; expires at the first non-local deployment or G5. Every other BLOCKED check still fails. | SEC; OWN |
| Q-99 | `SRQ-2` — `S01_SECURITY_TEST_LIST.md` §8; `S01-ratified.md` §8.5; code and tests (alias table) | `3304707` | Add a test-only fault point so `500 internal_error` is exercised e2e? | Resolved §8.5 (SRQ-2 row): yes, one e2e test; `ErrorV1` body with no traceback, SQL or file paths. | SEC; OWN |
| Q-100 | `SRQ-3` — `S01_SECURITY_TEST_LIST.md` §8; `S01-ratified.md` §8.5; `S01_TEST_PLAN.md`; `tests/README.md` | `3304707` | Test the refusal of a transitive member of a superuser role, which needs a probe path to the superuser? | Resolved §8.5 (SRQ-3 row): add the test with `probe_a → probe_b → superuser`; startup must refuse; Q-84 rules apply. | SEC; OWN |
| Q-101 | `SRQ-4` — `S01_SECURITY_TEST_LIST.md` §8; `S01-ratified.md` §8.5; `profile_safety.py`; tests | `3304707` | Are whitespace and letter-case variants of the synthetic token values "equal" under SR-08? | Resolved §8.5 (SRQ-4 row): values are trimmed and case-folded before comparison. | SEC; OWN |

### Later labels that name an existing question

These labels ask the same question, with the same scope, as an S00 ID. They get no new ID.

| Existing ID | Later alias(es) and where | First seen |
|---|---|---|
| Q-02 | contracts `Q-1` (`docs/contracts/README.md` §6; `S00_REVIEW.md` as `contracts README Q-1`); `ADR-Q1` in the S00 security register (`THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md`); QA `Q1` (`S01_TEST_PLAN.md`, `S00_REVIEW.md`) | `2e36c93` / `7fd6dea` / `8503dbe` |
| Q-03 | `ADR-Q2` in the S00 security register (`THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `S00_REVIEW.md`) | `2e36c93` |
| Q-14 | `ADR-Q5` in the S00 security register (`THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`) | `2e36c93` |
| Q-16 | `ADR-Q9` in the S00 security register (`THREAT_MODEL.md`, `S00_REVIEW.md`) | `2e36c93` |
| Q-19 | QA `Q4` (`S01_TEST_PLAN.md`) | `8503dbe` |

### Labels used for more than one question

Each of these literal strings means different questions in different files. The alias table resolves each by file.

| Literal label(s) | Meaning A (files) | Meaning B (files) |
|---|---|---|
| `ADR-Q1` … `ADR-Q9` | S00 security register, `THREAT_MODEL.md` §9 (also in `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md`): `ADR-Q1` → Q-02, `ADR-Q2` → Q-03, `ADR-Q3` → Q-45, `ADR-Q4` → Q-46, `ADR-Q5` → Q-14, `ADR-Q6` → Q-47, `ADR-Q7` → Q-48, `ADR-Q8` → Q-49, `ADR-Q9` → Q-16 | S01 security list register, `S01_SECURITY_TEST_LIST.md` §8 (every other file, including the owner rulings "ADR-Q2", "ADR-Q6", "ADR-Q7"): `ADR-Q1` … `ADR-Q9` → Q-60 … Q-68 (`ADR-Q10` → Q-69 exists only here) |
| `Q-10` … `Q-14` | This file's Q-10 (relay placement), Q-11 (relay DB role), Q-12 (first pack and S01 goal types), Q-13 (SDK tracing), Q-14 (`outbound_enabled` 422 vs 403): kept, in `C4.md`, `adr-003` … `adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` | Contracts/owner register: `Q-10` → Q-72 (edge 413), `Q-11` → Q-85 (budget above cap), `Q-12` → Q-86 (`paused_budget` exits), `Q-13` → Q-87 (cap windows), `Q-14` → Q-96 (routing position), in every other file |
| `Q-1` … `Q-7` vs `Q-01` … `Q-07` | `Q-01` … `Q-07` (two digits) are this file's IDs | `Q-1` … `Q-7` (one digit) are the contracts register: `Q-1` → Q-02 (not Q-01), `Q-2` → Q-50, `Q-3` → Q-51, `Q-4` → Q-52, `Q-5` → Q-53, `Q-6` → Q-54, `Q-7` → Q-55 |
| `Q-7` | contracts register, currency list → Q-55 (`docs/contracts/README.md`, `S00_REVIEW.md`) | shorthand for S01 `ADR-Q7` (405 code) → Q-66, in the CT-017 assertion message of `tests/contract/test_contracts_s01.py` |
| `Q11` … `Q14` (QA) vs `Q-11` … `Q-14` | QA register: `Q11` → Q-92, `Q12` → Q-89, `Q13` → Q-84, `Q14` → Q-93 | contracts/owner `Q-11` → Q-85, `Q-12` → Q-86, `Q-13` → Q-87, `Q-14` → Q-96 (or this file's Q-11 … Q-14, see above) |
| `Q9` | QA register row `\| Q9 \|` (secret-scan scope) → Q-79 | `Q9-row1..7` in `S01_TEST_PLAN.md` §6.4 = the Q-9 adjacent-pair rows → Q-71 |

Not a collision, recorded for clarity: `Q-9` was raised in contracts 0.2.0 as "`unsupported_goal_type` precedence" and ruled by the owner as the general error precedence under the same label; it is one question with a widened scope (Q-71). `Q-11` was raised as "request budget vs per-goal cap" and ruled as "budget above cap"; one question (Q-85).

---

## Alias table: old label → permanent ID

For the mechanical rewrite pass. Rows are sorted by old label (natural order). **Old label** is the exact literal string. **Where it applies** is the scope rule; it decides which ID a literal gets in a given file and also covers files created later. **Snapshot files** lists every file where the literal occurs with that meaning, with the number of occurrences, as found on 2026-12-12 in HEAD `3304707` plus the working tree (tracked, modified and untracked-not-ignored files; `docs/specs/`, `.venv`, caches and this file excluded). Counts in files that other agents are editing will drift; the scope rule is authoritative.

How to rewrite:

- Replace the old literal with the new ID. Following rule 3, the old label may be kept in parentheses after it, e.g. `Q-84 (PROBE-01)`.
- The literal is often preceded or followed by a register qualifier that only existed to tell the registers apart. Drop or rewrite the qualifier together with the label. Observed forms: `contracts Q-n`, `contracts README Q-1`, `ADR question Q-n`, `README ADR question Q-11`, `QA Qn`, `QA "Q13"`, `owner Q13`, `owner Q-n`, `ruling Q-n`, `SEC ADR-Qn`, `THREAT_MODEL ADR-Qn`, `v1 ADR-Q1`, `ADR_QUESTIONS Q-nn`, `` `ADR_QUESTIONS.md` Q-nn``, `(contracts label)`, `(contracts register)`.
- Two-digit `Q-01` … `Q-09` and `Q-15` … `Q-32` always mean this file's S00 questions: leave them. `Q-10` … `Q-14` are kept only where the table says "keep".
- Do **not** rename code identifiers that embed a label (they are test IDs and markers cited elsewhere): `test_q6_*` (`tests/security/test_profile_safety.py`), `Q9_ORDER`, `test_error_check_order_is_the_q9_order`, `test_error_codes_exact_d03_set_plus_q8_and_adr_q7` (`packages/contracts/tests/test_events_errors_approvals_packs.py`), `Q9_ORDER`, `test_ct017_error_codes_match_d03_plus_q8_plus_q7`, `test_ct028_error_check_order_is_q9` (`tests/contract/test_contracts_s01.py`), `test_check_order_matrix_q9` (`tests/security/test_tenant_status.py`), the pytest marker `q9` (`tests/conftest.py`, `tests/acceptance/test_error_precedence.py`). Renaming them is a separate change by their owners.

| Old label | Where it applies (scope rule) | Snapshot files (occurrences) | Total | New ID |
|---|---|---|---|---|
| `A07-Q1` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (4) | 7 | **Q-73** |
| `A07-Q2` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (1) | 1 | **Q-74** |
| `A07-Q3` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (2); `tests/ci/check_tenant_context.py` (1) | 6 | **Q-75** |
| `A07-Q4` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (1) | 1 | **Q-76** |
| `A07-Q5` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (1); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1) | 4 | **Q-77** |
| `A07-Q6` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1) | 3 | **Q-81** |
| `A07-Q7` | A-07 design register (`A07_RLS_DESIGN.md` §10); every file | `docs/architecture/A07_RLS_DESIGN.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1) | 3 | **Q-82** |
| `ADR 1` | owner ruling set 3 label (`S01-ratified.md` §8.4); every file | `.github/scripts/gitleaks_baseline.py` (4); `.github/scripts/secret_scan.sh` (4); `.github/workflows/ci.yml` (3); `.gitleaks.toml` (1); `Makefile` (2); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (4); `docs/security/S01_SECURITY_TEST_LIST.md` (6); `infra/local/.env.example` (1); `infra/local/README.md` (2); `infra/local/rotate-local-passwords.sh` (1); `infra/local/rotate_local_passwords.py` (1); `tests/ci/test_ci_checks.py` (1) | 31 | **Q-83** |
| `ADR-PLAT-01` | platform register (`DEPLOYMENT_PROFILES.md` §7); every file | `docs/architecture/DEPLOYMENT_PROFILES.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-41** |
| `ADR-PLAT-02` | platform register (`DEPLOYMENT_PROFILES.md` §7); every file | `docs/architecture/DEPLOYMENT_PROFILES.md` (2); `docs/evidence/S00_REVIEW.md` (1) | 3 | **Q-42** |
| `ADR-PLAT-03` | platform register (`DEPLOYMENT_PROFILES.md` §7); every file | `docs/architecture/DEPLOYMENT_PROFILES.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-43** |
| `ADR-PLAT-04` | platform register (`DEPLOYMENT_PROFILES.md` §7); every file | `docs/architecture/DEPLOYMENT_PROFILES.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-44** |
| `ADR-Q1` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (2); `docs/security/ADVERSARIAL_TESTS.md` (1); `docs/security/PRIVACY_DATA_MAP.md` (1); `docs/security/THREAT_MODEL.md` (3) | 7 | **Q-02** |
| `ADR-Q1` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `docs/evidence/S01_SECURITY_REVIEW.md` (2); `docs/security/S01_SECURITY_TEST_LIST.md` (4) | 6 | **Q-60** |
| `ADR-Q2` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (3); `docs/security/ADVERSARIAL_TESTS.md` (1); `docs/security/THREAT_MODEL.md` (1) | 5 | **Q-03** |
| `ADR-Q2` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `.github/workflows/ci.yml` (1); `Makefile` (1); `docs/architecture/A07_RLS_DESIGN.md` (3); `docs/architecture/DEPLOYMENT_PROFILES.md` (1); `docs/decisions/S01-ratified.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (9); `docs/evidence/S01_TEST_PLAN.md` (3); `docs/security/S01_SECURITY_TEST_LIST.md` (12); `infra/local/.env.example` (2); `infra/local/README.md` (3); `infra/local/audit_pg_connections.py` (3); `infra/local/docker-compose.gate.yml` (1); `infra/local/gate-a07.sh` (3); `infra/local/rotate-local-passwords.sh` (1); `infra/local/rotate_local_passwords.py` (3); `infra/local/rotation_selftest.py` (1); `infra/local/run-with-env.sh` (1); `packages/persistence/tests/test_role_safety_db.py` (1); `tests/ci/check_probe_roles.py` (1); `tests/fixtures/create_inspector_role.sh` (1); `tests/fixtures/create_probe_roles.sh` (1); `tests/security/test_inspector_role.py` (1); `tests/security/test_probe_roles.py` (2); `tests/security/test_profile_safety.py` (1) | 58 | **Q-61** |
| `ADR-Q3` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (1); `docs/security/THREAT_MODEL.md` (2) | 3 | **Q-45** |
| `ADR-Q3` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `apps/api/src/revenueos_api/tokens.py` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (2); `tests/security/test_authn.py` (1) | 4 | **Q-62** |
| `ADR-Q4` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (3); `docs/security/ADVERSARIAL_TESTS.md` (1); `docs/security/THREAT_MODEL.md` (2) | 6 | **Q-46** |
| `ADR-Q4` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `docs/security/S01_SECURITY_TEST_LIST.md` (2); `tests/security/test_validation_rules.py` (1) | 3 | **Q-63** |
| `ADR-Q5` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/security/ADVERSARIAL_TESTS.md` (1); `docs/security/THREAT_MODEL.md` (1) | 2 | **Q-14** |
| `ADR-Q5` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `apps/api/src/revenueos_api/config.py` (1); `apps/api/src/revenueos_api/profile_safety.py` (2); `docs/architecture/API_DESIGN.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (3); `tests/security/test_profile_safety.py` (2) | 9 | **Q-64** |
| `ADR-Q6` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (1); `docs/security/THREAT_MODEL.md` (1) | 2 | **Q-47** |
| `ADR-Q6` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `apps/api/src/revenueos_api/__init__.py` (1); `apps/api/src/revenueos_api/profile_safety.py` (3); `docs/architecture/A07_RLS_DESIGN.md` (5); `docs/architecture/API_DESIGN.md` (2); `docs/decisions/S01-ratified.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (3); `docs/evidence/S01_TEST_PLAN.md` (11); `docs/security/S01_SECURITY_TEST_LIST.md` (16); `infra/local/.env.example` (1); `infra/local/run-with-env.sh` (1); `packages/persistence/src/revenueos_persistence/__init__.py` (1); `packages/persistence/src/revenueos_persistence/roles.py` (3); `packages/persistence/tests/roletest_init/10-throwaway-roles.sh` (1); `packages/persistence/tests/test_role_safety_db.py` (2); `packages/persistence/tests/test_unit.py` (1); `tests/README.md` (4); `tests/fixtures/create_probe_roles.sh` (3); `tests/revenueos_testlib.py` (1); `tests/security/test_probe_roles.py` (1); `tests/security/test_profile_safety.py` (8) | 70 | **Q-65** |
| `ADR-Q7` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (1); `docs/security/THREAT_MODEL.md` (1) | 2 | **Q-48** |
| `ADR-Q7` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `apps/api/pyproject.toml` (1); `apps/api/src/revenueos_api/app.py` (1); `apps/api/src/revenueos_api/errors.py` (1); `apps/api/tests/test_app_unit.py` (1); `docs/architecture/API_DESIGN.md` (3); `docs/contracts/HTTP_ERRORS.md` (4); `docs/contracts/README.md` (5); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (3); `docs/security/S01_SECURITY_TEST_LIST.md` (12); `packages/contracts/README.md` (1); `packages/contracts/src/revenueos_contracts/__init__.py` (1); `packages/contracts/src/revenueos_contracts/errors.py` (5); `packages/contracts/tests/test_events_errors_approvals_packs.py` (3); `tests/acceptance/test_error_precedence.py` (1); `tests/contract/test_contracts_s01.py` (4); `tests/revenueos_e2e.py` (2); `tests/security/test_health.py` (1); `tests/security/test_routing.py` (1) | 51 | **Q-66** |
| `ADR-Q8` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (3); `docs/security/ADVERSARIAL_TESTS.md` (1); `docs/security/THREAT_MODEL.md` (2) | 6 | **Q-49** |
| `ADR-Q8` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `docs/architecture/A07_RLS_DESIGN.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (2) | 3 | **Q-67** |
| `ADR-Q9` | S00 security register (`THREAT_MODEL.md` §9); only in the S00 security files: `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`, `S00_REVIEW.md` | `docs/evidence/S00_REVIEW.md` (1); `docs/security/THREAT_MODEL.md` (1) | 2 | **Q-16** |
| `ADR-Q9` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file **except** the four S00 security files | `docs/security/S01_SECURITY_TEST_LIST.md` (1); `tests/security/test_tenant.py` (1) | 2 | **Q-68** |
| `ADR-Q10` | S01 security list register (`S01_SECURITY_TEST_LIST.md` §8); every file | `apps/api/src/revenueos_api/store.py` (2); `docs/architecture/API_DESIGN.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1); `tests/acceptance/test_error_precedence.py` (1) | 5 | **Q-69** |
| `BE-Q1` | backend register (`API_DESIGN.md` §9); every file | `apps/api/tests/test_app_unit.py` (1); `docs/architecture/API_DESIGN.md` (7); `docs/evidence/S01_SECURITY_REVIEW.md` (7); `docs/evidence/S01_TEST_PLAN.md` (2); `docs/security/S01_SECURITY_TEST_LIST.md` (14); `tests/README.md` (1); `tests/acceptance/test_error_precedence.py` (5); `tests/revenueos_forced.py` (3); `tests/security/test_forced_429.py` (3); `tests/security/test_profile_safety.py` (2) | 45 | **Q-90** |
| `BE-Q2` | backend register (`API_DESIGN.md` §9); every file | `apps/api/tests/test_app_unit.py` (1); `docs/architecture/API_DESIGN.md` (2); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (2); `docs/security/S01_SECURITY_TEST_LIST.md` (2) | 8 | **Q-89** |
| `BE-Q3` | backend register (`API_DESIGN.md` §9); every file | `docs/architecture/API_DESIGN.md` (1); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (3); `docs/security/S01_SECURITY_TEST_LIST.md` (5) | 10 | **Q-88** |
| `BE-Q4` | backend register (`API_DESIGN.md` §9); every file | `docs/architecture/API_DESIGN.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1) | 3 | **Q-91** |
| `BE-Q5` | backend register (`API_DESIGN.md` §9); every file | `docs/architecture/API_DESIGN.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (3); `tests/security/test_profile_safety.py` (1) | 5 | **Q-94** |
| `G-1` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (3) | 3 | **Q-33** |
| `G-2` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (2) | 2 | **Q-34** |
| `G-3` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (2) | 2 | **Q-35** |
| `G-4` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (2) | 2 | **Q-36** |
| `G-5` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (3) | 3 | **Q-37** |
| `G-6` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/evidence/S00_REVIEW.md` (1); `docs/product/UX_CONTRACT.md` (2) | 3 | **Q-38** |
| `G-7` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (1) | 1 | **Q-39** |
| `G-8` | UX register (`UX_CONTRACT.md` §15.2); every file except the `S00_REVIEW.md` REV-20 range (§5.4 S1) | `docs/product/UX_CONTRACT.md` (1) | 1 | **Q-40** |
| `PROBE-01` | owner ruling set 3 label; every file | `docs/decisions/S01-ratified.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (5); `docs/evidence/S01_TEST_PLAN.md` (4); `docs/security/S01_SECURITY_TEST_LIST.md` (15); `tests/README.md` (4); `tests/ci/check_probe_roles.py` (1); `tests/ci/test_ci_checks.py` (1); `tests/fixtures/create_probe_roles.sh` (4); `tests/security/test_probe_roles.py` (1); `tests/security/test_profile_safety.py` (2) | 39 | **Q-84** |
| `Q1` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S00_REVIEW.md` (2); `docs/evidence/S01_TEST_PLAN.md` (1) | 3 | **Q-02** |
| `Q2` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S00_REVIEW.md` (1); `docs/evidence/S01_TEST_PLAN.md` (1) | 2 | **Q-50** |
| `Q3` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S00_REVIEW.md` (2); `docs/evidence/S01_TEST_PLAN.md` (1) | 3 | **Q-56** |
| `Q4` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-19** |
| `Q5` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S00_REVIEW.md` (2); `docs/evidence/S01_TEST_PLAN.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1) | 4 | **Q-57** |
| `Q6` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-58** |
| `Q7` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S00_REVIEW.md` (1); `docs/evidence/S01_TEST_PLAN.md` (1) | 2 | **Q-59** |
| `Q8` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-78** |
| `Q9` | `Q9-row1..7` row label (the Q-9 adjacent-pair rows); `S01_TEST_PLAN.md` §6.4 only | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-71** |
| `Q9` | QA register row `\| Q9 \|` (secret-scan scope); `S01_TEST_PLAN.md` only | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-79** |
| `Q10` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-80** |
| `Q11` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_SECURITY_REVIEW.md` (2); `docs/evidence/S01_TEST_PLAN.md` (1) | 3 | **Q-92** |
| `Q12` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_TEST_PLAN.md` (1) | 1 | **Q-89** |
| `Q13` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (6); `docs/evidence/S01_TEST_PLAN.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (1) | 9 | **Q-84** |
| `Q14` | QA register (`S01_TEST_PLAN.md` §11); every file except the `S00_REVIEW.md` REV-20 range | `docs/evidence/S01_SECURITY_REVIEW.md` (2); `docs/evidence/S01_TEST_PLAN.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (3); `tests/security/unit/test_token_clock.py` (1) | 7 | **Q-93** |
| `Q-1` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/evidence/S00_REVIEW.md` (2) | 3 | **Q-02** |
| `Q-2` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-50** |
| `Q-3` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-51** |
| `Q-4` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/contracts/STATE_MACHINES.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 3 | **Q-52** |
| `Q-5` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-53** |
| `Q-6` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 2 | **Q-54** |
| `Q-7` | contracts register (`docs/contracts/README.md` §6); every file except `tests/contract/test_contracts_s01.py` (for `Q-7`) and the `S00_REVIEW.md` REV-20 range | `docs/contracts/README.md` (1); `docs/evidence/S00_REVIEW.md` (2) | 3 | **Q-55** |
| `Q-7` | shorthand for S01 `ADR-Q7` (405 code) in the CT-017 assertion message; this file only | `tests/contract/test_contracts_s01.py` (1) | 1 | **Q-66** |
| `Q-8` | contracts/owner register (`docs/contracts/README.md` §6); every file | `apps/api/src/revenueos_api/app.py` (1); `apps/api/src/revenueos_api/fault_inject.py` (1); `apps/api/src/revenueos_api/spend_window.py` (1); `docs/architecture/A07_RLS_DESIGN.md` (2); `docs/architecture/API_DESIGN.md` (1); `docs/contracts/HTTP_ERRORS.md` (5); `docs/contracts/README.md` (5); `docs/contracts/STATE_MACHINES.md` (4); `docs/decisions/S01-ratified.md` (2); `docs/security/S01_SECURITY_TEST_LIST.md` (9); `packages/contracts/README.md` (1); `packages/contracts/src/revenueos_contracts/__init__.py` (2); `packages/contracts/src/revenueos_contracts/errors.py` (4); `packages/contracts/src/revenueos_contracts/lifecycle.py` (2); `packages/contracts/src/revenueos_contracts/spend_caps.py` (1); `packages/contracts/tests/test_events_errors_approvals_packs.py` (1); `packages/contracts/tests/test_idempotency_lifecycle.py` (1); `packages/contracts/tests/test_spend_caps.py` (1); `packages/contracts/tests/test_validation_and_money.py` (2); `packages/persistence/src/revenueos_persistence/migrations/versions/0002_goal_status_paused_budget.py` (1); `tests/acceptance/test_error_precedence.py` (1); `tests/contract/test_contracts_s01.py` (10); `tests/revenueos_e2e.py` (1); `tests/revenueos_forced.py` (1); `tests/security/test_forced_429.py` (1) | 61 | **Q-70** |
| `Q-9` | contracts/owner register (`docs/contracts/README.md` §6); every file | `apps/api/src/revenueos_api/app.py` (1); `apps/api/tests/test_app_unit.py` (4); `docs/architecture/API_DESIGN.md` (4); `docs/contracts/HTTP_ERRORS.md` (6); `docs/contracts/README.md` (8); `docs/decisions/S01-ratified.md` (7); `docs/evidence/S01_SECURITY_REVIEW.md` (10); `docs/evidence/S01_TEST_PLAN.md` (12); `docs/security/S01_SECURITY_TEST_LIST.md` (38); `packages/contracts/README.md` (1); `packages/contracts/src/revenueos_contracts/__init__.py` (1); `packages/contracts/src/revenueos_contracts/errors.py` (3); `packages/contracts/tests/test_events_errors_approvals_packs.py` (3); `tests/README.md` (8); `tests/acceptance/test_error_precedence.py` (2); `tests/acceptance/test_number_rule.py` (2); `tests/acceptance/test_validation.py` (3); `tests/ci/test_gate_exclusions.py` (1); `tests/conftest.py` (1); `tests/contract/test_contracts_s01.py` (5); `tests/gate_exclusions.toml` (4); `tests/revenueos_e2e.py` (2); `tests/revenueos_forced.py` (1); `tests/revenueos_gate.py` (1); `tests/security/test_authz.py` (1); `tests/security/test_forced_429.py` (1); `tests/security/test_input_limits.py` (1); `tests/security/test_tenant_status.py` (10) | 141 | **Q-71** |
| `Q-10` | This file's own Q-10: **keep as is**; only in `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` | `docs/architecture/C4.md` (1); `docs/architecture/adr-003-durable-workflow-temporal.md` (1); `docs/evidence/S00_REVIEW.md` (1) | 3 | **Q-10** (keep) |
| `Q-10` | contracts/owner register (`docs/contracts/README.md` §6); every file **except** `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` and the SR-20 row of `S01_SECURITY_REVIEW.md` (§5.4 S2) | `apps/api/src/revenueos_api/http_checks.py` (1); `docs/architecture/API_DESIGN.md` (1); `docs/contracts/HTTP_ERRORS.md` (3); `docs/contracts/README.md` (4); `docs/contracts/schemas/error.v1.json` (1); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (2); `docs/evidence/S01_TEST_PLAN.md` (2); `docs/security/S01_SECURITY_TEST_LIST.md` (9); `packages/contracts/src/revenueos_contracts/errors.py` (2); `packages/contracts/tests/test_events_errors_approvals_packs.py` (1); `tests/README.md` (1); `tests/acceptance/test_error_precedence.py` (3); `tests/ci/test_gate_exclusions.py` (1); `tests/gate_exclusions.toml` (3); `tests/security/test_input_limits.py` (3) | 38 | **Q-72** |
| `Q-11` | This file's own Q-11: **keep as is**; only in `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` | `docs/architecture/C4.md` (1); `docs/architecture/adr-004-postgresql-transactional-outbox.md` (2); `docs/architecture/adr-006-tenant-isolation-profile.md` (2); `docs/evidence/S00_REVIEW.md` (1) | 6 | **Q-11** (keep) |
| `Q-11` | contracts/owner register (`docs/contracts/README.md` §6); every file **except** `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` and the SR-20 row of `S01_SECURITY_REVIEW.md` (§5.4 S2) | `docs/contracts/HTTP_ERRORS.md` (1); `docs/contracts/README.md` (5); `docs/contracts/STATE_MACHINES.md` (1); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (4); `docs/security/S01_SECURITY_TEST_LIST.md` (4); `packages/contracts/README.md` (1); `packages/contracts/src/revenueos_contracts/__init__.py` (2); `packages/contracts/src/revenueos_contracts/spend_caps.py` (5); `packages/contracts/tests/test_spend_caps.py` (2); `packages/contracts/tests/test_validation_and_money.py` (1); `tests/contract/test_contracts_s01.py` (4) | 31 | **Q-85** |
| `Q-11a` | contracts/owner register (`docs/contracts/README.md` §6); every file | `docs/contracts/README.md` (4); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (2); `packages/contracts/src/revenueos_contracts/spend_caps.py` (1); `packages/contracts/tests/test_spend_caps.py` (1); `tests/contract/test_contracts_s01.py` (1) | 10 | **Q-95** |
| `Q-12` | This file's own Q-12: **keep as is**; only in `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` | `docs/evidence/S00_REVIEW.md` (4); `docs/product/PRODUCT_CHARTER.md` (1) | 5 | **Q-12** (keep) |
| `Q-12` | contracts/owner register (`docs/contracts/README.md` §6); every file **except** `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` and the SR-20 row of `S01_SECURITY_REVIEW.md` (§5.4 S2) | `docs/contracts/README.md` (7); `docs/contracts/STATE_MACHINES.md` (7); `docs/decisions/S01-ratified.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (4); `docs/security/S01_SECURITY_TEST_LIST.md` (5); `packages/contracts/README.md` (1); `packages/contracts/src/revenueos_contracts/__init__.py` (2); `packages/contracts/src/revenueos_contracts/lifecycle.py` (7); `packages/contracts/tests/test_idempotency_lifecycle.py` (3); `tests/contract/test_contracts_s01.py` (7) | 45 | **Q-86** |
| `Q-12a` | contracts/owner register (`docs/contracts/README.md` §6); every file | `docs/contracts/README.md` (1); `docs/contracts/STATE_MACHINES.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (2) | 4 | **Q-97** |
| `Q-13` | This file's own Q-13: **keep as is**; only in `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` | `docs/architecture/adr-007-ai-execution-model-port.md` (2); `docs/evidence/S00_REVIEW.md` (1) | 3 | **Q-13** (keep) |
| `Q-13` | contracts/owner register (`docs/contracts/README.md` §6); every file **except** `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` and the SR-20 row of `S01_SECURITY_REVIEW.md` (§5.4 S2) | `apps/api/src/revenueos_api/config.py` (1); `apps/api/src/revenueos_api/spend_window.py` (2); `docs/architecture/API_DESIGN.md` (1); `docs/contracts/HTTP_ERRORS.md` (2); `docs/contracts/README.md` (5); `docs/decisions/S01-ratified.md` (2); `docs/evidence/S01_SECURITY_REVIEW.md` (3); `docs/security/S01_SECURITY_TEST_LIST.md` (4); `packages/contracts/README.md` (1); `packages/contracts/pyproject.toml` (1); `packages/contracts/src/revenueos_contracts/__init__.py` (2); `packages/contracts/src/revenueos_contracts/spend_caps.py` (8); `packages/contracts/tests/test_spend_caps.py` (2); `tests/contract/test_contracts_s01.py` (6) | 40 | **Q-87** |
| `Q-14` | This file's own Q-14: **keep as is**; only in `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` | `docs/architecture/adr-005-policy-tool-gateway.md` (1) | 1 | **Q-14** (keep) |
| `Q-14` | contracts/owner register (`docs/contracts/README.md` §6); every file **except** `C4.md`, `adr-003`…`adr-007`, `S00_REVIEW.md`, `PRODUCT_CHARTER.md` and the SR-20 row of `S01_SECURITY_REVIEW.md` (§5.4 S2) | `docs/architecture/API_DESIGN.md` (2); `docs/contracts/HTTP_ERRORS.md` (3); `docs/contracts/README.md` (4); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (1); `packages/contracts/README.md` (1); `packages/contracts/src/revenueos_contracts/errors.py` (3); `packages/contracts/tests/test_events_errors_approvals_packs.py` (1) | 16 | **Q-96** |
| `QA-Q12` | QA label used by the owner/reviewer; every file | `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (1) | 2 | **Q-89** |
| `SRQ-1` | security list register (`S01_SECURITY_TEST_LIST.md` §8); every file | `docs/contracts/HTTP_ERRORS.md` (2); `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_SECURITY_REVIEW.md` (3); `docs/evidence/S01_TEST_PLAN.md` (5); `docs/security/S01_SECURITY_TEST_LIST.md` (6); `tests/README.md` (1); `tests/acceptance/test_error_precedence.py` (4); `tests/ci/test_gate_exclusions.py` (4); `tests/conftest.py` (14); `tests/gate_exclusions.toml` (8); `tests/revenueos_gate.py` (8); `tests/revenueos_testlib.py` (1) | 57 | **Q-98** |
| `SRQ-2` | security list register (`S01_SECURITY_TEST_LIST.md` §8); every file | `apps/api/src/revenueos_api/app.py` (2); `apps/api/src/revenueos_api/config.py` (1); `apps/api/src/revenueos_api/fault_inject.py` (3); `apps/api/tests/test_fourth_rulings.py` (3); `docs/architecture/API_DESIGN.md` (7); `docs/decisions/S01-ratified.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (4); `tests/security/test_internal_error.py` (4) | 25 | **Q-99** |
| `SRQ-3` | security list register (`S01_SECURITY_TEST_LIST.md` §8); every file | `docs/decisions/S01-ratified.md` (1); `docs/evidence/S01_TEST_PLAN.md` (2); `docs/security/S01_SECURITY_TEST_LIST.md` (5); `tests/README.md` (2) | 10 | **Q-100** |
| `SRQ-4` | security list register (`S01_SECURITY_TEST_LIST.md` §8); every file | `apps/api/src/revenueos_api/profile_safety.py` (2); `apps/api/tests/test_fourth_rulings.py` (1); `apps/api/tests/test_token_config_guard.py` (1); `docs/architecture/API_DESIGN.md` (3); `docs/decisions/S01-ratified.md` (1); `docs/security/S01_SECURITY_TEST_LIST.md` (3); `tests/security/test_profile_safety.py` (3) | 14 | **Q-101** |

### Special cases (rewrite by hand, not mechanically)

| # | Where (line at HEAD `3304707`) | Text | Treatment |
|---|---|---|---|
| S1 | `docs/evidence/S00_REVIEW.md` REV-20 row (line 60) | "Q-01..32 (architecture), Q-1..7 (contracts), ADR-Q1..9 (security), Q1..7/H1..6/G1 (QA), OD-01..14 (charter), OD-1..10/G-1..7 (UX), ADR-PLAT-01..04, OPEN-01..12" | Ranges that describe the old collision. Leave verbatim (S00 review evidence); optionally append "(permanent IDs: `ADR_QUESTIONS.md`)". Not counted in the table. |
| S2 | `docs/evidence/S01_SECURITY_REVIEW.md` SR-20 row (line 248) | "contracts register's Q-11a and Q-14 … `ADR_QUESTIONS.md` Q-11 (relay role) and Q-14 (`outbound_enabled` …) … owner's Q-11..13 … "ADR question Q-14" … "contracts Q-14" / "contracts Q-11a"" | Finding text that names both registers. Leave verbatim, or annotate by hand: contracts Q-11a = Q-95, contracts Q-14 = Q-96, `ADR_QUESTIONS.md` Q-11 / Q-14 = Q-11 / Q-14 (unchanged), owner Q-11..13 = Q-85 … Q-87. Not counted in the table. |
| S3 | `docs/evidence/S01_SECURITY_REVIEW.md` R18 row (line 298) | "Q-11/12/13" | Bare `12`, `13` carry no prefix, so a token rewrite misses them: write "Q-85/Q-86/Q-87". (`Q-11` here is counted under Q-85.) |
| S4 | `docs/decisions/S01-ratified.md` §8.4 PROBE-01 row (line 203) | 'was QA "Q13"; renumbered because Q-13 is spend windows' | Owner record. Per rule 3 add IDs in parentheses, e.g. 'was QA "Q13" (Q-84); … Q-13 (Q-87) is spend windows'. |
| S5 | `tests/contract/test_contracts_s01.py` (line 254) | "D-03 + Q-8 + Q-7" | `Q-7` is the 405 code (Q-66), not contracts `Q-7` (Q-55). `Q-8` → Q-70. |
| S6 | `docs/evidence/S01_TEST_PLAN.md` §6.4 (line 175) | "Q9-row1..7" | Row-label prefix for the Q-71 adjacent-pair rows; rewrite as "Q-71 rows 1..7" or keep the row label and add "(Q-71)". |
| S7 | `infra/local/.env` (git-ignored local secrets file) | `ADR-Q2` ×2, `ADR-Q6` ×1 (comments, S01 meaning: Q-61, Q-65) | Not part of the mechanical pass: local, untracked, being rotated by the owner. Its tracked template `infra/local/.env.example` is in the table. Content other than these labels was not read. |

**Snapshot.** Untracked files belonging to other agents at the time of the scan, included in the counts: `apps/api/src/revenueos_api/spend_window.py`, `apps/api/tests/test_fourth_rulings.py`, `infra/local/rotation_selftest.py`, `tests/ci/test_gate_exclusions.py`, `tests/gate_exclusions.toml`, `tests/revenueos_gate.py`, `tests/security/test_internal_error.py`. Files modified in the working tree were scanned as they stood. Re-run the inventory before the rewrite pass; the scope rules above decide any new occurrence.

---

## Label families that are not question IDs (out of scope)

Under rule 4 these are not questions. They are not renumbered and get no Q-ID.

| Family | What it is | Note |
|---|---|---|
| `SR-xx` | Security-review findings (`S01_SECURITY_REVIEW.md`) | A finding may be ruled on together with a question (SR-17 → Q-97); the finding label stays a finding label. |
| `D-xx` | Ratified decisions (`S01-ratified.md` §1, §2) | |
| `A-xx` | Security assumptions register (`S01-ratified.md` §5) | |
| `S01-SEC-xx`, `SEC-xxx`, `ACC-xxx`, `CT-xxx`, `FI-xxx`, `P01`…, `N1`…`N5`, `R-a`…`R-d`, rows `4a`/`4b`/`5a`/`5b` | Test and acceptance rows | |
| `REV-xx`, `RR-xx`, `S01-Rn`, QA `R1`…`R3` | S00 review findings and risk registers | |
| `ROS-xxx`, `WF-xx`, `TB-xx` | Work-order stories, workflows, trust boundaries | |
| `H-SEC-n`, QA `H1`…`H6` | Hooks the implementation must provide | |
| QA `G1` (`S01_TEST_PLAN.md` §11) | A coverage gap ("not covered here"), not a question | Distinct from UX `G-1` (Q-33). |
| `OPEN-01` … `OPEN-12` | Blueprint §22 open items | Owned by the master blueprint (`docs/specs/`), cited by its IDs; this file cannot renumber them. Questions they raise in this repository are recorded here under Q-IDs (e.g. Q-23 cites OPEN-03). |
| `OD-01` … `OD-14` (`PRODUCT_CHARTER.md` §11) and UX `OD-1` … `OD-10` (`UX_CONTRACT.md` §15.1) | "OWNER DECISION REQUIRED" decision handles, like `D-xx` | Not assigned in this pass (safest reading: decision handles, not question IDs; the charter's ODs were consolidated into D-13 … D-25 by `S00_REVIEW.md` §3). **Open for ORC / OWN:** UX `OD-1` … `OD-10` still collide with charter `OD-01` … `OD-10` (REV-20). If the owner wants these under SR-20, they take the next free IDs (Q-102 onward); nothing above is renumbered. |

---

## Owner-decision labels (OD-), permanent IDs

Appended 2026-12-12 at HEAD `d283e6e`, under owner ruling `docs/decisions/S01-ratified.md` §8.6 (row "`OD-` labels"): `OD-` labels get permanent IDs under the SR-20 rule, added through this mapping table only. This replaces the "Not assigned in this pass" note on the `OD-` row of "Label families that are not question IDs" above; that row and every row above are left as written.

**How the IDs were assigned.** Same method as "Later questions (S01), permanent IDs":

- **Order:** first appearance (`git log -S` / `-G`, oldest first). The charter's `OD-01` … `OD-14` first appear in `a2e8fb7` (`PRODUCT_CHARTER.md`); the UX contract's `OD-1` … `OD-10` first appear in `22b4557` (`UX_CONTRACT.md` §15.1). Within one commit, register row order (charter §11 order; UX §15.1 order).
- **Same question (rule 5):** an `OD-` label that asks the same question, with the same scope, as an existing ID becomes an alias of that ID and gets no new ID: charter `OD-06` → **Q-27**, charter `OD-14` → **Q-30**. An `OD-` label that asks only part of an existing question, or overlaps it, gets its own ID and a "Related" note (charter `OD-01`, `OD-02`, `OD-05`, `OD-10`, `OD-13`).
- **REV-20 collision (UX `OD-n` vs charter `OD-nn`):** the ten number pairs were compared by text (table below). **No pair names the same decision; each UX label gets its own ID, separate from the charter label with the same number.**
- **Status:** "Resolved §2 D-nn" cites `docs/decisions/S01-ratified.md` §2 (owner decisions D-13 … D-25, ratified 2026-12-12), with the S00 proposal in `docs/evidence/S00_GATE.md` §3 and the owner sign-off in `S00_GATE.md` §5. "Open" means no owner ruling is recorded; the restrictive default of the source document applies.
- **Owner** uses the decider codes above; "raised FE / decides OWN" where the two differ.

### Register

| ID | Alias(es) and file scope (full list in the mapping table) | First seen | Decision question | Status / ruling | Owner |
|---|---|---|---|---|---|
| Q-102 | charter `OD-01` — `PRODUCT_CHARTER.md` §2, §11; `S00_REVIEW.md` §3 (D-13); this file, Q-12 row | `a2e8fb7` | Is the first pilot vertical B2B technology services (OPEN-01), and does the pilot stay synthetic-data-only until G5? | Resolved §2 D-13 (`S00_GATE.md` §3 D-13, approved §5): B2B technology services, synthetic only until G5; no ingestion adapter for real sources until G5. Related: Q-12 (overlaps). | OWN |
| Q-103 | charter `OD-02` — `PRODUCT_CHARTER.md` §3, §11; `S00_REVIEW.md` §2 security checklist, §3 (D-17); this file, Q-29 row | `a2e8fb7` | Who are the policy-approving roles/people for R2 and R3, and is a second approver mandatory for R3 (OPEN-08)? | Resolved in rule §2 D-17 (`S00_GATE.md` §3 D-17, approved §5): `requester ≠ approver_1 ≠ approver_2` by human identity; R3 blocked while only one named approver exists. Naming the approvers is still an owner action (before any R3 work ahead of G5). Related: Q-29 (overlaps). | OWN |
| Q-104 | charter `OD-03` — `PRODUCT_CHARTER.md` §4.2, §11; `S00_REVIEW.md` §3 (D-16) | `a2e8fb7` | Is the excluded-actions list in charter §4.2 confirmed as written? | Resolved: `S00_GATE.md` §3 D-16 ("excluded actions as listed in charter"), approved §5; ratified §2 D-16. The ratified D-16 text addresses channels and does not restate or amend the list, so the charter §4.2 list stands as written. | OWN |
| Q-105 | charter `OD-04` — `PRODUCT_CHARTER.md` §5, §11; `S00_REVIEW.md` §3 (D-23) | `a2e8fb7` | What is the conversation-history retention period (OPEN-07)? | Resolved with a placeholder, §2 D-23: conversations 30 days (placeholder); purge job built and tested in S01 or S02; **legal sets the real value before G5** (open until then). | OWN; legal |
| Q-106 | charter `OD-05` — `PRODUCT_CHARTER.md` §5, §11; `S00_REVIEW.md` §3 (D-18); this file, Q-23 row | `a2e8fb7` | Which hosting/data region (OPEN-03)? | Deferred by ruling §2 D-18 (`S00_GATE.md` §3 D-18, approved with changes §5): decide before G5; until then design for an India region and build nothing region-specific. Related: Q-23 (`tenants.region` value; overlaps). | OWN |
| Q-107 | charter `OD-07` — `PRODUCT_CHARTER.md` §8, §11; `S00_REVIEW.md` §3 (D-19) | `a2e8fb7` | Is the pack's release status `experimental`, and is the positioning pooled SaaS rather than enterprise silo (OPEN-09)? | Resolved: `S00_GATE.md` §3 D-19 ("Experimental; pooled design only"), approved §5; ratified §2 D-19 (pooled; keep silo cheap: `tenant_id` everywhere, UUIDv7, no cross-tenant joins outside the inspector role). | OWN |
| Q-108 | charter `OD-08` — `PRODUCT_CHARTER.md` §9, §11; `S00_REVIEW.md` §3 (D-20) | `a2e8fb7` | Are the charter §9 security assumptions accepted for S00/S01? | Resolved with conditions §2 D-20: not rubber-stamped; ratified 2026-12-12 against the assumptions register (§5) with the binding conditions of §5.1. | OWN |
| Q-109 | charter `OD-09` — `PRODUCT_CHARTER.md` §9, §11; `S00_REVIEW.md` §3 (D-16) | `a2e8fb7` | Do contact channels remain disabled by default (OPEN-02)? | Resolved §2 D-16 (`S00_GATE.md` §3 D-16, approved §5): deny-by-default in the policy engine, not a config flag; no channel adapters in S01; enabling a channel is an audited owner action; India DPDP + TRAI/DLT review before any channel goes live. | OWN |
| Q-110 | charter `OD-10` — `PRODUCT_CHARTER.md` §11; `S00_REVIEW.md` §2 REV-12, §3 (D-14); this file, Q-12 row | `a2e8fb7` | Which goal types does S01 accept? | Resolved §2 D-14 (`S00_GATE.md` §3 D-14, approved §5): only `goal_type = research_accounts`, else 422 `unsupported_goal_type`; pack pinned to `b2b_technology_services@0.1.0`. Related: Q-12 (asks this and the pack question; overlaps). | OWN |
| Q-111 | charter `OD-11` — `PRODUCT_CHARTER.md` §11; `S00_REVIEW.md` §3 (Deferred) | `a2e8fb7` | Which model provider, and are its data-use terms acceptable (OPEN-05)? | **Open.** Deferred, not S01-blocking (`S00_REVIEW.md` §3 "Deferred"); not on the S00 gate list. Default: mock adapter; no real PII to models. Related: assumption A-10 (accepted risk, expires no later than G5, S01-ratified §5, §5.1(4)); Q-13. | OWN; SEC; legal |
| Q-112 | charter `OD-12` — `PRODUCT_CHARTER.md` §11; `S00_REVIEW.md` §3 (Deferred) | `a2e8fb7` | Temporal Cloud or self-hosted Temporal (OPEN-04)? | **Open.** Deferred, not S01-blocking (`S00_REVIEW.md` §3 "Deferred"); not on the S00 gate list. Default: local dev only; decide at S10. | OWN; SRE |
| Q-113 | charter `OD-13` — `PRODUCT_CHARTER.md` §11; `S00_REVIEW.md` §3 (D-24); this file, Q-01 row | `a2e8fb7` | Is ADR numbering in this repo, which differs from the blueprint §5 table, accepted? | Resolved §2 D-24 (`S00_GATE.md` §3 D-24, approved with changes §5): repo numbering plus a mapping table to blueprint §5; S01 writes blueprint 009 and 014; 008 and 013 time-boxed to S02. Related: Q-01 (also covers the missing blueprint ADRs; overlaps). | OWN |
| Q-114 | UX `OD-1` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §2 REV-20 (also as `UX-OD-1`), §3 (Deferred) | `22b4557` | Which minimum browser/OS versions are supported for WCH, WED, AND, IOS (OPEN-06)? | **Open (S06).** Deferred by `S00_REVIEW.md` §3 ("UX OD-1..10 … (S06)"); not on the S00 gate list; no ruling in S01-ratified. Default: current stable + previous major for Chrome/Edge; Android/iOS unspecified, so no support claim. | raised FE / decides OWN |
| Q-115 | UX `OD-2` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | Are screen readers beyond NVDA, TalkBack and VoiceOver iOS (JAWS, Narrator, macOS VoiceOver) in scope? | **Open (S06)**, as Q-114. Default: only the three listed. | raised FE / decides OWN |
| Q-116 | UX `OD-3` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | What support level do other browsers get (Firefox, macOS Safari, Samsung Internet)? | **Open (S06)**, as Q-114. Default: best-effort, non-blocking. | raised FE / decides OWN |
| Q-117 | UX `OD-4` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | Which UI and voice languages, and when does Tamil arrive? | **Open (S06)**, as Q-114. Default: English only. | raised FE / decides OWN |
| Q-118 | UX `OD-5` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | May voice transcripts be auto-sent at any risk level? | **Open (S06)**, as Q-114. Default: never auto-send. | raised FE / decides OWN |
| Q-119 | UX `OD-6` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | What are the push-to-talk maximum duration and the audio retention period? | **Open (S06)**, as Q-114. Default: 60 s proposal; retention per privacy officer (OPEN-07); voice off until decided. Related: Q-105 (conversation retention; different data class). | raised FE / decides OWN |
| Q-120 | UX `OD-7` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | May drafts persist beyond the tab session? | **Open (S06)**, as Q-114. Default: `sessionStorage` only. | raised FE / decides OWN |
| Q-121 | UX `OD-8` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | Is a "send pause when back online" opt-in offered? | **Open (S06)**, as Q-114. Default: not offered. | raised FE / decides OWN |
| Q-122 | UX `OD-9` — `UX_CONTRACT.md` §15.1; `S00_REVIEW.md` §3 (Deferred, as range) | `22b4557` | Is Web Push enabled at all in S06? | **Open (S06)**, as Q-114. Default: off; in-app inbox only. | raised FE / decides OWN |
| Q-123 | UX `OD-10` — `UX_CONTRACT.md` §15.1 only; `S00_REVIEW.md` §3 (Deferred, as range end) | `22b4557` | Does the Enterprise Supervisor audit-export request appear in this workspace before S09? | **Open (S06)**, as Q-114. Default: not in S06. Related: Q-28 (audit export only via the admin plane; overlaps). | raised FE / decides OWN |

### `OD-` labels that name an existing question (no new ID)

| Existing ID | Alias and where | First seen | Status (the S00 row above still reads "Open"; it is not edited) |
|---|---|---|---|
| Q-27 | charter `OD-06` — `PRODUCT_CHARTER.md` §6.1, §11; `S00_REVIEW.md` §3 (D-15); this file, Q-27 row | `a2e8fb7` | Resolved §2 D-15 with the amended definition in S01-ratified §3; signed off 2026-12-12 (S01-ratified status line; the §3 heading still reads "pending owner signature" and is frozen). Owner: OWN. |
| Q-30 | charter `OD-14` — `PRODUCT_CHARTER.md` §11; `MIGRATION_FROM_V1_1.md` §4; `S00_REVIEW.md` §3 (D-25); this file, Q-30 row | `a2e8fb7` | Resolved §2 D-25: v1.1 superseded by v2; no v1.1 files exist in the repository; `MIGRATION_FROM_V1_1.md` goes from BLOCKED to CLOSED (superseded). Owner: OWN. |

### REV-20: UX `OD-n` vs charter `OD-nn`, compared

| UX label (`UX_CONTRACT.md` §15.1) | Charter label (`PRODUCT_CHARTER.md` §11) | Same decision? |
|---|---|---|
| `OD-1` browser/OS minimum versions → Q-114 | `OD-01` pilot vertical → Q-102 | No |
| `OD-2` screen readers → Q-115 | `OD-02` R2/R3 approvers → Q-103 | No |
| `OD-3` other browsers → Q-116 | `OD-03` excluded actions → Q-104 | No |
| `OD-4` UI/voice languages → Q-117 | `OD-04` conversation retention → Q-105 | No |
| `OD-5` voice auto-send → Q-118 | `OD-05` hosting region → Q-106 | No |
| `OD-6` push-to-talk duration, audio retention → Q-119 | `OD-06` qualified meeting → Q-27 | No (Q-119 is related to charter `OD-04` / Q-105, but a different data class) |
| `OD-7` draft persistence → Q-120 | `OD-07` release status, SaaS vs silo → Q-107 | No |
| `OD-8` "send pause when back online" → Q-121 | `OD-08` security assumptions → Q-108 | No |
| `OD-9` Web Push → Q-122 | `OD-09` contact channels → Q-109 | No (operator notifications, not outbound contact) |
| `OD-10` supervisor audit export in workspace → Q-123 | `OD-10` S01 goal types → Q-110 | No |

### Alias mapping table: `OD-` literal → file scope → ID

**Frozen documents keep their original `OD-` labels.** `PRODUCT_CHARTER.md`, `UX_CONTRACT.md`, `MIGRATION_FROM_V1_1.md` (S00 deliverables), `S00_REVIEW.md`, `S00_GATE.md`, `S01-ratified.md`, `S01_GATE.md` and the rows above in this file are not edited; readers resolve an `OD-` label through this table (owner ruling §8.6). **No rewrite pass is to be run for `OD-` labels**; the "How to rewrite" steps of the alias table above do not apply to them. New text cites the Q-ID, optionally with the old label in parentheses (rule 3), e.g. `Q-110 (charter OD-10)`.

Scope rules (they also cover files created later):

1. A **two-digit** label (`OD-01` … `OD-14`) is the charter's, in every file, with one exception: `OD-10` in `UX_CONTRACT.md` is the UX label (rule 2).
2. A **one-digit** label (`OD-1` … `OD-9`, including the form `UX-OD-1`) is the UX contract's, in every file; the charter never uses one-digit labels. In `UX_CONTRACT.md`, `OD-10` is also the UX label.
3. A **range** takes its register from its first label: `OD-01..14`, `` `OD-01` … `OD-14` ``, `` `OD-01` … `OD-10` `` are charter ranges; `OD-1..10`, `` `OD-1` … `OD-10` `` are UX ranges (so the `OD-10` that ends a UX range is Q-123).
4. A bare `` `OD-` `` with no number names the label family, not a label; it maps to no ID.

Snapshot (file:line) = every occurrence at HEAD `d283e6e`, clean working tree; `docs/specs/`, `.venv`, `build/`, caches and this section excluded; lines 1–304 of this file included.

| Literal | File scope (meaning) | Snapshot occurrences (file:line) | ID |
|---|---|---|---|
| `OD-01` | every file (charter) | `PRODUCT_CHARTER.md`:39, :187; `S00_REVIEW.md`:60 (`` charter `OD-01` ``), :102; `ADR_QUESTIONS.md`:32 | **Q-102** |
| `OD-02` | every file (charter) | `PRODUCT_CHARTER.md`:52, :188; `S00_REVIEW.md`:70, :106; `ADR_QUESTIONS.md`:49 | **Q-103** |
| `OD-03` | every file (charter) | `PRODUCT_CHARTER.md`:83, :189; `S00_REVIEW.md`:105 | **Q-104** |
| `OD-04` | every file (charter) | `PRODUCT_CHARTER.md`:99, :190; `S00_REVIEW.md`:112 | **Q-105** |
| `OD-05` | every file (charter) | `PRODUCT_CHARTER.md`:100, :191; `S00_REVIEW.md`:107; `ADR_QUESTIONS.md`:43 | **Q-106** |
| `OD-06` | every file (charter) | `PRODUCT_CHARTER.md`:106, :192; `S00_REVIEW.md`:104; `ADR_QUESTIONS.md`:47 | **Q-27** (alias; no new ID) |
| `OD-07` | every file (charter) | `PRODUCT_CHARTER.md`:166, :193; `S00_REVIEW.md`:108 | **Q-107** |
| `OD-08` | every file (charter) | `PRODUCT_CHARTER.md`:176, :194; `S00_REVIEW.md`:109 | **Q-108** |
| `OD-09` | every file (charter) | `PRODUCT_CHARTER.md`:177, :195; `S00_REVIEW.md`:105 | **Q-109** |
| `OD-10` | every file **except** `UX_CONTRACT.md` and the end of a UX range (charter) | `PRODUCT_CHARTER.md`:196; `S00_REVIEW.md`:52 (×2), :103; `ADR_QUESTIONS.md`:32 | **Q-110** |
| `OD-10` | `UX_CONTRACT.md` only, plus the end of a UX range (rule 3) (UX) | `UX_CONTRACT.md`:469 | **Q-123** |
| `OD-11` | every file (charter) | `PRODUCT_CHARTER.md`:197; `S00_REVIEW.md`:116 (`OD-11/OPEN-05`) | **Q-111** |
| `OD-12` | every file (charter) | `PRODUCT_CHARTER.md`:198; `S00_REVIEW.md`:116 (`OD-12/OPEN-04`) | **Q-112** |
| `OD-13` | every file (charter) | `PRODUCT_CHARTER.md`:199; `S00_REVIEW.md`:113; `ADR_QUESTIONS.md`:21 | **Q-113** |
| `OD-14` | every file (charter) | `PRODUCT_CHARTER.md`:200; `MIGRATION_FROM_V1_1.md`:57; `S00_REVIEW.md`:114; `ADR_QUESTIONS.md`:50 | **Q-30** (alias; no new ID) |
| `OD-1` | every file (UX) | `UX_CONTRACT.md`:460; `S00_REVIEW.md`:60 (`` UX `OD-1` ``) | **Q-114** |
| `UX-OD-1` | every file (UX; the prefix REV-20 proposed, never adopted) | `S00_REVIEW.md`:60 | **Q-114** |
| `OD-2` | every file (UX) | `UX_CONTRACT.md`:461 | **Q-115** |
| `OD-3` | every file (UX) | `UX_CONTRACT.md`:462 | **Q-116** |
| `OD-4` | every file (UX) | `UX_CONTRACT.md`:463 | **Q-117** |
| `OD-5` | every file (UX) | `UX_CONTRACT.md`:464 | **Q-118** |
| `OD-6` | every file (UX) | `UX_CONTRACT.md`:465 | **Q-119** |
| `OD-7` | every file (UX) | `UX_CONTRACT.md`:466 | **Q-120** |
| `OD-8` | every file (UX) | `UX_CONTRACT.md`:467 | **Q-121** |
| `OD-9` | every file (UX) | `UX_CONTRACT.md`:468 | **Q-122** |
| `OD-01..14` | every file (charter range) | `S00_REVIEW.md`:60 (REV-20); `ADR_QUESTIONS.md`:277 (special case S1) | **Q-102 … Q-113, Q-27, Q-30** (charter `OD-06` → Q-27, `OD-14` → Q-30, the rest in order) |
| `` `OD-01` … `OD-14` `` | every file (charter range) | `ADR_QUESTIONS.md`:304 | as `OD-01..14` |
| `` `OD-01` … `OD-10` `` | every file (charter range) | `ADR_QUESTIONS.md`:304 (`` charter `OD-01` … `OD-10` ``) | **Q-102 … Q-110, Q-27** (charter `OD-06` → Q-27) |
| `OD-1..10` | every file (UX range) | `S00_REVIEW.md`:60 (REV-20, `OD-1..10/G-1..7`), :116 (`UX OD-1..10`); `ADR_QUESTIONS.md`:277 (special case S1) | **Q-114 … Q-123** |
| `` `OD-1` … `OD-10` `` | every file (UX range) | `ADR_QUESTIONS.md`:304 (×2) | **Q-114 … Q-123** |
| `` `OD-` `` (no number) | every file (family name) | `S01-ratified.md`:245; `S01_GATE.md`:75 | none (not a label) |

Not covered: `S00_REVIEW.md` §3 "Deferred" also lists two unnumbered owner decisions marked "SEC OD" (break-glass and admin MFA; Business Owner audit export). They carry no `OD-` literal and get no ID in this pass; if the owner wants them registered, they take the next free IDs.

**Next free ID.** As of 2026-12-12 (§8.6): next free ID is **Q-124**. (Rule 1 above still reads "next free: Q-102"; it is left as written and is superseded by this note.)

## Questions registered 2026-12-24 (D-24 ADRs and the ROS-009 demo), permanent IDs

Appended 2026-12-24 on top of HEAD `c9d6301`, under the SR-20 rule (this file is the only place that assigns IDs; IDs are never reused). The questions come from the two decision records written under D-24 (`adr-009`, blueprint ADR-009; `adr-010`, blueprint ADR-014) and from the ROS-009 demo. Each keeps the wording of its source; "default applied" is the restrictive default in force until the owner rules. Nothing above this section is changed.

| ID | Source | First seen | Decision question | Status | Owner |
|---|---|---|---|---|---|
| Q-124 | `docs/architecture/adr-009-sandbox-only-outbound.md`, "Open questions" | working tree on `c9d6301` | Before S10, does "sandbox" allow a provider-hosted test account reached over the network from `local` or CI, or only in-repository mocks? | Open. Default applied: mocks only; a provider sandbox account needs separate owner authorization. | SEC; OWN |
| Q-125 | `docs/architecture/adr-009-sandbox-only-outbound.md`, "Open questions" | working tree on `c9d6301` | Is the list in `adr-009` Decision item 5 the complete definition of the "consent, integration and business gates" for leaving sandbox, and which files in `docs/evidence/` record them? | Open. Default applied: H2, H5, H6 and H7 all required. | SEC; OWN |
| Q-126 | `docs/architecture/adr-009-sandbox-only-outbound.md`, "Open questions" | working tree on `c9d6301` | In which stage and contract version may `outbound_enabled: true` first be accepted? | Open. Default applied: not before S07, new contract version, DB constraint changed in the same reviewed migration. | SEC; OWN |
| Q-127 | `docs/architecture/adr-009-sandbox-only-outbound.md`, "Open questions" | working tree on `c9d6301` | Must the "zero non-loopback connections" test stay mandatory for every new process until a stage ADR names an allowlisted destination, and should a network-level egress block be added to `infra/local`? | Open. Default applied: yes to the first; the second is proposed, not decided. | SEC; OWN |
| Q-128 | `docs/architecture/adr-009-sandbox-only-outbound.md`, "Open questions" | working tree on `c9d6301` | Who widens the S01-SEC-59 no-outbound scan to `packages/*` and the runtime dependency set, and by which stage? | Open. Default applied: before the first new process in S02. | SEC; OWN |
| Q-129 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | Is `adr-010` Decision item 4 accepted as written (no prompt or model-output text in telemetry in any profile until a new ADR), given the blueprint wording "by default"? | Open. Default applied: yes. | SEC; OWN |
| Q-130 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | Which field names are authoritative where `PRIVACY_DATA_MAP.md` / `API_DESIGN.md` and the code differ? | Open. Default applied: the code's keys stay (tests assert them); the data map is corrected by an appended mapping, not by editing the frozen file. | SEC; OWN |
| Q-131 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | May `principal_sub` stay in access records once logs leave the local machine, and must the subject pattern exclude `@`? | Open. Default applied: allowed locally only; re-decide before the first non-local deployment. | SEC; OWN |
| Q-132 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | What replaces the unsalted hash prefix of the idempotency key in logs (finding SR-14): a keyed HMAC with a per-environment key, or dropping the field; and by which stage? | Open. Default applied: must close before any real data and before logs are exported. | SEC; OWN |
| Q-133 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | Should FastAPI's native telemetry be switched off explicitly in `create_app`, and `FASTAPI_OTEL_AUTO_CONFIGURE` / `OTEL_EXPORTER_*` be refused by the startup guard, until an export decision exists? | Open. Default proposed: yes (a code change, not made in this round). | SEC; OWN |
| Q-134 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | Which stage closes the logging gaps 1–5 of `adr-010` (static check on messages, third-party logger filter, value validation, direct allowlist test, ignored-header test)? | Open. Default proposed: S02, as a condition of its gate. | SEC; OWN |
| Q-135 | `docs/architecture/adr-010-pii-safe-observability.md`, "Open questions" | working tree on `c9d6301` | Log retention and reader roles for staging and later, and whether any hosted telemetry or error-reporting service is ever authorized. | Open. Default applied: none authorized; local stdout only. | SEC; OWN |
| Q-136 | `infra/local/demo-s01.sh` (ROS-009) | working tree on `c9d6301` | When a gate stack already exists, should `make demo` refuse to start (current behaviour, exit 2 until `make gate-down`) or discard it as `infra/local/gate-s01.sh` does? | Open. Default applied: refuse, so a stack kept with `KEEP=1` is never discarded silently. | OWN |
| Q-137 | `infra/local/demo-s01.sh` (ROS-009) | working tree on `c9d6301` | `make demo` step 6 restarts only the API process; a PostgreSQL restart and the forced-error case are shown by `make gate-fi`. Is that enough for the ROS-009 demo? | Open. Default applied: yes; the demo prints where each is shown. | OWN |

Not registered here: the owner decisions listed in the design proposals under `docs/roadmap/` (branch `claude/roadmap-s02-plus`). They are proposals, not ratified, and take the next free IDs only when the owner takes them up.

**Next free ID.** As of 2026-12-24: next free ID is **Q-138**. (This supersedes the note of 2026-12-12 above, which is left as written.)

## Question registered 2026-12-24 (root README), permanent ID

Appended 2026-12-24 on top of HEAD `b225beb`. Nothing above this section is changed.

| ID | Source | First seen | Decision question | Status | Owner |
|---|---|---|---|---|---|
| Q-138 | `S01_SECURITY_REVIEW.md` §14 (README note); `AGENTS.md` frozen-records rule | `b225beb` | Is the root `README.md` a frozen S00 deliverable, or a living document that may be corrected? | Resolved `S01-ratified.md` §8.9: living document; the records it links to stay frozen or append-only. | OWN |

**Next free ID.** As of 2026-12-24 (after Q-138): next free ID is **Q-139**. (This supersedes the note above, which is left as written.)


## Questions registered 2026-12-25 (S02 start decisions), permanent IDs

Appended 2026-12-25 on top of HEAD `4b242b7`. Nothing above this section is changed. Source of every row: `docs/roadmap/README.md` §5 on branch `claude/roadmap-s02-plus` at `ed6cbd1`. The owner took these questions up on 2026-12-25; the rulings are in `docs/decisions/S02-ratified.md`.

| ID | Decision question | Status | Owner |
|---|---|---|---|
| Q-139 | May new database connection strings be added to the ratified "exactly three"? | Resolved D-27 | OWN |
| Q-140 | Where does a goal paused in `accepted` or `awaiting_approval` resume to? (Related to Q-52, not the same question.) | Resolved for S02 by D-28: resume refused, cancel allowed. The two extra transitions stay unruled. | OWN |
| Q-141 | Is the outbox permanent, or a queue beside a permanent `domain_events` table? | Resolved D-30 | OWN |
| Q-142 | What is the event read cursor: the goal version or a new per-goal counter? | Resolved for S02 by D-31 (opaque string); the counter is open until before S03. | OWN |
| Q-143 | Is the audit row written with the transition or by a consumer? | Resolved D-32 | OWN |
| Q-144 | What does the first S02 consumer do, and does anything move goals automatically in S02? | Resolved D-33 | OWN |
| Q-145 | One new command error code or two, and is pausing a paused goal an error? | Resolved D-34 | OWN |
| Q-146 | May a supervisor resume a goal before step-up exists? | Resolved D-35: no | OWN |
| Q-147 | Are refused commands audited? | Resolved D-36: yes | OWN |
| Q-148 | Which document wins when the blueprint and a ratified ruling disagree? | Resolved D-38 | OWN |
| Q-149 | Which overdue decision records are written now, and by whom? | Resolved D-39 (timing); the author is not ruled | OWN |
| Q-150 | Which records are frozen, where do tickets live, and who assigns ticket IDs? | Resolved D-40 | OWN |
| Q-151 | How are the S02 security tests numbered? | Resolved D-41 | OWN |
| Q-152 | May contract-only work from other areas be scheduled inside S02? | Resolved D-42 | OWN |

Earlier questions answered by the same rulings (their rows above are left as written): Q-11 and Q-74 (relay part) by D-26; Q-51 by D-29; Q-67 by D-37; Q-74 (purge part) only in part, because the cross-tenant mechanism stays open. Q-16 was answered earlier by D-01 and D-23 (7 days). Q-52 stays open.

**Next free ID.** As of 2026-12-25: next free ID is **Q-153**. (This supersedes the note above, which is left as written.)

## Questions registered 2026-12-25 (S02 designs), permanent IDs

Appended 2026-12-25 on top of HEAD `d9d6674`. Nothing above this section is changed. Local labels in the source documents: contract = `docs/architecture/S02_COMMAND_CONTRACT.md` §11.2, DB design = `docs/architecture/S02_DB_RELAY_DESIGN.md` §7, review = `docs/evidence/S02_SECURITY_REVIEW.md`. Rulings D-43 to D-51 are in `docs/decisions/S02-ratified.md` §4.

| ID | Source | Decision question | Status | Owner |
|---|---|---|---|---|
| Q-153 | review §1.4 R3 | Does a ratified ruling win over the blueprint only where it states the override explicitly? (Follows D-38.) | Open. Default applied: a disagreement that no ruling states is brought to the owner. | OWN |
| Q-154 | contract 3; review O1 | May the command route check permission a second time, after the 422 parse? | Resolved D-43 | OWN |
| Q-155 | contract 4; review O2 | May the fingerprint include the goal id? | Resolved D-44 | OWN |
| Q-156 | contract 1; review O3 | Is it accepted that no resume can succeed through the product in S02? | Resolved D-45 | OWN |
| Q-157 | contract 2; review O4 | Is resume of a `planning` or `running` goal a success or refused? | Resolved D-46: refused for `running`; `planning` refused as the design default | OWN |
| Q-158 | review SR-76 | Is a token with `agent` and a human role refused on every route? | Resolved D-47: yes | OWN |
| Q-159 | DB design OQ-1 | Does D-26's "one policy" allow added restrictive policies? | Resolved D-48: yes | OWN |
| Q-160 | DB design OQ-6 | Who may release a quarantined event? | Resolved D-49: nobody in S02 | OWN |
| Q-161 | DB design OQ-7 | Are events of a suspended tenant delivered? | Resolved for S02 by D-50: yes; open again before S03. | OWN |
| Q-162 | DB design OQ-10 | Is it accepted that the S01 API cannot create goals on schema 0003? | Resolved D-51: yes, while everything is local | OWN |
| Q-163 | DB design OQ-4 | May the purge role get SELECT so that it can work in batches? | Open. Default applied: no; D-37 stands. | OWN |
| Q-164 | contract 5 | How does a goal paused while `blocked` continue? | Open, before the stage that writes `blocked`. Default applied: resume refused, cancel allowed. | OWN |
| Q-165 | contract 6; review SR-75 | Are refusals audited without limit when no rate limiter exists, and are a real limiter's 429s audited? | Open, before the first non-local deployment. Default applied: all are audited. | SEC; OWN |
| Q-166 | `adr-011`, open question 1 | Is cancel correctly treated as needing no confirmation on the server? | Open. Default applied: yes; the client asks. | OWN |
| Q-167 | `adr-011`, open question 2 | Does a supervisor's resume, once step-up exists, need a contract change or only a policy change? | Open, with the step-up design. Default applied: refused until then. | SEC; OWN |
| Q-168 | `adr-012`, open question 1 | Must the goal-type and entity enums leave the kernel before a second pack is accepted, or only before it is released? | Open. Default applied: before it is accepted. | OWN |
| Q-169 | `adr-012`, open question 2 | Which stage designs pack signing? | Open. Default applied: the first stage that loads a pack from a file. | SEC; OWN |
| Q-170 | DB design OQ-8 | Are the relay's starting settings accepted? | Orchestrator default: as written; unmeasured, revisit after the first baseline. | ORC |
| Q-171 | contract 9 | Event page size 50, maximum 100, and no `actor_id` in the event read? | Orchestrator default: as written. | ORC |

Security-reviewer answers need no ID: DB design OQ-2, OQ-3, OQ-5 (review §4.5) and OQ-11 (review §5.2, SR-84); contract questions 7 and 8 (review §3.2). DB design OQ-9 is an owner action, not a question.

**Next free ID.** As of 2026-12-25 (after the S02 designs): next free ID is **Q-172**. (This supersedes the note above, which is left as written.)

## Added during S02 code (2026-12-25)

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-172 | `docs/evidence/S02_SECURITY_REVIEW.md` §17; `API_DESIGN.md` §9 | Should `GET /health/ready` also return 503 when `alembic_version` is not the code's head revision, or when the app role lacks its expected grants (read-only checks)? | Open. Default if unanswered: S02 keeps the S01 behaviour (`SELECT 1`); revisit with the S03 deploy profiles. Requests already fail closed. | OWN |

**Next free ID.** As of 2026-12-25 (during S02 code): next free ID is **Q-173**. (This supersedes the note above, which is left as written.)

## Added before the S02 gate (2026-12-25)

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-173 | `tests/gate_exclusions.toml`; S01-ratified §8.5 (Q-98 (SRQ-1)) | The three edge-413 rows of S01-SEC-80 are excluded for S01 only, and the exclusion file becomes invalid once `docs/evidence/S02_GATE.md` exists. S02 still has no edge. Is the exclusion extended to S02, with the same compensating control (S01-SEC-79) and the same expiry (first non-local deployment or G5), or is a local edge built and tested now? | Open. No default: without a ruling the S02 gate cannot be recorded. Orchestrator's recommendation: extend it to S02. | OWN |

**Next free ID.** As of 2026-12-25 (before the S02 gate): next free ID is **Q-174**. (This supersedes the note above, which is left as written.)

**Status of Q-173, 2026-12-25:** decided by the owner: D-52 (`docs/decisions/S02-ratified.md` §6, commit `f2768e0`). The exclusion is extended to S02 and does not carry over to S03. The row above is left as written.

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-174 | `S02_DB_RELAY_DESIGN.md` §1.5; `S02_SECURITY_REVIEW.md` §27 point 4 | On a managed PostgreSQL 16 or later without a superuser, the role that creates the app, relay and purge roles becomes a member of each of them, and the migration refuses a role that has a member (SR-113). A different role setup, or a ruled exception? | Open. Default applied: refuse. To be answered before the first cloud stage; nothing changes while everything runs locally. | OWN |

**Next free ID.** As of 2026-12-25 (S02-T16): next free ID is **Q-175**. (This supersedes the notes above, which are left as written.)

## Questions registered 2026-12-25 (S03 design), permanent IDs

The design is a proposal. The owner has not answered its §16 points; none of these questions is decided.

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-175 | `S03_WORKFLOW_DESIGN.md` §8, §16 point 1 | May a monitor process have its own read-only database role and connection string that sees IDs, states and times of all tenants, no content, and may it start a missing workflow? | Open. Default if unanswered: migration 0004 is not written. | OWN |
| Q-176 | `S03_WORKFLOW_DESIGN.md` §5, §6, §16 point 4 | Does a goal become `failed` when its deadline passes, also while it is paused? | Open. The design proposes yes. | OWN |
| Q-177 | `S03_WORKFLOW_DESIGN.md` §5, §16 point 5 | Is it right that no goal becomes `completed` in S03, because no real work is done yet? | Open. The design proposes yes: the goal stays in `planning`. | OWN |
| Q-178 | `S03_WORKFLOW_DESIGN.md` §4.4, OD-1 | When does the activity worker get a database role of its own instead of the app role? | Open. Orchestrator default: together with SR-83, before the first non-local deployment. | ORC |
| Q-179 | `S03_WORKFLOW_DESIGN.md` §4.4, OD-4 | Does a transition made by the system need a row in `audit_log` besides its permanent ledger event? | Open. Orchestrator default: no; the ledger event with a system actor is the record. | ORC |

**Next free ID.** As of 2026-12-25 (S03 design): next free ID is **Q-180**. (This supersedes the notes above, which are left as written.)

**Status of the S03 owner questions, 2026-12-26:** decided by the owner in `docs/decisions/S03-ratified.md`: Q-175 (D-53), Q-161 (D-54), Q-140 for a pause in `accepted` (D-55; for a pause in `awaiting_approval` it stays open and refused), Q-176 (D-56), Q-177 (D-57), Q-173 for S03 (D-58), Q-160 for S03 (D-59), Q-142 (D-60). Q-178 and Q-179 stay orchestrator defaults, and Q-172 stays as orchestrator default OD-6. The rows above are left as written.

## Questions registered 2026-12-27 (S04 design), permanent IDs

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-180 | `S04_PLANNER_DESIGN.md` §14, §22 S04-P1 | May the process that talks to the model get its own database role and string, and may the monitor read a few more columns and start a workflow for a closed goal, only to settle an open call? | Decided: D-61. | OWN |
| Q-181 | `S04_PLANNER_DESIGN.md` §22 S04-P2; blueprint line 1223 | Does S04 contain code for a real model adapter? | Decided: D-62, no. | OWN |
| Q-182 | `S04_PLANNER_DESIGN.md` §22 S04-P3; ADR-011 open question; Q-86 | Who is the authorised approver who may resume a goal from `paused_budget`, and how many are needed? | Decided: D-63. | OWN |
| Q-183 | `S04_PLANNER_DESIGN.md` §22 S04-P4; Q-85 | Is the request's `max_model_spend_minor` a further upper limit beside the three caps? | Decided: D-64. | OWN |
| Q-184 | `S04_PLANNER_DESIGN.md` §22 S04-P5; D-56 | Does the deadline also end goals in `running` and `blocked`? | Decided: D-65. | OWN |
| Q-185 | `S04_PLANNER_DESIGN.md` §22 S04-P6; blueprint §11.2 item 5; Q-01 | Are ADR-005, 007, 010 and 011 accepted, and may the grant be a database row instead of a token? | Decided: D-66. | OWN |
| Q-186 | `S04_PLANNER_DESIGN.md` §22 S04-P8; SR-132 | Do all hosted jobs become required checks for `main`? | Decided: D-68, before the S04 merge. | OWN |

Q-173 for S04 is decided by D-67. All decisions: `docs/decisions/S04-ratified.md`, 2026-12-27.

**Next free ID.** As of 2026-12-27 (S04 design): next free ID is **Q-187**. (This supersedes the notes above, which are left as written.)

## Question registered 2026-12-30 (S04 build), permanent ID

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-187 | `S04_PLANNER_DESIGN.md` §5.4; `S04_SECURITY_REVIEW.md` §10.8 | A call that was lost and a call with impossible token counts both end as `unknown` with the full estimate charged, and the monitor counts them together. Should the settlement and the monitor tell the two apart? | Open. Orchestrator default for S04: no; both are charged in full and both raise the same finding. To be answered before the first real model provider. | ORC |

**Next free ID.** As of 2026-12-30 (S04 build): next free ID is **Q-188**. (This supersedes the notes above, which are left as written.)
