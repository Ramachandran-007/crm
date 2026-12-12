# ADR-006: Tenant isolation profile — pooled tables, tenant_id, RLS as defense in depth

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author), Security reviewer
- **Blueprint cross-reference:** §5 ADR-010 (tenant-scoped everywhere; RLS defense in depth; silo for enterprise), §3.3, §3.4 TB-03/TB-07, §9.1–9.2 RLS note, §11.2 items 2 and 14

## Context

SaaS pooled tenancy is required for the first releases; enterprise silos are optional later. A single missing `WHERE tenant_id = …` would leak data across tenants. Error responses can also leak existence of other tenants' resources.

## Decision

1. **Profile (S01–G6):** pooled database, shared schema, every tenant-owned row has `tenant_id UUID NOT NULL`; tenant-composite uniqueness and FKs (`UNIQUE (tenant_id, id)`, FKs on `(tenant_id, …)`).
2. **Source of tenant:** `tenant_id` comes **only** from the verified principal (S01: signed synthetic test token). Request body, query string, and headers such as `X-Tenant-Id` are never trusted; a body field named `tenant_id` is a 422 (unknown field) rather than silently ignored — restrictive default, domain agent to confirm (Q-04).
3. **Primary control:** application repositories always filter by the principal's tenant.
4. **Defense in depth:** PostgreSQL RLS `ENABLE` + `FORCE` on every tenant table, policy `tenant_id = current_setting('app.tenant_id', true)::uuid` for USING and WITH CHECK. Tenant context set with `SET LOCAL` (transaction-scoped) from trusted server state only. Missing context ⇒ no rows (deny).
5. **DB roles:** app role is not table owner, has no DDL, no `BYPASSRLS`, no superuser. Migration role separate.
6. **Cross-tenant access returns 404 `not_found`** with a body indistinguishable from a truly absent resource (same code, message shape, and no timing-dependent extra queries by design). 403 is reserved for an authenticated principal lacking a capability in its own tenant.
7. Isolation extends later to object storage prefixes, caches, search/embeddings, worker queues, telemetry, exports, backups.
8. **Enterprise silo** (separate account/DB/Temporal namespace/keys) is an optional future profile, not operational (OPEN-09).

## Consequences

- Pooled-connection hygiene: tenant context must not persist across transactions; tests for connection reuse are mandatory.
- Background jobs (outbox relay) need an explicit, audited cross-tenant role (Q-11).
- Negative tests required: tenant B GET of tenant A goal → 404; missing context → deny; `tenant_id` in body/header ignored or rejected; same idempotency key across tenants is independent.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Schema-per-tenant | Migration fan-out; weaker fit to pooled SaaS start |
| DB-per-tenant | Highest isolation; cost/ops; reserved for enterprise silo |
| App filtering without RLS | Single bug leaks data |
| RLS only (no app filter) | Misconfigured context or role makes RLS silently ineffective |
| Return 403 for foreign resources | Discloses existence (§10.2 recommends avoiding enumeration) |

## Security implications

Highest-severity class of defect. Any leaked record blocks release (§17.2).

## Rollback plan

Moving a tenant to a silo requires export/import tooling and an ADR; pooled schema remains compatible because every row carries `tenant_id`.

## Open questions

- Q-04 reject vs ignore `tenant_id` in body.
- Q-07 401 vs 403 for valid token with unknown tenant.
- Q-09 RLS on all tables.
- Q-11 relay role.
