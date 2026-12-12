# Revenue OS Contracts (package 0.2.0)

**Status:** S00 baseline amended by the ratified pre-S01 contract amendments
(`docs/decisions/S01-ratified.md` §6, items 1–7). These are contracts only: no API, database or
service implementation exists yet. Source of truth: `packages/contracts/src/revenueos_contracts`
(Pydantic v2). Everything in `schemas/` is **generated** by
`packages/contracts/scripts/export_schemas.py`, so do not edit those files by hand.

Authoritative spec: `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §2.2, §9, §10, as
amended by `docs/decisions/S01-ratified.md` (D-01…D-25), which wins where the two disagree.

## 1. Contract index

| Contract | Python name | JSON Schema | Direction | Used by |
|---|---|---|---|---|
| Goal create request (`POST /v1/goals`) | `GoalCreateV1` | `schemas/goal_create.v1.json` | client → API | S01 |
| Goal accepted (`202`, also replayed verbatim) | `GoalAcceptedV1`, `GoalNextV1`, `goal_href` | `schemas/goal_accepted.v1.json` | API → client | S01 |
| Goal read (`GET /v1/goals/{id}`) | `GoalReadV1` | `schemas/goal_read.v1.json` | API → client | S01 |
| Error body (all non-2xx) | `ErrorV1`, `ErrorCode` | `schemas/error.v1.json` | API → client | S01 |
| Safe 422 details / 422 code choice | `safe_validation_details`, `error_code_for_validation`, `is_unsupported_goal_type` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) §4 | API | S01 |
| Event envelope `revenueos.event.v1` | `EventEnvelopeV1` | `schemas/event_envelope.v1.json` | outbox → consumers | S01 (write), S02 (relay) |
| Envelope ↔ `outbox_events` columns | `OUTBOX_COLUMN_MAP`, `OUTBOX_COLUMNS`, `OUTBOX_RELAY_COLUMNS` | §5 below | persistence | S01 |
| `goal.created` payload | `GoalCreatedPayloadV1` | `schemas/event_payload.goal_created.v1.json` | outbox → consumers | S01 |
| Goal lifecycle | `GoalStatus`, `GOAL_TRANSITIONS`, `can_transition` | see [`STATE_MACHINES.md`](STATE_MACHINES.md) | domain | S01 (`accepted` only), S02+ |
| Approval request (server-authored card) | `ApprovalRequestV1`, `ApprovalScopeV1` | `schemas/approval_request.v1.json` | API → client | later (outbound disabled) |
| Approval decision (`POST /v1/approvals/{id}/decision`) | `ApprovalDecisionV1` | `schemas/approval_decision.v1.json` | client → API | later |
| Industry pack manifest (`pack.yaml`) | `IndustryPackManifestV1` | `schemas/industry_pack_manifest.v1.json` | repo config → kernel | later |
| Strict body parsing | `parse_json_strict`, `CanonicalJsonError`, `CanonicalJsonReason` | n/a | API | S01 |
| Canonical JSON (RFC 8785) | `jcs_canonicalize`, `canonical_json` | n/a | API, approvals | S01 |
| Request hash / fingerprint | `canonical_request_hash`, `request_fingerprint` | n/a | API | S01 |
| `Idempotency-Key` header | `validate_idempotency_key` | pattern `^[A-Za-z0-9_-]{8,128}$` | client → API | S01 |
| HTTP status ↔ error code | `HTTP_STATUS_BY_ERROR_CODE`, `RETRY_AFTER_ERROR_CODES` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) | API | S01 |
| Money | `AmountMinor`, `Currency`, `DecimalString` | in each schema | all | S01 |

Stable S01 import surface (QA, API and persistence agents rely on these names):

```python
from revenueos_contracts import (
    GoalCreateV1, GoalAcceptedV1, GoalReadV1, ErrorV1, ErrorCode,
    EventEnvelopeV1, canonical_request_hash, validate_idempotency_key,
    # added by the pre-S01 amendments
    parse_json_strict, CanonicalJsonError, request_fingerprint,
    OUTBOX_COLUMN_MAP, safe_validation_details, error_code_for_validation,
)
```

Examples in [`examples/`](examples/) are synthetic. Any file named `*.invalid.*.json` must fail
validation, and every other file must pass. Each `ErrorCode` has an `error.<code>.json` example.
These rules are enforced by `packages/contracts/tests/test_public_surface_and_artifacts.py`.

## 2. Invariants that every consumer must uphold

1. **No tenant in requests.** `tenant_id` is never accepted from a request body, query or
   model output. It comes only from the authenticated principal. `GoalCreateV1` has no `tenant_id`
   field, and because every model uses `extra="forbid"`, sending one returns `422 validation_failed`.
2. **Cross-tenant access returns `404 not_found`**, the same response as a missing object, so the
   API never reveals that another tenant's object exists.
3. **Idempotency (D-01, D-09, D-23).** `POST /v1/goals` requires `Idempotency-Key`, which
   `validate_idempotency_key` checks (8–128 chars of `[A-Za-z0-9_-]`, no trimming). Scope is
   `UNIQUE (tenant_id, idempotency_key)`. Each record stores `principal_id` and
   `request_fingerprint(method, route_template, body)`:
   - same key + same principal + same fingerprint → `202` with the **original**
     `GoalAcceptedV1` body, and no new goal or event;
   - same key + different principal **or** different fingerprint → `409 idempotency_key_conflict`,
     one identical body for both causes;
   - concurrent identical requests → all get `202` with one `goal_id`, exactly one goal and one
     `goal.created` outbox event. A `lock_timeout` gives `503 dependency_unavailable` with
     `Retry-After`;
   - records are kept `IDEMPOTENCY_RETENTION_DAYS = 7` days and hold only the fingerprint and a
     response summary, never the request body.
4. **Canonicalization and hashing (D-08).** The algorithm is frozen for v1, because changing it
   invalidates every stored fingerprint.
   - `body = parse_json_strict(raw_bytes)` accepts strict I-JSON only. It rejects invalid UTF-8,
     a BOM, duplicate member names, lone surrogates (raw or `\uD800`-style escaped), `NaN`/±`Infinity`,
     numbers that overflow a double, integers outside ±(2^53−1), nesting depth > 32 and a
     non-object top level. Each case raises `CanonicalJsonError` → `422 validation_failed`, and
     the message never echoes input.
   - `canonical_request_hash(body)` = lowercase SHA-256 hex of the **RFC 8785 (JCS)** UTF-8 bytes
     of `body`: keys sorted by UTF-16 code units, ECMAScript number formatting, minimal string
     escaping, no whitespace, and no Unicode normalization (`é` NFC ≠ `e◌́` NFD).
   - `request_fingerprint(method, route, body)` = SHA-256 hex of the JCS bytes of
     `{"body_hash": canonical_request_hash(body), "method": method, "route": route}`. `route` is
     the route **template** (`/v1/goals`), not the raw path.
   - Compute both over the parsed body *as sent*, after validation succeeded, never over a
     model dump with defaults filled in.
   - Golden vectors (RFC 8785 §3.2.2, §3.2.3, Appendix B numbers, the S01 goal body and its
     fingerprint) live in `packages/contracts/tests/vectors` and `tests/test_jcs_hashing.py`.
     They were verified independently against a Node.js JCS reference and `sha256sum`.
     S01 goal body → `b2c3fbcc…3d077840`, `POST /v1/goals` fingerprint → `d621d9a0…9980da43`.
5. **Outbound disabled.** `execution.outbound_enabled` is required and must be `false`
   (ADR-009). The value `true` is a validation error, not something the server silently corrects.
   Response and event models enforce the same rule.
6. **Errors never echo input (REV-08).** `hide_input_in_errors=True` only hides input from
   `str(exc)`. `exc.errors()` and `exc.json()` **still contain it**. Every 422 body is therefore
   built only with `safe_validation_details(exc)`, which returns `{loc, type, msg}` with no
   input, `ctx` or `url`, and redacts client-invented key names. `ErrorV1.message` is a fixed,
   server-chosen sentence. Error bodies never contain secrets, SQL, stack traces or tenant ids.
7. **Event payloads hold references, not PII.** `goal.created` carries `goal_id`, `goal_type`,
   `industry_pack`, `status`, `outbound_enabled`. It does not carry the free-text `intent` or the
   target details. `payload` is `extra="forbid"`.
8. **Time.** Every timestamp must be RFC 3339 with an offset. Naive timestamps and numeric
   epochs are rejected. Event `occurred_at_utc` must be UTC. Clock-relative checks, such as a
   deadline in the future, belong to the API layer via `check_deadline_window(deadline, now)`
   with an injected clock, so contract validation stays deterministic.
9. **Money (D-22 owner rule).**
   - **Amounts** are integer minor units (paise), `0 ≤ n ≤ 2^53−1` (`AmountMinor`, `StrictInt`).
     Floats (including `1.0`), strings, booleans and larger values → `422 validation_failed`.
     Amount fields are named `*_minor` and have a `currency` field next to them.
   - **Rates, unit prices and percentages** are **decimal strings** (`DecimalString`) in
     separately named fields (`*_rate`, `*_price`, `*_percent`). None exist yet.
   - **No field accepts both an int and a string.** A package test checks every contract model:
     its JSON Schema never allows both a number and a string, and every int/bool field is strict.
   - `currency` is ISO 4217 and **`INR` only** for now (DB `CHECK (currency = 'INR')`). Adding a
     currency later is a constraint change only.
   - Why: under RFC 8785 every number is an IEEE 754 double, so larger integers and decimal
     fractions would be rounded silently before hashing.
10. **S01 allowlist (D-14).** `goal_type` must be `research_accounts`. Any other **string** gives
    a Pydantic error of type `unsupported_goal_type`, which `error_code_for_validation` maps to
    `422 unsupported_goal_type`. A non-string or missing value is `422 validation_failed`.
    `industry_pack` must be exactly `b2b_technology_services@0.1.0` (no ranges).
    `GoalType` keeps the full pack vocabulary for the pack manifest and read models.
11. **202 body (D-10).** `{"goal_id", "status": "accepted", "event_id", "outbound_enabled": false,
    "next": {"action": "poll", "href": "/v1/goals/<goal_id>"}}`. `next` has no free text, and
    `href` must equal `goal_href(goal_id)` (lower-case UUID). Build it with
    `GoalAcceptedV1.build(goal_id=…, event_id=…)`.

## 3. Versioning and compatibility rules

- **Names carry the major version** (`GoalCreateV1`, `goal_create.v1.json`,
  `revenueos.event.v1`). The package version (`revenueos_contracts.__version__`, also
  `x-revenueos-contracts-version` in every schema) follows SemVer. **0.2.0** carries the breaking
  pre-S01 amendments. Breaking changes are allowed in 0.x before any S01 migration exists. From
  the first S01 migration on, the rules below apply strictly.
- **Request contracts are closed** (`additionalProperties: false`), so every change is visible:
  - *Additive, compatible (MINOR):* a new **optional** request field, a new response field
    after all known clients tolerate it, a new event type added to the registry, new enum
    values in **server-produced** fields after consumers are updated, **a new `ErrorCode`**
    (clients treat unknown codes as generic failures for the HTTP status), or widening the S01
    allowlists (`goal_type`, `industry_pack`, `currency`) after an owner decision.
  - *Breaking (new `V2` model, schema file and/or event version):* removing or renaming a field,
    making an optional field required, narrowing a type, range or pattern, changing hash
    canonicalization or the fingerprint material, or changing event payload semantics.
  - Loosening a security constraint (for example allowing `outbound_enabled: true`) is never a
    plain version bump. It needs an ADR, a security review and the human gate.
- **Events:** an envelope is valid only if `event_type` is registered in `EVENT_PAYLOADS` and
  `event_version` is supported. Consumers reject unknown or incompatible versions instead of
  guessing. A V2 payload ships as `event_version: 2` alongside V1 until all consumers migrate,
  and V1 is never rewritten in place.
- **Drift gate:** `python scripts/export_schemas.py --check` exits `1` when committed schemas do
  not match the code (also enforced by a unit test). CI should run it.
- **Error codes:** the `ErrorCode` set is exactly the D-03 set: `unauthenticated` 401,
  `forbidden` 403, `not_found` 404, `idempotency_key_conflict` 409, `payload_too_large` 413,
  `unsupported_media_type` 415, `validation_failed` 422, `unsupported_goal_type` 422,
  `rate_limited` 429, `internal_error` 500, `dependency_unavailable` 503. See `HTTP_ERRORS.md`.

## 4. Event envelope (D-02)

Field names are the blueprint §9.3 names, plus `aggregate_type`:

| Field | Type | Rule |
|---|---|---|
| `event_id` | UUID | |
| `event_type` | string | registered in `EVENT_PAYLOADS` (`goal.created`) |
| `event_version` | int ≥ 1 | only `1` supported (default `1`) |
| `tenant_id` | UUID | server-derived from the principal |
| `aggregate_type` | string | must equal `EVENT_AGGREGATE_TYPES[event_type]` (`goal`) |
| `aggregate_id` | UUID | `goal.created`: equals `payload.goal_id` |
| `aggregate_version` | int ≥ 1 | aggregate `row_version` after the change; `goal.created`: `1` |
| `occurred_at_utc` | RFC 3339 | UTC only |
| `correlation_id` | UUID | |
| `causation_id` | UUID \| null | must not equal `event_id` |
| `actor_type` | `human` \| `agent` \| `system` | |
| `actor_id` | opaque id | never an email or name |
| `trace_id` | opaque id \| null | |
| `payload` | object | validated against the registered payload model |

The S00 fields `schema_version`, `aggregate{type,id}`, `actor{type,id}` and `occurred_at` no longer
exist. The constant `EVENT_SCHEMA_ID = "revenueos.event.v1"` remains as the envelope's name.

## 5. Envelope ↔ `outbox_events` column map (D-02)

`OUTBOX_COLUMN_MAP` is 1:1 and total over the envelope fields. A package test asserts this. The
`payload` column holds the **inner payload only**, never the whole envelope.

| Envelope field | `outbox_events` column | Suggested SQL type | In blueprint §9.2 DDL? |
|---|---|---|---|
| `event_id` | `id` (PK) | `UUID PRIMARY KEY` | yes |
| `event_type` | `event_type` | `TEXT NOT NULL` | yes |
| `event_version` | `event_version` | `INTEGER NOT NULL` | yes |
| `tenant_id` | `tenant_id` | `UUID NOT NULL` | yes |
| `aggregate_type` | `aggregate_type` | `TEXT NOT NULL` | yes |
| `aggregate_id` | `aggregate_id` | `UUID NOT NULL` | yes |
| `aggregate_version` | `aggregate_version` | `INTEGER NOT NULL` | **add** |
| `occurred_at_utc` | `occurred_at` | `TIMESTAMPTZ NOT NULL` | yes |
| `correlation_id` | `correlation_id` | `UUID NOT NULL` | **add** |
| `causation_id` | `causation_id` | `UUID NULL` | **add** |
| `actor_type` | `actor_type` | `TEXT NOT NULL` | **add** |
| `actor_id` | `actor_id` | `TEXT NOT NULL` | **add** |
| `trace_id` | `trace_id` | `TEXT NULL` | **add** |
| `payload` | `payload` | `JSONB NOT NULL` | yes |
| *(relay only)* | `published_at` | `TIMESTAMPTZ NULL` | yes |
| *(relay only)* | `attempts` | `INTEGER NOT NULL DEFAULT 0` | yes |

`OUTBOX_COLUMNS - OUTBOX_BLUEPRINT_DDL_COLUMNS` lists the six columns the S01 migration adds to
the blueprint DDL. The persistence agent should assert in its migration test that the table's
columns equal `OUTBOX_COLUMNS`. `occurred_at` must be written from the envelope's
`occurred_at_utc`, not from the DDL default `now()`, so the row and the envelope agree.

## 6. ADR questions

Per `AGENTS.md`, the blueprint wins when it conflicts with other inputs. The ratified record
(`docs/decisions/S01-ratified.md`) resolves several questions:

| # | Topic | Status | Resolution / open question |
|---|---|---|---|
| Q-1 | Idempotency scope | **RESOLVED by D-01** | `UNIQUE (tenant_id, idempotency_key)` with `principal_id` and fingerprint stored; principal or fingerprint mismatch → one identical 409 `idempotency_key_conflict`. Recorded owner deviation from the blueprint §9.2 PK. |
| Q-2 | Envelope field names | **RESOLVED by D-02** | Blueprint §9.3 names, plus `aggregate_type` and `aggregate_version` (now present). Column map in §5. |
| Q-3 | Unknown fields in events | OPEN | Producer models stay `extra="forbid"`. §9.3 says consumers ignore unknown additive fields. Should a tolerant consumer model exist for the S02 relay? |
| Q-4 | Goal transitions | OPEN | See `STATE_MACHINES.md`. Not touched by the ratified record. |
| Q-5 | Error codes | **RESOLVED by D-03** | Exactly the D-03 set (11 codes), see §3 and `HTTP_ERRORS.md`. |
| Q-6 | Deadline horizon | OPEN | Absolute bounds `[2025-01-01, 2100-01-01)`. API helper defaults: ≥ now+5 min, ≤ now+366 days. |
| Q-7 | Currency list | **RESOLVED by D-22** | `INR` only in contracts and DB. `ISO_4217_CODES` remains available for future widening. |
| Q-8 | Model-spend ceiling | **NEW, for the owner** | S00 capped `max_model_spend_minor` at 100,000,000 paise. The D-22 money rule fixes amounts at `0…2^53−1`, so 0.2.0 removed that cap. Per-tenant budget ceilings belong in the policy/budget layer (no model spend exists in S01). Confirm, or reinstate a named per-field cap. |
| Q-9 | `unsupported_goal_type` precedence | **NEW, applied restrictively** | When the body also has other errors, the code is `unsupported_goal_type` (all errors are still listed). Confirm. |
| Q-10 | Edge 413 before authn | **NEW, documented** | A proxy may return 413 before authentication (`HTTP_ERRORS.md` §2, note on 4a). The app still follows the D-04 order. Confirm with the security reviewer. |
