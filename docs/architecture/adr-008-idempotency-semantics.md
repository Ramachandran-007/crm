# ADR-008: Idempotency semantics for state-changing POST requests

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author); orchestrator resolves schema conflicts
- **Blueprint cross-reference:** §5 ADR-006 (business idempotency), §8.1, §9.2 `goal_requests`, §10.1, §10.2 idempotency semantics, §19.4, §19.5
- **Shared S00 convention:** this ADR restates the convention; it does not change it. Conflicts with the blueprint are listed in `ADR_QUESTIONS.md` Q-02, Q-03.

## Context

Clients (PWA on flaky mobile networks) retry. Without server idempotency, retries duplicate goals and, later, external effects. A `SELECT` then `INSERT` check races under concurrency.

## Decision

1. **Header:** `Idempotency-Key` is **required** on every state-changing POST (S01: `POST /v1/goals`). Format: 8–128 characters, `^[A-Za-z0-9_-]{8,128}$`. Missing or malformed ⇒ 422 `validation_failed`, no DB write.
2. **Scope:** unique per `(tenant_id, idempotency_key)`; `tenant_id` from the authenticated principal only. Keys in different tenants are independent.
3. **Request hash:** SHA-256 (lowercase hex) of the **canonical JSON** of the request body: UTF-8, object keys sorted at every level, no insignificant whitespace (separators `,` and `:`), arrays order-preserved. Proposed: hash the client-supplied JSON after parsing, **before** default-filling, so semantically different submissions are not silently equated (Q-03; domain agent to confirm number/Unicode normalization rules).
4. **Outcomes:**
   | Case | Response | DB effect |
   |---|---|---|
   | New key | 202 `GoalAcceptedV1` | Insert `goal_requests` + `goals` + `outbox_events` in one transaction |
   | Same key, same hash | 202 with the **original** response body (same `goal_id`, `event_id`) | None |
   | Same key, different hash | 409 `idempotency_conflict` | None |
   | Concurrent identical requests | Exactly one goal and one event; others receive the original 202 | One row set |
   | Concurrent different bodies, same key | One 202; the other 409 | One row set |
5. **Enforcement by DB constraint**, not SELECT-then-INSERT: `UNIQUE (tenant_id, idempotency_key)` on `goal_requests`. The API attempts the insert inside the transaction; on unique violation it rolls back, then reads the existing row (tenant-scoped) and compares `request_hash`.
6. **Stored response:** `goal_requests` stores what is needed to reproduce the original 202 body deterministically (at least `goal_id`, `event_id`, `request_hash`, `principal_id`). The replay returns the original body, not current goal state.
7. Requests rejected before the transaction (401, 403, 422) **do not consume** the key and write nothing.
8. **Different principal, same tenant, same key (proposed restrictive extension, pending orchestrator):** respond 409 `idempotency_conflict` with no disclosure of the original goal, even if hashes match. Rationale: avoids returning another user's `goal_id`. See Q-02.
9. Key retention/expiry: none in S01 (keys never expire); policy defined at S02 (Q-16).
10. Later external effects use a separate, server-generated stable `action_id`/operation key (§9.6); client idempotency keys are never forwarded to providers.

## Consequences

- Tests required: replay, changed body, concurrent duplicate (parallel clients), cross-tenant same key, missing/short/long/invalid-charset key, rollback when outbox insert fails (key not consumed).
- Blueprint DDL primary key `(tenant_id, principal_id, idempotency_key)` is replaced by the stricter tenant-scope unique constraint (Q-02).

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Key unique per (tenant, principal, key) (blueprint DDL) | Convention chose tenant scope; stricter; principal mismatch handled by item 8 |
| SELECT-then-INSERT | Race condition (§19.5) |
| Redis/cache idempotency store | Not transactional with the goal insert |
| Return current state on replay | Allowed by §10.2 "if documented"; convention fixes original response |

## Security implications

Hash comparison must not leak foreign-tenant data; lookups are tenant-scoped. Key value is not logged in full if considered sensitive (security agent).

## Rollback plan

Constraint and table are internal; changing scope requires a migration and ADR revision.

## Open questions

- Q-02 principal in uniqueness scope; behavior on principal mismatch.
- Q-03 canonical JSON details (numbers, Unicode NFC, defaults).
- Q-16 key retention.
