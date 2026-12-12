# S00 Execution Plan — Charter, Contracts, Threat Model, Test Specifications

Source: master blueprint §16.2 (S00), §19.2; kickoff §1–§3.
Authorization in force: design, local code, synthetic fixtures, nonproduction tests only.

## Work breakdown and file ownership

| WS | Agent role | Owned paths (exclusive) | Depends on | Evidence required |
|---|---|---|---|---|
| A | Architecture | `docs/product/PRODUCT_CHARTER.md`, `docs/product/GLOSSARY.md`, `docs/architecture/adr-*.md`, `docs/architecture/C4.md`, `docs/architecture/MIGRATION_FROM_V1_1.md`, `docs/architecture/ADR_QUESTIONS.md` | Blueprint | Documents; owner review |
| D | Domain | `packages/contracts/**`, `docs/contracts/**` | Blueprint §9–§10 | `pytest` output of contract unit tests; exported JSON Schemas |
| S | Security | `docs/security/**` | Blueprint §3, §11 | Threat model, ≥30 adversarial cases; independent review |
| Q | QA | `tests/**`, `docs/evidence/S01_TEST_PLAN.md` | Shared conventions (below); D for contract tests | `pytest` collection/run output (acceptance tests skip until S01 exists) |
| F | Frontend | `docs/product/UX_CONTRACT.md`, `docs/product/wireframes/**` | Blueprint §1, §10 | UX contract + device matrix |
| P | Platform/SRE | `infra/local/**`, `docs/architecture/DEPLOYMENT_PROFILES.md` | Blueprint §13, §15.4 | `docker compose config` / health output or BLOCKED |
| R | Independent reviewer | review report only (`docs/evidence/S00_REVIEW.md`) | A, D, S, Q, F, P | Findings with severity |
| O | Orchestrator (lead) | `AGENTS.md`, `README.md`, `docs/evidence/S00_*` | All | Gate evidence assembled; **stop at human gate** |

All workstreams run in parallel because the owned paths don't overlap. The orchestrator resolves schema conflicts before anything is merged.

```mermaid
flowchart LR
  BP[Blueprint + Kickoff] --> A & D & S & Q & F & P
  D --> Q
  A & D & S & Q & F & P --> R[Independent review]
  R --> G[S00_GATE.md]
  G --> H{{Human owner sign-off H0/H1/H2}}
  H -- APPROVE --> S01[S01: ROS-001..ROS-010]
  H -- REJECT --> FIX[Rework]
```

## Shared conventions fixed by the orchestrator (binding for all workstreams)

| Topic | Decision (restrictive default) |
|---|---|
| Contract package | `revenueos_contracts`: `GoalCreateV1`, `GoalAcceptedV1`, `GoalReadV1`, `ErrorV1`, `ErrorCode`, `EventEnvelopeV1`, `canonical_request_hash`, `validate_idempotency_key` |
| Errors | 401 `unauthenticated`, 403 `forbidden`, 404 `not_found`, 409 `idempotency_conflict`, 422 `validation_failed`; body `{code,message,request_id,details}` |
| Cross-tenant access | 404, no existence or metadata disclosure |
| Tenant context | Only from the authenticated principal; any client-supplied `tenant_id` is rejected (extra fields forbidden) |
| Idempotency | `Idempotency-Key` header 8–128 `[A-Za-z0-9_-]`; unique (tenant_id, key) by DB constraint; SHA-256 over canonical JSON; same hash → 202 original response; different hash → 409, no mutation |
| Outbound | `execution.outbound_enabled=true` rejected with 422 in S01 |
| S01 tables | `tenants`, `goals`, `goal_requests`, `outbox_events`; event `goal.created`, envelope `revenueos.event.v1` |
| S01 auth | Signed synthetic test token; not a production identity |

## Human questions (S00 gate, kickoff §3)

Recorded in `S00_GATE.md` for the owner to answer: first B2B pilot vertical; synthetic-data-only status; definition of a verified qualified meeting; contact channels disabled by default; policy-approving roles; hosting/data region (may defer); excluded actions; release status; security assumptions.

## Stop condition

S01 does not start until `docs/evidence/S00_GATE.md` carries an owner **APPROVE** with identity, date, and version.
