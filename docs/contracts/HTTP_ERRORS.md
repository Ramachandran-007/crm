# HTTP Status ↔ Error Code Mapping (contract v1)

Every non-2xx response body is an `ErrorV1` (`schemas/error.v1.json`):

```json
{"code": "not_found", "message": "Goal not found.", "request_id": "req-…", "details": null}
```

The code lives in `revenueos_contracts.errors.HTTP_STATUS_BY_ERROR_CODE` and
`http_status_for(code)`. Responses use `Content-Type: application/json`. An RFC 9457
`application/problem+json` alias is an open S01 decision.

## v1 codes

| HTTP | `code` | When | Notes / negative cases |
|---|---|---|---|
| 401 | `unauthenticated` | Missing, expired, malformed or unverifiable credentials, or an unknown tenant context | No hint about *why* the token failed. Never fall back to a default tenant. |
| 403 | `forbidden` | Authenticated principal lacks the capability (e.g. `goal.create`) **within its own tenant** | Never used for another tenant's object, which is 404. |
| 404 | `not_found` | Object does not exist **or** belongs to another tenant **or** is not visible to the principal | Same body and timing class for "missing" and "cross-tenant" to avoid enumeration. |
| 409 | `idempotency_conflict` | `Idempotency-Key` already used in this tenant with a **different** `canonical_request_hash` | Same key + same hash is **not** an error: return `202` with the original `GoalAcceptedV1`. |
| 422 | `validation_failed` | Body fails `GoalCreateV1` (unknown fields incl. `tenant_id`, bounds, enum, naive deadline, non-ISO currency, `outbound_enabled: true`), malformed or missing `Idempotency-Key`, malformed JSON, or a non-UUID path id | `details.errors[]` = `{loc, msg, type}` only; input values are never echoed. |

## Decision order for `POST /v1/goals`

1. Authenticate → `401 unauthenticated`.
2. Resolve tenant from the principal only, then check the `goal.create` capability → `403 forbidden`.
3. `validate_idempotency_key(header)` → `422 validation_failed`.
4. Parse JSON and validate `GoalCreateV1` → `422 validation_failed`. Nothing is persisted.
5. `h = canonical_request_hash(parsed_body)`. In one transaction, look up or insert
   `goal_requests(tenant_id, idempotency_key, request_hash, …)`:
   - new key → insert goal + goal_request + outbox event, then commit → `202 GoalAcceptedV1`;
   - existing key with the same hash → `202` with the stored original response;
   - existing key with a different hash → `409 idempotency_conflict`;
   - a unique-violation race → re-read and apply the two rules above. The request never
     returns 500 and never creates a second goal.

Rationale for validating before hashing: an invalid body never reserves a key, so a client can
fix the body and retry with the same key.

## `GET /v1/goals/{id}`

`401` → `404` (malformed id is `422`) → `200 GoalReadV1`. A goal owned by another tenant is `404`,
never `403`.

## Reserved, not in the v1 enum (ADR question Q-5)

| HTTP | Proposed `code` | Blueprint basis |
|---|---|---|
| 429 | `rate_limited` | §10.2 quota/rate |
| 503 | `dependency_unavailable` | §10.2 dependency unavailable; DB down must not produce false success |
| 500 | `internal_error` | Generic fallback with `request_id` only |

These codes are added only as a MINOR contract change. Until then, the API agent must not
invent codes outside `ErrorCode`.

## Must never appear in an error body

Stack traces, SQL or constraint names, tokens, secrets, raw request bodies or field values,
`tenant_id`, other tenants' identifiers, or whether an object exists in another tenant.
