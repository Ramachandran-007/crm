# Revenue OS: one lock list for S04 to S09 (draft v0.5)

- **Date:** 2026-12-31. **Status:** a proposal of the author of S08 and S09. The author of S07 has compared the 14 places with S05 and S07: they fit. That author's points on the rules are worked in, and the final rule 8 is theirs. **Changed after the run of the whole list** (`REVIEW3.md`): gates at places 2 to 4, place 4a, place 1 for a send, rule 5. **v0.3** (`REVIEW3.md` §6): who may take which lock, 5009 and 5010 as rows, rules 5, 6, 7, 11, 12 and 14, "what is proven"; table at the end. **v0.4:** `process_inbound` and the check of a meeting pass the tenant gate (ruling on D-54); so the inbound login gets the shared form. The form and the names are those that S04 is building (SR-153, draft in `scratchpad/sr153`, not merged). Agreed with the author of S07 up to v0.3. **v0.5** (SR-154, SR-155): the locks at places 2, 4 and 9 stand in tables of their own; protective acts wait for nobody; new place 1a; rules 15 to 17; the table "who can hold up which protective act". The reviewer said yes to v0.4 (`s10/REVIEW_S10.md` §7); **v0.5 is not reviewed and not run.** That there is one single list is a decision of the orchestrator, open to the owner's objection; its content is a proposal of the two authors.
- **This is the only list.** The designs of S04 to S09 shall point to it. In the repository it becomes a row in an ADR, made by the first of these stages that is built. Proposal: S07, package E0, as a row of ADR-016.
- (C) read in the code at `4007ba7`; (S5) to (S9) drafts; (T) tried by a reviewer on models; (U) not tried.

## The list

A transaction takes locks only downwards. It may leave out places. Several rows at one place: in the order given.

| No. | What | How an effect takes it | How the other side takes it | Since |
|---|---|---|---|---|
| 1 | `goals`, one row. **Never two goals in one transaction** | `FOR UPDATE` in `lock_goal_for_effect` and `usage` (C). `process_inbound`: **`FOR KEY SHARE`, through the foreign key of its first row, `inbound_claims`** (S08; no right on `goals`). *A send and an approval no longer take this row* | Pause, cancel: a plain `UPDATE` (C). Resume: `FOR UPDATE` (C). **Only the login app may update this table** | S03, S04 |
| **1a** | **`goal_locks`, one row,** through `effect_lock` | A send: `FOR NO KEY UPDATE` (H-01), because sends of one goal queue at the connector and shared locks would keep the other side out without end (T). An approval: `FOR SHARE`. Then they read the goal's state. *Who takes 1 does not need 1a* | After a pause is committed, **in a transaction of its own and nothing else in it:** `FOR UPDATE`, only for the answer "settled" (login app). **End of a goal: the same once, before the workflow counts the open sends for the last time** (S07 §7.2) | S07 |
| 2 | **Tenant gate, then** `tenant_locks`, one row, through `effect_lock` (until S05's 0006: `tenants`, C) | `share_tenant`: gate, then `FOR SHARE`. **Also the release of a stop** (S07): refused unless the tenant is active, no goal in the same transaction. **Also `process_inbound` and the check of a meeting** (S08, v0.4) | **Suspension: its `UPDATE` on `tenants` sets off a trigger that takes the gate alone, then this row `FOR UPDATE`** (R3, S05 §8.6), also for direct SQL; in the same transaction a new stop if its own is not open any more (S07; no further lock). Second half of a tenant stop: `hold_tenant_gate`, then this row | S04, S07 |
| 3 | **Platform gate, then** `platform_lock`, through `effect_lock` | `share_row`: gate, then `FOR SHARE` | `hold_gate`, then `FOR NO KEY UPDATE`: second half of a platform stop | S07 |
| 4 | **For each user by ID: user gate, then** the row in `user_locks`, through `effect_lock` | `share_row`, one call for each: the maker; for a send also chooser and approver; for an act of a person that person. **One user after the other, sorted** | `hold_gate`, then: second half of the end of a role or a user `FOR NO KEY UPDATE`. *Erasing a name takes nothing here any more* | S09 |
| 4a | **`contacts`, by address hash,** in a transaction without a goal (H-07) | – (an intent only points to its contact; that is a `KEY SHARE`, which fits beside a clean-up) | Import: sorts its file by hash first. Clean-up of contacts (a function, rule 17): sorted by hash, no goal in the same transaction | S07, S09 |
| 5 | **The S05 identity lock,** `pg_advisory_xact_lock(5001, h)`, h = hash of the tenant | In `run_tool`, storing companies | – | S05 |
| 6 | `spend_days`, one row | `FOR UPDATE` (C). Never together with 5 | – | S04 |
| 7 | `spend_months`, one row, the same for all tenants | `FOR UPDATE` (C) | – | S04 |
| 8 | Actions, by ID | Exclusive | `block_actions`, `record_receipt`; **second half** of a withdrawal | S07 |
| 9 | `connector_locks`, by connector ID | Exclusive | **Second half** of a connector stop | S07 |
| 10 | `destination_gates`, by hash | Exclusive, two gates | **Second half** of an opt-out, a hold, the end of a permission | S07 |
| 11 to 14 | Thread, offer, meeting, booking slot. **Several slots: by calendar and start time,** old and new ones in one order (S08 §8.3) | Exclusive | The same | S08 |

## Who may take which lock

**A proposal for the owner** (Q-244, Q-266, Q-293), in force only with the review of the pull request of each stage. The security reviewer agrees with five conditions, all worked in here; that is no approval. They have confirmed the right of `revenueos_inbound` too. S04 grants the first two lines now (SR-153); approver and sender come with S07, inbound with S08.

| Login | Shared form `pg_advisory_xact_lock_shared(int, int)` | Exclusive form `pg_advisory_xact_lock(int, int)` | Places |
|---|---|---|---|
| Owner of the database (operator commands) | – (no path known that needs it) | **Yes:** 2 suspension, 3 second half of a platform stop | 2, 3; `role_end_locks`; 1 and 4a inside the clean-up functions |
| `revenueos_app` | **Yes:** 2, 3, 4 | **Yes:** 5 (S05); 2 and 4 for the **second halves** of a tenant stop and of the end of a role or user | All. 9 and 10 only for second halves |
| `revenueos_approver` (S07) | **Yes:** 2, 3, 4 | – | 1a, 2 to 4, 8, 10; `role_end_locks` |
| `revenueos_sender` (S07) | **Yes:** 2, 3, 4 | – | 1a to 4, 8 to 10 |
| `revenueos_import` (S07) | – | – | 4a |
| `revenueos_ingress` (S08) | – | – | **None in this list** |
| `revenueos_inbound` (S08) | **Yes:** 2 only | – | 1 (only by foreign key), 2, 8, 11 to 14 |
| `revenueos_purge` (S05, S09) | – | – | None of its own; the functions it calls take 1 or 4a (rule 17) |
| `revenueos_auditor` (S09) | – | – | `seal_locks` |
| `revenueos_identity` (S09), agent, relay, monitor | – | – | None in this list |

- **The other 14 functions, above all the session forms: nobody.** A lock of a session would count as held in later transactions, and D1 and D2 would believe it.
- **A login has the shared form exactly when** the catalogue gives it UPDATE on `effect_lock` of a row behind a gate (`tenant_locks`, `platform_lock`, `user_locks`). One entry, two uses; the catalogue test compares them (S04 does it for `tenants`, as long as that row is the lock).
- **UPDATE on one column permits every strength of row lock, also `FOR UPDATE`** (T). Rights cannot grant only the shared one. UPDATE or DELETE on a whole table permits `LOCK TABLE` in every mode (T); a right on a column does not.
- Looking into `pg_locks` needs no right.
- **A grant counts for a function, not for a class.** Whoever has it can take any key, 5001 too. Only the CI check keeps honest code to its own class.

## Rules in words

1. **What was locked is read after the last lock, in a statement of its own,** under `read committed`. A join that locks and reads in one statement returns the old picture (T, S09 probe P3b).
2. **Strengths:** `FOR SHARE` for the effect, `FOR NO KEY UPDATE` for the other side. `FOR UPDATE` only where the code has it today (goals, spend rows).
3. **A foreign key is a hidden lock.** An insert takes `FOR KEY SHARE` on the parent row. That passes `NO KEY UPDATE`, but not `UPDATE`. Goals are locked `FOR UPDATE`, so whoever inserts a row that points to a goal needs that goal from place 1 on: the row itself or, as `process_inbound`, a first statement that inserts such a row. **Who has only 1a inserts no row that points to `goals`:** an effect with the goal in hand could wait for the action of a send, and the send for the goal (thought, not tried). So S07 proves the goal through `(action_id, goal_id)` in `action_intents` (D0, N7-108). The event tables do not point to `goals` (C), so events may be written without it.
4. **Who took a row shared never changes that row in the same transaction.** Two such transactions would wait for each other inside one place. This concerns approvals. The logins sender, approver and inbound have no right to change or lock goals at all: a send that finds no right blocks the **action**; the goal is blocked by a path that takes it `FOR UPDATE` from the start.
5. **One gate, two orders.** A row lock is not fair: new shared locks overtake somebody who waits for the exclusive one, so a stop could wait without end (T: with 8 to 16 effects at once not within 12 s; `lock_timeout` does not end such a wait). An advisory lock is given in the order of asking. So everybody passes a gate directly before the row: effects shared, the other side alone. **Always the gate first, then its row;** the other way round can deadlock.
   - **Tenant stop, platform stop, end of a role or user:** *first* the row that says "stop" or "ended" is committed, without waiting for any effect. Every effect that begins later sees it, also if the command is killed now. *Then,* in a transaction of its own, exclusive gate and row lock, only to know that the earlier transactions are over. **The first half of a tenant stop and of the end of a role runs under the login approver, the second under app;** for a platform stop both under the owner.
   - **Suspension:** exclusive gate, then the row in `tenant_locks`, then the change of state, in one transaction; the trigger on `tenants` does it (R3), so no path can forget it. It waits for the running effects, because the statement of the S04 gate (SR-122) rests on that (T: with the trigger no effect across the commit in 30 rounds, without it 30 of 30). If the command is killed while it waits, the suspension is not stored, and it says so when it still can. **From S07 on the command itself presses the tenant stop first** and commits it, so effects end at once and only the state waits; a killed command leaves the stop. That stop stays after the suspension is lifted, until a person releases it, and the command says so.
   - **Every path that takes one of these rows shared must pass the gate.** If half of them forget it, the waiting comes back (T: 1.5 s with 8). So **one function takes gate and row together:** `share_row` in `persistence/advisory_locks.py`, built by S04. No exception any more: a name is erased in `users`, which no effect locks now. **After gate and row the state is read in the parent table (`tenants`, `users`), in a statement of its own, without a lock; so it is with `goal_locks` and `goals`. A missing row in the lock table refuses the effect.** The CI check `tests/ci/check_shared_rows.py` refuses any other place that locks such a row or takes an advisory lock. S07 adds the platform to both, S09 the users.
   - **Triggers take none of these rows and no advisory lock, with two exceptions:** the one on `tenants` (R3, owner's rights) and the one on `protection_settlements` (rule 16, rights of the login app). All others look in `pg_locks` whether this connection holds the gates, and refuse if not (S07: D1, D2; T). The exact comparison stands once, in S07: without the cast of the key to `oid` it fails for about half of all tenants. S09 adds class 5004 for maker, chooser and approver to this condition.
   - **The price:** while somebody waits at a gate, new effects behind it wait too, at the platform gate those of all tenants, at most as long as the longest running transaction (5 s by its limit). They hold their goal meanwhile. No first half of a protective act passes a gate, so none is held up by them.
   - **"The transactions are over" is not "nothing is running".** The call to a provider or a model comes after the commit (H-05).
6. **A transaction for the end of a role or a user takes no goal and no action.** The first half takes only the row of the tenant in `role_end_locks`, and the trigger takes it (rule 13), **only if the end concerns a supervisor or a whole person;** the second half only gate and row of place 4.
7. These stand alone in their transaction: the first half of every protective act (no place at all; the ingress stores its inbox row with it), **each second half (one act, one lock)**, the look at 1a after a pause, erasing the name of a user (no place), the sealer of S09 (row in `seal_locks`), entering a supervisor and closing a connection by the operator (row in `role_end_locks`), sign-in and step-up (no place).
8. **A missing row is a hidden lock too.** An insert waits for another transaction that is inserting the same key. **So the unique keys of a protective table must be such that no other login can write the same key:** a random ID, or a source that a trigger ties to the login (S07, for `suppression_entries`). So gates are handled **one after the other in the order of their hash: make it if missing, lock it, then the next one.** Making all and then locking all could deadlock with a path that goes gate by gate (thought, not tried). Spend rows are made at their place.
9. The clean-up of S09 (through functions, rule 17) takes one goal (1) and then what belongs to it, downwards. One goal per transaction. The name of a user is erased alone, never with a goal of this person.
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
    - **A pause** is not one of these acts. Its first half is the `UPDATE` on `goals`, and only the login app can hold it up: no other login may lock `goals`, and a foreign key does not hold up a plain `UPDATE`. The look at 1a afterwards serves only the answer on the screen and leaves no row.
17. **The clean-up login has no right on any table** (SR-155). It calls functions of the owner, which check for themselves what is due, and take 1 or 4a. With DELETE on a whole table it could lock that table against everybody (T).

## Who can hold up which protective act

The table of the security reviewer, word for word (`s03review/tlprobe/HOLD_UP_TABLE.md`). "Held up" means: by a login that somebody has taken over and that keeps its locks without end.

| Act | First half (stored, counted at once) held up by | Completion held up by | What bounds it |
|---|---|---|---|
| Opt-out | none | sender, approver, import, inbound (gate holders) | Later sends count it at once; monitor alert after N s; operator ends the holder (needs `pg_signal_backend`) |
| Hold | none | same | same |
| Tenant stop | none (no lock; tenants via A, users via R1) | – | – |
| Connector stop | none (`connector_locks`) | sender | as opt-out |
| Platform stop | none | – | Connection exhaustion only; reserved connections (not tried) |
| Pause, cancel | – (one step) | app only | 503 after 5 s; the tenant stop or suspension as fallback |
| Suspension | the stop is pressed first, held up by none | app, and later every login with the shared gate | The stop already holds; command lock_timeout 10 s names the holder; operator ends it |
| End of a role | none, if its foreign keys meet R1 (I did not re-read I2) | holders of the user gate | as opt-out |

From the same place: *"For every row: no wait a program login sets has a bound of its own, because those time limits are user-settable. The bound is always the operator."* *"Not run: a migrated database at 4007ba7; the one-statement join variant; MAINTAIN; connection limits."*

**Notes of the author of this list,** for the reviewer to confirm or refuse:

1. **"Needs `pg_signal_backend`":** ending a holder is an act of the operator at the console. No login of a program gets this right. Whether a watchdog should is Q-316, the owner's.
2. **Opt-out and hold, completion:** import and inbound hold no gate of an address in v0.5, and the ingress locks nothing. Left are sender, approver and app.
3. **Tenant stop, completion:** the table has "–". By rule 5 it has a second half that waits for the tenant gate, so app, approver, sender and inbound can hold that half up. The first half is free, as the table says. The author of S07 names the same difference (S07 §19).
4. **End of a role, the row that was not read again:** I have checked the foreign keys of S09 against R1 (table in S09 §7). They did not fit in v0.4.1 (`users`, `tenants`) and fit in v0.5. **But "none" is not true for all ends:** the end of a supervisor or of a whole person also waits for `role_end_locks`, and the login approver can hold that. The end of any other role waits for nothing.
5. **Pause and cancel, "app only":** holds with place 1a. Without it approver and sender would need a right on `goals`.
6. **Connector stop, completion:** only sender and app have a right at place 9 (S07 §4.4), as in the table; app is not named there.
7. **Not in the table:** withdrawing an approval and the end of a permission. First half: none. Completion: for the withdrawal whoever can lock the action (8): app, approver, sender, inbound; for the permission as opt-out.

## What followed for the designs

| Design | State |
|---|---|
| S04 | Builds the tenant gate now (SR-153), on the row in `tenants` |
| **S05 v0.4.3** (0006) | §8.6: `tenant_locks`, the trigger on `tenants` (R3), the first clean-up function, the CI check for R1 |
| **S07 v0.2.6** | `goal_locks`, `connector_locks`, `protection_settlements` and D6, `source` tied to the login; the import makes no gates and locks none. *From before:* points to this list. D1 takes place 1a without waiting; the suspension presses the tenant stop; the second half of a tenant stop runs under app; a release needs an active tenant. Tenant and platform with `share_row`; D1 and D2 refuse without the gates; the import sorts contacts. Its text says "queue lock" for what is called gate at places 2 to 4 here, because "gate" there means the row of an address |
| S08 v0.3 | The ingress takes no place at all. The inbound worker: `inbound_claims` (1, by foreign key), tenant, actions, then its own rows. Several slots in one order |
| S09 v0.5 | `user_locks`; the second half of the end of a role as a settlement; the lock for counting supervisors only where it is needed; clean-up through functions, contacts sorted and without a goal |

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
- **everything new in v0.5 as part of the whole list.** Tried alone, on small models (T, `s03review/tlprobe/probe.out`): a lock on a parent holds up the insert, a lock row without a foreign key does not; the first half while a sender holds the gate; the trigger of R3; the rights to `LOCK TABLE`. *Tried by nobody:* place 1a, the `KEY SHARE` of `inbound_claims` at place 1, a settlement from a trigger, ends of roles without a lock, the clean-up functions beside effects, slots that are released instead of deleted;
- all of this once more with every change of this version together. The tests of S07 and S09 must run all paths at once with a barrier at each place. A deadlock in them is a failure, also if a repeat hides it.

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
