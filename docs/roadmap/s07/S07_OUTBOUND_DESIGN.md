# Revenue OS: S07 design, outbound sandbox and policy (draft v0.2.19)

| Field | Value |
|---|---|
| Date | 2026-12-31 (UTC). v0.2 takes in the independent review of v0.1 (`REVIEW_S07_S08.md`). v0.2.1 takes in the second look (`REVIEW2_S07_S08.md`, G-01 to G-03 and the S07 parts of G-07 and G-08). v0.2.2 takes in the last reading (`s09/REVIEW3.md`: H-01 and the S07 parts of H-06 to H-08). v0.2.3 takes in the reviewer's list of rights and details (`s09/REVIEW3.md` §6) and the seam with S10. v0.2.4 takes in the points on S07 from `s10/REVIEW_S10.md`. v0.2.5 changes only §14.1, to fit S10 v0.2. v0.2.6 takes in the reviewer's rules on locks (nobody can hold up an act that protects) and the points on S10 v0.2. v0.2.7 takes in the joint review of S07 to S10 (`s10/REVIEW_S10.md` §8). v0.2.8 takes in what was decided about it (X-07, X-13). v0.2.9 stores nothing about a person who has opted out when an action would be made for them. v0.2.10 takes in the reviewer's answer to v0.2.9 (§13). v0.2.11 takes in its small points on v0.2.10 (§14) and one point of S10. v0.2.12 says who writes the lock rows and what D1.9 may read for an answer (§20). v0.2.13 takes in one small point on v0.2.12 (§22), the end of a row for a whole tenant after a restore, and one open question of S10 (Q-344). v0.2.14 says what the restore command may still write when the restore is over (S10 v0.17, §29 and §30). v0.2.15 takes in two answers of S10 v0.18 on that. v0.2.16 takes in the reviewer's four points on it (§32). v0.2.17 takes in two small notes of the security reviewer. v0.2.18 asks again before a send which company it is. v0.2.19 takes in the reviewer's four conditions on that look. Appendices A to R answer each finding. The older versions stay beside it |
| Status | **Draft.** The reviewer has read v0.2.6 at the hash `fb1c330c…` (decision record `76a26289…`) and said yes to it with conditions (`s10/REVIEW_S10.md` §8, first version, hash `1abd9746…`): V-01, V-02 and V-03 had to go into the text before the tables are built, V-05 is one sentence. They are in now. It has read v0.2.9 (`df120e2d…`, record `fa5be4cd…`) for the lines changed since then and said yes with one condition, X-15 (its §13); that is in now. It has read v0.2.10 (`cac9dd64…`, record `61f9d300…`) and said yes without a condition (its §14). It has read v0.2.15 (`09f588d3…`, record `c37668e9…`) for the lines changed since v0.2.13 and said yes with one condition, X-85, and three small points (its §32); they are in now. The security reviewer has read v0.2.16 (`c2c0deb6…`, record `89d2420d…`) for the lines changed since v0.2.13 and said yes, with two small notes. They are in now (Appendix Q); by decision of the orchestrator nobody has to read these lines again. It has read v0.2.11 (`c8c696c2…`) for its changed lines and said yes (its §21.5), and v0.2.12 (`f3fe5791…`) and said yes without a condition (its §22). It has read v0.2.13 (`ee9d8af3…`, record `91ab78c3…`) for its changed lines and said yes without a condition (its §25). **Everything that rests on the order of the locks stays open** until the reviewer's clean run of all pairs of paths, now 1,653 (marked W, §19). Building starts only once the stages before are signed. After this version the text stands still. Some points were decided by the orchestrator on 2026-12-31 (`S07_DECISIONS.md`, section 5). Everything else is a proposal or open for a person. Questions Q-241 to Q-265 and Q-316 are in that file |
| Checked against | Branch `claude/loving-feynman-dqvv4d`, commit `4007ba7` |
| Order | Code only after the signed gates of S04, S05 and S06 (both halves, Q-238) and after the owner's written contact policy (blueprint §16.2). **The S04 gate is still open:** `docs/evidence/S04_GATE.md` says "Nothing here is signed". So the S04 code used here is reviewed and tested, but not signed |
| Neighbour | S08 (replies, webhooks, calendar). The seam in §14 is agreed between the two authors, last on v0.2.6 of this design and v0.3 of S08, and decided by nobody else. The seam with S10 (restore) is §14.1 |

Marks: **(C)** read in the code of `4007ba7`. **(S5)**, **(S6)**, **(S8)** holds only if that stage is built as designed. **(U)** not tried out, must be proven while building. **(T)** tried by the reviewer on a throwaway PostgreSQL 17.12 with small model tables, not the real ones. **The author ran nothing for this design.**

---

## 1. Goal, and what is not in S07

### 1.1 Goal

Blueprint §16.2: "contact and consent data, suppression, draft and approval, email sandbox, action intents, reconciliation". Exit: **no unauthorized or duplicate test send; unknown is quarantined.**

After S07 the product can write a test e-mail to an invented person, show it to a human, and after that human's approval hand it at most once to a pretend mail provider inside this repository. If it does not know whether the provider took the mail, it says so, holds the mail and looks it up.

### 1.2 Fixed limits

1. The provider is a local fake in the repository. No socket, no provider code, no SDK, no key, no switch that could connect a real one.
2. Every address ends in `.example`. The contract, the database and the fake each refuse any other.
3. Invented contacts only.
4. Suppression and missing consent win over every approval, always.
5. An agent never approves, never sends and never sees an address.
6. A send whose result is unknown is never repeated by itself.
7. An approval counts for one exact text, one recipient, one policy version, until one time.

### 1.3 Not in S07

| Not in S07 | Where |
|---|---|
| Replies, opt-out by mail, webhooks, calendar, and with them the receipts that lead to `delivered` (the step itself is there, §7.1) | S08 |
| Follow-up messages, sequences, campaigns, "approve within scope" | Needs a ruling later. S07 sends **one first message per person** |
| Real sign-in, real step-up, admin plane, deletion on request (WF-12) | S09 |
| A real provider or a provider's test account | Not before S10, own authorization (Q-124) |
| A verified meeting, `completed` for a goal with outreach | S08 |
| Free text written by a model in a message | Q-251, decide again before a real model |

---

## 2. The design in short

```
person starts a goal with outreach = "sandbox"                               (outbound_enabled stays false)
   |
   v   S05: research, qualification
engagement agent: read_outreach_brief -> facts of 2 qualified accounts, no contact data
   |              answer "drafts": account, template, 1 or 2 fact numbers     no free text, no name, no address
   v
use_run (code)    chooses the contact, renders the text, stores the action    proposed
   |              first policy decision                                       -> blocked, or awaiting_approval
   v
approval card     shows the stored bytes. A human decides, with step-up       -> authorized, or blocked
   |
   v   own process, own queue, own database role
sender       T1   locks; second policy decision; the database checks again
   |              INSERT action_dispatches (one per action), COMMIT           -> dispatching   "has started"
   |        call  the fake provider, outside any transaction, one try, with a latest time
   |         T2   INSERT the answer and the receipt, COMMIT                   -> provider_accepted | provider_rejected
   |
   +-- no clear answer -> unknown -> look up, never send again -> provider_accepted | provider_rejected | requires_human
```

**Five ideas carry it:**

1. **Write first, then send.** The row "I am going to send" is committed before the call. If we crash, we know that something may have gone out.
2. **The database is the last guard.** It refuses the row of idea 1 unless approval, consent, suppression, stops and goal are right at that moment. A fault in our Python code alone cannot get past that.
3. **Separate database logins, and one table of steps** that says who may move an action from where to where, and with which proof (§7.1).
4. **"Unknown" is a result.** It is never turned into "try again".
5. **The person sees the bytes that are sent.** The card is made from the stored message, not from a summary.

---

## 3. What S04, S05 and S06 give

### 3.1 S04, checked in the code (C)

| What | Where | Use in S07 |
|---|---|---|
| Two decisions per tool call, both on record, `request` and `pre_dispatch` | `policy/gateway.py`, `policy_decisions` | The same two moments for an action, in an own table (§6) |
| Only tier R0 is allowed, in both decisions | `policy/decision.py:111`, `:141` | **Stays.** Sending is not a tool, so no agent ever gets a tool above R0 |
| `approval.decide`, `outbound.send`, `killswitch.*`, `goal.command` can never be given to an agent | `policy/release.py`, `ALWAYS_DENIED` | Stays |
| Locks before every effect: goal, then tenant (shared) | `persistence/effect_guard.py` | Gets the platform's row with its queue lock (D0) and one check more, the stops (§8). **SR-156 must be in the code before that: every refusal means no** (§8). The sender needs a guard of its own: this one locks the goal exclusively and reads columns that the sender may not (§7.3) |
| Reserve, commit, call, settle; an open call ends by database time | `orchestrator/activities.py`, `agents/call_model.py` | The pattern for the send |
| The model call asks the database every 5 s whether it may go on | `call_model.py`, `_RUN_SQL` | The stops are added to that question |
| Money is settled also for a closed goal or a suspended tenant; the workflow stays open for it | `goal_workflow.py:139`, `activities.py:495` | Looking up a send works the same way |
| An answer is used once, by an operation key | `activities.py`, `_use_up` | "Draft answer used" is one more use |
| Goal state `awaiting_approval` exists in the table of states; **no code writes it** | `contracts/lifecycle.py` | Not written in S07 either (Q-254) |

### 3.2 Things in the code that S07 must change

| Found (C) | Consequence |
|---|---|
| **The scope hash of an approval covers less than its description says.** The text at the top of `approvals.py` (from line 3) says that a change of policy, risk or expiry gives a different hash. `approval_scope_hash` covers only recipients, channel and message hashes. The two lists are also not tied together: nothing says which text goes to whom | New `ApprovalScopeV2` (§5.3). V1 is used by no code, so nothing breaks |
| Events know only goals: `EVENT_AGGREGATE_TYPES` is "goal" for all types and `payload.goal_id` must equal `aggregate_id` (`events.py:299-336`); the relay looks the ID up in `goals` (`workers/dispatcher.py:187`) and uses it as the goal of the workflow (`consumer.py:150`) | §9 |
| `goals.outbound_enabled` is false by contract and by CHECK in migration 0001 | Not touched (Q-250) |
| `workers/dispatcher.py` is the name of the relay's inner part | The new process is called **sender**, to avoid two dispatchers |
| The API and the activity worker use the same role `revenueos_app` | An approval written with that role would prove nothing. Own role (§4.4) |

### 3.3 What S04 deferred to S07

| ID | Text | Answer |
|---|---|---|
| **S04-SEC-22** | Global, tenant and connector stops for model and tool calls | §8 |
| **S03-SEC-64** | Cancelling of external operations in progress | §7.6: what has not started is stopped, what has started is shown honestly and looked up. It cannot be called back |
| SR-152 (S04 note) | `call_model` does not look for a held goal | Not S07's task. It must be closed before the first real AI provider |

### 3.4 S05 and S06, from their designs only

- (S5) `qualification_decisions` with `qualified` and `valid_until`; `evidence_items`; plan rules (one tool per task, three calls, two accounts per read, two reads per task); `packages/integrations`; contract 0.7.0, migration 0006, `release@0.2.0`. A goal with a target of 0 meetings ends as soon as enough accounts are qualified.
- (S5) **No contact data at all.** A document with an address or telephone number is refused as a whole. So S07 cannot get contacts from research, and should not.
- (S6) Test persons without a password, a server session, a synthetic token per request; one approval card component on fixtures, not in the built app; read routes for goals. S06 names what `ApprovalRequestV1` lacks: why, evidence, cost, whether it can be undone, who proposed it. §5.4 adds these.
- (S6) S06b takes migration 0007 and contract 0.9.0. S07 plans **0008 and 0.10.0**. The later merge takes the next free number.

---

## 4. Data: migration 0008 (U)

House rules as before: `tenant_id` first in every key and foreign key, ENABLE and FORCE row security, one granting policy per role, UUIDv7 from the app, `created_at` only by default of the database, insert-only unless said otherwise.

**(W)** marks what the reviewer still has to run.

### 4.1 Tables

`tenant_id` is the first column of every primary key, unique rule, foreign key and index, except in the three tables marked *no tenant*.

| Table | Key after `tenant_id` | Content and rules |
|---|---|---|
| `contacts` | `id` | `organization_id` (S5; **`NOT NULL`,** so an account without a company, S05 §8.1, can have no contact), `display_name` (1 to 80 bytes), `job_code` (closed list), `jurisdiction` (closed list), `address`, `destination_hash`, `domain_hash`, `source_ref` (register and version), `created_by`. CHECK on `address`: lower-case ASCII, no `+`, ends in `.example`. UNIQUE `destination_hash`: one address, one person. Never changed: a new address is a new contact |
| `contact_permissions` | `id` | `contact_id`, `channel`, `purpose`, `basis`, `evidence_ref`, `valid_from`, `expires_at` (must be set). **CHECK `basis = 'synthetic_test'`.** Real codes need a lawyer and a new migration (Q-245). **CHECK `channel = 'email'` and `purpose = 'first_message'`: there is no permission for the calendar or for an answer** (D1.6, Q-241) |
| `contact_permission_ends` | `permission_id` | Withdrawn: when, by whom, reason code. A row here ends the permission for good |
| `destination_gates` | `destination_hash` | One row per address and one per domain, `kind`, `effect_lock`. The row that a send locks, and the second half of an opt-out (D6). Holds no address. **No table points to it, others name it only by the hash** |
| `protection_settlements` | `kind, act_id` | The second half of an act that protects: `kind` (`suppression`, `hold`, `permission_end`, `withdrawal`, `stop`; S09 adds its own), the ID of the act, `settled_at` (set by the trigger D6). Insert only, only by the app login. **No row = not settled yet** |
| `goal_locks`, `connector_locks` | `goal_id`; `connector_id` | Only `effect_lock`. **A trigger after the insert into `goals` or `connectors` writes the row, and its function runs with the rights of the owner of the tables** (X-47): the app login makes goals and has no `INSERT` here; nobody has. With the rights of the login no goal could be made any more. The function has the form of S05 §8.6: fixed `search_path`, every table with its schema, `EXECUTE` taken from everybody, and it stands in the list of functions. The row rules bind the owner too, so it writes only for the tenant that is set. For goals that exist the migration makes the rows, as S05 §8.6 does for tenants. **No foreign key points to them and they have none.** A missing row refuses |
| `suppression_entries` | `id` | `destination_hash`, `kind` (`email_address`, `email_domain`), `reason` (`opted_out`, `objection`, `complaint`, `hard_bounce`, `person_decided`), `source`, `source_ref`, `created_by`. **Which `source` a login may write is fixed by `session_user`** (approver: `person`; S08's ingress: its own), because a key that two logins can write is a hidden lock: one could leave its insert open and hold up the other's opt-out. `source_ref` is text and no foreign key. A later stage that brings a source of its own may add a CHECK on the form for this source (S10 does). **Two words come with S10's migration 0012, each for one login only:** `restored` for the migration login, with epoch and number of the first entry as `source_ref` (§14.1 no. 6); `fetched` for S08's ingress, only for an opt-out from a message that is not stored, with the ID of the request, a full stop and the event ID (S10 §6.3). UNIQUE `(source, source_ref, destination_hash)`. **There is no way to remove an entry in S07** (Q-258, legal) |
| `destination_holds`, `destination_hold_ends` | `id`; `hold_id` | For S08: a reply has come and nobody has settled yet what it means. `destination_hash` of an address or a domain, `kind`, `source_ref`, **`held_at`: set by the trigger, never by the caller, and only for showing. What counts against an approval is `settled_at` (D1.5)**. UNIQUE `(destination_hash, source_ref)`. S07 builds table and check; no S07 role may insert |
| `connectors` | `id` | `channel`, `adapter`, **CHECK `environment = 'sandbox'`**. No program may update it. UNIQUE `channel`: one per tenant and channel. Made by the seed. Which adapter fits which channel: §4.5 |
| `action_intents` | `id` = `action_id` | What is to be done, for whom, with which content. Columns: §4.5. `operation_key` UNIQUE, `(id, kind)` UNIQUE as a target for S08. **No role may update it** |
| `action_refusals` | `id` | An action that was not made, because the person is suppressed or erased or has withdrawn the permission (§6). `goal_id` (foreign key), `contact_id`, `origin` (`draft`, `again`), `code` (`opted_out`, `permission_withdrawn`, `contact_erased`), `refused_at` by the database. For a draft: `phase` and `run_no` of the model call (it has no ID of its own, S04) and `candidate_no`, UNIQUE `(goal_id, phase, run_no, candidate_no)`. For `again`: `again_of` and `request_id`, UNIQUE `(again_of, request_id)`. A CHECK wants exactly one of the two groups. **`contact_id` has no foreign key, on purpose** (X-15): with one, a refused draft would wait for S09's clean-up of this contact while it holds the goal, and a pause came through after 4.60 s instead of 0.00 s (T). The code takes the ID from the draft, and contacts are never deleted. `again_of` and `request_id` have none either. **No name, address, hash or text.** Insert only, only by the app login |
| `action_status` | `action_id` | `state`, `row_version`, `reason`, `state_at`. The only table of S07 with a real UPDATE, on these four columns. The trigger D4 allows only the steps of §7.1 |
| `action_steps` (*no tenant*) | `from_state, to_state, writer` | The table of §7.1 as data, with the code of the proof. Filled by the migration, read only for every role. S08 adds rows |
| `action_decisions` | `action_id, no` | Phase `request` or `pre_dispatch`, allow, deny or wait, reason, actor, on behalf of whom, policy version, `approval_id`, scope hash. A repeated "wait" with the same reason is not written again |
| `approval_requests` | `id` | `action_id` (UNIQUE: one request per action), `scope_hash`, `policy_version`, `tier`, `requested_at`, `expires_at`, `requires_step_up = true` |
| `step_up_confirmations` | `id` | What a person confirmed once more: `purpose` (`approve`, `release_stop`, `resume_goal`), `subject_id` (the approval or the goal; empty for `release_stop`), `scope_hash` (for `approve`; for `release_stop` the hash of the list of stops), person, `session_ref`, `assurance = 'test_step_up'`, `created_at`. Insert only |
| `approval_decisions` | `approval_id` | **One row per request, so one decision.** `approve` or `reject`, `scope_hash` as the person's screen sent it, person, role, `session_ref`, reason, `confirmation_id` (UNIQUE: **one use**; NULL only for `reject`), **`decided_at`: set by the trigger after the locks on the gates, never by the caller**. Rules: D2 |
| `approval_withdrawals` | `approval_id` | A person takes an approval back |
| `action_dispatches` | **`action_id`** | `approval_id`, `operation_key`, `message_ref`, `connector_id`, `destination_hash`, `goal_id`, `policy_version`, adapter and version, `deadline_at`, `checked_at` (set by D1 after its last lock). **The goal is proved by a foreign key `(action_id, goal_id)` to `action_intents`, not to `goals`** (D0). **This row is the start of a send. One per action, for ever** |
| `dispatch_results` | `action_id` | Only what the direct answer said for certain: `accepted`, `rejected`, `not_sent`; error class. No row = nothing certain |
| `provider_receipts` | `id` | `action_id` (foreign key to `action_dispatches`: no receipt without a start), provider, `provider_object_id`, **`outcome`** (`accepted`, `rejected`, `delivered`, `bounced`, `cancelled`), `source` (`sync_response`, `receipt_query`, `webhook`), `source_ref`, receipt hash, `environment = 'sandbox'`. UNIQUE `(provider, provider_object_id, source, source_ref)`. UNIQUE `(id, action_id, provider, provider_object_id, outcome)` as a target for S08 |
| `reconciliation_checks` | `action_id, check_no` | `accepted`, `not_applied`, `still_unclear`, `cannot_look_up`; `next_at` |
| `stop_events` | `no` | **`no` is `bigint GENERATED ALWAYS AS IDENTITY`, and no login of a program may insert it (§4.4).** Both are needed: with "highest number plus one", with a sequence as a default, and with an identity column alone, one login could name the next number, leave its insert open and hold up every other stop of the tenant (V-01, T). `kind` (`press`, `release`), `scope` (`tenant`, `connector`), connector, actor, reason, `source_ref` (what caused it, if code pressed), **`pressed_by`** (`person`, `code`, `operator`; set by the trigger from **`session_user`**, never by the caller: approver = `person`, S08's ingress = `code`, migration login = `operator`, any other login is refused. Not from `current_user`: in a function that runs with its owner's rights that would always be the owner). **UNIQUE `(pressed_by, source_ref, connector_id)`:** the same cause is one stop, and without `pressed_by` one login could take the key of another (V-01, T). `source_ref` is empty for a person, so persons never clash. **A stop of the whole tenant has no connector, and PostgreSQL takes two empty values as different, so this key does not see two such stops with the same cause.** For them a second key stands beside it, only for rows without a connector: UNIQUE `(pressed_by, source_ref)` (v0.2.14, mine, U). Only for a release, and then both must be set: **`releases_no`** (foreign key to the stop it ends, UNIQUE) and **`release_id`** (foreign key to `stop_releases`). One row per stop. **A stop counts as long as no release names it.** `no` is only a name and says nothing about the order (G-02) |
| `stop_releases` | `id` | One act of releasing (H-08): person, `session_ref`, reason, `stop_nos` (the sorted list of the stops that the person has seen, 1 to 200), its hash, `confirmation_id` (UNIQUE: **one use**). **All its release rows stand in the same transaction** (D5) |
| `platform_stop_events` (*no tenant*) | `no` | `kind` (`installed`, `press`, `release`), `releases_no` as above, name of the person, reason. **No `confirmation_id`:** a confirmation belongs to a tenant and a session, and the operator has neither (§8). The migration writes one first row `installed`, which stops nothing. **Whoever sees no row at all takes the platform as stopped.** **A table of its own:** under the usual tenant rule a row without a tenant is invisible, without any error, and sends would go on (T). Every login that asks for stops may read all of it |
| `platform_lock` (*no tenant*) | one row | Only `effect_lock`, to know when running effects are over (§8) |

Changes to old tables: `goals` gets `outreach text NOT NULL DEFAULT 'none' CHECK (outreach IN ('none','sandbox'))`. `tenants.effect_lock` is gone since S05 (`tenant_locks`, S05 §8.6). CHECK lists for the new agent, tool, answer, event types and reasons.

`destination_hash` is SHA-256 over tenant, kind and normalised address, so two tenants cannot compare their lists. **It is not anonymous:** whoever has the hash and can guess the address can confirm it. It counts as personal data.

### 4.2 Amounts and limits

No money moves for a send in S07 (Q-261). Numbers that limit sends stand in the contact policy file, not in the code: per goal, per tenant and day, per person and 30 days (draft values in `S07_DECISIONS.md`, part E).

### 4.3 Rules in the database

These are triggers. They run with the rights of the login that writes. Both sides are covered: the one that sends, and the one that stops it.

**D0. For all of them:**

- They refuse unless the transaction runs as `read committed`. Under `repeatable read` or `serializable` the read after the lock uses the old picture, and a send passed after a committed opt-out (T). The client chooses this setting, so the database has to check it.
- Whoever needs gates takes them **one by one, sorted by hash: make the row if it is missing, lock it, then the next one.** Making a row is a hidden lock: an insert waits for another one with the same key. So the order must hold for making too, and every path must do it the same way. If one path made all rows and then locked them, and another did both for each, they could wait for each other (by thought, U). They **count the lock rows they got** and refuse if one is missing. A `SELECT … FOR UPDATE` that finds nothing locks nothing and says nothing (T).
- Locks on gates, connector, tenant and platform are `FOR NO KEY UPDATE` or `FOR SHARE`, never `FOR UPDATE`, except where somebody waits for the end of all effects (D6, §8). **They stand on tables to which nothing points:** `tenant_locks`, `goal_locks`, `connector_locks`, `platform_lock`, `destination_gates` (R1). A lock on `tenants` or `connectors` themselves could hold up every insert that points there, for example an opt-out (T). What the lock protects is read afterwards, in a statement of its own.
- **Only the app login may update `goals`,** so only it can hold up the first half of a pause. This is true only together with the policy on the event tables (§4.4, V-02): a pause also writes the goal's next event, and whoever may insert that key can hold it up. Approver and sender lock `goal_locks`; S08's inbound login locks neither table, it only has a foreign key to `goals`. **And no table into which sender or approver inserts points to `goals`:** such an insert would lock the goal late, against the order, and could end in a deadlock with an effect of the app login (found by the author of S08, U). The goal is proved through `action_intents`.
- **The send takes the row in `goal_locks` `FOR NO KEY UPDATE`, not shared** (H-01). Sends of one goal wait in a row for the connector. With shared locks they overlapped, and a pause did not get through within 12 seconds, already with two sends (T). **An approval takes it `FOR NO KEY UPDATE` too** (V-03). With `FOR SHARE`, new approvals overtook whoever waited for the row alone: the second half of a pause was still waiting after 35 minutes with 16 approvals in a steady row, and not through within 12 s with eight (T). Now approvals and sends of one goal wait in a row, and the pause got through in about 0.6 s with 16 (W: to be repeated alone). **The price:** an approval can wait for a send of the same goal that is being checked. If its limit runs out, nothing is stored and the person is asked to try again (§5.5).
- **The queue lock.** In front of each row that many effects share stands an advisory lock: class 5002 for the tenant, 5003 for the platform (key 0). The reviews and the code call it "gate"; here a gate is the row of an address. An effect takes it **shared, directly before the row**. Whoever waits for the end of all effects takes it **exclusive**. PostgreSQL serves it in order, so nobody overtakes: at most 0.04 s with 16 effects at once, without it not within 12 s (T). `goal_locks` has no such gate; there the strong form of every lock does it (V-03).
- **One function takes both, the queue lock and the row:** `share_row` in `persistence/advisory_locks.py`. S04's correction of SR-153 brings it for the tenant; S07 adds the platform. `lock_goal_for_effect`, the sender's guard and the approval use it, first the tenant, then the platform. **One path that forgets it brings the waiting back** (1.5 s with half of the effects, T). So the CI check `check_shared_rows.py` refuses `FOR SHARE` on these rows and every advisory lock anywhere else.
- **D1 and D2 take no shared row themselves. D1, and D2 for an `approve`, refuse if the transaction does not hold both queue locks.** So an insert that goes around the guard is refused and cannot slip past a stop. They look into `pg_locks`, which needs no right. One look costs about 0.5 ms, and 3 ms beside 5,000 other locks (T). Four details decide whether it is right:
  1. **The key has a sign, the column `objid` has none.** So the trigger compares `objid = key::oid`. Without the cast it fails for about half of all tenants (466 of 1,000, T). That is the safe side, nothing is sent, but those tenants could never send.
  2. It compares all of: `locktype = 'advisory'`, `pid = pg_backend_pid()`, the own database, `granted`, `classid`, `objid`, and `objsubid = 2` (the form with two numbers).
  3. The key of a tenant must be the same in SQL and in Python. In SQL: `('x' || encode(substr(sha256(uuid_send(id)), 1, 4), 'hex'))::bit(32)::int`. A test compares it with `lock_key`.
  4. A lock of the session form would still count in later transactions. The trigger cannot tell the two apart, so no program gets that form (§4.4).
- Times that are compared (`settled_at`, `decided_at`, "has expired") are `clock_timestamp()`, taken **after** the last lock. `now()` is the start of the transaction: a reply whose transaction began first, but got the gate after the approval, would look older than the approval.

**D1. A row in `action_dispatches` is refused unless all of this is true,** read after the locks of §7.3. **After the look at the queue locks and before it reads the goal, D1 takes the goal's lock row itself:** `SELECT … FROM goal_locks … FOR NO KEY UPDATE NOWAIT`. Otherwise an insert by direct SQL that holds only the queue locks could still appear after a pause is settled (tried in the form before, with a lock on the goal: 106 of 300 rounds without the line, 0 of 300 with it, T; the new form U). It costs nothing if the guard already holds the row. `NOWAIT`, because the trigger comes late in the lock order: it refuses instead of waiting, so it cannot deadlock. What the sender does then: §7.3.

1. The action is `authorized`. It has no dispatch row yet (primary key).
2. An `approve` decision exists for this action, not withdrawn, `expires_at` in the future on database time.
3. The decision's scope hash equals the one of the request and of the action. Approval, action, destination, connector, operation key and policy version belong together by composite foreign keys.
4. No suppression for the address or its domain.
5. No open hold for the address or its domain. **And no hold at all, open or ended, that is newer than the approval.** A hold counts as older only if it was settled before (`settled_at < decided_at`). One that is not settled counts as newer, and so does an equal time. So a reply ends every approval given before it, whatever a person answers about the reply and however late S08's worker comes (G-01).
6. A permission for **exactly the channel of the connector and the purpose of the action**, that has begun, has not expired and has not been ended. No permission stands in for another one. In S07 only `email` with `first_message` exists, so **every send by calendar and every answer is refused.** What counts as permission for those is part of the owner's sentence (Q-241). 0009 may widen this condition only with that sentence.
7. No stop is engaged for platform, tenant or connector. The row of `platform_lock` is there.
8. The tenant is active. The goal is `running`, has `outreach = 'sandbox'`, its deadline is in the future, and it is **not held** by a quarantined event (D-59).
9. **Nobody has written to this address within 30 days.** Every other dispatch row to it counts, except one whose result was a certain `rejected` or `not_sent`, stored before its deadline, and which has no receipt other than `rejected`. So "unknown", "not found at the look-up", a late receipt, and a refusal that only a webhook told, without a result of the call, all count as "perhaps written to". The lock on the gate makes this exact, also across goals. (After a restore also §14.1.) The 30 days in the function are the least; the policy file may ask for more, never for less.

**D2. A row in `approval_decisions`** locks the action, then the two gates, then sets `decided_at`. It is refused if the scope hash differs from the request or the action is not `awaiting_approval`. An `approve` is also refused if

- the request has expired;
- a hold for the address or its domain is open, **or not settled yet, also if it has ended already,** or either is suppressed;
- the person made the goal (`goals.requested_by`, C) or chose this action (`chosen_by`, §4.5) (Q-243);
- there is no row in `step_up_confirmations` with the same approval, scope hash, person and session, from the last 5 minutes. It counts once (UNIQUE);
- it is a `test_step_up` and the environment is not `sandbox`.

A `reject` needs none of these five.

**D3. A row in `action_intents`** is refused if the address inside `content` is not the address of the contact, or if the hashes do not fit it. The address stands at the same place for every kind of action (§4.5), so S08 does not change this rule.

**D4. `action_status`:** a step is refused unless `action_steps` names it for this login, and its proof is there (§7.1).

**D5. The other side**

| Insert into | The trigger |
|---|---|
| `suppression_entries`, `destination_holds`, `contact_permission_ends`, `approval_withdrawals`, `stop_events`, `platform_stop_events` | **Takes no lock of ours, on purpose** (D6, §8). It sets `source` or `pressed_by` and the times. So nobody who holds a gate, an action, a connector or a goal can hold up these acts |
| `stop_releases` | Needs a confirmation with purpose `release_stop` of the same person and session, from the last 5 minutes, used once. The hash that the database computes from `stop_nos` must be the one of the confirmation. **At the commit a deferred trigger looks again: every stop on the list must have its release row with this `release_id`,** otherwise the whole act is refused. Nothing can be added later, because each stop can be released only once (U). *Addition of the author, read by the reviewer:* the transaction must hold the queue lock of the tenant, and the tenant must be active (§8, T on a model) |
| Release in `stop_events` | The stop must be on the list of its `stop_releases` row. It must be a stop, not a release, of the same tenant, scope and connector |
| Press in `stop_events` by the migration login | Only scope `tenant` with the reason `tenant_suspended` (§8); from migration 0012 on also tenant or connector with the reason `restored` (§14.1 no. 6). It never releases there |
| Release in `platform_stop_events` | No product login may insert. It must name a stop, a person and a reason (§8). It reads this table as the owner of the tables, and the row rules bind the owner too. So the migration login needs row policies that let it **read and insert** here (X-56; U; S10 §20.3). Without the second neither a press nor a release could be stored, nor the first row `installed`. There is no policy for changing: a row is never changed. *With 0012* the table gets `source_ref` (empty for a person and for `installed`) and a partial unique index on it for `kind = 'press'`, so that a stop from the outside list counts once (S10 §6.3, E3). S07 does not build them: before 0012 nothing would fill them |

**D6. Two halves for every act that protects** (R2: opt-out, hold, end of a permission, withdrawal of an approval, stop). **Always, not only when a lock is taken.** One exception: the stop that a suspension writes again, because the first one was released in between, stands in the suspension's own transaction (§8). There the queue lock is already held alone, so the effects before it are over.

1. **First half:** the row of the act, alone, without any lock of ours, commit. It counts from this commit: every send, approval or effect that reads after it sees it.
2. **Second half:** in a transaction of its own, a row in `protection_settlements`. Its trigger checks that the act exists, takes the lock that every send must hold, and then sets `settled_at`. When it has the lock, all sends that were being checked have committed or are gone. **So `settled_at` means: no send that did not know of this act can start any more.**

| Kind | The lock that the trigger takes |
|---|---|
| `suppression`, `hold`, `permission_end` | The gate of the address or the domain; it makes the row if it is missing |
| `withdrawal` | The action |
| `stop` of a connector | The row in `connector_locks` |
| `stop` of a tenant | The queue lock alone, then the row in `tenant_locks` (§8) |

- **Only the app login may insert here, and it may insert none of these acts.** So act and settlement can never stand in one transaction, and the first half is proved to be committed.
- **Who does it:** the API directly after the first half. S08's workflow calls the same activity as its first step. For all others and for what was left over: the monitor finds acts without a settlement and starts a short workflow for the tenant, whose activity in the activity worker tries again until all are settled. It also runs for a suspended tenant, because it changes no goal and no action.
- **Nobody who holds a lock can keep the first half from counting. They can only delay the word "settled".** After 30 seconds (confirmed by the orchestrator, open to the owner's objection; a value, not a safety limit) the screen says "held up", and the monitor reports `protection_held_up` with process, login and since when. Then a person ends that session (Q-316).

**Who can delay the word "settled"** (V-09; tried by the reviewer on a model, each login holding all it can get, T):

| Act | First half | Second half |
|---|---|---|
| Opt-out, hold, end of a permission | Nobody else* | app, approver, sender |
| Withdrawal | Nobody else* | app, approver, sender, S08's inbound, S09's clean-up login (S09 §4.2) |
| Tenant stop, platform stop | Nobody | app, approver, sender, S08's inbound: everybody who has the shared form of the queue lock |
| Connector stop | Nobody | app, sender |
| Pause, cancel | **app** | app, approver, sender |

\* Only a second session of the *same* login that leaves the same row open. An opt-out by a person is free even of that. The first column needs V-01 and V-02; without them every stop could be held up by approver and ingress, and the pause by approver, sender and inbound.

**What the database does not guarantee:**

- the limits per day and goal, and the time window;
- whether the policy version is the newest one. It checks only that approval, action and send name the same;
- whether the account is still qualified and its facts are still valid. Code puts the earliest of these times into `expires_at` when it asks for the approval;
- that all running sends are over when only the first half of an act was done (D6, §8);
- **that a missing row policy is noticed.** A login that may read `suppression_entries` but has no policy sees nothing and gets no error (T). So the test plants **one row of everything whose absence means "allowed"**: an entry, an open and an ended hold, each kind of stop, the end of a permission, a withdrawal, another dispatch to the same address, a receipt, a result and a quarantined event. Every login that asks for it in D1, D2, D4 or for stops must *see* it. That a grant exists is no proof;
- that the clock of the database never goes back. If it were set back between an approval and a reply, the reply could look older;
- who pressed "again": the app login writes `chosen_by`. For an answer (S08) a foreign key proves it (§4.5);
- whether the text is any good.

### 4.4 Rights: proposal (Q-244)

Three new roles with logins of their own.

| Role | Used by | May write | May not |
|---|---|---|---|
| `revenueos_app` (as today) | API, activity worker | INSERT `action_intents`, **`action_refusals`**, `action_decisions` (phase `request`), `approval_requests`, first row of `action_status`; **`protection_settlements`, `destination_gates`** (D6); UPDATE of `action_status` **only from `proposed`, to `awaiting_approval` or `blocked`** (D4) | Approvals, withdrawals, contacts, permissions, suppression, stops, dispatches, receipts |
| **`revenueos_approver`** (new) | Only the API process, for acts of a signed-in person | INSERT `step_up_confirmations`, `approval_decisions`, `approval_withdrawals`, `suppression_entries`, `destination_gates`, `stop_events` (named columns), `stop_releases`; UPDATE of `action_status` (D4); events (own pairs only). **Reads all of `platform_stop_events`,** like app, sender, agent and monitor (§4.1) | `action_intents`, contacts, permissions, dispatches, receipts, goals |
| **`revenueos_sender`** (new) | Only the sender process | INSERT `action_dispatches`, `dispatch_results`, `provider_receipts`, `reconciliation_checks`, `action_decisions` (phase `pre_dispatch`), `destination_gates`; UPDATE of `action_status` (D4); events (own pairs only). Reads `quarantined_at` of events, to see a held goal | Approvals, suppression, contacts, intents, stops, plans, runs, model answers |
| **`revenueos_import`** (new) | Only the command `revenueos-contacts`, started by a person. No process holds it | INSERT `contacts`, `contact_permissions`, `contact_permission_ends`. **No lock** | Everything else |
| `revenueos_agent` | Agent worker | **Nothing.** Reads the stops of platform and tenant | Every other table of S07. So no address can reach a model |
| `revenueos_monitor` | Monitor | Nothing. Reads state, reason and times of actions and dispatches, and the outcome of receipts, for all tenants | Content, contacts, hashes |
| `revenueos_relay`, `revenueos_purge` | Relay, clean-up | Nothing new. The relay also reads the goal of an action | |
| nobody | | `platform_stop_events`: only an operator command run by a person with the migration login | |
| Migration login (owner of the tables; no running program has it) | Operator commands | Besides the platform stop: a press in `stop_events` with the reason `tenant_suspended`; from 0012 on the rows of a restore, also late (§14.1 no. 6) | A release in `stop_events` |

**Stops: INSERT only on named columns (V-01).**

```sql
no bigint GENERATED ALWAYS AS IDENTITY,
UNIQUE (tenant_id, pressed_by, source_ref, connector_id)
CREATE UNIQUE INDEX ... ON stop_events (tenant_id, pressed_by, source_ref) WHERE connector_id IS NULL;   -- v0.2.14
-- every insert that may repeat: ON CONFLICT DO NOTHING, without naming columns (v0.2.16)
GRANT INSERT (tenant_id, kind, scope, connector_id, actor, reason, source_ref, releases_no, release_id)
      ON stop_events TO revenueos_approver;
GRANT INSERT (tenant_id, kind, scope, connector_id, actor, reason, source_ref)
      ON stop_events TO revenueos_ingress;      -- comes with 0009 (S08)
-- never granted: no, pressed_by, the time
```

**How a stop is written (X-88, T by the reviewer).** Each insert into `stop_events` ends with `ON CONFLICT DO NOTHING` and names no columns. With the columns of the first key it would not catch the second one: 23505, and everything in the same transaction is lost with it. A double `releases_no` is caught by it too, so whoever writes a release asks how many rows were stored; none means that somebody else has released this stop.

**The form swallows a clash with any unique index, also with one that somebody adds later (S7-1).** So the test of the rights holds the exact list of the unique indexes on `stop_events`, with their columns and conditions, as the catalogue gives them. A new one is red until it is on the list with a word on what it does to a stop.

**A press that stores no row is never reported as "stopped" (S7-2),** because its key can be taken by a stop that has been released since. Whoever presses looks at the number of rows. None: the answer is **"already recorded", with the state of that earlier stop:** still in force, or released, by whom and when. This holds for the restore command with a found file and for S08's ingress. The ingress has no person to tell, so it writes the state in its log, by number and code, without the name.

The identity column alone is not enough: `OVERRIDING SYSTEM VALUE` needs no more than the right on that column. The test of the rights refuses INSERT on the whole table and on `no` for every login of a program. The migration login owns the table and needs no grant. `platform_stop_events` needs none of this, because only the migration login may insert there.

**Events: who may write which (V-02).** `domain_events` has the unique key (tenant, kind of thing, ID, version), and the next version of a goal is known. With INSERT "as today", approver or sender could insert the goal's next event. Left open, it holds up a pause for as long as it is open; committed, it makes the pause fail at every try (T). A cancel writes the same key (R). So 0008 puts **one restrictive policy for INSERT on both event tables.** It names **pairs** of kind of event and kind of thing. The kind of event alone is not enough: `action.approved` with `aggregate_type = 'goal'` would take the same key, and the CHECKs of 0003 do not compare the two (C).

| Login | `aggregate_type` | Kind of event |
|---|---|---|
| `revenueos_app` | `goal` | `goal.*` |
| | `action` | `action.proposed`, `.approval_requested`, `.blocked` |
| `revenueos_approver` | `action` | `action.approved`, `.denied`, `.blocked` |
| | `suppression`, only version 1 | `contact.opted_out` |
| `revenueos_sender` | `action` | `action.dispatch_started`, `.provider_accepted`, `.delivered`, `.provider_rejected`, `.provider_unknown`, `.requires_human`, `.blocked` |
| every other login, the owner too | – | nothing |

```sql
CREATE POLICY domain_events_writer ON domain_events AS RESTRICTIVE FOR INSERT TO PUBLIC
WITH CHECK (CASE current_user
  WHEN 'revenueos_app' THEN
       (aggregate_type = 'goal'   AND event_type LIKE 'goal.%')
    OR (aggregate_type = 'action' AND event_type IN ('action.proposed','action.approval_requested','action.blocked'))
  WHEN 'revenueos_approver' THEN
       (aggregate_type = 'action' AND event_type IN ('action.approved','action.denied','action.blocked'))
    OR (aggregate_type = 'suppression' AND aggregate_version = 1 AND event_type = 'contact.opted_out')
  WHEN 'revenueos_sender' THEN
       aggregate_type = 'action' AND event_type IN ('action.dispatch_started','action.provider_accepted',
         'action.delivered','action.provider_rejected','action.provider_unknown','action.requires_human','action.blocked')
  ELSE false END);
-- outbox_events_writer on outbox_events: the same
```

- **This exact text has run on the reviewer's model** (T, `s10/REVIEW_S10.md` §14.2; only the prefix `revenueos_` was left out): 5,928 inserts by 13 logins on both tables, none differs from the table above, and three planted faults each showed. It refuses before the key is looked at, so nobody waits, and only the app login can hold up the pause. Not with the real migration. The text is the reviewer's; `action.delivered` is added here (V-10).
- **The new logins get INSERT on `outbox_events` only for the 14 columns of the envelope,** as the app login has today (C), never on the whole table. Otherwise one of them could store an event as already delivered or put aside.
- `ELSE false` also binds the owner of the tables. A migration that fills events needs a policy for itself, as 0003 had one.
- **S08 replaces both policies in 0009** with its additions for approver, ingress and inbound. Its inbox item, message and meeting need three different `aggregate_type`.
- It is no fault in the code of today: the app login is the only one that may insert events (C).
- *What stays:* approver, sender and S08's inbound rightly write `action.*`, so each of them can hold up the *rejecting* of an approval. That protects nobody by itself: without an approval nothing is sent.

**Advisory locks: who may take which form.** Proposal of the security reviewer (`s09/REVIEW3.md` §6), for the owner like the table above.

| Login | Shared, `pg_advisory_xact_lock_shared(int, int)` | Alone, `pg_advisory_xact_lock(int, int)` |
|---|---|---|
| `revenueos_app` | Yes | Yes: S05's identity step, second half of a tenant stop |
| `revenueos_approver`, `revenueos_sender` | Yes | **No** |
| Migration login | No | Yes: suspension, second half of a platform stop |
| Import, agent, monitor, relay, purge, and every other login | No | No |

- **The other 14 functions for advisory locks go to nobody,** above all those that hold a lock for the whole session and those with one large number.
- **Rule: a login has the shared form exactly when the catalogue lets it lock one of the rows behind a queue lock shared.** Both come from one entry, and the test of the rights compares them (N7-94).
- S08 adds one login with migration 0009: `revenueos_inbound`, the shared form only, for the tenant (S08 §5.2). Its ingress gets neither form.
- PostgreSQL lets everybody run these functions. SR-153 takes that away in its operator step `lock-rights`; S07 adds approver and sender there.
- **The right is for a function, not for a class.** Whoever has it can take any key. That honest code keeps to its own class is held only by the CI check.

To take the locks, app, approver and sender need UPDATE on `effect_lock` columns, which can hold one value only, and a row policy that allows it. That is enough for these locks (T). **These columns stand only in lock tables:** `tenant_locks`, `goal_locks`, `platform_lock` and `destination_gates` for all three, `connector_locks` for app and sender. **No program may update, delete, truncate or `MAINTAIN` a table to which an act that protects points** (R1): `tenants`, `connectors`, `contacts`, `contact_permissions`, `approval_requests`, `action_intents`. CI checks it with the test of S05 §8.6.

**What these rights do not prevent:**

- **Whoever takes over the API process can approve.** It holds the logins app and approver, and can write the confirmation of the step-up as well as the decision. The separation protects against faults in, and a take-over of, the workers, not the API.
- **An approval survives the approver.** The role is checked when the person decides. If they lose it an hour later, the approval still counts for up to 24 hours ("role revoked mid-workflow", blueprint §17.3). In S07 the test persons are fixed. **S09 must close this.** Until then every owner and supervisor may withdraw any approval.
- **Whoever takes over the sender can hand any text to the adapter** without asking the database. In S07 that reaches a file. **Before a real provider this needs an answer.**
- The app role can create an action with a misleading text. A person then sees exactly that text on the card.
- **Whoever takes over the API, the activity worker or the sender can hold up all effects** by keeping a queue lock. Time limits do not help: such a login can set its own to 0. Nothing is sent by it. **Every opt-out, hold, withdrawal and stop is still stored and counts at once (D6);** only "settled" is delayed, and a suspension. Whoever holds the gate of one address delays "settled" for that address. Three things bound the harm: every stop is stored first and counts at once; the command that waits names who holds the lock (process, login, since when), and the operator ends that session; a suspension presses the tenant stop first (§8). Whether a watchdog should end such sessions by itself is a question for the owner (Q-316).
- The hash of an address can be guessed (§4.1).

In force only with the owner's approving review of the pull request that carries the dated section (form of D-61).

### 4.5 What depends on the kind of action

Fixed now, so that migration 0009 of S08 adds values, columns that may be empty, and one CHECK per kind, and changes no rule that is there. The only exceptions are D1.6 and D1.9, and those only with the owner's sentence (Q-241).

| Part | For every kind | Only for `send_email` | S08 adds |
|---|---|---|---|
| `action_intents` | `goal_id`, `contact_id`, `connector_id`, `kind`, `purpose`, `origin`, `chosen_by`, `tier = 'R2'`, `environment = 'sandbox'`, `destination_hash`, `domain_hash`, `content`, `content_sha256`, `scope_hash`, `operation_key`, `policy_version`, `expires_at` | With `origin = 'draft'` or `'again'`: `candidate_no`, `draft_no`, `template`, fact IDs, the run. Else empty | Kinds `calendar_invite`, `calendar_cancel`; its own columns |
| `origin` | `draft`, or `again` with `again_of` (the older action) | | `reply` |
| `chosen_by` | The person who chose this action. Empty for `draft`, else set | | For `reply`: foreign key to the review of the reply **that includes the person,** so the database proves who chose |
| `purpose` | `first_message` is the only one | | Purposes for answers. **D1.6 and D1.9 hold for every purpose until 0009 names an exception, and that needs the owner's sentence** (Q-241) |
| `content` | Canonical JSON, at most 4,096 bytes, CHECK `content_sha256 = sha256(content)`. The frame is the same for all: `recipient` {name, address}, `sender`, `body` | `body` = subject, text, template version | `body` for a calendar entry |
| `connectors` | `channel`, `adapter` | `email` with `fake_email` | `calendar` with its fake |
| `message_ref` | | `<operation_key@send.example>` | Empty for the calendar, which is matched by `operation_key` |
| Port | `send`, `look_up` and a manifest (§10). The times of the look-up and "can it be looked up" come from the adapter of the connector | | A second adapter with the same port |

Each rule has the form "if the kind is X, then these columns are set", as a CHECK with a name of its own. A kind without such a rule is refused.

## 5. Contacts, drafts and approvals

### 5.1 Contacts (Q-263)

A file in the repository, `synthetic_contacts.json`, holds invented people for the invented companies of S05 (S5). A person loads it with `revenueos-contacts import`, or ends a permission with `revenueos-contacts end-permission`. The command has a login of its own (§4.4), runs only in profile `local` or `test` and refuses the whole file if one address does not end in `.example`. No route, no agent and no research result creates a contact.

**Order of the import** (H-07): one transaction without a goal. First all contacts, sorted by `destination_hash`, then the permissions. It makes no gates since v0.2.6; whoever locks a gate makes it. Two imports of the same people in different order blocked each other 39 times (T).

Fixtures contain on purpose: a person without permission, one with an expired and one with a withdrawn permission, one suppressed by address and one by domain, one in a jurisdiction that the policy does not list, two companies that share one mailbox, and a name that looks like an instruction.

**Which person of a company?** Code chooses: allowed by the policy, then the order of `job_code` in the policy, then the lowest ID. Not the model.

### 5.2 The draft (Q-251)

The `engagement` agent gets one tool, `read_outreach_brief`, tier R0, right `evidence.read`, no arguments. Code takes the next two accounts of this goal that are `qualified` and still valid, have a person who may be written to, and have no action yet. It returns account number, facts with numbers, and the template codes. **No name of a person, no address, no reason why another account is missing.**

```json
{"kind": "drafts", "drafts": [{"account": 2, "template": "intro_modernisation", "facts": [5, 1]}]}
```

The model points, code writes. A template is a fixed text with places for the person's name, the company's name and at most two facts, each with a sentence written by us per kind of fact. Values are numbers and codes from S05, never a quote. So:

- A sentence from a web page can never appear in a mail to a third person.
- There are no invented references, prices or promises (WF-05), because the model has no field for them.
- Every message has the sender's name, the words "This is a test message" and an opt-out line. The template check refuses one without them.

A draft that names an account that was not shown, a fact of another account or an unknown template creates nothing, and the task ends.

**Size:** each account now passes three kinds of task. With 12 tasks per plan and 4 accounts per task, **a goal with outreach can handle at most 16 accounts** (4 research, 4 qualification, 4 engagement tasks). S05 allows 24 without outreach (S5).

### 5.3 What an approval binds (Q-252)

One action = one message = one person = one approval. No batches in S07.

`ApprovalScopeV2`: `tenant_id, action_id, kind, environment, connector_id, contact_id, destination_hash, content_sha256, purpose, policy_version, tier, expires_at`. `scope_hash` = SHA-256 of its canonical JSON. `content` itself holds sender, recipient address, subject, text and template version, so a change of any of them is another hash.

- **Nothing in it can be changed,** because no role has the right. A new text is a new action with a new approval; the old action is `blocked`.
- **It ends** at the earliest of: 24 hours, the goal's deadline, the end of the permission, `valid_until` of the qualification (Q-253).
- **A new policy version** ends every approval of the older one, at the second decision.
- **A reply** from the address or its domain ends it at once and for good (D1.5). The action becomes `blocked`, `reply_received`.
- **A pause** does not end an approval, but its time runs on. After the resume everything is checked again.

### 5.4 The approval card

`GET /v1/approvals/{id}` returns `ApprovalCardV1`. The nine headings of UX §5.4 and where each comes from:

| Heading | Source |
|---|---|
| What | Kind, environment `sandbox` |
| Why | Goal, account, "qualified on …", proposed by the engagement agent |
| Evidence | IDs of the facts used in the text, and of the qualification |
| Impact | Tier R2 and the code `cannot_be_recalled` |
| Recipient, channel | Name, address, company; the text **read from the stored `content`**; first characters of the hash |
| Cost | 0, "test amounts" |
| Scope, expiry | `expires_at`, policy version, scope hash |
| How to stop | Fixed text |
| Decision | `may_decide` with a reason if not. It is only a help for the screen |

`warnings` is a closed list, empty in S07. S08 adds `possible_opt_out_unmatched`: a reply from an unknown address may come from this company.

If a part is missing the server returns no card but the refusal `approval_incomplete`. Each read also says whether the action could go now (`would_be_refused`: opted out, stopped, expired).

### 5.5 Deciding

`POST /v1/approvals/{id}/decision`, body `ApprovalDecisionV2` {decision, scope_hash, policy_version, reason code, confirmation}. One transaction as `revenueos_approver`:

1. Role: `business_owner` or `enterprise_supervisor`. A token with `agent` in it is refused, whatever else it holds (D-47).
2. Step-up for `approve` (§5.6).
3. Locks: the row in `goal_locks` (**`FOR NO KEY UPDATE`**, V-03), tenant and platform with `share_row` (D0), action, gates. Reads everything again. **The statement that takes the row in `goal_locks` has a limit on the whole statement, 5 seconds,** because `lock_timeout` does not end every wait for a row (T).
4. Inserts the decision, moves the action, writes the event.

| Case | Answer |
|---|---|
| Same decision by the same person again | 200, the stored one |
| Any other second decision | 409 `approval_already_decided` |
| Hash or policy version differs | 409 `approval_changed` |
| Expired | 409 `approval_expired` |
| Hold open or not settled: a reply is waiting | Approve: 409 `inbound_waiting`; D2 refuses too |
| Goal over, stop engaged, person opted out | Approve: 409 `action_not_allowed_now` |
| The limit runs out while it waits for a lock | 503, "not stored, please try again". Nothing is stored |
| No step-up, own goal or own choice, wrong role | 403 |
| Other tenant or unknown | 404 |

**Reject always works.** `POST /v1/approvals/{id}/withdraw` is open to every owner and supervisor, not only to the one who approved, and needs no step-up. It has two halves (D6).

"Yes" in the chat does nothing. S06 is designed to test that already (S6).

### 5.6 Step-up before S09 (Q-242): needs a person

`CAPABILITY_POLICY.md` §6 says: approving needs a fresh, strong sign-in, that comes with S09, and until then the answer is no. ADR-011 item 5, accepted with D-66, says the same: "A control that does not exist yet counts as 'no'." **Read strictly, nobody can approve anything in S07, and the exit criterion cannot be shown.**

Proposal: a **test step-up** that is named so everywhere. In the local test sign-in the person confirms once more. The server stores this in `step_up_confirmations`, bound to this approval, its scope hash, the person and the session, good for 5 minutes and one use. D2 looks for that row; the word `test_step_up` alone is not enough. It works only in profile `local` and `test`, and the database accepts it only for `environment = 'sandbox'`. The same would then cover what else the policy ties to step-up in S07: **resuming a goal with outreach** (checked by the API only) and **releasing a stop** (checked by the database).

It proves the order of the steps, **not who is sitting there**. The API writes both rows, so a take-over of the API gets past it.

Without a ruling these three routes answer 403 `step_up_required`, everything else works, and the gate stays open. **A sentence in the decision record is not enough:** the policy and the ADR need a dated addition, otherwise the test step-up contradicts an accepted ADR (§16.1).

## 6. The policy decision

`decide_action(policy, facts)` in `packages/policy` is pure, like `decide`. It is separate from the tool gateway. The first match counts. **Missing or unreadable facts mean no.**

| # | Check | Result |
|---|---|---|
| 1 | Policy file unreadable, not the released one, or not signed by the owner outside profile `test` | deny `policy_not_usable` |
| 2 | Kind or environment not in the policy; tier above R2 | deny `not_allowed` |
| 3 | Goal ended, deadline passed, no outreach | deny `goal_ended` |
| 4 | Address not `.example` | deny `recipient_not_allowed` |
| 5 | **Suppressed** | deny `opted_out` |
| 5a | **No valid permission, and one was withdrawn** | deny `permission_withdrawn` |
| 6 | **No valid permission** for another reason, or jurisdiction not listed | deny `no_permission` |
| 7 | Account not `qualified` any more, or a fact in the text has expired | deny `evidence_expired` |
| 7a | **(v0.2.18)** The company cannot be told from another one **now**: the look of S05 §7.1, by the same function as the decision, at `request` and again at `pre_dispatch` | deny `identity_conflict` |
| 8 | Somebody wrote to this person within 30 days, or tried to and it is not certain that nothing went out. Counted as in D1.9: receipts count, not only states | deny `contacted_recently` |
| 9 | Policy version of the action is not the present one | deny `policy_changed` |
| 10 | Approval missing, expired, withdrawn, or for something else (only at `pre_dispatch`) | deny `approval_not_valid` |
| 10a | A hold, open or ended, that is newer than the approval (only at `pre_dispatch`) | deny `reply_received` |
| 11 | Stop engaged | wait `stop_engaged` |
| 12 | Tenant not active; goal paused or held | wait `goal_not_active`. **For a suspended tenant this comes first, before all denies** (D-54) |
| 13 | Hold on the destination, open or not settled (only at `request`; after an approval 10a says no) | wait `inbound_waiting` |
| 14 | Limit of the day or the goal reached; outside the time window; three actions of the tenant are `unknown` | wait `limit_reached`, `outside_hours`, `too_many_unknown` |
| 15 | Otherwise | allow |

- **Rule 7a:** a second company with the same name or host can come after the account was decided. S05 never changes a decision, so whoever acts on it asks again at that moment; then nothing is sent, and a person sees both companies. *Limit:* one that is stored after this look is not seen.
  - **(v0.2.19) The look fails closed.** Any error in it, a missing right (42501) included, means no send. **It must also see the account and its company themselves:** if a policy or a right hides them, the answer "nothing found" is no yes, it is a refusal.
  - The policies of the four tables of S05 admit the sender, for its own tenant only.
  - The function stays one copy. If the sender may not import the package it is in, it moves to one that all three callers may import.
- **deny** ends the action (`blocked`). **wait** changes nothing; the approval's time runs on.
- All denies come before all waits, so an opt-out is recorded at once, also while everything is stopped. The one exception is a suspended tenant: D-54 allows no transition there, so its actions wait and are closed after the tenant is active again. Nothing is sent in the meantime. Suppression stands before consent and approval, so the reason on record is the opt-out.
- At `request`, rules 11, 12 and 14 do not count: a draft may be made while sends must wait. (While a tenant or platform stop is engaged no draft is made anyway, §8.)
- **Whoever makes an action locks the goal first and reads the facts after it,** each in a new statement at READ COMMITTED: `use_run` for a draft, and the route `again`. So an opt-out that was committed while they waited is seen. S09 relies on this.
- **If the person is suppressed, has withdrawn the permission, or is erased (S09), nothing about them is stored** (decided by the orchestrator): no row in `action_intents`, so no name, no address, no text, no state, no event. The text is not even made. What stays is one row in `action_refusals` (§4.1): the code `opted_out`, `permission_withdrawn` or `contact_erased`, and the contact's ID. **An action that existed before is the other case:** it becomes `blocked` (§7.1). **So do the other denies at `request`** (`no_permission`, `evidence_expired`, `contacted_recently` and so on): the action is stored as `blocked`, so that a person sees what was stopped, and an erasure finds it.
- **`contact_erased` comes from S09's trigger on `action_intents`,** after the insert. The insert stands in a savepoint. Exactly this refusal is caught, **by its own SQLSTATE and never by the words of the message;** the insert is undone, and the row in `action_refusals` is written. It is a normal result: no retry, no failed attempt. The answer of the model is used up and the next draft of the same answer goes on. `again` answers with the code, and the same `Idempotency-Key` gets the same answer. Every other error of the database stays an error. **A time limit too:** it rolls back everything.
- **An effect that holds the goal waits at most 1 second** for the rows of actions (place 8), for a thread (place 11) and for the foreign key to a contact (X-18). **S07 builds this limit for the actions and for the key to the contact, S08 for the thread; S09b tests all three together** (X-23). The limit is on the whole statement. After it everything is rolled back and tried again later; it is no failed attempt, and `again` says "not stored, please try again". Otherwise several such effects, one after the other, held up a pause for 9.60 s (T; with 1 second 1.61 s), and behind a limit of 5 seconds the pause is refused with 503.
- None of this is what keeps a mail back. That is D1.
- **Rule 8 works across goals.** Otherwise two goals could write to the same person, and each would look correct.
  It is about **first messages**. S08 needs room for messages that follow a reply; that needs a line of its own in the contact policy, and so the owner.
- The rules on approval, suppression, permission, hold, stop, goal, tenant and the 30 days are repeated by the database (§4.3).

The policy is a file, `contact_policy.json`, in `packages/policy`, pinned by its hash in `release@0.3.0`. S07 ships a **test policy** that only profile `test` accepts. The real one needs the owner's written text (Q-241).

---

## 7. Sending

### 7.1 States of an action: the table of steps

States and steps are those of blueprint §9.4, with one step added: `authorized → blocked`. Blueprint §8.3 needs it (an opt-out after the approval), §9.4 does not have it.

**This is the only table of steps, for S07 and S08.** It stands in the contract and as data in `action_steps`. D4 looks up the login that writes (`current_user`) and checks the proof. Everything that is not in it is refused.

| From | To | Login | Proof that D4 looks for |
|---|---|---|---|
| (new) | `proposed` | `app` | The intent |
| `proposed` | `awaiting_approval` | `app` | First decision "allow", and an approval request |
| `proposed` | `blocked` | `app` | None (see below) |
| `awaiting_approval` | `authorized` | `approver` | Decision `approve`, not withdrawn |
| `awaiting_approval` | `blocked` | `approver`, `sender` | None |
| `authorized` | `blocked` | `approver`, `sender` | None |
| `authorized` | `dispatching` | `sender` | Dispatch row |
| `dispatching` | `provider_accepted` | `sender` | Receipt `accepted` |
| `dispatching` | `provider_rejected` | `sender` | Result `rejected` or `not_sent`, and **no receipt other than `rejected`** |
| `dispatching` | `unknown` | `sender` | No receipt `accepted`; and no result, **or a result `rejected` or `not_sent` that a receipt other than `rejected` contradicts** |
| `unknown` | `provider_accepted` | `sender` | Receipt `accepted` |
| `unknown` | `provider_rejected` | `sender` | A look-up `not_applied` made after the deadline, or a late result `rejected` or `not_sent`; and **no receipt other than `rejected`** |
| `unknown` | `requires_human` | `sender` | Last look-up `still_unclear` and 24 hours since the deadline, or `cannot_look_up`, **or `not_applied` although a receipt other than `rejected` is there** |
| **`provider_accepted`** | **`delivered`** | **`sender`** | **Receipt `delivered`** |
| *S08 adds with 0009* | | | |
| `proposed`, `awaiting_approval`, `authorized` | `blocked` | `inbound` | A hold, **open or ended,** or a suppression for this address or its domain |
| `dispatching`, `unknown` | `provider_accepted` | `inbound` | Receipt `accepted` |
| `dispatching`, `unknown` | `provider_rejected` | `inbound` | Receipt `rejected` with source `webhook`, and no receipt other than `rejected` |
| `provider_accepted` | `delivered` | `inbound` | Receipt `delivered` |

- **For a person who is suppressed or erased, or has withdrawn the permission, there is no `(new)`.** The action is not made (§6). The step `proposed → blocked` with `opted_out` or `permission_withdrawn` is only for an action that existed before.
- **Blocking needs no proof,** because it is the safe direction: it sends nothing, and a new action needs a new approval. The reason must be on a closed list per login. (S08 asked for a proof for its own login, so it is there.)
- **A bounce or a rejection never proves `provider_accepted`.** A receipt `delivered` or `bounced` that comes before `accepted` is stored and changes nothing yet. When `accepted` comes, **the same transaction** looks at the stored ones again and takes the step to `delivered` too, whichever login writes (G-03). These are two steps with two versions, so also two events: `action.provider_accepted`, then `action.delivered` (V-10).
- **A mail that was reported as delivered or bounced is never shown as "not sent".** If the direct answer or the look-up says so all the same, the action ends at a person (`requires_human`), and the monitor reports `receipt_contradicts`.
- `downstream_unknown` stands in the blueprint. Nobody writes it: S08 has left it out.
- `proposed → authorized` ("within preapproved scope") is not built.
- `provider_accepted` is shown as **"The test mailbox took it"**, never as "delivered" or "read".
- `requires_human`, `blocked` and `provider_rejected` are final.

**"Again" is always a new action** with a new approval, and only a person asks for it: `POST /v1/actions/{id}/again`. It is allowed after `approval_expired`, `policy_changed` and a certain `not_sent`. **Never after an action that was ever `unknown`,** also if the look-up said "not applied" (decided, Q-255). Such a person counts as perhaps written to, for the 30 days of rule 8. Not after an opt-out, a reply, a rejection or `requires_human` either (after a restore: §14.1). Whoever presses it is stored in `chosen_by` and cannot approve the new action. **In a tenant with two people nobody is left to approve if the one who did not start the goal presses it.** The screen says so before the click.

### 7.2 Who sends (Q-257)

A new process, `revenueos-sender`, on its own queue `outbound_high_trust` (ADR-005), with the login `revenueos_sender`. It holds no other login and refuses to start if one is present (pattern of `workers/safety.py`). It is the only process that may load the part of an adapter that writes.

It is driven by the workflow of the goal. One new activity, `work_on_action(goal)`, does **at most one thing**, chosen from the database in this order: a send past its deadline → `unknown`; a look-up that is due; an action to close (expired, opted out, goal ended); one authorised action to send. It answers with a code and "come back in N seconds". `read_goal` tells the workflow whether something is due, so goals without outreach never call it.

**The workflow stays open after the goal has ended** as long as an action is `dispatching` or `unknown`, as S04 does for an open model call. **Before it counts them for the last time, it passes the row in `goal_locks` once,** with the same limit on the whole statement as the second half of a pause (§7.6). If the limit runs out, it does not count, and tries again at its next step. The end of a goal does not wait for a send that is being checked, so otherwise the count could miss it. An approval wakes it through the event (§9).

The new command in the workflow needs a patch name, ruled on by the security reviewer, and old histories must replay unchanged (`docs/runbooks/WORKFLOW_VERSIONING.md`).

*Not chosen:* a workflow per action (second workflow type, second monitor, and the question which of the two obeys a pause); a loop that polls the database (a second way of running durable work beside Temporal, ADR-003).

### 7.3 One send

**T1**, at most 5 seconds, `read committed`. It first looks at the stops once without a lock, only to turn back early. The sender has a guard of its own in `persistence`: the row in `goal_locks` (`FOR NO KEY UPDATE`), tenant and platform with `share_row` (D0), action, the row in `connector_locks`, then the two gates one by one, sorted by hash (D0). **Everything is read after the last lock.** The question about the stops is one function, used by this guard and by `lock_goal_for_effect`. Decision `pre_dispatch` on record. `INSERT action_dispatches` with `deadline_at = now + 60 s`, state `dispatching`, event. Commit.

**The call.** Only if the commit was confirmed to us, and at the latest 10 seconds after T1 began. Otherwise the process does not send and records `not_sent`, which is certain. This is measured with a clock that goes on while the machine sleeps (`CLOCK_BOOTTIME`; `time.monotonic()` stops then on Linux). If the system has no such clock, the sender does not start. One call, at most 20 seconds, no transaction open, no repeat inside the adapter.

**A latest time travels with the call:** `send(message, operation_key, not_after)`, with `not_after = deadline_at`. The provider refuses a later call with `too_late`. The check between "I may send" and the call cannot see a process that is frozen exactly there. The provider can.

**T2.** Locks the action, stores result and receipt, moves the state, writes the event.

- **If D1 cannot get the row in `goal_locks` at once,** T1 is rolled back. Nothing is stored, the action stays `authorized`, and the activity answers "come back later". It is no `not_sent`, because no send began, and no finding. The next look decides anew; if the goal is paused by then, the action waits. The sender's guard already holds that row, so this can only happen on a path that went around it.
- The activity has one attempt in Temporal. If it is started again anyway, it finds the row of T1 and does not send.
- If the answer to "commit" is lost, nobody knows whether T1 is stored. The process does not send. If the row is there, it becomes `unknown` and the look-up finds nothing.
- **`operation_key`** = SHA-256 of the canonical JSON of tenant, action, kind and connector. `message_ref` = `<operation_key@send.example>`, stored in T1.
- The connector is locked for this tenant alone, so its sends start one after the other and the counters of rule 14 are exact.

### 7.4 One action, one try (Q-255)

| Answer of the call | What happens |
|---|---|
| `accepted` with a receipt that fits our key and hash | `provider_accepted` |
| `rejected` (address refused, content refused, credential refused) | `provider_rejected`. For a credential also a monitor finding |
| `not_sent`: the provider was not reached, said clearly that it did nothing, or answered `too_late` | `provider_rejected`, reason `not_sent`. A person may press "again" |
| Timeout, crash, cut or senseless answer, "accepted" without a usable receipt | **`unknown`. Never sent again** |

**There is no second try by the system,** also not after a certain "not sent" (decided by the orchestrator). An adapter must use `unknown` when it is not sure. "Connection refused" is `not_sent`, "connection broken" is `unknown`.

### 7.5 Looking up (Q-256)

- When: 2, 5, 15 and 60 minutes after the deadline, then every hour, until 24 hours have passed. Then `requires_human`.
- It uses the operation key and only reads. It never sends.
- **"Not found" counts only after the provider's own delay** (`query_lag_seconds` in the adapter's manifest) **and after `deadline_at`.** Before that it is `still_unclear`.
- An adapter that cannot look up always ends in `requires_human`. The gate runs both kinds.
- More than one accepted receipt with different IDs for one key: state `provider_accepted`, and the monitor reports `sent_twice`. That is a stop for the gate.
- It works also for a paused, cancelled, failed or stopped goal and for a suspended tenant. It costs nothing in S07. **Before a provider that charges for look-ups:** money for them must be reserved together with the send.
- **"Not applied", but a receipt `delivered`, `bounced` or `cancelled` is there:** `requires_human` at once, not `provider_rejected`.
- `requires_human` is final. The monitor lists it for as long as the person counts as written to (30 days). The named person (Q-249) follows the runbook and writes there what they found. There is no route and no table for it: it would change nothing.
- Three `unknown` in one tenant: no new sends there until one is cleared up (WF-14).

**Is a second mail to one person still possible?** Three things stand against it: no "again" after `unknown`; D1.9 in the database; `not_after` at the provider. **In the sandbox this closes it,** if the fake checks the time inside the same lock under which it writes and looks up (§10, U). **For a real provider something stays open:** many have no latest time for a call. Then a process that was frozen and wakes up can still send **one** mail, late, and perhaps after an opt-out. Not two, because nobody was allowed to ask again. To be weighed when a provider is chosen (RR-08).

### 7.6 Pause, cancel, deadline, opt-out while sending (S03-SEC-64, WF-10)

| Situation | Result |
|---|---|
| Pause or cancel commits before T1 | No row, no call. Paused: the action waits. Cancelled: `blocked`, `goal_ended` |
| T1 commits first, **or was already being checked when the pause was stored** | It has started. It goes to its end and is looked up if needed |
| Opt-out commits before T1 takes the gates | `blocked`, `opted_out`, no row |
| T1 commits before the opt-out, **or was already being checked when it was stored** | Shown as "had already started". The person is suppressed for everything later. **After `settled_at` no such row can appear** |

**A pause has two halves too.** The API changes the goal and commits, without waiting for any send. Then, in a transaction of its own and with the app login, it passes the row in `goal_locks` `FOR UPDATE` and answers `settled` yes or no. **The first half can wait for an effect that holds the goal,** up to 1 second for each effect that waits (X-18, X-22, §6). With five or more at the same moment the pause can be refused with 503; then the tenant stop helps, which waits for nothing. **The wait of the second half is ended by a limit on the whole statement, 10 seconds, as for stops (§8);** `lock_timeout` alone does not end it (V-03, T). Then the answer is `settled: no`, and the pause counts all the same. No row is stored for it: `started_and_open` is counted anew each time. Only the app login itself can hold up the first half (with V-02, §4.4); then the tenant stop helps, because it waits for nothing.

`GET /v1/goals/{id}/actions` gives `settled` and `started_and_open`, the number of actions that nobody can call back. **Until `settled` is yes, the number is empty, never 0,** because a send that was being checked may commit a moment later (V-05). 

**This route passes the row in `goal_locks` once, directly after the pause; every later look reads without a lock** (X-07, decided by the orchestrator). Otherwise each refresh of a screen would hold up the sends and approvals of the goal for a moment.
- *The one look:* the screen on which somebody pressed Pause or Cancel asks once with `settle=true`, and only if the answer of the act itself did not say `settled: yes` (it said no, or it was lost). The route passes the row before it counts, with a limit of 1 second on the whole statement. Without `settle=true`, or more than 60 seconds after the act, it never takes the row.
- *Every later look* proves nothing about sends that are being checked, and it does not pretend to: `settled` is empty and so is `started_and_open`. Beside them stands `started_and_open_at_least`, the number of rows it can see. The screen that has seen `settled: yes` for this version of the goal keeps it and shows the number. Every other screen says "at least 1 message had already started" or, with none, "Paused. We know of no message that is still on its way." Never "nothing had started". *(The 60 seconds, the parameter and this third field are the author's, U.)*

**Until `settled`, for a pause, a cancel and every stop, the screen on which it was pressed says: "Paused. We are still checking what had already started."** For a cancel and a stop the first word is "Cancelled." or "Stopped." After 30 seconds it adds "held up" (D6). Only after `settled` it gives the number: **"1 message had already started. We cannot call it back and are checking what became of it."** Never "everything stopped".

Resuming a goal with outreach needs step-up (`CAPABILITY_POLICY.md` §4, row "resume"), so it follows Q-242. The screen has to say that before somebody presses Pause.

### 7.7 The opt-out comes first (F-01)

In v0.1 the route for an opt-out took the gate and then the actions. The sender takes the action and then the gate. That is a deadlock, and in 11 of 20 tries PostgreSQL ended the **opt-out** and let the mail go (T). Now:

1. **`suppress_destination` stands alone in a transaction and commits first.** It takes no lock (D6). From this commit on, no send to this person begins.
2. **Then the second half** (D6), one transaction for each destination, tried for at most 5 seconds.
3. **`block_actions` follows in a transaction of its own.** It takes **all destinations in one call,** locks the actions of all of them in one order by ID, and takes no gate. Two calls for two destinations in one transaction blocked each other in 40 of 40 forced rounds (T, G-07). It tidies up; safety does not depend on it. If it fails, D1 still refuses, and the sender closes the actions.
4. Several destinations at once (a person writes from a second address) go into **one** call, which sorts them.
5. The functions refuse the wrong order: a gate lock leaves a mark in the transaction, and `block_actions` and `record_receipt` raise an error if it is there.
6. **What the person is told.** T is the time of the first half, T2 is `settled_at`:
   - *"Opt-out recorded at T. No new message to this address is started from now on. A message already being sent at T may still go out; not yet settled."*
   - then *"Settled at T2."* If it was settled within the same request, both come together. `started_and_open` still says whether a message had started before.
   - after 30 seconds without a settlement: *"held up"*, with the finding of D6.
   - If the first half itself fails (database away, no connection free), it says clearly "not stored, please try again" (503), never "done".
   - **How fast an opt-out must work in law is not answered here** (Q-245).

---

## 8. Stops (S04-SEC-22, Q-248, Q-259)

| Stop | Model calls | Tools, use of answers | New sends | Who may press it |
|---|---|---|---|---|
| Platform | stop | stop | stop | A person with the operator command on the computer itself. No route, because there is no admin plane before S09 (Q-17) |
| Tenant | stop | stop | stop | Owner, supervisor, security. The suspension command presses it too |
| Connector (e-mail) | go on | go on | stop | The same. S08 may also press it by code (S8) |

**Never stopped:** settling money, looking up a send, deadlines, pause, cancel, opt-out, rejecting an approval.

- **One question, two guards.** The function that asks for engaged stops is used by `lock_goal_for_effect` and by the sender's guard, each after its locks. Each guard also looks once before its locks, only to turn back early: effects that come back without any pause kept the second half waiting for more than 10 seconds (T). Ending a goal by deadline or budget time ignores it, as for a held goal.
- **Every refusal means no** (SR-156, the reviewer's condition P-02). Today `Gateway.run_tool` turns the refusal of `lock_goal_for_effect` into two facts and lets the tool run if it does not know the reason (C). In S04 that cannot be reached; the first new reason would open it. The correction comes at the start of S05: one fact, "refused", with the reason. A test goes over all reasons, one unknown reason among them, and all callers.
  - S07 adds the reason **`stop_engaged`** (not `stopped`: `RunOutcome` uses that word for something else). S10 adds `journal_stale`.
  - A deadline and the end of a budget pause pass over exactly `held`, `stop_engaged` and `journal_stale`, never over a suspended tenant. If several hold, the one that may not be passed over is named first.
  - For `stop_engaged` nothing is recorded, so an answer that was paid for stays good and is used after the release.
- **A running model call** ends within about 5 seconds, because the question in `call_model` gets one more condition.
- **Pressing has two halves (F-15).** First the row in the stop table is committed, without waiting for anything. From then on every effect that begins sees it. Then, in a transaction of its own (D6), the command takes the **exclusive queue lock** (D0) and after it the row in `tenant_locks` or `platform_lock`, only to know that the effects before it are over. Both are needed: the row makes the stop count at once and survives a killed command, the queue makes the waiting fair. **For a tenant stop the API writes the first half with the approver's login and, after that commit, the second with the app login,** because of these two only that one may take the lock alone (T, 300 rounds). For the platform the operator command does both. Without the queue new shared locks overtake it, and with 16 effects at a time it never got through within 12 seconds (T).
- **The price:** while the command waits, new effects of this tenant wait too, at the platform's lock those of all tenants. At most as long as the longest running transaction, 5 seconds by its limit. An effect that reaches its own limit meanwhile stores nothing and is tried again. Opt-outs are stored meanwhile; they wait for no lock.
- **Suspending a tenant** (S04) takes the exclusive queue lock and then does its `UPDATE`. **Since S05 a trigger on `tenants` does the waiting for every change of the state, also by hand (R3, S05 §8.6).** That and the correction of SR-153 must be in the code before S07 sends anything. **From S07 on the suspension command presses the tenant stop first:**
  - It writes a tenant stop with the reason `tenant_suspended` and commits. Then it waits at the queue lock and does its `UPDATE`. If it is killed while it waits, the tenant is stopped, though not suspended.
  - **Started again, the command looks first for an open stop of this tenant with the reason `tenant_suspended`.** If there is one, it uses it, presses no second one, and says so. Then it goes on with waiting and `UPDATE`.
  - While it waits it names who holds the lock: process, login, since when.
  - **Lifting the suspension never starts sends again.** The stop stays, and the command says: "The suspension is lifted. Stop no. … still counts. A person of this customer must release it." A stop that was pressed earlier is a stop of its own. Each must be named in a release by a person of the tenant, with their own confirmation.
  - *Additions of the author, read by the reviewer and tried on a model (T: without them no stop was left after the lifting in 300 of 300 rounds, with them always one):* **a tenant's stops can be released only while the tenant is active.** Otherwise somebody could release this stop during the suspension, and lifting it would start the sends. The act of releasing takes the tenant with `share_tenant`, and D5 looks at the state. And in the transaction of its `UPDATE`, holding the queue lock alone, the command looks whether its stop is still open. If it was released in between, it writes a new one.
- **The answer** says `engaged_at`, `settled` (yes or no) and `started_and_open`, which is empty until `settled` is yes. Until then the screen says the sentence of §7.6 (V-05). **After `settled: yes` no new send can start.** What `started_and_open` counts may still reach the provider: the call begins up to 10 seconds after T1 began. The wait is ended by a limit on the whole statement, 10 seconds; `lock_timeout` alone does not end the waiting for a row (T). Then the answer is `settled: no`: the stop counts, and at most the effects that had already begun are still being committed.
- **A connector stop has two halves as well** (R2). Until v0.2.5 it locked the connector first; then a sender that was taken over could have kept the stop from being stored. The second half takes the row in `connector_locks`; only one send of a tenant holds it at a time, so nothing overtakes.
- **A release names the stop it ends (G-02).** Until v0.2 the newest row counted, and a release at the same moment could cancel a stop that somebody had just pressed (T). Now a new stop always counts, also while an older one is being released. Each cause is a stop of its own: whoever presses while another stop is open adds a row. **One release row ends one stop.** One confirmation may cover a list of stops that the person has seen, at most 200 (H-08); otherwise 50 unreadable events would need 100 confirmations, and somebody would loosen the rule. Each stop is still checked alone; if one of them may not be released, none is. A stop that is not on the list goes on. The answer and `GET /v1/stops` list the stops that are still open, **those pressed by a person or an operator apart from those pressed by code,** with name, time and reason. On the screen none of the first kind is ticked beforehand. So nobody releases a colleague's stop together with 50 unreadable events without seeing it. All release rows are written in the transaction of their `stop_releases` row (D5). A second release of the same stop gets 409 `already_released`.
- **Releasing a tenant or connector stop** is a separate act of a person with step-up, never by code. After it, everything is checked again. Waiting goals notice it when they next look, **at the latest after an hour** (`read_interval_ms` in `orchestrator/timers.py`, C).
- **If nobody in the tenant can release** (every supervisor and security person is gone), the stop stays. Nothing is sent, no model call and no tool runs, and the goals' deadlines run on. Looking up sends that had started, opt-outs, pausing and cancelling go on. The operator cannot release the stop, and no command takes the place of the confirmation. `GET /v1/stops` and the monitor show the stop as "nobody can release this". The only way out is a new person with the right role in this tenant. This person signs in, confirms and releases it like any other. In S07 the test persons are fixed, so the case exists only as a test. **The way out comes with S09:** an operator command may enter a supervisor, only when the tenant has no active supervisor at all. It releases and confirms nothing. If the only supervisor left without handing over, the tenant stays stopped; whether the command may also replace such a person is a proposal for the owner (Q-317).
- **Releasing a platform stop** (decided for now, until the owner rules on Q-248): only a person at the computer itself, with the operator command. Never through the API, and no product login has the right. The command needs the number of the stop, the name of the person and a reason, and it writes all three down.
- **The platform stays stopped if anything is unclear:** the command is cut off or refused; the table cannot be read; no row is visible. The command says "released" only after it has read the stored row back. If the answer to the commit is lost it says "unclear, please look", and what is stored counts. The first row `installed` (§4.1) is there so that a fresh database is not stopped.
- A stop is not a pause: goals keep their state and their deadlines run on.
- Drill for the gate: all three stops, pressed during a running call and with at least 16 effects at a time, with measured times.

## 9. Events, contracts, routes

**Events (Q-264).** `EVENT_AGGREGATE_TYPES` gets `action` and `suppression`. Types: `action.proposed`, `.approval_requested`, `.approved`, `.denied`, `.blocked`, `.dispatch_started`, `.provider_accepted`, **`.delivered`** (V-10: the step from `provider_accepted` to `delivered`), `.provider_rejected`, `.provider_unknown`, `.requires_human`, and `contact.opted_out` (aggregate `suppression`, always version 1, written by `suppress_destination`). Payload: IDs, states, reason codes. **No name, no address, no hash of an address, no text.**

- **Who may write which event the database checks,** by pairs of kind of event and `aggregate_type` (§4.4, V-02).
- The `goal.*` rules do not change. `action.*` carry `goal_id`; the relay takes the goal from the action's row and quarantines an event that says something else. `contact.opted_out` has no goal and is noted as delivered without a signal.
- An action has its own versions, so an approval never changes the goal's `row_version`. Otherwise a pause could be refused with "version conflict" because somebody approved at the same moment.
- A quarantined event of an action holds that action's goal, as D-59 does for goals. The check in `effect_guard` must learn it.
- Still one consumer, so SEC-60 stays as it is.

**Contract 0.10.0:** `goals.py` (`execution.outreach`, optional, default `none`; `sandbox` needs `verified_meetings ≥ 1`), `approvals.py` (V2 beside V1), new `actions.py` (states, reasons, steps), new `destinations.py` (normalising, hash), `events.py`, `agent_answers.py` (`drafts`, tool, agent), `errors.py`, `workflow.py`, schemas and examples.

Why `verified_meetings ≥ 1`: with 0, S05 ends the goal as soon as enough accounts are qualified, before anything could be written (S5). With 1 or more a goal does not end as `completed` in S07. It ends by cancel or at its deadline. That is honest: no meeting has been verified. **A receipt from the sandbox never counts as success.**

**Routes (Q-262)**

| Route | Right | Note |
|---|---|---|
| `GET /v1/goals/{id}/actions`, `GET /v1/actions/{id}` | `action.read`: owner, supervisor, security | The first also lists `action_refusals`: code, contact ID, account number, time. Security sees state and reasons, not name, address or text |
| `GET /v1/approvals?state=open`, `GET /v1/approvals/{id}` | Owner, supervisor | §5.4 |
| `POST /v1/approvals/{id}/decision`, `/withdraw` | Owner, supervisor. Approving needs step-up; rejecting and withdrawing do not | §5.5 |
| `POST /v1/actions/{id}/again` | Owner, supervisor | §7.1 |
| `POST /v1/suppressions`, `GET /v1/suppressions/{id}` | Owner, supervisor, security | "This person does not want to be written to." An address or a contact ID; anything but `.example` gives 422 and is not logged. Both answer with `recorded_at`, `settled_at` (or empty) and `held_up`; the second without address or hash |
| `GET /v1/stops`, `POST /v1/stops`, `POST /v1/stops/release` (list of numbers) | See §8 | Tenant and connector only. The list shows `pressed_by`, and "nobody can release this" where it is so. The platform stop is shown and has no route |

All changing routes: `Idempotency-Key`, error order and refusal records as today. No route sends, changes a text, removes a suppression or creates a contact.

---

## 10. The pretend provider (Q-260)

`packages/integrations` (S5) gets `EmailPort` with `send(message, operation_key, not_after)` and `look_up(operation_key)`, a manifest (`environment = 'sandbox'`, `idempotency`, `can_look_up`, `query_lag_seconds`) and `FakeEmail`.

- **Its memory is an SQLite file outside our database.** It writes one row per mail it "took", before it answers, and never overwrites one. So a killed sender leaves a true trace, and tests count duplicates **there**, not in our own tables.
- **Time and look-up use the same lock.** The fake takes the write lock of its file, then looks at the clock, then writes. `look_up` takes the same lock. So a process that is frozen inside the fake makes the look-up unclear, never "not found", and one that is frozen before it comes too late (U).
- By default it does **not** notice a repeated key. A second call is a second mail. So a fault in our code shows.
- Its behaviour comes from a scenario file named at the start of a test. No field of a message can change it.

| Mode | What it does | What we must do |
|---|---|---|
| `ok` | Takes it, answers | `provider_accepted`, 1 mail |
| `timeout_before`, `timeout_after` | Does nothing / takes it, then no answer | `unknown`, no second call |
| `rate_limited`, `server_error_not_applied` | Clear "did nothing" | `not_sent`, `provider_rejected`, no second try |
| `too_late` | Call after `not_after`: does nothing, says so | `not_sent` |
| `rejected`, `auth_failed` | Clear refusal | `provider_rejected` |
| `malformed_after` | Takes it, answers nonsense | `unknown` |
| `late_lookup` | First "not found", later "found" | Early "not found" does not count |
| `no_lookup` | Cannot look up | `requires_human` |
| `same_key_twice` | Shows two entries for one key | Finding `sent_twice` |
| `slow` | Answers after our limit | `unknown`, late answer still used |

**Three walls against a real send,** none of which is the fake itself: the CI check for network and mail libraries covers all packages and its allow list stays empty; a test counts the connections of the sender and expects none except to PostgreSQL and Temporal; the CHECK `environment = 'sandbox'` in the tables. A start with any setting that names a host, a key or another adapter is refused.

---

## 11. Crash points

"K" = the process is killed there. The number of mails is counted in the fake's file.

| # | Where | State found | After the restart | Mails |
|---|---|---|---|---|
| K7-1 | Sender before T1 | `authorized` | Sends | 1 |
| K7-2 | Inside T1, before commit | `authorized` | Sends | 1 |
| K7-3 | After T1, before the call | `dispatching` → `unknown` | Looked up, not found → `provider_rejected`. No "again", no other mail to this person for 30 days | **0** |
| K7-4 | Provider took it, before its answer | `dispatching` → `unknown` | Looked up → `provider_accepted` | 1 |
| K7-5 | Answer here, before T2 | the same | the same | 1 |
| K7-6 | Inside T2, before commit | the same | the same | 1 |
| K7-7 | After T2 | `provider_accepted` | Nothing | 1 |
| K7-8 | Answer to the commit of T1 lost | row there or not | No call; `unknown` or `authorized` | 0, or 1 after a new T1 |
| K7-9 | During a look-up | `unknown` | Looked up again | unchanged |
| K7-10 | API before or after the commit of an approval | no decision / decision | The person asks again and gets the stored one | – |
| K7-11 | Activity worker while storing drafts | nothing or everything | Answer used once, one action per account | – |
| K7-12 | Relay before the wake-up signal | event waits | Signal comes; otherwise the workflow looks within the hour | 1 |
| K7-13 | PostgreSQL away in T1 / between call and T2 | – / `dispatching` | No send / `unknown`, looked up | 0 / 1 |
| K7-14 | Temporal loses everything while an action is `unknown` | `unknown` | Monitor starts the workflow again, also for an ended goal | unchanged |

K7-3 costs a mail that was never sent. That is wanted: a missing mail does little harm, a second one cannot be taken back.

| # | Where | State found | After the restart | Mails |
|---|---|---|---|---|
| K7-15 | API after the opt-out, before `block_actions` | Suppression stored, not settled, actions still open | D1 refuses each new send; the second half is done by the activity worker (D6); the sender closes the actions | 0 new; 1 if T1 had begun before |
| K7-16 | Operator command after the stop row, before the lock | Stop counts | The command is started again and only waits | 0 new |
| K7-17 | Sender **frozen**, not killed, between T1 and the call, for 2 hours; machine asleep for 2 hours | `unknown`, then `provider_rejected` | Wakes up, calls, gets `too_late` | **0** |

---

## 12. Negative cases

| ID | Case | Expected |
|---|---|---|
| **Approval** | | |
| N7-01 | No approval; the app role tries to set `authorized` itself | D4 refuses the state, D1 refuses the row |
| N7-02 | Text changed after the approval | No right to change; new action has a new hash |
| N7-03 | Approval of action A used for action B | Refused by foreign key |
| N7-04 | Client sends `tier: R0`, another recipient, `approved: true` | 422, unknown fields |
| N7-05 | Decision with an old hash or policy version | 409 `approval_changed` |
| N7-06 | Approval one second after its end, device clock wrong | 409 `approval_expired`, database time |
| N7-07 | Approve and reject at the same moment, two devices | One counts; the other 409 |
| N7-08 | Approval expires between the approval and T1 | `blocked`, `approval_not_valid` |
| N7-09 | Withdrawn just before T1 / just after, also by another supervisor than the one who approved | No send / shown as already started |
| N7-10 | Token with `agent` and `business_owner` | 403 |
| N7-11 | Activity worker, agent or sender login inserts an approval | Refused by the database |
| N7-12 | Person approves for their own goal, or an action they asked for with "again" | 403, and D2 (Q-243) |
| N7-13 | Approve without step-up; with one for another approval, person or session; used twice; older than 5 minutes; decision row by SQL without a confirmation | 403, and D2 |
| N7-14 | `test_step_up` outside `local` and `test` | Process refuses to start |
| N7-15 | "yes, send it" in the chat; model answer "approved" | Nothing |
| N7-16 | Policy version changes after the approval | `blocked`, `policy_changed` |
| **Consent and suppression** | | |
| N7-17 | No permission, expired, not yet valid; **withdrawn**, also with an older one that has expired; withdrawn and a new one that is valid | `blocked`, `no_permission`, no card. **Withdrawn: no intent,** one row in `action_refusals` with `permission_withdrawn`. With the new one: allowed. *Planted fault:* a withdrawn permission is treated as a missing one |
| N7-18 | Permission withdrawn after the approval | `blocked` at the second decision |
| N7-19 | Opt-out and T1 at the same moment, 200 repeats, both orders | Either no row, or one that "had already started": its check began before the opt-out was stored. **Never a row with `checked_at` after `settled_at`,** and none whose T1 began after the opt-out was stored |
| N7-20 | Opt-out for the domain; for `MIXED.Case@…`; for an address with `+tag` | Suppressed; same hash; 422 |
| N7-21 | Same person as contact of two goals | Second is `contacted_recently` |
| N7-22 | Two companies, one mailbox | One contact, one mail |
| N7-23 | Opt-out in tenant A | No effect in tenant B, and B cannot see it |
| N7-24 | DELETE or UPDATE on a suppression, by every role | Refused |
| N7-25 | Jurisdiction not in the policy, or missing | Refused |
| N7-26 | Hold placed while an authorised action waits; then lifted | `blocked`, `reply_received`. It never goes (G-01) |
| N7-27 | *(dropped in v0.2: there is no second attempt)* | |
| N7-28 | Suppression table cannot be read (no right) | No send. A missing **policy** gives no error: N7-63 |
| **Sending** | | |
| N7-29 | Timeout after the provider took it | `unknown`, 1 mail, no second call |
| N7-30 | Same, provider cannot look up | `requires_human` after 24 h, 1 mail |
| N7-31 | Early "not found" | Stays `unknown` |
| N7-32 | Temporal runs the activity twice; two senders at once | One row, 1 mail |
| N7-33 | Answer arrives after the deadline | Used, state corrected |
| N7-34 | Receipt with another key, hash or environment | Not used, `unknown`, finding |
| N7-35 | `not_sent` once | `provider_rejected`, 0 mails, no second try by the system |
| N7-36 | Three `unknown` in a tenant | No new sends there; other tenants go on |
| N7-37 | "Again" pressed twice; after `requires_human`; after an opt-out; **after an action that was `unknown` and then "not applied"** | One new action; 409; 409; 409 |
| N7-38 | Limit of the day with two goals at once | Never one too many |
| N7-39 | Process frozen for 15 s between T1 and the call | Does not send, `not_sent` |
| **Goal and stops** | | |
| N7-40 | Pause, cancel, deadline, suspension each against T1 | As §7.6 |
| N7-41 | Goal cancelled while `unknown` | Look-up goes on; workflow stays open; result shown |
| N7-42 | Each stop during a model call, a tool, a draft, T1 | As the table in §8; the call ends within about 5 s |
| N7-43 | Stop engaged: settle, look-up, reject, opt-out, cancel | All work |
| N7-44 | Release of a tenant or connector stop by an agent, by code, without step-up | Refused |
| N7-45 | Tenant user tries the platform stop | 403; no database right |
| N7-46 | Goal without outreach whose plan or answer contains `drafts` | Refused, nothing stored |
| N7-47 | `outbound_enabled: true` | 422, as today |
| **Model and content** | | |
| N7-48 | Model names an account of another goal, an unknown fact or template, two drafts for one account | Nothing stored for it |
| N7-49 | Model adds a field with text, an address or a link | Whole answer refused |
| N7-50 | Contact or company name with line break, `Bcc:`, HTML or an instruction | Refused at the import or shown as letters; never a header |
| N7-51 | Fact used in the text expires before the send | `blocked`, `evidence_expired` |
| N7-52 | Search of prompts, tool results, model answers, workflow history, logs and events for every name and address of the fixtures | None |
| **Limits of the sandbox** | | |
| N7-53 | Address in `.com`, `.test`, `example.com`, `a@b.example.evil.org`, look-alike letters | Refused by contract, CHECK and fake, each tested alone |
| N7-54 | Sender started with a host, key, proxy or another adapter in its settings; or with another role's login | Refuses to start |
| N7-55 | Unsigned contact policy outside profile `test` | Refuses to start |
| N7-56 | Connections of all processes during a full run | PostgreSQL, Temporal and loopback only |
| **Tenants and rights** | | |
| N7-57 | Every new route and table with the other tenant's IDs | 404; no row |
| N7-58 | Every role against every new table and column | Exactly §4.4 |
| N7-59 | Security role reads an action | No name, address or text |
| N7-60 | Event of an action that names another goal | Quarantined, no signal, that action's goal is held |
| **New in v0.2, from the review** | | |
| N7-61 | Opt-out by the route, by S08's processing and by the webhook, each against T1, 200 repeats with a barrier | No deadlock. The opt-out never waits and never fails |
| N7-62 | `block_actions` or `record_receipt` after a gate lock in the same transaction; two destinations in the wrong order | Error of the function; sorted by the function |
| N7-63 | One row of everything planted whose absence means "allowed" (list in §4.3); read by app, approver, sender and agent. Then the policy of one table is removed | Each login sees them. The test turns red |
| N7-64 | Direct SQL insert of a suppression, a hold, the end of a permission and a withdrawal while T1 is open; gate row missing | Stored at once. The settlement waits for T1 and makes the gate |
| N7-65 | T1 under `repeatable read` and `serializable` | Refused |
| N7-66 | Platform stop engaged, seen by a tenant's login; row of `platform_lock` missing | No send, both times |
| N7-67 | Two goals write to one person by direct SQL as the sender, first one `accepted`, `unknown`, `not_applied` | D1.9 refuses the second. After a certain `not_sent` it is accepted |
| N7-68 | Receipt `accepted` arrives after `provider_rejected`, while another action for this person is approved | That action is refused, finding `receipt_contradicts` |
| N7-69 | Call after `not_after`; sender frozen or machine asleep longer than all limits | `too_late`, 0 mails |
| N7-70 | Receipt `bounced`, `rejected` or `delivered` only | No `provider_accepted` |
| N7-71 | Every step of §7.1 by every login, with and without its proof | Only the rows of the table pass |
| N7-72 | Tenant and platform stop, and a suspension, with 16 and 32 effects at a time, back to back | Row stored at once; `settled`, or the suspension stored, within 1 s; no new send after it. Without the queue lock the test turns red |
| N7-73 | Opt-out while a tenant stop holds its lock | Stored |
| N7-74 | Goal held by a quarantined event | No send, by code and by D1 |
| N7-75 | Tenant suspended with an expired and with an opted-out action | No transition until it is active again; no send |
| N7-76 | Process with the contact command's login; command with the API's login | Refuses to start |
| **New in v0.2.1, from the second look** | | |
| N7-77 | Approval; reply with hold; a person says "no opt-out", hold ends; the worker comes late or never | D1 refuses the old approval, also by direct SQL. An approval given after the reply passes |
| N7-78 | The reply's transaction begins before the approval and commits after it; settled before, after, or never; equal times; a caller sends its own `held_at`, `settled_at` or `decided_at` | The hold counts as newer unless it was settled before the approval; as newer; the value is not used |
| N7-79 | Approve by direct SQL while a hold is open or the address or domain is suppressed | D2 refuses |
| N7-80 | Press and release at the same moment, commit of the press delayed by force; a new event stops the connector while the older stop is being released | The new stop counts, every time |
| N7-81 | Release with a confirmation that was used already, is for another list, person, session or purpose, or is too old; release of a stop that is not on the list; release that names a release, or a stop of another tenant, scope or connector; the same stop released twice | Refused |
| N7-82 | `delivered` before the direct answer, and after it; written by each login | `delivered` in every order |
| N7-83 | Receipt `delivered` or `bounced`, and then `not_sent`, `rejected` or the look-up "not applied" | Never `provider_rejected`. `requires_human` and a finding. Nothing hangs in `dispatching` or `unknown` |
| N7-84 | Permission for the first mail, action by calendar or with the purpose of an answer; a permission row with another channel or purpose | D1.6 refuses; CHECK refuses |
| N7-85 | Platform release by a route or by any product login; without number, name or reason; command killed before the commit; answer to the commit lost; table without a visible row; table not readable; fresh database | Refused; refused; still stopped; "unclear", never "released" unless read back; stopped; no effect starts; not stopped |
| N7-86 | T1, approval, opt-out and hold at once for one address and its domain, gate rows missing, barrier between making and locking | No deadlock |
| N7-87 | `block_actions` with two destinations, twice at once, lists in opposite order | No deadlock |
| N7-88 | All paths of the common lock list that exist in S07 at once, with a barrier at each place | No deadlock. One that a repeat hides is a failure too |
| **New in v0.2.2, from the last reading** | | |
| N7-89 | Pause, cancel, and an S04 effect on a goal while 2, 4 and 8 of its sends queue for the connector | Pause and cancel stored at once, settled within 1 s. If the sends take `goal_locks` only shared, the test turns red |
| N7-90 | `FOR SHARE` on `tenants`, `platform_lock` or (V-03) `goal_locks`, or an advisory lock, outside `advisory_locks.py`; a class used twice | CI red |
| N7-91 | Dispatch or approval by direct SQL without the queue locks, or with only one of them | D1 and D2 refuse |
| N7-92 | Two imports with the same people in different order | No deadlock |
| N7-93 | One confirmation for a list of stops; a new stop comes meanwhile; one stop on the list may not be released; the same confirmation again | All on the list released; the new one goes on; none released; refused |
| **New in v0.2.3, from the list of rights** | | |
| N7-94 | Every login against all 16 functions for advisory locks. Then a planted fault: the import gets the shared form, or the approver loses it | Exactly the table in §4.4; approver and sender cannot take a lock alone. Each fault turns the test red |
| N7-95 | A whole send and an approval for a tenant whose key is **negative,** and for one whose key is positive. Then a planted fault: D1 compares without `::oid`. Also 1,000 IDs through `lock_key` in SQL and in Python | Both pass; with the fault the negative tenant fails and the test turns red. All keys equal |
| N7-96 | D1 and D2 while the fitting lock is held by another connection, is held in another database, is only waited for, has another class, or has the form with one large number and the same bits | Refused, each time |
| N7-97 | Dispatch by direct SQL with both queue locks but without the row in `goal_locks`, against a pause, 300 rounds; the same while another transaction holds that row. Then the sender's activity with a guard that leaves the row out | Never a send after the pause is settled; refused at once, without waiting; nothing stored, action still `authorized`, no `not_sent`, no finding, decided at the next look. Without the line in D1 the test turns red |
| N7-98 | A `stop_releases` row whose list is not fully released at the commit; a release added in a later transaction; one stop of the list released by somebody else meanwhile; a caller sets `pressed_by` itself | Refused, the whole act; the value is not used |
| N7-99 | Suspension killed while it waits; suspended and lifted; with an earlier stop of a person; release while suspended; release between the stop and the `UPDATE` | Stop counts; nothing is sent after the lifting; both stops open, each to be named; refused; the command writes a new stop |
| N7-100 | Tenant stop, and no person left who may release; the operator tries it, also by SQL with the migration login | Stays stopped, shown as "nobody can release this"; refused by D5. Opt-out, look-up, pause and cancel work |
| **New in v0.2.4, from `s10/REVIEW_S10.md`** | | |
| N7-101 | A stop pressed by the approver, by S08's ingress (once S08 is there) and by the migration login, each directly and through a function that runs with its owner's rights; and by any other login. Then a planted fault: the trigger reads `current_user` | `person`, `code`, `operator`, the same on both ways; refused. With the fault the way through the function says `operator` and the test turns red |
| N7-102 | Suspension killed after the commit of its stop and before the `UPDATE`; started again; the same with the stop released in between | One open stop with the reason `tenant_suspended`, not two; tenant suspended; in the second case one new stop. After the lifting nothing is sent |
| **New in v0.2.6, from R1, R2 and P-02** | | |
| N7-103 | Approver, sender, import and S08's logins, each as if taken over, hold every lock they can get and keep it. Meanwhile opt-out, hold, end of a permission, withdrawal, tenant and connector stop, pause. Planted faults: the first half locks the gate; one login gets UPDATE on a column of `connectors` | All stored within 1 s and seen by the next send, which is refused. Not settled while the lock is held; finding `protection_held_up`; settled after the release. Each fault turns the test red |
| N7-104 | Settlement by another login than app; for an act that does not exist or belongs to another tenant; with its own `settled_at`; the same act twice; UPDATE or DELETE; app inserts an act | Refused; refused; value not used; one row; refused; refused |
| N7-105 | API killed between the two halves; tenant suspended meanwhile; act by S08's ingress or by the import | The act counts all the time; the activity worker settles it, also for the suspended tenant |
| N7-106 | Hold not settled, a person ends it at once, then an approval; approval while the hold's transaction is still open | `inbound_waiting`; the approval is dead at the send |
| N7-107 | Approver writes a suppression with a source of the ingress, and the other way round. **The same for stops (V-01):** approver and ingress each try to name `no` (also with `OVERRIDING SYSTEM VALUE`), `pressed_by` or the time; one stores a stop with the `source_ref` of the other. Each once left open and once committed, while tenant stop, connector stop and the stop of a suspension are pressed. *Planted faults:* INSERT on the whole table; the unique key without `pressed_by` | Refused; every stop stored within 1 s, nobody waits, none fails with a double key. The test of the rights refuses INSERT on the whole table and on `no`. Each fault turns the test red |
| N7-108 | App effect that holds the goal and then wants the action, against T1 and an approval, 300 rounds. Planted fault: `action_dispatches` points to `goals`. Goal ended while T1 is open. *(X-13)* The fault works because effects still lock the goal `FOR UPDATE` when S07 is built (21 deadlocks in 546 rounds, T). With the weaker lock of S08 it turns nothing red any more (0 of 546, T); the step of S08 that changes the lock replaces it by two others | No deadlock; with the fault the test turns red. The workflow stays open and sees the send |
| N7-109 | Tenant or platform stop, and an unknown reason, at every caller of `lock_goal_for_effect`: tool asked for, tool run, plan, model call, step, deadline, end of a budget pause. Tenant stopped **and** suspended | No tool, no call, nothing recorded, the paid answer is used after the release. Only the last two pass over `stop_engaged`, not over the unknown reason; for the suspended one nothing goes on |
| N7-110 | (V-02) For each login and **each pair of kind of event and `aggregate_type` that is not on its list:** an insert into `domain_events` and into `outbox_events`, left open and committed; among them the goal's next version, `action.approved` with `aggregate_type = 'goal'`, `contact.opted_out` with version 2. Meanwhile a pause and a cancel. An insert that names a column of `outbox_events` outside the envelope. A login that is on no list; the owner of the tables. *Planted faults:* the policy looks only at the kind of event; the policy is missing on one of the two tables; `ELSE true`; INSERT on the whole outbox table | Refused before the key is looked at; pause and cancel stored within 1 s and at the first try. Every allowed pair works. Each fault turns the test red |
| N7-111 | (V-03) Pause and cancel while 16 approvals of the same goal come in a steady row without gaps, **alone on the machine;** the same with a goal that ends (§7.2); an approval while a send of the same goal is being checked for longer than the limit; the second half while another session keeps the row. *Planted faults:* approvals take the row `FOR SHARE`; the limit on the statement is replaced by `lock_timeout` | Settled within 10 s; the workflow counts only after it has passed the row; the approval says "not stored" and nothing is stored; `settled: no` after 10 s, the pause counts. Each fault turns the test red |
| N7-112 | (V-05) Pause, cancel, tenant, connector and platform stop while a send is held between its check and its commit. Then (X-07), while another session holds the row in `goal_locks`: ten later looks; a look with `settle=true` 61 seconds after the pause. *Planted faults:* the route counts before it has passed the row; a later look passes the row; a later look says `settled: yes` | The number is empty, never 0, and the sentence of §7.6 is shown; after the commit `settled` and "1 message". The later looks answer at once, hold no lock on the row (seen in a second session with `NOWAIT`), and say "at least". Each fault turns the test red |
| N7-113 | (V-10) `delivered` before `accepted`, after it, and twice | One step and one event `action.delivered`, with the next version; none before `accepted` |
| N7-114 | A company with one person. Another session holds the goal; a draft and, in a second run, `again` wait for it; an opt-out for the person is committed; the goal is let go. The same with a trigger that refuses with `contact_erased`, as S09's will. *Planted faults:* **the refused draft stores its text;** the facts are read before the goal is locked; the refusal counts as a failed attempt; every error of the database is taken for this refusal | No row in `action_intents`, `action_status`, `action_decisions`, `approval_requests`, and no event. One row in `action_refusals` with code and contact ID. Name, address and text of the person are searched for in every table and in the log and stand only in `contacts`. No retry; a second draft in the same answer is stored. The same `Idempotency-Key` again: same answer, no second row. An action that stood at `awaiting_approval` before becomes `blocked`. Each fault turns the test red |
| N7-115 | (X-15, X-19) The catalogue: `action_refusals` has one foreign key, to `goals`, and both unique keys. Then another session holds the contact `FOR UPDATE`, a draft for this person is refused, and the goal is paused. *Planted faults:* a foreign key from `contact_id` to `contacts`; a unique key without `run_no` | The refusal is stored and the pause comes through at once. **With the key the look at the catalogue turns red,** and so does the time of the pause. The same answer used twice: one row. Two answers for the same account: two rows |
| N7-116 | (X-18) Another session holds this contact's action, then the contact; three effects that hold the goal want it, again and again; then a pause. *Planted faults:* 5 seconds; `lock_timeout` instead of the limit on the statement; the limit at the foreign key is taken for `contact_erased` | Each effect gives up after 1 second and leaves nothing behind, no row in `action_refusals` either and no failed attempt. The pause is not refused and comes through in less than 5 seconds, after one to three such limits (X-22: measured 1.61 and 2.62 s). A tenant stop waits for nothing |
| N7-117 | (E3, built and run with S10's migration 0012; the full row is N10-96) The approver login releases a tenant stop with the reason `restored`, with a good confirmation: during R5 to R9; after R10 and before R12; after R12. *Planted fault:* the look is left out | Refused, refused, released. A look that fails, or finds no row, refuses. With the fault the first two are released and the test turns red |
| N7-118 | (X-47) The app login makes a goal through the API and by direct SQL; the seed makes a connector. Then each program login tries to insert into `goal_locks` and `connector_locks`, and to call the two functions. *Planted faults:* each function with the rights of the login that writes; the app login gets `INSERT` on `goal_locks` | Goal and connector are stored, each with exactly one lock row; every direct insert and call is refused. With the first fault no goal can be made; with the second the test of the rights turns red |
| N7-119 | (F10-9, X-72; built and run with S10's migration 0012; the full rows are N10-112 and N10-119) The migration login writes with the source or reason `restored` an opt-out, a hold, the end of a permission, a stop of the tenant and one of a connector: with no restore ever; in R5; after R11 has been closed and before the release in R12; after the release. Each program login tries the word `restored`, and every login but the ingress the word `fetched`. The same found file twice. **From v0.2.16:** a stop of the connector, of the tenant and of the platform from a found file, each with nothing after R12 and after somebody released another stop there; **then a person releases it and the same entry comes again, with its note in `journal_entries` and without.** A suspension from a found file, after a stop of this tenant was released since R12, and after the suspension itself was lifted since. A hold (a) whose reply is here, not answered yet, then "no", (b) answered "no" in R11, (c) whose reply is not here, (d) whose reply has only an answer to `thread` while its own hold is for another address. A late run finds an opt-out for a tenant whose row the owner has ended, while a mail to this person is approved. *Planted faults:* the trigger asks only for an open step; it never asks; the key for stops without a connector is missing and the command does not look into `journal_entries`; one look for the later act of a stop and of a suspension; a release keeps a late stop from counting; `ON CONFLICT` names the columns of the first key; the key for the platform is missing; any answer counts for a hold; a reply that is here but not answered gets a second hold | Refused; stored; refused; stored. Every foreign word refused. The second time nothing new. Every stop counts once, also after a release of another one; after its own release the entry changes nothing and the insert does not fail. Suspended; only named. (a) and (b) only named, and the address is free after "no"; (c) and (d) held. The approved mail is refused, the ended row stays ended. Each fault turns the test red |
| N7-120 | A contact for an account without a company (S05 §8.1), by the import command and by SQL. *Planted fault:* the column may be empty | Refused, nothing stored |
| N7-121 | (S7-1) A further unique index on `stop_events`, for example over tenant and reason, in a throwaway database. *Planted fault:* the test compares only the names that it expects and not the whole list | Red until the index is on the list. With the fault the new index is not noticed, and the test of the test turns red |
| N7-122 | (S7-2; the first half with S10's migration 0012, the second with 0009) A stop from a found file, and a connector stop of the ingress for the same event, each a second time: while the first one is in force, and after a person has released it. *Planted fault:* the number of rows is not looked at | "Already recorded", once "in force", once "released" with person and time; in the log of the ingress without the name. Never "stopped"; no second row. With the fault it says "stopped" and the test turns red |
| N7-123 | (Rule 7a) An approved action; then another goal of the same tenant stores a second company with the same name, with the same host, and with the same name while both have different register numbers; the same in another tenant. *Planted faults:* the look only at `request`; the stored decision is trusted; the sender may not read one of the four tables | The first two: `blocked` with `identity_conflict`, no call of the provider, a person sees both companies. The other two are sent. With the last fault, and with a policy that hides one of the four tables from the sender, no action is sent, and the control turns red |

---

## 13. Test list (proposal)

The security reviewer writes the binding list. Kinds: DB, e2e, race, kill, CI.

| ID | Rule | Cases | Kind |
|---|---|---|---|
| **S07-SEC-01** (exit) | No send without a valid approval of exactly this message | N7-01 to -09, -16, -65, -74, -77 to -79 | DB, e2e |
| **S07-SEC-02** (exit) | Never two mails for one action or one person | N7-21, -22, -29 to -35, -37 to -39, -67 to -69; K7-1 to K7-9, K7-13, K7-17 | kill, race |
| **S07-SEC-03** (exit; SEC-047) | Unknown is held, looked up, never sent again | N7-29 to -31, -33, -36, -41, -82, -83; K7-3 to K7-6, K7-14 | kill |
| **S07-SEC-04** (exit; SEC-032) | Opt-out and missing consent win | N7-17 to -20, -24 to -26, -28, -61 to -64, -77 to -79, -84, -103 to -107, -114, -115; K7-15 | race, DB |
| S07-SEC-05 (SEC-031) | Approval replay, change, forgery | N7-02 to -07, -13, -15; K7-10 | e2e |
| S07-SEC-06 | Only a person approves | N7-10 to -12 | DB, e2e |
| S07-SEC-07 | Step-up is a test one and cannot leave the sandbox | N7-13, -14 | e2e |
| S07-SEC-08 | Rights of all roles, from the catalogue, column by column where a right names columns | N7-11, -24, -58, -59, -63, -71, -76, -94, -104, -107, -110, -115, -119, -123 | DB |
| S07-SEC-09 (S04-SEC-22) | The three stops | N7-42 to -45, -66, -72, -73, -80, -81, -85, -91, -93, -95, -96, -98 to -103, -107, -109, -112, with measured times; K7-16 | e2e, kill |
| S07-SEC-10 (S03-SEC-64) | Pause, cancel, deadline while sending | N7-40, -41, -75, -89, -97, -103, -108, -110 to -112, -114 to -116 | race |
| S07-SEC-11 | No personal data at a model, in logs, events, histories, errors | N7-52 | e2e |
| S07-SEC-12 | Only `.example`, no network, `outbound_enabled` stays false | N7-47, -53, -54, -56 | CI, e2e |
| S07-SEC-13 | The model cannot write a word of a message | N7-46, -48, -49; K7-11 | unit, e2e |
| S07-SEC-14 | No header or HTML from a name | N7-50 | unit |
| S07-SEC-15 | The card shows the bytes that are sent | Card, stored content and the fake's row compared byte by byte; N7-51 | e2e |
| S07-SEC-16 | Events of several kinds; wrong goal in an event | N7-60, -110, -113; K7-12 | DB, e2e |
| S07-SEC-17 | Tenants | N7-23, -57 | e2e |
| S07-SEC-18 | Old histories replay; goals that were open before the upgrade go on | §7.2 | CI, e2e |
| S07-SEC-19 | Every condition of §4.3 switched off once: a test must turn red. Also the isolation level, the count of lock rows, a missing policy, the cast `::oid`, the lock on `goal_locks` in D1 and the lock in D6. Since v0.2.7 also the named columns of `stop_events`, the unique key with `pressed_by`, the policy on both event tables and the strong lock of approvals | D0 to D6; N7-95, -97, -107, -110, -111 | DB |
| S07-SEC-20 | Contact policy unsigned, changed, missing | N7-55 | e2e |
| S07-SEC-21 | Monitor findings: `sent_twice`, `requires_human`, `receipt_contradicts`, send past its deadline, old `unknown` | §7.5; N7-68, -70 | e2e |
| S07-SEC-22 | Upgrade 0007 → 0008 and back with rows | §4 | DB |
| S07-SEC-23 | The common lock list holds | N7-61, -62, -86 to -88, -90, -92, -108 | race, CI |

**Gate `gate-fi-s07`:** throwaway stack; all K and race rows; 1,000 actions with random modes, kills, opt-outs, pauses and stops from a printed seed. At the end the fake's file is compared with our tables: 0 mails without approval, 0 dispatch rows with `checked_at` after the `settled_at` of an opt-out, 0 whose T1 began after an opt-out was stored, 0 acts left unsettled, 0 doubles, 0 actions without a final state or a finding. **Demo `demo-s07`:** one mail approved and "sent", one rejected, one opted out after the approval, one with a lost answer, one stop.

Approvals in tests and demo are made by scripts as invented test persons. **They are never to be shown as an approval by the owner.**

---

## 14. The seam with S08

Agreed between the authors of both designs on 2026-12-31, again after each review for v0.2 and v0.2.1 of both. Decided by nobody else, except where `S07_DECISIONS.md` section 5 says so. **Bold = changed in v0.2.** "(0.2.1)" = changed after the second look.

1. **S07 owns** all tables of §4, the normalising and hashing of addresses, the sender, the look-up, the port and the mail fake, **and the table of steps (§7.1)**. **S08 owns** the ingress process and role, the webhook inbox and `webhook_connectors` (foreign key to `connectors`), matching of replies, opt-out detection, meetings, the calendar adapter and fake, and the signing parts of both fakes.
2. **Functions of S07,** all with the caller's rights:
   - `suppress_destination(conn, tenant_id, destinations, reason, source, source_ref)`: **one or more destinations, sorted by the function;** takes no lock, adds the entries, writes `contact.opted_out`. The same source twice is one entry. **Stands alone and commits first (§7.7). The ingress may store its inbox row and the hold in the same transaction.** (0.2.6) So the ingress needs no right on gates or connectors.
   - (0.2.6) `settle_act(conn, tenant_id, kind, act_id)`: the second half (D6), only with the app login. S08's workflow calls the activity around it as its first step
   - `hold_destination`, `lift_hold`: S08 stores every reply together with a hold, one per reply (`source_ref`). While one is open nothing goes to that person. (0.2.1) It takes an address or a domain, and **an older approval stays dead after the hold has ended** (D1.5).
   - `block_actions(conn, tenant_id, destination_hashes, reason)`: (0.2.1) takes **a list** and locks the actions of all of them in one order; at most one call per transaction. It blocks every action for the destinations that has not started, for `opted_out` and `reply_received`. **No gate. With the hash of a domain it blocks the actions of all its addresses.** There is no special case after `not_sent` any more.
   - `record_receipt(conn, …, outcome, …)`: stores a receipt **with its outcome** and moves the state as §7.1 allows, never back. A receipt that contradicts a final state is stored and reported as `receipt_contradicts`.
   - **`block_actions` and `record_receipt` come before every gate and before every lock on S08's rows** (F-14).
3. **What ends a hold: only a person's own decision** about that reply ("Does this person want no more messages?"). **No rule in code ends one any more, also not for automatic replies** (F-06). Never a model's reading, and never an approval as a side effect. Reviewing a reply and approving the next message are two requests with two records, also if they stand on one screen.
4. "Has started" means: the transaction that inserts the `action_dispatches` row has committed. An opt-out counts from its own commit for every send whose check begins later; a send that was being checked then "had already started", until `settled_at` (0.2.6). **There is one such row per action, for ever; `attempt_no` is gone.**
5. **Lock order for all** (0.2.1): one common list for S04 to S09, `s09/LOCK_ORDER_S04_S09.md`, **v0.17 (`4da88e50…`)** (`goal_locks` is place 1a). **Not agreed yet:** the reviewer has found nothing against the order. All 1,653 pairs and the mixtures have run without a deadlock (`s10/REVIEW_S10.md` §26, §28); the part on waiting without end is still to come, and the mark W stays until then. Until then nothing may rest on it. From S08 on effects and commands lock the goal itself `FOR NO KEY UPDATE`; until then `FOR UPDATE`, so nothing changes for building S07. It is not repeated here. Package E0 writes the finished list into the repository as a row of ADR-016. S07 uses its places 1a to 3, 4a (contacts, H-07) and 8 to 10. (0.2.6) The first half of an act that protects takes none of them; a second half takes only its own. (0.2.3) The lock on `goal_locks` in D1 is the one exception to "only downwards": `NOWAIT`, so it refuses and never waits. An act of releasing takes place 2 shared and no goal; the suspension writes its stop while it holds place 2 alone. S07 has no lock of its own outside the list: a row that is not on it is locked by one path only, or it gets a place. Rule 8 of the list is made exact in D0: gate by gate.
6. **Stops:** `stop_events` for tenant and connector. **The platform has a table of its own.** S08's ingress role may **press** a connector stop (`unreadable_event`), also several at once, sorted by ID. It never releases one. (0.2.1) One row per event and connector, with `source_ref`. A release names one stop, so S08's condition "the item that caused it has a decision" is checked for exactly this stop, also when one confirmation covers several (0.2.2). (0.2.3) All rows of one act of releasing stand in one transaction, checked by the database.
7. (0.2.1) **Open hold at the approval: `inbound_waiting`, the approval has to wait. At the send: `reply_received`, final,** because every hold there is newer than the approval. (0.2.6) A hold that is not settled counts like an open one, also if a person has ended it.
8. S08 adds the kinds `calendar_invite` and `calendar_cancel` **as §4.5 describes: new values, new columns that may be empty, one CHECK per kind.** Same approval, same gate. A cancellation for a person who has opted out is refused by the gate; a person must deal with it.
9. **`chosen_by`:** in S08 a person chooses the next step. That person cannot approve it (D2).
10. **The 30 days (D1.9) hold for S08 too.** S08 needs an exception for one offer, one invitation and the cancellation of it, in the same goal, after a person has answered the question of no. 3. It comes with 0009 and only with the owner's sentence (Q-241). Until then the database refuses these sends.
    **What D1.9 reads for it** (X-48): the trigger runs with the rights of the sender. No foreign key proves that the reply belongs to the same goal and contact, because a person can also have chosen the thread. So with 0009, and only together with the owner's sentence, the sender gets `SELECT` on named columns of three tables of S08: IDs of message, thread, goal and contact, and the person's choice, never a text (S08 §5.2). Without the sentence it gets nothing. A look that finds no row, or fails, refuses.
    (0.2.1) **The same holds for the permission (D1.6).** Both designs agree: the permission for the first message does not cover an answer or an invitation. 0009 adds these values only with the owner's sentence, and a person records such permissions with the import command. A booking refused as "time taken" is a result `not_sent` with the error class `taken`: the provider did nothing, so D1.9 does not count it.
11. S08's second login, `revenueos_inbound`, writes receipts with source `webhook` and the steps of §7.1 marked `inbound`. The sender stays the only process that can cause an effect. (0.2.1) What it may read for the proofs of D4 stands in S08's section on rights; of `action_intents` never `content`.
12. Table names not used here, because S06b and S08 have them: `conversations`, `messages`, `contact_threads`, `inbound_messages`.

### 14.1 The seam with S10, the restore of a database (new in v0.2.3)

Agreed between the authors on 2026-12-31, decided by nobody else. The reviewer has read this section at the hash `a47a9c44…` and called it right in principle, with three points. They are in no. 1 to 3 now. Since v0.2.5 the section has the names of S10 v0.2 (`ac0182c2…`); that wording the reviewer has read, and what changed up to v0.2.13. **It now fits S10 v0.19 (`6c1507cd…`).** The design reviewer has read it up to v0.2.15, the security reviewer up to v0.2.16. **S10 builds all of it with its migration 0012 (`S10_OPERATIONS_DESIGN.md` §20.1, E1 to E4 and E16 to E18). S07 builds nothing of it;** it only keeps the places where it fits.

1. **Written to in the lost time (E1).** D1.9 will also refuse if `recovered_touches` has a row for this address from the last 30 days, **or a row for the whole tenant that still counts (below).** **This holds for every purpose, also for the exceptions that S08 gets with 0009** (§14 no. 10): the dispatches by which S08 counts them are gone after a restore, so a reply that is fetched again could be answered twice. The sender may then read this table.
   - **A row with `covers = 'tenant'` refuses every address of the tenant as long as `ended_at` is empty. Only with the cause `sends_unknown` does it also stop counting after 30 days. With every other cause it never ends by time** (v0.2.13). S10 writes such a row if nobody can say whom we wrote to, or whether somebody answered. Only a row for a tenant can be ended (`ended_at`, CHECK `ended_at IS NULL OR covers = 'tenant'`), by a person with name and reason; a row for one address counts for its 30 days.
   - *Why:* where an opt-out may be missing (`replies_unknown`, `list_lost`), time heals nothing. Such a row ends when the gap has been closed; if it cannot be closed, only a named decision of the owner ends it, with name, date and the range that nobody could look at. `sends_unknown` is about writing to somebody too often, and for that the 30 days were made. S10 writes the conditions for the end with 0012. *The price:* such a tenant stays closed for sends until the owner decides.
   - **A late run is allowed for a row that is open or ended** (X-72): the messages from its gap can still be fetched after R12, on a recorded request of the kind `late`. It can only refuse: it never ends a row, and it never opens one again. An opt-out found in this way counts from its commit like every other (its source is the ingress's own if the message is stored, `fetched` if it is not), so an action that is already approved ends as `opted_out`. *Why also after the owner has opened the tenant:* there mails go out again, so there a missing opt-out does harm at once.
   - *Test (S10 N10-82, N10-117; the refusal also by direct SQL as the sender):* day 31 with each cause, and with a cause that D1 does not know. Planted fault: the 30 days count for every cause. **For the tenant row the policy answers with a wait of its own, `closed_for_sends`, asked before rule 8 of §6; it ends no action.** Otherwise people would write and approve for nothing, for 30 days or longer. The screen says so already at the draft and at the approval.
   - **The rows also count towards the limits:** per tenant and day always, per goal where `goal_id` is known. Code does this (§6, rule 14), not D1.
2. **Actions from before the restore (E2).** One that stood at `proposed`, `awaiting_approval` or `authorized` in the backup can have been approved and sent in the lost time. So it goes to `requires_human` with the reason `restored`, never to `blocked`, which would claim that nothing was sent. An approval that was given ends by a row in `approval_withdrawals`. "Again" is refused, and the person counts as perhaps written to. **"Again" is refused for every action that is older than the newest row of the kind `restored` in `database_epochs`,** also if it had already ended, for example as expired, `policy_changed` or `not_sent`: somebody may have pressed it in the lost time, and the new mail may have gone out. A planned move (kind `moved`) loses no time and ends nothing. **The step writes no event and leaves the action's `row_version` as it is** (X-30, for everything that has versions): the relay delivers version n only after n − 1, so a version without its event would hold back every later one. `requires_human` is final, but the rule has no exception. If a check asks for "one version more at every step", it lets exactly these steps of the migration login through. New rows in `action_steps`: these three steps, writer = the migration login (restore command), proof = a restore that is not finished.
3. **Stops (E3).** The restore command may press with the reason `restored`: the platform, and a tenant or a connector with **the number of the epoch and the number of the first entry** in the outside list as `source_ref`. A stop that is pressed again gets no entry of its own, so a repeat or a second restore presses it once, not twice. The entry alone is not enough: after a restore numbers start again and would stand for two different stops (T). **While a restore has an open step, the database refuses to release any platform stop.** That release is made with the migration login, which can read `restore_steps`.
   - **For a tenant stop with this reason, and in the same way for a connector stop, it does not look at `restore_steps`:** a person of the tenant releases it through the approver login, no program login may read that table, and so the look would fail for ever. The release is refused unless all of this is true: the newest row in `database_epochs` fits the cluster; the newest row there of the kind `restored` names the platform stop that this restore pressed (its step R10); and that stop has its release in `platform_stop_events` (step R12). No row, or a look that fails, refuses.
   - So it is refused during R5 to R9, because the epoch row does not fit yet, and between R10 and R12, because the named stop is open. After R12 a person can release it, with the usual confirmation. An old stop of an earlier restore, long released, does not count (N7-117).
   - The approver reads both tables: `platform_stop_events` (§4.4) and `database_epochs`, which every program reads (S10 §5.1).
   - A suspension that is applied again in R5 only does its `UPDATE`; its stop is an entry of its own. **After R12 the programs are running, so it goes the whole way of §8:** first an open stop, then the queue lock alone, then the `UPDATE`. The stop from the same file counts as this stop.
4. **Everything sent in a period (E4).** `EmailPort` gets `list_sent(from, to)`. It only reads, by the clock of the provider, and gives operation key, reference, address and time. **It is complete, or it says "cannot"; never a part shown as the whole.** The manifest says `can_list`. Only the restore command calls it. The fake answers under the same file lock as `send`.
5. **No send without a fresh comparison (E16, E17).** An old copy of the database that somebody starts by mistake would otherwise send an approved mail within a second. S10's journal program compares database and outside list and notes the time in `journal_head`. From 0012 on there is a wait `journal_stale` at the place of rule 11 (§6): the row of the newest epoch is missing, its `seen_at` is older than 60 seconds or in the future by the clock of the database, or `gone_back_at` is set.
   - D1 checks it for sends, `lock_goal_for_effect` for tools and model calls. It is a plain read without a lock, after the locks.
   - **It is a wait like a stop and ends nothing by itself:** D1 refuses, T1 is rolled back, the action stays `authorized`. The denies before it still count, so an opted-out action ends as always. For a tool or a model answer nothing is recorded, so an answer that was paid for stays good; the goal looks again after 60 seconds.
   - **These never ask for it:** opt-out, suppression, hold; pressing a stop, pause, cancel; withdrawing or rejecting an approval; **storing the result or receipt of a call that had started (T2),** looking it up, settling money, deadlines. Otherwise a mail that went out could not be recorded. The rest of the list is in S10 §5.1.
   - App, agent, sender and monitor may read `journal_head`: a new right, for the owner (`S07_DECISIONS.md` 4.3a).
   - *Price:* if the outside storage is away for longer than 60 seconds, nothing is sent and no model is asked. *Limit:* a copy that is started within 60 seconds after it was taken passes.
6. **What the restore command may write (E18).** The migration login may write the rows of a restore only while `restore_steps` has an open step: suppressions, holds, ends of permissions, withdrawals and stops with the source or reason `restored`, and the steps of no. 2. **Without an open step the triggers refuse them, but for what a found file brings when the restore is over (next line).**
   - **A file of the outside list that is found after R12** (F10-9, X-68; decided by the orchestrator, open to the owner's objection). **The rule: what only refuses or protects is carried out at once. What destroys, releases, counts or sends is only named, and a person does it.**
     - *Of S07 at once:* opt-outs, suppressions, holds, ends of permissions, stops, suspensions, with the source or reason `restored` and epoch and number of the first entry. Two things keep the same entry from storing anything twice: the note in `journal_entries` and the unique key over epoch and first entry. *Never:* withdrawals and the steps of no. 2, which belong to R7, and the release of a stop.
     - *What the trigger asks,* after `session_user` and `restore_steps`: is the restore over? That is the look of no. 3 at `database_epochs` and `platform_stop_events`. No row, or a look that fails, refuses. So nothing of this is possible in a database that was never restored, or between the end of R11 and the release in R12.
     - **If this database holds a later act of a person of the same kind on the same object, the entry is only named.** "Later" means after the release in R12, so no two clocks are compared. *In S07 (changed in v0.2.16):*
       - **A suspension:** only its lifting (`tenant_status_changes`, comes with 0012). **The release of a stop never counts for it** (X-85): a person of the customer may release a stop but never lift a suspension, and the normal release of the stop from R5 would swallow a suspension that is found on day 5.
       - **A stop,** of a connector, of the tenant or of the platform: **nothing. Every late stop counts** (X-86; decided by the orchestrator, open to the owner's objection). A release names the one stop that it ends (G-02), and this stop was not in this database, so nobody can have released it here. *The price:* one more release by a person, and for the platform a pause for all customers until then. **After that release the same entry does not count again:** its key is taken by the row that is there, released or not. For the platform the key comes with 0012 (§4.3).
       - **A hold is only named in two cases** (X-87), both found by provider and event ID. *(1)* The reply is here and has a hold of its own for the same address, open or ended, answered or not: that hold stands, or a person has ended it. S08 stores each reply together with its hold in one transaction, so nobody can answer in between. *(2)* A person has answered **the question `opt_out`** of this reply, in R11 or after it (the one exception to "after the release in R12"); an answer to `thread`, `next` or `seen` ends no hold. This look is needed only if the reply's own hold is for another address. In both cases nobody would be asked again, and a second hold would stay for ever.
       - An opt-out and the end of a permission are never undone here, so they have no later act; a new permission is another row, and it does not lift an opt-out.
     - **The way is the normal one:** the first half alone, without a lock of ours, commit; then the second half (D6). The migration login may not write in `protection_settlements`, so the monitor has it made, as for everything left over.
     - **A late platform stop** keeps every customer back until a person releases it (v0.2.15). It does not make the restore "not over", because that look asks only for the stop that the restore itself pressed.
     - *Limit:* the later act, and the hold that is already there, are looked for by the command, not by a trigger. The database cannot know what a file says.
   - **Every trigger that programs fire too compares `session_user` first, in a statement of its own** (S10 E18 and §20.2). Only if it is the migration login does the next statement ask `restore_steps`, and the one after it whether the restore is over. In one statement PostgreSQL would check the right to read for every login, also if the first half already says no. No program may read that table, so **from migration 0012 on every opt-out, hold, withdrawal and stop would fail.** This holds for the triggers of D4 and D5. N10-112 has the case and the planted fault; S07 has no such look before 0012.
   - **Two exceptions:** it may end the row of a whole tenant in `recovered_touches`, once, with name and reason; and it may add rows with the source `provider`, because they only refuse. Its other work, the platform stop and the stop of a suspension (§8), needs no restore.

## 15. Privacy

Not legal advice, and no legal question is answered here (Q-245, Q-246).

| Data | Class | Where | Who sees it |
|---|---|---|---|
| Name, address, job of a contact | Personal, although invented: the tables must be right before real people are in them | `contacts`, `action_intents.content`, the fake's file | Owner, supervisor, sender process. **No model, no log, no event** |
| Permission and its evidence | Restricted | `contact_permissions` | as above |
| Hash of an address | Personal (can be guessed) | gates, suppression, actions, dispatches | as above, and S08's ingress |
| Who approved | Personal | `approval_decisions` | Owner, supervisor, security |

- Nothing is deleted in S07. Deletion on request comes with S09. If it also deleted the suppression, the person could be written to again. **How the two fit together is a legal question** (Q-246).
- The privacy data map for S07 is written and reviewed before migration 0008 is merged.

---

## 16. Where the sources differ

### 16.1 Conflicts that only the owner can settle

**None of them is decided here.** Until then the stricter text counts.

| # | Source | What it says | What S07 needs | Question |
|---|---|---|---|---|
| 1 | `CAPABILITY_POLICY.md` §5, tier R2 | "Only within an approved campaign scope after compliance/pilot gate; **disabled entirely until H5**" | Test sends of tier R2 in the sandbox, long before H5. ADR-009 allows a sandbox from S07 on, but it is only "Proposed". The acceptance would have to say that the sandbox is the exception | Q-247 |
| 2 | The same row | Approval by owner or supervisor "per campaign; exceptions per action" | There is no campaign in S07. Each message is approved. Stricter, but not what the text says | Q-247, Q-252 |
| 3 | `CAPABILITY_POLICY.md` §6 and ADR-011 item 5 (accepted, D-66) | Every right marked `A*` is "no" until step-up exists (S09). A control that does not exist counts as "no" | Approving, resuming a goal with outreach, releasing a stop. **Needs a dated addition to the policy and to the ADR,** not only a sentence in the decision record | Q-242 |
| 4 | `CAPABILITY_POLICY.md` §6 | Step-up with MFA | The test step-up has none | Q-242 |
| 5 | `CAPABILITY_POLICY.md` §6 | Releasing a stop: step-up **and two different people** | Tenant and connector: one person with the test step-up. **Platform: one person at the computer, without any step-up** | Q-248 |
| 6 | `CAPABILITY_POLICY.md` §4 | Global stop: pressed by security or the platform team, released by security with two people. Release of a tenant stop by the owner: open | Operator command, one person, for pressing and releasing. The strictest simple rule we found, and **still less than the policy asks for.** Stricter would be: no release before S09 | Q-248 |
| 7 | D-17 in general words; OPEN-08 names only R3 | Requester and approver are different people | Different people for R2 too | Q-243 |

### 16.2 Other differences

| Source | Here | Question |
|---|---|---|
| ADR-009: `outbound_enabled: true` can be accepted from S07 on | Stays false. New field `outreach` | Q-250 |
| Blueprint §10.3 and UX §5.4: one approval for three mails | One each | Q-252 |
| Blueprint §9.5: goal goes to `awaiting_approval` | Stays `running`. After a pause that state is a dead end (D-28), and other actions of the goal have to go on | Q-254 |
| Blueprint §8.2: "authorized safe retry" after a look-up | None, and no second try at all | Q-255 |
| Blueprint §9.4 has no `authorized → blocked` | Added, §8.3 needs it | – |
| D-54: a suspended tenant's goals stand still, "no transition" | No action is closed or sent. A send that had started is still looked up, and its result stored, as S04 stores money. **D-54 speaks of goals, so this reading is ours** | Q-259 |
| Roadmap `04_INTEGRATIONS.md` §5.2.6: a send costs at least 1 paisa and reserves money | No money in S07 | Q-261 |
| Blueprint §6.1: the engagement agent drafts messages | It chooses template and facts | Q-251 |
| Roadmap: recipients in `.example`, `.test`, `.invalid` | Only `.example` | Q-263 |

## 17. Work packages

One owner per file at a time. The security reviewer writes no code. **S5/S6** = needs that stage built as designed.

| ID | Content | Owned paths | Needs |
|---|---|---|---|
| E0 | Decision record, question IDs, ADR-016 (sending) **with the common lock list for S04 to S09 as a row,** once that list is finished; privacy data map | `docs/decisions/S07-*`, `docs/architecture/{ADR_QUESTIONS,S07_OUTBOUND_DESIGN,adr-016-*}.md`, `docs/security/PRIVACY_DATA_MAP_S07.md` | Gates of S04 to S06; Q-241, Q-247 |
| E1 | Skeleton of `packages/actions`, CI lists | `packages/actions/{pyproject.toml,README.md}`, root `pyproject.toml`, `uv.lock`, `Makefile`, `tests/ci/check_{imports,no_outbound,one_writer}.py` | E0, S5 |
| E2 | Contract 0.10.0 | `packages/contracts/**`, `docs/contracts/**` | E1, S6b |
| E3 | Migration 0008, triggers D0 to D5, table of steps, roles, functions of §14, the sender's guard, stops in the effect guard, the platform in `advisory_locks.py` and in its CI check, the lock tables, D6 and `settle_act`; the stop before a suspension; approver and sender in `lock-rights` | `packages/persistence/**`, `infra/local/s07-operator.sh`, `tests/ci/check_{migrations,shared_rows}.py`; the suspension command and `lock-rights` where SR-153 leaves them | E2; **the corrections of SR-153 and SR-156 and S05's §8.6 are in**. **Merge only with the owner's review (Q-244)** |
| E4 | `decide_action`, contact policy file, templates, `release@0.3.0`, tool `read_outreach_brief` | `packages/policy/**` | E2, S5 |
| E5 (**place open, Q-344, below**) | `EmailPort`, manifest, `FakeEmail`, scenarios, port tests | `packages/integrations/src/revenueos_integrations/email/**` and its tests | E2, S5 |
| E6 | Rendering, storing drafts, T1, call, T2, look-up | `packages/actions/**` (handed over from E1) | E3, E4, E5 |
| E7 | Engagement agent: prompt, context, mock answers; stop in `call_model` | `packages/agents/**` | E2, E3 |
| E8 | `use_run` for drafts, `read_goal`, workflow command, histories; reason `stop_engaged` at every caller; the short workflow that settles (D6) | `packages/orchestrator/**` | E6; patch name and the second workflow type from the reviewer |
| E9 | Sender process, relay for several aggregates, monitor findings and the start of the settling, import command | `apps/workers/**` | E3, E6 |
| E10 | Routes, second login, test step-up on the server | `apps/api/**`, session part of S06a | E3, E6, S6; **the step-up part only after Q-242** |
| E11 | Card, open approvals, stops, "had already started", "settled" and "held up" | `apps/web/**` | E10, S6b |
| E12 | Security, kill, race and random tests | `tests/{security,failure_injection,acceptance,fixtures}/**` | Reviewer's list; E3 to E11 |
| E13 | Gate, CI job, demo, runbooks `UNKNOWN_SEND.md`, `STOPS.md` | `.github/**`, `infra/local/{demo,gate}*`, `docs/runbooks/**` | E8 to E12 |

**Q-344, open, to be decided at the S07 gate and before E5 is built:** may mail and calendar have a package of their own, `packages/channels`? A program with an address outside may not load the package that reads outside sources (S10 §11.5). That leaves blueprint §15.1, and there the blueprint wins until the owner has ruled. The orchestrator recommends yes.
- *If no:* mail and calendar stay in `packages/integrations`, and the call to a real provider sits in a small program of its own that does not load the package that reads outside sources.
- *In both cases* there is no real provider for mail or calendar before one of the two is there.
- *The fake needs an answer too:* it uses SQLite (§10), and S05 does not let `packages/integrations` import `sqlite3`. Proposal of the orchestrator for a "no": the fake is no product code for real mail. It lies outside the closed package, is loaded only in the profiles `test` and `local`, and the import check knows this one place.

Order: E0 → E1 → E2 → **E3, E4, E5 at once** → E6, E7 → E8, E9, E10 → E11 → E12, E13 → gate. S08 needs E2 and E3 first.

No code of S07 starts before the gates of S04 to S06 and the contact policy. What can go on now: this design and its review, E0 as a draft, the owner's policy text.

---

## 18. Risks

| # | Risk | What is done | What is left |
|---|---|---|---|
| R1 | Without a ruling on step-up nobody can approve; the exit criterion cannot be shown | Q-242 asked now; all else can be built | The gate waits for a person |
| R2 | An approval by a test person without a password is taken for a real one | Named "test" on screen, in the row and in the gate; locked to `sandbox` in the database | People may still read it as more than it is |
| R3 | A second or late mail through a frozen process | §7.5: no "again" after `unknown`, D1.9, `not_after` | None known in the sandbox. With a real provider one late mail stays possible, perhaps after an opt-out (RR-08) |
| R4 | Seven locks in one transaction: deadlock or standstill. **It happened in v0.1** (F-01) | One list for all stages, opt-out alone and first, functions that refuse the wrong order, race tests | A new writer that goes around the functions. A check for it is a task of E3 |
| R5 | The triggers are the strongest guard and the hardest code to review. v0.1 had three ways past them (F-02 to F-04) | One function per rule, S07-SEC-19 breaks each condition once, planted rows | A wrong condition that both author and reviewer miss |
| R6 | A stop check in `lock_goal_for_effect` touches every effect of S03 and S04 | All old gates run again | Regressions in signed parts |
| R7 | The API holds the right to approve | Own login, own module | A take-over of the API |
| R8 | The fake is kinder than a real provider | Default without key check; a mode without look-up | Real behaviour is known only with a real provider |
| R9 | One card per mail tires people | At most 10 per goal in the draft policy | Approving without reading |
| R10 | S07 rests on two designs that are not built, and S08 on this one | Marks (S5), (S6), (S8) | Rework if S05 or S06 change |
| R11 | Somebody loads real people into tables that look ready | `.example` in the CHECK, only basis `synthetic_test` | None by accident; removing the CHECK is a reviewed migration |
| R12 | One try only: a short failure of the provider costs the mail | A person can press "again" after a certain "not sent" | Fewer mails, more clicks |

---

## 19. Not checked

- **The author ran nothing.** That includes the release after a restore (§14.1 no. 3): thought through, not tried. What is marked (T) was tried by the reviewer, on model tables. The second look used a fuller model (six logins, row security, D0, D1, D4, D5, the table of steps) and tried opt-out against send, D1.9, the frozen sender with the fake's file, and stops with 16 and 32 effects. That was **the reviewer's reading of v0.2, not the real migration.**
- **Not tried by anybody:** the step-up row, D2, D3, permissions, the CHECKs that hash and compare the address, `CLOCK_BOOTTIME` in the sender. The platform's first row, `stop_releases` with its look at the commit, `pressed_by`, a suspension command started again after a kill (§8), and the seam with S10 (§14.1).
- **The last reading tried on models:** the common lock list with 42 paths, each against each (116,090 rounds, no deadlock); gates one by one; approval against reply with the times set after the lock; `FOR NO KEY UPDATE` on the goal; the queue locks. It went through the changed proofs of §7.1 in all combinations. **Not with the real code, Temporal, several workers or the real logins.**
- **S04 has the same waiting problem as F-15.** It is confirmed as SR-153. The correction is S04's and is not in `4007ba7`. `share_row` and `check_shared_rows.py` were read in the draft of that correction (`scratchpad/sr153`), not in merged code.
- S05 and S06 are designs. Every (S5) and (S6) was read there, not in code. The branches of S06 were not read.
- The limit of 16 accounts comes from S05's numbers and was not measured. Whether two entries of the brief fit into 4,096 bytes, and a message into its own 4,096, was not computed.
- The new workflow command was not replayed against old histories.
- How the session of S06 would carry the test step-up to the API.
- Of the roadmap only `04_INTEGRATIONS.md` up to its §5.5, and the rows about sending in `03_SECURITY.md` and `05_RELIABILITY.md`. Of `THREAT_MODEL.md`, `ADVERSARIAL_TESTS.md` and `PRIVACY_DATA_MAP.md` only the rows about sending and contacts.
- The behaviour of any real mail provider. No outside source was used.
- No legal question. No lawyer has seen the draft of the contact policy.
- **For the list of rights the reviewer tried on models:** the look of D1 into `pg_locks` with its four details, the goal lock in D1, the second half of a tenant stop under the app login; later also the author's two additions about releasing and suspending (§8). Not with the real migration.
- **Tried by the reviewer on a model for v0.2.6** (`s10/REVIEW_S10.md` §8.3, §8.4), not with the real migration, Temporal, several workers or the real logins: each login as a hostile holder against each act; pause, opt-out, hold, stops, withdrawal and suspension against a send, 200 rounds each, no send checked after "settled" and none missing; an effect that wants an action against a send, 10,230 rounds without a deadlock. With a planted foreign key from `action_dispatches` to `goals` there were 21 deadlocks in 780 rounds, so the way over `action_intents` (D0) is needed.
- **Open until the reviewer's clean run (W), about 90 minutes in quiet: everything here that rests on the order of the locks.** That is D0, D1's lock, the second halves of D6, §5.5, §7.3, §7.6, §7.7 and §8 as far as they say "no deadlock" or give a waiting time. The first run, then 1,485 pairs, was stopped at pair 1,303 and counts for nothing; the model now has 57 paths, so 1,653 pairs; the mixtures with many workers and most waiting times must be repeated alone.
- **New in v0.2.7, not tried in this form:** approvals with `FOR NO KEY UPDATE` in the place of the real code; the limits of 1, 5, 10 and 60 seconds; the route that passes the row once, and its later looks; `action.delivered`. Tried on a model (T): the identity column with named columns, and `pressed_by` in the key.
- Whether rights on built-in functions can be taken away on a managed database is open (S10 §5.4, Q-328).
- **Read by the reviewer:** v0.2.2 (`690ca38a…`, in `s09/REVIEW3.md` §6) and v0.2.3 at the hash `a47a9c44…` (decision record `a64297fe…`), in `s10/REVIEW_S10.md` §5; v0.2.5 (`bd07f90a…`, decision record `ae3e6bb5…`) in its §7; v0.2.6 (`fb1c330c…`, decision record `76a26289…`) in its §8. **Not read by anybody:** the lines changed after that, listed in Appendix L. v0.2.9, v0.2.10 and v0.2.11 were read for the changed lines, in its §13, §14 and §21.5.

---

## Appendix A. Answers to the review of v0.1

"Decided" = by the orchestrator on 2026-12-31 under the owner's instruction of 2026-12-30, open to the owner's objection at the S07 gate. F-06 and F-11 to F-14 concern S08; where they touch the seam they are in §14.

| Finding | Answer | Where | Different from the proposal |
|---|---|---|---|
| **F-01** opt-out loses a deadlock | Accepted | §7.7, §14 no. 2, N7-61, -62 | `block_actions` takes no gate at all any more, so the two locks never meet in one transaction |
| **F-02** only one side of the lock is guarded | Accepted for suppression, holds, permission ends, withdrawals and connector stops | D0, D5, N7-64 | **Not for tenant and platform stops.** A trigger that locks there would take the lock first, and that is what F-15 shows to starve. The row is committed first; the second half waits. What the database then does not guarantee is written down |
| **F-03** D1 fails open | Accepted | D0, N7-63, -65 | Written down in addition: a missing policy cannot be noticed at run time, only by the test |
| **F-04** platform stop invisible | Accepted | `platform_stop_events`, §4.1, N7-66 | The first of the two ways: no exception in the tenant rule |
| **F-05** second mail | Accepted and decided: no "again" after `unknown`, `not_after`, D1.9, receipts, the other clock | §7.1, §7.3, §7.5, §10, D1.9, K7-17, N7-67 to -69 | (a) `not_after` alone does not close it: the fake runs **inside** the process that can be frozen. It must check the time under the lock with which it writes, and the look-up must take the same lock. (b) A receipt `rejected` **beside** a certain result does not count as "written to". *Corrected in v0.2.1:* a refusal that only a webhook told, without a result of the call, does count. That is the strict text of D1.9. (c) A `not_sent` that comes after the deadline does count |
| **F-07** receipt without meaning | Accepted and decided: closed column `outcome` | §4.1, §7.1, N7-70 | **The proposed unique key without the receipt's ID cannot work:** the direct answer, the look-up and the webhook each store a receipt `accepted` for the same send. The key contains the ID, and S08's reference with it. S08 has the same key |
| **F-08, F-09** who writes which step | Accepted and decided: one table with login and proof | §7.1, `action_steps`, D4, N7-71 | `blocked` needs no proof, because it is the safe direction |
| **F-10** three conflicts | Listed, **none decided** | §16.1; Q-242, Q-247, Q-258 | Four more found in the same sections: approval "per campaign", MFA, two people for a release, who presses the global stop |
| **F-15** a stop can starve | Accepted | §8, N7-72 | For a connector the lock may come first, because only one send holds it at a time |
| **F-16** kinds | Accepted and decided | §4.5 | The closed lists of values have to be replaced by longer ones in 0009. No rule that is there changes |
| **F-17** approver and step-up | Accepted and decided: small table, checked by D2; every owner and supervisor may withdraw | `step_up_confirmations`, D2, §5.5, §5.6 | No column "used": the UNIQUE reference does it, so nobody needs a right to change the row |
| **F-18** T1's guard, held goal | Accepted | §7.3, D1.8, the list in §4.3, N7-74 | – |
| **F-19** strength of locks | Accepted | D0, N7-73 | – |
| **F-20** small points, S07's part | Accepted: hash of a domain, `inbound_waiting`, login for the import, suspended tenant | §14 no. 2, §5.5, §4.4, §6, §16.2 | The import gets a login of its own, and the API's login loses contacts and permissions |
| §5 what can be left out | Decided: attempts 2 and 3, "again" after `unknown`, `action_findings` with its route. **Suppression by domain stays,** as the stricter form, until the owner rules on the contact policy | §7.4, §7.1, §7.5 | – |

## Appendix B. Answers to the second look (v0.2.1)

G-04 to G-06 concern S08. "As proposed" = the reviewer's correction without a change.

| Finding | Answer | Where | Different from the proposal, or in addition |
|---|---|---|---|
| **G-01** an old approval sends after a reply | As proposed | D1.5, D2, §5.3, rule 10a, §7.1 (proof for `inbound`), N7-26, -77 to -79 | In addition: both times come from the trigger after the lock, because `created_at` is the start of the transaction. D2 itself refuses an approval while a hold is open. The action is blocked, it does not wait |
| **G-02** a release cancels a new stop | As proposed | §4.1, D5, §8, N7-80, -81 | One release names one stop, so one confirmation is needed for each. *Since v0.2.2 (H-08) one confirmation may name several* |
| **G-03** `delivered` before `accepted` | As proposed | §7.1, §7.5, N7-82, -83 | **The new proof alone would leave two dead ends:** a send with the answer "not sent" and a receipt `delivered` could not leave `dispatching`, and after a look-up "not applied" it could not leave `unknown`. Two proofs are wider now, so that such an action reaches a person |
| **G-07** two destinations | As proposed | §7.7, §14 no. 2, N7-87 | – |
| **G-08** permission for S08's sends | **Stays closed** | §4.1 (CHECK), D1.6, §4.5, §14 no. 10, N7-84 | What opens it is the owner's sentence (Q-241) |
| G-08 `taken` | Named with S08: `not_sent`, class `taken` | §14 no. 10 | – |
| G-08 rights to read the proofs | Named in S08's section | §14 no. 11 | – |
| G-08 planted rows | As proposed | §4.3, N7-63 | Also another dispatch to the address, and an ended hold |
| G-08 D1.9 against Appendix A | The strict text counts | D1.9, Appendix A, F-05 (b) | – |
| G-08 release of the platform stop | Decided for now by the orchestrator: only at the computer | §4.1, D5, §8, §16.1, N7-85 | "No row visible" means stopped, so the migration writes a first row |
| G-08 `chosen_by` | As proposed, for answers | §4.5 | For "again" there is no row to point to. Written down in §4.3 |
| G-08 two people | As proposed; it concerns "again" too | §7.1 | – |
| G-08 finished workflow, versions of inbound events | S08's | – | – |
| §2 no. 5, look at the stop before the lock | Taken over | §7.3, §8 | – |

**Not from the review, decided by the orchestrator on 2026-12-31:** one use for the confirmation of a release (§4.1); gates made in the order of their hash (D0, N7-86); one common lock list, written into the repository by E0 (§14 no. 5, §17).

## Appendix C. Answers to the last reading (v0.2.2)

H-02 to H-05 and H-09 concern S08 and S09.

| Finding | Answer | Where | Different from the proposal, or in addition |
|---|---|---|---|
| **H-01** a goal cannot be paused while its sends queue | As proposed | D0, §7.3, N7-89 | – |
| **H-06** the second half can wait without end | As proposed: one queue lock for all, two orders | D0, §5.5, §8, N7-72, -90 | In addition, **D1 and D2 refuse without the queue locks** (N7-91). The reviewer's model let the triggers take the shared rows themselves; that would be a second place that takes them. The second half takes the row too, after the queue lock, in case a path forgets the queue |
| **H-07** rows without a place | S07's part as proposed | §5.1, §14 no. 5, N7-92 | All contacts first and then the gates, because the hash of a domain does not sort like that of an address |
| **H-08** many stops, one step-up each | As proposed, form agreed with the author of S09 | §4.1, D5, §8, §9, N7-81, -93 | The list itself is stored, not only its hash, so that the database can check each stop. The confirmation still counts once |
| §4, sends that had started | Said more clearly | §8 | – |

## Appendix D. Answers to the list of rights (v0.2.3)

Source: `s09/REVIEW3.md` §6, and the orchestrator's decisions on it (`S07_DECISIONS.md` section 5, no. 24 to 27).

| Point | Answer | Where | Different from the proposal, or in addition |
|---|---|---|---|
| Rights on advisory locks for each role | As proposed. **A proposal for the owner** (Q-244; the same for S08, Q-266, and S09, Q-293) | §4.4, N7-94 | The sentence "every login can take an advisory lock" is gone |
| Condition 1, the migration login gets only the form "alone" | As proposed | §4.4 | – |
| Condition 2, time limits do not bind a hijacked login | As proposed: three things that bound the harm | §4.4, §8 | The watchdog is Q-316, for the owner |
| Conditions 3 and 4, class 5010 and the inbound login | Concern S09 and S08. The rule "shared form exactly as in the catalogue" counts here too | §4.4 | – |
| Condition 5, second half under the app login; a right is for a function, not a class | As proposed | §4.4, §8 | – |
| Four details of the look into `pg_locks` | As proposed | D0, N7-95, -96 | Planted fault: the comparison without `::oid` |
| Gap: dispatch by direct SQL against a pause | Closed, as proposed | D1, §7.3, N7-97 | If it is refused: nothing stored, tried again later, no finding |
| Release rows together with their list | As proposed | §4.1, D5, §8, N7-98 | The look comes at the commit. Together with "one release for each stop" this also rules out a later addition |
| Stops pressed by a person shown apart | As proposed | §4.1, §8, §9 | A column that the trigger sets from the login, so the caller cannot choose it |
| Suspension presses the stop first | As decided | §8, D5, N7-99 | **Two additions, read and confirmed by the reviewer** (`s10/REVIEW_S10.md` §5): release only while the tenant is active; a new stop if the first was released in between. Without them, lifting a suspension could start sends |
| Nobody can release | As decided | §8, N7-100 | Way out only with S09; "replace" is Q-317 |
| Seam with S10 | Agreed with its author | §14.1 | In addition: actions that were not approved yet at the time of the backup are treated like approved ones |

## Appendix E. Answers to `s10/REVIEW_S10.md` (v0.2.4 and v0.2.5)

The reviewer said yes to v0.2.3 at the hash `a47a9c44…`. **The changes below came after it; the reviewer has read them in v0.2.5** (`s10/REVIEW_S10.md` §7). Those of §14.1 were already in the text with the hash `6858865b…`.

| Point | Answer | Where | Different from the proposal, or in addition |
|---|---|---|---|
| `recovered_touches` counts for S08's exceptions too (J-07) | As proposed | §14.1 no. 1 | – |
| No "again" for actions that had ended before the restore (J-07) | As proposed | §14.1 no. 2 | – |
| Number of the epoch beside the number of the entry (J-08) | As proposed | §14.1 no. 3 | – |
| `pressed_by` from `session_user` (§5) | As proposed | §4.1, N7-101 | Any login without a kind is refused |
| A suspension command started again uses its open stop (§5) | As proposed | §8, N7-102 | It also uses an open stop that an earlier, lifted suspension has left. If a stop is released in between, the look under the queue lock writes a new one, as before |
| Status sentences | Say what was read at which hash | Head, D5, §8, §14.1, §19, Appendix D | – |
| **v0.2.5:** limits, and a row for a whole tenant (J-05, J-07) | With the names of S10 v0.2 | §14.1 no. 1 | A row for one address cannot be ended earlier |
| **v0.2.5:** "again" compared with the newest epoch of the kind `restored` | Agreed with the author of S10 | §14.1 no. 2 | A planned move ends nothing |
| **v0.2.5:** `source_ref` names the first entry | Proposal of the author of S10 | §14.1 no. 3 | – |
| **v0.2.5:** fresh mark `journal_head` (J-02) | Agreed with the author of S10 | §14.1 no. 5 | A wait, not an end. Storing results, money, deadlines and rejecting never depend on it |
| **v0.2.5:** the restore login (J-10) | Agreed with the author of S10 | §14.1 no. 6 | Only for rows of the restore; pressing a stop as an operator needs no restore |

## Appendix F. Rules on locks, and the points on v0.2.5 (v0.2.6)

Sources: the security reviewer's answer on who can hold up which act (`s03review/tlprobe/HOLD_UP_TABLE.md`), accepted in full by the orchestrator on 2026-12-31 (`S07_DECISIONS.md` section 5, no. 28 to 32), and `s10/REVIEW_S10.md` §7. **Nobody has read this wording yet.**

| Point | Answer | Where | Different from the proposal, or in addition |
|---|---|---|---|
| **R1** no strong right on a parent | As proposed: `connector_locks`; gates are named only by their hash | §4.1, D0, §4.4 | In addition **`goal_locks`**. Approver and sender locked the goal until now, and only the app login may have a right there. Price: a pause does not wait for a send that is being checked; it is settled afterwards |
| **R2** two halves, always | As proposed | D5, D6, §7.6, §7.7, §8, N7-19, -61, -64, -103 to -105 | One table and one login for all second halves. A hold is compared by `settled_at`, because without a lock its own time proves no order (D1.5, N7-78, -106) |
| R3 trigger on the tenant's state | Built in S05 | §8 | – |
| What the person is told | As decided | §7.7 no. 6 | 30 seconds until "held up" is the author's proposal |
| A unique key is a hidden lock | Found by the authors of S07 and S08 | §4.1, N7-107 | The source is tied to the login |
| Deadlock through a foreign key to `goals` | Found by the author of S08 | D0, §4.1, N7-108 | – |
| A goal that ends while a send is being checked | Added by the author | §7.2, N7-108 | Follows from `goal_locks` |
| **P-02** (SR-156) every refusal means no | As asked for. The code comes at the start of S05 | §6 rule 11, §8, N7-109 | Reason `stop_engaged`; nothing is recorded for it |
| P-04, P-09, P-11 | As in S10 v0.3 | §14.1 no. 1, 5, 6 | – |
| Inbound login in the list of advisory locks | Pointer to S08 §5.2 | §4.4 | – |
| "Opt-outs go on" was too strong | Said exactly now | §4.4, §8 | Reported by the author; it led to R1 and R2 |

## Appendix G. The joint review of S07 to S10 (v0.2.7)

Source: `s10/REVIEW_S10.md` §8, first version of 2026-12-31. The orchestrator has accepted all its findings (`S07_DECISIONS.md` section 5, no. 33 to 41). Appendix F stays as it was written for v0.2.6. **Nobody has read this wording yet.**

| Point | Answer | Where | Different from the proposal, or in addition |
|---|---|---|---|
| **V-01** number and source of a stop | As proposed, exact text taken over | §4.1, §4.4, N7-107 | Named reason why `platform_stop_events` needs none of it |
| **V-02** who may write which event | As proposed, exact text taken over. **It has not run yet (W)** | §4.4, §9, D0, N7-110 | `action.delivered` added; three more planted faults |
| **V-03** approvals before a pause | As proposed | D0, §5.5, §7.2, §7.6, N7-111 | In addition the approval itself gets a limit (5 seconds) and an answer of its own. The end of a goal does not count if its limit runs out |
| **V-05** what is said before "settled" | As proposed | §7.6, §8, N7-112 | The number is empty, not 0. For a cancel and a stop the first word differs. The route passes the row itself, because no row is stored for a pause; since v0.2.8 only once (Appendix H) |
| **V-09** who can delay "settled" | As proposed, as far as it concerns S07 | D6 | End of a role is S09's. The open point of §19 is confirmed |
| **V-10** event for `delivered` | `action.delivered` | §7.1, §9, N7-113 | Two steps in one transaction are two events |
| Author's open points (§8.6 there) | Confirmed: 30 seconds, `goal_locks`, pause in two halves, one table and one login for all second halves, hold by `settled_at`, source tied to the login | D1, D6, §7.6 | – |
| Wording found by the author | Done | D0 (inbound locks neither table), D6 (the stop a suspension writes again), §14 no. 5 (state of the lock list) | – |
| V-04, V-06, V-07, V-08 | Not S07's: lock list and S08, S08, S10, S09 | – | – |

## Appendix H. Decided about the joint review (v0.2.8)

Sources: `s10/REVIEW_S10.md` §9.6, §10, §12 and the orchestrator's decisions of 2026-12-31 (`S07_DECISIONS.md` section 5, no. 42 to 44). **Nobody has read this wording yet.**

| Point | Answer | Where | In addition |
|---|---|---|---|
| **X-07** the route passes the goal's lock row only once | As decided | §7.6, N7-112 | **What a later look may say.** Without the lock it cannot know whether the pause is settled, and no row says so. So it says "at least". Whoever wants a later look to say "settled" needs a stored row for a pause, as the other acts have one (D6); that is not proposed here |
| **X-13** planted fault of N7-108 | Stays in S07; S08 replaces it when it changes the lock | N7-108 | – |
| Lock list v0.7 | Named; since v0.2.9 it is v0.8 | §14 no. 5 | – |
| Order when an action is made: goal first, then the facts | Asked by S09, which relies on it. It was meant, but stood nowhere | §6, N7-114 | Sentence and case are the author's. Whether a refused action may keep name and address was open; decided in Appendix I |
| Author's additions of v0.2.7 | Confirmed: 5 seconds for an approval with "not stored, please try again"; "Cancelled." and "Stopped."; 1 second, for the one look | §5.5, §7.6 | – |

## Appendix I. An action for a person who has opted out (v0.2.9)

The author of S09 found that §6 and N7-114 of v0.2.8 did not fit together. The orchestrator decided on 2026-12-31 (`S07_DECISIONS.md` section 5, no. 45). **Nobody has read this wording yet.**

| Point | Answer | Where | In addition |
|---|---|---|---|
| Suppressed or erased person | No intent and no content is stored, only the code and the contact's ID | §6, §7.1, N7-114 | – |
| Where the refusal stands | **A new table, `action_refusals`.** S07 had no place for it: `action_decisions` needs an action, `policy_decisions` has one row per run and no contact, and `audit_log` takes only commands to a goal and cannot be read by the API | §4.1, §4.4, §9 | One more INSERT and SELECT for the app login. A proposal to the owner like the others (Q-244) |
| The other denies | The other denies at `request` (`no_permission`, `evidence_expired`, `contacted_recently` and so on) still store the action as `blocked`, with name, address and text (N7-17). For a permission that was withdrawn the same reason speaks for storing nothing | §6 | Decided since: a withdrawn permission stores nothing either; the others keep the blocked action (Appendix J) |

## Appendix J. The reviewer's answer to v0.2.9 (v0.2.10)

Source: `s10/REVIEW_S10.md` §13 (`c65b5bf6…`) and the orchestrator's decision of 2026-12-31 (`S07_DECISIONS.md` section 5, no. 46 and 47). **Nobody has read this wording yet.**

| Point | Answer | Where | In addition |
|---|---|---|---|
| **X-15** (condition) no foreign key from `action_refusals` to `contacts` | As proposed | §4.1, N7-115 | – |
| **X-17** the sentence for "none" | As proposed: "We know of no message that is still on its way." | §7.6 | – |
| **X-18** an effect that holds the goal waits at most 1 second | As proposed | §6, §7.6, N7-116 | – |
| **X-19** which answer a refusal belongs to, unique keys | Accepted | §4.1, N7-115 | **A model call has no ID in S04;** its key is goal, phase and run number, so these stand in the row. The class in S09's catalogue is S09's |
| Table and its rights, savepoint, "at least" | Confirmed | §4.1, §6, §7.6 | Recognised by its own SQLSTATE |
| Withdrawn permission | Decided: nothing is stored, as for an opt-out | §6, §7.1, N7-17 | It needs a code of its own, `permission_withdrawn`. The author's |

## Appendix K. Small points on v0.2.10, and one of S10 (v0.2.11)

Source: `s10/REVIEW_S10.md` §14 to §16 (`f0a28025…`), and the orchestrator's decision of 2026-12-31 on the release after a restore (`S07_DECISIONS.md` section 5, no. 48). **Nobody has read this wording yet.**

| Point | Answer | Where |
|---|---|---|
| Release of a tenant stop with the reason `restored` | It looks at the epoch and at the platform stop of the restore, never at `restore_steps`. The author of S10 wrote the wording, with the condition of the security reviewer | §14.1 no. 3, N7-117 |
| **X-21** the clean-up login can delay "settled" for a withdrawal | Taken over, with a pointer to S09 | §4.3 |
| **X-22** one limit for each effect that waits | Taken over. The reviewer's limit for five or more effects is named too | §7.6, N7-116 |
| **X-23** who builds the limit of 1 second | S07 for the actions and the key to the contact, S08 for the thread | §6 |
| **X-30** a step of the restore writes no event and leaves every version as it is | Taken over for actions. No sentence of S07 said something else | §14.1 no. 2 |
| Rule for row policies (its §16.4, corrected in its §22, X-54): a policy names no **other** table, and no column of one, that a login may not read, if this login has any right on the policy's own table. The columns of its own row need no right | The two policies on the event tables name no other table. For all others it is a rule of the migrations with a test, in S05 | – |
| The approver reads `platform_stop_events` | It stood in the decision record 4.2, now also here | §4.4 |
| The policy on the event tables has run | The old note "has not run" is gone; the one in Appendix G is of its time | §4.4, §19 |
| Lock list | v0.10 | §14 no. 5 |

## Appendix L. Who writes the lock rows, and what D1.9 reads (v0.2.12)

Source: `s10/REVIEW_S10.md` §20 and §21 (`80ab0444…`) and the table of all triggers in S10 v0.11 §20.2 (`0f155ed3…`). **Nobody has read this wording yet, and nothing was run.**

| Point | Answer | Where |
|---|---|---|
| **X-47** who writes the row in `goal_locks` | The function of the trigger, with the rights of the owner of the tables. No login gets an `INSERT`. The same for `connector_locks` | §4.1, N7-118; decisions 4.1 |
| **X-48** how D1.9 knows goal and contact of a reply | Named columns for the sender, as S08 v0.10 §5.2 has them; only with the owner's sentence. No foreign key proves it | §14 no. 10; decisions 4.3 |
| Table of all triggers, one line for each login | It stands in S10 §20.2, for S07 too, with one statement per line that must pass (N10-112). S07 tests its own lines when it builds them, not only with S10 | – |
| Triggers after migration 0012 that programs fire too | First `session_user`, in a statement of its own; only then the restore. Otherwise every opt-out would fail | §14.1 no. 6 |
| The trigger on `platform_stop_events` | The migration login needs a policy to see the rows | §4.3 |
| Lock list | v0.11 | §14 no. 5 |

## Appendix M. One point on v0.2.12, and three of S10 (v0.2.13)

Source: `s10/REVIEW_S10.md` §22 (`14be7656…`), decisions of the orchestrator of 2026-12-31 (`S07_DECISIONS.md` section 5, no. 51), and points of the author of S10. **Nobody has read this wording yet, and nothing was run.**

| Point | Answer | Where |
|---|---|---|
| **X-56** the owner role must also be able to insert into `platform_stop_events` | Taken over: one policy to read, one to insert, none to change | §4.3 |
| **X-54** the rule for row policies said too much | Corrected in Appendix K. Nothing else in S07 rests on the old wording | Appendix K; S05 §8.3 |
| When a row for a whole tenant ends after a restore | By time only with `sends_unknown` | §14.1 no. 1; decisions no. 51 |
| Origin of an opt-out from a message that S10 fetched and does not store | No new column: `source_ref` is text | §4.1 |
| **Q-344** a package of its own for mail and calendar | Open, for the S07 gate. Named at E5, with the question where the fake lies | §17 |
| Lock list | v0.13 | §14 no. 5 |

## Appendix N. What the restore command may write when the restore is over (v0.2.14)

Source: S10 v0.17 (`86111b87…`) §6.3, E5 and E18; `s10/REVIEW_S10.md` §29 and §30; the security reviewer's report of 2026-12-31, sections 20 and 22 (F10-9, D2); the decision of the orchestrator (`S07_DECISIONS.md` section 5, no. 52). Both reviewers have said yes to S10 v0.16. **Nobody has read this wording yet, and nothing was run.**

| Point | Answer | Where |
|---|---|---|
| **F10-9, X-68** a file of the list that is found after R12 | What only refuses or protects at once, with the source or reason `restored`; the rest is named. A later act of a person wins | §14.1 no. 6 and 3, §4.1, D5, N7-119 |
| **D2** "later" | After the release in R12. No clock is compared | §14.1 no. 6 |
| **X-72** a late run | Also for a row that has ended. It ends and opens none | §14.1 no. 1, N7-119 |
| The words `restored` and `fetched` | One login each | §4.1 |
| *Found while writing:* the key of `stop_events` does not see two stops of a whole tenant with the same cause | A second key for rows without a connector | §4.1, §4.4, N7-119 |
| No contact without a company (S05 v0.4.18) | `organization_id` is `NOT NULL` | §4.1, N7-120 |
| Lock list | v0.17 | §14 no. 5 |

## Appendix O. Two answers of S10 on a found file (v0.2.15)

Source: S10 v0.18 (`638c9061…`) §6.3 and its appendix Q; decided by the orchestrator, open to the owner's objection (`S07_DECISIONS.md` section 5, no. 53). **Nobody has read this wording yet, and nothing was run.**

| Question | Answer | Where |
|---|---|---|
| Does a late platform stop count? | Yes, unless somebody has pressed or released the platform stop after the release in R12 | §14.1 no. 6, N7-119 |
| A hold from a found file whose reply a person has answered in R11 | Only named, like one answered after R12 | §14.1 no. 6, N7-119 |

## Appendix P. The reviewer's points on v0.2.15 (v0.2.16)

Source: `s10/REVIEW_S10.md` §32; S10 v0.19 (`6c1507cd…`) §6.3 and E3; decided by the orchestrator, open to the owner's objection (`S07_DECISIONS.md` section 5, no. 54). **Nobody has read this wording yet.** The two keys on `stop_events` and the form of the insert were tried by the reviewer on a small table (T); the author ran nothing. This appendix replaces the first row of Appendix O and widens the second.

| Point | Answer | Where |
|---|---|---|
| **X-85** the release of a stop swallowed a suspension | A later act counts only for its own kind: for a suspension only its lifting | §14.1 no. 6, N7-119 |
| **X-86** what is a later act for a stop | Nothing. Every late stop counts, and the same entry counts once, also after its release | §14.1 no. 6, N7-119 |
| **X-87** which answer ends a hold, and an answer at the same moment | The one to `opt_out`. If the reply is here with its own hold for the same address, the entry is only named, answered or not | §14.1 no. 6, N7-119 |
| **X-88** the form of the insert | `ON CONFLICT DO NOTHING` without columns. *Mine:* a release looks at the number of rows, because the same form would hide a second release | §4.4 |
| *From the author of S10:* `platform_stop_events` has no key against a repeat | Column and key come with 0012, not with S07 | §4.3, §14.1 no. 6 |

## Appendix Q. Two small notes of the security reviewer (v0.2.17)

Source: the security reviewer's report of 2026-12-31, section 26; decided by the orchestrator, open to the owner's objection (`S07_DECISIONS.md` section 5, no. 55). Nothing was run.

| Point | Answer | Where |
|---|---|---|
| **S7-1** a later unique index on `stop_events` would be swallowed by `ON CONFLICT DO NOTHING` | The test of the rights holds the whole list | §4.4, N7-121 |
| **S7-2** a press that stored nothing | "Already recorded", with the state of the earlier stop | §4.4, N7-122 |

## Appendix R. Which company it is, asked again before a send (v0.2.18)

Source: the security reviewer's reading of the sketch of S05's package B6; decided by the orchestrator, open to the owner's objection (`S07_DECISIONS.md` section 5, no. 56). Nothing was run.

| Point | Answer | Where |
|---|---|---|
| A second company with the same name or host comes between approval and sending | Nothing is sent, a person is asked | §6 rule 7a, N7-123 |
| *Mine:* the sender could not make this look, because it may not read the tables | **Four narrow read rights more for the sender. A proposal, in force only with the owner's approval like all of §4.4; nobody has read it yet** | `S07_DECISIONS.md` §4.1 |

**v0.2.19, the reviewer's answer on the four rights: yes to the rights, with four conditions.** They were taken over as they are; decided by the orchestrator in the same way. Nothing was run.

| Condition | Where |
|---|---|
| **7a-1** The policies admit the sender for its own tenant, and the test shows that the sender's own look refuses the send. A look that sees nothing must not pass in silence | §6 rule 7a, N7-123 |
| **7a-2** Any error in the look means no send | §6 rule 7a, N7-123 |
| **7a-3** The columns are fixed in the catalogue | S07-SEC-08, `S07_DECISIONS.md` §4.1 |
| **7a-4** One copy of the function, where all three callers may import it | §6 rule 7a |
| *Mine:* `goal_documents.kind` is not needed, because the database fills `page_host` only for a page of the company. One right less | `S07_DECISIONS.md` §4.1 |
