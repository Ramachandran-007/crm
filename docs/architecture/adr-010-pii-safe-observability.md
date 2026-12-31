# ADR-010: PII-safe observability (logs, metrics, traces, error reports)

- **Status:** Accepted (D-66, `docs/decisions/S04-ratified.md`, 2026-12-27). Written 2026-12-24 under D-24
- **Date:** 2026-12-24
- **Deciders:** Owner (approver, pending), Architecture Agent (author), Security reviewer, SRE (from S10)
- **Blueprint cross-reference:** §5 ADR-014 (enterprise observability with PII-safe traces; "no sensitive raw prompts by default"), §3.4 TB-09, §4 (tracing/metrics and error-reporting rows), §6.3 step 10, §9.3 (`trace_id`), §11.2 items 10, 11 and 13, §13.1, §13.4, §16.3 day 11
- **Repo numbering note:** this repository's ADR numbers differ from the blueprint §5 table (`ADR_QUESTIONS.md` Q-01, Q-113; `docs/decisions/S01-ratified.md` D-24). This file is **repo ADR-010** and implements **blueprint ADR-014**. It is not blueprint ADR-010 (tenant scoping), which is repo ADR-006. No `adr-014-*.md` file is to be created for this decision.
- **Input read, not copied:** `docs/roadmap/07_OBSERVABILITY.md` (proposal, 2026-12-24, not ratified). Anything below that comes only from that proposal is marked *proposed*.

## Context

Operators need to see what the system did. The same pipeline is the easiest place to leak what it must protect: free-text intent, tokens, prompts, transcripts, recipient data. Logs and traces are copied, retained and exported with weaker controls than the database (trust boundary TB-09), and a telemetry vendor is a new recipient of personal data. Client text can also forge or break log records. From S04, agent tracing libraries may capture prompts by default (Q-13). S01 already ships structured logs; this ADR records the rule they follow and where they fall short of it.

## Decision

1. **Telemetry is data class Internal.** Logs, metrics, traces, error reports and client telemetry may carry only Public, Internal and Internal-Tenant data (`PRIVACY_DATA_MAP.md` §1). Confidential-Tenant, Personal, Restricted and Secret data never enter any telemetry signal, in any profile.
2. **Allowlist, not blocklist.** A field appears in telemetry only if it is declared. Anything undeclared is dropped. Redaction by pattern matching is not accepted as the control.
3. **Never in telemetry:** `Authorization` values, tokens, keys, DSNs and passwords; request and response bodies; `original_intent` and `goal_spec`; raw idempotency keys; exception messages, tracebacks and SQL with bound values; and from S04 on, prompts, model outputs, tool arguments and results, transcripts, evidence text, message drafts, recipient addresses and phone numbers, webhook bodies.
4. **No raw prompts by default means none.** The blueprint allows export "with contracts and explicit configuration". Until the owner accepts a new ADR that names the contract, the destination and the configuration, the default is the only mode.
5. **Identifiers are opaque.** Telemetry refers to people and records by server-side IDs (`tenant_id`, `goal_id`, `event_id`, pseudonymous principal ID). A tenant's or person's name never appears.
6. **One record cannot be forged by client text.** Every log record is one JSON object on one line with control and non-ASCII characters escaped.
7. **Correlation IDs are minted by the server.** The request ID is generated per request, returned to the client, and never taken from a client header. The same holds for trace context.
8. **Errors are logged by class and location**, never by message.
9. **A client secret that must be correlated is logged only as a derived value.** The raw idempotency key is never logged.
10. **Nothing is exported by default.** A telemetry destination outside the process (collector, log store, vendor, error-reporting service) is an explicit, reviewed configuration. Vendor SDK tracing stays disabled (Q-13 default).
11. **Telemetry is not the audit record** (blueprint §11.2 item 11 is a separate control). Gate evidence for authorization, cost or outcomes cites database rows and receipts, not log lines.
12. **Client telemetry** follows `docs/product/UX_CONTRACT.md` rule 19: error class, route template, trace ID and device/browser class only.

## Rules that apply in S01 today

S01 emits logs only, from `apps/api`, to stdout. There are no metrics, no traces, no collector, no vendor and no first-party OpenTelemetry code.

| # | Rule | Enforced by | Test that asserts it |
|---|---|---|---|
| 1 | One JSON object per line; `ensure_ascii=True` escapes newline, ESC, U+2028 | `apps/api/src/revenueos_api/jsonlog.py` (`JsonFormatter`) | `tests/security/test_logging.py::test_log_injection` (S01-SEC-72); `::test_log_redaction` (every line parses) |
| 2 | Fixed keys `ts`, `level`, `logger`, `msg`; of the `extra` fields only the 27 names in `LOG_FIELDS` are emitted | `jsonlog.py` (`LOG_FIELDS`) | No direct test (Known gaps 4). Indirect: S01-SEC-71; reviewer inspection in `docs/evidence/S01_SECURITY_REVIEW.md` §1.1 "Logging" |
| 3 | No token, `Bearer `, intent text, unknown-field value, oversize-body content, raw idempotency key, DSN, DB password or private key in any line | Callers pass none of them (`apps/api/src/revenueos_api/app.py`) | `tests/security/test_logging.py::test_log_redaction` (S01-SEC-71) across 202, replay, 401 ×2, 403, 404, 405, 409, 413, 422, 503 |
| 4 | Request ID is `req-` + 32 hex, generated in `RequestContextMiddleware`; a client `x-request-id` is never read; it is returned as `x-request-id` and in `ErrorV1.request_id`; the event envelope `trace_id` is the request ID | `app.py`; `apps/api/src/revenueos_api/store.py` | S01-SEC-71 (each response's `request_id` is in a log line); `tests/security/test_internal_error.py::test_srq2_unhandled_exception_is_clean_500` (header equals body). The "never read" part has no test (Known gaps 5) |
| 5 | One access record per request (`event=request`): `request_id`, `method`, `route` (template or `unmatched`, never the raw path), `status`, `duration_ms`, plus the fields of `_ACCESS_FIELDS` when set | `app.py` (`RequestContextMiddleware`); uvicorn access log off (`jsonlog.py` `uvicorn_log_config`, `cli.py` `access_log=False`) | `test_srq2_unhandled_exception_is_clean_500` (exactly one access record per request); `tests/security/test_forced_429.py::test_forced_429_is_labelled_forced_in_the_access_log` (S01-SEC-88) |
| 6 | The idempotency key is logged only as `idempotency_key_sha256_16`, the first 16 hex of an unsalted SHA-256 | `app.py` (`post_goal`, step 6) | S01-SEC-71 (raw key absent) |
| 7 | Exceptions: `exc_type` (class name), `sqlstate`, `stack` (`file:line:function`, last 6 frames); never the message or a traceback | `app.py` (catch-all), `jsonlog.py` (`exc_info` reduced to the class name; `_json_excepthook`) | `apps/api/tests/test_fourth_rulings.py::test_logs_carry_the_type_name_only`; `test_srq2_unhandled_exception_is_clean_500` (S01-SEC-89) |
| 8 | The reason for a 401 exists only server-side (`auth_reason`, a fixed vocabulary from `tokens.py`) | `app.py` (`_authenticate`, `_tenant_then_capability`) | `tests/security/test_authn.py::test_unknown_tenant_equals_bad_signature` (S01-SEC-35) |
| 9 | Startup record (`event=startup`) carries profile, host, port, pool size, lock timeout, fault point, a 16-hex key fingerprint prefix and the spend-window zone; no DSN, no key | `apps/api/src/revenueos_api/bootstrap.py` | S01-SEC-71 (DSN, password, `PRIVATE KEY` absent) |
| 10 | The API sends telemetry nowhere | No exporter in first-party code; `uv.lock` has no OpenTelemetry SDK or exporter | Observed by `tests/security/test_outbound_disabled.py::test_outbound_true_rejected_and_no_egress_e2e` (S01-SEC-58); see ADR-009 |

Startup refusals are the stated exception to rule 1: `cli.py` prints one plain-text line to stderr (`profile_safety_refused:<check>`, `startup_refused:config:<variable name>`, `startup_refused:db_unavailable`, `server_start_failed`) before logging is configured. The line names a check or a variable, never a value.

## Rules that bind later stages (S02 onward)

1. **Every new process** (relay, worker, gateway, agent runtime, PWA error reporter) uses the same allowlist rule before it merges. A second, wider formatter is not allowed.
2. **Before any log leaves the machine it was written on** (first non-local deployment, S10 at the latest): Known gaps 1–7 are closed or explicitly accepted by the owner, the idempotency-key derivation is keyed (SR-14), and the destination, retention, region and reader roles are decided and recorded.
3. **Before S04:** this ADR is accepted (Q-01 sets "before S04" for blueprint ADR-014); vendor SDK tracing is proven off by a test (Q-13); prompt and model-output text is absent from every sink, including with the mock model, so the control is built on synthetic data first.
4. **No auto-instrumentation by default.** A library that records URLs, headers, SQL text, request bodies or exception messages is enabled only after its output passes the allowlist, and that is tested.
5. **Tenant and person identifiers are never metric labels**; route labels use the template. (*Proposed* cardinality budgets are in the roadmap, not decided here.)
6. **Client-supplied trace headers are ignored** until an authenticated edge exists (S10), for the reason in Decision item 7.
7. **Telemetry failure never changes behaviour**, and no alert that guards compliance depends on a sampled signal. (*Proposed*; from the roadmap.)
8. **Canary tests are the acceptance method.** Each stage plants synthetic canaries in every new input (intent, prompt, evidence, recipient, webhook body) and asserts their absence from every sink.
9. **Existing log keys asserted by S01 tests do not change name** without a contract change. A mapping to any later schema is published next to it. (*Proposed*: a field registry in `packages/observability` and a schema name `revenueos.log.v1`.)
10. **No hosted telemetry, collector in the cloud or paid service** is authorized by this ADR. Each needs an owner decision (`AGENTS.md`).

## Consequences

- Debugging from logs alone is harder: an operator sees IDs, codes and source locations, then reads the tenant-scoped database with the right capability.
- Each new log field costs a review.
- S01's claim is narrow: "no canary value was found in the API's logs across the tested status codes, and no exception text is logged". It is not "no personal data can reach the logs".
- The known gaps below are work items for S02 and conditions for S04 and S10.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Log everything, redact with regular expressions | Fails open on every new field and format |
| Hash personal values instead of dropping them | An unkeyed hash of a low-entropy value is reversible by dictionary (the SR-14 concern) |
| Rely on the telemetry vendor's scrubbing | The data has already left; blueprint §11.2 item 10 forbids export without contract |
| Take the request ID from the client for end-to-end tracing | Log injection and forged joins; revisit behind an authenticated edge |
| Store prompts in traces for debugging, access-restricted | Reverses the blueprint default; needs contract, retention and erasure design first |
| Use logs as the audit trail | Logs are droppable and not tamper-evident; audit is a separate control |

## Security implications

A log line is the cheapest exfiltration path for a careless change: one f-string in a message or one new `extra` on a wider formatter. The allowlist and the canary tests are therefore release controls, and the security reviewer of a change to them is not its implementer. A shared log store is also a cross-tenant surface: `tenant_id` is a field in the record, not an access boundary.

## Rollback plan

None for the principle. Field names, the registry and the export design can change behind the allowlist rule. Enabling prompt capture or vendor export is not a rollback; it is a new decision (Decision item 4).

## Known gaps

S01 code does not fully meet Decision items 1, 2 and 10.

1. **`msg` is not allowlisted.** It is free text, cut at 2000 characters. The four first-party messages today are literals (`"request"`, `"request failed"`, `"startup checks passed"`, `"unhandled exception"`), but no check stops an f-string, `%` formatting or `logger.exception` from putting request data there.
2. **Third-party message text passes through.** The `uvicorn` and `uvicorn.error` loggers and the root logger at WARNING (including Python `warnings`, captured by `configure_logging`) are formatted by the same formatter with their own text. Whether any of them can carry request-derived data was not verified.
3. **The allowlist filters names, not values.** Values are not typed or validated (`default=str`). `method` is client-supplied text cut to 16 characters. A caller could put any string in an allowed field such as `reason`.
4. **The allowlist has no direct test.** No test references `LOG_FIELDS` or `JsonFormatter` or asserts that an undeclared `extra` is dropped. The evidence is the canary test and one reviewer inspection.
5. **No test sends a client `x-request-id` or trace header** to prove it is ignored; this holds by reading `app.py` only.
6. **SR-14 is open.** The idempotency-key value in logs is an unsalted, truncated SHA-256; low-entropy client keys can be correlated or guessed. Accepted by the security review for synthetic S01 only.
7. **`principal_sub` is in every authenticated access record**, and its accepted pattern (`tokens.py`: letters, digits and `._:@-`, up to 128 characters) permits an email-shaped value. "Pseudonymous" therefore depends on the identity provider, not on this code.
8. **Field names and the field set differ from the data map.** `PRIVACY_DATA_MAP.md` §2.5 allows twelve names (`timestamp`, `trace_id`, `route_template`, `latency_ms`, `principal_id`, `idempotency_key_sha256_prefix`, …). The code emits `ts`, `route`, `duration_ms`, `principal_sub`, `idempotency_key_sha256_16`, no `trace_id`, and further fields the data map does not list (`reason`, `auth_reason`, `goal_id`, `event_id`, `outcome`, `exc_type`, `sqlstate`, `stack`, the startup fields). The data map is a frozen S00 deliverable; no appended mapping exists yet.
9. **Framework telemetry is on by default and not pinned off.** The locked FastAPI (0.168.0 in `uv.lock`) requires `opentelemetry-api` (1.46.1) and has native telemetry whose defaults are tracing, metrics, logs and operation spans enabled; its log signal records "validation failures and unhandled exceptions, including exception messages and stack traces", its spans carry the raw `url.path` and a partly redacted `url.query`, and it takes the parent trace context from client headers. `create_app` passes no `telemetry=` argument, and `profile_safety.py` has no check for `FASTAPI_OTEL_AUTO_CONFIGURE` or `OTEL_*` variables. By reading `fastapi/telemetry/_asgi.py` it stays inert while no provider is configured, which is the case today (no SDK or exporter in the lock). No test proves this, and adding an SDK plus two environment variables would export data this ADR forbids. The roadmap proposal's statement that no OpenTelemetry dependency exists is contradicted by the lock.
10. **Other commands are outside the formatter.** `packages/persistence` (`cli.py`, `seed.py`) prints plain-text lines to stderr (refusal reasons, synthetic tenant IDs and status). They were not reviewed against this ADR.
11. **No retention, access control or metric/trace/audit facility exists.** Logs go to stdout; "local: ephemeral" in the data map is a proposal that nothing enforces.

## Negative cases that must stay tested

- Canaries in intent, an unknown body field, an oversize body, the idempotency key and the token are absent from every log line, for success and for each error status (S01-SEC-71).
- A path containing an encoded newline plus a JSON object, an ANSI escape, or U+2028 produces no forged record and no raw control character (S01-SEC-72).
- An unhandled exception whose message contains SQL text, a file path and a key-shaped value is logged by class name only (S01-SEC-89; `test_logs_carry_the_type_name_only`).
- Unknown tenant and bad signature give identical 401 responses; the difference is visible only in the log (S01-SEC-35).
- A database outage produces 503 records with no DSN or password (`tests/failure_injection/test_db_outage.py`, throwaway stack).
- To add (not yet tests): an undeclared `extra` field is dropped; a client `x-request-id` and `traceparent` are ignored; a log message built from request data fails a static check; framework telemetry stays off with OpenTelemetry variables set; from S04, prompt and output canaries are absent and vendor SDK tracing makes no connection.

## Open questions (IDs assigned in `ADR_QUESTIONS.md`, section of 2026-12-24)

Existing: Q-01 and Q-113 (numbering; blueprint ADR-014 due before S04), Q-13 (vendor SDK tracing off by default), Q-11 (relay role; relevant to cross-tenant operational counts), Q-111 (model provider terms).

New, for the owner (Q-129 … Q-135):

- **Q-129.** Is Decision item 4 accepted as written (no prompt or model-output text in telemetry in any profile until a new ADR), given that the blueprint wording is "by default"? Default applied: yes.
- **Q-130.** Which names are authoritative where the data map and the code differ (gap 8)? Default applied: the code's keys stay, because tests assert them, and the data map is corrected by an appended mapping, not by editing the frozen file.
- **Q-131.** May `principal_sub` stay in access records once logs leave the local machine, and must the subject pattern exclude `@` (gap 7)? Default applied: allowed locally only; re-decide before the first non-local deployment.
- **Q-132.** What replaces the unsalted hash prefix for SR-14 (keyed HMAC with a per-environment key, or dropping the field), and by which stage? Default applied: must close before any real data and before logs are exported.
- **Q-133.** Should FastAPI's native telemetry be switched off explicitly in `create_app`, and `FASTAPI_OTEL_AUTO_CONFIGURE` and `OTEL_EXPORTER_*` be refused by the startup guard, until an export decision exists (gap 9)? Default proposed: yes; this is a code change outside this ticket.
- **Q-134.** Which stage closes gaps 1–5 (static check on messages, third-party logger filter, value validation, direct allowlist test, ignored-header test)? Default proposed: S02, as a condition of its gate.
- **Q-135.** Log retention and reader roles for staging and later (data map proposes 30–90 days), and whether any hosted telemetry or error-reporting service is ever authorized. Default applied: none authorized; local stdout only.
