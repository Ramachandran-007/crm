# ADR-003: Durable workflow runtime — Temporal (not in S01)

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author); SRE/security for hosting (OPEN-04)
- **Blueprint cross-reference:** §5 ADR-004 (Temporal controls long-running execution, not LLM loops), §4, §8.1, §13.1, §13.5, §15.2, §16.2 S03

## Context

Goals run for days: timers, approvals, replies, retries, reconciliation. LLM-driven loops are not durable, not replayable, and cannot be relied on for exactly-once business transitions. Browser sessions must not hold execution state.

## Decision

1. **Temporal (Python SDK)** orchestrates long-running goal execution: workflows hold deterministic control flow; Activities perform I/O (DB, model calls, gateway calls).
2. Workflows are started from committed `goal.created` outbox events by the outbox relay; workflow ID is derived deterministically from `(tenant_id, goal_id)` so duplicate deliveries dedupe.
3. Model calls are Activities; the model never controls the loop. Approval waits use signals/timers, not model busy-waits.
4. Workflow code uses only replay-safe time/randomness APIs; no open DB sessions in workflow history.
5. Worker task queues separated by risk (`goal_control`, `research_readonly`, `agent_reasoning`, `outbound_high_trust`, `webhook_consumer`, `privacy_jobs`).
6. External effects from Activities go **only** through the policy/tool gateway (ADR-005).
7. **Not in S01.** S01 writes outbox rows only; no relay, no Temporal workers. Local Temporal dev service arrives at S03. Temporal Cloud vs self-hosted is deferred to S10 (OPEN-04).

## Consequences

- Activities must be idempotent; at-least-once execution is assumed.
- Workflow versioning discipline is required for long-running executions (runbook `WORKFLOW_VERSIONING.md`).
- Temporal persistence must be logically separate from the business database.
- Enterprise silo requires a separate namespace/deployment.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Celery/RQ + cron | No durable timers/signals/replay; ad-hoc state |
| AWS Step Functions | Cloud lock-in; local dev weaker |
| LLM agent loop as orchestrator | Not durable or auditable; violates ADR-004 intent |
| Temporal's OpenAI Agents integration | Listed in §23 as optional future PoC only |

## Security implications

Workflow payloads/history may contain C2/C3 data; store references, not raw PII; encryption/data converter to be decided before real data. Per-tenant context must be carried and re-verified in each Activity.

## Rollback plan

Domain state is in PostgreSQL; workflows can be re-derived from outbox/domain events if the runtime is replaced (requires evidence-backed migration).

## Open questions

- OPEN-04 hosting.
- Q-10 outbox relay ownership and placement (worker process vs separate relay).
