# ADR-002: Backend — Python modular monolith with FastAPI and Pydantic v2

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author)
- **Blueprint cross-reference:** §5 ADR-002 (modular monolith, independently scalable API and worker processes), §4, §15.1–15.3

## Context

The system needs typed API contracts, strict validation, explicit transactions and an AI-friendly ecosystem, built by a small team. Microservices would add network failure modes and distributed transactions before any scaling evidence exists.

## Decision

1. **Language:** Python 3.12+ (exact runtime pinned in lockfile/container at ROS-001).
2. **Shape:** one repository, **modular monolith** with bounded-context packages (`packages/domain`, `contracts`, `persistence`, `policy`, `actions`, …) deployed as separately scalable **API** and **worker** processes.
3. **API:** FastAPI; request/response bodies are Pydantic v2 models from the contracts package `revenueos_contracts` (`packages/contracts`); OpenAPI generated from them.
4. **Persistence:** SQLAlchemy 2 + Alembic; all SQL in domain repositories; no dynamic arbitrary SQL.
5. **Dependency direction:** `apps/api`, `apps/workers` → application services → domain contracts. Domain core imports **none** of FastAPI, Temporal, OpenAI SDK, cloud SDKs, or UI libraries. Adapters implement inward-facing protocols.
6. **Errors:** every non-2xx response body is `ErrorV1{code, message, request_id, details}`. S01 codes: 401 `unauthenticated`, 403 `forbidden`, 404 `not_found`, 409 `idempotency_conflict`, 422 `validation_failed`. Messages contain no secrets, SQL, stack traces or cross-tenant existence hints.
7. **S01 endpoints:** `POST /v1/goals`, `GET /v1/goals/{id}`, `/health/live`, `/health/ready`.
8. **S01 auth:** signed synthetic test token verified server-side; `tenant_id` and principal derived only from it. Unknown tenant/principal → 401 (unverifiable token) or 403 (valid token, no membership/capability) — exact split to be fixed by the security agent; never a fallback tenant.
9. Tooling: uv, Ruff, mypy, pytest, pytest-asyncio, testcontainers (pins resolved at ROS-001, not asserted here).

## Consequences

- One deployable simplifies transactions (goal + outbox in one DB transaction).
- Module boundaries are enforced by review and import-lint rules, not network boundaries; an import-linter check is recommended at ROS-001.
- Splitting a service later requires an ADR with isolation/scaling evidence (reversal trigger).

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Microservices from day one | Distributed transactions and ops overhead without evidence |
| Node/TypeScript backend | Weaker fit to Python AI/Temporal ecosystem and owner skills |
| Django | Heavier ORM coupling; FastAPI+Pydantic aligns with typed contracts |

## Security implications

Strict Pydantic validation (`extra="forbid"` recommended for request models — domain agent decides), bounded string lengths, no client-supplied tenant/capability/risk fields honored.

## Rollback plan

Framework choice is internal; contracts (OpenAPI/JSON Schema) are the stable surface.

## Open questions

- Q-05 `ErrorV1` vs RFC 9457 Problem Details.
- Q-06 429/503 codes not in S01 convention.
- Q-07 401 vs 403 split for unknown tenant membership.
