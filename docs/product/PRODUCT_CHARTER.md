# Revenue OS — Product Charter (S00)

| Field | Value |
|---|---|
| Status | **DRAFT — Proposed, not approved.** Requires owner signature at H0 (`docs/evidence/S00_GATE.md`). |
| Stage | S00 (design only). Nothing in this document is implemented or tested. |
| Authority | `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (v2.0.0). On conflict the blueprint wins; conflicts are logged in `docs/architecture/ADR_QUESTIONS.md`. |
| Author | Architecture Agent (S00) |
| Related | ADRs `docs/architecture/adr-001…008`, `docs/architecture/C4.md`, `docs/product/GLOSSARY.md`, `docs/security/THREAT_MODEL.md` (security agent), `docs/product/UX_CONTRACT.md` (frontend agent) |

Items marked **`OWNER DECISION REQUIRED`** have a restrictive default applied until the owner decides. The consolidated list is in §11.

---

## 1. Product statement

Revenue OS is an agent-native, chat/voice-first business operating system (blueprint §0.1). A human states an objective in one conversation; authorized agents plan, execute and report within explicit grants. It is **not** a CRM with a chatbot attached (§0.3). Outcomes are reported only when backed by an authorized source or a verified external receipt (§2.3).

The first product scope is B2B sales and relationship operations using the industry pack `b2b_technology_services` (§2.2).

## 2. Pilot customer profile (synthetic)

All data below is **synthetic**. No real company, person, contact detail or customer account is used in S00–G4 (§11.5, §15.4).

| Attribute | Synthetic pilot value |
|---|---|
| Tenant name | `Synthetic Tech Services Pvt Ltd (SYNTH-T1)` — fictitious |
| Second test tenant | `SYNTH-T2` — exists only to prove isolation (tenant B must see nothing of tenant A) |
| Business | Small B2B technology-services provider (software integration / IT services) selling to mid-size manufacturers |
| Pack | `b2b_technology_services@0.1.0`, `release_status: experimental` |
| Jurisdiction | IN (pack declaration). Cross-border use disabled (OPEN-10). |
| Target segment (synthetic) | Mid-size electronics/manufacturing firms in a single Indian region (blueprint example: Tamil Nadu) |
| Human users | 1 Business Owner/Operator, 1 Enterprise Supervisor (may be the same person only for R0–R2; see §4) |
| Goal types in pack | `research_accounts`, `qualify_prospects`, `arrange_meetings` |
| Goal types accepted in S01 | Proposed: `research_accounts` only (restrictive default; see ADR_QUESTIONS Q-12) |
| Channels | None live. Email and calendar **sandbox adapters only**, not before S07/S08. Telephony/SMS deferred (OPEN-11). |
| Currency for budgets | INR, integer minor units |

`OWNER DECISION REQUIRED` (OD-01): confirm the first pilot vertical is B2B technology services (OPEN-01) and that the pilot remains synthetic-data-only until G5.

## 3. Roles (blueprint §1.1)

| Role | Interface | May | May not |
|---|---|---|---|
| Business Owner / Operator | Conversation PWA | Submit goals, read status/evidence, grant bounded authority within tenant policy, approve R1–R2 within policy, pause/stop | Approve R3 alone where second approver required; change global restrictions; self-grant capabilities |
| Enterprise Supervisor | Conversation PWA (+ step-up) | Approve high-risk (R3) actions, tenant policy changes, audit export | Approve own R3 request (no self-approval, OPEN-08) |
| Security / Compliance Officer | Restricted control console/API | Set global/tenant restrictions, review audit/security evidence, kill switches | Act through the LLM; be overridden by any agent |
| Platform SRE / Admin | Isolated admin plane | Provision tenants, monitor, incident response | Read tenant business data without audited break-glass; approve business actions |
| External Customer | Their own approved channels | Reply, opt out, accept/decline meetings | — (not assumed to use our app) |
| Agent Principal | Service identity | Act only via capability grants through the policy/tool gateway | Impersonate a human; mint capabilities; write SQL; send externally without gateway |

`OWNER DECISION REQUIRED` (OD-02): name the policy-approving roles/people for R2 and R3 and whether a second approver is mandatory for R3 (OPEN-08). Default: R3 denied entirely until named.

## 4. Agent actions: allowed vs prohibited

Risk tiers per blueprint §11.3. "Allowed" means allowed **by design at the named stage**, subject to PDP decision at call time and again before any side effect.

### 4.1 Allowed (with stage)

| Tier | Action | Earliest stage | Condition |
|---|---|---|---|
| — | Accept a typed goal (no side effect) | S01 / G1 | Authenticated principal with `goal.create`; `outbound_enabled=false` |
| R0 | Read status of own-tenant goals | S01 / G1 | Tenant-scoped |
| R0 | Research from synthetic/approved sources, summarize, attach evidence | S05 / G3 | Read-only approved sources; no unreviewed PII |
| R1 | Draft messages, classify, propose qualification | S04–S07 / G2–G4 | Proposals only; persisted via domain services, never model-to-SQL |
| R2 | Sandbox email send / calendar proposal | S07–S08 / G4 | Sandbox adapters only; approval card bound to exact recipients + content hash |
| R2 | Real outbound contact | G5 at earliest | Requires H5 outbound authorization record, consent/eligibility evidence, legal sign-off (OPEN-02) |

### 4.2 Prohibited (no approval route; R4 or out of scope)

- Model or agent writes to canonical SQL tables directly (§0.3, ADR-005).
- Any external effect not routed through the policy/tool gateway.
- Real email/SMS/calls/messages before G5; any telephony before OPEN-11 is resolved.
- Contacting suppressed/opted-out or eligibility-unknown recipients (default deny).
- Signing contracts, approving price exceptions/discounts, authorizing payments, charging cards (§0.3; pack `prohibited_actions`).
- Self-granting tools, capabilities, budgets or approvals; recursive uncontrolled sub-agent spawn.
- Bulk/unrestricted personal-data export; impersonating a human or the customer.
- Scraping or browser automation against sites that prohibit it.
- Treating voice input or a casual "yes" as authorization for R2+ actions.
- Changing prompts, policies, tools or models in production without evaluation and release approval.
- Sending real PII to a real model provider before OPEN-05 is resolved.

`OWNER DECISION REQUIRED` (OD-03): confirm the excluded-actions list above.

## 5. Data classification (proposed)

The detailed data inventory and privacy map are owned by the security agent (`docs/security/THREAT_MODEL.md`). This charter fixes only the levels used across documents.

| Level | Examples | Handling default |
|---|---|---|
| C0 Public | Published product docs | No restriction |
| C1 Internal | Synthetic fixtures, pack config, non-sensitive metrics | Repo allowed; no secrets |
| C2 Confidential (tenant business) | Goals, plans, accounts, opportunities, evidence, cost ledger | Tenant-scoped; RLS; not in telemetry payloads |
| C3 Restricted (personal / consent) | Contact details, consent/suppression evidence, conversation content, transcripts, recordings | C2 + minimization, retention limits, redacted logs, not sent to model providers until OPEN-05 |
| C4 Secret | Credentials, OAuth tokens, signing keys, DB passwords | Secrets manager only; never in repo, prompts, logs, or agent context |

S00–G4: only C0/C1 and **synthetic** C2/C3 exist. Real C3 data requires G5 approval.

`OWNER DECISION REQUIRED` (OD-04): conversation history retention period (OPEN-07). Default: minimize; define expiry before any real data.
`OWNER DECISION REQUIRED` (OD-05): hosting/data region (OPEN-03). Default: local only; defer cloud.

## 6. Success metrics (proposed, not measured)

### 6.1 Definition: verified qualified meeting (PROPOSED)

`OWNER DECISION REQUIRED` (OD-06). Proposed definition:

> A **verified qualified meeting** is a `meetings` record for a tenant where **all** hold:
> 1. **External calendar receipt:** the calendar provider adapter returned a provider event ID, and a subsequent provider read (or signed provider webhook) confirms the event exists with a start time in the future at confirmation time and is not cancelled. Model text, email content or a transcript claiming a meeting does not count (§2.3, WF-08).
> 2. **External attendee:** at least one attendee is a contact of the target organization (not the tenant's own domain) whose participation status is not `declined` per the provider.
> 3. **Qualified account:** the organization had a `qualified` classification (WF-04) with linked evidence **before** the meeting was booked, under the pack's rubric version recorded on the record.
> 4. **Eligible contact path:** every outbound action that led to the booking was authorized by policy (no bypassed suppression/consent).
> 5. **Deduplicated:** counted once per (tenant, organization, provider event ID); reschedules do not add a count.
> 6. In sandbox stages (G4), "provider" means the calendar sandbox adapter and the metric is labelled **simulated**.

Open sub-questions: does the meeting have to *occur* (attendance) to count, or only be confirmed? Default: confirmed-only counts as "verified qualified meeting booked"; attendance is a separate metric if the provider supplies it.

### 6.2 Product metrics (targets proposed in blueprint §13.3, §14.1)

| Metric | Proposed target | Evidence source |
|---|---|---|
| Verified qualified meetings per goal | Goal-specific; counted only per §6.1 | Provider receipts |
| Unauthorized external actions | 0 in defined test scenarios | Policy audit + adversarial suite |
| Cross-tenant leaked records | 0 | Negative authorization tests |
| Queued sends after committed suppression | 0 | Race tests |
| Research evidence coverage for decisive claims | ≥95% | Human-validated set |
| Qualification precision (pilot vertical) | ≥85%, recall measured | ≥200 labelled synthetic profiles |
| Cost per researched account / qualified account / verified meeting | Measured, no target yet | Usage ledger |
| Operator steps for non-risky goal | ≤2 conversational steps | UX tests |

### 6.3 S01 foundation metrics (G1)

Valid POST → 202; replay → no duplicate goal or event; changed body → 409, no mutation; forced failure → no half commit; tenant B sees none of tenant A (404); restart preserves data (kickoff §4 EXIT S01).

## 7. Non-goals (explicit)

- Conventional CRM UI: record editors, Kanban, dashboards for the normal operator (§0.3, §1.2).
- Unrestricted multi-LLM swarms or peer-to-peer tool access.
- Mass unsolicited email/calls/messaging; any real outbound before G5.
- Model writes to canonical tables.
- Autonomous contract signing, pricing exceptions, payments, regulated advice.
- Custom ML training; Kubernetes for the first pilot.
- Self-modifying prompts/tools/policies in production.
- Regulated industries (healthcare, finance, insurance, children's education, recruitment) — not enabled by config.
- Native mobile apps (deferred, ADR-001), realtime WebRTC voice, telephony.
- In S01 specifically: AI agents, paid model API, Temporal workers, voice, real providers, billing, cloud infra, enterprise status (§16.3, §19.3).
- Claims of enterprise readiness, certification, or "all industries ready" (§20.2).

## 8. Release stage positioning (G0–G7, blueprint §16.1)

| Stage | Meaning | Sprints | Human gate | Live data/actions |
|---|---|---|---|---|
| **G0** | Scope + threat model signed | S00 | H0 Product, H1 Architecture, H2 Security (initial) | No |
| G1 | Transactional foundation | S01–S02 | H3 Foundation | No |
| G2 | Durable orchestration | S03–S04 | — | No |
| G3 | Research intelligence | S05 | H4 Model quality | Read-only approved dataset |
| G4 | Supervised interaction (sandbox) | S06–S08 | — | Sandbox only |
| G5 | Secure customer pilot | S09–S11 | H5 Outbound, H6 Hardening, H7 Pilot | Restricted by contract |
| G6 | Standard SaaS production | S12 | H8 Production | Within signed scope |
| G7 | Enterprise + vertical expansion | post-S12 | Per tenant/pack | Per approval |

The sprint-to-stage mapping is an interpretation; the blueprint does not state it explicitly (ADR_QUESTIONS Q-15).

**Current position: pre-G0.** This charter is a G0 input. The product is a design baseline; it is not implemented, tested, piloted, or enterprise-ready.

`OWNER DECISION REQUIRED` (OD-07): confirm release status `experimental` for the pack and the SaaS-pooled vs enterprise-silo positioning (default: pooled SaaS design only; silo optional, not operational — OPEN-09).

## 9. Security assumptions (summary; detail in THREAT_MODEL.md)

- tenant_id derives only from the authenticated principal; never from body, query, or header.
- S01 authentication is a **signed synthetic test token**; it is not a substitute for OIDC/MFA before pilot.
- Outbound is disabled; `execution.outbound_enabled: true` is rejected with 422 in S01.
- No secrets, real PII, or customer data in repo, prompts, logs, or agent context.
- The PWA is an untrusted client.

`OWNER DECISION REQUIRED` (OD-08): accept these security assumptions for S00/S01.
`OWNER DECISION REQUIRED` (OD-09): confirm contact channels remain disabled by default (OPEN-02).

## 10. Sign-off

Sign-off is recorded in `docs/evidence/S00_GATE.md` (not owned by this agent). This document carries no approval.

## 11. Consolidated OWNER DECISION REQUIRED list

| ID | Decision | Default applied |
|---|---|---|
| OD-01 | First pilot vertical = B2B technology services; synthetic-only until G5 | Yes, synthetic B2B tech services |
| OD-02 | Named R2/R3 approvers; R3 second approver | R3 denied until named; no self-approval |
| OD-03 | Excluded-actions list (§4.2) | List as written |
| OD-04 | Conversation retention period | Minimize; no real data |
| OD-05 | Hosting/data region | Local only |
| OD-06 | Definition of verified qualified meeting (§6.1) | Proposed definition; confirmed-not-attended |
| OD-07 | Pack release status; SaaS vs silo positioning | `experimental`; pooled design only |
| OD-08 | Security assumptions (§9) | As written |
| OD-09 | Contact channels disabled by default | Disabled |
| OD-10 | Goal types accepted in S01 | `research_accounts` only |
| OD-11 | Model provider and data-use terms (OPEN-05) | Mock adapter; no real PII to models |
| OD-12 | Temporal Cloud vs self-hosted (OPEN-04) | Local dev only; decide at S10 |
| OD-13 | Accept ADR numbering in this repo differing from blueprint §5 table (see ADR_QUESTIONS Q-01) | Assigned numbering with cross-reference |
| OD-14 | Supply v1.1 source documents or declare them superseded (`MIGRATION_FROM_V1_1.md`) | v2 sole source; migration BLOCKED |
