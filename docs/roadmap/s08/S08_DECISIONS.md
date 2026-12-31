# Revenue OS: S08 decisions (draft v0.16)

Belongs to `S08_REPLY_SCHEDULING_DESIGN.md` v0.16 (§ numbers refer to it). Date 2026-12-31, changed after the review `s07/REVIEW_S07_S08.md`; v0.2.1 takes in the second look `s07/REVIEW2_S07_S08.md`; v0.2.2 the last reading `s09/REVIEW3.md`; v0.2.3 its §6 (rows Q-266 and Q-287); v0.2.4 a ruling on suspended tenants (row Q-266 and the note below it); v0.3 the security reviewer's SR-154 and SR-155 (rows Q-266 and Q-268); v0.4 the joint review `s10/REVIEW_S10.md` §8 (row Q-266 and the note on Q-245); v0.5 its §9 (note "weaker lock"); **v0.6 its §12 (row Q-266);** v0.7 and v0.8 change no row; v0.9 its §17 and §18 (row Q-266); **v0.10 its §19 and §20 (row Q-266);** v0.11 (its §21) v0.12 (its §23), v0.13 (its §24), v0.14 (its §25), v0.15 (its §29) and v0.16 (its §30) change no row; where port and fake of the calendar stand is Q-344 in `s10/S10_DECISIONS.md`; the older versions are kept beside this file. IDs Q-266 to Q-290, without gaps. All are **proposed** and not registered in `ADR_QUESTIONS.md`.

## How to read this

- **[P]** *Proposal of the S08 design.* Nobody has decided it yet. The orchestrator may take it over; the owner may object at the gate. These are not the owner's words.
- **[ORC]** *Decision of the orchestrator* (instruction of 2026-12-30), open to the owner's objection. Also not the owner's words.
- **[OPEN]** Needs a person. No agent can answer it.
- **[LEGAL]** Needs a lawyer and the owner. Nothing in S08 is legal advice.
- "If not agreed" is the safest state. It opens nothing.
- No row replaces a gate. Code starts only after the signed S07 gate.

## A. Open: a person is needed

| ID | Question | Recommended | What it means for you |
|---|---|---|---|
| **Q-266 [OPEN]** | New database rights (§5.2): two new logins (ingress, inbound worker) and small additions for five roles. The ingress may take no advisory lock. **Changed since you may have read it:** the inbound worker gets the shared form and UPDATE on the one column `tenant_locks.effect_lock`, a table that holds nothing but locks, so that a suspension also stops what it has in work. It cannot change a tenant with it. The security reviewer has tried and confirmed this. The ingress takes no lock of any kind any more, and the clean-up login may only call a function. **New since then, two points:** (1) the inbound worker may read of a goal only its ID and whether and when it was erased, so that no text of a person comes back after an erasure; (2) the table `goals` gets the column for it. The security reviewer has said yes to this with conditions, all taken in. If somebody took over this program, they could read which goals exist and when they were erased, and hold up the erasing of a goal, but no pause. **New in v0.9:** the monitor may also read the IDs of calendar facts and of their claims, and of a goal whether it was erased, so that it finds what a restore has left open. No times, attendees or texts. **New in v0.10,** because checks inside the database need it, and only single columns without any text: the inbound worker may read which readings of the calendar were claimed and which meetings a person has closed; the login for acts of a person may read whether an incoming message has been worked on and the answers given so far. The sender may read to which goal and contact a reply belongs, **but only if you allow answers at all (Q-241).** One check on meetings runs with the rights of the owner of the tables, so that the login for acts of a person gets no right on meetings. **After a restore only:** the part that anyone can reach may ask yes or no whether fetching is open, and refer to a request that we recorded. **Each login may write only its own kinds of events,** so that none can hold up a pause | As listed. In force only with your approving review of the pull request that carries the dated section (form of D-61) | The part that anyone can reach can stop mail, but cannot read a stored reply, send, book or count. The part that records facts of the calendar cannot approve or send. **What stays:** if somebody takes over that part, they can hold up sends and the suspension of a customer, one customer after the other, until an operator ends its session, as with the sender. Opt-outs, holds and stops are stored at once all the same |
| **Q-267 [LEGAL]** | What counts as an objection under the law, how far does it reach (address, person, company; mail, phone, calendar), how fast must it work, and must or may it be confirmed? | Until then: this address, whole tenant, all channels, at once, **no** confirmation mail | We stop more than we may have to. S07 owns the rule of reach, so please answer once for both |
| **Q-268 [LEGAL]** | How long may replies, raw webhooks and the proof of an opt-out be kept? What must people be told whose data comes to us through a reply? **And how long may texts stay that nobody has worked on, because the customer stays suspended?** | Until then: invented data only; 30 days for texts; proof only as code, time and hash | No real reply may enter this system yet |
| **Q-269 [OPEN, LEGAL]** | Someone with a booked meeting opts out. Leave the meeting, or cancel it (that is a message to them)? | Send nothing, leave it in the calendar, mark it. It never counts (Q-284) | Such cases land on your desk. They should be rare |
| **Q-270 [OPEN]** | Who writes and checks the opt-out sentences, and in which languages? | At least 200 invented sentences, marked by two people who speak the language, a part of them unseen by the builders. English first; name the second language now (Q-117) | A list that only a model wrote proves nothing. Please look for the people now |

**One more, which belongs to S07's Q-241 (contact policy, the owner's text).** The draft policy says: one message per person, no second one within 30 days. That also refuses S08's offer of times and the invitation. *Recommended addition:* "If the person has answered, and one of us has confirmed that the answer is no objection, we may answer in the same goal: at most 1 offer of times and 1 invitation, and the cancellation of this invitation, each approved. For these three purposes a permission may be entered for this person." *If not agreed:* S08 stores replies, stops and suppresses, but offers and books nothing, and the S08 demo cannot be shown. The orchestrator has put it into the draft policy **as a proposal**; it is in force only with your text. Then migration 0009 also has to carry it, because S07 has put the 30 days and the allowed kinds of permission into the database. *For you:* one sentence more in the policy you sign.

**And one sentence that belongs to S07's Q-245 (the law; a lawyer).** Please read it as it is meant: **an opt-out is stored at once, but it no longer waits for a message that is being checked at that very moment. That one message may still go out.** Every later one is stopped. Before, the opt-out waited, and a program that somebody had taken over could have kept it waiting without end. How fast an opt-out must work in law is part of the question to the lawyer. *Decided by the orchestrator on the security reviewer's proposal, open to your objection; not your words.*

**Weaker lock on a goal** [ORC]. *Decided by the orchestrator on the reviewer's proposal (X-01), open to your objection; not your words.* S08 changes three statements of the code that S04 has built: a goal is locked in a form that still lets only one effect work on it, but does not wait for incoming replies. No new table, and no new right for the lock itself (the one new right to read is in Q-266). It comes as a pull request of its own with its own proof on the real code. If the proof fails, a small extra table is the way back, and then you would be asked about its rights.

**What can be built without them, and where work stops**

| ID | Can be built | Work stops at |
|---|---|---|
| Q-266 | All code on a branch and throwaway databases | The merge of migration 0009 and of everything on top of it; any upgrade of a database that is kept |
| Q-267, Q-268 | Everything with invented data | Every real person's data; H5 |
| Q-241 (S07) | Everything, with a test policy | Offers and bookings in the demo and at the gate |
| Q-269 | Everything, in the recommended state | A button "cancel anyway" for such meetings |
| **Q-281** | Everything, without a model | The gate waits for your sentence |
| Q-270 | Detector, tests with a small sample | Row S08-SEC-10 of the gate. It is BLOCKED, never passed, until people have marked the set |

**Suspended tenant [ORC], 2026-12-31, open to your objection.** D-54 stays as it is. While a customer is suspended the inbound worker may store what comes in and do what protects people (opt-out, hold, stop). Everything else waits until the customer is active again, also for an item that was already in work. Nothing gets lost by that (§9 of the design).

## B. Proposals

| ID | Question | Proposal [P] | If not agreed | What it means for you |
|---|---|---|---|---|
| **Q-271 [P]** | Who looks at replies and set-aside items, ends a hold, releases a stopped connector? | Replies and holds: owner and supervisor, stored with person and time. Whoever chooses the next step may not approve it (Q-282). Stopped connector: as S07 rules (a person with step-up), and only after the item that caused it has a decision; a release ends only the stops it names. One confirmation may cover a list. The security role sees states, no text | Owner only | Someone must look every working day, or the work stands still |
| **Q-272 [P]** | Shape of the route. The blueprint has only `{provider}` | `/v1/webhooks/{provider}/{connector_id}`; the tenant comes only from the connector | No ingress | A message can never choose whose customer it belongs to |
| **Q-273 [P]** | What happens to a webhook that cannot be verified? Blueprint and SEC-033 say "quarantine" | One and the same 401; a log line with size and hash; no database row, only a counter per connection and a report if there are many. **A correctly signed but old one is stored and may only stop,** never confirm | The same | Strangers cannot fill the database. An outage of ours cannot swallow an opt-out |
| **Q-274 [P]** | Where does the ingress live? | A process of its own with a role of its own, `127.0.0.1` only, starts only in `local` and `test`, no setting for a real provider | No ingress | A break-in there does not open the rest |
| **Q-275 [P]** | Signature, time window, keys | HMAC-SHA-256 over version, time, event ID (1 to 64 fixed signs), connector ID and raw bytes; 300 s on database time; every repeat is signed anew; at most two keys; keys made by the test, in a private file | The same | – |
| **Q-276 [P]** | Are messages accepted during a pause, a stop, or for a suspended customer? | Yes: accept, suppress, hold. No offer, no booking | The same | "Stop" never makes us deaf to an opt-out |
| **Q-277 [ORC]** | What may happen between storing a reply and understanding it? | Nothing goes to that person (hold). Only a person ends it, by answering "Does this person want no more messages?". **No exception for automatic replies.** An approval does not end it | – | A reply always stops the mail, even if half of the system is down. You also look at each out-of-office note |
| **Q-278 [P]** | A correctly signed event that is very long, odd or not readable | Two cases. **What a stranger wrote** (long mail, odd signs) **[ORC]**: search all of it up to 1 MiB, hold only the people concerned. **What the provider itself wrote wrongly:** keep it, stop **all** sending connections of this customer, mail and calendar, until a person has looked | At least hold every destination of the last 30 days | Nobody can stop your mail by writing to you. A broken event of the provider still can; that is better than ignoring an opt-out. A mail over 1 MiB is only reported |
| **Q-279 [P]** | Which planned messages does a reply cancel? The blueprint says the "inappropriate" ones | All to that person. A new one needs the answer to Q-277 and then a new approval | The same | Two more clicks per customer who answers. In return no old text goes to someone who has just written |
| **Q-280 [P]** | How is an opt-out found, and what about wrong hits? | Provider event, then a fixed list in code, then a person who reads every reply. Each may only add. Wrong hits are accepted. An opt-out from an unknown address stands first in the list, is a warning on open approvals, and **holds the whole company** (its mail domain, but not a free-mail one) until a person has looked | The same | You will lose a few contacts by mistake, and before S09 nobody can bring them back. **One gap stays:** somebody writes "stop" from a private free-mail address we do not know, while a message to their business address is already approved. That message can still go out |
| **Q-281 [ORC]** | May a model read replies? The blueprint says so (WF-07: "deterministic and model-assisted classifiers") | **Not in S08.** A person reads each reply. No agent gets a right on these texts | – | More work for people, less risk, and no text of a customer goes to a model. **The blueprint wants more here, so please say at the gate whether this is right.** *See the note below* |
| **Q-282 [P]** | The customer picks a time. Is that enough to book? | No. A person settles the hold and chooses "book"; **another person** approves | The same | Two people are needed after each reply. It works if the one who made the goal chooses and the other one approves. The other way round needs a third person; the screen says so first |
| **Q-283 [P]** | Who decides what state a meeting has? | Only stored facts of the calendar. The highest number counts; in doubt the calendar is read | The same | No sentence and no model can invent a meeting |
| **Q-284 [P], in part [ORC]** | When does a meeting count (D-15)? | At its start, after reading the calendar. The check may be late if the calendar's own times prove the state at the start; it can never be early, the database refuses it. **[ORC] No decision of a person makes a meeting count:** in doubt a person can have the calendar read again or close it as not counted | Booked meetings are shown, none is counted | "Booked" and "Counted" are two numbers on your screen. Nobody can improve the second one by hand |
| **Q-285 [P]** | Meetings and the end of a goal | Completed only with enough **counted** meetings. No times after the deadline are offered. A later cancellation does not reopen a finished goal; it is shown. After the end of a goal our system cannot cancel its meetings (S07 sends only for running goals); a person does it in the calendar | Goals with a meeting target never complete, as in S05 | A goal can end on the deadline although a moved meeting still takes place. *See the note below* |
| **Q-286 [P], in part [ORC]** | Times that are offered | Up to 3 times, of 30 minutes, weekdays 10 to 17 in the customer company's own zone, at least 24 h ahead, valid 72 h. Fixed text. **[ORC] One offer per person and goal** | The same | If none of the times suits, the system cannot ask again. After a certain `not_sent` a person may choose once more. Test values; to be set per customer later |
| **Q-287 [P]** | What if a webhook never comes? | Not in S08. **Before H5:** fetch the provider's list regularly, and send nothing if the last check is too old. The same fetching, for a given period, is used by the restore of S10 | The same | Until then the system must not be used with real people. That is one more reason, beside the law |
| **Q-288 [P]** | Workflows | A short one per inbound event and per answer of a person, one per meeting; processing in a worker of its own. The goal's workflow does not change; it is only woken. The monitor starts again what was lost | No processing after the storing | Running goals are not disturbed by the upgrade |
| **Q-289 [P]** | Names. S06b has taken `conversations` and `messages` | `contact_threads`, `inbound_messages` | The same | Your chat and your customers' mail can never be mixed up |
| **Q-290 [P]** | What may the gate claim? | "Order, stop, booking and counting are proved with fakes, by invented people. **The system does not understand replies; people read them.**" These words stand in the gate record and in the demo | No statement about replies at all | You will sign S08 knowing this limit. *See the note below* |

**Note on Q-281, Q-285 and Q-290.** They touch something already fixed: WF-07 of the blueprint, the ends of a goal (D-56, D-65, and Q-188 of S05), and the blueprint's test "All test opt-outs suppress queued contact" (line 1056). For the gate I recommend one explicit sentence of the owner for each. For Q-290 the reason is that here a person may take the place of a found opt-out: the reply always stops the queued message, but it does not always become a *suppression* by itself.

## C. Seam with S07

Written in §3 of the design, with the same content as §14 of the S07 design. v0.1 was agreed with its author on 2026-12-31 as a common proposal; v0.2 of both has been compared and fits; what the second look changed was agreed by message for v0.2.1 of both. It is not decided by the orchestrator or the owner.

Questions that S07 owns and S08 only uses: reach and removal of a suppression, approval without step-up before S09, basis of contact, global stop, reconciliation.

## D. Registered questions and rulings that S08 touches

| ID | How |
|---|---|
| D-15 | Used in full (§8.4). The charter's older text (§6.1 "confirmed counts") should get a dated note |
| D-16, ADR-009 | Unchanged: no channel is enabled |
| D-37 | Purge rights only by an operator step |
| D-17, Q-243 (S07) | The person who chooses a step is treated as the one who asks, so they may not approve it |
| D-62 | Not touched: S08 calls no model |
| Q-117 | The second language is needed earlier than for the screens (Q-270) |
| Q-178 | Still open. S08 does not wait for it: the inbound worker gets a login of its own, so API and activity worker cannot record facts or counts |

## E. What to ask the owner for

1. **Now, because it takes time:** Q-267 and Q-268 (lawyer), Q-270 (people and language).
2. **Together with S07's contact policy (Q-241):** the exception for answers, see part A.
3. **Before the merge of migration 0009:** the review for Q-266.
4. **Before the S08 gate:** Q-269, and one sentence each for **Q-281**, Q-285 and Q-290.
5. **Before H5:** Q-287 built and tested.

## Blueprint against kickoff

No contradiction found that concerns S08: the kickoff describes S00 and S01 only. The places where the design leaves the blueprint are in its §17.
