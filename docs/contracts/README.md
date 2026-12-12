# Revenue OS Contracts (S00)

**Status:** S00 design baseline, `REVIEW`. These are contracts only: no API, database or
service implementation exists yet. Source of truth: `packages/contracts/src/revenueos_contracts`
(Pydantic v2). Everything in `schemas/` is **generated** by
`packages/contracts/scripts/export_schemas.py`, so do not edit those files by hand.

Authoritative spec: `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §2.2, §9, §10.

## 1. Contract index

| Contract | Python name | JSON Schema | Direction | Used by |
|---|---|---|---|---|
| Goal create request (`POST /v1/goals`) | `GoalCreateV1` | `schemas/goal_create.v1.json` | client → API | S01 |
| Goal accepted (`202`, also replayed verbatim) | `GoalAcceptedV1` | `schemas/goal_accepted.v1.json` | API → client | S01 |
| Goal read (`GET /v1/goals/{id}`) | `GoalReadV1` | `schemas/goal_read.v1.json` | API → client | S01 |
| Error body (all non-2xx) | `ErrorV1`, `ErrorCode` | `schemas/error.v1.json` | API → client | S01 |
| Event envelope `revenueos.event.v1` | `EventEnvelopeV1` | `schemas/event_envelope.v1.json` | outbox → consumers | S01 (write), S02 (relay) |
| `goal.created` payload | `GoalCreatedPayloadV1` | `schemas/event_payload.goal_created.v1.json` | outbox → consumers | S01 |
| Goal lifecycle | `GoalStatus`, `GOAL_TRANSITIONS`, `can_transition` | see [`STATE_MACHINES.md`](STATE_MACHINES.md) | domain | S01 (`accepted` only), S02+ |
| Approval request (server-authored card) | `ApprovalRequestV1`, `ApprovalScopeV1` | `schemas/approval_request.v1.json` | API → client | later (outbound disabled) |
| Approval decision (`POST /v1/approvals/{id}/decision`) | `ApprovalDecisionV1` | `schemas/approval_decision.v1.json` | client → API | later |
| Industry pack manifest (`pack.yaml`) | `IndustryPackManifestV1` | `schemas/industry_pack_manifest.v1.json` | repo config → kernel | later |
| Request hash | `canonical_request_hash`, `canonical_json` | n/a | API | S01 |
| `Idempotency-Key` header | `validate_idempotency_key` | pattern `^[A-Za-z0-9_-]{8,128}$` | client → API | S01 |
| HTTP status ↔ error code | `HTTP_STATUS_BY_ERROR_CODE` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) | API | S01 |

Stable S01 import surface (QA, API and persistence agents rely on these names):

```python
from revenueos_contracts import (
    GoalCreateV1, GoalAcceptedV1, GoalReadV1, ErrorV1, ErrorCode,
    EventEnvelopeV1, canonical_request_hash, validate_idempotency_key,
)
```

Examples in [`examples/`](examples/) are synthetic. Any file named `*.invalid.*.json` must fail
validation; every other file must pass. Both rules are enforced by
`packages/contracts/tests/test_public_surface_and_artifacts.py`.

## 2. Invariants that every consumer must uphold

1. **No tenant in requests.** `tenant_id` is never accepted from a request body, query or
   model output. It comes only from the authenticated principal. `GoalCreateV1` has no `tenant_id`
   field, and because every model uses `extra="forbid"`, sending one returns `422 validation_failed`.
2. **Cross-tenant access returns `404 not_found`**, the same response as a missing object, so the
   API never reveals that another tenant's object exists.
3. **Idempotency.** `POST /v1/goals` requires `Idempotency-Key`, which `validate_idempotency_key`
   checks (8–128 chars of `[A-Za-z0-9_-]`, no trimming). Keys are unique per
   `(tenant_id, idempotency_key)`, enforced by a database unique constraint on `goal_requests`.
   - same key + same `canonical_request_hash` → `202` with the **original** `GoalAcceptedV1`
     body, and no new goal or event;
   - same key + different hash → `409 idempotency_conflict`;
   - concurrent identical requests → exactly one goal and one `goal.created` outbox event.
4. **Request hash.** `canonical_request_hash(json.loads(raw_body))` returns the SHA-256 hex digest of
   canonical JSON (sorted keys, separators `(",", ":")`, `ensure_ascii=False`, UTF-8,
   `NaN`/`Infinity` rejected). Compute it over the parsed body *as sent*, not over the
   model dump with defaults filled in. The algorithm is frozen for v1 because changing it would
   invalidate every stored `goal_requests.request_hash`. Golden vectors are in the unit tests
   (`{"a":"é","b":1}` → `aa58fba8…2872e`).
5. **Outbound disabled.** `execution.outbound_enabled` is required and must be `false`
   (ADR-009). The value `true` is a validation error, not something the server silently corrects.
   Response and event models enforce the same rule.
6. **Errors never echo input.** Models use `hide_input_in_errors=True`. `ErrorV1.message` is a fixed,
   server-chosen sentence. Error bodies never contain secrets, SQL, stack traces or tenant ids.
7. **Event payloads hold references, not PII.** `goal.created` carries `goal_id`, `goal_type`,
   `industry_pack`, `status`, `outbound_enabled`. It does not carry the free-text `intent` or the
   target details.
8. **Time.** Every timestamp must be RFC 3339 with an offset. Naive timestamps and numeric
   epochs are rejected. Event `occurred_at` must be UTC. Clock-relative checks, such as a deadline
   in the future, belong to the API layer via `check_deadline_window(deadline, now)` with an
   injected clock, so contract validation stays deterministic.

## 3. Versioning and compatibility rules

- **Names carry the major version** (`GoalCreateV1`, `goal_create.v1.json`,
  `revenueos.event.v1`). The package version (`revenueos_contracts.__version__`, also
  `x-revenueos-contracts-version` in every schema) follows SemVer.
- **Request contracts are closed** (`additionalProperties: false`), so every change is visible:
  - *Additive, compatible (MINOR):* a new **optional** request field, a new response field
    after all known clients tolerate it, a new event type added to the registry, or new enum
    values in **server-produced** fields after consumers are updated.
  - *Breaking (new `V2` model, schema file and/or event version):* removing or renaming a field,
    making an optional field required, narrowing a type, range or pattern, adding an enum value to a
    **client-supplied** field that older servers would reject, changing hash canonicalization, or
    changing event payload semantics.
  - Loosening a security constraint (for example allowing `outbound_enabled: true`) is never a
    plain version bump. It needs an ADR, a security review and the human gate.
- **Events:** an envelope is valid only if `event_type` is registered in `EVENT_PAYLOADS` and
  `event_version` is supported. Consumers reject unknown or incompatible versions instead of
  guessing. A V2 payload ships as `event_version: 2` alongside V1 until all consumers migrate,
  and V1 is never rewritten in place.
- **Drift gate:** `python scripts/export_schemas.py --check` exits `1` when committed schemas do
  not match the code (also enforced by a unit test). CI should run it.
- **Error codes:** the `ErrorCode` set for v1 is exactly `unauthenticated`, `forbidden`,
  `not_found`, `idempotency_conflict`, `validation_failed`. `429`/`503`/`500` codes are reserved
  and will be added as a MINOR change (see `HTTP_ERRORS.md`). Clients must treat unknown codes as
  generic failures.

## 4. Open ADR questions (conflicts between the orchestrator brief and the blueprint)

Per `AGENTS.md`, the blueprint wins when the two conflict. The restrictive choices below were
applied and need orchestrator or human resolution:

| # | Topic | Blueprint | Applied in contracts | Question |
|---|---|---|---|---|
| Q-1 | Idempotency scope | §9.2 PK `(tenant_id, principal_id, idempotency_key)`; §10.2 "(tenant, principal, key)" | Docs state the S01 convention `(tenant_id, idempotency_key)` (stricter: two principals in one tenant cannot reuse a key) | Which scope should the S01 migration use? Tenant-wide is the safer default. |
| Q-2 | Envelope field names | §9.3: `event_version`, `aggregate_id`, `aggregate_version`, `occurred_at_utc`, `actor_type`/`actor_id`, `trace_id` | Brief's shape: `schema_version` (const `revenueos.event.v1`), `aggregate{type,id}`, `actor{type,id}`, `occurred_at` (UTC enforced), plus `event_version` (default 1) and optional `trace_id` | Confirm. `aggregate_version` is omitted. Add it in S02 when optimistic versioning lands? |
| Q-3 | Unknown fields in events | §9.3 "consumers ignore unknown additive fields" | Envelope and payloads are `extra="forbid"` (producer-side strictness) | Should a separate tolerant consumer model exist for S02 relays? |
| Q-4 | Goal transitions | §9.5 `{awaiting_approval, paused, blocked} → {running, completed, failed, cancelled}` | `completed` reachable only from `running` | See `STATE_MACHINES.md`. |
| Q-5 | Error codes | §10.2 lists 401/403/404/409/422/429/503 | Enum has exactly the 5 S01 codes | Add `rate_limited`, `dependency_unavailable`, `internal_error` before S01 ships? |
| Q-6 | Deadline horizon | not specified | Absolute bounds `[2025-01-01, 2100-01-01)`; API helper defaults: ≥ now+5 min, ≤ now+366 days | Confirm horizon. |
| Q-7 | Currency list | "ISO-4217" | Active circulating codes only; funds, metals, `XTS`, `XXX` and withdrawn codes excluded | Confirm. Should the pilot be INR-only via tenant policy? |
