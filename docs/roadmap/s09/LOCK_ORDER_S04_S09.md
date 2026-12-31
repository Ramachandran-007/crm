# Revenue OS: one lock list for S04 to S09 (draft v0.2)

- **Date:** 2026-12-31. **Status:** a proposal of the author of S08 and S09. The author of S07 has compared the 14 places with S05 and S07: they fit. That author's points on the rules are worked in, and the final rule 8 is theirs. **Changed after the run of the whole list** (`REVIEW3.md`): gates at places 2 to 4, place 4a, place 1 for a send, rule 5. The form and the names are those that S04 is building (SR-153, draft in `scratchpad/sr153`, not merged). Agreed with the author of S07. That there is one single list is a decision of the orchestrator, open to the owner's objection; its content is a proposal of the two authors.
- **This is the only list.** The designs of S04 to S09 shall point to it. In the repository it becomes a row in an ADR, made by the first of these stages that is built. Proposal: S07, package E0, as a row of ADR-016.
- (C) read in the code at `4007ba7`; (S5) to (S9) drafts; (T) tried by a reviewer on models; (U) not tried.

## The list

A transaction takes locks only downwards. It may leave out places. Several rows at one place: in the order given.

| No. | What | How an effect takes it | How the other side takes it | Since |
|---|---|---|---|---|
| 1 | `goals`, one row. **Never two goals in one transaction** | `FOR UPDATE` in `lock_goal_for_effect` and `usage` (C). **A send: `FOR NO KEY UPDATE`** (H-01), because sends of one goal queue at the connector and shared locks would keep a pause out without end (T). Approval and `process_inbound`: `FOR SHARE` | Pause, resume, cancel: the row itself (C) | S03, S04 |
| 2 | **Tenant gate, then** `tenants`, one row, through `effect_lock` | `share_tenant`: gate, then `FOR SHARE` | `hold_tenant_gate`, then: suspension its `UPDATE`; second half of a tenant stop `FOR NO KEY UPDATE` | S04 |
| 3 | **Platform gate, then** `platform_lock`, through `effect_lock` | `share_row`: gate, then `FOR SHARE` | `hold_gate`, then `FOR NO KEY UPDATE`: second half of a platform stop | S07 |
| 4 | **For each user by ID: user gate, then** the row in `users`, through `effect_lock` | `share_row`, one call for each: the maker; for a send also chooser and approver; for an act of a person that person. **One user after the other, sorted** | `hold_gate`, then: second half of the end of a role or a user `FOR NO KEY UPDATE`; erasing the name its `UPDATE` | S09 |
| 4a | **`contacts`, by address hash,** in a transaction without a goal (H-07) | – (an intent only points to its contact; that is a `KEY SHARE`, which fits beside a clean-up) | Import: sorts its file by hash first. Clean-up of contacts: sorted by hash, no goal in the same transaction | S07, S09 |
| 5 | **The S05 identity lock,** `pg_advisory_xact_lock(5001, h)`, h = hash of the tenant | In `run_tool`, storing companies | – | S05 |
| 6 | `spend_days`, one row | `FOR UPDATE` (C). Never together with 5 | – | S04 |
| 7 | `spend_months`, one row, the same for all tenants | `FOR UPDATE` (C) | – | S04 |
| 8 | Actions, by ID | Exclusive | `block_actions`, `record_receipt`, withdrawal | S07 |
| 9 | Connectors, by ID | Exclusive | Connector stop | S07 |
| 10 | `destination_gates`, by hash | Exclusive, two gates | Opt-out, hold, end of a permission | S07 |
| 11 to 14 | Thread, offer, meeting, booking slot. **Several slots: by calendar and start time,** old and new ones in one order (S08 §8.3) | Exclusive | The same | S08 |

## Rules in words

1. **What was locked is read after the last lock, in a statement of its own,** under `read committed`. A join that locks and reads in one statement returns the old picture (T, S09 probe P3b).
2. **Strengths:** `FOR SHARE` for the effect, `FOR NO KEY UPDATE` for the other side. `FOR UPDATE` only where the code has it today (goals, spend rows).
3. **A foreign key is a hidden lock.** An insert takes `FOR KEY SHARE` on the parent row. That passes `NO KEY UPDATE`, but not `UPDATE`. Goals are locked `FOR UPDATE`, so whoever inserts a row that points to a goal needs that goal from place 1 on. The event tables do not point to `goals` (C), so events may be written without it.
4. **Who took a row shared never changes that row in the same transaction.** Two such transactions would wait for each other inside one place. This concerns approvals and `process_inbound`. The sender has no right to change goals at all: a send that finds no right blocks the **action**; the goal is blocked by a path that takes it `FOR UPDATE` from the start.
5. **One gate, two orders.** A row lock is not fair: new shared locks overtake somebody who waits for the exclusive one, so a stop could wait without end (T: with 8 to 16 effects at once not within 12 s; `lock_timeout` does not end such a wait). An advisory lock is given in the order of asking. So everybody passes a gate directly before the row: effects shared, the other side alone. **Always the gate first, then its row;** the other way round can deadlock.
   - **Tenant stop, platform stop, end of a role or user:** *first* the row that says "stop" or "ended" is committed, without waiting for any effect. Every effect that begins later sees it, also if the command is killed now. *Then,* in a transaction of its own, exclusive gate and row lock, only to know that the earlier transactions are over.
   - **Suspension:** exclusive gate, then the `UPDATE`, in one transaction. It cannot commit first, because its state stands in the very row that effects hold shared, and the statement of the S04 gate (SR-122) rests on that. If the command is killed while it waits, nothing is stored, and it says so. Whoever needs it at once presses the tenant stop first.
   - **Every path that takes one of these rows shared must pass the gate.** If half of them forget it, the waiting comes back (T: 1.5 s with 8). So **one function takes gate and row together:** `share_row` in `persistence/advisory_locks.py`, built by S04. The CI check `tests/ci/check_shared_rows.py` refuses any other place that locks such a row or takes an advisory lock. S07 adds the platform to both, S09 the users.
   - **Triggers take none of these rows and no advisory lock.** They look in `pg_locks` whether this connection holds the gates, and refuse if not (S07: D1, D2; untried). S09 adds class 5004 for maker, chooser and approver to this condition, and 5010 for the ends of roles.
   - **The price:** while somebody waits at a gate, new effects behind it wait too, at the platform gate those of all tenants, at most as long as the longest running transaction (5 s by its limit). They hold their goal meanwhile. Opt-outs pass none of these gates and are never held up by them.
   - **"The transactions are over" is not "nothing is running".** The call to a provider or a model comes after the commit (H-05).
6. **A transaction for the end of a role or a user takes no goal and no action.** The first half takes only the lock for such ends, `(5010, h)`; the second half only gate and row of place 4.
7. These stand alone in their transaction: `suppress_destination` (10), pressing a stop (9 for a connector), the two halves of rule 5, erasing the name of a user (4), the sealer of S09 (`(5009, h)`), sign-in and step-up (no place).
8. **A missing row is a hidden lock too.** An insert waits for another transaction that is inserting the same key. So gates are handled **one after the other in the order of their hash: make it if missing, lock it, then the next one.** Making all and then locking all could deadlock with a path that goes gate by gate (thought, not tried). Spend rows are made at their place.
9. The clean-up of S09 takes one goal (1) and then what belongs to it, downwards. One goal per transaction. The name of a user is erased alone, never with a goal of this person.
10. Who does not know a later row yet reads it without a lock, locks in order, and compares again. Example: the approver of an action is read before place 4 and compared after place 8.
11. A trigger may take again a lock that the transaction already has. It may be the **first** to take it only on the other side, as the fourth column names it.
12. **Advisory locks have classes.** All stand in `persistence/advisory_locks.py`; a CI check allows them only there and each class once (S04, SR-153).

| Class | For | Calls | Key |
|---|---|---|---|
| 5001 | Identity step (S05) | – | Tenant |
| **5002** | Tenant gate (S04, SR-153): `TENANT`, a `SharedRow` | `share_tenant`, `hold_tenant_gate` | `lock_key`: first 4 bytes of SHA-256 over the 16 bytes of the ID, signed, highest byte first |
| **5003** | Platform gate (S07): one more `SharedRow` | `share_row`, `hold_gate` | 0 |
| **5004** | User gate (S09): one more `SharedRow` | `share_row`, `hold_gate` | `lock_key` of the user ID |
| 5009 | Sealer (S09) | – | Tenant |
| 5010 | Ends of roles and users, first half (S09) | – | Tenant |

13. **A row that is not in this list** is either locked by one path only, or it gets a place here before the code is written.
14. **Any database login may take an advisory lock.** A program that was taken over could hold a gate and so stop effects and a suspension of a tenant, or of all, until its session is ended. Nothing wrong is written. The monitor reports a gate that is held for more than 10 seconds (U).

## What followed for the designs

| Design | State |
|---|---|
| S04 | Builds the tenant gate now (SR-153) |
| S07 v0.2.2 | Points to this list. Sends take the goal `FOR NO KEY UPDATE`; tenant and platform with `share_row`; D1 and D2 refuse without the gates; the import sorts contacts, then gates of addresses one by one, then permissions. Its text says "queue lock" for what is called gate at places 2 to 4 here, because "gate" there means the row of an address |
| S08 v0.2.2 | Points to this list (§3 F). Goal shared first in `process_inbound`; gates or connectors, never both in one transaction; several slots in one order |
| S09 v0.3 | Points to this list (§7). User gate in effects and in the second half; clean-up of contacts sorted and without a goal |

## What is proven, and what is not

**Run as a whole by the reviewer (`REVIEW3.md` §4), on models, before these last changes:** 42 paths, every pair of them, 116,090 rounds and 950 random mixtures: **no deadlock.** With gates for tenant, platform and users: 25,620 rounds for the pairs of a waiting side and an effect, 800 mixtures, no deadlock; suspension, platform stop and end of a role waited at most 0.04 s, also with 16 effects at once. The send with `FOR NO KEY UPDATE` on the goal: a pause took 0.05 to 0.25 s. The same tool found the faults that were planted.

**Not proven:**

- the real code, the real rights and row policies of the logins, Temporal, more than one worker process;
- the order at place 4a and of several slots. For contacts the trouble without an order was shown (39 deadlocks between imports, 7 between clean-ups). The corrected forms were not run;
- all of this once more with every change of this version together. The tests of S07 and S09 must run all paths at once with a barrier at each place. A deadlock in them is a failure, also if a repeat hides it.
