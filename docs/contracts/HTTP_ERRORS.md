# HTTP Status ↔ Error Code Mapping (contract v1, package 0.3.0)

Binding source: `docs/decisions/S01-ratified.md` D-01, D-03, D-08, D-09, D-14, D-21, and the later
owner rulings in §8 / §8.2: **Q-8** (spend caps, `spend_cap_reached`), **Q-9** (error precedence,
which **replaces the D-04 check order**), **Q-10** (edge 413) and the **contract-wide number rule**.

Every non-2xx response body is an `ErrorV1` (`schemas/error.v1.json`):

```json
{"code": "not_found", "message": "Goal not found.", "request_id": "req-…", "details": null}
```

The mapping is in `revenueos_contracts.errors.HTTP_STATUS_BY_ERROR_CODE` and
`http_status_for(code)`. Responses use `Content-Type: application/json`. `ErrorV1` is the
ratified error format for v1. It is not RFC 9457 Problem Details, and its correlation field is
`request_id` (REV-19).

## 1. v1 codes (D-03 set + Q-8 `spend_cap_reached`, exactly this set)

| HTTP | `code` | When | Notes / negative cases |
|---|---|---|---|
| 401 | `unauthenticated` | Missing, expired, malformed or unverifiable credentials, a bad signature, **or an unknown tenant** | **One identical body** for unknown tenant and bad signature. The reason is logged server-side only (D-04). Never fall back to a default tenant. |
| 403 | `forbidden` | Known but **suspended/closed tenant** (D-04), or the principal lacks the capability (e.g. `goal.create`) **within its own tenant** | Never used for another tenant's object, which is 404. |
| 404 | `not_found` | Object does not exist, **or** belongs to another tenant, **or** is not visible to the principal | Same body and timing class for "missing" and "cross-tenant", so the response cannot be used to enumerate objects. |
| 409 | `idempotency_key_conflict` | `Idempotency-Key` already used in this tenant by a **different principal** **or** with a **different request fingerprint** (D-01) | **One identical body** for both causes, so it cannot be used to test whether a key exists. Same principal + same fingerprint is **not** an error: return `202` with the original `GoalAcceptedV1`. Renamed from S00 `idempotency_conflict`. |
| 413 | `payload_too_large` | Body larger than the limit: 64 KiB default (`DEFAULT_MAX_BODY_BYTES`, D-21) | Checked **before** JSON parsing. `details: null`. |
| 415 | `unsupported_media_type` | `Content-Type` is not `application/json` on a request with a body | `details: null`. |
| 422 | `validation_failed` | Body not strict I-JSON (`parse_json_strict`: invalid UTF-8, BOM, malformed, duplicate keys, lone surrogates, NaN/±Infinity, **any number token with `.`, `e` or `E`** (`json_non_integer_number`), **`-0`** (`json_negative_zero`), integer outside ±(2^53−1), depth > 32, non-object), body fails `GoalCreateV1` (unknown fields incl. `tenant_id`, bounds, naive deadline, currency ≠ `INR`, pack ≠ `b2b_technology_services@0.1.0`, money not integer paise, `outbound_enabled: true`), malformed or missing `Idempotency-Key`, or a non-UUID path id | `details = {"errors": safe_validation_details(exc)}`: `{loc, type, msg}` only. See §4. |
| 422 | `unsupported_goal_type` | `goal_type` is a string other than `research_accounts` (D-14) | Picked by `error_code_for_validation(exc)`. It wins over other 422 errors in the same body, because that goal cannot be accepted in this release whatever else the client fixes. A non-string or missing `goal_type` is `validation_failed`. |
| 429 | `rate_limited` | Quota or rate limit exceeded | **`Retry-After` required.** |
| 429 | `spend_cap_reached` | A hard spend cap (Q-8) would be exceeded: per goal ₹500 (`SPEND_CAP_PER_GOAL_MINOR = 50_000`), per tenant per day ₹2,000 (`SPEND_CAP_PER_TENANT_DAY_MINOR = 200_000`) or global per month ₹25,000 (`SPEND_CAP_GLOBAL_MONTH_MINOR = 2_500_000`), all integer paise | **`Retry-After` required.** Returned to **new goals** while a cap is breached; running goals move to `paused_budget` instead (see `STATE_MACHINES.md`). Fails closed. **Enforcement ships with S04** (first provider call): S01 only defines the code. `details: null`; the body never says which cap or how much was spent. |
| 500 | `internal_error` | Unexpected server failure | Fixed message, `details: null`, `request_id` only. Never a stack trace. |
| 503 | `dependency_unavailable` | Database or another dependency unavailable, or `lock_timeout` while waiting for a concurrent identical request (D-09) | **`Retry-After` required.** A dependency failure never turns into a false success. |

### `Retry-After` (429, 503)

Responses with a code in `RETRY_AFTER_ERROR_CODES` (`rate_limited`, `spend_cap_reached`,
`dependency_unavailable`; see `requires_retry_after(code)`) MUST carry `Retry-After` as **delta-seconds**, an integer ≥ 1.
Do not use the HTTP-date form. Other codes do not send it.

### Client rule for unknown codes (forward compatibility)

A client MUST treat an unknown `code` as a **generic failure for its HTTP status**: 4xx means
the request was not accepted, and 5xx means retry with backoff (honouring `Retry-After` when
present). Because of this rule, **adding a code is a MINOR contract change**, not a v2. A server
MUST NOT emit a code outside `ErrorCode`. `http_status_for` raises on an unknown code.

## 2. Check order (Q-9, binding; replaces the D-04 order)

**First failing check wins. One code per response.** Machine-readable form:
`revenueos_contracts.ERROR_CHECK_ORDER` (a tuple of `ErrorCheck(step, http_status, codes)`).

**413 → 415 → 401 → 403 → 429 → 422 (parse/canonical) → 409 (idempotency) → 422 (validation)**

| # | `ERROR_CHECK_ORDER` step | HTTP | Code(s) | What is checked |
|---|---|---|---|---|
| 1 | `body_size` | 413 | `payload_too_large` | Body > 64 KiB (`DEFAULT_MAX_BODY_BYTES`, D-21), counted **while streaming**, never from `Content-Length` alone. Never buffered unbounded. |
| 2 | `content_type` | 415 | `unsupported_media_type` | `Content-Type` is not `application/json` on a request with a body. |
| 3 | `authn` | 401 | `unauthenticated` | Missing/expired/malformed token, bad signature, unknown tenant (one identical body; reason logged server-side only). |
| 4 | `tenant_status_and_capability` | 403 | `forbidden` | Suspended/closed tenant first, then the capability (e.g. `goal.create`) within the own tenant. |
| 5 | `rate_and_spend` | 429 | `rate_limited`, `spend_cap_reached` | Rate limit first, then the Q-8 spend caps (new goals only). Both send `Retry-After`. |
| 6 | `parse_canonical` | 422 | `validation_failed` | `parse_json_strict(raw)` (I-JSON + **number rule**), then `validate_idempotency_key(header)`. `details.errors` has the one failing reason (`loc: ["body"]` or `["header","idempotency_key"]`). |
| 7 | `idempotency` | 409 | `idempotency_key_conflict` | **Read-only** lookup of `(tenant_id, idempotency_key)`: other principal **or** other `request_fingerprint` → 409 (one identical body). Same principal + same fingerprint → replay the stored `202` (not an error; stop here). |
| 8 | `validation` | 422 | `validation_failed`, `unsupported_goal_type` | `GoalCreateV1.model_validate(body)`, path ids, `check_deadline_window`. **All** field errors are listed in `details.errors[]` (`safe_validation_details`); the code is `error_code_for_validation(exc)` (`unsupported_goal_type` wins over `validation_failed`). |

After step 8 the resource step runs: `404 not_found` (missing or other tenant), or the write.
`500 internal_error` / `503 dependency_unavailable` can occur at any step that touches a
dependency and are not part of the precedence order.

### 2.1 D-04 amendment (owner ruling §8.2)

D-04's order (*authn → tenant status → capability → body limit/parse → validation → idempotency
lookup → resource*) is **replaced** by the Q-9 order above. Differences:

- body size (413) and content type (415) now come **before** authentication. An unauthenticated
  caller can learn both limits; both are public, so this is accepted (§8.1(2)). Neither check reads
  the body content or any tenant state, so nothing about tenants leaks;
- the idempotency lookup (409, and the replay of a stored 202) now comes **before** body validation.

**Still true from D-04:** tenant status (403) is always checked before any idempotency lookup, so a
suspended tenant can never replay a cached `202`. The number rule (step 6) also runs before the
lookup, so `5.0` and `5` are never compared by fingerprint: `5.0` is a 422.

### 2.2 `POST /v1/goals` walk-through

| Step | Action | Failure |
|---|---|---|
| 1 | Read the body with a streaming byte counter; abort at 64 KiB + 1 | `413 payload_too_large` |
| 2 | `Content-Type: application/json` | `415 unsupported_media_type` |
| 3 | Authenticate the bearer token (D-11); resolve the tenant **only** from the principal | `401 unauthenticated` |
| 4 | Tenant suspended/closed → 403; principal lacks `goal.create` → 403 | `403 forbidden` |
| 5 | Rate limit; spend caps (S04+) | `429 rate_limited` / `429 spend_cap_reached` + `Retry-After` |
| 6 | `body = parse_json_strict(raw)`; `validate_idempotency_key(header)` | `422 validation_failed` |
| 7 | `fp = request_fingerprint("POST", "/v1/goals", body)`; **SELECT** the `goal_requests` row for `(tenant_id, key)` | `409 idempotency_key_conflict`, or replay `202` |
| 8 | `GoalCreateV1.model_validate(body)`, `check_deadline_window(deadline, now)`. Nothing is persisted. | `422 error_code_for_validation(exc)` |
| 9 | One transaction: `INSERT … ON CONFLICT DO NOTHING` into `goal_requests (tenant_id, idempotency_key, principal_id, request_fingerprint, …)`, then `SELECT` (D-09); new key → insert goal + `goal.created` outbox row, commit | `202 GoalAcceptedV1.build(goal_id, event_id)` |

Rules that follow from the order:

- **An invalid body never reserves a key.** Step 7 is a read; the key is reserved only by the
  insert in step 9, after validation passed.
- **Race between step 7 and step 9.** If another request inserted the same key in between, the
  `ON CONFLICT` path re-applies the step-7 comparison on the winner's row: same principal + same
  fingerprint → the winner's `202` (D-09; QA expects `202` only); otherwise `409`. `lock_timeout`
  (proposed 5 s) → `503 dependency_unavailable` + `Retry-After`. Never `500`, never a second goal.
- **Replays skip validation.** A matching fingerprint means the stored body already passed
  validation, so step 7 returns the stored `202` even if the clock-relative deadline check would now
  fail. This is the idempotent result, not a new acceptance.
- **Replays during a 429.** Step 5 runs before step 7, so while a rate limit or spend cap applies,
  an idempotent retry of an already-accepted goal gets `429` (with `Retry-After`), not the cached
  `202`. The client retries later and then receives the original `202`.

Hashing order: canonicalization runs on the body **as parsed** by `parse_json_strict`. That body
contains no `float` (number rule), and `canonical_request_hash` / `request_fingerprint` refuse a
float even if a caller skipped the parser, so RFC 8785 can never collapse `5.0` into `5`. Defaults
that Pydantic fills in are not part of the fingerprint.

### 2.3 `GET /v1/goals/{id}`

No body, so steps 1–2 and 6–7 do not apply: `401` → `403` (tenant status, capability) → `429` →
malformed id `422` → `404` (missing or other tenant) → `200 GoalReadV1`. A goal owned by another
tenant is `404`, never `403`.

### 2.4 Edge 413 (Q-10)

- The infrastructure edge (reverse proxy) MAY reject an oversized body before the app. When it
  does, it MUST return the **`ErrorV1` shape** (`{"code":"payload_too_large","message":…,
  "request_id":…,"details":null}`, `Content-Type: application/json`), not a proxy HTML page.
- The edge counts bytes **as they stream** (chunked or not). It never trusts `Content-Length`
  alone: a short `Content-Length` with a longer body, or no `Content-Length`, must still be cut at
  64 KiB + 1.
- The app **keeps its own 64 KiB check** (step 1), with the same streaming rule. Removing either
  layer is a security-review item.

### 2.5 Adjacent-pair test matrix (QA implements; one test per row)

Fixtures: synthetic tenants from `revenueos-seed` (`A`, `B` active; `S` suspended; `R` active,
used for suspension-replay). `P_A1`, `P_A2` are two principals of tenant `A` with `goal.create`;
`P_A0` is a principal of `A` **without** `goal.create`. `G` is a valid `GoalCreateV1` body
(e.g. `examples/goal_create.valid.json`), `K` a fresh valid `Idempotency-Key`. Each request below
fails **both** checks of its pair; the expected code is the earlier step's code. Every test also
asserts the response is a valid `ErrorV1` with exactly that one code.

| # | Pair | Concrete request (fails both checks) | Expected |
|---|---|---|---|
| 1 | 413 vs 415 | `POST /v1/goals`, valid token for `P_A1`, `Content-Type: text/plain`, body of 65,537 bytes | `413 payload_too_large` |
| 1b | 413 vs 415 (streaming) | as row 1, but chunked transfer with **no** `Content-Length` (and a variant with `Content-Length: 10`) | `413 payload_too_large` |
| 2 | 415 vs 401 | `POST /v1/goals`, **no** `Authorization`, `Content-Type: text/plain`, body `G` (small) | `415 unsupported_media_type` |
| 3 | 401 vs 403 | `POST /v1/goals`, token for a principal of **suspended** tenant `S` with a **bad signature** (variant: expired), JSON body `G` | `401 unauthenticated`, body identical to the unknown-tenant 401 |
| 4a | 403 vs 429 (tenant status) | token for tenant `S` (valid signature), rate limit for that principal exhausted, body `G` | `403 forbidden` |
| 4b | 403 vs 429 (capability) | token for `P_A0`, rate limit exhausted, body `G` | `403 forbidden` |
| 5a | 429 vs 422 parse | token for `P_A1`, rate limit exhausted, body `G` with `"max_model_spend_minor": 20000.0` | `429 rate_limited` + `Retry-After` |
| 5b | 429 vs 422 parse (spend) | as 5a, but tenant `A` over its daily spend cap instead of the rate limit (S04+) | `429 spend_cap_reached` + `Retry-After` |
| 6a | 422 parse vs 409 | `P_A1` sends `G` with key `K` → `202`. Then `P_A2` (different principal) sends key `K` with `G` but `"max_research_sources": 1e2` | `422 validation_failed`, `details.errors[0].type = "json_non_integer_number"` |
| 6b | 422 parse vs 409 (number rule collision) | `P_A1` sends `G` (`"max_model_spend_minor": 20000`) with `K` → `202`. Then `P_A1` sends `G` with `"max_model_spend_minor": 20000.0` and key `K` | `422 validation_failed` (`json_non_integer_number`), **not** the replayed `202` and not `409` |
| 6c | 422 parse vs 409 | after 6a's first request, `P_A2` sends key `K` with `{"intent":"a","intent":"b"}` (duplicate key) / with `-0` in any number | `422 validation_failed` (`json_duplicate_key` / `json_negative_zero`) |
| 7a | 409 vs 422 validation (fingerprint) | `P_A1` sends `G` with `K` → `202`. Then `P_A1` sends key `K` with `G` plus `"tenant_id": "<B's id>"` (strict I-JSON, fails `GoalCreateV1`) | `409 idempotency_key_conflict` |
| 7b | 409 vs 422 validation (principal) | after 7a's first request, `P_A2` sends key `K` with `G` but `"goal_type": "arrange_meetings"` | `409 idempotency_key_conflict`, body identical to 7a (only `request_id` differs) |

Required non-adjacent properties (keep or add):

| # | Property | Request | Expected |
|---|---|---|---|
| N1 | D-04 property kept | tenant `R` (active) sends `G` with `K` → `202`; `revenueos-seed set-tenant-status <R> suspended`; same principal replays the identical request | `403 forbidden`, never the cached `202` |
| N2 | 413 before 401 | no `Authorization`, `Content-Type: application/json`, 65,537-byte body | `413 payload_too_large` |
| N3 | Validation lists all errors | `P_A1`, fresh key, `G` with `"tenant_id"` added **and** `"success": {"qualified_accounts": -1, …}` | `422 validation_failed` with ≥ 2 entries in `details.errors` |
| N4 | `unsupported_goal_type` wins inside step 8 | fresh key, `G` with `"goal_type": "arrange_meetings"` and `"intent": ""` | `422 unsupported_goal_type`, both errors listed |
| N5 | Edge 413 shape | via the edge proxy, 65,537-byte body | `413`, body validates as `ErrorV1` |

**429 rows (4a, 4b, 5a, 5b).** S01 has no rate limiter or spend enforcement (Q-8 enforcement ships
with S04). Until a **test-only** way to force the limit exists (for example a D-12 fault-injection
switch honoured only with `REVENUEOS_ENV=test`), QA keeps these rows as `xfail(strict=True)` /
BLOCKED with that reason. They must never be reported as PASS.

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
- it also accepts `CanonicalJsonError` (`loc: ["body"]`, `type: "json_duplicate_key"`,
  `"json_non_integer_number"`, `"json_negative_zero"`, `"json_integer_out_of_range"` etc.; the full
  list is `CanonicalJsonReason`) and
  `InvalidIdempotencyKeyError` (`loc: ["header", "idempotency_key"]`).

Examples: `examples/error.validation_failed.json`, `examples/error.unsupported_goal_type.json`.

## 5. Must never appear in an error body

Stack traces, SQL or constraint names, tokens, secrets, raw request bodies or field values,
client-invented key names, `tenant_id`, other tenants' identifiers, or whether an object or an
idempotency key exists in another tenant or for another principal.
