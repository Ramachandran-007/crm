# Review of the S10 design v0.1, and of the changed lines of S07 v0.2.3, S08 v0.2.3, S09 v0.4 and lock list v0.3

- **Date:** 2026-12-31. **Reviewer:** independent, not the author. I changed no design and no code.
- **Read:** `S10_OPERATIONS_DESIGN.md` 6681622f, `S10_DECISIONS.md` 228d5acc, `RUNBOOK_S04_GOING_BACK_WARNING.md` 15cbdf0a; code at `4007ba7`; S07 a47a9c44 / a64297fe; S08 8cd0bd1f / b3d5e546; S09 1956f54c / 03956bb7; lock list ef82b8e5.
- **(T)** = tried on a throwaway PostgreSQL 17.12 of my own, now removed. For the findings on today's code it held the real migrations up to 0005 and the real operator steps. **(R)** = only read. Probe files: `s10/revprobe/`.

## 1. Verdict

**The idea is right, but v0.1 is not ready to build on.** Right are: come back closed, take away again but never give again, all approvals void, Temporal emptied, a person releases, rehearsal kept apart from staging. Two promises do not hold yet:

- **"A database knows whether it was restored"**: two ordinary ways back are not noticed (J-01, J-02).
- **"Nothing is sent twice, what was taken away stays taken away"**: the outside list can end early or be forged without anybody noticing, it is applied by the wrong rule, and it lacks some things (J-03 to J-07).

All of this can be repaired in the text. J-01 to J-07 belong in v0.2 before G3 and G5 are built. **J-12 is about today's guide for the owner and should not wait for S10.**

## 2. Findings

| ID | Severity | In short | |
|---|---|---|---|
| J-01 | **High** | The three facts and the write position miss two kinds of restore | T |
| J-02 | **High** | An old disk copy can send again before anybody notices | T |
| J-03 | **High** | The outside list can be cut off, forged or thinned out without a trace | T |
| J-04 | **High** | "Every entry after T" loses an opt-out that was committed around T | T |
| J-05 | **High** | The end of the list is always a hole, and the design treats it as complete | R |
| J-06 | **High** | Not everything that takes away or protects is in the list | R |
| J-07 | **High** | More states look harmless in the backup but moved on in the gap | R |
| J-08 | Medium | Numbers start again after a restore and then stand for two things | T |
| J-09 | Medium | The check can say "fits" during the recovery, and that connection lives on | T |
| J-10 | Medium | No login is named for the steps R5 to R8 | R |
| J-11 | Medium | Without a superuser the rights steps do not refuse, they *warn and go on* | T |
| J-12 | **High, today** | The restore command of the S04 guide deletes first and checks later | T |
| J-13 | Medium | Going back: the strict check would trust a row in the database; half of the old programs start anyway | T/R |
| J-14 | Medium | Some tests need staging but are not marked so | R |
| J-15 | Medium | Decisions in the text that nobody has made; Q-316 mixed up | R |

### J-01 High: two ways back are not noticed (§5.1, N10-01, N10-02, Q-335)

| Way back (T) | Three facts | Write position behind the list? |
|---|---|---|
| Recovery to a point in time | Do not fit: noticed | – |
| Dump into a new cluster | Do not fit: noticed | – |
| Dump with `--create`, as in the S04 guide | Do not fit: noticed | – |
| **Base backup started without the signal file** (one forgotten empty file) | **Fit** | Behind at first; **no longer after some work** (one large table written and dropped) |
| **Dump loaded over the existing database, without `--create`** | **Fit** | **Never.** The position only grows |

So the "fourth case" is not an exotic one, and the position is only a weak sign.

**Proposal:** compare *content*, not position. The database has to know the last file of the outside list by number and hash. If it does not, it has gone back. In all five cases the database's own last number was behind (T: 1 or 2 against 3). One exception: the journal died between writing the file and noting it (K10-1). Then every entry of that one file must stand in the source tables. The three facts stay as a quick first check.

### J-02 High: an old copy can send again at once (§5.1, §5.2, N10-02, N10-13)

In that fourth case the facts fit, so all programs start. A mail that was approved at the time of the copy and sent afterwards is approved and unsent. The sender takes it within a second; the journal looks only after up to 15 seconds, or never if it does not run. §5.1 admits "a gap of up to one round", but §2 no. 4 and N10-13 promise zero. Only the provider's own check of `operation_key` would still stand in the way.

**Proposal:** turn it round. The journal program writes a mark `journal_head (no, hash, seen_at)` after each round in which list and database fit. **D1, bookings, tools and model calls refuse if the mark is older than 60 seconds** by the database's clock. An old copy brings an old mark, so nothing goes out until the comparison was made. (T: the send as designed went in; with the mark it was refused.) Limit: a copy started within 60 seconds of being taken still passes. The price: if the outside storage is away for longer than 60 seconds, sends stop. **Opt-outs, stops and pauses must never depend on the mark.**

### J-03 High: who can write, change or delete the list (§5.2, §6.1 R5 and R6, E10)

| What | Noticed? (T, model of the chain of files) |
|---|---|
| A file in the middle is missing | Yes |
| **The last three files are cut off** | **No.** The rest is a valid chain |
| **One opt-out left out, all hashes computed again** | **No** |
| **An invented erasure order added** | **No** |

A chain without a key protects against accidents, not against a person or program that may write there. Who may write or delete is not said. On one computer it is everybody with that account, in staging at least the auditor's program.

**The worst part:** R6 *deletes* what the list says, and E10 lets it do so although the database has no order. An invented entry removes any row, past the decision and the step-up of S09.

**Proposal:**
1. Each file is signed. The writer has the private key, the restore command only the public one. A taken-over writer can still lie, so:
2. **Number, hash and time of the last file also go to a second place,** which the writer cannot change: the receiver of the monitor's sign of life (§12.3) fits. R1 reads it, and the list must reach it.
3. A file is written at least every minute, even an empty one. Otherwise nobody can tell "nothing happened" from "nobody wrote".
4. R6 erases only what the erasure catalogue of S09 allows, shows the counts per table and tenant, and a person agrees before it runs. An order without a decision in the database is shown separately.
5. **Say what happens if the list is lost for good.** Today: "stays closed", without a way on. Proposal: every tenant closed for sends for 30 days, and before anybody signs in, a written decision of the owner about deletions and opt-outs that may be missing.
6. Write down who may read, write and delete, for both parts.

### J-04 High: "after T" is the wrong rule (§6.1 R5)

An entry has the time at which its transaction *began*; the recovery cuts by *commit*. (T) An opt-out begun before T and committed after it was not in the restored database, its time was before T, and "every entry after T" left it out. Applying the whole list brought it back.

**Proposal:** go through **all** entries that the list still has, by ID, never by time. What is there already changes nothing. The same for the journal's own question "what is new": rows that have no entry yet, never "numbers above the last one".

### J-05 High: the end of the list is always a hole (§5.2, §6.3)

The list is up to 15 seconds late, by design. So the last seconds before the loss are *always* missing, and if the outside storage was away before, much more. §6.3 closes a tenant only "if the list has a hole". A list that just ends has none by the chain check, so the restore would go on.

**Proposal:** the time from the last file to the moment when the old database stopped is *always* a hole. For sends it is closed only by the provider's complete list (`list_sent`, S07 §14.1 no. 4), else 30 days. **For an opt-out pressed on our own screen no provider can help.** So the owner is always told: "opt-outs between … and … may be lost", and a person decides before R12. Whether that loss is acceptable at all is a question for the owner and the lawyer (J-15).

### J-06 High: missing in the list (§5.2, §6.2)

- **Pause, cancel and end of a goal.** The author's own warning for the S04 guide names it, the design does not. After R12 a cancelled goal would go on, propose messages and spend money. **Proposal, simpler than more entries:** all open goals come back *paused* with the reason `restored`; a person resumes each one. That also covers goals that had been completed in the gap.
- **The hash of an erased contact.** S09 needs "an import that refuses an erased hash". An order holds table and row ID only. Somebody who was imported *and* erased in the gap is unknown afterwards and can be imported again.
- **Shortened periods.** §6.2 says "it is on the list for the security role"; §5.2 does not have it.
- **A hold whose reply is gone** comes back without an inbox item, so no person can answer it. Safe, but it needs a line on the screen.

**Against forgetting:** each table gets a class, "in the list" or "not, because …", and the build stops if one has none. S09 does this for erasure already.

### J-07 High: states that moved on in the gap (§6.3)

The authors' hole is real, and S07 §14.1 no. 2 closes it: `proposed`, `awaiting_approval` and `authorized` all go to `requires_human`. S10 must take over the same words; its table still says "Waiting for approval: ends". More of this kind:

| State at T | What may have happened in the gap | Needed |
|---|---|---|
| **Action ended as expired, policy changed or `not_sent`** ("Ended: stays") | Somebody pressed "again", and the new mail went out. After the restore "again" is open once more | **No "again" for any action from before the restore** |
| **Reply read, offer or invitation sent** (S08) | The reply is fetched again and answered again. S08's exception allows an answer *within* the 30 days, and its own limit "one per goal, contact and purpose" counts dispatches that are gone | **`recovered_touches` refuses every purpose, also those of the exception.** S08 must say so for 0009; S07 §14.1 no. 1 must say "without exception" |
| Meeting `requested` | Booked | Its action goes to a person, so the meeting must go to `needs_person` too and keep its slot. The calendar is asked by `list_booked` |
| Meeting made and booked after T | Our table does not know it; S08 calls it `not_ours` | R8 shows it to a person. The customer has it in the calendar |
| Meeting `booked` or counted | Cancelled, moved, counted, reversed | R8 reads *every* open or counted meeting anew. Otherwise the shown count is too high or the goal goes on |
| `dispatching`, `unknown` | Settled | Nothing more: S07 asks and never sends again |
| Hold open | A person had answered it | Stays, is asked again. Safe |
| Limits per day and goal for sends | Used up | `recovered_touches` counts towards them |
| Model budget | Spent | The text has it. **With a real provider there is no way to enter the amount yet,** so no real model before that exists |
| Step-up confirmation, used once | The use is gone | Harmless: older than 5 minutes, and all sessions have ended (R7). **R7 must run before R10** |
| Open sign-in | Used | Closed by S09's `new-session-secret` |
| Repeat key of a request | Goal and key are gone | A repeated request makes the goal anew. Its contacts are safe only through `recovered_touches` |
| Permission given or contact imported | Lost | Safe direction |

### J-08 Medium: numbers start again (§5.2, §6.2)

(T) The last stop in the old database had number 41; the restored one gave the next stop number 2. The outside list then has two different stops with one number, and a second disaster mixes them up. The files of the list have the same problem. §6.2 solves it only for the record chain.

**Proposal:** each file and entry carries the number of the epoch, and the files go on behind the last *outside* number. The journal program writes nothing while the database is not released; otherwise it would write into the old list from the wrong world.

### J-09 Medium: the check itself (§5.1)

- `pg_control_checkpoint()` still shows the old timeline while a recovery runs. (T) A connection opened then got "fits", and **after the promotion the same connection could write** in a restored database. The check at each *new* connection never sees it.
- **Proposal:** refuse if `pg_is_in_recovery()`; read the timeline with `pg_walfile_name(pg_current_wal_lsn())`, which gives an error during recovery; and the mark of J-02 as the second lock.
- An answer for §22: on plain PostgreSQL the identifier stays, the timeline changes, and a login without rights may read all three facts (T). RDS is still open.

### J-10 Medium: who applies the list?

Opt-outs belong to one login, stops to another, ends of roles to a third, and triggers ask for a person's confirmation. The design names no login for R5 to R8. **Proposal:** the migration login, and only while `restore_steps` has an open step, checked by the triggers. One table: entry, table, trigger, exception. It belongs in the owner's rights question.

### J-13 Medium: going back over a migration (§7)

1. **The check would trust the database.** N accepts what `schema_compat` declares, and the login that could give a wrong right can also write that row. The strict check exists to notice exactly that. **Proposal:** the declared list comes from the release file of N+1 (§7.5) with its hash; the row in the database may only point to it.
2. **`FITS_SINCE = "0006"` is safe only in 0006.** Copied into 0007 it says "0006 fits". The CI check should demand the migration's own number unless a named test run stands beside it.
3. Monitor and agent worker must look at the schema number too (section 3, no. 1).

### J-14 Medium: rehearsed or proven? (§15, §16)

**Mostly very well kept apart:** the exit rows are blocked, the demo says so, §17 is honest. Three gaps:

- §15 says of "L+S": both are needed. But in §16 these tests carry no mark for staging and could be signed after a local run: **SEC-21 (N10-53), SEC-22 (-55), SEC-23 (-56, -57), SEC-24 (-58), SEC-25 (-60, -62), SEC-26 (-63), SEC-27 (-64), SEC-29 (-68).** Proposal: a mark `+S`; the record then says "rehearsed, BLOCKED for staging".
- §10.1 says some promises "can be proven here", §17 has a column "Proven by S10a". Better: "tested here, on plain PostgreSQL, with invented data".
- "S10a passes no gate", but there is `gate-s10a` and `S10_GATE.md`. Better `rehearse-s10a` and `S10A_REHEARSAL.md`.

### J-15 Medium: decided without saying so

See section 4.

## 3. The three findings on today's code: are they true?

**1. No way back over a migration: true, but not quite as written** (T, real code against a schema with one more table and the number 0006):

| Program of S04 | On the newer schema |
|---|---|
| API | "Not ready" |
| Relay, activity worker | Refuse: they check the app login, and that login gets rights on every new table by itself (3 differences) |
| **Monitor, agent worker** | **The rights check finds nothing, and neither looks at the schema number.** They would start |

So it is not a clean standstill: half of the old release runs. The old code also cannot take the migration back ("Can't locate revision").

**2. The rights steps need a superuser: true, and worse than the author expects** (J-11; T with a login that may only create roles and databases):

- **Taking the right to advisory locks away is not refused.** PostgreSQL prints a *warning*, answers `REVOKE`, and the exit code is 0. The right stays open to everybody. So the planned "list of the steps that fail" would not contain the most important one. Only the comparison afterwards notices it.
- `s02-operator.sh` stops at `ALTER ROLE … NOSUPERUSER`: only a superuser may write that, even to say "no".
- `s03-` and `s04-operator.sh` always refuse: PostgreSQL makes the creator a member of each new role, and the steps allow no member. The creator cannot undo this.
- **So on such a service the main login can become any of our logins,** also approver and sender. The separation of S07 to S09 then rests on that one login. This belongs in Q-328 beside the locks.

This was a plain PostgreSQL, **not RDS.** N10-59 should expect "warning" as a failure.

**3. The restore command in the S04 guide: true, and this is the one that is worse than the author says** (J-12, T with the real command):

| Case | Result |
|---|---|
| Good copy of the same version | Works. **All programs find 0 differences and would start.** Nothing notices that the database is old |
| **Copy file cut off** (full disk, broken copy) | **The present database is deleted first, then the error comes.** What was written after the copy is gone, and what is left is half a database without rights and row rules |
| **A role is missing** (new computer) | The same: deleted first, then the error |
| A program is still connected | Refused, nothing lost |

The guide does not tell the owner to save the present state first, and the prepared warning says "the restore command itself stays as it is". **Proposal, now, for the guide:** (1) save the present database first, with the same command that the upgrade uses; (2) load the copy into a *new* database under another name; (3) only if that ended without an error, swap the names. Until then one line in the warning: "Save the present state first. The command deletes it before it looks at the copy."

A good answer for §22: **a dump does carry changed rights on built-in functions** (T: the three large-object functions were still closed after the restore). A copy from *before* `lock-rights` does not have them, so the step stays necessary.

## 4. Q-317 to Q-341: who decides, and what is already decided

**The owner must decide:** Q-317, Q-318, Q-319, Q-320, Q-321, Q-322 (with the security reviewer), Q-323, Q-326, Q-327, Q-329, Q-330. **Lawyer first:** Q-324, Q-325. **Security reviewer first, then the owner if it costs money or stays open:** Q-328. The rights in Q-332 and Q-337 need the owner's review anyway.

**These are marked as proposals for the orchestrator, but I think the owner should see them:**

- **Q-333:** people never get a message, and a tenant can be closed for 30 days. That hits customers.
- **Q-340:** the owner loses their own way into the database.

**Decided in the text without a question:**

| Where | What | Needed |
|---|---|---|
| **§5.2, "Not chosen"** | **A confirmed opt-out may be lost,** up to about 15 seconds of them. Q-327 asks only for a number | Its own question, owner and lawyer. The other way (answer only after the outside file is written) has a price too, so both belong in it |
| §9, OD-12 | "No old history is ever removed" ends. No question has it | A question, or a dated note of the one who ruled |
| Q-336, D-51 | A ruling ends | The same; the row says so, the owner's list does not |
| §5.3 | 30 days for the copies on the owner's computer | The runbook says "proposal"; the design should too |
| §2 | The seven points read like facts, though Q-331 to Q-336 are open | One sentence at the top |

**Q-316 is mixed up.** S07 defines it: may a *watchdog* end a database session that holds up all effects? §12.3 and Q-329 take it for "who watches the monitor". These are two questions. S10 should drop Q-316 from Q-329 and from §12.3.

## 5. The changed lines of S07, S08, S09 and the lock list

| Text | Yes or no |
|---|---|
| **S07 v0.2.3** | **Yes** |
| **S08 v0.2.3** | **Yes**, with one sentence to add (J-07) and one to decide (below) |
| **S09 v0.4** | **Yes**, under its own conditions as before |
| **Lock list v0.3** | **Holds** |

- **Rights table and the four `pg_locks` details in S07: the same as my section 6,** nothing lost, nothing added. The five conditions are in as well. S09 and the lock list agree with it line by line.
- **The author's two additions are right and both are needed** (T, a model of the pair: a suspension and somebody who releases every open stop, 300 rounds each). Without them no stop was left after lifting in any of the 300 rounds. With them a stop was open every time. A small addition: a suspension command that is started again after a kill should use its open stop, not press another one.
- `pressed_by` must be read from `session_user`. In a function that runs with its owner's rights, `current_user` would always be the owner.
- **§14.1, the seam with S10: right in principle.** Three points: "also for the exceptions of S08" in no. 1; no "again" for actions that had *ended* before the restore in no. 2; the epoch number beside the entry number in no. 3 (J-08).
- **S08 §9:** the inbound worker may finish an item just after a suspension. That does no harm, but D-54 is a ratified ruling ("no state changes"). The orchestrator should confirm the exception; a sentence in the design is not enough.
- **S09 §5.6** (operator enters a supervisor): I found no way round the condition "no active supervisor" except the one that the author names: close the connection first. It is right that the replacing form stays unbuilt.

## 6. Not checked

RDS and every other managed service, Temporal, a real provider, S3, Terraform, prices, the law. J-05 to J-07 and J-10 are thought through, not tried. The proposals of J-01 and J-02 were tried only as one table and one trigger, and those of J-03 not at all. S05 was not searched for more states that move on.

## 7. Second look, 2026-12-31: the changed lines of S10, S08, S09, the lock list and S07

(T) = tried, on plain PostgreSQL 17.12 or by running code of `4007ba7`. (R) = read and thought through. New findings are called P-01 to P-13.

### 7.1 Yes or no

| Text | SHA-256 | Answer |
|---|---|---|
| **S10 v0.2** | `ac0182c2`, decisions `f8116f8e` | **Yes, with conditions:** P-01 to P-06 go into the text before G3 and G5 are built |
| **S08 v0.2.4** | `6f369bb7`, `06bb1dd7` | **Yes, with conditions:** P-07 and P-08, one sentence each |
| **S09 v0.4.1** | `a8895f84`, `db71cbab` | **Yes** |
| **Lock list v0.4** | `e56f7040` | **Holds** |
| **S07 v0.2.5** | `bd07f90a`, `ae3e6bb5` | **Yes, with one condition:** P-02 concerns S07's own stops too and has to be in the text before they are built. Plus one sentence in §4.4 (7.6) |

No finding overturns a design. J-01 to J-15 are answered in the text, except J-12, which lies with the builder of S04. What the answers leave open is in P-01 to P-06.

### 7.2 New findings

| No. | Weight | Where | What | How |
|---|---|---|---|---|
| **P-01** | **High** | S10 §5.1, §5.2 | Two journal programs at once close the healthy database for good | T |
| **P-02** | **High** | S10 §5.1, S07 §8 | The tool gateway lets a tool run if it does not know the reason of a refusal | T |
| **P-03** | Medium | S10 §5.1 | An announced file cannot always be made again | T |
| **P-04** | Medium | S10 §6.3, S07 §14.1 | Nobody can end the row for a whole tenant after the restore is over | R |
| **P-05** | Medium | S10 §5.2, §6.1 | The second place gets stuck after "lost for good", and keeps silent about two files with one number | R |
| **P-06** | Medium | S10 §5.2, §6.2 | `tenant_status_changes`: old suspensions are missing, and one sentence can be read two ways | R |
| **P-07** | Medium | S08 §6.4 | One item that always fails holds up all later ones of its goal | T |
| **P-08** | Medium | S08 §6.4 | Two runs of one goal take the same item | T |
| P-09 | Medium | S10 §5.1, S07 §8 | After a short gap of the mark a goal sleeps up to an hour, or a paid answer is thrown away | R |
| P-10 | Low | S10 §6.3 | `goal.paused` with the reason `restored` does not fit the contract; goals paused *before* T out of `awaiting_approval` stay stuck | R |
| P-11 | Low | S10 §6.3 | The row for a whole tenant *ends* actions instead of letting them wait | R |
| P-12 | Low | S10 §5.2 | Power loss: file and folder must be on the disk before `written` | R |
| P-13 | Low | S08 §9, §14 | Texts of a tenant that stays suspended are never deleted; "lock list v0.3" should be v0.4 | R |

### 7.3 Question 1: announce first, then write (J-01)

**The author's difference is right, and better than my proposal.** Model: one program, one table each for files, entries and the mark, a folder outside.

| Tried | Result |
|---|---|
| Killed (SIGKILL) at 7 points: before the announcement, before its commit, after it, half a file, whole file without its final name, file there but not noted, noted but no mark. 15 rounds each, in 5 of them a second kill was set for the way back | 105 of 105: one file per number, right hash, every entry exactly once, never "gone back" |
| Copy of the database at each of these points and at rest; the original goes on for 1 or 2 files; then the copy starts | "Gone back" in 16 of 16 |
| The same, but the original writes nothing more | The copy fits in 8 of 8. That is right: nothing is missing in it. **If the original then comes back, it is the one that is closed** (8 of 8) |
| Two programs at once, no lock (12 tries for each of 4 variants) | **Wrongly "gone back" in 8, 7, 3 and 7 of 12.** No file was damaged |
| Two programs, one lock held over the whole round | 0 of 24 |

**P-01.** One program reads the database, the other finishes a file, the first one then looks outside: the numbers differ, and it sets `gone_back_at`. Reading in the other order fails the same way. Nobody can take `gone_back_at` back; only a restore helps. A second copy during an update or a restart is enough.
*Proposal:* a row that the program locks before it reads anything and holds until the end of the round (`FOR UPDATE NOWAIT`; not free = skip the round). The auditor login has no advisory lock, so it must be a row. The lock must be held on a connection of its own or across the commits of the round, and be looked at again before `gone_back_at` is set. And: "gone back" is set only after a second full look with the same result. Test: two programs, 100 rounds, 0 times gone back; planted fault: no lock.

**P-03.** `journal_entries` holds table and ID, not the content. If the program dies after the announcement and the source row is changed or erased before it comes back, file n gets another hash. The model could then never write it (T), the design has no line for this, the mark grows old, and nothing is sent any more. The same happens if the key is changed in between and the hash covers the signature.
*Proposal:* the announcement keeps the exact bytes of the file, signature included, and `written` clears them. With this the same case went through (T).

**P-12.** I only killed processes. If the power fails, a file with its final name can still be lost, while the database says `written`. That is "gone back". So: file and folder to disk (`fsync`), then `written`.

### 7.4 Question 2: what nobody had seen yet

- **`tenant_status_changes`: right idea.** P-06: (a) a tenant that is already suspended when 0012 arrives has no row and so no entry. The migration must write one row for each. (b) The trigger should fire only if `status` really changes, because `effect_lock` is a column of the same row. (c) The `UPDATE` of a restore fires the trigger too; that row must be noted under the first entry (§5.2 says so, a test should show it). (d) "A lifted suspension is not repeated" cannot work as "suspended *and* lifted in the gap is left alone": the list holds only suspensions, so R5 will suspend again. That is the safe side. Write: "The *lifting* is not repeated; a person lifts it anew."
- **`awaiting_approval` comes back paused with `running`: right.** The CHECKs of 0003 allow it, and `decide_goal_command` resumes to `running`. P-10: the contract knows only `operator_request`, `safety_stop` and `review_needed` as reasons of `goal.paused`, and the system may not write this event at all (OD-5). Either a contract change belongs in G5, or R7 writes no event and says so. Goals that were already `paused` out of `awaiting_approval` at T can only be cancelled; N10-76 promises that each can be resumed. R7 should set their way back to `running` as well.
- **One row closes a tenant for 30 days: right,** also for S08's exceptions.
  - **P-04:** `ended_at` may be written only by the migration login, and that login may write restore rows only while `restore_steps` has an open step. But the provider's list may come on day 5, long after R12. Then nobody can end the row. *Proposal:* ending such a row is an act of its own, allowed without an open step: once, one way, with name and reason, only from empty to set.
  - **Your question: only the tenant row can be ended early. S07 is right.** A row for one address stands for a known or possible contact, and no list makes that undone. Put it in the database: `CHECK (ended_at IS NULL OR covers = 'tenant')`. When a tenant row is ended, the address rows go on counting.
  - **P-11:** by rule 8 this is a *deny*, `contacted_recently`. People would write and approve for 30 days, and each action would end. *Proposal:* a reason of its own, and the screen says at the draft "closed for sends until …".
- **The second place: right,** and it closes the cut-off end. P-05:
  - After "lost for good" the new files start "behind the last outside number". If the second place already has 500 and the new list starts at 101, it ignores everything, calls every 5 minutes, and the next restore calls a whole list incomplete. *Write:* the new list starts behind the higher of the two numbers.
  - "Takes only higher numbers" hides the most telling sign: the **same** number with **another** hash means two databases are writing. The receiver should call.
  - A taken-over journal program can send a huge number once and so spoil every later restore. It should keep the last notes, not only the highest, so that a person can judge.
  - Say whether the mark waits for the second place. I propose: no. The receiver calls anyway.

### 7.5 Question 3: the 60 seconds

**The list of what must not wait is complete, and the design is right. The present code would not do it by itself.** All effects go through `lock_goal_for_effect`, and its callers know three reasons.

**P-02 (T, code of `4007ba7`).** I gave the callers a refusal with the reason `journal_stale`, and one with `stopped`:

| Caller | Known reasons | New reason |
|---|---|---|
| `Gateway.run_tool` (second decision) | deny | **allow: the tool runs** |
| `Gateway.request_tool`, `review_plan` | wait | `KeyError`. Nothing runs, but it is an error and is tried again |
| `_effect` (deadline, end of a budget pause; R) | goes on for `held` | Refused, because only `held` is excepted. **The deadline would wait** |

`run_tool` turns the refusal into two facts, "tenant not active" and "held". Anything else becomes "all well". So the stops of S07 meet this first.
*Proposal:* the gateway gets one fact "refused, reason", and **every** refusal means no. `_effect` names the reasons that a deadline and a budget end ignore: `held`, `stopped`, `journal_stale`. A test runs over all values of `NotAllowedReason` and all callers; planted fault: a value nobody knows. N10-77 tests only sends today; it needs a tool, a model call, a deadline and the end of a budget pause.
*Note:* `RunOutcome` already has a value `stopped` that means something else (a call was stopped). Use another word.

| Must not wait | Way today | Result |
|---|---|---|
| Settling a model call | `settle_run`, does not ask | Free |
| Result of a send (T2), look-up | S07, own functions | Free |
| Deadline, end of a budget pause | `_effect` | **Waits, until P-02 is in** |
| Rejecting, withdrawing | S07, own route | Free |
| Opt-out, hold | Only gates of addresses | Free |
| Pressing a stop, pause, cancel | Do not ask | Free |
| Working on a reply, receipt or calendar event (S08) | `share_tenant`, not `lock_goal_for_effect` | Free |

**P-09.** `run_tool` writes its refusal down, and that uses the answer up: the next step is a new, paid model call. And a goal that meets a wait either looks again every second or sleeps up to an hour; the design does not say which. *Proposal:* for `journal_stale` nothing is written and the answer stays good; the goal looks again after about a minute.

A clock that jumps back makes `seen_at` lie in the future: everything waits until the next round. That is fine.

### 7.6 Question 4: N8-64 and N8-65, and the shared lock of the inbound login

| Tried | Result |
|---|---|
| Suspension commits before the item reaches the gate, 200 rounds | Nothing written, item `received`, 200 of 200 |
| Suspension comes after the gate, 200 rounds | The item is finished, then the suspension, 200 of 200 |
| Planted faults: no gate; state read before the lock | Written *after* the suspension in 200 of 200 each. The test finds both |
| Suspended, 12 tries, then active; three items | All tries "not active", nothing failed. Then all three, oldest first, each once |
| Oldest item always fails, four later ones | **None of the five is worked on** (P-07). If a failed older item is passed over: the four are |
| Five runs of one goal at once, 40 rounds | **An item worked on twice in 40 of 40** without a claim (P-08), 0 of 40 with one |

So: nothing is lost, the order is right, "not an error" works. Two sentences are missing:

- **P-07:** "until its own item is done, oldest first" lets one broken item block all later replies of the goal. *Write:* an older item that fails is passed over and reported; the run goes on to its own.
- **P-08:** the item is read without a lock, and the goal is locked only shared. When a tenant becomes active again, the monitor starts one run per item, and all of them take the same list. The unique keys on messages and receipts catch part of it as errors; my model had none. *Write:* the last statement sets the state only `WHERE state = 'received'`; no row changed = roll everything back, somebody else was first. No new place in the lock list is needed.
- **P-13:** body and text stay while an item is `received`. For a tenant that is never active again that means for ever, also against a request for erasure. S09's erasure must reach such items; the period is a question for the owner and a lawyer (Q-268).

**The shared form for `revenueos_inbound`: I confirm it** as a technical reviewer; the owner decides (Q-266). The rule from my section 6 of `s09/REVIEW3.md` already says so: a login has the shared form exactly when it may lock one of the rows behind a queue lock. Tried with exactly these rights: `FOR SHARE` on the own tenant works; another tenant: 0 rows; `status`, `effect_lock = true`, INSERT, DELETE: refused. One thing to say openly: the same right also permits the stronger row lock (`FOR NO KEY UPDATE`, T), so a taken-over inbound worker can hold up its tenant. S08 §4 names this limit in general.
**S07 §4.4 and decisions §4.4** say "every other login: no". That is right for migration 0008. Add: "S08 adds `revenueos_inbound`, shared only, with 0009." Otherwise N7-94 turns red when S08 comes, and somebody loosens the test.

### 7.7 S07 v0.2.5, the rest

- `pressed_by` from `session_user` with refusal of unknown logins: right.
- A restarted suspension uses an open stop, also one left by an earlier, lifted suspension: right. The stop counts either way, and the look under the queue lock stays.
- §14.1 no. 1 to 6 agree with S10 v0.2, except for the end column (7.4) and P-04.
- Decisions 4.3a (rights that come with 0012): complete for S07's part. Add who may end a tenant row (P-04).

### 7.8 Not checked

Power loss, S3 and any other real outside storage, signatures, the receiver, RDS, Temporal. The migration 0012 does not exist, so all of it is a model of mine, not the authors' code. P-02 was tried by calling the decision functions of `4007ba7` with made-up refusals, without a database; the fix of SR-153, which is newer, was not looked at. `_effect` was read, not run. P-04 to P-06 and P-09 to P-13 are read, not tried. Load limit: one run (the copies) began at load 9.4 after waiting in vain, and others went on while the load rose above 6; the container was limited to 2 processors, everything ran with `nice -n 19`. My container is removed. Scripts and outputs: `s10/revprobe/` (`journal.py`, `jdrive.py`, `s8.py`, `trap.py`, `*.out`).

---

## 8. Joint reading of the changed lines, and the lock list v0.5 as a whole (2026-12-31, first version)

**First version, so that the authors can start.** The reading is complete. The whole run of the lock list is not: the machine was too full. What still waits for a run is marked **(W)** and listed in 8.4. A dated addition follows after the run.

(T) = tried on plain PostgreSQL 17.12 with model tables and one login per program (`s10/revprobe5/`). (R) = read and thought through. New findings are called V-01 to V-10. I changed no design and nothing in `/home/user/crm`.

### 8.1 Yes or no

| Text | SHA-256 starts | Answer |
|---|---|---|
| **S07 v0.2.6** | `fb1c330c`, decisions `76a26289` | **Yes, with conditions:** V-01, V-02 and V-03 go into the text before the tables are built. V-05 is one sentence |
| **S08 v0.3** | `98c0fb25`, `769da004` | **Yes, with one condition:** V-02 also concerns the inbound login. V-06 is wording |
| **S09 v0.5** | `976ebc51`, `310144cc` | **Yes, with one condition:** V-08, one sentence for the clean-up function |
| **Lock list v0.5** | `bd29ba13` | **Not yet (W).** Nothing found so far speaks against its order. A yes needs the clean run of 8.4. To correct in any case: rule 16 (V-02), place 1a (V-03), place 1 (V-04), the table (V-09) |
| **S10 v0.3** | `c994a928`, `803974ee` | **Yes.** P-01 to P-06 and P-09 to P-12 are closed. V-07 is one line in the table of alarms |

The yes for S07, S08 and S09 is about their text. Where they rest on the order of the locks, it holds only once the run (W) is clean too.

### 8.2 New findings

| No. | Weight | Where | What | |
|---|---|---|---|---|
| **V-01** | **High** | S07 §4.1 `stop_events` | The number of a stop is a key that others can take. **A sequence alone does not help** | T |
| **V-02** | **High** | S07 §4.4, S08 §5.2 | Approver, sender and inbound can hold up a pause and a cancel, or make them fail for good, through the event table | T |
| **V-03** | Medium | S07 D0, §7.6; list 1a | The second half of a pause can wait without end behind approvals | T |
| **V-04** | Medium | List place 1, S08 §6.4 | An effect or a resume can wait without end behind `process_inbound` | T |
| **V-05** | Medium | S07 §7.6 | After a pause the screen can say too much before it is settled | R |
| **V-06** | Low | S08 lines 36, 48, 104, K6 | Sentences that R2 has made untrue | R |
| **V-07** | Medium | S10 §12.2 | The alarm "sent after an opt-out" would wake somebody for a send that is allowed | R |
| **V-08** | Medium | S09 §4.2 | A clean-up function that locks first and checks afterwards gives its login every goal | T, R |
| **V-09** | Low | Lock list, table | Four cells of the table are not right | T |
| V-10 | Low | S07 §9 | The step to `delivered` has no event in the list of events | R |

**V-01.** The author's gap is real. An open insert with "highest number plus one" by the approver or the ingress held up every other stop of the tenant: tenant stop, connector stop, and the stop that a suspension presses. With a sequence as a mere default the picture was **the same**, cell for cell: whoever may insert the whole row can also name the next numbers. With `GENERATED ALWAYS AS IDENTITY` too, because `OVERRIDING SYSTEM VALUE` needs no more than the right on that column. What works is both together:
- `no` is `GENERATED ALWAYS AS IDENTITY`, **and** approver and ingress get INSERT on the *named columns without `no`.* Then a number of one's own is refused, and all stops were stored at once.
- `pressed_by` belongs into the unique key of the source, set by the trigger from `session_user`. Without it the approver held up the ingress's stop with an open insert, and a committed one made it fail for good. With it neither.
- N7-107 gets both cases, open and committed, and the two planted faults "whole-table INSERT" and "key without `pressed_by`".

*Exact text* (column names to be fitted to the migration):

```sql
no bigint GENERATED ALWAYS AS IDENTITY,
UNIQUE (tenant_id, pressed_by, source_ref, connector_id)   -- source_ref is empty for a person: no clash
GRANT INSERT (tenant_id, kind, scope, connector_id, actor, reason, source_ref, releases_no, release_id)
      ON stop_events TO revenueos_approver;
GRANT INSERT (tenant_id, kind, scope, connector_id, actor, reason, source_ref)
      ON stop_events TO revenueos_ingress;
-- never granted: no, pressed_by, the time
```

The catalogue test must refuse INSERT on the whole table and on `no` for every login of a program. The migration login owns the table and needs no grant.

**V-02.** `domain_events` has the unique key (tenant, kind of thing, ID, version). The version of the next goal event is known: one more than now. S07 gives approver and sender INSERT on the event tables "as today", S08 names the kinds of event for inbound (`conversation.*`, `meeting.*`, `action.*`) but not what enforces them; only for the ingress it says "restrictive policies". One open insert `(goal, G, version + 1)` held up the pause for as long as it stayed open; a committed one made it fail with a double key, and again at each new try, because the version stays the same. A cancel writes the same key (R). So "only the app login can hold up a pause" (S07 §7.6, list rule 16) would not be true with these rights. The tenant stop still helps.
*Proposal:* a restrictive policy for INSERT on **both** event tables. It names **pairs** of kind of event and kind of thing. With the kind of event alone, an approver could still write `action.approved` with `aggregate_type = 'goal'` and take the same key; the CHECKs of 0003 do not compare the two (C).

| Login | `aggregate_type` | May write |
|---|---|---|
| `revenueos_app` | `goal` | `goal.*` |
| | `action` | `action.proposed`, `.approval_requested`, `.blocked` |
| `revenueos_approver` | `action` | `action.approved`, `.denied`, `.blocked` |
| | `suppression`, only version 1 | `contact.opted_out` |
| | the inbox item, only from version 2 on | `conversation.reply_reviewed` (S08) |
| `revenueos_sender` | `action` | `action.dispatch_started`, `.provider_accepted`, `.provider_rejected`, `.provider_unknown`, `.requires_human`, `.blocked`, and the one for `delivered` (V-10) |
| `revenueos_ingress` (S08) | the inbox item, only version 1 | `inbound.received` |
| | `suppression`, only version 1 | `contact.opted_out` |
| `revenueos_inbound` (S08) | `action` | `action.blocked`, `.provider_accepted`, `.provider_rejected`, and the one for `delivered` |
| | the message | `conversation.reply_received` |
| | `meeting` | the six `meeting.*` of S08 §9 |
| everybody else | – | nothing |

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
         'action.provider_rejected','action.provider_unknown','action.requires_human','action.blocked')
  ELSE false END);
-- the same for outbox_events. S08's migration replaces both with its three additions.
```

- `ELSE false`: a login that somebody forgets can write nothing. It binds the owner of the tables too; a migration that fills events needs a policy for itself, as 0003 had one.
- **"As today" must also mean column by column:** the app login has INSERT on `outbox_events` only for the 14 columns of the envelope (C). The new logins get exactly these, never the whole table; otherwise one of them could store an event as already delivered or put aside.
- S08 names no `aggregate_type` for the inbox item, the message and the meeting. They must be three different ones. If message and inbox item shared one, inbound could hold up a person's "yes, opt-out" by the key of `reply_reviewed`. (The suppression itself would be free if it is committed first, §3.)
- A test for each login and each pair that is not on its list, open and committed. *Planted fault:* the policy looks only at the kind of event.
- **Tried (T):** a policy by login and `aggregate_type` in my model. It refuses **before** the key is looked at, so there is no wait, and the pause was then held up by nobody but the app login. **Not tried yet (W):** the exact text above; the probe for it is written (`s10/revprobe5/events_policy.sql`, `.py`).

**Can today's logins do it?** (C, `role_catalog.py`, on `origin/main` `6637b70` and on this branch `9a1291b`)

| Login today | INSERT on an event table | Can it hold up a pause or cancel? |
|---|---|---|
| `revenueos_app` | **Yes, the only one** | Yes, but it can do that anyway: it may lock the goal |
| `revenueos_relay` | No. UPDATE on nine columns of `outbox_events`, none of them in the key | Not by this way |
| `revenueos_agent`, `revenueos_monitor` | No | Not by this way |
| `revenueos_purge` | No | Not by this way, **but by SR-155:** DELETE on all of `goal_requests` permits `LOCK TABLE`, and a pause writes a row there. S05's package B1b closes it |

So V-02 is **no fault in main.** It would begin with the approver and the sender of S07 and grow with the inbound login of S08. S04 needs no hurry fix. S05 may bring the policy early, for the app login alone; it costs one policy per table.
*What stays:* approver, sender and inbound all write `action.*` rightly, so each can hold up the *rejecting* of an approval. That protects nobody by itself: without an approval nothing is sent.

**V-03.** Place 1a is a row without a gate, and approvals take it `FOR SHARE`. New shared locks overtake whoever waits for the exclusive one. With 16 of them in a steady row one single wait was still not over after **35 minutes**; I ended it. With eight whole approvals and pauses of 0.1 s between them it did not get through within 12 s, with four at most 0.23 s. Two people who approve one after the other do no harm; a screen that sends many approvals of one goal at once does. `lock_timeout` does not end this wait. The pause itself counts all the time; only the word "settled" is missing. But "end of a goal passes 1a once, before the last count" hangs in the same way.
*Proposal:* approvals take 1a `FOR NO KEY UPDATE`, as a send does (about 0.6 s with 16; W, to be repeated alone). And the second half gets a limit on the whole statement, as §8 has for stops.

**V-04.** `process_inbound` holds the goal `FOR KEY SHARE`, an effect wants it `FOR UPDATE`. With one item of the goal at a time it waited at most 0.08 s, with two 3.3 s, with three between 5.6 s and more than 12 s, with four never less than 12 s. With pauses of 0.1 s between the items it was at most 0.19 s, also with eight. The plain `UPDATE` of a pause did not wait (0.00 s; W, to be repeated alone). Nothing protective is held up, but a resume, a tool call and the end by deadline are.
*Proposal:* at most one item per goal at a time (the runs of one goal queue up), or a gate for the goal. N8-72 gets this case with four at once and no gaps; today it says "wait at most for this one transaction", and that is not true.

**V-05.** Until 0.2.5 a pause waited for a send that was being checked. Now it does not, and the count `started_and_open` may be 0 although such a send commits a moment later. S07 §7.6 has a sentence only for "1 message had already started", none for "not known yet"; for an opt-out it has one. *Proposal, as S09 §7 and S08 §3 C have it:* until `settled`, for a pause, a cancel and every stop: **"Paused. We are still checking what had already started."** The number only after that.

**V-06.** S08 line 36 still draws "lock the destination"; the ingress takes no lock any more. Rule 1 (line 48) says "opt-out and send lock the same row, and one lock decides what is first"; now the time of the commit and the settlement decide. §3 (line 104) and K6 say "nothing goes out"; right is "nothing *begins* any more; what was being checked may still go out". In "opt-out wins" of the exit the same is meant. The owner should hear it in one plain sentence together with Q-245: **an opt-out is stored at once, but no longer waits for a send that is being checked at that moment.**

**V-07.** "Something was sent … after an opt-out: once, call." With R2 a send may commit just after the opt-out, rightly. The alarm must compare `checked_at` with **`settled_at`**, not with the time of the opt-out; without a settlement it says "not settled". The line "Stop pressed and not settled, 30 s" should name all kinds in `protection_settlements` (S07's `protection_held_up`).

**V-10.** The table of steps lets `sender` and `inbound` write `provider_accepted → delivered`, but the list of events in S07 §9 has no event for it. Either one is added, or the text says that this step writes none. The policy of V-02 needs the answer.

**V-08.** The functions "check for themselves", but the text does not say *when*, and "an ID that is not in the order changes nothing" sounds like a normal end. If the function locks the goal first and then finds nothing to do, the row stays locked until the caller's transaction ends. In my first model it was so, and the clean-up login held up the pause (T). *Write:* first check without a lock, no fit = **error**; then lock; then check again. N9-95 also looks into `pg_locks` afterwards: nothing left. The same for S05's and S08's functions; theirs lock no goal.

### 8.3 Who can hold up which act: tried with each login

Each login in turn took every lock it could get, in the strongest form (row locks on 28 tables, `LOCK TABLE`, all advisory keys), left inserts open under every key that others will need, and never ended. Then each act came with its own login. With V-01 and V-02 corrected:

| Act | First half stored | Settling held up by | Against the table |
|---|---|---|---|
| Opt-out by a person; by webhook | At once | app, approver, sender | Note 2 confirmed: not import, not inbound |
| Hold | At once* | app, approver, sender | the same |
| End of a permission | At once* | app, approver, sender | Note 7 confirmed |
| Tenant stop | At once | app, approver, sender, inbound | Table "–" is wrong, note 3 confirmed |
| Connector stop, by person and by code | At once | app, sender | Confirmed, note 6 |
| Platform stop | At once | **app, approver, sender, inbound** | Table "–" is wrong |
| Withdrawal | At once* | app, approver, sender, inbound | Note 7 confirmed |
| Pause, cancel | **Only app** | **app, approver, sender** | "App only" is right for the first half alone |
| Suspension: its stop | At once | – | Confirmed |
| Suspension: the state | Waits for app, approver, sender, inbound | – | As meant |
| End of a role `reviewer` | At once* | app, approver, sender, **inbound** | "None" confirmed; see V-09 |
| End of a supervisor or a person | **Approver** (`role_end_locks`) | the same | Note 4 confirmed |

\* Held up only by a second session of the *same* login that leaves the same row open (same reply, same approval, same role). Whoever has that login could also simply not write. Opt-out by a person and the stops are free even of that.

- **Without the corrections:** every stop was held up by approver and ingress (V-01), the pause by approver, sender and inbound (V-02).
- **Control:** with a planted lock in the triggers of opt-out and stop, the same probe showed them held up by four or five logins. So it can see it.
- **V-09.** To be corrected in the table: tenant stop and platform stop (completion: the four logins with the shared form), pause (completion: also approver and sender), end of a role (also inbound). The reason for the last: a right on the lock function covers every class, so inbound can take the user's gate and the platform's gate although only place 2 is meant. Rule 14 says it; the table does not.
- **The other keys** that a protective act writes: suppressions (source tied to the login: free), holds and inbox (only the ingress), ends of permissions (only import), withdrawals, ends of roles and persons with their confirmation (only the approver), settlements (only app), `platform_stop_events`, `recovered_touches`, `restored_goals`, `tenant_status_changes` (only the owner; R), the journal tables (written after the act, never in its transaction; R). None of them can be taken by another login. Left are V-01 and V-02.

### 8.4 The lock list as a whole

**What ran and counts.** Model with a table and a right for each place of v0.5, the triggers of tenants, dispatches, settlements and role ends; 54 paths, 101 variants, each of them runs alone without an error.

| What | Rounds | Result |
|---|---|---|
| An effect that wants an action ↔ a send at place 1a, stopped at every pair of points | 10,230 | No deadlock |
| Two meetings that change places with released slots; with a cancellation | 2,028 | No deadlock |
| Pause, opt-out, hold, tenant stop, connector stop, withdrawal, suspension ↔ a send, with commits | 200 each | No send was checked after "settled", none was missing at "settled". Twice a send was checked just after the stop was stored: "had already started", as described |
| Opt-out and tenant stop while a suspension waits | 1 | Stored after 0.005 s |
| Planted: dispatch with a foreign key to `goals` | 780 | **Deadlock,** 21 times. So D0's way over `action_intents` is needed, not only "thought" |
| Planted: old slots first instead of one order | 48 | **Deadlock,** twice |

**What does not count, and why.**
- *All pairs of paths:* stopped at pair 1,303 of 1,485 by a time limit of two hours, and the program wrote its deadlocks only at the end. So I know nothing from it. It writes them at once now.
- *Mixtures with 8, 16 and 32 workers:* no deadlock in about 21,700 runs, but 62 waits of more than 20 s; the ones the program listed were all on goal 1. My own test for starvation was running on that goal at the same time. Both must run again, each alone.
- *Most of the first starvation test,* for the same reason. The 35 minutes of V-03, and the numbers of V-04 and of the approvals with pauses, come from times without the mixtures.

**Still to run (W),** about 90 minutes in quiet:
1. All 1,485 pairs, and the mixtures alone.
2. `process_inbound` ↔ pause, resume, effect and clean-up at every pair of points.
3. Settlement of all eight kinds ↔ send, approval and `block_actions`, the same way.
4. The suspension through its trigger ↔ all shared paths, the same way.
5. Many open settlements for one address, alone.
6. The exact policy of V-02, with the planted fault.

### 8.5 P-01 to P-13

| No. | Closed? | Where |
|---|---|---|
| P-01 | Yes (R). One row lock over the round, mark and `gone_back_at` on that same connection, second look | S10 §5.1, N10-80 |
| P-02 | Yes (R). Every refusal means no; code at the start of S05 | S10 §5.1, S07 §8, N7-109 |
| P-03, P-12 | Yes (R). Exact bytes with signature; `fsync` before `written` | S10 §5.1 |
| P-04, P-11 | Yes (R). Own act to end the row; `closed_for_sends` is a wait | S10 §6.3, S07 §14.1 |
| P-05, P-06 | Yes (R), all points | S10 §5.2, §6.1 |
| P-07, P-08 | Yes. Passed over and reported; claim row and a last statement with a condition. The claim row ran in the whole list (T); passing over is read | S08 §6.4 |
| P-09, P-10 | Yes (R). Nothing recorded, 60 seconds; `restored_goals` instead of an event | S10 §5.1, §6.3 |
| P-13 | Yes (R). The period stays a question for the owner and a lawyer | S08 §9, Q-268 |

The additions of the authors (new list begins with everything the database still has; never more than one file announced; order if several refusals hold) are right by reading; nobody has tried them.

### 8.6 The S07 author's open points

Appendix F has no numbers. I take them from the paragraph "Proposals of the author, not decided" in `S07_DECISIONS.md` section 5, and count the source of a suppression as the fifth.

1. **30 seconds until "held up": yes.** In the first runs a second half took well under 1 s against 16 busy workers (W, to be repeated alone); only a pause behind many approvals waits longer (V-03). So 30 s is far outside normal work. S09 and S10 use the same number. It is a value, not a safety limit.
2. **`goal_locks`: yes.** Without it approver and sender would need a right on `goals`, and then they could hold up a pause (R1). Price: V-03.
3. **The pause in two halves: yes,** with V-03 and V-05. In 200 rounds no send was checked after "settled", and none was missing from the count.
4. **One table and only the app login for all second halves: yes.** The app login can hold up every settlement, but it can do that anyway through the gates. It cannot make one up: the trigger demands the act and takes the place itself.
5. **A hold counts by `settled_at`, and the source is tied to the login: yes, both.** `settled_at` and `decided_at` are both set behind the same gate, so their order is proved; not settled counts as newer, which is the safe side (R). The source tied to the login closed the hole for suppressions (T); V-01 is the same thing for stops.

### 8.7 Not checked

The real migrations (0006 to 0012 do not exist), Temporal, several real workers, the real logins, MAINTAIN, exhausted connections (a login that opens all of them), a managed database. The second look in P-01 is untried. For acts of the approver I did not measure whether a *second* session of the approver holds up the settlement; those cells follow from its rights (R). The same for the app login at the settlement of a pause. S05 v0.4.3 I read only as background.

**Load.** The limit was 6. My first tries (setting up, the two controls and a first, wrong run of the hostile logins) ran at 8 to 15; that was my mistake. After that every program waited for less than 6 before it began, but some went on while the load rose above it. The container had 2 processors.

## 9. The corrections to section 8, read (2026-12-31)

Read against the older versions beside them: S08 v0.4 (`8a1c585c`, decisions `bd858f54`), S09 v0.6 (`8304fc3a`, `9303c155`), lock list v0.6 (`47f46b2f`), S10 v0.4 (`fe56b550`, `a9b1c606`). S07 v0.2.7 is still being written, and I have not read it. (T) = tried, (R) = read, (W) = waits for the clean run. New findings: X-01 to X-07. I changed no design and nothing in `/home/user/crm`.

### 9.1 Yes or no

| Text | Answer |
|---|---|
| **S08 v0.4** | **Yes.** The lane works (T) and does no harm. X-01 is a smaller form that I recommend instead; X-02 if the lane stays |
| **S09 v0.6** | **Yes, with one condition:** X-04, whom the policies name |
| **Lock list v0.6** | **Still not yet (W).** I found nothing against its order. A yes needs the clean run. X-03 corrects one note |
| **S10 v0.4** | **Yes, with one condition:** X-05, the files of the write-ahead log. X-06 is low |

V-04, V-06, V-07, V-08 and V-09 are taken in as meant. V-01 and V-02 are right in S08, S09, S10 and the list. **V-01, V-02, V-03, V-05 and V-10 close only with S07 v0.2.7.**

### 9.2 Place 0

**X-01 (recommendation). There is a form without a table, a trigger or a right: lock the goal `FOR NO KEY UPDATE` instead of `FOR UPDATE`.** The endless wait comes only from the strength. `process_inbound` holds the goal `FOR KEY SHARE`; that collides with `FOR UPDATE`, but not with `FOR NO KEY UPDATE`. Everything else still excludes each other: effect, resume, pause and usage among themselves.

Tried on the model, short, one act against items of the same goal without a gap (seconds, up to 5 waits each; a form was stopped after two waits over 12 s):

| Form | Effect, 4 / 8 items | Resume, 4 / 8 items | Pause, 8 items |
|---|---|---|---|
| As before (planted) | 6.0, >12, >12 / >12, >12 | >12, >12 / >12, >12 | 0.00 |
| Lane, as in v0.6 | up to 0.04 / 0.05 | up to 0.04 / 0.02 | 0.00 |
| **No lane, goal `FOR NO KEY UPDATE`** | up to 0.01 / 0.01 | 0.00 / 0.00 | 0.00 |

- **What changes in the code of S04:** three statements: `effect_guard.py:74`, `ledger.py:211`, `store.py:345`. Two tests look for the words: `test_effect_guard_db.py:251` and `test_corrupt_goal_unit.py:69`. Also `purge_goal` in S09. The right stays the same.
- **What nobody may lose by it (R):** four tables of today point to `goals` (`goal_requests`, `goal_operations`, `agent_runs`, `goal_plans`). I found no place where an insert into them must wait for an effect. The author of S04 should confirm that. No unique key of `goals` contains `status`, so a plain `UPDATE` keeps the weak strength; that must stay so, as for `tenants` (rule 5).
- **What else gets simpler:** rule 3 loses its reason for goals. The place 1 of `process_inbound` is no lock any more that somebody waits for.
- **Needs:** a CI check that nobody writes `FOR UPDATE` on `goals`, with a planted one. **Not tried: the real code and its tests.** S04 is at its gate, so when it is changed is for the orchestrator or the owner. It can come with the first stage that needs it, S08. Until somebody has decided, the lane stays in the text.

**Is the lane the smallest form otherwise?** Yes, of those I compared by reading:

- *Only the oldest open item, by a condition in the claim:* not enough alone. The condition is read without a lock, and passed-over items (P-07) let two runs see different "oldest" ones.
- *Lock the oldest inbox row:* the same weak spot, plus a second meaning for that row.
- *One workflow for each goal in Temporal:* would do for fairness, but nothing in the database would hold it.
- *`goal_locks` instead of a new table:* no. Inbound would get a right with which it could hold up "settled" of a pause.

**Can somebody hold a lane without end?** Only the inbound login, if it was taken over. (T), with the lane of the goal held and never released:

| Meanwhile | Result |
|---|---|
| Reply with an opt-out, by the ingress | Stored in 0.005 s |
| Unreadable event with its stops | Stored in 0.003 s |
| Opt-out and hold settled, by app | Settled in 0.003 and 0.001 s |
| `block_actions` by app, without the lane; pause; its completion | At most 0.002 s each |

**So no opt-out and no stop waits behind a lane,** because neither the ingress nor the settling step of `InboundWorkflow` touches it (S08 §6.2). A lane that never waits (`SKIP LOCKED`) also cannot add a deadlock (R; W).

**X-02 (low), only if the lane stays.**

1. What does wait behind a held lane: `block_actions`, receipts, changes of meetings, and **the reply appearing for a person.** An opt-out in words that the detector missed is seen later. Nothing is sent meanwhile, because the hold stands. One sentence in §6.4 should say so.
2. The order "settle first, then the lane" is a promise now. It needs a test: lane held without end, then a reply with an opt-out, an unreadable event and a pause. *Planted fault: the settling step stands after the lane.*
3. An item that stays `received` too long is a finding with the holder's process and login.
4. **App needs no INSERT on `inbound_lanes`.** Let the trigger run with the owner's rights, like the one for `tenant_locks`. In my model the trigger works that way (T), though app still had the right there.

### 9.3 The table "who can hold up"

**X-03 (wording). The author is right, and the three logins are measured, not derived.** In my run (`revprobe5/host_ident2.out`) app, sender and inbound each held up the settling for "end of a supervisor" and "end of a person", through the user gate. My own table in 8.3 only said "the same" there, which was unclear. In note 4 only two things stay "read, not measured": a second session of the approver at its own acts, and app at the completion of a pause. The table itself is right.

With the lane nothing in the table changes. X-01 changes nothing either.

### 9.4 The read right on `sign_in_attempts`

**My reading for the security reviewer: yes, with X-04.** The last word is theirs.

- The owner role owns the table already and could change its policies. No program logs in as it, and the function returns only a number. So the right opens nothing new.
- It is needed: without the SELECT policy the function deleted 0 of 2 old rows and said nothing. With it, it deleted both old ones and neither new one, with and without a tenant set (T, model). The clean-up login could not read the table.
- The other way, a DELETE without a `WHERE`, would rest on one policy alone. That is weaker.

**X-04 (medium, condition).**

1. All policies must name their role. **If the lookup policy of the sign-in (one row by its random value) is made for everybody instead of the identity login, it blinds the owner too: 0 rows deleted, no error (T).** N9-98 should plant this.
2. The two new ones name the owner role alone, and no login is a member of it.
3. A second, `RESTRICTIVE` policy for DELETE with the same age, as S05 has it. Then a lost `WHERE` or a loosened policy deletes nothing new.
4. The age stands in the policies and in the `WHERE` with the same words, by the clock of the database.

### 9.5 S10

The note kept apart, R1a, "no switch", the lost note and the longer life of the checking key are right (R). N10-88 to N10-91 test what they say. V-07 is right.

**X-05 (medium, condition). The files of the write-ahead log need two more sentences.**

- PostgreSQL also writes small files there that are no log: a history file for each timeline and a label for each backup. "No file more than the notes name" refuses a good copy if they have no note. So *every* file that is stored gets one.
- During the restore PostgreSQL fetches these files one by one. The text must say that it fetches them only from the closed-off place, where they were compared, and never from the store. Otherwise the check of R1a is passed by. N10-88 should cover a write-ahead file as well.

**X-06 (low).**

1. N10-87 has the case "note changed too, but not signed by us". Signing is only demanded "before real data". So say that the local test signs already, with a test key.
2. An *older* copy with its own valid note passes R1a, because every file fits. R1 should fix name and time of the copy, and R1a compare the note with that. R3 is a second net, not the first.
3. Several copies can need the same write-ahead file. It goes with the *last* of them; the text says "as long as that copy".
4. If the program ends between deleting the copy and its note, a note is left alone. The next run clears it, and `backup_old` must not count it.

### 9.6 To judge with S07 v0.2.7

**X-07 (open).** The list takes in a proposal: the route that counts what had started passes 1a too, limit 1 s. That would be a *reading* route that takes `FOR UPDATE`. Each refresh of a screen would hold up sends and approvals of that goal for a moment, and several open screens would queue. I would let it run only once, directly after the pause, and let every later look read without a lock. I judge it when I read the text.

### 9.7 What ran, and what is ready

**Ran now, small on purpose:** one container of my own, 1 processor, about two and a half minutes, begun at load 5.5, ended at 2.6. All 54 paths in 101 forms run alone without an error, with the lane and without, with both strengths. Then the tables of 9.2 and the checks of 9.4 (`revprobe6/lane_small.out`, `small2.out`). **These are single short runs; the clean run repeats 9.2.** The container is removed.

**Ready in `revprobe6/`:** the model with place 0, approvals in the stronger form, the clean-up function that looks, locks and looks again, the number of a stop as identity with rights on columns only. `queue6.sh` has four parts:

| Part | What | Needs quiet |
|---|---|---|
| A | V-04 in four forms, all starvation tests, `s08/laneprobe/probe.sh` | **Yes** |
| C | Mixtures of 8, 16, 32; inbound against goal, eight kinds of settling, suspension, with every step | **Yes** for the mixtures |
| B | All 1,485 pairs, in three pieces of at most 35 minutes | Load below 6 is enough |
| D | The exact policy for events, 7 acts × 200 rounds, hostile logins with the lane, planted faults, all pairs once more in the form of X-01 | Load below 6 is enough |

**It will probably not fit into 90 minutes.** The upper limits I set for B and C alone are about 105 and 95 minutes. So in the quiet time A and C come first, then B and D at a load below 6. A piece that reaches its limit prints how many pairs it finished; the rest is run afterwards, not counted as passed.

`probe.sh` limits the *sum* of its 10 waits to 8 seconds, so "statement timeout" there does not mean one wait of 8 seconds. That is enough for its question, but the text should not quote it as the length of one wait.

**Not checked:** S07 v0.2.7, the real code with the weaker lock, Temporal, the real migrations, a real restore with write-ahead files.

## 10. What was decided about section 9, and what the clean run counts for (2026-12-31)

The coordinator decided this after section 9:

- **X-01 is taken: the goal `FOR NO KEY UPDATE`, no lane, no trigger, no new right.** The change in S04's code is a step of S08 with its own proof on the real code. The builder of S04 confirms by reading whether an insert relied on waiting for an effect. If that finds something, the lane is the fallback; it stays in an appendix.
- **X-02 falls away with the lane,** except two sentences that hold anyway: a reply can reach a person later, and an item that stays `received` too long is a finding with holder and login.
- **X-07:** the route passes 1a only once, directly after the pause. Later looks read without a lock.

**The yes for S08 in 9.1 was given to the text with the lane. I read the new text when it is there.** Place 0 leaves the lock list; place 1, rules 2 and 3 and N8-72 change with it.

**The model now has the decided form in all paths.** `queue6.sh` tests that form in parts A to D. `FOR UPDATE` on the goal is only a planted fault there: it must show the endless wait again, or the test proves nothing. The lane runs only in the extra part L, in a database of its own. The table of parts in 9.7 is replaced by this:

| Part | What | When |
|---|---|---|
| B1, B2, B3 | All 1,485 pairs, a third each | Load below 6 |
| D | Policy for events, 7 acts × 200 rounds, hostile logins, planted faults. New: the planted foreign key of a send to `goals`, with both strengths. It shows whether rule 3 still has a reason for goals | Load below 6 |
| A | Waiting without end, with the planted `FOR UPDATE` | Quiet time |
| C | Mixtures of 8, 16, 32; focused sets with every step | Quiet time |
| L | The lane, and `probe.sh` | Only if time is left |

All 54 paths in 101 forms ran alone without an error, in the decided form, with the planted `FOR UPDATE`, and with the lane (T; one container for a few seconds at load below 3, removed). **No result of the clean run exists yet.**

## 11. The conditions for the weaker goal lock (2026-12-31)

The builder of S04 found no place in S04's code that relies on an insert waiting for an effect. That agrees with my reading in 9.2, and the main run keeps the decided form. I compared their three conditions with S05 to S09.

**1. "No unique key of `goals` contains a column that the app changes." Right.**

**2. "Every insert into a table that points to `goals` comes after `lock_goal_for_effect`." True for S04, not for S08 (R).** `process_inbound` inserts into `inbound_claims`, `contact_threads` and `meetings`, and it has no right to lock a goal. A resume inserts into `goal_resumes` after its own lock. *Proposal for the text:* "… after the goal's lock in the same transaction. The one exception is `process_inbound`. It must not rely on an effect having ended." Until now it waited at its claim for an effect, also for the end of a goal; now it does not. A pause never made it wait. So the author of S08 should name each place where `process_inbound` decides something by the state of the goal, and say why an old state does no harm there.

**3. "`purge_goal` does not count on the lock against new rows." Here is a gap, and part of it is my mistake.**

**X-08 (medium, condition for S08 and S09). `purge_goal` must keep `FOR UPDATE`, and `process_inbound` must look after its claim whether the goal was erased.** In 9.2 I wrote that `purge_goal` changes too. **That was wrong.** Tried on the model, a reply that opens a new thread while its goal is erased; one run for each cell:

| `purge_goal` locks | Reply looks after its claim | Reply came first | Erasure came first |
|---|---|---|---|
| `FOR NO KEY UPDATE` | no | **Text left** | **Text left** |
| `FOR NO KEY UPDATE` | yes | **Text left** | **Text left** |
| `FOR UPDATE` | no | No text left | **Text left** |
| **`FOR UPDATE`** | **yes** | **No text left** | **No text left** |

- With the weak lock neither side sees what the other has not committed yet, so the name and text of a person stay after a finished erasure. N9-55 demands the opposite.
- The third line shows that the look is needed with the lane too. S08 has no sentence for it; the item should become `set_aside` with `erased`.
- **V-04 does not come back:** the clean-up takes only goals that ended long ago or are named in an approved order. If it does not get its lock in time, it stores nothing and tries again. It holds up no act that protects somebody.
- **The order names rows (R).** A message that was stored after the order was approved is not in it. My model clears everything below the goal; the function of S09 clears "what the order names". So under the lock it must also look for content of this goal that the order does *not* name. If there is some, that is an error, and a new order is needed. Otherwise the text stays although the number fits.
- **Tests:** the race of the table, both ways round, with a new thread and with an old one. *Planted faults: `purge_goal` with the weak lock; the look after the claim left out.* The CI check against `FOR UPDATE` on `goals` gets `purge_goal` as its only exception.

**Model.** All effects and commands `FOR NO KEY UPDATE`, only `purge_goal` `FOR UPDATE`. All paths ran alone without an error again. The race stands in part D (`revprobe6/purge_race.py`). The runs were seconds long, in a container of my own, at a load below 5; it is removed. The clean run has not started.

## 12. S08 v0.5, S09 v0.7, lock list v0.7 and S10 v0.5, the changed lines (2026-12-31)

Read against the versions before them: S08 `eb78ec24`, decisions `fb7778e2`; S09 `2f252cfc`, `a68c4f91`; lock list `f37893a1`; S10 `b972d48e`, `bb1a124b`. New findings: X-09 to X-13.

### 12.1 Yes or no

| Text | Answer |
|---|---|
| **S08 v0.5** | **Yes, with one condition:** X-09, the check of a meeting after an erasure |
| **S09 v0.7** | **Yes for the clean-up by period and for `sign_in_attempts`. Not yet for the request of one person:** X-10. The end of the waiting (12.4) belongs to the next version too |
| **Lock list v0.7** | **Still not yet (W).** It says what was decided, and I found nothing against it |
| **S10 v0.5** | **Yes, without a condition.** X-05 and X-06 are taken in as meant. One relay for now (SR-160) is the safe side; the table for the count is untried, and the text says so |

X-01, X-03 to X-07 are closed in these texts. X-08 is closed for the erasure by period; for a person's request see X-10. X-02 is reduced as decided.

### 12.2 S08 §6.4: the table of places

**The table is right, and I found no place where an old state of the goal does harm (R).**

- **Late count: no harm, and less has changed than the text says.** A count comes from the check of a meeting. The check never had a claim on the goal, so the end of a goal never waited for it, also before v0.5. The sentence "before v0.5 an end waited for an item that was already in work" is true for calendar events, not for counts.
- **Late cancellation: no harm.** The goal ends `completed` and the reversal follows. That could happen before, if the event was only stored. Counted minus reversed stays right.
- The table misses one path of the same login: **the check of a meeting,** also `read_again` by a person. See X-09.

**X-09 (medium, condition). The check of a meeting writes without looking whether the goal was erased.** It passes only the tenant gate (§8.4) and then stores a fact with hashes and answers of the attendees, a check and a count. It takes no claim, so nothing excludes it from `purge_goal`. S09 lists attendees as data of a person. The waiting of §9.5 no. 5 covers a check that has not happened yet. It does not cover `read_again`, or a check that runs while the erasing begins. *Proposal:* the transaction that stores the result begins with a row that points to the goal, then the same look. Erased: nothing is stored. The same before the calendar is asked, without a lock. The model has this form ready; it runs in part D.

**X-11 (low).** Three words for the look itself: the foreign key of `inbound_claims` must not be `DEFERRABLE`. The one of `goal_requests` is (C, 0001); a deferred key takes its lock only at the commit, and the look would come too early. And if the look finds *no row* for the goal, that is an error, not "not erased".

### 12.3 The right to read `content_erased_at`

**It is needed, and it is the smallest form I know.** With it the login read the three columns and nothing else; the state, the content and every row lock on `goals` were refused (T, `revprobe6/small3.out`).

| Without this right | Why not |
|---|---|
| The foreign key alone | It only proves that the goal exists, and the erased one does |
| "Erased" as part of the key | Old claims point to the goal and would then refuse the erasing |
| A trigger or function with the owner's rights | More power than the right it saves. A trigger `BEFORE INSERT` also looks before the key has its lock |
| A table of its own for erased goals | Also needs a right to read |

It shows only whether a goal of the tenant that is set was erased, and when. The last word is the security reviewer's and the owner's.

### 12.4 S09 §9.5: the waiting

A waiting for the meeting is right, with an end. Your three points are right. **What is still missing:**

1. **The end must come from the clock of the database, not from a worker.** For a suspended tenant no check ever runs, so the meeting stays "not checked".
2. **Every state must be named:** `requested` whose booking stayed `unknown`, and `needs_person`, also count as open or not.
3. **A meeting that is moved again and again** pushes the end away. Take the first planned time plus a fixed limit, or a limit from the day of the request.
4. **`purge_goal` itself must look for an open meeting, under its lock.** Today only the step before it waits.
5. "After 24 hours: `needs_person`" fits a send, not a meeting in three weeks. Such a request should show the date it waits for.
6. **What does not serve the meeting need not wait:** goal text, drafts and replies can go at once. Whether that is needed is a question for the lawyer (Q-296).
7. We cannot cancel the meeting ourselves, because a dispatch needs a running goal. The person must cancel it in the calendar; the screen should say so before they close it.

**X-10 (medium, condition). The request of one person does not fit `purge_goal`.** A goal has several contacts. The text now says three things that hold only if the *whole* goal is erased:

- Content of the goal that the order does not name is the error `order_incomplete`. **For one person that is always so,** because the content of the others is there. If all of it is listed as `kept`, a person must look through the texts of strangers.
- `goals.content_erased_at` is always set. Then replies of the *other* contacts are set aside as `erased` too, and nobody is asked about an opt-out in their words. The CHECK "NULL exactly if `content_erased_at` is set" also refuses a goal whose own text stays.
- Only a goal that is over is erased. So a person whose goal still runs waits without an end that anybody named.

*Part of this comes from my X-08,* where I wrote "content of this goal"; for a request it must be "content of this person in this goal". *Proposal:* a function of its own for a request, one goal and one contact per call, with the same `FOR UPDATE` on the goal. It looks only for unnamed content of this contact. It sets a mark on the thread of this contact, not on the goal; if there is no thread, it makes one. `process_inbound` may read threads already, so no new right is needed. It looks at both marks. Tests: two contacts in one goal, one erased, both reply; the goal still runs. For a running goal the text needs a decision: stop this contact at once and erase, or wait with a named end.

**X-12 (low).** "A limit of 5 seconds on the whole statement" cannot be set inside `purge_goal`: PostgreSQL starts that clock before the function begins (R, general knowledge, not tried). So the clean-up command must set it before the call, and the text should say so.

### 12.5 N7-108

**You are right: with the weak lock the planted fault turns nothing red** (T, each 546 rounds, one run):

| Planted | Goal locked | Deadlocks |
|---|---|---|
| `action_dispatches` points to `goals` | `FOR UPDATE` | 21 |
| The same | `FOR NO KEY UPDATE` | **0** |
| The send locks the goal itself, after the action | `FOR NO KEY UPDATE` | 21 |
| Nothing | `FOR NO KEY UPDATE` | 0 (530 rounds) |

**X-13 (low). Proposal:** S07 keeps its fault as it is, because S07 is built while the strong lock is there. With D2b it is replaced by two: the send locks the goal after the action (in the test the sender gets the right for it), and a look into the catalogue that no table of S07 has a foreign key to `goals`. The rule itself should stay, as the list says.

### 12.6 The model against these texts

Now the same: the claim and then the look; the narrow right; `purge_goal` with `FOR UPDATE`, the mark and look–lock–look; `FOR NO KEY UPDATE` everywhere else; 1a for sends and approvals; no place 0. All 54 paths in 101 forms ran alone without an error, also with the claim for the check of a meeting. The race of X-08 gave the same eight cells a second time.

**Not in the model:** the look for content that the order does not name, the limit of 5 s, and the wait for a meeting. They take no other lock (R). If X-10 brings a new function, it takes the goal, then the thread; I add it then, and only its own pairs must run again.

**What ran:** one container of my own for about a minute, load 5.7 at the start and 5.4 at the end, removed. That is the small check of the points above, not B or D. The clean run has not started. S07 v0.2.7 is not read.

## 13. S08 v0.6, S09 v0.8, lock list v0.8, S07 v0.2.9, and the erasing of one person tried (2026-12-31)

Read: S08 `0205a3b2`, decisions `5175c829`; S09 `1b8d2e12`, `27251101`; lock list `9343b221`; S07 `df120e2d`, `fa5be4cd` (changed lines since v0.2.6; v0.2.7 and v0.2.8 skipped). New findings: X-14 to X-19. T = tried on my model (PostgreSQL 17, one container with one processor, load 2.0 to 4.7), R = by thinking, C = seen in the code.

### 13.1 Yes or no

| Text | Answer |
|---|---|
| **S08 v0.6** | **Yes.** X-09, X-11, X-13 are taken in as meant, and the table for one person holds (13.2) |
| **S09 v0.8** | **Yes, with two small conditions:** X-14 and X-16. X-10 and X-12 are closed, and the seven points on the waiting for a meeting are in |
| **S07 v0.2.9** | **Yes, with one condition:** X-15. V-01, V-02, V-03, V-05, V-10, X-07 and X-13 are closed in the text. The exact policy for events, now with `action.delivered`, has still not run (W, part D) |
| **Lock list v0.8** | **Still not yet (W).** Nothing found against the order. X-16 is one word at place 15 |

### 13.2 The goal only `FOR KEY SHARE`

**I agree. It is better than my proposal with `FOR UPDATE`.** The clean-up login keeps the function open, for one contact (T, `person.out`; the waiting sessions had a limit of 9 s):

| Meanwhile | Goal `FOR KEY SHARE` | Goal `FOR UPDATE` (my proposal) |
|---|---|---|
| Opt-out, hold, tenant stop | 0.00 s | 0.00 s |
| **Pause** | **0.00 s** | **not through in 9 s** |
| Claim of a reply | 0.00 s | not through in 9 s |
| Message for the second contact | 0.00 s | not through in 9 s |

**The table for the thread, tried.** Both sides commit. One run for each cell, not the 200 of N9-108:

| Function locks the thread | Reply looks after its lock | Thread | Reply first | Erasing first |
|---|---|---|---|---|
| no | no | there | **Text left** | **Text left** |
| no | no | new | No text left* | **Text left** |
| no | yes | there | **Text left** | No text left |
| no | yes | new | No text left* | No text left |
| `FOR UPDATE` | no | both | No text left | **Text left** |
| **`FOR UPDATE`** | **yes** | **both** | **No text left** | **No text left** |

"No text left" with the reply first means: `order_incomplete`, then a new order, then gone. With the erasing first the reply is set aside.

- \* With a new thread the unique key already makes the function wait. So a planted fault without the lock shows itself only with a thread that is there.
- **One cell of S08 §6.4 is wrong, on the safe side:** "no lock, but the look; erasing came first" says "Text left". I saw none, because the function's own `UPDATE` of the mark locks the thread too. That order must not be the one that turns N8-85 red; "reply first, thread there" is.

**Deadlocks:** the function, the contact clean-up, a draft for two contacts and a refused draft against every path: 222 pairs, 8,124 rounds, short form, **none** (T, `person-pairs.out`). That is no part of the clean run.

### 13.3 The trigger: keep it

**Is it needed if every maker reads the suppression after the goal lock? Yes.** That rule protects against an opt-out *before* the reading. Here the effect has read "not suppressed", then come opt-out, erasing in the goal and `purge_contacts`. The goal lock stops none of them (T, `person.out`):

| The effect stores its message … | Trigger after the foreign key | No trigger | Trigger before the foreign key |
|---|---|---|---|
| before `purge_contacts` (committed or still open) | Found, `order_incomplete` | Found, `order_incomplete` | Found, `order_incomplete` |
| during it | Refused | **Text left, reported done** | **Text left, reported done** |
| **after it has finished** | **Refused** | **Text left, reported done** | Refused |

Without the last look (planted), the first row leaves text too, also with the trigger. **So both are needed: look and trigger.** Your question, whether an effect that stores only after `purge_contacts` can leave text without the trigger: **yes.** It is rare, because the effect must stay open through the whole erasing.

**Does the trigger bring a new wait or lock? No** (R). It only reads one row of `contacts`, which the foreign key has locked just before. The wait for `purge_contacts` comes from the foreign key and is there without the trigger. Conditions: the name sorts behind `RI_`, the function is `VOLATILE`, and it raises an SQLSTATE of its own.

**X-14 (low, condition for S09). The last look should ask for the mark, not only for text.** `purge_contacts` looks for content that is not erased. If this contact has an action or a thread in a goal without a mark and without text, the look passes. A reply that is open at this moment, or comes later, is then stored (T, `person3.out`: 3 of 6 cells left text and were reported done). **As I read the texts this state cannot come about today:** I emptied the text by hand, and in the design it goes only together with a mark on the thread or on the goal. So it is a safeguard, not a hole. *Proposal:* also `order_incomplete` if there is an action or a thread of this contact in a goal where neither the thread has `erased_at` nor the goal `content_erased_at`. With it no text was left in any of the six cells (T, `person4.out`; the mark on the goal was not part of that try). It needs no new lock.

### 13.4 The named rest: "up to 5 seconds" is not the upper end

**X-18 (low). Several effects make it longer, and the pause can be refused.** The clean-up login holds, effects of the goal want this contact's action and try again without a gap (T, `person2.out`; the pause itself could wait 30 s):

| Effects | Their limit | Pause after |
|---|---|---|
| 1 | 5 s | 4.60 s |
| 3 | 5 s | **9.60 s** |
| 3 | 1 s | 1.61 s |

The pause itself has a limit of 5 seconds by default (`db_lock_timeout_ms`, C). So behind two effects it is not late but **refused with 503** (R). *Proposal:* an effect that already holds the goal waits at most 1 second at places 8 and 11 and for the foreign key to a contact, then rolls back and tries again. The text should say: "about one or two such limits; the tenant stop waits for nothing".

### 13.5 S07: `action_refusals` and the three points of its author

**X-15 (low to medium, condition for S07). The foreign key to `contacts` brings a new wait after the opt-out.** A refused draft would otherwise not touch the contact. With the key it waits for `purge_contacts`, and it holds the goal while it does. With the clean-up login holding that function open, a pause came through after **4.60 s; without this key after 0.00 s** (T, `person2.out`). *Proposal:* `contact_id` without a foreign key. The row is only a note, contacts are never deleted, and code takes the ID from the draft. The key to `goals` may stay: the effect holds the goal anyway.

1. **The new table with INSERT and SELECT for the app login: yes.** It is the smallest form, and nothing in it is secret beyond the IDs. It needs a class in S09's erasure catalogue (`skeleton`), or the build stops.
   **X-19 (low):** the columns do not say which answer of the model `candidate_no` belongs to, and no unique key is named. N7-114 asks for "no second row". So: the ID of the call, and a UNIQUE key over it and `candidate_no`; the same for `again_of` with the request.
2. **The savepoint: yes, and only for this one refusal.** Recognise it by its own SQLSTATE, never by the words of the message. A time limit at the foreign key is another error and must roll back everything. In the model the path with the savepoint had no deadlock (T, part of the 222 pairs).
3. **"At least" and never "settled": yes.** A count without the lock proves only what it sees.
   **X-17 (low), the sentence for none:** "We know of no message that had already started" is wrong if one had started and has its result by now, because `started_and_open` counts only the open ones. Better: "We know of no message that is still on its way."

**Open for you, the other denies:** for a permission that was withdrawn I would store nothing, as for an opt-out. It is the same wish of the person. For `evidence_expired`, `contacted_recently` and the like the blocked action may stay: somebody should see what was stopped, and an erasure finds it. This is advice, not a condition.

### 13.6 Place 15 and "Not proven"

**X-16 (low, condition for S09 and the lock list). Write the strength at place 15: `FOR NO KEY UPDATE`, never `FOR UPDATE`.** "In the same way" can be read both ways. Tried against replies, about 1,480 rounds each (T):

| Function locks the inbox items | `inbound_claims` without a key to the inbox | With such a key |
|---|---|---|
| `FOR NO KEY UPDATE` | No deadlock | No deadlock |
| `FOR UPDATE` | No deadlock | **29 deadlocks** |

S08 names no such key today. If somebody adds one later, the word decides.

The paths under "Not proven" are the right ones. All are in my model now, the check of a meeting with its claim too. **The model has 57 paths, so the clean run is 1,653 pairs, no longer 1,485;** S07 and the lock list name the old number. Planted for it: two contacts in one clean-up transaction (7 deadlocks in 820 rounds, T, so N9-109 can see it).

**B and D have not started;** I wait for your word. They then run on this model. If X-15 or X-14 is decided otherwise, the order of the locks stays the same.

### 13.7 Not checked

- Every race above ran **once per cell**, with a barrier. The 200 rounds of N8-85, N9-108 and N9-109 are for the tests.
- The functions are my own short form of the text: without orders, decisions, parts `texts` and `meeting`, the meeting's wait, real rights and row policies. The real code does not exist yet.
- The full reply of a second contact during the erasing was not measured on its own; only its claim and a message to it.
- The clean run, the mixtures, and the exact policy for events: not run.
- S07: read for these points and for my earlier findings, not once more as a whole.

## 14. Part D of the clean run, and the versions after section 13 (2026-12-31)

Read, the changed lines: S07 v0.2.10 `cac9dd64`, `61f9d300`; S08 v0.7 `60e89afa`, `c93af60a`; S09 v0.9 `d554ad58`, `a3b62219`; lock list v0.9 `03538f2d`; S10 v0.6 `af88d9e2`, `3c3f48e8`. New findings: X-20 to X-23. T, R, C as in section 13.

### 14.1 Yes or no

| Text | Answer |
|---|---|
| **S07 v0.2.10** | **Yes.** X-15, X-17, X-18, X-19 are in as meant, `permission_withdrawn` too |
| **S08 v0.7** | **Yes** |
| **S09 v0.9** | **Yes.** X-14, X-16, X-18, X-19 are in as meant. X-22 is one number in a test |
| **S10 v0.6** | **Yes, with one condition:** X-20, one or two sentences in E23 |
| **Lock list v0.9** | **Still not yet (W).** Nothing found against the order; X-21 is one missing word in a table |

### 14.2 Part D: the results

One container with one processor. A step began only below load 5; a watchdog stopped it above 6. That happened once (6.28, the second run of the event policy); the step began again later with fresh databases. During two other steps the load reached 5.7. Outputs: `revprobe6/partD/`.

| What | Result (T) |
|---|---|
| **Event policy of S07, the exact text out of the document** (only `revenueos_` taken off the names), both tables, 13 logins, 19 kinds of event, 6 kinds of thing, versions 1 and 2 | **5,928 inserts, none differs from the table in §4.4.** Pause, cancel and an opt-out by a person are stored at once against every other login, whose insert is open or committed. Rejecting can be held up by app and sender, as the text says |
| Three planted faults: only the kind of event; `ELSE true`; missing on the outbox | Each one shows, in the table and at the pause |
| Event policy with S08's additions | The same picture; rejecting also by inbound |
| Reply against `purge_goal`, 8 cells | As before: only `FOR UPDATE` with the look leaves no text |
| Reply against `purge_contact_in_goal`, the late message, the last look with the mark | As in section 13, every cell |
| Pause, opt-out, hold, tenant stop, connector stop, withdrawal, suspension against a send, 200 rounds each | No send was checked after "settled", none was missing, no error |
| Each of 10 logins holds what it can get, open and committed; 15 acts | Who can hold up which act is as in the lock list, with one more (X-21). Committed: only rejecting and pause fail, on the double key, by the logins that the lists name |
| Planted: dispatch with a key to `goals`, goal `FOR UPDATE` | 312 deadlocks in 11,022 rounds |
| The same key with the weaker lock | None in 11,022 |
| Planted: the send locks the goal after the action (new N7-108) | 322 deadlocks in 11,022 |
| Planted: old slots first | 36 deadlocks in 624 |
| Planted: two contacts in one clean-up transaction | 7 deadlocks in 820 |

**My own mistake, corrected:** in the first run of the event policy the "open" insert was in truth committed. The second run checks this before each try; the table gives its results.

**Not in part D:** `purge_goal` held open by the hostile clean-up login. In that database it had no order and was refused.

### 14.3 The model against lock list v0.9

**It fits.** Place 15 is `FOR NO KEY UPDATE`; `action_refusals` has no key to the contact and has a unique key; the check of a meeting has its claim. The limit of 1 second changes no order. The new paths against each other and against reply, send, approval, receipt, check, blocking and pause ran once more in this form: 66 pairs, 5,255 rounds, short form, no deadlock (T). The last look with the mark takes no lock, so the pairs run without it.

The model stands at `e5332f2451bd` (hash over six files). **B1 to B3 can start on your word: 1,653 pairs, one after the other, only below load 5.**

### 14.4 The author's additions

| No. | My reading |
|---|---|
| 1 `texts_erased_at` alone is enough while an open order waits for a meeting | **Yes** (R). A reply is set aside by either mark (S08 §6.4). The request must not be `done` before `erased_at` is there; the open order sees to that |
| 2 An action without a thread counts as no mark | **Yes.** Tried: without it a later reply was stored |
| 3 E23 | **Yes in substance, with X-20.** It loosens two checks for a cause that only the migration login can write. The security reviewer's yes is needed as well, as you say |
| 4, 5, 6 | I know them only as part of the changed lines, not by number. I found nothing against those lines |

**X-20 (medium, condition for S10). E23 ties the cause `restored` to the wrong time, on both sides.**

- **Too short.** An order for one person that still waits for a meeting comes back with the cause `restored` (§6.2, N10-94 b). The meeting may be weeks away. By then no step of the restore is open, so the function refuses the order for ever, and attendees and their answers stay.
- **Too long.** The reason given is "because no program runs". But the steps are open until R12, and the programs start in R11.

*Proposal:* the two checks are left out only while **R6** is the open step, and before the new row in `database_epochs`. After that an order with the cause `restored` stays valid, but with **all** normal checks. That the opt-out is *stored* is asked for always, also in R6; only "settled" is left out. *For N10-94:* in (b) the restore ends, the wait ends, the part `meeting` is carried out. *Planted faults:* the cause is accepted only during the restore; the checks are left out in R11.

### 14.5 Small points

- **X-21 (low), lock list,** table "who can hold up which protective act": the settlement of a **withdrawal** can also be held up by the clean-up login, because it holds the actions of one contact (T). S09 §4.2 says so already. S07 D6 has the same row; there a pointer to S09 is enough.
- **X-22 (low), S09 N9-111** asks for the pause "within about 2 s" behind three effects. I measured 1.61 s, and today 2.62 s. So up to one limit for each waiting effect. Ask for "not refused, below 5 s", or the test will fail by chance. "About one or two limits" in S07 §7.6 and N7-116 and in S09 should be "one to three, with three effects".
- **X-23 (low), who builds the limit of 1 second?** S07 §6 brings it with a test of its own (N7-116); S09 §4.2 says "S09b brings it"; S08 does not mention it, although the thread (place 11) is S08's. *Proposal:* S07 for actions and the key to the contact, S08 for the thread, S09b only tests it.
- **Old pointers:** S07 §14 no. 5 names lock list v0.8 and says nobody has read it. S09 and the lock list name S07 v0.2.9.

### 14.6 Can these versions be saved?

**S07 v0.2.10, S08 v0.7, S09 v0.9 and the lock list v0.9: yes from my side, as drafts.** Nothing of weight is left in them; X-21 to X-23 can wait for the next version. **S10 v0.6: better after X-20.** The lock list keeps its "not yet" until B, A and C have run, and it should say so where it is saved.

**Not checked:** the real code, real rights and row policies; everything of S10 (read only); the 200 rounds for the races of one person.

## 15. S08 v0.8, S09 v0.10, lock list v0.10 and S10 v0.8, the changed lines (2026-12-31)

Read: S08 `3baf4839`, `33dcc985`; S09 `be166e95`, `7f6855f4`; lock list `b1ff2e57`; S10 `26dc9a4e`, `3e15de56` (against v0.6; v0.7 skipped). **Read only, nothing was run:** every statement here is (R), if no other mark stands beside it. New findings: X-24 to X-29.

### 15.1 Yes or no

| Text | Answer |
|---|---|
| **S08 v0.8** | **Yes.** X-23 is in as meant |
| **S09 v0.10** | **Yes.** X-22 and X-23 are in. The conditions for the trigger and for the caller hold together, and I found no way around them |
| **Lock list v0.10** | **Still not yet (W).** No place and no strength has changed, X-21 is in, and part D is described correctly. The model for B stays as it is |
| **S10 v0.8** | **Yes, with two conditions:** X-24 and X-25. X-20 is closed |

### 15.2 S09: the trigger and the caller

- **The order holds:** PostgreSQL compares trigger names byte by byte, and `R` stands before every small letter. With several rows in one insert each row has its own pair, first the key, then the look.
- `INSERT OR UPDATE OF contact_id` does not disturb the clean-up: that sets only `content` to NULL.
- **`session_user` holds:** `SET ROLE` does not change it. So a login that had become a member of the migration login would still be refused by the function. It could then replace the function itself; that is why the read-back must be red for such a membership, as N9-113 asks.
- *One limit to write down (low):* the pause waits up to one limit **for each** effect that waits. With five or more effects of one goal at the same time that is 5 seconds again, and the pause can be refused. The way out stays the tenant stop. N8-87 and N9-111 try three; that is enough.

### 15.3 S10: who may erase again (E23)

**The rule is right, and it closes X-20.** The shortcut ends before R10, a program login can bring about none of its conditions, and an order that is left over runs with every normal check. "The restore is over" is right too: during a second restore the old row does not fit; after its R10 the new stop is open. A later planned move changes nothing, because the newest row *of the kind `restored`* is asked.

**X-25 (medium, condition). Who writes the row `installed`, and what counts if there is no row?** The text does not say it. If migration 0012 writes that row and runs in R4 on a copy that is older than 0012, the new row fits the new cluster. Then the shortcut is refused for the whole of R6, and R6 stands still. R2 has looked before that and does not notice it. *Proposal:* the row `installed` is written by the operator command of the first installation, never by the migration. For the shortcut "no row at all" counts as "does not fit"; for the programs and for "the restore is over" it counts as "refused", as now. *Case for N10-97:* a copy from before 0012.

### 15.4 S10: R6 ends a goal (E24)

**The decision is right:** a text that was erased must not come back because the copy is older. Only orders that were carried out, only scope `goal`, shown and agreed one by one: good.

**X-24 (medium, condition). The exception in the policy for events must not read `restore_steps` inside the common policy.** PostgreSQL checks the rights to every table named in a policy when the statement starts, for the login that runs it, also if that branch of the `CASE` is never reached. No program login may read `restore_steps`. **So every insert of an event by app, approver, sender and the others would be refused:** no pause, no opt-out event, nothing. It is the same trap that the author found for the release of a tenant stop. *Proposal, two parts:*

1. In the common policy one more branch without any table: migration login, `goal`, `goal.ended_by_restore`.
2. A second policy, also `RESTRICTIVE`, **`TO` the migration login only,** which looks whether R6 is open. PostgreSQL adds it only for that login.

*Planted fault for N10-99:* the look stands in the common policy; then every program must fail to write an event. I have not tried it; it is a small try for my model when containers are allowed again.

**Do you need the event at all? (Advice, not a condition.)** R7 pauses goals without an event, and one row in `restored_goals` explains the gap in the versions. The same row, with the new state `cancelled` and the reason, would do for R6. Then these fall away: the event with its payload, the new reason, the second system writer, the exception in the policy and with it X-24. *Price:* the page of events of this goal shows no end; the screen must read `restored_goals`, as it does for the pause. I would take the smaller form. If the event stays, X-24 is the condition.

### 15.5 S10: the author's two additions

- **The items are searched anew: yes.** The old list of rows cannot fit an older copy. *X-27 (low), the order should be written down:* the search is the **last** act of R5, after every other entry is in. Then in R6: whole goals first, then one person in one goal, then the contacts (they ask for the marks in all goals, X-14), then names. In another order `purge_contacts` answers `order_incomplete`, and R6 stands still.
- **The meeting is closed as "not counted": yes, with two sentences more (X-26, low to medium).**
  1. *A count can be lost.* If the meeting was checked and counted in the gap, the outside list does not know it. After R6 it can never be counted. That may be a number that a customer pays for or that ends a goal. So R6 shows each meeting that it will close, and **the closures belong to what the person agrees to.** Today the hash covers only the orders.
  2. *Whole goals too.* `purge_goal` also stops at a meeting that is still waited for. The text speaks only of "a part `meeting`". It should say: the same for a goal that R6 ends.
- **X-28 (low), a model call that was open at T.** S09 §9.5 no. 5 asks for a whole goal that no model call is open. The shortcut leaves out only "settled" and "no send open". A goal that was `planning` at T can have such a call. Say that in R6 an open call counts as ended, because no program runs, or name it as the third thing that is left out.
- **X-29 (low), an order for a whole goal that was approved but not carried out.** Such a goal was over when the order was approved. After the restore it comes back `paused`, with its text, and the order waits for an end that nobody is told to bring. R11 should say for each: "This goal was to be erased. Cancel it, then it will be erased." With that your rule can stay: R6 ends only what had been erased.

### 15.6 Can these versions be saved?

**S08 v0.8, S09 v0.10, lock list v0.10: yes, as drafts.** **S10 v0.8: better after X-24 and X-25;** both are a few sentences, and with the smaller form of 15.4 X-24 disappears. The security reviewer should see §6.2 again, because E23 was theirs too.

**Old pointer:** S07 v0.2.10 still says that the policy for events has not run. It has (14.2), in the form without S10's exception.

**Not checked:** everything in this section was only read. The code was looked at for one point: a `goal.*` event of an ended goal starts a workflow that then ends by itself, so the new event would need no new target (C, `consumer.py`; the workflow itself not looked at).

## 16. R6 and R7 without a new version: check against the code (2026-12-31)

**Only read, nothing run but one small look-up in the contract package** (which states a system event may start from). Code: branch `claude/loving-feynman-dqvv4d`, 9a1291b. **S10 v0.9 was not there yet:** the file still had the hash `26dc9a4e` of v0.8. So this section judges the *rule* "R6 and R7 leave `row_version` as it is", not the text of v0.9.

### 16.1 Answer

**The author is right, and so is the way out: leave `row_version` as it is.** I had read R7 several times and accepted "goes up by one". That was my mistake. It also broke a written rule: "No code may change `row_version` without writing the event in the same transaction" (`S02_COMMAND_CONTRACT.md` §5.2).

**One condition is new: X-30, the same trap for meetings.**

### 16.2 Every place that compares the state with the events or counts versions

| Place | What it does | With + 1, no event | Version left as it is |
|---|---|---|---|
| Relay, `workers/dispatcher.py:192-201` | Version n needs the receipt of n − 1 | **The resume event is put aside for good** | Good |
| Effects, `persistence/effect_guard.py` (`_AFTER_LOCKS_SQL`) | A goal with an event put aside is "held" | **Follows from the line above: no model call, no tool, ever** | Good |
| Transitions, `orchestrator/activities.py:108-114, 209` | Reads the event of the present version with `.one()` | **Fails: deadline, planning, end of a budget pause** | Good: the last event is found |
| Keys in `goal_operations`, `activities.py:240, 361` | `<step>:<version>` | Not reached | Good: a key for version n exists only together with event n + 1, so none is there yet |
| Queue, `workers/queue.py:51-58` | An event waits for older ones that are not published | No harm | No harm; compares events only |
| Second check of the relay and `held_events.sql` | Published without a receipt; put aside; waits too long | Reports the resume event | Good; neither reads the goal's version |
| Monitor, `workers/monitor.py:116-144` | State, times, open events. **It never compares versions** | Does not start the goal's workflow again once the resume event is put aside | Good: finds the paused goal and starts its workflow |
| Workflow, `orchestrator/goal_workflow.py` | Reads the state at each turn. The version in a signal is not used | – | Good |
| API, commands, `api/store.py`, `contracts/commands.py` | Expected version against the goal; new event = version + 1 | Stores an event that is never delivered | Good; see X-31 |
| API, page of events, `store.py:820-839` | Only events, by version | A gap in the numbers | No gap, but the last event says another state than the goal |
| App (branch `claude/s06-ui`), `state/goals.ts:52-59, 194` | Drops an answer with a lower version; asks for events if the version is higher | Asks at every look for an event that never comes | Good; see X-33 |
| Tests, `tests/security/_s03.py:56` | Versions without a gap, the last one = `row_version` | Red | Green |
| Tests, `test_s02_relay_delivery.py:159` | **State = last event** | Red | **Red for each goal that R6 or R7 changed** (X-32) |

### 16.3 Findings

**X-30 (medium, condition). The rule must hold for everything that has versions and events, not only for goals.** S07 and S08 give actions, inbox items and meetings versions of their own, and the relay checks the predecessor per thing (`_PREDECESSOR_SQL` uses `aggregate_type`; S08 keeps it).

- **Meetings are hit.** R7 moves a meeting from `requested` to `needs_person`. That state is not final: later comes `booked`, `cancelled` or `failed`, with an event. If R7 raises the meeting's version without an event, that event is put aside, and the booking is never noticed by the workflow.
- **R7 and R8 cannot write the event themselves.** The policy for events refuses the migration login. So R8 as written ("a new check, or a reversal") cannot store `meeting.count_reversed` or `meeting.changed` before the programs run.
- *Actions:* `requires_human` is final, so no later event waits. The same rule should hold all the same.
- *Proposal, one sentence for §6.2:* "A step of the restore writes no event and leaves the version of every thing as it is." And for R8: the restore command only fetches the facts of the calendar and stores them. The meeting worker makes the check or the reversal from them in R11, with its own event. Then R11 must say that the shown count is right only after that.
- *Price:* a rule or a trigger that asks for "version + 1 at every step" must let these steps through. S07 says for `action_status` only that D4 checks the step; so today nothing stands against it.
- *Case:* a meeting `requested` at T that was booked in the gap. After the restore it becomes `booked`, its event is delivered, nothing is put aside. *Planted fault:* R7 raises the version.

**X-31 (low). The reason for + 1 is gone and needs another answer.** The text said: "so a command from before does not fit any more". Now it can fit.

- *Pause and cancel* are the safe direction.
- *Resume is the only one that matters:* a goal that was already `paused` at T, and a resume sent in the gap whose answer was lost. If it is sent again, it fits. That was so before too, because R7 leaves such goals as they are.
- **What protects is something else:** R7 ends all sessions and step-ups. The text should name that instead of the version. *Case:* the same request again, with the old session: 401, and the goal stays `paused`.

**X-32 (low). What the statement in R6 and R7 must do,** because `change_status` in `goal_writes.py` always adds one:

- It needs a function of its own **in `goal_writes.py`.** The CI check for the one writer refuses `UPDATE goals` anywhere else. Only the restore command may call it.
- It must set `interrupted_status` for a pause and **empty it for an end;** otherwise the CHECK `goals_interrupted_status_presence` refuses. It must set `status_entered_at`: a goal in `accepted` may have none, and every other state needs one.
- **Changing only the way back** (`awaiting_approval` to `running`, for goals `paused` or `blocked`) must leave the version alone too. The text should say so; it is a third place beside R6 and the pause.
- The comparison "state = last event" in tests and drills needs one exception: goals with a row in `restored_goals`. The other comparison, versions without a gap, must hold **without** any exception. It is the cheapest test for this whole fault.

**X-33 (low). The screen.**

- *`reason` in the answer about a goal* (S06, A1) is the reason of the event of the present version. With + 1 it was empty. Now it is the reason of the **old** event, for example "plan accepted" beside "paused". So a row in `restored_goals` must win over it.
- **`restored_goals` needs the goal's `row_version`.** The row counts only while the goal still has this version. Otherwise a goal that was resumed and later paused by a person is shown as "Paused by a restore" again.
- *A window that is still open from before the restore* knows a higher version and drops every answer about the goal. It is emptied when the session ends. One test should show that.

**No finding:** a goal in `paused_budget` keeps its version, so its end after 7 days finds its event. The deadline of a goal that R7 paused can end it as before (`goal.failed` may start from `paused`). An event that was not yet delivered at T is delivered in its order.

### 16.4 A rule for all stages

> **A policy must not name a table or a column that one of the logins it applies to may not read.** PostgreSQL checks the rights to everything that a policy names when the statement starts, for the login that runs it, also for a branch of a `CASE` that is never reached. The effect is not "no row" but an error for every statement of that login on this table.

- *Way out:* a second policy, `RESTRICTIVE`, `TO` the one login that needs the look.
- *Test, from the catalogue:* for each policy, each login that it covers (`TO PUBLIC` = all) and each table and column that it names: `has_column_privilege`. And one real statement per login and table, because the catalogue does not show what a function reads.
- **Looked through, by reading:** in the code, only policies of 0005 name another table (`agent_runs`, `model_calls`). All of them are `TO revenueos_agent`, and that login has `SELECT` on columns of both. In S05 to S09 I found no violation; S09 §4.2 already asks that each such policy names its login. **The only one was the exception in S10 v0.8** (X-24), which falls away with the smaller form.
- *Not tried:* the rule is from my knowledge of PostgreSQL, not from a run of mine.

### 16.5 State

| Text | Result |
|---|---|
| **The rule "R6 and R7 leave `row_version`"** | **Yes, with one condition:** X-30, the same for meetings, and R8 writes no event |
| **S10 v0.9** | **Still to be read,** when its hashes come: X-24 to X-29 and this section |
| Old pointer in S10 v0.8 | N10-98 and N10-99 still expect the event `goal.ended_by_restore`; E24, G3 and §6.2 too. All must go with the smaller form |

**Not checked:** a try of any of this on a database; the code of S07 to S09, which does not exist yet. For meetings and actions I have only the designs.

## 17. S10 v0.9, the changed lines (2026-12-31)

Read: `S10_OPERATIONS_DESIGN.md` `3e6e1e04128e7119`, `S10_DECISIONS.md` `a58de54b40dca8ee`, compared line by line with v0.8; for R8 and R11 also S08 v0.8 (§5.2, §6.4, §8.3, §8.4) and S07 v0.2.10. **Only read, nothing run.**

*Correction to 16.2:* the call with `.one()` is in line 214 of `activities.py`, not 209. The author is right.

### 17.1 Answer

**Yes, with two conditions: X-34 and X-35.** Both are about R11: what R8 leaves behind must be found and finished by somebody. **The first one comes partly from my own proposal in X-30:** I wrote that the meeting worker makes the conclusion in R11, and did not ask who wakes it.

X-24 to X-33 are taken in as they were meant. The version rule, the table of places in the code and the cases N10-100 to N10-103 agree with the code as I read it.

### 17.2 Findings

**X-34 (medium, condition). Nobody wakes the meeting worker, and nobody can see when it is done.**

- *Who wakes it?* `MeetingWorkflow` starts through an event. R8 writes none, and R9 has emptied Temporal. S08's monitor starts it again in one case only: "a meeting whose start is 10 minutes over **without a check**" (S08 §6.4). The cases of N10-107 are not among them: a meeting booked in the gap whose start is still to come; one that was counted at T, so it has a check, and was cancelled in the gap; one that was moved.
- *When is it done?* R11 closes only when "no fact of R8 is without its conclusion". But a fact that is older, or says the same, "changes nothing" (S08 §8.3). It leaves no trace, so it looks open for ever.
- *A suspended tenant holds up everybody.* Its checks wait until it is active again, and the monitor starts nothing for it (S08 §6.4, §8.4). R5 even suspends tenants anew that had been set free in the gap. So R11 could never close, and the platform stop would stay for all customers.
- *Proposal:*
  1. The monitor gets one more row: a meeting whose stored state is not the one that follows from its facts, or a counted meeting whose newest read fact speaks against the count. It starts the workflow. This is useful without a restore too.
  2. The same question closes R11. `settle_meeting` derives the state from all facts, so it can be asked at any time, and no new mark is needed.
  3. Meetings of a tenant that is not active do not hold up R11. They are named to the owner and are finished after the suspension is lifted. Until then their number is shown as "not checked since the restore".
- *Cases for N10-107:* the meeting booked in the gap lies in the future; a fact that changes nothing; a suspended tenant with such a meeting: R11 closes and names it.
- E19 must carry point 1 to S08.

**X-35 (medium, condition). The same trap once more: replies that R8 fetches.** The rule of §6.2 speaks of things that *have* a version. A thing that is made new needs its **first** event.

- R8 "also fetches the incoming messages of gap and tail" (§6.3). If the restore command stores them as inbox items, there is no `inbound.received`: only the ingress login may write it.
- The monitor would still find the item after 10 minutes. But the answer of a person is `conversation.reply_reviewed`, version 2. It finds no version 1 and is put aside for good. **So the question "is this an opt-out?" could be answered, and nothing would follow.** The hold stays, so nothing is sent; but the reply is stuck.
- *Proposal:* the restore command stores no inbox item. R8 only asks whether the provider can give a complete list; if not, the row `replies_unknown`, as now. **The messages themselves come in R11, through the normal way of the ingress login, with the event.** That costs nothing, because no send is possible before R12. R11 closes only when each has been worked on, or waits for a person behind its hold; suspended tenants as in X-34.
- *One sentence more in the rule:* "Whatever would need a first event is not made by a step of the restore." The threads that are made anew and the restored opt-outs are no problem: a thread has no events, and `contact.opted_out` never has a second version.
- *Case for N10-16:* a reply from the gap without a clear word; a person answers it; the event is delivered. *Planted fault:* the restore command stores the item.

**X-36 (low). `restored_goals` says "paused" also where R7 paused nothing.** In case (b) of §6.6 the goal is `paused` or `blocked` already and only its way back changes. The row has the kind `paused`, and by §6.3 it wins on the screen. So a goal that is `blocked`, or that a person had paused, would be shown as "Paused by a restore". *Proposal:* a third kind, `way_back`, which the screen does not show; or the sentence is shown only if the state before was another one. If a goal has two rows with the same version (two restores), the newest counts.

**X-37 (low). The form of the trigger on `goals`.** The order "`session_user` first" is right, but it must be **two statements**, or a `WHEN` on the trigger. PostgreSQL checks the right to call a function when an expression is made ready, not when that part is reached. So `session_user = … AND helper()` in one condition would fail for the app, which has no right to the helper, and every pause with it. It is the little brother of X-24. *Add it to N10-104 as a planted fault.* From my knowledge, not from a run.

Beside it: the deferred look at the commit reads `goals` under FORCE row security. If the tenant is no longer set, it sees no goal. **"No goal found" must refuse.**

### 17.3 The author's four additions

| Addition | Result |
|---|---|
| Row first, then the change, and a deferred look at the commit | **Yes,** with X-37 |
| `restored_goals` names `restore_id`, not the epoch | **Yes.** The epoch row comes only in R10 |
| The meetings to be closed as items with a mark, stored in R5 | **Yes.** The hash can cover only what is stored before the agreement, and a later mark is refused |
| `installed` only if `database_epochs` and `restore_steps` are both empty | **Yes.** Should somebody run it on an old copy before R5, the second lock of §5.1 still refuses every program, because the last file of the outside list is not known |

### 17.4 The three places the author asked about

- **§6.2, §6.1, §6.3 (versions):** right for goals, actions and meetings that exist at T. X-34 and X-35 are what is missing around it.
- **§6.3 (the version stays):** right. The results in N10-103 fit `decide_goal_command`: cancel on a cancelled goal is "no change", pause and resume are refused as closed.
- **§6.6 (two changes):** right. The states and the ways back fit the CHECKs of 0003. The limits are said openly: an owner of the tables cannot be held by a trigger. The second comparison is worth it. Whether the rest of the risk is acceptable is for the security reviewer and the owner.

### 17.5 State

| Text | Result |
|---|---|
| **S10 v0.9** | **Yes, with two conditions:** X-34, X-35. It can be saved as a draft |
| **S08** | One addition with its next version: the row of the monitor (X-34), beside the sentence in E19 |
| Lock list v0.10 | Still "not yet (W)", until B, A and C have run |

**Not checked:** the security reviewer's report, which v0.9 answers too; any try on a database. S07 to S09 do not exist as code.

## 18. The author's two gaps in S10 v0.9, and the words in the S08 draft (2026-12-31)

Read: `S08_REPLY_SCHEDULING_DESIGN_v0.9_draft.md` (`a2bd6b0bca26842d`), its changed lines against S08 v0.8; the places in S10 v0.9 that belong to them. **Only read, nothing run.** The final S08 v0.9, S09 v0.11 and S10 v0.10 are still to be read.

### 18.1 Answer

| Answer of the author | Result |
|---|---|
| A closure made by the restore names the restore in place of a person | **Right, but it is not "one case": there are two** (X-38) |
| `failed` comes only from a receipt; what the calendar does not know stays `needs_person` | **Right** (18.3) |
| An open fact is a read of the restore without its row in `meeting_check_claims` | **Right idea, and better than my proposal in X-34. The words need three corrections** (18.4) |

### 18.2 The closure

The rule is right: R6 has no signed-in person, and the agreement by name and hash stands in `restore_steps`.

**X-38 (medium). There is a second closure in a restore, and it has a person.** S10 §5.2 carries the closures of the gap in the outside list, with the ID of the person who closed, and R5 writes them again ("a closure is there again"). Its writer is the migration login too, without a confirmation. If 0012 lets only the closures of R6 pass, R5 is refused and stands still. So 0012 needs both:

| | R5: a closure from the list | R6: a new one |
|---|---|---|
| Names | The person from the list, **and** the restore | The restore, no person |
| Condition | R5 is open; an entry of the list | R6 is open; the meeting is marked in the agreed list; its order was carried out |
| Reason | As in the list | Only `erasure` |

- A CHECK: a person, or a restore, or both; never neither. A row without a restore needs its person, as today.
- The approver login writes the same table. So its trigger must have the form of X-37: `session_user` first, and the look at the restore in a statement of its own.
- The trigger that keeps count and closure apart stays as it is, for these rows too.
- *Say also* whether the list carries closures with the reason `doubtful`. §5.2 names only `erasure`. If they are not carried, a meeting that a person had closed as doubtful is open again after the restore and may be counted. That gives something back that a person had taken away, so I would carry them.

### 18.3 A meeting that the calendar does not know

Right, and the safe side. "Not in the list" is no receipt, and a late call could still book. The way out exists: a person can have the calendar read again, or close the meeting as not counted (S08 §8.4). If its action was `dispatching` or `unknown` at T, S07 asks the provider as usual, and a `failed` can come from there. The slot stays locked; S08 accepts that already.

### 18.4 What an open fact is

The claim is written first in the transaction that stores the result, and there is one for each read. So it leaves a trace also when the fact changes nothing. That closes two thirds of X-34: the monitor can find it, and R11 can see when it is done. **Three corrections:**

1. **Say "a stored *fact* with the source `read` whose read has no claim", not "a read".** The row in `calendar_reads` is committed *before* the question. If the calendar does not know the meeting, or the question fails, there is a read without a fact. By the present words it would stay open for ever. *A gain:* the worker stores fact and claim in one transaction, so outside a restore there should be no such fact at all, and nothing must mark which reads were made by the restore. The author should confirm that no other path of the worker stores a read fact without a claim: §8.3 has "the calendar is read" when two facts with the same number differ.
2. **The worker must use the stored read, not ask anew.** "In the usual way" means: a new row in `calendar_reads`, a new question, and a claim for the *new* read. Then the read of the restore stays open for ever. One sentence: "For an open fact it asks nothing. Its transaction begins with the claim for exactly this read."
3. **What was erased or suspended must not count as open.** If a person or goal is erased between R8 and the work of the monitor, the transaction finds the mark and stores nothing, so the claim is gone too. Clean-up can run in this time (X-29 even asks for it). So the look leaves out erased ones. The suspended tenants stay as in X-34: named, and they do not hold up R11.

**The monitor needs one more right:** today it sees "state and time columns" of meetings, not `calendar_facts` and `meeting_check_claims`. Only the IDs of read, meeting and event, no hashes of attendees. This belongs to the owner's review of the rights.

### 18.5 Other first versions that are missing

The coordinator asked the author for more cases like X-35. I looked too:

- **X-39 (medium): the hold that is restored without its reply.** S10 §6.2 gives it one button, "Treat as opt-out". In S08 this answer is a row in `reply_reviews`, which points to the inbox item, and the event `conversation.reply_reviewed` with version 2 of that item. **The item does not exist.** So either the row is refused, and the person cannot press the button, or the event is put aside. The button needs its own way: store the opt-out and end nothing else, with no review and no `reply_reviewed`. If R11 fetches the reply again (X-35), the item comes with its first event, and the question can be asked in the normal way.
- *Opt-outs from the gap:* no harm. `contact.opted_out` always has version 1, so nothing waits for it, and S08 does nothing with it. But the second half, the settlement, must still be made for them; S08's monitor does that for what is left over. I would name it in R11.
- *Threads made anew, stops, holds:* they have no events with versions.
- *Actions:* nothing new is made; `requires_human` is final.

### 18.6 State

The two answers are right in their direction. **For S10 v0.10 and S08 v0.9: X-34 (what is left of it), X-35, X-38, X-39 and the three corrections of 18.4.** The rest stays as in section 17.

## 19. S10 v0.10, S08 v0.9 and S09 v0.11, the changed lines (2026-12-31)

Read: S10 `a69bb12dbf11ac10`, decisions `0839fd6fd197928f`; S08 `61bf2f4252de4252`, decisions `cc353a7570952acb`; S09 `b34cdb0ce7bb136f`, decisions `cb0ab122bc364270`. Each compared line by line with the version before, and the changed rules followed into the unchanged parts. **Only read, nothing run.**

### 19.1 Answer

| Text | Result |
|---|---|
| **S10 v0.10** | **Yes, with two conditions:** X-41 (with S09), X-42 (with S08) |
| **S08 v0.9** | **Yes, with two conditions:** X-40, X-42 |
| **S09 v0.11** | **Yes, with one condition:** X-41 |
| Lock list v0.10 | No place and no strength changes. Still "not yet (W)", until B, A and C have run. The model stays as it is |

X-34 to X-39 are taken in as they were meant. The table "What the restore makes new" is a good answer to the coordinator's question; I found no row that is missing.

### 19.2 Findings

**X-40 (medium, condition for S08). The new trigger would stop every check of a meeting.** The trigger on `calendar_facts` refuses a read fact of the inbound worker without its claim. It runs with the rights of this login, as the other proofs do. But §5.2 gives the login only INSERT on `meeting_check_claims`, not SELECT. The look fails, and no read fact can be stored any more: no check, no count, no reversal, also without any restore. It is the trap of X-24 in another place. *Proposal:* SELECT on `(tenant_id, read_id)` of `meeting_check_claims` for `revenueos_inbound`, in the list for Q-266. *Case:* one normal check with the real login; *planted fault:* the right is missing.

**X-41 (medium, condition for S09 and S10). The order that waits for a meeting can never be carried out.**

- `purge_contact_in_goal` looks for content of this person that the order does not name, "actions, messages, …, **facts**, bodies" (S09 §4.2). If there is some: `order_incomplete`.
- *In a restore:* the items of a left-over order are searched as the last act of R5. After that R8 reads the meeting anew and stores a **new** fact. The order does not name it. So N10-94 (b), "the clean-up command carries out the part `meeting`", cannot come true. And nobody can make the order anew: only the migration login may write the cause `restored`, only in R5.
- *Without a restore too:* the wait ends because the calendar reports a cancellation, or because the check is done. Both store a new fact. So N9-104 (a) and (c) end in `order_incomplete`, and a person must decide anew each time. **This is an old gap. I have read this part several times and did not see it.**
- *Proposal:* for the part `meeting` the order names the **meeting**. All facts, attendees and bodies of calendar events of this meeting count as named, whenever they came. That is no wider than what the person decided: the whole meeting. Texts stay as they are: a new reply still needs a new order.
- *For a whole goal* the same for its meetings. A left-over order for a whole goal (X-29) can still become incomplete, because R11 may fetch a new reply into it. Then a normal new order is needed. The sentence in R11, "Cancel it, then it will be erased", should not promise more than that.

**X-42 (medium, condition for S08 and S10). Fetching can stop all sends of a customer.** The fetching begins one hour before T, so it always meets messages that are there already. S08 compares their body hash. "The same event ID with other content" stops **all sending connectors of the tenant** (§6.2 no. 2, §7.5). A provider's list hardly gives the same bytes as its webhook did. So one message in that hour would be enough, for every customer.

- *Proposal:* a fetched message whose event ID is there already is a repeat and ends there. Its text is still searched and may suppress (the first half of §7.5); no connector is stopped.
- *The same the other way round:* after R11 the provider may still deliver a webhook for a message that was fetched. The stored row must say that it was fetched, and the hash is not compared then either.
- *Case for N10-16:* one message from before T, fetched with other bytes; one webhook after the fetching. *Planted fault:* the hash is compared.

**X-43 (low here; for the security reviewer). Who fetches?** "The login of the ingress" is clear, the program is not. The public process should get neither a key for reading at the provider nor a way to switch the window off.

- *Proposal:* a command of its own, only for R11, with the login of the ingress. It shares the function that stores. The public process has no parameter for it.
- The row says how it came (`webhook` or `fetched`). `key_id` and `sent_at` belong to a signature, which a fetched message does not have.
- *Why it matters:* what is `outside_window` "may only stop, never free anything". A fetched message may free: a person can answer "no" to it. So the trust lies in our own question to the provider.

**X-44 (low). Two small things that are not written down.**

- *The restored hold and its reply:* the event ID stands in the outside list, but where does the database keep it? The rule "no ends both" needs a column on the hold, with the **provider** beside the ID, because the inbox is unique over both.
- *The monitor:* to find the meeting of an open fact it also needs `provider` and `provider_event_id` of `meetings`, and the marks of the thread. §5.2 names only "state and time columns" of meetings.

### 19.3 What the author asks the reviewers

| Point | Result |
|---|---|
| 1. A booking that started in the gap can never be counted | **Right.** The receipt points to the start, and the start is gone. The outside list knows that a send began, but not what the proof needs. Too low a number is the safe side, and Q-333 tells the owner |
| 2. The window of 300 seconds does not count for fetched messages | **Right,** otherwise no person would ever be asked. With X-42 and X-43 |
| 3. A closure whose person is unknown at T names only the restore | **Right.** The ID stays in the outside list; the closure itself only takes away |
| 4. The hold without its reply cannot be lifted; "no" ends both; none for a domain | **Right.** Nobody should say "no opt-out" about a text that nobody can read. The place for the event ID: X-44 |

**The claim for every read fact** answers my question from 18.4 better than a "yes" would have: now the database holds it. It needs X-40.

### 19.4 Not checked

Any try on a database. The security reviewer has seen neither v0.9 nor v0.10 of S10, as the author says; X-43, the right of X-40 and the new rights of the monitor are for them and for the owner.

## 20. My own list of triggers and what they read, before the author's table (2026-12-31)

The coordinator asked me to check the author's table of all triggers of S07 to S10 against the lists of rights. The table is not there yet. I made a list of my own first, so that I do not just follow the author's. **By reading only,** nothing was run. Read: S07 v0.2.11 (`c8c696c23898887f`; only the parts on triggers and rights, and Appendix K) with its decisions 4.1 to 4.3a, S08 v0.9 (`61bf2f4252de4252`), S09 v0.11 (`b34cdb0ce7bb136f`), S10 v0.10 (`a69bb12dbf11ac10`). The drafts of S08 v0.10 and S10 v0.11 on the disk are marked "not sent"; I have not judged them.

**Four more places have the same trap, or leave it open.** "Not named" means: not in the list of rights. The author may have meant it. But the catalogue is made from these lists, and a right that is not listed will be missing.

### 20.1 Findings

**X-45 (medium, condition for S08). Two acts of a person cannot be stored with the approver login.** §5.2 gives this login only INSERT on `reply_reviews`, `destination_hold_ends` and `meeting_closures`.
- *The answer "no" and the next step:* the trigger on `reply_reviews` asks whether `processed_at` is set. That stands in `webhook_inbox`. The login has no SELECT there. *Proposal:* SELECT on `(tenant_id, id, processed_at)`.
- *Closing a meeting:* the trigger on `meeting_closures` locks the row in `meetings` and looks into `counted_meetings`. The login has no right on either. A row lock also needs UPDATE on at least one column. *Proposal:* this one function runs with the rights of the owner, is named in the list of functions (S05 §8.6) and looks at `session_user`. Then the lock can be had only together with a closure. The other way is SELECT on the key columns of both tables and UPDATE on a column of `meetings` that can hold only one value. **The security reviewer should choose.**
- *From S09b on,* for the reason `erasure`, the same trigger also reads `erasure_orders`, and what says that the order is approved.
- *The other side:* the trigger on `counted_meetings` runs as `revenueos_inbound` and reads `meeting_closures`. That SELECT is not named either. Without it nothing can be counted.

**X-46 (medium, condition for S09). The approver login may read `users`, but not what its own triggers ask.** Row in §4.2: INSERT on many tables, SELECT on `users`, `export_files` and the named columns for I1. Not named:

| Trigger | Reads | Without the right |
|---|---|---|
| I1, on every act with step-up: "must have a role that allows the act now" | `user_roles`, `user_role_ends`, `user_ends` | No approval, no release of a stop, no role |
| I2: one active supervisor is left | The same, and ID and state of `identity_connections` | No end of a supervisor or of a person |
| `effective_from` of a rule: shorter than the one in force? | `retention_rules` | No rule |
| I3, order with the cause `request` | `privacy_decisions` | No order |
| `waits_from`: the start as it was | `meetings` (S08), ID and start | No order that waits for a meeting |

App and sender have the roles and ends by name, the approver does not. For **app**, I3 with the cause `retention` also reads `retention_rules`; that is not named. *Of `identity_connections` only `tenant_id, id, state`,* never the addresses or the hash of the organisation code.

**X-47 (medium, condition for S07). Who writes the row in `goal_locks`?** "A trigger makes the row together with the goal" (§4.1). The app login inserts the goal, but INSERT on `goal_locks` is not in its list (decisions 4.1). If the trigger runs with its rights, no goal can be made any more. For its own table S08 said it: "with the owner's rights, so no login gets an INSERT" (X-02 no. 4). *Proposal:* the same sentence in S07 and the function in the list of S05 §8.6. `connector_locks` has no such problem: the seed makes the connectors.

**X-48 (question to the authors of S07 and S08). The exception for answers in D1.9.** The trigger asks for "same goal and contact as the reply" and runs as `revenueos_sender`. §5.2 of S08 has no row for this login. Either a foreign key at the intent already proves it, then the text should say so; or the sender needs named columns of the table that the trigger reads, and never a text. It counts only once the owner's sentence is there (Q-241).

### 20.2 What fits, by my reading

- **S07:** D1 (sender; `recovered_touches`, `journal_head` and `outbox_events` are named), D2 without I1 (approver), D3 (app), D4 (app, approver, sender, inbound), stops and their releases (approver), D6 (app).
- **S07 with S10:** the release of a stop with the reason `restored` (approver: `database_epochs`, `platform_stop_events`).
- **S08:** the policies on both event tables name no other table. The trigger on `calendar_facts` needs X-40.
- **S09:** `contact_erased` (app); I1 for a resume (app: confirmations, sessions, roles, ends).
- **S10:** the triggers on `goals` and `restored_goals` with the comparison in a statement of its own (X-37). The one on `tenants` fires only for the migration login.

### 20.3 What the author's table should have

- One row for each trigger **and each login that can fire it**, not one per trigger. X-45 shows why: the pair count and closure is one rule, but two logins.
- For each row: tables and columns read, columns locked, functions called, and whether it runs with the rights of the login or of the owner.
- *Test:* each row once with the real login and one real statement that passes; a statement that is refused proves nothing, because a missing right refuses too. *Planted fault:* each right taken away once.

**Not checked:** any try on a database; whether my list is complete. I compare it with the author's table when that comes.

## 21. S10 v0.11, S08 v0.10, S09 v0.12, lock list v0.11: the changed lines (2026-12-31)

Read: S10 (`0f155ed3abccf7db`, record `022183ffcfd9450f`), S08 (`bf100123ff52cd4d`, record `f11152b5fae173cc`), S09 (`2f3543082d84708a`, record `d5c23005dec70630`), lock list (`3256cd6f71000e10`), each against the version I read before. The security reviewer's six conditions I have in the coordinator's words. **By reading only;** nothing was run.

### 21.1 Result

**Yes to all four, with conditions:** X-49 and X-50 (S10, S08), X-51 (S09), X-53 (S10). X-52 is small. X-40 to X-46 and X-48 are taken in as they were meant. *Lock list:* only pointers changed; the function on `meeting_closures` locks the same row, at the same place, with the same strength. The model for B stays as it is. "Not yet (W)" stays until B, A and C have run.

### 21.2 Findings

**X-49 (medium, condition for S10 and S08). The fetching can overtake a normal webhook and make it worthless.**
- The list is fetched "from one hour before T **until now**". The bound ends at the moment when our request was recorded. The public way in is already open then. So a new message can stand in the list although it came after our request.
- If the fetched copy is stored first, it is `outside_window`. The webhook comes seconds later, with a good signature and in time, finds the event ID and is "a repeat". It does nothing.
- *What is lost:* for `outside_window` S08 stores no receipt and no fact, and a reply may only stop, never free. So a normal delivery report, a change in the calendar or a normal reply is not worked on, only because we fetched. A second request does not help, the row is there. A clock of the provider that is a few seconds ahead gives the same result for messages from just before the request.
- *Proposal:* the program asks for the list only up to the recorded moment. What the list holds beyond that it does not store; it searches the text, and an opt-out counts. The webhook brings the message, or the next recorded request covers it. **This differs from condition 3 of the security reviewer ("anything outside … `outside_window`") for the time after the request, so it needs their word.**
- *Case for N10-110:* a message from after the request is in the list, the fetched copy comes first, then its webhook. *Expected:* `received`. *Planted fault:* the fetched copy is stored.
- *Two small points for the security reviewer:* (a) The lower bound is T itself. A normal webhook may be 300 seconds old, so a message from the last seconds before T, whose webhook came after T, would have been good; now it is set aside. T minus 300 seconds would fit the normal rule. The safe side is the present one. (b) The database does not hold the bounds, because a fetched row keeps no time of the provider. A column for it would let the trigger check them.

**X-50 (medium, condition for S10). The CHECK on fetched rows is too narrow.** "A fetched row without the reference can only be `outside_window`." Two rows break that:
- *A message that cannot be read* (`set_aside`, `unreadable`). It may have no time that can be compared, so it gets no reference. The INSERT is refused, the message is never stored, and R11 (1) "every message is stored" cannot be reached.
- *A message that is later erased.* For an erased goal or person "any kind" becomes `set_aside`, `erased` (S08 §6.4). The UPDATE would be refused each time.
- *Proposal:* without the reference the state can only be `set_aside`, with any reason; never `received`, `applied` or `ignored`. That is what the condition is about: not worked on.
- *Case:* both rows. *Planted fault:* the narrow CHECK.

**X-51 (medium, condition for S09). The right for `waits_from` names a column that does not exist.** §4.2 gives the approver `meetings (tenant_id, id, starts_at)`. S08 §5.1 lists no start in `meetings`. The start stands in `calendar_facts` (the fact with the highest `sequence`), and before the booking in `meeting_offer_slots`. My own list in section 20 had the same mistake ("ID and start"). *Proposal:* the function that sets `waits_from` runs with the rights of the owner, as the one on `meeting_closures`; then the approver needs nothing of S08 here. Otherwise named columns of both tables. The restore writes the start itself, from the list.
- *Small, the same line:* `privacy_decisions (tenant_id, id, request_id)`: by §4.1 the key is `request_id`; there is no `id`.

**X-52 (low). The number for the customer** (§6.3).
- *Counted twice:* a meeting `requested` at T whose booking started in the gap (N10-107 b) is `needs_person` in our database, **and** its event stands in the calendar without an event ID that we know. It must not be in the second number too. `list_booked` gives the `operation_key`, and the intent was there at T. So: "not known" = no action of this tenant has this `operation_key`. Add it to N10-111.
- *A closed meeting:* the text says that N goes down when a person closes one, but the rule does not name `meeting_closures`. It should.
- *A second restore:* an open row of the first and one of the second can stand for the same meetings. Only the row of the newest restore should count for the same period, or the second replaces the first.
- *Words:* "at least 0" tells nobody anything. For N = 0: "The calendar's list was not complete. There may be meetings that are not counted."

**X-53 (medium, condition for S10). The table of §20.2 is good, but N10-112 asks for "no more and no less", and some lines are missing.**
- *Missing for certain:* `created_at` of `step_up_confirmations`, set by a trigger (S09 §4.1), fired by `revenueos_identity`. It reads nothing, but the test would turn red, or the trigger is forgotten.
- *Not clear:* who makes the rows of `role_end_locks` and `seal_locks` "together with the tenant"? If a trigger does, it needs a line; if the command does, the text should say so.
- *One line for "the other rows of a restore" hides many triggers:* opt-out, hold, end of a permission, withdrawal, stop, state of an action, closure, order, fact. Each asks something else of the migration login, and the row rules bind the owner too. One line each. "One row in its step" then becomes one row of each kind.
- *The owner's functions need to see their rows.* The author notes this for the platform stop. The function "is fetching open?" also runs as the owner and reads `platform_stop_events`, `database_epochs` and `provider_fetches`, tables that are not covered by the usual tenant policy for this. Without a policy that shows the rows to the owner it always answers "no", without an error, and nothing can be fetched. The same note belongs there.
- *A second `next`* is allowed only "if the one before has ended without any effect" (S08 §5.1). The trigger may read only earlier answers, and the approver nothing of `meetings`. If the database shall check this, a right is missing; if only code does, §5.1 should say so.
- *Policies:* the table has only triggers. The rule of section 16.4 is for policies too. I know one that reads another table: the second way to name a session (S09 §4.2, H-03), login `revenueos_identity`, reads `sign_in_attempts`. One line for each such policy.

### 21.3 The security reviewer's six conditions

| Condition | In the text | Result |
|---|---|---|
| 1. Request recorded first; only the migration login, only in R11; ingress only refers | S10 §6.3; N10-110 (g) | Yes |
| 2. Held by the database; R11 known by facts that the ingress may read; never set later; no public path | One function answers yes or no, so the ingress needs no right to read; set only at the INSERT; N10-110 (a), (b), (e) | Yes, with X-50 and the policy in X-53 |
| 3. From T to the recorded request | S10 §6.3, second look; N10-110 (c) | Yes as written. X-49 asks for one change |
| 4. Once only, over both ways in | UNIQUE; first look; N10-110 (d) | Yes |
| 5. Planted cases | All seven are there. (h), the normal webhook, and (i), the control, are more than was asked | Yes |
| 6. Honest limit | S10 §6.3, last line | Yes |

**The order of the two looks is right:** first the event ID, then the bounds. The other way round a known message from the hour before T would be handled as new.

### 21.4 The author's three points

1. **A fetched row outside the bounds still says "fetched": right.** Otherwise the later webhook with other bytes would stop the connectors. The mark says how it came; the reference says whether it may be worked on. With X-50.
2. **A second meeting after the order gives `order_incomplete`: right.** The person decided about one meeting. Taking the second one along would erase what nobody had seen. It can hardly happen for one person, who is suppressed by then.
3. **The number:** the idea is right, a number that is too low should show it. With X-52.

**What only the author had:** "every trigger of 0012 that programs fire too looks at `session_user` first" is right and important. **I had missed it.** Without it every opt-out would fail from 0012 on. It stands in S10 E18 and §20.2. S07 §14.1 no. 6 still says only "without an open step the triggers refuse them"; the sentence belongs there too (for v0.2.12). `goal_resumes` I had also missed; the right is named now.

**X-48:** the author is right that no foreign key proves it, because a person can choose the thread. The named columns fit the tables of §5.1, and hold no text.

### 21.5 S07 v0.2.11

Read against v0.2.10, the lines of its Appendix K (`c8c696c23898887f`). **Yes to them.** The release of a stop `restored` asks for three things that the approver may read, and an old stop of an earlier restore does not count. X-21 to X-23 and X-30 are taken in as meant. While I was reading, the author began v0.2.12 in the same file; I have not judged that. For v0.2.12 I look at X-47, X-48 and the sentence on `session_user`.

### 21.6 Not checked

Any try on a database; the table of S05 (not there yet); whether the table of §20.2 has every trigger: the drafts often say "a trigger" in passing, and only the migrations will show it. That is what N10-112 is for.

## 22. S07 v0.2.12, and the table of S05 v0.4.12 (2026-12-31)

Read: S07 (`f3fe5791c1641300`, record `511933a14f5b4224`), the changed lines against v0.2.11; S05 v0.4.12 (patch `0a0859318391ff5c`; the file with the patch in it: `eb91aa9220aa0277`), §8.3 and §8.7 with N5-86 and N5-90, compared with §6.3, §7.3, §8.1, §8.6, and with `role_catalog.py` and the migrations 0001 to 0005 at `9a1291b`. The other changes of v0.4.12 (vocabulary, readings, names) belong to the security reviewer; I read them only where the table needs them. **By reading only;** nothing was run.

### 22.1 Result

- **S07 v0.2.12: yes, without a condition.** X-47 and X-48 are taken in as meant, `session_user` first stands in §14.1 no. 6. One small point: X-56.
- **S05, table §8.7: the eight lines are right,** and I found no trigger, policy or function that is missing. **Yes with X-54 and X-55, both about the tests,** before B3 writes them.

### 22.2 Findings

**X-54 (medium, condition for N5-86). The rule for row policies says too much. The mistake is mine.** I wrote in section 16.4: "must not name a table or a column that one of the logins … may not read", and the test for "each login that it covers, each table and column that it names". S05 took it over word for word. But the columns of the policy's **own row** need no right to read:
- *Proof in the code of today:* `audit_log_tenant_isolation` applies to all logins and names `tenant_id`. The app login has only INSERT on `audit_log` (0003, line 288; `_APP_TABLE_GRANTS`), and it writes there with every effect. By my wording this is forbidden, but it works.
- *With the test as written,* N5-86 is red on a good database: for the app login on `audit_log`, and for every login that has no right at all on a table with a policy for everybody (the agent on `audit_log`, for example). Then somebody gives a right to make the test green, or loosens the test. Both are bad.
- *Right wording:* "A policy names no **other** table, and no column of one, that a login may not read, if this login has any right on the policy's own table." The test leaves out the columns of the own table, and logins without a right on it.
- *Careful:* a policy that reads its own table again in a sub-select does need the right. `pg_depend` cannot tell this from the own row. There is none today; such a policy should be refused, or get its own line.
- *Control for the test:* the app login on `audit_log` must stay green.

**X-55 (low, condition for N5-90). For lines 1 and 2 the planted fault shows nothing.** "Each owner function without `SECURITY DEFINER` … with each fault the statement of this line fails." Lines 1 and 2 are fired by the owner role. With or without `SECURITY DEFINER` the function then runs with the same rights, so the statement passes. For line 3 the fault works.
- *Proposal:* for lines 1 and 2 the fault is shown by the catalogue (N5-81 reads `SECURITY DEFINER` already), and N5-90 says so. Or the test uses a login of its own that may insert into `tenants` and change `status`, but has no right on `tenant_locks`. That one shows that the function carries the right.
- *The same in S07 N7-118:* "each function with the rights of the login that writes" shows itself for `goal_locks` (app), not for `connector_locks` (the seed is the owner). S07 names only the goal as result, so nothing in it is wrong.

**X-56 (low, S07). The policy on `platform_stop_events` must also let the owner write.** The new sentence asks for a policy "that shows it these rows". Under FORCE row security the owner needs one for INSERT as well, otherwise neither press nor release can be stored, nor the first row `installed`. One word in §4.3.

### 22.3 The table of S05, line by line

| Line | Compared with | Result |
|---|---|---|
| 1 row in `tenant_locks` | §8.6 no. 1; no program has INSERT on `tenants` in `role_catalog.py` | Fits |
| 2 state of a tenant | §8.6 no. 3; `ADVISORY_RIGHTS`: the exclusive form for the owner of the database | Fits |
| 3 clean-up | §8.6 no. 5, three policies for the owner role | Fits. Two tenants without a set tenant is the right statement |
| 4 `evidence_items` | §6.3: quote, mark, `names_to` | Fits |
| 5 `decision_criteria` | §7.3 | Fits |
| 6 `qualification_decisions` | §7.3 | Fits. Lines 5 and 6 read each other's table, but only in INSERT policies, so there is no endless circle |
| 7 policies of 0005 | `_AGENT_POLICIES`: they read `tenant_id, goal_id, phase, run_no, expires_at` of `agent_runs` and seven columns of `model_calls` | All are in `AGENT_COLUMNS`. Fits |
| 8 foreign keys | PostgreSQL checks them as the owner of the parent and without the row rules, `rubric_criteria` too, which has no policy for the owner | Fits |

- *No other trigger or function* exists in 0001 to 0005. The policies of relay, monitor, clean-up and month look only at their own row.
- *A help for later:* "if SELECT is ever cut down to columns, those in lines 4 to 6 must stay" is true only if the lines name all of them. The columns by which the rows are found are missing (`tenant_id`, `goal_id`, `doc_no`, `id`, rubric version), and for `rubric_criteria` all columns.
- *For B3:* `catalog.py` line 177 today reports every `SECURITY DEFINER` function in `public` as a fault. It must know the three of the list. The file is on B3's list already.
- *S10 §20.2* names S05 v0.4.8. Its two lines for S05 are the same as here; it should point to §8.7 for the rest, so that there are not two lists for one stage.

**S10 §20.2 and X-53:** the wish for one line for each policy that reads another table stays right. It is about *other* tables, as in X-54.

### 22.4 Not checked

Any try on a database. That own columns need no right is shown by the code in use, not by a run of mine; N5-86 with its control will show it.

## 23. S10 v0.12, S08 v0.11, S09 v0.13, lock list v0.12: the changed lines (2026-12-31)

Read: S10 (`308cac70b9e93a01`, record `0a691a0e0d624044`), S08 (`7ccf98384e10547d`, record `2622383d79074954`), S09 (`1ff9ba67d1eeb35e`, record `7c56539123cbef2c`), lock list (`c092df161a339a6a`), each as the difference to the version I read before. **By reading only;** nothing was run. What I say about PostgreSQL here is from knowledge, not tried.

### 23.1 Result

- **S08 v0.11, S09 v0.13, lock list v0.12: yes.** In the lock list only pointers changed; no place and no strength.
- **S10 v0.12: yes with two conditions, X-57 and X-58.** Both are a few lines of text for the next version.
- **All of them can be saved as drafts now.** Nothing here speaks against that. The two proposals of X-49 still wait for the security reviewer, and the text says so in each place.
- X-49 to X-53 are taken in as meant, X-54 to X-56 too, where they touch S10.

### 23.2 Findings

**X-57 (medium, S10 §20.3 no. 2). The policies for writing are not complete for the tables without a tenant.** The text gives the owner role a policy for INSERT on "the first three" (`restore_steps`, `database_epochs`, `platform_stop_events`), and speaks of SELECT and INSERT only. But:
- *R10 writes more:* "the first row in `journal_head`, and the last file of the list as known", with the migration login. R5 notes its rows in `journal_entries` and turns an `announced` file into `written`. So the owner role also needs INSERT on `journal_head`, `journal_files` and `journal_entries`, and UPDATE on `journal_files`. Without them the restore stops in R5 or R10.
- *The journal program changes rows:* `seen_at` and `gone_back_at` in `journal_head`, the state in `journal_files`. That needs policies for UPDATE for the auditor login.
- *The worst one is silent.* `SELECT … FOR UPDATE` is also held to the UPDATE policy. If it is missing, the lock on the row of the newest epoch (§5.1) finds **no row and gives no error**. If the program takes that as "not free, skip the round", it skips every round. The mark grows old and all sends stop: safe, but the reason is hard to find. So "no row" must be an error here too, by the author's own rule; only "lock not available" means skip.
- `schema_compat` has no tenant either and is not in the list. Every program reads it.
- *Proposal:* one small table: table, login, SELECT, INSERT, UPDATE. N10-112 takes each policy away once, as it does with the rights.

**X-58 (medium, S10 §6.3, R1, R7, R8 and R11). A copy from the middle of an earlier restore: the author's rule 2 is needed for messages too.** §6.2 and N10-95 (h) already expect such a copy. Example: the first restore went back to T1 and stood in R11, with some messages fetched and some not. Then a second restore goes back to T2, in the middle of that. Its R11 asks from one hour before T2, and takes nothing older than T2 minus 300 seconds as good.
- *What is lost:* a message from between T1 and T2 that had not been fetched yet. Nobody asks for it any more. **It can be an opt-out, and the tenant gets no `replies_unknown`,** because the list from T2 on is complete.
- *The same* holds for what was sent and booked, if the copy is from before the end of the first R8.
- *Proposal, one sentence:* "If the copy holds a restore that had not reached R12, then for every question to a provider, and for the lower bound of fetched messages, T is the T of the oldest such restore." `provider_fetches` keeps this T. For that, T must stand in the database from R4 on, for example in the first row of `restore_steps`. If the provider cannot go back so far: `replies_unknown`, `sends_unknown`, as always.
- *One case for the tests:* second restore from a copy taken in R11, with an opt-out that had not been fetched.

**X-59 (low, S10 §6.3). The end of the fetching needs a small distance.** The public way in is opened first, then the request is recorded; that order is right. But a message from just before the opening, whose webhook was refused, can be missing in the list for a moment, or carry a provider time a few seconds after our request. It is then "newer, comes by webhook", but its webhook is gone. Most providers send again, so this is rare. *Proposal:* the **last** request is recorded at least 300 seconds after the way in was opened.

**X-60 (low, S10 §6.3 and `restore_unknown_meetings`). Rule 2 needs two more words in the table.**
- The row must keep **the beginning of its range.** Now it has tenant, `restore_id`, number and "complete". With a third restore the beginning cannot be worked out from the time of the restore, because the second row already reached further back.
- **The older rows must end when the new one takes over their period,** in the same transaction in R8. Otherwise the operator ends the newest row, the old one stays open for ever, "no row of an incomplete list is open" is never true, and the next restore counts meetings again that a person has already worked through.

**X-61 (low, S08 §5.1). What the database holds at a second `next`: one case is missing in the sentence.** `booking_slots` stops a second booking for the *same* time. It does not stop a second booking of the same person for *another* time of the offer, for example after the first one is `unknown`. Only the app stands against that, and the second person who approves. *Either* name it, *or* add to `meetings` a UNIQUE over tenant and thread for all states that are not over. I prefer the second; it is one line.

**X-62 (low, S09 §4.1). `waits_from` should choose the fact as S08 does.** "The highest `sequence`" does not say what happens if two facts have the same number and different times. S08 §8.3 has the rule: a read fact with an equal or higher number decides. The function should use the same rule, otherwise the start depends on chance.

### 23.3 The author's own five points

| Point | Judgement |
|---|---|
| 1. Hash of the bytes as ID | **Right.** Such a message is `unreadable` anyway (the event ID is one of the strict fields), so it stops the connectors, once, and a person looks. Two messages with the same bytes become one item; nothing is lost by that. *One addition:* the same for an ID that does not have our form (longer than 64 signs, or with other signs). Otherwise the row is refused and R11 never closes. If the webhook comes later with a real ID, there are two items; that is harmless |
| 2. Second restore asks from the oldest open row | **Right,** with X-60. And the same thought is missing for messages: X-58 |
| 3. Second `next` checked by the app | **Right not to give the approver more rights.** Two people at once cannot both get through: `answer_no` is part of the key, so the second one is refused. "Ended without effect" never becomes untrue again, so an older look does no harm. X-61 for the sentence |
| 4. No row seen is an error | **Right.** I looked for a normal act that this could break and found none: a normal webhook never calls the function, and no program starts without an epoch. The number of open meetings would show an error on the screen; that is better than a false 0. One more place needs it: the lock on `journal_head` (X-57) |
| 5. A fetched row without the reference stays `set_aside` | **Right, and my CHECK would have refused the step.** Then "is this still to be answered?" must be asked by the row in `reply_reviews`, never by the state. Otherwise an answered item stays on the screen for ever |

### 23.4 Not checked

Any try on a database. Whether a real provider gives its own time for each entry, and how fast a new message stands in its list (X-59), nobody can say before there is a provider.

## 24. S10 v0.13, S08 v0.12, S09 v0.14, lock list v0.13: the changed lines (2026-12-31)

Read: S10 (`425cb7312c9c50d6`, record `048b5d4d5a684187`), S08 (`b02b5c47695beec6`, record `acb90419b9969538`), S09 (`65c6f9892a3ef77b`, record `3e261731b6d094b4`), lock list (`3223311d2ea6715c`), each against the version of section 23. For §11.5 also the code at `9a1291b` (`agent_worker.py`, `release.py`, `check_imports.py`) and the text of S05 v0.4.12. **By reading only** for all of this.

### 24.1 Result

- **S08 v0.12, S09 v0.14, lock list v0.13: yes,** without a condition.
- **S10 v0.13: yes with two conditions, X-63 and X-64.** Each is one sentence or one word. X-57 to X-60 are taken in, and better than I had proposed in two places (the count of changed rows; `way_in_open` with the time of the database).
- **§11.5 (no route out):** the form is sound, and it says honestly what it does not hold. The judgement on it belongs to the security reviewer. My part is only: does it fit the designs? It does, with X-65.

### 24.2 Findings

**X-63 (medium, S10 §6.3 and R1). "Had not reached R12" must be asked for the moment T2, not for today.** The text takes the oldest T from the record outside if an earlier restore "did not reach R12". The normal case is another one: the first restore went on after T2 and **ended well,** and weeks later somebody goes back to T2, a moment in the middle of it. The rows in the database are right then, because they are as old as the copy. The record outside is not: it says "ended", so R1 finds nothing. For a copy from between R2 and R4 the database has no row either. Then T2 counts, and the messages between T1 and T2 are lost without a word, as in X-58.
- *Proposal:* "An earlier restore counts if it had begun before T and had not reached R12 **at T**. The record outside has a time for each step, and these times are compared." The same for "the last one that did reach R12": before T.
- *N10-117:* (c) once with a first restore that ended *after* T2; (e) says "had ended before T2".

**X-64 (medium, S10 §20.3 no. 2). The auditor login is missing at `platform_stop_events`.** The outside list takes in "stop pressed: tenant, connector, **platform**" (§5.2), and the journal program reads with the auditor login. The table lets owner, app, approver, sender, agent and monitor read, not the auditor. By the rule above the table, reading without a policy gives no error: a pressed platform stop would never get an entry. *The harm is small,* because R10 always presses a stop of its own. *But the kind of mistake is not small:* for the other sources of the list the same silence would lose opt-outs. So one planted fault more: for **each table that the list is made from,** the policy for the auditor taken away; then the row planted there is missing in the file, and the test is red.

**X-65 (low, S05 B7 and S10 §11.5). One way in which the agent worker would load `evidence`.** `release.py` in `apps/workers` is one start check for the activity worker **and** the agent worker (C). S05 adds the comparison of the vocabulary's hash, and takes the hash from a function in `packages/evidence` (S05 §5.2, §9.3). If this is put into the common check, the agent worker loads `evidence` from S05 on. The import check stays green; N10-115 comes only in S10. *Proposal:* a sentence for S05 B7: this comparison stands in the start of the activity worker only.

**X-66 (low, S08 §5.1, §7.4). Two sentences about `thread_free_at`.**
- *A meeting that has come back does not take the thread again.* Then the key does not stop a second booking beside it. So the app must ask for it: "no meeting of this thread is `requested`, `booked` or `needs_person`", under the lock of the goal. Today this stands nowhere.
- *A meeting that a person has closed as doubtful* stays `needs_person`, so its thread is never free again. That is right ("after `unknown` never"), because it may stand in the customer's calendar. But the person should read it on the screen before closing.

**X-67 (low, S10 §11.5). The collector is a way out too.** The activity worker may reach it, and with staging it sends to somebody outside. N10-61 refuses an outside target only for S10a. One sentence under "What this does not hold": what the collector passes on is limited by its list of allowed fields, and by nothing else.

### 24.3 The six points of the author

| Point | Judgement |
|---|---|
| 1. X-61: key over `thread_free_at` | **Right, and better than mine.** I had proposed "all states that are not over"; a cancelled meeting that comes back would then have been refused at every try. The lock list is right too: whoever makes or changes a meeting holds the thread first. The column stands only in the condition of the key, so changing it does not make the row lock stronger (from knowledge of PostgreSQL, not tried). X-66 for two sentences |
| 2. X-58 | **Right:** two places, the older one counts; `replies_unknown` before anything is fetched; the row alone does not close R11 in this case. **"Restores before the last one that ended do not count" is right too,** because that one had asked back to its own oldest T. X-63 for the moment at which it is asked |
| 3. X-57, the table | One entry is missing: X-64. None is too wide. `DELETE` is not named; one sentence "nobody" would close it. "0 changed rows is an error" and "whoever writes an epoch writes the first row of `journal_head`" are both right |
| 4. X-62 | **Right.** The read fact that was asked last knows most. Without a read one the later start is the safe side: the order waits longer, never too short |
| 5. `fetched`, request and event ID | **Right, and right not to look for the request:** a look that fails would lose an opt-out, and a wrong ID only makes the origin unclear. The full stop cannot be in an event ID, and the hash fits the form. It needs the word in S07 §4.1 (E5 says so) |
| 6. §11.5 | See 24.1, X-65, X-67. I compared the statement on the agent worker with the code: it has its own program, its own queue, and imports only contracts, orchestrator, persistence and its neighbours in `apps/workers`; the release check adds policy and agents. **True today.** `packages/channels` I read as an open question (Q-344), not as decided |

### 24.4 Not checked

Any try on a database or a network. How the networks of containers and of a cloud behave (§11.5): the author marks it as unchecked, and I did not look it up either.

## 25. S10 v0.14, S08 v0.13, S09 v0.15, lock list v0.14, S05 v0.4.13, S07 v0.2.13: the changed lines (2026-12-31)

Read: S10 (`4bb852e8c450b8e2`, record `fe4bb90adfbadf78`), S08 (`0a004d44a0541a17`, record `5df546d24dcb7bfa`), S09 (`65a74315348df981`, record `9f7ace31689570ae`), lock list (`0fbb5e2ed5c21174`), S05 (`858f46482083f9fb`, record `d5a6a0043498b1ed`), S07 (`ee9d8af337013740`, record `91ab78c38b55720d`), each against the version I read before. **By reading only.**

### 25.1 Result

- **S08 v0.13, S09 v0.15, lock list v0.14, S05 v0.4.13, S07 v0.2.13: yes,** without a condition.
- **S10 v0.14: yes with two conditions, X-68 and X-69.** Both are about the new part "when a row of a closed customer ends". X-63 to X-67 are taken in as meant.
- The line "where an opt-out may be missing, time heals nothing" is right, and the table by cause says the same as D1.9 in S07 v0.2.13.

### 25.2 Findings

**X-68 (medium, S10 §6.3). What comes later than R12 has no way in.** After R12 only the owner's decision can end `replies_unknown` and `list_lost`. But what if the missing thing turns up afterwards? The provider gives its complete list on day 5, or somebody finds the files. Then:
- *Messages:* the program that fetches exists "only for R11", and a request can be recorded only while R11 is open.
- *Entries of a found file:* the restore command may write an opt-out only while a step is open (E18). Fetching the replies does not help here, because an opt-out pressed on our own screen stands only in that file.
- So the opt-outs would lie in front of us and could not be stored, and the owner would have to name "a range that nobody could look at", although now somebody can.
- *Proposal, no new right for a program:* (1) The fetching program may also run after R12, **without a request:** then each message is `set_aside` as the CHECK already demands, its opt-out and its hold count, and a person looks. (2) One more exception in E18: opt-outs, suppressions, holds and ends of permissions from a **signed** file of the list may be stored later too, "because they only refuse". The text gives this same reason for the rows in `recovered_touches`. (3) The row then ends by the owner's decision as now, but the reason may be "looked at later, on …", with the range.
- *Test:* day 5, a list with one opt-out: it counts before the row is ended.

**X-69 (medium, S10 §6.3). `fetched` can end a row whose gap is older than the oldest T.** Example: the first restore ended, and a customer kept `replies_unknown`, because the provider could not go back. Months later there is a second restore. The first had reached R12, so the oldest T is T2. In R11 everything from T2 on is fetched. The trigger asks for "a recorded request of this tenant from the oldest T on", finds it, and lets the row of the **first** restore end as `fetched`. Its gap was never looked at.
- *Proposal:* the row keeps the beginning and the end of its gap from the start, not only when it is ended. `fetched` is allowed only if the request begins at or before the beginning of **this** row, less the hour. The same for `list_lost`: the numbers of the missing files.
- *In the same trigger:* a tenant can have more than one provider for what comes in. The row stands for the tenant, so it may end only when each of them has a request like this.
- *Test:* two rows of two restores; only the newer one can end as `fetched`.

**X-70 (low, S08 §8.2). The look for a meeting that has come back stands under the wrong lock.** It is made "under the lock of the goal". But the inbound worker, which brings a meeting back, does not lock the goal (it has no right to); it holds the thread. So the look should come in the statement after the lock on the **thread.** Then a meeting that comes back at the same moment is either seen, or it comes after the booking and the person sees "Two meetings with the same person". No place in the lock list changes; only the sentence there ("under the lock on the goal") does.

**X-71 (low, S05 N5-91). "After its start" is too early to look.** A program can load a package only when the first work comes. Better: after its start **and one normal call of the model,** as in N10-115.

### 25.3 The author's three points

| Point | Judgement |
|---|---|
| The end by cause, `ended_as`, the trigger with the open step | The form is right, and the limits are honest (the name of the owner; "complete" is the word of the command). X-68 and X-69 are what is missing |
| Only the app stands against a second booking beside a meeting that has come back | **Acceptable:** it needs a cancelled meeting, a newer fact, a fault in the app and a second person who approves. The harm is two entries in a calendar, and a person sees them. X-70 for the place of the look |
| N10-118 (i) to (k), N10-117 (h) | They fit the text. (i) is right to include the migration login |

**Five minutes for two clocks (X-63):** right in both directions; too much is only asked twice.

### 25.4 S05 and S07

- **S05:** X-54, X-55 and X-65 are taken in as meant. The control for the app login on `audit_log` stands in N5-86. The columns in lines 4 to 6 of §8.7 are now complete, also those by which the rows are found. §5.6 says plainly that both barriers only notice a connection. Whether that is enough for the gate is the security reviewer's word, and it is quoted as such. The last sentence there ("S10 chooses") can point to S10 §11.5: the list of addresses is chosen.
- **S07:** X-56 is one policy to read, one to insert, none to change: right. The end by time in §14.1 no. 1 is the same as in S10 §6.3, also for a cause that D1 does not know. Q-344 stands at E5 as an open question.

### 25.5 Not checked

Any try on a database for this section.

## 26. Part B: all pairs of paths, the clean run (2026-12-31)

**This was run,** on my own model of the lock list, in a container of my own (PostgreSQL 17.12, one processor, `nice` 19). Each pair began only at a load of at most 5. Model `e5332f2451bd`: the model made for lock list v0.10. v0.11 to v0.14 changed only pointers, by comparison of the texts.

### 26.1 Result

**No deadlock and no wait that ran into the limit of 3 seconds, in all 1,653 pairs.**

| Part | Pairs | Rounds | Pairs in which one waited for the other | Deadlocks | Time limit reached | Other results |
|---|---|---|---|---|---|---|
| B1 | 551 of 551 | 14,403 | 117 | 0 | 0 | none |
| B2 | 551 of 551 | 15,064 | 80 | 0 | 0 | 90 refusals, see 26.2 |
| B3 | 551 of 551 | 16,171 | 77 | 0 | 0 | 2 refusals, see 26.2 |
| **All** | **1,653** | **45,638** | **274** | **0** | **0** | 92 |

57 paths in 109 variants. In each round the first path stops before one of its locking steps, for every such step in turn; the second then runs until it ends or waits; then the first goes on. So every pair meets in the order that makes a deadlock, if the pair has one.

### 26.2 The 92 refusals are meant to be there

- All of them come from one statement: the insert of a dispatch in the path "direct dispatch". That path is an attack: it writes the row by SQL and does **not** lock the goal first. The trigger of D1 takes the row in `goal_locks` with `NOWAIT` (place 1a) and refuses if somebody else holds it.
- **All 92 were in the first run, the one of the table in 26.1: 90 in B2 and 2 in B3.** That run counted them by statement, not by pair. **The two of B3 I could not name:** the first run did not write the pair down, and in the second run they did not come again.
- The second run, to find the pairs: I ran B2 and B3 once more and counted by pair. In B2 the refusals (87 this time) were in two pairs: "send T1" with "direct dispatch" (62) and "send no right" with "direct dispatch" (25). Both sends hold the goal. In B3 there were none the second time. The two of the first time depend on which of two programs is faster by a moment; **I did not see in which pair of B3 they were.** Of the 16 pairs there with "direct dispatch", only "approval" holds a row in `goal_locks`.
- A refusal is the right answer here. It waits for nobody and stores nothing.

### 26.3 Can this run see a deadlock at all?

Yes. In the same container, with the same settings, I planted one fault: a send locks the goal *after* the action. 57 pairs with "send T1", 8,760 rounds: **45 deadlocks, in two pairs** ("send T1" with "clean goal", 24; "effect wants action" with "send T1", 21). Without the fault the same pairs have none.

### 26.4 What this does not show

- **It is a model:** the locks of the designs as lists of statements, not the code. The code does not exist yet. Each stage has its own races for that.
- **Always two paths at once,** never three or more. Mixtures of 8, 16 and 32 paths are part C, waiting without end is part A; both are still to come.
- **The second path always runs through as far as it can;** it is not stopped at each of its own steps. For two paths that is enough to find a deadlock. Part C does every step on both sides for the most important sets.
- **Times are not judged.** Other programs were running beside it.
- The second path gets 20 milliseconds to reach its wait. If it was slower in a round, the two met less exactly in that round.
- **Newer than the model:** the key over the thread of a meeting, `thread_free_at` (S08 v0.12, X-61). By reading it adds no wait of a new kind, because whoever makes or changes a meeting holds the thread first. I take it into the model before A and C.

### 26.5 What it means for the lock list

**B is done, and nothing speaks against the order.** The mark W stays until A and C have run too, as agreed. The container has been removed.

## 27. The key of X-61 is in the model; parts A and C in pieces (2026-12-31)

Containers of my own, one after the other, one processor each, load below 5. All removed afterwards. Model now `1f9a770c4e5d` (hash over seven files; the new one is `v13.sql`). Part B ran on `e5332f2451bd`.

### 27.1 What is new in the model

- `meetings.thread_free_at`, and the key over `(tenant, thread)` where it is empty.
- "meeting settle" sets it, once. "meeting moved" brings a cancelled meeting back and leaves it as it is.
- "booking" looks for a meeting `requested`, `booked` or `needs_person` **after** the lock on the thread, as X-70 asks.
- One more open meeting in a thread of its own, so that "meeting settle" also sets the field for the first time. 57 paths, now 111 variants; each runs alone without an error.

### 27.2 The key and the look, with real commits, 20 times each

In 1 to 5 the worker holds the thread and the booking comes meanwhile.

| | Case | Result, 20 of 20 |
|---|---|---|
| 1 | The worker cancels; look after the thread lock | Booking waits, then is stored. One open meeting |
| 2 | A cancelled meeting comes back; look after the thread lock (X-70) | Booking waits, then the look refuses. One open meeting |
| 3 | The same, but the look comes under the goal lock only | **Booking is stored. Two open meetings** |
| 4 | A meeting that is not over; no look at all | The key refuses |
| 5 | The same without the key (planted) | Two open meetings |
| 6 | A cancelled meeting comes back beside a newer one | Stored, as S08 wants. With a key over the states (planted) it is refused, and the fact would be lost |
| 7 | Two bookings by direct SQL without any lock | The second waits for the first, then the key refuses |

**So X-70 is now shown, not only read: case 3 is the hole, case 2 closes it.** The key cannot close it, because the field of the returned meeting stays filled. And the strength of the row lock does not change: setting `thread_free_at` passes beside a `KEY SHARE` on the same meeting; changing the `id` (control) does not.

### 27.3 The pairs again

All 275 pairs with "booking", "meeting settle", "meeting moved", "meeting check" or "clean person": 11,679 rounds, 57 pairs waited, **no deadlock, no time limit, no refusal**. Control with the planted fault, "send T1" with "clean goal": 24 deadlocks. A mixture of 8 for 15 seconds: 9,573 transactions ended well, 49 refusals by `NOWAIT`, all from "direct dispatch"; no deadlock. That mixture only shows that the piece works; it does not replace part C.

I did not run the other 1,378 pairs again. Their statements are unchanged; only "clean goal" now meets one more thread row.

### 27.4 Parts A and C in pieces

`revprobe6/partAC.sh <piece>`. Every piece makes its own container, builds the model, runs, and removes the container. Each run has its own folder, so any piece can be repeated alone, in any order.

| Piece | What | Expected, not measured |
|---|---|---|
| A1 | Waiting without end, 11 cases, decided form | 2 to 10 minutes, at most 18 |
| A2 | The same, 16 other cases | 3 to 15 minutes, at most 26 |
| A3 | A1 with the planted fault (`FOR UPDATE` on the goal). It must show the endless wait, or A1 proves nothing | 5 to 10 minutes |
| C1 | Mixtures of 8, 16 and 32 paths, 60 seconds each | 4 minutes |
| C2, C3 | Inbound work against goals, every step on both sides, half each | 32,260 and 32,666 rounds, 5 to 15 minutes each |
| C4 | The second halves of the stops against sending and approving | 17,302 rounds, 3 to 10 minutes |
| C5 | Suspension against effects | 31,243 rounds, 5 to 15 minutes |

- **A piece begins only below load 3,** and gives up after 10 minutes of waiting. It ends after 1,700 seconds at the latest, plus about 20 seconds for the set-up. At a load above 6 for 30 seconds it stops itself and writes "STOPPED, repeat". I tried this stop once with the limit set to 0: it ended after 30 seconds, and the container was gone.
- If C2 to C5 reach their time limit, the output says how many pairs are done. That piece then counts as not finished.
- **For A the machine must really be quiet,** because A judges times. The load is written down every 5 seconds; if it was high, I repeat the piece. For C a load below 5 would do; the pairs wait above that.
- Together about 30 to 80 minutes, in up to eight gaps. **Not begun; I wait for the word.**

**The mark W on the lock list stays** until A and C have run.

## 28. Part C: mixtures, and the sets with every step on both sides (2026-12-31)

Model `1f9a770c4e5d`, form as decided, one processor, a container of its own for each piece, all removed. Between 09:44 and 10:32 UTC, in gaps. Outputs: `revprobe6/partAC/`.

### 28.1 Result

**All of C is through: no deadlock and no wait up to the time limit.**

| Piece | What | Pairs | Rounds or transactions | Pairs that waited | Deadlocks | Time limits |
|---|---|---|---|---|---|---|
| C1 | Mixture of 8, 60 s | all 57 paths | 38,527 done, 214 refused | – | 0 | 0 |
| C1 | Mixture of 16, 60 s | all 57 paths | 35,334 done, 218 refused | – | 0 | 0 |
| C1b | Mixture of 32, 90 s, slower steps | all 57 paths | 7,330 done, 47 refused | – | 0 | 0 |
| C2 | Inbound work against goals, first half | 77 of 77 | 32,260 | 53 | 0 | 0 |
| C3 | The same, second half | 76 of 76 | 32,666 | 49 | 0 | 0 |
| C4 | Second halves of the stops against sending and approving | 66 of 66 | 17,302 | 27 | 0 | 0 |
| C5 | Suspension against effects | 36 of 36 | 31,243 | 31 | 0 | 0 |

- C2 to C5 together: 113,471 rounds. The limit was 3 seconds there, and 20 seconds in the mixtures. In each mixture every path ran at least 105 times.
- **The 479 refusals** are the known ones: all from "direct dispatch", by `NOWAIT` (26.2).
- **Control with the planted fault** `goal_after_action`, in the same two forms. Mixture of 32, 60 s: **51 deadlocks.** Every step on both sides, 6 pairs, 11,486 rounds: **383 deadlocks** in two pairs ("effect wants action" with "send T1" 334, "send T1" with "clean goal" 49). So both forms can see a deadlock.

### 28.2 What did not go as planned

- **C1 stopped itself once,** at a load above 6, while the mixture of 32 was running. The mixtures of 8 and 16 were whole by then, and I count them; the 32 of that run I do not count. Part of the load was my own: 32 paths that all want one processor count as load. Another agent's stack also started in that minute; I cannot say how much was whose.
- So I made the mixture of 32 a piece of its own (C1b). Each statement is followed by a pause of 0 to 16 ms. That holds the locks longer and needs less of the processor, but gives fewer transactions.
- **The machine was restarted during C2.** I threw that half away and ran C2 again from its beginning.

### 28.3 What this does not show

It is a model, as in 26.4. A mixture is chance: it does not go through every order of three paths. **Part A, waiting without end, has not run. The mark W stays until then.**

## 29. S10 v0.15, S08 v0.14, S09 v0.16, lock list v0.15: the changed lines (2026-12-31)

Read: S10 (`17a8ea21f55e77b8`, record `2f6b0f25300bcf9e`), S08 (`591ec0f29711e9c4`, record `2568f0680eba5297`), S09 (`0b39d2c560477635`, record `85090f9741d24465`), lock list (`531fc437a2e97c6d`), each against the version of section 25. **By reading only.**

**S09 v0.16 and lock list v0.15: yes. S10 v0.15: yes, with X-72, X-73 and X-75. S08 v0.14: yes, with X-74.** X-68, X-69 and X-70 are answered but for what X-72 says.

### 29.1 X-72 (medium, S10 §6.3, §20.2, N10-119): a customer whom the owner has opened early has no way in for late messages

A late request is allowed only "for a row that is open". *Example:* the provider cannot give its list. On day 2 the owner decides `not_looked_at`, and the row ends. The customer is sending again. On day 5 the list comes, with three opt-outs in it. The late run is refused, because the row has ended. **This is the hole of X-68 again, for just the customer to whom mails go out.** For the customers who are still closed, a missing opt-out does no harm yet. The row Q-333 promises the owner without a condition: "their opt-outs count at once".

*Write:* a late request needs a row `replies_unknown` with a filled gap, **open or ended.** This frees nothing: what refers to it can only suppress, hold and block, and it ends no row. N10-119 today expects the refusal for an ended row; turn it round: the owner has decided on day 2, the late run on day 5, the opt-out counts, and the next mail to this person is refused. *Planted fault:* the trigger asks for an open row.

### 29.2 X-73 (low, S10 §6.3, §20.2): a row that is written after the opening never gets its `gap_to`

If the fetching breaks off for good in R11, "the tenant gets `replies_unknown` now". The way in is open by then, and the trigger that fills `gap_to` has already run. The field stays empty for ever. Then a late run has no upper bound, and the owner's decision has no whole gap to name.

*Write:* if `way_in_open` of this restore is there already, the insert sets `gap_to` itself, to the same moment: opening plus 300 seconds. The line for `recovered_touches` in §20.2 names only R7 and R8 for the insert; R11 belongs there too. One case more in N10-82.

### 29.3 X-74 (low, S08 §6.1, N8-90): the lookup of the connector is not counted by anything

Until now 8 places stood before everything. Now transaction 1 comes first, so that the place can depend on the connector. **So every stranger gets a database connection, without a limit.** Slow bodies no longer do harm, but many short requests to invented IDs can use up the connections. A real webhook then waits longer than 1 second and gets 503. N8-90 tries only slow bodies.

*Write:* the public process keeps the list of known connector IDs in memory and renews it every few seconds. **An ID that is not in the list first takes one of the 2 places for unknown IDs, and only then asks the database.** So a new connector works at once, and strangers never hold more than 2 connections. The list only chooses the place; the key and "deregistered" always come from the database, as now. N8-90 also gets: 500 short requests a second to invented IDs, and a real webhook meanwhile.

### 29.4 X-75 (low, S10 §6.3): a late message that is older than the gap

The text names what lies in the gap, what is newer, and what has no time. The trigger refuses anything older than 300 seconds before `gap_from`. If the provider's list goes back further, the program meets a refusal that no line explains. *Write:* treated like a newer one: not stored, searched, an opt-out counts, named for a person.

### 29.5 The author's own points

- **`gap_to` by a trigger, opening plus 300 seconds:** right, but for X-73. It also fits a row from a restore that was given up.
- **A newer message is not stored:** right, for the reason of X-49.
- **What a found file holds beside opt-outs is named and not carried out:** right. Orders for erasing need the agreement of a person anyway, and the next restore applies the whole list, this file included.
- **Order in S08 §8.2** (goal, intent, thread, look, meeting, slot): **fits my model.** There the booking takes goal, tenant, platform and user; then the new intent; thread; look; the offer; meeting; slot. The offer is not named in §8.2, and its place in the lock list stays as it is.
- **§20.2 and §20.3:** the three new lines are right. With X-72 the words "is this row open" in the line for `provider_fetches` and "its row open" in §20.3 change too.
- **List of keys, held sign-in, marked entries, log of the migration login:** nothing against them. All sessions end in R7, so a held person cannot go on with an old one either.
- **Lock list, "What is proven":** part C can now be added there, from section 28. "Nothing may rest on this order" stays until A has run.

## 30. S10 v0.16, S08 v0.15, S09 v0.17, lock list v0.16: the lines for X-72 to X-75, and three points of the author (2026-12-31)

Read: S10 (`b92bd168defef722`, record `c60b9eb50595670f`), S08 (`a81084671c39ae15`, record `a6b4fddda2249d8a`), S09 (`887a8cdd817ea126`, record `b0144b83325481f1`), lock list (`196d27e233eccace`), each against the version of section 29. By reading, but for 30.2.

**X-72, X-73 and X-75 are answered in full. X-74 is answered but for X-77. Yes to all four documents, with two sentences: X-76 in S09 and S10, X-77 in S08.** Neither needs another reading by me.

### 30.1 X-77 (low, S08 §6.1, N8-90): slow strangers can keep a fresh process from learning any connector

*Point 1 of the author:* the list of what this process has found itself is fine, and better than mine, because it needs no new right. But one of the 2 places for unknown IDs is held until the end of the request, so also while the body is read, up to 10 seconds. After a start every connector is unknown. Two slow strangers then hold both places again and again, and each real webhook gets 503 before its look-up. A repeat of the provider has the same bad chance. **So "stored at the latest with a repeat" does not hold against slow strangers, and opt-outs may stay out while sends go on.** The same for a connector that was just registered.

*Write:* two separate counts for unknown IDs. **2 places for the look-up, held only for the look-up and with a short wait; after it 2 places for reading the body of an ID that was not found.** A real webhook needs only the first, for milliseconds, and then goes to the places of its own connector. N8-90: the start in the flood once more with slow bodies. *Planted fault:* one place for both.

*Point 3:* 64, 3 connections and 0.2 seconds are good as proposals. With 2 look-ups for unknown IDs at most, one of the 3 connections is always left for a known one.

### 30.2 Point 2: do the 57 paths cover the late acts?

**The acts themselves yes:** end of a role, end of a person, stop, suspension and their second halves. The locks come from the tables and triggers, not from the login. **Not covered was what is new: the sessions that end in the same transaction, the row in `sign_in_holds`, and a withdrawn connector.** So I tried these, small, as five more paths beside the 57 (`revprobe6/late.py`; model `1f9a770c4e5d` unchanged; own container, one processor, begun below load 3, removed):

- **300 pairs, 6,821 rounds, 37 pairs waited, no deadlock, no time limit.** The second path always runs through, as in part B. The sessions are locked in the order of their ID, after the end itself. The lock list should say these two things in one sentence. No place and no strength changes.
- *Not tried:* the check of the signature, the note in `journal_entries`, and the tables of the webhook keys, which are not in the model. The withdrawn connector stands there only as an update of its row.
- My first try counted for nothing, because a row was left over from the test before; the numbers are those of the second.

### 30.3 X-76 (low, S09 §5.4 and §4.1, S10 §6.2): a sign-in at the same moment slips past the hold

The late act writes the hold and ends the open sessions. A sign-in that runs at the same time does not see the hold yet, and the late act does not see the new session yet. Tried with real commits: **in 40 of 40 cases the held person had one open session afterwards,** whichever of the two began first. The next sign-in was refused, as it should be. In R5 this cannot happen, because nobody is there and R7 ends all sessions; it is new with F10-9. For an end that I2 permits it does no harm, because each request reads roles and ends again. A held person still has the role, so the session is good for up to 8 hours, without step-ups.

*Write:* **the look at each request, which already reads session, user, roles, ends and tenant, also asks for an open hold.** The login of the identity has this right already. No lock is needed, and the ending of the sessions is then only tidiness. One case more in N10-122: sign-in and late hold at the same moment; the next request is refused. *Planted fault:* only the insert of a session asks.

### 30.4 Lock list

Yes to v0.16 as far as it changed. "My reading, not tried" can now point to 30.2. **The mark W stays until part A has run.**

## 31. S05 design v0.4.18: the changed lines since v0.4.13, and sketch B5 v6 §9 (2026-12-31)

Read: `s05/build/repo` at `c199ebf`, design `fc52a34666c34398`, record `f37d659554e0f7be`, sketch `f8082aab43410077`; beside them the code of B5's first half and of S04 (`call_model.py`, `ledger.py`). **By reading only; nothing was run.**

**Yes to v0.4.18, with X-78 to X-81, X-83 and X-84. No to rule b14 of the sketch as written (X-82); the rest of §9 yes.** For B3: X-79 first, then X-78 and X-80.

### 31.1 What touches the migration (B3)

**The form is right.** Exactly one of company or reason, the closed list of three, no right to change a row, several accounts without a company in one goal (the UNIQUE key does not count NULL): all fits. **The policy of line 9 keeps the rule of X-54:** it reads one other table, `goal_candidates`, on which its only login has `SELECT`; the columns of its own row need no right. Line 9 names all columns that it reads. Its statements that must pass cover both answers.

**X-79 (medium, condition for N5-92): two ways to write this policy wrong, and one of them no case of N5-92 finds.**

- *The names.* `goal_candidates` and `goal_documents` both have `tenant_id`, `goal_id` and `candidate_no`. In the sub-select a name without its table means the inner one. `c.candidate_no = candidate_no` then compares the row with itself and is always true. The policy asks "is there any account that fits?", not "does this account fit?". **With one account in the goal every case of N5-92 is still right.** So: write each outer column with its table (`goal_documents.candidate_no`), and give N5-92 a goal with **two accounts, one with a company and one without**: a document under the second is refused, a `no_documents` under the first too, and the control beside each passes. *Planted fault:* one outer name without its table. The same for the company in the policy on `evidence_items`, and for the policy of §7.3.
- *The empty value.* An accepted document has no `refusal_code`. `refusal_code NOT IN (…)` is then neither true nor false, and the policy refuses the good document. So `IS DISTINCT FROM`, or ask for `document_id` first. The good page in line 9 finds this one.

**X-78 (low, §7.3, N5-92): an account without a company can be stored as `unqualified`.** The probe of §7.3 says so: "`needs_review` and `unqualified` are accepted". But `unqualified` needs a confirmed fact against it, and such an account can have none. A mistake in the code would silently drop a company of which we only found nothing. The policy reads the column already. *Write:* without a company only `needs_review`. One case more for each of the three reasons, and the text of §7.3 and §8.1 ("can never be `qualified`") becomes "can only be `needs_review`".

**X-80 (low, §7.1 rule 2, §8.1): the look at the host has no column.** When an account is decided, code looks for the host of its page in `goal_documents.address` over all goals of the tenant. There is no index for it, and the host must be cut out of an address in a second place. The rule also does not say which kind of reading counts. With every kind, a newspaper that is itself an account meets all companies that were read in its pages, and always goes to a person. *Write, while the table is still being made:* a generated column `page_host`, the host if `kind` is `company_page` and there is an address, otherwise empty; an index `(tenant_id, page_host)`. No program writes it, so nobody needs a right for it. The rule: "at a reading of the kind `company_page` of another company". Not tried.

*One limit to name there:* a decision never changes. If the other company is read only after the first one was decided, for example in a later goal, the first one stays `qualified`. "Also the one that came first" holds only when both were read before.

### 31.2 Joining companies on a shared host

The rule is right: a host alone says nothing, and in doubt nothing is joined.

**X-81 (low, §7.1 rule 2, b9, b10): a name of common words must not join.** Line 16 of §6.5 says that such a name can be told from nothing. But in rule 2 it still counts as "the same name". Two firms called "Our Company Ltd" or "Tamil Nadu Textiles" on one shared host, both without a number, become one, and the gate allows no wrong merge. *Write:* rule 2 joins only if the name is distinctive (`is_distinctive`); otherwise like another name: not merged, `identity_conflict`. One case more in N5-22 and in case 38. Row Q-200 in the decisions still says "same register number or same domain only"; the owner reads that row, so it needs the words of rule 2.

### 31.3 The second half of B5 (sketch §9)

**X-82 (medium, b14 and case 40): the phase is not the task, and `run_no` does not count over the calls of a task.** In S04 a phase is `task:<task>:<call>` (C, `task_phase`), and `run_no` counts the attempts **within one phase**, from 1 (C, `ledger.py`: highest `run_no` of this phase plus 1). A tool result is stored under `task:2:1`, the answer under `task:2:2`, mostly both with `run_no` 1. **"Same phase, `run_no` below the answer's" finds nothing, so every claim would be refused as `no_such_passage`.** If somebody mends that by comparing `run_no` over all phases of the task, a result from a second attempt (`task:2:1`, run 2) is missing for an answer in run 1.

*Write:* what the answer could see is exactly what `call_model` put into its context: **the rows of `tool_calls` of the same tenant, goal and task, with a call number below that of the answer; whatever their `run_no`.** Best with one function for the list of these phases, used in both places, so that they cannot drift apart. Case 40: "of a later **call** than the answer"; as control a result from `task:2:1` run 2, with the answer in `task:2:2` run 1.

*To the question for the security reviewer:* the author's aim is right, and "the same attempt" would refuse everything. An earlier attempt at the same call that failed or was refused has no row in `tool_calls`. The word stays the security reviewer's.

The other rules (b1 to b13, b15 to b18): nothing against them. b7 and the policy fit together, because the account is inserted before its readings in a statement of its own. *One small edge in b6 with b7:* if the limit leaves room for one document only, and just this one is unreadable, the account gets `no_readable_text`, although not every document was read. It goes to a person anyway; a word in b7 is enough.

### 31.4 §6.5, the rules for a certain fact

"Read exactly what gives a value, read widely what refuses" is the right line, and the limits are named honestly.

**X-83 (medium, §6.5, before the first version of the rules is on the main branch): three kinds of sentence that give a wrong fact.** By reading the code, not tried:

| Sentence on the company's own page | Fact today | Why |
|---|---|---|
| "We completed our cloud migration." | `need_signal`: cloud migration | No word for "done" stands in `_PAST` or `_DENIED`, and `_need` asks only for the words of the term. **`need_signal` is a required criterion, and such a sentence is common, so this can make accounts `qualified` that have no need any more** |
| "“We have 400 employees and saved much time,” says Ravi of Birch." | 400 employees | A customer's words. "We" counts on the own page; "says" is not among the words behind a name, and two single names do not make a row |
| "We closed down our old line in Chennai." | `inactive` | "closed down" has two words, so it counts as a status. A living company becomes `unqualified` |

*Write:* (1) for the need, words of something finished refuse: completed, finished, done, successfully, "have moved", "have migrated", "now live", "is complete". (2) On the own page "we" does not count if the passage or a neighbour holds "says", "said", "according to" or a quotation in quotation marks. (3) In a sentence `inactive` counts only if the company itself is what closed ("the company", "we have ceased operations"); with an object behind it, `value_ambiguous`. If that is too much for now, only behind a label. Each with a case. All three cost recall, never a wrong fact. What stays open belongs in the list of limits.

### 31.5 X-84 (low, §6.4): a harmless change ends all facts after all

The text gives as the reason for a version instead of a hash: "a harmless change of the code must not end all facts". But the test asks for a new version as soon as anything in the used modules changes except comments, and `DERIVE_VERSIONS.txt` allows each version one line only. A renamed variable, or the next version of Python, therefore makes every stored fact `not_confirmed`. *Either* say so plainly: each release that touches these modules ends all facts, and its notes name it. *Or* allow a second hash line for the same version, and the security reviewer agrees in the change that no value differs. I would take the first for S05: it is the safe side, and there are only invented data.

### 31.6 The other changed lines

A source is asked only about a company that it found itself; the link to the review only in this repository; the hash before the parsing; the hook in the activity worker as a second line; `no_readable_text` beside `no_documents`; the Tamil words as unread in the gate record; N5-91 with one normal call: **nothing against them.**

## 32. S07 v0.2.15 (changes since v0.2.13), with the lines of S10 v0.18 on the same two questions (2026-12-31)

Read: S07 `09f588d3546206d7`, record `c37668e903f1ab67` (appendices N and O; §4.1, §4.4, D5, §14.1, N7-119, N7-120; decisions no. 52 and 53); S10 v0.18 `638c9061a385c2de`, lines 484 to 486, 970, 1209, 1211, appendix Q; S10 record `0e898616b40cda3a`, line 134. **One short trial:** only the second key of `stop_events`, on a small table of its own (`revprobe6/stopkey.py`, PostgreSQL 17.12, container removed). All else by reading.

**Yes to both, with X-85 as a condition; X-86 to X-88 are low.**

### 32.1 The second key on `stop_events`: right, and it works (T)

| Tried | Result |
|---|---|
| Without the key: the same cause twice for the whole tenant | Two stops. So the gap is real |
| With the key: the same again | Refused (23505); with `ON CONFLICT DO NOTHING` no row and no error |
| The same cause for the tenant and for a connector | Both stored; the second for the same connector refused |
| The same words from another login (`code`), or for another tenant | Stored |
| Two stops by persons, two by the suspension (empty `source_ref`), two releases | All stored |
| A stop with `restored` is released, then the same cause again | Not stored again. That is what we want |
| One is open and not committed | Only the same cause waits. A person, another cause and `code` go through |

`NULLS NOT DISTINCT` on the old key would be wrong: two persons could then not both press. The partial key is the right form.

**X-88 (low, §4.4, §14 no. 1): say how the insert is written.** `ON CONFLICT (tenant_id, pressed_by, source_ref, connector_id) DO NOTHING` does **not** catch the second key: it ends with 23505 (T), and everything in the same transaction is lost with it. *Write:* `ON CONFLICT DO NOTHING` without naming columns, for every insert into `stop_events`. The repeat in N7-119 finds it, if it runs with the note in `journal_entries` taken away.

### 32.2 What counts as a later act

**The release in R12 is not a later act: right.** Otherwise no late platform stop could ever count. Both texts say the same.

**X-85 (medium, S07 §14.1 no. 6, S10 §6.3): the release of a stop must not swallow a suspension.** S07 names one object for both: "for a stop or a suspension the object is the tenant or the connector, and the later act is a release or a lifting after R12". *Example:* R5 pressed a tenant stop again. After R12 a supervisor of this customer releases it; that is the normal course. On day 5 a found file says that the operator had **suspended** this customer. There is "a release after R12 on the same tenant", so the suspension is only named, and the suspended customer goes on. But a person of the customer may never lift a suspension, and §8 keeps the two apart in the other direction too ("Lifting the suspension never starts sends again. The stop stays"). *Write, two lines:*

- For a **suspension** only a lifting after R12 counts (`tenant_status_changes`, which 0012 brings).
- For a **stop** only a release after R12 counts, and only of the same scope: a release for one connector says nothing about the tenant or another connector.

Case for N7-119 and N10-119: stop released after R12, then a file with a suspension: carried out. *Planted fault:* one look for both.

**X-86 (low, S07 and S10): a press is not a later act.** For the platform both texts let "a press or a release" count. Who presses for a new cause has decided nothing about the old one. If the late stop is then only named, the release of the new stop starts everything, and the lost stop is known only to the record outside. For tenant and connector S07 already counts only the release. *Write:* only a release after the one in R12.

*A thought for the coordinator, no condition:* since G-02 a release names the one stop that it ends. A stop from a found file is not in this database, so nobody can have released it here. To be strict, every late stop would count, and a person would release it with one act. That is simpler and safer; the price is one more release, for the platform a pause for all customers until then. The ruling as it stands is possible too.

### 32.3 A hold whose reply was already answered

**The coordinator's proposal is right: named, not carried out, also with an answer from R11.** Two reasons. The answer is about exactly this reply, found by provider and event ID, so no clock is needed. And nobody would be asked a second time, because `opt_out` can be answered only once, so the address would be held for ever. If the answer was "yes", the opt-out stands and protects more than the hold.

**X-87 (low, S07 §14.1 no. 6, S10 §6.3): two words are missing.**

1. *Which answer:* the one to the question `opt_out`. `reply_reviews` also holds `thread`, `next` and `seen`; none of them ends a hold.
2. *An answer at the same moment.* The command looks, finds no answer and stores the hold. Meanwhile somebody answers "no", and that ends only the holds it can see. The late one stays for ever: the very case that the rule wants to prevent. *Simple way out:* the ingress stores each reply together with a hold of its own, in one transaction (S08 §6.2). **So if the reply is here and has a hold of its own for the same address, open or ended, the entry is only named, whether answered or not.** Nothing is lost, because its own hold stands or a person has ended it. The look for the answer is then needed only if the own hold is for another address, for example because the start of the send was lost and only the sender could be held.

*Case:* a reply that is here and not yet answered: no second hold; after "no" the address is free. The control in N10-119 (a hold whose reply nobody has answered) then needs a reply that is **not** here; it should say so.

### 32.4 The other lines

- **A late platform stop does not make the restore "not over":** right. The look asks only for the stop that this restore pressed. A tenant stop can still be released meanwhile; nothing is sent, because the platform stands.
- **The trigger asks for the end of the restore, the command for the later act:** right, and the limit is named. Nothing is possible between the end of R11 and the release in R12, or in a database that was never restored.
- **The late run for an open or an ended row; `restored` and `fetched` for one login each; the monitor makes the second half; the suspension goes the whole way of §8:** fit S08, S10 and §29 and §30 here.
- **`organization_id` is `NOT NULL`:** fits S05 §8.1. An account without a company can have no contact.
- **Lock list:** no place and no strength changes. The new key lets only the same cause wait for itself, as the old key does for connectors. **The mark W stays until part A has run.**

## 33. S05 design v0.4.19: §8.1, §8.7 and N5-92 (2026-12-31)

Read: `1572e91808782ea8` at commit `0300105`. **Tried (T):** the four policies of §8.7 lines 4, 5, 6 and 9, written by me from the words, on small tables of my own (PostgreSQL 17.12, app login, `FORCE` row rules; `revprobe6/policies31.py`, result `policies31.out`; container removed). Each outer name once without its table, each comparison once left out, and three other ways to go wrong. *Limit:* these are my policies, not those of B3.

**Yes to §8.1 and §8.7, DB-4 included. N5-92 finds every way of writing the policy of line 9 wrong but one (X-90). For the other three policies it does not yet (X-89).**

### 33.1 The policy of line 9 and DB-4

**As the words stand, no name means the inner row.** Four columns stand in both tables: `tenant_id`, `goal_id`, `candidate_no` and, new, **`company_ref`**. `refusal_code` stands only in `goal_documents`; without its table the policy is the same (T). Please name the four in §8.1; today the example has only one.

| Written wrong | Found by the words of N5-92 (T) |
|---|---|
| `candidate_no` or `goal_id` without its table, or not compared | Yes: a document under the one without a company |
| `company_ref` without its table, or not compared | Yes: another reference under the one without a company. **Only this one case finds it, and only if the reading carries the right reason;** with a wrong reason it is refused anyway. Please say so in the case |
| `NOT IN` | Yes: the good page is refused |
| The reference asked for under an account with a company too | Yes: the second reference |
| `tenant_id` without its table, or not compared | **No, by no case: X-90** |
| Under a company only "empty or `no_readable_text`" allowed | No. One control more: a reading refused as `duplicate` under an account with a company **passes** |

**The unique rule works (T):** the same reference twice in one goal gives 23505 in all mixtures; in another goal it passes. Without the rule both are stored. It fits b3 and b11 of the sketch, and the synthetic source, where a company has the same `ref` in every register row. `page_host` gives the host, empty, empty (T).

### 33.2 X-89 (medium, N5-92): the other three policies need cases of their own

N5-92 plants "one outer name without its table, in each policy". One is not enough: each name can be forgotten alone. These cases find what is missing (each T: right with the right policy, wrong with the fault):

| Policy | Add this case | Otherwise unseen |
|---|---|---|
| **6, decisions** | In the goal with two accounts, all criteria met for both: `unqualified` and `qualified` for the one without a company: refused. N5-65 does not say that a second account stands beside it | `candidate_no` in the question for the company |
| | **`qualified` for an account without criteria, while its neighbour has all five met; and while the same number in another goal has them: refused** | `candidate_no` and `goal_id` of the criteria. **An account would be `qualified` on the facts of another** |
| | **`qualified` with a rubric version that does not exist, and no criteria: refused** | `rubric_version`. The policy then finds some rubric, but no criterion that is missing, and **stores `qualified` without any criterion** |
| **5, criteria** | A criterion for an account without a decision, **beside a decided account,** and while the same number is decided in another goal: passes. Also in the last column of line 5 | `candidate_no`. The second account of a goal could get no criteria any more |
| **4, facts** | A true quote of document 1, noted at document 2 of the same account; and of the same numbers in another goal: refused | `doc_no`, `goal_id` |
| | A true quote at a document of the neighbour account: refused with **42501**. With the fault it is 23503, because the foreign key still holds | `candidate_no`; no hole |
| | A fact for an account without a company **that has a document all the same** (put there by the owner of the tables; beside it an account with a company): refused | **The whole question for the company in line 4.** Today "a fact on it" is refused because there is no document. So the planted fault "each condition left out" stays green here |

The second look at `rubric_version` (all required criteria met) cannot be told from the right one while there is one rubric. It would refuse too much, not too little.

### 33.3 X-90 (medium, N5-92): the tenant cannot be tested with rows

"Each of the three comparisons of **tenant**, goal and account number left out" is a planted fault that never turns red. The row rules of the inner table hide every other tenant, so `tenant_id` without its table, or not compared at all, changes no answer, in all four policies (T; also with the same goal number in a second tenant). Whoever builds N5-92 as written gets a red mutation run, or takes the fault out.

*Write:* for the tenant the test looks at the catalogue. `pg_get_expr(polwithcheck, polrelid)` gives every name with its table. Two looks:

1. **No comparison has the same column on both sides** (`c.candidate_no = c.candidate_no`). That found **every** forgotten name, all 23 of them, the tenant too, and nothing in the right policies (T). The words of N5-92 find 7 of the 23; with the cases of 33.2 it is 16, and the rest are the six for the tenant and the second look at `rubric_version`. It is one short pattern and also guards every later policy.
2. **The whole text of each of the four policies equals the expected one,** which stands beside the list of §8.7. That also finds a comparison that was left out. The first look cannot.

The cases with rows stay: they say that the rule itself is right.

### 33.4 X-91 (low, N5-92): the code for `page_host`

An `INSERT` that names `page_host` with a value ends with **428C9** (a generated column takes none), also without the right to the column; only with `DEFAULT` it is 42501 (T). N5-92 expects 42501 for a missing right. So expect 428C9 for this case, and let the catalogue say that no login has the right.

## 34. S05 design v0.4.20: N5-92, and what 0006 checks beyond the table (2026-12-31)

Read: `ae66a59a` at commit `4734fc6`; beside it the real 0006 of B3 (`b3_work`, `45fa9657…`, not merged), its two test files, its list of planted faults and the contract. **By reading only; nothing of mine was run.** The results of the planted faults are those in the log of B3's author.

**Yes. Every way that I found is covered by the words of the design. The extra rules refuse nothing that S05's flow stores today, but for one corner case (X-92).**

### 34.1 Are the ways covered?

- **The four real policies:** every column of the own row that also stands in an inner table is written with its table. They are my policies of section 33 in another form, but for the facts: there the account is joined to the reading. In that form `tenant_id`, `goal_id` and `candidate_no` without a table cannot even be made, because three tables have them.
- **Forgotten names:** the look for a column compared with itself finds each of them, in all policies of the database. B3's pattern also sees `IS NOT DISTINCT FROM` and `<>`.
- **Left-out comparisons:** goal, account, document and reference by rows; tenant and rubric by the whole text of the policy, which `role_catalog.py` holds as PostgreSQL gives it back.
- **The new cases of X-89 stand in N5-92,** and B3's tests have each of them, `qualified` with a rubric that does not exist and no criteria included.

**X-93 (low, N5-92 and B3's list of faults): three names are not planted, and one sentence is too narrow.**

1. N5-92 asks for *each* outer name. B3's list has 15. Missing: `g.doc_no = doc_no` in the policy on facts, and `r.rubric_version = rubric_version`, twice, in the one on decisions. The look at the catalogue would find all three (tried on my policies, section 33), so this is a gap in the proof, not in the guard.
2. "Those of the tenant turn only the looks at the catalogue red" is also true for the **second** look at `rubric_version` (all required criteria met), while there is one rubric. Add it. Otherwise somebody expects a red row there.

### 34.2 Do the extra rules refuse something that the flow needs?

| Rule | Checked against | Answer |
|---|---|---|
| Foreign key to the run | Each of the four rows is written by a run that is stored before it. A task that ends without a decision writes none (N5-64) | Fits |
| With a document: source, kind, licence, expiry | Every source has all four. A reading that is refused as a whole may leave them empty | Fits |
| `instructions_suspected` exactly with `marked_by` | b13; a refused reading has neither | Fits |
| The value fits the predicate | `check_value` in the contract; any code for industry and region. The false row of N5-50 (400 beside "40 employees") can still be stored, as the test needs | Fits |
| The reasons fit the result | `check_reasons`, word for word; the same twelve reasons. A refused claim of `inactive` uses `doubt`, which is there | Fits |
| `name_key` at most 1,000 bytes | A name has at most 80 bytes. The worst single letter I know grows from 3 to 33 bytes, so about 860 | Fits |
| **A `domain` at most 253 bytes** | The contract allows an address of 300 bytes and does not limit the host | **X-92** |

**X-92 (low, `organization_identifiers`): a host of 254 to 292 bytes passes the intake and is then refused here.** `Address` takes it, `goal_documents` stores it with its `page_host`, and the next insert, the domain of the company, ends with 23514. Then the whole step is rolled back and tried again until its limit, and the goal is blocked. One page of a source would stop a goal; the design wants such a page refused and the goal to go on. Real host names have at most 253 characters, so only a wrong or hostile page does this, and the invented data have none.

*Write one of two:* in 0006 a value of at most **292** bytes (300 less `https://`), one number, before the merge; or the intake refuses such a host as `address_not_allowed`, by the same limit in `Address` and in the CHECK. The second is cleaner, but it changes the contract. For B3 I would take the first. One case: a page whose host has 260 bytes.

*A note for B5, no fault of 0006:* `name_key()` gives the key with a space on both sides. If B5 takes the spaces away, the key of a name made of signs only ("***") is empty, and the CHECK refuses it (at least 1 byte). So store it as the function gives it, or refuse such a name as `name_not_usable`.
