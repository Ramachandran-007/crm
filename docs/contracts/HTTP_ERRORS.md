# HTTP Status ↔ Error Code Mapping (contract v1, package 0.6.0)

Binding source: `docs/decisions/S01-ratified.md` D-01, D-03, D-08, D-09, D-14, D-21, and the later
owner rulings in §8 / §8.2: **Q-70 (Q-8)** (spend caps, `spend_cap_reached`), **Q-71 (Q-9)** (error precedence,
which **replaces the D-04 check order**), **Q-72 (Q-10)** (edge 413) and the **contract-wide number rule**;
and in §8.4: **Q-66 (ADR-Q7)** (405 `method_not_allowed`, owner override), **Q-85 (Q-11)** (no clamping) and
**Q-87 (Q-13)** (calendar windows, `Retry-After`).
From `docs/decisions/S02-ratified.md`: **D-34** (`version_conflict`, `invalid_transition`), **D-43** (order of
the command route), **D-44** (goal id in the fingerprint) and **D-47** (a token that is both agent and person).

Every non-2xx response body is an `ErrorV1` (`schemas/error.v1.json`):

```json
{"code": "not_found", "message": "Goal not found.", "request_id": "req-…", "details": null}
```

The mapping is in `revenueos_contracts.errors.HTTP_STATUS_BY_ERROR_CODE` and
`http_status_for(code)`. Responses use `Content-Type: application/json`. `ErrorV1` is the
ratified error format for v1. It is not RFC 9457 Problem Details, and its correlation field is
`request_id` (REV-19).

## 1. v1 codes (D-03 set + Q-70 (Q-8) `spend_cap_reached` + Q-66 (ADR-Q7) `method_not_allowed` + D-34 `version_conflict` and `invalid_transition`, exactly this set, 15 codes)

| HTTP | `code` | When | Notes / negative cases |
|---|---|---|---|
| 401 | `unauthenticated` | Missing, expired, malformed or unverifiable credentials, a bad signature, **an unknown tenant, or a token that holds `agent` together with a human role** (D-47, on every route) | **One identical body** for all of these causes. It never says that roles are the cause. The reason is logged server-side only (D-04). Never fall back to a default tenant. |
| 403 | `forbidden` | Known but **suspended/closed tenant** (D-04), or the principal lacks the capability (e.g. `goal.create`) **within its own tenant** | Never used for another tenant's object, which is 404. |
| 404 | `not_found` | No route matches the path (step `route`, any method), **or** the object does not exist, **or** belongs to another tenant, **or** is not visible to the principal | Same body and timing class for "missing" and "cross-tenant", so the response cannot be used to enumerate objects. An unknown path is 404 for **every** method, never 405. |
| 405 | `method_not_allowed` | The path matches a route but the route does not serve the method (step `method`), e.g. `PUT /v1/goals`, `DELETE /v1/goals/{id}`, `POST /health/live`, `TRACE /v1/goals` | **`Allow` header required** (`requires_allow_header(code)`): exactly the methods the matched route serves, comma-separated (RFC 9110 §10.2.1, §15.5.6). Fixed message, `details: null`, no `Retry-After`. The body is never read. Q-66 (ADR-Q7) owner override (0.3.1): **replaces the interim `not_found` on 405**. |
| 409 | `idempotency_key_conflict` | `Idempotency-Key` already used in this tenant by a **different principal** **or** with a **different request fingerprint** (D-01) | **One identical body** for both causes, so it cannot be used to test whether a key exists. Same principal + same fingerprint is **not** an error: return `202` with the original `GoalAcceptedV1`. Renamed from S00 `idempotency_conflict`. One key space covers `POST /v1/goals` and the command route. |
| 409 | `version_conflict` | Command route only: `expected_row_version` is not the goal's current `row_version`, higher or lower (D-34) | Also when the goal already has the wanted status. `details: null`. No `Retry-After`: read the goal, decide again, and send a **new** key. |
| 409 | `invalid_transition` | Command route only: the version is current, but the goal's state does not allow the command (D-34; table in `STATE_MACHINES.md`) | `details: null`. The body never says which rule refused; the reason is in the audit record only. The same request will not succeed. |
| 413 | `payload_too_large` | Body larger than the limit: 64 KiB default (`DEFAULT_MAX_BODY_BYTES`, D-21) | Checked **before** JSON parsing. `details: null`. |
| 415 | `unsupported_media_type` | `Content-Type` is not `application/json` on a request with a body | `details: null`. |
| 422 | `validation_failed` | Body not strict I-JSON (`parse_json_strict`: invalid UTF-8, BOM, malformed, duplicate keys, lone surrogates, NaN/±Infinity, **any number token with `.`, `e` or `E`** (`json_non_integer_number`), **`-0`** (`json_negative_zero`), integer outside ±(2^53−1), depth > 32, non-object), body fails `GoalCreateV1` (unknown fields incl. `tenant_id`, bounds, naive deadline, currency ≠ `INR`, pack ≠ `b2b_technology_services@0.1.0`, money not integer paise, `outbound_enabled: true`), malformed or missing `Idempotency-Key`, or a non-UUID path id | `details = {"errors": safe_validation_details(exc)}`: `{loc, type, msg}` only. See §4. |
| 422 | `unsupported_goal_type` | `goal_type` is a string other than `research_accounts` (D-14) | Picked by `error_code_for_validation(exc)`. It wins over other 422 errors in the same body, because that goal cannot be accepted in this release whatever else the client fixes. A non-string or missing `goal_type` is `validation_failed`. |
| 429 | `rate_limited` | Quota or rate limit exceeded | **`Retry-After` required.** |
| 429 | `spend_cap_reached` | A hard spend cap (Q-70 (Q-8)) would be exceeded: per goal ₹500 (`SPEND_CAP_PER_GOAL_MINOR = 50_000`), per tenant per day ₹2,000 (`SPEND_CAP_PER_TENANT_DAY_MINOR = 200_000`) or global per month ₹25,000 (`SPEND_CAP_GLOBAL_MONTH_MINOR = 2_500_000`), all integer paise | **`Retry-After` required.** Returned to **new goals** while a cap is breached; running goals move to `paused_budget` instead (see `STATE_MACHINES.md`). Fails closed. **Enforcement ships with S04** (first provider call): S01 only defines the code. From S04 on, "breached" means that less than one model call (`MODEL_CALL_ESTIMATE_MINOR`, 410 paise) is left in the tenant's day or in the month. `details: null`; the body never says which cap or how much was spent. |
| 500 | `internal_error` | Unexpected server failure | Fixed message, `details: null`, `request_id` only. Never a stack trace. |
| 503 | `dependency_unavailable` | Database or another dependency unavailable, or `lock_timeout` while waiting for a concurrent identical request (D-09) | **`Retry-After` required.** A dependency failure never turns into a false success. |

### `Retry-After` (429, 503)

Responses with a code in `RETRY_AFTER_ERROR_CODES` (`rate_limited`, `spend_cap_reached`,
`dependency_unavailable`; see `requires_retry_after(code)`) MUST carry `Retry-After` as **delta-seconds**, an integer ≥ 1.
Do not use the HTTP-date form. Other codes do not send it.

For `spend_cap_reached` (Q-87 (Q-13), enforced from S04) the value is the number of seconds until the
breached cap's **calendar window resets**, rounded up: `retry_after_seconds(now_utc, tz, period)`
with `tz` = the deployment's configured zone (default `SPEND_WINDOW_TZ = "Asia/Kolkata"`) and
`period` = `day` (tenant-day cap, resets at local midnight) or `month` (global cap, resets on the
1st at local midnight). If both windowed caps are breached, send the **larger** value. The per-goal
cap has no window and never blocks a new goal.

### `Allow` (405)

A response with a code in `ALLOW_HEADER_ERROR_CODES` (`method_not_allowed`; see
`requires_allow_header(code)`) MUST carry `Allow` listing exactly the methods the matched route
serves (for example `Allow: POST` for `/v1/goals`). If the server answers `HEAD` for a `GET`
route (Starlette does), `HEAD` is listed too; the header must match what the server actually
serves. No other code sends `Allow`.

### Client rule for unknown codes (forward compatibility)

A client MUST treat an unknown `code` as a **generic failure for its HTTP status**: 4xx means
the request was not accepted, and 5xx means retry with backoff (honouring `Retry-After` when
present). Because of this rule, **adding a code is a MINOR contract change**, not a v2. A server
MUST NOT emit a code outside `ErrorCode`. `http_status_for` raises on an unknown code.

## 2. Check order (Q-71 (Q-9), binding; replaces the D-04 order; routing prefix 0.3.1)

**First failing check wins. One code per response.** Machine-readable form:
`revenueos_contracts.ERROR_CHECK_ORDER` (a tuple of `ErrorCheck(step, http_status, codes)`).

**404 (route) → 405 (method) → 413 → 415 → 401 → 403 → 429 → 422 (parse/canonical) → 409 (idempotency) → 422 (validation)**

Steps 1–8 below are the owner's Q-71 (Q-9) order, unchanged. Steps R1–R2 (routing) were placed in front of
it by contract 0.3.1 as a restrictive default (ADR question **Q-96 (Q-14)**, §2.6), which the owner
**accepted** in `S01-ratified.md` §8.5: 404 / 405 come before every other check, and the app reads
**no body byte** before routing.

| # | `ERROR_CHECK_ORDER` step | HTTP | Code(s) | What is checked |
|---|---|---|---|---|
| R1 | `route` | 404 | `not_found` | No route template matches the request path (for any method). Decided from the request line only. |
| R2 | `method` | 405 | `method_not_allowed` | The path matches a route, but the route does not serve the method. `Allow` header required. Decided from the request line only. |
| 1 | `body_size` | 413 | `payload_too_large` | Body > 64 KiB (`DEFAULT_MAX_BODY_BYTES`, D-21), counted **while streaming**, never from `Content-Length` alone. Never buffered unbounded. |
| 2 | `content_type` | 415 | `unsupported_media_type` | `Content-Type` is not `application/json` on a request with a body. |
| 3 | `authn` | 401 | `unauthenticated` | Missing/expired/malformed token, bad signature, unknown tenant, `agent` together with a human role (D-47) (one identical body; reason logged server-side only). |
| 4 | `tenant_status_and_capability` | 403 | `forbidden` | Suspended/closed tenant first, then the capability (e.g. `goal.create`) within the own tenant. |
| 5 | `rate_and_spend` | 429 | `rate_limited`, `spend_cap_reached` | Rate limit first, then the Q-70 (Q-8) spend caps (new goals only). Both send `Retry-After`. |
| 6 | `parse_canonical` | 422 | `validation_failed` | `parse_json_strict(raw)` (I-JSON + **number rule**), then `validate_idempotency_key(header)`. `details.errors` has the one failing reason (`loc: ["body"]` or `["header","idempotency_key"]`). |
| 7 | `idempotency` | 409 | `idempotency_key_conflict` | **Read-only** lookup of `(tenant_id, idempotency_key)`: other principal **or** other `request_fingerprint` → 409 (one identical body). Same principal + same fingerprint → replay the stored `202` (not an error; stop here). |
| 8 | `validation` | 422 | `validation_failed`, `unsupported_goal_type` | `GoalCreateV1.model_validate(body)`, path ids, `check_deadline_window`. **All** field errors are listed in `details.errors[]` (`safe_validation_details`); the code is `error_code_for_validation(exc)` (`unsupported_goal_type` wins over `validation_failed`). |

After step 8 the resource step runs: `404 not_found` (missing or other tenant, the same body as an
unknown route), or the write.
`500 internal_error` / `503 dependency_unavailable` can occur at any step that touches a
dependency and are not part of the precedence order.

### 2.1 D-04 amendment (owner ruling §8.2)

D-04's order (*authn → tenant status → capability → body limit/parse → validation → idempotency
lookup → resource*) is **replaced** by the Q-71 (Q-9) order above. Differences:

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

Routing first (`GET` and, where served, `HEAD`; any other method → `405` + `Allow`). No body, so
steps 1–2 and 6–7 do not apply: `401` → `403` (tenant status, capability) → `429` → malformed id
`422` → `404` (missing or other tenant) → `200 GoalReadV1`. A goal owned by another tenant is `404`,
never `403`. The route template matches any single path segment, so a malformed id is the `422` of
the validation step, not a routing `404`.

### 2.3a `POST /v1/goals/{goal_id}/commands` (0.4.0; D-43, D-34)

Machine-readable form: `revenueos_contracts.COMMAND_CHECK_ORDER`. It is **built from**
`ERROR_CHECK_ORDER`: the same steps in the same order, with four steps inserted (bold). The order of
every other route is unchanged.

| # | Step | HTTP | Code | On this route |
|---|---|---|---|---|
| R1, R2, 1–3 | `route` … `authn` | 404, 405, 413, 415, 401 | as in §2 | `Allow: POST` |
| 4 | `tenant_status_and_capability` | 403 | `forbidden` | tenant not active; then the only known role is `agent`; then no role that may send any command |
| 5 | `rate_and_spend` | 429 | `rate_limited` | never `spend_cap_reached`, which is for new goals |
| 6 | `parse_canonical` | 422 | `validation_failed` | body, then `Idempotency-Key` |
| 6a | **`command_authorization`** | 403 | `forbidden` | this principal may not send **this** command (resume by a supervisor or by security compliance) |
| 7 | `idempotency` | 409 | `idempotency_key_conflict` | or replay of the stored `200` |
| 8 | `validation` | 422 | `validation_failed` | path id and `GoalCommandV1`, all errors listed |
| 9 | **`resource`** | 404 | `not_found` | unknown goal or another tenant's goal, one identical body |
| 10 | **`row_version`** | 409 | `version_conflict` | before `transition`: the caller judged a state that is gone |
| 11 | **`transition`** | 409 | `invalid_transition` | `decide_goal_command(...)` refuses |

- **Fingerprint:** `request_fingerprint("POST", "/v1/goals/{goal_id}/commands", body, {"goal_id": id})`.
  The goal id is part of it, in any letter case. Without it the function raises `ValueError`. If the path
  id is not a UUID, a key that is found is answered `409` **without** computing a fingerprint.
- **Compare before parsing.** Compare principal and fingerprint before the stored answer is parsed, on
  both routes: a key can hold the answer of the other route.
- **A refused command never reserves its key.** Only a `200` (applied or no change) is stored.
- **Every refusal from step 4 on is audited** (`AuditRecordV1`, D-36). `REFUSAL_CHECK_STEPS` and
  `REFUSAL_ERROR_CODES` give the step and the code for each reason. If the audit write fails, the
  answer is `503 dependency_unavailable`.

### 2.3b `GET /v1/goals/{goal_id}/events` (0.4.0)

`404` route → `405` (`Allow: GET`, plus `HEAD` where served) → `401` → `403` (tenant status, then
capability) → `429` → `422` (path id, `limit`, `cursor`, all errors listed) → `404` goal → `422` (cursor
beyond the goal's last event) → `200 GoalEventPageV1`.

Every bad cursor gives one and the same `422` entry, `loc: ["query", "cursor"]`: wrong characters or
length, not decodable, unknown format version, another spelling, made for another goal, or beyond the
end. The value is never repeated. Parse the query with `parse_goal_events_query(pairs, goal_id=…)`; for
the last case pass `InvalidEventCursorError()` to `safe_validation_details`.

### 2.4 Edge 413 (Q-72 (Q-10))

- The infrastructure edge (reverse proxy) MAY reject an oversized body before the app. When it
  does, it MUST return the **`ErrorV1` shape** (`{"code":"payload_too_large","message":…,
  "request_id":…,"details":null}`, `Content-Type: application/json`), not a proxy HTML page.
- The edge counts bytes **as they stream** (chunked or not). It never trusts `Content-Length`
  alone: a short `Content-Length` with a longer body, or no `Content-Length`, must still be cut at
  64 KiB + 1.
- The app **keeps its own 64 KiB check** (step 1), with the same streaming rule, counting the bytes
  **actually read**, never the `Content-Length` value (§8.4). Removing either layer is a
  security-review item.
- **Interaction with routing (Q-96 (Q-14)).** The edge limit applies to every path, before the app routes.
  Through the edge, an oversized body sent to an unknown path or an unserved method may therefore get
  the edge's `413` instead of the app's `404` / `405`. Both refuse without the app reading the body,
  so both are acceptable at the edge. Tests that target the **app directly** assert `404` / `405`
  (rows R-a…R-d below); tests through the edge accept `413` or the routing code.

### 2.5 Adjacent-pair test matrix (QA implements; one test per row)

Fixtures: synthetic tenants from `revenueos-seed` (`A`, `B` active; `S` suspended; `R` active,
used for suspension-replay). `P_A1`, `P_A2` are two principals of tenant `A` with `goal.create`;
`P_A0` is a principal of `A` **without** `goal.create`. `G` is a valid `GoalCreateV1` body
(e.g. `examples/goal_create.valid.json`), `K` a fresh valid `Idempotency-Key`. Each request below
fails **both** checks of its pair; the expected code is the earlier step's code. Every test also
asserts the response is a valid `ErrorV1` with exactly that one code.

| # | Pair | Concrete request (fails both checks) | Expected |
|---|---|---|---|
| R-a | 404 vs 405 | `DELETE /v1/nope` (unknown path, any method), no `Authorization` | `404 not_found`, no `Allow` header |
| R-b | 405 vs 413 | `POST /v1/goals/{any uuid}` (GET-only route), no `Authorization`, `Content-Type: text/plain`, body of 65,537 bytes (also chunked with no `Content-Length`) | `405 method_not_allowed`, `Allow` lists the served methods; the app reads no body bytes |
| R-c | 404 vs 413 | `POST /v1/unknown`, 65,537-byte body, no `Authorization` | `404 not_found` |
| R-d | 405 vs 401 / 403 | `PUT /v1/goals` with (i) no `Authorization`, (ii) a token for suspended tenant `S` | `405 method_not_allowed` + `Allow: POST` in both cases |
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

Rows R-a…R-d test the 0.3.1 routing prefix **against the app directly** (not through the edge; see
§2.4). Each 405 test also asserts the `Allow` header and that the body is a valid `ErrorV1` with
`details: null`.

Required non-adjacent properties (keep or add):

| # | Property | Request | Expected |
|---|---|---|---|
| N1 | D-04 property kept | tenant `R` (active) sends `G` with `K` → `202`; `revenueos-seed set-tenant-status <R> suspended`; same principal replays the identical request | `403 forbidden`, never the cached `202` |
| N2 | 413 before 401 | no `Authorization`, `Content-Type: application/json`, 65,537-byte body | `413 payload_too_large` |
| N3 | Validation lists all errors | `P_A1`, fresh key, `G` with `"tenant_id"` added **and** `"success": {"qualified_accounts": -1, …}` | `422 validation_failed` with ≥ 2 entries in `details.errors` |
| N4 | `unsupported_goal_type` wins inside step 8 | fresh key, `G` with `"goal_type": "arrange_meetings"` and `"intent": ""` | `422 unsupported_goal_type`, both errors listed |
| N5 | Edge 413 shape | via the edge proxy, 65,537-byte body | `413`, body validates as `ErrorV1` |

**N5 in S01 (owner ruling Q-98 (SRQ-1), `S01-ratified.md` §8.5).** S01 has no edge. N5 is a **named
exclusion for S01 only**: its exact test ID(s) are listed in a gate configuration file and reported
as **EXCLUDED, never as passed**. Compensating control: the app's own byte-counted 64 KiB limit
(step 1, rows 1/1b, S01-SEC-79). The exclusion **expires at the first non-local deployment or at
G5, whichever comes first**. Every other BLOCKED check still fails in gate mode (SR-06).

**429 rows (4a, 4b, 5a, 5b).** S01 has no rate limiter or spend enforcement (Q-70 (Q-8) enforcement ships
with S04). Until a **test-only** way to force the limit exists (for example a D-12 fault-injection
switch honoured only with `REVENUEOS_ENV=test`), QA keeps these rows as `xfail(strict=True)` /
BLOCKED with that reason. They must never be reported as PASS.

### 2.6 ADR question Q-96 (Q-14): where routing sits (accepted by the owner, §8.5)

The record's Q-71 (Q-9) order starts at 413 and says nothing about routing; Q-66 (ADR-Q7) adds the 405 code but no
position. Contract 0.3.1 applies the restrictive default: **route (404) → method (405) → the Q-71
order**. Reasons:

- an unknown path or an unserved method is refused **without reading, buffering or parsing any body
  byte**, without authenticating and without touching tenant state, which is the smallest amount of
  work for a request no handler will serve (every ASGI router behaves this way, so the app cannot
  cheaply do otherwise);
- the route set and each route's methods are public (this contract), like the 413/415 limits that
  §8.1(2) already exposes to unauthenticated callers; the 404 body is identical for every unknown
  path, so nothing tenant-related leaks.

**Owner ruling (§8.5): accepted.** 404 / 405 come before every other check, and the app reads no
body byte before routing. Through the edge an oversized request to an unknown route may still get the
edge's `413` first (§2.4, Q-72 (Q-10)); the edge case itself is the S01 named exclusion Q-98 (SRQ-1) (§8.5).

## 3. Fixed bodies that must be identical

| Situation | Body rule |
|---|---|
| Unknown tenant vs bad signature vs expired token vs `agent` with a human role (D-47) | Same `code`, `message` and `details: null`. Only `request_id` differs. |
| 409 for principal mismatch vs fingerprint mismatch | Same `code`, `message` and `details: null`. Only `request_id` differs. |
| 404 for missing vs cross-tenant vs unknown route | Same `code`, `message` and `details: null`. Only `request_id` differs. |
| 403 on the command route, for a goal that exists vs one that does not | Same `code`, `message` and `details: null`. Only `request_id` differs. Decided before the goal is looked up. |
| 405 for every route and method | Same `code`, `message` and `details: null`. Only `request_id` and `Allow` differ. |

## 4. 422 `details` (REV-08)

`hide_input_in_errors=True` does **not** protect `exc.errors()` / `exc.json()`, which still
contain the rejected input. The API MUST build 422 details **only** with
`safe_validation_details(exc, location="body"|"path"|"query")`. It returns
`[{"loc": [...], "type": "...", "msg": "..."}]`:

- no `input`, no `ctx`, no `url`;
- `loc` starts with `body`, `path`, `query` or `header`. A segment is echoed only if it is a
  list index or a field name declared by a contract. A key the client invented becomes `"*"`. For
  `GoalCommandV1` and the query string of `GET …/events` only that request's own field names are
  echoed, so an unknown `tenant_id` or `status` becomes `"*"` there too;
- a `msg` that contains any part of the rejected input is replaced by `"Invalid value."`;
- at most 50 entries (`MAX_VALIDATION_DETAILS`);
- it also accepts `CanonicalJsonError` (`loc: ["body"]`, `type: "json_duplicate_key"`,
  `"json_non_integer_number"`, `"json_negative_zero"`, `"json_integer_out_of_range"` etc.; the full
  list is `CanonicalJsonReason`) and
  `InvalidIdempotencyKeyError` (`loc: ["header", "idempotency_key"]`), and from 0.4.0
  `InvalidEventCursorError` (`loc: ["query", "cursor"]`).

Examples: `examples/error.validation_failed.json`, `examples/error.unsupported_goal_type.json`.

## 5. Must never appear in an error body

Stack traces, SQL or constraint names, tokens, secrets, raw request bodies or field values,
client-invented key names, `tenant_id`, other tenants' identifiers, or whether an object or an
idempotency key exists in another tenant or for another principal.
