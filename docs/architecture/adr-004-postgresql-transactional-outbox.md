# ADR-004: PostgreSQL as canonical store with transactional outbox

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author)
- **Blueprint cross-reference:** §5 ADR-003 (PostgreSQL canonical, models non-authoritative), §5 ADR-006 (transactional outbox/inbox; at-least-once; business idempotency), §8.1, §9.1–9.2, §9.6

## Context

A goal must exist exactly once and its `goal.created` event must be published if and only if the goal committed. Writing to the DB and then publishing to a queue/Temporal (dual write) loses or fabricates events on partial failure.

## Decision

1. **PostgreSQL** (supported major version, pinned at ROS-001) is the system of record. Model output is never authoritative.
2. **Transactional outbox:** in one DB transaction the API inserts `goal_requests`, `goals`, and `outbox_events` (`event_type='goal.created'`, envelope `revenueos.event.v1`). Either all commit or none.
3. No LLM call, network call, or external effect occurs inside the transaction (§8.1).
4. Publication happens after commit via an outbox relay (S02+), at-least-once; consumers dedupe by `event_id` and business keys. `published_at`/`attempts` track relay state.
5. **S01 tables:** `tenants`, `goals`, `goal_requests`, `outbox_events`. All tenant-owned tables carry `tenant_id NOT NULL` with tenant-composite FKs (e.g. `goal_requests(tenant_id, goal_id) → goals(tenant_id, id)`).
6. Concurrency: uniqueness enforced by DB constraints (see ADR-008); optimistic `row_version` for later state transitions.
7. Migrations via Alembic, reversible, applied from blank DB in CI.
8. Outbox payloads carry references (ids, goal_type), not C3 personal data.

## Consequences

- At-least-once delivery means every consumer must be idempotent.
- Outbox table needs retention/cleanup policy (S02).
- RLS (ADR-006) must also be applied to `outbox_events`, `goal_requests` (blueprint DDL shows only `goals`; restrictive default is all tenant tables — Q-09).
- Relay process requires a privileged-but-narrow DB role able to read unpublished rows across tenants; this is a defined RLS exception and must be documented by the security agent (Q-11).

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Publish-after-commit dual write | Lost/phantom events on crash |
| CDC (Debezium/logical replication) | More infrastructure; can be adopted later behind the same outbox table |
| Event sourcing as primary model | Complexity not justified for S01 |
| Distributed 2PC | Not supported across providers; rejected by §9.6 |

## Security implications

App DB role: non-owner, no DDL, no `BYPASSRLS`, no superuser. Forced-failure tests must show no half-commit.

## Rollback plan

Alembic downgrade for S01 migrations; expand-contract for later schema changes.

## Open questions

- Q-08 `occurred_at` (table) vs `occurred_at_utc` (envelope) naming.
- Q-09 RLS on all tenant tables vs `goals` only.
- Q-11 relay DB role and RLS exception.
