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
