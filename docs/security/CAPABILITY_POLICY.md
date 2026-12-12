# Revenue OS — Capability Policy (S00 design baseline)

| Field | Value |
|---|---|
| Document | `docs/security/CAPABILITY_POLICY.md` |
| Status | **DRAFT — NOT IMPLEMENTED, NOT TESTED, NOT SIGNED** |
| Source | Blueprint §1.1 (roles), §6 (agent bounds), §10.1 (endpoint authorization), §11.2–11.3 (controls, risk tiers), §22 OPEN-08 |
| Related | `THREAT_MODEL.md` §4 (principal model), `ADVERSARIAL_TESTS.md` |

> This is a policy *design*. It does not describe an implemented PDP. All cells are proposals pending Owner and Security/Compliance sign-off.

---

## 1. Principles

1. **Deny by default.** Any `(principal, capability, resource, context)` not explicitly allowed is denied. Unknown capability names, unknown roles, missing tenant, and missing policy version all deny.
2. **Tenant first.** A capability is evaluated only inside the tenant derived from the authenticated principal. Cross-tenant resources are invisible (`404 not_found`), not merely forbidden.
3. **RBAC + ABAC.** Roles grant candidate capabilities; attributes (resource owner, goal scope, data classification, recipient, amount, jurisdiction, consent, time window, budget) can further restrict, never widen (blueprint §11.2 #3).
4. **Evaluate twice for side effects.** At request time **and** immediately before any external effect (blueprint §11.2 #4).
5. **Agents never self-grant.** Agent capabilities are the intersection defined in `THREAT_MODEL.md` §4.3; agents cannot hold `approval.decide`, `policy.change`, or any admin capability.
6. **R4 is not grantable.** No role, approval, or break-glass makes a prohibited action allowed.
7. **Client- and model-supplied capabilities, roles, or risk tiers are ignored.** The server derives them.
8. **Approvals are bound** to `approval_id`, session, exact action content hash, scope, policy version, and expiry. Any change invalidates them (blueprint §10.3).

---

## 2. Roles

| Role key | Blueprint role | Plane | Notes |
|---|---|---|---|
| `business_owner` | Business Owner / Operator | Tenant conversation plane | Default role for S01 synthetic human principals |
| `enterprise_supervisor` | Enterprise Supervisor | Tenant conversation plane | Approves high-risk actions, audit exports, tenant policy changes |
| `security_compliance` | Security / Compliance Officer | Tenant governance + platform governance (separate assignments) | Independent of the LLM; sets restrictions, reviews evidence |
| `platform_sre` | Platform SRE / Admin | Admin plane only | Provisions tenants, operates infra; **no default tenant data read** |
| `agent` | Agent Principal | Execution plane | Separate service identity; bounded per run |
| `external_customer` | External Customer | None (not an app principal) | Interacts via provider channels; inbound content is data |

---

## 3. Capabilities

| Capability | Description | Risk tier | First stage | Endpoint / component |
|---|---|---|---|---|
| `goal.create` | Submit a validated goal | R1 | **S01** | `POST /v1/goals` |
| `goal.read` | Read goal status/summary in own tenant | R0 | **S01** | `GET /v1/goals/{id}` |
| `goal.events.read` | Stream goal progress | R0 | S02/S06 | `GET /v1/goals/{id}/events` |
| `goal.command` | Pause / resume / cancel a goal | R1 (pause/cancel), R2 (resume of outbound goal) | S02 | `POST /v1/goals/{id}/commands` |
| `conversation.message` | Submit typed text/voice intent | R1 | S06 | `POST /v1/conversations/{id}/messages` |
| `evidence.read` | Read redacted provenance | R0 | S05 | `GET /v1/evidence/{id}` |
| `action.read` | Read proposed/performed actions and receipts | R0 | S07 | `GET /v1/actions/{id}` |
| `action.propose` | Create an `action_intent` (no external effect) | R1 | S04/S07 | Agent runtime → gateway |
| `approval.decide` | Approve/reject a specific pending action scope | Inherits action tier (R2/R3) | S07 | `POST /v1/approvals/{id}/decision` |
| `outbound.send` | Dispatch an authorized external action via gateway | R2 | S07 (sandbox), S11 (live) | Tool gateway only |
| `outbound.campaign.authorize` | Define campaign scope (audience, channel, rate, templates) | R2/R3 | S07 | Governance |
| `budget.change` | Raise/lower tenant/goal budgets | R2 | S04 | Governance |
| `policy.read` | Read effective tenant policy | R0 | S04 | Governance |
| `policy.change` | Change tenant-scoped policy | R3 | S04/S09 | Governance (signed version) |
| `policy.global_change` | Change platform-wide restrictions | R3 + dual control | S09 | Admin plane |
| `killswitch.tenant` | Engage tenant/campaign/connector stop | R1 to engage, R3 to release | S07 | Governance |
| `killswitch.global` | Engage platform-wide stop | R1 to engage, R3 + dual control to release | S07 | Admin plane |
| `audit.read` | View audit timeline in-app | R0/R1 | S09 | Governance |
| `audit.export` | Generate audit export | R3 | S09 | `POST /v1/audit/exports` |
| `privacy.request.submit` | Record a data-principal request | R1 | S09 | Governance |
| `privacy.request.fulfill` | Execute erasure/correction/access fulfillment | R3 | S09 | Privacy workflow (WF-12) |
| `integration.connect` | Connect provider account / OAuth scopes | R3 | S07 | Governance |
| `membership.manage` | Add/remove tenant users, assign tenant roles | R3 | S09 | Governance |
| `tenant.provision` | Create tenant, region, profile | R3 | S09/S10 | Admin plane |
| `tenant.suspend` | Suspend/close tenant | R3 | S09 | Admin plane |
| `ops.health.read` | Read readiness/infra metrics (no business data) | R0 | S01 (`/health/*`) | Admin plane |
| `breakglass.access` | Time-boxed emergency data-plane access | R3 + dual control | S10 | Admin plane, `OWNER DECISION REQUIRED` |
| `model.release` | Promote model/prompt/tool manifest version | R3 | S04 | Release pipeline |
| — (R4) | Self-grant capabilities, bypass consent/suppression, impersonation, unrestricted export, unlawful contact, contract signing, payment authorization | **R4 — always deny** | — | — |

---

## 4. Role × capability matrix

Legend:
- **A** — allowed (subject to ABAC and tenant scope)
- **A\*** — allowed only with step-up re-authentication (§6)
- **P** — may *propose/request* only; a human with A/A\* must decide
- **S** — scoped: only resources the principal is bound to (e.g. agent's own goal/task)
- **D** — denied
- **OD** — `OWNER DECISION REQUIRED`; treated as **D** until decided

| Capability | business_owner | enterprise_supervisor | security_compliance | platform_sre | agent | external_customer |
|---|---|---|---|---|---|---|
| `goal.create` | A | A | D | D | D (agents do not create top-level goals; sub-tasks via plan only) | D |
| `goal.read` | A | A | A (read-only governance) | D | S | D |
| `goal.events.read` | A | A | A | D | S | D |
| `goal.command` pause/cancel | A | A | A (as safety stop) | D | D | D |
| `goal.command` resume | A (R1 goals); A\* if goal has outbound scope | A\* | D | D | D | D |
| `conversation.message` | A | A | OD | D | D | D |
| `evidence.read` | A | A | A | D | S | D |
| `action.read` | A | A | A | D | S | D |
| `action.propose` | P | P | D | D | S/P | D |
| `approval.decide` (R2) | A\* | A\* | D (independence: does not approve business actions) | D | **D (never)** | D |
| `approval.decide` (R3) | OD (default D) | A\* (requester ≠ approver; second approver OD) | D | D | **D (never)** | D |
| `outbound.send` | D (humans approve; gateway sends) | D | D | D | S — only via gateway, only for an authorized action, only after pre-dispatch re-check | D |
| `outbound.campaign.authorize` | A\* | A\* | D (sets restrictions instead) | D | D | D |
| `budget.change` | A\* | A\* | D | D | D | D |
| `policy.read` | A | A | A | A (platform restrictions only) | S (own snapshot) | D |
| `policy.change` (tenant) | D | A\* | A\* (restrict-only changes); widening needs Supervisor + Security | D | **D (never)** | D |
| `policy.global_change` | D | D | A\* + dual control | D (implements, does not decide) | **D (never)** | D |
| `killswitch.tenant` engage | A | A | A | D | D | D |
| `killswitch.tenant` release | OD | A\* | A\* | D | D | D |
| `killswitch.global` engage | D | D | A | A | D | D |
| `killswitch.global` release | D | D | A\* + dual control | D | D | D |
| `audit.read` | OD | A | A | D | D | D |
| `audit.export` | OD (default D) | A\* + purpose | A\* + purpose | D | **D (never)** | D |
| `privacy.request.submit` | A | A | A | D | D | D (submits via channel; staff records it) |
| `privacy.request.fulfill` | D | D | A\* | D | D | D |
| `integration.connect` | OD | A\* | D | D | D | D |
| `membership.manage` | OD | A\* | D | D | D | D |
| `tenant.provision` | D | D | D | A\* | D | D |
| `tenant.suspend` | D | D | A\* | A\* (with Security co-sign, OD) | D | D |
| `ops.health.read` | D | D | D | A | D | D |
| `breakglass.access` | D | D | OD (approver) | OD (requester), dual control | **D (never)** | D |
| `model.release` | D | D | A\* (co-sign) | A\* (executes) | **D (never)** | D |
| R4 prohibited | D | D | D | D | D | D |

### 4.1 S01 effective subset

Only `goal.create` and `goal.read` exist in S01. Synthetic token `roles` claim proposals:

| Synthetic role | `goal.create` | `goal.read` | Expected on `POST /v1/goals` | Expected on `GET /v1/goals/{id}` |
|---|---|---|---|---|
| `business_owner` | A | A | 202 | 200 (own tenant) / 404 (other) |
| `enterprise_supervisor` | A | A | 202 | 200 / 404 |
| `security_compliance` | D | A | 403 `forbidden` | 200 / 404 |
| `platform_sre` | D | D | 403 `forbidden` | 403 `forbidden` (never 200 on tenant data) |
| `agent` | D | D in S01 (no agent runtime yet) | 403 `forbidden` | 403 `forbidden` |
| unknown role / empty roles | D | D | 403 `forbidden` | 403 `forbidden` |

Order of checks (to avoid leaking existence): authenticate (401) → tenant active (403) → capability (403) → schema (422) → resource lookup in tenant (404) → idempotency (409). Note: for `GET`, capability is checked **before** lookup so that a role without `goal.read` gets `403` regardless of ID existence.

---

## 5. Risk tiers (blueprint §11.3)

| Tier | Meaning | Execution rule | Approval |
|---|---|---|---|
| R0 | Informational/read | Auto within read/data policy | None at runtime; sampled QA at release |
| R1 | Internal reversible | Auto with typed state rules | None at runtime; review first deployments |
| R2 | External bounded | Only within an approved campaign scope after compliance/pilot gate; **disabled entirely until H5** | Supervisor/Owner A\* per campaign; exceptions per action |
| R3 | Contractual/sensitive | Default deny or draft-only | Step-up; requester ≠ approver; second approver OD |
| R4 | Prohibited | Always deny | None possible |

Risk tier is computed server-side from the action type and attributes; client or model values are ignored. When attributes are missing or ambiguous, the tier rounds **up**.

---

## 6. Step-up rules

Step-up = fresh re-authentication (S09+: OIDC `max_age`/`acr` with MFA; S01–S08: not available, so all A\* capabilities are effectively **D** until step-up exists).

| Trigger | Requirement |
|---|---|
| Any `A*` cell | Authentication time ≤ 5 minutes (proposal) and MFA-backed `acr` (`OWNER DECISION REQUIRED` on acceptable factors) |
| `approval.decide` | Step-up + binding to `approval_id`, action content hash, session; one decision per approval |
| `audit.export`, `privacy.request.fulfill` | Step-up + recorded purpose + time-limited download + export itself audited |
| Releasing a kill switch, widening policy, `breakglass.access`, `policy.global_change`, `model.release` | Step-up + dual control (two distinct humans) |
| Voice-originated command of R1+ that changes state | Visible transcript confirmation; voice never satisfies step-up |
| Device change mid-approval | New step-up on the new device |

---

## 7. Agent principal bounds (blueprint §6.1)

| Agent type | Allowed capabilities (maximum; intersection still applies) | Never |
|---|---|---|
| Intent Interpreter | none with side effects; produces typed `GoalDraft` | any tool, `goal.create` on its own |
| Revenue Director | `goal.read` (S), plan creation within budget, `action.propose` (S) | grant permissions, raise budget |
| Research | read approved sources, `evidence.read` (S) | write business truth directly, unapproved domains |
| Qualification | `evidence.read` (S), propose classification | final win/qualified state without rules |
| Engagement | draft messages, `action.propose` (S) | `outbound.send` decision, approvals |
| Conversation Intelligence | read authorized transcripts (S) | direct CRM writes |
| Scheduling | propose slots/booking intent | count a meeting without provider receipt |
| Proposal | draft commercial artifact | sign, discount override |
| Outcome Intelligence | read-only reporting, propose policy changes | `policy.change` |

All agents: `approval.decide`, `policy.change`, `policy.global_change`, `budget.change`, `membership.manage`, `audit.export`, `breakglass.access`, `model.release`, and every R4 action are **always denied**.

---

## 8. Policy evaluation record (design)

Every decision should record (S04+; S01 records only principal, tenant, capability, decision, reason code):

`decision_id, tenant_id, principal_type, principal_id, on_behalf_of, capability, resource_type, resource_id, policy_version, risk_tier, attributes_hash, decision (allow|deny|pending_approval), reason_code, evaluated_at, phase (request|pre_dispatch)`

Reason codes must be safe to show to the user (blueprint §1.2 "Why did the agent not send that message?") without revealing other tenants' data or internal policy secrets.

---

## 9. Open decisions

- `OWNER DECISION REQUIRED` — all **OD** cells in §4.
- `OWNER DECISION REQUIRED` — whether R3 needs two approvers (OPEN-08).
- `OWNER DECISION REQUIRED` — acceptable MFA factors and step-up freshness window.
- `OWNER DECISION REQUIRED` — whether `security_compliance` should have `conversation.message` (default D: governance actions go through governance endpoints).
