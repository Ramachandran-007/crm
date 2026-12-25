# Revenue OS — Privacy Data Map (S00 design baseline)

| Field | Value |
|---|---|
| Document | `docs/security/PRIVACY_DATA_MAP.md` |
| Status | **DRAFT — NOT IMPLEMENTED, NOT LEGALLY REVIEWED, NOT SIGNED** |
| Source | Blueprint §9.1–9.3 (entities), §11.2 #9–#14, §11.5, §22 OPEN-03/05/07/10, WF-12 |
| Related | `THREAT_MODEL.md`, `CAPABILITY_POLICY.md` |

> **Not legal advice.** This document identifies data, proposes engineering defaults, and lists questions for qualified legal counsel. It does not state whether any processing is lawful under India's DPDP Act/Rules, the GDPR, or any other law. Every retention period below is an engineering *proposal* marked `OWNER DECISION REQUIRED` until counsel and the Owner approve.

---

## 1. Classification scheme

| Class | Definition | Handling baseline |
|---|---|---|
| **Public** | Intended for public release | No restriction |
| **Internal** | Operational metadata without business content or personal data | Access by authenticated staff/services; may go to logs |
| **Internal-Tenant** | Tenant-scoped metadata (IDs, hashes, timestamps) | Tenant-scoped access; may be logged as IDs |
| **Confidential-Tenant** | Tenant business content | Tenant-scoped; RLS; never in logs/telemetry; encrypted at rest |
| **Personal** | Data relating to an identified/identifiable individual | Confidential-Tenant + purpose limitation + retention + rights handling |
| **Restricted** | High-sensitivity personal data or content (recordings, transcripts, consent evidence, exports) | Personal + minimal access, short-lived signed links, step-up for export |
| **Secret** | Credentials, keys, tokens | Secrets manager only; never in DB plaintext, logs, prompts, repo |
| **Integrity-Critical** | Policies, approvals, audit, budgets | Append-only/versioned; tamper evidence |

Rule: when a field's class is uncertain, treat it as the higher class.

---

## 2. S01 data inventory (detailed)

S01 uses **synthetic data only**. The inventory still treats fields as if real, so controls carry forward.

### 2.1 `tenants`

| Field | Class | Purpose | Retention proposal | Location | Who can read |
|---|---|---|---|---|---|
| `id` | Internal-Tenant | Tenant boundary key | Life of tenant + contract-defined tail | PostgreSQL | Platform services; tenant principals (own only, implicitly) |
| `legal_name` | Confidential-Tenant (may be Personal for sole proprietors) | Contract identity | Life of tenant + legal hold period (OD) | PostgreSQL | `platform_sre` (admin plane), tenant `enterprise_supervisor`, `security_compliance` |
| `region` | Internal | Residency / deployment routing | Life of tenant | PostgreSQL | Platform services, admin plane |
| `status` | Internal | Lifecycle (active/suspended/closed) | Life of tenant | PostgreSQL | Platform services, admin plane |
| `created_at` | Internal | Audit | Life of tenant | PostgreSQL | Admin plane |

### 2.2 `goals`

| Field | Class | Purpose | Retention proposal | Location | Who can read |
|---|---|---|---|---|---|
| `id` | Internal-Tenant | Resource identity | With goal | PostgreSQL | Tenant principals with `goal.read` |
| `tenant_id` | Internal-Tenant | Isolation | With goal | PostgreSQL | Server only (not settable by client) |
| `requested_by` | Personal (pseudonymous principal ID) | Attribution/accountability | With goal | PostgreSQL | Tenant `goal.read` holders (display name resolution later), audit |
| `original_intent` | **Confidential-Tenant; may contain Personal** (free text typed by user could name people) | Preserve exact user intent for audit and replanning | Goal closed + 12 months (OD) | PostgreSQL only — **not** logs, not outbox payload, not telemetry | Tenant `goal.read` holders; agents in S04+ with minimum necessary context |
| `goal_spec` | Confidential-Tenant (target region/industry; no contact data permitted in S01 schema) | Structured, validated goal | Same as goal | PostgreSQL | Same as above |
| `status`, `policy_version`, `row_version` | Internal-Tenant | State machine, policy snapshot | Same as goal | PostgreSQL | Same as above |
| `created_at`, `updated_at` | Internal-Tenant | Audit | Same as goal | PostgreSQL | Same as above |

### 2.3 `goal_requests`

| Field | Class | Purpose | Retention proposal | Location | Who can read |
|---|---|---|---|---|---|
| `tenant_id` | Internal-Tenant | Isolation, uniqueness | See below | PostgreSQL | Server only |
| `principal_id` | Personal (pseudonymous) | Attribution; replay authorization (Q-02 (ADR-Q1)) | See below | PostgreSQL | Server only; audit |
| `idempotency_key` | Internal-Tenant (client-generated; could be abused to carry data) | Deduplication | Life of goal (default; OD for shorter, e.g. ≥ 24 h) | PostgreSQL; logs record only a hash prefix | Server only |
| `request_hash` | Internal-Tenant | Same-key conflict detection | Same as key | PostgreSQL | Server only |
| `goal_id` | Internal-Tenant | Link to goal | Same as key | PostgreSQL | Server only |
| `created_at` | Internal-Tenant | Audit | Same as key | PostgreSQL | Server only |

Proposal: if `goal_requests` stores the original response for replay, store only the server-generated response (IDs, status), not the request body.

### 2.4 `outbox_events`

| Field | Class | Purpose | Retention proposal | Location | Who can read |
|---|---|---|---|---|---|
| `id`, `tenant_id`, `aggregate_type`, `aggregate_id`, `event_type`, `event_version` | Internal-Tenant | Reliable delivery | Published + 30 days (OD) | PostgreSQL | Outbox relay (S02), server |
| `payload` | Internal-Tenant **by design** — IDs and enums only (e.g. `goal_id`, `goal_type`); **no `original_intent`, no names, no contact data** | Event contract | Same | PostgreSQL → (S02+) Temporal | Relay/consumers |
| `occurred_at`, `published_at`, `attempts` | Internal | Delivery tracking | Same | PostgreSQL | Relay |

### 2.5 Non-table S01 data

| Data | Class | Purpose | Retention proposal | Location | Who can read |
|---|---|---|---|---|---|
| Synthetic bearer token (`sub`, `tenant_id`, `roles`, `iss`, `aud`, `exp`, `iat`) | Secret (token), Personal (pseudonymous `sub`) | Authentication | Token TTL ≤ 15 min; never stored server-side | Client/test fixtures only | Holder only |
| Synthetic token signing key | Secret | Token issuance for tests | Regenerated per environment | Local secret file / CI secret, **not committed** (except clearly labeled throwaway fixture key — OD) | Test harness |
| Application logs | Internal | Debugging, security monitoring | Local: ephemeral; staging/prod: 30–90 days (OD) | Container stdout → (S10) log store | Developers (local), SRE (later) |
| Allowed log fields | Internal | — | — | — | `timestamp, level, request_id, trace_id, route_template, method, status, latency_ms, tenant_id, principal_id (pseudonymous), error_code, idempotency_key_sha256_prefix` |
| Forbidden log fields | — | — | — | — | `Authorization` header, raw token, signing keys, DB password, request/response bodies, `original_intent`, `goal_spec`, raw idempotency key, SQL with bound values, stack traces in responses |
| DB backups (local volumes) | Confidential-Tenant | Dev persistence | Developer machine only | Docker volume | Developer |

---

## 3. Later-stage data inventory (outline)

| Entity / store | Stage | Class | Purpose | Retention proposal (all OD) | Location | Who can read |
|---|---|---|---|---|---|---|
| `tenant_users` (IdP subject, email, roles) | S09 | Personal | Membership/authorization | Membership + 90 days | PostgreSQL | Tenant `membership.manage`, audit |
| `organizations` | S05 | Confidential-Tenant | Account records | Campaign + 24 months | PostgreSQL | Tenant users, agents (S) |
| `contacts` (name, title, work email, phone) | S05/S07 | **Personal** | Engagement | Until purpose ends / objection / erasure; max TBD | PostgreSQL | Tenant users with need; agents minimal |
| `contact_permissions` (basis, consent evidence, jurisdiction) | S07 | **Restricted** | Demonstrate eligibility to contact | As long as needed to prove basis + limitation period (legal) | PostgreSQL + object store | Supervisor, Security/Compliance |
| `suppression_entries` | S07 | Personal (minimized: hash of address where possible) | Honor opt-out | Retained to keep honoring opt-out (legal check) | PostgreSQL | Gateway (pre-dispatch), Compliance |
| `conversations` / `messages` | S06/S07 | Personal / Confidential-Tenant | Communication history | OPEN-07 — minimize and define expiry | PostgreSQL + object store | Participants, Supervisor |
| Voice audio | S06 | **Restricted** | Transcription | Delete after transcription unless retention approved (default: do not retain) | Object store (encrypted) | System only |
| Transcripts / call recordings | S06/S11 | **Restricted** | Intent / conversation intelligence | Recording **disabled** until legal review (blueprint §11.5) | Object store | Restricted |
| `evidence_items` (source URI, captured text, hash) | S05 | Confidential-Tenant; may contain Personal | Provenance | Expiry per source terms | PostgreSQL + object store | Tenant users, agents (S) |
| `agent_runs` (model, prompt version, cost, inputs refs) | S04 | Internal-Tenant; prompts may contain Personal | Traceability/eval | 90 days for raw prompts (if stored at all; default not stored), metadata longer | PostgreSQL | Security, AI engineer (redacted) |
| Model provider request/response | S04 | Depends on content | Inference | Provider terms (OPEN-05) | **External processor** | Provider |
| `action_intents` / `action_dispatches` / provider receipts | S07 | Personal (recipient) + Integrity-Critical | Side-effect accountability | Limitation period (legal) | PostgreSQL | Supervisor, Compliance |
| `approval_requests` / `approval_decisions` | S07 | Integrity-Critical, Personal (approver) | Accountability | Same as audit | PostgreSQL | Audit roles |
| `usage_ledger` | S04 | Internal-Tenant | Budget/billing | Financial record retention (legal/tax) | PostgreSQL | Owner, Supervisor |
| `webhook_inbox` | S08 | Personal (reply content) | Ingestion | 30 days raw, then reduce to references (OD) | PostgreSQL | System |
| `privacy_requests` | S09 | Restricted | Rights handling | Proof of fulfillment period (legal) | PostgreSQL | Security/Compliance |
| `audit_log` / audit exports | S09 | Integrity-Critical / Restricted | Governance | Per contract/regulation | PostgreSQL + object store | Auditor roles (step-up) |
| Embeddings / retrieval index | S05+ | Derived Personal possible | Retrieval | Must follow source erasure (no orphan embeddings, WF-12) | Index store | System (tenant-partitioned) |
| Telemetry (OTel traces/metrics) | S10 | Internal (must be redacted) | Operations | 30 days traces, 13 months metrics (OD) | Vendor/self-hosted | SRE |
| Backups / PITR | S10 | Mirrors source | Recovery | 7–35 days (OD) | Separate account | Restore operators |
| Provider OAuth tokens / sender credentials | S07 | Secret | Integration | Until revoked; rotated | Secrets manager | Gateway workload identity only |

---

## 4. Data flows that cross a jurisdiction or organization (future)

| Flow | From → To | Stage | Concern for legal review |
|---|---|---|---|
| Goal/intent text → model provider | Platform → LLM vendor | S04 | Processor terms, training use, retention, transfer location |
| Contact data → email provider | Platform → email vendor | S07 | Subprocessor, transfer, sender obligations |
| Replies/webhooks → platform | Vendor → platform | S08 | Data from data principals not collected directly |
| Telemetry → vendor | Platform → observability vendor | S10 | PII leakage, transfer |
| Backups → secondary region | Region A → Region B | S10 | Residency (OPEN-03), cross-border (OPEN-10) |

Default until decided: **no real personal data leaves local/synthetic environments** (OPEN-05, OPEN-10).

---

## 5. India DPDP considerations — FOR LEGAL REVIEW

Items below are questions to be answered by qualified counsel against the Digital Personal Data Protection Act, 2023 and the notified DPDP Rules, 2025 (including their phased commencement dates). No conclusion is stated here.

| # | Topic | Question for counsel | Engineering hook |
|---|---|---|---|
| IN-1 | Roles | For tenant campaigns, is the tenant the Data Fiduciary and Revenue OS a Data Processor? Are there flows where Revenue OS is a Fiduciary (e.g. tenant user accounts, telemetry)? | Contract templates, DPA, purpose registry |
| IN-2 | Lawful ground | What ground (consent or a specified legitimate use) applies to B2B prospect contact data obtained from public or third-party sources? | `contact_permissions.basis` enum must be defined by counsel |
| IN-3 | Notice | What notice content/timing is required, and in which languages, when data is not collected directly from the Data Principal? | Notice templates; language support (English/Tamil) |
| IN-4 | Consent managers / withdrawal | How must withdrawal be honored, and is integration with consent managers required? | Suppression + pre-dispatch re-check |
| IN-5 | Data Principal rights | Access, correction, erasure, grievance redressal, nomination — timelines and verification methods | WF-12 privacy workflow, `privacy_requests` |
| IN-6 | Children's data | Is any processing of children's data possible (e.g. sole-proprietor contacts)? What verification is required? | Default: exclude; schema flag |
| IN-7 | Significant Data Fiduciary | Could a tenant or the platform be notified as an SDF, triggering DPIA/audit/DPO obligations? | DPIA template |
| IN-8 | Breach notification | Notification obligations to the Data Protection Board and affected principals; timelines; content | Incident runbook (blueprint §21) |
| IN-9 | Cross-border transfer | Are any destination countries restricted? Do sector rules impose localization? | Region pinning, OPEN-03/OPEN-10 |
| IN-10 | Retention / erasure | When must data be erased after purpose ends; how do backups and logs factor in? | Retention table §2–3, backup policy |
| IN-11 | Commercial communications | TRAI commercial communication / consent / registration requirements for calls and SMS (blueprint §11.5) | Telephony/SMS deferred (OPEN-11) |
| IN-12 | Security safeguards | What "reasonable security safeguards" evidence will customers/regulator expect? | This threat model, test evidence, audit logs |

---

## 6. GDPR considerations — FOR LEGAL REVIEW

Applicable only if EU/EEA data subjects or establishments are in scope (OPEN-10 default: cross-border use disabled).

| # | Topic | Question for counsel | Engineering hook |
|---|---|---|---|
| EU-1 | Controller/processor (Art. 4, 28) | Allocation of roles; Art. 28 DPA content; sub-processor list | Subprocessor inventory (blueprint §11.2 #13) |
| EU-2 | Lawful basis (Art. 6) | Basis for B2B prospecting (e.g. legitimate interests with balancing test vs consent) | `contact_permissions.basis` |
| EU-3 | Transparency (Art. 13/14) | Art. 14 notice when data not obtained from the subject; timing | Notice workflow |
| EU-4 | Right to object to direct marketing (Art. 21) | Absolute objection handling | Suppression wins all races (SEC-032) |
| EU-5 | Data subject rights (Art. 15–20) | Access/rectification/erasure/portability procedures and timelines | WF-12 |
| EU-6 | ePrivacy | National rules on unsolicited electronic marketing to business addresses | Channel gating, ADR-009 |
| EU-7 | DPIA (Art. 35) | Is a DPIA required for AI-driven profiling/qualification of individuals? | DPIA template |
| EU-8 | Automated decision-making (Art. 22) | Does qualification/scoring produce effects requiring safeguards? | Human review, explanation |
| EU-9 | Transfers (Chapter V) | Transfer mechanisms for model/email/telemetry vendors outside EEA | Region pinning |
| EU-10 | Records (Art. 30), breach (Art. 33/34) | RoPA content; 72-hour notification process | Incident runbook |
| EU-11 | AI-specific regulation | Whether EU AI Act obligations apply to any component | Model registry, transparency |

Other regimes flagged by blueprint §11.5 (CAN-SPAM, TCPA, sector rules) require separate jurisdiction packs.

---

## 7. Engineering privacy defaults (proposed)

1. Synthetic data only until H2/H5 gates and legal sign-off.
2. Data minimization: S01 goal schema contains no contact fields; `original_intent` is never logged or put on the event bus.
3. Purpose limitation: each later table carries a `purpose` and `basis` reference where Personal data is stored.
4. Erasure must propagate to DB, object store, embeddings, caches, provider systems where supported, and backups per approved schedule (WF-12).
5. Audit records of erasure contain no more personal data than necessary.
6. No real personal data to model providers until OPEN-05 is resolved.
7. Voice audio not retained by default; recordings disabled.
8. Push notifications contain no PII (blueprint §10.5).

---

## 8. Owner / legal decisions required

- `OWNER DECISION REQUIRED` — every retention period in §2–3.
- `OWNER DECISION REQUIRED` — whether a throwaway synthetic signing key may be committed as a test fixture.
- `OWNER DECISION REQUIRED` + **legal review** — IN-1..IN-12, EU-1..EU-11.
- `OWNER DECISION REQUIRED` — hosting region(s) (OPEN-03) and whether any cross-border flow is allowed (OPEN-10).
- `OWNER DECISION REQUIRED` — conversation history retention (OPEN-07).
