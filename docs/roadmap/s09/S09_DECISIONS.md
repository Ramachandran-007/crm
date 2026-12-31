# Revenue OS: S09 decisions (draft v0.18)

Belongs to `S09_IDENTITY_DESIGN.md` v0.18 (§ numbers refer to it). Date 2026-12-31. IDs Q-291 to Q-315, without gaps, and Q-317 (Q-316 belongs to S07; Q-318 on to S10). All are **proposed** and not registered in `ADR_QUESTIONS.md`. Changed after `REVIEW_S09.md` and `REVIEW3.md`, v0.4 after its §6, **v0.5 after SR-154 and SR-155 of the security reviewer (row Q-293); v0.6 the joint review `s10/REVIEW_S10.md` §8 and v0.7 its §9 and §11 (row Q-293); v0.8 its §12 (rows Q-293, Q-295, Q-296, part F); v0.9 its §13 (row Q-293); v0.10 its §14 and the security reviewer's conditions (row Q-293); v0.11 changes no row; v0.12 `s10/REVIEW_S10.md` §19 and §20 (row Q-293); v0.13 its §21 (row Q-293: one right less); v0.14 (its §23) changes no row; v0.15 and v0.16 one line each in part F; v0.17 and v0.18 change no row;** the older versions are kept beside this file. The IDs mean the same as before.

## How to read this

- **[P]** *Proposal of the S09 design.* Nobody has decided it yet. The orchestrator may take it over; the owner may object at the gate. These are not the owner's words.
- **[ORC]** *Decided by the orchestrator after the review,* so that the draft can go on. Open to the owner's objection. **Not the owner's words, and not a ruling of the owner.** All of them: section F.
- **[OPEN]** Needs a person. No agent can answer it.
- **[LEGAL]** Needs a lawyer and the owner. Nothing in S09 is legal advice.
- "If not agreed" is the safest state. It opens nothing.
- No row replaces a gate. Code starts only after the signed S08 gate.

## A. Open: a person is needed

| ID | Question | Recommended | What it means for you |
|---|---|---|---|
| **Q-291 [OPEN, LEGAL]** | The blueprint asks for a "DPA/privacy design" *before* S09. There is no DPA. May the mechanism be built first? | Yes, with invented data only. The contract text and its answers are missing openly in the gate record, and before real data | Nothing is unlocked by S09. The lawyer's work can start now and does not wait for code |
| **Q-292 [OPEN]** | **Who is the independent tester?** The exit needs a person from outside (§12) | A named human with experience, not involved in building or reviewing, with a written order from you, own tests and an own report. **[ORC]** The test covers S09a and S09b, on a fixed commit after both | **Without this person S09 cannot be passed, however good our own tests are.** It probably costs money and takes time to find; you decide about both |
| **Q-293 [OPEN]** | New database rights (§4.2): two new logins (sign-in, auditor), more for the clean-up role and three others. The logins app and approver may read named columns of confirmations and sessions, never the hash of a cookie; without that the database could not check a step-up (§6.1). **Also: who may take an advisory lock.** Both forms only the login app, the exclusive one the owner of the database, the shared one approver, sender and, since a later change in S08 (Q-266), the inbound worker; no other program. **Changed in v0.5:** no program may change a row of a user any more; what effects lock stands in a table of its own that holds nothing else. The clean-up may only call functions that check the order themselves. The two new logins may write no event. For old sign-in attempts the owner role of the tables, and nobody else, may read and delete only rows older than a day; a second rule limits the deleting once more. The security reviewer has said yes to this with conditions, all taken in; the right itself is your decision with the pull request. **New in v0.8:** one more function for the clean-up, which erases one person in one goal, also while the goal runs; it checks the order itself, and it takes no lock that a pause waits for. Somebody who took over the clean-up could still delay the pause of such a goal by a few seconds, or make it answer "try again"; a stop of the whole customer works at once. The security reviewer has seen this one and agrees with conditions; all are taken in, and the text that takes them in has not been read yet. **New in v0.10:** the same strict rule for every function that erases: the clean-up login runs it, and after a restore, for that one purpose only, the login that owns the tables. The security reviewer agrees with five conditions, all taken in; that is no approval. **New in v0.12,** because checks inside the database need it, and only single columns: the login for acts of a person may read who has which role, whether a sign-in connection is active, the rules for periods, and the decisions on requests; the login app may read the rules for periods and its own rows on resumed goals. No name, address or text. **Changed in v0.13:** the start of a meeting is no longer read by the login for acts of a person; one check inside the database, which runs with the rights of the owner of the tables, reads it | As listed. In force only with your approving review of the pull request with the dated section (form of D-61) | A break-in in another program cannot make a sign-in or change the records. A break-in in the web program still can do what people can, and can hold up a suspension, or the end of a supervisor, until an operator ends its session. A stop counts at once; so does the end of every other role |
| **Q-294 [OPEN]** | Step-up: which second factors are good enough, and how fresh must they be? (`CAPABILITY_POLICY.md` §9) | 5 minutes, one use, one act. Factors: only such as cannot be passed on by a phishing page (passkey, security key); no SMS | You confirm twice when you approve. The fake shows only that our side checks it |
| **Q-295 [LEGAL]** | How long is each class of data kept: goal texts, contacts, companies, replies, raw webhooks, users, sessions? | No recommendation for real data. In S09 only test values, each entered on purpose with step-up. **[ORC]** A shorter period takes effect only after a wait; the 7 days are my proposal, also for the first period of a class. **Also open:** how many days after its start may a meeting still hold up an erasure, and how early must a warning come? Placeholders: 1 day; 7 days before the end of the legal period, or 14 days after the request as long as no period is known | No period means: nothing is deleted, it is reported, and no real data may come in |
| **Q-296 [LEGAL]** | Who takes and decides the request of a person, how is that person's identity checked, and how much time is there? Who answers if the customer is responsible, not we? | The security role of the customer decides in the program, one named person per customer. Deadline field empty until a lawyer fills it. **Also for the lawyer:** (1) A name can stand in the goal's own text or in a document that others still need. We show the place and erase it with the whole goal; may it stay that long? (2) If an erased person writes again, we do not keep the message, and nobody reads it. Is that right? | You need a named person, also for holidays |
| **Q-297 [LEGAL]** | **Deleting against unchangeable records.** After an erasure, records still hold the random ID of the person who acted, and hashes. Is that enough? (§9.4) | Until answered: erase names and texts, keep records whole, say openly what stays | If the lawyer says no, part of the records must be deletable, and then they prove less. Both together is not possible |
| **Q-298 [LEGAL]** | Somebody asks to be deleted. May the hash of their address stay on the stop list? Same question as Q-246 (S07) and part of Q-268 (S08) | Until answered it stays, otherwise they could be written to again | Please get one answer for all three |
| **Q-299 [OPEN]** | Who may give roles and order exports? The policy leaves the business owner open ("OD") for both | Supervisor gives roles, with step-up, never to themselves. Export: supervisor and security. **Setting how long data is kept: security role, with step-up.** Business owner: none of the three. Every new role is shown to the other supervisors and owners. The first supervisor is entered by an operator command (Q-317) | In a small firm at least two people are needed: one makes goals, another approves |
| **Q-300 [OPEN]** | D-17 compares approvers "by human identity". One human can have two accounts at a provider. How do we notice? | We cannot notice it. The supervisor confirms when giving a role that this person has no other account here; the confirmation is stored and the role is shown to the others | A rule for people, not a protection by the program |
| **Q-317 [OPEN]** | (1) Must a second person agree before the operator command enters a supervisor into a tenant that has none? (2) May a second form *replace* supervisors who have all left the firm? | (1) **Yes before real data:** a second named person, not the one at the computer, by their own sign-in. Until then one person with a written reason is enough, because only invented data exists. (2) Yes, before the first real customer, only with second person, 7 days of waiting, notice to all who are named, and a stop by any of them (§5.6). **Not built until you decide** | You need a second person anyway (Q-323, S10). **Without the replacement a customer whose only supervisor has left without handing over stays stopped** |
| **Q-301 [OPEN]** | OPEN-03: hosting region. The blueprint sets the decision "at S09" | Not needed for S09, because nothing is hosted. Decide with the first customer, before S10 plans a region | It decides which laws and which contracts apply |

**What can be built without them, and where work stops**

| ID | Can be built | Work stops at |
|---|---|---|
| Q-291, Q-295 to Q-298 | Everything with invented data | Every real person's data. The database refuses it (`data_kind`, basis of a rule) |
| **Q-292** | Everything | **The S09 gate.** Row S09-SEC-21 is BLOCKED, never passed |
| Q-293 | All code on a branch and throwaway databases | The merge of migration 0010 and everything on top; any upgrade of a database that is kept |
| Q-294 | Everything, with the marked test factor of the fake | The choice of a real provider |
| Q-299, Q-300 | Everything, in the recommended state | More rights for the business owner |
| Q-317 | The command as it is, with invented data | (1) Real data. (2) Any code of the replacement |
| Q-301 | All of S09 | S10 |

## B. Proposals

| ID | Question | Proposal [P] | If not agreed | What it means for you |
|---|---|---|---|---|
| **Q-302 [P]** | The blueprint wants a "production" sign-in and a "staging baseline" | Real code path, local fake as provider, no staging. Staging is S10. So everything due "at the first non-local deployment" stays due in S10 | The same | S09 does not make the product usable over the internet. *See the note below* |
| **Q-303 [P]** | Admin plane, break-glass, two people for a global act (Q-17) | Not in S09. Operator commands on the computer, as today | The same | Creating and suspending customers stays handwork. Needed before H6; a part of SEC-042 stays open |
| **Q-304 [P]** | How do people sign in? | Authorisation code with PKCE in the server; session cookie; no token in the browser and none accepted by the API | No sign-in, only `revenueos-api` for tests | A stolen provider token opens nothing here |
| **Q-305 [P]** | Own checker for the provider's signed token, or a library? | Extend our narrow, reviewed checker by RS256 and ES256, on a library for the cryptography that we already use. Tested with published vectors, and named to the outside tester. The exact rules stand in §5.2; **they come from general knowledge, and a person or agent with access must read the standards before any code** (appendix B) | A maintained library, set as strictly | Less foreign code, but we carry the risk of an own mistake |
| **Q-306 [P]** | Where do customer and roles come from? | Customer from the connection, roles only from our database. A new person has none until a supervisor gives one. No joining by e-mail | The same | Every new colleague waits for a click of the supervisor |
| **Q-307 [P]** | How fast must a removed person be out? (SEC-034 says "within defined window") | Removed by us: stored at once, valid from the next request and the next effect; what had already started may still finish, and the screen says how many that are. Removed only at the provider: at most 8 hours, and no act with step-up | Shorter session | Remove a person in both places. A message from the provider to us comes later |
| **Q-308 [P]** | Rights of running goals (open since the S04 gate) | Goal's rights *and* present rights of the maker; at a send also of the person who chose the message and of the approver. If nothing is left, the goal is blocked, at a send first only the message | The same | If somebody leaves the firm, their goals stop. That is intended |
| **Q-309 [P]** | The first program that opens a connection to the outside | One small package, fixed addresses entered by an operator, no discovery, public addresses only, one test exception on this computer | No provider can be reached | The SSRF test has something to test, and it is small |
| **Q-310 [P]** | "Tenant storage" | A table in PostgreSQL behind a small interface, as in S05 (Q-208). No object store, no signed links before S10 | The same | One place less that can leak. A part of SEC-046 stays open |
| **Q-311 [P]** | Delete a whole goal, or its contents? | Contents. The skeleton of IDs, times, states, money and hashes stays. Every column has a class, and a new one without a class stops the build | Nothing is deleted | "Deleted" means: the texts and names are gone. *That* something happened can still be seen |
| **Q-312 [P]** | How are records protected against changing? | A chain of hashes, made every 5 minutes by a login of its own; the last hash also outside the database | Insert-only, as today | It finds changes. It does not stop somebody who controls the whole computer; that needs S10 |
| **Q-313 [P]** | Where and how does an audit export happen? Q-28 says: only in an admin plane | In the workspace, with step-up and purpose; file for 24 hours, 3 downloads, only for the person who ordered it; no texts and no addresses in it | No export | You can give an auditor a file that they can check themselves |
| **Q-314 [P]** | What happens to the test persons and the test step-up? | They move into the fake provider, so there is one way to sign in. The test step-up of S07 ends with migration 0010. **[ORC]** The old test token of the API stays for tests, but its roles must also stand in our table; otherwise it is refused | Both stay, clearly marked | The demo sign-in looks different, with one page more |
| **Q-315 [P]** | How large is S09, and what may the gate claim? | **[ORC]** Two parts: S09a sign-in, step-up, rights, isolation; S09b records, retention, requests, export. **The exit is claimed only after the outside test of both.** Both before real data. Claim: "tested by an outside person with invented data on one computer". **Not: "production-ready", "compliant" or "securely deleted everywhere".** Outside agents get no access | One part | You will sign S09 knowing these limits. *See the note below* |

**Note on Q-302 and Q-315.** They differ from the words of the blueprint row ("Production", "secure staging baseline"). For the gate I recommend one explicit sentence of the owner for each. H6 stays closed after S09: the penetration test on a running environment, restoring, exchange of secrets and the admin plane are still missing.

## C. What touches S07 and S08

Neither is changed by this design. S07 v0.2.4 already has the table for confirmations and the field in approvals; S09 uses them. **The author of S07 has compared the lock list and has no objection** to the new condition of a send and to the change of the login that writes confirmations. S07 v0.2.4 and S08 v0.2.4 follow the list v0.4. The reviewer has run it on models, and the changed paths once more: no deadlock (`REVIEW3.md`). From S10 v0.1 the seams E6 to E11 are taken in as room only (design §17). The rest is work of the S09 migrations: content that may become empty although its hash stays, deleting in both fakes, an import that refuses an erased address.

## D. Registered questions and rulings that S09 touches

| ID | How |
|---|---|
| D-01, D-23 | Unchanged: 7 days for repeat keys; audit records are never deleted until a lawyer sets a time. The 30 days for conversations are a placeholder and are **not** taken as a default |
| D-13 | Unchanged: invented data until G5; now also refused by the database |
| D-17, Q-29, OPEN-08 | Person who asks and person who approves differ; two approvers for R3 are still open, and R3 stays closed |
| D-35 | Fulfilled: a supervisor may resume, with step-up. Needs a dated note, because the ruling waited for this |
| D-37 | Same form: the clean-up role gets its rights by an operator step only |
| Q-17, Q-28 | Q-303, Q-313 |
| Q-62 | Only for the provider's token: a list with exactly our ID is accepted. The synthetic checker stays strict |
| Q-69 | Same answer for session, user and roles: no cache |
| Q-76 | `closed` for a tenant is still not built |
| Q-178, SR-75, SR-82, SR-83 | Not in S09. Due as written: first non-local deployment, or more than one real customer |
| OPEN-07 | Part of Q-295 |
| Design of S04 §23 no. 5 | Closed by Q-308 |

## E. What to ask the owner for

1. **Now, because it takes longest:** the outside tester (Q-292), somebody with access to the standards (appendix B of the design) and the lawyer (Q-291, Q-295 to Q-298; together with Q-245, Q-246, Q-267 to Q-269 of S07 and S08, so that they are asked only once).
2. **Before the merge of migration 0010:** the review for Q-293.
3. **Before the S09 gate:** Q-294, Q-299, Q-300, Q-317, and one sentence each for Q-302 and Q-315.
4. **Before S10:** Q-301.

## F. Decisions of the orchestrator [ORC], open to the owner's objection

| Finding | Decision | Row |
|---|---|---|
| 6 | A shorter period for keeping data is an act with step-up and takes effect only after a wait | Q-295, Q-299 |
| 7 | The transaction that ends a role touches no goal | Q-308 |
| 7 | One single lock list for S04 to S09, in one place, agreed with the author of S07, with the lock of S05 in it | `LOCK_ORDER_S04_S09.md` |
| 8 | Roles always also from `user_roles`; a token whose roles are not a subset is refused. **Confirmed on 2026-12-31:** this counts for the three tenant roles only. `platform_sre` and `agent` stay outside the table and keep their 403 (§5.4) | Q-314 |
| H-06 | One shared/exclusive gate before tenant, platform and user rows. Stops and ends of roles commit first and then wait; a suspension takes the gate and then writes | `LOCK_ORDER_S04_S09.md`, rule 5 |
| – | The operator command may enter a supervisor when the tenant has no active one, and never otherwise. The form that replaces supervisors is **not** decided; it is the owner's question | §5.6, Q-317 |
| X-10 | A request of one person has a function of its own, for one goal and one contact, with the mark on the thread. It does not wait for the end of the goal; "settled" has a named end, and then a person is called | §4.2, §9.5 |
| – | An erasure waits for an open meeting only for a limited time. A person may end the wait by "not counted", never by "counted". We do not cancel the meeting; the person does it in the calendar | §9.5, Q-295 |
| 9 | The outside test covers S09a and S09b; the exit is claimed only after both | Q-292, Q-315 |
| S10 §11.5 | The one call to a real identity provider sits in a small program of its own, because `revenueos-web` contains the API and that loads `packages/evidence`. Not built in S09; a condition for the first real identity provider | §5.3 |
| F10-4 | After a restore the sign-in of a last supervisor who had been ended is held until a person decides. An operator can end the hold at any time. Whether the operator may enter another supervisor then is not decided | §4.1, §5.2, Q-317 |
| – | The standards that nobody could open stay marked as unchecked and must be read before any code | Q-304, Q-305 |

## Blueprint against kickoff

No contradiction found that concerns S09: the kickoff describes S00 and S01 only. The places where the design leaves the blueprint are in its §17.
