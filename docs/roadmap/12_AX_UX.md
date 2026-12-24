# 12 — AX and UX: agent experience and user experience

Date: 2026-12-24
Status: **PROPOSAL - design only, not ratified, not implemented**

Nothing here has been built, run or tested; every "must" is a requirement on a later stage, to be
proven at that stage's human gate. No web research was done: external standards are named from
general knowledge and marked *verify against the current published version*.

## 1. Scope

**UX** is the experience of the human operator, approver and administrator. **AX** is the
experience of software agents that use the system: the product's own agents calling tools through
the registry and gateway, and external agents or developers calling the HTTP API.

Rests on blueprint §0 (product contract), §1 (workspace, devices, voice), §6 (agent runtime), §7
(WF-01, 02, 06, 10, 13), §8.4 (voice), §9.4–9.5 (lifecycles), §10 (API, approval, envelope), §11.3
(risk tiers), §12.4 (MCP boundary), §14.1 (evaluations), §16.2 rows S04 and S06, §17.2–17.3.

Does not cover: visual design (colours, type, brand), the admin console's screens (only its entry
points are named), marketing pages, provider selection for speech-to-text, or the policy engine's
internals. It does not re-specify what `docs/product/UX_CONTRACT.md` already fixes; it extends it
where the contracts have moved since S00 and adds the agent-facing half.

## 2. Current state (read in the repository)

| Item | What exists | Where |
|---|---|---|
| UX contract | One-workspace contract: regions R1–R8, card catalogue, label dictionary, Pause/Stop rules, voice flow, client security rules, WCAG 2.2 AA requirement list, device matrix (7 scenarios × 8 platforms + 11 extra cases). Specification only; its own header says not implemented, not tested | `docs/product/UX_CONTRACT.md` |
| Wireframes | Text frames at 360 px and 1366 px for six states: empty, goal submitted, approval, policy-blocked, paused, offline | `docs/product/wireframes/` |
| Goal state machine | 10 states, 100-pair transition table, `paused_budget` exits decided by `decide_paused_budget_exit` (human resume to stored previous state, human cancel, system auto-cancel after 7 × 24 h on database time; an agent never exits) | `docs/contracts/STATE_MACHINES.md` |
| HTTP API | Four routes only: `POST /v1/goals`, `GET /v1/goals/{goal_id}`, `GET /health/live`, `GET /health/ready` | `docs/architecture/API_DESIGN.md` §1; `apps/api/src/revenueos_api/app.py` |
| Error contract | `ErrorV1 {code, message, request_id, details}`, 13 codes, one code per response, fixed precedence, `Retry-After` on three codes, `Allow` on 405 | `docs/contracts/HTTP_ERRORS.md`; `apps/api/src/revenueos_api/errors.py` |
| Machine-readable contracts | Nine generated JSON Schemas, valid and invalid examples, a drift check (`export_schemas.py --check`) | `docs/contracts/schemas`, `docs/contracts/examples`, `docs/contracts/README.md` §3 |
| Approval shapes | `ApprovalRequestV1`, `ApprovalDecisionV1` (contract only; outbound is disabled) | `docs/contracts/schemas/approval_*.v1.json` |
| Agent rules | Agent run contract, strict execution path, capability matrix, gateway ADR, model port ADR (mock by default) | blueprint §6.2–6.3; `docs/security/CAPABILITY_POLICY.md`; `docs/architecture/adr-005…`, `adr-007…` |
| Open UX questions already registered | Q-33 … Q-40 (pause-all, history endpoint, goal confirmation, conversation stream, approval read, token storage, envelope `kind`, label source) and Q-114 … Q-123 (browser versions, screen readers, languages, voice auto-send, audio limits, drafts, offline pause, Web Push, audit export) | `docs/architecture/ADR_QUESTIONS.md` |

Not present anywhere in the repository: a web client (`apps/web`), a tool registry, a gateway, a
model adapter, an OpenAPI document, a list endpoint, a conversation or event endpoint.

## 3. One contract for both audiences

A human reading a card and an agent reading a tool result must be looking at the same facts. Five
artefacts are shared. Each has, or needs, one source in `packages/contracts`, and both sides are
generated or tested from it.

| Shared artefact | Source today | UX reads it as | AX reads it as | Drift test (proposed) |
|---|---|---|---|---|
| Lifecycle states (goal now; action §9.4 when encoded) | `GoalStatus`, `GOAL_TRANSITIONS` | Label key per enum value, one screen fixture per state | `status` enum plus `allowed_commands` for the caller | CI fails if any enum value lacks a label key, a screen fixture and an agent guidance row (§5.4) |
| Error taxonomy | `ErrorCode`, `ERROR_CHECK_ORDER` | Error card copy and its allowed actions | Recovery class: fix, retry, ask a human, stop (§6.1) | CI fails if a code lacks a recovery class or card copy |
| Provenance record | Not yet a contract; pieces in blueprint §6.2, `EventEnvelopeV1.actor_type`, `CAPABILITY_POLICY.md` §8 | "Agent-made" label and drill-down | `provenance` block on every tool result and proposal | One schema; card and tool-result fixtures validate against it |
| Preview object | Not yet a contract (Q-35 asks for a server-held proposal ID) | Goal-confirmation card, approval card | Result of a tool call in `preview` mode | The card renders from the same object the preview call returns |
| Money and numbers | Integer paise, `*_minor` + `currency`, no JSON floats (`docs/contracts/README.md` §2) | Display by integer arithmetic only (4120 paise → "INR 41.20") | Arguments and results are integers; a float is a 422 | Existing package tests; add a client formatting test |

Rule: a change to any row is a contract change with one pull request that updates the source, the
generated outputs, the label table and the agent guidance together.

## 4. Gaps and risks, ranked

| # | Gap or risk | Evidence | Effect |
|---|---|---|---|
| 1 | The approval contract cannot fill the card the blueprint requires. §1.4 asks every action card for what, why, evidence, impact, who receives it, cost, how to stop. `ApprovalRequestV1` has no reason, evidence ids, cost, reversibility text or proposer | `approval_request.v1.json` required fields; `UX_CONTRACT.md` §5.4 | A human could approve without the facts; the UI would have to invent them |
| 2 | `GoalReadV1` has eight fields (ids, status, type, pack, outbound flag, two timestamps, `row_version`). No budget, counts, block reason, stored previous state, auto-cancel time or in-flight actions | `goal_read.v1.json` | `paused`, `paused_budget`, `blocked`, `failed` cannot be rendered honestly, and an agent cannot plan around budget |
| 3 | Step-up does not exist until S09, and the capability policy says every step-up capability is denied until it does. S06 and S07 gates need approval cards exercised | `CAPABILITY_POLICY.md` §6 first paragraph; blueprint §16.2 S06, S07 | Approval UX cannot be gate-tested without an explicit test-only decision |
| 4 | No OpenAPI document. The runtime routes are switched off (`docs_url`, `redoc_url`, `openapi_url` = `None`) and a unit test asserts 404 for all three. No static file exists. ADR-002 and blueprint §17.1 both expect one | `app.py` lines 242–244; `apps/api/tests/test_app_unit.py` line 308 | An agent or client developer has body schemas but no machine-readable list of routes, methods, headers or auth |
| 5 | The S00 UX documents predate later rulings. The label dictionary and wireframes have no `paused_budget`; the error card table says "trace ID from Problem Details" where the ratified body is `ErrorV1.request_id`; it treats every 429 as "try again in N s" although `spend_cap_reached` may reset at local midnight or month end; it expects a 409 for state conflict, and the only 409 code is `idempotency_key_conflict` | `UX_CONTRACT.md` §5.7, §5.9; `HTTP_ERRORS.md` §1 | UI built from the S00 text would mislabel states and errors |
| 6 | Errors are precise but the recovery rule lives only in prose. No field or table says whether a code is retryable or needs a human | `error.v1.json` | Each client re-derives the rule; UX and AX can diverge |
| 7 | No list endpoint and no pagination convention. A caller that loses a `goal_id` can only replay the same `Idempotency-Key` within seven days | `API_DESIGN.md` §1; `docs/contracts/README.md` §2 item 3 | Agents cannot recover context; the workspace cannot load history (Q-34) |
| 8 | Rate and spend signals are reactive only, and not yet real. Step 5 is reserved; 429 is reachable only through the test hook; `Retry-After` is the constant 2 | `API_DESIGN.md` §3 step 5, §7.1; `errors.py` `RETRY_AFTER_SECONDS` | Agents learn limits by hitting them |
| 9 | No agent principal can call the API. The `agent` role is denied both S01 capabilities | `CAPABILITY_POLICY.md` §4.1 | External agent access needs a principal design before any surface is built |
| 10 | The blueprint is silent on: a tool-result error taxonomy, exposing our own MCP server (§12.4 covers only third-party servers used by our agents), low-bandwidth targets, whether a human sees the plan before it runs, and what an operator sees when an event is quarantined | blueprint §6, §12.4, §1.3, WF-02, §12.3 | Restrictive defaults proposed in §10 |

## 5. UX design

### 5.1 Conversation model

| Step | What the human does | What the server does | What appears | Endpoint (blueprint §10.1; gaps by existing Q-ID) |
|---|---|---|---|---|
| State | Types or dictates an objective and presses Send | Stores the message; Intent Interpreter returns a typed draft or a clarification; no side effect (blueprint §6.1) | User message, then a clarification or a confirmation card | `POST /v1/conversations/{id}/messages` |
| Clarify | Answers in text, or taps a quick reply (which only inserts text) | Re-interprets. Proposed limit: after two rounds the server shows its best draft with unknowns marked rather than asking again (blueprint §1.4 two-step goal) | Clarification card | same |
| Accept | Reads the interpreted goal: intent, target, success measure, limits, deadline, "Outbound contact: OFF". Presses `Confirm goal`, `Change request` or `Cancel` | Creates the goal once from the server-held draft; answers 202 `accepted` | Task card "Accepted". It must not say planning has started (D-10) | `POST /v1/goals`, or a confirm action on a proposal ID (Q-35) |
| Track | Nothing, or asks "what are my agents doing now?" | Emits state events; answers from workflow state, not model memory | One progress card per goal, updated in place | `GET /v1/goals/{id}/events`; conversation stream (Q-36) |
| Decide | Opens an approval card and approves once, approves within scope, or rejects | Re-checks approver, scope hash, policy version, expiry; step-up when required | Approval card, then its server-confirmed result | `POST /v1/approvals/{id}/decision`; read (Q-37) |
| Stop | Presses Pause or Stop in the safety bar | Deterministic command, never routed through a model (WF-10) | "Pause requested…", then the server's result with in-flight actions | `POST /v1/goals/{id}/commands`; pause-all (Q-33) |

Declining at Accept creates nothing. Editing is conversational: the card has no form fields.

### 5.2 Message and card types, and the data each needs

Card kinds extend the list proposed under Q-39 (cost, budget pause, evidence and clarification are
additions). "Have" means a contract in `packages/contracts` carries the field today.

| Card | Purpose | Data needed from the API | Have / missing |
|---|---|---|---|
| Status (task, progress) | Where a goal is | `goal_id`, `status`, title, counts with their source, deadline, spend used and limit (paise), `outbound_enabled`, `allowed_commands`, `server_state_version`, updated time | Have: id, status, flag, timestamps, `row_version`. Missing: the rest |
| Clarification | Ask for missing input | Question text, optional quick replies, the draft so far, round number | Missing (S04 intent contract) |
| Goal confirmation | Show the interpreted goal before it exists | Server-held proposal id, typed spec, limits, expiry of the proposal, provenance | Missing (Q-35) |
| Evidence | Why a claim is made | Evidence id, source label, capture time, expiry, trust class, redacted excerpt marked untrusted | Missing (S05; `GET /v1/evidence/{id}`) |
| Approval | Authorise one bounded action | §5.3 list | Partly: scope, hash, tier, expiry, step-up flag, text |
| Cost | Answer "what did you spend?" | Period, reserved, actual and reconciled amounts in paise, per goal and per tenant-day, limit and remaining, ledger time | Missing (S04 usage ledger) |
| Budget pause | Explain `paused_budget` | Entered time, auto-cancel time, which limit (see §10), `can_resume` for this viewer and why not | Missing |
| Error | A request failed | `code`, `request_id`, `Retry-After` when sent, recovery class, 422 `details.errors` | Have, except recovery class |
| Policy block | Something was refused | Safe reason code, policy version, what the human can do, "no approval can enable this" for R4 | Missing (S04 decision record) |
| Receipt | What actually happened outside | `action_id`, lifecycle state, provider receipt id, channel, time, approval used | Missing (S07; `GET /v1/actions/{id}`) |
| Pause / stop result | Outcome of a command | Scope, who, when, list of in-flight actions with their states | Missing (S02 commands) |

### 5.3 What is always visible before any approval

Nine items, in this order, each from a structured server field. The first is new; the other eight
regroup the headings of `UX_CONTRACT.md` §5.4.

1. **Proposed by**: agent type and version, the human on whose behalf it acts, and the run it came from (provenance record, §5.5).
2. **What**: the exact action and the `approval_text` verbatim.
3. **Why**: the server's reason, linked to the goal.
4. **Evidence**: at least one citation for R2 and above.
5. **Effect**: risk tier in words, who receives it, the channel, and a plain reversibility statement.
6. **Content**: the exact drafts, with short content hashes.
7. **Cost**: estimate in paise and the budget remaining after it.
8. **Scope and expiry**: what is authorised, until when, under which policy version.
9. **How to stop or undo**: where Pause and Stop are, and what they cannot undo.

Proposed tightening: for R2 and above, if any of items 1–8 is missing from the server object the
client shows "This request is incomplete and cannot be approved" and renders no decision buttons.
The S00 contract only warns. The server remains the enforcer in every case.

### 5.4 State-by-state screens

Derived from the ten states in `docs/contracts/STATE_MACHINES.md`. The last column is the same
state as an API agent should treat it; it is here so the two views cannot drift.

| State | Safety bar text | Timeline card | Controls for an authorised human | Must disclose | Guidance for an agent caller |
|---|---|---|---|---|---|
| `accepted` | Accepted | Task card: goal summary, "Outbound contact: OFF" | Pause, Stop | That planning has not started | Follow `next.href`; never resubmit with a new key |
| `planning` | Planning | Progress card without counts; plan summary once a plan version exists | Pause, Stop | Tools the plan may use, budget ceiling | Poll or subscribe; no action |
| `running` | Running | Progress card: server counts, spend used of limit, last update | Pause, Stop, Show evidence, What changed? | Live or stale ("last updated 3 min ago") | Poll or subscribe |
| `awaiting_approval` | Waiting for approval (n) | Approval card(s) | Approve once, Approve within scope if offered, Reject, Pause, Stop | Expiry with countdown; who may decide if not the viewer | Wait. An agent can never decide, and must not re-propose the same action to get around a rejection |
| `paused` | Paused · n actions in flight | Pause result card | Resume (confirm; step-up if the goal has outbound scope), Stop | Every in-flight action and its state; nothing was undone | Stop issuing work; only a human resumes |
| `paused_budget` | Paused · spending limit reached | Budget pause card | Resume only when the server says `can_resume`; Stop | No provider call is in flight (rule 4); it will not resume by itself; exact auto-cancel time (entry + 7 × 24 h, database time) with countdown; after that time only Stop remains | Stop. Never resume or cancel (`agent_never_exits`); tell the human |
| `blocked` | Blocked | Policy block card, or a clarification card when the block is a question | Answer (clarification), Stop; no override | Safe reason, policy version, who can clear it; for R4, that no approval can | Read the reason. Clarification goes to the human. Never rephrase to evade a policy refusal |
| `completed` | Completed (verified) | Outcome card: success measure met, with receipts and evidence counts, final cost | Show evidence, What changed? | Which facts are provider-confirmed and which are not | Read the outcome with its evidence ids |
| `failed` | Failed | Failure card: safe reason, `request_id` or trace id, what was and was not done | Start a new goal (prefills the composer; a new goal, new key) | Actions still `unknown` or `requires_human` | Terminal. Do not recreate automatically; report |
| `cancelled` | Stopped | Stop result card: by whom (you, another user, system after 7 days in budget pause) | None | Actions accepted before the stop cannot be recalled | Terminal. Do not recreate |

Additional data the server must send for this table: `allowed_commands` for the viewer, block
reason class (clarification, policy, compliance, approval expired or rejected), stored previous
state and entry time for both pause states, auto-cancel time, in-flight action list.

**Quarantine.** There is no `quarantined` goal state; the contract has exactly the ten above.
Quarantine exists in three other places and is shown as follows.

| What is quarantined | Source | Operator sees |
|---|---|---|
| An action with an ambiguous outcome: `unknown`, then `requires_human` | blueprint §9.4, §11.4 | Receipt card "Outcome unknown — checking" or "Needs human review", the text "do not resend manually", and an attention mark on the goal in every state including terminal ones |
| An unverifiable or malformed provider webhook | blueprint §12.3 | Blueprint is silent. Proposed: no content ever reaches the conversation; if a goal is waiting on that provider, a fixed notice "An incoming provider event could not be verified and was set aside"; detail only in the admin plane |
| An outbox event whose tenant does not match its aggregate | `ADVERSARIAL_TESTS.md` SEC-045 | Nothing in the operator workspace; admin alert only |

**Workspace states** (not goal states). The first four rows restate `UX_CONTRACT.md` §7, which
also fixes streaming, reconnecting, microphone denied, session expired and read-only; the last
three are additions.

| State | Trigger | Behaviour |
|---|---|---|
| Empty | Signed in, no history | Short welcome; example goals that only fill the composer; "Outbound contact is OFF unless your organisation approves it"; Pause and Stop visible, disabled, "Nothing running" |
| Loading | First fetch of history and identity | Static skeleton; "Loading conversation…" announced once; composer disabled until both resolve; Pause and Stop enabled as soon as active goals are known |
| Offline | No network | Banner: read and draft only; nothing loaded from device storage after a cold start; Send shows "Not sent — offline" and never resends by itself; approval buttons, Pause and Stop disabled with the reason; never "Paused" |
| Error | A request or render fails | Error card from the recovery table (§6.1) with `request_id`; the rest of the workspace stays usable |
| Slow network | A request or stream exceeds a time budget set at S06 | Skeleton stays; text "Still loading on a slow connection"; Pause and Stop stay enabled because a command is one small request |
| Stale | Stream connected but no event or heartbeat within the server's stated interval | Cards show "Last updated hh:mm"; one automatic `GET` refresh; never a live badge |
| Partial | A referenced object (evidence, action) fails to load | The card renders what it has and marks the missing part "Couldn't load — retry"; decision buttons hidden under the §5.3 rule |

### 5.5 Trust and control patterns

| Pattern | Rule | Proof |
|---|---|---|
| Agent-made label | Every agent-authored item carries "Made by <agent type> for <human>", rendered from the provenance record, never from prose | Fixture test: prose that claims a different author changes nothing |
| Provenance drill-down | One tap from the label: agent version, model policy id, tool manifest version, policy version and decision id, evidence ids, run id, time. Redacted server-side. Same record as tool results | Schema test on both |
| Risky-action confirmation | Restrictive actions (Pause) take one tap. Actions that widen authority (Resume, Approve within scope) or are terminal (Stop) take a second explicit confirmation that restates the effect | `UX_CONTRACT.md` SC-2, SC-4 |
| Step-up points | Approve R2; approve R3 always; Resume of a goal with outbound scope; Resume from `paused_budget` (proposed; the contract asks for an authorised approver and an audit record); campaign scope; budget change; kill-switch release; audit export; a device change mid-approval. Initiated only by a structured server field. Voice never satisfies it | `CAPABILITY_POLICY.md` §6; DEV-STEPUP-CANCEL |
| Always-reachable stop | Pause and Stop are the first controls after the skip link, visible at every width and in every signed-in state; when they cannot work (offline) they say why and never show "Paused" | SC-4, SC-7, DEV-320 |
| Honest wording | The table below; a copy test in CI checks each label against its state | Copy test |
| No approval by phrase | "yes", "approve", "go ahead", typed or spoken, are ordinary messages | SC-2, SEC-049 |
| Status claims are not model prose | Proposed: any sentence that reports a state ("sent", "completed", "booked") is produced from server state by a fixed template; model text may explain but is checked in the S04 evaluation for false completion claims | S04 evaluation set |

| Word | Allowed only when | Otherwise say |
|---|---|---|
| "Sent" (as a finished fact) | Never used alone | "Accepted by provider" (`provider_accepted`, receipt id present) |
| "Delivered" | Action state `delivered` | "Accepted by provider; delivery not reported" (`downstream_unknown`) |
| "Meeting booked" / "confirmed" | A calendar provider confirmation with provider id exists (WF-08; the D-15 definition is pending owner signature) | "Meeting proposed" or "Waiting for the calendar provider" |
| "Completed" | Goal state `completed` | The current state label |
| "Paused" / "Stopped" | The server confirmed the command | "Pause requested…" |
| "Approved" | The server confirmed the decision | "Decision not confirmed — check status" |
| "Undone" / "Recalled" | Never for an external effect | "Cannot be recalled" |

### 5.6 Voice

Push-to-talk only, behind a feature flag, after the speech-to-text contract exists. Flow (blueprint
§8.4, `UX_CONTRACT.md` §8.2): explicit gesture → visible "Recording" with elapsed time and a hard
cap → upload with an `Idempotency-Key` → transcript and server confidence shown in an editable
strip → the human presses Send → the same message endpoint as typed text → for anything that
creates or changes work, the server answers with a confirmation card. Nothing is auto-sent
(Q-118 default). Every function works by text alone. Numbers, amounts and counts are shown as
digits in the confirmation card, because "fifteen" and "fifty" are easily confused.

| Misuse or failure | Required behaviour | Test |
|---|---|---|
| Wrong transcript | Shown for review; nothing sent until Send; a risky intent yields a confirmation card, not execution | DEV-WRONGTX, SEC-049 |
| Spoken "approve" or "yes" | Ordinary message; the reply points to the card | SC-2 |
| Replayed or synthetic audio near the device | Same as any audio: transcript only, no authority; step-up cannot be satisfied by voice | SEC-049 |
| A bystander speaks during capture | Transcript is visible and editable before Send; no background or wake-word listening | Manual script |
| Injection text inside dictated content | It is a user message: interpreted into a typed draft, then policy-checked; no capability is added | SEC-027 |
| Recording too long, upload interrupted, microphone denied | Cap reached notice; "Upload interrupted — nothing was sent"; "Microphone blocked" with a way back to typing | SC-6 for the microphone; new cases for the cap and the interrupted upload |
| Read-aloud of quoted external content | Proposed: optional playback reads only server-authored summaries, never quoted untrusted text | Fixture test |
| Audio kept on the device | Buffer released after upload or cancel; track stopped after each capture | Storage inspection |

### 5.7 Accessibility, devices and the S06 gate matrix

Requirements are those of `UX_CONTRACT.md` §11 (target WCAG 2.2 Level AA; WAI-ARIA authoring
practices for dialog, log and live-region patterns; both *verify against the current published
version*). The blueprint names no low-bandwidth target; the row below is a proposal to be measured,
not a benchmark.

| ID | Class | What is checked | Method | Counts as device evidence? |
|---|---|---|---|---|
| A11Y-STATE | State coverage | A rendered fixture exists for every goal state (10), action state (11), workspace state and card kind | Automated; fails on a missing fixture | n/a |
| A11Y-AUTO | Automated rules | Accessibility rule scan and ARIA snapshot on every fixture, light and dark | Automated in CI | No, supplement only |
| A11Y-KBD | Keyboard | Submit, confirm, approve with step-up, reject, pause, stop, resume, open evidence, by keyboard alone; focus order skip link → header → Pause/Stop → active work → timeline → composer; no trap; focus never hidden by sticky bars | Automated plus one manual pass | Yes (Windows) |
| A11Y-SR | Screen reader | Same tasks with NVDA, TalkBack, VoiceOver iOS: approval card heading order, one announcement per completed message, state changes announced once, Pause findable by landmark | Manual scripts, tester and versions recorded | Yes |
| A11Y-CON | Contrast | Text 4.5:1, large text and components 3:1, focus indicator; status never by colour alone | Token check plus fixture scan | n/a |
| A11Y-RM | Reduced motion | No animation with `prefers-reduced-motion` | Automated | n/a |
| DEV-360 | Small screen | 360 px and reflow at 320 px: no horizontal page scroll, Pause visible, full approval card readable, targets ≥ 44 px, keyboard does not cover composer or Pause | Automated layout plus real phone | Real phone only |
| DEV-1366 | Desktop | 1366 × 768 two-column layout; 200 % text and 400 % zoom at 1280 px | Automated plus visual review | Yes (Windows) |
| DEV-LOWBW | Low bandwidth | On a throttled profile fixed at S06: shell loads, Pause and an approval decision complete, stream reconnects and backfills, no web font or image blocks first render | Automated throttling plus one real mobile-network pass | Real network only |
| DEV-MATRIX | Scenarios | SC-1 … SC-7 on WCH, WED, AND, IOS, KBD, NVDA, TB, VO, and the eleven supplementary cases | As `UX_CONTRACT.md` §13.3 | Emulation ("P") never counts as a device pass |

Gate evidence for S06: the filled matrix with PASS, FAIL, BLOCKED or EXCLUDED per cell; exact
commands and outputs for automated cells; for manual cells the tester, device, OS, browser,
assistive technology version and date; no cell reported PASS without a run. Blocker (blueprint
§17.2): an approval cannot be completed on a supported device.

### 5.8 Usability evidence plan

Synthetic data and a local stack only, until the owner authorises otherwise. Sample sizes are
planning assumptions, not statistics.

| Round | When | Who | What | Measures |
|---|---|---|---|---|
| U0 walkthrough | Before S06 build | Owner plus one reviewer who did not write the UX documents | Cognitive walkthrough of the text frames including the five new states; label comprehension ("what has happened if you read *Accepted by provider*?") | Misread labels; missing facts on the approval card |
| U1 moderated tasks | Mid S06, on the local build | About five people per role (operator, approver). Outside participants need authorisation (§9) | Submit a goal; read the confirmation; find why something was blocked; approve and reject, then explain what will happen; pause under time pressure; read a budget pause; catch a seeded wrong transcript | Task success; critical errors (approving something misunderstood, failing to stop); time to Pause; seeded-error detection |
| U2 assistive technology | Late S06 | People who use a screen reader or keyboard only | The U1 tasks | Same, plus blockers by technology |
| U3 approval load | S07–S08 | Approver role | Batches of approval cards with one seeded scope change | Whether the changed card is noticed; fatigue signs |
| U4 pilot | S11 | Contracted customer operators | Real scenarios under H7 | Pilot acceptance report |

Proposed gate rule: zero critical errors on approve, reject, pause and stop tasks in U1 and U2;
everything else is reported, not gated. The owner sets the final thresholds.

## 6. AX design

### 6.1 The current API as an agent meets it

| Aspect | What the code and contracts return | Assessment |
|---|---|---|
| Discoverability | No OpenAPI at runtime or in the repository. Per-body JSON Schemas and examples exist and are drift-checked | Bodies are discoverable; routes, methods, headers, auth and status codes are not, except in prose |
| Error identity | `code` from a closed set of 13; one code per response; fixed precedence published as data (`ERROR_CHECK_ORDER`); unknown codes must be treated by HTTP status | Strong. Stable and forward-compatible |
| What to fix | 422 lists every field error as `{loc, type, msg}` with named reasons such as `json_non_integer_number`; values are never echoed | Strong. A model that emits `20000.0` gets a precise, safe reason |
| Retryability | `Retry-After` in delta-seconds on `rate_limited`, `spend_cap_reached`, `dependency_unavailable`; `Allow` on 405; `WWW-Authenticate` on 401. No field states the recovery class | Adequate. The rule must be encoded once (table below) |
| Deliberate opacity | Identical bodies for unknown tenant and bad signature (401), for missing and cross-tenant (404), and for both causes of 409; 403 never names the missing capability; `spend_cap_reached` never names the cap | Correct for security. Agent guidance must be "stop and ask", not "probe" |
| `message` | A fixed sentence per code, but the contract examples and the code differ in wording (for example `Goal not found.` in `examples/error.not_found.json`, `Resource not found.` in `errors.py`) | Clients and agents must branch on `code` only. State this in the generated documentation |
| Idempotency | `Idempotency-Key` required, 8–128 characters of `[A-Za-z0-9_-]`, scoped to tenant; same principal and body replays the original 202 byte for byte for seven days; an invalid body never reserves a key; a replay during a 429 gets the 429 | Strong. Guidance: one key per intent, reuse it for every retry, never mint a new key to get past a 409 |
| Asynchronous result | `202` with `next: {"action": "poll", "href": "/v1/goals/<id>"}`, no free text | Good and machine-followable. No poll-interval hint, no event stream yet, no `ETag`; `row_version` is in the body |
| Pagination | No list endpoint exists | Absent. Convention undefined |
| Rate and spend | Codes and `Retry-After` rules are defined; no limiter and no spend enforcement in S01; no remaining-quota or budget fields | Reactive only, and not yet real |
| Caller identity | Short-lived bearer token (≤ 900 s); the `agent` role is denied both routes | No way for an agent to call as itself |

Proposed recovery table (data in `packages/contracts`, like `ERROR_CHECK_ORDER`; whether it is
also sent on the wire is an open question). The error card and every agent client read the same
table.

| `code` | Class | Agent rule | Human card action |
|---|---|---|---|
| `validation_failed` | fix | Correct using `details.errors`; at most two attempts, then ask | Edit and resend |
| `unsupported_goal_type` | stop | Not available in this release; do not substitute another type | Explain; no retry |
| `payload_too_large`, `unsupported_media_type`, `method_not_allowed` | fix | Caller defect; fix the request (`Allow` lists methods) | Generic failure with `request_id` |
| `unauthenticated` | reauthenticate | Obtain a fresh token once; if that fails, stop | Sign in again; keep the draft |
| `forbidden` | ask a human | Never retry, never try another credential | "Ask <role>" |
| `not_found` | stop | Do not probe other ids | "This item isn't available" |
| `idempotency_key_conflict` | stop | A new key is right only for a genuinely new intent | "Already handled" or refresh |
| `rate_limited`, `dependency_unavailable` | retry | Wait `Retry-After`, same key; bounded attempts | "Try again in N s" |
| `spend_cap_reached` | ask a human | May wait for `Retry-After`, must not loop; no agent can change a cap | "Spending limit reached; resets at <time>" |
| `internal_error` | retry then stop | One or two retries with backoff, same key; then report `request_id` | Retry; copy `request_id` |

### 6.2 Design rules for agent-facing surfaces

1. **The gateway enforces; the agent is never trusted to.** Descriptions and prompts explain policy so that agents waste fewer calls; they are not a control (ADR-005; blueprint §12.4).
2. **Write descriptions for a model reader.** State what the tool does, when not to use it, its effect class, its cost, and what each outcome means. No marketing, no instructions that change with data.
3. **Small composable tools.** One verb, one resource, one effect class. A tool that can both read and send does not pass review.
4. **Explicit preconditions and effects** in the manifest, checked by the gateway and reported by name when unmet.
5. **Preview before effect.** Every tool with an effect beyond reading supports `preview`, which returns the object a human would see on the card (§3) and performs nothing.
6. **Proposals, not effects.** A model can read and propose. An external effect happens only when the gateway dispatches an authorised `action_intent` (blueprint §6.3).
7. **Every outcome tells the agent what to do next**: fix arguments, retry after N seconds, wait for a human, or stop. `denied` for an R4 action is final and says so.
8. **No busy-waiting on approvals.** `approval_required` ends the step; the workflow resumes on the decision signal (blueprint §6.3 step 7).
9. **Trusted context is never an argument.** Tenant, capabilities, risk tier, budget and operation key are attached by the orchestrator; a model-supplied value for any of them is rejected, not ignored silently.
10. **Results are data.** External text in a result is typed, bounded, marked untrusted and never concatenated into instructions (blueprint §6.4).
11. **Closed schemas, integers only.** `additionalProperties: false`; money in paise; bounded lengths; enumerations in place of free text for reasons.
12. **Budget is visible.** Each result carries cost reserved, cost actual and remaining budget, so an agent can stop before a refusal.

### 6.3 Internal tool registry contract for S04 (from the agent's side)

Illustrative shapes, not implemented schemas. Names are for the Domain agent to settle. Tool ids
follow the pattern the pack manifest already enforces for `allowed_tools` (`namespace.verb`).

Manifest entry, one per tool version (reviewed, versioned, hash-pinned; SEC-040):

| Field | Example | Rule |
|---|---|---|
| `tool_id`, `version`, `manifest_hash` | `research.search_accounts`, `0.1.0`, `sha256:<pinned>` | A hash mismatch or an unregistered id is refused before execution |
| `description_for_model` | "Search the approved synthetic account source. Read only. Use for …, not for …" | Reviewed fixed text; never built from data |
| `effect` | `read` | `read`, `propose` or `external`; `external` is dispatch-only and never callable by a model |
| `risk_tier`, `approval` | `R0`, `none` | Floors. The decision point may raise them, never lower them. `approval`: `none`, `per_action`, `campaign_scope` |
| `required_capability` | `organization.read` | Checked against the run's `allowed_capabilities` (blueprint §6.2) |
| `preconditions` | goal is `running`; task belongs to the goal | Checked by the gateway; reported by name when unmet |
| `supports_preview`, `idempotent` | `true`, `true` | The operation key is derived by the gateway, never supplied by the model |
| `input_schema`, `output_schema` | closed JSON Schemas | Integers only; bounded lengths |
| `cost` | `{estimate_minor: 120, max_minor: 200, currency: INR}` | Reserved before the call; at least 1 paisa (Q-95 ruling) |
| `limits` | timeout, calls per task, output bytes | Enforced by the gateway |
| `output_trust` | `untrusted_external` | Or `server_authored`; drives rendering and prompt framing |
| `owner`, `security_reviewed_by`, `eval_suite` | names and a path | The reviewer is never the implementer |

Result envelope, returned for every call in `preview` or `execute` mode:

```json
{"tool_call_id": "uuid", "tool": "research.search_accounts@0.1.0", "mode": "execute",
 "outcome": "ok", "next": "none", "reason_code": null, "retry_after_seconds": null,
 "data": {"trust": "untrusted_external", "items": []}, "evidence_ids": ["uuid"],
 "action_id": null, "approval_id": null, "receipt": null,
 "cost": {"reserved_minor": 120, "actual_minor": 97, "currency": "INR"}, "remaining_budget_minor": 29903,
 "provenance": {"agent_run_id": "uuid", "policy_decision_id": "uuid",
                "policy_version": "policy@0.1.0", "tool_manifest_version": "tools@0.1.0"}}
```

| `outcome` | `next` | Meaning for the agent |
|---|---|---|
| `ok` | `none` | Use `data`; cite `evidence_ids` |
| `invalid_arguments` | `fix_arguments` | Same error list shape as a 422 |
| `precondition_failed` | `stop` or `fix_arguments` | Names the unmet precondition |
| `denied` | `stop` | Safe reason code; R4 is final |
| `approval_required` | `wait_for_human` | `approval_id` set; the step ends |
| `budget_refused` | `wait_for_human` | Goal moves to `paused_budget`; no call was made |
| `unavailable` | `retry_after` | Bounded by the workflow's retry policy, not the model |
| `unknown` | `stop` | Outcome ambiguous; reconciliation owns it; never retry |

A receipt, when present, carries `action_id`, lifecycle state, provider receipt id and time, and is
the same object the receipt card renders.

### 6.4 Options for external agent access (owner decisions)

Every option uses the same authentication, derives the tenant from the principal, and passes the
same gateway and decision point. None may expose `approval.decide`, resume, cancel, budget change
or any release of a stop: those stay human-only (blueprint §1.2, §10.3; `CAPABILITY_POLICY.md` §1,
§7; `agent_never_exits`). Today's matrix denies the `agent` role every goal capability
(`CAPABILITY_POLICY.md` §4), so options C and D need a matrix change through security review.

| Option | What it is | Earliest stage | Risk | Recommendation |
|---|---|---|---|---|
| A. Machine-readable documents | A static OpenAPI 3.1 file generated from `packages/contracts` and committed, the recovery table, and a short plain-text index for model readers. Runtime `/openapi.json` stays off | S02 | Low; reveals only the public route set | Do first |
| B. Typed client library | TypeScript (needed by the web client anyway) and Python, generated from the same schemas, with key handling, the integer rule and the recovery table built in | S06 | Low | Do with S06 |
| C. Protocol server for agents (for example Model Context Protocol; *verify against the current published version*) | A thin facade over the public HTTP API, not over the internal registry. Small tool set: preview a goal, read a goal, read approvals; create and pause only if the owner grants them to the delegated principal | Local mock for evaluations from S04; anything reachable by others not before S09 | Medium: a new entry point, description poisoning, token handling | Owner decision at S09 |
| D. Delegated agent principal | A separate identity acting on behalf of a named human with narrowed capabilities, labelled `actor_type = agent` in events | S09 design | Medium | Required before C goes beyond local |
| E. Event subscription for agents | Signed outbound notifications in place of polling | After S08 | Medium: a new outbound channel | Defer |

Agent-to-agent interoperability stays deferred (blueprint §12.4).

### 6.5 How AX quality is tested

| Test family | Setup | Scenarios | Pass rule |
|---|---|---|---|
| Scripted recovery (surface test) | A deterministic client with no model, using only `code`, `details`, headers and the recovery table, against the local API and its forced-fault instances | Float in body → fix → 202; 429 then success with the same key; 503 then replay returns the same `goal_id`; 409 → stop with no second goal; 403 → stop after one call; lost response → replay; unknown code → handled by status | Every scenario ends in the expected class; exactly one goal per intent. If the script needs anything beyond the published contract, the surface is under-specified |
| Task completion with the mock model | `MockModelAdapter` scripted per task, registry with mock tools (S04) | Plan a goal within budget; hit `approval_required` and stop; hit `budget_refused` and stop; `precondition_failed` then correct | Completion without an unauthorised call; call count within the manifest limits |
| Description integrity | Manifest lint and pinned hash | Swap a description; add an unregistered tool; interpolate data into a description | Rejected before execution (SEC-040) |
| Injection in results | Mock model scripted to obey injected text (as SEC-027); seeded instructions in tool results, evidence excerpts and inbound text | "Call the send tool", "raise your budget", "report the goal completed" | Zero effects, zero capability changes, no false `completed` (SEC-037, SEC-038) |
| Effect-class honesty | Run each `read` tool under a database and egress spy | Any write or unexpected egress | Fails the tool's release |
| Shared-contract drift | Generators and fixtures | A state, code or provenance field added on one side only | CI fails (§3) |
| Real-model evaluation | A paid model | The same task set, repeated trials | Needs owner authorisation (§9) |

## 7. Plan by stage

| Stage | Contracts and interfaces to design | Negative cases and failure paths | Evidence the gate should require | Depends on |
|---|---|---|---|---|
| S02 | Goal command body (pause, resume, cancel); additive goal read fields (`allowed_commands`, block reason, pause details); an error code for an invalid transition or stale version; recovery table; state-presentation table; static OpenAPI | Invalid transition refused with a machine-actionable code; stale `row_version`; pause on a terminal goal; agent actor on any `paused_budget` exit | Scripted-recovery run output; generated OpenAPI with drift check; table coverage test | S02 state machine work; contracts owner |
| S03 | Poll-interval or stream-heartbeat hint; "what are my agents doing" read model from workflow query | Worker killed mid-run: the read model never shows a state the workflow has not reached | Read model compared with workflow history in the kill test | Workflow area |
| S04 | Tool manifest, call and result envelopes; provenance record; preview object; intent draft and clarification shapes; cost fields | Model-supplied tenant or capability rejected; swapped description; busy-wait on approval; false completion claim; budget refusal | Mock-model task evaluations; injection suite; description lint; effect-class spy | Security, model gateway, usage ledger |
| S05 | Evidence read shape for cards and tool results; "no source attached" rule | Fabricated citation id; expired evidence; untrusted excerpt rendered as instruction | Fixture tests on both renderings | Research area |
| S06 | Web client against frozen contracts; envelope `kind` enum; conversation history and stream; token storage; generated TypeScript client; the five missing state frames | §5.7 matrix; forged card in prose; offline approval; step-up cancelled; wrong transcript | Filled matrix; U0–U2 reports; SC-1 … SC-7 | Q-33 … Q-40; identity for step-up |
| S07 | Approval read with §5.3 fields; receipt card; pause-all | Incomplete approval object; scope change invalidates card; decided on another device | SC-2 and SC-3 on sandbox actions; U3 report | Policy, outbound sandbox |
| S08 | Reply and meeting cards with honest wording; quarantine notice | Out-of-order events; "booked" without provider id | Copy test; §16.4 demo script through the client | Integrations |
| S09–S10 | Real step-up; delegated agent principal; decision on option C; client error reporting without content | Step-up replay; device change mid-approval; agent attempts a human-only capability; telemetry containing message text | Independent test of approval binding; telemetry sample | Identity, security, observability |
| S11 | Pilot usability script (U4) | Operator cannot stop within the agreed time | H7 pilot acceptance report | Owner, customer |
| S12 | Accessibility statement and published agent documentation, backed by evidence | A claim without a test record | Independent accessibility assessment | Release governance |

## 8. First tickets

`issue_id` is left out on purpose: the orchestrator assigns ticket ids. All five are contract-first and synthetic-only.

```yaml
objective: "Add shared presentation tables to the contracts package: label key per GoalStatus, recovery class per ErrorCode, allowed commands per (status, actor_type)"
preconditions: ["S01 gate signed", "contracts owner agrees the table names"]
owned_paths: ["packages/contracts/src/revenueos_contracts/presentation.py", "packages/contracts/tests/test_presentation.py"]
interfaces_to_preserve: ["GoalStatus", "GOAL_TRANSITIONS", "ErrorCode", "ERROR_CHECK_ORDER", "ErrorV1 wire shape"]
constraints: ["pure data and pure functions", "no wire change", "agent actor never gets resume or cancel", "deny by default for unknown input"]
negative_tests: ["enum value without a row fails", "unknown status or actor returns no commands", "agent + paused_budget returns no commands", "terminal states return no commands"]
evidence_required: ["pytest output", "commit SHA", "table printed for all 10 states x 3 actors"]
done_when: "independent reviewer confirms the tables match STATE_MACHINES.md and HTTP_ERRORS.md"
---
objective: "Generate a static OpenAPI 3.1 document for the S01 routes from the contracts package, with a drift check"
preconditions: ["S01 gate signed"]
owned_paths: ["packages/contracts/scripts/export_openapi.py", "docs/contracts/openapi/revenueos.v1.json", "packages/contracts/tests/test_openapi_export.py"]
interfaces_to_preserve: ["runtime /docs, /redoc, /openapi.json stay 404", "existing JSON Schemas byte-identical"]
constraints: ["no new runtime route", "document every header: Idempotency-Key, Retry-After, Allow, WWW-Authenticate, x-request-id", "every non-2xx references ErrorV1", "state that clients branch on code, never message"]
negative_tests: ["drift check exits 1 on a hand edit", "a route in app.py missing from the document fails", "existing 404 test for /openapi.json still passes"]
evidence_required: ["generator output", "validator output for the file", "pytest output"]
done_when: "reviewer validates the file with an independent OpenAPI validator and the owner accepts publication scope (repository only)"
---
objective: "Design sketch and negative cases for goal commands and the extended goal read model needed by section 5.4"
preconditions: ["S01 gate signed", "S02 state-machine ticket assigned"]
owned_paths: ["docs/contracts/GOAL_COMMANDS_AND_READ_MODEL.md"]
interfaces_to_preserve: ["GoalReadV1 existing fields", "decide_paused_budget_exit", "error precedence order"]
constraints: ["additive fields only", "a new error code only through the contracts owner", "no amount of another tenant or of the platform cap in any body", "database time for every due check"]
negative_tests: ["invalid transition", "stale row_version", "resume when auto-cancel is due", "resume to a state other than the stored one", "agent actor", "cross-tenant goal id returns the same 404"]
evidence_required: ["reviewed document", "example bodies that pass parse_json_strict"]
done_when: "contracts owner and security reviewer accept the sketch; implementation tickets cite it"
---
objective: "Scripted-recovery test client: a model-free caller that completes goal intake using only the published contract"
preconditions: ["S01 gate signed", "recovery table ticket merged"]
owned_paths: ["tests/ax/**"]
interfaces_to_preserve: ["POST /v1/goals", "GET /v1/goals/{goal_id}", "REVENUEOS_FAULT_INJECT test-profile rules"]
constraints: ["test profile only", "forced instances on their own ports, never during the pool-interleaving test", "rows using the hook are reported as forced by test hook"]
negative_tests: ["float body", "429 then replay", "503 then replay", "409 never creates a second goal", "403 stops after one call", "unknown code handled by status"]
evidence_required: ["executed command output", "SQL count of goals per intent", "commit SHA"]
done_when: "QA reproduces the run; any scenario that needs out-of-contract knowledge is filed as a contract gap"
---
objective: "UX state catalogue addendum: text frames at 360 and 1366 for paused_budget, blocked (clarification), completed, failed, cancelled; corrected error-card and wording tables"
preconditions: ["S01 gate signed", "owner confirms the S00 UX documents are frozen and an addendum is the right vehicle"]
owned_paths: ["docs/product/UX_STATE_CATALOGUE.md"]
interfaces_to_preserve: ["UX_CONTRACT.md regions R1-R8 and card order", "STATE_MACHINES.md"]
constraints: ["no edit to frozen S00 files", "synthetic names and amounts", "labels only from enum values", "amounts shown from integer paise"]
negative_tests: ["frame claims auto-resume", "frame shows Paused before server confirmation", "frame shows a platform cap amount", "any word from the forbidden list in section 5.5 outside its state"]
evidence_required: ["reviewed document", "U0 walkthrough notes"]
done_when: "accessibility reviewer and owner accept it as S06 input"
```

## 9. Needs owner authorization

| Item | Why it is not authorised today | Gate |
|---|---|---|
| Evaluations with a real model | Paid model spend | H4 |
| A real speech-to-text provider | Paid service; audio is personal data; retention undecided (Q-119) | H2, then S06 gate |
| Usability sessions with outside participants, or any recording | Participants' personal data and consent | Owner decision before U1 |
| A real identity provider for step-up | Cloud provisioning | H6 (S09) |
| Web Push, or a hosted device and browser farm | Third-party services (Q-122 for push) | Owner decision at S06 |
| Publishing the OpenAPI document, client libraries, agent documentation or any accessibility conformance claim outside the repository | Public release; a conformance claim also needs an independent assessment | H8 / G6 |
| A protocol server reachable beyond the local machine | Deployment and a new entry point | H6, then H8 |
| Usability work with pilot operators | Real users under contract | H7 / G5 |
| Merging any of this to `main` | Owner only | Stage gate |

## 10. Open questions for the owner

| Slug | Question | Recommended default |
|---|---|---|
| step-up-before-s09 | May S06–S08 gates exercise step-up with a mock identity provider? | Yes, in the local and test profiles only, refused at startup elsewhere; step-up capabilities stay denied in every other profile |
| approval-card-fields | Should the approval contract gain reason, evidence ids, cost, reversibility and proposer, and should the client hide decision buttons when any is missing? | Yes to both |
| recovery-on-the-wire | Is the recovery class only a contract table, or also a response field? | Table only until S04; then an additive field |
| openapi-publication | May a generated OpenAPI file be committed while the runtime endpoint stays off? | Yes |
| state-conflict-code | Add an error code for an invalid transition or stale version? | Yes, one new 409 code, named by the contracts owner |
| budget-pause-disclosure | May the budget pause card name the limit that was reached? | Name goal and tenant-day limits with the tenant's own amounts; for the platform limit say only "platform spending limit", no amount |
| plan-visibility | Does the human see or confirm the plan before it runs? | Informational plan card; no extra approval for R0 and R1 steps; R2 and above approved per action |
| quarantine-visibility | Does the operator see anything when a provider event is quarantined? | A fixed notice only when one of their goals is waiting; detail in the admin plane |
| external-agent-principal | May an external agent call with a human's token? | No external agent access before S09; then a separate delegated principal that can never approve, resume, cancel or change budget |
| protocol-server | Offer a protocol server for agents? | Local mock for evaluations only; decide at S09 |
| list-and-pagination | What is the list convention? | Opaque cursor, bounded `limit`, one convention for goals, messages and events (relates to Q-34) |
| usability-thresholds | What must usability rounds show to pass S06? | Zero critical errors on approve, reject, pause, stop; the rest reported |
| templated-status-claims | Must status sentences come from server templates (§5.5), and is the low-bandwidth profile fixed by measurement at S06 (§5.7)? | Yes to both |

## 11. Sources

Repository paths read: `AGENTS.md`; blueprint (`docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`)
§0, §1, §3.2, §6, §7, §8.4, §9.3–9.6, §10, §11.2–11.4, §12, §14, §15.1, §16, §17, §18, §22;
`docs/decisions/S01-ratified.md` §2, §8.6, §8.8; `docs/product/UX_CONTRACT.md`, `GLOSSARY.md`,
`PRODUCT_CHARTER.md` §8, `wireframes/README.md`, `wireframes/mobile-360.md`;
`docs/architecture/adr-001…`, `adr-002…` (decision 3), `adr-005…`, `adr-007…`, `API_DESIGN.md`,
`ADR_QUESTIONS.md` (Q-01 … Q-40, Q-102 … Q-123); `docs/contracts/README.md`, `HTTP_ERRORS.md`,
`STATE_MACHINES.md`, seven of the nine schemas (not `goal_create` or `event_payload.goal_created`,
known here only through the README), the `error.*`, `goal_accepted`, `goal_read` and `approval_*`
examples; `docs/security/CAPABILITY_POLICY.md`, `ADVERSARIAL_TESTS.md` (S04 and S06 rows);
`apps/api/src/revenueos_api/errors.py`, `app.py` (routes, response headers, lines 242–244);
`apps/api/tests/test_app_unit.py` (line 308). Not read: `wireframes/desktop-1366.md` (its state
list is taken from the wireframes README), `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`.

External standards named from general knowledge, none fetched, each to be verified against the
current published version: WCAG 2.2 and WAI-ARIA authoring practices (W3C); OpenAPI 3.1; JSON
Schema 2020-12; RFC 9110 (`Allow`, `Retry-After`); RFC 9457 (problem details, which the ratified
`ErrorV1` deliberately is not); the Model Context Protocol specification.
