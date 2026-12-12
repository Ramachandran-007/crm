# Revenue OS — Domain Glossary (S00)

Status: **DRAFT / Proposed.** Terms follow `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`; section references in brackets. Contract field names are owned by the domain agent (`packages/contracts`, `docs/contracts/`); where this glossary names a contract it is for reference only.

| Term | Definition |
|---|---|
| Action intent | A persisted proposal for an external effect (`action_intents`), created before any side effect; carries stable key, target, content hash, scope, risk tier [§6.3, §9.1]. |
| Action dispatch | One attempt to execute an authorized action intent via an adapter; unique `(tenant_id, action_id, attempt_no)` [§9.1]. |
| Adapter | Deterministic integration code exposing versioned typed capabilities for an external provider; unsupported operations return `NotSupported` [§12.1]. |
| Agent principal | Service identity under which an agent acts; holds narrow, short-lived capability grants; never impersonates a human [§1.1]. |
| Approval | Authenticated human decision bound to a specific approval ID, action hash, scope, policy version and expiry; invalidated by any scope change [§10.3]. |
| Business truth | A fact established by an authorized source or verified external receipt; model output is never business truth [§2.3]. |
| Canonical JSON | Serialization used for request hashing: UTF-8, keys sorted lexicographically at every level, no insignificant whitespace (S00 convention; ADR-008). |
| Capability | A named permission (e.g. `goal.create`, `organization.read`) granted to a human role or agent principal; evaluated by the PDP. |
| Domain event | Immutable committed business event with schema `revenueos.event.v1` [§9.3]. |
| `ErrorV1` | Structured error body `{code, message, request_id, details}` (S00 convention). |
| `EventEnvelopeV1` | Contract model for `revenueos.event.v1`; first event type `goal.created`. |
| Evidence item | Source-backed factual support with URI/source, trust, capture time, expiry and hash [§9.1]. |
| External effect | Any action observable outside Revenue OS' own database (email, calendar booking, API write to third party). Must pass the policy/tool gateway. |
| Goal | Canonical record of an accepted objective and its lifecycle state (`goals`) [§9.5]. |
| Goal request | Immutable record of the original request: idempotency key, request hash, principal, resulting goal (`goal_requests`) [§9.1]. |
| `GoalCreateV1` / `GoalAcceptedV1` / `GoalReadV1` | Contract models for goal POST body, 202 response, and GET response (S00 convention). |
| Idempotency key | Client-supplied `Idempotency-Key` header, 8–128 chars `[A-Za-z0-9_-]`, unique per `(tenant_id, idempotency_key)` (ADR-008). |
| Industry pack | Signed/versioned configuration plus code-reviewed plugins declaring entities, goal types, policies, tools, prohibited actions, connectors and evals for one vertical [§2.2]. First: `b2b_technology_services`. |
| Kill switch | Tenant, connector, campaign or global restriction that blocks new external effects immediately [§11.2, WF-10]. |
| Model abstraction port | Domain-side interface (blueprint name `ModelAgentAdapter`) behind which a model SDK adapter is plugged; mock by default (ADR-007). |
| Outbox event | Row in `outbox_events` written in the same transaction as the domain change; relayed after commit, at-least-once [§9.6]. |
| PDP | Policy Decision Point; deterministic, deny-by-default authorization independent of model and prompt [§3.2]. |
| Policy/tool gateway | The only path by which agents invoke tools and by which any external effect is dispatched; calls the PDP before and immediately before side effects (ADR-005). |
| Principal | Authenticated identity (human or agent) from which `tenant_id`, roles and capabilities are derived server-side. |
| Provider receipt | Provider-issued identifier/confirmation that an operation was accepted; distinct from delivery, read, interest or outcome [§9.4]. |
| Request hash | SHA-256 (hex) over the canonical JSON of the request body (ADR-008). |
| RLS | PostgreSQL row-level security; defense in depth, not the primary tenant control (ADR-006). |
| Risk tier R0–R4 | Informational / internal reversible / external bounded / contractual-sensitive / prohibited [§11.3]. |
| Suppression | Do-not-contact entry that blocks dispatch at re-check time; opt-out wins over planned outreach [§9.1, §8.3]. |
| Synthetic data | Fabricated, non-identifying data created for development/test; the only data permitted before G5. |
| Tenant | Legal/customer boundary; every business row carries `tenant_id` [§9.1]. |
| Trust boundary | Point where authentication/authorization/classification changes; TB-01…TB-10 [§3.4], mapped in `docs/architecture/C4.md`. |
| Unknown (action state) | Outcome of an ambiguous dispatch; never treated as success; requires reconciliation, no blind retry [§8.2]. |
| Verified qualified meeting | **Proposed** definition in `PRODUCT_CHARTER.md` §6.1; requires external calendar provider receipt. OWNER DECISION REQUIRED. |
| G0–G7 | Release stages [§16.1]. |
| H0–H8 | Human acceptance gates [§16.5]. |
| S00–S12 | Sprints [§16.2]. |
