# S07 Decision Record (draft v0.2.19)

- **Source:** written by the design author on 2026-12-31 for the orchestrator. After the independent review (`REVIEW_S07_S08.md`) the orchestrator decided the points of section 5 (no. 12 to 19 after the second look, `REVIEW2_S07_S08.md`; no. 20 to 23 after the last reading, `s09/REVIEW3.md`; no. 24 to 27 after its §6; no. 28 to 32 after the reviewer's answer on locks; no. 33 to 41 after the joint review, `s10/REVIEW_S10.md` §8; no. 42 to 44 after its §9 to §12; no. 45 after a question of the author of S09; no. 46 and 47 after its §13; no. 48 and 49 after its §14 to §16; no. 52 after its §29 and §30; no. 53 after two questions of the author; no. 54 after its §32; no. 55 after two notes of the security reviewer), under the owner's instruction of 2026-12-30. **Everything else is undecided.**
- **What the owner did not say:** the owner's instruction of 2026-12-30 ("take your own decision and take over this entire build! dont ask me anything") names no point of S07. No row here is the owner's own words, and none is a ruling.
- **Status:** section 1 **OPEN, a person is needed**. Section 2 **PROPOSAL to the orchestrator**: a row counts only once the orchestrator has decided it, and then stays open to the owner's objection at the S07 gate. Section 4 **PROPOSAL** until the owner's approving review. Section 5 **decided by the orchestrator, open to the owner's objection at the S07 gate**. Part E **DRAFT, NOT DECIDED**, the owner's.
- **Belongs to:** `S07_OUTBOUND_DESIGN.md` v0.2.19 (the § numbers refer to it).
- **Binding for:** section 5 for every agent working on S07 and S08; the rest for nobody yet. `S01-ratified.md` to `S04-ratified.md` (D-01 to D-68) stay in force. Where a row here and a ruling of the owner say different things, the ruling counts.
- **Growth rule:** once committed, append-only (S01-ratified §8.6).

**How the owner's instruction is read here: narrowly,** as in `S05-decisions.md`. It lets the orchestrator decide how S07 is built. It replaces no gate, no signature, no review and no legal advice, and it allows nothing that `AGENTS.md` does not: no real messages, no real campaign, no private customer data, no paid provider, no merge to `main`.

**On the numbers:** Q-241 to Q-265 are **proposed, not registered**. The register ends at Q-187 (`4007ba7`). `tests/ci/check_question_ids.py` allows no gap, so S05 (to Q-216) and S06 (Q-217 to Q-240) must be registered first. **Q-316** stands here too, because the question concerns the queue locks of S07 and the range of S07 is full. It can be registered only after the numbers before it.

## 1. Open: a person is needed

| ID | Question | Recommended | Can be built without it | Work stops at |
|---|---|---|---|---|
| **Q-241** | The written contact policy that blueprint §16.2 asks for before S07: who may be written to, how often, when, with what words? **Owner** | Part E as a starting point. Change it, then sign it. **It needs a sentence of its own on answers and invitations** (part E, no. 7): without it the database refuses them twice, by the 30 days and by the missing permission | This design. Later all code, with a test policy that works only in profile `test` | **The start of S07 code,** if the blueprint is read strictly. At the latest every run outside profile `test`: the start check refuses an unsigned policy |
| **Q-242** | Approving needs a fresh, strong sign-in. That comes with S09. How can anybody approve in S07? **Owner, security** | A **test step-up**, named so everywhere, only for the sandbox and only in `local` and `test` (§5.6). The same for resuming a goal with outreach and for releasing a stop | Everything except these three acts, which answer 403 | **The S07 gate.** `CAPABILITY_POLICY.md` §6 and ADR-011 item 5 (accepted, D-66) say no today, and §6 also asks for MFA. **Needed: a dated addition of the owner to both texts.** A sentence in this record is not enough, and the instruction of 2026-12-30 does not replace it |
| **Q-243** | Who may approve a message? May the person who started the goal do it? (OPEN-08, D-17) **Owner** | Owner or supervisor, **but neither the person who started the goal nor the one who chose this action** (S08, "again"). Test persons make that cheap now | All code; the rule is one condition | The gate. Until decided, the strict form counts |
| **Q-244** | New rights and three new logins in the database (section 4) **Owner** | As in section 4 | Migration 0008 on a branch and on throwaway databases | The merge of migration 0008 and any upgrade of a database that is kept |
| **Q-316** | Shall a watchdog by itself end a database session that holds up all effects for too long? **Owner** | No recommendation. It would help against a hijacked program, but it needs the broad right `pg_signal_backend`, with which a program can end the sessions of others. Until decided, the waiting command names the session and a person ends it | All of S07 | **Real sends** |
| **Q-245** | On what legal ground may a business contact be written to, what counts as consent or objection, what must a first message say, and what do the DPDP Act and the TRAI rules ask for (IN-2, IN-3, IN-4, EU-2, EU-4, RR-09)? **A lawyer. Not answered by us** | No recommendation. The database accepts only the basis `synthetic_test` | All of S07, with invented people | **Every real person.** Also before S11 (H5) |
| **Q-246** | How long do contacts, messages, permissions, approvals and opt-outs stay? What happens to an opt-out when the person asks for deletion? **A lawyer and the owner. Not answered by us** | No recommendation. Until then invented data only, nothing is deleted | All of S07 | Every real person; the deletion part of S09 |
| **Q-247** | Is ADR-009 (sandbox only) accepted? It is still "Proposed", and it says itself that S07 needs the policy and ADR-005 first. Includes Q-124 and Q-125. **`CAPABILITY_POLICY.md` §5 says that tier R2 is "disabled entirely until H5", and only inside an approved campaign.** S07 sends test mails of tier R2 long before H5 **Owner** | Yes, with "mocks in the repository only". **The acceptance must say in words that the sandbox is the exception to §5,** and that approving each message takes the place of the campaign approval | This design | The start of S07 code |
| **Q-248** | Who may press and who may release a stop? The policy leaves "tenant stop, release by the owner" open and gives the global stop to an admin plane that does not exist **Owner, security** | Press (tenant, e-mail): owner, supervisor, security. Release: supervisor or security, with the test step-up of Q-242. Global, for now decided in the strictest simple form (section 5, no. 17): press and release only by a person with the operator command on the computer itself, never through the API, written down; if anything is unclear it stays engaged. Two people for the release from S09 on. **This is less than `CAPABILITY_POLICY.md` §6 asks for (two people) and differs from its §4 (security or platform team press the global stop).** So it needs the owner's sentence too | The stops and pressing them | Releasing a tenant or e-mail stop. Until decided such a stop can only be pressed, and a test database is made anew. **If nobody in the customer's team can release, the stop stays** (design §8); the way out is S09's, and its wider form is Q-317 |
| **Q-258** | How far does an opt-out reach (address, company, all channels), and may it ever be removed? **LEGAL, together with Q-267 of S08: one answer for both. A lawyer. Not answered by us** | No recommendation on the law. Until then the strictest form: the address for the whole customer and all channels, or a whole domain; **it cannot be removed.** S08 accepts wrong hits (Q-280), so some contacts are lost for good | All of S07 and S08 | Every real person |
| **Q-249** | Who looks after a send that stays unclear for 24 hours, and how fast? **Owner names a person or role** | The supervisor of the customer, within one working day | Everything. The monitor lists it for 30 days; the person writes what they found into the runbook | The gate row "unknown is quarantined" needs a named person or role |

## 2. Proposals to the orchestrator

"If the owner objects" is the safest state. It opens nothing.

| ID | Question | Proposal, rule for the work | If the owner objects |
|---|---|---|---|
| **Q-250** | How does a goal ask for test outreach? May `outbound_enabled` become true? (Q-126) | `outbound_enabled` stays false in contract, events and database, and keeps its meaning: no real contact. A new field `outreach`, `none` by default or `sandbox`. `sandbox` needs a target of at least one meeting | No outreach field, no S07 |
| **Q-251** | What may the model write? | No word of a message. It chooses account, template and at most two facts; code writes (§5.2). **To be decided again before a real model** | The same |
| **Q-252** | One approval for several messages? | No. One action, one person, one text, one approval. The new scope covers everything that can change (§5.3) | The same |
| **Q-253** | How long does an approval count, and what ends it? | 24 hours at most; earlier with the goal, the permission or the qualification. A new policy version, a withdrawal or a reply ends it. A pause does not, but its time runs on | 1 hour, and every pause ends it |
| **Q-254** | Does the goal go to `awaiting_approval`? (Q-140) | No. It stays `running`, the action waits. The step out of that state after a pause is still not ruled (D-28) | The same |
| **Q-255** | When may the system try again? | **Decided, section 5:** never. One action, one try. After a certain "not sent" a person may ask for a new action | The same |
| **Q-256** | How long is a send looked up? | 2, 5, 15, 60 minutes, then hourly, 24 hours in all; then a person. "Not found" counts only after the provider's delay, and it frees nobody: the person counts as perhaps written to for 30 days. Three unclear sends stop new ones for that customer | One unclear send stops new ones for that customer |
| **Q-257** | Who sends? | An own process with own queue and own login, driven by the workflow of the goal. Sending is not a tool of any agent | The same |
| **Q-259** | What does a stop stop? (S04-SEC-22) | §8. Global and tenant: model, tools, sends. E-mail: sends only. Never: settling, looking up, cancel, opt-out. A suspended customer's sends are still looked up; that D-54 allows this is our reading | The same |
| **Q-260** | How does the pretend provider work? | Inside the program, with a file outside our database as its memory. It does not notice repeated keys. It refuses a call after its latest time | The same |
| **Q-261** | What does a send cost? (roadmap: at least 1 paisa) | Nothing in S07, no reservation. Limits are numbers of messages. Money comes with the first provider that has a price, together with a reserve for look-ups | The same |
| **Q-262** | Which routes, and who sees names and texts? (Q-37) | §9. Owner and supervisor see them; security sees states and reasons | Security sees nothing |
| **Q-263** | Where do contacts come from? | From one file of invented people in the repository, loaded by a person with a command. `.example` only. Not from research, not from an agent, not from a form | The same |
| **Q-264** | Events for actions? (S05 has none for evidence) | Yes, as an aggregate of their own, IDs and codes only. `contact.opted_out` belongs to the entry in the suppression list | The same |
| **Q-265** | Is `gate-fi-s07` required for a merge? | Yes, as with D-68. Whoever has the right sets the switch on GitHub | Yes |

**Note on Q-243 and Q-253.** Where sources differ, the stricter one is proposed. Each can be loosened later by a ruling, without a change of tables.

## 3. Also touched, not decided here

| Item | State |
|---|---|
| Q-29, Q-103 (second approver for R3) | Not needed. S07 has no action of tier R3 |
| SR-152 (a held goal is not seen by a running model call) | Not S07. Before the first real AI provider |
| Follow-up messages, campaigns, "approve within scope" | No proposal. Not in S07 |
| Step-up factors and freshness | S09 |
| The global stop with two people | S09 |

## 4. New rights in the database (Q-244), proposal of 2026-12-31, v0.2.19

Three new roles with a login each: `revenueos_approver`, `revenueos_sender`, `revenueos_import`. `created_at` is written by the database only, and so are `held_at`, and `decided_at` and `settled_at` (by a trigger, after the locks). "Status" = UPDATE on `action_status` (`state`, `row_version`, `reason`, `state_at`), and only for the steps that the table in design §7.1 names for this role. "Events" = INSERT on `domain_events`, and on `outbox_events` only for the 14 columns of the envelope, as the app login has it today; **a restrictive policy on both tables allows each login only its own pairs of kind of event and kind of thing, and everybody else nothing** (design §4.4; the exact text has run on the reviewer's model only). "Locks" = UPDATE on `effect_lock`, which can hold one value only, **and only in tables to which nothing points:** `tenant_locks` (S05), `goal_locks`, `connector_locks`, `platform_lock`, `destination_gates`. **No program gets a right to change `tenants`, `connectors`, `contacts` or, except the app login as today, `goals`.** The rights on advisory locks are in 4.2a; the same form is proposed for S08 (Q-266) and S09 (Q-293).

### 4.1 Rows of the own tenant only

| Role | SELECT | INSERT, on named columns | UPDATE |
|---|---|---|---|
| `revenueos_app` | all tables of S07 of its tenant | `action_intents`, **`action_refusals`** (v0.2.9), `action_status` (state `proposed` only), `action_decisions` (phase `request` only), `approval_requests`, **`protection_settlements`, `destination_gates`** | Status: only from `proposed`, to `awaiting_approval` or `blocked`. Locks, all five tables |
| `revenueos_approver` | `goals` (state, deadline, creator, outreach), `tenants` (state), and the tables of S07 without `reconciliation_checks` | `step_up_confirmations`, `approval_decisions`, `approval_withdrawals`, `suppression_entries`, `destination_gates`, `stop_events` (**never `no`, `pressed_by` or the time;** design §4.4), `stop_releases`; events | Status, locks without `connector_locks` |
| `revenueos_sender` | `goals` and `tenants` as above, **`outbox_events`: tenant, aggregate and `quarantined_at`**, the qualification and the facts used in the text, **(v0.2.18, v0.2.19) of S05, own tenant only and by a policy of each table, for the look of rule 7a: `goal_candidates` (goal, account number, company), `goal_documents` (goal, account number, `page_host`, `identity_conflict`), `organizations` (`id`, `name_key`), `organization_identifiers` (`kind`, `organization_id`); no text of a document, no address, no register number,** the tables of S07 without `step_up_confirmations` | `action_dispatches`, `dispatch_results`, `provider_receipts`, `reconciliation_checks`, `action_decisions` (phase `pre_dispatch` only), `destination_gates`; events | Status, locks, all five tables |
| `revenueos_import` | `organizations` (S5), the three tables it writes | `contacts`, `contact_permissions`, `contact_permission_ends` | None |

**Nobody gets INSERT on `goal_locks` and `connector_locks`** (X-47). Their rows are written by the functions of two triggers, after the insert of a goal or a connector, with the rights of the owner of the tables. These two functions are new entries in the list of functions (S05 §8.6), and nobody may call them.

**No DELETE for anybody.** The full column list is written with the migration and compared with the catalogue by a test (S07-SEC-08). The test also plants rows and checks that each role *sees* them (design §4.3).

### 4.2 Tables without a tenant

| Table | Read | Write |
|---|---|---|
| `platform_stop_events` | app, approver, sender, agent, monitor: all rows | Nobody. Press and release: operator command with the migration login, on the computer itself. The first row: the migration. **With the same login the suspension command presses a tenant stop in `stop_events`,** only with the reason `tenant_suspended`; it releases none there |
| `platform_lock` | app, approver, sender: read and lock | Nobody |
| `action_steps` | app, approver, sender: all rows | Nobody. Filled by a migration |

### 4.2a Advisory locks

Proposal of the security reviewer (`s09/REVIEW3.md` §6). PostgreSQL gives all 16 functions to everybody; the operator step `lock-rights` (SR-153) takes them away.

| Login | `pg_advisory_xact_lock_shared(int, int)` | `pg_advisory_xact_lock(int, int)` |
|---|---|---|
| `revenueos_app` | Yes | Yes |
| `revenueos_approver`, `revenueos_sender` | Yes | No |
| Migration login (owner of the tables) | No | Yes |
| `revenueos_import`, `revenueos_agent`, `revenueos_monitor`, `revenueos_relay`, `revenueos_purge`, and every other login | No | No |

**The other 14 functions: nobody.** A login has the shared form exactly when it may lock a row behind a queue lock shared; one entry in the catalogue, compared by a test (N7-94). **S08 adds `revenueos_inbound` with migration 0009:** shared form only, for the tenant (S08 §5.2, Q-266).

### 4.3 Other roles

| Role | New right |
|---|---|
| `revenueos_agent` | SELECT on tenant, number, kind, scope and `releases_no` of `stop_events` for the tenant of an open run, and on `platform_stop_events`. **Nothing else: no contact, no action, no approval** |
| `revenueos_monitor` | SELECT, all tenants: IDs, state, reason and times of `action_status`, `action_dispatches`, `reconciliation_checks`; action, outcome and time of `provider_receipts`; **ID and time of opt-outs, holds, ends of permissions, withdrawals and stops, and `protection_settlements`,** to find what is not settled. No content, contact or hash |
| `revenueos_relay` | SELECT on ID, tenant and goal of `action_intents` |
| `revenueos_purge` | None |
| `revenueos_qa_inspector` | SELECT, test databases only |
| S08's roles | Not here. S08's own section must name them, **also what `revenueos_inbound` reads for the proofs of the steps:** holds and their ends, suppressions, receipts, dispatches, `action_steps`, `action_status`, and `action_intents` without `content`. **`revenueos_sender` gets named columns of three tables of S08 for the exception in D1.9 (X-48), only together with the owner's sentence on answers (Q-241); never a text** (S08 §5.2) |

### 4.3a Rights that come only with S10 (migration 0012)

Not part of migration 0008. They are listed here so that the owner sees them together with the others (design §14.1). In force only with the review of S10's pull request.

| Table | Read | Write |
|---|---|---|
| `journal_head` (no tenant): when database and outside list were last compared | **app, agent, sender, monitor** | Update: only the login of S10's journal program (auditor) |
| `database_epochs` (no tenant): which cluster this database belongs to, and after a restore the number of its platform stop | Every program, at each connection (S10 §5.1). **The approver also for the release of a tenant stop with the reason `restored`** (design §14.1 no. 3) | Migration login only |
| `recovered_touches`: whom we have perhaps written to in the time that a restore lost | sender, own tenant, **with the column `cause`** (no. 51) | Migration login, only while a restore has an open step. **Two exceptions without one:** it may end the row of a whole customer, once, with name and reason; it may add rows with the source `provider`, because they only refuse |

### 4.4 What these rights do not prevent

- Whoever takes over the **API process** can approve, because it holds both logins. It can write the confirmation of the step-up as well.
- **An approval survives the approver:** if they lose their role, it still counts for up to 24 hours. S09 must close this. Until then every owner and supervisor may withdraw any approval.
- Whoever takes over the **sender process** can hand any text to the adapter without the database. In S07 that ends in a file. Before a real provider this needs an answer.
- The app role can create an action with a misleading text. The person who approves sees exactly this text.
- A login that lacks a row policy sees nothing and gets no error. Only the test finds that.
- Who pressed "again" is what the API writes. No other row proves it.
- Whoever takes over the API, the activity worker or the sender can hold up all effects with an advisory lock, for as long as the session lives. Time limits do not help, the login can switch them off. Nothing is sent by it, and **every stop, opt-out, hold and withdrawal is stored and counts at once.** Only the word "settled" and a suspension can be delayed, until an operator ends the session. The app login can also hold up a pause; then the stop helps. Approver and sender can delay the "settled" of a pause, not the pause. The right is for a function, not for a class of locks (Q-316).
- Approver and sender write events of actions, so each of them can hold up the *rejecting* of an approval. Without an approval nothing is sent.
- The hash of an address is no anonymous value.
- The owner of the tables can switch off triggers. No running program has that login.

**Form.** As in S04-ratified §2: in force only with the owner's approving review of the pull request that carries this section. The instruction of 2026-12-30 does not replace that review.

## 5. Decided by the orchestrator after the review, 2026-12-31

Under the owner's instruction of 2026-12-30, **open to the owner's objection at the S07 gate.** Not the owner's own words. "Review" = `REVIEW_S07_S08.md`; the answers to all findings are in Appendix A of the design.

| # | Belongs to | Rule for the work | Review |
|---|---|---|---|
| 1 | Q-255 | One action, one try. No second and third attempt | §5 |
| 2 | Q-255 | No "again" after an action that was ever `unknown`. The person counts as perhaps written to, for the 30 days of rule 8 | F-05 |
| 3 | Q-249 | No table and no route for findings about unclear sends | §5 |
| 4 | Q-258 | Suppression by domain stays, as the stricter form, until the owner has ruled on the contact policy | §5 |
| 5 | Q-255, Q-260 | A latest time travels with each call. The database refuses a second first message to one person (D1.9). Receipts count in rule 8. The clock runs on while the machine sleeps | F-05 |
| 6 | Q-257 | One table of steps with login and proof for each, in S07, used by S08 | F-08, F-09 |
| 7 | Q-260 | A receipt has a closed `outcome` | F-07 |
| 8 | Q-263, Q-264 | The columns for each kind of action are fixed now, so that migration 0009 only adds | F-16 |
| 9 | Q-242 | The confirmation of the test step-up is a row that D2 checks. **Whether a test step-up is allowed at all stays open for the owner** | F-17 |
| 10 | Q-243 | Every owner and supervisor may withdraw any approval | F-17 |
| 11 | Q-242, Q-247, Q-248, Q-258 | The conflicts with `CAPABILITY_POLICY.md` §5 and §6 and with ADR-011 are listed (design §16.1). **None of them is decided.** Q-258 is marked as legal, like Q-267 | F-10 |
| 12 | Q-253 | A reply ends every approval given before it, by a rule of the database (D1.5) | G-01 |
| 13 | Q-259 | A release names the stop it ends. A stop counts until a release names it | G-02 |
| 14 | Q-256 | The sender may write `delivered`. No step to `provider_rejected` if a receipt other than `rejected` is there; such an action reaches a person | G-03 |
| 15 | Q-241 | **Sends by calendar and answers have no permission and stay closed until the owner's sentence.** Not decided in the owner's place | G-08 |
| 16 | Q-242, Q-248 | The confirmation of a release counts once and only for the stops that it names (wider since no. 23). **Whether a test step-up is allowed at all stays open** (no. 9) | – |
| 17 | Q-248 | **Until the owner decides:** a platform stop is released only by an operator's command on the computer itself, never through the API, and it stays engaged if anything is unclear. No visible row counts as engaged; the migration writes a first row "not engaged". **This is less than `CAPABILITY_POLICY.md` §6 asks for** (step-up and two people) | G-08 |
| 18 | Q-257 | Missing gate rows are made in the order of their hash | – |
| 19 | – | One common lock list for S04 to S09. S07 points to it; package E0 writes it into the repository as a row of an ADR | – |
| 20 | Q-257 | The send takes the goal `FOR NO KEY UPDATE`, so a pause gets through | H-01 |
| 21 | Q-259 | One shared advisory lock directly in front of every row that effects share, taken in one function, with a CI check. Stops commit first; their second half takes it exclusive | H-06 |
| 22 | Q-263 | The import works in a fixed order: contacts, gates, permissions | H-07 |
| 23 | Q-242, Q-248 | One confirmation may cover a list of stops that the person has seen; still one release row per stop. **Whether a test step-up is allowed at all stays open** (no. 9) | H-08 |
| 24 | Q-259 | The database itself takes the goal before a send (D1), without waiting. If it cannot, the sender stores nothing and tries again later; no finding | `s09/REVIEW3.md` §6 |
| 25 | Q-242, Q-248 | All release rows stand in one transaction with their list, checked by the database. Stops pressed by a person are shown apart | the same |
| 26 | Q-259 | A suspension presses the tenant stop first. The stop stays when the suspension is lifted; lifting never starts sends. Each stop is released by name, by a person of the tenant | the same |
| 27 | Q-248 | If nobody in the tenant can release, the stop stays. No way around the confirmation. S09 may enter a supervisor only if there is no active one; "replace" is only a proposal (Q-317) | the same |
| 28 | Q-244 | R1: lock columns stand only in tables to which nothing points; address gates are named only by their hash; no program has a strong right on a table to which a protecting table points; only the app login may update `goals`. CI checks it | Reviewer's answer on locks, SR-154 |
| 29 | Q-259 | R2: opt-out, hold, end of a permission, withdrawal and stop always have two halves: stored first without waiting, then settled. A worker repeats the second half until it is done | the same |
| 30 | Q-259 | R3: a trigger lets every change of a customer's state wait for the running effects. Built in S05 | the same |
| 31 | – | What the person is told: "Opt-out recorded at T. No new message to this address is started from now on. A message already being sent at T may still go out; not yet settled.", then "Settled at T2"; "held up" after some seconds, with a finding. **How fast an opt-out must work in law stays with the owner and a lawyer (Q-245)** | the same |
| 32 | Q-259 | Every refusal of an effect means no, also one with an unknown reason. Corrected at the start of S05 | P-02, SR-156 |
| 33 | Q-244, Q-259 | The number of a stop comes from the database and no program may name it. `pressed_by` belongs to the unique key of the cause. Rights to insert only on named columns | V-01 |
| 34 | Q-244, Q-264 | The database checks who may write which event, by pairs of kind of event and kind of thing; everybody else nothing. New logins may insert into the outbox only the 14 columns of the envelope. *The exact text has not run yet* | V-02 |
| 35 | Q-259 | An approval takes the goal's lock row as strongly as a send, and waiting for it is ended by a limit on the whole statement | V-03 |
| 36 | Q-259 | Until it is settled the screen says "Paused. We are still checking what had already started." The number comes only after that | V-05 |
| 37 | Q-259 | The table of who can delay "settled" as the reviewer measured it | V-09 |
| 38 | Q-264 | The step to `delivered` has an event of its own | V-10 |
| 39 | Q-259 | 30 seconds until "held up". A value, not a safety limit. **How fast an opt-out must work in law stays with the owner and a lawyer (Q-245)** | §8.6 no. 1 |
| 40 | Q-259 | `goal_locks`, the pause in two halves, one table and only the app login for all second halves | §8.6 no. 2 to 4 |
| 41 | Q-253, Q-258 | A hold counts by the time it was settled; the source of a suppression is tied to the login | §8.6 no. 5 |
| 42 | Q-259 | The route for the actions of a goal passes the goal's lock row once, directly after the pause, with a limit of 1 second. Every later look reads without a lock | X-07 |
| 43 | – | The planted fault of N7-108 stays while the strong lock on the goal is there; S08's step replaces it | X-13 |
| 44 | Q-259 | An approval that waits longer than 5 seconds is not stored and says "not stored, please try again". "Cancelled." and "Stopped." are the first words for these two acts | – |
| 45 | Q-244, Q-263 | If the person is suppressed or erased when an action would be made, no intent and no content is stored. What stays is the code and the contact's ID. `contact_erased` is a normal result, without a retry. An action that existed before the opt-out becomes `blocked` | Question of S09 |
| 46 | Q-244, Q-263 | The same for a permission that was withdrawn. The other refusals keep the blocked action | §13.5 |
| 47 | Q-259 | `action_refusals.contact_id` has no foreign key; the row names the model call and has unique keys. An effect that holds the goal waits at most 1 second for the action, the thread and the contact. The words for "none" are "We know of no message that is still on its way." | X-15, X-17 to X-19 |
| 48 | Q-248 | A tenant stop with the reason `restored` can be released only when the restore is over: the epoch row fits, and the platform stop that this restore pressed has been released. The database does not read `restore_steps` for it. A look that fails refuses | §15, and section 8 of the security reviewer's report of 2026-12-31 |
| 49 | Q-259 | S07 builds the limit of 1 second for the actions and for the key to the contact, S08 for the thread | X-23 |
| 50 | Q-244 | The lock rows of goals and connectors are written with the rights of the owner of the tables; no login gets an INSERT for it | X-47 |
| 51 | Q-333 (S10) | After a restore, a row that closes a whole tenant ends by time (30 days) only if its cause is `sends_unknown`. With every other cause it ends when the gap has been closed, or by a named decision of the owner with name, date and the range that nobody could look at | Told by the author of S10, after X-58 |
| 52 | Q-333 (S10) | If a file of the outside list is found when a restore is over, everything in it that only refuses or protects is carried out at once. What destroys, releases, counts or sends is only named, and a person does it. If a person has done something later on the same object, that act stays | F10-9 of the security reviewer; S10 v0.17 |
| 53 | Q-333 (S10) | A platform stop from a found file counts too, unless somebody has pressed or released the platform stop after the restore. A hold whose reply a person has already answered, also during the last step of the restore, is only named | Told by the author of S10; S10 v0.18 |
| 54 | Q-333 (S10) | **Replaces the first sentence of no. 53 and widens the second.** Every stop from a found file counts, for a connector, a customer or the whole platform; nothing that somebody did after the restore keeps it from counting. The price is one more release by a person, for the platform a pause for all customers until then. The same entry counts only once, also after its release. A suspension stays out only if it was lifted since; the release of a stop does not count for it. A hold is only named if the reply is here with its own hold for the same address, or if a person has answered its question about opting out | X-85 to X-87 of the reviewer (`s10/REVIEW_S10.md` §32); S10 v0.19 |
| 55 | Q-333 (S10) | A stop that is not stored again, because the same cause has already made one, is reported as "already recorded", with the state of that stop: in force, or released by whom and when. Never as "stopped". And a test holds the full list of the unique keys on stops | S7-1 and S7-2 of the security reviewer |
| 56 | Q-252, Q-257 | Before an action is made and again before it is sent, code asks once more whether the company can be told from every other one. If not, nothing is sent and a person is asked | The security reviewer on S05's package B6 |

**Not decided:** two additions of the author, read and confirmed by the reviewer in v0.2.3 (design `a47a9c44…`, this record `a64297fe…`; `s10/REVIEW_S10.md` §5): a tenant's stops can be released only while the tenant is active; the suspension writes a new stop if its own was released in between (design §8). The seam with S10 is agreed only between the authors (design §14.1). The reviewer has also read v0.2.5 (design `bd07f90a…`, this record `ae3e6bb5…`; `s10/REVIEW_S10.md` §7). It has also read v0.2.6 (design `fb1c330c…`, this record `76a26289…`; `s10/REVIEW_S10.md` §8) and said yes with conditions, which are in v0.2.7. It has read v0.2.9 (design `df120e2d…`, this record `fa5be4cd…`; §13) for the changed lines and said yes with X-15 as the condition, which is in v0.2.10. What changed after that nobody has read yet (Appendix J of the design; here the version, no. 46, no. 47 and this paragraph). **Everything that rests on the order of the locks stays open** until the reviewer's clean run of all pairs. **Additions of the author, not decided:** the one look is asked for by the screen that pressed, at most 60 seconds after the act; a later look says "at least" and never "settled", because no row is stored for a pause (design §7.6); the code `permission_withdrawn` (design §6). **The rights in section 4 stay a proposal for the owner** (Q-244).

---

## Part E. Contact policy: DRAFT, NOT DECIDED, the owner's

> **Not in force. Nobody has approved this text.** It is a starting point so that the owner has something to change. It covers **only the test with invented people**. It is no legal advice, and it does not say whether contacting a real person would be lawful. The numbers are guesses for a test, not derived from any rule.

**Contact policy for the sandbox, version 0.1**

1. **Purpose.** We test whether the product keeps to rules when it writes to people. All people, companies and addresses are invented. No message leaves this computer.
2. **Who may be written to.** Only a person in our contact list, with a permission for e-mail and for the purpose "first business contact" that is valid at that moment. If anything is missing or unclear, the answer is no.
3. **Whose company.** Only a company that this goal has qualified and whose facts have not expired.
4. **Which jobs, in this order.** Head of operations, head of IT, managing director. *[owner: change]*
5. **Which countries.** India only. *[owner; for real people: lawyer]*
6. **Who is never written to.** Anyone who has said no, in any words, to anyone of us; anyone at a domain that has said no; private addresses; anyone who may be a minor.
7. **How often.** One message per person. No reminder. No second message within 30 days, also not for another goal. *[owner: change]*
   - **Question from S08, not answered here:** may we answer a person who has replied? S08 needs one offer, one invitation and the cancellation of that invitation within these 30 days, after a person has checked that the reply is no opt-out. Without a sentence of the owner the database refuses all three.
   - **And what counts as the permission for them?** No. 2 speaks only of e-mail and the first contact. Until the owner says so, the first permission does not cover them. *[owner; for real people: lawyer]*
8. **How many.** At most 10 per goal and 20 per customer and day. *[owner: change]*
9. **When.** Monday to Friday, 10:00 to 17:00, in the customer's time zone. *[owner: change]*
10. **What a message says.** Who writes and for whom, why this company, at most two facts we can prove, how to say no. No invented reference, no price, no promise, no pressure, no pretence of an earlier contact. In the test also: "This is a test message."
11. **Who approves.** A person sees each message as it will be sent, and approves it alone. Not the person who started the goal, and not the one who chose this message. The approval ends after 24 hours.
12. **When somebody says no.** It counts at once, for everything, and before every approval. Nobody can take it back in this version.
13. **If we do not know whether a message went out.** We do not send it again. We look it up, and after 24 hours a named person takes over: *[owner: name or role]*. We treat the person as written to for 30 days.
14. **Who may stop everything.** Owner, supervisor and security, at any time, without giving a reason.
15. **Changes.** Only by a new version, signed by the owner. Open approvals of the old version end.

**Left out on purpose, for a lawyer before any real person:** the legal ground, what counts as consent and how it is proved, what a first message must tell the person, how long data stays, rules for calls and SMS, people outside India (Q-245, Q-246).

Signed by the owner: *[empty]*   Date: *[empty]*
