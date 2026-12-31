# Revenue OS: S10 decisions (draft v0.1)

Belongs to `S10_OPERATIONS_DESIGN.md` v0.1 (§ numbers refer to it). Date 2026-12-31. IDs Q-317 to Q-341, without gaps. All are **proposed** and not registered in `ADR_QUESTIONS.md`. Not reviewed. **Q-317 belongs to S09** and only got its number here.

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
| **Q-317 [OPEN]** (S09) | An operator command may enter a supervisor when a customer has none. Must a second person agree? And may it replace supervisors who have all left the firm? | Second person: yes before real data; until then one person with a written reason. Replacement: yes, before the first real customer, but only with a second person, 7 days of waiting, notice to all who are named, and a stop by any of them (`s09/PENDING_S09_OPERATOR_SUPERVISOR.md`). **Not built until you decide** | Owner, at the S09 gate | Whoever holds this command decides who can release a stop. **Until you decide, a customer whose only supervisor has left the firm stays stopped** |
| **Q-318 [OPEN]** | `AGENTS.md` forbids cloud accounts and deployment. May a staging account exist, and who may do what in it? | Not now. After the signed S09 gate, with one written page: which account, which limit in money, until when, invented data only, nothing goes in without your click. Agents prepare plans; **no agent gets a login to the account** | Owner alone | Until then S10 can only be rehearsed. Nothing is lost by waiting |
| **Q-319 [OPEN]** | The exit of S10 cannot be reached locally. May the stage be split? | S10a rehearsal, S10b staging. **S10a gets a record, but no passed gate.** S11 needs S10b | Owner, one sentence | You will see "rehearsed" and "BLOCKED" for some time, and that is right |
| **Q-320 [OPEN]** | What may staging cost per month, and who gets the alarm? | You name a number. Alarm at half; at the full amount the workers are switched off, the data stay. Before the first `apply` the provider's calculator is filled with our measured use | Owner | **I do not know the sum** (§3.1). An alarm of the cloud is not a brake: costs can arrive late (unchecked) |
| **Q-321 [OPEN]** | OPEN-03: which region? (with Q-301) | The one that the first customer's law demands. If there is no customer yet: the owner's own country, because only invented data goes in; a later change means building anew from Terraform and is cheap while no real data exist | Owner, later the customer; security reviewer | It decides laws, contracts and prices. For Temporal, Mumbai and Hyderabad are named as regions (search) |
| **Q-322 [OPEN]** | **OPEN-04: Temporal as a managed service or on our own?** | Managed, for staging, under the conditions of §9. Decide again before the pilot | Owner and security reviewer; section in ADR-003 | Less night work, one more company in the contract. It sees IDs, times and states, no texts |
| **Q-323 [OPEN]** | **Who is the second person,** who is called at night, and who signs H6? | At least one human besides you, from S10b on: agrees to restores and emergency access, drills the runbooks. The penetration tester (B14) must not be this person | Owner | **Without them S10b has no valid drill.** One person alone can also not promise times to a customer (blueprint §13.4) |
| **Q-324 [LEGAL]** | Deleted people stay in old backups until those end. How long may that be, and is "deleted again after every restore" enough? | Until answered: 7 days in staging, no real data. The answer belongs together with Q-295 to Q-298 | Lawyer, then owner | A long time protects against late-noticed damage and keeps deleted people longer. Both at once is not possible |
| **Q-325 [LEGAL]** | The outside list keeps hashes of addresses and random IDs longer than the backups. May it? | Until answered only with invented data. Without it a deleted or opted-out person could come back | Lawyer, then owner | It is the same question as Q-246 and Q-298, in a second place. Please ask once |
| **Q-326 [OPEN]** | For how much use is the system measured? | You say for the pilot: customers, people, goals an hour, messages a day. Until then only numbers without "passed" | Owner, with the first customer | Without it "SLO baseline" has no meaning. My invented model (§10.2) is only there so that the script runs |
| **Q-327 [OPEN]** | How much may be lost, and how long may it take? | Take the proposals: staging 24 h and 8 h, later 15 min and 4 h. **Promise nothing before the drill has measured it.** For opt-outs a separate, stricter goal: 60 seconds | Owner, with the first customer | A smaller number costs money and night work |
| **Q-328 [OPEN]** | What if the managed database does not let us take away the right to advisory locks (SR-153)? | Try it in the first hour. If it refuses: look for another managed service first; accept it only with a written reason of the security reviewer | Security reviewer; owner if it costs more | It can overturn the choice of the database service. So nothing is built on it before |
| **Q-329 [OPEN]** | **Who watches the monitor?** (Q-316, S03-SEC-61) | A receiver outside of what it watches. If it hears nothing for 5 minutes, it calls a person. Once a month a test call that a person confirms | Owner (who is called, which service); the rest [P] | Your telephone, or that of the second person. Today a dead monitor is silent |
| **Q-330 [OPEN]** | Where do logs, metrics and traces go, for how long, who reads them? (Q-131, Q-135) | In staging the cloud's own service in the same region, 30 days, readers: the two people. No other company. IDs of people replaced before they leave the machine | Owner, security reviewer | One company less that gets data |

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

## B. Proposals

| ID | Question | Proposal [P] | If not agreed | Who decides | What it means for you |
|---|---|---|---|---|---|
| **Q-331 [P]** | In which state does a restored system come back? | Closed. Then with the platform stop pressed: signing in, reading and opting out work, nothing is sent and no model is asked. A person releases it | The same | Orchestrator | After a restore somebody must look before it goes on. That takes time, on purpose |
| **Q-332 [P]** | What is applied again after a restore? | Everything that takes away a right or protects somebody, from a list outside the database, at most about 15 seconds old. Nothing that gives a right | Restored tenants stay stopped | Orchestrator; security reviewer | You and your customers give some approvals and roles a second time |
| **Q-333 [P]** | What happens to approvals from before the restore? | All void. Everybody who may have been written to counts as written to for 30 days | No sends at all after a restore | Orchestrator | Some people never get a message. Nobody gets it twice |
| **Q-334 [P]** | What happens to Temporal after a restore? | It is emptied, and the workflows start again from PostgreSQL. Its own backup is not used | The same | Orchestrator | One database less that must fit to the other |
| **Q-335 [P]** | How does a program notice that the database is an old one? | Three facts of the cluster, checked at every connection, plus the write position in the outside list | Programs refuse after every change of the cluster | Orchestrator; security reviewer | It also catches the restore command in today's upgrade guide |
| **Q-336 [P]** | How do we go back with a migration, although our programs refuse a newer database? | "Widen first, narrow later"; the migration declares what is new; the older release accepts exactly that. New kinds of events are written only after a switch | Going back is refused; only a restore helps | Orchestrator; security reviewer, because a strict check learns an exception | **Without this the rollback part of the exit cannot pass** |
| **Q-337 [P]** | Relay with two logins (SR-83), activity worker with the app login (Q-178) | Split both in S10a. The new rights need your review of the pull request, as in D-61 | No deployment beyond this computer | Orchestrator; owner for the rights | Two programs more to run |
| **Q-338 [P]** | Limiter and refusals (SR-75, Q-165) | Two places, rough at the entrance, exact per person. The first 20 refusals a minute are recorded one by one, the rest as a number. Stop, pause and opt-out are never limited | No deployment beyond this computer | Security reviewer | Nobody can fill the audit table |
| **Q-339 [P]** | Which tools? | OpenTofu or Terraform (the SRE reviewer chooses one after reading both licences), k6 for load, one tool each for the list of parts, scan and signature; all pinned by hash. None of them is installed today | Without: G2 and a part of G1 and G10 wait | Orchestrator; security reviewer | No cost known for the tools themselves (unchecked) |
| **Q-340 [P]** | How are secrets changed, and who gets into the database in an emergency? | Commands for "by calendar" and "after a leak"; after a restore all are new. Emergency access for one hour, reading only, with a second person | No emergency access | Security reviewer; owner names the people | You alone cannot look into the staging database any more. That is the point |
| **Q-341 [P]** | How large is S10a, and what comes first? | First what changes contracts: epoch, outside list, going back. Terraform and signatures may wait until an account is allowed | All or nothing | Orchestrator | The useful part comes even if you never open an account |

## C. Seams with other stages

One table, in §20.1 of the design: what, where, who changes it. None is agreed yet.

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
| Q-316 | Q-329. **I found no file that registers Q-316** |
| D-01, D-23, D-37 | Unchanged. The purge right is given again after a dump |
| D-51 | Ends for everything beyond this computer (Q-336). Needs a dated note |
| D-61, D-27 | Same form for the new rights |
| OD-12 | Ends with the rule in §9 |
| A-13, RR-11, RR-14, RR-15 | Q-340, Q-324; closed only with real people and storage |
| S02-SEC-58, -59, -60; S03-SEC-58, -59, -61, -62, -66 | Rows of §16 |
| **Not taken up:** S03-SEC-60, S03-SEC-63, SR-82, SR-102, SR-103, SR-124 | Due before a second consumer or the pilot, not here. They must be on the list for S11 |

## E. What to ask the owner for

1. **Now, because it costs nothing and holds everything up:** Q-319 (split) and Q-323 (a second person). Together with the outside tester of S09 (Q-292): they are different people.
2. **With the letter to the lawyer** (Q-291, Q-295 to Q-298, Q-245, Q-246, Q-267 to Q-269): Q-324 and Q-325.
3. **At the S09 gate:** Q-317.
4. **Before the merge of migration 0012:** the review of the new rights (Q-332, Q-337).
5. **Only when S10a is rehearsed:** Q-318, Q-320 to Q-322, Q-326 to Q-330, and the list B1 to B16.

## F. Decisions of the orchestrator [ORC], open to the owner's objection

| Point | Decision | Row |
|---|---|---|
| Operator command for a supervisor (S09) | It may also enter one when the tenant has no active supervisor at all, under the same lock as the counting, and never otherwise. It releases nothing itself. **The form that replaces supervisors is not decided by the orchestrator;** it is the owner's question | Q-317 |
| Q-336 | Right, and it belongs earlier than S10. The smallest first step is proposed for S05 (§7.3); it is only a proposal | Q-336 |

## Blueprint against kickoff

The kickoff describes S00 and S01 only and forbids cloud provisioning, as `AGENTS.md` does. The blueprint wants ECS staging in S10. That is no contradiction but a permission that is still missing: Q-318.
