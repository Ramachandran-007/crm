# Revenue OS Contracts (package 0.6.0)

**Status:** S00 baseline amended by the ratified pre-S01 contract amendments
(`docs/decisions/S01-ratified.md` §6, items 1–7, package 0.2.0) and by the later owner rulings
(§8, §8.2; execution step §8.3(1), package 0.3.0), the third owner ruling set (§8.4: Q-66 (ADR-Q7),
Q-85 (Q-11), Q-86 (Q-12), Q-87 (Q-13); package 0.3.1) and the fourth owner ruling set (§8.5: SR-17, Q-86 details,
tzdata, Q-96 (Q-14), Q-95 (Q-11a); plus reviewer finding SR-16; package 0.3.2), and by the S02 rulings (`docs/decisions/S02-ratified.md`; package 0.4.0), the S03
rulings (`docs/decisions/S03-ratified.md`; package 0.5.0) and the S04 rulings (`docs/decisions/S04-ratified.md`; package **0.6.0**, see §7 changelog). These are contracts only; the services that use them live elsewhere. Source of truth: `packages/contracts/src/revenueos_contracts`
(Pydantic v2). Everything in `schemas/` is **generated** by
`packages/contracts/scripts/export_schemas.py`, so do not edit those files by hand.

Authoritative spec: `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §2.2, §9, §10, as
amended by `docs/decisions/S01-ratified.md` (D-01…D-25) and `docs/decisions/S02-ratified.md` (D-26 and
later), which win where they disagree with it.

## 1. Contract index

| Contract | Python name | JSON Schema | Direction | Used by |
|---|---|---|---|---|
| Goal create request (`POST /v1/goals`) | `GoalCreateV1` | `schemas/goal_create.v1.json` | client → API | S01 |
| Goal accepted (`202`, also replayed verbatim) | `GoalAcceptedV1`, `GoalNextV1`, `goal_href` | `schemas/goal_accepted.v1.json` | API → client | S01 |
| Goal read (`GET /v1/goals/{id}`) | `GoalReadV1` | `schemas/goal_read.v1.json` | API → client | S01 |
| Goal command request (`POST /v1/goals/{goal_id}/commands`) | `GoalCommandV1`, `GoalCommand`, `CommandReasonCode`, `COMMAND_REASON_CODES`, `GOAL_COMMANDS_ROUTE` | `schemas/goal_command.v1.json` | client → API | S02 |
| Goal command result (`200`, also replayed verbatim) | `GoalCommandResultV1` | `schemas/goal_command_result.v1.json` | API → client | S02 |
| Command decision (30-row state table) | `decide_goal_command`, `GoalCommandDecision`, `CommandOutcome`, `INTERRUPTED_GOAL_STATUSES`, `RESUMABLE_INTERRUPTED_STATUSES` | see [`STATE_MACHINES.md`](STATE_MACHINES.md) | domain | S02 |
| Refusal reasons (audit only) | `CommandRefusalReason`, `REFUSAL_CHECK_STEPS`, `REFUSAL_ERROR_CODES` | in `audit_record.v1` | API | S02 |
| Audit record of a command | `AuditRecordV1`, `ActorRole`, `AUDIT_RECORD_MAX_BYTES` | `schemas/audit_record.v1.json` | API → `audit_log` | S02 |
| Event page (`GET /v1/goals/{goal_id}/events`) | `GoalEventPageV1`, `GoalEventItemV1`, `build_goal_event_page`, `project_goal_event`, `EVENT_PAGE_DATA`, `GOAL_EVENTS_ROUTE` | `schemas/goal_event_page.v1.json` | API → client | S02 |
| Event page query and opaque cursor | `parse_goal_events_query`, `encode_event_cursor`, `decode_event_cursor`, `InvalidEventCursorError` | pattern `^[A-Za-z0-9_-]{1,128}$` | client → API | S02 |
| Payloads of the system events | `GoalPlanningStartedPayloadV1`, `GoalFailedPayloadV1`, `SystemReasonCode`, `SYSTEM_EVENT_TYPES`, `GOAL_WORKFLOW_ACTOR_ID`, `system_event_allowed_from` | `schemas/event_payload.goal_planning_started.v1.json`, `schemas/event_payload.goal_failed.v1.json` | workflow → ledger, outbox | S03 |
| Goal workflow: ID | `goal_workflow_id`, `parse_goal_workflow_id`, `InvalidGoalWorkflowIdError` | `goal/<tenant_id>/<goal_id>` | relay, workflow, activities, monitor | S03 |
| Goal workflow: inputs | `GoalRef`, `GoalTransitionInput`, `SyntheticStepInput` | `schemas/goal_ref.v1.json`, `goal_transition_input.v1.json`, `synthetic_step_input.v1.json` | in the Temporal history | S03 |
| Goal workflow: answers | `Snapshot`, `SnapshotOutcome`, `GoalWorkflowState` | `schemas/goal_snapshot.v1.json`, `goal_workflow_state.v1.json` | in the Temporal history | S03 |
| Goal workflow: names | `GOAL_WORKFLOW_TYPE`, `GOAL_TASK_QUEUE`, `GOAL_CHANGED_SIGNAL`, `GOAL_STATE_QUERY`, `GoalActivity`, `NOT_THIS_GOAL`, `SYNTHETIC_STEPS` | none | relay, workers, monitor | S03 |
| Payloads of the S04 system events | `GoalPlanAcceptedPayloadV1`, `GoalBlockedPayloadV1`, `GoalBudgetPausedPayloadV1`, `GoalBudgetExpiredPayloadV1` | `schemas/event_payload.goal_{plan_accepted,blocked,budget_paused,budget_expired}.v1.json` | workflow → ledger, outbox | S04 |
| Answer of the Revenue Director | `read_plan_answer`, `PlanAnswerV1` (`PlanV1`, `NeedsClarificationV1`, `CannotPlanV1`), `PlanTaskV1`, `AnswerRefused`, `AnswerRefusalCode` | `schemas/plan_answer.v1.json` | model → agent process, `use_run` | S04 |
| Limits of a plan against money and deadline | `check_plan_limits`, `plan_budget_minor`, `plan_chain_seconds` | §4.2 below | `use_run` | S04 |
| Answer of a specialist | `read_step_answer`, `StepAnswerV1` (`ToolRequestV1`, `FinishV1`), `TOOL_ARGUMENTS`, `AGENT_TOOLS`, `ToolName`, `SpecialistAgent` | `schemas/step_answer.v1.json` | model → agent process, gateway | S04 |
| Runs: phases and activity types | `PLAN_PHASE`, `task_phase`, `parse_phase`, `PHASE_PATTERN`, `ModelCallInput`, `RunAnswer`, `RunOutcome`, `RUN_OUTCOMES`, `AGENT_TASK_QUEUE` | `schemas/model_call_input.v1.json`, `run_answer.v1.json` | in the Temporal history | S04 |
| Value lists of migration 0005 | `ClaimedBy`, `ModelCallOutcome`, `REFUSAL_CODES`, `CallFailureCode`, `SettlementOutcome`, `PolicyDecision`, `PolicyPhase`, `PolicyReasonCode` | §4.2 below | persistence, usage, policy, agents | S04 |
| Bounds of plans, calls and tools | module `agent_limits`: `MAX_PLAN_TASKS`, `MODEL_CALL_LIMIT_SECONDS`, `RUN_SECONDS` and others | n/a | all S04 packages | S04 |
| Prices and the fixed estimate | `MODEL_CALL_ESTIMATE_MINOR`, `model_cost_minor`, `MOCK_PRICES`, `PriceTable` | n/a | usage, API, `use_run` | S04 |
| Error body (all non-2xx) | `ErrorV1`, `ErrorCode` | `schemas/error.v1.json` | API → client | S01 |
| `Allow` on 405 (Q-66 (ADR-Q7)) | `ALLOW_HEADER_ERROR_CODES`, `requires_allow_header` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) §1 | API | S01 |
| Safe 422 details / 422 code choice | `safe_validation_details`, `error_code_for_validation`, `is_unsupported_goal_type` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) §4 | API | S01 |
| Event envelope `revenueos.event.v1` | `EventEnvelopeV1` | `schemas/event_envelope.v1.json` | outbox → consumers | S01 (write), S02 (relay) |
| Envelope ↔ `outbox_events` columns | `OUTBOX_COLUMN_MAP`, `envelope_row`, `OUTBOX_COLUMNS`, `OUTBOX_RELAY_COLUMNS` | §5 below | persistence | S01 |
| Other S02 columns | `OUTBOX_RELAY_READ_COLUMNS`, `DOMAIN_EVENTS_COLUMNS`, `AUDIT_LOG_COLUMN_MAP`, `GOAL_TRANSITION_COLUMNS`, `CONSUMER_INBOX_COLUMNS` and the value lists beside them | §5.1 below | persistence, relay, API | S02 |
| `goal.created` payload | `GoalCreatedPayloadV1` | `schemas/event_payload.goal_created.v1.json` | outbox → consumers | S01 |
| `goal.paused`, `goal.resumed`, `goal.cancelled` payloads | `GoalPausedPayloadV1`, `GoalResumedPayloadV1`, `GoalCancelledPayloadV1` | `schemas/event_payload.goal_{paused,resumed,cancelled}.v1.json` | outbox → consumers | S02 |
| Event parsing for consumers (D-29) | `parse_event_for_consumer` | §4.1 below | consumers | S02 |
| Goal lifecycle | `GoalStatus`, `GOAL_TRANSITIONS`, `can_transition` | see [`STATE_MACHINES.md`](STATE_MACHINES.md) | domain | S01 (`accepted` only), S02+ |
| `paused_budget` exits (Q-86 (Q-12), §8.5) | `decide_paused_budget_exit`, `PausedBudgetExitDecision`, `PausedBudgetExitReason`, `PausedBudgetAlert`, `can_exit_paused_budget` (bool wrapper), `resume_target`, `paused_budget_auto_cancel_due`, `PAUSED_BUDGET_AUTO_CANCEL_AFTER`, `PAUSED_BUDGET_RESUMABLE_STATES` | see [`STATE_MACHINES.md`](STATE_MACHINES.md) | domain | S04 |
| Approval request (server-authored card) | `ApprovalRequestV1`, `ApprovalScopeV1` | `schemas/approval_request.v1.json` | API → client | later (outbound disabled) |
| Approval decision (`POST /v1/approvals/{id}/decision`) | `ApprovalDecisionV1` | `schemas/approval_decision.v1.json` | client → API | later |
| Industry pack manifest (`pack.yaml`) | `IndustryPackManifestV1` | `schemas/industry_pack_manifest.v1.json` | repo config → kernel | later |
| Strict body parsing | `parse_json_strict`, `CanonicalJsonError`, `CanonicalJsonReason` | n/a | API | S01 |
| Canonical JSON (RFC 8785) | `jcs_canonicalize`, `canonical_json` | n/a | API, approvals | S01 |
| Request hash / fingerprint | `canonical_request_hash`, `request_fingerprint` | n/a | API | S01 |
| `Idempotency-Key` header | `validate_idempotency_key` | pattern `^[A-Za-z0-9_-]{8,128}$` | client → API | S01 |
| HTTP status ↔ error code | `HTTP_STATUS_BY_ERROR_CODE`, `RETRY_AFTER_ERROR_CODES` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) | API | S01 |
| Error precedence (routing + Q-71 (Q-9)) | `ERROR_CHECK_ORDER`, `ErrorCheck` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) §2 | API, QA | S01 |
| Error precedence of the command route (D-43) | `COMMAND_CHECK_ORDER` | see [`HTTP_ERRORS.md`](HTTP_ERRORS.md) §2.3a | API, QA | S02 |
| Money | `AmountMinor`, `Currency`, `DecimalString` | in each schema | all | S01 |
| Spend caps (Q-70 (Q-8)) | `SPEND_CAP_PER_GOAL_MINOR`, `SPEND_CAP_PER_TENANT_DAY_MINOR`, `SPEND_CAP_GLOBAL_MONTH_MINOR`, `SPEND_CAP_CURRENCY` | n/a | budget layer | constants now; enforced S04 |
| Remaining budget / reservation (Q-85 (Q-11)) | `window_remaining_minor`, `remaining_budget_minor`, `reservation_allowed` | n/a | budget layer | pure functions now; enforced S04 |
| Cap windows / `Retry-After` (Q-87 (Q-13)) | `SPEND_WINDOW_TZ`, `SpendWindow`, `window_start_utc`, `window_reset_utc`, `retry_after_seconds` | n/a | budget layer, API | pure functions now; enforced S04 |
| Spend-window zone (tzdata, §8.5) | `load_spend_window_zone`, `SpendWindowZoneError`, `SpendWindowZoneErrorReason` | n/a | API (startup refusal), budget layer | S01 (startup), S04 |

Stable S01 import surface (QA, API and persistence agents rely on these names):

```python
from revenueos_contracts import (
    GoalCreateV1, GoalAcceptedV1, GoalReadV1, ErrorV1, ErrorCode,
    EventEnvelopeV1, canonical_request_hash, validate_idempotency_key,
    # added by the pre-S01 amendments
    parse_json_strict, CanonicalJsonError, request_fingerprint,
    OUTBOX_COLUMN_MAP, safe_validation_details, error_code_for_validation,
    # added in 0.3.0
    ERROR_CHECK_ORDER, ErrorCheck,
    SPEND_CAP_PER_GOAL_MINOR, SPEND_CAP_PER_TENANT_DAY_MINOR, SPEND_CAP_GLOBAL_MONTH_MINOR,
    # added in 0.3.1
    requires_allow_header, ALLOW_HEADER_ERROR_CODES,
    resume_target, can_exit_paused_budget, paused_budget_auto_cancel_due,
    PAUSED_BUDGET_AUTO_CANCEL_AFTER,
    remaining_budget_minor, reservation_allowed, window_remaining_minor,
    SPEND_WINDOW_TZ, SpendWindow, window_start_utc, window_reset_utc, retry_after_seconds,
    # added in 0.3.2 (can_exit_paused_budget / paused_budget_auto_cancel_due now take db_now=)
    decide_paused_budget_exit, PausedBudgetExitDecision, PausedBudgetExitReason, PausedBudgetAlert,
    load_spend_window_zone, SpendWindowZoneError, SpendWindowZoneErrorReason,
    # added in 0.4.0 (full list: revenueos_contracts.__all__)
    GoalCommandV1, GoalCommandResultV1, decide_goal_command, COMMAND_CHECK_ORDER,
    CommandRefusalReason, REFUSAL_ERROR_CODES, AuditRecordV1, AUDIT_LOG_COLUMN_MAP,
    parse_event_for_consumer, parse_goal_events_query, build_goal_event_page,
    InvalidEventCursorError, OUTBOX_RELAY_READ_COLUMNS, DOMAIN_EVENTS_COLUMNS,
    # added in 0.5.0
    GoalRef, Snapshot, SnapshotOutcome, goal_workflow_id, parse_goal_workflow_id,
    SystemReasonCode, WORKFLOW_STARTER_CONSUMER, RETIRED_CONSUMERS,
    # added in 0.6.0
    read_plan_answer, read_step_answer, check_plan_limits, AnswerRefused, PlanV1,
    ModelCallInput, RunAnswer, RunOutcome, task_phase, parse_phase,
    MODEL_CALL_ESTIMATE_MINOR, model_cost_minor,
)
```

Examples in [`examples/`](examples/) are synthetic. Every example is checked the way the API
reads a body: `parse_json_strict(raw_bytes)` first, then the model. Any file named
`*.invalid.*.json` must fail (the `goal_create.invalid.number_*` files, `amount_float` and
`amount_above_2_53_minus_1` fail in the parser with a named `CanonicalJsonReason`), and every other
file must pass. The answers of a model are read by `read_plan_answer` and `read_step_answer`; the name
of a refused one holds its code (`plan_answer.invalid.dependency_order.json`). Each `ErrorCode` has an `error.<code>.json` example.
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
     nesting depth > 32, a non-object top level, and anything that breaks the **number rule**
     (below). Each case raises `CanonicalJsonError` → `422 validation_failed`, and the message never
     echoes input.
   - **Contract-wide number rule (owner, §8.2).** JSON numbers are **integers only**, within
     ±(2^53−1). Any number token containing `.`, `e` or `E` is rejected (`json_non_integer_number`:
     `1.0`, `0.0`, `-0.0`, `1e2`, `1E0`, `1e400` …), `-0` is rejected (`json_negative_zero`), and
     larger integers are rejected (`json_integer_out_of_range`). The check reads the **raw token
     text** (`json.loads` `parse_float` / `parse_int` hooks), never a parsed float, and runs in the
     `parse_canonical` step, before any idempotency lookup. Every fractional value is a **decimal
     string** field. Why: RFC 8785 serializes `5.0` and `5` identically, so accepting both would let
     two different bodies share one fingerprint. Defence in depth: `canonical_request_hash`,
     `request_fingerprint`, `jcs_canonicalize` and `canonical_json` refuse any `float` by default
     (`allow_fractional=True` exists only for the RFC 8785 conformance vectors), and the free-form
     fields `ErrorV1.details` / `EventEnvelopeV1.payload` reject floats anywhere inside.
   - `canonical_request_hash(body)` = lowercase SHA-256 hex of the **RFC 8785 (JCS)** UTF-8 bytes
     of `body`: keys sorted by UTF-16 code units, ECMAScript number formatting, minimal string
     escaping, no whitespace, and no Unicode normalization (`é` NFC ≠ `e◌́` NFD).
   - `request_fingerprint(method, route, body)` = SHA-256 hex of the JCS bytes of
     `{"body_hash": canonical_request_hash(body), "method": method, "route": route}`. `route` is
     the route **template** (`/v1/goals`), not the raw path.
   - For a template with parameters (0.4.0, D-44) the call needs `path`, and the hashed object gains
     `"path": {"goal_id": "<lower-case hyphenated uuid>"}`. Missing, extra or misnamed keys, a value
     that is not a UUID, and a `path` for a template without parameters all raise `ValueError`. So no
     code can produce a fingerprint that is equal for all goals (SR-72). Every S01 fingerprint is
     unchanged. Golden vectors for the example body `goal_command.valid.json`: goal `…1a01` →
     `e28fe216…2d0d93527`, goal `…1a99` → `60529740…0973d3372`.
   - Compute both over the body *as sent*, i.e. the output of `parse_json_strict`, never over a
     model dump with defaults filled in. Under the Q-71 (Q-9) order the fingerprint is computed for the
     idempotency lookup (step 7), after the strict parse and **before** model validation; the key
     is reserved only after validation passes (`HTTP_ERRORS.md` §2.2).
   - Golden vectors (RFC 8785 §3.2.2, §3.2.3, Appendix B numbers, the S01 goal body and its
     fingerprint; the fractional RFC vectors run with `allow_fractional=True`) live in
     `packages/contracts/tests/vectors` and `tests/test_jcs_hashing.py`.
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
   target details. The three command events carry `goal_id`, `from_status`, `to_status` and
   `reason_code` (a closed list, no free text). `payload` is `extra="forbid"` for producers.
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
   - **No field accepts a JSON float** (number rule). Package tests check every contract model:
     no schema node anywhere has `"type": "number"`, and validating `1.0`, `0.5`, `-0.0`, `1e2`,
     `[1.0]` or `{"x": 1.0}` into any field fails at that field.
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
  `x-revenueos-contracts-version` in every schema) follows SemVer. **0.2.0** carried the breaking
  pre-S01 amendments; **0.3.0** carries the §8/§8.2 owner rulings; **0.3.1** the §8.4 rulings;
  **0.3.2** the §8.5 rulings and SR-16; **0.4.0** the S02 rulings; **0.5.0** the S03 rulings; **0.6.0** the S04 rulings (§7 changelog). Breaking changes are allowed in 0.x before any S01 migration exists. From
  the first S01 migration on, the rules below apply strictly.
- **Request contracts are closed** (`additionalProperties: false`), so every change is visible:
  - *Additive, compatible (MINOR):* a new **optional** request field, a new response field
    after all known clients tolerate it, a new event type added to the registry, new enum
    values in **server-produced** fields after consumers are updated, **a new `ErrorCode`**
    (clients treat unknown codes as generic failures for the HTTP status), a new
    `CommandReasonCode` (also needs the security reviewer's confirmation, and consumers deployed before
    producers), or widening the S01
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
- **Error codes:** the `ErrorCode` set is exactly the D-03 set plus Q-70 (Q-8), Q-66 (ADR-Q7) and D-34 (15 codes):
  `unauthenticated` 401, `forbidden` 403, `not_found` 404, **`method_not_allowed` 405** (with
  `Allow`), `idempotency_key_conflict` 409, **`version_conflict` 409**,
  **`invalid_transition` 409** (both on the command route only), `payload_too_large` 413, `unsupported_media_type` 415,
  `validation_failed` 422, `unsupported_goal_type` 422, `rate_limited` 429, **`spend_cap_reached`
  429**, `internal_error` 500, `dependency_unavailable` 503. `Retry-After` on all three 429/503
  codes. Precedence: `ERROR_CHECK_ORDER` (routing, then Q-71 (Q-9)); on the command route
  `COMMAND_CHECK_ORDER`. See `HTTP_ERRORS.md`.

## 4. Event envelope (D-02)

Field names are the blueprint §9.3 names, plus `aggregate_type`:

| Field | Type | Rule |
|---|---|---|
| `event_id` | UUID | |
| `event_type` | string | registered in `EVENT_PAYLOADS` (`goal.created`; from 0.4.0 `goal.paused`, `goal.resumed`, `goal.cancelled`; from 0.5.0 `goal.planning_started`, `goal.failed`; from 0.6.0 `goal.plan_accepted`, `goal.blocked`, `goal.budget_paused`, `goal.budget_expired`) |
| `event_version` | int ≥ 1 | only `1` supported (default `1`) |
| `tenant_id` | UUID | server-derived from the principal |
| `aggregate_type` | string | must equal `EVENT_AGGREGATE_TYPES[event_type]` (`goal`) |
| `aggregate_id` | UUID | equals `payload.goal_id` |
| `aggregate_version` | int ≥ 1 | aggregate `row_version` after the change; `goal.created`: `1`; every other event: `2` or more |
| `occurred_at_utc` | RFC 3339 | UTC only |
| `correlation_id` | UUID | |
| `causation_id` | UUID \| null | must not equal `event_id`; required for the system events |
| `actor_type` | `human` \| `agent` \| `system` | `system` for the events in `SYSTEM_EVENT_TYPES`, and for no other event |
| `actor_id` | opaque id | never an email or name |
| `trace_id` | opaque id \| null | |
| `payload` | object | validated against the registered payload model |

The S00 fields `schema_version`, `aggregate{type,id}`, `actor{type,id}` and `occurred_at` no longer
exist. The constant `EVENT_SCHEMA_ID = "revenueos.event.v1"` remains as the envelope's name.

### 4.1 Unknown fields (D-29, 0.4.0)

| Side | Use | Unknown envelope field | Unknown payload field |
|---|---|---|---|
| Producer | `EventEnvelopeV1` | rejected | rejected: the event is not written |
| Relay | neither | delivers the stored event unchanged | delivers the stored event unchanged |
| Consumer | `parse_event_for_consumer(data, on_dropped_fields=…)` | rejected | dropped and **counted** |

- A dropped field has no effect. An unknown `tenant_id` or `status` in a payload never becomes authority.
- `on_dropped_fields(event_type, count)` is the metric hook. It is a required argument, so a consumer
  cannot forget it. It never gets a name or a value.
- Still rejected: a known field that is missing or wrong, an unregistered `event_type`, an unsupported
  `event_version`, and a number that breaks the number rule anywhere in the payload, also inside an
  unknown field.
- When a consumer rejects an event, it must not log `str(exc)`: a validation error names the field.

### 4.2 Answers of a model (0.6.0)

- **The only way in** is `read_plan_answer(raw)` or `read_step_answer(raw)`, with the bytes as they came. Both
  return the parsed answer or an `AnswerRefused(code)`, and never raise. Do not build these models from
  Python values, and do not call `model_validate`: that skips size, nesting, duplicate keys and the task rules.
- **Two times.** The agent process reads the answer before it stores it. `use_run` reads the stored bytes
  again and then calls `check_plan_limits(plan, remaining_minor=…, seconds_left=…)`. The second result counts.
  There the money is judged last, under the locks of the ledger: a good plan that costs more than is left pauses
  the goal (`paused_budget`) and is no unusable answer (design §5.5).
- **No field holds free text.** What the server sets (tenant, budget, timeout, tier, rights) is not a field;
  sending it refuses the whole answer (`schema`).
- **Codes,** in the order of the checks: `too_large`, `too_deep`, `not_json`, `duplicate_key`, `number_form`,
  `schema`, `task_numbers`, `dependency_order`, `plan_too_deep`, `tool_not_allowed`; from `check_plan_limits`:
  `budget_exceeds_goal`, `deadline_too_short`. Only the code may be stored or logged, never the answer.
- `model_calls.refusal_code` has three more values, for calls without an answer to refuse:
  `context_too_large`, `model_error`, `model_timeout` (`CallFailureCode`).
- **Started calls per phase:** at most `MAX_CALLS_PER_PHASE` (5) since the goal last entered its
  state, whatever came of them. `reserve` enforces it.
- **Timeout of a task** = `max_calls` × `MODEL_CALL_LIMIT_SECONDS` (150 s). `plan_chain_seconds` is the longest
  chain of these. It does not include waiting for a worker or a second attempt.
- `isinstance(answer, PlanAnswerV1)`, `StepAnswerV1` and `ToolRequestV1` work: they are unions of models.
- **Cost:** `model_cost_minor(tokens_in, tokens_out)` gives whole paise, rounded up, or `None` if a count is
  missing, not a whole number from 0, or above `MAX_PLAUSIBLE_TOKENS_IN` (24,576) or `MAX_PLAUSIBLE_TOKENS_OUT`
  (4,096): no call can have more. So no reported count costs more than the estimate (SR-143). `None` means: charge `MODEL_CALL_ESTIMATE_MINOR`, outcome `unknown`.

## 5. Envelope ↔ `outbox_events` column map (D-02)

`OUTBOX_COLUMN_MAP` is 1:1 and total over the envelope fields. A package test asserts this. The
`payload` column holds the **inner payload only**, never the whole envelope. `envelope_row` makes the row;
the API and the workflow activities both use it.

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
| *(relay only, migration 0003)* | `delivered_by`, `claim_token`, `claimed_until`, `next_attempt_at`, `last_error_code`, `quarantined_at`, `quarantine_reason` | see `docs/architecture/S02_DB_RELAY_DESIGN.md` §2.2 | **add** |

`OUTBOX_COLUMNS - OUTBOX_BLUEPRINT_DDL_COLUMNS` lists the six envelope columns the S01 migration adds
to the blueprint DDL and the seven delivery columns of migration 0003. The persistence agent should assert in its migration test that the table's
columns equal `OUTBOX_COLUMNS`. `occurred_at` must be written from the envelope's
`occurred_at_utc`, not from the DDL default `now()`, so the row and the envelope agree.

### 5.1 Other column lists of migration 0003 (0.4.0)

Defined once in `revenueos_contracts.columns`, from `docs/architecture/S02_DB_RELAY_DESIGN.md` §1.2 and §2.

| Name | Meaning |
|---|---|
| `OUTBOX_RELAY_COLUMNS` | the 9 columns the relay role may update |
| `OUTBOX_RELAY_READ_COLUMNS` | the 15 columns the relay role may read; never `payload`, `actor_id` or `trace_id` |
| `DOMAIN_EVENTS_COLUMNS` | the ledger: exactly the 14 envelope columns |
| `AUDIT_LOG_COLUMN_MAP`, `AUDIT_LOG_COLUMNS` | `AuditRecordV1` field → `audit_log` column; only `audit_id` → `id` and `occurred_at_utc` → `occurred_at` differ |
| `GOAL_TRANSITION_COLUMNS` | the 5 `goals` columns the app role may update |
| `CONSUMER_INBOX_COLUMNS`, `CONSUMER_INBOX_OUTCOMES`, `DELIVERY_PROBE_CONSUMER` | `consumer_inbox`, its two outcomes and the S02 consumer |
| `WORKFLOW_STARTER_CONSUMER`, `RETIRED_CONSUMERS` | the one live consumer from S03 on, and the earlier ones whose receipts still count (0.5.0) |
| `OUTBOX_QUARANTINE_REASONS` | `attempts_exhausted`, `rejected` |
| `GOAL_REQUEST_RESPONSE_STATUSES` | 200 (command) and 202 (goal creation) |

## 6. ADR questions

Per `AGENTS.md`, the blueprint wins when it conflicts with other inputs. The ratified record
(`docs/decisions/S01-ratified.md`) resolves several questions:

| # | Topic | Status | Resolution / open question |
|---|---|---|---|
| Q-02 (Q-1) | Idempotency scope | **RESOLVED by D-01** | `UNIQUE (tenant_id, idempotency_key)` with `principal_id` and fingerprint stored; principal or fingerprint mismatch → one identical 409 `idempotency_key_conflict`. Recorded owner deviation from the blueprint §9.2 PK. |
| Q-50 (Q-2) | Envelope field names | **RESOLVED by D-02** | Blueprint §9.3 names, plus `aggregate_type` and `aggregate_version` (now present). Column map in §5. |
| Q-51 (Q-3) | Unknown fields in events | **RESOLVED by D-29 (S02)** | Producers stay closed. Consumers accept unknown fields inside `payload` only, drop and count them (`parse_event_for_consumer`, §4.1). The relay changes nothing. |
| Q-52 (Q-4) | Goal transitions | OPEN | See `STATE_MACHINES.md`. Not touched by the ratified record. |
| Q-53 (Q-5) | Error codes | **RESOLVED by D-03, extended by Q-70 (Q-8) and Q-66 (ADR-Q7)** | The D-03 set (11 codes) plus `spend_cap_reached` (429) and `method_not_allowed` (405 + `Allow`, owner override of the interim `not_found`) = 13 codes; D-34 adds `version_conflict` and `invalid_transition` (409) = 15 codes, see §3 and `HTTP_ERRORS.md`. |
| Q-54 (Q-6) | Deadline horizon | OPEN | Absolute bounds `[2025-01-01, 2100-01-01)`. API helper defaults: ≥ now+5 min, ≤ now+366 days. |
| Q-55 (Q-7) | Currency list | **RESOLVED by D-22** | `INR` only in contracts and DB. `ISO_4217_CODES` remains available for future widening. |
| Q-70 (Q-8) | Model-spend ceiling | **RESOLVED by owner Q-70 (2026-12-12)** | Hard caps, fail closed: ₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global (`spend_caps.py`, integer paise). Reserve before each provider call, reconcile after. On breach the goal goes to `paused_budget` and new goals get `429 spend_cap_reached` + `Retry-After`. Cap changes are audited owner actions. Enforcement ships with S04; 0.3.0 adds only the contract surface. |
| Q-71 (Q-9) | Error precedence | **RESOLVED by owner Q-71 (2026-12-12); amends D-04** | First failing check wins, one code per response: 413 → 415 → 401 → 403 → 429 → 422 (parse/canonical) → 409 → 422 (validation, all field errors listed). `ERROR_CHECK_ORDER`; `HTTP_ERRORS.md` §2 with the adjacent-pair test matrix. Inside step 8, `unsupported_goal_type` still wins over `validation_failed`. |
| Q-72 (Q-10) | Edge 413 before authn | **RESOLVED by owner Q-72 (2026-12-12)** | Yes. The edge returns the `ErrorV1` shape and counts bytes as they stream, not from `Content-Length`. The app keeps its own 64 KiB check (`HTTP_ERRORS.md` §2.4). |
| Q-85 (Q-11) | Budget above cap | **RESOLVED by owner Q-85 (2026-12-12, §8.4)** | **No clamping.** Remaining = lowest of goal, tenant-day and global-month remaining (`remaining_budget_minor`); an estimate above it is refused (`reservation_allowed` is `False`) and the goal goes to `paused_budget`. `execution.max_model_spend_minor` is still accepted up to 2^53−1 at intake (no 422 tied to a changeable cap); **S04-ratified D-64:** the lower of ₹500 and this limit is the goal's cap. Enforcement S04. |
| Q-95 (Q-11a) | Zero-cost estimate | **RESOLVED: accepted by the owner (§8.5)** | `reservation_allowed` raises `ValueError` for an estimate of 0, because `0 ≤ 0` would let a call through an exhausted cap. Every provider call must reserve at least 1 paisa. |
| Q-86 (Q-12) | Exits from `paused_budget` | **RESOLVED by owner Q-86 (2026-12-12, §8.4), details §8.5** | Explicit only: audited human resume to the **stored previous state** or cancel; no auto-resume; system auto-cancel after 7 × 24 h measured in UTC (`PAUSED_BUDGET_AUTO_CANCEL_AFTER`); agents never exit (accepted, §8.5). **Changed in §8.5:** an invalid stored previous state refuses resume, still allows cancel (human, or the due auto-cancel) and raises `PausedBudgetAlert.INVALID_PREVIOUS_STATE`; a goal is never permanently stuck. `decide_paused_budget_exit`; see `STATE_MACHINES.md`. |
| SR-17 (also raised as Q-97 (Q-12a)) | Resume after the auto-cancel is due | **RESOLVED by the owner (§8.5)** | **Cancel only** once the 7-day auto-cancel is due; "due" is judged on **database time** (`db_now=`, the transaction's `now()`), never the caller's clock. Reason `auto_cancel_due`. |
| Q-87 (Q-13) | Spend-cap windows | **RESOLVED by owner Q-87 (2026-12-12, §8.4)** | Calendar windows in `Asia/Kolkata` (`SPEND_WINDOW_TZ`; configured per deployment), reset at local midnight / on the 1st, instants stored in UTC. `Retry-After` = seconds to the reset, rounded up (`retry_after_seconds`); the larger value when both windowed caps are breached. **tzdata (§8.5):** `tzdata` is a pinned runtime dependency and zones are loaded only from it (`load_spend_window_zone`), never from the host's tz database; the API refuses to start if the configured zone cannot be loaded (`SpendWindowZoneError`). |
| Q-96 (Q-14) | Routing position (404/405 vs 413/415/401) | **RESOLVED: accepted by the owner (§8.5)** | `route` (404) → `method` (405) precede the Q-71 (Q-9) order: an unserved route or method never reads the body or authenticates; the app reads **no body byte** before routing. The route set is public. Through the edge an oversized body may get the edge's 413 first (Q-72 (Q-10)). See `HTTP_ERRORS.md` §2.6. |

## 7. Changelog

### 0.6.0 (S04-ratified D-61 to D-68; design `docs/architecture/S04_PLANNER_DESIGN.md`)

MINOR. Deploy readers before writers: relay and API first, then the workers. A 0.5.x reader rejects the four
new event types, a `goal.failed` from `running` or `blocked`, and a `goal.resumed` from `paused_budget`.

- **Answers of a model** (`agent_answers`, §4.2): closed models without free text, and the two readers.
- **Runs** (`agent_runs`): phases, `ModelCallInput`, `RunAnswer` with the outcomes of each activity, the queue
  `agent_model`, and the value lists of migration 0005. `GoalActivity` has six new names. `expire_budget_pause`
  takes `GoalTransitionInput` and answers a `Snapshot`, as `fail_goal`.
- **Bounds** (`agent_limits`) and **prices** (`prices`): `mock-prices@0.1.0`, 10 and 40 paise per 1,000 tokens;
  every call reserves 410 paise. No real provider has a price (D-62).
- **System events:** `goal.plan_accepted`, `goal.blocked`, `goal.budget_paused`, `goal.budget_expired`, with nine new
  `SystemReasonCode` values. `goal.failed` also from `running` and `blocked` (D-65). The event page shows them
  with `GoalSystemChangeEventDataV1`.
- **`goal.budget_paused` has the reason `budget_not_available`**, not `spend_cap_reached` as in the first commit of 0.6.0,
  which was never on `main`: it must also be true when the rest of the budget is not known (SR-146). The refused
  resume uses the same word. The error code `spend_cap_reached` (429 for a new goal) is unchanged.
- **Resume from `paused_budget` (D-63):** new optional argument `budget_remaining_minor` of `decide_goal_command`
  and the refusal reason `budget_not_available`. Without the argument nothing changes.
- `SnapshotOutcome` has `held`: an event of the goal is quarantined (D-59).
- No status, transition, error code, check order or stored fingerprint changes. Payloads in S03 histories stay valid.
- 8 new schemas (31 in all). In the 23 existing files only the version changed, except `audit_record.v1`,
  `event_payload.goal_failed.v1`, `event_payload.goal_resumed.v1`, `goal_event_page.v1`, `goal_snapshot.v1` and a
  description in `goal_transition_input.v1`.

### 0.5.0 (S03-ratified D-53 to D-60; design `docs/architecture/S03_WORKFLOW_DESIGN.md`)

MINOR. Deploy readers before writers: relay and API first, then the workers. A 0.4.x reader rejects the
two new event types, and a `goal.resumed` with `to_status` `accepted`.

- **System events:** `goal.planning_started` (`accepted → planning`, `workflow_started`) and `goal.failed`
  (from `accepted`, `planning` or `paused`, `deadline_passed`). Both need `actor_type` `system`,
  `actor_id` `goal-workflow` and a `causation_id`. Every other event refuses `actor_type` `system`, which
  0.4.0 accepted and no code wrote. Their reasons are the closed list `SystemReasonCode`, apart from `CommandReasonCode`.
- **Resume of an early pause (D-55):** one new entry in `GOAL_TRANSITIONS`, `paused → accepted`, and
  `accepted` in `RESUMABLE_INTERRUPTED_STATUSES`. So `decide_goal_command`, `GoalCommandResultV1` and
  `goal.resumed` accept it. A pause in `awaiting_approval` or `blocked` is still refused, and nothing
  changes for `paused_budget`.
- **Event page:** the two new event types, with `GoalSystemChangeEventDataV1` as `data`: the same three
  fields as for a command, with the system's reasons.
- **Goal workflow:** new module `workflow` with the ID functions, the payload types and the fixed names.
  It does not import the Temporal SDK. The types are Pydantic models, so clients and workers need
  `temporalio.contrib.pydantic.pydantic_data_converter`.
- **Consumers:** `WORKFLOW_STARTER_CONSUMER` and `RETIRED_CONSUMERS`; `DELIVERY_PROBE_CONSUMER` stays.
- 7 new schemas (23 in all). In the 16 existing files only the version changed, except `goal_event_page.v1`
  and `event_payload.goal_resumed.v1`.

### 0.4.0 (S02-ratified D-28 to D-47; design `docs/architecture/S02_COMMAND_CONTRACT.md`)

MINOR. No S01 model, status, transition, check order or stored fingerprint changes.

- **Goal commands:** `GoalCommandV1`, `GoalCommandResultV1`, the closed lists `CommandReasonCode` and
  `CommandRefusalReason`, and the pure function `decide_goal_command` for the 30-row state table
  (`STATE_MACHINES.md`).
- **Two error codes** (15 now): `version_conflict` and `invalid_transition`, both 409, on the command route
  only. **`COMMAND_CHECK_ORDER`** is built from `ERROR_CHECK_ORDER`, which is unchanged
  (`HTTP_ERRORS.md` §2.3a).
- **Fingerprint (D-44, SR-72):** `request_fingerprint(..., path)` covers the path ids. **Stricter:** a
  template with parameters and no `path` now raises `ValueError`.
- **Events:** `goal.paused`, `goal.resumed`, `goal.cancelled`; `parse_event_for_consumer` (D-29, §4.1).
  Deploy readers before the API: a 0.3.x reader rejects the new types.
- **Audit:** `AuditRecordV1` (D-32, D-36). The model also refuses records whose fields contradict each
  other.
- **Event page:** `GoalEventPageV1`, `parse_goal_events_query` and the opaque cursor (D-31).
- **Columns:** `OUTBOX_RELAY_COLUMNS` grows from 2 to 9 names, and so `OUTBOX_COLUMNS` from 16 to 23; the
  lists of §5.1 are new. **Persistence:** needs migration 0003.
- **422 details:** for `GoalCommandV1` and the event query only the request's own field names are echoed.
  `GoalCreateV1` keeps the S01 rule.
- **D-47** (a token with `agent` and a human role is 401) is a change of the API. The package does not
  change for it; `HTTP_ERRORS.md` names the cause.
- 7 new schemas (16 in all). In the 9 existing files only the version changed, and in `error.v1` the
  list of codes.

### 0.3.2 (S01-ratified §8.5, fourth owner ruling set; reviewer findings SR-16, SR-17)

Breaking for consumers of the 0.3.1 `paused_budget` helpers (allowed in 0.x; see "BREAKING
CHANGES FOR QA AND BACKEND" in the Domain status report). No schema content changed.

- **SR-17 (owner: cancel only once due, on database time).** `paused_budget_auto_cancel_due(entered_at,
  *, db_now)` and `can_exit_paused_budget(..., entered_at=, db_now=)`: the keyword **`now=` is
  replaced by the keyword-only `db_now=`**, which MUST be PostgreSQL's `now()` of the deciding
  transaction, never an app or caller clock. A human **resume is refused once the auto-cancel is
  due** (reason `auto_cancel_due`); cancel (human or system) stays open.
- **Q-86 (Q-12) change (§8.5).** New `decide_paused_budget_exit(...) -> PausedBudgetExitDecision(allowed,
  reason, alert)` with `PausedBudgetExitReason` (12 values) and `PausedBudgetAlert`
  (`invalid_previous_state`). An **invalid stored previous state** now refuses resume but
  **allows cancel** (human any time; system once due) and sets the alert on every decision. In
  0.3.1 it denied every exit, including cancel. Invariant tested: never permanently stuck. The
  decision object has no truth value (`if decision:` raises `TypeError`). `can_exit_paused_budget`
  is now the bool wrapper (drops the alert). `previous_state` may be `None` (a NULL column).
  Actor matching is exact on a real `str` (a `str` subclass with a permissive `__eq__` no longer
  matches).
- **SR-16.** `paused_budget_auto_cancel_due` and `check_deadline_window` convert both datetimes to
  UTC before comparing (wall-clock arithmetic across DST was wrong). `check_deadline_window` now
  raises `ValueError` (not `AttributeError`) for non-datetime input. Regression tests: the
  reviewer's New York fall-back case (7 d 0 h 30 m is due), the spring-forward case (not due an hour
  early) and a deadline across the fall-back.
- **tzdata (§8.5).** Runtime dependency **`tzdata==2026.6`** (IANA 2026f). New
  `load_spend_window_zone(name=SPEND_WINDOW_TZ) -> ZoneInfo` loads **only from the tzdata package**
  (not `zoneinfo.TZPATH`) and raises `SpendWindowZoneError` (a `ValueError`) with a
  `SpendWindowZoneErrorReason` (`not_a_zone_name`, `host_dependent`, `unknown_zone`,
  `tzdata_unavailable`, `unreadable`). `Factory`, `localtime`, `posixrules`, `posix/…`, `right/…` (any case)
  are refused as host-dependent. `window_start_utc` / `window_reset_utc` / `retry_after_seconds`
  use the same loader, so they raise `SpendWindowZoneError` for a bad `tz` (still a `ValueError`).
  The API must call the loader at startup and refuse to start on the error.
- **Q-96 (Q-14) and Q-95 (Q-11a)** accepted by the owner (§8.5): status updated in §6 and code comments; no
  behaviour change. Question labels are unchanged; permanent IDs come from
  `docs/architecture/ADR_QUESTIONS.md` (SR-20).
- Schemas regenerated: only `x-revenueos-contracts-version` changed (0.3.1 → 0.3.2).

### 0.3.1 (S01-ratified §8.4, third owner ruling set)

Breaking for consumers that pin the 0.3.0 surface (allowed in 0.x; see "BREAKING CHANGES FOR QA AND
BACKEND" in the Domain status report):

- **`ErrorCode.METHOD_NOT_ALLOWED`** (`method_not_allowed`, 405), returned with an `Allow` header
  (`ALLOW_HEADER_ERROR_CODES`, `requires_allow_header`). Q-66 (ADR-Q7) owner override: **replaces the
  interim `not_found` on 405**. 13 codes now. Example `examples/error.method_not_allowed.json`.
- **`ERROR_CHECK_ORDER`** gains two leading steps, `route` (404 `not_found`) and `method` (405
  `method_not_allowed`), before `body_size`. The owner's Q-71 (Q-9) order (413 → … → 422) is unchanged
  after them. `not_found` is now both a precedence step and the resource outcome. ADR question
  Q-96 (Q-14) (restrictive default). `HTTP_ERRORS.md` §1, §2, §2.4, §2.5 (rows R-a…R-d), §2.6, §3.
- **Q-86 (Q-12) `paused_budget` exits:** `resume_target(previous_state)` (only `planning` / `running`),
  `can_exit_paused_budget(previous_state, to_status, actor_type=, entered_at=, now=)` (human resume
  to the previous state only, human cancel, system auto-cancel after 7 days; no auto-resume),
  `paused_budget_auto_cancel_due`, `PAUSED_BUDGET_AUTO_CANCEL_AFTER = timedelta(days=7)`,
  `PAUSED_BUDGET_RESUMABLE_STATES`. `GOAL_TRANSITIONS` is unchanged (it already had only
  `planning | running | cancelled` out of `paused_budget`). **Persistence (S04):** the previous state
  and the entry time must be stored with the goal.
- **Q-85 (Q-11):** `window_remaining_minor`, `remaining_budget_minor`, `reservation_allowed` (strict `int`,
  money rule, no clamping; zero estimate refused, Q-95 (Q-11a)).
- **Q-87 (Q-13):** `SPEND_WINDOW_TZ = "Asia/Kolkata"`, `SpendWindow` (`day`, `month`),
  `window_start_utc`, `window_reset_utc`, `retry_after_seconds` (aware-UTC `now` only; IANA zone
  names only, `localtime` refused).
- Schemas regenerated (`x-revenueos-contracts-version: 0.3.1`; `error.v1` code enum widened).

### 0.3.0 (S01-ratified §8.3 step 1)

Breaking for consumers (allowed in 0.x before the first S01 API release; see the list in the
Domain status report for QA, persistence and backend):

- **Number rule (§8.2).** `parse_json_strict` rejects every number token with `.`, `e` or `E`
  (`json_non_integer_number`), `-0` (`json_negative_zero`) and integers outside ±(2^53−1)
  (`json_integer_out_of_range`, unchanged). `1e400` now reports `json_non_integer_number` instead of
  `json_non_finite_number` (the lexical rule fires first). `canonical_request_hash`,
  `request_fingerprint`, `jcs_canonicalize` and `canonical_json` refuse floats by default;
  `jcs_canonicalize` / `canonical_json` take `allow_fractional=True` for RFC 8785 vectors only.
  `ErrorV1.details` and `EventEnvelopeV1.payload` reject floats anywhere inside. The golden hashes
  of the S01 goal body and fingerprint are unchanged (`b2c3fbcc…`, `d621d9a0…`).
- **`ErrorCode.SPEND_CAP_REACHED`** (`spend_cap_reached`, 429) added to `RETRY_AFTER_ERROR_CODES`.
  12 codes now. Example `examples/error.spend_cap_reached.json`.
- **`ERROR_CHECK_ORDER`** / `ErrorCheck`: the Q-71 (Q-9) precedence as data; replaces the D-04 order.
  `HTTP_ERRORS.md` §2 rewritten (D-04 amendment, Q-72 (Q-10) edge rule, adjacent-pair test matrix).
- **`GoalStatus.PAUSED_BUDGET`** (`paused_budget`) with transitions `planning|running →
  paused_budget → planning|running|cancelled`. **Persistence:** the `goals.status` CHECK must list
  it (new migration).
- **Spend-cap constants** `SPEND_CAP_PER_GOAL_MINOR = 50_000`,
  `SPEND_CAP_PER_TENANT_DAY_MINOR = 200_000`, `SPEND_CAP_GLOBAL_MONTH_MINOR = 2_500_000`,
  `SPEND_CAP_CURRENCY = "INR"`. Documentation only; enforcement ships with S04.
- New examples: `goal_create.invalid.number_{fraction_zero,fraction,exponent,exponent_upper,
  negative_zero}.json`. The example test now parses raw bytes with `parse_json_strict` first.
- Schemas regenerated (`x-revenueos-contracts-version: 0.3.0`; `error.v1` code enum and
  `goal_read.v1` status enum widened). No schema node anywhere is `"type": "number"`.

### 0.2.0

Pre-S01 amendments (S01-ratified §6 items 1–7): D-03 error codes, §9.3 envelope and
`OUTBOX_COLUMN_MAP`, RFC 8785 canonicalization with `parse_json_strict` and `request_fingerprint`,
structured 202 `next`, the S01 allowlist and money rule, `safe_validation_details`.
