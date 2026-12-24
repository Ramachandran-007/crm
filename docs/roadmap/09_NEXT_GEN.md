# Revenue OS: Next-Generation Capabilities and the Seams That Keep Them Cheap

**Date:** 2026-12-24
**Status:** PROPOSAL - design only, not ratified, not implemented
**Author:** Next-generation design agent (roadmap fan-out). **Reviewers needed:** architecture, security, owner.

Nothing in this file is built, tested or approved. It promises no outcome and no market effect. It lists
what could be built after the planned stages, how each item would be verified, and what the S02..S06
designs should leave open so that those items do not need a rewrite.

---

## 1. Scope

**Covers:** candidate capabilities beyond the twelve planned sprints (blueprint §16.2), a verdict for
each (build into the plan, keep the door open, or decline), the design seams to shape now, a horizon
view, and the gate that must cover each irreversible exposure.

**Rests on:** blueprint §0 (non-negotiable contract), §2 (kernel and packs), §6 (agent runtime), §9.3
(event envelope), §11.2..§11.4 (controls, risk tiers), §12.4 (MCP boundary), §14 (evaluation and cost),
§16.1 (G0..G7), §16.5 (H0..H8), §20.2 (pack readiness), §22 (OPEN-01..12), §24 (target state);
`docs/product/PRODUCT_CHARTER.md`; `docs/architecture/adr-007-ai-execution-model-port.md`.

**Does not cover:** the detailed design of S02..S12 (sibling roadmap files own that), security test
lists, UX, SEO or pricing strategy. Recommendations in §7 are inputs for the architecture agent.

**Decision rule used throughout.** A candidate is declined or redesigned if it weakens any of:
blueprint §0.2/§0.3, the policy/tool gateway (ADR-005), tenant isolation (ADR-006, §11.2 item 14),
or the human gates (§16.5). Novelty is never a reason to relax one of these.

## 2. Current state (what S00/S01 already give this area)

| Asset | Where | Why it matters for later options |
|---|---|---|
| Versioned, closed event envelope with a payload registry | `packages/contracts/src/revenueos_contracts/events.py`; `docs/contracts/schemas/event_envelope.v1.json`; `docs/contracts/README.md` §3..§5 | Every later capability emits events. `actor_type` is `human`/`agent`/`system`; there is no delegation field yet. |
| Compatibility rules (additive vs breaking; loosening a security constraint is never a plain version bump) | `docs/contracts/README.md` §3 | The rule that makes "keep the door open" enforceable. |
| RFC 8785 canonical JSON and SHA-256 fingerprints | `packages/contracts/src/revenueos_contracts/jcs.py`, `hashing.py` | Reusable for tool-manifest pinning, approval hashes and signed receipts. |
| Tenant-scoped PostgreSQL with forced RLS and a startup role guard | `packages/persistence/src/revenueos_persistence/migrations/versions/0001_a07_tenant_tables_rls.py`, `roles.py`; `docs/architecture/A07_RLS_DESIGN.md` | The isolation pattern every new store must copy. |
| Model port decision: mock by default, SDK only inside an adapter | `docs/architecture/adr-007-ai-execution-model-port.md` (status Proposed) | Private-model and provider-swap options depend on this port. Its exact interface is deferred to S04. |
| Gateway decision: no model-to-SQL, every effect through the PDP | `docs/architecture/adr-005-policy-tool-gateway.md` (status Proposed) | The boundary that MCP, A2A and voice must sit behind. Not implemented in S01. |
| Capability matrix, risk tiers, permission intersection | `docs/security/CAPABILITY_POLICY.md` §3..§8; `docs/security/THREAT_MODEL.md` §4.3 | Agents cannot hold `approval.decide`, `policy.change`, `model.release`. `on_behalf_of` is required on decisions. |
| Industry pack manifest contract | `packages/contracts/src/revenueos_contracts/industry_pack.py`; `docs/contracts/schemas/industry_pack_manifest.v1.json` | The pack mechanism exists as a schema only. `GoalType` and `PackEntity` are kernel enums holding the first pack's vocabulary (`goals.py` line 65, `industry_pack.py` line 28). |
| Hard spend caps, reserve-then-reconcile, `paused_budget` | `docs/decisions/S01-ratified.md` §8, §8.4, §8.5; `packages/contracts/src/revenueos_contracts/spend_caps.py` | Long-running goals and fan-out inherit a fail-closed budget. Enforcement ships at S04. |
| Definition of a verified qualified meeting (pending signature) | `docs/decisions/S01-ratified.md` §3 (D-15); charter §6.1 | The first outcome definition. Outcome-based verification builds on it. |

Not present anywhere in the repository (verified by search of `docs/`, `packages/`, `apps/`): an agent
runtime, a model adapter, a tool registry, a PDP, a retrieval index, an evaluation harness, a voice
path, any MCP or A2A code. The blueprint defers A2A "until genuine independently operated agents need
it" (§12.4) and allows MCP only "via approved/sandboxed adapter, behind tool gateway" (§4).

## 3. State of the field on 2026-12-24

**Verification limit.** Web search worked; direct page fetches of `modelcontextprotocol.io`,
`a2a-protocol.org` and `genai.owasp.org` were refused by this session's network allowlist. Every row
below therefore rests on search-engine summaries of the cited pages, not on a reading of the primary
text. Treat each as **reported, not verified**, and recheck before any design depends on it.

| Topic | Shipping today (reported) | Announced, draft or unsettled | Source |
|---|---|---|---|
| Tool protocol (MCP) | Stable revision dated 2026-07-28: stateless core (handshake and session header removed), authorization hardening (issuer validation per RFC 9207), a Tasks extension for long-running calls | Roots, Sampling and Logging deprecated with a 12-month window; next revisions reported for 2027. The protocol is still changing under its users. | [S1] [S2] [S3] |
| Agent-to-agent protocol (A2A) | v1.0 reported released March 2026 under Linux Foundation governance; Agent Cards can be signed (JWS over RFC 8785 canonical JSON) | A signature proves the card was not altered; it does not establish that the agent should be trusted. A 1.1 candidate is reported but unconfirmed. | [S4] [S5] [S6] |
| Agent identity and delegation | Nothing ratified | NIST NCCoE concept paper (Feb 2026) is directional; IETF WIMSE "AIMS" is a working-group draft (-01, Nov 2026); several OAuth agent drafts are individual submissions | [S7] [S8] [S9] [S10] |
| Agent payments (AP2) | Not a ratified standard | Mandates expressed as verifiable credentials; contributed to the FIDO Alliance; an IETF draft says implementers must pin the AP2 version | [S11] [S12] [S13] |
| Real-time voice | Vendor speech-to-speech APIs with function calling and SIP telephony are generally available | India: TRAI's TCCCPR Third Amendment (notified 2026-09-18) covers automated and artificial-voice calls; commencement of the automated-call provision is reported deferred. Needs legal reading of the gazette text. | [S14] [S15] [S16] |
| Multi-agent systems | Orchestrator-with-tools patterns are common | A peer-reviewed study of 1,600+ traces found multi-agent gains over single-agent baselines are often minimal and catalogued 14 failure modes | [S17] |
| Long-term agent memory | Widely offered by frameworks | Preprints show persistent memory poisoning through ordinary ingestion, argue prompt-injection defences do not cover it, and recommend provenance at storage time | [S18] [S19] [S20] |
| Outcome-based pricing | Per-resolution pricing ships in customer-support products | Who measures the outcome and how disputes are settled is unsettled; adoption is a minority | [S21] [S22] [S23] |
| Private and open-weight models | Self-hosting is in use in regulated sectors | Self-hosted deployments may lack provider indemnities; no verified data here on tool-calling reliability versus hosted models | [S24] |
| Durable agent execution | A vendor integration of the Agents SDK with Temporal is reported generally available (March 2026) | MCP servers run outside the workflow's durability guarantees | [S25] |
| Agentic security guidance | OWASP Top 10 for Agentic Applications (Dec 2025), including goal hijack, memory corruption, rogue agents | Exact entry titles not verified (primary page unreachable) | [S26] |

What this means for the design: the protocols are real but moving, identity standards are drafts, and
the two areas with the most hype (multi-agent swarms, freeform memory) are also the two with the
clearest published failure evidence. The blueprint's existing restrictions line up with that evidence.

## 4. Gaps and risks, ranked

| # | Gap or risk | Why it ranks here | Where addressed |
|---|---|---|---|
| 1 | The kernel hard-codes the first pack's vocabulary (`GoalType`, `PackEntity` enums). Stored events will carry it forever. | A second pack would need kernel changes, which blueprint §5 ADR-008 forbids ("never hard-code new vertical in shared kernel"). Cheapest to shape before S02 consumers are written. | §7 seam A, ticket 2 |
| 2 | No delegation field in the event envelope, though the threat model requires `on_behalf_of` on every agent action. | Once agent events exist (S04), adding attribution later means a second event version for every agent event type. | §7 seam A, ticket 1 |
| 3 | The envelope is closed (`additionalProperties: false`) while blueprint §9.3 says consumers ignore unknown additive fields. Already open as Q-51 in `docs/architecture/ADR_QUESTIONS.md`. | Decides whether any later additive change is cheap or a coordinated migration. | §7 seam A |
| 4 | The model port interface is undefined (ADR-007 item 1 defers it to S04). | If it is shaped around one vendor's request/response, private models, fallback policy and audio sessions each need a rewrite. | §7 seam B, ticket 3 |
| 5 | No tool-manifest contract. | MCP-origin tools, description pinning and drift denial must be in the first registry design or they arrive as exceptions. | §7 seam C, ticket 4 |
| 6 | No write-path contract for durable knowledge or memory. | Published poisoning attacks target exactly the unstructured write path. | §7 seam E, ticket 5 |
| 7 | Grants are described (blueprint §11.3) but have no contract with scope, limits and expiry. | Long-running and standing goals depend on expiring grants; without the object, "approve within scope" becomes permanent by accident. | §7 seam D |
| 8 | Pressure to add capabilities before their gate. | Each irreversible exposure in §10 is commercially attractive. | §10, §12 |

## 5. Candidate capabilities and verdicts

Verdict key: **PLAN** = belongs inside the twelve stages. **DOOR** = do not build; shape the seam only.
**DECLINE** = not offered; reopening needs an ADR, a security review and an owner decision.

| ID | Candidate | Verdict | Earliest responsible start |
|---|---|---|---|
| NG-01 | Multi-agent planning with specialists as tools | PLAN (already S04); peer swarm DECLINE | S04 |
| NG-02 | Long-running goals with human checkpoints | PLAN; standing/recurring goals DOOR | S03 / G7 |
| NG-03 | Consuming external tools through MCP | DOOR | Design S04; first third-party server G7 |
| NG-04 | Exposing capabilities to external agents (MCP server or A2A) | DOOR (read-only first) | G7 |
| NG-05 | Agent-to-agent negotiation, commitments or payments | DECLINE | none |
| NG-06 | Tenant-scoped outcome memory; freeform memory; cross-tenant learning | PLAN / REDESIGN / DECLINE | S05 |
| NG-07 | Evaluation-driven improvement behind a release gate | PLAN (gated); online self-modification DECLINE | S05 harness; candidates G7 |
| NG-08 | Real-time voice: operator side; phone calls to customers | DOOR / DECLINE until OPEN-11 | After S06 / none |
| NG-09 | Industry packs beyond the first | PLAN for the mechanism; second pack G7; regulated packs DECLINE by flag | S12 guidelines |
| NG-10 | Outcome verification; outcome-based pricing | PLAN / DOOR | S08 / G6+ |
| NG-11 | Private, dedicated or on-device models | DOOR | S04 port; operation G7 |
| NG-12 | Agent identity, delegation and attestation | PLAN internally; external standards DOOR | S04 |
| NG-13 | Browser or computer-use automation of third-party sites | DECLINE | none |
| NG-14 | Proactive goals and automatic widening of autonomy | REDESIGN as human-decided proposals | S08+ |

### NG-01 Multi-agent planning with specialists as tools
- **Problem:** one goal needs research, qualification and drafting skills that a single prompt handles poorly.
- **Needs:** typed task DAG, per-specialist manifests, fan-out limits (`max_parallel_tasks`, `max_tasks_per_goal`, token and runtime budgets; blueprint §6.1), one accountable orchestrator.
- **Preconditions:** gateway and budget reservation live (S04); planning eval set with allowed and forbidden DAGs (§14.1).
- **Measure:** on the same golden goals, compare a single planner against planner-plus-specialists on plan validity, forbidden-tool attempts (must be 0) and cost in paise. Add a specialist only where the measured result is better. The published evidence [S17] is the reason to demand this comparison.
- **Main failure:** coordination errors and cost growth with no quality gain.
- **Verdict:** PLAN for specialists-as-tools. DECLINE peer-to-peer handoffs with independent tool access (§0.3 "not a swarm").

### NG-02 Long-running autonomous goals with human checkpoints
- **Problem:** a campaign runs for weeks; the operator should not babysit it and must not lose control of it.
- **Needs:** durable workflows (S03), a checkpoint state that waits on a signal with a timeout, grants with expiry (§7 seam D), budget windows (already ruled, S01-ratified §8.4).
- **Preconditions:** timeout at a checkpoint must resolve to *pause*, never to *proceed*; kill switch tested (§11.2 item 12).
- **Measure:** failure-injection proof that an expired grant, a revoked role or a missed checkpoint stops new external actions; stop-drill time from command to last dispatched action.
- **Main failure:** approval fatigue (humans approve without reading) and stale authority.
- **Verdict:** PLAN for bounded goals. DOOR for standing goals ("keep doing this every month"): model them later as a schedule that creates bounded child goals, each with its own budget and idempotency key, never as one workflow that lives forever.

### NG-03 Consuming external capabilities through MCP
- **Problem:** tenants use systems the platform has no adapter for.
- **Needs:** a tool-manifest entry with origin, schema hash and description hash (§7 seam C); per-server credentials and egress rules; results treated as quoted evidence.
- **Preconditions:** security review per server (§12.4); injection and tool-poisoning suite green (§11.4); H2 sign-off; `integration.connect` is R3 with step-up, so not before S09.
- **Measure:** a manifest whose description or schema changes after pinning is denied before execution; zero unauthorized effects in the poisoning suite.
- **Main failure:** a trusted server changes its tool behaviour after approval; protocol churn (three features deprecated in the 2026-07-28 revision, reported [S2]).
- **Verdict:** DOOR. Shape the registry at S04; connect no third-party server before G7.

### NG-04 Exposing capabilities to external agents
- **Problem:** a customer's own assistant wants to ask "what are my agents doing" or submit a goal.
- **Needs:** an external-agent principal class, a channel attribute in PDP input, the existing typed commands (`POST /v1/goals` with idempotency) as the only entry.
- **Preconditions:** production identity (S09); R0 read-only first; `approval.decide` is never reachable from an agent channel (THREAT_MODEL §4.3); per-tenant opt-in under G7.
- **Measure:** a test that every approval and policy capability returns deny for the external-agent principal regardless of claimed role; audit shows channel and delegation chain.
- **Main failure:** the external agent becomes a way around the authenticated approval card. A signed Agent Card does not make the caller trustworthy [S6].
- **Verdict:** DOOR. Blueprint §12.4 already defers A2A.

### NG-05 Agent-to-agent negotiation, commitments or payments
- **Problem:** buyers may deploy purchasing agents that expect to negotiate with a seller's agent.
- **Verdict:** DECLINE. Blueprint §0.3 excludes autonomous contract signing, price exceptions and payment authorization, and §11.3 puts them at R3/R4. The payment protocol is still evolving [S13]. The only compatible form is draft-only output for a human to act on, which NG-01 already covers.

### NG-06 Memory and learning from outcomes
- **(a) Tenant-scoped outcome memory. PLAN, S05 onward.** Typed knowledge items with source evidence, origin channel, capture time, expiry and trust (blueprint §6.4), written only by domain services. Measure: erasure propagates to every derived item (PRIVACY_DATA_MAP "no orphan embeddings"); cross-tenant retrieval fuzz returns nothing.
- **(b) Freeform memory written by the model. REDESIGN.** The threat model says "no freeform durable memory writes by model" (§7). Replace with *learned-preference proposals*: the agent proposes a typed change (for example a rubric weight), a human accepts it, and it becomes a new signed pack or policy version.
- **(c) Cross-tenant learning** (shared embeddings, fine-tuning or prompts derived from tenant data). **DECLINE.** It breaks §11.2 item 14 and cannot be undone once a model has been trained. Platform-level knowledge may come only from data that never belonged to a tenant.
- **Main failure:** poisoned content stored once and retrieved forever [S18] [S19].

### NG-07 Evaluation-driven improvement
- **Problem:** prompts and rubrics should improve from evidence, not from intuition.
- **Needs:** the §14.2 harness (dataset hash, evaluator version, variance); a release record binding agent version, model, prompt revision and tool manifest to an eval report hash.
- **Preconditions:** a blind held-out set the candidate generator cannot read; promotion requires `model.release` (R3, step-up, dual control; CAPABILITY_POLICY §6) and H4.
- **Measure:** a negative test that an unreleased candidate cannot serve a production run; regression report with no critical degradation (§14.1).
- **Main failure:** candidates overfit the evaluation set, or a model judges its own work.
- **Verdict:** PLAN the gated pipeline. DECLINE any path where production behaviour changes without a release record (§0.3, §6.5).

### NG-08 Real-time voice agents
- **(a) Operator-side low-latency voice. DOOR.** Blueprint §1.3 makes it a later feature flag after cost, privacy and device tests. It must still end in the same typed intent, with a confirmed transcript for R1+.
- **(b) Agents placing or answering phone calls with customers. DECLINE until OPEN-11 is resolved.** A call cannot be recalled. It would need its own H5-type activation, recording-consent review (§11.5) and a legal reading of the current TRAI rules [S15].
- **Measure (a):** synthetic wrong-transcript cases never trigger a sensitive effect (§11.4); latency and cost measured, not assumed.

### NG-09 Industry packs
- **Problem:** a second sector needs different goal types, rubrics and policies.
- **Needs:** kernel validation against the pinned pack manifest, not against a kernel enum (§7 seam A); signed pack releases; a per-pack eval suite.
- **Preconditions:** the §20.2 checklist per pack; regulated sectors need separate validation and are "not enabled by a config flag alone" (§2.2).
- **Measure:** a synthetic second pack loads and runs a goal with no change under kernel paths.
- **Verdict:** PLAN the mechanism and S12 guidelines; second pack at G7.

### NG-10 Outcome-based verification and pricing
- **Verification. PLAN.** Append-only receipts with a versioned outcome definition (D-15), counted once, sandbox results labelled simulated. Measure: 100% of KPI events trace to provider or local evidence (§14.1).
- **Pricing. DOOR, G6 or later.** Needs an agreed completion event, measurement window and dispute path [S22], and a verifier that is not the model. Billing must be a read-only derivation from receipts.
- **Main failure:** revenue pressure to loosen the outcome definition. Mitigation: definition changes are versioned, signed by the tenant, and never retroactive.

### NG-11 Private, dedicated or on-device models
- **Problem:** regulated tenants cannot send data to a shared hosted model.
- **Needs:** a model policy per tenant (data-class ceiling, residency, provider allowlist, explicit fallback list); adapter capability descriptors (§7 seam B).
- **Preconditions:** every (model, pack) pair passes the same eval thresholds; no silent fallback to a weaker model (§11.4 "alternative model only if policy allows"); OPEN-05 resolved for any real data.
- **Measure:** swapping the mock "hosted" adapter for a mock "private" adapter changes no domain code; a task whose data class exceeds the policy ceiling is refused before any call.
- **Main failure:** an unmeasured quality drop on a smaller model, and operating cost.
- **Verdict:** DOOR. Operation belongs to the enterprise silo profile (§3.3) at G7. On-device speech recognition stays an optional later optimization (§1.3).

### NG-12 Agent identity, delegation and attestation
- **Problem:** an auditor asks which agent version acted, for whom, under which policy.
- **Needs:** capability tokens minted by deterministic code and bound to tenant, goal, task, run and expiry (THREAT_MODEL §4.3); a run record of all versions (§6.2); a signed *action provenance receipt* per external action.
- **Preconditions:** bounded delegation depth; no token transfer between agents.
- **Measure:** SEC-037 class tests (self-grant, impersonation) deny; every action in an audit export resolves to one run record and one human principal.
- **Main failure:** adopting a draft standard that later changes [S8] [S9], or calling something "attested" when only its integrity is proven.
- **Verdict:** PLAN the internal model at S04. DOOR for external formats: keep claims mappable (subject, actor chain, expiry) and adopt nothing until a standard is ratified.

### NG-13 Browser or computer-use automation
- **Verdict:** DECLINE. Blueprint §0.3 and §12.1 ("never emulated by risky browser automation"). Unsupported provider functions stay `NotSupported`.

### NG-14 Proactive goals and automatic widening of autonomy
- **Verdict:** REDESIGN. Agents hold no `goal.create` (CAPABILITY_POLICY §4) and cannot widen grants. The compatible form: the system shows a proposed goal or a proposed wider scope as a server-authored card with the evidence; a human with the right capability decides (blueprint §5 ADR-013, "policy version and evidence-based relaxation").

## 6. Horizon view

| Horizon | Items | Condition |
|---|---|---|
| Inside the twelve stages | NG-01 specialists-as-tools; NG-02 bounded long-running goals; NG-06(a) tenant-scoped knowledge items; NG-07 eval harness and gated release record; NG-09 pack mechanism and guidelines; NG-10 outcome verification; NG-12 internal identity and receipts; all seams in §7 | Each behind its stage gate |
| G7 expansion (per tenant or per pack approval) | Second pack; first reviewed MCP server; read-only external-agent surface; private or dedicated model endpoint; operator real-time voice; standing goals; outcome-based pricing; exportable provenance receipts | G6 signed first; own acceptance matrix each |
| Research, no date | Customer phone-call agents (blocked by OPEN-11 and law); on-device planning models; ratified agent-identity standards; privacy-preserving aggregate statistics | No commitment; revisit when the blocker changes |
| Declined | Peer swarms; freeform model memory; cross-tenant learning; online self-modification; agent negotiation or payment; browser automation; automatic autonomy widening | Reopen only by ADR + security review + owner decision |

## 7. Keep-the-door-open recommendations (inputs for the architecture agent)

Each is a recommendation, not a decision. None requires building the later feature.

**Seam A. Event schema and vocabulary (S02).**
1. Resolve Q-51 before the relay is written. Recommended: producers stay closed; consumers validate the fields they use and tolerate unknown *envelope* fields, as blueprint §9.3 says. Without this, every additive field is a coordinated deploy.
2. Add delegation as an optional, additive envelope field `on_behalf_of` (`actor_type`, `actor_id`), required whenever `actor_type` is `agent`. Do it before the first agent event exists.
3. Keep versions and run detail out of the envelope. Agent-originated payloads carry one `agent_run_id` reference; the run record holds agent, model, prompt, tool-manifest and policy versions.
4. Treat `goal_type` and pack entities as open vocabulary validated against the pinned pack manifest. Consumers must handle an unknown value as "unsupported, block", never crash or guess.
5. Keep kernel event types pack-neutral and carry `industry_pack` in the payload (as `goal.created` does). The `event_type` pattern forbids digits per segment, so a pack id such as `b2b_technology_services` could not be embedded anyway; state that packs do not define event types in v1.
6. Reserve an `external_agent` actor type in the design notes only. Do not add it to the enum until NG-04 is approved; adding an enum value later is a compatible change (contracts README §3).

**Seam B. Model port (S04).**
1. Input is a bounded typed task plus a resolved model policy; output is a validated typed result plus a usage record. The adapter never executes tools; it returns proposals (ADR-007 item 6).
2. Model policy fields: data-class ceiling (C0..C3), residency, provider allowlist, ordered explicit fallback list, per-tenant override. No fallback entry means pause.
3. Each adapter publishes a capability descriptor: deployment kind (`mock`, `hosted`, `dedicated`, `self_hosted`, `on_device`), structured-output support, tool-proposal support, context limit.
4. Usage is a list of `{unit, quantity, cost_minor}` with an open unit vocabulary (tokens, audio seconds), not fixed token columns (§14.3 already lists audio seconds).
5. Do not force streaming audio through the request/response port. Leave room for a separate session interface; both must end in the same typed command path.
6. Releasability is a property of the triple (agent version, model id, prompt revision) with an eval report hash, not of the model alone.

**Seam C. Tool registry (S04, S07).**
1. Manifest entry: tool id, version, input and output schema hash, description hash, risk tier, side-effect class (`none`, `internal`, `external`), origin (`builtin`, `adapter`, `mcp`, `a2a`), required capability, data classes allowed in and out, idempotency and reconcile support, egress destinations.
2. Only `builtin` and `adapter` origins are accepted in the twelve stages; the other values exist so that adding them is a reviewed widening, not a redesign.
3. Pin by content hash using the existing RFC 8785 canonicalization; any drift denies before execution.
4. Every tool result is stored as evidence with provenance and is never interpreted as instruction.

**Seam D. Capability policy and grants (S04, S07).**
1. PDP input carries principal type, `on_behalf_of` chain, delegation depth, channel (`pwa`, `api`, `voice`, later `agent_protocol`), input modality and transcript-confirmed flag. Unknown values deny.
2. A grant is a stored object: scope, limits, issuing human, policy version, `expires_at`. No grant without an expiry. Expiry pauses; it never extends itself.
3. State as a tested invariant: `approval.decide`, `policy.change`, `budget.change` and `model.release` are unreachable from any non-human channel.
4. Capability-token claims use neutral names (subject, actor chain, tenant, task, capabilities, expiry) so they can be mapped to a future standard without changing meaning.

**Seam E. Tenant-scoped storage (S02..S05).**
1. Every new store (object prefixes, retrieval index, caches, eval datasets, knowledge items) carries tenant id, data class, provenance, expiry and an erasure handle from its first migration.
2. Retrieval contracts take the tenant partition as a required server-derived argument. Platform corpora live in a separate read-only namespace that never contains tenant data.
3. Knowledge items record the origin channel at write time. Summaries inherit the lowest trust of their sources.
4. Eval datasets derived from a tenant stay in that tenant's partition; a candidate evaluated on them cannot be promoted for other tenants.
5. Avoid assumptions of one database, one workflow namespace or one key; carry residency and isolation profile as tenant attributes so a silo is configuration.
6. Outcome receipts are append-only and reference the outcome definition version.

**Seam F. Workflow shape (S03).** Goals are bounded. Checkpoints are explicit wait states whose timeout
resolves to pause. Recurrence, if ever added, is an outer schedule creating child goals.

## 8. Plan by stage (only what this area touches)

| Stage | Contracts or interfaces to design | Negative cases and failure paths | Gate evidence to require | Depends on |
|---|---|---|---|---|
| S02 | Q-51 consumer rule; `on_behalf_of`; open `goal_type` handling; `agent_run_id` reference convention | Consumer receives unknown envelope field, unknown `goal_type`, agent event without `on_behalf_of`, unsupported `event_version` | Compatibility test output for each case; schema drift check green | Architecture, contracts |
| S03 | Checkpoint wait state; grant-expiry pause; bounded goal lifetime | Checkpoint times out; worker killed while waiting; grant expires mid-run | Failure-injection log: no external dispatch after timeout or expiry | Reliability |
| S04 | Model port, model policy, capability descriptor; tool manifest with origin and hash pin; PDP input attributes; run record; release record | Data class above ceiling; missing fallback; manifest drift; `mcp`-origin fixture; specialist tries to mint or pass a capability; recursive spawn | Two mock adapters swapped with no domain diff; drift-denial test; single-planner versus specialist comparison on golden goals with cost in paise | Security, architecture, AI |
| S05 | Knowledge-item write path; tenant-partitioned retrieval contract; eval harness with blind set | Injected "fact" in a source; summary laundering of low-trust content; cross-tenant query; erasure with derived items | Poisoning suite results; erasure propagation proof; eval report with dataset hash and variance | Security, privacy, research |
| S06 | Intent API modality attributes (`input_modality`, transcript confirmation) | Voice-originated R1+ command without confirmed transcript; voice used as step-up | Abuse-matrix rows for voice pass; text fallback proven | UX, security |
| S07 | Grant object in approval flow ("approve within scope" always has limits and expiry) | Reuse of an expired grant; scope mutation after approval | Race and replay tests; audit shows grant id on each action | Security |
| S08 | Outcome receipt ledger with definition version; provenance receipt per action | Model text claims a meeting; duplicate receipt; definition changed after the fact | Every counted outcome resolves to a receipt; simulated label present | Integrations |
| S09 | External-agent principal row (all deny) in the policy matrix; tenant residency and isolation attributes | Non-human channel attempts `approval.decide`; role claim spoof | Independent authorization test report | Security |
| S12 | Vertical-pack guidelines; G7 entry criteria per capability in §5; decline register | A synthetic second pack requiring a kernel change is a failed test | Second-pack dry run on synthetic data; signed list of what is not offered | Owner, all areas |

S10 and S11 are not changed by this area, except that no item in §5 marked DOOR or DECLINE may be
introduced during the pilot.

## 9. First tickets

All are design-and-contract tickets on synthetic data. None starts before the S01 gate is signed.

```yaml
issue_id: "TBD (orchestrator assigns)"
objective: "Decide and specify event-consumer tolerance (Q-51) and the on_behalf_of delegation field"
preconditions: ["S01 gate signed", "architecture agent agrees ownership of docs/contracts"]
owned_paths: ["docs/contracts/**", "packages/contracts/**"]
interfaces_to_preserve: ["revenueos.event.v1 existing fields", "OUTBOX_COLUMN_MAP totality", "goal.created payload v1"]
constraints: ["additive only", "synthetic only", "no relaxation of extra=forbid for producers"]
negative_tests: ["agent event without on_behalf_of rejected", "on_behalf_of equal to actor rejected", "consumer given unknown envelope field does not crash and does not guess", "unsupported event_version rejected"]
evidence_required: ["executed test output", "schema drift check output", "commit SHA"]
done_when: "architecture and security reviewers accept; owner rules on Q-51"
```

```yaml
issue_id: "TBD (orchestrator assigns)"
objective: "Make goal_type and pack entities an open vocabulary validated against the pinned pack manifest"
preconditions: ["S01 gate signed", "owner decision on timing (see open questions)"]
owned_paths: ["packages/contracts/**", "docs/contracts/**", "tests/contract/**"]
interfaces_to_preserve: ["POST /v1/goals S01 allowlist behaviour (422 unsupported_goal_type)", "industry_pack_manifest.v1"]
constraints: ["S01 allowlist stays as ruled (D-14)", "no new goal type enabled", "synthetic second pack is a test fixture only"]
negative_tests: ["goal_type not in pinned manifest refused", "consumer receives unknown goal_type and blocks", "pack id with unsafe characters refused", "second-pack fixture needs zero kernel diff"]
evidence_required: ["executed test output", "git diff showing no kernel path changed for the fixture pack"]
done_when: "independent reviewer confirms kernel is pack-neutral; owner accepts"
```

```yaml
issue_id: "TBD (orchestrator assigns)"
objective: "Specify the model port: typed task in, typed result and usage out, model policy and capability descriptor"
preconditions: ["S03 gate signed", "agent security contracts reviewed (blueprint S04 prerequisite)"]
owned_paths: ["docs/architecture/** (new port spec file)", "packages/agents/ports/**"]
interfaces_to_preserve: ["ADR-007 decisions 1-9", "spend-cap reservation functions in revenueos_contracts"]
constraints: ["mock adapters only", "no paid model call", "no SDK import outside the adapter package", "no implicit fallback"]
negative_tests: ["task data class above policy ceiling refused before call", "empty fallback list pauses", "adapter attempting to execute a tool fails", "usage record with float cost rejected"]
evidence_required: ["two mock adapters swapped with zero domain diff", "import-lint output", "executed test output"]
done_when: "AI, architecture and security reviewers accept; owner signs with the S04 gate"
```

```yaml
issue_id: "TBD (orchestrator assigns)"
objective: "Specify the tool manifest with origin, schema and description hashes, and drift denial"
preconditions: ["S03 gate signed", "ADR-005 accepted"]
owned_paths: ["docs/architecture/** (new registry spec file)", "packages/policy/**", "packages/actions/**"]
interfaces_to_preserve: ["pack manifest allowed_tools pattern", "RFC 8785 canonical hashing"]
constraints: ["only builtin and adapter origins enabled", "no network egress", "no third-party MCP server"]
negative_tests: ["manifest hash drift denied before execution", "mcp-origin fixture denied by default", "tool description containing instructions has no effect on permissions", "tool not in pack allowed_tools denied"]
evidence_required: ["executed adversarial test output", "PDP decision records for each denial"]
done_when: "security reviewer (not the implementer) accepts; owner signs with the S04 gate"
```

```yaml
issue_id: "TBD (orchestrator assigns)"
objective: "Specify the tenant-scoped knowledge-item write path and the eval release record"
preconditions: ["S04 gate signed", "data-source review (blueprint S05 prerequisite)"]
owned_paths: ["docs/architecture/** (new spec file)", "packages/evidence/**", "evals/**"]
interfaces_to_preserve: ["RLS policy pattern of migration 0001", "PRIVACY_DATA_MAP erasure rules"]
constraints: ["synthetic data only", "no model write to durable stores", "no cross-tenant index"]
negative_tests: ["injected fact from an untrusted source cannot become a knowledge item without provenance", "summary of low-trust content keeps low trust", "tenant B retrieval returns nothing of tenant A", "erasure removes derived items", "unreleased candidate cannot serve a production run"]
evidence_required: ["poisoning suite output", "erasure propagation query results", "eval report with dataset hash"]
done_when: "security and privacy reviewers accept; owner signs with the S05 gate (H4)"
```

## 10. Risks of chasing novelty: irreversible exposure and its gate

| Exposure | Why it cannot be undone | Gate that must cover it |
|---|---|---|
| Autonomous real-world actions (email, calls, bookings) | A delivered message or a completed call cannot be recalled (blueprint §9.6) | H5 outbound authorization, then H7; phone calls also need OPEN-11 and legal review |
| Cross-tenant learning | Data absorbed into a shared model or index cannot be extracted | Declined. Reopening needs ADR reversal, legal review and written tenant agreements |
| Unreviewed data sources or tool servers | Ingested content persists in evidence and memory; a tool server can change after approval | H2 security review per source or server; manifest pin; data-source review (S05 prerequisite) |
| Real personal data to a model provider | Provider-side retention is outside our control | OPEN-05 resolved; H4; DPA in place |
| Self-modifying production behaviour | Actions taken under a bad version stay taken | `model.release` with dual control; H4 per release |
| Outcome-based billing | Disputed invoices and incentives to loosen definitions | H8 plus a signed, versioned outcome definition per tenant |
| External-agent surface | A new unauthenticated-by-human entry point to goals | G7 per-tenant approval; independent authorization test |
| Public capability claims ("attested", "all industries") | Reputational and contractual | Independent audit at S12; blueprint §20.2 claim rule |

## 11. Needs owner authorization

Nothing below is authorized today. Each is a future step.

| Step | Gate | Notes |
|---|---|---|
| Any real model provider call or paid model spend | OPEN-05, H4 | Mock adapter until then |
| Connecting any third-party MCP server | H2, then G7 | Needs owner authorization; R3 `integration.connect` |
| Exposing an agent-facing surface to external agents | H8, then G7 per tenant | Needs owner authorization |
| Operator real-time voice (paid audio models) | After S06 tests; H4 | Needs owner authorization |
| Phone calls to or from customers | OPEN-11, H5, legal | Needs owner authorization; declined until then |
| A second industry pack; any regulated pack | G7, §20.2 checklist | Needs owner authorization per pack |
| Private or self-hosted model infrastructure | H6, G7 | Cloud provisioning; needs owner authorization |
| Tenant-derived evaluation data | G5, DPA | Private customer data; needs owner authorization |
| Outcome-based pricing | H8, commercial and legal review | Needs owner authorization |
| Customer-facing attestation or audit-export claims | S12 independent audit | Needs owner authorization |
| Reopening any DECLINE item | ADR + security review + owner | Needs owner authorization |

## 12. Open questions for the owner

| Question (slug) | Recommended default |
|---|---|
| `event-consumer-tolerance` (existing Q-51): may consumers tolerate unknown envelope fields? | Yes for consumers, no for producers; decide before the S02 relay is written |
| `delegation-in-envelope`: is `on_behalf_of` an envelope field or payload-only? | Envelope, optional, required for agent actors |
| `open-goal-type-timing`: when does kernel validation move from enum to pinned-manifest membership? | Design in S02, switch at S04 with the planner; S01 allowlist unchanged |
| `decline-register`: does the owner accept the DECLINE list in §5 as standing policy? | Yes; record it at S12 with the reopening rule |
| `mcp-first-use`: earliest stage for a third-party MCP server? | G7; registry shaped at S04 with the origin disabled |
| `external-agent-surface`: may external agents ever submit goals, or read only? | Read-only R0 at G7; goal submission a separate later decision |
| `standing-goals`: are recurring goals wanted? | Not in the twelve stages; schedule-of-bounded-goals shape reserved |
| `grant-max-lifetime`: longest allowed grant before re-confirmation? | Owner to set; until set, a grant lasts no longer than its goal's deadline |
| `learned-preference-proposals`: may agents propose rubric or policy changes for human acceptance? | Yes as proposals only, each producing a new signed version |
| `private-model-commitment`: is a private-model tenant option a product commitment? | No commitment; port kept neutral; revisit at G7 |
| `outcome-pricing-intent`: is outcome-based pricing a goal? | Keep receipts sufficient for it; decide commercially after the pilot |
| `multi-agent-evidence-rule`: must each added specialist beat the single-planner baseline? | Yes, on the golden set, recorded in the S04 gate evidence |
| `protocol-recheck`: who rechecks the external claims in §3 against primary texts? | Architecture agent, once the three hosts are reachable, before any ADR cites them |

## 13. Sources

**Repository (read 2026-12-24):** `AGENTS.md`; `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`
§0, §1.1..§1.4, §2, §3.2..§3.4, §4, §5, §6, §9.3..§9.6, §11, §12, §14, §16, §18.3..§18.4, §20, §22..§24;
`docs/product/PRODUCT_CHARTER.md`; `docs/decisions/S01-ratified.md` §3, §8..§8.8;
`docs/architecture/adr-005-policy-tool-gateway.md`, `adr-006-tenant-isolation-profile.md`,
`adr-007-ai-execution-model-port.md`, `DEPLOYMENT_PROFILES.md` §1..§2, `ADR_QUESTIONS.md` (Q-51 row);
`docs/security/CAPABILITY_POLICY.md`, `THREAT_MODEL.md` §4, §7, `PRIVACY_DATA_MAP.md` (embeddings rows);
`docs/contracts/README.md` §1..§5, `schemas/event_envelope.v1.json`, `schemas/industry_pack_manifest.v1.json`;
`packages/contracts/src/revenueos_contracts/events.py`, `goals.py`, `industry_pack.py`;
`packages/persistence/src/revenueos_persistence/migrations/versions/` (file names only).

**External (all accessed 2026-12-24 through search summaries; primary pages not opened, see §3):**

- [S1] https://modelcontextprotocol.io/specification/2026-07-28/changelog (host unreachable from this session)
- [S2] https://workos.com/blog/mcp-stateless-spec-2026-07-28 and https://aaif.io/blog/mcp-2026-07-28-whats-changing-and-how-to-migrate
- [S3] https://www.descope.com/blog/post/july-2026-mcp-revision and https://blog.modelcontextprotocol.io/posts/2026-07-28/
- [S4] https://www.linuxfoundation.org/press/a2a-protocol-surpasses-150-organizations-lands-in-major-cloud-platforms-and-sees-enterprise-production-use-in-first-year
- [S5] https://devblogs.microsoft.com/agent-framework/a2a-v1-is-here-cross-platform-agent-communication-in-microsoft-agent-framework-for-net/ and https://aaif.io/blog/a2a-joins-aaif
- [S6] https://levelup.gitconnected.com/a2as-signed-agent-cards-prove-integrity-not-identity-2b1a017341ce (specification host `a2a-protocol.org` unreachable)
- [S7] https://csrc.nist.gov/pubs/other/2026/02/05/accelerating-the-adoption-of-software-and-ai-agent/ipd and https://www.nccoe.nist.gov/projects/software-and-ai-agent-identity-and-authorization
- [S8] https://datatracker.ietf.org/doc/html/draft-ietf-wimse-aims-01
- [S9] https://datatracker.ietf.org/doc/html/draft-rosenberg-oauth-aauth-02 and https://datatracker.ietf.org/doc/html/draft-chen-oauth-agent-authz-use-cases-05
- [S10] https://arxiv.org/pdf/2604.23280
- [S11] https://cloud.google.com/blog/products/ai-machine-learning/announcing-agents-to-payments-ap2-protocol/
- [S12] https://www.fidoalliance.org/building-the-trust-layer-for-agentic-payments-with-ap2-and-verifiable-intent/
- [S13] https://datatracker.ietf.org/doc/html/draft-stone-vcap-ap2-binding and https://arxiv.org/pdf/2608.23858
- [S14] https://openai.com/index/introducing-gpt-realtime/
- [S15] https://www.trai.gov.in/sites/default/files/2026-09/Regulation_18092026.pdf
- [S16] https://www.policyedge.in/p/trai-finalises-new-spam-rules-covering-ai-detection-robocalls-and-consumer-appeals
- [S17] https://arxiv.org/abs/2503.13657
- [S18] https://arxiv.org/pdf/2512.16962
- [S19] https://arxiv.org/abs/2606.04329
- [S20] https://arxiv.org/html/2604.16548 and https://arxiv.org/pdf/2606.24322
- [S21] https://www.techradar.com/pro/zendesk-links-ai-pricing-to-verified-resolution-outcomes
- [S22] https://cxtoday.com/outcome-based-ai-contracts-baselines-attribution-and-exclusions
- [S23] https://www.techtarget.com/it-strategy/news/366651390/Outcomes-based-AI-pricing-works-in-theory-but-in-practice
- [S24] https://www.cooley.com/news/insight/2026/2026-08-12-unlocking-the-weights-what-enterprises-should-know-before-deploying-open-weight-ai-models
- [S25] https://temporal.io/blog/announcing-openai-agents-sdk-integration and https://docs.temporal.io/develop/python/integrations/openai-agents
- [S26] https://genai.owasp.org/top-10-for-agentic-applications-2026/ (host unreachable) and https://www.picussecurity.com/resource/blog/owasp-top-10-for-agentic-applications-2026-what-every-security-team-should-know

Several of these are vendor or trade-press pages and preprints that are not peer reviewed. None
validates this design. Legal items (TRAI, DPDP) need counsel, not this file.
