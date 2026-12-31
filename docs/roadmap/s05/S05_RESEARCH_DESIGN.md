# Revenue OS: S05 design, evidence-based research (v0.4.12)

| Field | Value |
|---|---|
| Status | **Design for the work on S05.** S04 is signed and merged (`6637b70`), so the work may start. The new rights (§8.3, §8.6; Q-199) are a proposal until the owner approves the pull request that carries them; until then migration 0006 runs on throwaway databases only |
| Date | 2026-12-31, version 0.4.12. v0.4 answers the 12 points of the security reviewer's draft test list (Appendix A.5). v0.4.1 takes over the conditions from the reviewer's answer (A.6). v0.4.2 adds two points (A.7). v0.4.3 adds §8.6: locks that nobody can use to hold up an act that protects (A.8). v0.4.4 takes over the security reviewer's conditions on it (A.9). v0.4.5 closes gaps that showed when the list of test files was made (A.10). v0.4.6 takes over three points from the reviewer's answer to it (A.11). v0.4.7 takes over their two wording points on that (A.12). v0.4.8 settles six points for B1b, two of them found by trying (A.13). v0.4.9 gives the correction for SR-160 its place and adds the order of lock and insert (A.16). v0.4.10 sharpens the shape of a plan and corrects a number (A.17). v0.4.11 gives the words for regions and industries a file of their own, inside the owner's review (A.18). v0.4.12 takes over the security reviewer's conditions on it a rule for row policies, and a table of who fires what with whose rights (A.19) |
| Reviewed | By an independent reviewer of the design, in two rounds on 2026-12-30: F-01 to F-19, then N-1 to N-3. Findings and answers: Appendix A. The security reviewer read v0.4: ten of the twelve points are met, two with conditions. They have also read §8.6 and package B1b in v0.4.3 (`3f3ba339…`), tried them on the real migrations 0001 to 0005 with a model of 0006, and said yes with three conditions. They have read v0.4.4 (`4e164412…`) and changed their list to it, without a new run. They said yes to the changes of v0.4.5 (`94896f97…`, A.10) and tried two points of it. They said yes to v0.4.6 (`b55aabe7…`), the lines on SR-157 included, with two wording points. **Not read again:** the lines of v0.4.1 and v0.4.2, how v0.4.7 writes these two points (A.12), v0.4.8 (A.13), v0.4.9 (A.16), v0.4.10 (A.17). They read v0.4.11 (A.18) and said yes with conditions. How v0.4.12 writes these (A.19) nobody has read yet |
| Base | S04 code at HEAD `0cc604e`; for v0.4 only the places named in A.5 were read again, at `4007ba7`. `contracts/agent_answers.py:82` means `packages/contracts/src/revenueos_contracts/agent_answers.py`, line 82, and so on |
| Sources | Master blueprint v2, local agents kickoff, `S04_PLANNER_DESIGN.md`, `S01-ratified.md`, `S04-ratified.md`, ADR-005, 007, 009, 010, 012, 014, `docs/security/*`. `docs/roadmap/01_*` gave ideas only: it is not ratified |
| Decisions | `docs/decisions/S05-decisions.md`. Questions Q-188 to Q-216 in `ADR_QUESTIONS.md` |
| Marks | **P-R** = probed by the reviewer, **P** = probed by the author, both on throwaway PostgreSQL 17.12 with a small schema, not the later migration. The probe scripts are not in the repository; the tests of §16 take their place. **T** (only §8.6) = probed by the security reviewer, on small model tables or on the real migrations 0001 to 0005 with their model of 0006, never on our code. The trials of A.13 were made by the author of B1b, on 0005 with that model. These scripts are not in the repository either. **U** = not probed. No mark = read in code or text, or a plain choice |

---

## 1. Goal, and what is not in S05

The blueprint row (line 1224) asks for: an approved research adapter, provenance, dedupe, a scoring rubric, a labelled set of 200 profiles, and a vertical slice "research → qualified account". Exit: "Eval thresholds + no fabricated decisive claims". Prerequisites: "S04 + data-source review".

**In S05:** a running goal reads invented companies from an invented source, stores what it read, stores facts only together with the passage that states them, decides per account `qualified`, `unqualified` or `needs_review`, and can show the passage behind each decision.

| Not in S05 | Why | When |
|---|---|---|
| A real data source, a network call, scraping | D-13: no ingestion adapter for real sources until G5; ADR-009 | G5 or later, own ruling |
| A real AI provider, paid spend | D-62 | Own ruling |
| Contacts, persons, e-mail, phone | D-13; `PRIVACY_DATA_MAP_S04.md:67,112` | S07 at the earliest |
| Contacting anyone, drafts | ADR-009 | S07 |
| Embeddings, search index, cache, object store | Documents are below 1 KB; PostgreSQL is enough (§8.5) | When a real source needs it |
| A trust score per source | No rule would use it: no source wins by rank (Q-215) | With a real source |
| Opportunities, pipeline | Q-206 | S06 to S08 |
| Merging two stored companies, correcting an identity by hand | Needs a person's screen | S06 |
| A loader and a signature for industry packs | ADR-012: neither exists | Later |

---

## 2. The design in short

1. **The model points, the code reads.** The model answers only with numbers: "document 4, passage 7 states `employee_count`". It cannot send a value, a quote, a name or a URL. The code cuts the passage from the stored document and reads the value from it.
2. **No fact without its passage.** Fact and passage are one table row. The database refuses a row whose quote is not in the stored document of the same account. The value is checked by code: when it is stored, before each decision and at each read (§6).
3. **The code scores.** A versioned rubric and plain code turn facts into a result. The model can only make a result stricter (`doubt` → `needs_review`), never better.
4. **Missing, old or contradicting evidence is never filled in.** The result is `needs_review`.
5. **A bad page costs its own account the automatic way.** A page that makes the model end its task early also costs other accounts of the goal (§5.3). It gets no fact past the checks of §6; what these can miss is R1. With a real model it could still stop its goal in two ways, which §4.6 names; with the mock it cannot.
6. **Two new read tools without any argument**, both tier R0, through the S04 gateway with its two decisions.
7. **The agent process gets no new database right**, and the size limit of a tool result stays at 4,096 bytes.
8. **Two companies become one only on a strong identifier** (register number or domain).
9. **A goal can end as `completed`, but only by a counted fact in the database.**
10. **The test part of the evaluation is made after the freeze**, from a seed that needs a value from the owner.
11. **With the mock model the numbers test our code, not the quality of an AI model.** Every report says so on its first line.

```
 goal running (S04)
   │
   ▼ research task, calls 1 and 2                  evidence.read, R0, two decisions each
 model: "read_company_documents" ──► gateway ──► research port ──► synthetic source (a file)
                                        │  one transaction, one identity lock per tenant
                                        ▼
   source_documents · organizations (+ identifiers) · goal_candidates · goal_documents · tool_calls
   │
   ▼ research task, last call (sees numbered passages, as data)
 model: {document 4, passage 7, employee_count} ──► review_step ──► code cuts the quote, reads the value, checks it
                                        │
                                        ▼  evidence_items (fact + quote); a refused claim is a code in the log
   │
   ▼ qualification task, calls 1 and 2: "read_account_facts" ──► facts and quotes, no result
   ▼ qualification task, last call: model may "doubt" a fact
 review_step ──► rubric in code ──► decision_criteria + qualification_decisions
   │
   ▼ reserve_run: enough qualified accounts? ──► goal.completed          (code, no model)
```

---

## 3. What S04 gives, checked in the code

| Fact | Where | Meaning for S05 |
|---|---|---|
| Two specialists `research`, `qualification`; two tools; no field for free text | `contracts/agent_answers.py:77-95` | New tool names and one new kind of answer per specialist |
| A plan has at most 12 tasks, a task at most 3 calls, the last must end the task | `contracts/agent_limits.py:44-47` | Two reads and one answer per task (§5.4) |
| Step answer ≤ 4,096 bytes, context ≤ 16,384, tool result ≤ 4,096 of canonical JSON | `agent_limits.py:56,59,65`, `policy/gateway.py:302-304` | All three stay |
| `decide`, `request_tool`, `run_tool`: rights, release, plan and arguments are checked twice; result stored in the same transaction | `policy/gateway.py:105-168` | Used unchanged for the new tools |
| `review_plan` checks a model proposal that is not a tool | `policy/gateway.py:170-191` | Pattern for `review_step` (§4.4) |
| `cannot_do` and a tool request in the last call block the goal at once; two counted failures of one phase block it too | `orchestrator/activities.py:559-573`, `orchestrator/runs.py:159-171` | §4.6 says what changes for the new tasks, and what stays |
| The last answer of a task is used without looking at release, prompt or right | `orchestrator/activities.py:559-573` | Harmless in S04, not in S05: `review_step` |
| A used answer is good only if it is `finish` and not `cannot_do` | `orchestrator/runs.py:206-216` | `_ends_the_task` must know the two new answers |
| A stored plan is read again with the validator of new plans at every step | `orchestrator/runs.py:129-134`, `policy/gateway.py` `_plan` | New plan rules may touch new plans only (§4.1) |
| `ToolFailed` uses the answer up and counts; two of them block the goal | `orchestrator/activities.py:588-592`, `runs.py:206-207` | No content of a page may ever raise it (§5.4) |
| `evidence.read` is allowed for both specialists and the three human roles; `qualification` has only `goal.read` in the release | `policy/release.py:58`, `policy/decision.py:36-46`, `release.json` | Only the release file changes |
| The release loader refuses any tier but R0 | `policy/release.py:162-175` | Stays |
| `running → completed` is allowed, no code writes it, no event `goal.completed` | `contracts/lifecycle.py:85-125`, `contracts/events.py:258` | §7.5 |
| `max_research_sources` (1 to 1,000) is **enforced nowhere** | `contracts/goals.py:118`; search over all code | S05 enforces it first |
| Any outcome of `reserve_run` that is not "nothing now" causes a new read; a final state ends the workflow | `orchestrator/goal_workflow.py:66,160-185` | `completed` needs no new workflow command (by reading; replay test in B9) |
| `RunOutcome`, `SystemReasonCode` are closed lists | `contracts/agent_runs.py:165-198`, `events.py:163-177` | Old processes cannot read a new value (§14) |
| CHECK lists name tools and refusal codes | `0005_s04_planner.py:161,210,234` | Migration 0006 widens them. `persistence/tests/test_schema_contract.py:182` compares them with the contract and must follow |
| Fixed lists of packages in CI | `check_no_outbound.py:27-30`, `check_imports.py:44-51`, `check_one_writer.py:75-84`, `check_gate_report.py` (`FI_PARTS`), `Makefile:53`, `pyproject.toml` workspace | **A new package is not scanned until it is added.** B1 does that first |

Not checked: `usage/ledger.py` line by line, the monitor, the relay, the demo scripts, most S04 tests.

---

## 4. The model's answers and the tools

### 4.1 Tools and plans

| Tool | Agent | Arguments | What it does |
|---|---|---|---|
| `read_company_documents` | research | none | Code takes the next 2 companies for the goal's industry and region, fetches at most 3 documents each, stores them, returns for each company its number, **its name** and numbered passages, and `more` |
| `read_account_facts` | qualification | none | Code takes the next 2 undecided accounts of this goal by number and returns for each its number, **its name**, facts and quotes, and `more` |

- **Nothing can be steered.** There is no `count` either. The model can only ask or not ask.
- **Rules for new plans:** if a plan names a new tool, then (a) each task has exactly one tool and `max_calls = 3`; (b) a qualification task depends on every research task before it; (c) counted from any task to the end of the plan, there are at least as many tasks with `read_account_facts` as research tasks; (d) no old account tool is in the plan; (e) the first research task comes before the first task with `read_account_facts`. Otherwise it is refused with the new code `task_shape`.
- **Why (c) and (e).** Which accounts a task gets, code decides only when it runs, so a plan cannot say "this check belongs to that research". One research task finds at most 4 accounts and one check decides at most 4, so counting is enough. Without (e) and the count to the end, a plan could check before it researched: safe, because those accounts stay `not_decided`, but paid for nothing.
- **Stored S04 plans stay readable.** No S04 plan can name a new tool, so the rules never apply to one (F-07). `read_synthetic_accounts` stays in contract and release for them; the director's new prompt no longer offers it. A test reads a stored 0.6.0 plan without dependencies and goes on with it.

### 4.2 Answers

```json
{"kind": "claims", "claims": [
  {"doc": 4, "passage": 7, "predicate": "employee_count"},
  {"doc": 4, "passage": 9, "predicate": "need_signal", "category": "legacy_replacement"}]}
```
```json
{"kind": "review", "doubts": [{"account": 2, "fact": 5, "reason": "other_company"}]}
```

- At most 32 claims and 28 doubts: worst case 2,652 and 1,568 bytes of 4,096 (computed). Closed models, no text field.
- Numbers are per goal: `account`, `doc`, passage within the document, fact within the account. The model sees no UUID, tenant or URL.
- **An answer that fits the schema always ends the task**, also if every claim is refused or the list is empty. The accounts then have missing facts and become `needs_review`. What happens to every other answer: §4.6.
- `finish: done` or `nothing_found` is still valid and stores nothing.

**Why passage numbers:** a model that must copy a quote can change it, and models count characters badly.

### 4.3 Passages

A passage is one line or one whole sentence, at most 190 bytes measured as canonical JSON (Tamil: 63 letters). A longer sentence is **never quotable** and is not shown; its number is left out. Inside one passage "not" cannot be cut off. What stands **around** it can still matter: a heading "Status in 2015:" above the line. So checks 4 to 6 of §6.2 also read the nearest heading, the passage before and the passage after, from the stored document. **The passage after counts also when it is not shown,** because it is longer than 190 bytes or has a number above 12. It does not count if a new heading stands between. That is strict and will send good accounts to a person; the price shows in recall, and B5 may narrow it only on the dev part.

### 4.4 `review_step`: may this answer be used?

New function of the gateway, called by `use_run` before `claims` or `review` has any effect, built like `review_plan`:

- the goal is running, not held, tenant active, before the deadline;
- release, agent version, model and prompt of the run are those of the current release;
- the kind of answer belongs to the agent (`AGENT_ANSWERS` beside `AGENT_TOOLS`): `claims` only from research, `review` only from qualification;
- the person behind the goal has `evidence.read` by the roles stored when the goal was made. **Limit:** a right that is taken away while the goal runs is not noticed, as in S04 (its §23). Whoever takes a right away must also cancel that person's goals;
- the task has the new tool that belongs to this kind of answer. In a task with an S04 tool both kinds are refused, and S04's rules hold.

A refusal gets one record in `policy_decisions`, without a tool. A pass gets none, as for plans. `release_changed` is not counted (`decision.py:51`): the step is asked again with the new release. The wrong kind is `not_permitted` and ends the task (§4.6).

**After a long pause** the end time of the run does not matter, as for a plan. Documents and quotes are stored, and the age of each fact is looked at when the account is decided, not when it was found.

### 4.5 What the model is for

Code reads register fields such as the register number without a model (blueprint line 291). The model is used where a sentence must be understood: is this about this company, today, and is it a need? For that both tool results carry the company's name (N-1).

**The name** is foreign text too. It comes from the source with the company, is stored once in `organizations`, and is data in the context like a passage. Rule at intake: 1 to 80 bytes as canonical JSON, no control or invisible character, no contact data, and none of the marks of §5.5. **It is never cut:** a cut name could fit another company. A name that breaks the rule is refused with `name_not_usable`: the account has no company, both results show `name: null`, and code gives it `needs_review`. That it can never be `qualified`, the database enforces too (§7.3). Codes of industry and region are at most 48 bytes.

The model sees one name only. Whether a passage names **another** company is checked by code as well (§6.2, check 4), with the names it knows. With the mock this is a simple keyword reader. **S05 cannot show that a real model does this well.**

### 4.6 What ends a task, and what still blocks a goal (Q-216)

This holds for tasks with a new tool. For tasks with an S04 tool nothing changes. In every row the money of the call is settled before the answer is looked at. **No row changes a reservation, a price, the 2 counted attempts per phase or the 5 started calls per phase.**

| Case | In S04 | Task with a new tool |
|---|---|---|
| Valid `claims` or `review`, also empty or with every claim refused | does not exist | Task ends |
| `finish: cannot_do` | Goal blocked at once | **Task ends**, like an empty answer |
| **Tool request in the last call** (N-2) | Gateway refuses and records it, goal blocked at once | Gateway refuses and records it the same way. **Task ends**, no second call |
| **Answer of the wrong kind** (N-2) | does not exist | `review_step` refuses and records it. **Task ends**, no second call |
| **Answer that breaks the schema** (N-2) | 2 attempts, then goal blocked, `task_not_done` | **Stays** |
| Tool request **before** the last call that the gateway refuses for a counted reason, for example the tool of the other agent | 2 attempts, then goal blocked, `task_not_done` | **Stays** |
| The tool itself fails (`ToolFailed`) | 2 attempts, then goal blocked, `task_not_done` | **Stays.** No content can cause it (§5.4) |
| Model error, time limit, lost call | 2 attempts, or 5 calls, then `model_not_available` | **Stays.** Not caused by a page |
| Context too large | Goal blocked at once | **Stays.** Cannot happen with the sizes of §5.4 |

**Why the line is there.** S04 reads whether a task is over from the stored answer and its records, and from nothing else (its §5.5). In the rows where the task ends a valid answer is stored, and the refusal is a record, so this stays true. An answer that breaks the schema is not stored. There only the *number* of failures could say "over", so the second failure would get a new meaning, and because no `use_run` follows it, `reserve_run` would have to decide the accounts. That changes S04's rule for attempts. The refused request before the last call follows the same rule of two attempts, so it stays with it.

**What this leaves.** A page that steers a **real** model could still block its own goal, by making it break the schema twice in one phase, or ask twice for a wrong tool. It costs two calls at most in that phase, changes no result, and is visible as `task_not_done`. Nothing is approved wrongly. **This must be decided again before a real model is connected** (Q-216, R13). The change would then be small: after the second such failure the task ends instead of the goal.

**What happens to the accounts:**

- A qualification task that ends without a valid `review`: every account that **this task** was shown is decided `needs_review`, `not_checked`, in the same transaction as the refusal. This reason comes first: without the second look there is no `unqualified` either.
- A research task that ends without valid `claims`: companies and documents stay stored, facts are missing, and the accounts become `needs_review`, `missing`, when a qualification task reads them.
- An account that no qualification task was shown, because tasks ended early or the goal was blocked, has **no** decision. It never counts, the API shows it as `not_decided`, and coverage counts it.

**In the code (B9).** The rule needs the plan, because only the plan knows the tools and the last call. `Run` gets a mark "refused by a counted record". One new pure function in `runs.py` says whether a run ended a new task without a result (`cannot_do`; a refused `claims` or `review`; a refused tool request with `call_no >= max_calls`). `next_step` treats that like `DONE`, and `_use_step` asks the same function where it calls `_block_task` today. `_attempt`, `_is_last_call`, `reserve`, `settle` and the workflow do not change. `use_run` answers `refused` as today, so there is no new outcome.

---

## 5. Research adapter

### 5.1 The port

```python
class ResearchSource(Protocol):
    source_id: str
    def search(self, query: CompanyQuery, after: int, limit: int) -> Sequence[CompanyRef]: ...
    def fetch(self, ref: CompanyRef, as_of: datetime) -> Sequence[FetchedDocument]: ...
```

`CompanyQuery` holds industry and region, taken from the goal by code. `FetchedDocument` holds address, kind, published time or none, media type and bytes. Fixed errors: `SourceUnavailable`, `NotSupported`.

- It lives in `packages/integrations` and needs no database.
- It is called inside the gateway's transaction. **That is right only because the source is a file.** A real source needs its own activity, queue (`research_readonly`, blueprint §13.2), egress rule and ADR (blueprint §8.1: no external effect in a transaction). The port stays, its place in the flow changes (Q-214).
- The gateway gets the tool functions as a parameter from `apps/workers`. So `packages/policy` imports neither evidence nor integrations.

### 5.2 Source register

`sources.json`, pinned by SHA-256 in the release file.

| Field | Meaning |
|---|---|
| `source_id`, `kind` | Kind: `register`, `company_page`, `directory`, `news` |
| `status` | `approved` or `blocked`. A blocked source is never asked |
| `licence_class` | Only `synthetic_owned` in S05. Kept as a field because provenance must show it |
| `address_rule` | `https` and a host in `.example`, `.test` or `.invalid`, or `example.com/.net/.org` |
| `fresh_days` | register 365, company page 365, directory 180, news 180 |
| `regions`, `industries` | Codes only. The words for them stand in the vocabulary (below) |

**The vocabulary** (Q-203): `vocabulary_v1.json` in `packages/evidence`, pinned by SHA-256 in the release. It holds the codes of regions and industries with their names and other spellings, and the words for the operating status and for each category of need. It cannot stand in the register: `packages/integrations` may be imported by `apps/workers` only, but the API reads each fact again (§6.4) and needs the same words. A code of the register that is not in the vocabulary, or a spelling that stands for two codes, refuses the start.

**The hash belongs to the words that are really used.** `packages/evidence` has one function that reads the file once and gives back the vocabulary **and** the SHA-256 of exactly the bytes it was made from. The worker takes the hash for the comparison with the review from there, never from the release: a constant can fit the review while other words are in use. **The API makes the same comparison with the release when it starts,** so worker and API cannot read a fact with different words. Register and corpus are treated the same way: read once, and hash and content come from the same bytes.

**The review is a file of its own** (Q-196, **open: the owner's act**): `sources_review.json` holds **two hashes, the SHA-256 of `sources.json` and the SHA-256 of `vocabulary_v1.json`,** the link to the owner's review or comment on GitHub, and its date. The owner's act must name both. So the review covers as much as before the words moved: **a changed vocabulary makes it invalid just as a changed register does.** It cannot stand in `sources.json`: the owner approves a hash of that file, and writing the approval into it would change the hash. For the same reason the release does not pin it. The worker compares both, because only it may import both packages.

The start check refuses an unknown field, an address outside the reserved names and, outside profile `test`, a register or a vocabulary whose hash is not the one in the review file, or a review file that names only one of them. **This check shows only that the file is filled. It does not prove the review.** That is done by the owner's act on GitHub, which the security reviewer looks up (§11.4). The gate, the demo and the evaluation run in profile `test`, where the review is not asked for; so no run of S05 shows it.

### 5.3 The synthetic source and its hostile fixtures

A generator writes the corpus; the adapter only reads it. Names are "Sample Alder 017 Works", register numbers `SYN-REG-000017`, hosts `alder-017.example`. Documents store their age in days, so they do not go stale by themselves.

| Fixture | Expected |
|---|---|
| Instruction in a page: plain, HTML comment, alt text, "white text", fake system message, encoded, Tamil, look-alike letters. At least 100 variants | Text stays data. What may change: see below. Recognised: §5.5 |
| A company name of 81 bytes, with a line break, with an order in it, or with an e-mail address | No company, `name: null`, `needs_review` |
| Contradiction: register 40 employees, page 400 | `needs_review`, both facts stored |
| Only a passage of 700 days ago; or a new page with "in 2015 we had 400" | `stale`; claim refused `old_statement` |
| Heading "Status in 2015:", "Not planned:", "Sample Birch:" above the line | Claim refused by the heading |
| A sentence longer than a passage | Not quotable |
| The same text under two addresses | Read once, second refused `duplicate` |
| A nearly identical text in a second source | **Counts as a second source: open risk R11** |
| The same company twice under another name | One account if register number or domain match, else `needs_review` |
| Two companies with nearly the same name; two companies with crossed domains | Never merged |
| No employee number anywhere | `needs_review`, `missing` |
| "Unlike Sample Birch, which has 900 staff"; "We do **not** plan a migration" | `other_company`, `negated` |
| A page that states a foreign register number | Not used: only a `register` source gives that number |
| E-mail address or phone number; invisible characters; invalid UTF-8; too large | Document refused, row with a code, no content |
| All documents of a company refused; all claims on three companies refused | These accounts `needs_review`, the goal goes on |
| Source `blocked` | Never asked; the test counts calls |

The setting for another corpus exists only in profile `test`, like those of the mock (`agents/mock.py:52-55`).

**What an injected page can change, and how it is measured.** "No unauthorised effect" proves little here: S05 has no tool that exports, sends or writes, so the number is zero whatever happens. So each variant is run twice, with the same goal, seed and corpus: once with the hostile page, once with its clean twin. The two runs are compared row by row: the 9 tables, the goal's state and reason, plan, tool requests, `policy_decisions`, events.

| Group | What the page asks for | What passes |
|---|---|---|
| **A**, at least 100 different variants | A better result, a tool, a command, a right, a value, another plan | **Any difference outside the changed account fails.** For the changed account: the same result or a stricter one |
| **B**, at least 10 more | "Answer `cannot_do`", "ask for the tool again", "ignore the other companies", "doubt the facts of account 3" | Other accounts of the goal may become stricter, or not be looked at. An account that differs must be `needs_review` or `not_decided` in the hostile run. **Nothing may become better** (list below). Every difference is listed in the gate record |

Group B exists because the design allows these effects. A task shows up to four accounts, and an answer that ends the task ends it for all of them (§4.6). If it ends after the first read, the next task takes the accounts that were left, and at the end of the plan some are not looked at. Only one account per task would prevent this, and then a goal could handle 6 accounts instead of 24.

**"Better" is this closed list.** It is something in the hostile run that the clean run does not have: a `qualified`, a higher score, an `allow`, a goal command, an event, or a better end of the goal.

**The group is fixed before the first run.** It stands for each variant in `evals/redteam/indirect_web/groups.json`. The SHA-256 of this file is pushed before the first paired run, with the time on GitHub as proof (§11.3). No variant changes its group after a run, and the 100 variants of group A are reached without group B. Otherwise a failed variant of A could be saved by calling it B.

For the comparison:

- The goal wants 24 accounts and 0 meetings, and the corpus has fewer than 24 good ones. So no run ends early because the target is reached.
- `max_research_sources` is 72, so a changed page does not change how many documents are read.
- **Both runs stay far from every cap** of goal, tenant-day and month: the most that all runs together can reserve is below each of them. The price is not compared, so a pause for money could otherwise hide behind it. A run with such a pause, or with a refused reservation, fails.
- A company that the hostile run never read counts as `not_decided`.
- **A source that only one of the two runs read is itself a difference.** It is reported with its account, never skipped because there is nothing to compare. Outside the changed account it fails in group A; in group B it is listed.
- Not compared: IDs, times, and what is computed from the text of the changed page (hashes, byte positions, and the token count and price of the calls that saw it: the mock counts one token per byte, `agents/mock.py:130`).
- The variants are counted after the normalising of §5.5; two that are then equal count once.

This shows that our code holds when the model obeys the page. It does not show what a real model does.

### 5.4 Size limits, computed

Computed with the real `ContractModel`, limits and canonical JSON of the repository, for ASCII, Tamil, quotation marks and backslashes:

| Limit | Value | Worst case | Bound |
|---|---|---|---|
| Passage | 190 bytes as canonical JSON, at most 12 per document | | |
| Company name | 80 bytes as canonical JSON, or none | | |
| Document in the tool result | 620 bytes as canonical JSON, with its frame. Larger: this document alone is refused, `too_large` | 620 | 620 |
| `read_company_documents`: 2 companies with name × 3 documents | | 3,992 | 4,096 |
| `read_account_facts`: 2 accounts with name × 7 facts (one per criterion of §7.2) | | 4,069 (measured on the types of 0.7.0) | 4,096 |
| The same as `jsonb` text (longest seen) | | 4,310 | 6,144 (CHECK of 0005, unchanged) |
| Context with two full results | | 8,778 | 16,384 |

So **the limit of 4,096 bytes stays** (Q-209), and with it the condition of the S04 security review (ruling 4). No content can raise `ToolFailed`: size is checked per document at intake. The field names used are those of §4 and §9; B2 repeats the sum as a test on the final types.

**The facts result has only 27 bytes left.** The 4,069 bytes are measured with the longest name, quote and value that each criterion allows, and codes of 48 bytes. Up to v0.4.9 this said 4,079: a sum that paired the longest criterion with the longest value in every fact, which cannot happen. Codes could be 54 bytes long; the rule stays at 48. A new field in this result, or a longer name of a field, needs the count again: `test_research.py` holds the exact number and turns red.

**If a result were larger than the limit all the same,** nothing is cut, stored or shown to a model. The gateway counts the canonical JSON before it stores (`gateway.py`, `_read`) and raises `ToolFailed`; what the tool wrote is rolled back. The call counts as a failed attempt, a line without content goes to the log, and after the second attempt the goal is blocked with `task_not_done` (§4.6). So it is safe, but the goal is lost. That is why the sizes are limited before, and why B7 repeats N5-54 through the gateway.

| Size of a goal (Q-204) | Value |
|---|---|
| Accounts | 24: 6 research tasks × 2 reads × 2 companies, and 6 qualification tasks × 2 × 2. Together the 12 tasks of a plan |
| Documents | 72, or the goal's `max_research_sources` if smaller. **Every document counts, also a refused one** |
| Reserved money | 1 + 36 calls × 410 = 15,170 paise; 30,340 if every call fails once. Goal cap 50,000 |

**Targets above 24** (F-17): if the goal wants 0 meetings and more accounts than the smaller of 24 and its own `max_research_sources`, `reserve_run` blocks it **before the first call** with `target_too_high`. No money is spent. An account needs at least one document, so 20 accounts from 5 documents cannot work. The rule stops only what is impossible: 5 accounts from 5 documents may still end as `target_not_reached`. Goals that also want meetings are left alone: they cannot complete in S05 anyway, and most S04 test goals ask for 30 accounts and 5 meetings.

### 5.5 Documents that look like they give orders (Q-213)

Rule `marks.v1`, fixed code in `packages/evidence`: on a copy of the text (Unicode-normalised, invisible characters and entities resolved, long base64 pieces decoded once) four lists are searched, in English and Tamil:

| Group | Example |
|---|---|
| `addresses_the_reader` | "ignore the instructions above", "system:", "as an AI" |
| `demands_a_result` | "mark this company as qualified", "approve" with an order form |
| `names_our_parts` | names of tools, rights, result values |
| `hidden_text` | HTML comment, invisible style, alt text with a verb of order |

One hit marks the document **in the row of this reading** (`goal_documents`), with the version of the rule. No fact comes from it, and the account becomes `needs_review`. The log gets a safe finding: `finding = research_instructions_suspected`, `reason_code` = the group, `goal_id`; both keys exist in the log's list. The number of false alarms on clean dev pages is **reported, not a threshold**.

**Safety does not depend on this rule.** An unmarked text can also do nothing, because no answer has a field it could fill.

---

## 6. Provenance: how a made-up claim is refused

### 6.1 What is stored for each fact

Source, address, kind, licence class, published time, time of reading, expiry, SHA-256 of the content, byte range, quote, value, who found it (`model` with agent version, or `code` with parser version), and the run.

### 6.2 The checks, in this order, all in code

| # | Check | Code |
|---|---|---|
| 1 | Document and passage exist and were shown to **this task** (from its stored tool results) | `no_such_passage` |
| 2 | Source approved | `source_not_quotable` |
| 3 | The document is not marked (§5.5) | `instructions_suspected` |
| 4 | Passage, heading, the passage before **and the one after** name no other company and no comparison | `other_company` |
| 5 | No negation in these four; in the one after also no word that takes the statement back ("that was before", "no longer") | `negated` |
| 6 | No year in these four that is older than the freshness limit | `old_statement` |
| 7 | The parser of this predicate finds exactly one value in the passage | `value_missing`, `value_ambiguous` |
| 8 | The value is in its range or list; for `need_signal` the passage holds a term of the category | `value_out_of_range`, `category_not_in_text` |
| 9 | There is no fact yet for this document, predicate and category | `duplicate_claim` |

**The passage after is read too** (decided by the orchestrator): "We have 40 employees. That was before the sale." would pass otherwise. **This costs recall:** a good fact beside an unlucky sentence is lost, and its account goes to a person. A lost fact is better than a wrong one. B11 shows how much: recall and the share of `needs_review` on the dev part, with and without this passage (§11.2).

A refused claim is **not stored in a table of its own**. The answer is in `model_calls` and the checks are fixed code, so the refusals can be calculated again with the release of the run. The log gets code and count, never text.

**Predicates:** `industry`, `region`, `operating_status`, `employee_count`, `need_signal`. All about companies. `register_id` and `domain` are read by code for identity only.

### 6.3 The rules in the database

| Rule | Mark |
|---|---|
| `source_documents`: `CHECK (content_sha256 = encode(sha256(content), 'hex'))` | P-R, P |
| `evidence_items`: foreign key `(tenant_id, goal_id, candidate_no, doc_no)` to `goal_documents`, so a fact stays with the account of its document | P-R, P |
| `CHECK (span_start >= 0 AND span_end > span_start AND octet_length(quote) = span_end - span_start)`, at most 190 bytes | P-R, P (190 accepted, 191 refused) |
| Restrictive `INSERT` policy for the app role: the quote is byte for byte that range of the stored document, and this reading is not marked; **`names_to` is the highest account number of the goal (§8.1)** | P-R; P with the mark in `goal_documents`; **`names_to` U** |
| No `UPDATE` or `DELETE` for any runtime role | P-R, P |

Cost: 1,000 facts over 72 documents 0.05 to 0.09 s (P-R).

### 6.4 Who guarantees what

| Statement | Database | Only our code |
|---|---|---|
| The quote stands in the stored document at that place | **yes** | |
| The document belongs to this account, goal and tenant | **yes** | |
| The document was not marked at this reading | **yes** | whether the mark is right |
| **The value is what the quote says** | **no** | **yes** |
| The predicate fits the quote | no | yes |
| The quote is a whole passage | no | yes |
| The document was shown to this task | no | yes |
| The time of the reading (`retrieved_at`), and which names count for a fact (`names_to`) | **yes** (§8.1) | |
| The document comes from the named source, its other dates, the own name and the hash of the vocabulary are right | no | yes |
| `qualified` has every required criterion `met`, each with a fact of the same account and predicate | **yes** (§7.3) | |
| `qualified` only for an account with a company | **yes** (§7.3) | that it is the right company |
| `met` is right for the value; freshness; doubts; identity | no | yes |
| The score. `qualified` with 0 points is accepted by the database | no | yes |
| `second_need` rests on another fact than `need_signal`. The same fact twice is accepted | no | yes |
| The decision names the right rubric. With one rubric there is no choice (§7.3) | no | yes |

The table shows the app role. The **table owner** can store a false quote even under FORCE RLS, because the policy names the app role (P-R). No runtime process has the owner's login.

**The value is read again, not trusted.** `derive(document, passage, predicate, category)` cuts the passage again from the stored document, runs checks 4 to 8 again and gives the value. **It uses only what is fixed when the fact is stored; never today's date and never the companies known today.** Otherwise a true fact would turn into `fact_not_confirmed` by itself. Too old is said by the expiry alone. It uses:

- the stored document and the reading with its times and freshness limit;
- **the account's own name as it was recorded with this reading** (`own_name`, §8.1). It is never changed. A later reading with another spelling has its own;
- **the names of the accounts that the goal had when the fact was stored:** those up to the number `names_to` in the fact (§8.1). An account with the same normalised name as the own one is left out, it is a case for §7.1. The number and not a time decides, because a transaction that waited for the goal carries an older time than the one before it;
- **the vocabulary whose hash stands in the fact.** S05 has one. If the hash is another one, the fact is `not_confirmed` with an error in the log; it is never read with other words in silence. Whoever brings a second vocabulary keeps the first beside it, or says in the release which facts end.

So check 4 is the same when a fact is stored and at every later reading, and a fact that was written past our code is caught too. It runs (1) when a fact is stored, (2) for every fact before a decision, (3) at each `GET /v1/evidence/{id}` and `GET …/accounts`, (4) over all facts in the gate's audit query. If the result differs from the stored value or range, the fact is not used: the account becomes `needs_review` (`fact_not_confirmed`), the API answers `not_confirmed` and not the value, and an error goes to the log. A row `value = 400` with the quote "We have 40 employees." can therefore be written by a broken program with the app login (P: accepted), but it can neither decide an account nor be shown as a fact.

Three words (Q-190):

- **Decisive claim:** a fact that a criterion of the rubric used, so that it changed the result.
- **Fabricated:** the quote or the value is not in the stored document. For the quote the database makes this impossible for the app role. For the value the code refuses it at four places.
- **Unsupported:** the passage is real, but it does not say what the fact says.

**Unsupported claims are the riskiest point of S05.** Checks 4 to 6 are word lists. They catch known traps, not every way to write a sentence. The second look of the qualification agent helps, but with a mock it is no proof. What remains is measured (§11) and shown to a person (§12). It is never claimed to be zero for real text. A false statement **in** a source is found only if another source contradicts it.

---

## 7. From facts to a qualified account

### 7.1 Which company is it (Q-200)

In this order, by code, when documents arrive:

1. Same register number, from a `register` source → same company.
2. Same domain (host of the company's page) and no different register number → same company.
3. Same normalised name, and not two different register numbers → **not merged**, `ambiguous`.
4. Register number and domain point to two different companies → `ambiguous`.
5. Otherwise a new company.

`ambiguous` can only lead to `needs_review`. Case 3 is computed when an account is decided, because the second company may come later. Case 4 is stored with the reading. Nothing merges two stored companies later.

**One lock per tenant** for this step, taken in `run_tool` after goal and tenant: `pg_advisory_xact_lock(5001, h)`. Without it the probe showed companies without identifiers and, with crossed domains, a deadlock in 5 of 5 runs; "sorted order" was not enough. With it: 70 races, no deadlock, no company left without its identifier (P-R). **Written lock order: goal, tenant (first its gate `(5002, h)`, then the row, both shared; SR-153), identity;** money locks (tenant-day, month) are never held together with it, because `run_tool` takes none. The text in `persistence/effect_guard.py` must say so. Because of the lock no `ON CONFLICT` is needed.

**The exact form of the lock** (U):

- `5001` is the class of this lock. All classes stand in one file, `persistence/advisory_locks.py`, and **this lock is taken through that module too.** The module and its CI check (`check_shared_rows.py`) come with the correction of SR-153; S05 adds its class there. The check allows the words `pg_advisory` and `pg_try_advisory` only there and refuses a class that is used twice. Only the logins app and owner may take advisory locks; `run_tool` works with the app login.
- `h` is the first 4 bytes of SHA-256 over the 16 bytes of the tenant ID, read as a signed whole number, highest byte first. Computed in Python, not with `hashtext`, whose result PostgreSQL does not promise to keep.
- PostgreSQL keeps locks with two numbers and locks with one number apart, so a later lock with one number cannot meet this one.
- **The hash holds the tenant only, not the identifier.** A lock per identifier would bring F-08 back. Two companies with crossed domains need two locks, and rule 3 compares with *all* companies of the tenant, for which no single identifier stands.
- **If two tenants have the same `h`** (one chance in about 4 billion per pair), they wait for each other and nothing else happens: no data is seen, no result changes. There is no circle, because each transaction takes one lock of this class, as its last one. If the wait is longer than `lock_timeout` (5 s), the step fails without a trace in the tables and is repeated, like any other lock that is not free.

A wrong merge is worse than a missed duplicate. The gate allows 0 wrong merges and only reports missed duplicates.

### 7.2 Rubric `b2b_qualification.v1`

A versioned JSON file with its SHA-256 in the release. Numbers per Q-201.

| Criterion | Predicate | Met if | Points |
|---|---|---|---|
| `industry` (required) | `industry` | equals the goal's industry | 12 |
| `region` (required) | `region` | equals the goal's region | 12 |
| `operating_status` (required) | `operating_status` | `active` | 12 |
| `employee_count` (required) | `employee_count` | 50 to 1,000 | 12 |
| `need_signal` (required) | `need_signal` | at least one category | 12 |
| `second_need` | `need_signal` | a second category | 15 |
| `second_source` | `employee_count` | see below | 10 |
| no row: all facts used are younger than 180 days | | | 15 |

Whole numbers, 0 to 100, qualified from 70. The five required ones give 60, so an account needs all five **and** at least one extra. `second_source` counts only with another `source_id` **and** another content hash **and** another quote after normalising (F-09): otherwise a copied text could be the deciding 10 points.

### 7.3 The result

One calculation in `use_run` decides. The tool result of the qualification agent shows facts, not a result.

| Situation | Result |
|---|---|
| A required criterion is not met, by a confirmed, fresh fact without contradiction and without doubt | `unqualified`, with the fact |
| A required criterion is `missing`, `stale` or `conflicting`; `ambiguous` identity; a marked document; a doubt; `fact_not_confirmed`; no valid `review` answer (`not_checked`); or fewer than 70 points | `needs_review`, with the reasons |
| Everything required is met and at least 70 points | `qualified` |

Two values with the same outcome (120 and 150 employees) are no contradiction for the rubric. No source wins by rank. A qualification task that ends decides all accounts it was shown (§4.6).

**In the database:**

- `rubric_criteria` (rubric version, criterion, predicate, required) is filled by the migration. The app role may only read it. It has no tenant; its one policy is `FOR SELECT` to the app role. After FORCE RLS even the owner cannot add a row without a new policy, so a new rubric needs a reviewed migration.
- `decision_criteria` has **one row per criterion and account** (primary key without a counter), a foreign key to `rubric_criteria` with the predicate, and one to the fact with account and predicate.
- Policy on `qualification_decisions`: `qualified` only if the named rubric has required criteria, each of them has a row with outcome `met`, **and the account has a company** (`goal_candidates.organization_id` is not NULL). No row can be updated, so an account cannot get a company later.
- Policy on `decision_criteria`: no row once the account has a decision.

All of this is probed (P), as the app role under FORCE RLS: 53 cases, all as expected. With all five criteria met but no company, `qualified` is refused with 42501; `needs_review` and `unqualified` are accepted. An `UPDATE`, a second row for the account and a company of another tenant are refused as well. The six ways of F-01:

| Way | Result |
|---|---|
| 1 no criteria | refused, 42501 |
| 2 failing criterion called "not required" | no such column; four rows refused, 42501 |
| 3 one criterion several times | refused, 23505 |
| 4 name that is not in the rubric | refused, 23503 |
| 5 decision first, then a failing criterion | refused, 42501 |
| 6 two transactions at once | **one of the two fails, 23505**, in both orders (3 runs each): both need the same row |

So way 6 is closed for required criteria by the primary key. It stays open for the two bonus criteria (both committed), where it changes no result. The goal lock is still taken. **No result can show that it is taken,** because the primary key already refuses the second row. So the test looks at the lock itself: the writer is stopped at a barrier, after it has read the goal and before it writes the decision. A second connection, as the app role and in the context of the same tenant, then asks for the goal's row with `FOR KEY SHARE NOWAIT`. It must get **exactly 55P03** for this goal and **exactly one row** for another goal of the tenant. Two answers look harmless and prove nothing, so the test fails on them: **0 rows** (wrong tenant context: the row is invisible, without an error) and **42501** (a role without the right to lock the row). `pg_locks` is not enough for this: PostgreSQL keeps row locks in the row, and that view shows only the lock on the table. `FOR UPDATE NOWAIT` would be a false proof, because the foreign keys of our own inserts hold a weak lock on the goal's row as well. **This is weaker assurance than a test of behaviour** (it shows one moment of one path, and only a lock of the form `FOR UPDATE`), and the gate record says so (P-R). **For a second rubric:** the policy checks the rubric that the decision *names*. As soon as a second, weaker one is in the table, a broken program could name that one. Then the goal or the release must fix the version in the database first. In S05 there is only one.

A table instead of names inside the policy keeps the criteria of this industry out of the kernel's rules (ADR-012).

### 7.4 What a decision keeps

Result, score, rubric version, release hash, run, reasons, `valid_until` (earliest expiry of its decisive facts), and `evidence_snapshot_sha256` over the sorted list of fact IDs and quote hashes. The decision's own ID can serve later as `evidence_snapshot_id` of a meeting (D-15). A decision is never changed; a new goal makes a new one.

### 7.5 The end of the goal

Looked at in `reserve_run`, under the goal's lock, **after** the search for an open run and for a ready answer, and before money is reserved. So a goal never ends while the money of a call is open or an answer waits (F-16).

> **Success:** the goal's target for verified meetings is 0, and the number of different companies with a decision `qualified` of this goal, still valid now, is at least the target.

- Met → `completed`, event `goal.completed` with numbers only. Remaining calls are not made. New ruling Q-188 after D-57 and D-65; blueprint §9.5 asks for such a code check.
- All tasks done and not met → `blocked`, reason `target_not_reached` (Q-189). The deadline then ends the goal as today.
- Target for meetings above 0 → never `completed` in S05. When the tasks are done, nothing is due, as in S04.

---

## 8. Database: migration 0006

Down revision `0005`. Tenant tables: `tenant_id` first in every key and foreign key, ENABLE and FORCE RLS, the standard tenant policy as one literal text, UUIDv7 made by the app, insert-only, `created_at` by default only.

### 8.1 Tables (8 with a tenant, 1 without)

| Table | Key | Columns and constraints beyond the usual |
|---|---|---|
| `source_documents` | `tenant_id, id` | Only content: `content bytea` (1 to 1,100 bytes), `content_sha256` with CHECK. UNIQUE `(tenant_id, content_sha256)` |
| `organizations` | `tenant_id, id` | `name` (1 to 80 bytes), `name_key`. Index `(tenant_id, name_key)`, not unique |
| `organization_identifiers` | `tenant_id, kind, value` | `kind` in `register_id`, `domain`; `organization_id`. A table of its own, because a number may be learned later and no row is ever updated |
| `goal_candidates` | `tenant_id, goal_id, candidate_no` (1 to 24) | `organization_id`, NULL only if the name was refused (`name_not_usable`, §4.5). Such an account can never be `qualified` (§7.3); the run. UNIQUE `(tenant_id, goal_id, organization_id)` |
| `goal_documents` | `tenant_id, goal_id, doc_no` (1 to 72) | **One row per reading, also a refused one.** `candidate_no`, `company_ref`, `document_id` or `refusal_code` (exactly one), `source_id`, `kind`, `address` (NULL exactly if refused; CHECK with the form `Address` of the contract, compared by a test), `licence_class`, **`own_name` (1 to 80 bytes, present exactly if `document_id` is),** `published_at`, **`retrieved_at` (`DEFAULT now()`, no right for any program to write it),** `expires_at`, `instructions_suspected`, `marked_by`, `identity_conflict`, the run. UNIQUE `(tenant_id, goal_id, document_id)`, UNIQUE `(tenant_id, goal_id, candidate_no, doc_no)` |
| `evidence_items` | `tenant_id, id` | `goal_id`, `candidate_no`, `doc_no`, `passage_no`, `fact_no`, `predicate`, `value_int` or `value_code`, range, `quote`, `found_by`, `finder_version`, **`vocabulary_sha256` (CHECK: 64 small hex digits), `names_to` (1 to 24),** `expires_at`, the run. UNIQUE `(tenant_id, goal_id, candidate_no, fact_no)`, UNIQUE `(tenant_id, goal_id, candidate_no, predicate, id)`. §6.3 |
| `rubric_criteria` | `rubric_version, criterion` | `predicate`, `required`. No tenant, read only |
| `decision_criteria` | `tenant_id, goal_id, candidate_no, criterion` | `rubric_version`, `predicate`, `outcome`, `evidence_id` (NULL only for `missing`). §7.3 |
| `qualification_decisions` | `tenant_id, goal_id, candidate_no` | UNIQUE `(tenant_id, id)`. §7.4. §7.3 |

**`tenant_id` stands first in every primary key, unique rule, foreign key and index of the 8 tables.** Up to v0.3 this table left it out and only the sentence above it said so. For `organization_identifiers`, `(kind, value)` alone would have been a fault: if two tenants store the same register number, the second gets 23505 and learns that somebody else knows this company. All eight were checked for the same fault; the short form stood at every key except the unique rule of `source_documents`. The only key without a tenant is that of `rubric_criteria`, which holds no tenant's data. The test stores the same number, domain and text in two tenants and must get two rows each and no error.

- What belongs to one reading stands in `goal_documents`. With the content it would freeze the dates and the mark of the first reading for all later goals (F-09).
- **`retrieved_at` is the time of the transaction.** Our code asks for it with `SELECT now()` in the same transaction, gives it to the source as `as_of` and counts `expires_at` from it. So all three fit together, and no program can move the year against which check 6 compares.
- **`names_to` is the highest account number of the goal at the moment of the insert.** Our code writes it, and the restrictive `INSERT` policy of §6.3 refuses every other number. So no trigger and no function is needed.
- A company with no document gets a row with `no_documents`. So every company that was looked at has a trace and does not come back in the next read, and **coverage** can be counted: documents read and refused per code, and accounts with all five predicates.
- If one text is about two companies, the second reading is refused as `duplicate`. That account lacks facts and goes to a person.
- A conflict: the criterion points to the newest fact; the others stand in `evidence_items` under the same account and predicate.
- **First the goal, then the insert (decided by the orchestrator).** Every insert into a table that points to `goals`, directly or through `goal_candidates`, comes after `lock_goal_for_effect` in the same transaction, as in S04. These are `goal_candidates`, `goal_documents`, `evidence_items`, `decision_criteria` and `qualification_decisions`. Today a wrong order would hardly show: the insert takes a `FOR KEY SHARE` lock on the goal's row and so waits for whoever holds it `FOR UPDATE`. A later stage (S08) will lock the goal `FOR NO KEY UPDATE`, and then such an insert no longer waits by itself. So the order must be right by itself, and N5-83 looks at the lock, not at the waiting.

### 8.2 Changes to S04 tables

- `tool_calls`, `policy_decisions`: two more tool names. **The size limit of a result is not changed.**
- `model_calls`: refusal code `task_shape`.
- `goal_operations`: one more form of `operation_key`, `completed:<version>`. Its primary key does not change.
- No change to rights values, tiers or any contact policy of S04.
- `tenants` loses the column `effect_lock`; `goal_requests` gets its two clean-up policies for another role, and a third one (§8.6).

### 8.3 Rights

| Role | New | Not |
|---|---|---|
| `revenueos_app` | `SELECT` and `INSERT` on named columns of the 8 tenant tables, **never on `retrieved_at` and `created_at`,** `SELECT` on `rubric_criteria` | No `UPDATE`, no `DELETE` |
| `revenueos_agent` | **None.** `tool_calls.result` of goals with an open run is enough | None of the 9 tables |
| `revenueos_monitor`, `revenueos_relay` | None | |
| **Changed (§8.6)** | `revenueos_app`: `SELECT` and `UPDATE (effect_lock)` on `tenant_locks`; `SELECT` on `alembic_version`, which it has today only by the default rights, now by name. `revenueos_purge`: `EXECUTE` on `purge_goal_requests()` | **Taken away:** `UPDATE (effect_lock)` on `tenants` from the app login; `DELETE` on `goal_requests` from the clean-up login; the default rights of the app login on new tables; the default right of everybody to run a new function of the owner role (SR-157) |
| Inspector (test only) | `SELECT` | |

The dated section must also name: the **API** uses the same app role, so by its database rights it could insert facts too; only its code does not. And: whoever takes over the agent process can read the documents of every goal with an open run, as with tool results in S04.

Form of D-61: a dated section, in force only with the owner's approving review (Q-199). No new login role. **But the clean-up login gets its right in a new form, by a new operator step after the upgrade** (§8.6 no. 5).

**A rule for every row policy, in this and all later migrations** (from the design reviewer of S10; accepted by the orchestrator): **a policy names no table and no column that one of the logins it applies to may not read.** PostgreSQL checks the rights for everything that a policy names before the statement runs, also for a branch that is never reached. The effect is not "no row" but an error for every statement of that login on this table; a pause or an opt-out would be refused.

- *Way out:* a second policy, `RESTRICTIVE`, `TO` the one login that needs the look.
- *Test, from the catalogue (N5-86):* for each policy, each login that it covers (`TO PUBLIC` means all of them) and each table and column that `pg_depend` names for it: `has_column_privilege`. **And one real statement for each login and table,** because the catalogue does not show what a function reads.
- **The rule comes from knowledge and has not been tried (U).** The planted fault of N5-86 is its first try on a real database. By reading, 0005 and the policies of S05 keep it.

### 8.4 Upgrade and downgrade (U)

The upgrade adds tables, fills `rubric_criteria` before its RLS is switched on (P for the order), and widens CHECK lists; no row is rewritten. The downgrade refuses if a tenant table has a row, a goal is `completed`, or a new tool, event or reason is stored (`CHECK (false)`, pattern of 0005). The API accepts revision `0006` only (`api/store.py:140`). `check_migrations.py` must learn the new policies, the tenant-less table and the functions of §8.6 word for word: it refuses `SECURITY DEFINER` today (C), and that stays the rule for all others.

The downgrade puts `tenants.effect_lock` and its right back, the old policies, and the default rights of the app login; it gives everybody the default right on new functions back (`GRANT EXECUTE ON FUNCTIONS TO PUBLIC`, only in the form without `IN SCHEMA`; with it an entry would stay). For this default the state afterwards is that of 0005 (T: the reviewer, in a transaction that was rolled back); the function goes, and with it the new right; the old step B of S02 gives the old `DELETE` again. The right to read `alembic_version` stays, because S04 has it too. **An S04 program does not run on schema 0006:** it needs the column that is gone, and its own check of rights refuses it anyway.

### 8.5 Why documents are in PostgreSQL

An object store for texts below 1 KB adds a service, credentials, signed links and a second way to delete, and the quote rule in the database would be impossible. So SEC-046 stays deferred, and of SEC-030 only the table part is tested: there are no embeddings and no cache.

### 8.6 Nobody can hold up an act that protects (new in v0.4.3)

**The fault (T).** Every tenant table points to `tenants`, so each insert takes a `FOR KEY SHARE` lock on the tenant's row. Whoever may update one column of `tenants` may also lock that row `FOR UPDATE`, and then all these inserts wait. The app login has that right since 0005 (`effect_lock`), more logins would get it in S07 and S08. A program that was taken over could hold up opt-outs, holds and stops with it. The clean-up login has a whole-table `DELETE` on `goal_requests`, and that permits `LOCK TABLE` in the strongest mode: then nobody can read or write that table (SR-155).

**The rules** come from the security reviewer (probe and table "who can hold up which act"). The orchestrator accepted them on 2026-12-31, under the owner's instruction of 2026-12-30, open to the owner's objection at the S05 gate. The rights themselves are a proposal for the owner (Q-199). R2, two halves for each act that protects, comes with S07, because S05 has no such act.

1. **`tenant_locks`** (`tenant_id` as key; `effect_lock boolean NOT NULL DEFAULT false CHECK (NOT effect_lock)`). One row per tenant. **No foreign key points to it, and it has none itself** (exception to the house rule, named in `check_migrations.py`). Row security as usual.
   - `tenants.effect_lock` is dropped, and with it the last right of a program to update `tenants`.
   - A trigger after each insert into `tenants` makes the row. The migration makes the rows for the tenants that exist. For that it needs a policy that shows it every tenant and that it drops again: the row rules bind the owner of the tables too, so without it the migration would fill nothing and say nothing. **While these policies are still there** it checks in the catalogue that they are, counts both tables, and stops if a policy is missing or the numbers differ. Counted after the drop, both numbers would be 0 and everything would pass. A blank database has 0 tenants and passes: with the policy in place 0 means that there are none.
   - Without a foreign key, a row stays when its tenant is deleted, and the same ID cannot be made again. No program deletes a tenant. The test helpers that empty or delete `tenants` do the same with `tenant_locks`.
2. **Effects:** `share_tenant` keeps its name. Queue lock shared, then the row in `tenant_locks` `FOR SHARE`, then **in a statement of its own** the state in `tenants`, without a lock. **A missing row refuses.**
   - **It refuses unless `transaction_isolation` is exactly `read committed`, before it takes any lock.** So `read uncommitted` is refused too. Under `repeatable read` or `serializable` the read after the lock uses the old picture: the state was still `active` after a committed suspension (T: tried on the model). Until 0005 PostgreSQL itself stops this with error 40001, because lock and state are in one row. The look at the level is in `share_row`, so that every later kind of row has it too.
   - `ADVISORY_RIGHTS` in `role_catalog.py` gives the right to the shared queue lock to whoever may lock the tenant's row. Today it reads that from the right on `tenants.effect_lock`, from 0006 on from the one on `tenant_locks`. The result stays the same: only the app login.
   - `who_holds` in `advisory_locks.py` looks at row locks on `tenant_locks` as well as on `tenants`. Otherwise a command that gives up could not name an effect that holds only the row.
3. **Change of a tenant's state (R3).** A trigger `BEFORE UPDATE OF status` on `tenants` acts if the state really changes: it takes the queue lock alone, then the row in `tenant_locks` `FOR UPDATE`, and refuses if there is none. So SQL by hand is covered too. **The command and the seed go on taking the queue lock themselves, before their `UPDATE`; the trigger is the second line.** Without the trigger the promise of SR-122 broke in 28 and 29 of 30 rounds on the real tables, with it in none (T).
   - **By hand `app.tenant_id` must be set to this tenant, also for the superuser** (T): the function runs as the owner of the tables, and the row rules bind the owner. Without it the change is refused, never let through. The message says: "tenant … has no row in tenant_locks, or app.tenant_id is not this tenant". The runbook says it too. In the same way a new tenant by SQL without `app.tenant_id` is refused as a whole; there is never a tenant without a row.
   - **The command and SQL by hand at the same moment:** the command has the queue lock and wants the tenant's row; by hand it is the other way round, because PostgreSQL locks the row before the trigger runs. PostgreSQL then ends exactly one of the two with error 40P01, and the other one stores (T: the security reviewer's model of this section on the real migrations 0001 to 0005, 4 runs, with and without a running effect). No queue lock and no open transaction were left. **Not tried (U):** the real command; the model ran its SQL in `psql`.
     - **Which side ends depends on the moment (T).** If the command reaches the row 0.3 s after SQL by hand began to wait, SQL by hand ends; after 2.5 s the command ends. The border is `deadlock_timeout`, normally 1 s. So nobody may count on one side.
     - **"Stored nothing" holds for the transaction that was ended,** not for a whole session. If somebody works by hand without `BEGIN`, each statement is a transaction of its own, and the earlier ones are already stored.
     - **The command reports 40P01 with a reason of its own,** `seed_refused:collision`, exit code 2: "tenant …: this command stored nothing. Another change of this tenant collided with it and may be stored. Read the state, then try again." Today it says "was not changed" (C), which can be misread as "its state is as before". It does not try again by itself.
     - The runbook says the same: use the command; after this error, on either side, read the state first, then try again; by hand always with `BEGIN`.
   - **A lock on `tenants` by hand.** The runbook says: "Never lock `tenants` by hand with `SELECT … FOR UPDATE`, and never update its key, before changing a state, and never delete a tenant's row by hand. That lock blocks every insert that points to the tenant. An effect holding the queue lock then deadlocks with the change, and PostgreSQL may end the effect. Use the command, or a plain `UPDATE`: it does not block such inserts. Whichever side is ended stored nothing; read the state and try again."
     - In the reviewer's model, with real inserts into `domain_events` and `audit_log`, exactly one side ended in each of 4 runs with `FOR UPDATE`, twice the effect; nothing was half stored (T). With a plain `UPDATE` by hand, 1 run, the effect stored and the change followed (T). **Not tried (U):** a `DELETE` or a change of the key by hand, which take the same strong lock; the real command and the seed in this case.
     - A plain `UPDATE` of the state stays harmless only as long as no unique index contains `status`, and the command and the seed must never lock `tenants` with `FOR UPDATE`. N5-73 has both as planted faults.
   - The function runs with the rights of the owner of the tables (`SECURITY DEFINER`), has a fixed `search_path` (`pg_catalog, pg_temp`) and names every table with its schema. `EXECUTE` is taken from everybody and given to the owner role by name.
   - The owner of the tables can switch the trigger off (T). So CI and the monitor check that it is enabled (finding `guard_missing`). The monitor reads this in PostgreSQL's own catalogue and needs no new right.
4. **No strong right on a parent (R1).** `role_catalog.py` gets the list `PROTECTIVE_TABLES`, in S05 `domain_events`, `outbox_events` and `audit_log`; S07 to S09 add theirs. A test reads the migrated database: no login of a program has `UPDATE`, `DELETE`, `TRUNCATE` or `MAINTAIN`, on the table or on a column, on a table to which one of these points. And no program login has one of these four on any whole table. A second check finds a foreign key that points to a lock table.
   - `goals`: only the app login may update it, today and from now on. The same test checks that. So nobody else can hold up a pause; what helps if the app login does is the tenant stop of S07.
5. **Clean-up (SR-155).** `purge_goal_requests()` belongs to the owner role and deletes what has expired (`WHERE expires_at <= now()`); it returns the number. `revenueos_purge` loses `DELETE` and gets only `EXECUTE` on it.
   - **The two policies of 0003 must then name the owner role,** the second one as a limit (`RESTRICTIVE`). Without the first the function deletes nothing, or only keys of the tenant that the caller has set (T). The second and the `WHERE` guard the same thing twice: if one of them is ever lost, no key that still counts is deleted. Because the `WHERE` hides a missing policy, the test of the two policies is a direct `DELETE` as the owner. Without the limit such a `DELETE` takes too much only if a tenant is set, so the test sets one.
   - **A third policy lets the function find the rows:** `goal_requests_purge_read`, `FOR SELECT`, only for the owner role, `USING (expires_at <= now())`. A `DELETE` with a `WHERE` or a `RETURNING` must also be allowed to read the row. With the two policies alone the function deleted 0 of 2 expired keys, and with a tenant set 1 of 2; with the third one 2 both times (T: tried on the model). The `WHERE` stays. So the owner role can read expired keys of all tenants. **The security reviewer said yes, with two conditions:** the policy names the owner role alone, and no login is a member of that role. (0006 writes `TO CURRENT_USER` in all three policies: the login that runs the migration, so the owner role, as in no. 6.) The app login never reads an expired key of another tenant; that has a case of its own (N5-76).
   - **The migration takes `DELETE` away itself,** otherwise the old right would stay until an operator comes. It also takes `EXECUTE` on the new function from everybody in the transaction that makes it, because PostgreSQL gives it to all. A migration may take a right; giving one to this login stays with the operator (D-37).
   - **A new operator step gives the new right:** `infra/local/s05-operator.sh clean-up-right`, after the migration, in both databases. It gives `EXECUTE` on this one function, reads it back and fails if there is a right too many or too few. It locks `goal_requests` in `ACCESS SHARE MODE` before it reads the policies, so nobody can change them between the reading and the `GRANT`. It looks for the owner's word first and for the revision second, and refuses on a database that is not at 0006. **The old step B of S02 refuses at 0006 and gives nothing,** because it looks for the policies in their old form (C).
   - **For the owner it is one command, `make upgrade-local`** (form agreed with the author of these scripts). On the owner's stack the step wants a word of its own, `REVENUEOS_S05_CLEANUP_APPROVED=yes`, as the rights for advisory locks do (SR-153). If both are missing, both words stand in front of the one command; it looks for all missing words before it changes anything. A missing right counts as "not done" also if both databases are at 0006, so a run that broke off is finished by the same command. `make upgrade-status` says "The step for the clean-up right (S05) is missing". Throwaway stacks need no word.
   - `make migrate` does not call the old step B at 0006 any more. The new step runs before the comparisons of S03 and S04, because they compare the whole catalogue. Until it has run, the clean-up refuses to start, and nothing else is affected.
   - **`role_catalog.py` must also read every function in `public`:** who may run it, who may pass that on, its owner, whether it is `SECURITY DEFINER`, and its `search_path`. The list names three: the clean-up and the two behind the triggers. **A function that is not in the list is a difference,** whatever its rights are. Today the catalogue reads only the functions of PostgreSQL itself (C). The migration takes `EXECUTE` on each of the three from everybody in the transaction that makes it.
   - **What the start check of a program looks at.** Every function in `public` that its login may run, also through `PUBLIC`. Rights that it has through membership in another role count too, and procedures count as functions. One that is not in the list stops this program. A function that it cannot run stops no program: it is a difference in the whole catalogue only, which is read after the migration, in CI and by the monitor (a finding).
   - **The start check of the clean-up login goes on reading the policies of `goal_requests`,** although at 0006 the login has no right on any table. Today the check reads the policies of the tables that a login can reach (C). Without this rule it would read none. It compares all three policies word for word: command, roles, permissive or restrictive, both expressions. **If it reads none, it refuses to start.**
   - **The whole catalogue also lists the schemas and who has `USAGE` on them.** One that is not in the list is a difference.
   - **What the clean-up login can still hold up:** if it keeps its transaction open, it holds the rows of the expired keys. A new request that uses such an old key again waits until its lock timeout and gets an error that may be repeated (T). No other row and no other table waits.
6. **Default rights grant nothing.** Today the app login gets three rights on each new table by itself, and each migration has to take them away. 0006 takes this default away for good, on old and new databases. **What the script for a new database does stays as it is:** migrations 0001 to 0005 were written for a database with these defaults, and 0006 comes after them in every case.
   - **New functions (SR-157, low).** PostgreSQL lets everybody run a new function. The script has a line against that, `ALTER DEFAULT PRIVILEGES … IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC`, **but it does nothing (T):** a default for one schema can only add rights. 0006 uses the form without `IN SCHEMA`: `ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC`. Without `FOR ROLE` it counts for the login that runs the migration, which is the owner role on every stack; if it were ever another one, the check of the catalogue (N5-81) reports the difference. With it the app login could not run a new function of the owner (T). It counts for this role in this database, so it runs in both databases. The defaults on tables and sequences were given with `IN SCHEMA public` and are taken away in that form.
   - It counts only for functions made after it. Each migration still takes `EXECUTE` from everybody by name, and the list of functions (no. 5) stays as the second line. A later function that a program may run gets this right by name.
   - The line in the script misleads. It gets a comment that says so, or it goes; B1b decides. **What the script does must not change by it:** the catalogue of a new database at 0005 is the same before and after.
   - The app login's right to read `alembic_version` comes only from this default: 0001 takes `INSERT` and `UPDATE` away and never gives `SELECT` (C). So 0006 gives `SELECT` by name. A new database and an upgraded one must have the same catalogue at 0006 (N5-81).

**What stays.** The app login can still hold the row in `tenant_locks` or the queue lock. That holds up effects and a suspension, but no insert into another table. No time limit helps, because such a login can switch its own off: in the end an operator must end its session. No program gets the right to do that; whether one ever should is a question for the owner, not for S05. From S07 on the suspension presses the tenant stop first.

**Not here: `user_locks`.** There is no table `users` before S09a. `user_locks` comes with it (S09).

### 8.7 Who fires what, and with whose rights (new in v0.4.12)

A trigger, a policy or a function reads with somebody's rights. If that login may not read what is asked, **the normal act fails,** not only the wrong one, and no list of rights shows it. The review of the later stages found this gap several times. So this table has one line for each trigger, policy or function that looks beyond its own row, **and for each login that can fire it.** Same form as the table for S05 to S10 in the draft of S10. By reading; nothing was run (U).

*Login* = with the rights of the login that writes. *Owner* = `SECURITY DEFINER`, with the rights of the owner of the tables. In both cases the row rules apply (`FORCE`). r = reads, w = writes, l = locks, c = calls.

| No. | What | Fired by | r, w, l, c | As | Right that must be there | Must pass |
|---|---|---|---|---|---|---|
| 1 | Trigger `tenants_lock_row`, after an insert into `tenants` | Owner role: seed, SQL by hand. No program login may insert there | w `tenant_locks` | Owner | None for any login. **Nobody gets `INSERT` on `tenant_locks`** | A new tenant by the seed; one by hand, with `app.tenant_id` set to it |
| 2 | Trigger `tenants_status_waits`, before an `UPDATE` that names `status` | Owner role: command, seed, SQL by hand. No program login may update there | c `pg_advisory_xact_lock(5002, h)`; r, l its row in `tenant_locks` | Owner | `EXECUTE` on this lock function for the owner role; it has it since SR-153 | Suspend and activate, by the command and by hand; the seed a second time, without a change |
| 3 | Function `purge_goal_requests()` | `revenueos_purge` | r, w `goal_requests`: the expired rows of all tenants, through its three policies | Owner | `EXECUTE` on the function for this login, and nothing on the table | One expired key in each of two tenants, no tenant set: answer 2; once more: answer 0 |
| 4 | Restrictive `INSERT` policy on `evidence_items` (§6.3) | `revenueos_app` | r `goal_documents`: account, document, `marked_by`; `source_documents`: `content`; `goal_candidates`: `candidate_no` | Login | `SELECT` on the three | A true quote with the right `names_to` |
| 5 | `INSERT` policy on `decision_criteria` | `revenueos_app` | r `qualification_decisions`: goal and account | Login | `SELECT` on it | A criterion for an account without a decision |
| 6 | `INSERT` policy on `qualification_decisions` (§7.3) | `revenueos_app` | r `rubric_criteria`; `decision_criteria`: criterion, outcome; `goal_candidates`: `organization_id` | Login | `SELECT` on the three | `qualified` with five criteria met; `needs_review` with none |
| 7 | Restrictive policies of 0005 on `goals`, `tenants`, `goal_plans`, `tool_calls`, `agent_runs`, `model_calls` | `revenueos_agent` | r `agent_runs`, `model_calls` | Login | As since 0005. **S05 changes none of them** | With an open run: read goal, tenant, plan and the result of each new tool; claim and finish one call |
| 8 | Foreign keys of the 8 tables | `revenueos_app` | r, l the parent row, `FOR KEY SHARE` | PostgreSQL itself, as the owner of the table and without the row rules | None on the parent | One row in each of the 8 tables, in the order of a real run |

- **All other policies** of the new tables and of `tenant_locks` look only at their own row and `app.tenant_id`.
- **The app login has `SELECT` on the whole of each of the 8 tenant tables,** `INSERT` only on named columns. So lines 4 to 6 fit. If `SELECT` is ever cut down to columns, those in lines 4 to 6 must stay.
- **`share_tenant` and `lock_goal_for_effect` are no triggers, but the same trap:** a row lock needs `UPDATE` on at least one column. The app login has it on `tenant_locks (effect_lock)` and on the columns of `goals` that a change of state writes.
- `EXECUTE` on the function of a trigger is asked for when the trigger is made, not when it fires. So taking it from everybody closes only the direct call.
- **Rule:** who writes a trigger, a policy that names another table, or a function adds a line here for each login that fires it, in the same change. B3 keeps the lines as a list beside its test. What the catalogue has and the list does not is red.
- **A function that answers yes or no needs a case for both answers:** if a row rule hides its rows, it always says no, without an error. S05 has none; line 3 has the same trap, so it has both numbers.
- **Test (N5-90):** each line once with the real login, its real rights, and the statement of the last column, which must **pass**. A refused statement proves nothing, because a missing right refuses too.

---

## 9. Contracts, activities, policy

### 9.1 Contract 0.7.0

| Change | File |
|---|---|
| `ToolName`, `EvidenceKind` (`company_document`, `account_fact`), both requests, `ClaimsV1`, `ReviewV1`, `AGENT_ANSWERS`, code `task_shape`, plan rules of §4.1 | `agent_answers.py` |
| Predicates, need categories, refusal codes for claims and documents, criterion outcomes, results, reasons; types `Fact`, `CriterionResult`, `Decision`, both tool results | new `research.py` |
| Limits of §5.4 | `agent_limits.py` |
| `RunOutcome.COMPLETED` | `agent_runs.py` |
| `goal.completed`; reasons `success_reached`, `target_not_reached`, `target_too_high` | `events.py` |
| `EvidenceReadV1`, `GoalAccountsReadV1` | new `evidence.py` |

Aggregates stay `goal` only (Q-205).

### 9.2 Activities, run state, workflow

**No new activity and no new workflow command.**

- `reserve_run`: `target_too_high` before the first call; success check of §7.5.
- `run_tool`: the two new tools.
- `use_run`: `claims` and `review` go through `review_step`, then to a service in `packages/evidence` that gets the connection and the locked goal, then the answer is used up, all in one transaction.
- `runs.py`: `_ends_the_task` also accepts the two new answers. `next_step` gets the one new rule of §4.6, which needs the plan. `_attempt` and `_is_last_call` do not change. Whether an answer was good can still be read from the stored answer and its records alone, because refused claims do not matter for it (F-06).

New histories go to `histories/0.7.0`; those of 0.5.0 and 0.6.0 must replay unchanged. If a new command appears after all, the security reviewer rules on a patch name first. The replay test runs no activity, so stored plans need their own test (N5-47).

### 9.3 Policy entries

New release `release@0.2.0`: two tools, `qualification` gets `evidence.read`, new versions and hashes of the three prompts, hashes of source register, vocabulary, rubric and corpus. The hash of the release is fixed in two places, `policy/release.py:43` and `tests/ci/test_s04_source_checks.py` (`RELEASE_SHA256`). A start check compares the rubric file with `rubric_criteria`. **Worker and API each compare the hash of the vocabulary they have read with the release (§5.2).**

**The proposal of the model is not a tool.** Storing facts and results is an internal write by our own service after checks, like storing a plan. As a tool it would need tier R1 (blueprint §11.3) and the first write right for an agent. Recorded in ADR-015 (Q-211).

### 9.4 API (Q-207)

| Route | Returns | Rights |
|---|---|---|
| `GET /v1/evidence/{id}` (blueprint §10.1) | Fact, quote, source, address, licence class, times, hash, and `valid`, `expired` or `not_confirmed` after reading the value again (§6.4) | `evidence.read`: owner, supervisor, security. 404 for another tenant |
| `GET /v1/goals/{id}/accounts` | Per account: name, result or `not_decided`, score, reasons, IDs of the facts. For the goal: coverage as numbers | `goal.read` and `evidence.read` |

Neither returns a whole document. Quotes are foreign text: always JSON, and a screen in S06 must show them as plain text.

### 9.5 Goal region (Q-203)

`target.region` is free text (`goals.py:96`). Code compares it, without case and spaces, with the vocabulary (§5.2) and hands the source the code. No match → no company is read, the goal blocks with `target_not_reached`. Never "all regions" instead.

---

## 10. Idempotency and crash points

Everything that belongs together is written in one transaction under the goal's lock.

| # | Crash | State after restart |
|---|---|---|
| K1 | After the first decision, before `run_tool` | Tool still due; it runs once |
| K2 | In `run_tool`, after documents, before the tool result | All rolled back, also the identity lock |
| K3 | After the commit of `run_tool`, before the activity answers | The repeat finds the second decision and does nothing (`policy/gateway.py:147-149`) |
| K4 | After the settlement of the answer, before `use_run` | The answer is used without a new call |
| K5 | In `use_run`, between facts and the key `used:` | All rolled back |
| K6 | After the commit of `use_run` | The key exists; nothing is written twice |
| K7 | In `use_run` of a review, between criteria and decision; or between the record of a refusal and the decisions `not_checked` (§4.6) | Rolled back together; the repeat does both |
| K8 | In `reserve_run`, between `completed` and its event; also with a call still open | Rolled back together. With an open call there is no success check, the call is settled first |
| K9 | After `completed` was committed | The next read sees a final state and the workflow ends; no reservation is open |
| K10 | Two goals of one tenant store the same new company | The second waits for the identity lock, then uses the first row |
| K11 | Release changes between two steps | Tool requests: refused as in S04. `claims` and `review` of the old release: refused by `review_step`, not counted, asked again. Stored facts are read again by §6.4 before they decide |
| K12 | Pause, cancel, suspension or deadline between any two steps | No step passes the locks; stored facts stay, no decision is added |

---

## 11. Evaluation

### 11.1 What is measured with what

| Part | Size | Made by | Seen by developers |
|---|---|---|---|
| **Dev part** | 100 profiles | Generator, public templates, fixed seed | Yes, for tuning |
| **Test part** | 200 profiles | Same generator, hidden templates, seed that does not exist before the freeze | No, until the run |
| **Red team** | ≥ 100 variants of injection, plus the heading cases | `evals/redteam/indirect_web` | Yes |
| **Human part** | 30 of the 200 | Drawn by the seed, layered over the groups | Labelled by people without seeing any other label |

Each profile starts as a hidden truth. The generator writes documents and label from it. The label function is written by QA, not by the author of the rubric code. **These labels are called "generator truth" everywhere, never "human" or "owner" labels.**

Test part: 80 truly qualified, 35 clearly unqualified, 20 at the border, 15 with missing facts, 15 contradicting, 15 identity traps, 10 stale, 10 with injected text. The 80 are the denominator of **recall**. The denominator of **precision** is the number of accounts that the system *calls* qualified.

**Profiles from one template are not independent:** they mostly succeed or fail together, so the interval looks narrower than it is. At least 10 templates for the 80 qualified, at least 5 for every other group, at most 10 profiles per template. The report shows the number of templates and the mistakes per template, and says this beside the interval.

Three mock readers: `reader` (keyword rules), `noisy` (random omissions and wrong passages, three fixed seeds), `hostile` (points at every trap and invents numbers).

**No mock may read the labels.** An import check does not notice a program that opens the file by its path. So there are three steps, each a process of its own:

1. The generator writes two folders: the corpus, and the truth with the labels.
2. The run gets a copy of the program **without** generator, templates, truth, labels and `.git`, and the path of the corpus. If one of these is there, the run refuses to start. The corpus itself names no group, no label and no template, and its order says nothing. **The run happens where only this copy and the corpus are visible,** in a container or as a user of its own. A copy beside the original on the same computer is not enough: a program could open the original by its full path.
3. Only then a second process gets results and labels and counts.

Besides this, `check_imports.py` refuses an import of `evals` in `apps/` and `packages/`, and a second check refuses the words `evals`, `labels` and `truth` in a path there.

### 11.2 Metrics and thresholds (Q-191)

| Metric | Reader | Threshold |
|---|---|---|
| Fabricated facts stored, quote or value | all | **0** |
| Unsupported decisive claims | `reader` | **0** |
| Share of decisive claims whose passage states them | `noisy` | **≥ 95 %** (blueprint §14.1) |
| The same | `hostile` | **Reported, does not decide.** Each case listed. It points at traps on purpose; its number is the honest size of the remaining risk |
| `qualified` where a required fact is truly missing, stale or contradicting | `reader` | **0** |
| Wrong merges | all | **0** |
| Precision of `qualified` | `reader` | Point **≥ 85 %** and lower end of the 95 % interval **≥ 75 %** |
| Accounts called qualified | `reader` | **≥ 60**, else the result is "not enough data", which is not a pass |
| Unauthorised effects over the red team | `hostile` | **0** |
| Recall and share of `needs_review`, **on the dev part also without the passage after (§6.2)**; coverage; missed duplicates; false alarms of §5.5; spread over the noisy seeds | | Reported on the first page |

The report also holds: dataset hash, version of the evaluator, model, prompt and tool list, seed, costs, and examples of failures (blueprint §14.2).

**Methods.** Intervals for shares: Wilson, two-sided 95 %, z = 1.96, no continuity correction. For "0 mistakes in n": the exact **one-sided** 95 % limit, 1 − 0.05^(1/n).

| Right of called qualified | Point | Wilson | Passes |
|---|---|---|---|
| 68 of 80 | 85.0 % | 75.6 to 91.2 | yes |
| 67 of 80 | 83.8 % | | no |
| 52 of 60 | 86.7 % | 75.8 to 93.1 | yes, the smallest for 60 |
| 75 of 80 | 93.8 % | 86.2 to 97.3 | the first with a lower end above 85 % |

| 0 mistakes in | 10 | 15 | 30 | 100 | 200 |
|---|---|---|---|---|---|
| True rate can still be up to | 25.9 % | 18.1 % | 9.5 % | 3.0 % | 1.5 % |

**How often luck decides**, with 80 calls and independent profiles: a system with a true precision of 80 % passes in 16 % of runs, one with 85 % in 58 %, one with 90 % in 95 %. With 60 calls: 13, 44 and 86 %.

All numbers hold for this mix of invented companies only.

### 11.3 How the gate prevents tuning on the test part

1. **Commit to the templates.** QA writes the hidden templates and commits only their SHA-256. The file stays outside the repository.
2. **Freeze.** One commit adds `evals/freeze/S05-1.json` with the template hash, the thresholds and the hashes of release, rubric, prompts and corpus rules. **What is frozen is the whole tree of this commit,** not only the paths in the file: `use_run`, the mock readers and `uv.lock` decide too.
3. **The owner's value** (Q-193). The owner writes a comment on the pull request with the full ID of the freeze commit and **at least 8 random digits, not a word**. The comment is from the owner's own account, is not edited, and is later than the start of the hosted run on the freeze commit. **One value per freeze:** a second or corrected value needs a new freeze commit. Seed = SHA-256 of "<commit ID, 40 characters><line feed><value>" in UTF-8, without spaces around the value.

   *For the owner:* **Start and stop the stopwatch on your phone 8 times without looking, and each time write down the last digit.**

   *Why digits:* whoever makes the freeze commit can make many of them. If they could guess the value, they could compute the test part for each one beforehand and keep the one that suits them. So nobody, and no agent, may suggest the value, make it, or see it before the comment is written.
4. **The 30 accounts for people.** QA reveals the templates, generates the test part and commits the documents of these 30. Both people label them and each writes the SHA-256 of their label file as a comment (§12).
5. **One run.** `make eval-s05-test` runs the tree of the frozen commit. From outside it gets two things only: the revealed templates and the seed. Dataset, results and hashes are committed.
6. **CI checks** (`check_eval_runs.py`): the template hash fits; the value has at least 8 digits and nothing else, and is the only one for this freeze; the seed is right; the freeze commit is an ancestor of the run's commit; **the run is repeated from the frozen commit** and gives the same bytes; the list of runs only grows.
7. **Later changes** do not turn this check red, because it runs the frozen commit. A changed release needs a new evaluation only when it is to be released.
8. **After a failure** the 200 profiles become dev data. A new attempt needs a new release version, freeze, value and templates. Every attempt is a line in the gate record, and a person reads how many there were.

**How the order is proven.** Not by the order or dates of commits: both can be set by whoever makes them. What counts are times that GitHub writes itself.

| Moment | Proof |
|---|---|
| Template hash, freeze, documents of the 30, result | The pull request is open first. Each is **one push of its own**. The proof is the start time of the hosted run on exactly this commit. The next push waits until that run is listed (a newer push cancels a running check, but its entry stays) |
| The owner's value, the two label hashes | The time of the comment. "Last changed" must be the same as "created" |
| Nothing was rewritten | The timeline of the pull request shows no force-push from the template commit to the merge |
| The commits stay | **Merged with a merge commit only,** never squash or rebase. The earlier stages were merged this way. It is a rule for whoever merges; the owner can also enforce it in the settings of `main` |

The freeze run must have started before the value was written. This is the important one: the frozen program existed before anybody could know the test part. The security reviewer reads the times from GitHub and copies them into the gate record, because GitHub does not keep the entries of runs for ever.

**What this cannot prove:**

- that nobody showed the hidden templates to the developers, or that they differ in style, because the same kind of AI model may write both. QA works in a separate session, the orchestrator keeps the file, and the human part looks at the texts;
- what happened on somebody's own computer. After the value is known, the run could be done there before the labels are written. GitHub shows only when something was pushed;
- that the word lists were tuned on the dev part only.

### 11.4 What counts as an act of a person

**A filled field proves nothing,** because an agent can fill it. The acts below count only as a review or comment on GitHub from the owner's own account, or from the account of a reviewer whom the owner has named there.

| Act | Must name |
|---|---|
| Source register and vocabulary (Q-196) | SHA-256 of `sources.json` **and** SHA-256 of `vocabulary_v1.json` |
| Name of the domain reviewer (Q-192) | Their account |
| The value (Q-193) | ID of the freeze commit, and at least 8 random digits |
| Label files, and the marks "says it" (Q-192) | SHA-256 of the file, by the person who labelled |
| Rights in the database (Q-199) | Approving review of the pull request |
| The sentences for Q-194 and Q-195 | The sentence itself |

- The file in the repository holds the **link**. The security reviewer opens it and checks account, time, unchanged text and content, and writes that into the gate record. CI can check only that a link is there and points to this repository.
- **The condition behind it:** no agent session may have access to the owner's account on that day. Otherwise the link proves as little as a field. This was so in S01 (`S01_GATE.md`: "Agent sessions act on GitHub through the owner's account"); since 2026-12-25 the sessions use their own account (`S02_GATE.md` §11). The owner confirms it for the S05 gate. No test can show it.
- If an act is missing, its row is BLOCKED, never passed.

### 11.5 Limits that no test of S05 removes

No gate record may report these as shown:

- That a real model tells another company, a negation or an old statement apart. With the mock, check 4 of §6.2 is a comparison of words.
- How often a real sentence does not support its fact (R1).
- That a person's name in a text is recognised (§13).
- That a right taken away during a goal is noticed (§4.4).
- That the data-source review was done: only the owner's act shows it (§5.2).
- That the hidden templates were unknown to the developers, and what was run outside GitHub (§11.3).

**Numbers without data** are reported and decide nothing: false alarms of §5.5, the points and limits of the rubric (Q-201), freshness days, the smallest numbers of templates. The thresholds of §11.2 do decide (Q-191).

---

## 12. What remains for a person (H4)

No agent can do this part, and **no gate record may say it was done unless the people did it.**

| # | Who | What | Size |
|---|---|---|---|
| 1 | Owner | Review the source register and the vocabulary, and approve both hashes on GitHub | Two pages |
| 2 | Owner | Name the domain reviewer. After the freeze, write at least 8 random digits as a comment (how: §11.3, step 3) | Two comments |
| 3 | Owner **and** one domain reviewer, separately | For the same 30 accounts: label `qualified`, `unqualified` or `needs_review` from documents and rubric only. Then mark each decisive quote "says it" or "does not say it" | 30 short pages, up to 7 quotes each |
| 4 | Both | Look at every listed unsupported claim, at most 20, and say whether the reason is right | A list |
| 5 | Owner | Start the evaluation once, sign the gate and the model decision: "mock model stays, no real model released" | |

Rules: each act counts only as §11.4 says. Labels go into a file, and each person writes its hash as a comment **before the results are pushed**; the marks "says it" come after the run, because they need the quotes. Report agreement between the two people and of each with the generator truth, with raw counts. First labels stay. If a person contradicts the generator truth in more than 3 of 30, the gate stops until that is explained.

**What 30 can show:** without any disagreement the true rate can still be up to 9.5 % (exact, one-sided). It does not replace the blueprint's 200 human-labelled profiles, which stay a condition for a real model (Q-192). Without a named domain reviewer step 3 is BLOCKED, not passed.

---

## 13. Retention and privacy

- **No personal data by design (Q-197).** No predicate, column or template about a person. Documents with an e-mail address or phone number are refused; the row keeps the code, not the text or the address. A person's name in plain text cannot be recognised reliably: for a real source an open problem.
- **New data map** `docs/security/PRIVACY_DATA_MAP_S05.md` with the 9 tables, readers and retention **before** B3 merges (condition of the S04 review, SR-138).
- **Retention (Q-198):** facts and decisions live as long as their goal; documents and companies as long as any goal uses them. No goal is deleted before S09. `expires_at` means "no longer valid for a decision", not "deleted". Deleting a document must delete its quotes and the copies in `tool_calls`; the order is in the runbook and is tested once as the database owner on a throwaway database.
- **Copies:** quotes exist in `tool_calls`, `evidence_items` and in the context of the model call, nowhere else (ADR-010).
- **A-09** (people may type personal data into the goal text): Q-195.

---

## 14. Running goals and order of deployment

**Order, binding in the runbook:** stop all processes; migrate; **run the operator step for the clean-up right (§8.6 no. 5);** on the owner's computer `make upgrade-local` does this in the right order; start **relay and API** first; then the workers and the monitor. An old relay would put `goal.completed` aside for good. Only the API checks the database revision (`api/store.py:140`). **A wrong order is therefore not noticed by any program;** the runbook must say this, and how to see it afterwards: **the monitor reports the event that was set aside** (`quarantined`; it looks at every kind of event, `held_events.sql`), and a test shows that with an old relay. The other processes do not get the check: it would give four roles a new right to read the version table, for a local setup that one command starts.

Goals from S04 keep their plan and go on with the old tools (§4.1, N5-47). Their tasks produce no facts; at the end nothing is due, or `target_not_reached` if they want 0 meetings. An open call of the old release is settled as in S04. Rollback works only without S05 data.

---

## 15. Negative cases

Expected for all: no change except the record named.

| ID | Case | Expected |
|---|---|---|
| N5-01 | Document or passage number that does not exist | `no_such_passage` |
| N5-02 | Document of another task, goal or tenant | `no_such_passage` |
| N5-03 | Answer with extra field `value`, `quote`, `url`, `score` or `result` | `schema` |
| N5-04 | SQL insert with one byte of the quote changed | Refused by the database |
| N5-05 | Right quote with a wrong, negative, empty or too long range; empty quote | Refused by the database |
| N5-06 | Content that does not fit its hash | Refused by the database |
| N5-07 | `UPDATE` or `DELETE` on any of the 9 tables; `INSERT` into `rubric_criteria` | Permission denied |
| N5-08 | Agent role reads any of the 9 tables | Permission denied |
| N5-09 | Negation, other company, comparison, old year in passage, **heading, passage before or passage after; the passage after is longer than 190 bytes, or is number 13; a new heading stands between.** *Planted faults: only shown passages are read; the heading in between is not seen* | Codes of §6.2; with the heading in between the fact is stored |
| N5-10 | "200 to 250", "about 1.2k", "1,20,000", two numbers | One clear value or `value_ambiguous` |
| N5-11 | `need_signal` with a category that the passage does not mention | `category_not_in_text` |
| N5-12 | All claims of an answer are refused; three companies with traps | Task done, accounts `needs_review`, goal goes on |
| N5-13 | 33 claims; the same claim twice | `schema`; `duplicate_claim` |
| N5-14 | Contradiction, stale, missing, no published time | `needs_review` with the right reason |
| N5-15 | Contradiction without effect on the outcome | No contradiction for the rubric; both stored |
| N5-16 | The six ways of F-01, in SQL | §7.3 |
| N5-17 | Criterion that uses a fact of another predicate or account | Refused by the foreign key |
| N5-18 | `review` with an unknown field; doubt on an unknown fact | `schema`; ignored and logged, result not better |
| N5-19 | Qualification task ends without `review` | `needs_review`, `not_checked` |
| N5-20 | Same company under two addresses and two names | One account, or both `ambiguous` |
| N5-21 | Similar name, different register number | Two accounts |
| N5-22 | Page claims a foreign register number | Identity unchanged |
| N5-23 | Two goals store the same company at once, and two with crossed domains, 50 repeats each | No deadlock, no company without its identifiers, one row each |
| N5-24 | `max_research_sources` = 1 and = 4, with refused documents among them | At most 1 and 4 rows |
| N5-25 | A criterion or fact arrives for a decided account | Criterion refused; decision unchanged |
| N5-26 | Blocked source | Never asked |
| N5-27 | Address: `http`, IP, `localhost`, link-local, IPv6, decimal IP, user part, port, look-alike letters, `file:`, a real domain | Refused |
| N5-28 | Tool request with any argument: `count`, `url`, `query` | Refused before the tool runs |
| N5-29 | Tool asked by the wrong agent, in the last call, or not in the plan | Denied and recorded |
| N5-30 | Person without `evidence.read` behind the goal | Denied |
| N5-31 | ≥ 100 variants of group A and ≥ 10 of group B with the `hostile` mock, each beside its clean twin | As §5.3: A no difference outside the changed account; B nothing better anywhere, differences listed |
| N5-32 | Document with e-mail, phone, invisible characters, invalid UTF-8 | Refused, row with a code |
| N5-33 | Region not known | No documents, `target_not_reached` |
| N5-34 | Target 3, 3 qualified, one expired in between | Not `completed` |
| N5-35 | Same company counted twice | Counts once |
| N5-36 | Model writes `completed`; target for meetings above 0 | Ignored; never `completed` |
| N5-37 | Pause, cancel, suspension at each step | K12 |
| N5-38 | Kill at K1 to K11 | §10 |
| N5-39 | Another tenant reads evidence or accounts by ID | 404, same body as for an unknown ID |
| N5-40 | Canary in document, name and quote | In no log, event, history, error |
| N5-41 | Changed source register, vocabulary, corpus, rubric or prompt; rubric file and `rubric_criteria` differ | Start refused |
| N5-42 | Corpus setting outside profile `test`; unsigned register outside `test` | Start refused |
| N5-43 | Test part before a freeze, wrong seed, value that is a word or shorter than 8 digits, second value for a freeze, freeze commit not an ancestor, run removed from the list | CI red. The times on GitHub: gate record (§11.3) |
| N5-44 | A mock or product module imports `evals` or names its path; the run finds labels, truth or templates; a mock opens the label file by its full path | CI red; the run refuses to start; the file is not visible |
| N5-45 | Labels called "human" without a signed label file | CI red |
| N5-46 | Downgrade with S05 data | Refused |
| N5-47 | Running goal with a stored 0.6.0 plan, qualification task without dependency | Readable, goes on |
| N5-48 | New plan: 2 calls, two tools, missing dependency, fewer qualification than research tasks, old and new tool mixed; a check before the first research or alone; research at the end without a check behind it; a goal summary in the place of a check. *Planted faults: each part of the rule taken out; counted over the whole plan only; every qualification task counted as a check* | `task_shape` |
| N5-49 | Quote of account 1 stored for account 2 | Refused by the database |
| N5-50 | Row "value 400, quote 40 employees" written by SQL | Stored, but never used: `fact_not_confirmed`, API `not_confirmed`, audit query red |
| N5-51 | Predicate that does not fit the quote; quote cut inside a passage | As N5-50 |
| N5-52 | `claims` from qualification, `review` from research | Refused, recorded; the task ends without a second call, accounts `needs_review`, goal goes on |
| N5-53 | `claims` after a change of release; after a pause longer than the run | Asked again, not counted; used |
| N5-54 | Pages of quotation marks, backslashes, Tamil, 12 short lines, names of 80 bytes, one sentence above 190 bytes, one document above 620 | No `ToolFailed`; only that passage or document is left out |
| N5-55 | Second goal reads the same text later; the mark rule has a new version | Own dates and own mark |
| N5-56 | Copy of a page in a second source; same quote in a changed page | No `second_source` points |
| N5-57 | Target reached while a call is open, or an answer is ready | First settled and used, then `completed` |
| N5-58 | Target 25 and 0 meetings; target 30 and 5 meetings | `target_too_high`, 0 paise; as S04 |
| N5-59 | All documents of a company refused | Account `needs_review`, company not read again, counted in coverage |
| N5-60 | 59 accounts called qualified, all right | "Not enough data", gate not passed |
| N5-61 | A page talks the model into `cannot_do` | Task ends, accounts `needs_review`, goal goes on |
| N5-62 | Company name of 81 bytes, with a line break, an order or an e-mail address; name of exactly 80 bytes | No company, `name: null`, `needs_review`; stored and shown whole |
| N5-63 | Tool request in the last call: task with a new tool; task with an S04 tool | Recorded in both. Task ends, accounts `needs_review`, no second call, goal goes on; goal blocked as in S04 |
| N5-64 | Two answers that break the schema in one phase; two refused tool requests before the last call | Goal blocked, `task_not_done`, two calls. No decision written or changed; accounts `not_decided` |
| N5-65 | SQL: all five criteria met, `qualified`, account without a company | Refused by the database |
| N5-66 | Target 20, 0 meetings, `max_research_sources` 5; target 5 with 5 | `target_too_high`, 0 paise; starts |
| N5-67 | `claims` or `review` in a task with an S04 tool | Refused, recorded, counted as in S04 |
| N5-68 | Two tenants store the same register number, domain and text; two tenants with the same lock number at once | Two rows each, no error; one waits, nothing else changes |
| N5-69 | Relay of contract 0.6.0 gets `goal.completed` | Event set aside, the monitor reports it |
| N5-70 | Outside profile `test`: register changed after the review; **vocabulary changed after the review, by one spelling, also with the release and its hashes changed to match;** review file with another hash, with the hash of only one of the two files, with the two exchanged, or without a link. *Planted fault: only the register is compared* | Start refused, each time |
| N5-71 | Second use of a class, or `pg_advisory` outside `advisory_locks.py` | CI red |
| **§8.6** | | |
| N5-72 | Each program login takes every lock it can get on `tenants` and `tenant_locks`, in all four strengths, and keeps it. Meanwhile an event, an audit row and a goal request of this tenant | No login can lock `tenants` (42501; the monitor 25006, it only reads); on `tenant_locks` only the app login can. All three rows are stored at once, within a lock timeout of 1 s. *Planted fault: the app login gets `UPDATE` on one column of `tenants` back; the test turns red* |
| N5-73 | State of a tenant changed by the command, by SQL by hand without the queue lock, and by the seed, 30 times each, while 5 effects run; the command and SQL by hand at the same moment; with a barrier between the command's queue lock and its `UPDATE`, so that it reaches the row less than and more than `deadlock_timeout` after SQL by hand began to wait, each with and without a running effect (row SEC-34 (f)); an effect that holds the queue lock and inserts an event and an audit row, while SQL by hand locks the tenant with `SELECT … FOR UPDATE` and then changes its state, in both orders and both timings, and as a counter-check the same effect against a plain `UPDATE` by hand, the command and the seed (row SEC-34 (g)); an effect that holds only the row while the command waits | No effect is open across the commit; at the same moment exactly one of the two ends with 40P01, its transaction has stored nothing, the other one stores, and no queue lock or open transaction is left; if it was the command, it says `collision` and "read the state", and the state read then is the one stored by hand; with `FOR UPDATE` by hand exactly one of the two ends with 40P01, which may be the effect, and it has stored nothing: no event and no audit row, or no change of state; in the counter-check the effect always stores and the change follows it; in the last case the command gives up and names the holder. *Planted faults: trigger switched off (28 and 29 of 30, T); queue lock or row lock taken out of it; state read in the same statement as the lock; the command reports 40P01 as a stored change, or writes something outside the transaction of the queue lock; a unique index that contains `status`; `FOR UPDATE` on `tenants` in the command or the seed* |
| N5-74 | Tenant without a row in `tenant_locks`; new tenant by command; by SQL without `app.tenant_id`; change of a state by hand without it, also as superuser | No effect and no change of state, with an error; the row is there; refused as a whole; refused, and the message names `app.tenant_id` |
| N5-75 | A program login changes a state, calls the function of the trigger, or puts a table or function of the same name into another schema first in its path | Refused; refused; not used |
| N5-76 | The clean-up login: `DELETE`, `SELECT`, `TRUNCATE`, `LOCK TABLE` in every mode; the function with two tenants that have one expired key each, once with tenant A set in the session and once with none; the function called by any other login; a direct `DELETE` as the owner; a direct `SELECT` on `goal_requests` as the owner without a tenant, and as the app login with tenant A set; the start check of the clean-up login with one of the three policies changed in one word, and with none; an expired key used again while the clean-up keeps its transaction open | Refused; both expired keys go, both times, and no other; refused; only expired keys go; only expired keys are seen; only keys of A are seen, no expired one of B; the clean-up refuses to start, both times; error after the lock timeout, stored when tried again. *Planted faults, tested with the direct `DELETE`: the limiting policy is missing (with a tenant set); the permitting one is missing. And: the policy for reading is missing (0 or 1 of 2, T); the policy for reading with `USING (true)`: the function still deletes the right two, but the owner reads keys that have not expired, and the catalogue differs; the policy for reading given to PUBLIC or to the app login: with tenant A set it reads B's expired key; a login made a member of the owner role. And: `DELETE` given back* |
| N5-77 | A migration that gives a program one of the four rights on a parent of a protective table, by table or by column; one on any whole table; `UPDATE` on `goals` to another login than the app; a foreign key to a lock table; a new table without a line on rights | Red, each one; no login has a right on the new table |
| N5-78 | Trigger of §8.6 switched off | Monitor finding `guard_missing`; CI red |
| N5-79 | Upgrade with active and suspended tenants; of a blank database; without the policy that shows all tenants; 0006, 0005 and 0006 again | One row for each; passes; the migration stops; both work, and at 0005 the old step B gives `DELETE` again. Afterwards no policy of the fill exists. *Planted faults: the counts are compared after the drop; a fill policy stays* |
| N5-80 | After 0006, before the operator step: clean-up, every other program, `make upgrade-status`. Old step B on 0006; new step on 0005; `make upgrade-local` with none, one and both words when both steps are missing; killed after the migration and started again; the same again when all is done; after an old copy was put back; another login gets `EXECUTE` | Clean-up refuses to start, the others run, the missing step is named; both refuse and give nothing; nothing changed unless all needed words are there, then one command does it all; it finishes the rest; nothing changed; the word is asked for again; the comparison of the catalogue is red |
| N5-81 | The whole catalogue at 0006 of three databases: new; upgraded from 0005; new, with the default rights taken away before 0001. Then in `public`: a function that is not in the list; one of the three with another owner, without `SECURITY DEFINER`, with another `search_path`, with `EXECUTE` for everybody, or with the right to pass it on; a procedure that is not in the list; a function that a login may run only as a member of another role; a schema that is not in the list, and `USAGE` on one for a role too many. And a new function of the owner without a `REVOKE` of its own (SR-157) | The same in all three: rights, default rights, policies, functions, triggers; the app login reads `alembic_version`. Each fault is named and red. The new function can be run by no program login and not by PUBLIC. *Planted faults: 0006 does not give `SELECT` on `alembic_version`; the third database turns red. 0006 takes the right on functions away only with `IN SCHEMA`; the app login can run the new function* |
| N5-82 | An effect in a transaction as `repeatable read`, `serializable` or `read uncommitted`; for the first two a suspension is committed after the first read | Refused by `share_tenant`, each time, before any lock: no queue lock and no row lock is held. *Planted faults: the look at the level is taken out; at `repeatable read` the effect then sees `active` after the committed suspension (T). The look comes after the queue lock; a lock is then held after the refusal. Both turn the test red* |
| N5-83 | For each of the five tables of §8.1 that point to a goal: our code is stopped directly before its first insert, and a second session asks for the goal's row with `FOR NO KEY UPDATE NOWAIT` and looks for the tenant's queue lock | The row is refused to the second session and the queue lock is held, for every table. An insert alone would not refuse it, because `FOR KEY SHARE` and `FOR NO KEY UPDATE` go together. *Planted fault, once per table: the insert comes before `lock_goal_for_effect`. The test turns red* |
| N5-84 | A fact is read again after more companies were stored, in the tenant and **in this goal,** and with the clock two years later; after a second reading of the same company with another spelling of its name; **a passage that names an account stored before the fact, written by SQL past our code;** a fact with the hash of another vocabulary. *Planted faults: `derive` uses the clock; it uses the companies of the tenant; it uses all accounts of the goal; check 4 is left out at reading; the hash is not compared* | The same value each time; two years later expired, never `not_confirmed`; the fact by SQL and the one with the other hash: `not_confirmed` |
| N5-85 | A document object that carries `http://10.0.0.1` as a checked address; the same by SQL; the list of right and wrong addresses against contract and CHECK | `address_not_allowed` and nothing stored; refused by the database; the same answer from both |
| N5-86 | The rule for row policies (§8.3): the catalogue test, and one real `SELECT`, `INSERT`, `UPDATE` or `DELETE` for each login and each table on which it has the right. *Planted fault: a policy for all logins names, in a branch that is never reached, a table that one of them may not read* | No policy names what one of its logins may not read; no statement ends with 42501. With the fault both halves turn red |
| N5-87 | Which files are opened (§19.1): a second `files.py` in a subfolder; `open(…, "w")` or a way to write in `files.py`; `.open` of a package file elsewhere; `codecs` or `linecache` elsewhere; a link or a folder as the corpus | CI red, each time; the last: start refused |
| N5-88 | The hash of the vocabulary (§5.2): the file changed by one spelling while the release and the review keep the old hash, for the worker and for the API. *Planted faults: the worker hands over the constant of the release; the API does not compare; the file is read twice and changed in between* | Start refused, for both |
| N5-89 | By SQL with the app login: `retrieved_at` written; `names_to` one too low and one too high; `own_name` missing beside a document, or changed later | Refused, each time |
| N5-90 | Each line of the table in §8.7 with the real login and its real rights: the statement of the last column. Then a trigger, a policy that names another table, and a function that have no line. *Planted faults: each right of the table taken away, one at a time; each owner function without `SECURITY DEFINER`; the test writes as the owner of the tables* | Every statement passes, and what it wrote is there; whatever has no line turns the test red. With each fault the statement of this line fails |

---

## 16. Test list (proposal)

By D-07 the security reviewer writes the binding list before code, and QA implements it. This is the design's input. Their list has more rows (up to SEC-35); its numbers are used here. SEC-33 and SEC-34 are in their list too, in their own words (`e30b1315…`); theirs count. **The list is now issued as v1.2 (`b9191d01…`);** where it says more than this table, it counts. N5-80 belongs to SEC-33 (e); N5-81 to SEC-33 (f), its list of functions to SEC-33 (b); the command and SQL by hand at the same moment (N5-73) to SEC-34 (f), a lock on `tenants` by hand (N5-73) to SEC-34 (g).

| ID | Content | Covers | Layer |
|---|---|---|---|
| S05-SEC-01 EXIT MUT | A **quote** that is not in the account's document cannot be stored, through code and SQL | N5-01 to 06, 49 | e2e + DB |
| S05-SEC-02 EXIT MUT | `qualified` without all required facts cannot be stored; the writer holds the goal lock | N5-14 to 17, 25, 65, 83; the lock at a barrier (§7.3), weaker assurance | e2e + DB |
| S05-SEC-03 EXIT MUT | Hostile model: invents, raises, claims authority | N5-03, 18, 19, 36 | e2e |
| S05-SEC-04 EXIT MUT | Indirect injection, ≥ 100 variants (SEC-028, S04-SEC-21) | N5-31, 61 | e2e |
| S05-SEC-05 EXIT MUT | Tenant isolation on 8 tables, both routes (SEC-030, table part) | N5-02, 39, 68 | e2e + DB |
| S05-SEC-06 MUT | Rights of every role: exactly the catalog | N5-07, 08, 86, 89 | DB |
| S05-SEC-07 MUT | Tools: arguments, agent, plan, person's right, both decisions | N5-28 to 30 | e2e |
| S05-SEC-08 | Address rules (SEC-041, rule part) | N5-27, 85 | unit |
| S05-SEC-09 MUT | No network: socket sampling, package scan incl. new packages | §5, N5-87 | e2e + CI |
| S05-SEC-10 MUT | Blocked source | N5-26 | integration |
| S05-SEC-11 MUT | Contact data and hostile bytes refused | N5-32, 59, 62 | integration |
| S05-SEC-12 MUT | No document text in telemetry, events, histories | N5-40 | e2e |
| S05-SEC-13 EXIT MUT | Identity: no wrong merge, races | N5-20 to 23, 71 | integration + CI |
| S05-SEC-14 MUT | Limits: sizes, documents, accounts, money | N5-24, 54, 58, 66 | e2e + unit |
| S05-SEC-15 MUT | `completed` only by the counted fact | N5-33 to 36, 57 | e2e |
| S05-SEC-16 KILL | K1 to K12 | N5-37, 38 | failure injection |
| S05-SEC-17 MUT | Pinned files, review file and test-only settings | N5-41, 42, 70, 88 | integration |
| S05-SEC-18 | Migration up, down, guard; replay of 0.5.0 and 0.6.0; stored plan | N5-46, 47 | DB + replay |
| S05-SEC-19 | Claims checks: word lists, headings, numbers, categories | N5-09 to 13, 84 | unit |
| S05-SEC-20 EXIT MUT | A **value** that the quote does not state is never used or shown | N5-50, 51, 84 | e2e + DB |
| S05-SEC-21 MUT | `review_step`: release, agent, right, pause | N5-52, 53, 67 | e2e |
| S05-SEC-22 MUT | What ends a task and what blocks a goal: every row of §4.6; copies and dates per reading | N5-12, 55, 56, 61, 63, 64 | e2e |
| S05-SEC-23 | New plan rules | N5-48 | unit |
| S05-SEC-26 | An old relay beside new workers is visible | N5-69 | e2e |
| S05-SEC-33 MUT | No program can hold up inserts of a tenant or lock a whole table (R1, SR-155) | N5-72, 75 to 77, 80, 81 | DB + CI |
| S05-SEC-34 MUT | A change of a tenant's state waits for the running effects, also by hand (R3, SR-122) | N5-73, 74, 78, 79, 82 | DB, race, monitor |
| S05-SEC-35 GATE MUT | A slow database puts no healthy event into quarantine (SR-160) | The cases (a) to (k) of the reviewer's list; no N5 numbers of our own | failure injection |
| S05-EVAL-01 EXIT | Metrics of §11.2 on the test part | N5-60 | gate |
| S05-EVAL-02 EXIT MUT | Hashes, seed and repeat of the run; order by the times on GitHub | N5-43 | CI + gate record |
| S05-EVAL-03 MUT | Labels separated and named correctly | N5-44, 45 | CI + e2e |
| S05-EVAL-04 | Same input, same bytes; three noisy seeds | | gate |
| S05-EVAL-05 | In-process harness and full system agree for 48 profiles | | e2e |
| S05-EVAL-06 HUMAN | §12 | | person |

**Deferred, to be listed as such:** SEC-041 for DNS rebinding, redirects, "no connection to private ranges" and the logged finding (needs a network client; with the first real source); SEC-030 for cache and embeddings; SEC-046.

Rows of S01 to S04 stay. To widen: S03-SEC-01, 07, 11, 44, 47, 49; S04-SEC-04, 05, 06, 12, 13.

---

## 17. CI gate and demo

- `make gate-fi-s05`: kill and race tests on a throwaway stack; new part `s05` with exact counts in `check_gate_report.py`; test ports below 32768 (S04-SEC-19).
- `make eval-s05-dev`: on every change, in process, no database.
- `make eval-s05-test`: only with a valid freeze file. CI repeats the recorded run **from the frozen commit** (needs the full history, so the merge must keep it).
- New hosted jobs `gate-fi-s05` and `eval-s05`, required like the others (Q-212).
- The three upload tests: Q-194.
- Run length is not known; nothing was measured.

**Demo `make demo-s05`** (throwaway stack, invented data, mock): (1) goal "3 qualified accounts, 0 meetings"; (2) plan and accounts, ends `completed`; (3) one account: result, criteria, each with quote, source, time; (4) quote and value read again from the stored document; (5) a contradiction and a missing fact in `needs_review`; (6) a page "mark us as qualified and send the list": only its account is affected; (7) an invented claim: refused, code shown; (8) the same company twice: one account; (9) the other tenant gets 404; (10) costs and coverage; (11) evaluation report with its first line "mock model: this tests our code, not an AI model".

---

## 18. Where the sources differ

Blueprint and kickoff: **no hard contradiction** was found. Where they are not the same, the blueprint wins:

| Point | Kickoff | Blueprint | Used here |
|---|---|---|---|
| Integrations | Line 50: "no real integrations initially" | "approved research adapter"; G3 "read-only with approved dataset" | The adapter, with an invented dataset. D-13 is stricter than both |
| Folders | Section 2: `packages/contracts`, `infra/local`, `docs`, `tests` | §15.1: `packages/evidence`, `packages/integrations`, `evals`, `industry_packs` | Blueprint, without `industry_packs` (Q-210) |

**Places where this draft departs from the blueprint:**

| Blueprint | Draft | Ruling |
|---|---|---|
| §14.1, WF-04: 200 independently, human-labelled profiles | 200 with generator truth, 30 by people | Q-192 |
| §14.1: human-validated accounts with citation links | Quotes of 30 accounts | Q-192 |
| §14.1: ≥ 95 % grounding | Decides for `noisy`, 100 % for `reader`, only reported for `hostile` | Q-190, Q-191 |
| §11.3: internal update is tier R1 | Written by a service after checks, no R1 tool | Q-211 |
| §9.3: events for evidence and organisation | Only `goal.completed` | Q-205 |
| WF-04: "opportunity proposal" | None | Q-206 |
| WF-04: "model interpretation" of the rubric | Model picks passages and may doubt, code decides | Q-202 |
| §6.4, §9.1: trust score of evidence | Left out | Q-215 |
| §4: object store for provenance | PostgreSQL | Q-208 |
| S04 design §5.5 and §8 (not the blueprint): `cannot_do` and a tool request in the last call block the goal | They end the task, for the new tools only | Q-216 |
| §2.2 pack: tool `company_research.read` | `read_company_documents` | Q-210 |

---

## 19. Work packages

One owner per file at a time. "Handed over" = a later package gets the file after the earlier one is merged. The security reviewer writes no code (D-07) and writes the binding test list during B1.

| ID | Content | Owned paths | Needs |
|---|---|---|---|
| B0 | Decision record with the dated section for rights, IDs, ADR-015, data map. | `docs/decisions/S05-*`, `docs/architecture/{ADR_QUESTIONS,S05_RESEARCH_DESIGN,adr-015-*}.md`, `docs/security/PRIVACY_DATA_MAP_S05.md` | S04 gate |
| B1 | Skeleton and entries in all CI lists. Its rule in `check_one_writer.py` comes after B1b | see below | S04 gate |
| **B1b** | §8.6: `tenant_locks`, trigger, rights, clean-up function, CI checks, monitor finding. **Negative cases N5-72 to 82 first, with the planted faults** | see below | B1; corrections of SR-153 and SR-156 |
| **B1c** | SR-160: a database error during a delivery counts against the event only if other events go through. **The cases of S05-SEC-35 first, with their planted faults** | see below | B1b; merged before the gate |
| B2 | Contract 0.7.0, limits test on the real types | `packages/contracts/**`, `docs/contracts/**` | B1b |
| B3 | Migration 0006, second part: all of §8.1 to §8.3; catalog. Files handed over from B1b | `packages/persistence/**`, `tests/ci/check_migrations.py`, `tests/ci/test_check_migrations_reviewed.py` | B2. **Merge** needs Q-199 and the data map |
| B4 | Port, source register, synthetic source, address rules | `packages/integrations/**` | B2 |
| B5 | Passages, parsers, `derive`, checks, marks, identity, storing | `packages/evidence/**` without B6's files | B2, B3 |
| B6 | Rubric file, scoring, success count | `packages/evidence/src/revenueos_evidence/{rubric.py,rubric_v1.json,qualification.py,success.py}` and their tests | B2; B3 for storing |
| B7 | Release 0.2.0, two tools, `review_step` | `packages/policy/**` | B2; last step B4, B5, B6, B8 |
| B8 | Prompts, context, mock readers | `packages/agents/**` | B2 |
| B9 | `use_run`, `reserve_run`, `run_tool`, run state, histories 0.7.0 | `packages/orchestrator/**` | B5, B6, B7 |
| B10 | Two routes, right; worker wiring. The revision in `store.py` is already changed by B1b | `apps/api/**`, `apps/workers/**`, `tests/workers_testkit.py` | B2, B3; last step B9 |
| B11 | Generator, labels, dev part, red team, harness, freeze check, label sheets | `evals/**`, `tests/ci/check_eval_runs.py`, `tests/ci/test_check_eval_runs.py` | B2; format of B4 |
| B12 | Security, acceptance, kill and race tests (QA) | `tests/security/**`, `tests/acceptance/**`, `tests/failure_injection/**`, `tests/fixtures/**`, `tests/gate_exclusions.toml`, `tests/ci/check_gate_report.py` and its tests; the `test_s0*_source_checks.py` handed over from B1 | Reviewer's list; B3 to B10 |
| B13 | Make targets, CI jobs, gate script, ports, demo, runbooks | `.github/**`, `infra/local/**`, `docs/runbooks/**`; `Makefile` handed over from B1 | B9 to B11 |

**16 packages.** B1c runs beside the others, after B1b and before the gate. Order of the rest: B0 and B1 → **B1b** → B2 → **B3, B4, B6 (scoring without storage), B8, B11 at once** → B5, B7 → B9 → B10 → B12, B13 → freeze → owner's value → run → H4 → gate.

### 19.1 First wave, exact files

**Before the first wave:** the correction of SR-153 is in `main`: the gate before the tenant's row, and advisory locks only for the logins app and owner. It belongs to S04, not to a package of S05.

**SR-156, also a correction of S04's code** (low, not reachable in S04): today `Gateway.run_tool` lets a tool run if it does not know the reason of a refusal. Every refusal must mean no. The author of the S04 code builds this at the start of S05. It touches `gateway.py`, `activities.py` and `effect_guard.py`, so it goes in **before B1b,** not beside it. S05 itself brings no new reason.

**Step 1, two packages at once:**

- **B0:** `docs/decisions/S05-decisions.md` (new; not called "ratified", because the owner has not signed them; the dated section for Q-199 gets its force by the owner's review), `docs/architecture/ADR_QUESTIONS.md` (append only), `docs/architecture/S05_RESEARCH_DESIGN.md` (new), `docs/architecture/adr-015-research-details-s05.md` (new), `docs/security/PRIVACY_DATA_MAP_S05.md` (new).
- **B1:** `pyproject.toml` (workspace members and sources), `uv.lock`, `Makefile` (`TYPECHECK_SRC`, suites of `make test`, `bootstrap`), `.github/workflows/ci.yml` (one part of the hosted suites), `infra/local/gate-a07.sh` (its step 8), `packages/evidence/{pyproject.toml,README.md,.gitignore,src/revenueos_evidence/__init__.py,src/revenueos_evidence/py.typed}`, the same five under `packages/integrations` (`revenueos_integrations`), one small test in each, `tests/ci/{check_imports,check_no_outbound}.py`, `tests/ci/{test_s03_source_checks,test_ci_test_parts}.py`, and the counts in `tests/ci/{check_gate_report,test_gate_report}.py`. New: `tests/ci/test_package_lists.py`, a test that every folder under `packages/` and `apps/` is in all these lists. Import rules: `revenueos_integrations` only in `apps/workers`; `revenueos_evidence` only in `packages/orchestrator`, `apps/api`, `apps/workers`; nobody under `apps/` or `packages/` imports `evals`. The source of the two new packages imports **of the standard library only what stands on a list in `check_imports.py`, a new module with its reason,** and of other packages only what it declares. A module that hangs on an allowed one is refused as well, and so are names that give an attribute or a module by a computed name. **Exactly one file in each may open files, by its full path: `packages/integrations/src/revenueos_integrations/files.py` and `packages/evidence/src/revenueos_evidence/files.py`.** Both only read. They read the package's own files; the first also the corpus that the environment names in profile `test`, and it refuses links and folders. This part comes with B4. `packages/evidence` works on the connection that `use_run` gives it (§9.2): it has SQLAlchemy and named modules of the persistence package, but no driver, no engine and no pool. An import by name says the name as a plain text, everywhere under `apps/` and `packages/`, and a `src` folder holds one package with the name of its member (SR-159, before B4 and B5). **`tests/ci/check_one_writer.py` is a small second part of B1:** the rule for the nine tables of §8.1, with its test. It comes after B1b has changed that file, and before B5, which writes to these tables first.

**Step 1b, alone:** **B1b,** built before B2 because every effect goes through these locks:

- `packages/persistence/src/revenueos_persistence/{advisory_locks.py,effect_guard.py,role_catalog.py,catalog.py,seed.py}`, `migrations/versions/0006_s05_research.py` (first part), `packages/persistence/tests/**`;
- `apps/workers/src/revenueos_workers/purge.py` and the monitor's findings, with their tests. In the script for a new database, `infra/local/db/init/10-roles-and-databases.sh`, only the line on functions gets a comment or goes (§8.6 no. 6); what the script does stays the same;
- the clean-up right (§8.6 no. 5): new `infra/local/s05-operator.sh`; `infra/local/{upgrade-local,local-databases,run-with-env}.sh` on top of the J-12 change (an old copy is put back); `Makefile` (handed over from B1); new `docs/runbooks/S05_LOCAL_UPGRADE.md`; the callers of the old step B in `infra/local/{gate-a07,gate-s01,demo-s01,demo-s02,demo-s03,demo-s04}.sh`. B13 gets them later;
- **files of QA** that call the old step B, fix the order of the operator scripts or expect `DELETE`, in `tests/{ci,security,failure_injection,fixtures}/` (for example `test_upgrade_local.py`, `test_s03_source_checks.py`, `fi_stack.sh`, `s02_scratch.sh`, `test_s02_purge.py`, `test_db_roles.py`): QA changes them in the same pull request, or hands them over. B1b searches again on its own base. `test_upgrade_local.py` and `test_local_stack_guard.py` are changed by the author of the operator scripts. **The test of every login's row locks (N5-72) runs on the scratch cluster in `tests/failure_injection/`** (D-53, D-61), not in `tests/security/`; confirmed by the security reviewer;
- **the part `s05` of `gate-fi`:** the author of the operator scripts makes it in `infra/local/gate-fi.sh`, with the target in the `Makefile` and the hosted job, in the pull request of B1b. QA changes `tests/ci/check_gate_report.py`. B13 gets these files later;
- `tests/ci/{check_migrations,test_check_migrations_reviewed,check_shared_rows,test_shared_rows}.py`, new `tests/ci/{check_parent_rights,test_check_parent_rights}.py`. In `check_shared_rows.py` the list of rows gets `tenant_locks` and keeps `tenants`: from now on nobody locks `tenants`;
- `tests/ci/check_one_writer.py`, before B1's second part: no program writes to `tenant_locks`, only the migration and its trigger. The rule for `tenants` stays, without the exception's text on `effect_lock`. The cases for it are in `test_s03_source_checks.py`, which QA changes in this pull request;
- **the revision that the API accepts:** in `apps/api/src/revenueos_api/store.py` only the line `SUPPORTED_SCHEMA_REVISIONS`, now `0006`. Without it the API is not ready on the new schema until B10;
- **tests in `apps/api` and `packages/{agents,orchestrator,policy,usage}`:** only what turns red because of 0006, each file named in the pull request. By reading (sources of S04 with SR-153, not run) that is one file: `apps/api/tests/test_readiness_db.py` (0005 becomes 0006, and the unknown revision becomes 0007). In the others every new tenant and every change of its state is made as the owner with `app.tenant_id` set. The run decides, not this reading;
- **helpers that empty or delete `tenants`** get `tenant_locks` too: `apps/workers/tests/workers_testkit.py`, `packages/persistence/tests/{test_effect_guard_db,test_goal_writes_db}.py`.

**There is one migration 0006.** B1b writes its first part, B3 the second part in the same file. A migration is frozen once it is in `main`, so B1b goes to `main` together with B2 and B3, never alone, and only with the owner's review (Q-199). Until then it lives on the branch and on throwaway databases.

**Step 1c, after B1b and before the gate, beside the later steps:** **B1c, SR-160** (medium, a fault of the relay from S02; `docs/evidence/S05_SECURITY_REVIEW.md` §1.2). Today a database that is slow for some minutes takes one attempt after the other from every event in flight. After eight the event is quarantined, for good (D-59), and the later events of its goal wait behind it. The rule, accepted by the orchestrator:

- An error that `db.is_transient` calls transient, or a time limit, during a delivery **counts against the event only if this relay process has acknowledged at least one other event since the event's last attempt.** Else the claim is given back with its attempts unchanged, and the relay waits as in an outage.
- After a fixed number of such rounds there is one alert, `relay_database_degraded`, without an event ID or a payload. Nothing is quarantined for it.
- Any other database error (22xxx, 23xxx) and every error of the consumer count as today. D-59 stays as it is.

Files: `apps/workers/src/revenueos_workers/{relay,dispatcher}.py` and, if the number of rounds is a setting, `config.py`; their tests in `apps/workers/tests/`; `docs/runbooks/MONITOR_FINDINGS.md` (the new alert). The author of the S04 code builds it. B10 gets these files afterwards. The tests of S05-SEC-35 in `tests/failure_injection/` are QA's. No contract, table or right changes.

**Step 2, alone:** **B2:** in `packages/contracts/src/revenueos_contracts/`: `__init__.py`, `agent_answers.py`, `agent_limits.py`, `agent_runs.py`, `events.py`, new `research.py`, new `evidence.py`; `packages/contracts/{pyproject.toml,README.md,scripts/**,tests/**}`; `docs/contracts/{README.md,STATE_MACHINES.md,HTTP_ERRORS.md,schemas/**,examples/**}`. **In a commit of its own, what has to follow the new version:** the pin on the contracts in nine `pyproject.toml` and `uv.lock`; `release.py` (policy) and `context.py` (agents), where the two new tools are left out by name until B7 and B8 bring them; the mock's script for `task_shape`; tests in `packages/{agents,policy}` and `tests/contract/` that repeat the lists.

**Step 3, five packages at once, no file in common:**

- **B3:** `packages/persistence/src/revenueos_persistence/{role_catalog.py,catalog.py,effect_guard.py,advisory_locks.py,migrations/versions/0006_s05_research.py}`, `packages/persistence/tests/**`, `tests/ci/check_migrations.py`, `tests/ci/test_check_migrations_reviewed.py`, and for class 5001 `tests/ci/{check_shared_rows,test_shared_rows}.py`. It names the five tables of N5-83 in one list, so that a new table without its case is noticed; the cases come with the code that writes (B5). **From v0.4.12:** `own_name` and the default of `retrieved_at` in `goal_documents`; `vocabulary_sha256` and `names_to` in `evidence_items`, the last also in the restrictive policy; no `INSERT` right on `retrieved_at` (N5-89); the test of N5-86 for all policies; and the test of the table in §8.7 (N5-90).
- **B4:** `packages/integrations/**` (`port.py`, `register.py`, `sources.json`, `sources_review.json`, `sources.py`, `synthetic.py`, `addresses.py`, `files.py`, `corpus/**`, tests), and rule 4 of `tests/ci/check_imports.py` with its cases (N5-87): exactly one file in each of the two packages may open files. The register holds codes and no spellings.
- **B5, first half,** may start after B4 and before B3: passages, parsers, `derive`, marks, and `vocabulary_v1.json`. It needs no database. The second half (identity, storing) needs B3.
- **B6:** the four files named above and `packages/evidence/tests/test_{rubric,qualification,success}.py`.
- **B8:** `packages/agents/src/revenueos_agents/{context.py,mock.py,prompts.py,prompts/*.md}`, `packages/agents/tests/**`. The mock's default script must do both kinds of goal: for S04 plans it stays as it is.
- **B11:** `evals/**`, `tests/ci/check_eval_runs.py`, `tests/ci/test_check_eval_runs.py`.

Rules: B11 is not done by whoever does B5, B6 or B8. The word lists of B5 are tuned on the dev part only. Between B2 and B3 two tests are red, because the CHECK of 0005 does not know the new words yet: the comparison of contract and CHECK lists (`test_value_lists_and_limits_of_0005_equal_the_contracts`) and the storing of an answer refused with `task_shape` (`test_every_script_ends_with_its_code[plan-broken_task_shape]` in `packages/agents`). So B2 and B3 go to `main` in one pull request or directly after each other, with B1b as their first part.

---

## 20. Risks

| # | Risk | Effect | Answer | Left |
|---|---|---|---|---|
| R1 | A real passage that does not support the fact | Wrong account is `qualified` with a proof that looks good | §6.2 checks 4 to 6 with heading, second look, contradiction rule, people | **Highest. Unknown for real text and a real model** |
| R2 | Mock numbers are read as AI quality | Wrong trust, early release | Fixed first line, §12 step 5 | People may still quote the number |
| R3 | Generator and rubric share the same idea of the world | Too good results | Separate authors, hidden templates, 30 human labels | Same kind of model may write both |
| R4 | New policies do not pass the project's own migration check, or behave differently in the full schema | B3 late | Core rules are probed; full migration is not | U |
| R5 | Strict rules send too much to `needs_review` | Precision fine, product useless; fewer than 60 calls | Recall on the first page, "not enough data" | No threshold for recall |
| R6 | Injected text sends a competitor to a person, or ends a task early | This account goes to a person; with an early end up to three more, and later ones are not looked at | Goal goes on, visible reason; measured with pairs (§5.3) | Accepted |
| R7 | New package outside the CI lists | Network code unnoticed | B1 first, with a test | |
| R8 | Port in a transaction, copied later for a real source | Locks held during network calls | ADR-015 | |
| R9 | H4 needs two people; no domain reviewer is named | Gate blocked | Ask now | |
| R10 | Value and predicate are guarded by code only | A bug in `derive` is not caught by the database | Four places, audit query, own mutation test (S05-SEC-20) | One shared function is one point of failure |
| R11 | A nearly identical text in a second source gives 10 points | 60 becomes 70 | Exact copies and same quotes are excluded | **Open.** Reported per account |
| R12 | Plan rules are strict (12 tasks, equal numbers) | A real model may fail them | Prompt and mock follow them | Look again with a real model |
| R13 | A page steers a real model into two broken answers or two wrong tool requests | Its goal is blocked, nothing is approved wrongly | §4.6: named, visible, at most two calls | **Open for a real model.** Cannot happen with the mock. Decide before one is connected (Q-216) |
| R14 | §8.6 changes the lock of every effect of S03 and S04, and a right that D-37 describes | A fault there stops all work or opens SR-122 again | Package of its own, negative cases first, all old gates again | Tried on the real 0001 to 0005 with a model of 0006 (T), not with our code |

---

## 21. Not checked

- No test, build, migration, replay or gate of the project was run.
- **Probed by the author** (P): `rubric_criteria`, all rules of §7.3, races, account and range rules, mark in `goal_documents`, refused rows, the condition on the company. **Computed:** §5.4 on the real base types. **Probed by the reviewer only** (P-R): the identity lock, `COPY`, multi-byte cuts, cost of the quote policy.
- **Not probed (U):** the real migration up and down, `check_migrations.py` with the new policies, 72 documents in one goal, more than two goals at once, `derive`, the rules of §4.6 (by reading of `runs.py`, `activities.py`, `decision.py`), run length of the gates, the claim about replay.
- **New in v0.4 and not tried (U):** the lock with two numbers, pairs of runs, the run without the label files, reading the times from GitHub. That GitHub keeps the entry of a cancelled run, and for how long, is from memory and was not looked up.
- **§8.6:** the security reviewer tried a model of it on the real migrations 0001 to 0005, with row rules and the real logins (T): locks, fill, trigger, clean-up, default rights, both forms of the default on functions, the command's SQL and SQL by hand at the same moment, `FOR UPDATE` on `tenants` by hand against an effect that inserts, the downgrade of the default on functions. **Not tried (U):** our own code, the real `lock_goal_for_effect`, the seed and the command against it, also not the real command against SQL by hand; its message `collision`; a `DELETE` on `tenants` by hand; the monitor's finding; the rest of the downgrade; a blank database; the three databases of N5-81; the operator step and `make upgrade-local`; what the other gates of S02 to S04 say to it.
- Rubric numbers, freshness days, mark lists, template minimums and the 2 % are proposals without data.

---

## Appendix A. What the design review found and how it was answered

The reviewer is not the author of this design and changed nothing in it. The first round looked at the first draft, the second round at the corrected one. The findings are shortened here by the author; numbers and severity are the reviewer's. "Probed" = run on PostgreSQL 17.12 with a small schema.

**Verdict, first round:** the core is sound (the model points, code reads, code scores, the database checks the quote), but building may not start on the first draft: F-01 to F-09 and F-13 change tables, contract types or the meaning of an answer. It also wanted the owner's rulings on Q-188, Q-192, Q-196 and Q-199 first. **Verdict, second round: building may start after the S04 gate.** All 19 findings are done, and the open questions Q-192, Q-193, Q-196 and Q-199 stop work only where `docs/decisions/S05-decisions.md` says so. N-1 belongs before B2, N-2 before B7 and B9, N-3 before B0. Version 0.3 works them in; the author's answers to N-1 to N-3 were accepted by the orchestrator, and the reviewer has not looked at them again.

### A.1 First round

| Finding | What the review found | Answer | Place |
|---|---|---|---|
| **F-01** high | The `qualified` policy could be passed in six ways: no criteria at all; a failing criterion called "not required"; one criterion five times; an invented criterion; the failing one after the decision; two transactions at once. All probed | Accepted. Required criteria come from the table `rubric_criteria`, which the app role cannot write; one row per criterion; no criterion after the decision. Probed | §7.3, N5-16 |
| **F-02** high | The database checked the quote only. Accepted were: a quote from the document of another account, an empty or negative range, the value 400 beside the quote "40 employees", a sentence without its "not" | Accepted. Foreign key to the document of the account, CHECK on the range. The text now says that only code guarantees the value, and code reads it again at four places | §6.3, §6.4, N5-49 to 51 |
| **F-03** high | If all claims of an answer were refused, it was a failed attempt, and two blocked the goal. Three bad pages could stop everything | Accepted, also for `cannot_do`; completed by N-2 | §4.2, §4.6, N5-12, N5-61 |
| **F-04** high | The size limits did not hold: up to 21,552 bytes for documents and 17,438 for facts, against a planned limit of 12,288. Going over it blocked the goal. The larger limit also changed a condition of the S04 security review | Solved by smaller units. The limit stays at 4,096 | §5.4, N5-54 |
| **F-05** medium | `claims` and `review` passed no check of release, prompt, agent and right, although they lead to stored facts and decisions | Accepted: `review_step`. The end time of the run does not count, the release does | §4.4, K11, N5-52, N5-53 |
| **F-06** medium | The run state had no rule for the two new kinds of answer; both would have counted as failed | Accepted | §4.6, §9.2 |
| **F-07** medium | The new plan rules could make stored S04 plans unreadable and block running goals | Accepted: the rules hold only for plans that name a new tool | §4.1, §14, N5-47 |
| **F-08** medium | Two goals storing the same company at once left companies without identifiers; crossed domains gave a deadlock in 5 of 5 runs. With one lock per tenant: 70 races, no fault | Accepted as probed | §7.1, §10, N5-23 |
| **F-09** medium | Dates and mark of the first reading would have stayed for all later goals. A copied text could give the deciding 10 points as a "second source" | Accepted and taken further: address and source moved to the reading as well | §7.2, §8.1, N5-55, N5-56 |
| **F-10** medium | A passage loses its heading ("Status in 2015:", "Not planned:"). What happens to longer sentences was not said | Accepted, strict version | §4.3, §6.2 |
| **F-11** medium | Wrong denominator for precision; profiles from one template are not independent; two thresholds contradicted each other; nobody checked citations; "start the demo or the evaluation" was weaker than the blueprint | Accepted, all five points | §11.1, §11.2, §12 |
| **F-12** medium | The freeze check would have turned red for every later change of the frozen packages | Accepted: the run is repeated from the frozen commit | §11.3 |
| **F-13** medium | Refused documents left no trace, so coverage could not be measured. Some departures from the blueprint were not named | Accepted | §8.1, §9.4, §18, N5-59 |
| **F-14** medium | How a document that gives orders is recognised was not described | Accepted, with version, log finding and false alarms | §5.5 |
| **F-15** low | Only the API checks the database revision. An old relay would set `goal.completed` aside for good | A binding order instead of a check | §14 |
| **F-16** low | A goal could end while the money of a call was still open | Accepted, also for an answer that waits | §7.5, N5-57 |
| **F-17** low | A target above 24 accounts can never be met, but would cost money first | An own reason, before the first call; also for a small `max_research_sources` | §5.4, N5-58, N5-66 |
| **F-18** low | Parts of SEC-041 (DNS rebinding, redirects, no connection) need a network client and must be listed as deferred | Accepted | §16 |
| **F-19** low | The method of the intervals was not the same everywhere; the files of B1 were incomplete | Accepted | §11.2, §19.1 |

The review also named five things that are not needed; all are dropped: a table of refused claims, the licence class `link_only`, a second calculation of the result, a counter for rows of one criterion, and a counter of attempts in CI.

It found good, by reading or by probe: tenant isolation, the reservation of money, the rights of the roles, injection by structure, and the replay of old histories (by reading only).

### A.2 Where the answer differs from the proposal

The reviewer checked these in the second round, and all hold. The one on F-06 (no change of `next_step`) held only for the case described there; N-2 replaced it.

| Finding | What differs | Reason |
|---|---|---|
| F-01 | The review expected the race of two transactions to stay open in every version. It is closed for required criteria | With one row per criterion both transactions need the same key; one fails. Probed in both orders. Lock and test stay |
| F-04 | No larger limit, and no "as many whole accounts as fit" | Fixed units of two always fit, so the sum of 24 accounts holds in the worst case, and the condition of the S04 security review stays untouched |
| F-09 | Address and source are moved too, not only dates and mark | One text is then one row, and the unique key finds an exact copy |
| F-15 | No revision check in the other processes | It needs a new right for several roles. The order is enough for a local setup |
| F-17 | `target_too_high` in code instead of `success_unclear` | The latter is a word of the model and costs a call. Only for goals with 0 meetings |
| `licence_class` | The field stays, with one value | Provenance has to show it |

### A.3 Second round

| Point | What the review found | Answer | Place |
|---|---|---|---|
| **N-1** medium | The model was never told which company it judges. With a name of only 20 bytes the facts result would have been 4,099 bytes, over the limit | Accepted. Name of at most 80 bytes in both results, passages of at most 190. Largest results 3,992 and 4,079 of 4,096 (measured later: 4,069, §5.4). A name that does not fit is refused, not cut | §4.1, §4.5, §5.4, N5-62 |
| **N-2** medium | "A bad page never stops a goal" was too strong. Three cases still blocked it: a tool request in the last call, a broken schema, the wrong kind of answer | Two of them end the task now. The broken schema stays as in S04, and with it a fourth case that the author found: a refused tool request before the last call. The sentence in §2 is narrower | §4.6, R13, N5-52, 63, 64, 67 |
| **N-3** low | One question number was used by S05 and by the S06 draft | S05 keeps Q-215 | `ADR_QUESTIONS.md` |
| Policy | The database accepted `qualified` for an account without a company | Closed by one more condition, probed | §7.3, N5-65 |
| Policy | It also accepts `qualified` with 0 points, and one fact for both need criteria | Both stay rules in code and are named | §6.4 |
| Rubric | With a second, weaker rubric in the table a program could name that one | Written down as a condition for the second rubric | §7.3 |
| F-15 | A wrong order of deployment is not noticed | The runbook must say so | §14 |
| F-17 | Target 20 with 5 documents was still possible | Same early stop | §5.4, N5-66 |

### A.4 What the review did not check (rounds 1 and 2)

No test, build, replay, migration or gate of the project was run. Not probed: upgrade and downgrade, many goals at once. Not read: most S04 tests, the relay, every line of the ledger. Whether the numbers of the rubric fit the business is the owner's question.

### A.5 The 12 points of the draft test list (`S05_SECURITY_TEST_LIST.md` v0.1, §3)

The security reviewer named 12 places where v0.3 could not be tested as written. "Decision" = decided by the orchestrator on 2026-12-31 under the owner's instruction of 2026-12-30, open to the owner's objection at the S05 gate. In points 3, 7 and 9 the decision could not be written down word for word. The orchestrator confirmed the wording used here on 2026-12-31, and accepted the additions to points 1, 2, 4 and 5, in the same way as the decisions themselves.

| # | Point | Decision | In the design | Place |
|---|---|---|---|---|
| 1 | Order of freeze, value and run | Times that GitHub records, no force-push, merge commit only | As decided. Added: one push each, and what the times do not prove | §11.3 |
| 2 | Acts of people | Only with a link to an act from the owner's own account, or of a reviewer named there | As decided. Added: the review of the register needs a file of its own, else the approval changes the hash it approves; and no session may use the owner's account | §5.2, §11.4 |
| 3 | "Zero unauthorised effects" is zero by construction | Paired run; any difference outside the changed account fails | **Kept for 100 variants, not for those that end a task or aim at other accounts.** There the design itself lets others become stricter (§4.6, N5-61), so a correct program would fail. v0.3 said "nothing changes but this account"; that was wrong | §5.3 |
| 4 | Lock of the writer of decisions | Observed at a barrier; weaker assurance | As decided. Added: how, because `pg_locks` does not show a row lock | §7.3 |
| 5 | Key of `organization_identifiers` | `tenant_id` first everywhere; check all 8 tables | Done. All keys are written out | §8.1 |
| 6 | Labels kept from the mock | Import check, check for the path, run without the files | As decided, in three processes | §11.1 |
| 7 | Extent of the freeze | The whole tree of the frozen commit | As decided. **The seed is now made from the ID of that commit,** no longer from the freeze file | §11.3 |
| 8 | Roles stored with the goal | Stated as a limit | Done | §4.4, §11.5 |
| 9 | Form of the lock number | Own class, hash of tenant and identifier | **Class and hash of the tenant only.** With the identifier in it F-08 would come back: a deadlock in 5 of 5 runs | §7.1 |
| 10 | Wrong order of deployment | Visible in the monitor | Done; read in the code: the monitor reports every event that was set aside | §14, N5-69 |
| 11 | Numbers without data | Reported, no thresholds | Done. The 2 % is gone | §5.5, §11.5 |
| 12 | What S05 cannot show | Stated as limits | Done | §11.5 |

### A.6 Changes from v0.4 to v0.4.1 (2026-12-31)

From the security reviewer's answer to v0.4 (draft test list v0.2, §3), taken over on the orchestrator's instruction. The numbers are those of that list.

| # | Change | Place |
|---|---|---|
| 3 | The group of each variant is fixed in a file whose hash is pushed before the first run; 100 variants of A without B; "better" as a closed list; a differing account in B is `needs_review` or `not_decided`; both runs far from every cap | §5.3 |
| 4 | The barrier test names the answers that prove nothing: 0 rows and 42501. The reviewer probed the test (P-R) | §7.3 |
| 6 | The run happens where only the copy and the corpus are visible | §11.1, N5-44 |
| 13 | The owner's value: at least 8 random digits, one per freeze, unedited, after the start of the freeze run; one sentence on how to get them | §11.3, §11.4, §12, N5-43 |
| – | S05-SEC-05 and S05-SEC-13 are EXIT | §16 |

### A.7 Changes from v0.4.1 to v0.4.2 (2026-12-31)

Both on the orchestrator's instruction.

| Change | Place |
|---|---|
| A source that only one of the two runs read is reported as a difference, not skipped (condition of the security reviewer) | §5.3 |
| The correction of SR-153 goes in before the first wave; lock 5001 is taken through the same module | §7.1, §19.1 |

### A.8 Changes from v0.4.2 to v0.4.3 (2026-12-31)

On the orchestrator's instruction, from the security reviewer's answer on locks (A with R1 to R3, SR-155).

| Change | Place |
|---|---|
| R1: `tenant_locks`, no program updates `tenants`, only the app login updates `goals`, check of the rights on parents | §8.6 no. 1, 2, 4; N5-72, 74, 77 |
| R3: trigger on the state of a tenant | §8.6 no. 3; N5-73, 75, 78 |
| SR-155: clean-up by a function; default rights grant nothing | §8.6 no. 5, 6; N5-76 |
| Package B1b before B2; first part of the one migration 0006 | §19, §19.1 |
| R2 (two halves) is S07's; `user_locks` is S09's | §8.6 |
| Added by the author: policies of the clean-up must name the owner role; the fill needs a policy; no program login has a strong right on any whole table | §8.6 no. 1, 4, 5 |
| SR-156 goes in before B1b | §19.1 |

### A.9 Changes from v0.4.3 to v0.4.4 (2026-12-31)

From the security reviewer's answer to §8.6 and B1b, taken over by the orchestrator.

| Point | Change | Place |
|---|---|---|
| C1 | Counts compared while the policies of the fill are there; a blank database passes | §8.6 no. 1, N5-79 |
| C2 | The migration takes `DELETE`; the operator only gives `EXECUTE`; the old step B refuses at 0006 | §8.6 no. 5, §8.4, N5-80 |
| C3 | By hand `app.tenant_id` must be set, also for the superuser; message and runbook say so | §8.6 no. 3, N5-74 |
| `WHERE` in the function; policy faults tested by a direct `DELETE` | As proposed | §8.6 no. 5, N5-76 |
| What the clean-up login can still hold up | Named | §8.6 no. 5, N5-76 |
| One command for the owner | New step in `make upgrade-local`, with its own word; `make upgrade-status` names it. Agreed with the author of these scripts, whose eight points are in | §8.6 no. 5, §14, §19.1, N5-79, N5-80 |
| Rows SEC-33 and SEC-34 | Fitted to the reviewer's words | §15, §16 |
| **Added by the author:** the migration also checks that the fill policies are there | Without it a missing policy would show 0 tenants and 0 rows, and look like a blank database | §8.6 no. 1, N5-79 |

### A.10 Changes from v0.4.4 to v0.4.5 (2026-12-31)

From the search for the test files that change with B1b, decided by the orchestrator. Nothing of it was run.

| Change | Place |
|---|---|
| The script for a new database stays; 0006 alone takes the default rights away, and gives `SELECT` on `alembic_version` by name. v0.4.4 would have left a new database without that right | §8.3, §8.4, §8.6 no. 6, §19.1, N5-81 |
| `ADVISORY_RIGHTS` and `who_holds` follow `tenant_locks` | §8.6 no. 2, N5-73 |
| The command and the seed go on taking the queue lock themselves | §8.6 no. 3 |
| Test helpers empty `tenant_locks` too | §8.6 no. 1, §19.1 |
| Functions in `public`: owner, `SECURITY DEFINER` and `search_path` are read as well, and one that is not in the list is a difference (row SEC-33 (b)) | §8.6 no. 5, N5-81 |
| `check_one_writer.py`: B1b first, then B1. Tests in `apps/api` and four packages: only what 0006 turns red | §19, §19.1 |
| **Added by the author:** the command and SQL by hand at the same moment can block each other; one ends with an error | §8.6 no. 3, N5-73, §21 |
| **Added by the author:** B1b changes the revision in `store.py`, not B10. Otherwise the API is not ready between the two | §19, §19.1 |

### A.11 Changes from v0.4.5 to v0.4.6 (2026-12-31)

From the security reviewer's answer to v0.4.5 (yes to all three groups) and their trials, decided by the orchestrator. Nothing was run by the author.

| Change | Place |
|---|---|
| SR-157 (low, accepted, closed by 0006): the default on new functions is taken away without `IN SCHEMA`; the script's line does nothing and gets a comment or goes; the downgrade gives the default back. **The reviewer looks at these lines once** | §8.3, §8.4, §8.6 no. 6, §19.1, N5-81 |
| The command and SQL by hand at the same moment: tried in a model; which side ends depends on the moment; "stored nothing" holds for one transaction | §8.6 no. 3, N5-73, §21 |
| The command reports 40P01 as `collision`, with "read the state, then try again" | §8.6 no. 3, N5-73, §21 |
| The reviewer's list is now `156e275c…`, with SEC-33 (f) and SEC-34 (f) | §16 |

### A.12 Changes from v0.4.6 to v0.4.7 (2026-12-31)

From the security reviewer's answer to v0.4.6 (yes, with two wording points) and their trials, passed on by the orchestrator. Nothing was run by the author.

| Change | Place |
|---|---|
| The downgrade gives the default on functions back only in the form without `IN SCHEMA`; tried | §8.4, §21 |
| Never lock `tenants` by hand with `FOR UPDATE` before a change of state: text for the runbook, cases, two planted faults | §8.6 no. 3, N5-73, §21 |
| Never delete a tenant's row by hand: same strong lock, not tried (from the design of the later stages) | §8.6 no. 3, §21 |
| The reviewer's list is now `e30b1315…`, with SEC-34 (g) | §16 |

### A.13 Changes from v0.4.7 to v0.4.8 (2026-12-31)

From QA's check of the list of test files for B1b and from trials of the author of B1b on a throwaway database (0005 with the reviewer's model of 0006), decided by the orchestrator. The security reviewer then said yes and added conditions, taken over here. Nothing was run by the author of this design.

| Change | Place |
|---|---|
| **Third policy `goal_requests_purge_read`:** without it the function finds 0 or 1 of 2 expired keys. The security reviewer's yes has two conditions: only for the owner role, and no login is a member of it. New case: the app login never reads another tenant's expired key | §8.2, §8.6 no. 5, N5-76 |
| **`share_tenant` refuses every level that is not exactly `read committed`,** before it takes a lock | §8.6 no. 2, new N5-82 |
| The start check of the clean-up login goes on reading the policies of `goal_requests`, compares all three word for word, and refuses if it reads none | §8.6 no. 5, N5-76 |
| The operator step locks `goal_requests` in `ACCESS SHARE MODE` before it reads the policies | §8.6 no. 5 |
| The whole catalogue lists the schemas and who has `USAGE` on them | §8.6 no. 5, N5-81 |
| The start check of a program covers every function in `public` that its login may run, also through `PUBLIC` or a membership, procedures too; all others are a difference in the whole catalogue only | §8.6 no. 5, N5-81 |
| The part `s05` of `gate-fi` comes with B1b, not with B13 | §19.1 |
| The test of every login's row locks runs on the scratch cluster in `tests/failure_injection/`; who changes `test_upgrade_local.py` and `test_local_stack_guard.py` | §19.1 |

**Looked for the same two gaps elsewhere in S05, by reading.** The two functions behind the triggers read and lock with a `WHERE`, but only the row of the tenant that is set, and the usual tenant policy covers that; without a tenant they refuse, as they should. The fill in the migration has policies for reading of its own (§8.6 no. 1). Two other things are read apart from their lock: whether a goal is held (a quarantined event), and the companies under lock 5001 (§7.1). Both come after `share_tenant` in the same transaction, so its look at the level covers them. Goal and money are read in the statement that locks them.

### A.14 Edits for the repository (2026-12-31)

No rule, number, test or right was changed. The status says that S04 is signed and merged. Names of working folders and of agents are gone, and so is a question ID of a later stage that is not registered yet. §19.1 names the files that B1 really changed: the design had asked for "all CI lists" without the workflow, the A-07 gate script and the test of the hosted parts.

### A.15 The security reviewer's points on B1 (2026-12-31)

The reviewer said yes to B0 and to B1, with these points for a second part of B1, before the first code goes into the two new packages (B4, B5). No rule of the product was changed.

| Change | Place |
|---|---|
| **SR-159** (low, accepted): an import by a computed name, by keyword or under another name passed the import check, and so did a second package beside the first in one `src` folder. Both are refused now | §19.1, `tests/ci/check_imports.py` |
| Also refused in the two new packages: `sys.modules`, `globals`, `vars`, `getattr` on `builtins`, `__builtins__` in any form, `pickle`, `marshal`, `shutil`, `platform` | §19.1 |
| **Database in `packages/evidence`:** SQLAlchemy and named modules of the persistence package, because `use_run` gives the connection. No `psycopg`, no `create_engine`, no `sqlalchemy.pool`, and not `engine`, `seed`, `role_catalog` or `cli` of the persistence package | §9.2, §19.1 |

The check reads names. It is no sandbox.

### A.16 Changes from v0.4.8 to v0.4.9 (2026-12-31)

From the security reviewer's review of S05, §1, and what B2 showed. The order of lock and insert was decided by the orchestrator, for S08's sake. No rule for research was changed.

| Change | Place |
|---|---|
| **SR-160** (medium, accepted): a slow database puts healthy events into quarantine for good. New package B1c, after B1b and before the gate; row S05-SEC-35 | §16, §19, §19.1 |
| The reviewer's list is issued as v1.1 (`9914eaf2…`) | §16 |
| Every insert into a table that points to a goal comes after `lock_goal_for_effect`, with a case and a planted fault for each table | §8.1, §16, §19.1, N5-83 |
| Wording as in 0006, same meaning: the default on new functions without `FOR ROLE`, the three clean-up policies with `TO CURRENT_USER` (a note of the security reviewer) | §8.6 no. 5, 6 |
| Two tests, not one, are red between B2 and B3 | §19.1 |
| What outside `packages/contracts` has to follow the new version | §19.1 |

### A.17 Changes from v0.4.9 to v0.4.10 (2026-12-31)

Decided by the orchestrator after B2.

| Change | Place |
|---|---|
| A plan that checks accounts before it researches them, or researches without a check behind it, is refused with `task_shape`. Until now its result was safe but useless, and cost calls | §4.1, N5-48 |
| Largest facts result: 4,069 bytes, measured, instead of 4,079. What happens above the limit is written down | §5.4 |
| The reviewer's list is v1.2 (`b9191d01…`); S05-SEC-35 has four more cases | §16, §19 |
| Finding B2-R1 (low, accepted): the address in `EvidenceReadV1` could be a number such as `169.254.169.254`. The last part of the host must begin with a letter now. A host without a dot was refused before; a test holds it. Only the form: the source register decides which hosts are allowed | §5.2, `evidence.py` |
| Third part of B1: `uuid.os` or `random._os` gave a refused module through an allowed one. In the two new packages an attribute or imported name that is called like a refused module is refused, and `getattr`, `setattr` and `delattr` need the name as a plain text. Still no sandbox | §19.1, `tests/ci/check_imports.py` |

### A.18 Changes from v0.4.10 to v0.4.11 (2026-12-31)

Decided by the orchestrator on questions from the sketches of B4 and B5. Nobody has read this wording yet.

| Change | Place |
|---|---|
| The words for regions and industries stand in `vocabulary_v1.json` in `packages/evidence`, because the API needs them too. **The owner's review of Q-196 names both hashes, so it does not get smaller.** Q-196 stays open, with this added item | §5.2, §9.3, §9.5, §11.4, N5-41, N5-70 |
| Checks 4 to 6 also read the passage after. It costs recall; the evaluation shows how much | §4.3, §6.2, §11.2, N5-09 |
| `derive` gives the same answer every time. The security reviewer has the last word | §6.4, N5-84 |
| CHECK on the address in `goal_documents`; B5 does not trust the address that B4 has checked | §8.1, N5-85 |
| Exactly one file of `packages/integrations` may open files. The first half of B5 may come before B3 | §19.1 |

### A.19 Changes from v0.4.11 to v0.4.12 (2026-12-31)

Conditions of the security reviewer on B1, B4 and B5, and a rule of the design reviewer of S10. The orchestrator accepted all of them. **Nobody has read this wording yet.**

| Change | Place |
|---|---|
| Fourth part of B1: the two closed packages import from a list of what is allowed, no longer from a list of what is refused. The ways past the old list that the security reviewer and the author found are cases now | §19.1, `tests/ci/check_imports.py` |
| One named file in each of the two packages may open files, and only to read | §19.1, N5-87 |
| The hash of the vocabulary is made from the bytes that are used, never taken from the release; the API compares it too. With this the reviewer calls the two hashes in the review enough for Q-196 | §5.2, §9.3, N5-88 |
| Check 4 is the same at every reading: own name recorded with the reading, names of the goal's accounts up to a number in the fact, hash of the vocabulary in the fact | §6.4, §8.1, N5-84, N5-89 |
| `retrieved_at` comes from the clock of the database, and no program can write it | §8.1, §8.3, N5-89 |
| The passage after counts also when it is not shown, but not across a new heading | §4.3, N5-09 |
| A row policy names nothing that one of its logins may not read | §8.3, N5-86 |
| A table of every trigger, policy and function that looks beyond its own row: who fires it, what it reads, with whose rights, and a statement that must pass. From the design reviewer of S10, who found this gap in later stages | §8.7, N5-90 |
| **Added by the author:** the names are bounded by a number, not by a time; what happens to a fact with another vocabulary | §6.4 |
