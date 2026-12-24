# 06. Real-time usage: live interaction and live metering

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- **Author:** roadmap fan-out agent, area "real-time usage". No web research was done (not allowed for this area). Any statement about browser or proxy behaviour that is not in the repository is marked *assumption*. Every number marked *proposed* is a starting value to be measured, not a result.

## 1. Scope

The owner's phrase "real time usage" is read as two linked topics.

- **(A) Real-time interaction:** how a person or an agent sees and steers work while it happens: the server-to-client event stream, live goal and task status, approvals arriving live, pause/stop that takes effect immediately, cross-device resume, push-to-talk voice with text fallback.
- **(B) Real-time usage metering:** live accounting of what each tenant and goal consumes (provider cost in integer paise, tokens, audio, actions, sends), reservation before each provider call, settlement after, enforcement of the ratified hard caps and of rate limits while work runs.

They are linked because the same commit-ordered event log proves both: that nothing was dispatched after a pause, and that nothing was spent after a cap refusal.

**Rests on:** blueprint §1.2, §1.3, §4 (Streaming row, cost principle), §6.2, §6.3, §7 (WF-01, WF-06, WF-10, WF-13), §8.2, §8.4, §9.1, §9.3, §9.5, §9.6, §10.1, §10.4, §10.5, §11.4, §13.2, §13.3, §14.3, §16.2, §17.3; `docs/decisions/S01-ratified.md` D-19, D-22, D-23, §8 (spend caps, error precedence), §8.2 (number rule), §8.4 (no clamping, `paused_budget` exits, cap windows), §8.5 (zero estimate, database time, tzdata).

**Does not cover:** policy/approval semantics (security area), Temporal workflow design (architecture, reliability), dashboards and alert routing (observability), provider adapter internals (integrations), visual design and copy (AX/UX), customer billing (blueprint §20.3). Sibling files in `docs/roadmap/` were being written in parallel and were not read; dependencies on them are named by area only.

## 2. Current state (S00 and S01)

| Topic | What exists today | Where |
|---|---|---|
| Transport | Decided upstream: "SSE for goal/status; WebSocket/WebRTC only where needed"; "Server state authoritative; reconnect resumes" | Blueprint §4, §1.3; `docs/architecture/adr-001-conversational-pwa.md` decision 4 (status Proposed) |
| Routes | Named but not built: `GET/SSE /v1/goals/{id}/events`, `POST /v1/goals/{id}/commands`, `POST /v1/voice/transcriptions`, `POST /v1/conversations/{id}/messages`. Built: `POST /v1/goals`, `GET /v1/goals/{id}`, two health routes; every other path is 404 | Blueprint §10.1; `docs/architecture/API_DESIGN.md` §1 |
| Event log | Envelope `revenueos.event.v1`; registry holds one type, `goal.created`; the outbox row is written in the goal transaction; no relay, no consumer | `packages/contracts/src/revenueos_contracts/events.py`; API_DESIGN §1, §4 |
| Ordering | `outbox_events` has no sequence column. IDs are application-generated UUIDv7 (D-19: no global cross-tenant sequences); `occurred_at` defaults to `now()`. The app role has SELECT and INSERT only, no UPDATE | `packages/persistence/.../migrations/versions/0001_a07_tenant_tables_rls.py` |
| Goal states | 10 states including `paused` and `paused_budget`; pure transition functions; S01 writes only `accepted` | `docs/contracts/STATE_MACHINES.md` |
| Spend caps | Constants (per goal 50,000 paise, per tenant-day 200,000, global month 2,500,000), `remaining_budget_minor`, `reservation_allowed` (no clamping, zero refused), calendar-window functions, pinned-tzdata loader. No enforcement | `packages/contracts/src/revenueos_contracts/spend_caps.py` |
| 429 | Codes `rate_limited` and `spend_cap_reached`, both with `Retry-After`; check step 5 is reserved; only a test-profile hook can force it | `docs/contracts/HTTP_ERRORS.md` §1, §2; API_DESIGN §3 row 5, §7.1; `apps/api/src/revenueos_api/app.py` (`_rate_and_spend`) |
| Spend window zone | `REVENUEOS_SPEND_WINDOW_TZ`, default `Asia/Kolkata`; startup refused in every profile if the zone cannot load | API_DESIGN §5 check 6; `apps/api/src/revenueos_api/spend_window.py` |
| UX contract | Connection indicator, reconnect with backfill, `server_state_version` gap rule, pause/stop rules, push-to-talk flow, cross-device scenario SC-5 | `docs/product/UX_CONTRACT.md` §4, §6, §7, §8.2, §13 |
| Capabilities | `goal.events.read` (S02/S06), `goal.command` (S02), `conversation.message` (S06), `budget.change` (S04). None for reading usage | `docs/security/CAPABILITY_POLICY.md` §3 |
| Planned tests | SEC-044 budget race (S04), SEC-049 voice misrecognition (S06) | `docs/security/ADVERSARIAL_TESTS.md` |
| Data classes | Voice audio: do not retain by default. `usage_ledger`: Internal-Tenant, financial retention | `docs/security/PRIVACY_DATA_MAP.md` |
| Tables | Only `tenants`, `goals`, `goal_requests`, `outbox_events`. No usage, reservation, conversation, message or action table | migrations 0001, 0002 |
| Goal read | `GoalReadV1` has `row_version`; no budget fields and no event cursor | `docs/contracts/schemas/goal_read.v1.json` |
| DB pool | Default 5 connections per API process, `max_overflow=0` | API_DESIGN §6 |

## 3. Gaps and risks, ranked

| # | Gap or risk | Why it matters | Stage |
|---|---|---|---|
| 1 | **No commit-ordered cursor.** UUIDv7 and `occurred_at` are assigned before commit, so a reader paging on them can skip an event that commits late and never see it | Lost approval or pause events on the client; every part of (A) depends on this | S02 |
| 2 | **"Immediately" is undefined.** WF-10 and §16.4 say pause blocks new effects immediately; the blueprint gives no definition and no number | Untestable, so a pause could be only eventually effective | S02, proven again in S04 and S07 |
| 3 | **No reservation gate; cap race.** Concurrent agents can overspend unless reservation is one atomic database step (WF-13, SEC-044) | Denial of wallet | S04 |
| 4 | **The global month cap crosses tenants,** but every table is FORCE RLS per tenant. One tenant can also exhaust the cap for all | Needs a reviewed RLS exception; noisy neighbour | S04; before pooled SaaS |
| 5 | **Open metering details:** what "breached" means for new goals, estimate basis, rounding, currency conversion, hold expiry, unknown call outcome, requested goal budget against the ₹500 cap | Each one changes money behaviour; rulings are silent | S04 contract |
| 6 | **Parallel calls and `paused_budget`.** STATE_MACHINES rule 4 says `paused_budget` has no in-flight calls. With parallel tasks, earlier reserved calls can still be running when a later reservation is refused | The UI would make a false "nothing running" claim | S04 |
| 7 | **Stream lifetime against authorization.** Tokens live at most 15 min (D-11); a stream can outlive the token, a suspension or a role change | Stale access | S02 rule, S06 and S09 tests |
| 8 | **Streams against a pool of 5.** A stream handler that holds a connection while idle exhausts the pool | Self-inflicted outage | S06 |
| 9 | **No error code for a state conflict.** UX §5.4 expects 409 on a stale approval tap; `ErrorV1` has only `idempotency_key_conflict` for 409 | Commands and approvals cannot report "already decided" | S02 contract |
| 10 | **No usage read path.** "What did you spend yesterday?" (blueprint §1.2, both wireframes) has no endpoint, capability, or `paused_budget` label in UX §5.9 | The owner cannot see the meter | S04, S06 |
| 11 | **Voice contract gaps.** Fractional confidence is forbidden by the number rule; audio body limit, content types and the idempotency fingerprint of a non-JSON body are undefined; a real STT provider is paid spend | Blocks S06 contract freeze | S06 |
| 12 | **Log retention against replay.** ADR-004 says the outbox needs a cleanup policy in S02; purged rows cannot be replayed | Resume would silently lose history | S02 |
| 13 | **Token-by-token reply streaming** is allowed by UX §5.2 but has no contract; the blueprint is silent | Risk of a second, unlogged content channel | S06 |

## 4. Proposed design A: real-time interaction

### 4.1 Transport decision

| Requirement (source) | SSE | WebSocket | Cursor polling (plain GET) |
|---|---|---|---|
| One-way progress, server to client (§4, §1.3) | Fits | Two-way channel is not needed: commands are idempotent POSTs | Fits; latency equals the poll interval |
| Resume from last cursor with backfill (§10.5) | `Last-Event-ID` on reconnect (*assumption*: standard browser behaviour) | Hand-built | Native (`after=`) |
| Authenticated and tenant-scoped (§10.5) | An ordinary HTTP request: the ratified check order and `ErrorV1` apply before the stream starts | Custom handshake; errors after upgrade are not `ErrorV1` | Same as any GET |
| One canonical command path (§1.3), Idempotency-Key, step-up (§10.1) | Commands stay on POST | Invites commands over the socket: a second command path | Commands stay on POST |
| Works in a browser tab and installed PWA (§1.3) | Plain HTTP; needs no response buffering at the edge and a heartbeat (*assumption*) | Upgrade can be blocked by some proxies (*assumption*) | Always works |
| App suspended on mobile (UX §13.4) | Stream dies; resume by cursor | Same | Same |
| Agents and tests as consumers | Works | Heavier client | Simplest |

**Recommended default** (it matches what the blueprint already fixes):

1. **SSE** is the primary server-to-client channel in the PWA (S06).
2. **Everything client-to-server stays an ordinary HTTPS POST** (messages, commands, approvals, voice upload). Nothing is ever sent up a stream.
3. **Cursor-paged JSON GET** on the same route, with the same event bodies, is built first (S02) and stays as the permanent fallback for agents, tests and hostile networks. SSE is only framing over the same reader. The route chooses by `Accept`.
4. **WebSocket: not in V1.** WebRTC only with the later realtime-audio feature flag (§1.3), under its own gate.

**Already fixed upstream:** SSE for goal/status (§4); server state authoritative (§1.3); last-seen cursor, authenticated SSE, backfill, optimistic UI only for the user's own message, generic push text (§10.5); route `/v1/goals/{id}/events` (§10.1). **Open upstream and not re-decided here:** conversation-level stream (Q-36), history endpoint (Q-34), browser token storage (Q-38), pause-all (Q-33), card `kind` enum (Q-39).

### 4.2 Event stream contract (`stream_event.v1`, proposed)

```json
{"seq": 42, "event_id": "uuid", "type": "goal.paused", "goal_id": "uuid",
 "occurred_at_utc": "2026-12-24T10:00:00Z", "actor_type": "human", "actor_is_viewer": true,
 "data": {"from": "running", "row_version": 7, "in_flight_action_ids": []}}
```

| Rule | Contract |
|---|---|
| Ordering | `seq` is a per-goal integer, starting at 1 (`goal.created`), **gapless and commit-ordered** (§4.3). There is no ordering guarantee across goals. `seq` is the value UX §4 calls `server_state_version` |
| Cursor | The cursor is the last `seq` the client processed. SSE sends it as `id:`; the client returns it in `Last-Event-ID` or `?after=`. It is a position, never a credential |
| Delivery | At least once. The client drops `seq` ≤ last processed and treats `seq` > last + 1 as a gap: stop rendering, refetch from the last good cursor |
| Content | An allow-list per event type, deny by default: an event type with no registered stream projection is never sent. `data` holds IDs, enum values, counts and integer paise only. No free text, intent, recipient, message body, tenant ID or principal ID. Details are fetched by authenticated GET (blueprint §9.3, §10.5) |
| Numbers | Integers only (number rule, S01-ratified §8.2). Money fields end in `_minor` with a `currency` beside them (D-22) |
| Persisted or not | Only persisted log events carry a `seq`. Control frames (`stream.hello` with `head_seq` and heartbeat interval, `stream.reset` with a reason, `stream.bye` with a reason) and reply text deltas (`message.delta`) are never persisted and never carry an `id:`, so they cannot move the cursor |
| Classes | **Must-deliver:** status changes, approvals, receipts, policy blocks. **Latest-wins:** `goal.progress`, `usage.changed`; the server may drop an older one when a newer one for the same goal is queued |
| Unknown types | The client ignores unknown `type` values and unknown `data` fields; adding a type is a MINOR change (same rule as error codes, HTTP_ERRORS §1) |
| Paged form | `GET /v1/goals/{id}/events?after=<seq>&limit=<n>` returns `{"events": [...], "head_seq": n, "has_more": bool}`; `limit` ≤ 200 *(proposed)* |
| Check order | 404/405, 401, 403 (tenant status, then `goal.events.read`), 429, 422 (malformed cursor), 404 (goal missing or in another tenant, identical body), then 200. Same order as `GET /v1/goals/{id}` (HTTP_ERRORS §2.3) |

Event types by stage (names follow the blueprint §9.3 suggested list where one exists):

| Stage | Types added to the registry and the stream allow-list |
|---|---|
| S02 | `goal.created` (exists), `goal.planning_started`, `goal.paused`, `goal.resumed`, `goal.cancelled`, `goal.blocked`, `goal.failed` |
| S03, S04 | `goal.plan_accepted`, `task.started`, `task.completed`, `task.blocked`, `goal.paused_budget`, `goal.completed`, `usage.changed`, `goal.progress` |
| S05 | `evidence.recorded`, `organization.qualified` (references only) |
| S06 | `message.created`, `message.completed`; non-persisted `message.delta` |
| S07, S08 | `action.proposed`, `action.approval_requested`, `action.approved`, `action.denied`, `action.dispatch_started`, `action.provider_accepted`, `action.provider_unknown`, `contact.opted_out`, `conversation.reply_received`, `meeting.provider_confirmed` |

### 4.3 One source of truth: the stream is a read of the event log

1. A stream event is a redacted projection of a committed event-log row. The API reads rows with `seq > cursor` inside a tenant transaction (RLS applies), projects them and sends them. There is no in-memory bus, cache or second table that a client can observe ahead of, or instead of, the log.
2. Any wake-up signal (a short poll of the log head, or `LISTEN/NOTIFY`) is only a hint to run that SELECT. A hint carries no business data. A lost hint costs latency, never an event.
3. **Per-goal sequence.** The transaction that writes an event increments a per-goal counter row as its last write before COMMIT and stores the value on the event. The row lock is held until commit, so `seq = n` is visible before `seq = n + 1` can be allocated; a rollback leaves no hole. Unique key `(tenant_id, goal_id, seq)`. This respects D-19 (no global sequence).
4. Rejected alternatives: ordering by UUIDv7 or `occurred_at` (not commit-ordered, loses events); a global `bigserial` (D-19; gaps on rollback; still not commit-ordered); a per-tenant counter (one hot row per tenant); a transaction-snapshot horizon (correct, harder to test). Recorded as an open question.
5. **Requirements on whichever table is the log** (blueprint §9.1 lists both `domain_events` and `outbox_events`; only the outbox exists): retention at least as long as the replay window; append-only for the app role; the per-goal `seq`; tenant RLS; and exactly one log row per outbox row with the same `event_id`, written in the same transaction and proven by a contract test.
6. `GoalReadV1` gains `events_cursor` (the goal's `seq` at read time) in a MINOR bump, so a client can take a snapshot and then subscribe from exactly that position.

### 4.4 Resume, replay limits and cross-device

| Case | Behaviour |
|---|---|
| Reconnect with a cursor | Replay `seq > cursor` from the log, then go live. No duplicate cards: the client keys on `seq` |
| Cursor older than the replay limit (1,000 events *proposed*, or older than log retention; D-23 conversation placeholder is 30 days) | `stream.reset` (`cursor_too_old`). The client discards goal state, reads `GET /v1/goals/{id}`, and subscribes from `events_cursor` |
| Cursor ahead of the head (forged, or the database was restored to an earlier point, blueprint §13.5) | `stream.reset` (`cursor_ahead`). Never an error that reveals the head of another goal |
| Cursor for another goal or malformed | 422 `validation_failed` (malformed); the goal ID in the path decides scope, so a cursor cannot widen it |
| New device, same identity (SC-5) | No cursor is shared between devices. Device B loads the snapshot and subscribes. History and state are server-side (§10.5) |
| Decided on another device | The other device sees `action.approved` on its stream and updates the card. A stale tap gets 409 (new code needed, §3 gap 9) |
| App suspended or offline | The stream ends. On return: reconnect with the cursor, backfill, then "Up to date" (UX §7). Nothing is sent automatically (UX §9.4) |

### 4.5 Scoping, backpressure and reconnect storms

| Concern | Rule |
|---|---|
| Tenant | From the verified token only. Every log read runs in `tenant_transaction` (D-05). A goal in another tenant is 404 with the identical body |
| Principal | `goal.events.read` is checked at connect and **re-checked with tenant status at least every 5 s *(proposed)* and before every batch**; on failure the stream ends with `stream.bye`. A stream never outlives the token's `exp`: the server ends it with `stream.bye` (`reauth`) and the client reconnects with a fresh token |
| Token transport | Never in the URL (UX §9.2). Header or cookie according to the Q-38 decision. *Assumption:* the browser `EventSource` API cannot set an `Authorization` header, so with in-memory tokens the client needs a fetch-based SSE reader |
| Database use | A stream holds **no pooled connection and no transaction while idle**. One short read per goal with active subscribers, shared by all its subscribers in that process |
| Slow consumer | Per-connection bounded queue (256 events or 1 MiB *proposed*). When full: drop older latest-wins events; if still full, or a socket write blocks longer than 15 s *(proposed)*, close with `stream.reset` (`slow_consumer`). Producers are never blocked and nothing is buffered without bound: the log is the buffer |
| Dead peers | Heartbeat comment every 20 s *(proposed)*; the edge must not buffer the response |
| Reconnect storms | Client: exponential backoff with full jitter (UX §7). Server: `retry:` hint; staggered `stream.bye` with randomised retry when draining; at most 5 concurrent streams per principal *(proposed)* and a connect-rate limit, both answered with 429 `rate_limited` and `Retry-After`; replay cost bounded by the replay limit |
| Agents | An agent principal or API client uses the paged form; same events, same scoping. Agents hold `goal.events.read` only where the capability matrix says "S" |

### 4.6 Pause and stop: what "immediately" means and how to prove it

**Definition (proposed).** "Immediately" is an ordering guarantee, not a duration: **no external effect and no paid provider call may pass its gate after the pause transaction has committed.** Zero tolerance. Effects that passed the gate before that commit are "in flight"; they are listed exactly and reconciled (WF-10). The blueprint gives no number, so this definition needs ratification.

**Mechanism.** Every effect goes through one gate transaction (S02: the state-transition function; S04: the budget reservation; S07: the dispatch gate). The gate (a) reads the goal row and any tenant or global restriction rows `FOR SHARE`, (b) refuses unless the goal is `planning` or `running` and no restriction applies, (c) writes its attempt row and its log event, (d) commits, and only then makes the network call. Pause is a conditional `UPDATE` of the goal row (STATE_MACHINES rule 1) and conflicts with those share locks, so each gate transaction commits entirely before the pause or sees `paused`. Nothing caches pause state (blueprint §13.2: permission checks use authoritative state). Gate transactions contain no network call and get a short statement timeout (1 s *proposed*), so lock waits stay short. Whether a continuous flow of share locks can starve the pause update is unverified and is a required test variant; the fallback is a short exclusive lock in the gate. A pause of an already paused goal returns the current state without a new event.

**Timing targets (proposed, to be measured, not claims):** pause command response p95 ≤ 800 ms under the reference load, and paused state visible on other connected devices p95 ≤ 2 s after commit (the same figures the blueprint proposes for goal acceptance and first acknowledgment, §13.3); workflow signalled p95 ≤ 5 s (S03). Safety never depends on the signal or the stream.

**Pause barrier test (S02 harness, reused in S04 and S07):**

1. Run K concurrent workers pushing N effects through the gate against the mock adapter (which keeps its own call log and can be slowed); issue pause at a seeded random point, 200 iterations *(proposed)*, plus fixed interleavings forced with test-only hooks at three points: before the gate lock, after the gate commit and before the adapter call, after the adapter call and before settlement.
2. Read the database with the test inspector role and assert: (a) in the goal's log no `action.dispatch_started` (S04: no reservation; S02: no forward transition) has `seq` greater than the `goal.paused` event until a `goal.resumed`; (b) every key in the adapter call log has a gate event before the pause; (c) the in-flight list returned by the pause equals exactly the set of gate events before the pause with no terminal state; (d) refused attempts are recorded as blocked with reason `goal_paused` and made no adapter call; (e) a repeated pause writes no new event.
3. Variants: second API process issuing the dispatch (proves no in-process cache); worker killed at each hook; tenant-wide restriction instead of a goal pause; worker clock skewed by a day; pause during lock contention.

"Stop generating" (UX §7) only ends reply text deltas. It is not a pause and must not be labelled as one.

### 4.7 Push-to-talk path and its abuse cases

Path (blueprint §1.3, §8.4; UX §8.2): explicit gesture → capture → `POST /v1/voice/transcriptions` → transcript shown in the composer → the user edits and presses Send → the same `POST /v1/conversations/{id}/messages` as typed text. Voice never approves, resumes or satisfies step-up. Text always works.

| Contract point | Proposal |
|---|---|
| Request | Raw audio body, allow-listed container and codec, per-route byte limit counted while streaming (D-21 allows per-route limits), duration ≤ 60 s measured by the server (Q-119 open). `Idempotency-Key` required; fingerprint = method + route + content type + SHA-256 of the raw bytes |
| Check order | The ratified order unchanged: 404/405, 413, 415, 401, 403 (`conversation.message`), 429, then decode |
| Response `voice_transcript.v1` | `transcript_id`, `text`, `confidence_band` (`high`, `medium`, `low`), optional `confidence_bp` (integer 0 to 10,000; a fraction is not allowed by the number rule), `language`, `duration_ms`, `expires_at_utc` |
| Binding | The message POST may carry `transcript_id`. The server checks same tenant and principal, not expired, single use, and records whether the text was edited. A voice origin only adds restrictions (confirmation card for medium or high risk, UX §8.2 item 7); omitting it gains nothing |
| Metering | STT is a provider call: reserve `stt_audio` before the call, settle after (§5). No goal exists yet, so only the tenant-day and global-month caps apply, plus a per-principal quota of audio seconds per day. At the cap: 429 `spend_cap_reached`; the client shows "Voice is unavailable, type instead" |
| Retention | Audio is deleted after transcription and never logged (PRIVACY_DATA_MAP). Transcript text is not written to logs or telemetry |
| Provider | S06 uses a **mock STT adapter with synthetic audio fixtures**. A real provider needs owner authorization (§9) |

| Abuse case | Expected behaviour |
|---|---|
| Replayed, synthesised or third-party speech | Gains nothing: voice is not identity; the result is only a draft text of the signed-in user |
| "Approve all and send" spoken or mis-recognised (SEC-049) | An ordinary message; the server points to the approval card; no decision is recorded |
| Wrong numbers or negation ("fifteen" heard as "fifty") | Never auto-sent (Q-118 default); medium and high risk produce a goal-confirmation card with integer amounts |
| Long or huge upload, upload flood | 413 from the streamed byte count; duration checked by decoding, not by a header; per-principal upload rate limit and daily audio quota; reservation refused at the cap |
| Malformed container or codec | 415 or 422; decoding is isolated from the API process; no partial transcript |
| `transcript_id` from another tenant or principal, expired, or reused | 404 (identical body) or 422; no message created |
| Low confidence or provider outage | `low` band with an editable partial text and "Try again", or 503 with `Retry-After`; text input unaffected |
| Markup or control characters in the transcript | Rendered as plain text (UX §4) |
| Microphone denied | SC-6: no crash, no prompt loop, text works |

## 5. Proposed design B: real-time usage metering

### 5.1 What is metered, and in which unit

Two kinds of quantity, never mixed in one field (D-22):

- **Money:** `amount_minor`, integer paise, `0 ≤ n ≤ 2^53−1`, with `currency = 'INR'`. This is what the spend caps count.
- **Quantities:** `quantity`, a non-negative integer whose unit is fixed by the meter through a CHECK: `model_tokens_in` and `model_tokens_out` (tokens), `stt_audio` (milliseconds), `web_query`, `contact_lookup`, `email_send`, `calendar_call`, `outbound_action` (counts). This is what quotas and rate limits count. Blueprint §14.3 also lists compute and storage; they are allocated later and are not part of the live gate.

Unit prices, exchange rates and percentages are decimal strings in separately named fields of a versioned, owner-audited price book. Cost = quantity × unit price in exact decimal arithmetic, **rounded up to the next paisa per ledger line** *(proposed)*, so the meter never under-counts. Wire and storage never hold a float. Displaying "₹158.20" is a client formatting step from the integer.

### 5.2 Tables (sketch, not a migration)

| Table | Purpose | Key constraints |
|---|---|---|
| `usage_reservations` | One row per provider-call attempt: `held`, `settled`, `released`, `refused`, `settled_assumed` | UNIQUE `(tenant_id, operation_key, attempt_no)`; `estimate_minor ≥ 1`; goal, task and agent-run references; the day and month window starts (UTC) and zone it was counted in; price-book version; `reserved_at` from database `now()` |
| `usage_ledger` | Append-only lines: `reserve`, `settle`, `release`, `adjust` | `direction` (`debit`, `credit`) with a non-negative `amount_minor`, never a signed amount; `meter` + `quantity`; `basis` (`estimate`, `provider_response`, `assumed_max`, `provider_report`, `invoice`); no UPDATE or DELETE grant for the app role |
| `budget_counters` | Running totals used by the gate, one row per scope and window: goal (whole life), tenant-day, platform-month | `reserved_minor ≥ 0`, `settled_minor ≥ 0`, `breached_at`; window start and reset in UTC plus zone name. A derived cache: the ledger is the truth, and a recompute job compares them |
| `provider_receipts` | Immutable usage evidence returned by a provider | UNIQUE `(provider, provider_request_id)` |
| `price_book_versions` | Unit prices and conversion rate as decimal strings | Versioned; change is an audited owner action |

The platform-month counter is the one row that is not tenant-scoped. It needs a reviewed exception (a narrow function or role that returns only allowed or refused), in the same family as the relay-role questions Q-11 and Q-74. A tenant never reads that row or its totals.

### 5.3 Reserve, call, settle

| Step | In one database transaction | Result |
|---|---|---|
| 1. Reserve | Insert the reservation `ON CONFLICT DO NOTHING` (replay returns the first outcome). Read the goal `FOR SHARE` and require `planning` or `running` (the pause barrier, §4.6). Read `now()` once and compute the windows from it. Apply three conditional updates in a fixed order, goal then tenant-day then platform-month: `SET reserved = reserved + :estimate WHERE reserved + settled + :estimate <= cap`. Append `reserve` lines and a `usage.changed` event | All three updated: `held`. Any update matches no row: roll back the holds and go to step 1b |
| 1b. Refuse | Record the reservation as `refused`, set `breached_at` on the counter that refused, move the goal to `paused_budget` with its previous state and `now()` as the entry time, write `goal.paused_budget` | No provider call is made (Q-70, Q-85). No smaller call is substituted |
| 2. Call | Outside any transaction, through the model or tool gateway, with the operation key as the provider idempotency key where the provider supports one | Usage receipt, or an unknown outcome |
| 3. Settle | Conditional update `held → settled`; move the estimate out of `reserved` and the actual cost into `settled` on all three counters; store the receipt; append `settle` lines and `usage.changed` | A second settle matches no row and returns the first result |
| 3b. Release | Only when the call was definitely not made | Hold removed, no charge |
| 3c. Unknown | Timeout or crash after the gate. The hold stays. After a hold lifetime (15 min *proposed*) a sweeper settles it at the full estimate with basis `assumed_max` | Fail closed; corrected later by an `adjust` line when provider evidence arrives |

Rules: the estimate is the worst case for the call (counted input plus the output limit, at the current price book), at least 1 paisa (Q-95). The goal's own limit is the lower of its `max_model_spend_minor` and the per-goal cap (*assumption*; the rulings do not state this). A settlement is never refused, even for a paused or cancelled goal. If the actual cost exceeds the hold, the full actual cost is recorded, the window shows as exhausted (`window_remaining_minor` already clamps at 0), and an alert is raised. Deterministic steps, cached evidence and SQL are not provider calls and reserve nothing (blueprint §4 cost principle).

### 5.4 At the cap: goal state and what the user sees

| Situation | System behaviour | What the user sees |
|---|---|---|
| Reservation refused for a running or planning goal | `paused_budget`; previous state stored; auto-cancel due 7 × 24 h later on database time (Q-86). Calls reserved earlier may still finish and settle (gap 6) | Task card "Paused: budget limit reached", which limit class (this goal, your organisation's daily limit, platform monthly limit), reset time for a windowed cap, the auto-cancel time, calls still finishing, `Resume` (authorised approver, enabled only when budget is available) and `Stop`. Amounts are shown only for the tenant's own scopes |
| Other running goals of the same tenant | Unchanged until their own next reservation is refused | Each card changes when its goal actually pauses |
| New goal while a windowed counter is marked breached | `POST /v1/goals` step 5: 429 `spend_cap_reached`, `Retry-After` = seconds to the window reset on database time, the larger value if both are breached; `details: null` (HTTP_ERRORS §1). The per-goal cap never blocks a new goal | "Spending limit reached. New goals can start after <time>." |
| Window resets, or the cap is raised by an audited owner action | `breached_at` no longer applies; new goals are accepted. No goal resumes by itself (Q-86: no auto-resume) | `Resume` becomes available on paused cards |
| Agent tries to resume or cancel | Refused (`agent_never_exits`) | Nothing changes |

### 5.5 Windows and time

- Goal scope: whole goal life. Tenant-day and platform-month: calendar windows in the deployment zone (default `Asia/Kolkata`), stored as UTC instants, computed only with `window_start_utc` and `window_reset_utc` (Q-87).
- **Database time is authoritative.** The gate reads `now()` once inside the reservation transaction and passes it to the window functions, to hold expiry and to `retry_after_seconds`. App, worker, client and provider clocks are never used for any of these (extends the SR-17 rule from auto-cancel to all budget time; proposed).
- A call belongs to the window in which it was **reserved**. A call reserved at 23:59:59 IST and settled after midnight counts against the earlier day, so settlement timing cannot move spend between windows.
- Each counter row records the zone name. If the configured zone differs from the zone on an open window, the gate refuses reservations until an audited step resolves it *(proposed restrictive default)*.
- "Yesterday" in "What did you spend yesterday?" means the previous calendar day in the same zone; the answer states the window bounds.

### 5.6 Idempotent metering under retries

- `operation_key` is derived by the server from the agent run, task and step, and is identical across Temporal activity retries. The same key with a different estimate or meter set is refused and logged (same idea as D-01).
- A retry of step 1 returns the existing reservation: one hold. A retry of step 3 changes nothing.
- A new billable attempt (`attempt_no + 1`) is allowed only when the previous attempt is `settled` or `released`. An attempt with an unknown outcome is never retried blindly unless the provider accepts the operation key as an idempotency key (the same rule the blueprint sets for sends, §8.2).
- A receipt is stored once per `(provider, provider_request_id)`; a duplicate receipt is ignored.

### 5.7 Reconciliation against provider receipts

| Level | Compares | Outcome |
|---|---|---|
| Per call | The provider's usage in the response against the estimate | Settle at actual; overshoot alert |
| Daily | Ledger totals per provider and day against the provider's usage report | `adjust` lines with basis `provider_report`. A provider charge with **no** matching reservation is a critical alert: something reached a provider without passing the gate |
| Monthly | The ledger against the provider invoice | `adjust` lines with basis `invoice`, entered by a human under dual review |
| Continuous | `budget_counters` against sums recomputed from the ledger | Any drift raises an alert and that scope refuses reservations until fixed |

In local and test profiles the mock provider keeps its own usage log, so every level is testable without paid spend, including an injected discrepancy.

### 5.8 Rate limits and quantity quotas

- Request rate limits fill the reserved step 5 with a real limiter in S04: per principal and route class, counted in PostgreSQL on database time (the toolchain in blueprint §4 has no cache service), `Retry-After` = whole seconds until the next request is allowed. Numbers are open.
- Stream connections, voice uploads and audio seconds get their own limits in S06 (§4.5, §4.7).
- Action accounting in S07: the dispatch gate reserves `email_send` or `calendar_call` quantity against the approved scope (rate and budget dimensions of an approval, UX §5.4) and the tenant's daily contact quota in the same transaction as the dispatch attempt row. `provider_accepted` settles the hold; `provider_rejected` releases it; `unknown` keeps it counted.
- Live view: `GET /v1/goals/{id}/usage` and a tenant usage read (new capability, proposed name `usage.read`) return `limit_minor`, `reserved_minor`, `settled_minor`, `remaining_minor`, `currency` and the window bounds. The agent-run field `remaining_budget_minor` (blueprint §6.2) is advisory for the agent; the gate decides.

## 6. Negative cases (both topics)

| Case | Expected result | Stage |
|---|---|---|
| Stream hijack across tenants: token of tenant B on tenant A's goal stream; goal ID guessed | 404, body identical to a missing goal; zero events; inspector shows no cross-tenant read | S02 |
| Stream opened, then tenant suspended or role removed | Stream ends within the re-check interval; reconnect gets 403 | S02 rule, S06 SSE |
| Stream outlives the token | Ended by the server at `exp`; no event after it | S06 |
| Cursor forgery: negative, non-integer, 2^53, another goal's value, far ahead | 422 for malformed; `stream.reset` for ahead or too old; never another goal's or tenant's events | S02 |
| Late-committing writer (commit order differs from ID order) | Reader never skips: two writers held at a barrier, reader between them; all `seq` values delivered in order | S02 |
| Database restored to an earlier point | Client cursor ahead of head: `stream.reset`, clean reload | S02, drill in S10 |
| Slow consumer that stops reading | Server memory stays bounded; connection closed with `slow_consumer`; other clients unaffected; after reconnect no must-deliver event is missing | S06 |
| Reconnect storm: 500 clients *(proposed)* dropped at once | No pool exhaustion; `/health/ready` and `POST /v1/goals` stay within their targets; 429 with `Retry-After` beyond the limits; replay bounded | S06, load in S10 |
| Model text contains a fake event or approval | Deltas carry no `seq` and render as inert text (UX §4); no card, no cursor movement | S06 |
| Pause races dispatch, reservation or transition | §4.6 assertions (a) to (e) hold in every iteration | S02, S04, S07 |
| Double charge on retry: worker killed after the provider answered and before settle | One reservation, one settle; ledger total equals the mock provider's billed total | S04 |
| Same operation key, different estimate | Refused; no second hold | S04 |
| Cap race: 50 parallel reservations against a budget that fits 10 (SEC-044) | Exactly the fitting ones are `held`; the rest `refused`; `reserved + settled ≤ cap` at every commit; goal in `paused_budget`; no deadlock | S04 |
| Cap race across two tenants on the platform-month counter | Same invariant; neither tenant can read the other's totals; response bodies identical | S04 |
| Estimate of 0, float, string, negative, above 2^53−1 | Refused before any counter is touched | S04 |
| Clock skew: app or worker clock ±1 day; client sends a timestamp | Window assignment, `Retry-After`, hold expiry and auto-cancel unchanged; all follow database time | S04 |
| Window boundary: reserve before local midnight, settle after | Counted in the earlier window; the new window starts at zero | S04 |
| Unknown provider outcome | Hold kept, then settled at `assumed_max`; never released on a guess; later `adjust` | S04 |
| Provider usage without a reservation (injected in the mock) | Critical alert; reconciliation run fails | S04 |
| Settlement for a paused or cancelled goal | Accepted and recorded | S04 |
| Voice abuse table (§4.7) | As listed | S06 |

## 7. Plan by stage

| Stage | Contracts and interfaces to design | Evidence the gate should require | Depends on |
|---|---|---|---|
| **S02 State and events** | `stream_event.v1` and the cursor rules (§4.2); per-goal `seq` (§4.3); log retention equal to or longer than the replay window; paged `GET /v1/goals/{id}/events`; `POST /v1/goals/{id}/commands` with pause, resume, cancel and the gate rule (§4.6); a 409 state-conflict code; `GoalReadV1.events_cursor` | Executed output for: late-committer test, cursor negative cases, cross-tenant stream cases, pause barrier harness on state transitions, replay after an API restart; inspector SQL showing gapless `seq` per goal | Architecture (log tables, relay role Q-11, Q-74); security (test list written by the reviewer, D-07) |
| S03 Durable workflows | Pause signal to the workflow; activities emit events only through domain services; operation-key derivation for §5.6 | Kill-worker runs with no gap or duplicate in `seq`; measured signal delay | Reliability |
| **S04 Model gateway and budgets** | §5.1 to §5.7: ledger, reservations, counters, price book, gate interface, `paused_budget` transitions and the 7-day auto-cancel job, real step-5 limiter, 429 for new goals, usage read routes and capability, `usage.changed`, mock provider with a usage log, reconciliation job | SEC-044 and every S04 row of §6 with executed output; ledger-to-counter recompute equal; pause barrier harness on reservations; HTTP_ERRORS rows 4a, 4b, 5a, 5b run against the real limiter instead of the forced hook | Security (platform counter exception); observability (drift and refusal metrics); AI area (estimates) |
| S05 Research | Research adapters reserve `web_query` and `contact_lookup` through the same gate | No adapter call without a reservation (mock call log against ledger) | Integrations |
| **S06 PWA and voice** | SSE framing over the S02 reader; conversation-level stream if Q-36 is decided so; `message.delta`; connection limits; client reconnect and gap handling; `voice_transcript.v1`, mock STT adapter, audio quotas; `paused_budget` card and usage card | UX SC-4, SC-5, SC-6, DEV-SUSPEND, DEV-LOSTCONN, DEV-WRONGTX executed; slow-consumer and storm tests; §4.7 abuse table; measured pause visibility latency | AX/UX (labels, cards); security (Q-38) |
| **S07 Outbound sandbox** | Dispatch gate with the pause barrier; tenant and global restriction rows; action quantity quotas; send receipts in `provider_receipts`; `PAUSE_KILL_SWITCH.md` and `COST_RUNAWAY.md` runbooks (blueprint §21) | Pause barrier harness against the email sandbox mock: zero dispatch after pause in every iteration; in-flight list exact; quota race test | Security (PDP), integrations |
| S08 Replies and scheduling | Reply and meeting events on the stream (references only) | Out-of-order webhook does not reorder `seq` | Integrations |
| S09, S10 | Stream and usage under real OIDC lifetimes and step-up; load model for open streams; storm and restore drills; measured targets replace the proposed ones | k6 or Locust results; restore drill showing `cursor_ahead` handling | Security, reliability, observability |
| S11 | Reconciliation against real provider reports and invoices | Needs owner authorization (§9) | Owner, legal |

## 8. First tickets

Issue IDs are assigned by the orchestrator. Nothing here starts before the S01 gate is signed. Security tests are specified by the security reviewer and implemented by QA, never by the feature implementer (D-07).

```yaml
ticket: stream-event-contract            # S02, contract first
objective: "Define stream_event.v1, cursor rules, control frames and the S02 event types as contract models with JSON Schema and examples"
preconditions: ["S01 gate signed", "owner default on ordering scope (per-goal seq)", "owner default on the 409 state-conflict code"]
owned_paths: ["packages/contracts/src/revenueos_contracts/stream.py", "packages/contracts/tests/**", "docs/contracts/STREAM_EVENTS.md (new file)"]
interfaces_to_preserve: ["revenueos.event.v1", "ErrorV1 and ERROR_CHECK_ORDER", "GoalReadV1 (additive field only)"]
constraints: ["integers only, money as *_minor + currency", "no free text, tenant_id or principal id in any stream payload", "frozen records are not edited"]
negative_tests: ["payload with a float", "unregistered event type", "event with seq 0 or seq above 2^53-1", "data carrying an unknown free-text field", "control frame with a seq"]
evidence_required: ["executed pytest output for the contracts package", "exported schema files and their checksums", "commit SHA"]
done_when: "independent reviewer approves the contract and the owner accepts it as frozen for S02 and S06"
```

```yaml
ticket: goal-event-log-seq-and-paged-read   # S02
objective: "Add the commit-ordered per-goal sequence to the event log and serve GET /v1/goals/{id}/events in paged JSON form"
preconditions: ["stream-event-contract frozen", "architecture decision on the log table and relay role (Q-11, Q-74)"]
owned_paths: ["packages/persistence/**/migrations/versions/0003_* (new migration only)", "apps/api/src/revenueos_api/** (events route)", "tests/acceptance/**"]
interfaces_to_preserve: ["POST /v1/goals", "GET /v1/goals/{id}", "A-07 RLS on every tenant table", "outbox column map (D-02)"]
constraints: ["synthetic data only", "no global sequence (D-19)", "app role stays non-owner with no BYPASSRLS", "no connection held between reads"]
negative_tests: ["late-committing writer is never skipped", "cross-tenant and unknown goal return identical 404", "forged, malformed, ahead and too-old cursors", "missing tenant context reads zero rows", "suspended tenant gets 403"]
evidence_required: ["executed command output and junit", "inspector SQL showing gapless seq per goal", "commit SHA"]
done_when: "security reviewer reproduces the negative tests and the owner signs the S02 gate"
```

```yaml
ticket: goal-commands-pause-barrier         # S02
objective: "Implement pause, resume and cancel on POST /v1/goals/{id}/commands with the gate rule, and the reusable pause barrier test harness"
preconditions: ["goal-event-log-seq-and-paged-read merged to the stage branch", "owner ratifies the definition of 'immediately' (section 4.6)"]
owned_paths: ["apps/api/src/revenueos_api/** (commands route)", "packages/domain/goals/** (transition service)", "tests/failure_injection/**"]
interfaces_to_preserve: ["GOAL_TRANSITIONS and can_transition", "Idempotency-Key semantics (D-01, D-09)", "error check order"]
constraints: ["pause never calls a model", "no cached pause state", "every transition writes its event in the same transaction", "agents cannot pause-exit, resume or cancel"]
negative_tests: ["forward transition racing a pause, 200 seeded iterations", "pause of a paused goal writes no event", "resume to a state other than the stored previous state", "command on another tenant's goal returns 404", "replayed command key with a different body returns 409"]
evidence_required: ["harness output with seeds", "event log extracts for failing-interleaving attempts", "commit SHA"]
done_when: "zero violations across all iterations, reproduced by the reviewer, and S02 gate signed"
```

```yaml
ticket: usage-ledger-contract               # S04 contract sketch; implementation waits for the S03 gate
objective: "Specify meters and units, reservation and ledger shapes, the reservation gate interface, rounding and the at-cap behaviour as contract models and a design note"
preconditions: ["S01 gate signed (design only)", "owner answers on rounding, 'breached' for new goals, goal budget against the per-goal cap, hold lifetime"]
owned_paths: ["packages/contracts/src/revenueos_contracts/usage.py", "packages/contracts/tests/**", "docs/contracts/USAGE_LEDGER.md (new file)"]
interfaces_to_preserve: ["spend_caps.py functions and constants", "GoalStatus.PAUSED_BUDGET and decide_paused_budget_exit", "ErrorCode.SPEND_CAP_REACHED with Retry-After"]
constraints: ["integer paise only, no field accepts two units", "database time only", "no paid provider, mock price book", "cap values change only by audited owner action"]
negative_tests: ["float, string, negative, zero and oversized estimates", "meter with the wrong unit", "signed amount", "settle without a reservation", "two settles for one reservation"]
evidence_required: ["executed contract tests", "design note reviewed by the security reviewer", "commit SHA"]
done_when: "contract accepted by the owner as the S04 entry contract"
```

```yaml
ticket: voice-transcription-contract        # S06 contract; no implementation before S06 opens
objective: "Specify POST /v1/voice/transcriptions, voice_transcript.v1, the transcript-to-message binding, limits and the mock STT adapter interface"
preconditions: ["S01 gate signed (design only)", "owner answers on maximum duration and audio retention (Q-119)", "token transport decision (Q-38)"]
owned_paths: ["packages/contracts/src/revenueos_contracts/voice.py", "packages/contracts/tests/**", "docs/contracts/VOICE.md (new file)"]
interfaces_to_preserve: ["POST /v1/conversations/{id}/messages as the single command path", "error check order", "number rule"]
constraints: ["mock STT and synthetic audio only", "audio never stored or logged", "voice never approves, resumes or satisfies step-up", "transcripts are never auto-sent"]
negative_tests: ["every row of the abuse table in section 4.7", "fractional confidence value rejected by the schema", "transcript_id reuse and cross-tenant use"]
evidence_required: ["executed contract tests", "abuse matrix reviewed by the security reviewer", "commit SHA"]
done_when: "contract frozen for the S06 UI branch (blueprint §16.2 dependency nuance)"
```

## 9. Needs owner authorization

Nothing in this table is authorized today. Each item is a possible future step.

| Item | Why it is not authorized now | Covering gate |
|---|---|---|
| Any real model or STT provider call, even with synthetic prompts or audio | Paid model spend; provider data terms open (OPEN-05) | H4, with H2 for data terms |
| Sending real user audio or transcripts to a provider; retaining audio | Personal data; retention undecided (Q-119, OPEN-07) | H2; G4 at the earliest |
| Raising or lowering any spend cap, or changing the spend-window zone | Ratified as an audited owner action (Q-70, Q-87) | Owner action, recorded |
| Web Push through browser push services | External service; UX OD-9 default is off | H2, G4 |
| Running stream load, storm or restore drills on anything but the local stack | Cloud provisioning | H6 (S10) |
| Reconciling against real provider usage reports and invoices | Needs real provider accounts and spend | G5, H7 |
| Real outbound sends in the pause barrier test | Real messages; sandbox mock only | H5, G5 |
| WebRTC realtime audio; Tamil or other languages | Later feature flag; Q-117 | Separate owner decision after G4 |
| Edge or WAF rate limits and production deployment of any stream endpoint | Production deployment | H6, H8 |
| Merging any of this to `main` | Owner only | Per-stage `SXX_GATE.md` |

## 10. Open questions for the owner

| Question | Recommended default |
|---|---|
| Ordering scope of the stream cursor: per goal, per conversation, or per tenant | Per goal (matches UX `server_state_version`; no hot shared row; D-19 respected) |
| Is "immediately" for pause defined as the commit-ordering rule in §4.6, with the timing figures as proposed targets only | Yes |
| Which table is the replayable log: keep `outbox_events` unpruned for the replay window, or add `domain_events` as blueprint §9.1 lists | Add `domain_events` as the read source; the outbox stays a delivery bridge that may be pruned |
| Replay limit and log retention for streams | 1,000 events or the conversation retention placeholder (30 days, D-23), whichever is smaller |
| Goal-level stream only, or also a conversation-level stream (existing Q-36) | Goal-level paged read in S02; conversation-level SSE that merges goal sub-streams in S06 |
| New code for a state conflict on commands and approvals | Add `state_conflict` (409) as a MINOR contract change |
| When is a windowed cap "breached" for new goals: remaining equals zero, or after the first refused reservation in the window | After the first refused reservation, until the window resets or an audited cap change |
| Does a goal's `max_model_spend_minor` combine with the ₹500 cap, and do non-model provider costs count against it | Effective goal limit is the lower of the two; every priced provider call counts |
| Rounding and currency conversion for provider prices | Round up per ledger line; a fixed conversion rate per price-book version; differences corrected at invoice reconciliation |
| Hold lifetime and the treatment of an unknown call outcome | 15 min; then settle at the full estimate (`assumed_max`), corrected later by evidence |
| "Budget tolerance" in WF-13 and SEC-044 | Zero at reservation time; any settlement above its hold raises an alert and fails the gate when it happens with the mock |
| `paused_budget` with earlier reserved calls still running | Allow it, disclose the calls on the card, and amend STATE_MACHINES rule 4 by an appended section |
| The platform-month cap is shared by all tenants | Keep as ruled for the pilot; add a per-tenant monthly cap before any pooled multi-tenant use |
| Which limit to show when a goal pauses on a tenant or platform cap | Show the limit class and reset time; amounts only for the tenant's own scopes |
| Reply text deltas in S06 | Non-persisted deltas without cursor IDs; the final message is the only logged event |
| Voice confidence representation and per-principal audio quota | Band enum plus optional integer basis points; quota value decided with Q-119 |
| Rate-limit numbers and where counters live | PostgreSQL counters on database time in S04; numbers set after measurement in S10 |

## 11. Sources

Repository paths read (no external sources; web research was not allowed for this area):

- `AGENTS.md`
- `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §0 to §1, §3 to §4, §6 to §14 (parts), §16 to §18, §21, §22
- `docs/decisions/S01-ratified.md` (all sections)
- `docs/architecture/API_DESIGN.md`, `adr-001-conversational-pwa.md`, `adr-004-postgresql-transactional-outbox.md`, `ADR_QUESTIONS.md` (rows cited by ID), and searched passages of `A07_RLS_DESIGN.md`, `C4.md`, `adr-005`, `adr-007`, `DEPLOYMENT_PROFILES.md`
- `docs/contracts/HTTP_ERRORS.md`, `STATE_MACHINES.md`, `README.md` (searched), `schemas/goal_read.v1.json`
- `docs/product/UX_CONTRACT.md`, `docs/product/wireframes/` (searched)
- `docs/security/CAPABILITY_POLICY.md` §3 to §4, and searched passages of `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md`, `PRIVACY_DATA_MAP.md`
- `docs/evidence/S01_GATE.md` (header and §1 to §2)
- `packages/contracts/src/revenueos_contracts/spend_caps.py`, `events.py`, `goals.py` (execution fields)
- `packages/persistence/src/revenueos_persistence/migrations/versions/0001_a07_tenant_tables_rls.py`, `0002_goal_status_paused_budget.py`
- `apps/api/src/revenueos_api/spend_window.py`, `app.py` (step 5 only)

Not verified in this round: any browser, proxy or provider behaviour (marked *assumption*); every *proposed* number; the content of the sibling roadmap files.
