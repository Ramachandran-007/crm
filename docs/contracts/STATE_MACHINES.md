# Goal Lifecycle State Machine (contract v1)

Source: blueprint §9.5, plus `paused_budget` from owner ruling Q-8 (contract 0.3.0). The code lives
in `revenueos_contracts.lifecycle` (`GoalStatus`, `GOAL_TRANSITIONS`, `can_transition`). The states
match the `goals.status` CHECK constraint one for one.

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

    paused_budget --> planning: cap allows reservation (was planning)
    paused_budget --> running: cap allows reservation (was running)
    paused_budget --> cancelled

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

## `paused_budget` (Q-8, contract 0.3.0)

A hard spend cap (₹500 per goal, ₹2,000 per tenant per day, ₹25,000 per month global; see
`revenueos_contracts.spend_caps`) would be exceeded by the next provider call. Cost is reserved
**before** each provider call and reconciled after; a refused reservation moves the goal here.
Fail closed: no provider call is made while a goal is in `paused_budget`. Written from **S04** (first
provider call); S01 only defines the state.

Restrictive transition rules:

- **In:** only from `planning` and `running`, the phases that reserve spend. Not from `accepted`
  (no provider call yet), `awaiting_approval` (waiting for a human, no call), `paused` or `blocked`.
- **Out:** only back to the interrupted phase (`planning` / `running`, persisted, not inferred),
  when a new reservation succeeds (for example the next day for the tenant-day cap, or after an
  **audited owner** cap change), or to `cancelled`.
- **Never** directly to `completed`. Also not to `failed`, `paused`, `blocked` or
  `awaiting_approval` (ADR question Q-12 below).
- While a goal is in `paused_budget`, the only human action the table allows is `cancelled`
  (see Q-12). Resuming always re-checks the caps first.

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
   interrupted. The previous phase must be persisted. It must not be inferred.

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

## ADR question Q-12: exits from `paused_budget`

The contract allows only `paused_budget → planning | running | cancelled` (task instruction,
restrictive). Open points for the owner:

- should a goal whose **deadline passes** while in `paused_budget` go to `failed` (truthful
  outcome) instead of `cancelled` (which suggests a human decision)? Today the only exit is
  `cancelled`;
- should a human **pause** (`paused_budget → paused`) or a policy **block**
  (`paused_budget → blocked`) be possible, or is cancelling enough while spend is stopped?

Widening any of these is a contract change with a test update; narrowing later would be breaking.

## Related (not yet encoded): action lifecycle

The action lifecycle in blueprint §9.4 (`proposed → … → delivered/unknown/requires_human`) will be
encoded as a separate contract when actions are in scope. Outbound is disabled in V1.
