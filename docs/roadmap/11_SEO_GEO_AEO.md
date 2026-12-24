# 11 — SEO, GEO and AEO for the future public surfaces

**Date:** 2026-12-24
**Status:** PROPOSAL - design only, not ratified, not implemented
**Author:** roadmap fan-out design agent (SEO/GEO/AEO area). Nothing here was built, run or published.

Terms. **SEO**: being crawled, indexed and ranked by search engines. **GEO** (generative engine
optimisation): being retrieved, cited and correctly described by AI assistants that answer with sources.
**AEO** (answer engine optimisation): being the source of a direct answer (answer box, AI summary).
Tags such as `PS-03` are local to this file; they are not registered IDs.

Marks on external claims (all accessed 2026-12-24): **(F)** page fetched; **(S)** only a search-engine
summary of the page was read, because this session's network blocked the host; **(R)** recalled, not
re-checked today. Re-check (S) and (R) claims before acting on them.

## 1. Scope

Covers the surfaces the product will one day show to the public: marketing site, documentation, public
API reference, changelog, trust and security pages. For those it defines the content architecture,
the technical requirements, the policy for AI crawlers, the rule that every public claim needs
evidence, and how to measure results. It also covers the opposite duty: the authenticated multi-tenant
application must never be indexed, cached publicly or readable by crawlers.

Rests on blueprint §0.2 (promise versus reality), §0.3, §1.3 (PWA, WCAG 2.2 AA, English/Tamil later),
§11.2 items 9, 10 and 14, §11.6 last bullet (attestations are "earned/contracted, not claimed"),
§13.3 and §23 (numbers are proposals), §16.1 note (no enterprise claim from self-testing), §18.2 item 7
(release notes after each sprint), §20.1–20.3 and §24; `docs/product/PRODUCT_CHARTER.md` §1, §5, §7,
§8; `docs/product/GLOSSARY.md`.

Does not cover: in-app UX (see `docs/product/UX_CONTRACT.md`), paid advertising, email or social
campaigns (real campaigns are not authorized), sales collateral, or the operator-facing help inside
the app. It does not choose a site generator, host or domain.

**The blueprint plans no public site.** A search of `docs/`, `AGENTS.md` and `README.md` for marketing
site, website, landing page, robots, noindex, sitemap, crawler and llms.txt found nothing. No sprint in
§16.2 builds one and no gate in §16.5 covers publishing one. §5.1 and §9 propose where it fits.

## 2. Current state (what S00/S01 already provide)

| Item | Evidence | Meaning for this area |
|---|---|---|
| Only status statement | `README.md`: "design baseline, not implemented, not production-certified"; "Current stage: S00 complete — awaiting owner sign-off" | The first sentence is the only claim that may be made today. The second is stale against `docs/evidence/S01_GATE.md` (S01 evidence recorded, awaiting sign-off): a first example of claim drift. |
| Canonical product sentence | `PRODUCT_CHARTER.md` §1 (charter is DRAFT) | Reusable as the one-sentence definition once the charter is signed. |
| Vocabulary | `GLOSSARY.md` (DRAFT), 37 terms with blueprint references | Source for public entity definitions. Many terms are internal (`ErrorV1`, RLS) and should not all be published. |
| Data class for public docs | Charter §5: "C0 Public — Published product docs — No restriction" | Public pages may hold only C0 content. |
| Claim limits | Charter §7 last bullet; blueprint §0.2, §16.1, §20.2 | "Enterprise-ready", "certified", "all industries" are barred until evidence exists. |
| API never publicly cacheable | `apps/api/src/revenueos_api/app.py` adds `cache-control: no-store` and `x-content-type-options: nosniff` to every response; asserted in `apps/api/tests/test_app_unit.py`; `docs/architecture/API_DESIGN.md` | Satisfies "no tenant data in a cacheable response" for the S01 API. |
| API docs endpoints off | `app.py`: `docs_url=None, redoc_url=None, openapi_url=None`; `API_DESIGN.md` | No live `/openapi.json`. A public reference must come from a build-time export, which does not exist yet (no OpenAPI file is tracked in git). |
| No data without a token | `API_DESIGN.md`: 401 for unauthenticated, 404 for unknown paths | Authentication, not robots rules, is the access control. Good. |
| JSON Schemas and synthetic examples | `docs/contracts/schemas/*.v1.json`, `docs/contracts/examples/*.json` | Candidate inputs for a public reference; examples are synthetic. |
| Service-worker cache rule | `UX_CONTRACT.md` §9 item 6: shell only, never `/v1/*` | Design requirement for S06; nothing built. |
| Evidence format | Blueprint §17.4; `docs/evidence/S00_GATE.md`, `S01_GATE.md` | Gate records are the evidence a public claim would link to. |

Not present anywhere: robots rules, `X-Robots-Tag`, a claims register, release notes or changelog file,
a public glossary, a bot policy, any measurement baseline. `/robots.txt` on the API returns 404 today
(the "any other path is 404" rule in `API_DESIGN.md`); under RFC 9309 a 4xx robots.txt lets a crawler
fetch anything (R) [E20], so the API currently sends no crawler signal at all.

Unverified: whether the GitHub repository is public. If it is, the repository is already a public
surface that search engines and AI crawlers can read, including the threat model and security test
list. I did not check, because that would put the repository name in a URL.

## 3. Gaps and risks, ranked

| Rank | Gap or risk | Why it ranks here | Control proposed |
|---|---|---|---|
| 1 | Over-claiming: a page, a structured-data field or an assistant's answer says "enterprise-ready", "secure", "certified" or quotes a number that no gate supports | Directly contradicts blueprint §0.2, §16.1, §20.2; legal exposure in the pilot market [E38]; AI answers repeat and outlive the claim | Claims register and build-time claims lint (§7) |
| 2 | Private content reachable by crawlers: staging or preview site, draft pages, internal API routes in the reference, tenant strings in URLs, titles or caches | One leak is a tenancy incident (blueprint §17.2 blocker) | Separation contract and canary tests (§5.2) |
| 3 | Authenticated app indexed or cached at the edge | Same class as rank 2; cheap to prevent if designed before S06/S10 | `PS-01`..`PS-08` |
| 4 | Hidden or injected text aimed at AI systems, written by us or planted about us | Violates Bing guidelines [E35] and Google hidden-text policy [E5]; shown to work on a live product [E36][E37], so it will be tempting | Prohibition, lint, no user-generated content (§6.4) |
| 5 | Spending effort on GEO tactics with weak evidence (llms.txt, schema for citations, "chunking") | Google says they are not needed [E1]; studies show little or no effect [E24][E30] | Evidence grades (§6.1); do only what is cheap or independently useful |
| 6 | No reliable measurement of AI answers | Outputs vary run to run [E33]; most assistants publish no impression data | Fixed prompt panel with repeats; state limits (§8) |
| 7 | Stale facts: an assistant repeats "not implemented" after a gate passes, or "pilot" after release | Model training data is frozen; cannot be corrected at source | Dated "as of" statements, one canonical status page, changelog |
| 8 | Product name is a common phrase; other products or concepts may share it | Assistants may merge entities. Unverified: I was not allowed to search the name | Owner decision on name, legal entity and domain (§12) |
| 9 | Site content generated at scale by agents | Google "scaled content abuse" policy [E5]; also contradicts §20.2 | Human review of every page; no programmatic pages |
| 10 | Vendor rules change (bot names, robots behaviour, reports) | Trade press reports OpenAI changed its bot documentation [E17] in Dec 2025 and Apr 2026 (S) | Dated bot registry, quarterly review |

## 4. Content and information architecture

### 4.1 Page types

"Earliest" is the earliest gate after which the page may be **published**, under the default in §5.1.
Drafting in the repository can start earlier.

| Page type | Questions it answers | Entities and terms | Earliest | Evidence it must link |
|---|---|---|---|---|
| Home / what it is | What is this? Who is it for? What is its status today? | Product (charter §1 sentence), supported industry pack | First publication (H6 default) | Status page |
| Status and evidence | What is built, tested, by whom, when? What is not? | Release stages G0–G7 in plain words | First publication | Each signed gate record, commit SHA |
| How it works | What does "agent-native" mean? How are actions approved, stopped, audited? | Goal, approval, policy/tool gateway, risk tier, business truth, kill switch, provider receipt | First publication; each feature labelled "designed" or "implemented and tested" | Gate that tested it |
| Glossary | What does term X mean here? | One definition per term, one stable anchor each | First publication | Glossary source |
| Guides (docs) | How do I do task X? | Only features that exist | Per feature, after its gate | Gate record |
| API reference | What endpoints, fields, errors exist? | Public endpoints only, versioned | When an external developer audience exists; owner decision | OpenAPI export commit |
| Changelog | What changed, when? | Dated entries from sprint release notes (§18.2 item 7) | First publication | Release note, commit SHA |
| Security and trust | How is tenant data isolated? Who tested it? How do I report a vulnerability? | Controls stated as design or as tested; `security.txt` contact (R) [E20] | First publication for design and disclosure contact; test results after H6 | H6 certificate, tester's permission |
| Legal | Privacy notice for site visitors, terms | Legal entity | First publication | Legal review |
| Pilot results | What happened in the pilot? | Verified qualified meeting (owner-ratified definition) | H7 | Pilot acceptance report, customer's written consent |
| Pricing, SLA | What does it cost? What is promised? | INR prices; SLA terms | H8 (§20.3) | Signed release record |
| Certifications | Which audits passed? | Named standard, scope, date, auditor | G7, per attestation | The external report |

Pages that must **not** exist: generated "product for {industry} in {city}" pages; review, rating or
testimonial widgets; named-competitor comparisons without evidence and legal review; a public chat
widget connected to product agents (an unauthenticated agent surface outside the policy/tool gateway);
any page for an industry pack that has no release status (§20.2).

### 4.2 Terminology rules

1. One canonical sentence defines the product (charter §1, once signed). The home page, meta
   description, structured data, docs index and README use the same sentence.
2. Public terms come from `GLOSSARY.md`. A term gets a public page only if an outside reader needs it;
   proposed first set: goal, approval, agent principal, policy/tool gateway, risk tier, business truth,
   evidence item, provider receipt, kill switch, suppression, industry pack, tenant, synthetic data.
3. One term, one meaning, one spelling. Banned synonyms (proposal): "AI employee", "autopilot",
   "fully autonomous". "Autonomous" always carries "within explicit grants" (§0.2). "Agent-native" is
   not a widely defined term (my assessment), so every page defines it on first use.
4. Status words have fixed meanings: **designed** (document exists), **implemented and tested**
   (gate signed, link given), **measured** (number with method, date, sample), **independently
   assessed** (named third party). Sandbox numbers carry the label "simulated" (charter §6.1 item 6).

## 5. Technical requirements

### 5.1 Where the site fits

Proposal: a side track, called **PUB** here, that never blocks S02–S12 and has four steps.

| Step | What | When | Authorization |
|---|---|---|---|
| PUB-0 | Content sources in the repo: claims register, public glossary, bot registry, separation contract | From S02, docs only | Covered by "design, local code" |
| PUB-1 | Local static build with all lints; never deployed | Alongside S06 (frontend toolchain arrives) | Covered; new path needs an ADR (§15.3) |
| PUB-2 | Private preview behind authentication | S10 | Needs owner authorization (cloud provisioning) |
| PUB-3 | Publication, in tiers: status-honest pages after H6; pilot pages after H7; pricing and SLA after H8; attestations at G7 | S10 onward | Needs owner authorization, each tier |

### 5.2 Separation of the authenticated application (binding on S06, S09, S10)

| Tag | Requirement |
|---|---|
| PS-01 | Public site, app shell, API and admin plane are separate origins. The public site is static, sets no cookies, and makes no request to the app or API. App session cookies are host-only. |
| PS-02 | Every response from the app shell, API and admin origins carries `X-Robots-Tag: noindex, nofollow`; HTML shells also carry the robots meta tag. Google documents both forms (S) [E3]. |
| PS-03 | App-shell origin: do not disallow crawling in robots.txt, because a crawler blocked by robots.txt never sees `noindex` and the URL can still be listed (S) [E3][E4]. The API origin serves no HTML; it serves `robots.txt` with `Disallow: /`. The admin plane is not reachable from the public internet at all (§1.1 "isolated admin control plane"). Robots rules are "not a form of access authorization" (S) [E20]; they never replace PS-04. |
| PS-04 | No tenant data without authentication, on any origin, for any user agent. Unauthenticated responses contain no tenant bytes (already true for S01). |
| PS-05 | Every authenticated response is `Cache-Control: no-store` (already true for S01). The edge never caches app or API responses, keyed or not. Test for path-confusion caching (a request for `/v1/goals/{id}/x.css` must not produce a cacheable copy). |
| PS-06 | No tenant data in URL paths beyond opaque IDs, in page titles, in link-preview tags, in the web manifest, in push text (§1.3) or in `Referer` (app sets `Referrer-Policy: no-referrer`). |
| PS-07 | Signed artifact links (§11.2 item 9) are short-lived, `noindex`, `no-store`, and never appear in any sitemap or public page. |
| PS-08 | Staging and preview origins require authentication on every path. `noindex` alone is not accepted. They appear in no sitemap, no public DNS listing the team controls, no public page. |
| PS-09 | The public build contains no draft pages, source maps, internal hostnames, internal or admin endpoints, real personal data, or secrets. `robots.txt` never lists a path to hide it. |
| PS-10 | Screenshots and examples use the synthetic tenants only and are labelled synthetic. |

Negative tests the gates should require (design now, run when the surface exists):

- Seed the synthetic tenant with canary strings. Fetch every app and API route without credentials as
  a search bot, an AI bot and a link unfurler: no canary, correct status, `no-store`, `X-Robots-Tag`.
- Request an authenticated URL through the edge with a token, then without: no body is replayed.
- Grep the public build, sitemap, search index and Markdown mirror for canaries, seed tenant IDs,
  internal hostnames, key material, and e-mail or phone patterns outside an allowlist.
- Every sitemap URL returns 200, self-canonical, indexable; unlisted paths 404; staging paths 401.

### 5.3 Public site requirements

| Topic | Requirement | Basis |
|---|---|---|
| Rendering | All content in the server-sent HTML; the page is complete with JavaScript off. | Grade C (§6.1 scale): a vendor log study found major AI crawlers fetched but did not execute JavaScript (S, Dec 2024) [E31]; operators do not document rendering. It also helps accessibility and speed. |
| URLs | Lowercase, stable, no query parameters for content, one trailing-slash rule, 301 for moves, a redirect map kept in the repo. Heading anchors are stable IDs that never change once published. | Practice; needed for §6.2 |
| Canonical | Every page has a self-referencing canonical. Versioned docs: the latest version is canonical; old versions stay reachable, `noindex`, with a visible "old version" banner. | My recommendation; Google's canonical documentation was not read today |
| Sitemap | XML sitemap generated from the published set only. `lastmod` is the date of the last significant content change, taken from git, never the build time. Omit `priority` and `changefreq`. | Google uses `lastmod` only if consistently accurate and ignores the other two (S) [E12] |
| Structured data | JSON-LD generated from the same source as the visible text, so it cannot say more than the page. Types: `Organization`, `WebSite`, `BreadcrumbList`, `TechArticle` for guides, `APIReference` for the reference, `DefinedTerm` (R) for glossary entries, `SoftwareApplication` for the product without rating or review. | Markup must match visible content (S) [E2][E6]. `Organization` has no required properties (S) [E9]. Google's software-app rich result requires a price and a rating or review (S) [E8]; we have neither, so we accept no rich result rather than invent them. `WebAPI` is still a pending schema.org term (S) [E41]. |
| Never marked up | `Review`, `AggregateRating`, `FAQPage` as a tactic. | Reviews of oneself on one's own site are "self-serving" and ineligible (S) [E7]; Google restricted FAQ rich results in 2023 and reportedly retired them in 2026 (S) [E10]. Visible question-and-answer text is still fine. |
| Performance | Budget at build time: static HTML, no third-party scripts, no layout shift from late-loading media. Field targets after launch are the "good" Core Web Vitals at the 75th percentile: LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1. | (S) [E16]. No measurement exists yet. |
| Accessibility | WCAG 2.2 AA, as the blueprint targets for the app (§1.3): semantic headings, text alternatives, keyboard path, contrast, captions and transcripts for any media. Automated scan in the build plus a manual keyboard and screen-reader pass per release. | Blueprint §1.3 |
| Pilot-market internationalisation | English for India (`en-IN`) first. Tamil (`ta-IN`) is an owner decision, and only when a human translator and a second reader have reviewed each page; no machine-translated page is published unreviewed. `hreflang` for each pair plus `x-default`; `lang` attribute set; prices in INR formatted from integer paise; ISO dates. No redirect by visitor IP. | Blueprint §1.3 ("English/Tamil later"), charter §2 (jurisdiction IN); hreflang forms (S) [E13]; IP-redirect advice (R) |
| Visitor privacy | No third-party analytics, advertising tags or fingerprinting by default. Server logs with truncated IP and short retention. Any cookie or analytics beyond that needs legal review under the DPDP Act and Rules. | Blueprint §11.5; safest default |
| Security headers | HTTPS only, HSTS, strict CSP without inline script, `frame-ancestors 'none'`, no mixed content. `/.well-known/security.txt` with a monitored contact. | Mirrors `UX_CONTRACT.md` §9 item 17; RFC 9116 (R) |
| No cloaking | Bots and people receive the same content at the same URL. Verified-bot status changes nothing a client is served. | Google spam policies (S) [E5] |

## 6. GEO and AEO specifics

### 6.1 Evidence grades for tactics

Grades: **A** the system's operator documents it, or it is a standard. **B** peer-reviewed or clearly
methodical study, limited to its test setting. **C** vendor or practitioner study with a stated method.
**D** opinion or no evidence.

| Tactic | Grade | What the evidence says | Decision |
|---|---|---|---|
| Be indexed and snippet-eligible in ordinary search | A (Google) | Google says its AI features rest on its core Search systems; a page qualifies as a supporting link if indexed and snippet-eligible; no extra technical requirement (S) [E1] | Do. This is the main lever. |
| Allow each assistant's search and retrieval bots | A | OpenAI: sites opted out of `OAI-SearchBot` do not appear in ChatGPT search answers (S) [E17]. Anthropic: blocking `Claude-SearchBot` or `Claude-User` "may reduce visibility" (F) [E18] | Do, on the public origin only. |
| Claims with sources, quotations, statistics | B, conflicting | KDD 2024 paper: up to 40% more visibility on its benchmark, up to 37% on one live engine, varying by domain (S, abstract) [E27]; a secondary summary gives per-method figures and says keyword stuffing made results worse [E28]. A 2026 lab study, reported as accepted at NeurIPS 2026, found such edits barely changed whether a page was cited (S, trade press; I could not locate the paper) [E29] | Do, because §7 requires sourced claims anyway. Expect no visibility gain. Never add a statistic to gain visibility. |
| Structured data to gain AI citations | C, negative | Vendor matched study of 1,885 pages: no uplift after adding JSON-LD (S) [E30]. Google: no special markup needed (S) [E1] | Use structured data for search features and consistency only (§5.3). |
| `llms.txt` | D for search; C for coding agents | Proposal from 2024, not a standard (R) [E23]. Google states Search does not use it (S) [E1][E25]. Vendor log study of 137K domains: 97% of valid files received no request in a month; readers were mostly tools, not answer engines (S) [E24] | Optional, low priority. Generate it from the docs index if the build makes it free. Do not count it as a visibility measure. |
| Markdown mirror of docs (`.md` URLs or `Accept: text/markdown`) | D for search; plausible for developer agents | Google: Markdown not needed for AI search (S) [E1]. A CDN vendor ships conversion on request and reports 3.9% of scanned sites pass content negotiation (S) [E26] | Offer for docs and API reference only, generated from the same source, each with `Link: rel="canonical"` to the HTML page and `X-Robots-Tag: noindex`. |
| OpenAPI description of the public API | A as a format; no visibility evidence | Machine-readable contract; the project already commits to generated OpenAPI (ADR-002, blueprint §17.1) | Do when a public API audience exists. Value is correctness, not ranking. |
| Splitting pages into small "chunks" for AI | A, negative | Google lists it as not required (S, via trade summaries of [E1]) | Do not. Write well-structured pages. |
| Accurate freshness signals (`lastmod`, change notification to Bing) | A | Google (S) [E12]; Bing ties IndexNow to freshness in AI answers (S) [E43] | Do `lastmod`; IndexNow is an owner decision at PUB-3. |
| Third-party mentions, directory listings, encyclopedia entries | D | Practitioner opinion only | Do nothing manufactured. Real coverage follows real results. |

### 6.2 Making pages quotable and verifiable

1. One claim per sentence, with the subject named, so a quoted sentence is true out of context.
2. Every factual claim that is not self-evident links to its evidence (§7) and carries an "as of" date.
3. Numbers state unit, method, sample size and period next to the number, not in a footnote.
4. Each heading has a permanent anchor; each glossary term and each changelog entry has its own URL.
5. Each page shows "last reviewed" and "last changed" dates taken from git.
6. The status page is the single source for the product's stage; other pages link to it.
7. Limits are stated as plainly as capabilities ("no real outbound contact before H5").

### 6.3 AI crawler policy for the public origin

Three classes, expressed as explicit per-agent groups in `robots.txt`, generated from a registry file
that records, per token, the operator, the class, the operator's documentation URL and the date checked.

| Class | Tokens (as documented on the dates checked) | Policy |
|---|---|---|
| Search indexing | `Googlebot`, `Bingbot`, `OAI-SearchBot` [E17], `Claude-SearchBot` [E18], `PerplexityBot` [E19] | Allow |
| Fetch on a user's request | `ChatGPT-User` [E17], `Claude-User` [E18], `Perplexity-User` [E19] | Allow. OpenAI's documentation reportedly no longer says `ChatGPT-User` obeys robots.txt (S) [E17]; assume these fetch regardless. |
| Model training | `GPTBot` [E17], `ClaudeBot` [E18], `Google-Extended` [E11], `Applebot-Extended`, `CCBot`, `Meta-ExternalAgent` [E42] | Owner decision. Until decided: disallow (restrictive default). My recommendation: allow, because the content is C0 public by charter §5 and blocking does not affect search inclusion (`Google-Extended` is not a Search ranking or inclusion signal (S) [E11]). |

Rules: (a) robots rules are requests, not controls. One operator has been accused of crawling past them
and denies it (S) [E19]. So nothing private may sit on the public origin (PS-09). (b) Do not rely on
user-agent strings to identify a bot. Use the operator's published IP ranges or reverse-and-forward DNS
(S) [E14]; signed bot requests are an IETF draft, not a standard (S) [E22]. Identification is for log
analysis only. (c) The usage-preference signals under IETF work (`Content-Usage`, vocabulary drafts) are
unfinished drafts (S) [E21]; Anthropic says it will honor a "no AI training" signal based on that work
(F) [E18]. Adopt only after an RFC is published. (d) Re-check the registry every quarter and whenever
an operator changes its documentation.

### 6.4 Prompt-injection and manipulation rules

- No text addressed to AI systems, no hidden text (zero size, zero opacity, same colour as background,
  off-screen, HTML comments carrying instructions, zero-width characters), no instructions in alt text
  or metadata. Bing's guidelines prohibit prompt-injection content and allow demotion or delisting (S)
  [E35]; Google treats hidden text as spam (S) [E5]. A newspaper test changed a live AI search product's
  summaries with hidden text (S) [E36], and a paper showed inserted text can raise a product's rank in
  model recommendations [E37]. The build runs a hidden-text and instruction-phrase lint and fails on a hit.
- No user-generated or third-party text on public pages (comments, forums, embedded reviews) until a
  moderation design exists; such text is a carrier for injection against other people's assistants.
- The product's own research agents treat the public site like any other web page: untrusted evidence
  (blueprint §6.4; `docs/security/THREAT_MODEL.md` ADV-3). Our pages get no special trust.
- If a third party plants false content about the product, the response is to publish and date the
  correct facts and to use the operator's reporting channel. Never counter-inject.

## 7. Honesty and compliance policy for claims

**Rule.** A sentence that states what the product does, how well, for whom, or what others say about it
is a claim. A claim may be published only if it has a row in the claims register, the row's evidence
exists, and the row's gate is signed.

Claims register (proposed file, one row per claim):

| Field | Content |
|---|---|
| `claim_id`, `text` | Stable slug; the exact published wording |
| `class` | designed / implemented and tested / measured / independently assessed / commercial |
| `evidence` | Repository path, section and commit SHA of a signed gate record, or the identifier of an external report |
| `gate` | The human gate (H0–H8) or stage (G0–G7) that must be signed first |
| `as_of`, `review_by` | Date the evidence was produced; date after which the claim is withdrawn unless re-confirmed |
| `pages` | Every URL and structured-data field that uses the text |
| `approved_by` | Claims reviewer and owner, with date |

What may be said at each point (default; the owner can only narrow it):

| Point reached | May say | May not say |
|---|---|---|
| Today | "Design baseline. Not implemented. Not production-certified." | Anything else |
| S01 gate signed | "Goal intake with tenant isolation is built and tested locally on synthetic data", linked to the gate record and stating that review so far is by AI reviewers with human security review pending (`S00_GATE.md`) | "Secure", "tested" without qualification |
| G4 | Sandbox demonstration results, labelled simulated | Meetings, replies or customers as real |
| H6 | "Penetration test by {named tester}, {date}, scope {x}", with the tester's permission | "Certified", "compliant" |
| H7 | Pilot numbers exactly as in the acceptance report, with sample and period, with the customer's written consent | Generalised ROI, logos without consent |
| H8 | Availability within signed scope, pricing, support terms | "Enterprise-ready" unless the S12 record says so with evidence |
| G7 | Each attestation as actually obtained, with scope and date | Attestations in progress as if held |

Never published, at any stage: invented or paid-for reviews, testimonials, ratings, user counts,
statistics or comparisons; customer names or logos without written consent; SLO targets presented as
achieved (§13.3); "all industries" (§20.2); legal-compliance statements without named legal review.
India's 2022 guidelines define misleading advertisements and the regulator can fine for them (S) [E38];
India has a voluntary standard on online reviews (S) [E39]; the US has a binding rule against fake
reviews and testimonials, including AI-generated ones (S) [E40]. Counsel must confirm which apply.

**Review step before any publication** (proposal; mirrors "the security reviewer is never the implementer"):

1. Author prepares pages and register rows. The build passes every lint (claims, banned words, hidden
   text, structured data equals visible text, canary grep, links).
2. Claims reviewer, not the author, checks each row against its evidence; unsigned gate means rejected.
3. Security reviewer checks for leakage (PS-09) and for content that helps an attacker.
4. Legal review for pages with commercial, privacy or compliance statements.
5. Owner signs a publication record in `docs/evidence/` (commit, page set, register version,
   objections). No signature, no publication. Withdrawing a claim follows the same path.

## 8. Measurement

| Track | Source | Limits |
|---|---|---|
| Index coverage, queries, clicks | Google Search Console, Bing Webmaster Tools | Needs site verification; data starts at launch |
| Google AI features | Search Console generative AI performance report: impressions for AI Overviews and AI Mode by page, country, device; data from 18 May 2026; reported worldwide since 31 Aug 2026 (S) [E15] | Sources conflict on whether clicks and queries are included (S) [E15] |
| Microsoft AI answers | Bing Webmaster Tools "AI Performance" (public preview, Feb 2026): citations, cited pages, grounding queries (S) [E34] | Citations are not clicks; partner coverage undisclosed |
| Crawler activity | Own server logs by verified bot (§6.3) | Shows fetches, not use in answers |
| Referrals from assistants | Referrer and landing-page logs | Many assistant clients send no referrer (my assumption); undercounts |
| Answer accuracy | Fixed prompt panel, below | Small sample; manual scoring |

Cannot be measured reliably today: share of AI answers that mention the product (outputs differ between
identical runs; one vendor-affiliated study found under 1 in 100 repeated runs returned the same brand
list (S) [E33]); impressions inside ChatGPT, Claude or Perplexity (no publisher report found); whether
content was used in training; the causal effect of any single GEO tactic. Assistant citations are also
often wrong: a 2025 study found incorrect answers in more than 60% of 1,600 citation queries across
eight tools (S) [E32], so "cited" does not mean "described correctly".

**Prompt panel.** A fixed, versioned list of about 30 prompts in four groups: what the product is; its
status and safety ("is it production-ready?", "is it certified?"); category questions that do not name
it; how-to questions answered by the docs. Each prompt is run several times per assistant per period,
because of run-to-run variance. For each answer record: date, assistant and model label, full text,
cited URLs, whether the product appears, and a score against the claims register (correct, outdated,
false, over-claim). Headline metric: share of answers containing a false or over-claimed statement.

**Baseline plan.** T0, before first publication: one panel run; expected result is that assistants do
not know the product or confuse it with others (unverified). T1, 30 days after publication; then
quarterly and after each gate. Running the panel sends the product name to third parties and may cost
money, so it needs owner authorization (§11). Prompts never contain tenant, customer or personal data.

## 9. Plan by stage

| Stage | Contracts and interfaces to design | Negative cases to test | Gate evidence | Depends on |
|---|---|---|---|---|
| S02 | Claims register schema; public glossary source; bot registry format; separation contract `PS-01..10`; header contract for `X-Robots-Tag` and the API `robots.txt` route (a change to the "any other path is 404" rule, so it needs an owner ruling); build-time OpenAPI export with public/internal tagging | Claim with unsigned gate rejected; untagged or internal route fails the export; example containing non-synthetic-looking data fails; header missing on any response including 401, 404, 405, 503 | Lint output on fixtures; contract test output | Contracts, security |
| S04–S05 | Rule that research agents treat the product's own public pages as untrusted evidence | Injection text on a mock "own site" page does not alter a plan | Row in the injection eval suite | AI agents, security |
| S06 | App-shell headers and meta (`PS-02`, `PS-03`, `PS-06`); manifest and link-preview content; service worker excludes `/v1/*` (already in `UX_CONTRACT.md`) | Canary crawl of the shell as three user agents; shared app URL unfurls to a generic title; no tenant string in manifest or cache storage | Test output in the S06 gate record | Frontend, UX |
| S06 (parallel) | PUB-1 local static build: page templates, structured-data generator, sitemap, redirects, hidden-text lint, accessibility scan | Draft page excluded from output and sitemap; JSON-LD value absent from visible text fails; hidden text fails; missing `lang` or alt fails | Build log; no deployment | Frontend, docs |
| S09 | Independent check of `PS-04`, `PS-07`; audit-export and artifact links | Unauthenticated fetch of every route returns no tenant bytes; expired signed link returns 403/404 and is `noindex` | Independent tester's output | Identity, security |
| S10 | Edge and cache rules (`PS-05`, `PS-08`); private preview (PUB-2); bot handling at the edge does not block allowed search bots on the public origin only | Path-confusion cache test; token-then-anonymous test; unauthenticated staging request is 401; preview absent from any sitemap | Edge config review and test output in the H6 certificate | SRE, security |
| S10–S11 | Prompt panel and scoring sheet (§8), defined before T0; PUB-3 tier 1 (after H6), then pilot page (after H7) | Publication without a signed record is impossible in the release procedure; pilot number differs from report fails review | Signed publication record; T0 and T1 panel results | Owner, legal, customer |
| S12 | Claims register audit as part of "enterprise claims supported by evidence" (§16.2 S12 exit gate) | Every live claim maps to signed evidence; expired `review_by` rows are withdrawn | Register export attached to the H8 record | Release governance |

## 10. First tickets

IDs are placeholders; the orchestrator assigns real ones. None can start before the S01 gate is signed.
The bot registry belongs to the separation-contract ticket; the prompt panel is defined later (§9).

```yaml
issue_id: "PUB-claims-register (placeholder)"
objective: "Define the claims register, status vocabulary and banned-claims list, with a fixture set"
preconditions: ["S01 gate signed", "owner accepts a docs/public/ path (ADR per blueprint 15.3)"]
owned_paths: ["docs/public/CLAIMS_REGISTER.md", "docs/public/CLAIMS_POLICY.md"]
interfaces_to_preserve: ["README status line wording", "GLOSSARY.md terms", "gate record format (blueprint 17.4)"]
constraints: ["docs only", "no publication", "no claim row beyond what a signed gate supports"]
negative_tests: ["row citing an unsigned gate", "row with no as_of date", "banned word in text", "number without method or sample"]
evidence_required: ["register with the rows valid today", "reviewer notes from someone other than the author"]
done_when: "claims reviewer and owner accept the schema and the initial rows"
---
issue_id: "PUB-separation-contract (placeholder)"
objective: "Write the crawler and cache separation contract (PS-01..PS-10) with its test list for S06, S09, S10"
preconditions: ["S01 gate signed"]
owned_paths: ["docs/public/SEPARATION_CONTRACT.md", "docs/public/BOT_REGISTRY.md"]
interfaces_to_preserve: ["cache-control: no-store on every API response", "401/404 behaviour in API_DESIGN.md", "UX_CONTRACT.md security items"]
constraints: ["design only", "robots rules never described as access control", "safest default where a vendor behaviour is unverified"]
negative_tests: ["canary crawl unauthenticated", "token-then-anonymous through a cache", "path-confusion cache", "staging reachable without auth", "tenant string in title, manifest or link preview", "bot token without a primary source and date checked"]
evidence_required: ["contract text", "test list mapped to stages", "security reviewer comments"]
done_when: "security reviewer (not the author) and owner accept it as binding input to S06, S09, S10"
---
issue_id: "PUB-api-crawler-headers (placeholder)"
objective: "Propose, then after an owner ruling implement, X-Robots-Tag on every API response and a static robots.txt on the API origin"
preconditions: ["S01 gate signed", "owner ruling on the change to the 'any other path is 404' rule", "contract amendment reviewed"]
owned_paths: ["the API contract document the orchestrator designates (not a frozen record)", "apps/api/src/revenueos_api/app.py", "apps/api/tests/**"]
interfaces_to_preserve: ["POST /v1/goals", "GET /v1/goals/{id}", "ErrorV1 bodies", "no-store and nosniff headers", "error precedence order"]
constraints: ["no new route other than GET /robots.txt", "robots.txt body is constant and reveals no paths", "no behaviour varies by user agent"]
negative_tests: ["header present on 200, 202, 401, 403, 404, 405, 413, 429, 503", "robots.txt identical with and without a token", "robots.txt with POST returns 405", "no tenant bytes in any unauthenticated response"]
evidence_required: ["executed test output", "commit SHA", "security review of the diff"]
done_when: "independent reviewer and owner sign it within the S02 gate"
---
issue_id: "PUB-openapi-export (placeholder)"
objective: "Design a build-time OpenAPI export for a future public reference, with every route tagged public or internal"
preconditions: ["S01 gate signed", "S02 contract freeze step defined"]
owned_paths: ["docs/public/API_REFERENCE_EXPORT.md"]
interfaces_to_preserve: ["openapi_url=None at runtime", "docs/contracts/schemas/*.v1.json", "synthetic examples in docs/contracts/examples"]
constraints: ["design only", "export is a file, never a live endpoint", "internal, admin, webhook and health-ready routes excluded by default"]
negative_tests: ["untagged route fails the export", "internal route present in output", "example with data outside the synthetic allowlist", "server URL naming a real host"]
evidence_required: ["design doc", "tagging rule", "list of S01 routes with proposed tags"]
done_when: "architecture and security reviewers accept; implementation ticket raised for the stage that freezes contracts"
```

## 11. Needs owner authorization

| Item | Why not authorized today | Covering gate |
|---|---|---|
| Registering a domain, hosting, CDN, DNS for any public or preview site | Cloud provisioning, production deployment | H6 for preview; H6/H7/H8 per tier for publication. The blueprint names no gate for a public site; this mapping is a proposal. |
| Publishing any page, including a one-line "coming soon" | Production deployment; public claim | Publication record signed by the owner; H6 at earliest by default |
| Verifying the site in Search Console or Bing Webmaster Tools; IndexNow | External accounts and effects | Same as publication |
| Running the prompt panel against external assistants | Sends the product name to third parties; possible paid spend | Owner decision; if automated, through the policy/tool gateway |
| Naming a pilot customer, logo, quote or result | Private customer data; real campaign | H7 plus the customer's written consent |
| Pricing, SLA, support promises | Commercial commitments | H8 |
| Stating a penetration test, audit or certification | Must be earned (§11.6) | H6, G7 |
| Third-party analytics or cookies on the site | Personal data of visitors | Legal review before publication |
| Making the repository public, or publishing the threat model or security test list | Disclosure decision | Owner and security reviewer |

## 12. Open questions for the owner

| Question | Recommended default |
|---|---|
| Earliest point at which anything is published | Not before H6 is signed; tiers as in §5.1 |
| Which gate record covers a publication, since the blueprint names none | A separate signed publication record per release, referenced from the nearest H gate |
| Training crawlers on the public origin | Allow on C0 pages; until decided, disallow |
| App-shell `robots.txt`: crawl allowed with `noindex`, or disallow all | Crawl allowed with `noindex` on the shell; disallow all on the API origin |
| Adding `GET /robots.txt` and `X-Robots-Tag` to the S01 API contract | Yes, in S02, as a ruled contract change |
| Is the GitHub repository public, and should it be | Private until the owner decides; if public, treat README as a governed public claim |
| Product name, legal entity name and domain; possible clash with other uses of the name | Decide before PUB-3; run a name and trademark check with counsel |
| New repository paths `docs/public/` and a site app directory | Accept `docs/public/` now by ADR; decide the site path and generator at S06 |
| Public API reference: publish at all before external developers exist | No; keep the export internal until there is an audience |
| Who is the claims reviewer | A named person who did not write the page; owner until one is named |
| Which jurisdictions' advertising rules apply at launch | India only; counsel confirms |

## 13. Sources

Repository (read 2026-12-24): `AGENTS.md`; `README.md`; blueprint §0, §1, §10.1, §11, §13.1, §15–§18,
§20–§24; `docs/product/PRODUCT_CHARTER.md`; `docs/product/GLOSSARY.md`; `docs/product/UX_CONTRACT.md`
(security items); `docs/architecture/API_DESIGN.md`; `docs/architecture/ADR_QUESTIONS.md` (rules);
`docs/evidence/S00_GATE.md`, `S01_GATE.md` (status sections); `docs/security/THREAT_MODEL.md` (injection
rows); `apps/api/src/revenueos_api/app.py`; `docs/contracts/schemas/`, `docs/contracts/examples/`;
`.github/CODEOWNERS`.

External. Only [E18] was fetched directly; the session's network blocked the other hosts, so the rest
are search-result summaries (S) or recalled (R). Re-check before use.

| Key | Source | URL |
|---|---|---|
| E1, E2 | Google, Optimizing your website for generative AI features on Google Search; Top ways to ensure your content performs well in Google's AI experiences (May 2025) | https://developers.google.com/search/docs/fundamentals/ai-optimization-guide ; https://developers.google.com/search/blog/2025/05/succeeding-in-ai-search |
| E3, E4 | Google, Block Search indexing with noindex; Robots Refresher: page-level granularity | https://developers.google.com/search/docs/crawling-indexing/block-indexing ; https://developers.google.com/search/blog/2025/03/robots-refresher-page-level |
| E5 | Google, Spam policies for Google web search | https://developers.google.com/search/docs/essentials/spam-policies |
| E6–E9 | Google structured data: general guidelines; review snippet; software app; organization | https://developers.google.com/search/docs/appearance/structured-data/sd-policies (and `review-snippet`, `software-app`, `organization` under the same path) |
| E10 | Google, Changes to HowTo and FAQ rich results (2023); FAQPage documentation | https://developers.google.com/search/blog/2023/08/howto-faq-changes |
| E11, E14 | Google, Overview of the Google-Extended token; Verify requests from Google crawlers and fetchers | https://developers.google.com/crawling/docs/google-extended ; https://developers.google.com/crawling/docs/crawlers-fetchers/verify-google-requests |
| E12, E13 | Google, Build and submit a sitemap; Localized versions of your pages | https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap ; https://developers.google.com/search/docs/specialty/international/localized-versions |
| E15 | Google, Generative AI performance report (Search Console help) | https://support.google.com/webmasters/answer/16984139 |
| E16 | web.dev, How the Core Web Vitals thresholds were defined | https://web.dev/articles/defining-core-web-vitals-thresholds |
| E17 | OpenAI, Overview of OpenAI crawlers | https://developers.openai.com/api/docs/bots |
| E18 | Anthropic help center, crawler article (F) | https://support.claude.com/en/articles/8896518 |
| E19 | Cloudflare blog on undeclared crawling by one operator (Aug 2025); names that operator's declared bots | https://blog.cloudflare.com/perplexity-is-using-stealth-undeclared-crawlers-to-evade-website-no-crawl-directives/ |
| E20 | RFC 9309 Robots Exclusion Protocol; RFC 9116 security.txt (R) | https://www.rfc-editor.org/rfc/rfc9309 |
| E21, E22 | IETF AI Preferences drafts (vocabulary, attachment); IETF draft HTTP Message Signatures for Bots | https://datatracker.ietf.org/group/aipref/ ; https://datatracker.ietf.org/doc/draft-ietf-webbotauth-httpsig-protocol/ |
| E23 | llms.txt proposal (R; host blocked) | https://llmstxt.org/ |
| E24, E25 | Ahrefs llms.txt log study (vendor); Search Engine Journal on Google's llms.txt position (trade press) | https://ahrefs.com/blog/llmstxt-study/ ; https://www.searchenginejournal.com/googles-llms-txt-guidance-depends-on-which-product-you-ask |
| E26 | Cloudflare, Markdown for Agents; agent-readiness blog post, localized copy found (vendor) | https://developers.cloudflare.com/fundamentals/reference/markdown-for-agents ; https://blog.cloudflare.com/de-de/agent-readiness/ |
| E27, E28 | Aggarwal et al., GEO: Generative Engine Optimization, KDD 2024; CXL summary of its results (secondary) | https://arxiv.org/abs/2311.09735 ; https://cxl.com/blog/generative-engine-optimization/ |
| E29 | Search Engine Journal on a 2026 lab study (trade press; paper not located) | https://www.searchenginejournal.com/adding-stats-quotes-barely-moved-ai-citations-study-finds/600401/ |
| E30 | Ahrefs, schema and AI citations study (vendor) | https://ahrefs.com/blog/schema-ai-citations/ |
| E31 | Vercel and MERJ, The rise of the AI crawler (vendor) | https://vercel.com/blog/the-rise-of-the-ai-crawler |
| E32 | Tow Center, Columbia Journalism Review, AI search citation study (Mar 2025) | https://www.cjr.org/tow_center/we-compared-eight-ai-search-engines-theyre-all-bad-at-citing-news.php |
| E33 | Search Engine Land on the SparkToro and Gumshoe repeat-run study (vendor-affiliated) | https://searchengineland.com/ai-recommendation-lists-rarely-repeat-study-468076 |
| E34 | Bing, Introducing AI Performance in Bing Webmaster Tools (Feb 2026) | https://blogs.bing.com/webmaster/February-2026/Introducing-AI-Performance-in-Bing-Webmaster-Tools-Public-Preview |
| E35, E36 | Search Engine Land on the Bing prompt-injection guideline; Search Engine Journal on the Guardian's hidden-text test of ChatGPT search (both secondary) | https://searchengineland.com/prompt-injection-added-to-bing-webmaster-guidelines-443788 ; https://www.searchenginejournal.com/chatgpt-search-manipulated-with-hidden-instructions/536390/ |
| E37 | Kumar and Lakkaraju, Manipulating Large Language Models to Increase Product Visibility | https://arxiv.org/abs/2404.07981 |
| E38, E39 | India, Guidelines for Prevention of Misleading Advertisements and Endorsements, 2022 (legal summary); IS 19000:2022 online consumer reviews (government press release) | https://www.mondaq.com/india/advertising-marketing-branding/1564194/understanding-ccpa39s-2022-guidelines-to-prevent-misleading-advertisements-and-endorsements ; https://pib.gov.in/PressReleasePage.aspx?PRID=1877733 |
| E40 | US FTC, rule on consumer reviews and testimonials, 16 CFR Part 465 | https://www.federalregister.gov/documents/2024/08/22/2024-18519/trade-regulation-rule-on-the-use-of-consumer-reviews-and-testimonials |
| E41 | schema.org types TechArticle, APIReference, SoftwareApplication; pending WebAPI | https://schema.org/APIReference |
| E42 | Search Engine Journal, AI crawler user-agent list (trade press) | https://www.searchenginejournal.com/complete-crawler-list-for-ai-user-agents-nov-2026/ |
| E43 | Microsoft Advertising blog, Optimizing your content for inclusion in AI search answers (Oct 2025) | https://about.ads.microsoft.com/en/blog/post/october-2025/optimizing-your-content-for-inclusion-in-ai-search-answers |
