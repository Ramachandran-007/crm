# API design: goal intake, commands and events (`apps/api`, package `revenueos_api`)

**S02 (ticket S02-T4, 2026-12-25): implemented, unreviewed, not merged.** Added: the command route
and the event read (§3.1 to §3.3), the ledger and audit writes (§4.1, §4.2), D-47 in token
verification (§3 step 3), start-up check 2a (§5) and four fault points (§7.1). It needs contracts
0.4.0 and schema 0003. Sources: `S02_COMMAND_CONTRACT.md`, `S02_DB_RELAY_DESIGN.md`, D-26 to D-51.
S01 answers do not change, except that a token with `agent` and a human role now gets 401 (D-47).

**S03 (work package T3, 2026-12-26): implemented, unreviewed, not merged.** Now contracts 0.5.0 and schema
0004. Changed: resume of a real goal (§1, D-55), the shared writer of goal state in
`revenueos_persistence.goal_writes`, readiness (§1, §5) and the monitor string (§5 check 2a). Source:
`S03_WORKFLOW_DESIGN.md`.

**S04 (work package A7, 2026-12-27): implemented, unreviewed, not merged.** Now contracts 0.6.0 and schema
0005. New: 429 `spend_cap_reached` for new goals while a spend window is closed (§3 step 5, §3.5), resume from
`paused_budget` (§4.1), the roles of the person stored with the goal (§4), the new system events in the event
list (§3.2), the agent's string in start-up check 2a (§5). The windows and sums come from `revenueos_usage`; the API
reads the counters and never writes one. Source: `S04_PLANNER_DESIGN.md` §7.3, §10 to §12; D-61, D-63, D-64, D-68.

The status of the S01 part, as written in S01:

Status: **implemented, unreviewed** (Backend Agent, S01 step 3 of `docs/decisions/S01-ratified.md`
§8.3; tickets ROS-002, ROS-003, ROS-005, ROS-006, ROS-007), plus the §8.4 follow-ups that fall to
the API: SR-08 (`token_config` refusal), SR-09 (one guard call), SR-05 (FI-001 → 503), Q-66 (ADR-Q7)
(405 `method_not_allowed`), the Q-90 (BE-Q1) forced-429 hook and the Q-71 (Q-9) byte-count condition; and the
API items of the owner's fourth ruling set (§8.5): the Q-99 (SRQ-2) test-only 500 fault point (§7.1),
the `spend_window_tz` startup refusal ("tzdata", §5 check 6) and NFKC in the SR-08 comparison
(Q-101 (SRQ-4) / SR-18, §5 check 5). It must not merge before the A-07 gate passes and the Security
Reviewer (never the implementer) has reviewed it.

Binding sources: `docs/decisions/S01-ratified.md` (D-01, D-05, D-08 to D-12, §1.1, D-14, D-21 to
D-23, §5.1, §8 table, §8.2, §8.4, §8.5), `docs/contracts/HTTP_ERRORS.md` (§2 order, §2.2 walk-through, §2.5
adjacent pairs, R1/R2 routing steps), `packages/contracts` v0.3.2, `packages/persistence` and
`docs/architecture/A07_RLS_DESIGN.md`, `docs/security/S01_SECURITY_TEST_LIST.md` (§2.1, §3.5).

## 1. Scope

| Route | Purpose |
|---|---|
| `POST /v1/goals` | Accept a `GoalCreateV1` and answer `202 GoalAcceptedV1`. One transaction writes `goal_requests`, `goals`, `domain_events` and `outbox_events` (D-51). |
| `POST /v1/goals/{goal_id}/commands` | S02. Pause, resume or cancel: `200 GoalCommandResultV1`. From S03 a goal that was paused in `accepted` or `planning` can be resumed to that state (D-55; it replaces the limit of D-45). Who may resume does not change (D-35). From S04 also from `paused_budget`, if the budget allows it (D-63). |
| `GET /v1/goals/{goal_id}/events` | S02. `200 GoalEventPageV1`: the goal's events, oldest first, from `domain_events`. |
| `GET /v1/goals/{goal_id}` | `200 GoalReadV1`, scoped to the caller's tenant. |
| `GET /health/live` | `{"status":"live"}`. The process is up; no DB access. |
| `GET /health/ready` | `{"status":"ready"}` if PostgreSQL answers and `alembic_version` holds one revision that the code supports (`0005` in S04); `503 dependency_unavailable` + `Retry-After` otherwise. Temporal is not part of it. |

Any other path returns 404 `not_found` as an ErrorV1, for **every** method (never 405). A known
path with a method it does not serve returns **405 `method_not_allowed`** (contracts 0.3.1, Q-66 (ADR-Q7)
owner override) with an `Allow` header listing exactly the served methods (`POST` for `/v1/goals`
and the command route, `GET` for the other routes; `HEAD` is not served, so it is not listed), `details: null` and no
`Retry-After`. `/docs`, `/redoc` and `/openapi.json` are disabled, and trailing-slash redirects are
off.

The API has no external effect of any kind. It writes each event twice in the same transaction: the
permanent `domain_events` row and the `outbox_events` delivery row (D-30). Delivery is the relay's job. Any future external effect goes through the policy/tool gateway (AGENTS.md).

## 2. Module map (framework-free core, thin HTTP edge)

| Module | Responsibility | Imports FastAPI? |
|---|---|---|
| `cli.py` | `revenueos-api` console script (H-SEC-1). Takes no arguments. Refuses with one stderr line and an exit code. | no |
| `bootstrap.py` | `build_runtime(env)`: config + key → `assert_profile_safety()` (once; it builds the engine through a factory) → verifier → store. Runs before the port is bound. | no |
| `profile_safety.py` | `assert_profile_safety()` (§1.1 + Q-65 (ADR-Q6) + §8.2 + SR-08 + §8.5 tzdata), eight checks in a fixed order, including the DB startup wait. The only guard sequence (SR-09). | no |
| `spend_window.py` | `REVENUEOS_SPEND_WINDOW_TZ` resolution (unset ⇒ default, empty stays empty); the zone is loaded by `revenueos_contracts.load_spend_window_zone` (contracts 0.3.2, pinned `tzdata` only; §5 check 6). | no |
| `config.py` | `Settings.from_env`. The API reads exactly one DSN, `REVENUEOS_APP_DATABASE_URL`. | no |
| `keys.py` | Ed25519 public-key loader (PEM LF/CRLF, DER, JWK without `d`, raw 32 bytes). Fingerprint = sha256 of the raw public key. | no |
| `tokens.py` | `verify_synthetic_token(token, *, now)` (H-SEC-7) and `principal_from_authorization`. | no |
| `capabilities.py` | CAPABILITY_POLICY §4.1 role → capability matrix; human and agent role lists (D-47); who may send which command (D-35, D-43). | no |
| `audit.py` | `CommandAttempt` (what is known about a command request, step by step) and the `AuditRecordV1` built from it. | no |
| `metrics.py` | Two in-process counters, each increment written as a JSON log record (`event: metric.<name>`, `count`, `total`). There is no metrics backend yet. | no |
| `http_checks.py` | Pure step functions for 413, 415, 422-parse, Idempotency-Key, 422-validation, path id and event query. | no |
| `store.py` | `GoalStore`: tenant status, read-only idempotency lookup, D-09 transaction, goal read; the command transaction, the refusal record and the event read. The only writer of events and of `row_version`. | no |
| `errors.py` | `ApiError`, ErrorV1 bodies, `Retry-After` / `WWW-Authenticate` headers. | no |
| `jsonlog.py` | JSON lines logging with an allow-listed field set (H-SEC-9). | no |
| `app.py` | FastAPI routes and middleware. Runs the steps in `ERROR_CHECK_ORDER`. | yes |
| `fault_inject.py` | TEST-ONLY fault hook (H-SEC-8): FI-001 DB fault, the Q-90 (BE-Q1) forced 429s and the Q-99 (SRQ-2) unhandled exception (§7.1). Imported only when `REVENUEOS_ENV=test` and `REVENUEOS_FAULT_INJECT` is set. | no |
| `dev/` | Committed synthetic TEST-ONLY Ed25519 key pair and the `revenueos-dev-token` CLI (local/test only). The private key is excluded from the wheel and sdist. | no |

## 3. `POST /v1/goals`: check order (routing + Q-71 (Q-9), `revenueos_contracts.ERROR_CHECK_ORDER`)

The first failing step answers, with exactly one code per response. HTTP_ERRORS.md §2.2 is the
walk-through and §2.5 is the adjacent-pair matrix (rows R-a…R-d for routing).

| # | Step | Status / code | Implementation |
|---|---|---|---|
| R1 | route | 404 `not_found` | Starlette router, from the request line only. Any method on an unknown path. |
| R2 | method | 405 `method_not_allowed` + `Allow` | Starlette router (`Match.PARTIAL`), from the request line only: **no body byte is read** (unit test drives the ASGI app and asserts `receive` is never called), no auth, no tenant state, no DB. So an oversized, wrongly typed, unauthenticated `PUT /v1/goals` is 405, not 413/415/401 (restrictive default; ADR question Q-96 (Q-14) in HTTP_ERRORS §2.6). |
| 1 | body_size | 413 `payload_too_large` | Bytes are counted **while streaming**: `read_body_capped` sums the lengths of the chunks it actually receives and stops with 413 at the chunk that takes the total past 65,536 (`DEFAULT_MAX_BODY_BYTES` = 64 KiB, D-21). A declared `Content-Length` above the limit is only a fast path; a declared length that is **smaller** than the body (or absent, chunked) cannot bypass the cap, because the declared value is never used as the count. This is the §8.4 condition for deferring the lying-`Content-Length` HTTP/1.1 case to the edge (Q-89 (BE-Q2)); unit tests feed the ASGI app `Content-Length: 10` / `0` / `65536` / none with 81,920 bytes → 413. No DB access, no auth. |
| 2 | content_type | 415 `unsupported_media_type` | Exactly one `Content-Type`, equal to `application/json` with at most `charset=utf-8`. Any `Content-Encoding` other than `identity` is refused. |
| 3 | authn | 401 `unauthenticated` + `WWW-Authenticate: Bearer realm="revenueos"` | Exactly one `Authorization: Bearer <jws>` header. EdDSA only, pinned `kid`/`iss`/`aud`, strict header `{alg,typ,kid}`, signature checked before claims are parsed. Skew ≤ 60 s, lifetime ≤ 900 s (D-11). An **unknown tenant** (tenant status lookup returns no row) gets the same 401 body and headers as a bad signature; the reason (`auth_reason`) goes only to the log. The last check of the token, on every route (D-47): `agent` together with a human role is the same 401, `auth_reason` `agent_with_human_role`, before any database read. |
| 4 | tenant_status_and_capability | 403 `forbidden` | The tenant status is read from the DB **on every request**, with no cache (H-SEC-4, Q-69 (ADR-Q10)). Anything other than `active` → 403. Then `goal.create` (`business_owner`, `enterprise_supervisor`). This runs before any idempotency lookup, so a suspended tenant can never replay a cached 202 (the D-04 property, S01-SEC-37). |
| 5 | rate_and_spend | 429 `rate_limited` / `spend_cap_reached` + `Retry-After` | `spend_cap_reached`: §3.5 (S04). There is no rate limiter yet. In the test profile only, `REVENUEOS_FAULT_INJECT=rate_limited` / `spend_cap_reached` forces this step (§7.1, Q-90 (BE-Q1), approved with conditions). |
| 6 | parse_canonical | 422 `validation_failed` | `parse_json_strict`: UTF-8, no BOM, no duplicate keys, an object at the top level. Number rule (§8.2): integers only, within ±(2^53−1); `.`, `e`, `E` and `-0` are refused. Then `Idempotency-Key`: exactly one header, contract syntax. |
| 7 | idempotency | 409 `idempotency_key_conflict` | Read-only `SELECT` on `(tenant_id, idempotency_key)`, with nothing written. Same principal **and** same fingerprint → the stored 202 is returned byte-for-byte. A different principal **or** a different fingerprint → one identical 409 (D-01). Fingerprint = `request_fingerprint("POST", "/v1/goals", body)` over the JCS form (RFC 8785). |
| 8 | validation | 422 `validation_failed` / `unsupported_goal_type` | `GoalCreateV1` plus `check_deadline_window`. All errors are reported through `safe_validation_details` (values never echoed), and the code comes from `error_code_for_validation`. `outbound_enabled: true` → 422. |
| 9 | write | 202 / 409 / 503 | The D-09 transaction (§4). |

`GET /v1/goals/{id}`: 401 → 403 (tenant status, then `goal.read`: also `security_compliance`) →
429 (reserved) → 422 (malformed id, value not echoed) → 404 (absent **or** another tenant's goal,
same body) → 200.

### 3.1 `POST /v1/goals/{goal_id}/commands` (S02)

The order is `revenueos_contracts.COMMAND_CHECK_ORDER` (S02_COMMAND_CONTRACT.md §4.2). Steps R1 to 3
are those of the table above. "Reason" is the `refusal_reason` of the audit record.

| # | Status / code | Reason and implementation |
|---|---|---|
| 4 | 403 `forbidden` | `tenant_not_active`, then `agent_not_permitted`, then `capability_missing` (`goal.command`). The body has been read as bytes but not parsed. |
| 5 | 429 `rate_limited` | `rate_limited`, only by the test hook. `spend_cap_reached` is for new goals and never applies here. |
| 6 | 422 `validation_failed` | `body_invalid` (strict JSON), then `idempotency_key_invalid`. |
| 6a | 403 `forbidden` | Only if `command` is exactly the string `resume`: `step_up_unavailable` for any token that holds `enterprise_supervisor`, then `command_not_permitted`. Before the lookup, so no stored answer can leak. |
| 7 | 200 replay, or 409 | `idempotency_key_conflict`. The goal id is part of the fingerprint (D-44). If the path id is not a UUID and the key exists, 409 without computing a fingerprint. |
| 8 | 422 `validation_failed` | `validation_failed`: path id **and** body, all errors in one list, path first. |
| 9 to 11 | 404, 409 `version_conflict`, 409 `invalid_transition` | Decided in the transaction (§4.1) by `revenueos_contracts.decide_goal_command`. |

**Refusals.** Every refusal from step 4 on is one exception type. Its audit record is written in its own
transaction before the answer is sent (§4.2). 401, 500, 503 and replays have no audit record: the
access log shows them. If the decision carries an alert (corrupt stored status), a log record
`event: goal_command_alert` is written whatever the outcome was.

**Log.** `outcome` is `applied`, `no_change`, `replayed` or `replayed_race`; a refusal has `reason`.
`goal_id` is logged only after a success or in an alert. The key appears only as a hash prefix, as in S01.

### 3.2 `GET /v1/goals/{goal_id}/events` (S02)

401 → 403 (tenant status, then `goal.events.read`: owner, supervisor, security) → 429 (reserved) →
422 (path id, `limit`, `cursor`, unknown or repeated parameters, all listed) → 404 → 422 (the cursor
position is after the goal's last event; the same body as any other bad cursor) → 200. The 404 comes
before the last 422, so a forged position says nothing about another tenant's goal.

From S04 the list also shows these system events, with both states and the reason, as for every other change. No cap,
amount, plan or text of a model.

| Event | Change | Reasons |
|---|---|---|
| `goal.plan_accepted` | `planning` → `running` | `plan_accepted` |
| `goal.blocked` | `planning` or `running` → `blocked` | `clarification_needed`, `plan_not_usable`, `model_not_available`, `context_too_large`, `task_not_done` |
| `goal.budget_paused` | `planning` or `running` → `paused_budget` | `budget_not_available`, `cost_overrun` |
| `goal.budget_expired` | `paused_budget` → `cancelled` | `budget_pause_expired` |

`budget_not_available` means "used up, or not known at the moment" (SR-146) and does not say which limit it was. It is not
the error code `spend_cap_reached`, which stays the 429 for a new goal. This list is also how an owner learns of a budget
pause: no message is sent.

### 3.3 Reading stored events

`read_events` is a consumer (D-29): it reads rows through `parse_event_for_consumer`. An unknown payload
field is dropped and counted (`event_payload_fields_dropped`, with the event type and the number, never
the name). A row that the contract refuses is a 500, not a page with a hole.

### 3.4 Every response

Every response carries `x-request-id` (`req-` + 32 hex, equal to `ErrorV1.request_id`),
`cache-control: no-store` and `x-content-type-options: nosniff`, and no `server` header.
An unhandled exception becomes `500 internal_error` with `details: null` and the fixed message
`Internal error.`; no traceback, SQL, file path or exception text reaches the body or a header.
The error log line (`event: request_exception`) carries only `exc_type` (the class name) and
`stack` (up to six `file-basename:line:function` frames); the access line carries
`error_code: internal_error`, `reason: unhandled_exception` and `exc_type`. The exception message
is never logged (it could hold SQL parameters). Q-99 (SRQ-2) forces this path in the test profile (§7.1).

### 3.5 A closed spend window (S04; D-64, S04_PLANNER_DESIGN.md §10)

`POST /v1/goals` only, after 403 and before the body is parsed. `GoalStore.closed_spend_window` reads the tenant's day row
and the month row in one read-only tenant transaction, through `revenueos_usage.window_closed`.

| Situation | Answer |
|---|---|
| At least 410 paise (one model call) left in both windows | Go on. Nothing is reserved here |
| Less in one of them | 429 `spend_cap_reached`, `details: null`, `Retry-After` = whole seconds, rounded up, until that window ends on database time |
| Less in both | The same, with the later end |
| The counters cannot be read, for any reason | 503 `dependency_unavailable`, `Retry-After: 2`. No goal is accepted without the check |
| A process with another time zone holds the day or the month (SR-146) | The same 503, whatever its row says: how much is used is then not known. Log: `reason: spend_check_failed`, `exc_type: SpendWindowConflictError` |

* The replay of an accepted goal gets the 429 too, because the key is looked up later. When the window is open again, it
  gets its stored answer.
* The answer does not say which window it was. Only the log line does: `reason: spend_cap_reached` and `limit_kind`
  (`tenant_day` or `global_month`), never an amount. A client can still guess the month from a long `Retry-After`.
* It is a check, not a reservation: several goals can be accepted on the last 410 paise. `reserve` decides for each call,
  and a goal without budget then goes to `paused_budget`.
* **The API and the activity worker must have the same `REVENUEOS_SPEND_WINDOW_TZ`.** Nothing compares the
  two settings at start-up, but the first zone that books in a day or a month holds it (unique indexes of migration 0005).
  The API then answers 503 to new goals and to a resume from `paused_budget` until that window ends or the setting is
  corrected. At the start of a month two zones can still count apart for up to 26 hours (S04_PLANNER_DESIGN.md §16).
* No route changes a cap (D-68). `test_spend_unit.py` holds the exact list of routes, so a new one fails until someone has
  looked at it.
* Commands and reads are never stopped by a closed window.

## 4. Transaction (D-09, ROS-006/007)

Everything runs inside `revenueos_persistence.tenant_transaction(engine, principal.tenant_id)`,
which sets transaction-local `app.tenant_id` (D-05, FORCE RLS). The tenant id comes only from the
verified token (A-01); body, header and query values are ignored or rejected.

```
-- connection option: -c lock_timeout=REVENUEOS_DB_LOCK_TIMEOUT_MS (create_app_engine)
BEGIN; set_config('app.tenant_id', …, true)
  SELECT status FROM tenants WHERE id = :tenant            -- re-check (suspension between 4 and 9)
  INSERT INTO goal_requests (…) VALUES (…)
    ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id
  if no row:  SELECT winner → same principal+fingerprint ? winner's 202 : 409   (race loser)
  else:       INSERT INTO goals (…)                          -- goal_spec without intent; requested_roles (S04)
              [test only: fault point after_goal_insert → simulated DB fault → rollback → 503]
              INSERT INTO domain_events (…)                  -- goal.created EventEnvelopeV1 (S02, D-51)
              INSERT INTO outbox_events (…)                  -- the same values (FK to the ledger row)
COMMIT                                                       -- deferred FK goal_requests→goals
```

* **Compare first, then parse (M1).** Both POST routes share one key space, so a key can hold the
  answer of the other route. Principal and fingerprint are compared before the stored answer is parsed.
  Anything that is not the same request is the one 409.
* `goal.created` keeps `occurred_at_utc` from this host's clock, as in S01 (S02_COMMAND_CONTRACT.md §5.3
  describes it so). Command events and audit records use the database's `now()`.
* `goal_requests` stores `principal_id`, `request_fingerprint`, `response_status` (202) and
  `response_summary` (the `GoalAcceptedV1` ids). It never stores the request body.
  `expires_at = created_at + 7 days` comes from the column defaults and the CHECK (D-23).
* `requested_roles` (S04) holds the known role names of the token, sorted; unknown names are dropped. It is always an array:
  NULL means a goal from before S04. The database also accepts an empty array. It means "no role, nothing allowed", and
  the policy package reads it so. The API cannot write one today, because `goal.create` needs a known role.
  The app role may insert the column and has no right to update it. A replay does not change it.
* The outbox payload is `GoalCreatedPayloadV1`, without `intent` or target details. The envelope
  has `actor_type=human` and `trace_id = request_id`.
* `policy_version` is the constant `policy@0.0.0-s01` (Q-24).
* The concurrent same-key race: the loser blocks on the winner's uncommitted row. After COMMIT it
  sees the winner and returns the winner's 202, or 409. If the winner's row is not visible after a
  conflict (only possible with a purge), it retries twice and then returns 503.
* DB failures map to 503 `dependency_unavailable` + `Retry-After: 2`:
  * `55P03` lock_timeout;
  * `57014` statement cancel;
  * `40001` / `40P01` serialization or deadlock;
  * `57P0x` admin shutdown;
  * `53300` too many connections;
  * `08xxx` connection errors;
  * pool timeout and disconnects.
  No other DB error maps to 503; it becomes a 500. No external effect happens before COMMIT
  (there is none at all in S01).
* **FI-001 (SR-05).** The test-only fault point `after_goal_insert` raises `InjectedFault`, a
  `DependencyUnavailable` (reason `injected_db_fault`), **inside** the transaction after the
  `goal_requests` and `goals` inserts and before the `outbox_events` insert. `tenant_transaction`
  rolls back, so nothing is committed (no goal, request or outbox row, and the key is not
  reserved), and the response is exactly **503 `dependency_unavailable` + `Retry-After: 2`**,
  `details: null`, identical to a real DB outage at that point. The access log line carries
  `reason: "injected_db_fault"` so evidence can show the 503 was forced.

### 4.1 Command transaction (S02)

One tenant transaction, READ COMMITTED (`GoalStore.execute_command`):

```
BEGIN; set_config('app.tenant_id', …, true)
  SELECT status FROM tenants                                  -- suspended since step 4 → 403
  SELECT status, row_version, interrupted_status, status_entered_at, now() FROM goals
                                                              -- resume only: FOR UPDATE (S04)
  SELECT … FROM goal_requests WHERE key                       -- found: replay or 409
  resume from paused_budget only: usage.remaining(…)          -- S04; cannot be read → 503
  no goal → 404;  decide_goal_command(…) → refused: roll back, then §4.2
  INSERT INTO goal_requests (… 200 …) ON CONFLICT DO NOTHING RETURNING id
    if no row: SELECT winner → replay or 409
  applied only:
    UPDATE goals SET … WHERE tenant_id, id, status = <read>, row_version = <read>
      0 rows → read the goal again → version_conflict         -- never a retry
    INSERT INTO domain_events; INSERT INTO outbox_events      -- same values
  INSERT INTO audit_log                                       -- applied or no_change; no RETURNING (M7)
COMMIT
```

* **The key is read after the goal** (S02_COMMAND_CONTRACT.md §4.2). The other order is wrong: a request that reads "no key", waits,
  and then reads the goal as changed by its own duplicate would get `version_conflict` instead of the
  stored answer. With this order, whoever sees the change also sees the key. If both reads are early,
  the insert of the key blocks and finds the winner. Test: NEG-14, 25 rounds of 20 equal requests.
* **Resume from `paused_budget` (S04, D-63).** One person with the role `business_owner` is enough; the supervisor and an
  agent get 403 as before. At least 410 paise must be left in the goal's own limit, the tenant's day and the month. The
  goal goes to its stored state, `planning` or `running`. Every refusal is 409 `invalid_transition`; the audit record holds
  the first reason that applies: `version_conflict` (which has its own code), `invalid_previous_state`, `auto_cancel_due`
  (7 × 24 h), `budget_not_available`. Cancel does not read the counters, so it works when they are used up or cannot be
  read. If they cannot be read, or another time zone holds a window (§3.5), the resume is 503 and nothing changes. Nothing
  resumes by itself.
* The counters are read without a lock. `reserve` checks again before each call.
* The refusals of steps 7 to 11 roll the transaction back. A refused command never reserves its key.
* `audit_log` is written without `RETURNING`: the app role may insert there and may not read.
* 503 mapping is the one of §4.

### 4.2 Refusal record (S02)

`GoalStore.record_refusal` runs after the command's transaction has ended: `BEGIN`, tenant context,
`SELECT now()`, `INSERT INTO audit_log`, `COMMIT`. It does not require an active tenant. If it raises
anything at all, the answer is 503 `dependency_unavailable` with `Retry-After`, `reason:
command_audit_unavailable`, and the counter `command_audit_write_failed` goes up (D-36). Any client that
can get a 403 can therefore make the API write one small row (SR-73: at most 2 KiB, asserted).

## 5. Startup guard: `assert_profile_safety()` (§1.1, Q-64 (ADR-Q5), Q-65 (ADR-Q6), §8.2, SR-08)

The guard runs before the port is bound. The first failing check is reported as one stderr line,
`profile_safety_refused:<check>`, and the process exits 3. The line never contains a DSN,
password, key material or a configured token identifier.

| # | Check | Refuses when | Profiles |
|---|---|---|---|
| 1 | `unknown_profile` | `REVENUEOS_ENV` is not exactly `local`, `test`, `staging`, `pilot` or `production`. Unset or empty means `production`. Case and whitespace are not normalised. | all |
| 2 | `inspector_url` | `REVENUEOS_INSPECTOR_DATABASE_URL` is present (even empty). Only its presence is checked; the API never connects with it. | outside local/test |
| 2a | `relay_or_purge_url` (S02) | `REVENUEOS_RELAY_DATABASE_URL`, `REVENUEOS_PURGE_DATABASE_URL`, (S03) `REVENUEOS_MONITOR_DATABASE_URL` or (S04) `REVENUEOS_AGENT_DATABASE_URL` is present (even empty): no process gets a connection string it does not need (S02_DB_RELAY_DESIGN.md §1.6). Only presence is checked. | **all** |
| 3 | `fault_inject` | `REVENUEOS_FAULT_INJECT` is present (even empty) and the profile is not `test`; or, in `test`, it names an unsupported point. Covers every point of §7.1, so the Q-90 (BE-Q1) forced-429 hook and the Q-99 (SRQ-2) 500 hook are refused outside `test`. | all |
| 4 | `synthetic_key` | The loaded verification key's fingerprint equals the committed synthetic key, whatever the file encoding. | outside local/test |
| 5 | `token_config` (SR-08) | `REVENUEOS_TOKEN_ISSUER`, `REVENUEOS_TOKEN_AUDIENCE` or `REVENUEOS_TOKEN_KID` is unset, empty or blank; or, in comparison form (see below), **equals** any synthetic identifier (the synthetic issuer, audience or kid, in any of the three variables) or the synthetic key fingerprint; or **contains** the synthetic issuer, kid or fingerprint (derived dev values). The audience word `revenueos-api` is refused only as an exact value. | outside local/test |
| 6 | `spend_window_tz` (§8.5 "tzdata") | `REVENUEOS_SPEND_WINDOW_TZ` (unset ⇒ `Asia/Kolkata`) is refused by `revenueos_contracts.load_spend_window_zone` (contracts 0.3.2), which loads zones **only from the pinned `tzdata` package, never the host tz database**. Refused: present but empty; not exactly an IANA key (no trimming, so padded values, absolute paths, `..` and POSIX TZ strings such as `IST-5:30` are refused); host-dependent (`localtime`, `posixrules`, `Factory`, anything under `posix/` or `right/`, refused even where the host has them); not a zone in the pinned tzdata (unknown, a directory such as `Asia`); tzdata missing or broken. Any other loader exception is also a refusal (fail closed). The internal detail names only the contracts `reason`, never the value; the stderr line is just `profile_safety_refused:spend_window_tz`. Reads tz data only; nothing is connected. | **all** |
| 7 | `db_role` | See the two parts below. | **all** |

**Comparison form (check 5; Q-101 (SRQ-4), SR-18):** `NFKC(casefold(NFKC(value))).strip()`. Values are
therefore trimmed, case-folded and compatibility-normalised, so fullwidth (`ｒevenueos-…`),
ligature, small-form and ideographic-space variants of a synthetic value compare equal to it and
are refused. NFKC is a comparison form only: a non-synthetic value is used exactly as configured.
Zero-width and other non-printable characters never reach check 5: the config parser refuses them
first (`startup_refused:config:<VAR>`, exit 2; QA O1 ruling).

Check 5 has no silent fallback behind it: `config.token_identity` returns the synthetic defaults
only in `local` / `test`; elsewhere an unset value stays `""` (refused here, and
`TokenVerifierConfig` also refuses an empty `iss`/`aud`/`kid` as defence in depth). Check 5 runs
after check 4, so a synthetic key is still reported as `synthetic_key`, and before checks 6 and 7,
so a missing token setting is reported before a bad zone, any DSN problem and any connection.
Check 6 runs before check 7, so a bad zone is reported before any DSN problem and nothing is
connected; the zone is loaded once, by the guard (`Settings` only carries the configured name, and
the `startup` log line reports it as `spend_window_tz`). From S04 the store uses it (§3.5).

Check 7 has two parts:

* **Pre-connect:** the app DSN has no user, names a forbidden user (superuser), or names the same
  user as `REVENUEOS_MIGRATION_DATABASE_URL`, `REVENUEOS_INSPECTOR_DATABASE_URL` or
  `REVENUEOS_MIGRATION_DB_ROLE`. The other DSNs are only parsed for the comparison, never
  connected. Then the allowlist (SR-98, S02-SEC-19): the user must be exactly `revenueos_app`
  (`role_catalog.APP_ROLE`), and the query must not hold a `user` parameter, because the driver
  would connect as that user instead.
* **Connected:** the server's `current_user` is not `revenueos_app`, or the role fails `revenueos_persistence.assert_db_role_safe(conn, migration_role=…)`
  (superuser, BYPASSRLS, memberships, ownership, migration role …). As defence in depth, the API
  also refuses when the role is a tenant-table owner, or a **transitive** member of any superuser
  or BYPASSRLS role.

**The role name is pinned (SR-98).** The API does not read `REVENUEOS_APP_DB_ROLE`, and migrations refuse any
value of it but `revenueos_app` (SR-100). A setting that says which role is the right one could name the relay or the purge
role, and the allowlist would then prove nothing. The reviewed grant catalog and the two other processes
also use the fixed names. So a deployment cannot rename the app role: with another
`REVENUEOS_APP_USER` the API does not start.

**Not checked at start-up:** the exact grants (`role_catalog.role_differences`). On a database without
the schema that comparison reports 44 differences, so the API could not be started before the migration,
which works today. `/health/ready` reads the schema revision (S03), so an older, newer or missing schema
gives 503. It still stays 200 when the role lacks a grant and when the database is read-only, while
`POST /v1/goals` answers 500. See §9.

**One sequence (SR-09).** `bootstrap.build_runtime` parses `Settings`, loads the key and then calls
`assert_profile_safety(env, verification_key=key, engine=<factory>, db_wait_s=REVENUEOS_DB_STARTUP_WAIT_S)`
exactly once; it calls no component check itself (a unit test asserts this on the module's AST).
The guard calls the engine factory only after checks 1–6 and the pre-connect part of 7 passed,
waits for PostgreSQL, runs the connected part of 7, and disposes the engine if it refuses. The run
command (`cli`) additionally calls `assert_env_profile_safety` (checks 1 to 3 with 2a, the same functions) once
before configuring logging, purely as an early exit; `build_runtime` repeats them inside the guard.

Platform interface (A07_RLS_DESIGN §7): `assert_db_role_check` calls
`assert_db_role_safe(conn, migration_role=resolve_migration_role(env))` directly; no adapter.
Every `UnsafeDatabaseRoleError` (from either call) becomes `profile_safety_refused:db_role`.

Other refusals:
* `startup_refused:config:<VAR>`, exit 2 (bad or missing setting, or arguments given; e.g. a token
  identifier longer than 256 characters);
* `startup_refused:db_unavailable`, exit 4 (PostgreSQL not reachable within
  `REVENUEOS_DB_STARTUP_WAIT_S`);
* `server_start_failed`, exit 5 (uvicorn could not bind after the checks passed). uvicorn's own
  code for that case, 3, is remapped so it cannot be confused with a guard refusal.

## 6. Environment variables

| Variable | Default | Notes |
|---|---|---|
| `REVENUEOS_ENV` | unset ⇒ `production` | `local` \| `test` \| `staging` \| `pilot` \| `production`. Any other value is refused. |
| `REVENUEOS_APP_DATABASE_URL` | required | The user must be `revenueos_app` (§5 check 7). `postgresql://example-app-user:example-password@127.0.0.1:55432/example_db`. The **only** DSN the API connects with. |
| `REVENUEOS_MIGRATION_DATABASE_URL` | unset | Never connected. If set, only its user is compared (check 7). |
| `REVENUEOS_INSPECTOR_DATABASE_URL` | unset | Never connected. Presence outside local/test → refusal. Its user is compared (check 7). |
| `REVENUEOS_RELAY_DATABASE_URL`, `REVENUEOS_PURGE_DATABASE_URL`, `REVENUEOS_MONITOR_DATABASE_URL`, `REVENUEOS_AGENT_DATABASE_URL` | must be absent | S02; the monitor string S03, the agent's S04. Present in any profile, even empty → `profile_safety_refused:relay_or_purge_url` (§5 check 2a). |
| `REVENUEOS_MIGRATION_DB_ROLE` | unset | Name of the migration role (not a secret). Compared in check 7. |
| `REVENUEOS_API_HOST` / `REVENUEOS_API_PORT` | `127.0.0.1` / `8000` | H-SEC-1. |
| `REVENUEOS_DB_POOL_SIZE` | `5` (1..100) | `max_overflow=0`. H-SEC-5 (the A-07 gate sets 1). |
| `REVENUEOS_DB_LOCK_TIMEOUT_MS` | `5000` | H-SEC-6, D-09. |
| `REVENUEOS_DB_STARTUP_WAIT_S` | `30` | Wait for PostgreSQL at boot. |
| `REVENUEOS_TOKEN_PUBLIC_KEY_FILE` | committed synthetic public key | Verification key file (`REVENUEOS_API_KEY_FILE_VAR`). Outside local/test it must not be the synthetic key. |
| `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` | local/test: the synthetic values in `dev/synthetic_key.py`. **Every other profile: no default, required** | Pinned. Outside local/test each must be set explicitly to a non-synthetic value, or boot is refused with `token_config` (SR-08, §5 check 5). Docs and tests use `example-*` placeholders only. |
| `REVENUEOS_TOKEN_SKEW_SECONDS` | `30` (max 60) | D-11. |
| `REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS` | `900` (max 900) | D-11. |
| `REVENUEOS_LOG_LEVEL` | `INFO` | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR`. |
| `REVENUEOS_SPEND_WINDOW_TZ` | `Asia/Kolkata` (`revenueos_contracts.SPEND_WINDOW_TZ`) | Q-87 (Q-13) spend-window zone, set per deployment, the same for the API and the activity worker (§3.5). Every profile: must load as a fixed IANA zone or boot is refused with `spend_window_tz` (§5 check 6). Present but empty is refused (it is not "unset"). Used exactly: no trimming or case folding. |
| `REVENUEOS_FAULT_INJECT` | unset | Test profile only: one value of §7.1. S02 added four values and no variable. Present in any other profile, even empty → `profile_safety_refused:fault_inject`. |

## 7. Hooks for QA and Security (S01_SECURITY_TEST_LIST §3.5)

| Hook | Provided as |
|---|---|
| H-SEC-1 | `REVENUEOS_API_RUN_CMD` = the `revenueos-api` console script (e.g. `/abs/path/.venv/bin/revenueos-api`). It honours `REVENUEOS_API_PORT` and refuses before binding with exactly one `profile_safety_refused:<check>` stderr line (exit 3). |
| H-SEC-2 | Platform: `revenueos-migrate upgrade head`, `revenueos-seed --env-file …` (not in `apps/api`). |
| H-SEC-3 | `application_name=revenueos-api` on every connection (`create_app_engine`). |
| H-SEC-4 | Platform: `revenueos-seed set-tenant-status <id> <active\|suspended>`. The API reads the status on every request, with no cache. |
| H-SEC-5 | `REVENUEOS_DB_POOL_SIZE`. |
| H-SEC-6 | `REVENUEOS_DB_LOCK_TIMEOUT_MS`. |
| H-SEC-7 | `revenueos_api.tokens.verify_synthetic_token(token: str, *, now: int)`, `MAX_SKEW_SECONDS` (60), `MAX_LIFETIME_SECONDS` (900). |
| H-SEC-8 | `REVENUEOS_FAULT_MODULE = revenueos_api.fault_inject`. |
| H-SEC-9 | One JSON object per line on stdout, each with `request_id`. A 401 carries `auth_reason`, a 403 carries `deny_reason`, a 503 carries `db_reason`. The `Idempotency-Key` appears only as a 16-hex sha256 prefix. Intent, bodies, tokens, `Authorization` values, DSNs and exception messages are never logged. |
| H-SEC-10 | Platform (`docker-compose.gate.yml`). |
| Test 429 / FI-001 | `REVENUEOS_FAULT_INJECT` (test profile only), see §7.1. |

### 7.1 `REVENUEOS_FAULT_INJECT`: test-only fault points (D-12, SR-05, Q-90 (BE-Q1))

One variable, one value per process. It is process configuration only: no header, query parameter
or body field can trigger it (FI-003, S01-SEC-70). Honoured only with `REVENUEOS_ENV=test`; in any
other profile its mere presence refuses boot (`profile_safety_refused:fault_inject`, exit 3), and
the module `revenueos_api.fault_inject` is never imported (S01-SEC-69).

| Value | Effect | Response |
|---|---|---|
| `after_goal_insert` | Simulated DB fault inside the goal transaction, after the `goal_requests` + `goals` inserts and before the event inserts. Everything rolls back; the key is not reserved (FI-002: the same key + body then gets 202 on a healthy instance). | `POST /v1/goals` that reaches step 9: exactly **503 `dependency_unavailable`**, `Retry-After: 2`, `details: null`. Access log `reason: "injected_db_fault"`. |
| `after_goal_update` (S02) | Command transaction, after the `UPDATE goals`. | Command route, an applied command: 503 as above; nothing is kept, the audit record included. |
| `after_event_insert` (S02) | Command transaction, after both event rows. | As above. |
| `after_audit_insert` (S02) | Command transaction, after the audit record, before `COMMIT`. | As above, also for *no change*. |
| `refusal_audit_write` (S02) | Refusal transaction, after the audit insert, before `COMMIT`. | Every command refusal from step 4 on: 503, `reason: "command_audit_unavailable"`. Applied commands are not affected. |
| `rate_limited` | Forces step 5 (Q-71 (Q-9) position: after 401 and 403, before 422 parse / 409 / 422 validation) on every `/v1/goals` route. | **429 `rate_limited`**, `Retry-After: 2`, `details: null`. Access log `reason: "forced_rate_limited"`. |
| `spend_cap_reached` | Forces step 5 on `POST /v1/goals` only (spend caps apply to new goals); the other routes are unaffected. | **429 `spend_cap_reached`**, `Retry-After: 2`, `details: null`. Access log `reason: "forced_spend_cap_reached"`. |
| `unhandled_exception` (Q-99 (SRQ-2)) | Every request **routed** to a `/v1/goals` route raises `InjectedUnhandledError`, a plain `Exception` subclass (not `DependencyUnavailable`, not a DB error), as the handler's first statement, before step 1: no body byte read, no token needed, no DB access. Its message deliberately holds SQL-like text, a file path and a fake secret marker (`revenueos_api.fault_inject.UNHANDLED_FAULT_CANARIES`, listed below). Routing still wins (unknown path → 404, wrong method → 405); `/health/live` and `/health/ready` are unaffected. | Exactly **500 `internal_error`**, `details: null`, message `Internal error.`, no `Retry-After`/`Allow`. No canary, traceback, SQL, path or exception text in the body or any header. Logs: access `error_code: "internal_error"`, `reason: "unhandled_exception"`, `exc_type: "InjectedUnhandledError"`; error line `event: "request_exception"` with `exc_type` and `stack` (basename:line:function frames) only. No canary in any log line. |

Q-99 (SRQ-2) canaries (each must be absent from every response and every log line; QA can grep for them
verbatim or import `UNHANDLED_FAULT_CANARIES`):

```
INJECTED-UNHANDLED-500
SELECT api_secret FROM goal_requests WHERE tenant_id = 'example-tenant'
/srv/revenueos/example-secrets/settings.py
api_key=example-srq2-canary-6c1f0e
```

The marker is an `example-*` placeholder (secret-scan allowlist (b)); the path does not exist.
Useful leak words for a looser check: `Traceback`, `SELECT`, `goal_requests`, `/srv/`,
`example-srq2`, `api_key`, `INJECTED`. Example (faulty instance on 8002):

```bash
infra/local/run-with-env.sh --db test --profile test --dsns app -- \
  env REVENUEOS_API_PORT=8002 REVENUEOS_FAULT_INJECT=unhandled_exception .venv/bin/revenueos-api
curl -si -X POST http://127.0.0.1:8002/v1/goals -H 'Content-Type: application/json' -d '{}'
```

Earlier steps still win over a forced 429: 404/405 (routing), 413, 415, 401, 403. So rows 4a/4b
(403 beats 429) and 5a/5b (429 beats 422 parse) of HTTP_ERRORS §2.5 can run against a forced
instance, and an idempotent replay of an accepted goal also gets the forced 429 (§2.2).

Conditions from the Q-90 (BE-Q1) ruling (Security Reviewer, approved with conditions), which QA must keep:

1. Run each forced instance as a **separate process on its own port** (`REVENUEOS_API_PORT`),
   on the same test DB, next to the healthy instance.
2. **Never** have a forced or faulty instance up while S01-SEC-08 (pool interleaving) runs: every
   instance uses `application_name=revenueos-api`, and SEC-08 counts all of them.
3. A row exercised through this hook is reported as **"forced by test hook"**. It is never
   evidence of a rate limiter or of spend-cap enforcement (that is §3.5).

Example (test DB, healthy instance on 8000, forced instance on 8001):

```bash
infra/local/run-with-env.sh --db test --profile test --dsns app -- \
  env REVENUEOS_API_PORT=8001 REVENUEOS_FAULT_INJECT=rate_limited .venv/bin/revenueos-api
```

## 8. Run commands

```bash
# One-time: workspace environment (root uv.lock; apps/api is a workspace member)
make bootstrap                       # or: uv sync --locked --all-packages --extra dev

# Unit tests (in-process; NOT e2e evidence)
apps/api/.venv/bin/pytest -q apps/api/tests      # or: make test

# PostgreSQL integration tests of S02 (test_commands_db.py, test_events_db.py, test_spend_db.py). They need both the app
# and the migration DSN of a THROWAWAY revenueos_test at schema 0005: they leave audit rows and moved
# goals, and the 0004 and 0003 downgrades can refuse while those exist. They create their own tenants (no seed).
make test STACK=gate                 # disposable stack: they run
make test                            # local stack: skipped with a BLOCKED reason; a skip is not a pass

# Dev database: migrate + seed (Platform commands), then the API as the app role only
make up && make migrate && make seed
make api                             # == infra/local/run-with-env.sh --db dev --dsns app .venv/bin/revenueos-api

# Gate database (ephemeral, tmpfs) and the A-07 rows with the API (pool size 1)
make gate-a07

# Synthetic tokens for QA (local/test only; TEST-ONLY key)
REVENUEOS_ENV=test .venv/bin/revenueos-dev-token env --seed-env-file infra/local/.state/gate-seed.env
REVENUEOS_ENV=test .venv/bin/revenueos-dev-token mint --tenant A --roles business_owner --ttl 600
```

A second, faulty instance for FI-001/002 and S01-SEC-61/71 runs on its own port, on the same DB:
`REVENUEOS_FAULT_INJECT=after_goal_insert` in the test profile (§7.1; FI-001 expects exactly
503 `dependency_unavailable`). Do not run it, or a forced-429 instance, while S01-SEC-08 (pool
interleaving) runs: that row counts every backend named `revenueos-api`.

Outside local/test (e.g. a staging rehearsal against the local DB) the run command additionally
needs a non-synthetic key file and `REVENUEOS_TOKEN_ISSUER` / `_AUDIENCE` / `_KID` set to
non-synthetic values (`example-*` in docs and tests).

## 9. Open questions (record, do not invent)

| ID | Question | Status |
|---|---|---|
| Q-66 (ADR-Q7) | 405 had no `ErrorV1.code` in D-03. | **Closed (owner override, §8.4):** `method_not_allowed` (contracts 0.3.1), with `Allow`. The interim `not_found` is retired. |
| Q-96 (Q-14) (HTTP_ERRORS §2.6) | Placement of routing (404/405) relative to 413/415/401. | Implemented as the contract's restrictive default: routing first, from the request line only, no body read. A different owner decision changes only the router placement. |
| Q-90 (BE-Q1) | Test-only forcing of step 5. | **Approved with conditions** (Security Reviewer); implemented and documented in §7.1. |
| Q-89 (BE-Q2) | §2.5 row 1b variant (`Content-Length: 10` with a longer body) cannot reach the app as 413: HTTP/1.1 framing ends the request after 10 bytes. | **Accepted (§8.4)** on the condition that the app's cap counts bytes actually read; met (§3 step 1, unit tests). The variant stays edge-owned (Q-72 (Q-10), N5). |
| Q-88 (BE-Q3) | A CI profile name (`ci`). | **Closed (§8.4):** no `ci` profile; CI runs with `REVENUEOS_ENV=test`. `ci` is refused as `unknown_profile`. |
| Q-91 (BE-Q4) | S01-SEC-38 and some §2.5 expectations in the security list still describe the retired D-04 order. | Q-71 (Q-9) governs (reviewer ruling); the security list is being regenerated (SR-10). |
| Q-94 (BE-Q5) | SR-08 strictness: should `example-*` placeholder identifiers also be refused outside local/test, and should the synthetic *audience* (`revenueos-api`) be refused as a substring, not only as an exact value? | **Closed:** both accepted by the Security Reviewer (S01_SECURITY_REVIEW §8.5); Q-101 (SRQ-4) accepted by the owner (§8.5: trimmed and case-folded). NFKC added for SR-18 (§5 check 5). |
| Q-99 (SRQ-2) | 500 path e2e. | **Implemented:** fault point `unhandled_exception` (§7.1). QA owns the one e2e test. |
| tzdata | Refuse startup if the spend-window zone cannot load. | **Implemented** as check 6 `spend_window_tz` (§5). `db_role` is now check 7; QA's boot-matrix check list (`tests/security/_proc.py` `CHECK_NAMES`) needs the new name in that position. |
| tz data source | Host tz database vs the pinned `tzdata` package. | **Closed by contracts 0.3.2:** `load_spend_window_zone` reads only the pinned `tzdata` package (never `zoneinfo.TZPATH`); the API delegates to it. A unit test blocks the `tzdata` import and shows the boot is refused (`tzdata_unavailable`) although this host has `/usr/share/zoneinfo`. |
| S02 guard check name | `relay_or_purge_url` is new. | QA's boot matrix (`tests/security/_proc.py` `CHECK_NAMES`) needs it after `inspector_url`. |
| S02 integration tests in `make test` and CI | They need a throwaway database and the migration DSN (§8). | `make test STACK=gate` passes both URLs; the local stack passes the app URL only. |
| Readiness | `/health/ready` can be 200 while goals cannot be written (§5, "Not checked at start-up"). | **Schema revision: built in S03.** Grants and a read-only database are still not checked. |
