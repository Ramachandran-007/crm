# Roadmap 04: Integrations (external systems, adapter port, webhooks, fakes)

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- "blueprint" = `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`. **GK** marks a claim made from general
  knowledge: verify against the provider's current documentation before S07. No web research was done.

## 2. Scope

**Covers:** every boundary with a system we do not own: the inventory of external systems, the one adapter (port)
contract they all implement, inbound webhook ingestion (S08), the deterministic fakes that let the S07/S08 gates be
proven with no real send, the contract tests that let a real adapter replace a fake without touching callers, the
checklist before a first real call (gate H5), and the option of exposing our capabilities to external agents.

**Rests on:** blueprint §3.2, §4, §6.3, §7 (WF-03, 05, 06, 07, 08, 10, 13, 14), §8.2, §8.3, §9.1, §9.4, §9.6, §10.1,
§10.5, §11.2 to §11.4, §12, §13.4, §13.5, §14.3, §16.2, §16.5, §17.3, §21.

**Does not cover:** policy rule content (security area), Temporal workflow design (architecture, reliability), model
prompts and evals (research, agent areas), telemetry pipelines, cloud topology, the PWA. §5.7 names the dependencies.

## 3. Current state (what S00/S01 already give this area)

| Fact | Where it is recorded |
|---|---|
| **No integration code exists.** Only `apps/api`, `packages/contracts`, `packages/persistence`; no `packages/integrations`, `actions` or `policy`, no webhook route, no worker. | Repository tree; `docs/architecture/C4.md` (S01 note); `API_DESIGN.md` §1 (four routes) |
| Outbound is impossible at contract level: `execution.outbound_enabled: true` is a 422. | `docs/contracts/README.md` §2 item 5 |
| Gateway principle (Proposed ADR): one code path holds provider credentials; PDP re-check right before dispatch; stable operation key; ambiguous outcome becomes `unknown`; no blind retry. | `docs/architecture/adr-005-policy-tool-gateway.md` |
| Model access is a port with a mock default; the domain core imports no model SDK; vendor tracing off. | `adr-007-ai-execution-model-port.md` |
| The client `Idempotency-Key` is never forwarded to providers; effects use a separate server-generated key. | `adr-008-idempotency-semantics.md` item 10 |
| Error contract: `ErrorV1`, exactly 13 codes, one binding check order, `Retry-After` on 429/503, nothing sensitive in bodies. | `docs/contracts/HTTP_ERRORS.md` §1, §2, §5 |
| Integer paise, INR only; hard spend caps; reserve before each provider call, reconcile after; a zero estimate is refused; no clamping. Pure functions exist; enforcement ships with S04. | `docs/contracts/README.md` §2 item 9, §6 (Q-70, Q-85, Q-95); `packages/contracts/.../spend_caps.py` |
| Approval contracts for channels `email` and `calendar`, bound to a scope hash; pack manifest has a `connectors` list. | `packages/contracts/.../approvals.py`, `industry_pack.py` |
| Owner rulings: no ingestion adapter for real sources until G5 (D-13); channels deny-by-default, enabling one is an audited owner action after India DPDP + TRAI/DLT review (D-16); a meeting counts once per `(tenant_id, provider, provider_event_id)` and needs a provider receipt (D-15). | `docs/decisions/S01-ratified.md` §2, §3 |
| A test-only fault hook pattern: process configuration only, loadable only with `REVENUEOS_ENV=test`, refused elsewhere by `assert_profile_safety()`, never triggerable by a request. | `apps/api/src/revenueos_api/fault_inject.py`, `profile_safety.py` |
| Secret scan covers the whole repo; only the synthetic key (path + fingerprint) and `example-*` placeholders pass. | `S01-ratified.md` §8 "Secret scan scope" |
| Profiles: local = mocks only, loopback ports, no tunnels; CI = no secrets for S01 to S09, egress to registries only; staging (S10) = provider sandboxes only. MinIO removed; local S3 emulator open (Q-42). | `docs/architecture/DEPLOYMENT_PROFILES.md` §2 |
| Threats and tests for this area are named, not built (B8, B9, B10; SEC-029, 032, 033, 040, 041, 047, 048). Targets: `webhook_inbox` 30 days raw; provider tokens only in a secrets manager. | `docs/security/THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md` |

## 4. Gaps and risks, ranked

| # | Gap or risk | Why it matters | Answer |
|---|---|---|---|
| 1 | The blueprint adapter interface (§12.1) is a three-method sketch over `dict`: no result enum, error taxonomy, retry rule or key propagation. | Each adapter author would invent their own; "no blind retry" could not be tested uniformly. | §5.2 |
| 2 | Many providers lack reliable idempotency (blueprint §8.2; residual risk RR-08), and provider SDKs commonly retry internally (GK). | A hidden SDK retry after an ambiguous timeout is a duplicate send our records never see. | §5.2.3; modes F3, F15 |
| 3 | Webhook tenant resolution is undefined: the route `/v1/webhooks/{provider}` carries no tenant, the dedupe key needs `tenant_id`, RLS fails closed without tenant context (A-07), and the tenant must not come from the payload (threat model B10). | The first implementation would read the tenant from the body or bypass RLS. | §5.3.1 |
| 4 | Reconciliation versus spend caps: no provider call is made in `paused_budget` (`STATE_MACHINES.md`) and every call reserves at least 1 paisa (Q-95), yet a `receipt_query` for an `unknown` send is a provider call. | A goal paused on budget could not learn whether its email went out. | §5.2.6 |
| 5 | Fake drift: a fake kinder than the real provider makes the S07/S08 gates meaningless for H5. | "Passed against the mock" would be read as readiness. | §5.4 rule 8, §5.5 |
| 6 | Blueprint is silent on whether speech-to-text, push and identity-provider traffic pass the tool gateway; `AGENTS.md` says every external effect does. | Audio is Restricted data leaving to a processor. | §5.1 notes |
| 7 | Two ports (model port, ADR-007; integration port) will carry separate usage and error shapes unless aligned at S04. | Two accounting paths for one set of spend caps. | §5.7 S04 |
| 8 | "Version or event-time arbitration" (§12.3) has no stated rule; the action lifecycle (§9.4) has no transition for a bounce after `delivered`. | Reordered callbacks could regress state or revive a cancelled meeting. | §5.3.3 |
| 9 | No email, calendar, research, STT or model provider is selected (OPEN-05; blueprint names none). | The design must not assume provider features. | §5.4 rule 8 |
| 10 | An agent-facing surface is attractive for an agent-native product and is a new attack surface. | Confused-deputy and enumeration risk. | §5.6 |

## 5. Design and plan by stage

### 5.1 Inventory of external systems

**fake** = in-repo deterministic implementation, no network. **sandbox** = provider-operated test environment (real
network and account). **live** = production endpoint. Until the owner authorizes otherwise every stage uses a fake;
the last two columns give the earliest point the blueprint allows, not a plan.

| External system | Blueprint source | First stage | Proposed port | S-stage mode (local, CI) | Earliest sandbox | Earliest live, gate |
|---|---|---|---|---|---|---|
| Identity provider (OIDC, SSO; SCIM if contracted) | §3.2, §11.2(1), §20.1 | S01 synthetic signer (exists, `apps/api/.../tokens.py`); S09 OIDC adapter | `IdentityVerifier` | Synthetic signer; from S09 a local OIDC test fixture (SEC-034) | S10 staging ("real OIDC", §3.3) | G5, H6 |
| Model provider | §3.2, §4 | S04 | `ModelAgentAdapter` (ADR-007) | `MockModelAdapter` | After OPEN-05 (Q-111) and budget approval | H4; G5 for real data |
| Research / data sources | WF-03 | S05 | `ResearchSource` (read-only) | Fake over a synthetic corpus | After a data-source review (§16.2 S05) | D-13: none until G5 |
| Speech-to-text | §1.3, §8.4, §10.1 | S06 | `SpeechToText` | Fake with scripted transcripts (UX case DEV-WRONGTX) | After Q-119 and processor terms | No gate named; treat as H2 + OPEN-05 |
| Text-to-speech | §1.3 | S06 | none | Browser capability; blueprint silent on a server provider | n/a | n/a |
| Push notifications | §1.3, §10.5 | S06 | `OperatorNotifier` | Fake sink; default off, in-app inbox only (Q-122) | Owner decision Q-122 | Same |
| Email, outbound | WF-06, §8.2 | S07 | `OutboundMessageProvider` (blueprint name) | Fake | S10 staging | S11, **H5** |
| Email, inbound webhooks | WF-07, §8.3, §12.3 | S08 | `WebhookVerifier` + inbox | Fake emitter through the real ingress on loopback | S10 staging | S11, H5 |
| Calendar | WF-08, D-15 | S08 | `CalendarProvider` | Fake | S10 staging | S11, H5 |
| Object storage (S3-compatible) | §3.2, §4 | S05 artifacts, S06 audio | `ArtifactStore` | Open (Q-42); recommend a filesystem fake behind the port | S10 | G5 |
| Secrets manager / KMS | §4, §11.2(5) | S07 (first credential references) | `SecretResolver` | Fake resolver, values generated per run | S10 | G5, H6 |
| Outbound webhooks to customers or agents | **Blueprint silent** (§10.1 lists inbound only) | none | §5.6 | n/a | Owner decision | Owner decision |
| MCP servers consumed by our agents | §4, §12.4 | none planned (registry test SEC-040 at S04) | tool registry | None consumed | Security review per server | Same |
| ERP / industry adapters, signing platform (WF-09), telephony / SMS (OPEN-11) | §3.2, §4, §20.2 | No sprint in §16.2 | per pack | n/a | Per pack | G7; telephony after pilot |

Notes. Identity is inbound trust, not a tool call: it gets its own port with the same hygiene (timeouts, key cache,
fail closed); its only egress (key-set fetch) is one exact-host allowlist entry. Recommended default for the silent
case: speech-to-text and push calls **do** go through the gateway, because both move data out of the system.
Temporal, telemetry vendors and CI are infrastructure owned by other areas.

### 5.2 The adapter (port) contract

**5.2.1 Division of duty.** The gateway owns policy, approvals, budget, the idempotency record, state and audit. An
adapter is a pure translator to one provider: no database session, no policy logic, no retries, no clock or
randomness of its own, no payload logging. Only the gateway calls it, with a policy decision ID in hand. Provider SDK
imports are allowed only inside that adapter's package (the ADR-007 item 3 rule).

**5.2.2 Manifest** (static, versioned, hash-pinned in the tool registry, SEC-040):

| Field | Rule |
|---|---|
| `adapter_id`, `adapter_version`, `contract_version`, `provider_class` | e.g. `email.fake`, SemVer, `integration.v1`, one of `email` / `calendar` / `research` / `stt` / `push` / `object_store` / `secrets` / `identity` |
| `environment_class` | `fake`, `sandbox` or `live`. Startup refuses `fake` outside local/test, and refuses `sandbox` / `live` without an authorization record for that adapter and profile (extends `assert_profile_safety()`, the SR-08 pattern). |
| `operations` | Each blueprint §12.1 operation (`identity`, `consent`, `read`, `draft`, `dispatch`, `receipt_query`, `webhook_verify`, `reconcile`, `rate_limit`, `health`, `delete`, `export`) is `supported` or `not_supported`; never emulated. |
| `idempotency` | `provider_enforced` (same key twice = one effect), `provider_queryable` (effect can be looked up by our key), or `none` |
| `delivery_signal`, `query_consistency_lag_s` | `webhook` / `poll` / `none`; a "not found" earlier than the lag after dispatch is **not** definitive |
| `signature_scheme`, `signature_timestamp_semantics` | Scheme name; `per_attempt` or `original` (§5.3.2) |
| `egress_hosts`, `data_classes_sent` | Exact hostnames (empty for fakes), enforced by the egress guard; charter classes C0 to C3 (`PRODUCT_CHARTER.md` §5), never C4 |
| `price_table`, `limits` | Versioned integer-paise prices; max request bytes, per-operation timeouts, provider quota |

**5.2.3 Request, result, retry.**
`AdapterRequestV1` (built only by the gateway): `operation`, `operation_key`, `action_id`, `dispatch_id`,
`attempt_no`, `connector_id`, `credential_handle` (short-lived, never persisted), `payload` (a typed model per
operation, never a `dict`), `content_hash` (equals the approved hash for effects), `timeout_ms` {connect, read, total},
`deadline_utc`, `reservation_id`, `max_cost_minor`, `currency`, `policy_decision_id` (phase `pre_dispatch`),
`trace_id`, `correlation_id`.
`AdapterResultV1`: `outcome`; `provider_receipt` {`provider`, `provider_object_id`, `provider_request_id`,
`raw_receipt_hash`, `receipt_artifact_ref`} or null; `error` {`error_class`, `provider_code` (allowlisted enum, else
`other`), `retry_after_s`} or null; `usage` {unit counts per blueprint §14.3, `cost_minor_actual` or null,
`price_table_version`}; `rate_limit` or null; `items[]` only for multi-item calls. Times of record come from the
database at the gateway, never from the adapter or the provider.

| `outcome` | Meaning | Action lifecycle effect (§9.4) |
|---|---|---|
| `accepted` | Provider verifiably accepted; receipt present | `provider_accepted` (never `delivered`) |
| `rejected` | Definitive: no effect happened | `provider_rejected`, or retry per retry class |
| `unknown` | The request may have reached the provider | `unknown`; reconcile; never re-send |
| `partial` | Multi-item call, mixed results | Each item gets its own dispatch row and outcome |
| `not_supported` | Operation not in the manifest | Configuration error; alert |

| Retry class | When | Rule |
|---|---|---|
| `never` | `invalid_request`, `auth_failed`, `not_supported`, policy or budget refusal | No retry. `auth_failed` also sets the connector to `needs_reauth` and alerts. |
| `safe_not_sent` | Failure provably before the request left, or an explicit not-applied answer (`rate_limited`, documented 5xx) | Workflow backoff, bounded by deadline and budget; a new `attempt_no` with the **same** `operation_key`. A provider `Retry-After` is untrusted and clamped. |
| `idempotent_only` | Ambiguous result and the manifest says `provider_enforced` | Retry with the same key allowed; the declaration is contract-tested. |
| `reconcile` | Any other ambiguous result on an effect | No retry. `unknown`; `receipt_query` after the lag, with backoff; a verified, correlated webhook also counts as evidence; still ambiguous after the window means `requires_human` (blueprint §8.2). |

Adapter-internal retries are forbidden: HTTP clients and SDKs run with zero retries, and the conformance suite proves
exactly one request per call. Reads (research, free/busy) are `safe_not_sent` for every failure, bounded by budget.

**5.2.4 Idempotency key propagation.**

| Hop | Key | Rule |
|---|---|---|
| Client to API | `Idempotency-Key`, unique per `(tenant_id, key)` | Stops here; never forwarded (ADR-008 item 10) |
| Plan to action | `action_id` | Generated deterministically before any dispatch (blueprint §9.6) |
| Gateway to adapter | `operation_key` = hex SHA-256 of the JCS bytes of `{"action_id", "contract": "integration.v1", "operation", "tenant_id"}` (existing `jcs_canonicalize`) | Stable across attempts, restarts and a database restore; no PII; `attempt_no` is **not** part of it. `receipt_query` and `reconcile` reuse the key of the dispatch they concern. |
| Adapter to provider | The provider's dedupe field where one exists, plus the key in provider metadata for callback correlation (GK: availability varies) | Truncation rule declared per adapter, with a golden vector |
| Provider to us | `provider_object_id` (receipt), `external_event_id` (webhook) | Receipts unique on `(tenant_id, provider, provider_object_id)`; inbox on `(tenant_id, provider, external_event_id)` (blueprint §12.3) |

**5.2.5 Error taxonomy mapped to `HTTP_ERRORS.md`.** No new `ErrorCode` is needed. A provider failure never surfaces
as 401, 403 or 429 `rate_limited`, which describe the caller, not our dependency. Bodies never carry provider text.

| `error_class` | Typical cause | Retry class | Synchronous API call that depends on it (e.g. STT upload) | Asynchronous effect |
|---|---|---|---|---|
| `invalid_request` | Provider rejects the payload | `never` | 422 `validation_failed` only if the caller's input is the cause, else 500 `internal_error` | `provider_rejected` |
| `auth_failed` | Token expired, revoked, scope changed | `never` | 503 `dependency_unavailable` + `Retry-After` | Not dispatched; connector `needs_reauth`; goal `blocked` |
| `rate_limited` | Provider 429 | `safe_not_sent` | 503 + `Retry-After` | Attempt recorded as not applied |
| `unavailable` | Connect failure, provider 5xx, circuit open | `safe_not_sent` | 503 + `Retry-After` | Same |
| `timeout_ambiguous`, `malformed_response` | Sent with no complete answer; 2xx failing the strict schema | `reconcile` / `idempotent_only` | 503 + `Retry-After` (reads) | `unknown` |
| `not_supported` | Operation absent | `never` | 500 `internal_error` + alert | Blocked at registry validation |
| (gateway) policy denial | PDP, suppression, kill switch | n/a | 403 `forbidden` when it is the caller's own capability | `blocked` with a safe reason code |
| (gateway) reservation refused | Spend cap | n/a | 429 `spend_cap_reached` + `Retry-After` for new goals | Goal to `paused_budget`; no call |

**5.2.6 Receipts, reconciliation, spend, credentials, audit.** Write-ahead order for any effect:
(1) transaction 1: lock the action, PDP and suppression re-check, reserve spend, insert the dispatch attempt as
`dispatching`, audit `dispatch_started`, commit; (2) network call outside any transaction; (3) transaction 2: record
result and receipt, move the action state, settle the reservation, write the outbox event, commit. A `dispatching`
attempt with no result past its deadline is moved to `unknown` by a sweeper and reconciled; recovery never re-sends.

| Record | Contract fields (the persistence area owns the DDL) |
|---|---|
| `connector_bindings` | `(tenant_id, connector_id)`; provider, `environment_class`, granted scopes, `credential_ref`, `webhook_secret_ref` (current and previous), status `active` / `needs_reauth` / `killed` / `disabled`, sender-identity-verified flag |
| `action_dispatches` (blueprint §9.1) | Unique `(tenant_id, action_id, attempt_no)`; `operation_key`, adapter id and version, `policy_decision_id`, `reservation_id`, `content_hash`, outcome, `error_class` |
| `provider_receipts` | Unique `(tenant_id, provider, provider_object_id)`; `action_id`; `source` = `sync_response` / `receipt_query` / `webhook`; receipt hash; artifact reference. Append-only: a later source adds evidence, never overwrites. |
| `reconciliation_attempts` | Dispatch reference, sequence, method, result `confirmed_accepted` / `confirmed_not_applied` / `still_ambiguous`, next attempt time |
| `usage_reservations`, `usage_ledger` (§9.1, §14.3) | Reservation before the call, actual after, adjustment rows; integer paise, INR |
| Gateway audit row (extends `CAPABILITY_POLICY.md` §8), one per phase, same transaction as the state change | Phase (`intent_recorded`, `decision_request`, `decision_pre_dispatch`, `dispatch_started`, `adapter_returned`, `receipt_recorded`, `reconciled`, `blocked`); `tenant_id`, `actor_type`, `actor_id`, `on_behalf_of`, `capability`, `risk_tier`, `policy_version`, `policy_decision_id`, `approval_id`, `action_id`, `dispatch_id`, `attempt_no`, `operation_key`, adapter id and version, `connector_id`, `environment_class`, `content_hash`, `destination_hash` (never the raw address), `reservation_id`, `estimate_minor`, `actual_minor`, `outcome`, `error_class`, `provider_object_id`, `trace_id`, database time. Tamper evidence is the security area's design. |

Spend. Estimate = units x price from the versioned table, rounded **up** to whole paise, minimum 1 (Q-95). Remaining
= lowest of goal, tenant-day, global-month (Q-85); a refused reservation means no call. An `unknown` outcome holds its
reservation at the full estimate until reconciled. Non-integer rates are decimal-string fields (D-22). Recommended
answer to gap 4: each dispatch reservation includes a fixed reconciliation allowance, so `receipt_query` needs no new
reservation and can run while the goal is in `paused_budget`. Rate limits are a gateway-side token bucket per
connector and operation, with per-tenant and per-adapter ceilings set below the provider quota.

Credentials. The database stores only an opaque reference (`secretref://...`, enforced by a CHECK). `SecretResolver`
gives the gateway a short-lived handle at dispatch time: generated per run in local/test, from the secrets manager
with workload identity in cloud profiles (blueprint §4, §11.2(5)), never from `.env` there. Handles never enter logs,
prompts, workflow history or error bodies.

### 5.3 Inbound integration design (S08)

**5.3.1 Ingress and tenant resolution.** Recommended route: `POST /v1/webhooks/{provider}/{connector_id}`, with
`connector_id` an opaque server-generated UUID registered at the provider. This extends the blueprint route and needs
an owner ruling. The tenant comes only from the connector binding, read through one narrow database function for a
dedicated ingress role (an RLS exception of the same kind as the relay-role question Q-11). Checks follow the binding
`ERROR_CHECK_ORDER`; JSON is parsed only after the signature passes.

| Step | Check | On failure | Stored |
|---|---|---|---|
| route, method | Known route; `POST` only | 404 `not_found`; 405 + `Allow` | nothing |
| body_size | Bytes actually read, per-route limit (D-21 allows these; 64 KiB until set per provider) | 413 `payload_too_large` | counter |
| content_type | The type the manifest declares | 415 `unsupported_media_type` | counter |
| authn | Connector exists; signature over the **raw bytes**, constant-time, current or previous secret; timestamp inside the replay window on server time | 401 `unauthenticated`, **one identical body** for unknown connector, missing header, bad signature and stale timestamp (as for unknown tenant, `HTTP_ERRORS.md` §1) | Bounded quarantine record: metadata and body hash, not the body; alert on rate |
| status | Connector `disabled` (deprovisioned) | 403 `forbidden` | counter |
| rate | Per-connector ingest rate | 429 `rate_limited` + `Retry-After` | counter |
| persist | One transaction: inbox row (raw bytes, allowlisted headers, verifying key ID, database receive time, dedupe key). A structured opt-out or complaint also inserts its suppression entry here (blueprint §8.3). | Database unavailable: 503 + `Retry-After`. Unique violation: success. | row |
| ack | 2xx only after the commit (blueprint §12.3) | | |

No 422 or 409 on this route: a verified body that fails to parse is stored, marked `quarantined: malformed` and
acknowledged, because a retry cannot fix it and the raw bytes remain for replay after a parser fix.

**5.3.2 Replay window and dedupe.** Reject timestamps more than 300 s from server time (proposal; GK: a common
provider default, set per provider). If the manifest says `original` (the provider re-sends the first timestamp on
retries; GK: varies), the window must cover the provider's retry horizon and replay protection rests on the dedupe
key. Primary key `(tenant_id, provider, external_event_id)`; with no provider event ID the documented alternative is
`"h:" + sha256(raw bytes)`. A semantic key `(tenant_id, provider, provider_object_id, kind, provider_sequence or
event time)` catches one logical event re-sent under a new ID (GK). Dedupe keys hold identifiers only and outlive the
30-day raw body, for at least the window plus the provider's retry horizon.

**5.3.3 Processing, out-of-order and duplicate delivery.** Inbox states: `received` (stored, verified) →
`normalized` (parsed to `InboundEventV1`; `kind` is one of `reply`, `opt_out`, `complaint`, `bounce`, `delivery`,
`calendar_response`, `calendar_change`, `auto_reply`, `unknown`; events carry references, the payload stays in the
inbox) → one of `applied` (transition and outbox event in one transaction), `superseded`, `duplicate`,
`pending_correlation`, `quarantined` (reason `malformed`, `unknown_sender`, `unmatched`, `sender_unauthenticated`,
`schema_unsupported`) or, after bounded retries, `dead_letter` with an alert.

| Case | Rule |
|---|---|
| Same event ID again | Unique key; acknowledged; not processed |
| Same logical event, new ID | Semantic key; `duplicate` |
| Callback arrives before our own transaction 2 | Receipt upsert by `provider_object_id` or `operation_key`; otherwise `pending_correlation` until a timeout, then `quarantined: unmatched` |
| `delivery` and `accepted` in either order | Rank `dispatching` < `unknown` < `provider_accepted` < `delivered`; a transition only raises the rank |
| Bounce or rejection after `delivered` / `provider_accepted` | Blueprint §9.4 has no transition. Proposed: record the fact, keep the state, flag for review |
| Calendar change older than the applied one | Apply only if `(provider_sequence, event time)` exceeds the last applied for that object; else `superseded` |
| Cancellation after the meeting was counted | Reversal event; nothing deleted; counted once per `(tenant_id, provider, provider_event_id)` (D-15) |
| Payload names another tenant's objects | Lookup only inside the bound tenant; `quarantined: unmatched`; never a cross-tenant lookup (SEC-033) |

**5.3.4 "Opt-out wins".** Suppression is the one inbound effect that ignores ordering.
1. **Add-only.** Inbound events and models can add a suppression, never remove one; a later positive reply or an
   older "subscribed" event does not lift it. Removal is a human governance action.
2. **Deterministic first.** Structured opt-out, complaint and hard-bounce events suppress in the ingress transaction.
   Free-text replies pass a deterministic matcher (unsubscribe header, per-language keywords) before any model call;
   the model-assisted classifier (WF-07) may only add a suppression or flag for review.
3. **Dispatch race.** The suppression insert and transaction 1 of a dispatch lock the same gate row
   `(tenant_id, destination_hash)`. Guarantee to test: no dispatch attempt for a destination commits after a
   suppression for it committed. An attempt that committed first is disclosed as in-flight, never as undone (WF-10).
4. **Widest scope by default:** the address is suppressed for the whole tenant, all campaigns and channels.
5. **Stops never drop opt-outs:** a `killed` connector or suspended tenant still persists inbound events and applies
   deterministic suppression; only agent processing and outbound stop.

**5.3.5 Unknown sender quarantine.** A verified event is `unknown_sender` when it has no thread correlation to a
message we dispatched, or its sender is not a participant of that thread (blueprint §17.3 "reply from new address").
It is stored and quarantined; never shown to an agent; no model call; no contact auto-created. The deterministic
opt-out matcher still runs and suppresses the sender's address. The operator sees a generic "message needs review"
item (no content in push text) and may link it to a contact or discard it. The webhook signature authenticates the
provider, not the author: where the provider reports sender-authentication verdicts (SPF, DKIM, DMARC; GK), a failing
verdict means `quarantined: sender_unauthenticated`. Auto-replies are detected from headers (GK) and only logged. All
inbound text that does reach an agent is quoted untrusted evidence (blueprint §6.4).

### 5.4 Mock and sandbox strategy

One fake per provider class: model (ADR-007's mock, AI area), research source, speech-to-text, push, email, calendar,
artifact store, secret resolver, identity fixture. The fake's contract:

1. **Deterministic.** Injected clock, seeded randomness, no network; provider IDs derived from the `operation_key`;
   same script and inputs give byte-identical results and callbacks.
2. **Provider truth ledger.** The fake records what "the provider" did per `operation_key`. Tests assert duplicates
   and unauthorized sends against this ledger, not our tables. It lives outside the process under test (file-backed
   or a separate loopback process) so a worker kill cannot erase an applied effect.
3. **Scripted by test configuration only.** A versioned scenario file selects behaviour by operation, call ordinal or
   fixture tag. No request field, header or payload can trigger a mode (the FI-003 rule). Integers only.
4. **Callbacks are pumped by the test,** in the order it chooses, through the real ingress route on loopback with a
   real signature, so raw-byte verification and the inbox run end to end.
5. **No committed secrets:** signing secrets are generated per run; any literal in docs is an `example-*` placeholder.
6. **Reserved recipients only** (`.example`, `.test`, `.invalid`; GK: RFC 2606, RFC 6761). The fake rejects any other
   recipient and the gateway in local/test has the same allowlist, so a real address fails twice.
7. **Loadable only in local/test;** a non-test boot never imports fake modules. A synthetic price table makes
   reservation, ledger and caps run on every call.
8. **Capability profiles.** The default S07/S08 profile is the conservative one (`idempotency: none`,
   `delivery_signal: none`, nonzero query lag). Before H5 the gates are re-run with the fake set to the chosen
   provider's declared profile.

| ID | Scripted mode | Fake behaviour | What the system must then do |
|---|---|---|---|
| F1 | `ok` | Applies once, returns a receipt | `provider_accepted`; ledger count 1 |
| F2 | `timeout_before_apply` | No effect; caller times out | `unknown`; reconcile finds nothing after the lag; retry only as the class allows |
| F3 | `timeout_after_apply` | Effect applied; caller times out | `unknown`; reconcile confirms; **ledger count stays 1** |
| F4 | `rate_limited` | 429 with a retry hint; not applied | Backoff, same `operation_key`; no client-facing 429 |
| F5 | `server_error_not_applied` | 5xx; not applied | `safe_not_sent` retry |
| F6 | `auth_failed` | Credential rejected | No retry; connector `needs_reauth`; alert |
| F7 | `invalid_request` | Definitive rejection | `provider_rejected`; no retry |
| F8 | `partial_success` | Item k of n applied | Per-item outcomes; no item accepted without its own receipt |
| F9 | `malformed_response` | 2xx, truncated or wrong schema; applied and not-applied variants | `unknown` for effects; never parsed leniently |
| F10 | `query_lag` | `receipt_query` says not found until the lag passes | An early "not found" is not definitive |
| F11 | `duplicate_callback` | Same event ID N times; same logical event under a new ID | One business transition |
| F12 | `out_of_order_callback` | Chosen permutation (delivery before acceptance, cancel before update, opt-out after a later reply) | No rank regression; `superseded` rows; opt-out still applies |
| F13 | `malformed_payload` | Valid signature with invalid JSON, unknown kind, oversize, wrong content type | Quarantine or 413 / 415; nothing reaches an agent |
| F14 | `forged_callback` | Missing or bad signature, stale timestamp, signature over re-serialized JSON, retired secret, another tenant's connector | 401 identical body; no inbox row |
| F15 | `no_idempotency_double_apply` | A second call with the same key applies a second effect | Ledger count stays 1: proves no blind retry |
| F16 | `missing_callback` | No delivery signal ever | `downstream_unknown`, never `delivered` |
| F17 | `cost_over_estimate` | Actual usage above the estimate | Adjustment row; caps hold on the next reservation |

That no real send can happen in an S-stage gate rests on three structural checks, not on fake behaviour: an egress
guard test (adapter code in local/test cannot open a non-loopback connection), a CI check that no manifest with
`environment_class` `sandbox` or `live` is in the tree before its authorization record (the `probe_` check style),
and the absence of any provider credential (CI holds none for S01 to S09).

### 5.5 Contract testing and the first-real-call checklist

Three layers under `tests/contract/integrations/` (blueprint §4 "consumer contracts"):
1. **Port conformance suite,** parametrized over an adapter fixture; fake and real adapters pass the identical suite:
   typed request and result, outcome enum, manifest-declared idempotency, timeouts honoured, exactly one request per
   call, error mapping per §5.2.5, usage in integer paise, no secret or payload text in logs or exceptions.
2. **Fake fidelity.** Once a sandbox is authorized, sanitized provider request, response and webhook samples
   (synthetic recipients only) become hashed, versioned fixtures; the real adapter's parser and the fake both run
   against them and any difference fails. Signature vectors come from the provider's documentation.
3. **Caller invariance.** The S07/S08 gate scenarios run unchanged with the adapter swapped by configuration. A
   change introducing a real adapter may touch only its package, manifest, registry entry, tests and docs (CI path
   check); provider SDK imports are lint-restricted to that package.

**Before the owner authorizes an adapter's first real call** (H5 for outbound; items 3 to 19 also apply to model, STT
and identity adapters under their own gates). Every line needs linked, executed evidence.

| # | Item | Evidence owner |
|---|---|---|
| 1 | H5 outreach activation record: campaign, recipient provenance, contact basis, channels, sender identity, opt-out facility, complaint monitoring (blueprint §11.5, §16.5) | Business / legal owner |
| 2 | DPDP + TRAI/DLT review for the channel (D-16); provider terms, data-processing agreement, subprocessor entry, residency (D-18) | Legal, security |
| 3 | Blueprint §12.2 onboarding items answered in writing; manifest complete and hash-pinned | Integrations, security |
| 4 | Port conformance suite output for this adapter | QA |
| 5 | S07/S08 gate scenarios pass with the fake in this provider's capability profile | QA |
| 6 | Full scenario matrix run in the provider sandbox, synthetic recipients (separately authorized, earliest S10) | QA, SRE |
| 7 | Idempotency and reconciliation measured in the sandbox (duplicate key, timeout after apply, query lag written into the manifest) | Integrations |
| 8 | Webhook signature verified with provider vectors; secret rotation drill with overlap executed | Security |
| 9 | Credentials only as references in the secrets manager; minimum scopes reviewed; revocation drill; alert on scope change (blueprint §11.4, §11.6) | Security, SRE |
| 10 | Egress allowlist equals the manifest's exact hosts; SSRF suite passes | Security |
| 11 | Price table approved by the owner; caps configured; budget race test with this adapter's estimator | Owner, QA |
| 12 | Rate limits below provider quota; 429 storm and circuit-breaker test | SRE |
| 13 | Kill-switch drill at connector, tenant and global scope, with in-flight disclosure | Owner, SRE |
| 14 | Runbooks `UNKNOWN_SEND`, `WEBHOOK_OUTAGE`, `SECRET_COMPROMISE`, `PAUSE_KILL_SWITCH` tabletop-tested by a non-author (blueprint §21) | SRE |
| 15 | Dashboards and alerts: unknown sends, webhook verification failures, provider 429/5xx (blueprint §13.4) | Observability |
| 16 | Provider-side delete/export tested, or recorded `not_supported` with a compensating process (WF-12) | Privacy |
| 17 | Restore drill: providers reconciled before any outbound replay (blueprint §13.5) | SRE |
| 18 | Independent security review by a non-implementer; rollback is a configuration revert to disabled | Security reviewer |
| 19 | First-call guard rails: owner-approved recipient allowlist, daily send cap, first message to an owner-controlled mailbox, approved on the approval card with step-up, receipt chain inspected by the owner | Owner |

### 5.6 Agent-facing integration surface (OPTION, needs an owner decision)

The blueprint defers A2A (§12.4), puts consumed MCP servers behind the gateway (§4, §12.4) and is silent on exposing
our own capabilities. Today `CAPABILITY_POLICY.md` denies `goal.create` to the `agent` role and denies
`approval.decide` to agents always.

| Option | What it is | Conditions if chosen |
|---|---|---|
| A. None (recommended now) | External agents get nothing; humans use the PWA | None |
| B. MCP server over the existing API | A thin protocol translator in front of `/v1`; tools map one to one to existing capabilities. First set read-only: `goal.read`, `goal.events.read`, `action.read`, `evidence.read`. `goal.create` only after an owner change to the capability policy. Never `approval.decide`, policy, budget, kill-switch release or export. | Same authentication, `ERROR_CHECK_ORDER`, idempotency keys, PDP, budgets and audit as any API caller; a new principal type (e.g. `external_agent`, default deny) recorded with `on_behalf_of`; the translator holds no database or provider credentials; tool descriptions static, versioned, hash-pinned; text that originated outside the system is returned as marked untrusted quotation; per-principal rate and spend limits. Protocol authorization details are GK: check the current MCP specification. |
| C. Signed outbound webhooks | Tenant-registered subscriptions to event types; payload is identifiers and event type only, the subscriber fetches details through the authenticated API; signed with timestamp and event ID; at-least-once, bounded retries | Each delivery is an external effect through the gateway (destination allowlist, SSRF controls, budget, audit, kill switch) using the §5.2 port; creating a subscription is `integration.connect` (R3, step-up) |
| D. A2A | Agent-to-agent protocol | Deferred by the blueprint |

Recommendation: A through S09. Decide read-only B and C no earlier than S09 (real OIDC and step-up exist); enable
neither for a non-synthetic tenant before G5. Either needs its own threat-model section and an independent review.

### 5.7 Plan by stage

| Stage | Contracts and interfaces to design | Negative cases and failure paths to test | Gate evidence to require | Depends on |
|---|---|---|---|---|
| S02 | Contract-only: `integration.v1` types (§5.2), `operation_key` with golden vectors, inbox state function, fake scenario schema. No adapter, no route. | Float or oversize values in any model; unknown `outcome` / `error_class`; `operation_key` changing with `attempt_no`; illegal inbox transitions (all pairs) | Contract test output; schema drift check | Architecture (event registry); persistence (dedupe primitive shared with the outbox consumer) |
| S03 | Adapter call as a Temporal activity (timeouts, heartbeat, retry policy derived from the retry class); write-ahead sequence with a no-effect echo fake | Kill the worker at each of the three boundaries; Temporal retries an activity after an ambiguous result | Fake ledger count 1 in every crash case; workflow history | Reliability, architecture |
| S04 | Gateway skeleton; tool registry with pinned manifests; `SecretResolver` port; `environment_class` startup checks; model port usage and error record aligned with §5.2 | SEC-040 manifest swap; fake outside test refused; unauthorized sandbox/live manifest refused; refused reservation means zero adapter calls; SEC-044 | Startup-refusal and registry test output; ledger equals fake usage | AI area (ADR-007), security (PDP), budget |
| S05 | `ResearchSource` fake over a synthetic corpus; `ArtifactStore` port; egress guard | SEC-041 SSRF set; a source off the allowlist is never queried (WF-03); F4, F5, F8, F9 on reads; SEC-046 | Egress guard output; zero blocked-source queries in the fake ledger | Research, security; Q-42 |
| S06 | `SpeechToText` fake; `OperatorNotifier` fake (off by default) | Wrong-transcript fixture; STT timeout gives 503 and text fallback; push text outside the fixed allowlist refused (SEC-035) | Audio in the fake ledger only with consent; no push when disabled | UX; Q-119, Q-122 |
| S07 | Email fake; `connector_bindings`; credential references; dispatch, receipt, reconciliation and audit records | F1 to F10, F15, F17; SEC-031; SEC-047; a suppressed recipient never reaches the fake (WF-05); kill switch during dispatch; restore then reconcile before replay | Blueprint S07 gate ("no unauthorized/duplicate test sends; unknown quarantined") shown from the fake ledger; receipt chain per action | Security (PDP, approvals), reliability, persistence |
| S08 | Webhook ingress and inbox (§5.3); calendar fake; `InboundEventV1`; suppression gate row | F11 to F14, F16; SEC-029, 032, 033, 048; opt-out during a kill switch; unknown sender; booking race and double create (WF-08); cancel after count | Blueprint S08 gate ("out-of-order events safe, opt-out wins, no imaginary bookings"); §16.4 demo on fakes only | Security, reliability, agent area (reply classifier) |
| S09 | OIDC adapter against a local test identity provider; connector consent flow (design); `delete` / `export` operations for WF-12; ingress role review | SEC-034 revocation; wrong issuer or audience; provider `delete` not supported gives an explicit record | Isolation tests on inbox and connector tables | Security, privacy |
| S10 | Real secrets manager; sandbox adapters in staging (needs authorization); fake-fidelity fixtures; webhook secret rotation | Rotation with overlap; edge 413 in `ErrorV1` shape on the webhook route; provider outage drill (WF-14) | Conformance output per sandbox adapter; restore-reconcile drill | SRE, observability |
| S11, S12 | Nothing new: run the §5.5 checklist (S11); decision record on §5.6 and a per-pack connector onboarding template, blueprint §20.2 (S12) | Stop drill on the live connector | Signed H5 record with evidence links; decision record | Owner, legal |

## 6. First tickets

Ticket IDs are placeholders; the orchestrator assigns real ones. None starts before the S01 gate is signed. A fifth
candidate (the S03 echo-fake crash proof, row S03 above) is left to the reliability area's S03 ticket set.

```yaml
issue_id: INT-A  # placeholder
objective: "Define integration.v1 as typed contract models: AdapterManifestV1, AdapterRequestV1, AdapterResultV1, outcome / error_class / retry_class enums with a total mapping, operation_key with golden vectors. No adapter, no I/O."
preconditions: ["S01 gate signed", "owner agrees contract-only integration work may be scheduled in S02"]
owned_paths: ["packages/contracts/src/revenueos_contracts/integrations.py", "packages/contracts/tests/test_integrations*.py", "packages/contracts/tests/vectors/operation_key.*", "docs/contracts/INTEGRATION_PORT.md"]
interfaces_to_preserve: ["ErrorV1 and its 13 ErrorCode values", "revenueos.event.v1", "AmountMinor and the number rule", "jcs_canonicalize"]
constraints: ["contracts only", "no network", "no new ErrorCode", "synthetic examples only", "schemas generated, never hand-edited"]
negative_tests: ["operation_key differs by tenant, action and operation and is equal across attempt_no", "float cost rejected", "unknown enum value rejected", "outcome accepted without a receipt rejected", "fake manifest with non-empty egress_hosts rejected"]
evidence_required: ["executed pytest output", "export_schemas --check output", "commit SHA"]
done_when: "independent reviewer passes it and the owner accepts the contract in the S02 gate record"
```

```yaml
issue_id: INT-B  # placeholder
objective: "Define the webhook ingress and inbox contract: check-order table, InboundEventV1, pure inbox state function, dedupe and semantic keys with vectors, delivery-rank function, add-only suppression decision function"
preconditions: ["S01 gate signed", "owner ruling on the webhook route shape (open question webhook-route)"]
owned_paths: ["packages/contracts/src/revenueos_contracts/inbound.py", "packages/contracts/tests/test_inbound*.py", "docs/contracts/WEBHOOK_INGRESS.md"]
interfaces_to_preserve: ["ERROR_CHECK_ORDER", "HTTP_ERRORS.md fixed-body rules", "event payloads hold references, not PII"]
constraints: ["contracts and documentation only", "no route, no table", "no real provider payload samples"]
negative_tests: ["all inbox state pairs", "rank never decreases", "opt-out decision applies for every event order", "decision object has no truth value (as PausedBudgetExitDecision)"]
evidence_required: ["executed pytest output", "commit SHA"]
done_when: "security reviewer (not the author) signs the ingress table and the owner accepts it"
```

```yaml
issue_id: INT-C  # placeholder
objective: "Specify the fake-provider contract: FakeScenarioV1 schema, mode enum F1-F17, truth-ledger record shape. No fake is implemented."
preconditions: ["INT-A accepted"]
owned_paths: ["docs/contracts/FAKE_PROVIDERS.md", "packages/contracts/src/revenueos_contracts/fake_scenarios.py", "packages/contracts/tests/test_fake_scenarios*.py"]
interfaces_to_preserve: ["integration.v1", "D-12 rule: test behaviour is process configuration only"]
constraints: ["no secrets or realistic addresses in examples (reserved domains and example-* only)", "integer-only numbers"]
negative_tests: ["scenario with a non-reserved recipient rejected", "unknown mode rejected", "scenario selecting behaviour by request content rejected"]
evidence_required: ["executed pytest output", "secret-scan output on the new files"]
done_when: "QA confirms every S07/S08 gate clause maps to at least one mode"
```

```yaml
issue_id: INT-D  # placeholder
objective: "Adapter registry with manifest hash pinning, environment_class startup refusal, SecretResolver port with a per-run fake, and the CI check that no sandbox/live manifest is in the tree"
preconditions: ["S03 gate signed", "ADR-005 accepted by the owner", "INT-A accepted"]
owned_paths: ["packages/integrations/registry/**", "packages/integrations/secrets/**", "tests/security/test_adapter_registry.py", "tests/ci/test_no_real_adapter.py"]
interfaces_to_preserve: ["assert_profile_safety() as the single startup guard (S01-ratified section 1.1)", "secret-scan allowlist rules"]
constraints: ["no cloud SDK", "no secret values in the database, the repository, or .env for cloud profiles", "security reviewer is not the implementer"]
negative_tests: ["swapped manifest (SEC-040)", "fake registered outside local/test", "sandbox manifest in the tree fails CI", "credential field holding a non-reference value rejected", "handle text absent from logs"]
evidence_required: ["executed startup-refusal output", "CI check output", "commit SHA"]
done_when: "security reviewer passes and the owner signs the S04 gate"
```

## 7. Needs owner authorization (none of this is authorized today)

| Item | Covering gate or decision |
|---|---|
| Any provider sandbox account or network call to a provider (email, calendar, research, STT) | ADR-009 sandbox rule; staging at S10; H6 |
| Any real or paid model API call | OPEN-05 (Q-111), H4, spend caps Q-70 |
| Ingestion from any real research or data source | D-13: none until G5 |
| Connecting a real provider account or OAuth grant (`integration.connect`) | H5; R3 with step-up |
| The first real email or calendar action; any real recipient | H5, G5; D-16 |
| Real identity provider tenant; cloud secrets manager and KMS; a publicly reachable webhook endpoint or tunnel | S09/S10; H6 |
| Enabling Web Push; sending real audio to a speech-to-text processor or retaining audio | Q-122; Q-119, OPEN-05, OPEN-07 |
| Recorded provider samples containing any real person's data | G5, H5, H7 |
| Exposing an MCP server or outbound webhooks; consuming any third-party MCP server | Owner decision plus H2 review (§5.6; blueprint §12.4) |
| Telephony or SMS | OPEN-11 |
| Paid spend of any kind; merging to `main`; production deployment | Stage gates; H8 |

## 8. Open questions for the owner

| Slug | Question | Recommended default |
|---|---|---|
| webhook-route | May the ingress route be `/v1/webhooks/{provider}/{connector_id}` (blueprint: `/v1/webhooks/{provider}`)? | Yes; tenant only from the connector binding |
| webhook-auth-failure-code | Unknown connector, bad signature and stale timestamp: one identical 401? | Yes; reason logged server-side only |
| webhook-body-limit | Per-route body limit for webhooks (reply bodies may exceed 64 KiB) | 64 KiB until a provider is chosen, then its documented maximum |
| ingress-db-role | A dedicated ingress database role with one lookup function (an RLS exception like the relay role)? | Yes, security-reviewed, with A-07-style tests |
| inbound-during-stop | Do kill switch and tenant suspension still accept and persist inbound events? | Yes; deterministic suppression still applies; agent processing stops |
| opt-out-scope | Does an opt-out suppress one campaign, one channel, or everything for that address in the tenant? | Everything in the tenant until legal rules otherwise |
| suppression-removal | Who may remove a suppression, at what risk tier? | Humans only, R3 with step-up; never an inbound event or a model |
| reconcile-under-cap | May `receipt_query` run while a goal is in `paused_budget`? | Yes, paid from a reconciliation allowance reserved with the dispatch |
| price-table-currency | How do provider prices quoted in another currency become paise? | Owner-set fixed price table per version; no live exchange rate |
| multi-item-dispatch | May one adapter call carry several recipients? | No in S07: one action, one recipient, one call |
| non-queryable-provider | Is a provider with neither idempotency nor a receipt lookup eligible? | Single attempt only; every ambiguous result goes to `requires_human`; no H5 without an owner exception |
| gateway-scope-stt-push | Do speech-to-text and push calls go through the gateway? | Yes; identity key-set fetch is the only exception, on an exact-host allowlist |
| late-negative-signal | State after a bounce or rejection that follows `delivered` / `provider_accepted` | Record the fact, keep the state, flag for human review |
| unknown-sender-review | Which role reviews quarantined unknown-sender messages? | `business_owner`, R1, link or discard only |
| fake-loopback-process | May fakes run as a separate loopback process so the ledger survives worker kills? | Yes, 127.0.0.1 only, test profile only |
| sandbox-before-h5 | Is a provider sandbox run with synthetic recipients authorized at S10, before H5? | Yes, in staging only, under its own recorded authorization |
| agent-surface | Expose capabilities to external agents (§5.6 options A to D)? | A now; revisit read-only B and C at S09 |

## 9. Sources

Repository paths read (commit `c9d6301`): `AGENTS.md`; the blueprint (§0 to §18, §20 to §24);
`docs/decisions/S01-ratified.md` (§2, §3, §5, §8 to §8.8); `docs/architecture/adr-004`, `adr-005`, `adr-007`,
`adr-008`, `API_DESIGN.md` (§1), `C4.md`, `DEPLOYMENT_PROFILES.md` (§2), `ADR_QUESTIONS.md` (Q-01 to Q-32 and the
rows for Q-42, Q-111, Q-119, Q-122); `docs/contracts/HTTP_ERRORS.md`, `README.md`, `STATE_MACHINES.md`;
`docs/security/CAPABILITY_POLICY.md`, `THREAT_MODEL.md` (B8 to B10, residual risks), `ADVERSARIAL_TESTS.md` (SEC-027
to SEC-049), `PRIVACY_DATA_MAP.md`; `docs/product/PRODUCT_CHARTER.md` (§5, §6.1, §8), `UX_CONTRACT.md` (voice, push,
state labels); `apps/api/src/revenueos_api/fault_inject.py` and `profile_safety.py` (header comments);
`packages/contracts/src/revenueos_contracts/approvals.py`, `industry_pack.py`; `tests/gate_exclusions.toml`.

External sources: none; no web research was performed. Every statement about how providers, RFCs or the MCP
specification behave is marked GK and stays unverified until checked against current documentation before S07.
