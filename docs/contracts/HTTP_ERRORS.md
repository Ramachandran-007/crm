# HTTP Status ↔ Error Code Mapping (contract v1, package 0.2.0)

Binding source: `docs/decisions/S01-ratified.md` D-01, D-03, D-04, D-08, D-09, D-14, D-21.

Every non-2xx response body is an `ErrorV1` (`schemas/error.v1.json`):

```json
{"code": "not_found", "message": "Goal not found.", "request_id": "req-…", "details": null}
```

The mapping is in `revenueos_contracts.errors.HTTP_STATUS_BY_ERROR_CODE` and
`http_status_for(code)`. Responses use `Content-Type: application/json`. `ErrorV1` is the
ratified error format for v1. It is not RFC 9457 Problem Details, and its correlation field is
`request_id` (REV-19).

## 1. v1 codes (D-03, exactly this set)

| HTTP | `code` | When | Notes / negative cases |
|---|---|---|---|
| 401 | `unauthenticated` | Missing, expired, malformed or unverifiable credentials, a bad signature, **or an unknown tenant** | **One identical body** for unknown tenant and bad signature. The reason is logged server-side only (D-04). Never fall back to a default tenant. |
| 403 | `forbidden` | Known but **suspended/closed tenant** (D-04), or the principal lacks the capability (e.g. `goal.create`) **within its own tenant** | Never used for another tenant's object, which is 404. |
| 404 | `not_found` | Object does not exist, **or** belongs to another tenant, **or** is not visible to the principal | Same body and timing class for "missing" and "cross-tenant", so the response cannot be used to enumerate objects. |
| 409 | `idempotency_key_conflict` | `Idempotency-Key` already used in this tenant by a **different principal** **or** with a **different request fingerprint** (D-01) | **One identical body** for both causes, so it cannot be used to test whether a key exists. Same principal + same fingerprint is **not** an error: return `202` with the original `GoalAcceptedV1`. Renamed from S00 `idempotency_conflict`. |
| 413 | `payload_too_large` | Body larger than the limit: 64 KiB default (`DEFAULT_MAX_BODY_BYTES`, D-21) | Checked **before** JSON parsing. `details: null`. |
| 415 | `unsupported_media_type` | `Content-Type` is not `application/json` on a request with a body | `details: null`. |
| 422 | `validation_failed` | Body not strict I-JSON (`parse_json_strict`: invalid UTF-8, BOM, malformed, duplicate keys, lone surrogates, NaN/±Infinity, integer outside ±(2^53−1), depth > 32, non-object), body fails `GoalCreateV1` (unknown fields incl. `tenant_id`, bounds, naive deadline, currency ≠ `INR`, pack ≠ `b2b_technology_services@0.1.0`, money not integer paise, `outbound_enabled: true`), malformed or missing `Idempotency-Key`, or a non-UUID path id | `details = {"errors": safe_validation_details(exc)}`: `{loc, type, msg}` only. See §4. |
| 422 | `unsupported_goal_type` | `goal_type` is a string other than `research_accounts` (D-14) | Picked by `error_code_for_validation(exc)`. It wins over other 422 errors in the same body, because that goal cannot be accepted in this release whatever else the client fixes. A non-string or missing `goal_type` is `validation_failed`. |
| 429 | `rate_limited` | Quota or rate limit exceeded | **`Retry-After` required.** |
| 500 | `internal_error` | Unexpected server failure | Fixed message, `details: null`, `request_id` only. Never a stack trace. |
| 503 | `dependency_unavailable` | Database or another dependency unavailable, or `lock_timeout` while waiting for a concurrent identical request (D-09) | **`Retry-After` required.** A dependency failure never turns into a false success. |

### `Retry-After` (429, 503)

Responses with a code in `RETRY_AFTER_ERROR_CODES` (`rate_limited`, `dependency_unavailable`;
see `requires_retry_after(code)`) MUST carry `Retry-After` as **delta-seconds**, an integer ≥ 1.
Do not use the HTTP-date form. Other codes do not send it.

### Client rule for unknown codes (forward compatibility)

A client MUST treat an unknown `code` as a **generic failure for its HTTP status**: 4xx means
the request was not accepted, and 5xx means retry with backoff (honouring `Retry-After` when
present). Because of this rule, **adding a code is a MINOR contract change**, not a v2. A server
MUST NOT emit a code outside `ErrorCode`. `http_status_for` raises on an unknown code.

## 2. Check order (D-04, binding)

**authn → tenant status → capability → body limit / parse → validation → idempotency lookup → resource.**

So a suspended tenant can never replay a cached `202`, and an invalid body never reserves a key.

### `POST /v1/goals`

| # | Step | Failure |
|---|---|---|
| 1 | Authenticate the bearer token (D-11) | `401 unauthenticated` |
| 2 | Resolve the tenant from the principal only. Unknown tenant → same 401 body as step 1. Suspended/closed tenant → 403 | `401 unauthenticated` / `403 forbidden` |
| 3 | Check the `goal.create` capability | `403 forbidden` |
| 4a | Body size ≤ 64 KiB, read with a cap and never buffered unbounded | `413 payload_too_large` |
| 4b | `Content-Type: application/json` | `415 unsupported_media_type` |
| 4c | `body = parse_json_strict(raw)` | `422 validation_failed` (`CanonicalJsonError`) |
| 5a | `validate_idempotency_key(header)` | `422 validation_failed` |
| 5b | `GoalCreateV1.model_validate(body)`. Nothing is persisted. | `422 error_code_for_validation(exc)` |
| 6 | `fp = request_fingerprint("POST", "/v1/goals", body)`. In **one** transaction: `INSERT … ON CONFLICT DO NOTHING` into `goal_requests (tenant_id, idempotency_key, principal_id, request_fingerprint, …)`, then `SELECT` (D-09) | see below |
| 7 | New key: insert goal + goal_request + `goal.created` outbox row, commit | `202 GoalAcceptedV1.build(goal_id, event_id)` |

Step 6 outcomes:
- the stored row has the same `principal_id` **and** the same fingerprint → `202` with the stored original `GoalAcceptedV1` body. No new goal or event;
- different `principal_id` **or** different fingerprint → `409 idempotency_key_conflict`, one identical body;
- a concurrent identical request waits on the row and then gets the winner's `202` (D-09; QA expects `202` only). If `lock_timeout` (proposed 5 s) expires → `503 dependency_unavailable` + `Retry-After`. Never `500`, and never a second goal.

Note on 4a: an infrastructure edge (reverse proxy) may reject an oversized body with `413` before
step 1. That reveals nothing about tenants and is allowed. The application still enforces the
limit itself in position 4a and never parses the body before steps 1–3.

Hashing order: canonicalization runs on the body **as parsed** (`parse_json_strict`), and only
after validation succeeded. Defaults that Pydantic fills in are therefore not part of the
fingerprint, and a float amount such as `1.0` has already been rejected by the strict-int check
before RFC 8785 would have normalized it to `1`.

### `GET /v1/goals/{id}`

`401` → (tenant status) `401`/`403` → capability `403` → malformed id `422` → `404` (missing or
other tenant) → `200 GoalReadV1`. A goal owned by another tenant is `404`, never `403`.

## 3. Fixed bodies that must be identical

| Situation | Body rule |
|---|---|
| Unknown tenant vs bad signature vs expired token | Same `code`, `message` and `details: null`. Only `request_id` differs. |
| 409 for principal mismatch vs fingerprint mismatch | Same `code`, `message` and `details: null`. Only `request_id` differs. |
| 404 for missing vs cross-tenant | Same `code`, `message` and `details: null`. Only `request_id` differs. |

## 4. 422 `details` (REV-08)

`hide_input_in_errors=True` does **not** protect `exc.errors()` / `exc.json()`, which still
contain the rejected input. The API MUST build 422 details **only** with
`safe_validation_details(exc, location="body"|"path"|"query")`. It returns
`[{"loc": [...], "type": "...", "msg": "..."}]`:

- no `input`, no `ctx`, no `url`;
- `loc` starts with `body`, `path`, `query` or `header`. A segment is echoed only if it is a
  list index or a field name declared by a contract. A key the client invented becomes `"*"`;
- a `msg` that contains any part of the rejected input is replaced by `"Invalid value."`;
- at most 50 entries (`MAX_VALIDATION_DETAILS`);
- it also accepts `CanonicalJsonError` (`loc: ["body"]`, `type: "json_duplicate_key"` etc.) and
  `InvalidIdempotencyKeyError` (`loc: ["header", "idempotency_key"]`).

Examples: `examples/error.validation_failed.json`, `examples/error.unsupported_goal_type.json`.

## 5. Must never appear in an error body

Stack traces, SQL or constraint names, tokens, secrets, raw request bodies or field values,
client-invented key names, `tenant_id`, other tenants' identifiers, or whether an object or an
idempotency key exists in another tenant or for another principal.
