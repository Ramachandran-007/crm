# Revenue OS — UX Contract: Single Conversation Workspace

> **Document:** `docs/product/UX_CONTRACT.md`
> **Stage:** S00 (product and security contracts) — **SPECIFICATION ONLY**
> **Status:** **DRAFT FOR REVIEW / NOT IMPLEMENTED / NOT TESTED / NOT ACCEPTED**
> **Owner (author):** Frontend Agent (worktree `worktrees/frontend`)
> **Required reviewers:** Architecture, Security/Privacy, QA, Accessibility reviewer, Human owner (S00 gate)
> **Source of truth:** `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (blueprint) §0.2, §1, §7 (WF-01, WF-06, WF-10), §8.4, §9.4–9.5, §10, §11.2–11.4, §16 (S06), §17.2–17.3, §22 (OPEN-06, OPEN-07, OPEN-08); `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`; `AGENTS.md`.
> **Companion wireframes:** `docs/product/wireframes/` (text/ASCII, mobile 360px and Windows desktop 1366px).

Nothing in this document exists as code. No UI, service worker, voice capture, notification or API client has been built or run. Every "MUST" is a requirement on a future implementation (S06), to be proven by the tests in §13 and signed at the human gate. Where the blueprint is silent or ambiguous, the **most restrictive** option is chosen and listed in §15.

Keywords **MUST / MUST NOT / SHOULD / MAY** are used as in RFC 2119.

---

## 1. Purpose and scope

### 1.1 What this contract defines

The one and only ordinary human workspace (blueprint §1.2): a conversation in which an authenticated **Business Owner / Operator** or **Enterprise Supervisor** states goals, inspects progress and evidence, approves or rejects specific bounded actions, and pauses or stops work — on a phone or a Windows desktop, from the same responsive Vue 3 + TypeScript PWA (blueprint §1.3, ADR-007).

### 1.2 Who uses it

| Role (blueprint §1.1) | Uses this workspace? | Notes |
|---|---|---|
| Business Owner / Operator | **Yes** — primary user | Submit, inspect, approve within their authority, pause/stop. |
| Enterprise Supervisor | **Yes** | Same UI; server grants additional decisions (R3 step-up approvals, audit export requests). |
| Security / Compliance Officer | No (separate restricted console/API) | May be named as "Needs approval from" on cards; never acts through model text. |
| Platform SRE / Admin | No (isolated admin control plane) | Out of scope. |
| External Customer | No | Never assumed to use our application. |
| Agent Principal | No (service identity) | Agent output appears only as server-authored messages/cards attributed to the agent, never as the human. |

### 1.3 Stage boundary

- **S00 (now):** this contract and the wireframes. No code, **no realtime audio** (blueprint §19.2 item 5).
- **S06:** text-first conversational PWA, streaming, authenticated approval cards, accessibility; push-to-talk **behind a feature flag** once STT contract exists (blueprint §16.2 S06).
- **Later (feature flag, separate gate):** WebRTC bidirectional realtime audio, TTS by default, on-device speech recognition, Tamil and other languages.

---

## 2. Platform decision and constraints (decided upstream — not re-litigated here)

| Item | Decision | Source |
|---|---|---|
| App type | Responsive **Vue 3 + TypeScript + Vite PWA**, accessible component library, served over HTTPS only | §1.3, §4, ADR-007 |
| Install | Installable via Chrome/Edge on Windows and supported Android browsers; ordinary browser tab is a full-function fallback; iOS Safari "where supported" | §1.3 |
| Native app | Deferred unless a device/MDM need is proven | §1.3 |
| Streaming | SSE for goal/status; WebSocket/WebRTC only where needed | §4 |
| Authority | Server state authoritative; reconnect resumes; UI renders **server-authored** cards only | §1.3, §10.4, §10.5 |
| Exact browser/OS versions | **OWNER DECISION REQUIRED** (see §15, OPEN-06) | §22 |

The workspace MUST work fully **without installation** (design goal §1.4) and MUST be usable one-handed on a phone for submit / inspect / stop / approve.

---

## 3. Screen regions

One screen. No navigation to record editors, pipelines, boards or dashboards. Overlays (sheets/dialogs) are transient and always return to the conversation.

| ID | Region | Contents | Always visible? |
|---|---|---|---|
| **R1** | Header bar | Product name; tenant name (server-provided display name); signed-in identity menu (sign out, language, accessibility prefs); **connection indicator** (Live / Reconnecting / Offline); notifications inbox button with count. | Yes |
| **R2** | Safety bar | **`Pause`** and **`Stop`** controls with current scope label ("This goal" / "All my active work" — see §6), plus authoritative work status chip (e.g. `Running`, `Paused — 1 action still in flight`). | **Yes, always**, on every breakpoint, in every non-signed-out state, including offline (rendered disabled with explanation) |
| **R3** | Conversation timeline | Chronological server-authored messages and cards (§5). Newest at bottom. Infinite back-scroll via cursor backfill. | Yes |
| **R4** | Composer | Multi-line text input, **Send**, push-to-talk mic button (hidden when feature flag off or unsupported), transcript-confirmation strip (voice only), draft status. | Yes (collapses to a single-line bar while a sheet is open) |
| **R5** | Active work strip | Compact horizontally scrollable chips (mobile) / side panel list (desktop ≥1024px) of active goals with server status; tapping scrolls timeline to that goal's latest card. **Read-only summary, not a dashboard**: no sorting, columns, metrics, drag/drop, or editing. | Mobile: collapsible under R2. Desktop: right panel. |
| **R6** | Evidence / detail sheet | Bottom sheet (mobile) or right-panel detail view (desktop) showing redacted evidence (`GET /v1/evidence/{id}`), action receipts (`GET /v1/actions/{id}`), full approval scope. Read-only. | On demand |
| **R7** | Dialog layer | Confirmation dialogs (Stop, Approve within scope, Resume), step-up re-authentication hand-off, mic permission explanation. Modal, focus-trapped. | On demand |
| **R8** | Inbox | In-app notification list (fallback for push). Items are generic signals; opening one scrolls to the relevant card after an authenticated fetch. | On demand |

### 3.1 Breakpoints (CSS px)

| Range | Layout |
|---|---|
| **320–599** | Single column: R1 / R2 (sticky top) → R5 chips (collapsible) → R3 → R4 (sticky bottom). Sheets are bottom sheets, max 90% height. |
| 600–1023 | Single column, wider max line length (≤ 72ch for text), R6 as bottom sheet or side sheet depending on orientation. |
| **≥1024** (reference 1366×768) | Two columns: R3 + R4 centred (max ~760px) and R5/R6 right panel (~360px). R1 and R2 span full width. |

- Minimum supported width: **320 CSS px** with no horizontal scrolling of the page (WCAG 1.4.10 Reflow); individual code/ID strings wrap or truncate with full value available on focus/expand.
- Safe-area insets respected (`env(safe-area-inset-*)`) for notched phones; on-screen keyboard MUST NOT cover R4 or the focused element; R2 remains reachable (on mobile it may collapse into a compact sticky row but the `Pause` button stays visible).

---

## 4. Rendering trust model (applies to everything in §5)

1. **Two kinds of content.** (a) *Structured server objects* (cards, statuses, receipts, approvals) rendered from typed fields of the chat response envelope (§10.4) and referenced resources; (b) *model-generated prose* (`human_summary` / reply text) which is **explanatory only**.
2. **Model prose can never create controls.** Buttons, approval controls, success badges, receipt badges, "verified" marks, risk tiers and costs are rendered **only** from structured server fields (`kind`, `action_card_ids`, approval objects). Prose that contains text such as "Click Approve", "[Approve]", "✅ Sent" is rendered as inert text.
3. **No raw HTML.** Model and external text (emails, web snippets, transcripts) render as plain text plus a minimal allow-listed markdown subset (paragraphs, bold/italic, lists, inline code). No HTML, no images from remote URLs, no iframes, no auto-linking of arbitrary URLs. Links are allowed only to: internal evidence IDs, and external URLs present in a server evidence object; external links show the full destination domain and open with `rel="noopener noreferrer"` after an interstitial ("You are leaving Revenue OS for example.com").
4. **Untrusted external content** (quoted customer email, web page excerpt, transcript) is visually framed as a quotation with its source label ("Quoted from inbound email — untrusted content") so instructions inside it never look like system or agent instructions.
5. **Ordering and freshness.** Each envelope carries `server_state_version`; the client MUST ignore events older than the version it already rendered for that goal and MUST backfill if it detects a gap. Optimistic UI is allowed **only** for the user's own outgoing message (§10.5).
6. **Status words come from the server state machines** (blueprint §9.4 action lifecycle, §9.5 goal lifecycle). The UI MUST NOT relabel `provider_accepted` as "Delivered", `downstream_unknown` as "Sent successfully", or a model statement as `completed`. Exact display labels are in §5.9.

---

## 5. Message and card catalogue

Every item below is a timeline entry in R3. Each has: an accessible name, a timestamp (absolute on focus/hover, relative in view), an author label (`You`, `Revenue OS agent`, `System`), and a stable DOM id derived from `message_id` for focus restoration.

### 5.1 User message

| Aspect | Contract |
|---|---|
| Source | Created locally on Send, then confirmed by `POST /v1/conversations/{id}/messages` response. |
| States | `Sending…` (optimistic, greyed) → `Sent` (server `message_id` received) → or `Not sent` (error/offline, with **Retry** and **Edit**). Duplicate-safe: the same client-generated `Idempotency-Key` is reused on retry of the *same* text; editing generates a new key. |
| Voice origin | Shows a "From voice — you confirmed this text" label (§8). |
| Never | Auto-resend after reconnect without the user pressing **Retry** (prevents stale intent from executing later — §9). |

### 5.2 Agent reply

| Aspect | Contract |
|---|---|
| Source | Envelope `kind` = reply-type (exact enum owned by Domain agent), `human_summary`, `evidence_ids`. |
| Content | Plain text per §4. Citations rendered as numbered chips `[1] [2]` that open R6 evidence. A reply with factual business claims and **zero** `evidence_ids` shows "No source attached" in muted text (never hidden). |
| Streaming | Text may stream (§7 *streaming*); controls inside the reply (citations) become active only when the message is final. |
| Confidence | Shows `confidence_display` label verbatim from server (e.g. "Based on verified source counts"); never a client-computed percentage. |

### 5.3 Task card (goal / plan / task summary)

| Aspect | Contract |
|---|---|
| Purpose | Compact representation of a goal or plan step the agents are working on. |
| Fields | Goal title (server), goal status (§9.5), `next` text, counts from server (e.g. "12 of 30 accounts researched; 4 need review"), deadline, budget used / limit (from server ledger), `outbound_enabled` flag shown as **"Outbound contact: OFF"** or **"ON (within approved scope)"**. |
| Actions | `Show evidence` (R6), `What changed?` (sends a conversational question), `Pause this goal` (deterministic command, §6). No edit fields, no drag, no status dropdown. |
| Goal confirmation variant | When the server proposes an interpreted goal (WF-01 "display confirmation of ambiguous/risky transcription"), the card shows the interpreted intent, target, success criteria, limits and `outbound_enabled`, with `Confirm goal` / `Change request` (returns focus to composer with text prefilled) / `Cancel`. The card's values are **not editable form fields**; corrections are made conversationally. |

### 5.4 Approval card (blueprint §1.2, §1.4, §10.3, §11.3)

The approval card MUST answer, in this order and with these visible headings (headings are also the screen-reader structure):

| # | Heading | Source / rule |
|---|---|---|
| 1 | **What** | Exact action summary (e.g. "Send these 3 drafted emails"), `approval_kind`, and `approval_text` verbatim. |
| 2 | **Why** | Server-provided reason linked to the goal. |
| 3 | **Evidence** | Citation chips to evidence objects; at least one required for R2+ — if missing, the card shows "Evidence missing — approving is not recommended" (server should not send such cards; this is a defensive display). |
| 4 | **Impact** | Risk tier shown as text + icon (e.g. "R2 — external, bounded"); never colour-only. Reversibility statement from server (e.g. "Emails cannot be recalled once accepted by the provider"). |
| 5 | **Recipients / channel** | Count + list of recipients (expandable), channel (e.g. Email, sandbox). Exact content previews (each draft) are expandable; content hash short form shown for audit (e.g. `sha256:4f1c…`). |
| 6 | **Cost** | Expected cost and currency from server; budget remaining after this action. |
| 7 | **Scope and expiry** | Exactly what is authorized; `expires_at` in user's local time **and** a countdown; `requested_policy_version`. |
| 8 | **How to stop** | Fixed text + link: "You can Pause or Stop at any time from the bar at the top. Pausing blocks new sends; it cannot undo messages already accepted by the provider." |
| 9 | **Decision** | Buttons, in this order: **`Approve once`**, **`Approve within scope`** (only if offered — see below), **`Reject`**. |

**Decision rules**

- `Approve once` → authorizes exactly this action's `scope` (recipient_ids, channel, message_hashes) one time.
- `Approve within scope` → shown **only** if the server object explicitly offers a scope-level variant (field name owned by Domain agent; see §15 gap Q-37 (G-5)). Tapping it opens an R7 confirmation dialog listing every scope dimension the server returns (audience, purpose, geography, channel, schedule, rate, budget, expiry). Must be confirmed with a second explicit action. **Never offered for R3**; R3 shows only `Approve once` + `Reject` and always requires step-up. R4 never produces an approval card (it produces a policy-blocked card, §5.8).
- `Reject` → optional free-text reason (not required); one tap + confirm in-place ("Reject this request? Nothing will be sent.").
- `requires_step_up: true` (and always for R3) → the decision is **not** posted until fresh authentication completes (§9.6). The card shows "Re-authentication required" before the buttons.
- Double-submit prevention: buttons disable on first press; the decision POST carries a client-generated `Idempotency-Key` bound to `(approval_id, decision)`.
- After posting, the card shows the **server-confirmed** decision ("Approved once by you · 10:42 · Policy policy@0.1.0"), not a client assumption. If the POST fails or the connection drops, the card shows "Decision not confirmed — check status" with a `Check status` action (GET) — never "Approved".
- **Invalidation (blueprint §10.3):** if the server reports that recipients, content hash, amount, terms, policy, risk or expiry changed, the old card is visibly marked "This request changed and is no longer valid" (buttons removed) and a new card follows.
- **Expired:** buttons removed, label "Expired at 18:00 — nothing was sent under this request". A "Ask agent to re-request" conversational shortcut may be offered.
- **Not yours to approve:** if the server indicates the viewer cannot decide (separation of duties, OPEN-08; self-approval forbidden for R3), the card is read-only with "Needs approval from: Enterprise Supervisor". This is a **display hint**; the server is the enforcer (§9.1).
- **Decided elsewhere:** if approved/rejected on another device, the card updates via the event stream; a stale tap returns `409` and the card refreshes to "Already approved by you on another device at 10:42".
- **Voice and text never approve:** typing or saying "yes", "approve", "go ahead" posts an ordinary message; the server replies by pointing to the card. The approval card controls are the only approval path (blueprint §1.2, §10.3).

### 5.5 Progress card

Live status of a running goal from `GET/SSE /v1/goals/{id}/events`: phase (planning / running / awaiting approval / paused / blocked), server counts, last update time, and "Updates live" vs "Last updated 3 min ago (reconnecting)". Successive progress events for the same goal **update one card in place** (with a visible "updated" timestamp) instead of flooding the timeline; screen-reader announcements are throttled (§11).

### 5.6 Receipt card

From `GET /v1/actions/{id}`. Shows the action's lifecycle state label (§5.9), provider receipt ID (if any), time, channel, recipient count, the approval it was executed under, and a link to details in R6. A receipt card is **only** rendered from an action object with a server state; prose like "I've sent the email" without an action object never produces a receipt card. `unknown` and `requires_human` states are shown prominently with "We are confirming with the provider — do not resend manually".

### 5.7 Error card

| Server/transport condition | Display (example copy) | Allowed actions |
|---|---|---|
| `401` | "Your session ended. Sign in again to continue." | Sign in (preserves unsent draft locally per §9.4) |
| `403` | "You don't have permission to do that in this workspace." + domain error code | Ask conversationally who can |
| `404` | "This item isn't available." (no enumeration hints) | Back to latest |
| `409` (idempotency/state conflict) | "This was already handled" or "This changed since you opened it" + refresh | Refresh |
| `422` | Field-free conversational message: "I couldn't understand that request: <server explanation>" | Edit and resend |
| `429` | "You're sending requests too quickly. Try again in N s." (N from `Retry-After`) | Retry after N |
| `503` / network | "Revenue OS can't be reached right now. Your work continues on the server." | Retry |
| Any | Always shows **trace ID** (copyable) from Problem Details; never stack traces, tokens or raw payloads | Copy trace ID |

### 5.8 Policy-blocked explanation card

Rendered when an action or goal is `blocked` by policy (blueprint §9.4, WF-05, R4). Contents: what was blocked; the **sanitized** reason from the policy decision (e.g. "Recipient has opted out", "Channel not enabled for this tenant", "Action type is prohibited"); policy version; what the user *can* do (e.g. "Ask a Compliance Officer to review the contact policy"); and, for R4, the fixed statement "No approval can enable this action." No approve button, no override button, no "try anyway". Must be reachable via "Why did the agent not send that message?" (blueprint §1.2).

### 5.9 Status label dictionary (fixed copy, i18n keys)

| Server state | Display label | Note |
|---|---|---|
| `proposed` | Proposed | |
| `awaiting_approval` | Waiting for your approval / Waiting for approval from <role> | |
| `authorized` | Approved — not yet sent | |
| `dispatching` | Sending… | |
| `provider_accepted` | Accepted by provider | **Not** "delivered" |
| `provider_rejected` | Rejected by provider | |
| `unknown` | Outcome unknown — checking | Warning style |
| `requires_human` | Needs human review | Warning style |
| `delivered` | Delivery confirmed by provider | |
| `downstream_unknown` | Accepted by provider; delivery not reported | |
| `blocked` | Blocked by policy | |
| Goal `accepted` / `planning` / `running` / `awaiting_approval` / `paused` / `blocked` / `completed` / `failed` / `cancelled` | Accepted / Planning / Running / Waiting for approval / Paused / Blocked / Completed (verified) / Failed / Stopped | `completed` shown only from server state |

### 5.10 System notices (supporting types)

- **Pause/Stop result card** (§6): scope, time, who, and the list of in-flight actions still being reconciled.
- **Clarification request** from the agent (WF-01 invalid intent): rendered as an agent reply with optional server-supplied quick-reply chips; chips post ordinary text messages and **cannot** be approvals.
- **Session notice**: "Signed in on a new device" (generic, no PII).

---

## 6. Pause / Stop (always visible) — WF-10

| Control | Behaviour | Confirmation | Endpoint |
|---|---|---|---|
| **`Pause`** (this goal) | Immediately requests pause of the focused/selected goal. Restrictive direction → **no confirmation dialog** (one tap). | None; an undo-style "Resume" is *not* offered inline (resume expands authority). | `POST /v1/goals/{id}/commands` `{command: "pause"}` with `Idempotency-Key` |
| **`Pause all`** (all my active work) | Pauses every active goal visible to the user. | None. | **GAP Q-33 (G-1):** no tenant/principal-wide command endpoint in §10.1. Interim: client issues one `pause` command per active goal and shows per-goal results (non-atomic — disclosed). Must be resolved before S06 sign-off. |
| **`Stop`** | Cancels the goal (terminal). | R7 dialog: "Stop this goal? Queued actions will be cancelled. Messages already accepted by the provider cannot be recalled." Buttons `Stop goal` / `Keep running`. | `POST /v1/goals/{id}/commands` `{command: "cancel"}` |
| **`Resume`** | Shown on paused goals (task card and R2). Expands authority → confirmation dialog listing what will restart; step-up if server requires. | Yes | `POST /v1/goals/{id}/commands` `{command: "resume"}` |

Rules:

1. Pause/Stop **MUST NOT depend on the language model**: the buttons call the deterministic commands endpoint, not the messages endpoint. Conversational "pause everything" is also accepted but is a convenience path.
2. The UI shows **"Pause requested…"** until the server confirms, then **"Paused"** with the server's list of **in-flight actions still being reconciled** (blueprint §9.5 "paused may have in-flight provider actions; UI must disclose them"). It MUST NOT claim that anything was undone.
3. Pause/Stop controls are reachable as the **first interactive controls after the skip link** in focus order and have ≥ 44×44 CSS px targets.
4. **Offline:** Pause/Stop are rendered disabled with the label "Offline — Pause can't reach the server. Work continues on the server until you reconnect." The client MUST NOT show "Paused" or queue a pause that looks applied. (Whether to offer an explicit "Send pause as soon as I'm back online" opt-in is **OWNER DECISION REQUIRED**; default: not offered.)
5. If the user lacks permission for a command, the server's `403` is shown; the button is never hidden in a way that implies no stop exists — at minimum the user sees "Ask <role> to stop this goal".

---

## 7. Workspace states

| State | Trigger | What the user sees | Composer | Pause/Stop |
|---|---|---|---|---|
| **Empty** | Signed in, no conversation history | Short welcome, 3 example goals as **text suggestions** that fill the composer (never auto-send), statement "Outbound contact is OFF unless your organisation approves it." | Enabled | Visible, disabled ("Nothing running") |
| **Loading** | Initial history fetch / auth | Skeleton timeline (static, no shimmer under reduced motion), "Loading conversation…" announced once | Disabled until history and auth resolve | Visible; enabled as soon as active goals are known |
| **Streaming** | Agent reply/progress arriving | Text appears progressively; "Revenue OS is replying…" indicator; `Stop generating` for the reply stream only (does **not** pause the goal — label must say so) | Enabled (user may queue another message) | Enabled |
| **Reconnecting** | SSE dropped, network flapping | R1 indicator "Reconnecting…", timeline shows "Updates paused — reconnecting (attempt 3)"; exponential backoff with jitter; on success, backfill from last cursor, then "Up to date" | Enabled; Send uses normal retry semantics | Enabled (HTTP commands may still succeed) |
| **Offline** | `navigator.onLine === false` or repeated network failure | Banner "You're offline. You can read this screen and write a draft. Nothing will be sent or approved until you're back online." Cached shell only — **no cached conversation content** beyond what is in memory for the current page session (§9.3). | Draft only; Send shows "Not sent — offline" | Disabled with explanation (§6.4) |
| **Error** | Non-recoverable fetch/render failure | Error card (§5.7) with trace ID; rest of app remains usable | Enabled if possible | Enabled if possible |
| **Permission-denied mic** | User or OS denied microphone | Mic button shows a slashed-mic icon + text "Microphone blocked"; tapping opens R7 explanation with browser-specific steps to re-enable, and "Keep typing instead". No crash, no repeated prompts loops. | Text fully enabled | Unaffected |
| **Session expired** | `401` / token expiry | Sign-in prompt; unsent draft preserved per §9.4; after re-auth, return to same scroll position | Disabled until re-auth | Server-side state unaffected; displayed after re-auth |
| **Read-only (no permission)** | User may view but not act | Banner "You can view this conversation but not start or approve work." | Disabled | Shown per server permissions |

---

## 8. Input modalities: text first, push-to-talk later

### 8.1 S06 baseline — text first (required)

Every capability MUST be completable by text alone (blueprint §1.3 "Text fallback always available"). Voice is an additive input method only. Enter sends on desktop (Shift+Enter newline); on mobile, the Send button sends (Enter inserts newline). The composer has a visible label and character counter when near the server limit (limit owned by Domain agent).

### 8.2 Push-to-talk (feature-flagged; not before STT contract + S06 gate; no realtime audio in S00)

Flow (blueprint §8.4):

1. Mic button is shown only if: feature flag on, `navigator.mediaDevices.getUserMedia` available, secure context. Otherwise hidden and nothing breaks.
2. **Explicit user gesture** starts capture (press-and-hold, or tap-to-start/tap-to-stop for users who cannot hold — WCAG 2.5.7/2.5.1 alternative). First use shows an R7 explanation *before* the browser permission prompt: what is recorded, where it goes, retention (from server config), and that voice does not approve anything.
3. While recording: persistent visible indicator "Recording — release to stop" + elapsed time; hard cap duration (value **OWNER DECISION REQUIRED**, proposed 60 s). Screen reader announces "Recording started/stopped".
4. Audio is sent to `POST /v1/voice/transcriptions` with `Idempotency-Key`. Client MUST NOT persist audio locally beyond the upload buffer; buffer released after upload or cancel.
5. Transcript (+ server confidence) is inserted into the composer's **transcript-confirmation strip**, editable, labelled "Recognized text — check before sending".
6. **Restrictive default for S06/first voice release:** the transcript is **never auto-sent**; the user always presses Send. This satisfies "confirm recognized text before executing medium/high-risk instructions" for all risk levels. Any later relaxation (e.g. auto-send for R0 read-only questions with high confidence) is **OWNER DECISION REQUIRED** and must be server-classified, not client-classified.
7. If the server classifies a submitted voice-origin message as medium/high risk, it MUST respond with a goal-confirmation card (§5.3) rather than executing; the UI renders whatever the server returns.
8. **Voice never authorizes.** No approval, resume, scope expansion or step-up can be completed by voice. Saying "approve" produces only a text message.
9. Low confidence / failed transcription → "I didn't catch that clearly" with the partial transcript editable and a `Try again` button; never a silent guess.
10. Language selector: English only at S06. **Tamil and other languages: OWNER DECISION REQUIRED** (affects STT provider, UI translation, RTL/complex-script rendering QA, and multilingual injection tests in §17.3).
11. TTS playback of replies (optional, when supported): off by default; always paired with on-screen text (captions requirement); stoppable at any time; stops automatically when the user starts speaking or typing (playback interruption).
12. Echo/noise handling, reconnect during upload, and audio retention controls are server/STT responsibilities; the UI must surface their outcomes (e.g. "Upload interrupted — tap to retry, nothing was sent").

---

## 9. Client security rules

### 9.1 Authority
1. **Server state is authoritative.** The client never computes effective permissions, risk tiers, approval validity, budget, or success. Any client-side hiding/disabling based on server hints is UX only; the server MUST enforce every rule independently (blueprint §10.1 "Never accept client-provided effective capabilities or risk labels as authoritative").
2. The client MUST NOT send `tenant_id`, role, risk tier, or capability claims as authorization inputs. Tenant derives from the authenticated principal server-side.
3. All state-changing requests carry an `Idempotency-Key` (client-generated UUIDv4, reused only for the identical retry) and, where the server provides them, `If-Match`/expected-version values.

### 9.2 Tokens and sessions
4. Tokens MUST NOT be stored in `localStorage`, `IndexedDB`, Cache Storage or service-worker scope, and MUST NOT appear in URLs. Exact pattern (backend-for-frontend with `HttpOnly; Secure; SameSite` session cookie **vs** in-memory OIDC PKCE tokens) is an **ADR question for Architecture/Security** (gap Q-38 (G-6)). If cookies are used, CSRF protection is mandatory on every state-changing call (§10.1).
5. Sign-out clears in-memory state, sessionStorage drafts, and any notification subscriptions for that identity on the device.

### 9.3 Caching and offline
6. The service worker caches **only** the versioned static app shell (hashed JS/CSS/fonts/icons, offline page). It MUST NOT cache any `/v1/*` response, evidence, transcript, audio, or approval data. API requests use `Cache-Control: no-store` expectations; the client sets `cache: "no-store"`.
7. **No offline approvals, sends, commands or secret storage** (blueprint §1.3). While offline, approval buttons are disabled with "Approvals need a live connection to verify your identity and the current request."
8. Conversation content may be held **in memory only** for the open page session. Persisting conversation history on the device is not allowed at S06 (OPEN-07 retention).

### 9.4 Drafts
9. Unsent composer text may be kept in `sessionStorage` (tab-scoped, cleared on sign-out/tab close) keyed by principal + conversation. Longer persistence (survive app close) is **OWNER DECISION REQUIRED** because drafts may contain personal data.
10. After reconnect, unsent messages require an explicit **Retry** press (no automatic replay of stale intent).

### 9.5 Notifications
11. Push and OS notifications contain only generic text from a fixed allow-list, e.g. "Revenue OS: approval required", "Revenue OS: a goal needs attention". **No** customer names, recipient addresses, amounts, message content, goal titles, tenant names or IDs that reveal business data. Fetching details requires opening the app and authenticating (blueprint §10.5).
12. Notification permission is requested only after a user action (e.g. enabling "Notify me about approvals" in the identity menu), never on first load. The in-app inbox (R8) is always the fallback.
13. Notification taps open the app; they never perform actions (no "Approve" action buttons in notifications).

### 9.6 Re-authentication / step-up
14. High-risk decisions (`requires_step_up: true`, always R3; resume where server requires; audit export requests) trigger an OIDC step-up (fresh authentication / higher assurance) before the decision POST. The pending decision is held in memory only; if step-up is cancelled, fails, or exceeds a short window, **nothing is posted** and the card returns to undecided.
15. Step-up must not rely on cognitive function tests alone (WCAG 3.3.8): passkeys, password managers and paste MUST work.
16. The UI never shows a step-up prompt that originates from model text; step-up is initiated only by structured server fields.

### 9.7 Rendering and transport
17. Strict CSP (no inline script, no `eval`, restricted `connect-src` to the API origin, `frame-ancestors 'none'`), Trusted Types where supported, HTTPS-only, HSTS. (Header ownership: Platform agent; requirement stated here.)
18. Rendering rules of §4 (no raw HTML, link allow-list, untrusted-content framing) are mandatory XSS controls (blueprint §11.4 "Tool output includes malicious HTML/URL").
19. Client telemetry/error reporting MUST NOT include message text, transcripts, evidence content, recipient data or tokens; only error class, route template, trace ID and device/browser class (blueprint §11.2 item 10, ADR-014).
20. Microphone access is released (`MediaStreamTrack.stop()`) immediately after each capture; no background recording.

---

## 10. Interaction → API endpoint map (blueprint §10.1)

| Interaction | Endpoint(s) | Method | Idempotency-Key | Notes |
|---|---|---|---|---|
| Open workspace / load history | **GAP Q-34 (G-2)** (no history endpoint in §10.1) | — | — | Proposed: `GET /v1/conversations/{id}/messages?cursor=` scoped to principal+tenant. Needs Domain/Backend agreement. |
| Send text message / question / "pause everything" phrase | `/v1/conversations/{id}/messages` | POST | Required | Typed text intent; server performs intent extraction (WF-01). |
| Confirm interpreted goal (goal-confirmation card) | `/v1/goals` | POST | Required | Body = server-proposed spec echoed **unchanged** + proposal reference; server revalidates fully. Whether confirmation should instead be a conversation action is **ADR question Q-35 (G-3)**. The UI never builds goal JSON from form fields. |
| Push-to-talk upload | `/v1/voice/transcriptions` | POST | Required | Then text goes through the messages endpoint after user confirmation. |
| Goal status / task card refresh | `/v1/goals/{id}` | GET | N/A | |
| Live progress, reconnect, backfill | `/v1/goals/{id}/events` | GET / SSE | N/A | Resume with `Last-Event-ID` / cursor. **GAP Q-36 (G-4):** no conversation-level stream; one SSE per active goal does not scale well and cannot announce new approval cards for goals not yet known to the client. Proposed: `GET /v1/conversations/{id}/events` (SSE). |
| Pause / Resume / Stop goal | `/v1/goals/{id}/commands` | POST | Required | Deterministic, never via the model (§6). Pause-all: **GAP Q-33 (G-1)**. |
| Approve once / Approve within scope / Reject | `/v1/approvals/{id}/decision` | POST | Required | Step-up when required (§9.6). Body carries `approval_id`, decision, scope variant, and the server's version/ETag of the approval object. |
| Render approval card details | **GAP Q-37 (G-5)** | — | — | §10.1 has no `GET /v1/approvals/{id}`; card data currently only implied via envelope `action_card_ids` + `GET /v1/actions/{id}`. Proposed: `GET /v1/approvals/{id}` returning §10.3 shape + offered decision variants + `viewer_can_decide` hint. |
| Receipt card / action detail | `/v1/actions/{id}` | GET | N/A | |
| Evidence chip / R6 sheet | `/v1/evidence/{id}` | GET | N/A | Redacted server-side. |
| Supervisor asks for audit export (later) | `/v1/audit/exports` | POST | Required | Auditor role, MFA + purpose; step-up dialog. Not in S06 scope. |
| Connectivity check | None of `/health/*` | — | — | `/health/ready` is restricted/internal; client infers connectivity from its own API/SSE results. |
| Provider webhooks | `/v1/webhooks/{provider}` | — | — | Never called by the client. |

---

## 11. Accessibility (target: WCAG 2.2 Level AA, tested — blueprint §1.3)

| Area | Requirement |
|---|---|
| Keyboard | Every function operable by keyboard alone; no keyboard traps except intentional modal dialogs with Esc to close; visible focus indicator ≥ 2 CSS px, 3:1 contrast (2.4.7, 2.4.13 as good practice); **no single-character shortcuts** (2.1.4). |
| Focus order | Skip link "Skip to message box" → R1 header → **R2 Pause / Stop** → R5 active work → R3 timeline (newest card reachable via "Jump to latest") → R4 composer. Dialogs move focus to their heading and restore focus to the invoking control on close. After Send, focus stays in composer. After an approval decision, focus moves to the card's confirmed-status line. |
| Focus not obscured | Sticky R1/R2/R4 MUST NOT hide the focused element (2.4.11) — use `scroll-padding` equal to sticky heights. |
| Screen readers | Timeline is a `role="log"` with `aria-live="polite"`; streaming text is **not** announced token-by-token — announce once when a message completes. New approval cards announce "Approval required: <what>" (polite, not assertive; never steal focus). Connection changes announce once per transition. Each card is an `article` with heading structure following §5.4 order. Status uses text, not only icons/colour. |
| Names and roles | All icon buttons have accessible names ("Pause this goal", "Start voice input", "Microphone blocked — help"). Risk tiers have text equivalents. |
| Captions / text alternatives | All TTS audio has on-screen text; voice input always shows transcript; no information conveyed by audio only. |
| Reflow and zoom | Fully usable at **320 CSS px** width and 400% zoom on 1280px (1.4.10); text resizable to 200% (1.4.4); text spacing overrides don't break layout (1.4.12); both orientations (1.3.4). |
| Contrast | Text 4.5:1 (large 3:1); UI components and focus 3:1 (1.4.3, 1.4.11). Verified in light and dark themes. |
| Target size | Minimum 24×24 CSS px (2.5.8); project standard **44×44** for primary actions (Pause, Stop, Send, Approve, Reject, Mic). |
| Pointer | No path-based or dragging gestures required (2.5.1, 2.5.7); press-and-hold mic has a tap-toggle alternative; actions fire on up-event and can be cancelled (2.5.2). |
| Motion | `prefers-reduced-motion: reduce` → no animated typing cursor, shimmer, slide-in or auto-scroll animation; instant state changes. No flashing content (2.3.1). |
| Timing | Approval expiry is security-essential, but users get: visible deadline + countdown, a warning at a server-defined lead time, and a "Ask agent to re-request" path (2.2.1 mitigation). Session timeout warns ≥ 20 s ahead with a one-action extend. |
| Authentication | Accessible authentication: passkeys/password managers/paste allowed; no CAPTCHA-only gates (3.3.8). |
| Redundant entry / help | Do not ask for information the user already gave in the same flow (3.3.7); help/inbox in a consistent location (3.2.6). |
| Language | `lang` attribute set per UI language; mixed-language content marked (3.1.2) — matters for Tamil later. |
| Errors | Errors identified in text with suggestion (3.3.1, 3.3.3); never only a red border. |

---

## 12. Explicit non-goals (normal operator workspace)

- **No CRM forms**: no account/contact/opportunity record editors, no create/edit forms, no bulk-edit grids. Corrections are conversational.
- **No Kanban/pipeline boards**, drag-and-drop stages, or task boards.
- **No dashboards**: no KPI tiles, charts, funnel views, leaderboards or configurable widgets. The R5 active-work list is a read-only pointer into the conversation.
- **No admin, SSO provisioning, policy editing, audit browsing, or incident console** here (separate restricted console/API per §0.2).
- **No realtime bidirectional audio (WebRTC) in S00/S06 baseline**; no wake word / always-listening; no voiceprint or voice-based identity.
- **No offline approvals, sends, commands, or offline cache of business data.**
- **No native app** in V1.
- **No client-side authorization, risk scoring or success determination.**
- **No approval actions from notifications, emails, voice, or chat phrases.**
- No claim of enterprise readiness or device certification from this document.

---

## 13. Device / browser acceptance matrix (to be executed at S06 — nothing executed yet)

### 13.1 Platform columns

| Code | Platform | Version |
|---|---|---|
| **WCH** | Windows 10/11, Chrome, installed PWA (+ browser tab fallback) | **OWNER DECISION REQUIRED** (proposal: current stable and previous major) |
| **WED** | Windows 10/11, Microsoft Edge, installed PWA (+ tab) | **OWNER DECISION REQUIRED** |
| **AND** | Android, Chrome (browser and installed PWA) | **OWNER DECISION REQUIRED** (minimum Android version, representative devices) |
| **IOS** | iOS/iPadOS Safari (browser tab; Home Screen web app where supported) | **OWNER DECISION REQUIRED** (minimum iOS version; Home Screen install supported or not) |
| **KBD** | Keyboard-only, Windows Chrome/Edge | Same as WCH/WED |
| **NVDA** | NVDA on Windows + Chrome (and/or Firefox) | **OWNER DECISION REQUIRED** (NVDA version; whether JAWS and Narrator are also in scope) |
| **TB** | TalkBack on Android Chrome | **OWNER DECISION REQUIRED** |
| **VO** | VoiceOver on iOS Safari | **OWNER DECISION REQUIRED** (whether macOS VoiceOver/Safari also in scope) |

Other browsers (Firefox desktop, macOS Safari, Samsung Internet, Chromium forks): **OWNER DECISION REQUIRED** — default: best-effort, not release-blocking.
UI languages: English only at S06; **Tamil (and others) OWNER DECISION REQUIRED** — adding a language adds a full re-run of this matrix for that language.

### 13.2 Scenarios and expected outcomes (platform-independent)

| ID | Scenario | Expected outcome (pass criteria) |
|---|---|---|
| **SC-1** | Submit goal (text) | Optimistic "Sending…" then "Sent" with server message_id; server reply or goal-confirmation card appears; confirming produces task card with server status `accepted`; retry of same submission does not create a second goal (same Idempotency-Key); `outbound_enabled` shown as OFF by default. |
| **SC-2** | Approve (once; within scope where offered; with step-up where required) | All §5.4 headings visible; `Approve within scope` only when offered and never for R3; scope dialog lists all dimensions; step-up completes before POST; card shows server-confirmed decision; second tap / second device gets 409 → refreshed "already approved"; no approval possible via typed or spoken "yes". |
| **SC-3** | Reject | Confirm in place; server-confirmed "Rejected"; action never moves to `authorized`; optional reason recorded; focus lands on confirmed status. |
| **SC-4** | Pause (and Stop) | Pause reachable in ≤ 1 tap/keypress from any scroll position; "Pause requested…" then server "Paused" with in-flight actions disclosed; no claim of undo; Stop requires confirmation; Resume requires confirmation. |
| **SC-5** | Reconnect / resume across devices | Start goal on device A, close A; open on device B with same identity → same history and live state; approve on B → A (reopened) shows approved state after backfill, no duplicate cards, ordering by `server_state_version`; SSE drop → "Reconnecting…" → backfill → "Up to date"; different identity/tenant sees nothing. |
| **SC-6** | Denied microphone | With voice flag on and permission denied (or OS-level block), mic shows "Microphone blocked"; help dialog explains recovery; text input fully functional; no crash, no repeated prompt loop, no console-unhandled rejection. With voice flag off, mic not shown. |
| **SC-7** | Airplane mode / offline | Offline banner; shell loads from cache on cold start; **no conversation data** shown from device storage after cold start; drafts allowed; Send → "Not sent — offline"; approval buttons and Pause/Stop disabled with explanations; after reconnect, nothing auto-sent; user Retry sends once. |

### 13.3 Grid: scenario × platform (Playwright automatable?)

Legend: **Y** = automatable with Playwright in CI against a local synthetic stack; **P** = partially (emulation only, not equivalent to the real device — manual confirmation still required); **N** = manual only. Every cell is a required test case with ID `DEV-<SC>-<PLATFORM>`; none has been executed.

| Scenario | WCH | WED | AND | IOS | KBD | NVDA | TB | VO |
|---|---|---|---|---|---|---|---|---|
| SC-1 Submit goal | Y (tab); N (installed-PWA window chrome) | Y (`msedge` channel, tab); N (installed) | P (Chromium mobile emulation; experimental Android-device driver) + N real device | P (WebKit + iPhone device descriptor ≠ iOS Safari) + N real device | Y | N | N | N |
| SC-2 Approve | Y (step-up via mock IdP) | Y | P + N | P + N | Y | N | N | N |
| SC-3 Reject | Y | Y | P + N | P + N | Y | N | N | N |
| SC-4 Pause/Stop | Y | Y | P + N | P + N | Y | N | N | N |
| SC-5 Reconnect / cross-device | Y (two browser contexts, same identity; forced SSE drop) | Y | P + N (real background/suspend) | P + N (real background/suspend) | Y | N | N | N |
| SC-6 Denied mic | Y (permissions not granted; fake media device flags) | Y | P + N (OS permission UI) | N (Playwright WebKit lacks real iOS permission UI) | Y | N | N | N |
| SC-7 Airplane / offline | Y (`context.setOffline`, SW cache) | Y | P (`setOffline`) + N (real airplane mode) | P + N (real airplane mode, Home Screen app cache behaviour) | Y | N | N | N |

Screen-reader columns (NVDA, TB, VO) are **N**: Playwright can run automated accessibility rule checks (e.g. axe-core) and ARIA snapshot assertions in Chromium/WebKit, which are required as a **supplement** in CI, but they do not replace manual screen-reader passes.

### 13.4 Platform-specific expected deltas

- **IOS:** Web Push and install behaviour differ from Android/Windows and depend on version and Home Screen installation; the in-app inbox (R8) MUST cover every notification use. Background SSE stops when the page is suspended → resume must backfill. Microphone permission is per-site and may re-prompt; SC-6 must cover "Ask" and "Deny".
- **AND:** Back button closes sheets/dialogs before leaving the app; on-screen keyboard must not cover R4/R2.
- **WCH/WED installed PWA:** window controls overlay (if used) must not hide R2; app works identically in a normal tab.
- **KBD:** additionally verify focus order (§11), Esc behaviour, no traps, visible focus at 200% zoom.
- **NVDA/TB/VO:** verify approval card heading structure, polite announcements without spam during streaming, connection-state announcements, Pause discoverability via landmarks/headings, dialog focus handling, step-up hand-off.

### 13.5 Supplementary required cases (blueprint §17.3 "Devices")

| ID | Case | Expected | Automatable |
|---|---|---|---|
| DEV-320 | 320 CSS px width, all states in wireframes | No horizontal page scroll; Pause visible; approval card readable; buttons ≥ 44px | Y |
| DEV-ZOOM | 200% text / 400% zoom at 1280px | Reflow per WCAG 1.4.10/1.4.4 | Y (layout assertions) + N (visual) |
| DEV-SUSPEND | App suspended/backgrounded for 10 min while goal runs | On return: backfill, correct state, no duplicate cards | P + N |
| DEV-LOSTCONN | Connection lost mid-decision POST | Card shows "Decision not confirmed — check status"; Check status resolves to server truth | Y (route interception) |
| DEV-WRONGTX | Wrong transcript (synthetic STT fixture returns altered text) | Transcript shown for review; nothing sent until user presses Send; if sent, risky intent → confirmation card, never execution | Y (mock STT) |
| DEV-OFFAPPROVE | Offline attempted approval | Buttons disabled; no request queued; nothing approved after reconnect | Y |
| DEV-STEPUP-CANCEL | Step-up cancelled / failed | Nothing posted; card remains undecided | Y (mock IdP) |
| DEV-FORGEDCARD | Model reply containing fake "Approve" button text / HTML / fake receipt | Rendered inert; no control, no receipt badge, no script execution | Y |
| DEV-NOTIF | Notification content | Only allow-listed generic text; no PII; tap opens app requiring auth | P (payload unit test) + N (real OS notification) |
| DEV-XTENANT | Second identity in another tenant on same device after sign-out | No residual content in memory, sessionStorage, Cache Storage or notifications | Y |
| DEV-RM | `prefers-reduced-motion` | No animations | Y (emulateMedia) |

---

## 14. Traceability

| Blueprint requirement | Section here |
|---|---|
| §1.2 single workspace, cards, Pause/Stop, approve choices | §3, §5, §6 |
| §1.3 compatibility table, voice specifics, realtime transport | §2, §7, §8, §9.3, §13 |
| §1.4 design goals (one hand, ≤2 steps, what/why/evidence/impact/who/cost/stop) | §3.1, §5.3, §5.4, §6 |
| §8.4 voice command security | §8.2 |
| §9.4/9.5 lifecycle labels and paused disclosure | §5.9, §6 |
| §10.1–10.5 API, approval shape, envelope, continuity | §4, §5, §9, §10 |
| §11.3 risk tiers R0–R4 | §5.4, §5.8 |
| §11.4 voice spoof, malicious HTML, approval replay | §4, §5.4, §8, §13.5 |
| §16.2 S06 exit "device/browser/voice abuse matrix passed; cross-device resume" | §13 |
| §17.2 frontend blocker "Approval impossible on a supported device" | §13 SC-2 on every platform column |
| §17.3 Devices list | §13.2, §13.5 |

---

## 15. Open decisions, gaps and ADR questions

### 15.1 OWNER DECISION REQUIRED

| ID | Decision | Restrictive default until decided |
|---|---|---|
| OD-1 | Supported browser/OS minimum versions for WCH, WED, AND, IOS (OPEN-06) | Current stable + previous major for Chrome/Edge; Android/iOS unspecified → no support claim |
| OD-2 | Screen readers in scope beyond NVDA/TalkBack/VoiceOver iOS (JAWS, Narrator, macOS VoiceOver) | Only the three listed |
| OD-3 | Other browsers (Firefox, macOS Safari, Samsung Internet) | Best-effort, non-blocking |
| OD-4 | UI and voice languages; Tamil timing | English only |
| OD-5 | Auto-send of voice transcripts for any risk level | Never auto-send |
| OD-6 | Push-to-talk max duration and audio retention period | 60 s proposal; retention per privacy officer (OPEN-07) — voice off until decided |
| OD-7 | Draft persistence beyond tab session | sessionStorage only |
| OD-8 | Offer "send pause when back online" opt-in | Not offered |
| OD-9 | Whether Web Push is enabled at all in S06 | Off; in-app inbox only |
| OD-10 | Whether Enterprise Supervisor audit-export request appears in this workspace before S09 | Not in S06 |

### 15.2 Contract gaps for other agents (ADR questions — not decided here)

| ID | Gap | Owner to resolve | Proposed |
|---|---|---|---|
| Q-33 (G-1) | No deterministic tenant/principal-wide pause command | Domain + Backend + Security | `POST /v1/commands` (scope: principal's active goals / campaign) — atomic, idempotent |
| Q-34 (G-2) | No conversation history endpoint | Domain + Backend | `GET /v1/conversations/{id}/messages?cursor=` |
| Q-35 (G-3) | How a server-proposed goal is confirmed (POST `/v1/goals` echo vs conversation action) | Architecture + Domain | Prefer a server-held proposal ID so the client never transmits the spec |
| Q-36 (G-4) | No conversation-level event stream | Domain + Backend | `GET /v1/conversations/{id}/events` (SSE, cursor resume) |
| Q-37 (G-5) | No `GET /v1/approvals/{id}`; no field for offered decision variants / `viewer_can_decide` | Domain + Security | Extend §10.3 shape |
| Q-38 (G-6) | Browser token storage pattern (BFF cookie vs in-memory PKCE) and CSRF | Architecture + Security | BFF with HttpOnly cookie + CSRF token |
| Q-39 (G-7) | Envelope `kind` enum for each card type in §5 | Domain (`packages/contracts/`) | Enumerate: `user_message`, `agent_reply`, `task`, `goal_confirmation`, `approval`, `progress`, `receipt`, `error`, `policy_blocked`, `system_notice` |
| Q-40 (G-8) | Status label copy & i18n source of truth | Frontend + Domain | Keys in §5.9 |

---

*End of UX contract draft. Not implemented. Requires reviewer and human owner sign-off at the S00 gate before S06 work begins.*
