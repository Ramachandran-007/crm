# Sprint S00 — Gate Evidence

**Status: APPROVED WITH CHANGES (partial) — 2026-12-12.** Ratified decisions are recorded in `docs/decisions/S01-ratified.md`, which supersedes the defaults in §2–§3 below. **S01 remains blocked** until the owner ratifies the D-20 assumptions register (record §5). D-15 (record §3) is pending but does not block S01 code.

- Branch / commit: `claude/loving-feynman-dqvv4d` (S00 artifacts: commits `…` through the commit adding this file)
- Specs: `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (rev 2.0.0), `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`
- Plan: `docs/evidence/S00_EXECUTION_PLAN.md`
- Independent review: `docs/evidence/S00_REVIEW.md` — **PASS (conditional)** for "artifacts ready for human gate"; 0 Critical / 7 High / 8 Medium / 5 Low / 2 Info; High findings REV-01..06 block S01 *start*, REV-07 blocks S01 *exit*.
- Data: synthetic only. No customer data, no external effects, no cloud spend.

## 1. Artifacts

| Workstream | Artifacts | Machine evidence (commands actually executed) |
|---|---|---|
| Architecture | `docs/product/PRODUCT_CHARTER.md`, `GLOSSARY.md`, `docs/architecture/adr-001…008`, `C4.md`, `ADR_QUESTIONS.md`, `MIGRATION_FROM_V1_1.md` (**BLOCKED**: v1.1 files not supplied) | Mermaid render via mermaid-cli: 3 diagrams, no syntax errors |
| Domain | `packages/contracts/` (`revenueos_contracts`), `docs/contracts/` (9 JSON Schemas, state machine, 19 examples) | `pytest -q` → `337 passed`; `export_schemas.py --check` → `schemas up to date (9 files)` (reproduced by orchestrator and reviewer) |
| Security | `docs/security/THREAT_MODEL.md`, `CAPABILITY_POLICY.md`, `PRIVACY_DATA_MAP.md`, `ADVERSARIAL_TESTS.md` (55 cases, 32 for S01) | Specification only; no tests executed |
| QA | `docs/evidence/S01_TEST_PLAN.md`, `tests/` (acceptance, failure injection, contract) | `pytest tests -q` → `64 passed, 85 skipped` (85 skips = S01 implementation absent; gate mode `REVENUEOS_REQUIRE_IMPLEMENTATION=1` hard-fails instead of skipping) |
| Frontend | `docs/product/UX_CONTRACT.md`, `docs/product/wireframes/` | Specification only |
| Platform | `infra/local/` (compose, least-privilege DB roles), `docs/architecture/DEPLOYMENT_PROFILES.md` | Postgres 17.12 up/healthy, restart persistence, role-denial and RLS negative tests observed; Temporal dev persistence observed; MinIO pull **BLOCKED** (registry unreachable) |

## 2. Decisions required before S01 code (orchestrator proposes, owner ratifies)

| ID | Decision | Proposed default (restrictive) | Owner |
|---|---|---|---|
| D-01 | Idempotency scope | UNIQUE (tenant_id, key); store principal_id; different principal reusing a key → 409, nothing disclosed | ☐ accept ☐ change |
| D-02 | Event envelope field names + outbox column map | Reconcile contract to blueprint §9.3 names in a v1 amendment before ROS-004 | ☐ |
| D-03 | Additional error codes | Add `payload_too_large` 413, `unsupported_media_type` 415, `rate_limited` 429, `internal_error` 500, `dependency_unavailable` 503 to `ErrorV1` | ☐ |
| D-04 | Unknown/suspended tenant | 401 for unknown tenant in token; 403 for suspended tenant | ☐ |
| D-05 | RLS policy form | `NULLIF(current_setting('app.tenant_id', true), '')::uuid`, ENABLE + FORCE RLS on all tenant tables | ☐ |
| D-06 | Test inspection role | Local/CI-only read-only `BYPASSRLS` role on `revenueos_test` only, env `REVENUEOS_INSPECTOR_DATABASE_URL`; never in non-local profiles | ☐ |
| D-07 | Owner of S01 security tests | QA agent implements `tests/security/` in S01; security reviewer verifies | ☐ |
| D-08 | Canonical JSON | Reject duplicate keys and lone surrogates with 422 before hashing; no Unicode normalization | ☐ |
| D-09 | Concurrent identical requests | All return 202 with the same goal (no 409) | ☐ |
| D-10 | 202 `next` text | Must not claim planning started (S01 has no planner) | ☐ |
| D-11 | Synthetic token | Asymmetric (EdDSA), single-alg allowlist, ≤15 min lifetime, ≤60 s skew, key refused outside local profile | ☐ |
| D-12 | Fault-injection hook | Honoured only when `REVENUEOS_ENV=test`; process refuses to start if set otherwise; tested | ☐ |

## 3. Owner gate questions (kickoff §3)

| ID | Question | Proposed default |
|---|---|---|
| D-13 | First pilot vertical; synthetic-only status | B2B technology services; synthetic only until G5 |
| D-14 | S01 goal types / pack | `research_accounts` + `b2b_technology_services@0.1.0` only |
| D-15 | Definition of a verified qualified meeting | Charter proposal: provider event ID + later provider confirmation, ≥1 non-declined external attendee, account qualified with evidence before booking, all actions policy-authorized, counted once |
| D-16 | Contact channels; excluded actions | All channels disabled by default; excluded actions as listed in charter |
| D-17 | Approving roles; R3 second approver | Named approvers required; R3 denied until a distinct second approver is named |
| D-18 | Hosting / data region | Defer; local only for now |
| D-19 | Release status; SaaS vs silo | Experimental; pooled design only |
| D-20 | Security assumptions | As written in charter and threat model |
| D-21 | Request body size limit | 64 KiB |
| D-22 | Currency | INR only for the pilot |
| D-23 | Retention (conversations, idempotency keys) | Minimal; idempotency records 7 days — legal review pending |
| D-24 | ADR numbering | Repo numbering with blueprint cross-references; write missing blueprint ADRs 008/009/013/014 in S01 |
| D-25 | v1.1 source documents | Declare superseded by v2 |

Legal review items (DPDP IN-1..12, GDPR EU-1..11) are not gate decisions for S01 but block any real data (G3+).

## 4. Known gaps carried forward
- Medium/low review findings REV-08..22 (see review) are scheduled into S01 tickets; REV-08 (validation errors echo input via `errors()`) and REV-09 (lone surrogate crash) must be fixed in ROS-002/ROS-006.
- MinIO image unverified; not needed in S01.
- No independent human security reviewer has reviewed this yet; the reviewer above is an AI agent, which does not satisfy H2.

## 5. Sign-off

- Human teach-back summary:
- Independent reviewer decision: PASS (conditional) — AI reviewer; human security review pending (H2)
- Owner decision: ☒ APPROVE WITH CHANGES for D-01…D-14, D-16…D-19, D-21, D-22, D-24, D-25 and D-23 (audit retention value deferred to legal before G5). ☐ D-15 amended definition pending. ☐ D-20 register pending (blocks S01 start).
- Approval identity, date, version and linked evidence: repository owner via session chat, 2026-12-12; evidence `docs/decisions/S01-ratified.md`. ⚠ Chat approval is not an attributable signature. The owner should confirm by signing this line (name/date) in a commit they author.
- Objections:

## 6. Owner signature (appended 2026-12-25)

- Signed by: ramachandran-007, repository owner
- Decision: I confirm the S00 decision recorded in §5, APPROVE WITH CHANGES.
- D-15 and D-20, shown as pending in §5, were ratified later. See `docs/decisions/S01-ratified.md` on the S01 branch.
- Objections: none
- Teach-back, in my own words:
