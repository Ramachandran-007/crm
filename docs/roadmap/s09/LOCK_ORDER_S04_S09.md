# Revenue OS: one lock list for S04 to S09 (draft v0.17)

- **Date:** 2026-12-31. **Status:** a proposal of the author of S08 and S09. The author of S07 has compared the 14 places with S05 and S07: they fit. That author's points on the rules are worked in, and the final rule 8 is theirs. **Changed after the run of the whole list** (`REVIEW3.md`): gates at places 2 to 4, place 4a, place 1 for a send, rule 5. **v0.3** (`REVIEW3.md` §6): who may take which lock, 5009 and 5010 as rows, rules 5, 6, 7, 11, 12 and 14, "what is proven"; table at the end. **v0.4:** `process_inbound` and the check of a meeting pass the tenant gate (ruling on D-54); so the inbound login gets the shared form. The form and the names are those that S04 is building (SR-153, then a draft, not merged). Agreed with the author of S07 up to v0.3. **v0.5** (SR-154, SR-155): the locks at places 2, 4 and 9 stand in tables of their own; protective acts wait for nobody; new place 1a; rules 15 to 17; the table "who can hold up which protective act". The reviewer said yes to v0.4 (`s10/REVIEW_S10.md` §7); the author of S07 has compared v0.5 with S07, place 1a too. **v0.6** takes in the joint review of v0.5 (`s10/REVIEW_S10.md` §8: V-01 to V-04, V-08, V-09), the accepted deadlock and the forbidden one, and the isolation level; table at the end. **v0.7** takes in §9 to §11 there: the weaker lock on `goals` instead of place 0 (X-01), its one exception `purge_goal` (X-08), note 4 (X-03). **v0.8** (§12 there): the locks of S09's new function for one person, the check of a meeting (X-09), a new last place 15, N7-108 (X-13). **v0.9** (§13 there): the strength at place 15 (X-16), a short limit for effects that hold the goal (X-18). **v0.10** (§14 there): one word in a table (X-21), who builds the limit of 1 second (X-23), the results of part D; no place and no strength is changed. The reviewer found nothing against the order, **but has not said yes to v0.5 to v0.14 as a whole; to v0.15 and v0.16 as far as they changed (§29 and §30 there). (v0.11 to v0.17 change no place and no strength.) That waits for the rest of the clean run. Part D has run (§14 there), part B too: all 1,653 pairs, no deadlock (§26 there), and part C, the mixtures: no deadlock (§28 there). Part A (waiting without end) is still to come. Until then nothing may rest on this order, and the mark W stays.** That there is one single list is a decision of the orchestrator, open to the owner's objection; its content is a proposal of the two authors.
- **This is the only list.** The designs of S04 to S09 shall point to it. In the repository it becomes a row in an ADR, made by the first of these stages that is built. Proposal: S07, package E0, as a row of ADR-016.
- (C) read in the code at `4007ba7`; (S5) to (S9) drafts; (T) tried by a reviewer on models; (U) not tried.

## The list

A transaction takes locks only downwards. It may leave out places. Several rows at one place: in the order given.

| No. | What | How an effect takes it | How the other side takes it | Since |
|---|---|---|---|---|
| 1 | `goals`, one row. **Never two goals in one transaction** | **`FOR NO KEY UPDATE`** in `lock_goal_for_effect` and `usage`, **from S08 on** (X-01; S08 §16, D2b); until then `FOR UPDATE` (C). `process_inbound`: `FOR KEY SHARE`, through the foreign key of its first row, `inbound_claims` (S08; no right to lock `goals`). **The check of a meeting (S08) the same, through `meeting_check_claims`** (X-09). Neither key may be `DEFERRABLE` (X-11). **It fits beside the weaker lock, so no effect waits for it and it for none.** *A send and an approval no longer take this row* | Pause, cancel: a plain `UPDATE` (C). Resume: `FOR NO KEY UPDATE` from S08 on, until then `FOR UPDATE` (C). **Erasing, `purge_goal` (S09): `FOR UPDATE`, the only one** (X-08), with a limit; it waits for `process_inbound` of this goal, and that for it. **Erasing one person, `purge_contact_in_goal` (S09): `FOR KEY SHARE`,** which keeps only `purge_goal` out; a pause waits for it as little as for a foreign key. **Only the login app may update this table** | S03, S04 |
| **1a** | **`goal_locks`, one row,** through `effect_lock` | A send: `FOR NO KEY UPDATE` (H-01), because sends of one goal queue at the connector and shared locks would keep the other side out without end (T). **An approval: the same strength** (V-03), with a limit of 5 s on the whole statement. Then they read the goal's state. *Who takes 1 does not need 1a* | After a pause is committed, **in a transaction of its own and nothing else in it:** `FOR UPDATE`, only for the answer "settled" (login app). **With a limit on the whole statement** (`statement_timeout`, 10 s; S07 §7.6), because `lock_timeout` does not end such a wait (T). Limit reached: "not settled", the pause counts all the same. The route that counts what had started passes it only **once, directly after the pause** (X-07, decided by the orchestrator); every later look reads without a lock, because each refresh of a screen would hold up sends and approvals of the goal for a moment. **End of a goal: the same once, before the workflow counts the open sends for the last time** (S07 §7.2), with a limit of 10 s; limit reached: it does not count and tries again | S07 |
| 2 | **Tenant gate, then** `tenant_locks`, one row, through `effect_lock` (until S05's 0006: `tenants`, C) | `share_tenant`: gate, then `FOR SHARE`. **Also the release of a stop** (S07): refused unless the tenant is active, no goal in the same transaction. **Also `process_inbound` and the check of a meeting** (S08, v0.4) | **Suspension: its `UPDATE` on `tenants` sets off a trigger that takes the gate alone, then this row `FOR UPDATE`** (R3, S05 §8.6), also for direct SQL; in the same transaction a new stop if its own is not open any more (S07; no further lock). Second half of a tenant stop: `hold_tenant_gate`, then this row | S04, S07 |
| 3 | **Platform gate, then** `platform_lock`, through `effect_lock` | `share_row`: gate, then `FOR SHARE` | `hold_gate`, then `FOR NO KEY UPDATE`: second half of a platform stop | S07 |
| 4 | **For each user by ID: user gate, then** the row in `user_locks`, through `effect_lock` | `share_row`, one call for each: the maker; for a send also chooser and approver; for an act of a person that person. **One user after the other, sorted** | `hold_gate`, then: second half of the end of a role or a user `FOR NO KEY UPDATE`. *Erasing a name takes nothing here any more* | S09 |
| 4a | **`contacts`, by address hash,** in a transaction without a goal (H-07) | – (an intent only points to its contact; that is a `KEY SHARE`; it fits beside an import, and since v0.8 it waits for a clean-up of this one contact) | Import: sorts its file by hash first. Clean-up of contacts (a function, rule 17): `FOR UPDATE`, **one contact per transaction** (v0.8), no goal in it. **It keeps out an intent that is on its way** (S09 §4.2) | S07, S09 |
| 5 | **The S05 identity lock,** `pg_advisory_xact_lock(5001, h)`, h = hash of the tenant | In `run_tool`, storing companies | – | S05 |
| 6 | `spend_days`, one row | `FOR UPDATE` (C). Never together with 5 | – | S04 |
| 7 | `spend_months`, one row, the same for all tenants | `FOR UPDATE` (C) | – | S04 |
| 8 | Actions, by ID | Exclusive | `block_actions`, `record_receipt`; **second half** of a withdrawal; `purge_contact_in_goal`: this contact's actions in this goal; `purge_goal`: those of the goal | S07, S09 |
| 9 | `connector_locks`, by connector ID | Exclusive | **Second half** of a connector stop | S07 |
| 10 | `destination_gates`, by hash | Exclusive, two gates | **Second half** of an opt-out, a hold, the end of a permission | S07 |
| 11 to 14 | Thread, offer, meeting, booking slot. **Several slots: by calendar and start time,** old and new ones in one order (S08 §8.3) | Exclusive. **Whoever stores something of a contact below a thread locks the thread first: made if it is missing, `FOR NO KEY UPDATE`, then the look at its marks** (X-10). Also the check of a meeting | The same. **`purge_contact_in_goal`: the thread, made if it is missing, `FOR UPDATE`;** then the meetings of the thread, by ID | S08, S09 |
| **15** | **Inbox items, by ID** (`webhook_inbox`) | `process_inbound`: its last statement, only where the state is still `received`; `FOR NO KEY UPDATE` | `purge_contact_in_goal`: items of this contact, **`FOR NO KEY UPDATE`, never `FOR UPDATE`** (X-16; T: with a key that points to the inbox the strong form had 29 deadlocks in about 1,480 rounds, the weak one none). The ingress only inserts and locks none | S08, S09 |

## Who may take which lock

**A proposal for the owner** (Q-244, Q-266, Q-293), in force only with the review of the pull request of each stage. The security reviewer agrees with five conditions, all worked in here; that is no approval. They have confirmed the right of `revenueos_inbound` too. S04 grants the first two lines now (SR-153); approver and sender come with S07, inbound with S08.

| Login | Shared form `pg_advisory_xact_lock_shared(int, int)` | Exclusive form `pg_advisory_xact_lock(int, int)` | Places |
|---|---|---|---|
| Owner of the database (operator commands) | – (no path known that needs it) | **Yes:** 2 suspension, 3 second half of a platform stop | 2, 3; `role_end_locks`; 1, 4a, 8 and 11 to 15 inside the clean-up functions |
| `revenueos_app` | **Yes:** 2, 3, 4 | **Yes:** 5 (S05); 2 and 4 for the **second halves** of a tenant stop and of the end of a role or user | All. 9 and 10 only for second halves |
| `revenueos_approver` (S07) | **Yes:** 2, 3, 4 | – | 1a, 2 to 4, 8, 10; `role_end_locks` |
| `revenueos_sender` (S07) | **Yes:** 2, 3, 4 | – | 1a to 4, 8 to 10 |
| `revenueos_import` (S07) | – | – | 4a |
| `revenueos_ingress` (S08) | – | – | **None in this list** |
| `revenueos_inbound` (S08) | **Yes:** 2 only | – | 1 (only by foreign key), 2, 8, 11 to 15 |
| `revenueos_purge` (S05, S09) | – | – | None of its own; the functions it calls take 1, 8, 11 to 15, or 4a alone (rule 17) |
| `revenueos_auditor` (S09) | – | – | `seal_locks` |
| `revenueos_identity` (S09), agent, relay, monitor | – | – | None in this list |

- **The other 14 functions, above all the session forms: nobody.** A lock of a session would count as held in later transactions, and D1 and D2 would believe it.
- **A login has the shared form exactly when** the catalogue gives it UPDATE on `effect_lock` of a row behind a gate (`tenant_locks`, `platform_lock`, `user_locks`). One entry, two uses; the catalogue test compares them (S04 does it for `tenants`, as long as that row is the lock).
- **UPDATE on one column permits every strength of row lock, also `FOR UPDATE`** (T). Rights cannot grant only the shared one. UPDATE or DELETE on a whole table permits `LOCK TABLE` in every mode (T); a right on a column does not.
- Looking into `pg_locks` needs no right.
- **A grant counts for a function, not for a class.** Whoever has it can take any key, 5001 too. Only the CI check keeps honest code to its own class.

## Rules in words

1. **What was locked is read after the last lock, in a statement of its own,** under `read committed`. A join that locks and reads in one statement returns the old picture (T, S09 probe P3b). **`share_row` refuses every other isolation level before it takes a lock. Whoever locks and then reads without it, in a trigger, a function or a command, does the same.** Under `repeatable read` two acts that exclude each other were both stored (T, a model of the author of S08).
2. **Strengths:** `FOR SHARE` for the effect, `FOR NO KEY UPDATE` for the other side. `FOR UPDATE` on the spend rows (C), **and where somebody waits alone for the end of all effects: places 1a and 2. Nothing points to these rows, so it holds up no foreign key.** *Two more since v0.8, both only for erasing one person: this person's thread (11) and the contact (4a). There holding up the foreign key is the purpose: nothing new of this person may be stored below them meanwhile.*
   - **On `goals` nobody takes `FOR UPDATE` from S08 on, but `purge_goal`** (X-01, X-08). It made an effect and a resume wait for more than 12 s behind incoming items of the same goal (T). `purge_goal` needs it: with the weak lock a person's text stayed after a finished erasure (T). It takes only goals that are over, by an approved order, and may try again. A CI check refuses every other one, with a planted one.
   - **No unique key of `goals` may contain a column that the app changes** (today `(id)` and `(tenant_id, id)`, C). Otherwise a plain `UPDATE` takes the strong lock again.
3. **A foreign key is a hidden lock.** An insert takes `FOR KEY SHARE` on the parent row. That passes `NO KEY UPDATE`, but not `UPDATE`. **Every insert into a table that points to `goals` comes after the goal's lock in the same transaction.** *Named exceptions in S04:* pause and cancel in `goal_requests`, which meet the effect at the `UPDATE` of `goals` with `status` and `row_version`; the making of a goal, whose row is new. *The one exception in S08:* `process_inbound`, which must not rely on an effect having ended (S08 §6.4 names each place). Its claim stays its first statement, because it still excludes `purge_goal` there. **Who has only 1a inserts no row that points to `goals`:** an effect with the goal in hand could wait for the action of a send, and the send for the goal (T: 21 deadlocks in 780 rounds, with `FOR UPDATE`). So S07 proves the goal through `(action_id, goal_id)` in `action_intents` (D0, N7-108). *With the weaker lock the same fault gives none (T: 0 in 546 rounds). The rule stays all the same: S07 is built before S08, and the order shall not hang on one word in the code. A send that locks the goal itself after the action still deadlocks (T: 21 in 546). So with S08's D2b the planted fault of N7-108 is replaced by this one and by a look into the catalogue (S08 N8-83, X-13).* The event tables do not point to `goals` (C), so events may be written without it.
4. **Who took a row shared never changes that row in the same transaction.** Two such transactions would wait for each other inside one place. This concerns approvals. The logins sender, approver and inbound have no right to change or lock goals at all: a send that finds no right blocks the **action**; the goal is blocked by a path that takes it alone (place 1) from the start.
5. **One gate, two orders.** A row lock is not fair: new shared locks overtake somebody who waits for the exclusive one, so a stop could wait without end (T: with 8 to 16 effects at once not within 12 s; `lock_timeout` does not end such a wait). An advisory lock is given in the order of asking. So everybody passes a gate directly before the row: effects shared, the other side alone. **Always the gate first, then its row;** the other way round can deadlock. Where a row that many take has no gate (1a), everybody takes it in a strength that excludes the others: with approvals `FOR SHARE` one wait was not over after 35 minutes (T, 16 in a steady row).
   - **Tenant stop, platform stop, end of a role or user:** *first* the row that says "stop" or "ended" is committed, without waiting for any effect. Every effect that begins later sees it, also if the command is killed now. *Then,* in a transaction of its own, exclusive gate and row lock, only to know that the earlier transactions are over. **The first half of a tenant stop and of the end of a role runs under the login approver, the second under app;** for a platform stop both under the owner.
   - **Suspension:** exclusive gate, then the row in `tenant_locks`, then the change of state, in one transaction; the trigger on `tenants` does it (R3), so no path can forget it. It waits for the running effects, because the statement of the S04 gate (SR-122) rests on that (T: with the trigger no effect across the commit in 30 rounds, without it 30 of 30). If the command is killed while it waits, the suspension is not stored, and it says so when it still can. **From S07 on the command itself presses the tenant stop first** and commits it, so effects end at once and only the state waits; a killed command leaves the stop. That stop stays after the suspension is lifted, until a person releases it, and the command says so.
     - **One known deadlock is accepted.** The command takes the gate and then the tenant's row. A change of the state by hand locks the row first, and the trigger then asks for the gate. If both run at once for one tenant, PostgreSQL ends one of them with 40P01. Nothing is half done: the other one is stored completely. Which one ends depends on timing: the SQL by hand if the command reaches the row about 0.3 s after it, the command after about 2.5 s (T, `s03review/dlprobe/dl.out`, a model on the real migrations 0001 to 0005). No login of a program can cause it, because none may update `tenants`. Whoever gets the error looks at the state and repeats if necessary. See S05 §8.6 no. 3.
     - **A second one is forbidden.** If somebody locks the tenant's row in `tenants` `FOR UPDATE` by hand before changing the state, an effect that holds the gate and inserts a row pointing to that tenant waits for them, and the trigger waits for the effect. PostgreSQL ends one of the two, in 2 of 4 timings the effect. Nothing is half done (T, `s03review/dlprobe/fu.out`). A plain `UPDATE` lets the foreign key pass; there it was not seen (one run). So: *Operators* (runbook): never lock `tenants` `FOR UPDATE` by hand and never change its key. Use the command. *Our own code:* neither the command nor the seed locks `tenants` `FOR UPDATE`, and no unique index on `tenants` contains `status`. Otherwise a plain `UPDATE` of the state would take the same strong lock. No login of a program can cause either of the two; in the second, an effect can only be the one that is ended. S05-SEC-34 (g) tests it.
   - **Every path that takes one of these rows shared must pass the gate.** If half of them forget it, the waiting comes back (T: 1.5 s with 8). So **one function takes gate and row together:** `share_row` in `persistence/advisory_locks.py`, built by S04. No exception any more: a name is erased in `users`, which no effect locks now. **After gate and row the state is read in the parent table (`tenants`, `users`), in a statement of its own, without a lock; so it is with `goal_locks` and `goals`. A missing row in the lock table refuses the effect.** The CI check `tests/ci/check_shared_rows.py` refuses any other place that locks such a row or takes an advisory lock. S07 adds the platform to both, S09 the users.
   - **Triggers take none of these rows and no advisory lock, with two exceptions:** the one on `tenants` (R3, owner's rights) and the one on `protection_settlements` (rule 16, rights of the login app). All others look in `pg_locks` whether this connection holds the gates, and refuse if not (S07: D1, D2; T). The exact comparison stands once, in S07: without the cast of the key to `oid` it fails for about half of all tenants. S09 adds class 5004 for maker, chooser and approver to this condition.
   - **The price:** while somebody waits at a gate, new effects behind it wait too, at the platform gate those of all tenants, at most as long as the longest running transaction (5 s by its limit). They hold their goal meanwhile. No first half of a protective act passes a gate, so none is held up by them.
   - **"The transactions are over" is not "nothing is running".** The call to a provider or a model comes after the commit (H-05).
6. **A transaction for the end of a role or a user takes no goal and no action.** The first half takes only the row of the tenant in `role_end_locks`, and the trigger takes it (rule 13), **only if the end concerns a supervisor or a whole person;** the second half only gate and row of place 4.
7. These stand alone in their transaction: the first half of every protective act (no place at all; the ingress stores its inbox row with it), **each second half (one act, one lock; one exception: the stop that a suspension writes again under its gate, place 2, stands in the suspension's own transaction. That does no harm, because the command has already pressed and committed the tenant stop, and the effects before it are over),** the look at 1a after a pause, erasing the name of a user (no place), the sealer of S09 (row in `seal_locks`), entering a supervisor and closing a connection by the operator (row in `role_end_locks`), sign-in and step-up (no place).
8. **A missing row is a hidden lock too.** An insert waits for another transaction that is inserting the same key. **So the unique keys of a protective table must be such that no other login can write the same key:** a random ID, or a source that a trigger ties to the login (S07, for `suppression_entries`). **For stops (V-01):** the number is `GENERATED ALWAYS AS IDENTITY`, **and** every login gets INSERT only on named columns without it, because the identity alone can be overridden; `pressed_by`, set by the trigger from `session_user`, stands in the unique key. **For the two event tables (V-02):** a restrictive policy for INSERT names pairs of event and kind of thing for each login, `ELSE false`. Otherwise approver, sender or inbound could take the key of the goal's next event and hold up a pause, or make it fail for good (T). Whoever adds a login or an event extends the policy (S07 §4.4, S08 §5.2). So gates are handled **one after the other in the order of their hash: make it if missing, lock it, then the next one.** Making all and then locking all could deadlock with a path that goes gate by gate (thought, not tried). Spend rows are made at their place.
9. The clean-up of S09 (through functions, rule 17) takes one goal (1) and then what belongs to it, downwards. One goal per transaction. **Its lock alone does not keep new rows of the goal away after the erasing.** What does: the goal is over, and every effect reads its state after the lock and refuses; `process_inbound` looks after its claim whether the goal was erased (S08 §6.4); and `purge_goal` looks under the lock for content that its order does not name (S09 §4.2). **Erasing one person** (`purge_contact_in_goal`, X-10; one goal and one contact per transaction): 1 `FOR KEY SHARE` → 8, by ID → 11, the thread, `FOR UPDATE` → 13, by ID → 15, by ID, `FOR NO KEY UPDATE`. It takes no gate, no 1a and no contact. **The thread, not the goal, excludes the replies of this person.** After all goals the contact alone (4a). An intent and a new thread take `KEY SHARE` on their contact through a foreign key, at any point after 1. That cannot cross with 4a, because the clean-up holds exactly one contact and nothing else. With two contacts in one transaction it could: an effect may store intents for two people. If a later version ever deletes the goal's row, the `DELETE` takes the strong lock by itself. The name of a user is erased alone, never with a goal of this person.
10. Who does not know a later row yet reads it without a lock, locks in order, and compares again. Example: the approver of an action is read before place 4 and compared after place 8.
11. A trigger may take again a lock that the transaction already has. It may be the **first** to take it only on the other side, as the fourth column names it. **One exception, D1 of S07:** after the look at the gates it takes the row at 1a `FOR NO KEY UPDATE NOWAIT`. That goes upwards in the list, but it never waits: if somebody else holds the row, the send is refused. If the guard already holds it, it costs nothing (T, when it was still the goal itself: without this 106 of 300 dispatches that went around the guard were stored after a pause, with it none).
12. **Advisory locks have classes.** All stand in `persistence/advisory_locks.py`; a CI check allows them only there and each class once (S04, SR-153).

| Class | For | Calls | Key |
|---|---|---|---|
| 5001 | Identity step (S05) | – | Tenant |
| **5002** | Tenant gate (S04, SR-153): `TENANT`, a `SharedRow` | `share_tenant`, `hold_tenant_gate` | `lock_key`: first 4 bytes of SHA-256 over the 16 bytes of the ID, signed, highest byte first |
| **5003** | Platform gate (S07): one more `SharedRow` | `share_row`, `hold_gate` | 0 |
| **5004** | User gate (S09): one more `SharedRow` | `share_row`, `hold_gate` | `lock_key` of the user ID |

**5009 and 5010 are not used any more** and stay free. Sealer and ends of roles take rows (rule 13), because their logins may take no exclusive advisory lock.

13. **A row that is not in this list** is either locked by one path only, or it gets a place here before the code is written. Two such rows, each in a table of its own with one row per tenant and one column that can hold only one value, taken `FOR NO KEY UPDATE`:

| Table | Who takes it | For |
|---|---|---|
| `role_end_locks` (S09a) | The trigger of `user_role_ends` (only for a role `supervisor`), of `user_ends` and of a role without giver; the operator commands "enter a supervisor" and "close a connection" | Counting supervisors (T: 200 rounds, one left every time) |
| `seal_locks` (S09b) | The command `revenueos-audit` | One sealer per tenant (not tried) |

**Never use the row in `tenant_locks` for this:** effects hold it shared, and an end of a role would wait for them. No transaction takes both rows, and none takes one of them together with a place of the list.

14. **Four logins and the owner may take an advisory lock** (table above). One of them, taken over, could still hold a gate or a lock row and so stop effects, and hold up second halves and a suspension, for one tenant or for all. **Time limits do not prevent it:** such a login can switch its own limits off (tried by the security reviewer). Nothing wrong is written. What limits the harm:
    - **Every protective act is committed first and counts at once** (rule 16). The one exception is the end of a supervisor or of a whole person, which the login approver can hold up (rule 13).
    - The command that waits names who is in the way (process, login, since when), and an operator ends that session. No program ends one; whether a watchdog should is a question for the owner (Q-316, S07).
    - From S07 on a suspension presses the tenant stop first (rule 5).
    - The monitor reports a gate that is held for more than 10 seconds (U).

15. **R1: no program may hold up a protective act through a foreign key.** No login of a program has UPDATE, DELETE, TRUNCATE or MAINTAIN, on the table or on one column, on a table to which a protective table points. *Why:* whoever may update a row can lock it `FOR UPDATE`, and then no row that points to it can be inserted (T: an opt-out waited for a lock on `tenants`).
    - *Protective tables:* suppressions, holds, stops, ends of permissions, withdrawals, ends of roles and persons, settlements, the inbox that carries an opt-out, and the event and audit tables.
    - No program login has one of the four rights on any whole table either (S05 §8.6).
    - That is why the locks stand in `tenant_locks`, `goal_locks`, `user_locks` and `connector_locks`: tables without a foreign key in either direction, whose row is made together with the parent. Gates of addresses are found by hash only.
    - A CI check compares it with the live catalogue (S05).
16. **R2: every protective act has two halves.** Opt-out, hold, end of a permission, stop, withdrawal, end of a role.
    - *First half:* the row of the act, committed without any lock of this list. It counts at once for every effect that looks after it. An effect that looked before may still commit: "had already started".
    - *Second half:* a row in `protection_settlements` (`settle_act`, S07 D6), only by the login app, which may write none of S07's acts; one act per transaction. Its trigger takes the place of the act (2, 4, 8, 9 or 10; for a tenant and a user the gate first) and sets the time after it. An activity repeats it until it is there, also for a suspended tenant. After 30 seconds the monitor reports `protection_held_up` with the holder. A platform stop is settled by the owner's command.
    - Only after it may anybody say that nothing starts any more.
    - **A pause** is not one of these acts. Its first half is the `UPDATE` on `goals`, and only the login app can hold it up: no other login may lock `goals`, and a foreign key does not hold up a plain `UPDATE`. **That is true only with the policy of the event tables (rule 8),** because a pause also writes the goal's next event. The look at 1a afterwards serves only the answer on the screen and leaves no row.
17. **The clean-up login has no right on any table** (SR-155). It calls functions of the owner, which check for themselves what is due, and take 1 and then what is below it, or 4a alone. **They look first without a lock and refuse with an error, then lock, then look again** (V-08): a function that locked first and found nothing to do left the goal locked for its caller (T). With DELETE on a whole table it could lock that table against everybody (T). **The limit on the whole statement is set by the command before the call** (X-12); inside the function it would come too late.

## Who can hold up which protective act

**The table as the reviewer tried it** (`s10/REVIEW_S10.md` §8.3, T, on a model with V-01 and V-02 corrected). Each login in turn took every lock it could get, in the strongest form, left inserts open under every key that others need, and never ended. It replaces the table of v0.5; four cells of that one were wrong (V-09).

| Act | First half (stored, counts at once) held up by | Completion ("settled") held up by | What bounds it |
|---|---|---|---|
| Opt-out, by a person or a webhook | None | app, approver, sender | Later sends count it at once; `protection_held_up` after 30 s; an operator ends the holder |
| Hold; end of a permission | None * | app, approver, sender | The same |
| Tenant stop | None | **app, approver, sender, inbound** | The same |
| Connector stop, by a person or by code | None | app, sender | The same |
| Platform stop | None | **app, approver, sender, inbound** | The same; exhausted connections were not tried |
| Withdrawal | None * | app, approver, sender, inbound, **and the clean-up login,** which can hold the actions of one contact (X-21, T; S09 §4.2) | The same |
| Pause, cancel | **app**; **the clean-up login in a roundabout way,** see note 5 | **app, approver, sender** | 503 after 5 s; the tenant stop as the way out. The completion leaves no row (rule 16) |
| Suspension | Its stop: none | The state: app, approver, sender, inbound | The stop already holds; the command names the holder after 10 s |
| End of a role that is not `supervisor` | None * | app, approver, sender, **inbound** | As opt-out |
| End of a supervisor or of a whole person | **approver** (`role_end_locks`) | app, approver, sender, inbound | A clear message after 5 s, nothing stored; the tenant stop as the way out |

\* Only a second session of the *same* login that leaves the same row open. Whoever has that login could also simply not write.

1. **The first column needs V-01 and V-02** (rule 8). Without them approver and ingress held up every stop, and approver, sender and inbound a pause (T).
2. **Why inbound stands at the platform and at the user,** although it takes only place 2: the right to the lock function counts for every class (rule 14).
3. **No wait that a login sets itself is a limit,** because a login that was taken over can switch its limits off. The limit is always the operator. No login of a program gets `pg_signal_backend`; whether a watchdog should is Q-316, the owner's.
4. *Read, not measured,* are only two things: a second session of the approver at its own acts, and app at the completion of a pause. At the completion for a supervisor or a person all four logins are measured (X-03).
5. **An effect that holds the goal waits at most 1 second** at an action (8), a thread (11) and for the foreign key to a contact (4a); then it rolls back and tries again (X-18; S09 §4.2). *Why:* the clean-up login may hold the actions, the thread and the row of one contact for an approved order. It holds no goal against a pause, but an effect that waits for it does. A pause came after 4.60 s behind one effect with a limit of 5 s, after 9.60 s behind three, after 1.61 s and in a second run 2.62 s behind three with a limit of 1 s (T; the pause itself was allowed 30 s). So up to one limit for each effect that waits. S07 builds it for the actions and the key to the contact, S08 for the thread, S09b tests it (X-23). **With its own limit of 5 s the pause then answers 503 instead** (R).

## What followed for the designs

| Design | State |
|---|---|
| S04 | Builds the tenant gate now (SR-153), on the row in `tenants` |
| **S05 v0.4.8** (0006) | §8.6: `tenant_locks`, the trigger on `tenants` (R3), the first clean-up function, the CI check for R1; the two deadlocks of rule 5 in the runbook and in its tests |
| **S07 v0.2.12** | `goal_locks`, `connector_locks`, `protection_settlements` and D6, `source` tied to the login; the import makes no gates and locks none. Approvals take 1a as a send does; limits on the whole statement; named columns for stops; the policy for events. *From before:* points to this list. D1 takes place 1a without waiting; the suspension presses the tenant stop; the second half of a tenant stop runs under app; a release needs an active tenant. Tenant and platform with `share_row`; D1 and D2 refuse without the gates; the import sorts contacts. Its text says "queue lock" for what is called gate at places 2 to 4 here, because "gate" there means the row of an address |
| S08 v0.16 | The ingress takes no place at all. The inbound worker: `inbound_claims` (1, by foreign key), look whether the goal was erased, tenant, actions, the thread and the look at its marks, then its other rows, last the inbox item. The check of a meeting: a claim of its own (1, by foreign key), look, tenant, thread, meeting. Several slots in one order. Its pairs of events. **Changes three statements of S04's code to the weaker lock (D2b),** with its own proof |
| S09 v0.18 | `user_locks`; the second half of the end of a role as a settlement; the lock for counting supervisors only where it is needed; clean-up through functions that look, lock and look again; `purge_goal` keeps `FOR UPDATE`; `purge_contact_in_goal` for one person; contacts one by one and without a goal |

## What is proven, and what is not

**Run as a whole by the reviewer (`REVIEW3.md` §4), on models, before these last changes:** 42 paths, every pair of them, 116,090 rounds and 950 random mixtures: **no deadlock.** With gates for tenant, platform and users: 25,620 rounds for the pairs of a waiting side and an effect, 800 mixtures, no deadlock; suspension, platform stop and end of a role waited at most 0.04 s, also with 16 effects at once. The send with `FOR NO KEY UPDATE` on the goal: a pause took 0.05 to 0.25 s. The same tool found the faults that were planted.

**Once more after the changes of v0.2 (`REVIEW3.md` §6), on models:** send with `FOR NO KEY UPDATE`, gate and row user by user, import, clean-up of contacts, moved slots, erasing a name, second half of the end of a role, each against every path and each other: 255 pairs, 73,816 rounds, **no deadlock**. Mixtures of 12 paths: 400 rounds, 4,800 transactions, no deadlock, no timeout, longest 0.23 s. One by one:

| What | Result |
|---|---|
| Place 4a, 200 rounds each | No deadlock; unsorted 157 and 161 |
| Several slots, 300 rounds | No deadlock, both times right; the control had 294. In 17 rounds both meetings ended without a slot (S08 §8.3) |
| Look into `pg_locks` | Right with none, one, a foreign and a rolled-back gate, and with gates of another connection. 0.5 ms; 3 ms with 5,000 other locks |
| Stop against a direct insert, 300 rounds | No row after "settled" |
| D1 with the goal `NOWAIT`, 300 rounds | No row after the pause |
| Second half of a tenant stop under app, 300 rounds | Nothing after "settled" |
| The rights above, with separate logins | Each could do exactly that |
| Row lock for the ends of roles, 200 rounds | One supervisor left every time |

These runs used one database login, but for the rights, the look into `pg_locks`, the stop and the policy of sessions.

**Not proven:**

- the real code, the real rights and row policies of the logins, Temporal, more than one worker process;
- the row of the sealer; the second half of the end of a role under app;
- the release of a stop with the tenant gate, and the suspension that writes a stop under its gate: tried as a pair, 300 rounds (T), not with the other paths;
- **the whole list: waiting without end (part A).** *Part C has run since* (`s10/REVIEW_S10.md` §28, T): mixtures of 8, 16 and 32 over all 57 paths, and 255 pairs with every step on both sides (153, 66 and 36), 113,471 rounds: no deadlock, no wait up to the limit. With the planted fault 51 and 383 deadlocks, so both forms can see one. **It is a model, and a mixture is chance: it does not go through every order of three paths.** *The clean run of all 1,653 pairs has been made since* (`s10/REVIEW_S10.md` §26, T): 57 paths, 45,638 rounds, no deadlock, no wait up to the limit of 3 s; a planted fault gave 45 deadlocks. 275 pairs again with the key of X-61 and the look of X-70 (§27 there): none. **It is a model, and always two paths at once.** The run before it was stopped at pair 1,303 and counts for nothing; **Of it, part D has run** (`s10/REVIEW_S10.md` §14.2): the policy for events in its exact text (5,928 inserts, as the table says), who can hold up which act for 10 logins and 15 acts, the races of a reply with the erasing, protective acts against a send 200 rounds each, and the planted faults, which all showed. Not in it: `purge_goal` held open by the clean-up login;
- **the weaker lock at place 1:** tried by the reviewer only in short single runs on a model (`s10/REVIEW_S10.md` §9.2, §11): against 4 and 8 items of one goal without a gap, effect and resume waited at most 0.01 s, a pause 0.00 s; before, more than 12 s. The race of a reply with `purge_goal` ran once for each cell, and once more in part D. The clean run repeats the rest. Not tried: the real code and its tests;
- **the way for one person** (v0.8, v0.9): in the model since `s10/REVIEW_S10.md` §13. 222 pairs with `purge_contact_in_goal`, the clean-up of a contact, a draft for two contacts and a refused draft: 8,124 rounds, short form, no deadlock. In the form of v0.9 again: 66 pairs, 5,255 rounds, no deadlock. Planted, two contacts in one transaction: 7 deadlocks in 820. **That is no part of the clean run.** Not in it: orders, the parts `texts` and `meeting`, the wait for a meeting, real rights;
- approvals at 1a `FOR NO KEY UPDATE` alone on a quiet machine;
- **what was new in v0.5.** Tried alone, on small models (T, `s03review/tlprobe/probe.out`): a lock on a parent holds up the insert, a lock row without a foreign key does not; the first half while a sender holds the gate; the trigger of R3; the rights to `LOCK TABLE`. Since then the reviewer has tried more (table below). *Still open:* `process_inbound`, the settlements of all kinds and the suspension through its trigger at every pair of points; the clean-up functions beside effects;
- all of this once more with every change of this version together. The tests of S07 and S09 must run all paths at once with a barrier at each place. A deadlock in them is a failure, also if a repeat hides it. **The only exception is the first pair of rule 5, the suspension command against SQL by hand.** The second deadlock may appear only in its own test, S05-SEC-34 (g). Any other is a failure.

**Tried on v0.5 by the reviewer (`s10/REVIEW_S10.md` §8.4), on a model of the whole list: 54 paths, each alone without an error.**

| What | Rounds | Result |
|---|---|---|
| An effect that wants an action ↔ a send at 1a, at every pair of points | 10,230 | No deadlock |
| Two meetings that change places with released slots; with a cancellation | 2,028 | No deadlock |
| Pause, opt-out, hold, tenant stop, connector stop, withdrawal, suspension ↔ a send | 200 each | No send was checked after "settled", none was missing |
| Planted: a dispatch with a foreign key to `goals` | 780 | **Deadlock,** 21 times. So rule 3 and S07's way over `action_intents` are needed, as long as goals are locked `FOR UPDATE` |
| Planted: old slots first instead of one order | 48 | **Deadlock,** twice. So the order of 11 to 14 is needed |

## What changed from v0.2 to v0.3

| Source (`REVIEW3.md`) | Change | Where |
|---|---|---|
| §6.4 | D1 takes the goal, `NOWAIT` | Rule 11 |
| §6.5, condition 1 | Owner: exclusive form only | Table of rights |
| Condition 2 | Limits of time do not help; what does | Rules 5, 14 |
| Condition 3, and 5009 | Rows in tables of their own; the two classes are gone | Rules 6, 7, 12, 13 |
| Condition 4 | Inbound without shared form and without a right on `users`; one rule for all | Table of rights |
| Condition 5 | Second halves under app; a grant counts for every class | Table of rights, rule 5 |
| §6.5, erasing a name | Without a gate, only after the end of the person | Place 4, rule 5 |
| Author of S07 (not reviewed) | Release of a stop passes the tenant gate; suspension writes its stop again if it was released | Place 2 |

The reviewer has read v0.3: it holds (`s10/REVIEW_S10.md` §5), also the two lines of the author of S07 at place 2 (T, 300 rounds).

**v0.4:** one more shared path at place 2 and one more login with the shared form (S08 §5.2, §9). Condition 4 stays for `users`; for `tenants` there is a path now, so the rule "shared form exactly when …" gives this login the form. **Not reviewed, not run; to be confirmed by the security reviewer.**

## What changed from v0.4 to v0.5

| Source | Change | Where |
|---|---|---|
| SR-154, way A | Lock rows in tables of their own; the state is read in the parent afterwards | Places 2, 4, 9, rule 5 |
| R1 | No right on parents of protective tables | Rule 15 |
| R2 | Two halves for every protective act; ingress and import lose their places at 9 and 10 | Places 8 to 10, rules 7, 16, table of rights |
| R3 | A trigger takes gate and row for a suspension | Place 2, rule 5 |
| SR-155 | Clean-up only through functions | Rule 17 |
| Author of S07 | `goal_locks`, so that only app can hold up a pause; the end of a goal passes it once; unique keys as a hidden lock | Place 1a, rules 8, 11 |
| Author of S08 and S09 | No row that points to `goals` without place 1; inbound with a foreign key instead of a lock right; ends of roles that need no lock | Rules 3, 6, 13, place 1 |

**What the next run should try first,** because I trust it least: (1) an effect with the goal in hand against a send at 1a, both at one action; (2) `process_inbound` against a pause, a resume and an effect; (3) the settlement of each kind against dispatch, approval and `block_actions`; (4) many open settlements for one address; (5) the suspension through its trigger against all shared paths; (6) two meetings that change places, with released slots.

## What changed from v0.5 to v0.6

| Source (`s10/REVIEW_S10.md` §8, and the orchestrator) | Change | Where |
|---|---|---|
| V-01, V-02 | Keys of stops and events | Rules 8, 16 |
| V-03 | Approvals take 1a like a send; a limit on the whole statement for the second half | Place 1a, rule 5 |
| V-04 | One item of a goal at a time. **The form, a row for each goal, is the choice of the author of S08;** the review also named a gate. *Gone again in v0.7* | Place 0 (new) |
| V-08 | Look, lock, look again | Rule 17 |
| V-09 | The table as it was tried, instead of the older one and its notes | "Who can hold up" |
| Security reviewer, orchestrator | One accepted deadlock, one forbidden; which tests may see them | Rule 5, "Not proven" |
| Author of S07 | Isolation level; `FOR UPDATE` at 1a and 2; the stop that a suspension writes again | Rules 1, 2, 7 |
| §8.4 | What ran, and what did not | "What is proven" |

## What changed from v0.6 to v0.7

| Source (`s10/REVIEW_S10.md` §9 to §11) | Change | Where |
|---|---|---|
| X-01; decided by the orchestrator, open to the owner's objection | Goals are locked `FOR NO KEY UPDATE`; place 0 is gone. The lane is the way back, in S08's appendix H | Place 1, rules 2 to 4, table of rights |
| **X-08** | `purge_goal` keeps `FOR UPDATE`, as the only one; what keeps rows away after the erasing | Place 1, rules 2, 3, 9 |
| Author of S04's code, by reading | Unique keys of `goals`; order of inserts with its exceptions; CI check | Rules 2, 3 |
| X-03 | Note 4 names only the two things that were not measured | "Who can hold up" |
| X-07 | The route passes 1a once | Place 1a |

## What changed from v0.7 to v0.8

| Source (`s10/REVIEW_S10.md` §12, and the orchestrator) | Change | Where |
|---|---|---|
| **X-10** erasing one person | `purge_contact_in_goal`: its places and their order; the thread is locked before anything of a contact is stored below it; contacts `FOR UPDATE` at 4a, one per transaction. *The reviewer's proposal had the goal `FOR UPDATE`; here only `KEY SHARE`, so that a running goal can be paused* | Places 1, 4a, 8, 11 to 15, rules 9, 17 |
| **X-09** | The check of a meeting begins with a claim, as `process_inbound` | Place 1, 11 to 14 |
| X-11, X-12, X-13 | Keys not `DEFERRABLE`; who sets the limit; what replaces the fault of N7-108 | Place 1, rules 3, 17 |
| *Author, while writing* | The inbox item is now locked by two paths, so it gets a place (rule 13) | Place 15 |

## What changed from v0.8 to v0.9

| Source (`s10/REVIEW_S10.md` §13) | Change | Where |
|---|---|---|
| Goal `FOR KEY SHARE` for one person | Confirmed; the paths are in the model now | "Not proven" |
| **X-16** | Strength at place 15 | Place 15, rule 9 |
| **X-18** | At most 1 second for an effect that holds the goal; what a pause then answers | Note 5 under "Who can hold up" |
| §13.6 | The clean run is 1,653 pairs | "Not proven" |

## What changed from v0.9 to v0.10

| Source (`s10/REVIEW_S10.md` §14) | Change | Where |
|---|---|---|
| **X-21** | The clean-up login at the completion of a withdrawal | "Who can hold up" |
| X-22, X-23 | One limit for each waiting effect; who builds it | Note 5 |
| §14.2, part D | What has run now | "Not proven" |
| New versions | S07 v0.2.10, S08 v0.8, S09 v0.10 | "What followed for the designs" |

## What changed from v0.10 to v0.11

Only pointers: S07 v0.2.11, S08 v0.10 and S09 v0.12 in "What followed for the designs". **No place and no strength is changed;** `s10/REVIEW_S10.md` §19.1 says the same of S08 v0.9 and S09 v0.11. In S08 v0.10 the function on `meeting_closures` locks the meeting (place 13) as before, but with the rights of the owner: the same row, the same place, the same strength.

## What changed from v0.11 to v0.12

Only pointers: S07 v0.2.12, S08 v0.11 and S09 v0.13 in "What followed for the designs". **No place and no strength is changed.** The two functions that are new there take no lock of ours: the one that makes the rows of `role_end_locks` and `seal_locks` inserts for a new tenant, as S05 does for `tenant_locks`; the one that sets `waits_from` only reads. S07 v0.2.12 says who writes the rows in `goal_locks` and `connector_locks`; that changes no place here either.

## What changed from v0.12 to v0.13

Only pointers: S08 v0.12 and S09 v0.14 in "What followed for the designs". **No place and no strength is changed.** S08 v0.12 has one more unique key, over the thread of a meeting (X-61). Two inserts could meet at it; but whoever makes a meeting or changes its state holds the thread (place 11) first, so they already wait there, in the same order as before.

## What changed from v0.13 to v0.14

Only pointers: S08 v0.13 and S09 v0.15 in "What followed for the designs". **No place and no strength is changed.** The new look of S08 before a booking (X-66) is a plain read under the lock on the goal (place 1) that the booking has anyway. *(Corrected in v0.15.)*

## What changed from v0.14 to v0.15

- **The look of S08 before a booking (X-70) comes in the statement after the lock on the thread (place 11),** which the booking takes anyway; the lock on the goal is not enough, because the inbound worker does not take it (`s10/REVIEW_S10.md` §27, T). **No place and no strength is changed.**
- Part B of the clean run is done (§26 there). "Nothing may rest on this order" stays until A and C have run.
- S08 v0.14 and S09 v0.16 in "What followed for the designs". What they add takes no lock of ours: the late run stores by the way of the ingress, and the look at `sign_in_holds` only reads.

## What changed from v0.15 to v0.16

- Part C of the clean run is done (§28 there). "Nothing may rest on this order" and the mark W stay until A has run.
- **S10 v0.16 carries out stops, suspensions and ends of roles from a list that is found after a restore, while the programs are running (F10-9).** Each takes the gates and places of the normal act, in the same order; only the login is another one, the migration login. **No place and no strength is changed.** *My reading, not tried:* the paths of the model are those of the normal acts.
- S08 v0.15 and S09 v0.17 in "What followed for the designs". The look-up of the connector and the look at `sign_in_holds` only read.

## What changed from v0.16 to v0.17

- **An end of a role or a person from a list that is found late, and a hold of a sign-in, also end the open sessions of this person, in the same transaction: the sessions are locked after the end itself, in the order of their ID** (`s10/REVIEW_S10.md` §30). No place and no strength is changed.
- The reviewer tried these acts beside the 57 paths: 300 pairs, 6,821 rounds, no deadlock, no time limit (§30 there, T). So "not tried" in the section above is answered for them. *Still not tried:* the note in `journal_entries` and the tables of the webhook keys.
- The mark W and "nothing may rest on this order" stay until part A has run.
