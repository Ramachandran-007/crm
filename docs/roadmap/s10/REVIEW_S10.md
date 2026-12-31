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

No finding overturns a design. J-01 to J-15 are answered in the text, except J-12, which lies with the author of SR-153. What the answers leave open is in P-01 to P-06.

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
