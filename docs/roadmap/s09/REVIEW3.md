# Last reading: S07 v0.2.1, S08 v0.2.1, S09 v0.2 and the common lock list

- **Date:** 2026-12-31. **Reviewer:** the independent reviewer of S07 and S08, not the author of any of these texts, and new to S09.
- **Read:** the changed lines of S07 and S08 (v0.2 to v0.2.1) and of S09 (v0.1 to v0.2), `REVIEW_S09.md`, `LOCK_ORDER_S04_S09.md`, `SR153_S04_REVIEW_SECTION50.md`. No third full review.
- **Marks:** (T) tried by me in SQL on models; (R) only read. The models are my reading of the designs, not the real migrations. Files: `s09/revprobe3/`.

## 1. May building start, once the stages before are signed?

| Design | Answer |
|---|---|
| **S07 v0.2.1** | **Yes, after H-01** (one word in the send's lock). G-01, G-02, G-03 and G-07 are closed, and so are the S07 parts of G-08. The conditions in the design itself stay, above all the owner's contact policy (Q-241) |
| **S08 v0.2.1** | **Yes, after H-02,** and on the corrected S07. G-05, G-06, G-07 and its parts of G-08 are closed. **G-04 is closed except for one field.** Offers and bookings stay shut until the owner's sentence (Q-241) |
| **S09 v0.2** | **Not on this text; yes after H-03, H-04 and H-05** (a few lines each). Findings 1, 3 and 4 are closed. Finding 2 is closed in its idea, but H-03 makes it impossible to build as written. The design's own conditions stay: the standards are read first (package FS), the security test list is written, the owner reviews the rights |
| **Lock list** | **The order holds: no deadlock.** Three starvations; two need a change (H-01, H-06). It lacks some rows (H-07) |

None of the corrections needs another full review. A look at the changed lines is enough.

## 2. Findings

**H-01 (medium, S07 §7.3, list place 1): a goal cannot be paused or cancelled while its own sends queue.** A send holds the goal `FOR SHARE` and then waits for the connector, which only one send at a time can have. So the shared locks of the queue overlap, and new ones overtake whoever wants to change the goal. (T) With only 2, 4 or 8 sends of one goal back to back, a pause did not get through within 12 s, and neither did an S04 effect on that goal. It ends when the queue is empty, so in practice the number of waiting sends limits it. *Correction:* the send takes the goal `FOR NO KEY UPDATE`. (T) Then the pause took 0.05 to 0.25 s. It should cost little, because sends of one connector already run one after the other. Approvals and `process_inbound` may stay `FOR SHARE`: they do not queue at the connector.

**H-02 (medium, S08 §6.1 step 7 and §7.5): one field that a stranger writes can still stop the customer.** "Reference" is on the strict list of what the provider writes. In a reply the reference comes from the mail headers of the person who answers. Sent time and message ID can come from there too. A damaged or very long reference would make the event unreadable, and that stops all sending connectors. (R) *Correction:* in `mail.reply` and calendar comments, everything taken from the mail is a stranger's field. A reference that does not have exactly our form counts as "no reference". Strict are only the event's kind, version, event ID and the provider's own time. Add these cases to N8-54.

**H-03 (medium, S09 §4.2 against §6.2): the step-up callback cannot see its session.** The sign-in login may see only the session named by the cookie's hash. At the callback there is no session cookie, only the `session_id` in the attempt. (T) The policy as described returns 0 rows for reading and for ending. It fails on the safe side, but no step-up can succeed, and the easy way out is a wide right on `sessions`. *Correction:* a second named value: the row whose ID stands in the attempt just used up, for reading `user_id`, `expires_at`, `ended_at` and for setting the end.

**H-04 (medium, S09 §5.2 step 4): "end the old session of this browser" cannot work.** It is the author's own argument from §6.2: the `Strict` cookie does not come with the callback, so the server does not know the old session. That session stays valid until it expires, and a stolen copy of it too. (R; cookie behaviour is general knowledge, as in the design) *Correction:* `GET /session/start` stores the ID of the present session in the attempt, if the cookie came with the request, in a column of its own; the callback ends that one. If it did not come (a link from another site), say so in §18, or end the person's older sessions.

**H-05 (medium, S09 §7): "nothing of this person is running any more" is not true after the second half.** The lock only shows that the short transactions are over. The call to the provider comes after the commit, with no transaction open, and may start up to 10 s after T1 began and last 20 s. A model call also runs without the lock. S07 reports this as `started_and_open`; S09 has left it out. (R) *Correction:* the message appears only when the lock was reached **and** no dispatch without a result and no running call is left for which this person is maker, chooser or approver. Until then: "N messages had already started."

**H-06 (medium, S09 §7, S07 §8, S04): the second half can wait without end.** See section 4.

**H-07 (low, lock list): rows that have no place.** (T) Two imports with the same people in different order: 39 deadlocks. Two clean-ups that empty the same contacts in different order: 7. A contact belongs to the tenant, not to one goal, so "one goal per transaction" does not help. *Correction:* contacts sorted by hash, in a transaction without a goal; the import sorts its file. Also give an order for several booking slots: §8.3 of S08 does not say how the slot of a moved meeting changes. And one sentence: a row that is not in the list is either locked by one path only or gets a place.

**H-08 (low, S07 §8 with S08 §7.5): many stops, one step-up each.** Each unreadable event makes one stop per connector, and each needs its own release and its own trip to the provider. If the provider brings a new version, 50 events mean 100 confirmations. Somebody will then loosen the rule. *Proposal:* one confirmation over the hash of a list of stop numbers that the person has seen; still one release row per stop, and a stop that is not on the list goes on.

**H-09 (low, S08 §8.4): the database proves when the read was stored, not when it was made.** A read made just before the start and stored just after it passes. A later cancellation event would reverse the count. *Correction:* store the start of the read with database time before the call, and compare that.

## 3. What was asked about the changes

| Question | Answer |
|---|---|
| Times set after the lock (G-01) | Right. (T) Approval against reply, 400 rounds, a false `held_at` sent along, hold ended afterwards: in 161 the approval came first and was dead; in 239 it was refused. None would have sent |
| Each gate made and locked before the next | Right. (T) No deadlock with missing gates |
| New proofs in the table of steps (G-03) | Right. (T) I went through all combinations of result, receipts and look-up: no dead end, and never "not sent" beside another receipt |
| Nothing a stranger writes stops a customer | Almost: H-02 |
| Domain hold without free-mail domains | Right. A hold there would let one stranger stop many contacts. The gap is real, is named, and the owner should see it in Q-280 |
| Stop after a reused event ID in its own transaction | Right |
| No session cookie at the step-up callback | **The author is right, the first reviewer was not.** Attempt, `Lax` cookie, same connection and subject, and the session check at the act bind it well enough. Somebody who has copied the session cookie cannot get a confirmation for an act of their own choice without signing in at the provider as this person. But see H-03 and H-04 |
| End of a role: commit first, then wait | Right. (T) 300 rounds: never a right after the end was settled; in 238 the effect still had its right and the second half waited for it. But see H-05 and H-06 |
| Last supervisor | (T) 200 rounds with two, 200 with a third one left, both ends in one INSERT, and one round of user end against role end: always right |
| Two reads for the session | Right. Between the two only an end can be added, and the second read sees role ends. A session ended in between is the same as a request that came a moment earlier; acts with step-up check the session again |

## 4. The lock list as a whole

**Deadlocks (T).** 42 paths: all those named in the task, and also pause, cancel, resume, suspension, clean-up, sealer, sign-in, step-up and the rest of the list. Every path against every other and against itself, 903 pairs. For each pair one side was stopped at each step while the other went to each of its steps, then both went on: **116,090 rounds, 0 deadlocks.** In 245 pairs one side was seen waiting. Then random mixtures of 8 to 14 paths at once: 950 rounds, 10,400 transactions, **0 deadlocks, 0 timeouts,** longest 0.17 s. The same tool found the known faults when I planted them (opt-out with `block_actions` in one transaction, unsorted gates, end of a role that touches a goal, two block lists).

**Starvation (T),** effects of 30 ms back to back, limit 12 s:

| Who waits | 4 at once | 8 | 16 |
|---|---|---|---|
| Suspension, as the code is today | 1.6 and 10.3 s | 5.9 s | **not within 12 s** |
| Second half of a role end, while the person goes on in another role | 3.6 s | **not within 12 s** | **not within 12 s** |
| Pause, or S04 effect, against sends of the same goal (H-01) | **not within 12 s** (also with 2) | **not within 12 s** | – |
| Connector stop, opt-out, reply work, lock 5001, month row | at most 0.13 s | at most 0.26 s | – |

The first row confirms SR-153. A `lock_timeout` does not end such a wait: in my first run it went on past its 12 s limit, and only a `statement_timeout` ended it.

**With the planned gate (T).** Shared advisory lock directly after the goal lock and before the tenant's `FOR SHARE`; I added the same for the platform and for each user. All pairs of a waiting side with an effect, and all of a send with an effect: 50 pairs, 25,620 rounds, **0 deadlocks**; mixtures, 800 rounds, 9,200 transactions, 0 deadlocks. Suspension, platform and role end waited **at most 0.04 s, also with 16 at once.** If half of the effects forget the gate, the suspension took 1.5 s with 8: so every path that takes the shared row needs it.

### Do "commit first, then wait" and the gate fit together?

**Yes, and both are needed, because they do different things.** Committing first makes a stop count at once, and it survives a killed command. The gate makes the waiting fair. My recommendation is one gate for all, and two orders:

1. **All effects, sends and approvals** take the shared gate directly before each shared row: tenant, platform, users by ID. One function does it, and a CI check allows `FOR SHARE` on these rows only there. Classes for example 5002, 5003, 5004; 5001, 5009 and 5010 are taken.
2. **Stops and ends of roles** stay as they are: first the row, committed. Their second half takes the **exclusive gate** instead of only the row lock. That closes H-06.
3. **The suspension** takes the exclusive gate and then does its `UPDATE`, as planned. It cannot commit first: its state stands in the very row that effects hold shared. Do not give up that row lock to change this; the sentence of the S04 gate (SR-122) rests on it. If its command is killed while it waits, nothing is stored, and the command must say so. Whoever needs it at once presses the tenant stop first.

**The price:** while somebody waits at the gate, new effects of this tenant wait too (at the platform gate: of all tenants), at most as long as the longest running transaction, 5 s by its limit. They hold their goal lock meanwhile. Opt-outs take no gate of this kind and are not held up.

**For the list:** place 2 becomes "gate, then row", likewise 3 and 4; rule 5 names the exclusive gate for the second half and also names suspension; pause and cancel are covered by H-01.

## 5. Not checked

- The real code with these locks, Temporal, more than one worker process, the rights and row policies of the new logins together with the locks (the lock run used one login).
- Browsers and cookies, and every standard of OIDC and OAuth: appendix B of S09 stays open.
- The findings of `REVIEW_S09.md` from no. 5 on I read only in the author's answers, except the last supervisor.
- Moving a booking slot (H-07): the design does not say the order, so my try proves nothing.
- Times are from a shared machine with other work on it. Before each starvation trial, each pair and nearly each mixture my programs waited until the load was about 5.5 or less; it rose above 6 at times while one was running. The short role and approval races had no such check (load 4.6 to 5.4).

---

## 6. Changed lines of S07 v0.2.2, S08 v0.2.2, S09 v0.3 and the lock list v0.2 (2026-12-31, later the same day)

Nothing above this line has changed. The seven hashes that I was given fit the files I read. Probe files: `s09/revprobe4/`.

### 6.1 Verdict: may building start, once the stages before are signed?

| Design | Answer | Before its migration is merged |
|---|---|---|
| **S07 v0.2.2** | **Yes** | The grants for advisory locks (6.4); the details of the look into `pg_locks` and the goal's lock (6.3) |
| **S08 v0.2.2** | **Yes** | Nothing of its own. Offers and bookings wait for the owner's sentence (Q-241) |
| **S09 v0.3** | **Yes**, after its own conditions: standards read (package FS), security test list written, rights reviewed by the owner | The grants (6.4) |
| **Lock list v0.2** | **Holds** | Rule 14 and the table of classes follow 6.4 |

### 6.2 Are H-01 to H-09 closed?

**Yes, all nine.** H-01, H-03, H-06 and H-07 were tried in SQL, the others read.

- **H-03** (T): the sign-in login finds and ends the session of a used step-up attempt. With an attempt of a sign-in, one older than a minute, or none, it sees no row.
- **H-04:** the author's way is better than mine. `POST /session/finish` comes from our own page, so both cookies should come along, also when the sign-in began from a link in a mail. No new session exists before the old one ends. (R; what browsers do is still unchecked.) One detail: step 5 must set `finished_at` in one `UPDATE … WHERE finished_at IS NULL … RETURNING`, like step 1. N9-36 should send `finish` twice *at the same time*.
- **H-05:** the four messages are right.

### 6.3 The additions

**The look into `pg_locks` works** (T). A direct insert goes in with both gates held. It was refused with none, with one, with the gate of another tenant, with gates held by another connection, and with gates taken in a savepoint that was rolled back. Stop against direct insert, 300 rounds: no row appeared after "settled". One look takes about 0.5 ms, and 3 ms with 5,000 other locks. Four details must be in the text, because each is easy to get wrong:

1. The key is signed, but `objid` in `pg_locks` is not. **Without the cast `key::oid` the comparison fails for about half of all tenants** (466 of 1,000 IDs). It fails on the safe side: nothing would be sent for them. Test one tenant with a negative key.
2. Compare also `locktype`, the own process, the database, `granted` and `objsubid = 2`.
3. The trigger needs `lock_key` in SQL. `('x' || encode(substr(sha256(uuid_send(id)), 1, 4), 'hex'))::bit(32)::int` gave the same as the Python function for 1,000 IDs. One test must compare the two.
4. A lock of the session form would count as held in later transactions too. The grants in 6.4 rule that form out.

**The order for contacts is right** (T). Import against import, and import against two clean-ups, 200 rounds each: no deadlock. Unsorted: 157 and 161 deadlocks.

**The order for slots is right** (T). Two meetings change places while somebody books, 300 rounds: no deadlock, both times right. The control, which first gave up the old slots, had 294 deadlocks. **The text says that one of the two can end without a slot. In 17 of 300 rounds both did.** This does no harm, because the calendar decides. §8.3 should say it, and N8-61 should count times, not slots.

**One confirmation for up to 200 stops is right** (R): one use, the hash computed by the database, one release row per stop, a new stop goes on. Two small additions:
- The release rows must be written in the same transaction as their `stop_releases` row, and the database should check that. Otherwise a stop on the list that was left out could be released much later without a new confirmation.
- A stop that a person pressed should not disappear among a hundred stops from the provider. Show it separately, or let a list hold only stops that code pressed.

**The changed paths once more in the lock list** (T): the send with `FOR NO KEY UPDATE`, gate and row user by user, import, clean-up of contacts, moved slots, erasing a name and the second half of a role end, each against every path and against each other: 255 pairs, 73,816 rounds, **0 deadlocks**. Mixtures of 12 paths at once: 400 rounds, 4,800 transactions, 0 deadlocks, 0 timeouts, longest 0.23 s.

### 6.4 The gap that S07 names: gates held, goal not locked

**The app role cannot do it:** it has no right to insert a dispatch (R; the same in my model). Only the sender role can, and only through code that goes around the guard.

**The gap is real** (T). In 106 of 300 rounds such a dispatch was stored after a pause had been committed. As it stands it would be acceptable: a taken-over sender can hand text to the adapter without the database anyway, as S07 says. But it can be closed with one line, and then a mistake in the guard cannot do it either:

> D1, after the look at the gates, before it reads the goal: `SELECT … FROM goals … FOR NO KEY UPDATE NOWAIT`.

(T) With it: 300 rounds, no row after the pause. If the guard already holds the goal, the line costs nothing, also while others wait for the goal. `NOWAIT` is needed because the trigger comes late in the lock order; so it refuses and cannot deadlock. The goal is not one of the shared rows with a gate, so the rule "triggers take none of these rows" stays whole. **I recommend it.**

### 6.5 Advisory locks per role

**"Only app and owner" does not work from S07 on.** Approver and sender need the shared form, because D1 and D2 ask for the gates in their own transaction. If the right were missing, nothing would be sent or approved: safe, but useless.

| Role | As the drafts read today | With the changes below |
|---|---|---|
| owner | Exclusive 5002 (suspension), 5003 (second half of a platform stop) | The same. **Exclusive form** only |
| `revenueos_app` | Shared 5002, 5003, 5004 (`lock_goal_for_effect`); exclusive 5001 (S05, `run_tool`) | The same, and exclusive 5002 and 5004 for the second halves. **Both forms** |
| `revenueos_approver` | Shared 5002, 5003, 5004 (approval); exclusive 5002 (tenant stop), 5004 and 5010 (end of a role) | **Shared form** only |
| `revenueos_sender` | Shared 5002, 5003, 5004 | **Shared form** only |
| `revenueos_auditor` | Exclusive 5009 (sealer) | None |
| `revenueos_purge` | Exclusive 5004 (erasing a name) | None |
| `revenueos_inbound` | Shared 5004, if it uses the share lock on `users` that S09 §4.2 gives it. I found no path that does | None; strike that right too |
| agent, relay, monitor, ingress, import, identity | None. Looking into `pg_locks` needs no grant | None |

**Can the second half of a tenant stop run under the app role? Yes** (T, 300 rounds: row by the approver, second half by app, nothing after "settled"). The author is right that today's text needs the exclusive form for the approver. The API process has both logins, and app already has the right on `tenants.effect_lock`. It must be a transaction of its own after the approver's commit, which the design demands anyway. The second half of a role end can move in the same way (R).

**The other changes:**
1. **5010** cannot move to app, because it must be held in the transaction of the approver's insert. Make it a row: a small table of its own, one row per tenant, one lock column that can hold one value; the trigger locks it `FOR NO KEY UPDATE` itself. (T) Two last supervisors, 200 rounds: one left every time. Never use the `tenants` row for it: effects hold that one shared.
2. **5009** can be a row lock too (R).
3. **Erasing a name** goes without a gate, only after the person has been ended, with a statement timeout and a repeat (R).

**Grants:** `pg_advisory_xact_lock_shared(int, int)` to app, approver, sender; `pg_advisory_xact_lock(int, int)` to app and owner. The other 14 functions, above all the session forms, to no program role. (T) With these grants each role could do exactly that and no more.

I sent this list to the security reviewer. The answer is yes, with **five conditions** (a review answer, no approval):

1. **Owner:** only the exclusive form, unless a path of the owner that needs the shared one is named. I know of none.
2. **Time limits do not bind a taken-over login.** It can switch its own limits off and hold a gate without end (tried by the security reviewer, `s03review/advprobe/probe2.out`; my first message to them said the opposite, wrongly). What limits the harm must be written down: (a) every stop is committed first and counts at once; (b) the waiting command names who holds the gate (process, role, since when), and the operator ends that session; (c) from S07 on the suspension command presses the tenant stop first. *My remark on (c):* that stop stays after the suspension is lifted, until a person releases it, and the command must say so.
3. **5010 as a row lock:** in a table of its own, one row per tenant, one lock column that can hold one value. Never on `tenants`, because effects hold that row shared.
4. **Inbound:** strike the shared form and the share lock on `users` in S09 §4.2 together. The rule: a login gets the shared form exactly when the catalogue lets it lock the gated row shared; both come from the same entry, and the catalogue test compares them.
5. **Second halves on the app login: yes.** But a grant is per function, not per class: whoever holds it can take any key, 5001 too. Only the CI check keeps honest code to its own class. Accepted as the same kind of harm.

The row for 5009 and erasing a name without a gate are accepted too.

S07 (§4.4, D0) and rule 14 of the lock list still say "every login can take an advisory lock"; both change with this. All of it belongs in the owner's rights question of each stage (Q-244, Q-266, Q-293).

### 6.6 Not checked

The real code, the real migrations and logins, Temporal, browsers, the OIDC and OAuth standards. The lock runs used one database login; only the grants, the look into `pg_locks`, the stop and the session policy were tried with separate logins. The row for 5009, the second half of a role end on the app login, and the rule for one transaction per release list were not tried.
