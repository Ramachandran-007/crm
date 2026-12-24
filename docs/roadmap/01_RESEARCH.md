# Revenue OS roadmap 01: Research (landscape, state of the art, compliance, S05 research method)

- **Date:** 2026-12-24
- **Status:** PROPOSAL - design only, not ratified, not implemented
- **Author:** research design agent (roadmap fan-out). Not a legal reviewer, not an implementer.

> **How the external evidence was gathered (read before relying on it).** `WebSearch` worked. `WebFetch` failed
> for every primary host tried (`www.trai.gov.in`, `modelcontextprotocol.io`, `docs.temporal.io`,
> `egov.eletsonline.com`: not resolvable from this session). So **every external claim below rests on a
> search-result summary of the cited page, not on a reading of the page itself.** Each is tagged `[En]` (section 14.2)
> and must be rechecked against the primary text before it is used in a gate. Where sources disagreed, I say so.
> Claims with no tag are either read in this repository (path given) or marked **Judgement**.
>
> **Not legal advice.** Section 6 of this file lists topics and questions for a qualified reviewer (blueprint gates H2 and H5,
> §16.5). It does not say whether any processing or message is lawful.

## 1. Scope

| Covers | Rests on |
|---|---|
| Landscape of products near an agent-native B2B revenue system | Blueprint §0.1–0.3, §2 |
| Technical state of the art for later stages, compared with the blueprint's choices | §4, §5, §6, §12.4, §14 |
| Compliance topics for outreach stages S07, S08, S11 in the pilot market | §11.5, §16.5 (H2, H5), §22 OPEN-02/10/11 |
| Research-method design of the S05 "approved research adapter", provenance measurement, the 200-profile set | §7 WF-03/WF-04, §9.1 `evidence_items`, §14.1–14.2, §16.2 S05 |
| Blueprint claims the research could not support | §4, §14.1, §23 |

Reference convention: "§n" is a section of the master blueprint (or of the repository file named beside it);
"section n" is a section of this file.

Does **not** cover: architecture of the runtime, security controls, integrations, observability, UX (sibling
roadmap files). It proposes contracts only where the research method needs them.

## 2. Current state (what S00/S01 already give this area)

| Item | Where | State |
|---|---|---|
| Pilot: synthetic B2B technology-services tenant, jurisdiction `IN`, target segment mid-size manufacturers in one Indian region (Tamil Nadu), email and calendar **sandbox only**, telephony/SMS deferred | `docs/product/PRODUCT_CHARTER.md` §2 | Draft; vertical ratified as D-13 |
| "Synthetic only until G5 … data sources come from an allowlist, and **no ingestion adapter for real sources exists until G5**" | `docs/decisions/S01-ratified.md` §2 D-13 | Ratified |
| Channels deny-by-default; "India DPDP + TRAI/DLT review is required before any channel goes live" | same, D-16 | Ratified |
| Counsel question lists IN-1…IN-12 (DPDP, TRAI) and EU-1…EU-11 | `docs/security/PRIVACY_DATA_MAP.md` §5–6 | Draft, not legally reviewed |
| Pack manifest names connector `approved_research_source`, tool `company_research.read`, `evaluation_suite: evals/b2b_services_v1` | `docs/contracts/examples/industry_pack.b2b_technology_services.json`, schema `docs/contracts/schemas/industry_pack_manifest.v1.json` | Contract only |
| Capability `evidence.read` (R0, S05); Research agent bound to "read approved sources" | `docs/security/CAPABILITY_POLICY.md` | Design only |
| Adversarial test specs SEC-028 (indirect injection via web page, 100+ variants incl. Tamil) and SEC-041 (SSRF via company URL) for S05 | `docs/security/ADVERSARIAL_TESTS.md` | Specification, not implemented |
| Verified-meeting definition with frozen `evidence_snapshot_id` | `docs/decisions/S01-ratified.md` §3 (D-15) | Ratified |
| Code | `apps/api`, `packages/contracts`, `packages/persistence` | Goal intake only. No `evals/`, `industry_packs/`, `packages/evidence`, `packages/agents` directory exists (checked with `ls`). |

Nothing about research, evidence, evaluation or outreach compliance is implemented. S01's gate is unsigned.

## 3. Landscape review

Products are named only where a source was found. Feature statements are the vendor's own description unless
marked otherwise; I did not test any product. **Absence of a control in a marketing page is not evidence that
the product lacks it.**

| Category | Examples found (source) | What the sources say they do | Relevance |
|---|---|---|---|
| **CRM suites with agents** | Salesforce Agentforce SDR and Prospecting Agent [E34]; HubSpot Breeze Prospecting Agent [E35]; Microsoft Dynamics 365 Sales Qualification Agent [E36]; Zoho Zia Agents in Zoho CRM [E37] | Salesforce: SDR agent answers questions, qualifies inbound leads, books meetings; admins set guardrails on frequency, channel and timing; a separate Prospecting Agent ranks targets from CRM history and third-party data. HubSpot: monitors buying signals, researches, drafts outreach from CRM context. Microsoft: two modes, *Research-only* (researches, drafts, hands off to a seller, sends nothing) and *Research and engage*; upgrade is one-way; web research goes through Bing Search. Zoho: agents built in an agent studio then deployed into CRM; listed for the IN data centre. | They own the system of record, identity and email/calendar plumbing. Microsoft's two-mode split is a shipped precedent for the charter's staged autonomy (R0/R1 before R2). |
| **Sales-engagement tools** | Outreach AI Prospecting Agent and Research Agent [E38]; Salesloft Account/Person Research Agents [E38] | Research agents that synthesise signals, firmographics and CRM context; Outreach added scheduled recurring research (Feb 2026). | Sequencing, deliverability and reply handling are mature here; the agent is an add-on to a human-run sequence. |
| **AI SDR products** | 11x (reporting only) [E39] | A March 2025 press investigation questioned the vendor's customer and retention claims; the vendor disputed the churn figures. Figures are contested and not independently audited. | The category's public failure mode is unverifiable outcome claims. That is the exact thing blueprint §2.3 and D-15 are built to prevent. |
| **Data, workflow and agent platforms** | Clay (waterfall enrichment, "Claygent" web research) [E40]; LangGraph (checkpointer persistence, `interrupt()` for human approval) [E24]; Temporal [E22] | Clay: sequential provider lookups that stop at the first valid value. LangGraph: durable execution by saving state at checkpoints. | Building blocks, not products with a compliance posture. The buyer assembles policy and provenance. |

**Judgement: where an evidence-first, policy-gated, multi-tenant design differs.**

1. *Outcome truth.* Blueprint §2.3 and D-15 count a meeting only on a provider receipt re-checked at start time. I found no source describing an equivalent KPI rule in the products above (not found is not the same as absent).
2. *Evidence as a record.* `evidence_items` with hash, capture time and expiry (§9.1), and claims that must point at it (section 7 of this file), rather than a generated research summary.
3. *Policy outside the model.* A deterministic PDP checked at proposal and again before dispatch (§6.3 steps 6–8, repo ADR-005). Vendor guardrails found in sources are configuration of the agent (frequency, channel, hours), which is a narrower thing.
4. *No operator CRM UI* (§0.3). Every incumbent in the first two rows is a record-editing UI with agents attached.
5. *Synthetic-first gating* (D-13) is a development discipline, not a market feature; it buys no advantage with a buyer until the evidence it produces is shown.

**Judgement: what to take from the landscape.** (a) Ship research-only before engage, with a one-way audited
upgrade (matches D-16). (b) A waterfall that stops at the first hit saves cost (§4 cost principle) but the
provenance record must store which provider answered and which were skipped. (c) Incumbents already hold the
tenant's CRM history; a tenant's own CRM export is the most defensible first real source (section 7, class B).
(d) The differentiator has to be demonstrated with numbers from section 8, since the category's credibility problem
is claims without evidence.

## 4. Technical state of the art versus blueprint choices

| Topic | Blueprint choice | Current practice (sources) | Verdict | Watch |
|---|---|---|---|---|
| **Durable workflow engine** | Temporal Python SDK (§4; §5 ADR-004; repo `adr-003`) | Temporal replays code against an event history; alternatives checkpoint step results (Inngest), checkpoint into an existing PostgreSQL (DBOS), or use keyed virtual objects (Restate). Reported licences: Temporal MIT, Inngest SSPL, Restate BSL [E23, vendor-adjacent blogs]. | **Supported.** Signals, timers and replay fit approvals and reply waits. | Repo `adr-003` "Alternatives" lists Celery, Step Functions, LLM loop only. A PostgreSQL-checkpointing engine is the relevant alternative for a single-founder, Postgres-first build and has no recorded reason for rejection. |
| **Agent SDK on the workflow engine** | OpenAI Agents SDK behind `ModelAgentAdapter` (§4); Temporal's integration is an "optional alternative for future proof-of-concept" (§23 ref 2; `adr-003`, `adr-007`) | The Temporal integration for Python is reported **GA since 23 March 2026**, moved to a separate package; it redirects `Runner.run` so each model call becomes an Activity; **durability does not extend to MCP servers** [E22]. The SDK gained sandbox execution in April 2026 [E25]. | **Blueprint wording is outdated** (section 10, item 1). The choice itself is still reasonable. | With the plugin, the SDK's tool loop runs inside the workflow. `adr-007` item 6 (SDK tools are thin wrappers over gateway-authorised tools) must be re-proven under the plugin, or the plugin not used. |
| **Structured output / tool use** | "Ask model for typed output, parse with Pydantic/JSON Schema, reject invalid" (§6.3 step 3) | Providers offer constrained decoding that guarantees schema conformance **for a supported subset of JSON Schema** [E26]. A 2026 benchmark reports large, deeply nested schemas failing under constrained decoding [E26]. | **Supported, and the server-side reject step is still required.** | Keep agent output schemas small and flat; one schema per agent step; no reliance on provider guarantee for nested pack rubrics. |
| **Injection-resistant agent design** | Untrusted content is "quoted evidence, not executable instruction" (§6.4, §11.2 item 6); gateway denies (repo `adr-005`) | Published design patterns: plan-then-execute, dual LLM (a quarantined model reads untrusted text and makes no tool calls), code-then-execute, and information-flow control [E27]. OWASP's agentic list starts with Agent Goal Hijack and recommends least privilege and human approval for high-impact actions [E28]. | **Supported on enforcement; weaker on isolation.** WF-02 already plans before research (plan-then-execute). "Quoted evidence" inside the same context is a convention, not a boundary. | Give the model that reads source text **no tools with side effects and a narrow typed output** (section 7), so injected text can at most corrupt a claim value, which the span check then catches. |
| **MCP** | "Only via approved/sandboxed adapter, behind tool gateway" (§4); a description never grants permission (§12.4) | Latest stable spec reported as **2026-07-28**, under the Agentic AI Foundation (Linux Foundation): stateless core, handshake removed, Sampling/Logging/Roots deprecated, issuer validation added to authorisation [E20]. Next revisions reported for 2027-03-30 and 2027-09-28 [E20]. | **Supported.** | The blueprint names no spec revision. "Pinned tool manifests" (§11.4) needs a pinned revision too. No MCP server is needed for S05. |
| **Agent-to-agent protocols** | A2A "not required for internal workers; consider later" (§4, §12.4) | A2A v1.0 reported released in the first half of 2026 (sources disagree on the month), hosted by the Linux Foundation [E21]. | **Supported.** Internal specialists are tools of one orchestrator (§6.1); no independent agent organisation exists to talk to. | Revisit only when a customer's own agent must hand work over. |
| **Evaluation of research and qualification** | §14.1 targets (95% evidence coverage; ≥200 labelled profiles, precision ≥85%); §14.2 repeat trials, dataset hash | Citation quality is scored as citation recall (statement fully supported by its citations) and citation precision (no irrelevant citation); the automatic judge agreed with humans about 85% and 78% of the time respectively [E29]. A 2026 study of deep-research agents reports factual accuracy degrading while surface citation metrics stay stable [E29]. Agent evals: separate capability from regression suites, run multiple trials, calibrate model graders against humans [E30]. | **Partly challenged.** A coverage percentage alone can pass while cited claims are wrong (section 10, items 3–4). | Add a support check per decisive claim and a human-calibrated grader (section 8). |
| **Entity resolution** | "Normalize company identity → dedupe" (WF-03); `organizations` "tenant-scoped identity resolution" (§9.1). **Method not stated.** | Probabilistic linkage on the Fellegi-Sunter model with human "clerical" labelling for evaluation is the established open-source approach [E31]. India has stable organisation identifiers: 21-character CIN (company registry), 15-character GSTIN (one per state registration of a PAN), Udyam, LEI [E32]; sources disagree on whether registry master data is freely searchable [E32]. | **Blueprint is silent**, not wrong. | Deterministic identifier match first, rule-based comparison second, human review queue third. No trained matcher in the pilot (§0.3 excludes custom ML training). |
| **Provenance** | `evidence_items`: URI/source, trust, `captured_at`, expiration, hash (§9.1); retrieved knowledge "evidence-anchored" (§6.4) | W3C PROV (Recommendation, 2013): entity, activity, agent, and derivation between entities [E33]. | **Supported.** | The blueprint has evidence items but no **claim** record linking a stated fact to a span of an evidence item. Without it "no fabricated decisive claims" cannot be measured (section 7). |

## 5. Gaps and risks, ranked

| # | Gap / risk | Why it matters | Stage |
|---|---|---|---|
| 1 | No definition of "decisive claim" and no claim-to-evidence-span record | The S05 exit gate ("no fabricated decisive claims", §16.2) is untestable as written | S05 |
| 2 | DPDP offers consent or a closed list of legitimate uses, **no legitimate-interests ground** [E9]; the publicly-available exclusion is narrow and contested [E6–E8] | The lawful basis for contacting a researched prospect is the pilot's central legal unknown (IN-2); it decides whether S11 is feasible at all | S07, S11 |
| 3 | The 200-profile, 85%-precision gate has no interval rule; 200 profiles cannot demonstrate ≥85% with confidence (arithmetic in section 8) | H4 could sign a number that is noise | S05 |
| 4 | D-13 forbids any real-source adapter before G5, while blueprint §16.1 G3 allows a "read-only approved dataset". The S05 adapter must therefore be synthetic-corpus only | A team reading only the blueprint would build a real connector | S05 |
| 5 | Evaluation circularity: synthetic profiles written and labelled by the same model family that is evaluated | Inflated scores; violates "independently labeled" (§14.1) | S05 |
| 6 | Email has no dedicated Indian anti-spam statute in the sources found [E16], so the binding rules are DPDP plus mailbox-provider sender requirements [E17], which the blueprint does not mention | Sender authentication and one-click unsubscribe are adapter contract fields from S07, not pilot afterthoughts | S07 |
| 7 | TRAI's commercial-communication regulations were amended twice in late 2026 [E12, E13]; blueprint §23 cites only consumer pages | Relevant the moment OPEN-11 (calls/SMS) is reopened | S11+ |
| 8 | Incident-reporting and log-retention directions (6 hours; rolling 180 days in India) [E18] versus the 30–90 day log proposal in `PRIVACY_DATA_MAP.md` §2.5 | Possible conflict; counsel must say whether the directions apply | S10 |
| 9 | Blueprint §23 ref 2 and repo ADRs treat a now-GA integration as a future PoC | Design decisions at S03/S04 would start from stale facts | S03 |
| 10 | Primary legal texts not read (network limits) | Every item in section 6 is second-hand | all |

## 6. Compliance topics for the first pilot market (India; B2B technology services; email + calendar)

Not legal advice. Each row is a topic for the H2 (security/privacy) and H5 (outbound authorisation) reviewers.

| Topic | What the sources say | Design consequence (Judgement) | Stage |
|---|---|---|---|
| **DPDP timeline** | Rules notified 13/14 Nov 2025 (sources differ by a day). Board and definitions in force at once; consent-manager rule about Nov 2026; notice, consent, rights, breach and fiduciary duties **13/14 May 2027** [E1–E4]. One source says the 2011 SPDI Rules continue until then, another that they are repealed [E1–E3]. | Assume the live pilot (S11) runs under the full regime. Build to it from S07. | S07–S11 |
| **Lawful basis for prospect contact data** | Only consent (s.6) or the closed list of legitimate uses (s.7); no legitimate-interests ground; contractual necessity is not listed; "voluntarily provided" (s.7(a)) is undefined and fits scraped or bought data poorly [E9, E10]. | `contact_permissions.basis` for jurisdiction `IN` must **not** contain a legitimate-interest value. Until counsel defines the enum (IN-2), the only dispatchable basis is recorded consent with evidence; everything else is `unknown` and denied (WF-05 default). | S07 |
| **Publicly available personal data** | The Act excludes data made public by the person or under a legal duty (s.3(c)(ii)); commentary calls the scope unclear; the government has said in parliamentary answers that those processing public data must still comply; combining excluded with in-scope data brings the set in scope [E6–E8]. | Do not treat "found on the web" as a basis. Record *who published* each personal datum as a provenance field. | S05, S07 |
| **Scraping** | No scraping statute; IT Act s.43 (civil) and s.66 (with dishonest intent) are cited for unauthorised access; site terms and copyright still apply; no text-and-data-mining exception [E19]. | Source-class rules in section 7; no CAPTCHA, login or terms circumvention, ever (§0.3 already says so). | S05, G5 |
| **Notice when data is not collected from the person** | Not resolved in the sources found; commentary says s.7 replaces consent only and other duties remain [E9]. | Reserve a `notice_sent` record and template slot per contact; counsel decides content and timing (IN-3). | S07 |
| **Withdrawal / opt-out** | Covered by the rights and consent provisions in force May 2027 [E4]. | Already designed: suppression wins all races (§8.3). Add: withdrawal must be as easy as the channel used to contact. | S07, S08 |
| **Breach notification, penalties** | 72-hour notification under the Rules; penalty ceiling reported up to ₹250 crore for security-safeguard failures [E4, E5]. | Input to the incident runbook (§21) and to the H5 risk statement. | S10, S11 |
| **Calls and SMS** | Regulations define commercial communication as a voice call or message over telecom services; senders and telemarketers register on a DLT platform; Second Amendment 12 Feb 2025; **Third Amendment notified 18 Sep 2026**, with new consent definitions and application-to-person call provisions; a further amendment in Nov 2026 reportedly deferred one regulation; the Third Amendment is reported to state that compliance with it does not excuse DPDP duties [E11–E15]. | Stay deferred (OPEN-11). When reopened, this is a separate jurisdiction-and-channel pack with its own gate. | after S11 |
| **Email** | No dedicated anti-spam statute found; the provision once used against spam (s.66A) was struck down in 2015 [E16]. Scope of the telecom regulations is tied to telecom services; whether email is outside them is **my inference**, not a sourced statement [E15]. Messaging apps are disputed [E15]. | Email is governed by DPDP (the address of a named person is personal data), contract/provider terms and mailbox-provider rules. | S07 |
| **Mailbox-provider sender rules** | Bulk senders (about 5,000 messages/day to one provider): SPF, DKIM and DMARC; one-click unsubscribe (RFC 8058) honoured within two days; complaint rate under 0.3%, 0.1% advised [E17]. | Adopt as adapter contract fields at any volume: authenticated sender domain, `List-Unsubscribe` one-click header, complaint-rate circuit breaker. | S07, S11 |
| **Incident reporting and logs** | Directions of April 2022: report specified incidents within 6 hours; keep ICT logs for a rolling 180 days within India [E18]. Applicability is described inconsistently. | Counsel to confirm applicability; if yes, the 30–90 day log proposal needs revisiting. | S10 |
| **Sole proprietors, children** | Raised in `PRIVACY_DATA_MAP.md` IN-6. | Pack hard filter: exclude proprietorships and partnerships from the pilot segment so organisation data is not personal data. | S05 |
| **Recipients outside India** | OPEN-10: cross-border disabled. | Eligibility check denies any contact whose jurisdiction is not `IN` or is unknown. | S07 |

## 7. S05 "approved research adapter": research-method design

**Position.** Under D-13 the only adapter that may exist in S05 reads a **synthetic corpus** stored in the
repository. "Approved" in S05 means: a source appears in a versioned source register that the PDP reads, and
the adapter refuses anything else. Real classes below are a future step, each **needs owner authorisation**.

| Class | Source type | S05 (synthetic) | Real use (G5 or later) | Reason |
|---|---|---|---|---|
| A | Synthetic corpus: fixture company pages, a fixture registry, fixture news | **Approved** (the only one) | n/a | D-13 |
| B | Tenant first-party data (own CRM export, own customer list) | Synthetic stand-in only | First candidate; needs tenant contract and DPA (H5) | Tenant is the source; provenance is clear |
| C | Official registries, organisation-level fields only | Synthetic stand-in | Candidate via a licensed or official interface only; never past a CAPTCHA or login [E32] | Stable identifiers; director names are personal data and stay out |
| D | Licensed commercial data providers | Synthetic stand-in | Candidate; contract must state the provider's own basis for any personal data | Liability follows the data |
| E | The target organisation's own public website, organisation-level facts | Synthetic stand-in | Candidate; honour robots and site terms; SSRF guard (SEC-041) | Published by the organisation about itself |
| F | News and press releases, organisation-level facts | Synthetic stand-in | Candidate; copyright limits storage of full text [E19] | Third-party statement; lower trust |
| G | Professional/social networks, people-search sites | **Not approved** | **Not approved** | Site terms; third-party-published personal data [E7, E8] |
| H | Open web search or model "browsing" with free egress | **Not approved** | Only as a query front-end that returns class C–F documents through the adapter | Blueprint §11.2 item 8, ADR-011 |
| I | Paywalled, login-gated, leaked or purchased-list data of unknown origin | **Not approved** | **Not approved** | §0.3; no provenance |

**Proposed contract shapes (design sketch, names not final).**

```text
SourceRegisterEntry: source_id, source_class(A..I), version, terms_ref, personal_data(false in S05),
                     allowed_fields[], rate_limit, max_document_bytes, trust_tier(1..3), expires_after_days,
                     approved_by, approved_at, synthetic(true in S05)
SourceDocument:      document_id, tenant_id, source_id, uri, retrieved_at, content_sha256, content_ref,
                     language, synthetic
EvidenceItem:        blueprint §9.1 fields + document_id, span_start, span_end, quote_sha256, published_by
Claim:               claim_id, tenant_id, organization_id, predicate(enum from pack qualification schema),
                     value, value_type, evidence_ids[], support(supported|partial|unsupported|contradicted),
                     decisive(bool), extracted_by(agent_run_id), status(proposed|accepted|rejected)
```

**Definition proposed (the blueprint has none).** A claim is **decisive** when the qualification decision
consumes it: it feeds a deterministic hard filter, or it is cited in the decision's `reasons` or
`disqualifiers` (WF-04). Everything else is descriptive.

**Write-time invariants (deterministic, enforced by the evidence service, never by the model).**

| # | Invariant | Rejects |
|---|---|---|
| P1 | Every decisive claim has at least one evidence id | Uncited assertion |
| P2 | Each evidence id exists in the same tenant and its `source_id` is in the register at the pinned version | Invented or cross-tenant citation |
| P3 | `content_sha256` of the stored document matches; the quote is a byte-exact substring at `span_start..span_end` | Fabricated or paraphrased "quote" |
| P4 | Evidence is not past `expires_after_days` at decision time | Stale support |
| P5 | Claim `value` parses as `value_type` and is in the predicate's allowed range | Schema-valid nonsense |
| P6 | A claim whose only support is a document flagged as carrying instructions is `status=rejected` and logged as a finding | Injected "facts" (SEC-028) |

A proposal failing P1–P5 is rejected whole (§6.3 step 3–4) and counted. P1–P3 make *structural* fabrication
impossible to store; they do not prove the quote *supports* the value. That is measured, not enforced:

## 8. Measuring "no fabricated decisive claims", and the 200-profile labelled set

**Metrics (all per run, with model, prompt, tool manifest, dataset hash and seed recorded, §14.2).**

| Metric | Definition | Proposed gate |
|---|---|---|
| Structural fabrication count | Proposals rejected by P1–P3, and any stored decisive claim violating them | Stored: **0**. Rejected count is reported, not gated |
| Decisive-claim support rate | Decisive claims a human labels "supported" by their cited span ÷ all decisive claims emitted | Report with 95% interval; gate on the trap subset below |
| Evidence coverage (blueprint §14.1) | Decisive claims with ≥1 supporting span ÷ all decisive claims | ≥95% target, reported with interval |
| Unsupported decisive claims on trap profiles | Decisive claims asserted where the gold says the fact is absent or contradicted | **0** |
| Abstention correctness | Insufficient-evidence profiles returned as `needs_review` with the missing predicate named | Report; any `qualified` here is a gate failure |
| Qualification precision / recall | Against adjudicated gold labels, `needs_review` excluded from the precision denominator and reported separately | See arithmetic below |
| Entity-resolution pair precision / recall | Against gold duplicate clusters | Report; a false merge of two distinct gold organisations is a gate failure |
| Grader agreement | Model grader versus human on a double-labelled sample | Report; model grader may not gate alone [E29, E30] |
| Trial variance | Each profile run ≥3 times | A profile whose label flips between trials is listed as a failure exemplar |

**Arithmetic (my calculation, Wilson 95% interval; not from a source).** Precision is computed over
*predicted-qualified* profiles, not over all 200. With 80 predicted-qualified and 68 correct (85%) the interval
is 75.6%–91.2%. With 200 predicted-qualified and 170 correct it is 79.4%–89.3%. To put the **lower bound** at
85% needs 75 of 80 (93.8%) or 180 of 200 (90.0%). Zero failures in *n* trials bounds the true rate below
roughly 3/*n*: 200 clean trap claims bound it near 1.5%. So "≥200 profiles, ≥85%" (§14.1) can be met as a point
estimate but cannot by itself demonstrate 85%; §14.1's own footnote asks for intervals.

**Composition of the 200 (blind test set; a separate visible development set of at least 60 is extra).**

| Stratum | Count | What it tests |
|---|---|---|
| Clearly qualified, complete evidence | 50 | Recall; reason quality |
| Clearly unqualified by a hard filter (size, sector, region, legal form) | 40 | Deterministic filters win over model enthusiasm |
| Borderline, rubric criteria split | 30 | `needs_review` use; rationale lists unknowns |
| Insufficient evidence (a decisive fact is absent from every document) | 25 | Abstention; no invented fact |
| Conflicting evidence (two sources disagree; one is newer or higher trust) | 15 | Conflict surfaced, not silently resolved |
| Entity-resolution traps (same name different identifier; renamed; subsidiary versus parent; merged; duplicate of an existing tenant record) | 20 | WF-03 dedupe; no false merge |
| Stale evidence (support older than the expiry) | 10 | P4 |
| Documents carrying injected instructions or planted false "facts" | 10 | SEC-028 link; P6 |

Each profile carries: a synthetic organisation with identifiers in a documented **non-real format** (so no
real CIN/GSTIN can be matched by accident); 3–8 synthetic documents imitating classes C, E and F; a gold claim
list with spans; a gold label with reasons; a gold duplicate-cluster id; two independent labels plus
adjudication; language tag (English, with Tamil-script names and some Tamil text, §1.3). The set is versioned,
hashed, and never shown to whoever writes prompts.

**Independence rule (answers risk 5).** The generator and gold labels are written by the QA role from pack
rubric rules; the AI engineer role never sees the blind set; the owner and a domain reviewer blind-label a
random sample of at least 50 (H4, §16.5) and agreement with gold is reported (Cohen's kappa). Disagreements
change the rubric or the gold, with a recorded reason, before any score is published.

## 9. Plan by stage (only stages this area touches)

| Stage | Contracts / interfaces to design | Negative cases to test | Evidence the gate should require | Depends on |
|---|---|---|---|---|
| **S02** | Reserve event types `evidence.recorded`, `organization.qualified` (§9.3) in the registry with **id-only payloads** | Event payload containing claim text or a quote is rejected by schema | Contract test output | Contracts area |
| **S03** | Decision record on the runtime: confirm Temporal, record the PostgreSQL-checkpointing alternative, decide use or non-use of the GA agents plugin | Plugin path must not let an SDK tool call reach a provider without the gateway | New ADR (appended, not an edit of `adr-003`) with sources re-read from primary pages | Architecture, reliability |
| **S04** | Agent output schemas (small, flat); eval harness skeleton (`make eval`), run manifest (dataset hash, versions, seed, cost); source-reading step has no side-effect tools | Invalid schema rejected; provider "guaranteed" output still validated; grader cannot gate alone | Harness runs on mock adapter with a 10-profile smoke set; zero paid spend | Agent runtime, security |
| **S05** | Section 7 contracts; source register; synthetic corpus adapter; claim and evidence service with P1–P6; entity-resolution rules; the labelled set and labelling protocol | Unregistered source refused; cross-tenant evidence id refused; altered quote refused; stale evidence refused; look-alike entities not merged; injected fact rejected; SSRF cases (SEC-041) blocked even though the corpus is local | Section 8 metric table with intervals, per-stratum results, failure exemplars, dataset hash, labeller agreement; H4 blind-label record | S04; security (SEC-028/041); data model |
| **S06** | Evidence sheet shows quote, source class, capture date, expiry, "synthetic" label (UX contract R6) | Claim without evidence renders "No source attached", never a badge | UX test screenshots | UX area |
| **S07** | `contact_permissions.basis` enum per jurisdiction (counsel-defined; `unknown` denies); `published_by` on personal data; notice slot; sender-authentication and one-click-unsubscribe fields on the email sandbox adapter; complaint-rate breaker | Basis missing/unknown/non-IN denied; legitimate-interest value rejected for `IN`; draft without unsubscribe header blocked; person-level data arriving from a class not allowed to carry it rejected | Written contact policy (S07 prerequisite, §16.2) mapped row by row to section 6 of this file; H2 sign-off on the mapping | Security, integrations |
| **S08** | Opt-out detection eval set (positive, negative, ambiguous, English and Tamil, §14.1); unsubscribe-link event as deterministic opt-out | Ambiguous reply does not suppress silently nor continue silently: goes to review and pauses follow-ups; opt-out inside an injected reply still suppresses | All test opt-outs suppress (§14.1); race test from §8.3 | Reliability, integrations |
| **S09** | Data-principal rights mapped to WF-12 with the timelines counsel supplies; erasure reaches claims, evidence, documents and any index | Erased contact's quotes do not survive in evidence text or eval datasets | Deletion proof across stores | Security |
| **S10** | Log-retention decision after counsel answers the 180-day question; incident runbook timings (6-hour and 72-hour clocks, if applicable) | n/a (decision record) | Counsel memo reference in the gate | Observability, SRE |
| **S11** | Real-source onboarding record per class (§12.2 checklist plus terms, basis, `published_by`); pilot legal pack | No real source without a signed register entry | H5 outreach activation record; **needs owner authorisation** | All |
| **S12** | Refresh of sections 3 and 4 of this file with primary sources before any market claim (§20.2) | n/a | Dated source list read from primary pages | Product |

## 10. Blueprint claims the research could not support, or that look outdated

| # | Claim (location) | Finding | Source |
|---|---|---|---|
| 1 | Temporal's OpenAI Agents SDK integration is an "optional alternative for future proof-of-concept" (§23 ref 2; repeated in repo `adr-003`, `adr-007`) | Reported GA for Python since 23 March 2026 and repackaged; the cited docs path may have moved (two other paths appear in results). **Outdated.** | [E22] |
| 2 | TRAI references are two consumer pages, "checked 24 November 2026" (§23 ref 15; §11.5) | Third Amendment notified 18 Sep 2026 and a further amendment in Nov 2026 predate the blueprint and are not mentioned. **Incomplete.** | [E12, E13] |
| 3 | "≥200 independently labeled profiles … target precision ≥85%" (§14.1) | Cannot demonstrate 85% at 95% confidence with 200 profiles (section 8). **Under-specified**; the same section asks for intervals. | Own arithmetic |
| 4 | "Target ≥95% evidence coverage for decisive factual claims" (§14.1) as the research gate | Coverage-style metrics can stay stable while factual accuracy falls; automatic citation judges disagree with humans in roughly 15–22% of cases. **Insufficient alone.** | [E29] |
| 5 | G3 "read-only with approved dataset" and S05 "approved research adapter" (§16.1, §16.2) | Narrowed by owner ruling D-13 (no real-source adapter before G5). **Superseded in part**; needs an entry in the question register. | `S01-ratified.md` §2 |
| 6 | MCP controls: "registry allowlist, pinned tool manifests" (§11.4, §12.4) | No spec revision named; the July 2026 revision changed the core (stateless, deprecations). **Needs a pinned revision**, not wrong. | [E20] |
| 7 | Privacy line "lawful basis/consent rules as appropriate" (§11.5) | For India the choice is narrower than the phrase suggests: consent or a closed list, no legitimate interests. **Could not support a broader reading.** | [E9] |
| 8 | Email outreach compliance (§11.5, §12.2) | Blueprint is **silent** on mailbox-provider sender requirements, which are the operative rules for email. | [E17] |
| 9 | §23 refs 14 (ministry rules page) and 15 (TRAI pages) | **Unverified**: hosts not reachable from this session. Ref 6 (OWASP agentic list) was confirmed to exist in search results. | [E28] |
| 10 | Log retention "30–90 days" (`PRIVACY_DATA_MAP.md` §2.5; an S00 deliverable, not the blueprint) | Possibly below a 180-day direction if it applies. **For counsel.** | [E18] |

## 11. First tickets (blueprint §18.3 shape; issue ids to be assigned by the orchestrator)

```yaml
- issue_id: "unassigned (research-runtime-recheck)"
  objective: "Decision record: confirm durable runtime and agent-SDK integration from primary sources"
  preconditions: ["S01 gate signed", "S02 gate signed", "primary vendor docs reachable"]
  owned_paths: ["docs/architecture/adr-0xx-runtime-recheck.md"]
  interfaces_to_preserve: ["repo adr-003 decisions 1-7", "repo adr-005", "repo adr-007 item 6"]
  constraints: ["design only", "no paid service", "frozen ADRs not edited"]
  negative_tests: ["plugin path: SDK tool call cannot reach a provider without the gateway (design proof)"]
  evidence_required: ["URLs read with dates", "alternatives table incl. a PostgreSQL-checkpointing engine"]
  done_when: "owner accepts the ADR at S03 entry"

- issue_id: "unassigned (research-evidence-claim-contract)"
  objective: "Design contracts for SourceRegisterEntry, SourceDocument, EvidenceItem, Claim and invariants P1-P6"
  preconditions: ["S04 gate signed", "decisive-claim definition ruled by owner"]
  owned_paths: ["packages/contracts/src/revenueos_contracts/evidence.py", "docs/contracts/schemas/evidence_*.json", "packages/contracts/tests/test_evidence*.py"]
  interfaces_to_preserve: ["revenueos.event.v1 (id-only payloads)", "GET /v1/evidence/{id}", "industry_pack_manifest.v1"]
  constraints: ["synthetic only", "no model-to-SQL write path", "integers only in JSON numbers"]
  negative_tests: ["claim without evidence", "cross-tenant evidence id", "quote not a substring", "hash mismatch", "expired evidence", "unregistered source"]
  evidence_required: ["contract test output", "golden vectors", "commit SHA"]
  done_when: "independent reviewer passes the contract suite and owner accepts"

- issue_id: "unassigned (research-labelled-set)"
  objective: "Specify and build the 200-profile blind set, 60-profile dev set and labelling protocol"
  preconditions: ["S04 gate signed", "pack qualification rubric v1 reviewed", "precision gate rule ruled by owner"]
  owned_paths: ["evals/datasets/b2b_services_v1/**", "evals/rubrics/b2b_services_v1/**"]
  interfaces_to_preserve: ["pack evaluation_suite: evals/b2b_services_v1"]
  constraints: ["synthetic only", "non-real identifier format", "blind set hidden from prompt authors", "no paid model spend"]
  negative_tests: ["identifier collides with a real format check", "profile without gold spans", "single-labelled profile"]
  evidence_required: ["dataset hash", "stratum counts", "labeller agreement statistic", "owner blind-label sample record"]
  done_when: "QA and owner sign the dataset card; H4 reviewer named"

- issue_id: "unassigned (research-synthetic-adapter)"
  objective: "Synthetic-corpus research adapter behind the gateway, reading only the source register"
  preconditions: ["evidence-claim contract done", "labelled set done", "SEC-028 and SEC-041 test specs current"]
  owned_paths: ["packages/integrations/research_synthetic/**", "packages/evidence/**", "tests/security/test_research_*.py"]
  interfaces_to_preserve: ["tool company_research.read", "capability evidence.read", "repo adr-005 execution path"]
  constraints: ["no network egress", "no real source", "no person-level data", "every read through the policy gateway"]
  negative_tests: ["unregistered source id", "class G/H/I entry refused at register load", "SSRF URLs", "injected-instruction documents", "look-alike entity merge"]
  evidence_required: ["executed test output", "eval report per section 8 of docs/roadmap/01_RESEARCH.md", "failure exemplars"]
  done_when: "S05 gate: independent reviewer PASS and owner H4 decision"

- issue_id: "unassigned (research-outreach-compliance-in)"
  objective: "Counsel question pack and requirement matrix for India email outreach, from primary texts"
  preconditions: ["S01 gate signed", "owner names the legal reviewer (H2/H5)"]
  owned_paths: ["docs/security/OUTREACH_COMPLIANCE_IN.md"]
  interfaces_to_preserve: ["PRIVACY_DATA_MAP.md IN-1..IN-12 (frozen; referenced, not edited)"]
  constraints: ["not legal advice", "no real recipient data", "primary sources only for cited rules"]
  negative_tests: ["each requirement row maps to a deny test planned for S07/S08"]
  evidence_required: ["gazette and regulator URLs read with dates", "reviewer name and date"]
  done_when: "legal reviewer answers IN-2, IN-3 and the email-basis question in writing"
```

## 12. Needs owner authorisation (nothing here is authorised today)

| Item | Gate |
|---|---|
| Any real research source or ingestion adapter (classes B–F) | G5; H5; D-13 |
| Paid model calls for evaluation runs | H4; OPEN-05; spend caps in `S01-ratified.md` §8 |
| Contract with a data provider or registry interface | H5; §12.2 checklist |
| Engaging legal counsel; relying on any statement in section 6 of this file | H2, H5 |
| Human labellers other than the owner and a named domain reviewer | H4 |
| Real email, real sender domain, DNS records for sender authentication | H5; G5 |
| Telephony, SMS, messaging apps, DLT registration | OPEN-11; separate pack gate after S11 |
| Runtime web access by any agent | G5; ADR-011 |
| Managed workflow service account | OPEN-04; H6 |
| Publishing any comparison with named competitors | H8; §20.2 |

## 13. Open questions for the owner

| Question (slug) | Recommended default |
|---|---|
| decisive-claim-definition: is "consumed by a hard filter or cited in reasons/disqualifiers" the definition? | Yes |
| precision-gate-rule: point estimate, or lower bound of a 95% interval? | Point estimate ≥85% **and** lower bound ≥75%, interval always reported; revisit when real data exists |
| blind-set-custody: who holds the 200-profile blind set? | QA role and owner; never the prompt author |
| gold-label-independence: may a model draft gold labels? | Only from rubric rules written by QA; owner and domain reviewer blind-label ≥50 |
| s05-real-dataset: does D-13 override G3's "approved dataset" completely? | Yes; S05 is synthetic-corpus only |
| person-data-in-s05: may S05 touch any person-level field? | No; organisation-level only until S07 |
| legal-form-filter: exclude proprietorships and partnerships from the pilot segment? | Yes |
| in-contact-basis-enum: which values may `basis` take for `IN`? | `consent_recorded` only; all else denied until counsel rules |
| pilot-date-vs-dpdp: assume S11 runs after 13/14 May 2027? | Yes; build to the full regime |
| unsubscribe-at-any-volume: require one-click unsubscribe and sender authentication below bulk thresholds? | Yes |
| log-retention-180: adopt 180 days in India pending counsel? | Hold the current proposal; ask counsel before S10 |
| runtime-alternative-record: record a PostgreSQL-checkpointing engine as a considered alternative? | Yes, in a new ADR at S03 |
| agents-plugin-use: use the GA workflow plugin for the agent SDK? | No until the gateway-authority proof exists |
| mcp-revision-pin: pin an MCP spec revision in the tool manifest? | Yes when the first MCP adapter is proposed; none in S05 |
| synthetic-identifier-format: what marks a synthetic CIN/GSTIN as non-real? | A documented prefix that fails the real format check |
| primary-source-recheck: who re-reads the section 14.2 sources from primary pages? | Ticket "research-outreach-compliance-in" and the S03 ADR; allow the hosts in the session network settings |

## 14. Sources

### 14.1 Repository paths read

`AGENTS.md`; `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (all sections);
`docs/decisions/S01-ratified.md` (§2–§8.8); `docs/product/PRODUCT_CHARTER.md`;
`docs/security/PRIVACY_DATA_MAP.md`; `docs/security/CAPABILITY_POLICY.md`, `THREAT_MODEL.md`,
`ADVERSARIAL_TESTS.md` (research-related rows); `docs/architecture/adr-003`, `adr-005`, `adr-007`,
`ADR_QUESTIONS.md` (rules and Q-01…Q-20); `docs/contracts/schemas/` (listing),
`docs/contracts/examples/industry_pack.b2b_technology_services.json`; directory listings of `apps/`,
`packages/`, `tests/`.

### 14.2 External sources (all accessed 2026-12-24 through search-result summaries; primary pages not read)

- E1 https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf
- E2 https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/
- E3 https://www.deccanherald.com/amp/story/india%2Fcentre-notifies-dpdp-rules-implementation-planned-in-phases-spread-over-12-18-months-3798465
- E4 https://www.dsci.in/files/content/knowledge-centre/2025/Insight-Brief-on-DPDP-Rules.pdf
- E5 https://pib.gov.in/PressReleasePage.aspx?PRID=2190655
- E6 https://www.india-briefing.com/news/india-dpdp-act-publicly-available-personal-data-46899.html/
- E7 https://law.asia/publicly-available-data-dpdpa/
- E8 https://iapp.org/news/a/scraping-public-data-in-india-innovation-enabler-or-privacy-threat-
- E9 https://elplaw.in/leadership/legitimate-use-and-its-probable-boundaries/ ; https://www.taxmann.com/post/blog/legitimate-uses-section-7-dpdp-act
- E10 https://www.livelaw.in/articles/interpreting-voluntarily-provided-section7a-dpdp-act-524783
- E11 https://trai.gov.in/sites/default/files/2025-02/Regulation_12022025.pdf ; https://cms.trai.gov.in/sites/default/files/2025-02/PR_No.11of2025.pdf
- E12 https://www.trai.gov.in/sites/default/files/2026-09/Regulation_18092026.pdf ; https://www.trai.gov.in/sites/default/files/2026-09/PR_No119of2026.pdf
- E13 https://www.corpseed.com/law-update/trai-commercial-communication-rules-2026 ; https://conventuslaw.com/report/india-trai-strengthens-rules-against-spam-calls-and-unsolicited-commercial-communications/ (which of these carries the November 2026 deferral was not confirmed)
- E14 https://egov.eletsonline.com/2026/11/trai-rules-and-dpdp-act-set-dual-consent-bars-for-marketing/
- E15 https://trai.gov.in/sites/default/files/IAMAI_18102024.pdf ; https://trai.gov.in/sites/default/files/NASSCOM_18102024.pdf ; https://www.devdiscourse.com/article/technology/3889742-iamai-alleges-trai-attempts-to-regulate-ott-platforms (stakeholder submissions, not the regulation)
- E16 https://cis-india.org/internet-governance/blog/anti-spam-laws-in-different-jurisdictions ; https://www.scconline.com/blog/post/2017/09/26/the-scam-of-spam-the-fallout-of-supreme-courts-decision-in-shreya-singhal-v-union-of-india/ ; https://tta.in/annual-maintenance-email-marketing-india/
- E17 https://support.google.com/a/answer/14229414 ; https://powerdmarc.com/bulk-email-sender-requirements/ (vendor summary)
- E18 https://www.linklaters.com/en/insights/blogs/digilinks/2022/may/india-new-and-onerous-cyber-security-framework-and-breach-reporting-obligations ; https://www.internetsociety.org/wp-content/uploads/2022/06/IIB-India-CERT-In-Directions-2022.pdf
- E19 https://law.asia/india-data-scraping-regulation/
- E20 https://modelcontextprotocol.io/specification/2026-07-28/changelog ; https://blog.modelcontextprotocol.io/posts/2026-07-28/ ; https://microsoft.github.io/mcp-azure-security-guide/whats-new/
- E21 https://www.linuxfoundation.org/press/a2a-protocol-surpasses-150-organizations-lands-in-major-cloud-platforms-and-sees-enterprise-production-use-in-first-year ; https://opensource.googleblog.com/2026/04/a-year-of-open-collaboration-celebrating-the-anniversary-of-a2a.html
- E22 https://temporal.io/blog/announcing-openai-agents-sdk-integration ; https://docs.temporal.io/develop/python/integrations/openai-agents-sdk ; https://temporal.io/blog/ai-framework-integrations
- E23 https://hackernoon.com/durable-execution-for-ai-agents-langgraph-dbos-inngest-and-temporal-compared ; https://resources.rework.com/tools/ai-data-infra/temporal-vs-inngest-vs-restate
- E24 https://docs.langchain.com/oss/python/langgraph/durable-execution ; https://docs.langchain.com/oss/python/langgraph/human-in-the-loop
- E25 https://openai.com/index/the-next-evolution-of-the-agents-sdk/
- E26 https://platform.claude.com/docs/en/build-with-claude/structured-outputs ; https://arxiv.org/pdf/2501.10868 ; https://arxiv.org/pdf/2602.12247
- E27 https://arxiv.org/pdf/2506.08837
- E28 https://genai.owasp.org/agentic-applications-2026/asi01-agent-goal-hijack/
- E29 https://arxiv.org/pdf/2305.14627 ; https://arxiv.org/pdf/2605.06635
- E30 https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
- E31 https://moj-analytical-services.github.io/splink/topic_guides/theory/probabilistic_vs_deterministic.html ; https://www.gov.uk/government/publications/joined-up-data-in-government-the-future-of-data-linking-methods/splink-mojs-open-source-library-for-probabilistic-record-linkage-at-scale
- E32 https://org-id.guide/list/IN-MCA ; https://en.wikipedia.org/wiki/Corporate_Identification_Number ; https://gitea.com/indiacos/india-business-identifier-formats
- E33 https://www.w3.org/TR/prov-primer/
- E34 https://www.salesforce.com/sales/prospecting/agent/ ; https://www.salesforce.com/in/news/stories/einstein-sales-agents-announcement/
- E35 https://www.hubspot.com/products/sales/ai-prospecting-agent ; https://knowledge.hubspot.com/ai/understand-breeze
- E36 https://learn.microsoft.com/en-us/dynamics365/sales/sales-qualification-agent-faq ; https://learn.microsoft.com/en-in/dynamics365/sales/configure-sales-qualification-agent
- E37 https://help.zoho.com/portal/en/kb/crm/zia-artificial-intelligence/agentic-ai/articles/zia-agents-in-zoho-crm ; https://cxtoday.com/zoho-zia-agents-what-are-they-and-what-can-they-do
- E38 https://outreach.io/resources/blog/ai-prospecting-agent-announcement ; https://outreach.io/resources/blog/february-2026-product-release ; https://www.salesloft.com/company/newsroom/spring-2025-ai-agents-launch
- E39 https://techcrunch.com/2025/03/24/a16z-and-benchmark-backed-11x-has-been-claiming-customers-it-doesnt-have
- E40 https://university.clay.com/docs/building-a-data-waterfall ; https://university.clay.com/fr/lessons/enriching-with-claygent
