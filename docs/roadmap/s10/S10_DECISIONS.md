# Revenue OS: S10 decisions (draft v0.12)

Belongs to `S10_OPERATIONS_DESIGN.md` v0.12 (§ numbers refer to it). Date 2026-12-31. IDs Q-317 to Q-343, without gaps. All are **proposed** and not registered in `ADR_QUESTIONS.md`. Changed after `REVIEW_S10.md`, v0.3 after its §7 (rows Q-332, Q-333, Q-335, part F); v0.4 after its §8 and SR-158 (row Q-323, part F); v0.5 after its §9 and SR-160 (row Q-337, part F); v0.6 after its §13, for the new orders of S09 (row Q-332); v0.7 after its §14 and the security reviewer's conditions (rows Q-328, Q-332); v0.8 for goals that had been erased (row Q-332, parts D and F); v0.9 after its §15 and §16 and the security reviewer's sections 9 to 11 (rows Q-332, Q-333, parts D and F); v0.10 after its §17 and §18 (rows Q-332, Q-333, part F); v0.11 after its §19 and §20 (rows Q-332, Q-333, part F); v0.12 after its §21 and §22 (part F, no row); the changed lines of v0.12 have not been reviewed; the old versions are kept beside this file. **Q-317 belongs to S09** and only got its number here.

## How to read this

- **[P]** *Proposal of the S10 design.* Nobody has decided it yet. The orchestrator may take it over; the owner may object at the gate. These are not the owner's words.
- **[ORC]** *Decided by the orchestrator,* open to the owner's objection. **Not the owner's words.** All of them: section F.
- **[OPEN]** Needs a person. No agent can answer it.
- **[LEGAL]** Needs a lawyer and the owner. Nothing here is legal advice.
- "If not agreed" is the safest state. It opens nothing.
- **B1 to B16** are the lines of §3: what only the owner can supply.
- **No row here allows a cloud account, spending or a deployment.** Only a change of `AGENTS.md` by the owner can do that.

## A. Open: a person is needed

| ID | Question | Recommended | Who decides | What it means for you |
|---|---|---|---|---|
| **Q-317 [OPEN]** (S09) | An operator command may enter a supervisor when a customer has none. Must a second person agree? And may it replace supervisors who have all left the firm? | Second person: yes before real data; until then one person with a written reason. Replacement: yes, before the first real customer, but only with a second person, 7 days of waiting, notice to all who are named, and a stop by any of them (S09 §5.6). **Not built until you decide** | Owner, at the S09 gate | Whoever holds this command decides who can release a stop. **Until you decide, a customer whose only supervisor has left the firm stays stopped** |
| **Q-318 [OPEN]** | `AGENTS.md` forbids cloud accounts and deployment. May a staging account exist, and who may do what in it? | Not now. After the signed S09 gate, with one written page: which account, which limit in money, until when, invented data only, nothing goes in without your click. Agents prepare plans; **no agent gets a login to the account** | Owner alone | Until then S10 can only be rehearsed. Nothing is lost by waiting |
| **Q-319 [OPEN]** | The exit of S10 cannot be reached locally. May the stage be split? | S10a rehearsal, S10b staging. **S10a gets a record, but no passed gate.** S11 needs S10b | Owner, one sentence | You will see "rehearsed" and "BLOCKED" for some time, and that is right |
| **Q-320 [OPEN]** | What may staging cost per month, and who gets the alarm? | You name a number. Alarm at half; at the full amount the workers are switched off, the data stay. Before the first `apply` the provider's calculator is filled with our measured use | Owner | **I do not know the sum** (§3.1). An alarm of the cloud is not a brake: costs can arrive late (unchecked) |
| **Q-321 [OPEN]** | OPEN-03: which region? (with Q-301) | The one that the first customer's law demands. If there is no customer yet: the owner's own country, because only invented data goes in; a later change means building anew from Terraform and is cheap while no real data exist | Owner, later the customer; security reviewer | It decides laws, contracts and prices. For Temporal, Mumbai and Hyderabad are named as regions (search) |
| **Q-322 [OPEN]** | **OPEN-04: Temporal as a managed service or on our own?** | Managed, for staging, under the conditions of §9. Decide again before the pilot | Owner and security reviewer; section in ADR-003 | Less night work, one more company in the contract. It sees IDs, times and states, no texts |
| **Q-323 [OPEN]** | **Who is the second person,** who is called at night, and who signs H6? **And who holds the key that signs our backup copies, before real data?** | At least one human besides you, from S10b on: agrees to restores and emergency access, drills the runbooks. The key: not with whoever makes or stores the copies; so with this person, or in a separate program. The penetration tester (B14) must not be this person | Owner | **Without them S10b has no valid drill.** One person alone can also not promise times to a customer (blueprint §13.4) |
| **Q-324 [LEGAL]** | Deleted people stay in old backups until those end. How long may that be, and is "deleted again after every restore" enough? | Until answered: 7 days in staging, no real data. The answer belongs together with Q-295 to Q-298 | Lawyer, then owner | A long time protects against late-noticed damage and keeps deleted people longer. Both at once is not possible |
| **Q-325 [LEGAL]** | The outside list keeps hashes of addresses and random IDs longer than the backups. May it? | Until answered only with invented data. Without it a deleted or opted-out person could come back | Lawyer, then owner | It is the same question as Q-246 and Q-298, in a second place. Please ask once |
| **Q-326 [OPEN]** | For how much use is the system measured? | You say for the pilot: customers, people, goals an hour, messages a day. Until then only numbers without "passed" | Owner, with the first customer | Without it "SLO baseline" has no meaning. My invented model (§10.2) is only there so that the script runs |
| **Q-327 [OPEN]** | How much may be lost, and how long may it take? | Take the proposals: staging 24 h and 8 h, later 15 min and 4 h. **Promise nothing before the drill has measured it.** For opt-outs a separate question: Q-342 | Owner, with the first customer | A smaller number costs money and night work |
| **Q-328 [OPEN]** | What if the managed database does not let us take away the right to advisory locks (SR-153), or its main login can turn into any login of ours? On a plain PostgreSQL without a superuser both were so, and the first gave only a warning (T). **The main login could then also become the login that owns the tables, and with it erase after a restore as if it were the restore command** | Try it in the first hour, and compare after each step. If it is so there too: look for another managed service first; accept it only with a written reason of the security reviewer | Security reviewer; owner if it costs more | It can overturn the choice of the database service. So nothing is built on it before |
| **Q-329 [OPEN]** | **Who watches the monitor?** (S03-SEC-61) | A receiver outside of what it watches. If it hears nothing for 5 minutes, it calls a person. Once a month a test call that a person confirms | Owner (who is called, which service); the rest [P] | Your telephone, or that of the second person. Today a dead monitor is silent |
| **Q-330 [OPEN]** | Where do logs, metrics and traces go, for how long, who reads them? (Q-131, Q-135) | In staging the cloud's own service in the same region, 30 days, readers: the two people. No other company. IDs of people replaced before they leave the machine | Owner, security reviewer | One company less that gets data |
| **Q-333 [OPEN]** | What happens to approvals and goals from before a restore? | All approvals void. Everybody who may have been written to counts as written to for 30 days. All open goals come back paused, and a person resumes each one. **The list of events of such a goal does not show this pause; the screen says "Paused by a restore".** If nobody can say whom we wrote to, a customer is closed for sends for 30 days, or until the operator ends that with name and reason, for example when the provider's list comes later. **A meeting that was booked after the backup is in the calendar but can never be counted; a person sees it. **The customer sees how many meetings are left open because of the restore, with "at least" if the calendar's list was not complete.** Somebody who had written to us, and whose mail is lost for good, is not written to any more.** A single address cannot be opened earlier | Owner | **It hits customers:** some people never get a message, a whole customer can wait 30 days, and there is work by hand. Nobody gets a message twice. If you do not agree: no sends at all after a restore |
| **Q-336 [OPEN]** | How do we go back with a migration, although half of our programs refuse a newer database? **It ends your ruling D-51** (database and programs are changed together) for everything beyond this computer | "Widen first, narrow later"; the file of the release says what is new; the older release accepts exactly that. New kinds of events are written only after a switch | Owner, one dated sentence on D-51; before it the security reviewer, because a strict check learns an exception | **Without this the rollback part of the exit cannot pass.** Until you decide, going back is refused, and only a restore helps |
| **Q-340 [OPEN]** | How are secrets changed, and who gets into the database in an emergency? | Commands for "by calendar" and "after a leak"; after a restore all are new. Emergency access for one hour, reading only, with a second person | Owner; security reviewer first | **You alone cannot look into the staging database any more.** That is the point, but it is your own way in that you give up. If you do not agree: no emergency access at all, and so no staging with anything that matters |
| **Q-342 [OPEN, LEGAL]** | **An opt-out that was confirmed can be lost for good,** if the database is lost in the same few seconds. May that be? Three ways: **(a)** answer at once, the list outside follows within 15 seconds. **(b)** Answer only when it stands outside too. Then a fault of the outside storage refuses opt-outs. **(c)** Wait up to 2 seconds for the outside, then answer in any case | (a) for S10, because only invented data exists. **(c) before the first real person:** then an opt-out is lost only if both fail at once, and none is ever refused. Nobody has tried (c) | Owner and lawyer | With (a) up to about 15 seconds of opt-outs can be gone after a disaster, and somebody who said "stop" could be written to again. You would be told the time, but not who it was |
| **Q-343 [OPEN]** | OD-12 says: no old workflow history and no old branch in the code is ever removed; how they go is decided in S10. May it end? | Yes, when no open workflow is older and no release that needs them can come back, by the three steps of `WORKFLOW_VERSIONING.md` §4. The files stay in the history of the repository | Owner, or a dated note of the one who set OD-12 | Without it the code keeps every old way for ever. Nothing breaks by waiting; until you decide, nothing is removed |

**What can be built without them, and where work stops**

| ID | Can be built | Work stops at |
|---|---|---|
| Q-317 | The strict form: only if there is no active supervisor | The "replace" form |
| Q-318, Q-320, Q-321, Q-323 | All of S10a | The first step in an account. **The exit** |
| Q-319 | All of S10a | The S10 gate |
| Q-322 | TLS and credentials against a local server | Staging with Temporal |
| Q-324, Q-325 | Everything with invented data | Every real person's data |
| Q-326, Q-327 | Load script, local numbers | The word "baseline"; any promise |
| Q-328 | The local list of failing steps | Building on the managed database |
| Q-329, Q-330 | Receiver and collector on one computer | Anything that leaves the machine |
| Q-333, Q-336, Q-340 | Everything, with invented data | Staging; the gate. For Q-336 also the merge of the looser check |
| Q-342 | Way (a) | Every real person's data |
| Q-343 | Everything | Removing any history or branch |

## B. Proposals

| ID | Question | Proposal [P] | If not agreed | Who decides | What it means for you |
|---|---|---|---|---|---|
| **Q-331 [P]** | In which state does a restored system come back? | Closed. Then with the platform stop pressed: signing in, reading and opting out work, nothing is sent and no model is asked. A person releases it | The same | Orchestrator | After a restore somebody must look before it goes on. That takes time, on purpose |
| **Q-332 [P]** | What is applied again after a restore? | Everything that takes away a right or protects somebody, the whole list outside the database, by ID. Nothing that gives a right. Nothing is erased again before a person has seen the numbers and agreed. **If one person was erased in one goal, the list outside names goal and contact by ID and the hash of the address, never the name;** otherwise a restore would bring that person back. **The login that owns the tables does this erasing, only in this one step of the restore, and only after a person has agreed to exactly this list. That it may do so is your decision.** What must wait, for example for a meeting, is erased later in the normal way, with every check. **A goal that had been erased as a whole is first ended by the restore command, then erased again;** it is the only case in which the restore ends a goal. **This breaks a rule of S03, "the system never cancels a goal". The orchestrator has decided it; you may object at the gate.** A meeting of such a goal or person that had been counted after the backup can never be counted again; the person who agrees sees each one. **The list also keeps each meeting that a person had closed as not counted, so that it is not counted after a restore.** **The rights for it** (journal program, reading of `journal_head` for app, agent, sender and monitor, the migration login during a restore, and after it for ending the row of a tenant; reading of `restored_goals` for app; **for app one function that returns only the number of its own customer's open meetings and whether it is "at least"; for the part that anyone can reach one function that says yes or no whether fetching after a restore is open; the owner login may end the row with this number**) need the owner's review | Restored tenants stay stopped | Orchestrator; security reviewer; owner for the rights | You and your customers give some approvals and roles a second time |
| **Q-334 [P]** | What happens to Temporal after a restore? | It is emptied, and the workflows start again from PostgreSQL. Its own backup is not used | The same | Orchestrator | One database less that must fit to the other |
| **Q-335 [P]** | How does a program notice that the database is an old one? | It must know the last file of the list outside, by number and hash. Sends, bookings, tools and model calls wait if that was not checked within 60 seconds; opt-outs and stops never wait. Three facts of the cluster are a quick look before that. Only one journal program works at a time. Every reason to refuse means no, also one that a program does not know | No sends beyond this computer | Orchestrator; security reviewer | It also catches the restore command in today's upgrade guide. **If the outside storage is away for a minute, nothing is sent until it is back** |
| **Q-337 [P]** | Relay with two logins (SR-83), activity worker with the app login (Q-178) | Split both in S10a. The new rights need your review of the pull request, as in D-61. **Only one relay runs for now; a second one would need one more right, and you would be asked then** (SR-160) | No deployment beyond this computer | Orchestrator; owner for the rights | Two programs more to run |
| **Q-338 [P]** | Limiter and refusals (SR-75, Q-165) | Two places, rough at the entrance, exact per person. The first 20 refusals a minute are recorded one by one, the rest as a number. Stop, pause and opt-out are never limited | No deployment beyond this computer | Security reviewer | Nobody can fill the audit table |
| **Q-339 [P]** | Which tools? | OpenTofu or Terraform (the SRE reviewer chooses one after reading both licences), k6 for load, one tool each for the list of parts, scan and signature; all pinned by hash. None of them is installed today | Without: G2 and a part of G1 and G10 wait | Orchestrator; security reviewer | No cost known for the tools themselves (unchecked) |
| **Q-341 [P]** | How large is S10a, and what comes first? | First what changes contracts: epoch, outside list, going back. Terraform and signatures may wait until an account is allowed | All or nothing | Orchestrator | The useful part comes even if you never open an account |

## C. Seams with other stages

One table, in §20.1 of the design: what, where, who changes it. The rows on S07, S08 and S09 are agreed between the authors and decided by nobody else.

## D. Registered questions and rulings that S10 touches

| ID | How |
|---|---|
| OPEN-03, Q-301 | Q-321 |
| OPEN-04, Q-112 | Q-322 |
| Q-17, Q-303 (S09) | Only emergency access is built (Q-340); the admin plane stays open **and is needed before H6** |
| Q-41 | Which PostgreSQL 17 the service offers: to be looked up (§22) |
| Q-43 | Pilot in an account of its own: recommendation unchanged, yes |
| Q-124 | A provider's test account is B16; until then only fakes |
| Q-131, Q-132, Q-133, Q-135 | §12.1, Q-330. Q-134 wanted most gaps of ADR-010 closed in S02; the ADR still lists them. I did not check the code for each |
| Q-165, Q-178 | Q-338, Q-337 |
| Q-316 | S07's: may a watchdog end a session that holds a gate too long? Not the same as Q-329 |
| D-01, D-23, D-37 | Unchanged. The purge right is given again after a dump |
| D-51 | Would end for everything beyond this computer: Q-336, owner |
| D-54 | Unchanged. S08 v0.2.4 now follows it to the letter |
| D-61, D-27 | Same form for the new rights |
| OD-12 | Q-343 |
| OD-4, OD-5 (S03) | **Two exceptions, both open to the owner's objection.** *OD-5,* "a person decides about pause, resume and cancel; the system never cancels a goal": R7 pauses all open goals, R6 ends those that had been erased as a whole; a person agrees by name to exactly the second ones (E24 in §20.1). *OD-4,* "system transitions are recorded in the ledger, not in `audit_log`": these two stand in `restored_goals`, the end also in `governance_log`, not in the events and not in `audit_log` |
| A-13, RR-11, RR-14, RR-15 | Q-340, Q-324; closed only with real people and storage |
| S02-SEC-58, -59, -60; S03-SEC-58, -59, -61, -62, -66 | Rows of §16 |
| **Not taken up:** S03-SEC-60, S03-SEC-63, SR-82, SR-102, SR-103, SR-124 | Due before a second consumer or the pilot, not here. They must be on the list for S11 |

## E. What to ask the owner for

1. **Now, because it costs nothing and holds everything up:** Q-319 (split) and Q-323 (a second person). Together with the outside tester of S09 (Q-292): they are different people.
2. **With the letter to the lawyer** (Q-291, Q-295 to Q-298, Q-245, Q-246, Q-267 to Q-269): Q-324, Q-325 and Q-342.
3. **At the S09 gate:** Q-317.
4. **Before the merge of migration 0012:** the review of the new rights (Q-332, Q-337), and Q-333 and Q-336.
5. **Only when S10a is rehearsed:** Q-318, Q-320 to Q-322, Q-326 to Q-330, Q-340, Q-343, and the list B1 to B16.

## F. Decisions of the orchestrator [ORC], open to the owner's objection

| Point | Decision | Row |
|---|---|---|
| Operator command for a supervisor (S09) | It may also enter one when the tenant has no active supervisor at all, under the same lock as the counting, and never otherwise. It releases nothing itself. **The form that replaces supervisors is not decided by the orchestrator;** it is the owner's question | Q-317 |
| Q-316, Q-329 | Q-316 is the watchdog question of S07; who watches the monitor is Q-329 alone | Q-329 |
| Seam with S07 | The five corrections of its author are accepted: optional goal in `recovered_touches`; "again" against the newest epoch `restored`; first entry in `source_ref`; what `journal_head` never holds up; migration login only with an open step | Design §20.1 |
| Every refusal means no (P-02) | Built early, at the start of S05, by the builder; a condition before S07's stops are built | Design §5.1, E20 |
| SR-160 | One relay only, until its count comes from the database. The check before a deployment refuses a second one; the program itself does not. The table for the count is a proposal, not tried, and its right is the owner's decision with the pull request that brings it | Design §11.2, E22 |
| SR-158 | A copy without a note, or with a wrong one, is refused before it is opened, without a switch to skip it. Accepted for the local copies with invented data, not for real data | Design §5.3, §6.1 R1a, E21 |
| Q-336 | Right, and it belongs earlier than S10. The smallest first step is proposed for S05 (§7.3); it is only a proposal | Q-336 |
| Goals that had been erased before a restore (v0.8) | The restore command ends such a goal in R6 and erases it again, only for the agreed list and only where the whole goal had been erased. **v0.9: the smaller form, without an event** | Q-332 |
| No event and no new version in a restore (v0.9) | A step of the restore writes no event and leaves the version of every thing as it is. R7 as it stood since v0.3 would have stopped every goal it paused for good. **Both reviewers had accepted the old form** | Q-333 |
| The migration login owns the tables (v0.9) | The trigger on `goals` holds back a mistake, not a person with this login; this is said openly. The catalogue is compared after R4 and again before R10 | Q-332 |
| "No row" in `database_epochs` (v0.9) | For the migration login in R5 to R7 it counts as "does not fit", for everybody else as refused | Q-335 |
| What a restore leaves to the programs (v0.10) | Nothing that needs a first event is made by the restore. Messages from the lost time come in by the ingress before the first send. A suspended customer does not hold up the others; its open meetings are named and finished later | Q-333 |
| Closures of meetings (v0.10) | The list outside also carries closures with the reason `doubtful` | Q-332 |
| Meetings left open by a restore (v0.11) | The customer sees their number, "at least" if a list was not complete. For meetings that the database does not know, R8 stores one plain number for each customer; only a person who has worked through the list ends it | Q-333 |
| Fetched messages (v0.11) | A program of its own, only in R11; only our own recorded request opens the window; an event ID that is there is a repeat and stops nothing. Security reviewer: yes, with six conditions | Q-333 |
| Erasing a meeting (v0.11) | An order names the meeting with everything that belongs to it, also what comes later | Q-332, Q-293 |
| Triggers (v0.11) | One table for S05 to S10, a line for each trigger and login; new rights only on named columns; the lock on a meeting in a function with the owner's rights | Q-266, Q-293, Q-332 |
| Fetched messages (v0.12), **subject to the security reviewer** | What is newer than our recorded request is not stored; an opt-out in it counts at once, the rest comes by webhook or with the next request. The fetching ends with a last request that finds nothing new and older. **Only proposed, not decided:** the lower bound of T minus 300 seconds, and the provider's time in the row, so that the database checks the bounds | Q-333 |
| Policies and functions with the owner's rights (v0.12) | A line for each policy that names another table and for each such function, one list for each stage; each function of S05 to S10 has a case that must say "yes" and one that must say "no" | Q-266, Q-293, Q-332 |

## Blueprint against kickoff

The kickoff describes S00 and S01 only and forbids cloud provisioning, as `AGENTS.md` does. The blueprint wants ECS staging in S10. That is no contradiction but a permission that is still missing: Q-318.
