# Goal Lifecycle State Machine (contract v1)

Source: blueprint §9.5, plus `paused_budget` from owner ruling Q-8 (contract 0.3.0) with its exits
ruled by owner Q-12 (contract 0.3.1). The code lives in `revenueos_contracts.lifecycle`
(`GoalStatus`, `GOAL_TRANSITIONS`, `can_transition`, and for `paused_budget` exits `resume_target`,
`can_exit_paused_budget`, `paused_budget_auto_cancel_due`, `PAUSED_BUDGET_AUTO_CANCEL_AFTER`). The
states match the `goals.status` CHECK constraint one for one.

> **Breaking change in 0.3.0 for persistence:** `GoalStatus` gained `paused_budget`. The
> `goals.status` CHECK constraint (blueprint §9.2 / migration `0001_a07_tenant_tables_rls.py`) must
> be updated to list all **10** values, by a new migration (migrations are never edited in place
> once applied). The persistence tests `test_goal_status_matches_contract` and
> `test_goal_status_check_matches_contract` fail until then, by design.

> **S01 scope:** goal creation writes only `accepted`. S01 implements no transitions.
> Typed transitions, enforced with expected-state and `row_version` checks, arrive in S02.
>
> Contract 0.2.0 (D-10, D-02): `GoalAcceptedV1.status` is the literal `accepted`, and its `next`
> is always `{"action": "poll", "href": "/v1/goals/<goal_id>"}`. No text claims that planning
> has started. Every transition event carries `aggregate_version` = the goal's `row_version`
> after the change. `goal.created` always has `aggregate_version = 1`.

```mermaid
stateDiagram-v2
    [*] --> accepted: POST /v1/goals committed (goal + outbox in one tx)
    accepted --> planning: goal.created consumed
    accepted --> paused: human stop
    accepted --> blocked: policy / compliance block
    accepted --> failed
    accepted --> cancelled

    planning --> running: plan accepted (acyclic, bounded DAG)
    planning --> paused
    planning --> blocked: requires clarification / policy
    planning --> failed
    planning --> cancelled

    running --> awaiting_approval: action needs approval
    planning --> paused_budget: spend cap reached (Q-8)

    running --> paused: pause / kill switch
    running --> paused_budget: spend cap reached (Q-8)
    running --> blocked: policy / compliance block
    running --> completed: explicit success predicate met
    running --> failed
    running --> cancelled

    awaiting_approval --> running: approval decided
    awaiting_approval --> paused
    awaiting_approval --> blocked: approval expired / rejected and no alternative
    awaiting_approval --> failed
    awaiting_approval --> cancelled

    paused --> planning: resume (was planning)
    paused --> running: resume (was running)
    paused --> blocked
    paused --> failed
    paused --> cancelled

    blocked --> planning: block cleared (was planning)
    blocked --> running: block cleared (was running)
    blocked --> paused
    blocked --> failed
    blocked --> cancelled

    paused_budget --> planning: audited human resume (previous state was planning)
    paused_budget --> running: audited human resume (previous state was running)
    paused_budget --> cancelled: human cancel, or system auto-cancel after 7 days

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
| **paused** | – | ✔ | ✔ | – | – | – | ✔ | – | ✔ | ✔ |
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
**not sufficient**: callers MUST use `can_exit_paused_budget` (below), which allows only the
persisted previous state.

## `paused_budget` (Q-8, contract 0.3.0; exits Q-12, contract 0.3.1)

A hard spend cap (₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global; see
`revenueos_contracts.spend_caps`) would be exceeded by the next provider call. Cost is reserved
**before** each provider call and reconciled after; a refused reservation (Q-11:
`reservation_allowed(estimate, remaining_budget_minor(...))` is `False`, no clamping) moves the goal
here. Fail closed: no provider call is made while a goal is in `paused_budget`. Written from **S04**
(first provider call); S01 only defines the state.

**In:** only from `planning` and `running`, the phases that reserve spend. Not from `accepted`
(no provider call yet), `awaiting_approval` (waiting for a human, no call), `paused` or `blocked`.
The state the goal was in (`planning` / `running`) is **persisted** on entry, with the entry time.

**Out (owner Q-12): explicit only.** Exactly three exits, checked by
`can_exit_paused_budget(previous_state, to_status, actor_type=…, entered_at=…, now=…)`:

| Exit | Actor | To | Contract check | Caller (S04) must also |
|---|---|---|---|---|
| Audited resume | `human` | `resume_target(previous_state)`, i.e. the **persisted previous state** and nothing else | target = previous state; actor is human | check the human is an **authorised approver**; check budget is available (`reservation_allowed` for the next call); write the **audit** record and the transition event in one transaction |
| Cancel | `human` | `cancelled` | actor is human | audit as for any cancel |
| Auto-cancel | `system` | `cancelled` | `paused_budget_auto_cancel_due(entered_at, now)`: elapsed ≥ `PAUSED_BUDGET_AUTO_CANCEL_AFTER` (`timedelta(days=7)`, measured on UTC instants) | run as a scheduled job; one event per goal |

Everything else is refused (deny by default):

- **No auto-resume.** A `system` or `agent` actor never resumes a goal, whenever budget becomes
  available (a new IST day, a new month, an audited cap change). Budget becoming available only makes
  a human resume *possible*.
- **Only the previous state.** A goal that was `planning` cannot be resumed to `running`, and the
  reverse. `resume_target` raises `ValueError` for anything other than `planning` / `running`; an
  impossible previous state makes `can_exit_paused_budget` deny every exit, even a cancel (corrupt
  data must be investigated, not cancelled silently).
- **An `agent` never cancels**, and a `system` actor cancels only once the 7 days have elapsed.
- **Never** to `completed`, `failed`, `paused`, `blocked`, `awaiting_approval` or `accepted`. The
  static table already excludes them (Q-12 removed nothing because 0.3.0 had already applied this
  restrictive set).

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
   this is enforced by `resume_target` / `can_exit_paused_budget` (Q-12).

## ADR question Q-4: interpretation of §9.5

The blueprint's notation `→ {awaiting_approval, paused, blocked} → {running, completed, failed,
cancelled}` could be read as allowing `awaiting_approval|paused|blocked → completed`. The
contract takes the **restrictive** reading: `completed` is reachable only from `running`, so the
success predicate is always evaluated by active, non-suspended work. The contract also adds these
transitions, which the blueprint implies but does not draw:

- `accepted|planning → paused|blocked|failed|cancelled`, needed for the WF-02 `blocked` /
  `requires_clarification` outcomes and the WF-10 kill switch;
- `paused|blocked → planning`.

Both points need orchestrator or human confirmation.

## Q-12: exits from `paused_budget` (RESOLVED by the owner, 2026-12-12, §8.4)

The owner ruled: **explicit only** (audited resume by an authorised approver back to the previous
state, when budget is available; or cancel), **no auto-resume**, **auto-cancel after 7 days**. This
closes the 0.3.0 open points: a passing deadline does **not** move the goal to `failed`, and
`paused_budget → paused | blocked` stays forbidden.

Restrictive defaults applied where the ruling is silent (flag if wrong):

- the 7 days are elapsed time (7 × 24 h on UTC instants), not 7 IST calendar days;
- an `agent` actor may not cancel; a `system` actor may cancel only through the auto-cancel;
- whether a resume needs one or two approvers (D-17 compares human identities for R3) is for the
  approval design in S04; the contract only requires a `human` actor.

## Related (not yet encoded): action lifecycle

The action lifecycle in blueprint §9.4 (`proposed → … → delivered/unknown/requires_human`) will be
encoded as a separate contract when actions are in scope. Outbound is disabled in V1.
