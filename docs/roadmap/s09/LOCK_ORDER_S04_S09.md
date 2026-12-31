# Revenue OS: one lock list for S04 to S09 (draft v0.3)

- **Date:** 2026-12-31. **Status:** a proposal of the author of S08 and S09. The author of S07 has compared the 14 places with S05 and S07: they fit. That author's points on the rules are worked in, and the final rule 8 is theirs. **Changed after the run of the whole list** (`REVIEW3.md`): gates at places 2 to 4, place 4a, place 1 for a send, rule 5. **v0.3** (`REVIEW3.md` §6): who may take which lock, 5009 and 5010 as rows, rules 5, 6, 7, 11, 12 and 14, "what is proven"; table at the end. The form and the names are those that S04 is building (SR-153, draft in `scratchpad/sr153`, not merged). Agreed with the author of S07, v0.3 too. That there is one single list is a decision of the orchestrator, open to the owner's objection; its content is a proposal of the two authors.
- **This is the only list.** The designs of S04 to S09 shall point to it. In the repository it becomes a row in an ADR, made by the first of these stages that is built. Proposal: S07, package E0, as a row of ADR-016.
- (C) read in the code at `4007ba7`; (S5) to (S9) drafts; (T) tried by a reviewer on models; (U) not tried.

## The list

A transaction takes locks only downwards. It may leave out places. Several rows at one place: in the order given.

| No. | What | How an effect takes it | How the other side takes it | Since |
|---|---|---|---|---|
| 1 | `goals`, one row. **Never two goals in one transaction** | `FOR UPDATE` in `lock_goal_for_effect` and `usage` (C). **A send: `FOR NO KEY UPDATE`** (H-01), because sends of one goal queue at the connector and shared locks would keep a pause out without end (T). Approval and `process_inbound`: `FOR SHARE` | Pause, resume, cancel: the row itself (C) | S03, S04 |
| 2 | **Tenant gate, then** `tenants`, one row, through `effect_lock` | `share_tenant`: gate, then `FOR SHARE`. **Also the release of a stop** (S07): refused unless the tenant is active, no goal in the same transaction | `hold_tenant_gate`, then: suspension its `UPDATE`, and in the same transaction a new stop if its own is not open any more (S07; no further lock); second half of a tenant stop `FOR NO KEY UPDATE` | S04, S07 |
| 3 | **Platform gate, then** `platform_lock`, through `effect_lock` | `share_row`: gate, then `FOR SHARE` | `hold_gate`, then `FOR NO KEY UPDATE`: second half of a platform stop | S07 |
| 4 | **For each user by ID: user gate, then** the row in `users`, through `effect_lock` | `share_row`, one call for each: the maker; for a send also chooser and approver; for an act of a person that person. **One user after the other, sorted** | `hold_gate`, then: second half of the end of a role or a user `FOR NO KEY UPDATE`. **Erasing the name: its `UPDATE` without a gate** (rule 5, exception) | S09 |
| 4a | **`contacts`, by address hash,** in a transaction without a goal (H-07) | – (an intent only points to its contact; that is a `KEY SHARE`, which fits beside a clean-up) | Import: sorts its file by hash first. Clean-up of contacts: sorted by hash, no goal in the same transaction | S07, S09 |
| 5 | **The S05 identity lock,** `pg_advisory_xact_lock(5001, h)`, h = hash of the tenant | In `run_tool`, storing companies | – | S05 |
| 6 | `spend_days`, one row | `FOR UPDATE` (C). Never together with 5 | – | S04 |
| 7 | `spend_months`, one row, the same for all tenants | `FOR UPDATE` (C) | – | S04 |
| 8 | Actions, by ID | Exclusive | `block_actions`, `record_receipt`, withdrawal | S07 |
| 9 | Connectors, by ID | Exclusive | Connector stop | S07 |
| 10 | `destination_gates`, by hash | Exclusive, two gates | Opt-out, hold, end of a permission | S07 |
| 11 to 14 | Thread, offer, meeting, booking slot. **Several slots: by calendar and start time,** old and new ones in one order (S08 §8.3) | Exclusive | The same | S08 |

## Who may take which lock

**A proposal for the owner** (Q-244, Q-266, Q-293), in force only with the review of the pull request of each stage. The security reviewer agrees with five conditions, all worked in here; that is no approval. S04 grants the first two lines now (SR-153); approver and sender come with S07.

| Login | Shared form `pg_advisory_xact_lock_shared(int, int)` | Exclusive form `pg_advisory_xact_lock(int, int)` | Places |
|---|---|---|---|
| Owner of the database (operator commands) | – (no path known that needs it) | **Yes:** 2 suspension, 3 second half of a platform stop | 2, 3; `role_end_locks` |
| `revenueos_app` | **Yes:** 2, 3, 4 | **Yes:** 5 (S05); 2 and 4 for the **second halves** of a tenant stop and of the end of a role or user | 1 to 8, 11 to 14 |
| `revenueos_approver` (S07) | **Yes:** 2, 3, 4 | – | 1 (shared), 2 to 4, 8 to 10; `role_end_locks` |
| `revenueos_sender` (S07) | **Yes:** 2, 3, 4 | – | 1 to 4, 8 to 10 |
| `revenueos_import` (S07) | – | – | 4a, 10 |
| `revenueos_ingress` (S08) | – | – | 9 or 10 |
| `revenueos_inbound` (S08) | – | – | 1 (shared), 8, 11 to 14 |
| `revenueos_purge` (S09) | – | – | 1, then what belongs to the goal; 4a; the row at 4 without its gate |
| `revenueos_auditor` (S09) | – | – | `seal_locks` |
| `revenueos_identity` (S09), agent, relay, monitor | – | – | None in this list |

- **The other 14 functions, above all the session forms: nobody.** A lock of a session would count as held in later transactions, and D1 and D2 would believe it.
- **A login has the shared form exactly when** the catalogue gives it UPDATE on `effect_lock` of a row behind a gate (`tenants`, `platform_lock`, `users`). One entry, two uses; the catalogue test compares them (S04 does it for `tenants`).
- Looking into `pg_locks` needs no right.
- **A grant counts for a function, not for a class.** Whoever has it can take any key, 5001 too. Only the CI check keeps honest code to its own class.

## Rules in words

1. **What was locked is read after the last lock, in a statement of its own,** under `read committed`. A join that locks and reads in one statement returns the old picture (T, S09 probe P3b).
2. **Strengths:** `FOR SHARE` for the effect, `FOR NO KEY UPDATE` for the other side. `FOR UPDATE` only where the code has it today (goals, spend rows).
3. **A foreign key is a hidden lock.** An insert takes `FOR KEY SHARE` on the parent row. That passes `NO KEY UPDATE`, but not `UPDATE`. Goals are locked `FOR UPDATE`, so whoever inserts a row that points to a goal needs that goal from place 1 on. The event tables do not point to `goals` (C), so events may be written without it.
4. **Who took a row shared never changes that row in the same transaction.** Two such transactions would wait for each other inside one place. This concerns approvals and `process_inbound`. The sender has no right to change goals at all: a send that finds no right blocks the **action**; the goal is blocked by a path that takes it `FOR UPDATE` from the start.
5. **One gate, two orders.** A row lock is not fair: new shared locks overtake somebody who waits for the exclusive one, so a stop could wait without end (T: with 8 to 16 effects at once not within 12 s; `lock_timeout` does not end such a wait). An advisory lock is given in the order of asking. So everybody passes a gate directly before the row: effects shared, the other side alone. **Always the gate first, then its row;** the other way round can deadlock.
   - **Tenant stop, platform stop, end of a role or user:** *first* the row that says "stop" or "ended" is committed, without waiting for any effect. Every effect that begins later sees it, also if the command is killed now. *Then,* in a transaction of its own, exclusive gate and row lock, only to know that the earlier transactions are over. **The first half of a tenant stop and of the end of a role runs under the login approver, the second under app;** for a platform stop both under the owner.
   - **Suspension:** exclusive gate, then the `UPDATE`, in one transaction. It cannot commit first, because its state stands in the very row that effects hold shared, and the statement of the S04 gate (SR-122) rests on that. If the command is killed while it waits, the suspension is not stored, and it says so when it still can. **From S07 on the command itself presses the tenant stop first** and commits it, so effects end at once and only the state waits; a killed command leaves the stop. That stop stays after the suspension is lifted, until a person releases it, and the command says so.
   - **Every path that takes one of these rows shared must pass the gate.** If half of them forget it, the waiting comes back (T: 1.5 s with 8). So **one function takes gate and row together:** `share_row` in `persistence/advisory_locks.py`, built by S04. **One exception:** erasing the name of a user, whose login may take no gate. It is allowed only after the person has ended, so hardly any effect still takes this row; it has a `statement_timeout` and is repeated (S09 §9.2). The CI check `tests/ci/check_shared_rows.py` refuses any other place that locks such a row or takes an advisory lock. S07 adds the platform to both, S09 the users.
   - **Triggers take none of these rows and no advisory lock.** They look in `pg_locks` whether this connection holds the gates, and refuse if not (S07: D1, D2; T). The exact comparison stands once, in S07: without the cast of the key to `oid` it fails for about half of all tenants. S09 adds class 5004 for maker, chooser and approver to this condition.
   - **The price:** while somebody waits at a gate, new effects behind it wait too, at the platform gate those of all tenants, at most as long as the longest running transaction (5 s by its limit). They hold their goal meanwhile. Opt-outs pass none of these gates and are never held up by them.
   - **"The transactions are over" is not "nothing is running".** The call to a provider or a model comes after the commit (H-05).
6. **A transaction for the end of a role or a user takes no goal and no action.** The first half takes only the row of the tenant in `role_end_locks`, and the trigger takes it (rule 13); the second half only gate and row of place 4.
7. These stand alone in their transaction: `suppress_destination` (10), pressing a stop (9 for a connector), the two halves of rule 5, erasing the name of a user (4), the sealer of S09 (row in `seal_locks`), entering a supervisor and closing a connection by the operator (row in `role_end_locks`), sign-in and step-up (no place).
8. **A missing row is a hidden lock too.** An insert waits for another transaction that is inserting the same key. So gates are handled **one after the other in the order of their hash: make it if missing, lock it, then the next one.** Making all and then locking all could deadlock with a path that goes gate by gate (thought, not tried). Spend rows are made at their place.
9. The clean-up of S09 takes one goal (1) and then what belongs to it, downwards. One goal per transaction. The name of a user is erased alone, never with a goal of this person.
10. Who does not know a later row yet reads it without a lock, locks in order, and compares again. Example: the approver of an action is read before place 4 and compared after place 8.
11. A trigger may take again a lock that the transaction already has. It may be the **first** to take it only on the other side, as the fourth column names it. **One exception, D1 of S07:** after the look at the gates it takes the goal `FOR NO KEY UPDATE NOWAIT`. That goes upwards in the list, but it never waits: if somebody else holds the goal, the send is refused. If the guard already holds it, it costs nothing (T: without this 106 of 300 dispatches that went around the guard were stored after a pause, with it none).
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
| `role_end_locks` (S09a) | The trigger of `user_role_ends`, `user_ends` and of a role without giver; the operator commands "enter a supervisor" and "close a connection" | Counting supervisors (T: 200 rounds, one left every time) |
| `seal_locks` (S09b) | The command `revenueos-audit` | One sealer per tenant (not tried) |

**Never use the row in `tenants` for this:** effects hold it shared, and an end of a role would wait for them. No transaction takes both rows, and none takes one of them together with a place of the list.

14. **Three logins and the owner may take an advisory lock** (table above). One of them, taken over, could still hold a gate and so stop effects, and hold up the second half of a stop and a suspension, for one tenant or for all. **Time limits do not prevent it:** such a login can switch its own limits off (tried by the security reviewer). Nothing wrong is written, and opt-outs go on. What limits the harm:
    - Every stop and every end of a role is committed first and counts at once.
    - The command that waits names who is in the way (process, login, since when), and an operator ends that session. No program ends one; whether a watchdog should is a question for the owner (Q-316, S07).
    - From S07 on a suspension presses the tenant stop first (rule 5).
    - The monitor reports a gate that is held for more than 10 seconds (U).

## What followed for the designs

| Design | State |
|---|---|
| S04 | Builds the tenant gate now (SR-153) |
| S07 v0.2.3 | Points to this list. New: D1 takes the goal without waiting; the suspension presses the tenant stop; the second half of a tenant stop runs under app; a release needs an active tenant. Sends take the goal `FOR NO KEY UPDATE`; tenant and platform with `share_row`; D1 and D2 refuse without the gates; the import sorts contacts, then gates of addresses one by one, then permissions. Its text says "queue lock" for what is called gate at places 2 to 4 here, because "gate" there means the row of an address |
| S08 v0.2.3 | Points to this list (§3 F). Neither of its logins may take a gate or a row at places 2 to 4. Goal shared first in `process_inbound`; gates or connectors, never both in one transaction; several slots in one order |
| S09 v0.4 | Points to this list (§7). Rows for sealer and ends of roles; second half under app; a name is erased without a gate. User gate in effects and in the second half; clean-up of contacts sorted and without a goal |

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
- the row of the sealer; the second half of the end of a role under app; erasing a name without a gate against effects that go on;
- the release of a stop with the tenant gate, and the suspension that writes a stop under its gate (new, agreed by both authors, **not reviewed**);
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

**The changed lines of v0.3 have not been reviewed.**
