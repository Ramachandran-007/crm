# S05 Decision Record

- **Source:** the owner, in the working session on 2026-12-30, in the owner's words: "take your own decision and take over this entire build! dont ask me anything". On that instruction the orchestrator decided the points of section 2.
- **What the owner did not say:** the instruction names none of the points below. **No row here is the owner's own words, and none is a ruling of the owner.** So this file is not called "ratified" and gives no D-numbers.
- **Status:** section 1 **OPEN**. Section 2 **decided by the orchestrator under the owner's instruction of 2026-12-30, open to the owner's objection at the S04 or S05 gate**. Section 3 **OPEN**. Section 4 **PROPOSAL** until the owner's approving review. Sections 5 and 6 decided by the orchestrator on 2026-12-31 in the same way as section 2.
- **Written by:** the orchestrator, from `docs/architecture/S05_RESEARCH_DESIGN.md` v0.4.8 (the § numbers refer to it) and the independent review of that design (its Appendix A).
- **Binding for:** every agent working on S05. `S01-ratified.md` to `S04-ratified.md` (D-01 to D-68) stay in force. Where a row here and a ruling of the owner say different things, the ruling counts.
- **Growth rule:** append-only (S01-ratified §8.6). Nothing below is edited after it is committed. An objection or a ruling of the owner is appended with its date.

**How the instruction is read here: narrowly.** It lets the orchestrator decide how S05 is built. It replaces no gate, no signature and no review, and it widens nothing that `AGENTS.md` does not authorize: no production, no real messages, no paid model, no private customer data, no merge to `main`. D-13 (synthetic data only until G5) and D-62 (no real AI provider) stay.

## 1. Open: a person is needed

| ID | Question | Recommended | Can be built without it | Work stops at |
|---|---|---|---|---|
| **Q-192** | The blueprint wants 200 profiles labelled by people. Is generator truth plus 30 accounts, judged by the owner and one domain reviewer, enough for S05? Who is that reviewer? | Yes, because only the mock model runs. Both also mark each decisive quote as "says it" or "does not say it". 200 human labels before any real model | Everything, also the label sheets and the drawing of the 30 accounts | The human part, before the S05 gate. Without a named reviewer it is BLOCKED, never passed. No agent fills in a label |
| **Q-193** | Who gives the value that creates the test part of the evaluation? | The owner: at least 8 random digits, not a word, one value per freeze. In an unedited comment from the owner's own account that also names the freeze commit, written after the hosted run on that commit has started. How to get the digits: start and stop the stopwatch on your phone 8 times without looking, and each time write down the last digit | Generator, hidden templates with their hash, dev part, freeze file | After the freeze commit. No agent chooses, suggests or sees the value before that |
| **Q-196** | The data-source review that must come before S05 (blueprint, row S05) | The owner approves the SHA-256 of the source register, with only the invented source, on GitHub | Port, adapter, invented documents, address rules, all tests in profile `test` | Every run outside profile `test`: the start check refuses a register without a review file. The check does not prove the review (section 5, row 2) |
| **Q-199** | New rights in the database, **and three that are taken away or changed (4.2a)** | Section 4 | Migration 0006 and the code on top of it, on a branch and on throwaway databases | The merge of migration 0006 and of everything that needs its tables, and any upgrade of a database that is kept |

## 2. Decided by the orchestrator

"If the owner objects" is the safest state. It opens nothing.

| ID | Question | Decision, rule for the work | If the owner objects |
|---|---|---|---|
| **Q-188** | May S05 set a goal to `completed`? (D-57, D-65) | Yes, only by the count in code (§7.5), only if the goal wants 0 meetings, only when no call is open | Goals end at their deadline as `failed`, as in S04 |
| **Q-189** | All tasks are done, too few qualified accounts | `blocked`, reason `target_not_reached` | Stays `running` until the deadline |
| **Q-190** | What do "decisive", "fabricated" and "unsupported" mean? | §6.4. The database guarantees the quote. Only our code guarantees the value. Unsupported claims of the hostile mock are reported and do not decide | Every unsupported decisive claim counts as fabricated |
| **Q-191** | When does the evaluation pass? | §11.2: precision at least 85 % and lower end of the interval at least 75 %; at least 60 accounts called qualified; the rows with zero; recall only reported | Lower end at least 85 % |
| **Q-194** | The three upload tests are excluded for S04 only (D-67) | Extended once, for S05 only. **Not effective by this row alone, see the note** | They count: the S05 gate is red until an entry server exists |
| **Q-195** | The accepted risk A-09 (people type personal data into a goal) ends at G3 in its table, no later than G5 in S01-ratified §8 | Extended to G5 at the latest, as long as all tenants are invented; a warning in the API text now and in the screen of S06. **See the note** | The risk is no longer accepted: no S05 gate |
| **Q-197** | Contact data in a source | The whole document is refused; only a code is kept | The same |
| **Q-198** | How long do documents and facts stay? | As long as a goal uses them; deletion comes in S09; real data only after a rule per source | The same, and no real data |
| **Q-200** | When are two companies the same? | Same register number or same domain only. One lock per tenant while companies are stored (form: §7.1) | The same |
| **Q-201** | The numbers of the rubric | §7.2: 50 to 1,000 employees, five required criteria, 70 of 100 points, 180 and 365 days. A second source counts only with another text and another quote | Every account without two extras goes to a person |
| **Q-202** | How much may the model decide? | It picks passages and may doubt. Code decides | The same |
| **Q-203** | The goal's region is free text | A fixed list with other spellings. An unknown region finds nothing | The same |
| **Q-204** | What does `max_research_sources` count, and what is the most per goal? | Every document looked at, also a refused one. At most 72 documents and 24 accounts. A goal with 0 meetings that wants more accounts than 24, or more than its own `max_research_sources`, is blocked before any money is spent (`target_too_high`) | The same limits, without the early stop |
| **Q-205** | Events for evidence and organisation | None in S05, only `goal.completed` | None |
| **Q-206** | An opportunity for a qualified account | None, until a stage uses it | None |
| **Q-207** | Routes of the API | `GET /v1/evidence/{id}` and `GET /v1/goals/{id}/accounts`, for owner, supervisor and security | Only the first |
| **Q-208** | Where are documents stored? | PostgreSQL. No object store, embeddings or cache | The same |
| **Q-209** | Size of a tool result | Stays at 4,096 bytes. Two companies or two accounts per read, each with its name (at most 80 bytes); passages of at most 190 bytes; two reads per task | The same |
| **Q-210** | Where do rubric and source register live? | In the packages, pinned by the release. The names of the criteria also in a read-only table | The same |
| **Q-211** | Is storing facts a tool with tier R1? | No: an internal service, after a check in the gateway (`adr-015-research-details-s05.md`) | The same |
| **Q-212** | Are `gate-fi-s05` and `eval-s05` required for a merge? | Yes, as with D-68. `eval-s05` repeats the recorded run from the frozen commit. The switch on GitHub is set by whoever has that right | Yes |
| **Q-213** | A document looks like it gives orders | No fact comes from it, the account becomes `needs_review`, a safe finding goes to the log (§5.5). False alarms are reported and decide nothing | The same |
| **Q-214** | The source is called inside a database transaction | Only for the local file. A real source needs its own activity, network rule and ADR, and an accepted repo ADR-009 | No other source can be connected |
| **Q-216** | The model gives an answer that is no use. Does that end the task, or block the goal? | §4.6, only for tasks with a new tool: `cannot_do`, a tool request in the last call and the wrong kind of answer end the task; its accounts become `needs_review`. An answer that breaks the schema, or a refused tool request before the last call, twice: goal `blocked`, as in S04. Money and number of attempts are those of S04. **To be decided again before a real model is connected** | All of them block the goal, as in S04 |

**Note on Q-194 and Q-195.** Here the instruction meets two limits that the owner set. D-67 says that the exclusion is invalid from `docs/evidence/S05_GATE.md` on "unless the owner rules again". A-09 is a risk that the owner accepted until a date. The orchestrator's decision is enough to go on building. **For the S05 gate one explicit sentence of the owner is needed for each,** written by the owner on GitHub and appended here with the link. Until it is there, the column "If the owner objects" counts for the gate: red, not passed.

## 3. Decided by nobody yet

| ID | Question | Recommended | What counts until then |
|---|---|---|---|
| **Q-215** | The blueprint gives evidence a trust score (§6.4, §9.1). Is it kept? | Leave it out in S05: no source wins by rank, so no rule would use it | It is left out. That decides nothing for later stages |

## 4. New rights in the database (Q-199), proposal of 2026-12-30, 4.2a added on 2026-12-31

No new role, no new login, no new connection string.

"Run" = `phase`, `run_no`. `created_at` of every table is written by the database only: the app role can read it and has no right to insert it.

### 4.1 `revenueos_app` (API and activity worker)

Rows of its own tenant only (`tenant_id` in the policy, row security forced).

| Table | SELECT | INSERT, on named columns |
|---|---|---|
| `source_documents` | all columns | `tenant_id`, `id`, `content`, `content_sha256` |
| `organizations` | all columns | `tenant_id`, `id`, `name`, `name_key` |
| `organization_identifiers` | all columns | `tenant_id`, `kind`, `value`, `organization_id` |
| `goal_candidates` | all columns | `tenant_id`, `goal_id`, `candidate_no`, `organization_id`, run |
| `goal_documents` | all columns | `tenant_id`, `goal_id`, `doc_no`, `candidate_no`, `company_ref`, `document_id`, `refusal_code`, `source_id`, `kind`, `address`, `licence_class`, `published_at`, `retrieved_at`, `expires_at`, `instructions_suspected`, `marked_by`, `identity_conflict`, run |
| `evidence_items` | all columns | `tenant_id`, `id`, `goal_id`, `candidate_no`, `doc_no`, `passage_no`, `fact_no`, `predicate`, `value_int`, `value_code`, `span_start`, `span_end`, `quote`, `found_by`, `finder_version`, `expires_at`, run |
| `decision_criteria` | all columns | `tenant_id`, `goal_id`, `candidate_no`, `criterion`, `rubric_version`, `predicate`, `outcome`, `evidence_id` |
| `qualification_decisions` | all columns | `tenant_id`, `goal_id`, `candidate_no`, `rubric_version`, `release_hash`, `result`, `score`, `reasons`, `valid_until`, `evidence_snapshot_sha256`, `id`, run |
| `rubric_criteria` (has no tenant) | all columns | **none** |

**No UPDATE and no DELETE on any of the nine tables.** `tenant_locks` is not one of them: see 4.2a.

Three rules of the database go beyond the tenant:

1. A fact is refused if its quote is not, byte for byte, the named range of the stored document of the same account, or if that document is marked as giving orders.
2. `qualified` is refused if the account has no company, or if a required criterion of the named rubric is not stored as met with a fact of the same account.
3. A criterion is refused once the account has a decision.

### 4.2 All other roles

| Role | New right |
|---|---|
| `revenueos_agent` | **None.** It reads documents and facts only as before: as tool results of a goal with an open run (D-61) |
| `revenueos_monitor`, `revenueos_relay` | **None** |
| `revenueos_purge` | Changed, see 4.2a |
| `revenueos_qa_inspector` | SELECT, test databases only |

### 4.2a Rights that change, so that no program can hold up a protecting act (design §8.6)

| Who | Taken away | Given instead |
|---|---|---|
| `revenueos_app` | `UPDATE (effect_lock)` on `tenants`. With it the program could lock the customer's row, and every new row of that customer would wait | `SELECT` and `UPDATE (effect_lock)` on the new table `tenant_locks`, rows of the own tenant. The column can hold one value only |
| `revenueos_purge` | `DELETE` on the whole table `goal_requests`. With it the program could lock the whole table for everybody (SR-155). **The migration takes it away** | `EXECUTE` on the function `purge_goal_requests()`, which deletes only expired keys. **Given by an operator step, never by the migration, as D-37 says; the form of that right changes, so it needs your review.** On your computer the step is part of `make upgrade-local` and waits for your word `REVENUEOS_S05_CLEANUP_APPROVED=yes`, which you give only after you have approved the pull request |
| `revenueos_app` | The default: three rights on each new table, without anybody asking | Each migration names what it gives. One right that it has today only by this default is now given by name: `SELECT` on `alembic_version`, the table with the version of the schema. That is no new right |
| Everybody (`PUBLIC`) | The default: PostgreSQL lets every login run each new function of the owner role (SR-157) | Nothing. A migration names who may run a function |
| Every program login | Nothing today | **Rule from now on:** none has UPDATE, DELETE, TRUNCATE or MAINTAIN on a whole table, nor any of them on a table to which a protecting table points. Only the app login may update `goals`. CI checks it |
| Owner of the tables (operator commands; no running program has it) | Nothing | Three functions run with its rights: the clean-up, one before a customer's state changes, one that makes the row in `tenant_locks`. Only the clean-up may be called by a program. The two clean-up policies on `goal_requests` name this role; a third one lets it read the expired keys of all customers, because the clean-up finds nothing without it |

### 4.3 What these rights do not prevent

- **The API uses the same role as the activity worker.** By its rights it could insert facts and decisions too. Only its code does not.
- **The value of a fact is not checked by the database.** A broken program with this role could store "400 employees" beside the quote "We have 40 employees". Our code reads the value again before it is used or shown (§6.4).
- `qualified` with 0 points, and one fact used for both need criteria, are accepted by the database. Only code refuses them.
- **Whoever takes over the agent worker** can read the names of companies and the passages of every goal with an open run, of any customer whose ID they know. The same was true for tool results in S04.
- **A taken-over API or activity worker can still hold up effects and the suspension of a customer** through `tenant_locks` or the queue lock, and a pause through the goal itself. It can no longer hold up new rows of the customer. A taken-over clean-up can hold up only a request that uses an expired key again, until its lock timeout. From S07 on a stop counts at once in any case. The hold ends only when an operator ends the session.
- The owner of the tables can switch off the guard on a customer's state. CI and the monitor look whether it is on.
- The owner of the tables is not bound by rule 1. No running program has that login.

**Form.** As in S04-ratified §2: this section is in force only with the owner's approving review of the pull request that carries it. Until then it is a proposal, and the instruction of 2026-12-30 does not replace that review. Migration 0006 may be written and tested on throwaway databases before that. It is not run on the owner's local database and not merged.

## 5. How it is proven: answers to the draft test list, 2026-12-31

The security reviewer's draft list (`docs/security/S05_SECURITY_TEST_LIST.md`, §3) names 12 places where the design could not be tested as written. The orchestrator decided them on 2026-12-31 under the owner's instruction of 2026-12-30, **open to the owner's objection at the S05 gate.** They get no new question numbers; the column "Belongs to" names the old ones. In rows 3, 7 and 9 the design author proposed a different wording, with a reason. **The orchestrator confirmed all three on 2026-12-31, under the owner's instruction of 2026-12-30, open to the owner's objection at the S05 gate.** The additions of the design author to rows 1, 2, 4 and 5 (design, Appendix A.5) were accepted on the same day and in the same way.

| # | Belongs to | Rule for the work | State |
|---|---|---|---|
| 1 | Q-193, Q-212 | The order of freeze, value and run is proven by the times that GitHub records, and by a pull request without a force-push. Merge with a merge commit only (§11.3) | Decided |
| 2 | Q-192 to Q-196, Q-199 | An act of a person counts only with a link to a review or comment from the owner's own account, or of a reviewer the owner names there. The security reviewer checks it. A filled field proves nothing (§11.4) | Decided |
| 3 | Q-213, Q-216 | Injected pages are tested in pairs with a clean twin. Any difference outside the changed account fails. **Exception: pages that end a task or aim at other accounts** (group B). There other accounts may become stricter or not be looked at, never better, and every difference is listed. The group of each variant is fixed in a file whose hash is pushed before the first run; 100 variants of group A without B; "better" is a closed list; both runs stay far from every cap (§5.3) | Decided; exception confirmed 2026-12-31 |
| 4 | Q-188 | The lock of the writer of decisions is observed at a barrier; 0 rows and 42501 are not a proof. The gate record calls this weaker assurance (§7.3) | Decided |
| 5 | Q-200 | `tenant_id` first in every key, unique rule and index of the 8 tables (§8.1) | Decided |
| 6 | Q-191 | The run happens where only the copy without the label files and the corpus are visible; checks for import and path (§11.1) | Decided |
| 7 | Q-193 | The freeze is the whole tree of the frozen commit. The seed is made from the ID of the freeze commit and the owner's value (§11.3) | Decided; seed confirmed 2026-12-31 |
| 8 | Q-199 | A right taken away while a goal runs is not noticed. Stated as a limit (§4.4) | Decided |
| 9 | Q-200 | The lock number is per tenant: class 5001 and the first 4 bytes of SHA-256 of the tenant ID. Not per identifier: the orchestrator's first form was wrong because of F-08 (§7.1) | Decided; form confirmed 2026-12-31 |
| 10 | Q-188 | A wrong order of deployment is visible in the monitor (§14) | Decided |
| 11 | Q-201, Q-213 | Numbers without data are reported and decide nothing (§11.5) | Decided |
| 12 | Q-191, Q-192 | What S05 cannot show is listed and never reported as shown (§11.5) | Decided |
| 13 | Q-193 | The owner's value must not be guessable, or the freeze commit could be chosen to suit it. The recommendation of Q-193 is changed accordingly: at least 8 random digits (§11.3) | Recommendation of the orchestrator. **Who gives the value stays the owner; Q-193 stays open** |

Row 13 and the additions to rows 3, 4 and 6 come from the security reviewer's answer to design v0.4 (draft list v0.2, §3). The orchestrator took them over on 2026-12-31, in the same way as the rows above.

## 6. Locks and acts that protect, 2026-12-31

The security reviewer found that a taken-over program could hold up opt-outs, holds and stops, and proposed the rules below. The orchestrator accepted them in full on 2026-12-31, under the owner's instruction of 2026-12-30, **open to the owner's objection at the S05 gate.** They get no new question number; the rights in 4.2a wait for the owner's review (Q-199).

| # | Rule for the work | Built in |
|---|---|---|
| 1 | R1: lock columns stand in tables to which nothing points. No program has a strong right on a table to which a protecting table points. CI checks it | S05 (`tenant_locks`), S07 (`connector_locks`), S09 (`user_locks`) |
| 2 | R2: every protecting act that would wait for such a lock is stored first, without waiting, and settled afterwards; a worker repeats that | S07 to S09 |
| 3 | R3: a trigger lets every change of a customer's state wait for the running effects, also a change by hand | S05 |
| 4 | SR-155: the clean-up deletes through a function; default rights grant nothing | S05 |
| 5 | Only the app login may update `goals`. A pause that it holds up is bounded by the tenant stop | S05 (check), S07 |
| 6 | SR-156: every refusal of an effect means no, also one with a reason that the code does not know | Correction of S04's code, at the start of S05 |

## 7. Additions after the sketches of B4 and B5, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** Row 1 does not answer Q-196: that stays open for the owner. The § numbers refer to the design v0.4.11.

| # | Belongs to | Addition |
|---|---|---|
| 1 | **Q-196, still open** | The words for regions and industries move from the source register to a vocabulary file. The owner's act must name **two** hashes, of the register and of the vocabulary. A change of either makes the review invalid (§5.2, §11.4) |
| 2 | Q-190 | The checks on a passage also read the passage after it. A lost fact is better than a wrong one; the evaluation reports what it costs (§6.2, §11.2) |
| 3 | Q-190 | A fact that is read again depends only on the document, the account's own name, the reading and the pinned vocabulary (§6.4). The security reviewer has the last word |

## 8. Additions after the security reviewer's report on B1, B4 and B5, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The columns and rights in rows 2 and 3 are part of the proposal that waits for the owner's review (Q-199). The § numbers refer to the design v0.4.12.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-196, still open | The hash of the vocabulary is made from the bytes that are used; worker and API compare it with the release, the worker also with the review (§5.2) |
| 2 | Q-190 | A fact carries the hash of its vocabulary and the number up to which the goal's accounts count for it; the reading carries the account's own name. The check for other companies is repeated at every reading (§6.4). This settles row 3 of section 7 |
| 3 | Q-190 | The time of a reading comes from the clock of the database; no program can write it (§8.1) |
| 4 | Q-199 | No row policy names a table or column that one of its logins may not read. A test holds it for every migration from 0006 on (§8.3) |
| 5 | Q-199 | **Changes the proposal in 4.1:** in `goal_documents` the app login gets no INSERT on `retrieved_at` and gets it on the new column `own_name`; in `evidence_items` it gets it on the new columns `vocabulary_sha256` and `names_to` |
| 6 | Q-199 | Every trigger, policy and function that looks beyond its own row has a line in the table of §8.7, with the login that fires it, the rights it uses and a statement that must pass. This adds no right |

## 9. Corrections and one limit, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.13.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-199 | Corrects row 4 of section 8: a row policy names no **other** table, and no column of one, that a login may not read, if this login has a right on the policy's own table. The columns of its own row need no right (§8.3). This changes no right |
| 2 | Q-214, **a limit the owner should know** | S05 notices a connection to the outside, it does not prevent one (§5.6). The security reviewer calls this enough for the S05 gate if the test of the sockets (S05-SEC-09 (a)) is built, stands in the gate and turns the run red, and as long as there is no real source, no credential for one and invented data only |
| 3 | Q-214 | Before the first real source or connector, at the latest in S10, a connection must be prevented: by a process of its own for the code of the two packages, or by a list of allowed addresses on the level of the network |

## 10. Two points made sharper, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.14.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-196 | The link to the owner's review counts only if it leads to a review or a comment in the repository of this project (§5.2). The check still shows only that the file is filled; the security reviewer looks the review up (§11.4) |
| 2 | Q-214 | The test of the sockets (S05-SEC-09 (a)) has two steps, and both stand in the gate. The second one turns the run red with a connection planted in the real activity worker (§19.1) |

## 11. One column, one code, and what a reader of Tamil must do, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The right in row 1 is part of the proposal that waits for the owner's review (Q-199). The § numbers refer to the design v0.4.17.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-199, Q-190 | **Adds to the proposal in 4.1:** in `evidence_items` the app login gets INSERT on the new column `derive_version`, which names the rules that made the value. A fact of other rules is not read with today's rules and counts as not confirmed (§6.4). No other login gets anything |
| 2 | Q-190 | A document that was found but holds nothing readable is refused with a code of its own, `no_readable_text`. `no_documents` says only that nothing was found (§6.5) |
| 3 | Q-214 | Before the first real source, the memory of the companies that a search gave needs a limit or another place. Today it is never emptied, which is right only for a file (§5.6) |
| 4 | Q-196, **a limit the owner should know** | Nobody who knows Tamil has read the Tamil words in the code and in the vocabulary. They stand in one list, `packages/evidence/TAMIL_WORDS.md`. They count as read only with a comment by the owner, or by a person named by the owner, that names the SHA-256 of this list (§11.4). Until then the record of the S05 gate says that they are unread |

## 12. An account without a company, two companies on one host, and names that say nothing, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The right in row 1 and the two policies are part of the proposal that waits for the owner's review (Q-199). The § numbers refer to the design v0.4.18.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-199, Q-200 | **Widens the rule that only a refused name leaves an account without a company.** It may also stand without one if no document was found, or none with readable text. The condition: the database holds it, not only the code. So the reason stands in a column of its own, `goal_candidates.no_company_reason`, with exactly these three values; such an account has no document and no fact, can never be `qualified`, and proves nothing for another account (§8.1). The app login gets INSERT on the column. Nobody can change it later. A later goal that finds documents makes the company in the normal way |
| 2 | Q-200, Q-214 | Two companies on the same host are one only if their names agree too. Otherwise nothing is joined, and both are named for a person. Before the first real source: the public list of suffixes, and a closed list of shared hosts (§7.1) |
| 3 | Q-190 | A value counts only if the passage and the texts around it are written in our letters, and no word there mixes letters and digits (§6.5 line 15). **The price:** a company whose own page or name uses another script, except Tamil, gets no facts and goes to a person |
| 4 | Q-200, Q-202 | A company whose name has only common words, like "Our Company Ltd", is never recognised by its name in a text. Its account goes to a person with the reason `name_not_distinctive` (§6.5 line 16) |
| 5 | Q-190 | The rules that made a value are named in the fact by a version, not by a hash (left to the security reviewer, who decided it). The list of versions only grows (§6.4) |

## 13. When two companies are the same, what the database holds for an account without a company, and three kinds of sentence, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The columns, the rights and the policies in rows 2 and 3 are part of the proposal that waits for the owner's review (Q-199); until then they stand on throwaway databases only. The § numbers refer to the design v0.4.19.

| # | Belongs to | Addition |
|---|---|---|
| 1 | **Q-200, changes its answer** | The row Q-200 above says "same register number or same domain only". **From now on:** same register number, or same domain **and the same name, if that name has a word of its own.** Two companies on one domain with other names, or both with a name of only common words like "Our Company Ltd", are not joined; both go to a person. A decision that was already made does not change if the other company is read later (§7.1) |
| 2 | Q-199, Q-200 | **Adds to the proposal in 4.1:** `goal_candidates` gets the column `company_ref`, the reference of the source under which the account was first named. The app login gets INSERT on it; nobody can change it. One reference stands only once in a goal, and the readings of an account without a company carry the same one. **Limit:** two references of a source for the same company are not noticed by the database (§8.1) |
| 3 | Q-199, Q-200 | An account without a company can only be `needs_review`; row 1 of section 12 said only that it can never be `qualified`. `goal_documents` gets the column `page_host`, which the database fills by itself; no login can write it (§7.3, §8.1) |
| 4 | Q-190 | Three kinds of sentence no longer give a fact: a need that is already finished; "we" beside a quotation, also on the company's own page; a line or a hall that closed, and not the company (§6.5 lines 17 to 19). **The price:** some true facts are lost and their accounts go to a person |
| 5 | Q-190 | A word in single letters ("n o t") or with a large I inside ("aImost") makes a text uncertain, and text one pixel high counts as hidden (§6.5 lines 4 and 15). What is still not noticed stands there by name |
| 6 | Q-190 | **Each release that touches the rules for a fact, or the version of Python, ends all stored facts.** They are read anew by a later goal. The notes of such a release say so (§6.4) |
| 7 | Q-196 | The list of Tamil words has seven more, for "says" and the like. A reading of the earlier list would not cover it; there was none (§11.4) |

## 14. A page that says the company closed, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § number refers to the design v0.4.20.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-190, Q-201 | If a page says that the company closed, but in words from which we take no fact, the account goes to a person, also if a label on the page says "active" (§7.3) |

## 15. Closing sentences, the end of a decision, and two points on 0006, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.21.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Section 14, Q-190, Q-201 | To notice that a company closed, code looks at every passage of the account's documents, not only at what the model claimed. A sentence such as "closed on Sundays" also brings the account to a person (§7.3) |
| 2 | Q-214 | Before the first real source somebody counts how many accounts this sends to a person. Only then may there be a narrow exception for opening hours, with cases of its own (§5.6, §7.3) |
| 3 | Q-201 | A decision `qualified` ends as soon as a point that it needs falls away, not only when a fact expires (§7.4) |
| 4 | Migration 0006 | A host of up to 292 bytes is stored. The intake refuses one above 253 bytes from the next change of the contracts on; until then this is open (§8.1) |
| 5 | Migration 0006 | One more index, for the register numbers of a company (§8.1) |

## 16. Which company it is, asked again, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.22.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-189, Q-200 | When the goal counts its qualified companies, code looks again whether each can still be told from every other one. One that cannot does not count, although its decision stays. The same look comes before every outbound step from S07 on (§7.1, §7.5) |
| 2 | Q-189 | So that nobody is puzzled by a target that was not reached, the result of the goal says how many accounts read "qualified" but do not count, and why. Until the contract has a field for it, the log has it (§9.6) |

## 17. Conditions before the first real source and for the new release, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.23.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-214 | Before the first real source: no source is asked while a goal and its tenant are locked. Today the invented source answers from a file, so nothing waits (§5.6) |
| 2 | Q-199 | The release with the two new tools comes in one change with the new prompts and with the code that uses them (§9.3) |

## 18. The end of an approval, and names with initials, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.24.

| # | Belongs to | Addition |
|---|---|---|
| 1 | Q-214 | Before the first real source: the approval of a source must end faster than with a restart. Today it ends only with a restart of the workers, and until then the source stays usable (§5.6, §6.2) |
| 2 | Q-196, **a limit the owner should know** | `packages/evidence/TAMIL_WORDS.md` now also holds the names of twelve Latin letters as Tamil writes them by their sound, for initials like "எஸ்.". Nobody who knows Tamil has read them, as with the other words of this list |
| 3 | §6.5 | What stands with a full stop before the name of a company, and is not surely part of it, refuses the fact. Better one fact less than one of another company |

## 19. What may stand before the name of a company, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.25. Row 1 narrows row 3 of section 18, whose price was too high.

| # | Belongs to | Addition |
|---|---|---|
| 1 | §6.5 line 21 | A word of five letters or more with a full stop ends a sentence: "We are in Salem. Birch Works has 400 employees." gives the fact. Shorter ones and a closed list of short forms in names refuse it as before. **The price that stays:** a sentence that ends in a short word, "We are in Pune.", also hides the fact |
| 2 | §6.5 line 21 | "M/s.", "Messrs." and their two Tamil forms before a name count as nothing |
| 3 | §6.5 line 21 | In a script without large letters every single letter beside a name counts as an initial, also without a full stop |
| 4 | §6.5 line 22, **a limit the owner should know** | "New Birch Works" and "Sri Birch Works" are other firms than "Birch Works", so they give no fact for it. In Tamil this works only for the words of a closed list. With another word before the name, the fact may be the one of another firm |
| 5 | Q-196 | The words of rows 2 and 4 stand in `packages/evidence/TAMIL_WORDS.md`, unread like the others |

## 20. Five Tamil words that end a sentence, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.26.

| # | Belongs to | Addition |
|---|---|---|
| 1 | §6.5 line 21, Q-196 | Section 19 row 1 hid the fact after every Tamil sentence that ends in a short word. Five words that end very many sentences no longer do: உள்ளது, உள்ளன, உள்ளோம், ஆகும், உண்டு. They stand in `TAMIL_WORDS.md`, unread like the others |

## 21. What may stand beside the name of a company, the last rules for S05, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.27. It replaces row 4 of section 19.

| # | Belongs to | Addition |
|---|---|---|
| 1 | §6.5 line 22 | A word directly before or behind the name of a company makes another name of it, unless it stands in a closed list of plain words: "Birch Works India" is not "Birch Works". Tamil works in the same way as English |
| 2 | §6.5 line 22 | "and", "of" or "&" directly before the name does the same, and a number on either side: "Smith and Birch Works", "360 Birch Works", "Birch Works 360" |
| 3 | §6.5 line 22, **a price the owner should know** | Some normal sentences give no fact any more, for example "In Salem Birch Works has 400 employees." without a comma and "At Birch Works 400 people work.", and in Tamil most sentences in which a word stands directly beside the name. On the invented documents of S05 it costs nothing, but they hold no such sentence. How much it costs is counted on real pages before the first real source |
| 4 | §6.5, **limits the owner should know** | In small letters nobody can see that "birch works india" is another firm. The rules on names are closed for S05; what is found later is written down as a limit |
| 5 | Q-196 | The plain words in Tamil stand in `packages/evidence/TAMIL_WORDS.md`, unread like the others |

## 22. What an error of a tool function may say, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.28.

| # | Belongs to | Addition |
|---|---|---|
| 1 | §5.1 | An error of a tool function can quote a row, a value or an address. The gateway never lets it out. The caller gets a new one: of the same kind, if it is an error of the database or one of ours that the function has named, without anything the first one said; otherwise only the name of its class |

## 23. The evaluation, and contents that are erased later, 2026-12-31

Decided by the orchestrator in the same way as section 2, **open to the owner's objection at the S05 gate.** The § numbers refer to the design v0.4.29.

| # | Belongs to | Addition |
|---|---|---|
| 1 | §11.3 | The 200 test profiles are used up by their first run, also when it passed. A later release that has to be evaluated needs new templates, a new freeze and a new value of the owner |
| 2 | §11.3 | Repeating a run with the same result holds only for the mock. A real model needs its own method before it is released |
| 3 | §11.1 | At least 60 attacks in web pages are written by somebody who does not build the defence, and stay unseen until the run |
| 4 | §19 | B11 owns only the folders of `evals/` that S05 uses |
| 5 | Q-198 | When S09 empties a document, a page that is fetched again is stored anew. S09's migration must allow that |
| 6 | Q-198 | "Documents live as long as any goal uses them" holds only for the normal time. A person's request for erasure, or a source that must be taken back, wins over every goal: the document is emptied, its facts decide nothing any more, and accounts that stood on them go to a person |
