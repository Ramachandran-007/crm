# Second look at S07 and S08 (v0.2), only at what changed

- **Reviewer:** the same as for `REVIEW_S07_S08.md`; author of neither design. **Date:** 2026-12-31. Neither design and nothing in `/home/user/crm` was changed.
- **Read:** the differences v0.1 → v0.2 of all four files, both Appendices A, and the unchanged places they touch.
- **Tried (T):** PostgreSQL 17.12 in a container of my own (`revenueos-s07probe-f9abf53e`; name free before, container removed afterwards, `nice -n 19`). This time a fuller model: six logins, row security on every tenant table, D0, D1, D4, D5, the table of steps, S08's keys. It is **my** reading of the text, not the real migration. The model has no step-up, permissions or D3. Scripts and output: `s07/revprobe/v2/`. **(R)** = by reading.

## Verdicts

| Design | May building start once the stages before are signed? |
|---|---|
| **S07 v0.2** | **Yes, after three small corrections in the text:** G-01 (one more condition in D1), G-02 (release of a stop), G-03 (two rows in the table of steps). All three belong to E3 and must be there before migration 0008 is written. The owner's answers of §16.1 and Q-241 stay a condition of their own. |
| **S08 v0.2** | **Yes, after G-01, G-04 and G-05 are in the text,** and on the corrected S07. Offers and bookings still wait for the owner's sentence (Q-241). |

Neither needs a third full review. Reading the changed lines is enough.

---

## 1. Is each finding closed?

| Finding | State | Note |
|---|---|---|
| F-01 opt-out in a deadlock | **Closed (T)** | §2, no. 1. No deadlock in 800 rounds |
| F-02 both sides of the lock | **Closed (T)** | Missing gates too. New trouble with the number of a stop: G-02 |
| F-03 D1 fails open | **Closed (T)** for the isolation level; hidden rows only by the test, as written | The list of planted rows is too short: G-08 |
| F-04 platform stop invisible | **Closed (R)** | One open detail in G-08 |
| F-05 second mail | **Closed for the sandbox (T)** | D1.9, clock and file lock tried |
| F-06 automatic replies | **The exception is gone. But the same harm has another way in: G-01** | |
| F-07 meaning of a receipt | **Closed (T)** | |
| F-08, F-09 steps, login, proof | **Closed (T)**, with two gaps in the table | G-01, G-03 |
| F-10 owner's points | **Closed as far as a design can.** Nothing is decided in the owner's place. The four additions of the author are right | Open for the owner |
| F-11 count and calendar event | **Closed (T)** for the event; **time is missing** | G-05 |
| F-12 ways past an opt-out | 1, 3 and 5 closed (R). 2 closed, but too wide: G-04. 4 half closed: G-06 | |
| F-13 a person's decision | **Closed (R)** | |
| F-14 second inversion | **Closed (R)**; a rest with two destinations | G-07 |
| F-15 waiting stop | **Closed (T)** with 16 and 32 effects | |
| F-16 kinds | **Closed on paper (R)** | The permission is missing: G-08 |
| F-17, F-18, F-19 | **Closed (R)**; lock strength used in all my tries | |
| F-20 small points | Closed, except the lost workflow | G-08 |

## 2. What was tried

1. **Opt-out against T1**, 200 rounds each, random timing, gates missing at the start of each round:

| Way in | Sent before the opt-out | Refused | Deadlock, or opt-out lost | Dispatch row after the opt-out |
|---|---|---|---|---|
| Route, and a person's "yes" on a reply (both write as the approver) | 112 | 88 | 0 | 0 |
| Webhook with hold, two addresses, then the inbound worker | 116 | 84 | 0 | 0 |
| Direct SQL insert | 121 | 79 | 0 | 0 |
| A whole domain | 97 | 103 | 0 | 0 |

   `suppress_destination` and then `block_actions` in one transaction: refused by the mark. T1 under `repeatable read` and `serializable`: refused.
2. **D1.9, two goals, one address, two sends at once:** 200 rounds over one connector and 200 over mail and calendar: **always exactly one.** A second send afterwards passed only after `not_sent` or `rejected` in time and without another receipt. It was refused after: no result, `accepted`, a late `not_sent`, "not applied", and `not_sent` with a later receipt `accepted`.
3. **Keys of F-11 and F-07:** 24 inserts, right and wrong ones, all as S08 says; also the trap with empty columns. Two more about time were **not** refused (G-05).
4. **Frozen sender and the fake's file** (process stopped by signal): frozen before the lock → `too_late`; frozen inside → the look-up is unclear, never "not found". As the author says.
5. **Platform stop, 16 and 32 effects at a time:** row stored after 0.001 to 0.002 s, settled after 0.02 to 0.07 s, no effect after `settled`. If refused effects come back **without any pause**, the second half did not end within 10 s. The stop counts all the same. Advice: look at the stop once before taking the lock too.

## 3. Where the authors departed: who is right?

| Point | Right |
|---|---|
| S07: no lock in the trigger for tenant and platform stops | **The author.** My F-02 would have brought F-15 back. But then the number must not decide (G-02) |
| S07: the receipt's ID in the key | **The author.** Three receipts `accepted` for one send are normal |
| S07: `not_after` checked under the fake's own lock | **The author (T).** The port alone would not have been enough |
| S08: the kind of action in the key | **The author (T).** Otherwise the receipt of a cancellation passes as a booking |
| S08: unreadable mail also stops calendar invitations | **The author** |
| S08: S08-SEC-11 stays, small | **The author.** SEC-029 asks for it |
| S08: replies up to 1 MiB stop the tenant | **Half.** The gap is real and my 413 left it open. But the answer is too wide (G-04) |

---

## 4. New findings

### G-01 (high) A person's "no" can come before the old messages are blocked; then an old approval sends after a reply (S08 §2 rule 3, §3 H2, §5.1, §9; S07 D1.5) (T)

The hold is stored at once, `block_actions(reply_received)` runs later in the inbound worker. In v0.2 the review hangs on `inbox_id`, and nothing demands that the item has been worked on. §9 even says that a person may answer during a pause or a stop, and for a suspended tenant, while "the inbox item stays `received`".

**Tried:** hold stored → person answers "no opt-out", hold ends → the worker comes late. Its step `authorized → blocked` is now **refused by D4,** because the proof asks for an *open* hold. **The old approval then sent.** That is what F-06 was about, and S08-SEC-07 (exit) must prevent.

**Correction:**
1. **S07, D1:** refuse also if a hold for the address or its domain, open or ended, is **newer than the approval**. The approval is given under the same gate locks, so "newer" is clear if its time is taken after the locks. Tried: the old approval was refused, one given after the reply went out. This makes rule 3 a rule of the database, whatever the worker does.
2. **S08, H2:** the proof for `blocked` is "a hold, open or ended, or a suppression".
3. The route accepts an answer only for an item that is no longer `received`. The sentence about suspended tenants goes: today the API refuses their people anyway (`apps/api/.../app.py:372`).

### G-02 (medium) A release can cancel a stop that is pressed at the same moment (S07 §4.1 "the newest row per scope counts", D5, §8) (T)

`no` is given out before the commit. **Tried for a tenant stop, with a forced delay of 0.5 s before the commit:** press gets number 2 and is not committed yet; a release gets 3 and commits; then the press commits. The person is told that the stop counts. The newest number is the release, so **it does not count.** Without a lock on purpose, nothing else puts the two in order. For a connector the trigger takes the lock after the number was given; there the window is tiny, and I did not hit it. The same without any race: a new unreadable event stops the connector while a person releases the earlier stop, whose cause they have looked at.

**Correction:** a release **names the stops it ends** (`releases_no`, foreign key). A stop counts as long as no release names it. No lock is needed, and S08's condition "each item that caused the stop has a decision" can then be checked per stop.

### G-03 (medium) `delivered` before `accepted` goes wrong in the table of steps (S07 §7.1) (T)

- The webhook `delivered` comes while the action is `dispatching`; the direct answer comes afterwards. "The stored ones are looked at again", but the sender writes `provider_accepted` and has **no right** to the step `delivered`. Nobody else is called. The action stays `provider_accepted`; S08 §11.1 expects `delivered` in every order.
- A receipt `delivered` or `bounced` is there and the look-up says "not applied": `unknown → provider_rejected` **was accepted.** The screen then says "not sent" about a delivered mail. No second mail follows, because D1.9 counts the receipt.

**Correction:** one more row: `provider_accepted → delivered` for the sender, same proof. For every step to `provider_rejected` the proof is "no receipt other than `rejected`", as D1.9 already says. `unknown → provider_rejected` is then impossible after a `delivered`; it ends at a person.

### G-04 (medium) Anybody who writes a long mail can now stop a whole customer (S08 §6.1 step 6a, §7.5) (R)

§7.5 says "Nobody without the key can cause a stop". With v0.2 that is no longer true: the **provider** signs the event, but a **stranger** wrote the 65 KiB. Long quoted mails are ordinary. One is enough to stop mail and calendar of the customer until a person with step-up releases it, as often as somebody likes.

**Correction:** the ingress has read and verified up to 1 MiB anyway. So read the event as JSON up to that size, search the whole text for the phrases **before** the transaction, hold (or suppress) **this** sender and the person we wrote to, keep the first 16 KiB for the reader and mark the rest as cut. Only what still cannot be read stops everything. Over 1 MiB: 413, counter and finding, as written.

### G-05 (medium) The database accepts a count before the meeting has begun (S08 §5.1, §8.4) (T)

A check `passed` and a count for a meeting that starts in three days were both accepted: the fact is a confirmed read of the right event. D-15 no. 2 is about the start. Only the worker's code knows it. S08-SEC-14 promises "also by direct SQL".

**Correction:** carry `starts_at` and `changed_at` of the fact in its key and in `meeting_checks`; CHECK for `passed`: `changed_at <= starts_at` and time of the check `>= starts_at`. The fact must also have been read after the start (`calendar_facts` gets a time of the database). A closure "not counted" should be looked for by a trigger, not only by code.

### G-06 (medium) The warning about an unknown sender misses messages that are already approved (S08 §7.3) (R)

An opt-out from an unknown address of a known company marks every **open approval**. A message that is already approved, and waits for the time window or a limit, goes out without anybody reading the reply. My own proposal in F-12 was too small here.

**Correction:** in this one case the ingress puts the hold on the sender's **domain** too. D1.5 looks at domain holds already, so nothing new is needed. A person's answer ends it.

### G-07 (low) `block_actions` for two destinations (S07 §14 no. 2; S08 §6.4) (T)

`suppress_destination` takes a list and sorts it. `block_actions` takes one destination. A reply from another address has two. Two such replies the other way round, two calls in one transaction each: 40 deadlocks in 40 forced rounds. Temporal repeats it, but S08 §11.1 calls any deadlock a failed test. **Correction:** `block_actions` takes a list too and locks all actions in one order.

### G-08 (low) Small points (R)

- **Permission for S08's sends:** D1.6 asks for a permission "for channel and purpose". No row for `calendar` or `answer_*` exists, and nobody is named who makes one. So even with the owner's sentence and the exception in D1.9, every offer and invitation is refused. Say what D1.6 checks for these purposes; it belongs to the same sentence of the owner.
- **`taken`:** S08 §7.4 lets a person choose again after "time taken". The exception in §3 K leaves out only a certain `not_sent`. If `taken` is stored as `rejected`, the second invitation is refused. Name the result of `taken`.
- **A finished workflow is not started again:** for a suspended tenant `InboundWorkflow` ends without an effect. The relay starts with "reject duplicate", and the monitor's present rule starts only failed ones (`workers/monitor.py:298`, C). The item would stay `received` for ever. Either it waits, or the monitor's start needs another rule here.
- **Versions of an inbound event:** version 2 and up are the answers of a person. `conversation.reply_received` is written by the worker and needs an aggregate of its own (thread or message), otherwise it takes a version away (unique key in 0003, C).
- **Rights to read the proofs:** `revenueos_inbound` needs to read holds, suppressions, receipts, intents and `action_steps`. S08 §5.2 and S07's list 4.2 do not name that.
- **Planted rows (N7-63):** besides entry, hold and stops also the end of a permission, a withdrawal, a receipt, a result and a quarantined event. Each is a "none found = allowed" in D1 or D4.
- **S07, D1.9 against its Appendix A (b):** a refusal told only by a webhook, without a result row, was refused as "written to" in my try. The appendix says it should not count. The strict text is safe; make the two agree.
- **Release of the platform stop:** D5 asks for a confirmation of the same person. The operator has no session, and the table of confirmations belongs to a tenant. Say what counts there.
- **`chosen_by`:** let the key to the review include the person. Then the database proves who chose; now the app login only says so.
- **Two people:** if the one who did **not** make the goal chooses the step, nobody is left to approve in a tenant with two people. The screen should say so before the choice.

## 5. The seam

Both texts now say the same about the functions, the order, the receipt, the hold, the codes and the steps. No table has two owners. Open between the two: G-01 (D1 and H2 together), G-07 (the list), and the permission in G-08.

**Decided by the orchestrator:** I found no decision that belongs to the owner or a lawyer. Leaving out the reading by a model departs from blueprint WF-07; it is marked as such and asked at the gate. That is right.

## 6. Not checked

- The step-up row, D2, D3, permissions, the real roles, and any load beyond the numbers above.
- Whether an HMAC and a phrase search over 1 MiB are fast enough.
- G-04, G-06 and G-08 by reading only. In G-02 the connector's case was not reproduced.
- Unchanged parts of the designs were not reviewed again.
