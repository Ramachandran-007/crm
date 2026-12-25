# S02 command contract: pause, resume, cancel, and the paged event read

- **Status:** Design, proposed 2026-12-25. Not implemented, not tested. Security review: `docs/evidence/S02_SECURITY_REVIEW.md` §3, re-checked in §5 and §7 (2026-12-25): design accepted, §3.1 (D-47) included; SR-71 to SR-74 are fixed. The owner ruled on the pending questions on 2026-12-25 (D-43 to D-47 and D-51, §11.1).
- **Contract version:** 0.4.0 (from 0.3.2), see §9.
- **Binding input:** `docs/decisions/S02-ratified.md` (D-26 … D-51) and `docs/decisions/S01-ratified.md`. Text marked *(proposal)* is not a ruling; it comes from `docs/roadmap/` or from this design, and says which.
- **Not here:** tables, columns, roles, grants, relay, inbox and purge are in `docs/architecture/S02_DB_RELAY_DESIGN.md`. §12 lists what this contract needs from that design.
- **S02 stays inside the limits of `AGENTS.md`:** synthetic data, no messages, no model calls, `outbound_enabled` always false.

**Words used.** *Interrupted status*: the status a goal had when it was paused, stored on the goal and never inferred (`STATE_MACHINES.md` rule 5). *Applied*: the command changed the goal. *No change*: the goal was already in the requested state (D-34). *Refused*: a 4xx answer.

**A fact to know first.** Nothing in S02 moves a goal out of `accepted` except a person's pause or cancel (D-33), and a goal paused while `accepted` cannot be resumed (D-28). So **no resume can succeed through the product in S02**. The success path of resume and the event `goal.resumed` are specified here, and can be tested only with synthetic fixture goals. The owner accepted this until S03, and the gate evidence must say so (D-45).

---

## 1. `POST /v1/goals/{goal_id}/commands`

### 1.1 Request

| Header | Rule |
|---|---|
| `Authorization: Bearer <token>` | As in S01 (D-11). Tenant, actor and roles come only from it. |
| `Content-Type: application/json` | As in S01; otherwise 415. |
| `Idempotency-Key` | Required, exactly once, `^[A-Za-z0-9_-]{8,128}$`; otherwise 422. |

Body `GoalCommandV1`, a closed object (`extra="forbid"`). All three fields are required and none has a default.

| Field | Type | Rule |
|---|---|---|
| `command` | string | exactly `pause`, `resume` or `cancel` (lower case) |
| `expected_row_version` | integer | the `row_version` the caller last read; `1 … 2147483647` (the database column is a 32-bit integer) |
| `reason_code` | string | one value from the list below, allowed for that command |

`reason_code` says why the caller acts. It is recorded and never used to decide anything. There is no free-text field, so nothing personal can enter events, audit records or logs through a command. D-34 requires a fixed list and says the security reviewer confirms it. The reviewer confirmed the values and the table below (`S02_SECURITY_REVIEW.md` §3.2) on these conditions: they are a closed enum in `packages/contracts`; the field is required; it is never used in a decision; and a new value needs a contract MINOR, the reviewer's confirmation, and consumers deployed before producers. `security_compliance` is not tied to `safety_stop`: a safety stop must never fail on a wrong reason.

| `reason_code` | pause | resume | cancel |
|---|---|---|---|
| `operator_request` | yes | yes | yes |
| `safety_stop` | yes | no | yes |
| `review_needed` | yes | no | no |
| `review_completed` | no | yes | no |
| `no_longer_needed` | no | no | yes |
| `created_in_error` | no | no | yes |

A value outside the list, or not allowed for the command, is 422 `validation_failed`.

**Example E1, request**

```http
POST /v1/goals/3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01/commands
Authorization: Bearer example-token
Idempotency-Key: example-key-pause-0001
Content-Type: application/json
```

```json E1 GoalCommandV1
{"command": "pause", "expected_row_version": 1, "reason_code": "operator_request"}
```

### 1.2 Response

`200 OK` with `GoalCommandResultV1`. It is 200 and not 202 because the change is committed before the answer is sent. Headers are the S01 ones (`x-request-id`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`).

| Field | Type | Meaning |
|---|---|---|
| `goal_id` | UUID | the goal in the path |
| `command` | string | the command that was sent |
| `status` | goal status | the goal's status after the command |
| `row_version` | integer ≥ 1 | the goal's version after the command |
| `event_id` | UUID or `null` | the event written; `null` means *no change* |

**Example E2, applied**

```json E2 GoalCommandResultV1
{"goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01", "command": "pause", "status": "paused", "row_version": 2, "event_id": "9d0c5a10-3b7e-4c61-8f20-5a1e6b7c8d04"}
```

**Example E3, no change** (a second pause, new key, `expected_row_version: 2`)

```json E3 GoalCommandResultV1
{"goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01", "command": "pause", "status": "paused", "row_version": 2, "event_id": null}
```

**Example E4, stale version** (409)

```json E4 error
{"code": "version_conflict", "message": "The goal has changed since the version you sent. Read it again.", "request_id": "req-synthetic-0104", "details": null}
```

**Example E5, change not allowed** (409; for example, resume of a goal paused while `accepted`)

```json E5 error
{"code": "invalid_transition", "message": "The goal cannot make this change from its current state.", "request_id": "req-synthetic-0105", "details": null}
```

**Example E6, wrong reason for the command** (422; `{"command": "resume", …, "reason_code": "safety_stop"}`)

```json E6 error
{"code": "validation_failed", "message": "The request is invalid.", "request_id": "req-synthetic-0106", "details": {"errors": [{"loc": ["body", "reason_code"], "type": "value_error", "msg": "Value error, not allowed for this command"}]}}
```

`details` stays `null` for every code except the 422 codes, as in `HTTP_ERRORS.md`. A client that gets a 409 reads `GET /v1/goals/{id}` to learn the state.

### 1.3 Idempotency (same rules as D-01)

1. One key space per tenant, **shared by `POST /v1/goals` and this route**: `UNIQUE (tenant_id, idempotency_key)`. A key used for one route and sent to the other is 409 `idempotency_key_conflict`.
2. Same principal and same fingerprint: the stored 200 is returned with the same content, whatever the goal's state is now. No second event, change or audit record. The answer describes the moment of the original command, not the present.
3. Another principal or another fingerprint: one identical 409 `idempotency_key_conflict`.
4. The key is stored only with a 200 (applied or no change), in the same transaction as the outcome. **A refused command never reserves its key.** Sending the same request again is evaluated again.
5. Retention is 7 days (D-23, D-37). A repeat after the purge is evaluated as new. If the first one was applied, the repeat is now stale and gets `version_conflict`, so it cannot act twice.
6. Concurrent identical requests: one is applied, the others wait and return its 200 (D-09). `lock_timeout` gives 503 with `Retry-After`, and nothing is written.

**The fingerprint must include the goal.** `request_fingerprint` takes the route *template*. A command body does not name the goal, so the same body for two goals has the same fingerprint today. Under rule 2, a key reused by mistake for goal 2 would return goal 1's success, and goal 2 would keep running. Computed with contracts 0.3.2 for the E1 body and any goal: `40745c3f…d95fd328b`.

Rule: for a route with path parameters the hashed object gains one member, `"path": {"goal_id": "<lower-case hyphenated uuid>"}`. Without path parameters the member is absent, so every stored S01 fingerprint and golden vector is unchanged. New golden vectors, computed with a scratch script over the 0.3.2 canonicalizer (E1 body, `POST`, `/v1/goals/{goal_id}/commands`):

| `goal_id` | Fingerprint (SHA-256, hex) |
|---|---|
| `3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01` | `e28fe21632aff3778436321e27308335c01af1db998ee2a5ece6b452d0d93527` |
| `3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a99` | `60529740d89dd793073c27623ccea6d209a713d9e0cbf4475f46acd0973d3372` |

Three rules make this safe (SR-72):

1. `request_fingerprint` raises `ValueError` unless the keys of `path` are exactly the `{…}` parameters of the route template. A template without parameters takes no `path`. So a call site that forgets the goal fails with 500 (a programming error) and can never produce the old, goal-independent value.
2. The idempotency step runs before the path id is validated (Q-71). If the path id is not a UUID, a key that is found is answered 409 **without computing a fingerprint**; an unused key goes on to 422.
3. A UUID in any letter case is written in lower case with hyphens before hashing, so the same request with an upper-case id is a replay.

Ruled by D-44, which amends D-01 for routes that carry a goal id. Fingerprints of `POST /v1/goals` do not change.

**Client rule.** Repeat with the same key only when the body is unchanged (lost answer, 503). After `version_conflict`: read the goal, decide again, and send a new key with the new version.

---

## 2. State table

### 2.1 All 30 combinations

Assumes an allowed sender and a current `expected_row_version`. A stale version is refused with `version_conflict` in **every** cell, including the *no change* cells (D-34).

| Current status | `pause` | `resume` | `cancel` |
|---|---|---|---|
| `accepted` | applied → `paused` | refused: `invalid_transition` | applied → `cancelled` |
| `planning` | applied → `paused` | refused: `invalid_transition` | applied → `cancelled` |
| `running` | applied → `paused` | refused: `invalid_transition` | applied → `cancelled` |
| `awaiting_approval` | applied → `paused` | refused: `invalid_transition` | applied → `cancelled` |
| `paused` | **no change**, 200 | by interrupted status, §2.2 | applied → `cancelled` |
| `paused_budget` | refused: `invalid_transition` | refused: `invalid_transition` (S02) | applied → `cancelled` |
| `blocked` | applied → `paused` | refused: `invalid_transition` | applied → `cancelled` |
| `completed` | refused: `invalid_transition` | refused: `invalid_transition` | refused: `invalid_transition` |
| `failed` | refused: `invalid_transition` | refused: `invalid_transition` | refused: `invalid_transition` |
| `cancelled` | refused: `invalid_transition` | refused: `invalid_transition` | **no change**, 200 |

Count: 12 applied, 2 no change, 15 refused, 1 decided by §2.2.

### 2.2 `resume` of a `paused` goal

| Stored interrupted status | Result | Basis |
|---|---|---|
| `planning` | applied → `planning` | `STATE_MACHINES.md` rule 5 |
| `running` | applied → `running` | `STATE_MACHINES.md` rule 5 |
| `accepted` | refused: `invalid_transition` | D-28 |
| `awaiting_approval` | refused: `invalid_transition` | D-28. Resuming must never look like an approval. |
| `blocked` | refused: `invalid_transition` | Restrictive default of this design. Pause then resume must not be a way to clear a block. |
| missing, unknown, or any other value | refused: `invalid_transition`, and the alert `invalid_previous_state` | Same treatment as `paused_budget` in S01-ratified §8.5 |

`cancel` works in every one of these cases, so a paused goal is never stuck.

### 2.3 Rules behind the table

1. **Pause stores the interrupted status**, exactly as it was: `accepted`, `planning`, `running`, `awaiting_approval` or `blocked`. A *no change* pause does not touch it. An applied resume or cancel clears it, also when cancelling from `paused_budget` or `blocked`.
2. **`paused_budget`, cancel:** a human may cancel at any time, whatever the stored status (S01-ratified §8.5).
3. **`paused_budget`, pause:** refused. The pair is not in `GOAL_TRANSITIONS`, and the owner's ruling allows only resume and cancel. No provider call can start in this state.
4. **`paused_budget`, resume:** refused in S02. The ruling requires an authorised approver and available budget, and S02 can check neither (enforcement ships with S04). Taken from `02_ARCHITECTURE.md` §4.1.2 *(proposal)*. When S04 opens it, resume also stays refused once the 7-day auto-cancel is due.
5. Every `paused_budget` decision calls `decide_paused_budget_exit(…, actor_type="human", db_now=<database now()>)` and emits its `alert`, including on an allowed cancel. S02 only adds a refusal on top of it.
6. **`resume` of a goal that is not paused is refused,** not *no change*. Pause and cancel name one state; resume does not. Ruled by D-46 for `running`: refused, not a quiet success under D-34. `planning` and every other status that is not `paused` are refused as the design default, which D-46 records.
7. **`blocked`, resume:** refused. Clearing a block is a separate action that does not exist yet.
8. The decision and the change use the goal as read in the same transaction. The update is conditional on status and version. Zero rows updated means another command won: answer `version_conflict`. Never loop until it succeeds.

### 2.4 Fit with `GOAL_TRANSITIONS`

The table is not changed. S02 registers three triggers over part of it. Every *applied* cell is an allowed pair, checked by running the real table (contracts 0.3.2) through a scratch script. Quoted output:

```text
contracts 0.3.2
accepted          | 200 -> paused | 409 invalid_transition | 200 -> cancelled
planning          | 200 -> paused | 409 invalid_transition | 200 -> cancelled
running           | 200 -> paused | 409 invalid_transition | 200 -> cancelled
awaiting_approval | 200 -> paused | 409 invalid_transition | 200 -> cancelled
paused            | 200 no_change | depends on interrupted_status | 200 -> cancelled
paused_budget     | 409 invalid_transition (not_an_exit) | 409 invalid_transition | 200 -> cancelled
blocked           | 200 -> paused | 409 invalid_transition | 200 -> cancelled
completed         | 409 invalid_transition | 409 invalid_transition | 409 invalid_transition
failed            | 409 invalid_transition | 409 invalid_transition | 409 invalid_transition
cancelled         | 409 invalid_transition | 409 invalid_transition | 200 no_change
allowed pairs 36
into paused: ['accepted', 'planning', 'running', 'awaiting_approval', 'blocked']
into cancelled: ['accepted', 'planning', 'running', 'awaiting_approval', 'paused', 'paused_budget', 'blocked']
```

The `pause` and `cancel` columns come from `can_transition` and, for `paused_budget`, `decide_paused_budget_exit`. The `resume` column applies the rules above.

**`can_transition` alone is not enough for resume.** `can_transition("paused", "failed")`, `("paused", "cancelled")` and `("paused", "blocked")` are all `True` (run and seen). A resume that trusted a corrupt stored status would end the goal. The resume target must be checked against exactly `{planning, running}`.

---

## 3. Who may send what

Roles are those of `CAPABILITY_POLICY.md` §2. *Allowed* means the request goes on to the next check.

| Role | `pause` | `cancel` | `resume` | `GET …/events` | Basis |
|---|---|---|---|---|---|
| `business_owner` | allowed | allowed | allowed | allowed | Policy §4; every S02 goal has no outbound scope |
| `enterprise_supervisor` | allowed | allowed | **403** | allowed | D-35; no step-up exists before S09 |
| `security_compliance` | allowed | allowed | **403** | allowed | Policy §4: safety stop only |
| `platform_sre` | 403 | 403 | 403 | 403 | Policy §4: no tenant data |
| `agent` | 403 | 403 | 403 | 403 | Agents send nothing. Event read ("S" in the policy) stays off until an agent runtime exists, as `goal.read` did in S01 |
| `external_customer` | 403 | 403 | 403 | 403 | Not an application principal; the name is an unknown role to the API |
| no role, or unknown roles only | 403 | 403 | 403 | 403 | Deny by default |

**Several roles in one token.** Two rules come before the S01 union of known roles, so that a ruling cannot be bypassed by adding a role:

1. **`agent` together with a human role is refused on every route** (D-47), at authentication, with 401. See §3.1. This replaces the earlier exception that covered commands only.
2. A token that holds `enterprise_supervisor` may not resume, even if it also holds `business_owner` (D-35). It covers this one command.

Otherwise the union still applies: `[business_owner, security_compliance]` may do what either role may do. A token whose only known role is `agent` still authenticates and is then refused with 403 at step 4, as in the table and as in S01.

Every 403 has the same body, code `forbidden`. It is decided before the goal is looked up, so it says nothing about whether the goal exists. The actor is always the principal in the token. `actor_type` for an applied command is always `human`; since D-47 no token can be both.

### 3.1 A token that is both agent and person (D-47)

An agent is a separate service identity and never acts as a person (`CAPABILITY_POLICY.md` §2, blueprint §1.1). A token that claims both cannot be attributed to either. **This changes S01 behaviour:** today `[business_owner, agent]` authenticates and may create and read goals (run and seen, §13).

| Point | Rule |
|---|---|
| Which tokens | The verified `roles` claim holds `agent` **and** at least one human role: `business_owner`, `enterprise_supervisor`, `security_compliance` or `platform_sre`. Order and repeats do not matter. Names are compared exactly, so an unknown name such as `Agent` or `superadmin` is neither and still grants nothing |
| Where | Step 3 `authn`, in the token verifier (`verify_synthetic_token`), as its **last** check: after signature, claims and time. It runs before the tenant is read from the database. One place serves every route that authenticates, today's and later ones |
| Not affected | `/health/*` takes no token. A 404 route, 405, 413 and 415 still come first. `ERROR_CHECK_ORDER` does not change |
| Answer | 401 `unauthenticated` with `WWW-Authenticate`; body and headers identical to those for a bad signature, except the request id. It does not say that roles are the cause |
| Reason | Only in the server's access log: `auth_reason` = `agent_with_human_role`. As for every token failure in S01, no tenant, principal or role name is logged with it |
| Audit record | **None, on any route.** The request never becomes a refused command of a known principal (§6.4), and `actor_type` would have no true value. The access log is the record |
| Stored results | A key stored earlier by the same principal is never replayed to such a token, because step 3 comes before step 7 |
| New roles | `capabilities.py` states for every role whether it is human or agent. A test fails if a role in `ROLE_CAPABILITIES` is in neither set, so a new human role cannot escape the check |

*Design choices, not part of the ruling:* the step, the 401 and the absence of an audit record. The ruling says only "refused on every route"; the reviewer preferred authentication (SR-76). A 403 at step 4 would allow an audit record, but it would treat the token as a valid principal and would have to be repeated for each route.

**What changes in S01 code, tests and documents.** Found by searching the repository for role lists, `agent`, `auth_reason` and the role union:

| Path | Change |
|---|---|
| `apps/api/src/revenueos_api/capabilities.py` | Add the agent role and the set of human roles; the docstring's "union over the principal's KNOWN roles" gains the exception |
| `apps/api/src/revenueos_api/tokens.py` | The check, the new reason, and the rule in the module docstring |
| `apps/api/src/revenueos_api/app.py` | Docstring line for step 3 only; `_authenticate` already turns the error into the identical 401 |
| `apps/api/tests/test_tokens.py` | New verifier cases beside `test_claims`, and the test that every role is classified |
| `apps/api/tests/test_app_unit.py` | New: both S01 routes answer 401 without touching the store |
| `tests/security/test_authn.py` | New end-to-end cases against the reference 401 (`b401`), with the no-write check and the log reason |
| `tests/security/test_authz.py` | `test_capability_matrix` has single-role tokens only and stays as it is, `agent` alone = 403 included. Add a two-human-roles case as a control |
| `docs/contracts/HTTP_ERRORS.md`, `docs/architecture/API_DESIGN.md` | The 401 row and the `authn` step name the new cause |

- **No existing test asserts the old behaviour.** No test, script or fixture mints a token with `agent` and another role; the only `agent` token is in `test_authz.py`. So nothing is weakened, only added. The gate floor `S01_MIN_PASSED` in `tests/ci/check_gate_report.py` is a minimum and need not change.
- **No golden file changes.** `docs/contracts/schemas/error.v1.json`, `docs/contracts/examples/error.unauthenticated.json` and the hash vectors do not mention roles. `revenueos_contracts` does not change for D-47.
- **Frozen, not edited:** `docs/security/CAPABILITY_POLICY.md` (§2, §4.1), `THREAT_MODEL.md` and `ADVERSARIAL_TESTS.md` are S00 deliverables. D-47 stands beside them. The new security cases go into the `S02-SEC-nn` list, not into the S01 list or test plan.

---

## 4. Errors and check order

### 4.1 Two new codes (D-34)

| Code | HTTP | When | What the caller does next |
|---|---|---|---|
| `version_conflict` | 409 | `expected_row_version` is not the goal's current version, higher or lower | Read the goal, decide again |
| `invalid_transition` | 409 | The version is current, and §2 refuses the command | Stop; the same request will not succeed |

Neither sends `Retry-After`. The names are from `02_ARCHITECTURE.md` §4.1.4 *(proposal)*; D-34 rules that there are two.

### 4.2 Order for the command route

The first failing check wins and the response carries one code. The ten ratified steps keep their order (Q-71, Q-96). New steps are in bold.

| # | Step | HTTP | Code |
|---|---|---|---|
| R1 | `route` | 404 | `not_found` |
| R2 | `method` | 405 | `method_not_allowed`, `Allow: POST` |
| 1 | `body_size` | 413 | `payload_too_large` |
| 2 | `content_type` | 415 | `unsupported_media_type` |
| 3 | `authn` | 401 | `unauthenticated`; now also a token with `agent` and a human role (§3.1, D-47) |
| 4 | `tenant_status_and_capability` | 403 | `forbidden`: tenant not active; then the token's only known role is `agent`; then no role that may send any command |
| 5 | `rate_and_spend` | 429 | `rate_limited` only; `spend_cap_reached` is for new goals |
| 6 | `parse_canonical` | 422 | `validation_failed`: body, then `Idempotency-Key` |
| 6a | **`command_authorization`** | 403 | `forbidden`: this principal may not send this command (resume by a supervisor or by security compliance) |
| 7 | `idempotency` | 409 | `idempotency_key_conflict`, or replay of the stored 200 |
| 8 | `validation` | 422 | `validation_failed`: path id and `GoalCommandV1`, all errors listed |
| 9 | **`resource`** | 404 | `not_found` |
| 10 | **`row_version`** | 409 | `version_conflict` |
| 11 | **`transition`** | 409 | `invalid_transition` |

500 and 503 can occur at any step that touches a dependency.

**Why step 6a exists.** The command is in the body, and the body is parsed at step 6, after step 4. So the per-command check cannot run at step 4. It runs at the first moment it can, and before the idempotency lookup, so a principal who may no longer resume cannot get a stored resume answer. It looks only at whether `command` is exactly the string `resume`; any other value goes on. This adds a second 403 after a 422. Ruled by D-43, which amends the ratified order (Q-71) for this route only; the order of every S01 route is unchanged.

**Why `version_conflict` comes before `invalid_transition`.** The caller judged an old state. Telling them the change is impossible could be wrong for the state they have not seen. D-34 also requires that a stale version is refused even when the goal is already in the requested state.

**Read order inside the command transaction** *(added 2026-12-25 from S02-T4)*. Steps 9 to 11 run in one transaction, which also looks for the key again, because an identical request may have committed since step 7. **It reads the goal first and the idempotency key second.** The other order is wrong: an identical retry could find no key, then read the goal as already changed by its own first request, and get `version_conflict` instead of the stored 200. With the goal read first, a request that sees the change also sees the key, because both were committed together. If the key is found, step 7 decides (replay or 409) before steps 9 to 11. If neither read saw the first request, storing the key waits for it and finds it. Test: NEG-14.

**In code.** `ERROR_CHECK_ORDER` stays exactly as it is, because S01 tests pin it. A new constant `COMMAND_CHECK_ORDER` holds the 14 rows above.

### 4.3 Unknown and cross-tenant goals

A goal that does not exist and a goal of another tenant are the same case: one tenant-scoped query returns no row. Status, code, message, headers and `details` are identical to the 404 of `GET /v1/goals/{id}`; only the request id differs. Both write the same kind of audit record in the **caller's** tenant (reason `goal_not_found`), so the work done is the same too. The server never checks whether the id exists elsewhere.

---

## 5. Events

### 5.1 Types and payloads

Three new types, each `event_version` 1, `aggregate_type` `goal`. `goal.paused` is named in blueprint §9.3. The other two names are from `02_ARCHITECTURE.md` §4.1.4 *(proposal)*. Payload models are closed for producers and have the same four fields:

| Field | `goal.paused` | `goal.resumed` | `goal.cancelled` |
|---|---|---|---|
| `goal_id` | UUID, equal to `aggregate_id` | same | same |
| `from_status` | `accepted`, `planning`, `running`, `awaiting_approval`, `blocked` | `paused` | the five on the left, `paused`, `paused_budget` |
| `to_status` | `paused` | `planning` or `running` | `cancelled` |
| `reason_code` | values allowed for `pause` | values allowed for `resume` | values allowed for `cancel` |

Nothing else: no intent, no text, no tenant id, no actor in the payload. Producers must also refuse an `aggregate_version` below 2 for these types.

The proposals' extra field `trigger` is left out: in S02 it would always have the same value, and the envelope's `actor_type` already separates a person from the system.

**Example E7, `goal.paused` envelope**

```json E7 EventEnvelopeV1
{
  "event_id": "9d0c5a10-3b7e-4c61-8f20-5a1e6b7c8d04",
  "event_type": "goal.paused",
  "event_version": 1,
  "tenant_id": "0b6f5d3c-1111-4aaa-9bbb-000000000001",
  "aggregate_type": "goal",
  "aggregate_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01",
  "aggregate_version": 2,
  "occurred_at_utc": "2026-12-25T10:00:00Z",
  "correlation_id": "c0ffee00-0000-4000-8000-000000000104",
  "causation_id": null,
  "actor_type": "human",
  "actor_id": "synthetic-principal-0001",
  "trace_id": "req-synthetic-0101",
  "payload": {
    "goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01",
    "from_status": "accepted",
    "to_status": "paused",
    "reason_code": "operator_request"
  }
}
```

### 5.2 `aggregate_version`

**An event's `aggregate_version` is the goal's `row_version` after the change the event reports.**

| Step | Request | `row_version` after | Event |
|---|---|---|---|
| 1 | goal created | 1 | `goal.created`, `aggregate_version` 1 |
| 2 | pause, `expected_row_version` 1 | 2 | `goal.paused`, `aggregate_version` 2 |
| 3 | pause again, `expected_row_version` 2 (no change) | 2 | none |
| 4 | resume, `expected_row_version` 2 (refused, D-28) | 2 | none |
| 5 | cancel, `expected_row_version` 2 | 3 | `goal.cancelled`, `aggregate_version` 3 |

It follows that in S02 every increase of `row_version` has exactly one event, and a goal's events are numbered 1, 2, 3 … without gaps. No code may change `row_version` without writing the event in the same transaction.

### 5.3 Identifiers and time

| Field | Meaning |
|---|---|
| `correlation_id` | **One per HTTP request.** The server makes a new UUID for each request and puts it on everything that request writes: the event and the audit record. It is not a goal id and is not shared between commands; `aggregate_id` already links a goal's events. S01 does this for `goal.created`. Per request rather than per goal is the recommendation of `docs/roadmap/README.md` §4.1 *(proposal)*. |
| `causation_id` | The `event_id` of the event that directly caused this one. **`null` for every S02 event**, because a person's request caused it, not an event. A later system-made event sets it to the causing event's id and copies that event's `correlation_id`. |
| `trace_id` | The request id returned in `x-request-id`. |
| `occurred_at_utc` | The database's `now()` of the transaction. S01's `goal.created` uses the API host's clock, so times across the two are not comparable. Order events by `aggregate_version`, never by time. |

None of these is ever taken from the client. An idempotent replay writes nothing and so creates no new ids.

---

## 6. Audit records

### 6.1 When

A **refused command** (D-36) is a request to this route that was authenticated for a known tenant and then answered with a 4xx, whether or not its body could be read.

| Outcome | Records | Transaction |
|---|---|---|
| Applied | one, `applied` | Same transaction as the change, the event and the key (D-32). If any part fails, all roll back. |
| No change | one, `no_change` (D-34) | Same transaction as the key. No event. |
| Refused | one, `refused` (D-36) | The command's transaction is rolled back first, so no change, event or key remains. The record is then written in its own tenant transaction **before** the response is sent. If that write fails, the answer is 503 `dependency_unavailable`, never an unrecorded refusal. |
| Replay of a stored 200 | none | Nothing new happened. The access log shows it. |

### 6.2 Content

| Field | Value |
|---|---|
| `record_version` | `1` |
| `audit_id`, `tenant_id` | server-made UUID; tenant of the principal |
| `occurred_at_utc` | database `now()` |
| `request_id`, `correlation_id` | §5.3 |
| `actor_type`, `actor_id` | `agent` if the token's only known role is `agent`, else `human`; opaque principal id |
| `actor_roles` | the token's **known** role names, sorted; unknown names are dropped |
| `action` | `goal.command` |
| `command` | `pause`, `resume`, `cancel`; `null` if refused before parsing or not one of the three |
| `goal_id` | the id in the path, lower case; `null` if it is not a UUID. It may name a goal that is not in this tenant, so it is a recorded value and not a reference |
| `expected_row_version`, `reason_code` | from the request, only after step 8 passed; otherwise `null` |
| `outcome` | `applied`, `no_change`, `refused` |
| `refusal_reason` | one value from §6.3 if refused, otherwise `null` |
| `error_code` | the `ErrorV1.code` returned; `null` if not refused |
| `from_status`, `to_status`, `row_version` | status before, status after, version after. Refused at step 10 or 11: `from_status` and `row_version` are the current values and `to_status` is `null`. Refused earlier: all `null` |
| `event_id` | the event written, otherwise `null` |
| `alert` | `invalid_previous_state` or `null` |

Never recorded: body text, unknown field names or values, the raw `Idempotency-Key`, the token, the goal's intent, exception text. A value that failed validation is recorded as `null`, not as sent.

For a later hash chain, the canonical form of a record is the RFC 8785 JSON of exactly these fields *(proposal, `docs/roadmap/README.md` §4.1; the chain itself is not S02)*.

**Example E8, refused resume by a supervisor**

```json E8 audit
{
  "record_version": 1,
  "audit_id": "a0d17000-0000-4000-8000-000000000008",
  "tenant_id": "0b6f5d3c-1111-4aaa-9bbb-000000000001",
  "occurred_at_utc": "2026-12-25T10:05:00Z",
  "request_id": "req-synthetic-0108",
  "correlation_id": "c0ffee00-0000-4000-8000-000000000108",
  "actor_type": "human",
  "actor_id": "synthetic-principal-0002",
  "actor_roles": ["enterprise_supervisor"],
  "action": "goal.command",
  "command": "resume",
  "goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01",
  "expected_row_version": null,
  "reason_code": null,
  "outcome": "refused",
  "refusal_reason": "step_up_unavailable",
  "error_code": "forbidden",
  "from_status": null,
  "to_status": null,
  "row_version": null,
  "event_id": null,
  "alert": null
}
```

### 6.3 Fixed list of refusal reasons

| `refusal_reason` | Step | Returned code | When |
|---|---|---|---|
| `tenant_not_active` | 4 | `forbidden` | The tenant is suspended, at step 4 or when re-read in the transaction |
| `agent_not_permitted` | 4 | `forbidden` | The token's only known role is `agent`. With a human role it is 401 and has no record (§3.1) |
| `capability_missing` | 4 | `forbidden` | No role that may send any command |
| `rate_limited` | 5 | `rate_limited` | Only by the test hook in S02 |
| `body_invalid` | 6 | `validation_failed` | Not strict JSON, or not an object |
| `idempotency_key_invalid` | 6 | `validation_failed` | Missing, repeated or malformed |
| `step_up_unavailable` | 6a | `forbidden` | Resume by a token that holds `enterprise_supervisor` (D-35) |
| `command_not_permitted` | 6a | `forbidden` | Resume without a role that may resume |
| `idempotency_key_conflict` | 7 | `idempotency_key_conflict` | §1.3 rule 3, also when found by a race inside the transaction |
| `validation_failed` | 8 | `validation_failed` | Path id or body fields |
| `goal_not_found` | 9 | `not_found` | Unknown, or in another tenant; the record does not say which |
| `version_conflict` | 10 | `version_conflict` | Stale version, or lost race |
| `goal_closed` | 11 | `invalid_transition` | Goal is `completed`, `failed` or `cancelled` |
| `goal_not_paused` | 11 | `invalid_transition` | Resume of `accepted`, `planning`, `running`, `awaiting_approval`, `blocked` |
| `interrupted_status_not_resumable` | 11 | `invalid_transition` | Paused while `accepted`, `awaiting_approval` or `blocked` |
| `invalid_previous_state` | 11 | `invalid_transition` | Stored status missing or not legal, for `paused` or `paused_budget`; also sets `alert` |
| `paused_budget_pause_refused` | 11 | `invalid_transition` | §2.3 rule 3 |
| `auto_cancel_due` | 11 | `invalid_transition` | Resume of `paused_budget` once the auto-cancel is due on database time |
| `paused_budget_resume_unavailable` | 11 | `invalid_transition` | Any other resume of `paused_budget` in S02 |

For `paused_budget` resume, a refusal from `decide_paused_budget_exit` gives the reason; if it would allow the resume, the reason is `paused_budget_resume_unavailable`. The reason is never sent to the client.

### 6.4 Which refusals cannot be audited

| Refusal | Why not |
|---|---|
| 404 route, 405, 413, 415 | Decided before authentication. No trusted tenant or actor. |
| 401, including a valid token for an unknown tenant | No verified principal, or no tenant to own the record. The reason stays in the server log (D-04). |
| 401 for a token with `agent` and a human role (D-47) | The signature is valid, but the token names no single kind of actor, so there is no principal to record. The reason is in the server log (§3.1). |
| 500, 503 | Not refusals: the server did not decide. The outcome is in the log. |

Everything from step 4 on is audited, including the 429, because D-36 makes no exception. Each attempt writes one record, so a signed-in user can fill the table; S02 has no rate limiter (Q-165).

---

## 7. `GET /v1/goals/{goal_id}/events`

The paged read of a goal's committed events. The later live stream (S06) uses the same reader. The shape follows `06_REALTIME_USAGE.md` §4.2 *(proposal)*, changed where D-31 requires it.

### 7.1 Request

| Query parameter | Rule |
|---|---|
| `limit` | Optional, decimal digits without sign or leading zero, `1 … 100`, default 50 |
| `cursor` | Optional; a `next_cursor` from an earlier answer **for the same goal**; `^[A-Za-z0-9_-]{1,128}$`. Absent: from the first event |

An unknown or repeated parameter is 422. The response is always JSON; `Accept` is ignored in S02.

### 7.2 Response, 200 `GoalEventPageV1`

| Field | Meaning |
|---|---|
| `goal_id` | the goal in the path |
| `events` | oldest first, by `aggregate_version`; at most `limit` items |
| `next_cursor` | always a string: the position after the last item. On an empty page, the same position the request had. Send it to continue or to poll |
| `has_more` | `true` if more events were committed when the page was read |

Each item is a projection of the event, not the envelope: `event_id`, `event_type`, `event_version`, `aggregate_version`, `occurred_at_utc`, `actor_type`, `data`. `data` holds only the fields listed for that type:

| `event_type` | `data` |
|---|---|
| `goal.created` | `status` |
| `goal.paused`, `goal.resumed`, `goal.cancelled` | `from_status`, `to_status`, `reason_code` |

`tenant_id`, `actor_id`, `correlation_id`, `causation_id`, `trace_id` and delivery state are never returned. An event type without an entry in this table must fail a test, not be skipped silently.

**Example E9**, `GET …/events?limit=2`

```json E9 GoalEventPageV1
{
  "goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01",
  "events": [
    {
      "event_id": "7a9e4b12-0c3d-4f5e-8b6a-2d1c0e9f8a02",
      "event_type": "goal.created",
      "event_version": 1,
      "aggregate_version": 1,
      "occurred_at_utc": "2026-12-25T09:59:00Z",
      "actor_type": "human",
      "data": {"status": "accepted"}
    },
    {
      "event_id": "9d0c5a10-3b7e-4c61-8f20-5a1e6b7c8d04",
      "event_type": "goal.paused",
      "event_version": 1,
      "aggregate_version": 2,
      "occurred_at_utc": "2026-12-25T10:00:00Z",
      "actor_type": "human",
      "data": {"from_status": "accepted", "to_status": "paused", "reason_code": "operator_request"}
    }
  ],
  "next_cursor": "example-cursor-0002",
  "has_more": false
}
```

### 7.3 Cursor (D-31)

- Opaque. A client stores it and sends it back unchanged. It must not read, build or compare cursors. What stands behind it may change before S03 without a contract change.
- It must not contain or reveal any number that is shared between tenants (D-19).
- It is a position, not a permission. The path and the token decide the scope on every request.
- Server side it carries a format version, the goal id and the position, and exactly one spelling is accepted for each position. It is not signed: a forged cursor can only move the reader within a goal the caller may already read.

| Bad cursor | Answer |
|---|---|
| Wrong characters or length, not decodable, unknown format version, not the one accepted spelling | 422 `validation_failed`, `loc: ["query", "cursor"]` |
| Made for another goal | The same 422. Decided by comparing the cursor with the path, without a lookup, so it says nothing about either goal |
| Beyond the goal's last event (forged, or the database was restored) | The same 422, decided after the 404 check. An empty page would make the client wait and miss events |

The client's remedy is always to start again without a cursor and drop events it already has, by `event_id`. The cursor's value is never repeated in an error or a log.

### 7.4 Order of checks and isolation

404 route → 405 (`Allow: GET`) → 401 → 403 (tenant status, then `goal.events.read`) → 429 → 422 (path id, `limit`, `cursor`, all errors listed) → 404 goal → 422 (cursor beyond the end) → 200.

The goal lookup and the page are read in one tenant transaction. A goal of another tenant is 404 with the same body as an unknown goal, with or without a cursor. Events appear once committed; whether the relay has delivered them makes no difference and is not shown. Refused reads are not audited (D-36 is about commands).

---

## 8. Unknown fields (D-29)

| Place | Unknown field |
|---|---|
| Command body, `GoalCreateV1`, query string of `GET …/events` | **Rejected**, 422 |
| Event, **producer** side, envelope and payload | **Rejected**: the event is not written |
| Event, **consumer** side, envelope | **Rejected** |
| Event, **consumer** side, inside `payload` | **Accepted and dropped** before the handler sees the event |

This replaces the wider sentence in blueprint §9.3 ("Consumers ignore unknown additive fields"); D-38 says the ratified ruling wins.

Consumer rules:

1. Use a separate function *(name for the implementer; for example `parse_event_for_consumer`)*, never `EventEnvelopeV1` directly. That model checks the payload with the closed producer model, so it rejects what D-29 accepts. The relay never drops, adds or rewrites a field. It delivers the stored envelope and payload exactly as committed and does not parse the payload with the producer model. Unknown payload fields are dropped only inside each consumer, after delivery.
2. Tolerance never covers a known field that is missing or has a wrong type or an unknown value, an unregistered `event_type`, an unsupported `event_version`, or a number that breaks the number rule anywhere in the payload, also inside an unknown field. All of these are rejected.
3. A dropped field has no effect. An unknown `tenant_id`, `status` or `capabilities` in a payload never becomes authority. A consumer must count dropped fields in a metric; it must not log their names or values.

| # | Change to example E7 | Consumer | Producer |
|---|---|---|---|
| T1 | payload gains `"note_code": "x"` | accept, field dropped | reject |
| T2 | payload gains `"tenant_id": "<another tenant>"` | accept, field dropped; the envelope's tenant is used | reject |
| T3 | payload gains `"extra": {"a": 1.5}` | reject (number rule) | reject |
| T4 | envelope gains `"on_behalf_of": "x"` | reject | reject |
| T5 | payload without `to_status` | reject | reject |
| T6 | payload `reason_code` = `"because"` | reject | reject |
| T7 | `event_version` = 2 | reject | reject |
| T8 | `event_type` = `"goal.archived"` | reject | reject |

These rows, and examples E1 to E9, were run against a scratch prototype of the models built on contracts 0.3.2; see §13.

Consequence of rule 2: a new value for `reason_code` in events needs the consumers updated before the producer.

---

## 9. Version 0.4.0 and 0.3.x clients

0.4.0 is a MINOR change. It adds: `GoalCommandV1`, `GoalCommandResultV1`, `GoalEventPageV1` and the audit record model; the two error codes (13 → 15; D-03 allows this without v2); `COMMAND_CHECK_ORDER`; three event types; the consumer parse function; the path member of the fingerprint. It changes no existing model, status, transition, check order or stored fingerprint. One function becomes stricter: `request_fingerprint` with a parameterised template and no `path` now raises `ValueError`. No product code calls it that way today.

| 0.3.x party | Effect |
|---|---|
| Client using `POST /v1/goals` and `GET /v1/goals/{id}` | No change in requests or bodies. It can now see `paused` and `cancelled`, which are in the 0.3.x status list |
| Client that parses errors with the 0.3.x `ErrorV1` | Would fail on the two new codes, which only the new route returns. Any client must treat an unknown code as a generic failure for its status (D-03) |
| Caller whose token holds `agent` and a human role | 401 on every route, `POST /v1/goals` and `GET /v1/goals/{id}` included, where it worked before (D-47, §3.1). This is a change of the API, not of the contracts package |
| Client that uses one key on both routes | 409 on the second route, because the key space is shared |
| 0.3.x event reader | Rejects the three new types, as it should. **Deploy readers before the API.** |
| 0.3.x **API** on schema 0003 | Per the current DB design (`S02_DB_RELAY_DESIGN.md` §2.7), it cannot create goals: the outbox row needs a ledger row, so the insert fails (23503) and nothing is stored. So the API and the migration are updated together (D-51). Accepted only while everything runs locally |
| 0.4.0 `POST /v1/goals` | Must also write the `goal.created` row to `domain_events`, before the outbox row and in the same transaction. Requests and answers do not change |
| Schema downgrade from 0003 | Per the same design, refused once commands were used: an audit row, a goal that has left `accepted`, or a stored command key blocks it |
| Going back to 0.3.2 after commands were used | Not safe: old readers reject the new events, and the old API answers 500 when `POST /v1/goals` reuses a key that a command stored (§10, NEG-13) |

Work that comes with the bump, for the implementer and QA: regenerate `docs/contracts/schemas/`; update `HTTP_ERRORS.md`, `STATE_MACHINES.md` and `docs/contracts/README.md`; align the version pins (`apps/api` pins 0.3.2, the dev extra of `packages/persistence` still pins 0.3.0). These tests pin the old code set and must be widened to look at both order constants, not weakened: `test_error_codes_exact_d03_set_plus_q8_and_adr_q7` and `test_every_client_error_code_has_a_check_step` in `packages/contracts/tests/test_events_errors_approvals_packs.py`, and `test_ct028b_error_check_order_properties` in `tests/contract/test_contracts_s01.py`. One more test must change because of SR-72: `test_request_fingerprint_binds_method_route_and_body` in `packages/contracts/tests/test_jcs_hashing.py` calls the command template without a path; it must pass one, and a new case must expect the `ValueError`.

---

## 10. Negative cases

`g1` is an `accepted` goal of tenant A at version 1. `OWN`, `SUP`, `SEC` are tenant A principals with one role (`business_owner`, `enterprise_supervisor`, `security_compliance`). `OWN_B` is in tenant B. "Unchanged" means: same goal row, no new event, no new key record. Unless a row says otherwise, a refusal also has exactly one new audit record with the reason shown. States other than `accepted`, `paused`, `cancelled` need fixture rows. The security reviewer's `S02-SEC-nn` list (D-41) is separate.

**Request and idempotency**

| ID | Do | Expect |
|---|---|---|
| NEG-01 | Body without each required field in turn; `command` = `"Pause"`, `"stop"`, `1`, `null` | 422 `validation_failed`; unchanged; `validation_failed` |
| NEG-02 | Body plus each of `tenant_id`, `status`, `actor_type`, `previous_state`, `note` | 422; the field's name and value appear in no response, audit record or log |
| NEG-03 | `expected_row_version` = `0`, `-1`, `"1"`, `true`, `2147483648` | 422, never 500 |
| NEG-04 | `expected_row_version` = `1.0`, `1e0`, `-0` | 422 at parsing; `body_invalid` |
| NEG-05 | Each `reason_code` with each command not allowed in §1.1; an unknown value; a sentence | 422; the sentence is stored nowhere |
| NEG-06 | `Idempotency-Key` missing, repeated, 7 characters, or containing a space | 422; `idempotency_key_invalid` |
| NEG-07 | Path id `not-a-uuid`, unused key; then the same path with a used key | 422, then 409 `idempotency_key_conflict`; audit `goal_id` is null in both |
| NEG-08 | E1 twice, same key | Two equal 200 bodies; one event; version 2; one audit record |
| NEG-09 | E1; then cancel with a new key; then E1 again with its first key | The stored `paused` answer; the goal stays `cancelled` |
| NEG-10 | E1's key and body sent to **another goal** of tenant A | 409 `idempotency_key_conflict`; the second goal is unchanged. Never goal 1's 200 |
| NEG-11 | Same key, other body; same key, other principal of tenant A | Two identical 409 bodies except `request_id` |
| NEG-12 | Refused command (stale version), then the **same key** with the right version | 409, then 200: a refusal does not reserve the key |
| NEG-13 | A key stored by a command, sent to `POST /v1/goals` (no audit record: not a command); and the reverse | 409 both ways. Never 500: today `store.py` parses the stored body as a goal answer *before* comparing the fingerprint |
| NEG-14 | 20 concurrent identical requests | 20 equal 200s; one event; one audit record |

**States and versions**

| ID | Do | Expect |
|---|---|---|
| NEG-15 | Every refused cell of §2.1 with a current version | 409 `invalid_transition`; unchanged; the reason from §6.3 |
| NEG-16 | Each of the 30 cells, on goals at version 2 or more, with a version one too low and one too high | 409 `version_conflict` in all, also for the two *no change* cells and closed goals |
| NEG-17 | Pause `g1`, then resume it | 409 `invalid_transition`; `interrupted_status_not_resumable`; then cancel gives 200 |
| NEG-18 | Resume goals paused while `awaiting_approval` and while `blocked` | As NEG-17 |
| NEG-19 | Resume a `paused` goal whose stored status is missing, `failed`, `cancelled`, `Planning` | 409; `invalid_previous_state` with alert; the status is still `paused`. Cancel gives 200, with alert. **Set-up:** the decision in the contract package, or a throwaway database whose owner role has dropped the constraints. Not end to end on the normal schema, which makes such rows impossible |
| NEG-20 | Pause a paused goal (interrupted status `running`), then resume | 200 with `event_id` null and version unchanged; the resume goes to `running`, so the second pause did not overwrite the stored status |
| NEG-21 | `paused_budget`: pause; resume with 1 day elapsed; resume with 7 days elapsed; resume with a corrupt stored status | 409 each, with reasons `paused_budget_pause_refused`, `paused_budget_resume_unavailable`, `auto_cancel_due`, `invalid_previous_state` (alert). Changing the API host's clock changes nothing |
| NEG-22 | Cancel `paused_budget` at 1 day, at 8 days, and with a corrupt stored status | 200 each; the last one with alert. **Set-up of the corrupt case:** as NEG-19 |
| NEG-23 | 20 concurrent pauses, different keys, all `expected_row_version` 1 | One 200; 19 × 409 `version_conflict`; version 2; one event |
| NEG-24 | Pause and cancel at the same time, both with version 1 | One 200, one `version_conflict`; one event; no 5xx |

**Who and where**

| ID | Do | Expect |
|---|---|---|
| NEG-25 | Every row of §3 with every command, on an existing and on an unknown goal | Exactly the table; the 403 bodies are identical in both cases |
| NEG-26 | Tokens `[business_owner, enterprise_supervisor]` resume; `[agent, superadmin]` pause; `[business_owner, superadmin]` pause | 403 `step_up_unavailable`; 403 `agent_not_permitted`; 200. `agent` with a human role: NEG-62 |
| NEG-27 | `OWN_B` commands `g1`; `OWN_B` commands a random UUID | Identical 404s; `g1` unchanged; one `goal_not_found` record each in tenant **B**, none in A |
| NEG-28 | Accepted command, suspend the tenant, replay it | 403, never the stored 200; `tenant_not_active` |
| NEG-29 | `OWN` resumes a fixture goal (200); the same principal, now `enterprise_supervisor`, replays it | 403, never the stored 200 |
| NEG-30 | No token; bad signature; unknown tenant | 401, identical bodies; no audit record in any tenant |

**Order.** One request that fails both checks of each pair; the first one wins.

| ID | Pair | Request |
|---|---|---|
| NEG-31 | 422 parse before 403 command | `SUP` sends `{"command":"resume","expected_row_version":1.0,…}` |
| NEG-32 | 403 command before 409 key | `SUP` sends a resume with a key that another principal used |
| NEG-33 | 403 command before 422 validation | `SUP` sends `{"command":"resume"}` only |
| NEG-34 | 409 key before 422 validation | `OWN` sends a used key with an unknown field |
| NEG-35 | 422 validation before 404 | Unknown goal and `reason_code` `"x"` |
| NEG-36 | 409 version before 409 transition | Resume of a `completed` goal with a stale version: `version_conflict` |
| NEG-37 | 405 | `GET …/commands` gives `Allow: POST`; `POST …/events` gives `Allow: GET`; no body byte is read |

**Atomicity, audit, events**

| ID | Do | Expect |
|---|---|---|
| NEG-38 | Fault after the goal update; after the event insert; after the audit insert (before commit) | 503 each; goal, event, key and audit all absent; a retry with the same key gives 200 |
| NEG-39 | Fault in the audit write of a refused command | 503, not the 409; unchanged |
| NEG-40 | Put marker text into the token, the key, an unknown field and the goal's intent; run applied and refused commands | No marker in any event, audit record or log |
| NEG-41 | Rows T1 to T8 of §8 | As the table; in T2 no row of the other tenant is read or written |
| NEG-42 | Read all events of a goal after a random mix of commands | `aggregate_version` is 1 … `row_version` without gaps, one event each |

**Event read**

| ID | Do | Expect |
|---|---|---|
| NEG-43 | `limit` = `0`, `101`, `-1`, `+5`, `05`, `1.0`, empty; `limit` twice; `foo=1` | 422 |
| NEG-44 | Cursor empty, 129 characters, with `=`, random text, one character changed, `goal_id` in upper case inside it | 422, value not repeated |
| NEG-45 | Cursor of goal 1 sent for goal 2 of the same tenant; for a goal of tenant B; for an unknown goal | The same 422 in all three |
| NEG-46 | A forged cursor for position 999 | 422 on the caller's own goal; for a goal of tenant B, the 404 of an unknown goal |
| NEG-47 | `OWN_B` reads the events of `g1` with no cursor | 404, identical to an unknown goal |
| NEG-48 | Read with `limit=1` to the end while commands commit | No event missed or repeated; `next_cursor` on an empty page continues correctly |
| NEG-49 | Stop the relay, send a command, read | The event is there |
| NEG-50 | Search every item for tenant id, principal id, correlation id, request id | None |

**Added by the security review (SR-73)**

| ID | Do | Expect |
|---|---|---|
| NEG-51 | Body with two `command` members, `"pause"` then `"resume"`, sent by `SUP` | 422 at parsing, `body_invalid`; step 6a is never reached |
| NEG-52 | `SUP` resumes a `running` goal, an unknown goal, and a goal of tenant B | Three 403s, identical except `request_id`; each `step_up_unavailable`, recorded in tenant A |
| NEG-53 | `GET …/events` with each role of §3, and with `[business_owner, agent]` | As the table in §3 for single roles. The mixed token gets 401 (D-47; details in NEG-63) |
| NEG-54 | Decode the cursors (test code only) of a goal in tenant A and a goal in tenant B, both at the same position | Each holds only the format version, the goal id and the per-goal position; the two differ only in the goal id (D-19) |
| NEG-55 | The same `Idempotency-Key` value in tenant A and in tenant B, each for its own goal | Two independent 200s, two events |
| NEG-56 | E1, then the same key and body with the path id in upper case | Replay: the same 200, one event. Also at unit level: both spellings give the §1.3 vector; a missing, extra or misnamed `path` key raises `ValueError`; every S01 vector is unchanged |
| NEG-57 | 413, 415 and 401 on the command route; then one 429 forced by the test hook | No audit record for the first three; exactly one `rate_limited` record for the 429 |
| NEG-58 | Refused commands with a body near 64 KiB: long unknown fields, a long `reason_code`, a long `command` | The audit record is within one fixed size limit whatever the request size; values that failed validation are `null` |
| NEG-59 | A committed event row whose payload has an unknown field (test fixture) goes through the relay | At the consumer boundary the payload is byte-equal to the committed row; the field is dropped only inside the consumer, and counted (SR-71) |

**Agent and person in one token (D-47)**

`MIX` is a correctly signed tenant A token with the same `sub` as `OWN` and the roles `[business_owner, agent]`. "The 401" is the response to a bad signature: same status, body and headers except the request id. In every row: no write in any table, no audit record in any tenant, and `auth_reason` = `agent_with_human_role` in the access log only.

| ID | Do | Expect |
|---|---|---|
| NEG-60 | `POST /v1/goals` by `MIX`: a valid goal with a new key; then `OWN`'s stored key and body | The 401 both times, never the stored 202. `OWN` still gets its replay |
| NEG-61 | `GET /v1/goals/{id}` by `MIX`: `g1`, a goal of tenant B, an unknown id, `not-a-uuid` | The 401 in all four |
| NEG-62 | Command route by `MIX`: pause, resume and cancel on `g1` and on an unknown goal; then `OWN`'s stored key and body | The 401 each time, never the stored 200; `g1` unchanged |
| NEG-63 | `GET …/events` by `MIX`: without a cursor, with a valid one, with a malformed one | The 401 in all three |
| NEG-64 | On all four routes: `agent` with each human role, with all four, in both orders, with a repeated `agent`, with an added unknown role | The 401 each time |
| NEG-65 | Controls on all four routes: `[agent]`; `[agent, superadmin]`; `[business_owner, enterprise_supervisor]` | The first two: 403. The third: not affected, except that resume stays 403 |
| NEG-66 | Order, by `MIX`: a wrong method; a body over 64 KiB; `text/plain`; a tenant that is suspended; a body that is not JSON | 405, 413, 415, the 401, the 401. No `auth_reason` in the first three, because the token is not read |
| NEG-67 | Add a role to `ROLE_CAPABILITIES` without calling it human or agent (test copy) | The classification test fails and names the role |

---

## 11. Open questions for the orchestrator

Question IDs are those of `docs/architecture/ADR_QUESTIONS.md`; rulings are in `docs/decisions/S02-ratified.md` §4.

### 11.1 Ruled by the owner on 2026-12-25

| Ruling | Question | Review label | Rule | Where |
|---|---|---|---|---|
| D-43 | Q-154 | O1 | On the command route, permission is checked a second time after the 422 parse and before the idempotency lookup. Amends Q-71 for this route only | §4.2, step 6a |
| D-44 | Q-155 | O2 | The fingerprint also covers the goal id. Amends D-01 for routes that carry a goal id | §1.3 |
| D-45 | Q-156 | O3 | No resume can succeed through the product until S03. Tested with synthetic fixture goals only, and the gate evidence says so | Introduction, §2.2 |
| D-46 | Q-157 | O4 | Resume of a `running` goal is refused; `planning` is refused as the design default | §2.1, §2.3 rule 6 |
| D-47 | Q-158 | SR-76 | A token with `agent` and a human role is refused on every route. Changes S01 behaviour | §3.1 |
| D-51 | Q-162 | — | The API and the migration are updated together, while everything is local | §9 |

**Alternatives not chosen.** For D-43: the command in the route (`POST /v1/goals/{goal_id}/commands/resume`), which would have needed three routes instead of the single endpoint of `CAPABILITY_POLICY.md` §3. For D-44: a required body field `goal_id` equal to the path. It would also have needed a change to the Q-71 order, because the replay lookup (step 7) runs before validation (step 8) and could return another goal's stored 200 (review §5.3).

### 11.2 Still open, with a default that applies

| ID | Question | Default applied | For |
|---|---|---|---|
| Q-164 | How does a goal paused while `blocked` continue? | Resume refused, cancel allowed; nothing can write `blocked` in S02 | Owner, before the stage that writes `blocked` |
| Q-165 | Are refusals audited without limit when no rate limiter exists, and are a real limiter's 429s audited? | All are audited, as D-36 says. Accepted for local S02 as risk SR-75 (§14) | Security reviewer and owner, before the first non-local deployment |
| Q-171 | Event page size 50, maximum 100, and no `actor_id` in the event read? | As written | Orchestrator default |

### 11.3 Confirmed by the security reviewer

The `reason_code` list, required and not tied to a role (§1.1; review §3.2). `enterprise_supervisor` blocks resume whatever other role the token holds (§3; review §3.2).

---

## 12. What this contract needs from the database design

For `S02_DB_RELAY_DESIGN.md`. These are requirements, not a schema.

1. An interrupted status on the goal that can hold `accepted`, `planning`, `running`, `awaiting_approval` **and `blocked`**. It is set while the goal is `paused`, `paused_budget` or `blocked`. Every exit to another status clears it, cancel included; pausing a `blocked` goal replaces it with `blocked`.
2. One idempotency key space for both routes, in a table the D-37 purge covers. D-37 limits the purge role to `goal_requests`; a separate command table would not be covered. `goal_requests` today accepts only `response_status = 202`.
3. Goal change, event (both tables of D-30), key record and audit record in one transaction; a refusal's audit record in its own. *(This design's proposal.)* The refused command's transaction has ended by rollback before the audit transaction starts, and the audit transaction changes nothing else. If that write fails, the failure is logged and counted in a metric, without request content, and the caller gets 503 (§6.1, NEG-39).
4. An audit `goal_id` **without a foreign key** to `goals`: it may name a goal that is not in this tenant.
5. An audit write for a suspended tenant must succeed.
6. The event read uses the permanent ledger. Goals created before S02 have their `goal.created` only in `outbox_events`, so the ledger needs those rows too, or the first page lacks version 1.
7. No path that changes `row_version` without an event.
8. A relay that delivers the stored envelope and payload unchanged (SR-71).

---

## 13. Checked, and not checked

Checked on 2026-12-25 by running scratch Python (outside the repository) with `/home/user/crm/.venv/bin/python` and contracts 0.3.2: the table in §2.4; the resume pairs in §2.4; the equal and the bound fingerprints in §1.3; examples E1 to E9 and rows T1 to T8 against a prototype of the models.

Checked again on the same day after the security review, in the same way: both goal vectors, also with the id in upper case; the S01 golden vector, unchanged; the `ValueError` cases of SR-72 rule 1 in a prototype; and that a body with two `command` members is refused by the 0.3.2 parser (`json_duplicate_key`). The other cases NEG-51 to NEG-59 have not been run.

For D-47, on the same day, with `apps/api/.venv/bin/python`, the repository's `verify_synthetic_token` and a throwaway key: today `[business_owner, agent]` is accepted and holds both goal capabilities. With the check of §3.1 added in a scratch wrapper, 45 of 45 mixed role lists were refused; `[agent]`, `[agent, superadmin]`, `[business_owner, superadmin]` and `[business_owner, enterprise_supervisor]` still authenticated; a token that was expired and mixed gave the reason `expired`. NEG-60 to NEG-67 have not been run against an API.

Not checked: no product code, migration or test for this contract exists. Locking, race and rollback behaviour, the audit writes, and the 404 timing are design statements until the tests of §10 run.

**Where this differs from the proposals.** Pausing a paused goal succeeds (D-34), against case TR2 of `02_ARCHITECTURE.md`. An unknown `tenant_id` or `status` inside an event payload is dropped, not rejected (D-29), against part of proposed row S02-SEC-09 of `03_SECURITY.md`. The cursor is opaque (D-31), against the `after=<seq>` form of `06_REALTIME_USAGE.md`. `goal.planning_started`, `goal.blocked` and `goal.failed` are not S02 events (D-33).

---

## 14. Conditions from the security review

From `S02_SECURITY_REVIEW.md` §3.4. The implementation tickets must carry M1 to M5; each must be met before S02 code merges.

| ID | Condition |
|---|---|
| M1 | The 0.4.0 store compares principal and fingerprint **before** it parses a stored body, on both routes (NEG-13). The fingerprint covers the route; `goal_requests` has no route column. The `goal_requests` CHECK on the response status is widened only to the two statuses actually used, 202 and 200. |
| M2 | A test derives `COMMAND_CHECK_ORDER` from `ERROR_CHECK_ORDER`: the same steps in the same order, with only 6a, 9, 10 and 11 inserted. It is not an independent list. The three tests named in §9 that pin the code set are widened, not weakened. |
| M3 | Every consumer counts dropped payload fields in a metric without names or values, so that a producer bug or tampering is visible (§8, rule 3). |
| M4 | Every point in `S02_SECURITY_REVIEW.md` §3.6 is checked in the review of `S02_DB_RELAY_DESIGN.md`. |
| M5 | The security reviewer writes the `S02-SEC-nn` test list (D-41), covering SR-71 to SR-73, before the first S02 code pull request. |

**Accepted risk SR-75 (Low).** Refusals are audited without limit while no rate limiter exists. Accepted by the security reviewer for local S02 with synthetic data only. **It expires at the first non-local deployment.** By then a limiter must sit in front of the audited refusals, and how a 429 is audited must be decided (Q-165).
