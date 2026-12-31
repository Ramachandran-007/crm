# Review of the S07 and S08 designs (v0.1), read together

- **Reviewer:** independent; author of neither design. **Date:** 2026-12-31. Neither design was changed, nothing in `/home/user/crm` was changed.
- **Read:** all four files completely; blueprint §7 (WF-05 to WF-10, WF-13, WF-14), §8.2, §8.3, §9.4 to §9.6, §10.1 to §10.3, §11.2 to §11.5, §12.1 to §12.4, §16.2 (rows S00 to S08), §16.4, §16.5, §17.2, §17.3; `CAPABILITY_POLICY.md` §1, §3 to §9; ADR-004, -005, -008, -009, -011 (decisions); `STATE_MACHINES.md` (tables and commands); D-15 and D-17 in full, of D-28 to D-49 and D-53 to D-68 the main sentences; code at `4007ba7` (`effect_guard`, `goal_writes`, `engine`, `tenancy`, migrations 0001 to 0005 for keys and rights, `dispatcher`, `consumer`, `goal_workflow`, `timers`). S05 and S06 only for the points the two designs lean on.
- **Tried:** the lock and trigger questions, on a throwaway PostgreSQL 17.12 (`revenueos-s07probe-be943910`; name free before the start, container removed afterwards; `nice -n 19`). The tables were **small models of the described ones**, not the real migration. Scripts and output: `s07/revprobe/`. Marks: **(T)** tried there, **(R)** found by reading.

## Verdicts

| Design | May building start on it once the stages before are signed? |
|---|---|
| **S07 v0.1** | **Not on v0.1. Yes on a v0.2 that takes in F-01 to F-05, F-07 and F-09,** and after the owner's answers in F-10. The structure is right: write first and send afterwards, separate logins, no new attempt after `unknown`, the database as last guard. No correction needs a new structure. |
| **S08 v0.1** | **Not on v0.1. Yes on a v0.2 that takes in F-01, F-06 to F-08 and F-11 to F-13,** on top of a corrected S07, and with the owner's sentence on answers within 30 days (Q-241). Without that sentence offers and bookings must not be started. |

The packages that both designs may prepare now (records, questions, policy text) are not affected.

---

## 1. Serious findings

### F-01 (high) A person's opt-out can be the victim of a deadlock, and the mail goes out (S07 §7.1, §14.2; S08 §7.6) (T)

T1 locks action → connector → gates. S08 §7.6, row `opt_out`, does `suppress_destination` (gate) and **then** `block_actions` (action, then gate). S07 names the state change "opt-out entered" for `POST /v1/suppressions` but no order. That is gate → action against action → gate.

**Tried, 20 rounds with a barrier that makes both overlap:** a deadlock each time. In 11 rounds PostgreSQL ended the **opt-out** and T1 stored its dispatch row; in 9 it ended T1. In the route the person gets an error, nothing is stored, and the message has gone.

**Correction:** `suppress_destination` stands alone in a transaction that commits first. `block_actions` follows in a second transaction; the dispatch check does not depend on it (S08 §3 A7 says so). If one transaction is wanted: `block_actions` first (this order was tried once and worked: both ended without error). Write the rule into §14.2 of S07 and make the functions refuse the wrong order. A test races the route **and** the reading against T1, not only the webhook.

### F-02 (high) The database guards only the sender's side of the lock (S07 §4.3, §5.1, §8; S08 §5.2) (T)

§4.3 says: triggers take the locks themselves, "so nobody can forget the lock". That holds for D1 only. Nothing makes the **other** side take the gate: approver, ingress and inbound login may insert directly into `suppression_entries`; holds, `stop_events` and `contact_permission_ends` are as open. For the end of a permission and the withdrawal of an approval no lock is named at all.

- **Tried:** T1 has checked and is still open; an opt-out without the gate lock commits at once; T1 then commits its row. A dispatch row after a committed opt-out, which N7-19 says never happens.
- **Tried:** the gate row does not exist yet. `SELECT … FOR UPDATE` finds nothing, locks nothing and gives no error. The dispatch was stored without waiting while the opt-out was open.

**Correction:** a `BEFORE INSERT` trigger on suppression, holds and permission ends makes the gate if it is missing and locks it; one on `stop_events` and one on `approval_withdrawals` lock their scope or the action. D1 makes missing gates and **refuses if it did not get every lock row**. Tried for suppression: the opt-out then waits for T1, as intended.

### F-03 (high) D1 fails open under another isolation level, and when a row is hidden (S07 §4.3) (T)

| Case | Result |
|---|---|
| Trigger `VOLATILE`, READ COMMITTED | Refuses, correct |
| The same trigger, REPEATABLE READ or SERIALIZABLE | **Dispatch row stored after a committed opt-out**, no error: the read after the lock uses the old snapshot |
| Trigger `STABLE` | Refused by PostgreSQL (safe) |
| `FOR UPDATE` on gates, the login has a SELECT policy but no UPDATE policy | 0 rows, no error, so no lock |
| Suppression table without a policy for the login | 0 rows, no error: "not suppressed" |

"Whatever our Python code does" is therefore not true yet: the isolation level is chosen by the client. N7-28 ("table cannot be read → no send") does not hold for a missing policy.

**Correction:** D1 refuses unless `transaction_isolation` is `read committed`; it counts the lock rows it got; the rights test checks for each login that sends or blocks that a **planted** suppression, hold and stop is visible, not only that the grant exists. Add both cases to S07-SEC-19.

### F-04 (high) The platform stop is invisible under the house rule for tenants (S07 §4, §4.1, §8) (T)

§4 asks for the same rules as before for every table, `tenant_id` first and one granting policy per role. A platform stop has `tenant_id` NULL. With the standard tenant policy the sender saw **0 rows of an engaged platform stop**, without an error: sends go on. The rights list names the reading of platform stops only for the agent login.

**Correction:** name the exception. Either a table of its own for the platform stop, without tenant and readable by all, or a policy `tenant_id IS NULL OR tenant_id = …` for reading only. State it for every login that calls the guard. D1 refuses if the row of `platform_lock` is missing.

### F-05 (high) A second mail to one person is still possible, and the database does not stop it (S07 §6 no. 8, §7.1, §7.5, R3) (R)

1. The sender commits T1, passes the 10-second check and is then frozen. **Between check and call there is no limit.**
2. The look-up says "not applied" → `provider_rejected`.
3. One hour later a person presses "again" and approves. Mail one.
4. The old process wakes up and sends. **Mail two,** and it also goes out if the person has opted out in the meantime.

S07 says so honestly and calls it unlikely. But "no duplicate test send" is an exit criterion, and three things can be closed:

- **No "again" after an action that was ever `unknown`.** Rule 8 treats it as "perhaps written to" for 30 days. K7-3 already accepts the lost mail. This is the safest restrictive default and removes the one-hour rule.
- **`send(…, not_after)`** in the port; the fake refuses later calls. In the sandbox that closes step 4 too. For a real provider the rest stays (RR-08).
- **A condition D1.9:** no other dispatch for this address in the time of rule 8, unless its last result is a certain `not_sent` or `rejected` **and no receipt exists**. The gate lock makes this exact. Today the exit rule "never two mails for one person" rests on Python only.

Also: rule 8 must look at receipts, not only at states. A late receipt after `provider_rejected` (`receipt_contradicts`) must refuse an "again" action that is already approved. Use a clock that goes on while the machine sleeps (`CLOCK_BOOTTIME`); `time.monotonic()` does not on Linux, and a test with a stopped process will not show it.

### F-06 (high) An automatic reply frees an old approval without a person (S08 §2 rule 3, §7.2, N8-18) (R)

Rule 3 says that no old approval sends after a reply. §7.2 makes an exception: marked "automatic" by the provider and no phrase found → the hold ends by code and "planned messages then stay valid". The mark normally comes from a header that the other side writes. "I have left, please do not use this address" in a language that is not on the list lets an approved offer out, and nobody has been asked. S08's own exit row S08-SEC-10 ("ends suppressed or with a person, never in a send") fails on it.

**Correction:** `block_actions(reply_received)` for automatic replies too; the hold may then end by code, because nothing approved is left. Or leave the exception out and let a person look.

### F-07 (high) A receipt does not say what it is a receipt of (S07 §4.1, D4; S08 §5.1, §6.4) (R)

`provider_receipts` has no column for the outcome. In S07 every receipt means "accepted", and D4 allows `provider_accepted` if "a receipt exists". S08 stores receipts for `mail.rejected`, `mail.bounced` and `mail.delivered` with the same function. A **bounce or a rejection then satisfies D4**. `meetings.booked_receipt_id` points to any receipt: also to one of a mail, of another action, or of a refused booking. The CHECK for `booked` is then satisfied without a booking.

**Correction, in S07's table before S08 builds on it:** a closed column `outcome` (`accepted`, `rejected`, `delivered`, `bounced`, `cancelled`); D4 demands `accepted`. S08's key covers `(tenant_id, book_action_id, provider, provider_event_id, outcome)` with CHECK `outcome = 'accepted'`, against a matching unique key in S07.

### F-08 (high for S08) The inbound login cannot do what the functions of the seam must do (S07 §7.1, §14.2, §14.8; S08 §5.2, §8.3, K9) (R)

`record_receipt` and `block_actions` run with the rights of the caller. The inbound login may write `delivered`, `downstream_unknown` and `blocked`. Needed as well:

| Case | State needed |
|---|---|
| Webhook "accepted" or "created" while the action is `dispatching` or `unknown` (S08 §8.3, K9, §11.1) | `provider_accepted` |
| `mail.rejected` | `provider_rejected` |
| `block_actions` on an action whose last attempt was `not_sent` (S07 §14.2) | `provider_rejected` |

As written these calls fail, and the opt-out processing is rolled back again and again (the suppression itself stays, so this is safe but stuck). S07 §7.1 also names only the sender as writer of these steps.

**Correction:** one table of steps in S07 with **writer and proof per step** (see F-09), used by both designs.

### F-09 (medium) The status trigger knows steps, not writers (S07 §4.3 D4, §4.4) (R)

The login `revenueos_app`, used by API and activity worker, may update every step. D4 asks for proof only for `authorized` and `provider_accepted`. So the activity worker can write `unknown → provider_rejected` and open the way to "again", or `authorized → dispatching` without a dispatch row, or `unknown → requires_human`.

**Correction:** the trigger checks writer and proof for each step: `dispatching` needs a dispatch row, `unknown → provider_rejected` needs a check `not_applied`, `requires_human` needs a last check. For `revenueos_app` only `proposed`, `awaiting_approval` and `blocked`.

---

## 2. Points for the owner or a lawyer

### F-10 (high, owner) Three conflicts that no agent can settle (R)

1. **Not named by S07:** `CAPABILITY_POLICY.md` §5 says of tier R2 "**disabled entirely until H5**", and only inside an approved campaign. H5 comes long after S07. ADR-009 (still "Proposed") allows a sandbox from S07. S07 §16 must list this conflict, and the owner's acceptance of ADR-009 (Q-247) must say that the sandbox is the exception.
2. **Step-up (Q-242):** S07 names it correctly. But a sentence in the decision record is not enough: `CAPABILITY_POLICY.md` §6 and ADR-011 item 5 (D-66) need a dated addition, otherwise the test step-up contradicts an accepted ADR.
3. **Reach of an opt-out is a legal question in S08 (Q-267, LEGAL) and a proposal to the orchestrator in S07 (Q-258).** The same goes for "cannot be removed", together with accepted wrong hits (Q-280): those contacts are lost for good. Mark Q-258 like Q-267. The present default is the strict one and can be built.

Correctly left open by both: legal ground, retention, policy text, database rights, who handles unclear sends, meetings of a person who has opted out. S08 rightly asks for a sentence on Q-285 and Q-290.

**AGENTS.md:** I found nothing beyond it. No real provider, address, network or money. S07 marks approvals by invented persons as such; S08 should say the same for its demo.

---

## 3. Further findings

### F-11 (medium) The count is not tied to the meeting and its calendar event (S08 §5.1, §8.4) (T)

§5.1 promises that the database refuses a count without a read check "also by direct SQL" (S08-SEC-14). With the keys as described I stored for meeting 1 (event E1, **cancelled**) a check that rested on a read of **E2**, and two counts, one for the invented event E9. **Correction:** composite keys: meeting → check → fact over `(tenant_id, provider, provider_event_id)`; `counted_meetings` with the same columns from the meeting, UNIQUE per meeting; a `passed` check needs a fact with `status = 'confirmed'`. Write `tenant_id` first in the keys of `counted_meetings` and `meeting_reversals` (D-15 no. 6).

### F-12 (medium) Ways in which an opt-out does not stop anything (S08 §2 rule 9, §6.1, §6.4, §7.4) (R)

| Case | Today | Correction |
|---|---|---|
| Database or ingress away for more than 5 minutes, and the provider repeats with the **first** signature time | 401 for good, no row. K3, K12 "nothing lost after the repeat" is then wrong | Say in the contract that every repeat is signed anew. A correct signature with an old time: store as "old", suppress or hold only, plus a finding |
| Signed reply over 64 KiB | 413, no trace | Finding for the monitor per connector; S08 §18 admits the gap |
| Unreadable **calendar** event | Stops the calendar connector only, though its comment may be the opt-out; mail goes on | Stop all sending connectors of the tenant |
| Reply from an unknown address without our reference, with an opt-out phrase | Unknown address suppressed; the real contact is still written to | Show it first in the list, and warn on every open approval of that company. Blueprint §17.3 names "reply from new address" |
| Many failed signatures | Log line only; blueprint §12.3 asks for "and alert" | A counter and a monitor finding |

### F-13 (medium) "Goes to a person" has no way out for meetings (S08 §8.3, §8.4, Q-269, Q-284) (R)

`not_provable` and `opted_out` go to a person, and §8.3 says "does not count **until a person has decided**". There is no route, table or right for that decision. Somebody will build one, and it would count without proof from the calendar. **Correction:** say that no decision of a person can make a meeting count. The person can only close it as not counted, or have the calendar read again.

### F-14 (medium) Second lock inversion: thread and meeting before action (S08 §3 F, §6.4, §8.3) (R; same mechanism as F-01)

§3 F puts S08's rows last. §6.4 does "Thread, message, `block_actions`", and `calendar.changed` settles the meeting while `record_receipt` locks the action. Against a receipt that goes action → thread or meeting this is a deadlock. Temporal repeats it, so nothing is lost. **Correction:** `block_actions` and `record_receipt` always first; find the action from the inbox row without a lock.

### F-15 (medium) A stop can wait much longer than "at most 5 seconds" (S07 §8) (T)

New `FOR SHARE` locks pass a waiting `FOR UPDATE`. All effects of **all** tenants share the one row of `platform_lock`.

| Effects at the same time, each 50 ms | Time until the stop got its lock (4 tries) |
|---|---|
| 2 | 0.01 s |
| 4 | 0.01 to 1.2 s |
| 8 | 1.5 to 5.8 s, once not within 12 s |
| 16 | **never within 12 s** |

`lock_timeout = 5 s` did not end the wait: one try took 13.8 s. **Correction, tried with 8:** first commit the row in `stop_events` (0.001 s; from then on every new effect sees it and ends), then take the lock to know that the earlier ones are over (0.04 s). The rule "once the answer is there, no new send starts" stays true. An advisory lock was also fair (0.02 s). The same for the tenant stop. Gate drill with at least 16 effects at a time.

### F-16 (medium) The connector and the action do not fit S08 yet (S07 §4.1, D3; S08 §3 K) (R)

S08 §3 K names the channel, two kinds and `draft_no`. Also needed: `adapter = 'fake_email'` (CHECK), "one row per tenant", `kind = 'send_email'`, `candidate_no`, `template` and fact IDs, D3 (address inside a **mail**), `message_ref` for a calendar, and the look-up per connector. **Correction:** S07 decides now which columns depend on the kind, one CHECK per kind. Then migration 0009 only adds.

### F-17 (medium) An approval survives the approver, and the step-up is only a claim (S07 §4.3 D2, §5.6) (R)

- The approver's role is checked when they decide. If they lose it an hour later, the approval sends for up to 24 hours. "Role revoked mid-workflow" is a case of blueprint §17.3. In S07 persons are fixed, so this can wait for S09, but it must be written down. Until then: withdrawing must be open to every owner and supervisor, not only to the person who approved.
- "The server notes a confirmation, for one use" has no table. The database sees only the word `test_step_up` from the API. **Correction:** a small table (approval, scope hash, session reference, time, used) that D2 checks, or say plainly that the API alone vouches for it.
- **What holds:** action, text, recipient, connector and policy cannot be exchanged under an approval, and approver ≠ creator is possible (`goals.requested_by` exists, C).

### F-18 (medium) T1 cannot use the existing guard, and a held goal is missing in D1 (S07 §4.3 no. 8, §4.4, §8, §9) (R)

`lock_goal_for_effect` locks the goal `FOR UPDATE` and reads `outbox_events.quarantined_at`, creator and roles. The sender has only INSERT on the event tables and few columns of `goals`; T1 wants the goal shared. So T1 needs a guard of its own, while §8 calls the guard "one place" for the stops. A held goal (D-59, N7-60) is neither in D1 nor in the list of what the database does not guarantee; the same is true of the current policy version and the qualification. **Correction:** one shared function for the stop check, used by both guards; the right to read `quarantined_at`; the list completed.

### F-19 (low) Lock strengths (S07 §8) (T)

A tenant stop that holds `FOR UPDATE` on `tenants` blocks **every** insert with a key to `tenants`, also an opt-out: it ran into its time limit. With `FOR NO KEY UPDATE` the opt-out was stored and the shared lock of an effect still waited. Use that for stops, connector and gates. What the designs left unchecked is confirmed: `UPDATE (effect_lock)` alone is enough for `FOR SHARE` and `FOR UPDATE`, if the row policy allows UPDATE.

### F-20 (low) Small points (R)

- S08: nobody restarts an `InboundWorkflow` or `MeetingWorkflow` that Temporal has lost (S07 has K7-14). Safe, because hold and suppression stay, but replies and counts stand still. Add a crash point and a monitor row.
- `block_actions(destination_hash)`: say that a domain hash also blocks the actions of its addresses.
- S08 signature text: the event ID may contain "." and is not bounded. Fix its letters and length.
- An open hold at the approval: S07 answers `action_not_allowed_now`, S08 expects `inbound_waiting`.
- S07 §4.4: "only the API process … and the import command". Give the import command a login of its own, or drop "only".
- S07 closes actions also for a suspended tenant (§6: "also while everything is stopped"). D-54 says no transition there. Name it or wait.

---

## 4. The seam

| Item | Owner | Do both say the same? |
|---|---|---|
| Normaliser, hash, gates, suppression, stops, sender, look-up, mail fake | S07 | Yes |
| Ingress, inbox, matching, detector, threads, meetings, calendar parts | S08 | Yes |
| "Has started", hold and approval as two acts, `message_ref`, numbers 0008/0009 and 0.10.0/0.11.0 | both | Yes |
| Lock order | both | The text yes; S08's own steps break it (F-01, F-14) |
| Steps after `dispatching`, and who writes them | S07 | **No** (F-08) |
| Meaning of a receipt | S07 | **No** (F-07) |
| `connectors`, columns of an action, D3 | S07 | **Not complete** (F-16) |
| Hold for automatic replies | S08 | Both allow it; it contradicts S08's rule 3 (F-06) |
| 30-day rule and purpose of the permission | the owner | S08 names it, S07 leaves room |
| Reach of an opt-out | the owner, a lawyer | **No** (F-10.3) |

No table is claimed by both.

**Looked for and found in order (R):** a crash at each of K7-1 to K7-14 gives at most one mail; Temporal running an activity twice; two senders at once; an approval used for another action; a repeat of a webhook; the opt-out is looked for before "same event under a new ID"; the tenant comes only from the connector; orders of calendar events; a forged or foreign event cannot count a meeting; a second reply during the review; a delayed `process_inbound` can only block, never free. The events fit the relay: one aggregate per inbound event, one consumer.

---

## 5. What can be left out

Nothing here is needed for "no unauthorized or duplicate send, unknown is quarantined" or for "out of order safe, opt-out wins, no imaginary booking".

| Leave out | What goes with it | What is lost |
|---|---|---|
| **S07: attempts 2 and 3** (the "no" answer of Q-255) | `attempt_no` logic, a state `dispatching` that may still be stopped, the special case in `block_actions`, part of F-08, N7-27, N7-35 | After a clear "not sent" a person presses "again" |
| **S07: "again" after `unknown`** (F-05) | The one-hour rule, most of R3 | One mail less |
| S07: `action_findings` and its route | Table, right, screen | `requires_human` is final anyway; the named person (Q-249) writes it into the runbook |
| S07: suppression by domain | A second gate per send, sorting, one kind | The draft policy names domains, so ask the owner |
| **S08: reading by a model** (the "no" answer of Q-281) | `reply_runs`, a second money ledger, the agent's right to personal texts, package D8, S08-SEC-11 and -22. **The largest saving, also in risk** | A person reads each reply; the person must look at each one anyway because of the hold. WF-07 says "model-assisted": record the difference, and SEC-029 then rests on "no model sees the text" |
| S08: `webhook_collisions` | One table; keep the hash in the log and stop the connector | A copy of the second body |
| S08: `downstream_unknown`, the exception for automatic replies | One timer, F-06 | – |
| S08: three offers per person → one | Counters, part of the policy exception | Comfort |

**Keep, although it looks like much:** separate logins, the triggers D1 to D4, holds, the lock on both sides, `calendar_facts` and the check at the start, the fake's file outside the database, two decisions per action.

---

## 6. Not checked

- No code of S07 or S08 exists; all (R) findings come from the text. The probes used small tables, not the real roles, keys and load.
- The deadlock of F-14, the frozen sender of F-05 and the rights of F-08 were not run.
- Not computed: whether 16 accounts, 4,096 bytes and 64 KiB under a gate lock are enough. Not replayed: old workflow histories.
- S05 and S06 were only searched for the points used here. `THREAT_MODEL.md`, `UX` and the roadmap were not read again; of `ADVERSARIAL_TESTS.md` only SEC-029, -031 to -033, -047 and -048.
- No legal question is answered here.
