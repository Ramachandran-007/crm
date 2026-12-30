# Goal Lifecycle State Machine (contract v1)

Source: blueprint §9.5, plus `paused_budget` from owner ruling Q-70 (Q-8) (contract 0.3.0) with its exits
ruled by owner Q-86 (Q-12) (contract 0.3.1) and amended by the fourth owner ruling set
(`docs/decisions/S01-ratified.md` §8.5: SR-17, Q-86 details; contract 0.3.2). The code lives in
`revenueos_contracts.lifecycle` (`GoalStatus`, `GOAL_TRANSITIONS`, `can_transition`, and for
`paused_budget` exits `decide_paused_budget_exit` → `PausedBudgetExitDecision`,
`can_exit_paused_budget`, `resume_target`, `paused_budget_auto_cancel_due`,
`PAUSED_BUDGET_AUTO_CANCEL_AFTER`). The states match the `goals.status` CHECK constraint one for one.

> **Breaking change in 0.3.0 for persistence:** `GoalStatus` gained `paused_budget`. The
> `goals.status` CHECK constraint (blueprint §9.2 / migration `0001_a07_tenant_tables_rls.py`) must
> be updated to list all **10** values, by a new migration (migrations are never edited in place
> once applied). The persistence tests `test_goal_status_matches_contract` and
> `test_goal_status_check_matches_contract` fail until then, by design.

> **S01 scope:** goal creation writes only `accepted`. S01 implements no transitions.
> **S02 scope (contract 0.4.0):** the commands `pause`, `resume` and `cancel`, enforced with
> expected-state and `row_version` checks. See [Goal commands](#goal-commands-contract-040).
> `GOAL_TRANSITIONS` itself does not change.
> **S03 scope (contract 0.5.0):** the goal workflow writes two states by itself, `planning` and
> `failed`, and a goal that was paused in `accepted` can be resumed (D-55). See
> [Transitions by the system](#transitions-by-the-system-contract-050).
> **S04 scope (contract 0.6.0):** the goal workflow also writes `running`, `blocked`, `paused_budget` and
> `cancelled` (the last one only after 7 days in `paused_budget`), and a person can resume from
> `paused_budget`. `GOAL_TRANSITIONS` itself does not change, and nothing writes `completed`.
>
> Contract 0.2.0 (D-10, D-02): `GoalAcceptedV1.status` is the literal `accepted`, and its `next`
> is always `{"action": "poll", "href": "/v1/goals/<goal_id>"}`. No text claims that planning
> has started. Every transition event carries `aggregate_version` = the goal's `row_version`
> after the change. `goal.created` always has `aggregate_version = 1`.

```mermaid
stateDiagram-v2
    [*] --> accepted: POST /v1/goals committed (goal + outbox in one tx)
    accepted --> planning: goal workflow started (system)
    accepted --> paused: human stop
    accepted --> blocked: policy / compliance block
    accepted --> failed: deadline passed (system)
    accepted --> cancelled

    planning --> running: plan accepted (acyclic, bounded DAG)
    planning --> paused
    planning --> blocked: needs a person (system)
    planning --> failed: deadline passed (system)
    planning --> cancelled

    running --> awaiting_approval: action needs approval
    planning --> paused_budget: no budget available (Q-70 (Q-8))

    running --> paused: pause / kill switch
    running --> paused_budget: no budget available (Q-70 (Q-8))
    running --> blocked: policy / compliance block
    running --> completed: explicit success predicate met
    running --> failed: deadline passed (system)
    running --> cancelled

    awaiting_approval --> running: approval decided
    awaiting_approval --> paused
    awaiting_approval --> blocked: approval expired / rejected and no alternative
    awaiting_approval --> failed
    awaiting_approval --> cancelled

    paused --> accepted: resume (was accepted, D-55)
    paused --> planning: resume (was planning)
    paused --> running: resume (was running)
    paused --> blocked
    paused --> failed: deadline passed (system)
    paused --> cancelled

    blocked --> planning: block cleared (was planning)
    blocked --> running: block cleared (was running)
    blocked --> paused
    blocked --> failed: deadline passed (system)
    blocked --> cancelled

    paused_budget --> planning: audited human resume (stored previous state planning; auto-cancel not yet due)
    paused_budget --> running: audited human resume (stored previous state running; auto-cancel not yet due)
    paused_budget --> cancelled: human cancel (any time), or system auto-cancel once 7 x 24 h have elapsed

    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

## Transition table

| From \ To | accepted | planning | running | awaiting_approval | paused | paused_budget | blocked | completed | failed | cancelled |
|---|---|---|---|---|---|---|---|---|---|---|
| **accepted** | – | ✔ | – | – | ✔ | – | ✔ | – | ✔ | ✔ |
| **planning** | – | – | ✔ | – | ✔ | ✔ | ✔ | – | ✔ | ✔ |
| **running** | – | – | – | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| **awaiting_approval** | – | – | ✔ | – | ✔ | – | ✔ | – | ✔ | ✔ |
| **paused** | ✔ | ✔ | ✔ | – | – | – | ✔ | – | ✔ | ✔ |
| **paused_budget** | – | ✔ | ✔ | – | – | – | – | – | – | ✔ |
| **blocked** | – | ✔ | ✔ | – | ✔ | – | – | – | ✔ | ✔ |
| **completed** | – | – | – | – | – | – | – | – | – | – |
| **failed** | – | – | – | – | – | – | – | – | – | – |
| **cancelled** | – | – | – | – | – | – | – | – | – | – |

`can_transition(from, to)` is a pure, total function. It returns `False` for self-transitions,
for any transition out of a terminal state, and for unknown or mis-cased state strings
(deny by default). The unit tests check all 100 pairs.

**`paused_budget` row:** the static table cannot see the previous state, so it lists both
`planning` and `running`. For any exit from `paused_budget`, `can_transition` is necessary but
**not sufficient**: callers MUST use `decide_paused_budget_exit` (below), which also checks the
stored previous state, the actor and the database time.

## Goal commands (contract 0.4.0)

`POST /v1/goals/{goal_id}/commands`; rulings D-28, D-34, D-45, D-46 (`docs/decisions/S02-ratified.md`);
design in `docs/architecture/S02_COMMAND_CONTRACT.md` §2. The decision is the pure function
`decide_goal_command(command, expected_row_version=…, status=…, row_version=…, interrupted_status=…,
status_entered_at=…, db_now=…, budget_remaining_minor=…) -> GoalCommandDecision`. The table assumes a current version. A **stale
version is refused with `version_conflict` in every cell**, the *no change* cells included.

| Current status | `pause` | `resume` | `cancel` |
|---|---|---|---|
| `accepted`, `planning`, `running`, `awaiting_approval`, `blocked` | applied → `paused` | refused (`goal_not_paused`) | applied → `cancelled` |
| `paused` | no change | by the stored interrupted status, below | applied → `cancelled` |
| `paused_budget` | refused (`paused_budget_pause_refused`) | back to the stored status, if budget is available (0.6.0, below); else refused | applied → `cancelled` |
| `completed`, `failed` | refused (`goal_closed`) | refused (`goal_closed`) | refused (`goal_closed`) |
| `cancelled` | refused (`goal_closed`) | refused (`goal_closed`) | no change |

Every refusal in the table is `409 invalid_transition`. The reason in brackets goes to the audit record only.

| Stored interrupted status of a `paused` goal | `resume` |
|---|---|
| `accepted` (from 0.5.0, D-55), `planning`, `running` | applied, back to that status |
| `awaiting_approval`, `blocked` | refused (`interrupted_status_not_resumable`, D-28) |
| missing, unknown or any other value | refused (`invalid_previous_state`), with an alert |

**Resume from `paused_budget`** (0.6.0; D-63, `S04_PLANNER_DESIGN.md` §11). The checks in this order, first
failure wins:

| Check | Refused with |
|---|---|
| The stored status is exactly `planning` or `running` | `invalid_previous_state`, with an alert |
| Less than 7 × 24 h in `paused_budget`, on database time | `auto_cancel_due` |
| The caller passed `budget_remaining_minor` | `paused_budget_resume_unavailable` (all resumes in S02 and S03) |
| It covers one model call (`MODEL_CALL_ESTIMATE_MINOR`, 410 paise) | `budget_not_available` |

`budget_remaining_minor` is `remaining_budget_minor(...)`, read in the deciding transaction. That the caller
has the role `business_owner` is checked before, at the step `command_authorization` (403).

- **`can_transition` is not enough for a resume.** It also allows `paused → failed`, `cancelled` and
  `blocked`, so a corrupt stored status would end the goal. The target is checked against exactly
  `accepted`, `planning` and `running`. It is read from the database. The request has no field for it.
- **Stored interrupted status.** An applied pause stores the status it interrupted
  (`INTERRUPTED_GOAL_STATUSES`). An applied resume or cancel clears it. *No change* does not touch it.
- **Alert.** If the stored status of a `paused` or `paused_budget` goal is missing or not legal, the
  decision carries `alert = invalid_previous_state` for **every** command, also on a stale version, an
  applied cancel and a *no change* pause included. The caller must emit and record it.
- **Never stuck.** Cancel is applied from every status that is not closed, whatever is stored.
- **`db_now`** is the database's `now()` of the deciding transaction. Zero rows changed by the
  conditional `UPDATE` means another command won: `version_conflict`, never a retry loop.
- An applied command raises `row_version` by one and writes one event (`COMMAND_EVENT_TYPES`) whose
  `aggregate_version` is the new `row_version`. *No change* and refused commands write no event.
- **In S02 no resume could succeed through the product** (D-45). From S03 on it can: for a goal that was
  paused in `accepted` (D-55) or in `planning`.

## Transitions by the system (contract 0.5.0)

Rulings D-54 to D-57 (`docs/decisions/S03-ratified.md`); design in
`docs/architecture/S03_WORKFLOW_DESIGN.md` §4 and §5. The goal workflow makes these transitions, with no
command and no person:

| Transition | Event | `reason_code` |
|---|---|---|
| `accepted → planning` | `goal.planning_started` | `workflow_started` |
| `accepted`, `planning`, `paused`, and from 0.6.0 `running`, `blocked` (D-65) → `failed` | `goal.failed` | `deadline_passed`, judged on database time |
| `planning → running` (0.6.0) | `goal.plan_accepted` | `plan_accepted` |
| `planning`, `running` → `blocked` (0.6.0) | `goal.blocked` | `clarification_needed`, `plan_not_usable`, `model_not_available`, `context_too_large`, `task_not_done` |
| `planning`, `running` → `paused_budget` (0.6.0) | `goal.budget_paused` | `budget_not_available`, `cost_overrun` |
| `paused_budget → cancelled` (0.6.0) | `goal.budget_expired` | `budget_pause_expired`, 7 × 24 h on database time |

- All of these events need `actor_type = system`, `actor_id = goal-workflow` and a `causation_id`: the goal event
  the decision was based on. No other event accepts `actor_type = system`: the system never creates,
  pauses or resumes a goal, and it never writes `goal.cancelled`. The end of a budget pause is an event of its own.
- The payloads hold the goal ID, both states and the reason. They do not say which cap was reached, and hold
  no plan, amount or word of a model.
- Nobody can clear a block in S04. A person can pause or cancel the goal, and its deadline ends it.
- `paused_budget` does not end at the deadline.
- `SystemReasonCode` is a closed list of its own. A command cannot carry one of its values, and a system
  event cannot carry a `CommandReasonCode`.
- Technical trouble never fails a goal, so there is no reason for it.
- Nothing in S03 writes `running`, `completed`, `blocked`, `awaiting_approval` or `paused_budget`.
- For a tenant that is not active, the workflow does nothing, also when the deadline has passed (D-54).

## `paused_budget` (Q-70 (Q-8), contract 0.3.0; exits Q-86 (Q-12), contract 0.3.1; amended §8.5, contract 0.3.2)

A hard spend cap (₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global; see
`revenueos_contracts.spend_caps`) would be exceeded by the next provider call. Cost is reserved
**before** each provider call and reconciled after; a refused reservation (Q-85 (Q-11):
`reservation_allowed(estimate, remaining_budget_minor(...))` is `False`, no clamping) moves the goal
here. Fail closed: no provider call is made while a goal is in `paused_budget`. Written from **S04**
(first provider call); S01 only defines the state.

**In:** only from `planning` and `running`, the phases that reserve spend. Not from `accepted`
(no provider call yet), `awaiting_approval` (waiting for a human, no call), `paused` or `blocked`.
The state the goal was in (`planning` / `running`) is **persisted** on entry, with the entry time.

**Out (owner Q-86 (Q-12), amended by §8.5): explicit only.** Exactly three exits, decided by
`decide_paused_budget_exit(previous_state, to_status, actor_type=…, entered_at=…, db_now=…)`, which
returns a `PausedBudgetExitDecision(allowed, reason, alert)`:

| Exit | Actor | To | Contract check (`reason` when allowed) | Caller (S04) must also |
|---|---|---|---|---|
| Audited resume | `human` | `resume_target(previous_state)`, i.e. the **stored previous state** and nothing else | stored previous state is valid; target = that state; auto-cancel **not yet due** on `db_now` (`human_resume`) | check the human is an **authorised approver**; check budget is available (`reservation_allowed` for the next call); write the **audit** record and the transition event in one transaction |
| Cancel | `human` | `cancelled` | actor is human; **any time, whatever the stored previous state** (`human_cancel`) | audit as for any cancel |
| Auto-cancel | `system` | `cancelled` | `paused_budget_auto_cancel_due(entered_at, db_now=…)`: elapsed ≥ `PAUSED_BUDGET_AUTO_CANCEL_AFTER` (7 × 24 h between UTC instants), **whatever the stored previous state** (`system_auto_cancel`) | run as a scheduled job; one event per goal |

### Time: database time, compared in UTC (SR-16, SR-17)

- **"Due" is judged on database time** (owner, SR-17). `db_now` is a required, keyword-only
  argument and MUST be PostgreSQL's `now()` (= `transaction_timestamp()`) read in the **same
  transaction** that applies the exit. Never the app host's clock (`datetime.now()`), a worker's
  clock, or a time sent by a client or an agent. `entered_at` is written from the database's
  `now()` when the goal enters `paused_budget`. The 0.3.1 keyword `now=` no longer exists, so every
  call site names its source.
- **Compared in UTC** (SR-16). Both values are converted with `astimezone(UTC)` before
  subtracting. Python subtracts two datetimes that share one `tzinfo` as wall-clock times, which
  is wrong across a DST change (reviewer case: America/New_York, 7 d 0 h 30 m across the
  2026-11-01 fall-back is due; 0.3.1 said not due). Naive or non-datetime values raise
  `ValueError`. A `db_now` earlier than `entered_at` is never due.
- Recommended S04 guard: apply the exit with a conditional `UPDATE … WHERE status =
  'paused_budget' AND row_version = :v` and, for a resume, `AND now() - paused_budget_entered_at <
  interval '7 days'`, so the database re-checks the same rule at commit time.

### Refused (deny by default; `reason` when refused)

- **Resume once the auto-cancel is due** (`auto_cancel_due`, SR-17). From the due instant on, cancel
  (human or system) is the only exit, even if the scheduled job has not run yet.
- **No auto-resume** (`no_auto_resume`). A `system` actor never resumes a goal, whenever budget
  becomes available (a new IST day, a new month, an audited cap change). Budget becoming available
  only makes a human resume *possible*.
- **An `agent` never exits** (`agent_never_exits`): no resume, no cancel.
- **A `system` cancel before due** (`auto_cancel_not_due`).
- **Only the stored previous state** (`not_previous_state`). A goal that was `planning` cannot be
  resumed to `running`, and the reverse.
- **Invalid stored previous state** (`invalid_previous_state`): see below.
- **Never** to `completed`, `failed`, `paused`, `blocked`, `awaiting_approval`, `accepted` or
  `paused_budget` (`not_an_exit`); an unknown target string (`unknown_target`); an actor type
  other than exactly `human` / `system` / `agent` (`unknown_actor`).

### Invalid stored previous state (Q-86 (Q-12) change, §8.5)

If the stored previous state is not exactly `planning` or `running` (NULL, an unknown or mis-cased
string, or any other state, none of which has a legal path into `paused_budget`), the data is
corrupt:

- **resume is refused** (`invalid_previous_state`; `resume_target` raises `ValueError`);
- **cancel is still allowed**: a human cancel at any time, and the system auto-cancel once due;
- **an alert is raised**: every decision for that goal, for every actor and target, allowed or
  not, carries `alert = PausedBudgetAlert.INVALID_PREVIOUS_STATE`. S04 MUST emit the alert
  whenever `decision.alert is not None`, including when it applies the cancel.

This replaces the 0.3.1 rule, under which an invalid previous state denied every exit, so such a
goal could be stuck forever.

### Invariant: never permanently stuck (§8.5)

For every stored previous state and every pair of times: a **human cancel is always allowed**, and
the **system auto-cancel is allowed exactly when it is due**. So an attended goal can always be
cancelled, and an unattended goal leaves `paused_budget` at the first auto-cancel run after
7 × 24 h. A package test checks this over all previous states (every `GoalStatus` plus invalid
values) and a grid of 324 time pairs in several zones, including DST zones and boundaries ±1 µs.
The invariant assumes well-typed timestamps (persistence: `paused_budget_entered_at TIMESTAMPTZ NOT
NULL`); a naive or missing time is a caller bug and raises `ValueError`.

### The decision object

`PausedBudgetExitDecision` is a frozen dataclass: `allowed: bool`, `reason:
PausedBudgetExitReason`, `alert: PausedBudgetAlert | None`. It has **no truth value**: `if
decision:` raises `TypeError` (a plain dataclass is always truthy, so `if decision:` would fail
open). Callers must read `decision.allowed`. `allowed` must match `reason` (checked on
construction). `can_exit_paused_budget(...)` is a bool wrapper
(`decide_paused_budget_exit(...).allowed`) that **drops the alert**; use it only for read-only
checks (for example, whether to show a Resume button).

## Rules for implementers (S02+)

1. Apply a transition only through `UPDATE … WHERE id = :id AND tenant_id = :tenant AND status =
   :expected_from AND row_version = :v`, with `can_transition(expected_from, to)` checked first.
   A zero-row update means a conflict. It is never a retry-until-success loop.
2. Every transition is caused by an authenticated command or a verified event, and writes an
   outbox event in the same transaction.
3. `completed` requires an explicit, deterministic success predicate. A model or LLM statement is
   never enough.
4. `paused` may still have in-flight provider actions. The UI must disclose them (WF-10).
   `paused_budget` must not: the reservation is refused **before** the call, so no call starts.
5. Resuming from `paused`, `paused_budget` or `blocked` returns to the phase that was
   interrupted. The previous phase must be persisted. It must not be inferred. For `paused_budget`
   this is enforced by `resume_target` / `decide_paused_budget_exit` (Q-86 (Q-12), §8.5), and for
   `paused` by `decide_goal_command` (0.4.0). Clearing a block is a separate action that does not
   exist yet, so `resume` of a `blocked` goal is refused.

## ADR question Q-52 (Q-4): interpretation of §9.5

The blueprint's notation `→ {awaiting_approval, paused, blocked} → {running, completed, failed,
cancelled}` could be read as allowing `awaiting_approval|paused|blocked → completed`. The
contract takes the **restrictive** reading: `completed` is reachable only from `running`, so the
success predicate is always evaluated by active, non-suspended work. The contract also adds these
transitions, which the blueprint implies but does not draw:

- `accepted|planning → paused|blocked|failed|cancelled`, needed for the WF-02 `blocked` /
  `requires_clarification` outcomes and the WF-10 kill switch;
- `paused|blocked → planning`.

Both points need orchestrator or human confirmation.

## Q-86 (Q-12): exits from `paused_budget` (RESOLVED by the owner, 2026-12-12, §8.4 and §8.5)

The owner ruled (§8.4): **explicit only** (audited resume by an authorised approver back to the
previous state, when budget is available; or cancel), **no auto-resume**, **auto-cancel after 7
days**. This closes the 0.3.0 open points: a passing deadline does **not** move the goal to
`failed`, and `paused_budget → paused | blocked` stays forbidden.

The fourth ruling set (§8.5) settled the remaining points (contract 0.3.2):

- **Accepted:** the 7 days are 7 × 24 h measured in UTC (not 7 IST calendar days); agents can never
  cancel (nor resume).
- **SR-17 (reviewer label; raised as Q-97 (Q-12a) in the security review):** once the auto-cancel is due,
  **cancel only**; "due" is judged on **database time**, never the caller's clock.
- **Changed:** an invalid stored previous state refuses resume, still allows cancel (human, or the
  7-day auto-cancel), and raises an alert. A goal can never be permanently stuck in
  `paused_budget`.

Still for the approval design in S04: whether a resume needs one or two approvers (D-17 compares
human identities for R3); the contract only requires a `human` actor.

## Related (not yet encoded): action lifecycle

The action lifecycle in blueprint §9.4 (`proposed → … → delivered/unknown/requires_human`) will be
encoded as a separate contract when actions are in scope. Outbound is disabled in V1.
